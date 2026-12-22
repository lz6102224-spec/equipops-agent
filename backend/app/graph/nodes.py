"""LangGraph node implementations for EquipOps-Agent."""

from typing import Any

from langgraph.types import interrupt

from backend.app.core.config import Settings
from backend.app.core.security import create_approval_token
from backend.app.graph.state import AgentState
from backend.app.graph.validators import validate_diagnosis_report
from backend.app.llm.router import LLMRouter, compact_evidence_for_llm
from backend.app.mcp_client.gateway import ServerName, ToolGateway

MAX_TOOL_STEPS = 5
MAX_VALIDATION_RETRIES = 2


def _add_usage(existing: dict[str, int] | None, delta: dict[str, Any] | None) -> dict[str, int]:
    base = dict(
        existing
        or {
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "fast_prompt_tokens": 0,
            "fast_completion_tokens": 0,
            "main_prompt_tokens": 0,
            "main_completion_tokens": 0,
            "fast_calls": 0,
            "main_calls": 0,
        }
    )
    if not delta:
        return base
    p_tok = int(delta.get("prompt_tokens", 0))
    c_tok = int(delta.get("completion_tokens", 0))
    base["prompt_tokens"] = base.get("prompt_tokens", 0) + p_tok
    base["completion_tokens"] = base.get("completion_tokens", 0) + c_tok
    tier = delta.get("tier")
    if tier == "fast":
        base["fast_calls"] = base.get("fast_calls", 0) + 1
        base["fast_prompt_tokens"] = base.get("fast_prompt_tokens", 0) + p_tok
        base["fast_completion_tokens"] = base.get("fast_completion_tokens", 0) + c_tok
    elif tier == "main":
        base["main_calls"] = base.get("main_calls", 0) + 1
        base["main_prompt_tokens"] = base.get("main_prompt_tokens", 0) + p_tok
        base["main_completion_tokens"] = base.get("main_completion_tokens", 0) + c_tok
    return base


def _format_diagnosis_markdown(
    report: dict[str, Any],
    citations: list[dict[str, Any]],
    degraded_tools: list[str],
    note: str | None = None,
) -> str:
    lines: list[str] = []
    if note:
        lines.append(f"> ⚠️ {note}\n")
    if degraded_tools:
        lines.append(f"> ⚠️ 部分数据工具降级不可用：`{', '.join(degraded_tools)}`，以下结论仅基于可用证据。\n")

    lines.append(f"### 诊断结论（{report.get('device_id', '')}）")
    lines.append(report.get("summary", ""))

    root_causes = report.get("root_causes") or []
    if root_causes:
        lines.append("\n### 根因分析")
        for rc in root_causes:
            conf = int(float(rc.get("confidence", 0)) * 100)
            lines.append(f"- **#{rc.get('rank', 1)} {rc.get('cause', '')}**（置信度 {conf}%）")
            for ev in rc.get("evidence") or []:
                lines.append(f"  - {ev}")

    steps = report.get("troubleshooting_steps") or []
    if steps:
        lines.append("\n### 建议排查步骤")
        for idx, step in enumerate(steps, start=1):
            lines.append(f"{idx}. {step}")

    parts = report.get("recommended_spare_parts") or []
    if parts:
        lines.append("\n### 关联备件状态")
        for p in parts:
            stock = p.get("stock_qty", "?")
            flag = "（缺货预警）" if p.get("is_out_of_stock") else ""
            lines.append(f"- `{p.get('part_code')}` {p.get('part_name', '')}：库存 `{stock}` {flag}")

    if citations:
        lines.append("\n### 手册引用来源")
        for c in citations:
            lines.append(
                f"- **[{c['citation_id']}]** 《{c.get('doc_name', c['doc_id'])}》 第 {c['page_num']} 页 · {c.get('section', '')}"
            )

    return "\n".join(lines)


def _extract_wear_part_queries(device_profile: dict[str, Any] | None, user_message: str) -> list[str]:
    queries: list[str] = []
    if device_profile and device_profile.get("ok"):
        def _walk(nodes: list[dict[str, Any]]) -> None:
            for n in nodes:
                if n.get("is_wear_part") and n.get("part_code"):
                    queries.append(str(n["part_code"]))
                _walk(n.get("children") or [])

        _walk(device_profile.get("bom_tree") or [])

    if not queries:
        for code in ("SEAL-RSY-65", "FAN-G120-PM240", "BRG-6205-2RS", "FLT-TS20C-OIL"):
            if code.lower() in (user_message or "").lower():
                queries.append(code)
    return queries[:2]


def create_graph_nodes(
    llm_router: LLMRouter,
    tool_gateway: ToolGateway,
    settings: Settings,
    parallel_tools: bool = True,
    compact_context: bool = True,
) -> dict[str, Any]:
    """Create async LangGraph node callables wired to the given LLM router and ToolGateway."""

    async def router_node(state: AgentState) -> dict[str, Any]:
        routed, usage = await llm_router.route_intent(
            user_message=state.get("user_message", ""),
            device_id=state.get("device_id"),
        )
        return {
            "intent": routed.get("intent", "diagnosis"),
            "device_id": routed.get("device_id") or state.get("device_id"),
            "fault_code": routed.get("fault_code") or state.get("fault_code"),
            "needs_work_order": bool(routed.get("needs_work_order", False)),
            "token_usage": _add_usage(state.get("token_usage"), usage),
            "step_count": int(state.get("step_count", 0)),
            "retry_count": int(state.get("retry_count", 0)),
            "tool_events": list(state.get("tool_events") or []),
            "degraded_tools": list(state.get("degraded_tools") or []),
            "rag_citations": list(state.get("rag_citations") or []),
        }

    async def reject_node(state: AgentState) -> dict[str, Any]:
        return {
            "answer_text": (
                "抱歉，我专注于工业设备运维诊断、传感器异常分析、维修手册查询与工单处置。"
                "当前问题超出运维范围，请输入设备编号、故障码或现场运行异常现象。"
            ),
            "needs_work_order": False,
        }

    async def tool_loop_node(state: AgentState) -> dict[str, Any]:
        step = int(state.get("step_count", 0))
        sim_fail = set(state.get("simulate_tool_failures") or [])
        events = list(state.get("tool_events") or [])
        degraded = list(state.get("degraded_tools") or [])

        if step >= MAX_TOOL_STEPS:
            return {"step_count": step}

        device_id = state.get("device_id")
        doc_id = state.get("doc_id")
        fault_code = state.get("fault_code")
        profile = state.get("device_profile")
        updates: dict[str, Any] = {}

        # Step 0: Resolve device ledger & bound doc_id before RAG pre-filtering
        if device_id and profile is None:
            res = await tool_gateway.call_tool(
                "device_ops",
                "get_device_profile",
                {"device_id": device_id},
                simulate_failures=sim_fail,
            )
            events.append(res)
            if res["degraded"] and res["tool_name"] not in degraded:
                degraded.append(res["tool_name"])
            updates["device_profile"] = res["data"]
            if res["ok"]:
                doc_id = (res["data"].get("device") or {}).get("doc_id")
                updates["doc_id"] = doc_id
            profile = res["data"]

        # Step 1: Parallel fan-out of independent read-only evidence tools
        calls: list[tuple[ServerName, str, dict[str, Any]]] = []
        if device_id and state.get("telemetry_result") is None and state.get("intent") != "manual_qa":
            calls.append(("device_ops", "query_telemetry", {"device_id": device_id, "hours": 24}))
        if device_id and state.get("workorders_result") is None and state.get("intent") != "manual_qa":
            calls.append(("device_ops", "get_recent_workorders", {"device_id": device_id, "limit": 5}))

        wear_queries = _extract_wear_part_queries(profile, state.get("user_message", ""))
        if state.get("spare_parts_result") is None and wear_queries and state.get("intent") != "manual_qa":
            for pq in wear_queries:
                calls.append(("device_ops", "check_spare_parts", {"query": pq}))

        if not state.get("rag_citations"):
            if fault_code:
                calls.append(
                    (
                        "manual_rag",
                        "get_fault_code_spec",
                        {"fault_code": fault_code, "doc_id": doc_id},
                    )
                )
            else:
                calls.append(
                    (
                        "manual_rag",
                        "search_manual",
                        {
                            "query": state.get("user_message", ""),
                            "doc_id": doc_id,
                            "top_k": 3,
                        },
                    )
                )

        if calls:
            if parallel_tools:
                results = await tool_gateway.call_tools_parallel(calls, simulate_failures=sim_fail)
            else:
                results = []
                for server, tool_name, args in calls:
                    results.append(
                        await tool_gateway.call_tool(
                            server, tool_name, args, simulate_failures=sim_fail
                        )
                    )
            merged_parts: list[dict[str, Any]] = []
            seen_part_codes: set[str] = set()
            citations = list(state.get("rag_citations") or [])

            for res in results:
                events.append(res)
                if res["degraded"] and res["tool_name"] not in degraded:
                    degraded.append(res["tool_name"])
                tname = res["tool_name"]
                data = res["data"]

                if tname == "query_telemetry":
                    updates["telemetry_result"] = data
                elif tname == "get_recent_workorders":
                    updates["workorders_result"] = data
                elif tname == "check_spare_parts" and res["ok"]:
                    for p in data.get("parts") or []:
                        code = p.get("part_code")
                        if code and code not in seen_part_codes:
                            seen_part_codes.add(code)
                            merged_parts.append(p)
                elif tname in ("search_manual", "get_fault_code_spec") and res["ok"]:
                    raw_hits = data.get("hits") if tname == "search_manual" else data.get("specs")
                    for h in raw_hits or []:
                        citations.append(
                            {
                                "citation_id": len(citations) + 1,
                                "doc_id": h.get("doc_id", ""),
                                "doc_name": h.get("doc_name", h.get("doc_id", "")),
                                "section": h.get("section", ""),
                                "page_num": int(h.get("page_num") or 1),
                                "norm_bboxes": h.get("norm_bboxes") or [],
                                "snippet": h.get("snippet", "")[:400],
                                "score": h.get("score"),
                            }
                        )

            if merged_parts or state.get("spare_parts_result") is None:
                updates["spare_parts_result"] = {"ok": True, "parts": merged_parts}
            if citations:
                updates["rag_citations"] = citations

        updates["tool_events"] = events
        updates["degraded_tools"] = degraded
        updates["step_count"] = step + 1
        return updates

    async def clarify_check_node(state: AgentState) -> dict[str, Any]:
        evidence = {
            "intent": state.get("intent"),
            "fault_code": state.get("fault_code"),
            "telemetry_result": state.get("telemetry_result"),
            "rag_citations": state.get("rag_citations"),
            "degraded_tools": state.get("degraded_tools"),
        }
        res, usage = await llm_router.check_clarification(
            user_message=state.get("user_message", ""),
            evidence=evidence,
            clarification_answer=state.get("clarification_answer"),
        )
        return {
            "needs_clarification": bool(res.get("needs_clarification", False)),
            "clarification_question": res.get("question"),
            "token_usage": _add_usage(state.get("token_usage"), usage),
        }

    async def ask_human_node(state: AgentState) -> dict[str, Any]:
        payload = {
            "interrupt_type": "clarification",
            "thread_id": state.get("thread_id", ""),
            "question": state.get("clarification_question") or "请补充更具体的故障现象或报警编号。",
        }
        user_reply = interrupt(payload)
        if isinstance(user_reply, dict):
            reply_text = str(user_reply.get("clarification_answer") or user_reply.get("answer") or "")
        else:
            reply_text = str(user_reply or "")
        combined = f"{state.get('user_message', '')}\n[现场补充] {reply_text}".strip()
        return {
            "clarification_answer": reply_text,
            "user_message": combined,
            "needs_clarification": False,
        }

    async def diagnose_node(state: AgentState) -> dict[str, Any]:
        evidence = {
            "intent": state.get("intent"),
            "device_id": state.get("device_id"),
            "doc_id": state.get("doc_id"),
            "fault_code": state.get("fault_code"),
            "needs_work_order": state.get("needs_work_order"),
            "device_profile": state.get("device_profile"),
            "telemetry_result": state.get("telemetry_result"),
            "workorders_result": state.get("workorders_result"),
            "spare_parts_result": state.get("spare_parts_result"),
            "rag_citations": state.get("rag_citations"),
            "degraded_tools": state.get("degraded_tools"),
        }
        llm_evidence = compact_evidence_for_llm(evidence) if compact_context else evidence
        report, usage = await llm_router.synthesize_diagnosis(
            user_message=state.get("user_message", ""),
            evidence=llm_evidence,
            validation_errors=state.get("validation_errors") or None,
        )
        answer_text = _format_diagnosis_markdown(
            report=report,
            citations=state.get("rag_citations") or [],
            degraded_tools=state.get("degraded_tools") or [],
        )
        return {
            "diagnosis_report": report,
            "needs_work_order": bool(report.get("needs_work_order", state.get("needs_work_order", False))),
            "answer_text": answer_text,
            "token_usage": _add_usage(state.get("token_usage"), usage),
        }

    async def validator_node(state: AgentState) -> dict[str, Any]:
        result = validate_diagnosis_report(
            report_dict=state.get("diagnosis_report") or {},
            rag_citations=state.get("rag_citations") or [],
            telemetry_result=state.get("telemetry_result"),
        )
        if result.ok:
            return {"validation_errors": []}
        return {
            "validation_errors": result.errors,
            "retry_count": int(state.get("retry_count", 0)) + 1,
        }

    async def fallback_node(state: AgentState) -> dict[str, Any]:
        citations = state.get("rag_citations") or []
        cite_tag = f" [1]" if citations else ""
        safe_report = {
            "device_id": state.get("device_id") or "UNKNOWN-DEVICE",
            "fault_code": state.get("fault_code"),
            "severity": "medium",
            "summary": f"自动诊断结果未通过严格引用/数值校验，已切换为保守模式：请核对原始遥测数据与手册条款{cite_tag}。",
            "root_causes": [],
            "troubleshooting_steps": [
                f"人工查阅检索到的手册原文{cite_tag}并结合现场实测确认故障原因。"
            ],
            "recommended_spare_parts": [],
            "citations_used": [1] if citations else [],
            "needs_work_order": False,
        }
        return {
            "diagnosis_report": safe_report,
            "needs_work_order": False,
            "answer_text": _format_diagnosis_markdown(
                report=safe_report,
                citations=citations,
                degraded_tools=state.get("degraded_tools") or [],
                note=f"模型输出多次未通过确定性校验（{'; '.join(state.get('validation_errors') or [])}），已降级为安全摘要。",
            ),
        }

    async def approval_gate_node(state: AgentState) -> dict[str, Any]:
        report = state.get("diagnosis_report") or {}
        device_id = str(state.get("device_id") or report.get("device_id") or "")
        thread_id = str(state.get("thread_id") or "")

        spare_parts_payload = [
            {"part_code": p["part_code"], "qty": int(p.get("qty", 1))}
            for p in (report.get("recommended_spare_parts") or [])
            if p.get("part_code") and not p.get("is_out_of_stock")
        ]
        params = {
            "device_id": device_id,
            "fault_code": report.get("fault_code") or state.get("fault_code"),
            "severity": report.get("severity") or "high",
            "title": report.get("work_order_title") or f"{device_id} 诊断检修工单",
            "diagnosis_summary": report.get("summary") or "",
            "spare_parts": spare_parts_payload,
        }
        token = create_approval_token(
            thread_id=thread_id,
            device_id=device_id,
            action_type="create_maintenance_order",
            params=params,
            secret=settings.approval_token_secret,
            ttl_seconds=settings.approval_token_ttl_seconds,
        )
        risk_level = "critical" if params["severity"] == "critical" else "high"
        pending = {
            "interrupt_type": "approval",
            "thread_id": thread_id,
            "approval_token": token,
            "action_type": "create_maintenance_order",
            "risk_level": risk_level,
            "params": params,
        }
        decision = interrupt(pending)
        return {
            "pending_action": pending,
            "approval_decision": decision if isinstance(decision, dict) else {"decision": "reject"},
        }

    async def execute_action_node(state: AgentState) -> dict[str, Any]:
        pending = state.get("pending_action") or {}
        decision_obj = state.get("approval_decision") or {}
        params = dict(decision_obj.get("approved_params") or pending.get("params") or {})
        token = str(decision_obj.get("approval_token") or "")
        thread_id = str(state.get("thread_id") or "")

        res = await tool_gateway.call_tool(
            "device_ops",
            "create_maintenance_order",
            {
                "thread_id": thread_id,
                "device_id": params.get("device_id", ""),
                "fault_code": params.get("fault_code"),
                "severity": params.get("severity", "high"),
                "title": params.get("title", ""),
                "diagnosis_summary": params.get("diagnosis_summary", ""),
                "spare_parts": params.get("spare_parts") or [],
                "approval_token": token,
            },
        )
        events = list(state.get("tool_events") or [])
        events.append(res)

        answer_text = state.get("answer_text", "")
        if res["ok"]:
            wo = res["data"].get("work_order") or {}
            answer_text += (
                f"\n\n### ✅ 工单已批准并落库\n"
                f"- 工单编号：`#{wo.get('id')}`\n"
                f"- 标题：{wo.get('title')}\n"
                f"- 优先级：`{wo.get('severity')}` | 状态：`{wo.get('status')}` | 创建来源：`{wo.get('created_by')}`"
            )
        else:
            answer_text += f"\n\n### ❌ 工单执行被拦截\n- 原因：{res.get('error')}"

        return {
            "execution_result": res["data"],
            "tool_events": events,
            "answer_text": answer_text,
        }

    async def reject_action_node(state: AgentState) -> dict[str, Any]:
        answer_text = state.get("answer_text", "")
        answer_text += "\n\n### 🛑 已驳回工单创建\n本次诊断未写入任何维修工单，设备状态保持不变。"
        return {
            "execution_result": {"ok": True, "rejected": True},
            "answer_text": answer_text,
        }

    return {
        "router": router_node,
        "reject": reject_node,
        "tool_loop": tool_loop_node,
        "clarify_check": clarify_check_node,
        "ask_human": ask_human_node,
        "diagnose": diagnose_node,
        "validator": validator_node,
        "fallback": fallback_node,
        "approval_gate": approval_gate_node,
        "execute_action": execute_action_node,
        "reject_action": reject_action_node,
    }

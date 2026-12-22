"""Dual-model LLM router with OpenAI-compatible live mode and deterministic offline mock mode.

- Fast model tier: intent routing, entity extraction, clarification gating.
- Main model tier: evidence-grounded structured DiagnosisReport synthesis & self-correction.
- Automatic fallback to deterministic mock engine when API keys are unset/placeholder in
  llm_mode="auto", enabling reproducible offline tests and zero-cost demos.
"""

import json
import re
from typing import Any

from langchain_openai import ChatOpenAI

from backend.app.core.config import Settings

_DEVICE_ID_RE = re.compile(
    r"\b((?:INV|SRV|PMP|CMP)-[A-Z0-9]+-\d{2})\b", re.IGNORECASE
)
_FAULT_CODE_RE = re.compile(
    r"\b([FA]\.?\d{4,5}|AL\.\d{2}|05\.80(?:_CHK)?|FLOW_LOW|HI_DISCH_TEMP)\b",
    re.IGNORECASE,
)

_OUT_OF_SCOPE_KEYWORDS = (
    "天气",
    "笑话",
    "讲个故事",
    "股票",
    "彩票",
    "旅游",
    "菜单",
    "发票怎么开",
    "保修期",
    "备件价格多少钱",
    "租用",
    "二手设备",
    "颜色有几种",
    "写首诗",
    "翻译成",
)

_WORK_ORDER_KEYWORDS = (
    "工单",
    "报修",
    "检修",
    "停机",
    "更换",
    "派单",
    "维修",
    "建单",
    "申领",
    "申请",
)

_MANUAL_ONLY_KEYWORDS = (
    "怎么看",
    "哪个参数",
    "是什么含义",
    "是什么意思",
    "如何复位",
    "手册怎么说",
    "查阅",
)

_VAGUE_SYMPTOM_KEYWORDS = (
    "异响",
    "异常",
    "好像坏了",
    "不对劲",
    "出问题了",
    "奇怪",
    "故障",
)

_DEVICE_HINTS: dict[str, str] = {
    "g120": "INV-G120-01",
    "f07011": "INV-G120-01",
    "a05000": "INV-G120-01",
    "v90": "SRV-V90-01",
    "f52984": "SRV-V90-01",
    "rsy": "PMP-RSY-01",
    "导热油泵": "PMP-RSY-01",
    "seal-rsy-65": "PMP-RSY-01",
    "acs580": "INV-ACS580-01",
    "05.80": "INV-ACS580-01",
    "ts20c": "CMP-TS20C-01",
    "空压机": "CMP-TS20C-01",
    "sv660": "SRV-SV660N-01",
    "al.21": "SRV-SV660N-01",
    "al.22": "SRV-SV660N-01",
}

_PLACEHOLDER_KEYS = {"", "your-main-api-key", "your-fast-api-key", "changeme", "none"}


def _is_real_key(key: str) -> bool:
    return (key or "").strip().lower() not in _PLACEHOLDER_KEYS


def _extract_json_block(text: str) -> dict[str, Any]:
    cleaned = (text or "").strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.S)
    if fence:
        cleaned = fence.group(1)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        cleaned = cleaned[start : end + 1]
    return json.loads(cleaned)


def compact_evidence_for_llm(evidence: dict[str, Any]) -> dict[str, Any]:
    """Prune bulky visualization arrays & verbose metadata while keeping the exact schema keys.

    Drops raw 24h ui_chart series arrays (timestamps/values) and verbose BOM trees, keeping
    compact stats, threshold breaches, top-3 work-order summaries, stock/lead-time fields,
    and truncated citation snippets under the same keys expected by synthesize_diagnosis().
    """
    profile = evidence.get("device_profile") or {}
    dev = profile.get("device") or {}
    compact_profile = (
        {
            "ok": profile.get("ok", True),
            "device": {
                "id": dev.get("id"),
                "name": dev.get("name"),
                "model": dev.get("model"),
                "doc_id": dev.get("doc_id"),
                "status": dev.get("status"),
            },
        }
        if dev
        else None
    )

    telemetry = evidence.get("telemetry_result") or {}
    compact_telemetry = (
        {
            "ok": telemetry.get("ok"),
            "metrics": telemetry.get("metrics") or {},
            "breaches": telemetry.get("breaches") or [],
        }
        if telemetry
        else None
    )

    wos = (evidence.get("workorders_result") or {}).get("work_orders") or []
    compact_wos = {
        "ok": True,
        "work_orders": [
            {
                "fault_code": w.get("fault_code"),
                "title": w.get("title"),
                "action_taken": str(w.get("action_taken", ""))[:120],
            }
            for w in wos[:3]
        ],
    }

    parts = (evidence.get("spare_parts_result") or {}).get("parts") or []
    compact_parts = {
        "ok": True,
        "parts": [
            {
                "part_code": p.get("part_code"),
                "part_name": p.get("part_name"),
                "stock_qty": p.get("stock_qty"),
                "is_out_of_stock": p.get("is_out_of_stock"),
                "lead_time_days": p.get("lead_time_days"),
            }
            for p in parts[:3]
        ],
    }

    cites = evidence.get("rag_citations") or []
    compact_cites = [
        {
            "citation_id": c.get("citation_id"),
            "doc_name": c.get("doc_name"),
            "page_num": c.get("page_num"),
            "section": c.get("section"),
            "snippet": str(c.get("snippet", ""))[:220],
        }
        for c in cites[:3]
    ]

    return {
        "intent": evidence.get("intent"),
        "device_id": evidence.get("device_id"),
        "doc_id": evidence.get("doc_id"),
        "fault_code": evidence.get("fault_code"),
        "needs_work_order": evidence.get("needs_work_order"),
        "device_profile": compact_profile,
        "telemetry_result": compact_telemetry,
        "workorders_result": compact_wos,
        "spare_parts_result": compact_parts,
        "rag_citations": compact_cites,
        "degraded_tools": evidence.get("degraded_tools") or [],
    }


def _approx_tokens(text: str) -> int:
    return max(1, len(text or "") // 3)


def _usage(tier: str, prompt_text: str, completion_text: str) -> dict[str, Any]:
    return {
        "tier": tier,
        "prompt_tokens": _approx_tokens(prompt_text),
        "completion_tokens": _approx_tokens(completion_text),
    }


def _detect_sensor_false_alarm(telemetry_result: dict[str, Any] | None) -> bool:
    if not telemetry_result or not telemetry_result.get("ok"):
        return False
    metrics = telemetry_result.get("metrics") or {}
    temp = metrics.get("motor_temp_c")
    curr = metrics.get("output_current_a")
    if temp and curr:
        temp_range = float(temp.get("max", 0)) - float(temp.get("min", 0))
        curr_range = float(curr.get("max", 0)) - float(curr.get("min", 0))
        if (float(temp.get("max", 0)) >= 200 or float(temp.get("min", 0)) <= -20) and curr_range < 5.0:
            return True
        if temp_range > 180 and curr_range < 5.0:
            return True
    return False


class LLMRouter:
    """Dual-tier model router supporting live OpenAI-compatible APIs and offline mock mode."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self._fast_client: ChatOpenAI | None = None
        self._main_client: ChatOpenAI | None = None

    @property
    def effective_mode(self) -> str:
        mode = self.settings.llm_mode
        if mode == "mock":
            return "mock"
        if mode == "live":
            return "live"
        has_main = _is_real_key(self.settings.llm_main_api_key)
        has_fast = _is_real_key(self.settings.llm_fast_api_key) or has_main
        return "live" if (has_main and has_fast) else "mock"

    def _get_fast_client(self) -> ChatOpenAI:
        if self._fast_client is None:
            api_key = (
                self.settings.llm_fast_api_key
                if _is_real_key(self.settings.llm_fast_api_key)
                else self.settings.llm_main_api_key
            )
            base_url = (
                self.settings.llm_fast_base_url
                if _is_real_key(self.settings.llm_fast_api_key)
                else self.settings.llm_main_base_url
            )
            model = (
                self.settings.llm_fast_model
                if _is_real_key(self.settings.llm_fast_api_key)
                else self.settings.llm_main_model
            )
            self._fast_client = ChatOpenAI(
                api_key=api_key,
                base_url=base_url,
                model=model,
                temperature=0.0,
                timeout=30.0,
                max_retries=1,
            )
        return self._fast_client

    def _get_main_client(self) -> ChatOpenAI:
        if self._main_client is None:
            self._main_client = ChatOpenAI(
                api_key=self.settings.llm_main_api_key,
                base_url=self.settings.llm_main_base_url,
                model=self.settings.llm_main_model,
                temperature=0.1,
                timeout=60.0,
                max_retries=1,
            )
        return self._main_client

    async def route_intent(
        self,
        user_message: str,
        device_id: str | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Classify intent (diagnosis / manual_qa / out_of_scope) and extract entities."""
        if self.effective_mode == "live":
            prompt = (
                "你是工业设备运维路由助手。请只返回严格 JSON："
                '{"intent":"diagnosis|manual_qa|out_of_scope","device_id":null或字符串,'
                '"fault_code":null或字符串,"needs_work_order":true|false}。\n'
                f"用户已选设备: {device_id or '无'}\n"
                f"用户消息: {user_message}"
            )
            resp = await self._get_fast_client().ainvoke(prompt)
            content = str(resp.content)
            parsed = _extract_json_block(content)
            if device_id and not parsed.get("device_id"):
                parsed["device_id"] = device_id
            return parsed, _usage("fast", prompt, content)

        # Deterministic offline classifier
        msg = (user_message or "").strip()
        msg_l = msg.lower()

        if any(kw in msg_l for kw in _OUT_OF_SCOPE_KEYWORDS):
            result = {
                "intent": "out_of_scope",
                "device_id": device_id,
                "fault_code": None,
                "needs_work_order": False,
            }
            return result, _usage("fast", msg, json.dumps(result, ensure_ascii=False))

        extracted_dev = device_id
        if not extracted_dev:
            dev_match = _DEVICE_ID_RE.search(msg)
            if dev_match:
                extracted_dev = dev_match.group(1).upper()
            else:
                for hint, mapped_id in _DEVICE_HINTS.items():
                    if hint in msg_l:
                        extracted_dev = mapped_id
                        break

        fc_match = _FAULT_CODE_RE.search(msg)
        extracted_fc = fc_match.group(1).upper() if fc_match else None

        wants_wo = any(kw in msg for kw in _WORK_ORDER_KEYWORDS)
        manual_only = any(kw in msg for kw in _MANUAL_ONLY_KEYWORDS) and not wants_wo and not extracted_dev

        intent = "manual_qa" if manual_only else "diagnosis"
        result = {
            "intent": intent,
            "device_id": extracted_dev,
            "fault_code": extracted_fc,
            "needs_work_order": wants_wo,
        }
        return result, _usage("fast", msg, json.dumps(result, ensure_ascii=False))

    async def check_clarification(
        self,
        user_message: str,
        evidence: dict[str, Any],
        clarification_answer: str | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Determine whether critical onsite symptoms are missing and require ask_human."""
        if clarification_answer and clarification_answer.strip():
            result = {"needs_clarification": False, "question": None}
            return result, _usage("fast", user_message, json.dumps(result))

        if self.effective_mode == "live":
            prompt = (
                "你是工业设备诊断分诊助手。判断是否因缺少关键现场证据而必须追问操作员。\n"
                '只返回 JSON：{"needs_clarification":true|false,"question":null或简洁中文追问}。\n'
                f"用户问题: {user_message}\n"
                f"故障码: {evidence.get('fault_code')}\n"
                f"遥测越限数量: {len((evidence.get('telemetry_result') or {}).get('breaches', []))}\n"
                f"RAG命中数量: {len(evidence.get('rag_citations') or [])}"
            )
            resp = await self._get_fast_client().ainvoke(prompt)
            content = str(resp.content)
            return _extract_json_block(content), _usage("fast", prompt, content)

        # Deterministic mock gating
        if evidence.get("intent") == "manual_qa":
            result = {"needs_clarification": False, "question": None}
            return result, _usage("fast", user_message, json.dumps(result))

        telemetry = evidence.get("telemetry_result") or {}
        breaches = telemetry.get("breaches") or []
        fault_code = evidence.get("fault_code")
        degraded = evidence.get("degraded_tools") or []
        msg = (user_message or "").strip()

        is_vague = len(msg) <= 24 or any(kw in msg for kw in _VAGUE_SYMPTOM_KEYWORDS)
        # Do not block on clarification when telemetry itself degraded (let diagnosis warn cleanly)
        if not fault_code and not breaches and is_vague and "query_telemetry" not in degraded:
            question = (
                "当前暂未检测到明确的故障码或传感器阈值越限。请补充现场观察："
                "1) 故障出现时的负载/转速工况；2) 是否有明显发热、焦味、振动位置或渗漏；"
                "3) 面板当前显示的具体报警编号（如有）。"
            )
            result = {"needs_clarification": True, "question": question}
            return result, _usage("fast", msg, json.dumps(result, ensure_ascii=False))

        result = {"needs_clarification": False, "question": None}
        return result, _usage("fast", msg, json.dumps(result))

    async def synthesize_diagnosis(
        self,
        user_message: str,
        evidence: dict[str, Any],
        validation_errors: list[str] | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Synthesize a structured DiagnosisReport dict + needs_work_order decision."""
        if self.effective_mode == "live":
            retry_note = ""
            if validation_errors:
                retry_note = (
                    "\n【上轮输出校验失败，请严格修正以下错误】:\n- "
                    + "\n- ".join(validation_errors)
                )
            prompt = (
                "你是工业设备智能运维诊断专家。严格基于以下证据输出 JSON，禁止编造未出现的数值或引用编号：\n"
                '{"device_id":"...","fault_code":null或"...","severity":"low|medium|high|critical",'
                '"summary":"包含[1]引用角标的简洁结论","root_causes":[{"rank":1,"cause":"...","confidence":0.85,'
                '"evidence":["..."],"citation_ids":[1]}],"troubleshooting_steps":["..."],'
                '"recommended_spare_parts":[{"part_code":"...","part_name":"...","qty":1,"stock_qty":0}],'
                '"citations_used":[1],"needs_work_order":true|false,"work_order_title":"..."}\n'
                f"{retry_note}\n"
                f"用户问题: {user_message}\n"
                f"证据JSON: {json.dumps(evidence, ensure_ascii=False)[:12000]}"
            )
            resp = await self._get_main_client().ainvoke(prompt)
            content = str(resp.content)
            return _extract_json_block(content), _usage("main", prompt, content)

        # Deterministic evidence-grounded synthesis
        device_id = evidence.get("device_id") or "UNKNOWN-DEVICE"
        profile = (evidence.get("device_profile") or {}).get("device") or {}
        telemetry = evidence.get("telemetry_result") or {}
        breaches = telemetry.get("breaches") or []
        workorders = (evidence.get("workorders_result") or {}).get("work_orders") or []
        spare_parts = (evidence.get("spare_parts_result") or {}).get("parts") or []
        citations = evidence.get("rag_citations") or []
        degraded = evidence.get("degraded_tools") or []
        fault_code = evidence.get("fault_code")
        intent = evidence.get("intent") or "diagnosis"

        cite_ids = [int(c["citation_id"]) for c in citations]
        primary_cite = cite_ids[0] if cite_ids else None
        cite_tag = f" [{primary_cite}]" if primary_cite else ""

        false_alarm = _detect_sensor_false_alarm(telemetry)
        out_of_stock_parts = [p for p in spare_parts if p.get("is_out_of_stock")]

        ev_lines: list[str] = []
        for b in breaches[:3]:
            ev_lines.append(
                f"{b['metric_label']}最新 {b['latest_value']}{b['unit']}（峰值 {b['peak_value']}{b['unit']}，阈值上限 {b.get('threshold_high')} / 下限 {b.get('threshold_low')}）"
            )
        if workorders:
            wo0 = workorders[0]
            ev_lines.append(f"历史工单：{wo0.get('fault_code') or '常规'} - {wo0.get('title')}")
        if out_of_stock_parts:
            for p in out_of_stock_parts[:2]:
                ev_lines.append(
                    f"备件缺货预警：{p['part_code']}（{p['part_name']}）当前库存 0，采购周期 {p['lead_time_days']} 天"
                )
        if degraded:
            ev_lines.append(f"部分工具超时/降级（{', '.join(degraded)}），结论基于现有可用证据生成")

        if false_alarm:
            severity = "medium"
            cause = "温度传感器/测温端子断线或接触不良导致的误报警（非真实过温）"
            summary = (
                f"设备 {device_id} 温度读数出现瞬时极端跳变而输出电流保持平稳，符合传感器断线误报特征{cite_tag}；"
                "建议优先排查 PT100 探头与端子排，暂不执行高危停机检修工单。"
            )
            steps = [
                f"复核历史故障记录与对应参数设置{cite_tag}。",
                "现场检查 PT100/PTC 测温探头接线端子是否松动或断线。",
                "确认实际外壳温度正常后复位报警并持续观察曲线波动。",
            ]
            needs_wo = False
        elif intent == "manual_qa":
            severity = "low"
            cause = "手册参数与故障排查规范咨询"
            top_snippet = citations[0]["snippet"][:180] if citations else "未检索到相关手册条款"
            summary = f"根据设备手册检索结果{cite_tag}：{top_snippet}"
            steps = [f"参考手册《{citations[0]['doc_name']}》第 {citations[0]['page_num']} 页对应章节操作{cite_tag}。"] if citations else ["请提供更具体的设备型号或故障码后重试。"]
            needs_wo = False
        else:
            severity = "critical" if profile.get("status") == "critical" else "high"
            if fault_code == "F07011" or any("过温" in str(b.get("metric_label", "")) or "温度" in str(b.get("metric_label", "")) for b in breaches):
                cause = "冷却/散热系统效率下降或负载偏高导致设备持续过温"
            elif any("vibration" in str(b.get("metric_name", "")) for b in breaches):
                cause = "机械传动/联轴器磨损或低频共振引发振动超限"
            elif any("flow_rate" in str(b.get("metric_name", "")) for b in breaches):
                cause = "机械密封磨损内泄或管路气蚀/堵塞导致流量与压差骤降"
            elif fault_code == "AL.21":
                cause = "机械负载卡阻或轴承（6205）磨损导致伺服过载"
            else:
                cause = "设备运行参数异常，需按手册标准流程逐项核查"

            summary_parts = [f"设备 {device_id}（{profile.get('model', '未知型号')}）"]
            if fault_code:
                summary_parts.append(f"上报 {fault_code}，")
            if breaches:
                summary_parts.append(f"检测到 {len(breaches)} 项传感器越限")
            summary_parts.append(f"，初判根因为「{cause}」{cite_tag}。")
            if out_of_stock_parts:
                p = out_of_stock_parts[0]
                summary_parts.append(
                    f" 注意：关键备件 {p['part_code']} 当前缺货（库存 0，交期 {p['lead_time_days']} 天），建议降载监测并紧急申购。"
                )
            if degraded:
                summary_parts.append(f"（已降级工具：{', '.join(degraded)}）")
            summary = "".join(summary_parts)

            steps = [
                f"依据手册《{citations[0]['doc_name']}》第 {citations[0]['page_num']} 页逐项排查核心诱因{cite_tag}。"
                if citations
                else "结合现场工况复核运行参数与外部电源/管路状态。",
                "复核近期历史工单与易损件更换周期，确认是否为重复故障。",
                (
                    f"关键备件 {out_of_stock_parts[0]['part_code']} 缺货，严禁带严重泄漏满载运行，先发起采购申请并安排临时降载监测。"
                    if out_of_stock_parts
                    else "确认所需备件库存充足后，经人工审批下发停机检修工单。"
                ),
            ]
            needs_wo = bool(evidence.get("needs_work_order") or breaches or fault_code)

        rec_parts = [
            {
                "part_code": p["part_code"],
                "part_name": p["part_name"],
                "qty": 1,
                "stock_qty": p["stock_qty"],
                "is_out_of_stock": p["is_out_of_stock"],
            }
            for p in spare_parts[:2]
        ]

        report: dict[str, Any] = {
            "device_id": device_id,
            "fault_code": fault_code,
            "severity": severity,
            "summary": summary,
            "root_causes": [
                {
                    "rank": 1,
                    "cause": cause,
                    "confidence": 0.86 if (citations and breaches) else 0.65,
                    "evidence": ev_lines or ["依据用户上报现象与手册条款综合研判"],
                    "citation_ids": [primary_cite] if primary_cite else [],
                }
            ],
            "troubleshooting_steps": steps,
            "recommended_spare_parts": rec_parts,
            "citations_used": [primary_cite] if primary_cite else [],
            "needs_work_order": needs_wo,
            "work_order_title": f"[{fault_code or 'DIAG'}] {profile.get('name', device_id)} 诊断检修工单",
        }
        serialized_evidence = json.dumps(evidence, ensure_ascii=False)
        prompt_text = f"{user_message}\n{serialized_evidence}"
        return report, _usage("main", prompt_text, json.dumps(report, ensure_ascii=False))

"""Async SSE streaming endpoints for LangGraph chat, HITL resume, and thread recovery."""

import asyncio
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from langgraph.types import Command
from pydantic import BaseModel, Field

from backend.app.core.security import create_approval_token
from backend.app.schemas.protocol import (
    AnswerDeltaEvent,
    ApprovalRequiredEvent,
    Citation,
    CitationMapEvent,
    DoneEvent,
    ErrorEvent,
    NodeStatusEvent,
    TelemetrySeriesPayload,
    ToolCallEvent,
    ToolResultEvent,
    UiChartEvent,
)

router = APIRouter(prefix="/api", tags=["chat"])

_NODE_LABELS: dict[str, str] = {
    "router": "意图识别与实体提取",
    "reject": "越界安全拒答",
    "tool_loop": "并行采集遥测/工单/备件/手册证据",
    "clarify_check": "检查现场证据充分性",
    "ask_human": "等待现场信息补充",
    "diagnose": "生成结构化根因诊断",
    "validator": "确定性引用与数值校验",
    "fallback": "触发保守安全降级",
    "approval_gate": "等待人工审批（HITL）",
    "execute_action": "执行维修工单创建",
    "reject_action": "已驳回工单创建",
}

_STREAM_CHUNK_SIZE = 48


class ChatStreamRequest(BaseModel):
    thread_id: str | None = None
    device_id: str | None = None
    message: str = Field(..., min_length=1, max_length=4000)
    simulate_tool_failures: list[str] = Field(default_factory=list)


class ChatResumeRequest(BaseModel):
    thread_id: str = Field(..., min_length=1)
    decision: Literal["approve", "edit", "reject", "clarify"]
    edited_params: dict[str, Any] | None = None
    clarification_answer: str | None = None


def _extract_interrupts(snapshot: Any) -> list[dict[str, Any]]:
    payloads: list[dict[str, Any]] = []
    for task in getattr(snapshot, "tasks", None) or ():
        for intr in getattr(task, "interrupts", None) or ():
            val = getattr(intr, "value", intr)
            if isinstance(val, dict):
                payloads.append(val)
    return payloads


def _chunk_text(text: str, size: int = _STREAM_CHUNK_SIZE) -> list[str]:
    if not text:
        return []
    return [text[i : i + size] for i in range(0, len(text), size)]


def _build_ui_chart_event(telemetry_result: dict[str, Any] | None) -> UiChartEvent | None:
    if not telemetry_result or not telemetry_result.get("ok"):
        return None
    chart = telemetry_result.get("ui_chart") or {}
    raw_series = chart.get("series") or []
    if not raw_series:
        return None
    return UiChartEvent(
        title=chart.get("title", "遥测异常趋势"),
        device_id=chart.get("device_id", telemetry_result.get("device_id", "")),
        series=[TelemetrySeriesPayload.model_validate(s) for s in raw_series],
    )


async def _stream_graph_run(
    request: Request,
    graph: Any,
    graph_input: Any,
    config: dict[str, Any],
    thread_id: str,
    emit_initial_status: bool = True,
    initial_answer: str = "",
    initial_tool_ids: set[str] | None = None,
) -> AsyncIterator[str]:
    start = time.perf_counter()
    ttft_ms: float | None = None
    emitted_tool_ids: set[str] = set(initial_tool_ids or ())
    emitted_chart = False
    emitted_citations = False
    last_answer = initial_answer
    node_spans: list[dict[str, Any]] = []

    try:
        if emit_initial_status:
            yield NodeStatusEvent(node="router", label=_NODE_LABELS["router"], status="running").to_sse()

        async for update in graph.astream(graph_input, config=config, stream_mode="updates"):
            if await request.is_disconnected():
                return

            for node_name, node_output in update.items():
                if node_name == "__interrupt__":
                    continue

                if node_name in _NODE_LABELS:
                    node_spans.append({"name": node_name, "kind": "node"})
                    yield NodeStatusEvent(
                        node=node_name,
                        label=_NODE_LABELS[node_name],
                        status="completed",
                    ).to_sse()

                if not isinstance(node_output, dict):
                    continue

                # Emit tool_call / tool_result cards for any newly recorded tool events
                for ev in node_output.get("tool_events") or []:
                    cid = str(ev.get("call_id", ""))
                    if not cid or cid in emitted_tool_ids:
                        continue
                    emitted_tool_ids.add(cid)
                    yield ToolCallEvent(
                        call_id=cid,
                        tool_name=str(ev.get("tool_name", "")),
                        args=dict(ev.get("args") or {}),
                    ).to_sse()
                    yield ToolResultEvent(
                        call_id=cid,
                        tool_name=str(ev.get("tool_name", "")),
                        duration_ms=float(ev.get("duration_ms", 0.0)),
                        summary=str(ev.get("summary", "")),
                        degraded=bool(ev.get("degraded", False)),
                    ).to_sse()

                # Emit ECharts payload once telemetry arrives
                if not emitted_chart and node_output.get("telemetry_result"):
                    chart_ev = _build_ui_chart_event(node_output["telemetry_result"])
                    if chart_ev is not None:
                        emitted_chart = True
                        yield chart_ev.to_sse()

                # Emit citation_map once manual citations arrive
                if not emitted_citations and node_output.get("rag_citations"):
                    emitted_citations = True
                    cites = [Citation.model_validate(c) for c in node_output["rag_citations"]]
                    yield CitationMapEvent(citations=cites).to_sse()

                # Track answer updates and stream text deltas only on terminal/non-retrying nodes
                if node_name in ("reject", "fallback", "execute_action", "reject_action"):
                    text = str(node_output.get("answer_text") or "")
                    delta_text = text[len(last_answer) :] if text.startswith(last_answer) else text
                    if delta_text:
                        for chunk in _chunk_text(delta_text):
                            if ttft_ms is None:
                                ttft_ms = round((time.perf_counter() - start) * 1000, 2)
                            yield AnswerDeltaEvent(content=chunk).to_sse()
                            await asyncio.sleep(0)
                    last_answer = text
                elif node_name == "diagnose":
                    last_answer = str(node_output.get("answer_text") or "")
                elif node_name == "validator" and not (node_output.get("validation_errors") or []):
                    # Emit validated diagnosis answer immediately before optional HITL pause
                    if last_answer:
                        for chunk in _chunk_text(last_answer):
                            if ttft_ms is None:
                                ttft_ms = round((time.perf_counter() - start) * 1000, 2)
                            yield AnswerDeltaEvent(content=chunk).to_sse()
                            await asyncio.sleep(0)

        snapshot = await graph.aget_state(config)
        interrupts = _extract_interrupts(snapshot)
        for intr in interrupts:
            if intr.get("interrupt_type") == "approval":
                yield ApprovalRequiredEvent(
                    thread_id=thread_id,
                    approval_token=str(intr.get("approval_token", "")),
                    action_type=str(intr.get("action_type", "create_maintenance_order")),
                    risk_level=intr.get("risk_level", "high"),
                    params=dict(intr.get("params") or {}),
                ).to_sse()
            elif intr.get("interrupt_type") == "clarification":
                q = str(intr.get("question", "请补充现场故障信息。"))
                if ttft_ms is None:
                    ttft_ms = round((time.perf_counter() - start) * 1000, 2)
                yield AnswerDeltaEvent(content=f"\n\n**需要补充信息**：{q}").to_sse()
                yield ApprovalRequiredEvent(
                    thread_id=thread_id,
                    approval_token="",
                    action_type="clarification",
                    risk_level="medium",
                    params={"question": q},
                ).to_sse()

        values = getattr(snapshot, "values", {}) or {}
        total_ms = round((time.perf_counter() - start) * 1000, 2)
        final_ttft = ttft_ms if ttft_ms is not None else total_ms
        token_usage = dict(values.get("token_usage") or {})
        degraded_tools = list(values.get("degraded_tools") or [])

        recorder = getattr(request.app.state, "trace_recorder", None)
        if recorder is not None:
            tool_spans = [
                {
                    "name": ev.get("tool_name", "tool"),
                    "kind": "tool",
                    "duration_ms": ev.get("duration_ms"),
                    "degraded": bool(ev.get("degraded", False)),
                }
                for ev in (values.get("tool_events") or [])
            ]
            await recorder.record_trace(
                {
                    "thread_id": thread_id,
                    "device_id": values.get("device_id"),
                    "intent": values.get("intent"),
                    "llm_mode": request.app.state.llm_router.effective_mode,
                    "ttft_ms": final_ttft,
                    "total_ms": total_ms,
                    "token_usage": token_usage,
                    "tool_count": len(tool_spans),
                    "degraded_tools": degraded_tools,
                    "spans": node_spans + tool_spans,
                }
            )

        yield DoneEvent(
            thread_id=thread_id,
            ttft_ms=final_ttft,
            total_ms=total_ms,
            token_usage=token_usage,
            degraded_tools=degraded_tools,
        ).to_sse()
    except Exception as exc:
        yield ErrorEvent(
            code="STREAM_ERROR",
            message=str(exc),
            recoverable=True,
        ).to_sse()


@router.post("/chat/stream")
async def chat_stream(request: Request, body: ChatStreamRequest) -> StreamingResponse:
    client_ip = request.client.host if request.client else "unknown"
    allowed = await request.app.state.cache.allow_request(client_ip)
    if not allowed:
        raise HTTPException(status_code=429, detail="Rate limit exceeded. Please retry later.")

    thread_id = body.thread_id or uuid.uuid4().hex
    config = {"configurable": {"thread_id": thread_id}}
    initial_state = {
        "thread_id": thread_id,
        "user_message": body.message,
        "device_id": body.device_id,
        "simulate_tool_failures": list(body.simulate_tool_failures),
        "step_count": 0,
        "retry_count": 0,
    }

    return StreamingResponse(
        _stream_graph_run(
            request=request,
            graph=request.app.state.graph,
            graph_input=initial_state,
            config=config,
            thread_id=thread_id,
            emit_initial_status=True,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/chat/resume")
async def chat_resume(request: Request, body: ChatResumeRequest) -> StreamingResponse:
    graph = request.app.state.graph
    settings = request.app.state.settings
    config = {"configurable": {"thread_id": body.thread_id}}

    snapshot = await graph.aget_state(config)
    interrupts = _extract_interrupts(snapshot)
    if not interrupts:
        raise HTTPException(
            status_code=404,
            detail=f"Thread '{body.thread_id}' not found or has no pending interrupt.",
        )

    pending = interrupts[0]
    if pending.get("interrupt_type") == "clarification":
        if body.decision != "clarify" or not (body.clarification_answer or "").strip():
            raise HTTPException(
                status_code=400,
                detail="Clarification interrupt requires decision='clarify' and non-empty clarification_answer.",
            )
        resume_payload = {"clarification_answer": body.clarification_answer.strip()}
    else:
        base_params = dict(pending.get("params") or {})
        if body.decision == "reject":
            resume_payload = {"decision": "reject"}
        elif body.decision in ("approve", "edit"):
            final_params = dict(base_params)
            if body.decision == "edit" and body.edited_params:
                for key in ("severity", "title", "diagnosis_summary", "spare_parts", "fault_code"):
                    if key in body.edited_params:
                        final_params[key] = body.edited_params[key]
            # Server-side re-signing binds the HMAC token strictly to the final approved/edited params
            fresh_token = create_approval_token(
                thread_id=body.thread_id,
                device_id=str(final_params.get("device_id", "")),
                action_type="create_maintenance_order",
                params=final_params,
                secret=settings.approval_token_secret,
                ttl_seconds=settings.approval_token_ttl_seconds,
            )
            resume_payload = {
                "decision": body.decision,
                "approved_params": final_params,
                "approval_token": fresh_token,
            }
        else:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid decision '{body.decision}' for approval interrupt.",
            )

    prior_values = getattr(snapshot, "values", {}) or {}
    prior_answer = str(prior_values.get("answer_text") or "")
    prior_tool_ids = {
        str(ev.get("call_id", ""))
        for ev in (prior_values.get("tool_events") or [])
        if ev.get("call_id")
    }

    return StreamingResponse(
        _stream_graph_run(
            request=request,
            graph=graph,
            graph_input=Command(resume=resume_payload),
            config=config,
            thread_id=body.thread_id,
            emit_initial_status=False,
            initial_answer=prior_answer,
            initial_tool_ids=prior_tool_ids,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/threads/{thread_id}/state")
async def get_thread_state(request: Request, thread_id: str) -> dict[str, Any]:
    config = {"configurable": {"thread_id": thread_id}}
    snapshot = await request.app.state.graph.aget_state(config)
    values = getattr(snapshot, "values", None)
    if not values:
        raise HTTPException(status_code=404, detail=f"Thread '{thread_id}' not found.")

    interrupts = _extract_interrupts(snapshot)
    return {
        "ok": True,
        "thread_id": thread_id,
        "device_id": values.get("device_id"),
        "doc_id": values.get("doc_id"),
        "intent": values.get("intent"),
        "answer_text": values.get("answer_text", ""),
        "rag_citations": values.get("rag_citations") or [],
        "tool_events": values.get("tool_events") or [],
        "degraded_tools": values.get("degraded_tools") or [],
        "execution_result": values.get("execution_result"),
        "pending_interrupt": interrupts[0] if interrupts else None,
        "next": list(getattr(snapshot, "next", None) or ()),
    }

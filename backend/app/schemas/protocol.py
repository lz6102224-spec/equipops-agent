"""Unified Pydantic v2 schemas for Agent outputs and SSE streaming events."""

from typing import Any, Literal

from pydantic import BaseModel, Field


class Citation(BaseModel):
    citation_id: int = Field(..., ge=1)
    doc_id: str
    doc_name: str = ""
    section: str = ""
    page_num: int = Field(..., ge=1)
    norm_bboxes: list[list[float]] = Field(
        default_factory=list,
        description="Normalized [x0, y0, x1, y1] bounding boxes in [0, 1] relative to page size.",
    )
    snippet: str = ""
    score: float | None = None


class RootCauseItem(BaseModel):
    rank: int = Field(..., ge=1)
    cause: str
    confidence: float = Field(..., ge=0.0, le=1.0)
    evidence: list[str] = Field(default_factory=list)
    citation_ids: list[int] = Field(default_factory=list)


class DiagnosisReport(BaseModel):
    device_id: str
    fault_code: str | None = None
    severity: Literal["low", "medium", "high", "critical"] = "medium"
    summary: str
    root_causes: list[RootCauseItem] = Field(default_factory=list)
    troubleshooting_steps: list[str] = Field(default_factory=list)
    recommended_spare_parts: list[dict[str, Any]] = Field(default_factory=list)
    citations_used: list[int] = Field(default_factory=list)


class PendingAction(BaseModel):
    thread_id: str
    device_id: str
    action_type: Literal["create_maintenance_order"] = "create_maintenance_order"
    risk_level: Literal["medium", "high", "critical"] = "high"
    approval_token: str
    params: dict[str, Any] = Field(default_factory=dict)


class TelemetrySeriesPayload(BaseModel):
    metric_name: str
    metric_label: str
    unit: str = ""
    threshold_low: float | None = None
    threshold_high: float | None = None
    timestamps: list[str] = Field(default_factory=list)
    values: list[float] = Field(default_factory=list)


# ---------- SSE Event Envelopes ----------


class _SseEventBase(BaseModel):
    event: str

    def to_sse(self) -> str:
        payload = self.model_dump_json(exclude={"event"})
        return f"event: {self.event}\ndata: {payload}\n\n"


class NodeStatusEvent(_SseEventBase):
    event: Literal["node_status"] = "node_status"
    node: str
    label: str
    status: Literal["running", "completed", "skipped", "error"]


class ToolCallEvent(_SseEventBase):
    event: Literal["tool_call"] = "tool_call"
    call_id: str
    tool_name: str
    args: dict[str, Any] = Field(default_factory=dict)


class ToolResultEvent(_SseEventBase):
    event: Literal["tool_result"] = "tool_result"
    call_id: str
    tool_name: str
    duration_ms: float = 0.0
    summary: str = ""
    degraded: bool = False


class UiChartEvent(_SseEventBase):
    event: Literal["ui_chart"] = "ui_chart"
    title: str
    device_id: str
    series: list[TelemetrySeriesPayload] = Field(default_factory=list)


class CitationMapEvent(_SseEventBase):
    event: Literal["citation_map"] = "citation_map"
    citations: list[Citation] = Field(default_factory=list)


class AnswerDeltaEvent(_SseEventBase):
    event: Literal["answer_delta"] = "answer_delta"
    content: str


class ApprovalRequiredEvent(_SseEventBase):
    event: Literal["approval_required"] = "approval_required"
    thread_id: str
    approval_token: str
    action_type: str
    risk_level: Literal["medium", "high", "critical"] = "high"
    params: dict[str, Any] = Field(default_factory=dict)


class DoneEvent(_SseEventBase):
    event: Literal["done"] = "done"
    thread_id: str
    ttft_ms: float | None = None
    total_ms: float | None = None
    token_usage: dict[str, int] = Field(default_factory=dict)
    degraded_tools: list[str] = Field(default_factory=list)


class ErrorEvent(_SseEventBase):
    event: Literal["error"] = "error"
    code: str
    message: str
    recoverable: bool = True

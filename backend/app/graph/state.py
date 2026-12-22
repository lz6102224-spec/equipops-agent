"""Typed LangGraph state definition for EquipOps-Agent."""

from typing import Any, Literal, TypedDict


class AgentState(TypedDict, total=False):
    thread_id: str
    user_message: str
    device_id: str | None
    doc_id: str | None
    fault_code: str | None

    intent: Literal["diagnosis", "manual_qa", "out_of_scope"]
    needs_work_order: bool
    needs_clarification: bool
    clarification_question: str | None
    clarification_answer: str | None

    device_profile: dict[str, Any] | None
    telemetry_result: dict[str, Any] | None
    workorders_result: dict[str, Any] | None
    spare_parts_result: dict[str, Any] | None
    rag_citations: list[dict[str, Any]]

    tool_events: list[dict[str, Any]]
    degraded_tools: list[str]
    simulate_tool_failures: list[str]

    step_count: int
    retry_count: int
    validation_errors: list[str]

    diagnosis_report: dict[str, Any] | None
    answer_text: str
    pending_action: dict[str, Any] | None
    approval_decision: dict[str, Any] | None
    execution_result: dict[str, Any] | None

    token_usage: dict[str, int]

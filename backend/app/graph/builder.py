"""LangGraph StateGraph builder with hard Human-in-the-Loop approval gate."""

from typing import Any

from langgraph.graph import END, START, StateGraph

from backend.app.core.config import Settings
from backend.app.graph.nodes import MAX_VALIDATION_RETRIES, create_graph_nodes
from backend.app.graph.state import AgentState
from backend.app.llm.router import LLMRouter
from backend.app.mcp_client.gateway import ToolGateway


def _route_after_router(state: AgentState) -> str:
    if state.get("intent") == "out_of_scope":
        return "reject"
    return "tool_loop"


def _route_after_clarify_check(state: AgentState) -> str:
    if state.get("needs_clarification"):
        return "ask_human"
    return "diagnose"


def _route_after_validator(state: AgentState) -> str:
    errors = state.get("validation_errors") or []
    if errors:
        if int(state.get("retry_count", 0)) >= MAX_VALIDATION_RETRIES:
            return "fallback"
        return "diagnose"
    if state.get("needs_work_order") and state.get("device_id"):
        return "approval_gate"
    return END


def _route_after_approval(state: AgentState) -> str:
    decision_obj = state.get("approval_decision") or {}
    decision = str(decision_obj.get("decision", "reject")).lower()
    if decision in ("approve", "edit"):
        return "execute_action"
    return "reject_action"


def build_agent_graph(
    llm_router: LLMRouter,
    tool_gateway: ToolGateway,
    settings: Settings,
    checkpointer: Any = None,
    parallel_tools: bool = True,
    compact_context: bool = True,
):
    """Build and compile the EquipOps-Agent LangGraph workflow.

    Guarantee: `execute_action` is ONLY reachable via `approval_gate` -> human resume.
    """
    nodes = create_graph_nodes(
        llm_router,
        tool_gateway,
        settings,
        parallel_tools=parallel_tools,
        compact_context=compact_context,
    )

    graph = StateGraph(AgentState)
    for name, fn in nodes.items():
        graph.add_node(name, fn)

    graph.add_edge(START, "router")
    graph.add_conditional_edges(
        "router",
        _route_after_router,
        {"reject": "reject", "tool_loop": "tool_loop"},
    )
    graph.add_edge("reject", END)
    graph.add_edge("tool_loop", "clarify_check")
    graph.add_conditional_edges(
        "clarify_check",
        _route_after_clarify_check,
        {"ask_human": "ask_human", "diagnose": "diagnose"},
    )
    graph.add_edge("ask_human", "diagnose")
    graph.add_edge("diagnose", "validator")
    graph.add_conditional_edges(
        "validator",
        _route_after_validator,
        {
            "diagnose": "diagnose",
            "fallback": "fallback",
            "approval_gate": "approval_gate",
            END: END,
        },
    )
    graph.add_edge("fallback", END)
    graph.add_conditional_edges(
        "approval_gate",
        _route_after_approval,
        {"execute_action": "execute_action", "reject_action": "reject_action"},
    )
    graph.add_edge("execute_action", END)
    graph.add_edge("reject_action", END)

    return graph.compile(checkpointer=checkpointer)

"""MCPServer exposing industrial device operations & guarded work-order creation.

Run:
    uv run python -m mcp_servers.device_ops.server --transport streamable-http --port 8002
    uv run python -m mcp_servers.device_ops.server --transport stdio
"""

import argparse
from typing import Any

from mcp.server.mcpserver import MCPServer
from sqlalchemy.orm import Session

from backend.app.db.session import get_session_factory
from mcp_servers.device_ops import service

mcp = MCPServer("equipops-device-ops")

_session_factory = None


def _get_session() -> Session:
    global _session_factory
    if _session_factory is None:
        _session_factory = get_session_factory()
    return _session_factory()


@mcp.tool()
def get_device_profile(device_id: str) -> dict[str, Any]:
    """Query equipment ledger metadata, bound manual doc_id, and hierarchical BOM tree."""
    try:
        with _get_session() as session:
            return service.get_device_profile(session, device_id=device_id)
    except Exception as exc:
        return {"ok": False, "error_code": "DB_ERROR", "message": str(exc)}


@mcp.tool()
def query_telemetry(
    device_id: str,
    metric_name: str | None = None,
    hours: int = 24,
) -> dict[str, Any]:
    """Query recent sensor time-series data, threshold breaches, and ECharts ui_chart payload."""
    try:
        with _get_session() as session:
            return service.query_telemetry(
                session, device_id=device_id, metric_name=metric_name, hours=hours
            )
    except Exception as exc:
        return {"ok": False, "error_code": "DB_ERROR", "message": str(exc)}


@mcp.tool()
def get_recent_workorders(device_id: str, limit: int = 5) -> dict[str, Any]:
    """Query recent historical maintenance work orders for a device."""
    try:
        with _get_session() as session:
            return service.get_recent_workorders(session, device_id=device_id, limit=limit)
    except Exception as exc:
        return {"ok": False, "error_code": "DB_ERROR", "message": str(exc)}


@mcp.tool()
def check_spare_parts(query: str) -> dict[str, Any]:
    """Check spare part stock quantity, safety stock status, location, and lead time."""
    try:
        with _get_session() as session:
            return service.check_spare_parts(session, query=query)
    except Exception as exc:
        return {"ok": False, "error_code": "DB_ERROR", "message": str(exc)}


@mcp.tool()
def create_maintenance_order(
    thread_id: str,
    device_id: str,
    severity: str,
    title: str,
    diagnosis_summary: str,
    spare_parts: list[dict[str, Any]],
    approval_token: str,
    fault_code: str | None = None,
) -> dict[str, Any]:
    """HIGH-RISK WRITE TOOL: Create a maintenance work order after Human-in-the-Loop approval.

    Requires a valid HMAC-signed approval_token bound to thread_id, device_id, and exact parameters.
    """
    try:
        with _get_session() as session:
            return service.create_maintenance_order(
                session,
                thread_id=thread_id,
                device_id=device_id,
                severity=severity,
                title=title,
                diagnosis_summary=diagnosis_summary,
                spare_parts=spare_parts,
                approval_token=approval_token,
                fault_code=fault_code,
            )
    except Exception as exc:
        return {"ok": False, "error_code": "DB_ERROR", "message": str(exc)}


def main() -> None:
    parser = argparse.ArgumentParser(description="EquipOps device_ops MCPServer.")
    parser.add_argument(
        "--transport",
        choices=["stdio", "sse", "streamable-http"],
        default="streamable-http",
        help="MCP transport protocol.",
    )
    parser.add_argument("--host", default="127.0.0.1", help="Bind host for HTTP transports.")
    parser.add_argument("--port", type=int, default=8002, help="Bind port for HTTP transports.")
    args = parser.parse_args()

    if args.transport == "stdio":
        mcp.run(transport="stdio")
    else:
        mcp.run(transport=args.transport, host=args.host, port=args.port)


if __name__ == "__main__":
    main()

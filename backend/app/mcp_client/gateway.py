"""Resilient MCP Tool Gateway supporting both in-process calls and MCP 2.x Streamable HTTP.

- Wraps every tool invocation with timeout control, structured error envelopes, and timing.
- Supports concurrent read-only tool fan-out via asyncio.gather.
- Supports simulated tool failure injection for automated degradation & eval testing.
"""

import asyncio
import json
import time
import uuid
from typing import Any, Literal

from sqlalchemy.orm import Session, sessionmaker

from backend.app.core.config import Settings
from mcp_servers.device_ops import service as ops_service
from mcp_servers.manual_rag.service import ManualRagService

ServerName = Literal["device_ops", "manual_rag"]


def _summarize_tool_result(tool_name: str, data: dict[str, Any]) -> str:
    if not data.get("ok", True):
        return f"工具返回错误：{data.get('error_code', 'ERROR')} - {data.get('message', '')}"
    if tool_name == "get_device_profile":
        dev = data.get("device") or {}
        return f"设备 {dev.get('id')}（{dev.get('model')}），绑定手册 {dev.get('doc_id')}，BOM 节点 {data.get('bom_count', 0)} 个"
    if tool_name == "query_telemetry":
        breaches = data.get("breaches") or []
        return f"返回 {len(data.get('metrics') or {})} 项指标曲线，检测到 {len(breaches)} 项阈值越限"
    if tool_name == "get_recent_workorders":
        return f"查询到 {data.get('count', 0)} 条历史维修工单"
    if tool_name == "check_spare_parts":
        parts = data.get("parts") or []
        oos = sum(1 for p in parts if p.get("is_out_of_stock"))
        return f"匹配 {len(parts)} 种备件，其中 {oos} 种缺货"
    if tool_name in ("search_manual", "get_fault_code_spec"):
        hits = data.get("hits") if tool_name == "search_manual" else data.get("specs")
        count = len(hits or [])
        return f"手册检索命中 {count} 条（mode={data.get('mode', 'unknown')}）"
    if tool_name == "create_maintenance_order":
        wo = data.get("work_order") or {}
        return f"已创建工单 #{wo.get('id')}（状态：{wo.get('status')}）"
    return "执行完成"


def _parse_mcp_call_result(raw_result: Any) -> dict[str, Any]:
    """Extract JSON dict from an mcp 2.x CallToolResult."""
    structured = getattr(raw_result, "structured_content", None) or getattr(
        raw_result, "structuredContent", None
    )
    if isinstance(structured, dict):
        return structured
    content_items = getattr(raw_result, "content", None) or []
    for item in content_items:
        text = getattr(item, "text", None)
        if text:
            try:
                parsed = json.loads(text)
                if isinstance(parsed, dict):
                    return parsed
            except Exception:
                return {"ok": True, "text": text}
    return {"ok": not bool(getattr(raw_result, "isError", False)), "raw": str(raw_result)}


class ToolGateway:
    def __init__(
        self,
        settings: Settings,
        session_factory: sessionmaker[Session],
        rag_service: ManualRagService | None = None,
    ):
        self.settings = settings
        self.session_factory = session_factory
        self._rag_service = rag_service

    def _get_rag_service(self) -> ManualRagService:
        if self._rag_service is None:
            # In-process mode avoids loading heavy local torch/faiss if not present;
            # users running Full RAG should set MCP_TRANSPORT_MODE=http pointing at port 8001.
            self._rag_service = ManualRagService(
                rag_repo_path=self.settings.resolved_rag_repo_path,
                bbox_cache_db=self.settings.resolved_bbox_cache_db,
            )
        return self._rag_service

    def _invoke_inprocess_sync(self, server: ServerName, tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
        if server == "device_ops":
            with self.session_factory() as session:
                if tool_name == "get_device_profile":
                    return ops_service.get_device_profile(session, **args)
                if tool_name == "query_telemetry":
                    return ops_service.query_telemetry(session, **args)
                if tool_name == "get_recent_workorders":
                    return ops_service.get_recent_workorders(session, **args)
                if tool_name == "check_spare_parts":
                    return ops_service.check_spare_parts(session, **args)
                if tool_name == "create_maintenance_order":
                    return ops_service.create_maintenance_order(
                        session,
                        secret=self.settings.approval_token_secret,
                        **args,
                    )
                return {
                    "ok": False,
                    "error_code": "UNKNOWN_TOOL",
                    "message": f"Unknown device_ops tool: {tool_name}",
                }

        rag = self._get_rag_service()
        if tool_name == "search_manual":
            return rag.search_manual(**args)
        if tool_name == "get_fault_code_spec":
            return rag.get_fault_code_spec(**args)
        return {
            "ok": False,
            "error_code": "UNKNOWN_TOOL",
            "message": f"Unknown manual_rag tool: {tool_name}",
        }

    async def _invoke_http(self, server: ServerName, tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
        from mcp import ClientSession
        from mcp.client.streamable_http import streamable_http_client

        url = self.settings.ops_mcp_url if server == "device_ops" else self.settings.rag_mcp_url
        # mcp 2.4.0 yields a 2-tuple (read_stream, write_stream)
        async with streamable_http_client(url) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                result = await session.call_tool(
                    tool_name,
                    args,
                    read_timeout_seconds=self.settings.mcp_tool_timeout_seconds,
                )
                return _parse_mcp_call_result(result)

    async def call_tool(
        self,
        server: ServerName,
        tool_name: str,
        args: dict[str, Any],
        simulate_failures: set[str] | None = None,
    ) -> dict[str, Any]:
        call_id = uuid.uuid4().hex[:12]
        start = time.perf_counter()

        if simulate_failures and tool_name in simulate_failures:
            duration_ms = round((time.perf_counter() - start) * 1000, 2)
            return {
                "call_id": call_id,
                "server": server,
                "tool_name": tool_name,
                "args": args,
                "ok": False,
                "degraded": True,
                "duration_ms": duration_ms,
                "summary": f"模拟故障注入：{tool_name} 调用超时/500，已触发降级",
                "data": {"ok": False, "error_code": "SIMULATED_FAILURE", "message": "Injected fault"},
                "error": "Injected tool failure",
            }

        try:
            if self.settings.mcp_transport_mode == "http":
                data = await asyncio.wait_for(
                    self._invoke_http(server, tool_name, args),
                    timeout=self.settings.mcp_tool_timeout_seconds,
                )
            else:
                data = await asyncio.wait_for(
                    asyncio.to_thread(self._invoke_inprocess_sync, server, tool_name, args),
                    timeout=self.settings.mcp_tool_timeout_seconds,
                )
            duration_ms = round((time.perf_counter() - start) * 1000, 2)
            ok = bool(data.get("ok", True))
            return {
                "call_id": call_id,
                "server": server,
                "tool_name": tool_name,
                "args": args,
                "ok": ok,
                "degraded": not ok,
                "duration_ms": duration_ms,
                "summary": _summarize_tool_result(tool_name, data),
                "data": data,
                "error": None if ok else str(data.get("message") or data.get("error_code")),
            }
        except asyncio.TimeoutError:
            duration_ms = round((time.perf_counter() - start) * 1000, 2)
            return {
                "call_id": call_id,
                "server": server,
                "tool_name": tool_name,
                "args": args,
                "ok": False,
                "degraded": True,
                "duration_ms": duration_ms,
                "summary": f"工具 {tool_name} 调用超时（>{self.settings.mcp_tool_timeout_seconds}s），已降级",
                "data": {"ok": False, "error_code": "TOOL_TIMEOUT", "message": "Timed out"},
                "error": "TOOL_TIMEOUT",
            }
        except Exception as exc:
            duration_ms = round((time.perf_counter() - start) * 1000, 2)
            return {
                "call_id": call_id,
                "server": server,
                "tool_name": tool_name,
                "args": args,
                "ok": False,
                "degraded": True,
                "duration_ms": duration_ms,
                "summary": f"工具 {tool_name} 调用异常：{exc}，已降级",
                "data": {"ok": False, "error_code": "TOOL_EXCEPTION", "message": str(exc)},
                "error": str(exc),
            }

    async def call_tools_parallel(
        self,
        calls: list[tuple[ServerName, str, dict[str, Any]]],
        simulate_failures: set[str] | None = None,
    ) -> list[dict[str, Any]]:
        tasks = [
            self.call_tool(server, tool_name, args, simulate_failures=simulate_failures)
            for server, tool_name, args in calls
        ]
        return list(await asyncio.gather(*tasks))

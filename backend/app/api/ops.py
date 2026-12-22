"""Operations REST endpoints: health, devices, alerts, fault injection, and PDF Range serving."""

import re
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import desc, select

from backend.app.db.models import AlertEvent, Device
from mcp_servers.device_ops import service as ops_service
from scripts.fault_scenarios import FAULT_SCENARIOS, inject_fault_scenario

router = APIRouter(prefix="/api", tags=["ops"])

_SAFE_DOC_ID_RE = re.compile(r"^[A-Za-z0-9._-]+$")


class InjectFaultRequest(BaseModel):
    scenario_key: str


@router.get("/health")
async def health(request: Request) -> dict[str, Any]:
    state = request.app.state
    return {
        "status": "ok",
        "checkpointer": getattr(state, "checkpointer_backend", "unknown"),
        "cache": getattr(state, "cache_backend", "unknown"),
        "llm_mode": state.llm_router.effective_mode,
        "rag_repo_configured": state.settings.resolved_rag_repo_path is not None,
        "mcp_transport_mode": state.settings.mcp_transport_mode,
        "langfuse_enabled": bool(
            getattr(state, "trace_recorder", None) and state.trace_recorder.langfuse_enabled
        ),
    }


@router.get("/traces")
async def list_traces(request: Request, limit: int = 20) -> dict[str, Any]:
    recorder = getattr(request.app.state, "trace_recorder", None)
    if recorder is None:
        return {"ok": True, "count": 0, "traces": []}
    traces = recorder.list_traces(limit=limit)
    return {"ok": True, "count": len(traces), "traces": traces}


@router.get("/devices")
async def list_devices(request: Request) -> dict[str, Any]:
    with request.app.state.session_factory() as session:
        rows = list(session.scalars(select(Device).order_by(Device.id.asc())))
        return {
            "ok": True,
            "count": len(rows),
            "devices": [
                {
                    "id": d.id,
                    "name": d.name,
                    "category": d.category,
                    "brand": d.brand,
                    "model": d.model,
                    "line_name": d.line_name,
                    "doc_id": d.doc_id,
                    "status": d.status,
                }
                for d in rows
            ],
        }


@router.get("/devices/{device_id}")
async def get_device(request: Request, device_id: str) -> dict[str, Any]:
    with request.app.state.session_factory() as session:
        profile = ops_service.get_device_profile(session, device_id=device_id)
        if not profile["ok"]:
            raise HTTPException(status_code=404, detail=profile["message"])
        telemetry = ops_service.query_telemetry(session, device_id=device_id, hours=24)
        workorders = ops_service.get_recent_workorders(session, device_id=device_id, limit=5)
        return {
            **profile,
            "telemetry": telemetry,
            "work_orders": workorders["work_orders"],
        }


@router.get("/alerts")
async def list_alerts(request: Request) -> dict[str, Any]:
    with request.app.state.session_factory() as session:
        rows = list(
            session.scalars(
                select(AlertEvent).order_by(desc(AlertEvent.triggered_at), desc(AlertEvent.id))
            )
        )
        return {
            "ok": True,
            "alerts": [
                {
                    "id": a.id,
                    "scenario_key": a.scenario_key,
                    "device_id": a.device_id,
                    "fault_code": a.fault_code,
                    "severity": a.severity,
                    "title": a.title,
                    "symptom_prompt": a.symptom_prompt,
                    "status": a.status,
                    "triggered_at": a.triggered_at.isoformat() if a.triggered_at else None,
                }
                for a in rows
            ],
            "scenarios": [
                {
                    "scenario_key": key,
                    "device_id": cfg["device_id"],
                    "doc_id": cfg["doc_id"],
                    "fault_code": cfg["fault_code"],
                    "severity": cfg["severity"],
                    "title": cfg["title"],
                    "symptom_prompt": cfg["symptom_prompt"],
                }
                for key, cfg in FAULT_SCENARIOS.items()
            ],
        }


@router.post("/alerts/inject")
async def inject_alert(request: Request, body: InjectFaultRequest) -> dict[str, Any]:
    with request.app.state.session_factory() as session:
        try:
            result = inject_fault_scenario(session, scenario_key=body.scenario_key)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"ok": True, **result}


@router.get("/docs/{doc_id}/pdf")
async def serve_manual_pdf(request: Request, doc_id: str) -> FileResponse:
    # Strict allowlist blocks path traversal (e.g. ../../.env)
    if not _SAFE_DOC_ID_RE.fullmatch(doc_id) or ".." in doc_id:
        raise HTTPException(status_code=400, detail="Invalid doc_id format.")

    repo_path: Path | None = request.app.state.settings.resolved_rag_repo_path
    if repo_path is None or not repo_path.exists():
        raise HTTPException(status_code=404, detail="RAG_REPO_PATH is not configured.")

    search_dirs = [repo_path / "data" / "raw", repo_path / "data"]
    filename = doc_id if doc_id.lower().endswith(".pdf") else f"{doc_id}.pdf"
    for directory in search_dirs:
        candidate = (directory / filename).resolve()
        try:
            candidate.relative_to(directory.resolve())
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid document path.")
        if candidate.exists() and candidate.is_file():
            # Starlette FileResponse natively supports HTTP Range requests for pdf.js
            return FileResponse(
                path=candidate,
                media_type="application/pdf",
                filename=candidate.name,
            )

    raise HTTPException(status_code=404, detail=f"Manual PDF for doc_id='{doc_id}' not found.")

"""Testable business service layer backing the equipops-device-ops MCP tools."""

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import desc, or_, select
from sqlalchemy.orm import Session

from backend.app.core.security import verify_approval_token
from backend.app.db.models import BomComponent, Device, SensorTelemetry, SparePart, WorkOrder


def _iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


def _build_bom_tree(rows: list[BomComponent]) -> list[dict[str, Any]]:
    nodes: dict[int, dict[str, Any]] = {}
    for r in rows:
        nodes[r.id] = {
            "id": r.id,
            "part_code": r.part_code,
            "part_name": r.part_name,
            "spec": r.spec,
            "is_wear_part": r.is_wear_part,
            "replace_cycle_days": r.replace_cycle_days,
            "last_replaced_at": _iso(r.last_replaced_at),
            "children": [],
        }

    roots: list[dict[str, Any]] = []
    for r in rows:
        node = nodes[r.id]
        if r.parent_id and r.parent_id in nodes:
            nodes[r.parent_id]["children"].append(node)
        else:
            roots.append(node)
    return roots


def get_device_profile(session: Session, device_id: str) -> dict[str, Any]:
    """Return equipment profile metadata and hierarchical BOM tree."""
    device = session.get(Device, device_id)
    if device is None:
        return {
            "ok": False,
            "error_code": "DEVICE_NOT_FOUND",
            "message": f"Device '{device_id}' does not exist.",
        }

    bom_rows = list(
        session.scalars(
            select(BomComponent)
            .where(BomComponent.device_id == device_id)
            .order_by(BomComponent.id.asc())
        )
    )

    return {
        "ok": True,
        "device": {
            "id": device.id,
            "name": device.name,
            "category": device.category,
            "brand": device.brand,
            "model": device.model,
            "line_name": device.line_name,
            "doc_id": device.doc_id,
            "status": device.status,
            "installed_at": _iso(device.installed_at),
            "specs": device.specs_json or {},
        },
        "bom_tree": _build_bom_tree(bom_rows),
        "bom_count": len(bom_rows),
    }


def query_telemetry(
    session: Session,
    device_id: str,
    metric_name: str | None = None,
    hours: int = 24,
) -> dict[str, Any]:
    """Query recent sensor telemetry, threshold breaches, and ECharts-ready series."""
    device = session.get(Device, device_id)
    if device is None:
        return {
            "ok": False,
            "error_code": "DEVICE_NOT_FOUND",
            "message": f"Device '{device_id}' does not exist.",
        }

    hours = max(1, min(int(hours), 168))
    since = datetime.now(timezone.utc) - timedelta(hours=hours)

    stmt = (
        select(SensorTelemetry)
        .where(SensorTelemetry.device_id == device_id, SensorTelemetry.ts >= since)
        .order_by(SensorTelemetry.ts.asc())
    )
    if metric_name:
        stmt = stmt.where(SensorTelemetry.metric_name == metric_name)

    rows = list(session.scalars(stmt))
    if not rows:
        return {
            "ok": True,
            "device_id": device_id,
            "hours": hours,
            "metrics": {},
            "breaches": [],
            "ui_chart": {
                "title": f"{device.name} 近{hours}小时传感器曲线",
                "device_id": device_id,
                "series": [],
            },
        }

    grouped: dict[str, list[SensorTelemetry]] = {}
    for r in rows:
        grouped.setdefault(r.metric_name, []).append(r)

    metrics_summary: dict[str, Any] = {}
    breaches: list[dict[str, Any]] = []
    chart_series: list[dict[str, Any]] = []

    for m_name, points in grouped.items():
        vals = [p.value for p in points]
        latest_pt = points[-1]
        t_low = latest_pt.threshold_low
        t_high = latest_pt.threshold_high

        breach_pts = [
            p
            for p in points
            if (t_high is not None and p.value > t_high)
            or (t_low is not None and p.value < t_low)
        ]

        if breach_pts:
            breaches.append(
                {
                    "metric_name": m_name,
                    "metric_label": latest_pt.metric_label,
                    "unit": latest_pt.unit,
                    "breach_count": len(breach_pts),
                    "threshold_low": t_low,
                    "threshold_high": t_high,
                    "peak_value": max(p.value for p in breach_pts),
                    "min_value": min(p.value for p in breach_pts),
                    "latest_value": latest_pt.value,
                    "latest_ts": _iso(latest_pt.ts),
                }
            )

        metrics_summary[m_name] = {
            "label": latest_pt.metric_label,
            "unit": latest_pt.unit,
            "count": len(vals),
            "min": round(min(vals), 2),
            "max": round(max(vals), 2),
            "avg": round(sum(vals) / len(vals), 2),
            "latest": latest_pt.value,
            "threshold_low": t_low,
            "threshold_high": t_high,
            "has_breach": len(breach_pts) > 0,
        }

        chart_series.append(
            {
                "metric_name": m_name,
                "metric_label": latest_pt.metric_label,
                "unit": latest_pt.unit,
                "threshold_low": t_low,
                "threshold_high": t_high,
                "timestamps": [_iso(p.ts) or "" for p in points],
                "values": vals,
            }
        )

    return {
        "ok": True,
        "device_id": device_id,
        "hours": hours,
        "metrics": metrics_summary,
        "breaches": breaches,
        "ui_chart": {
            "title": f"{device.name}（{device.id}）近 {hours}h 遥测曲线",
            "device_id": device_id,
            "series": chart_series,
        },
    }


def get_recent_workorders(
    session: Session,
    device_id: str,
    limit: int = 5,
) -> dict[str, Any]:
    """Return recent maintenance work orders for a device."""
    device = session.get(Device, device_id)
    if device is None:
        return {
            "ok": False,
            "error_code": "DEVICE_NOT_FOUND",
            "message": f"Device '{device_id}' does not exist.",
        }

    limit = max(1, min(int(limit), 50))
    rows = list(
        session.scalars(
            select(WorkOrder)
            .where(WorkOrder.device_id == device_id)
            .order_by(desc(WorkOrder.created_at), desc(WorkOrder.id))
            .limit(limit)
        )
    )

    return {
        "ok": True,
        "device_id": device_id,
        "count": len(rows),
        "work_orders": [
            {
                "id": r.id,
                "fault_code": r.fault_code,
                "severity": r.severity,
                "title": r.title,
                "diagnosis_summary": r.diagnosis_summary,
                "action_taken": r.action_taken,
                "spare_parts": r.spare_parts_json or [],
                "status": r.status,
                "created_by": r.created_by,
                "created_at": _iso(r.created_at),
                "closed_at": _iso(r.closed_at),
            }
            for r in rows
        ],
    }


def check_spare_parts(session: Session, query: str) -> dict[str, Any]:
    """Check spare part inventory matching part code or part name."""
    q = (query or "").strip()
    if not q:
        return {"ok": True, "query": q, "count": 0, "parts": []}

    pattern = f"%{q}%"
    rows = list(
        session.scalars(
            select(SparePart)
            .where(
                or_(
                    SparePart.part_code.ilike(pattern),
                    SparePart.part_name.ilike(pattern),
                )
            )
            .order_by(SparePart.part_code.asc())
        )
    )

    return {
        "ok": True,
        "query": q,
        "count": len(rows),
        "parts": [
            {
                "part_code": r.part_code,
                "part_name": r.part_name,
                "compatible_models": r.compatible_models or [],
                "stock_qty": r.stock_qty,
                "safety_stock": r.safety_stock,
                "is_out_of_stock": r.stock_qty <= 0,
                "below_safety_stock": r.stock_qty < r.safety_stock,
                "warehouse_loc": r.warehouse_loc,
                "lead_time_days": r.lead_time_days,
                "unit_price_cny": float(r.unit_price_cny),
            }
            for r in rows
        ],
    }


def create_maintenance_order(
    session: Session,
    thread_id: str,
    device_id: str,
    severity: str,
    title: str,
    diagnosis_summary: str,
    spare_parts: list[dict[str, Any]],
    approval_token: str,
    fault_code: str | None = None,
    secret: str | None = None,
) -> dict[str, Any]:
    """Create a maintenance work order ONLY after verifying a valid HITL approval token."""
    signed_params = {
        "device_id": device_id,
        "fault_code": fault_code,
        "severity": severity,
        "title": title,
        "diagnosis_summary": diagnosis_summary,
        "spare_parts": spare_parts,
    }
    valid, reason = verify_approval_token(
        token=approval_token,
        thread_id=thread_id,
        device_id=device_id,
        action_type="create_maintenance_order",
        params=signed_params,
        secret=secret,
    )
    if not valid:
        return {
            "ok": False,
            "error_code": "APPROVAL_REQUIRED_OR_INVALID",
            "message": f"Write operation blocked: {reason}",
        }

    device = session.get(Device, device_id)
    if device is None:
        return {
            "ok": False,
            "error_code": "DEVICE_NOT_FOUND",
            "message": f"Device '{device_id}' does not exist.",
        }

    if severity not in {"low", "medium", "high", "critical"}:
        return {
            "ok": False,
            "error_code": "INVALID_SEVERITY",
            "message": f"Invalid severity '{severity}'. Must be low/medium/high/critical.",
        }

    order = WorkOrder(
        device_id=device_id,
        fault_code=fault_code,
        severity=severity,
        title=title,
        diagnosis_summary=diagnosis_summary,
        action_taken="",
        spare_parts_json=spare_parts,
        status="open",
        created_by="agent_hitl",
    )
    session.add(order)
    session.commit()
    session.refresh(order)

    return {
        "ok": True,
        "work_order": {
            "id": order.id,
            "device_id": order.device_id,
            "fault_code": order.fault_code,
            "severity": order.severity,
            "title": order.title,
            "status": order.status,
            "created_by": order.created_by,
            "spare_parts": order.spare_parts_json,
            "created_at": _iso(order.created_at),
        },
    }

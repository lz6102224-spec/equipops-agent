"""Deterministic output validators guarding against citation & numeric hallucinations."""

import re
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from backend.app.schemas.protocol import DiagnosisReport

_CITE_RE = re.compile(r"\[(\d+)\]")
_METRIC_NUM_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(°C|℃|m³/h|mm/s|bar)", re.IGNORECASE
)

_UNIT_TO_CANONICAL = {
    "°c": "°c",
    "℃": "°c",
    "m³/h": "m³/h",
    "mm/s": "mm/s",
    "bar": "bar",
}


class ValidationResult(BaseModel):
    ok: bool
    errors: list[str] = Field(default_factory=list)


def _collect_allowed_ranges_by_unit(
    telemetry_result: dict[str, Any] | None,
) -> dict[str, list[tuple[float, float]]]:
    if not telemetry_result or not telemetry_result.get("ok"):
        return {}
    metrics = telemetry_result.get("metrics") or {}
    ranges: dict[str, list[tuple[float, float]]] = {}
    for m in metrics.values():
        unit = _UNIT_TO_CANONICAL.get(str(m.get("unit", "")).strip().lower())
        if not unit:
            continue
        vals = [
            float(v)
            for v in (
                m.get("min"),
                m.get("max"),
                m.get("latest"),
                m.get("threshold_low"),
                m.get("threshold_high"),
            )
            if v is not None
        ]
        if vals:
            low = min(vals)
            high = max(vals)
            # Allow a small margin for rounding or minor tolerance
            margin = max(2.0, abs(high - low) * 0.15)
            ranges.setdefault(unit, []).append((low - margin, high + margin))
    return ranges


def validate_diagnosis_report(
    report_dict: dict[str, Any],
    rag_citations: list[dict[str, Any]],
    telemetry_result: dict[str, Any] | None = None,
) -> ValidationResult:
    """Validate DiagnosisReport schema, citation ID existence, and numeric bounds."""
    errors: list[str] = []

    try:
        report = DiagnosisReport.model_validate(report_dict)
    except ValidationError as exc:
        return ValidationResult(
            ok=False,
            errors=[f"Pydantic schema validation failed: {exc.errors()[:3]}"],
        )

    max_cite_id = len(rag_citations)

    # 1. Collect all bracketed citation references and structured citation IDs
    texts_to_scan = [report.summary] + list(report.troubleshooting_steps)
    for rc in report.root_causes:
        texts_to_scan.extend(rc.evidence)

    found_ids: set[int] = set(report.citations_used)
    for rc in report.root_causes:
        found_ids.update(rc.citation_ids)
    for text in texts_to_scan:
        for match in _CITE_RE.findall(text or ""):
            found_ids.add(int(match))

    if max_cite_id == 0:
        if found_ids:
            errors.append(
                f"Report cites IDs {sorted(found_ids)} but no manual citations were retrieved."
            )
    else:
        invalid_ids = sorted(cid for cid in found_ids if cid < 1 or cid > max_cite_id)
        if invalid_ids:
            errors.append(
                f"Citation IDs {invalid_ids} out of valid range [1..{max_cite_id}]."
            )
        if not found_ids:
            errors.append(
                f"Report must include at least one valid citation in [1..{max_cite_id}]."
            )

    # 2. Check numeric values tagged with physical units against telemetry ranges
    allowed_ranges = _collect_allowed_ranges_by_unit(telemetry_result)
    if allowed_ranges:
        # Scan only summary + evidence lines (skip troubleshooting text citing manual thresholds like 82°C)
        numeric_texts = [report.summary]
        for rc in report.root_causes:
            numeric_texts.extend(rc.evidence)

        for text in numeric_texts:
            for num_str, raw_unit in _METRIC_NUM_RE.findall(text or ""):
                unit = _UNIT_TO_CANONICAL.get(raw_unit.lower())
                if not unit or unit not in allowed_ranges:
                    continue
                val = float(num_str)
                if not any(lo <= val <= hi for lo, hi in allowed_ranges[unit]):
                    errors.append(
                        f"Numeric claim {val}{raw_unit} is outside retrieved telemetry bounds {allowed_ranges[unit]}."
                    )

    return ValidationResult(ok=len(errors) == 0, errors=errors)

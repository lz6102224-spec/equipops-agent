"""Comprehensive tests for EquipOps-Agent Milestone 1 foundation.

Covers:
- Schema creation & deterministic seeding (devices, BOM, telemetry, work orders, spare parts, alerts)
- All 6 predefined fault injection scenarios
- All 5 device_ops MCP service functions
- Hard HMAC approval_token enforcement (missing / invalid / tampered / expired / valid)
- ManualRagService sample_fallback mode, doc_id filtering, and BboxLocator sidecar cache
- Unified Pydantic v2 SSE & DiagnosisReport protocol schemas
"""

from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from backend.app.core.security import create_approval_token
from backend.app.db.models import (
    AlertEvent,
    BomComponent,
    Device,
    SensorTelemetry,
    SparePart,
    WorkOrder,
)
from backend.app.db.session import get_engine
from backend.app.schemas.protocol import (
    AnswerDeltaEvent,
    ApprovalRequiredEvent,
    Citation,
    CitationMapEvent,
    DiagnosisReport,
    DoneEvent,
    ErrorEvent,
    NodeStatusEvent,
    RootCauseItem,
    TelemetrySeriesPayload,
    ToolCallEvent,
    ToolResultEvent,
    UiChartEvent,
)
from mcp_servers.device_ops import service as ops_service
from mcp_servers.manual_rag.bbox_locator import BboxLocator
from mcp_servers.manual_rag.service import ManualRagService, _format_rerank_passage
from scripts.fault_scenarios import FAULT_SCENARIOS, inject_fault_scenario
from scripts.seed_data import seed_database


@pytest.fixture()
def seeded_db_url(tmp_path: Path) -> str:
    db_path = tmp_path / "test_equipops.db"
    url = f"sqlite:///{db_path.as_posix()}"
    seed_database(database_url=url, reset=True)
    return url


@pytest.fixture()
def db_session(seeded_db_url: str):
    engine = get_engine(seeded_db_url)
    with Session(engine) as session:
        yield session
    engine.dispose()


def test_seed_database_counts_and_idempotency(seeded_db_url: str) -> None:
    # Re-run without reset to verify idempotency
    summary = seed_database(database_url=seeded_db_url, reset=False)

    assert summary["devices"] == 12
    assert summary["spare_parts"] == 12
    assert summary["bom_components"] >= 19
    assert summary["work_orders"] == 8
    assert summary["alert_events"] == 6
    assert summary["sensor_telemetry"] > 400


@pytest.mark.parametrize("scenario_key", list(FAULT_SCENARIOS.keys()))
def test_inject_all_six_fault_scenarios(db_session: Session, scenario_key: str) -> None:
    result = inject_fault_scenario(db_session, scenario_key)

    assert result["scenario_key"] == scenario_key
    assert result["inserted_telemetry_points"] >= 8

    device = db_session.get(Device, result["device_id"])
    assert device is not None
    assert device.status == result["device_status"]

    alert = db_session.get(AlertEvent, result["alert_id"])
    assert alert is not None
    assert alert.status == "active"


def test_get_device_profile_and_nested_bom(db_session: Session) -> None:
    res = ops_service.get_device_profile(db_session, "INV-G120-01")
    assert res["ok"] is True
    assert res["device"]["doc_id"] == "g120"
    assert res["bom_count"] == 4
    # Nested children under root assemblies
    assert len(res["bom_tree"]) == 2
    assert all(len(root["children"]) == 1 for root in res["bom_tree"])

    missing = ops_service.get_device_profile(db_session, "NO-SUCH-DEVICE")
    assert missing["ok"] is False
    assert missing["error_code"] == "DEVICE_NOT_FOUND"


def test_query_telemetry_breaches_and_ui_chart(db_session: Session) -> None:
    res = ops_service.query_telemetry(db_session, "INV-G120-01", metric_name="motor_temp_c", hours=24)
    assert res["ok"] is True
    assert "motor_temp_c" in res["metrics"]
    assert res["metrics"]["motor_temp_c"]["has_breach"] is True
    assert len(res["breaches"]) == 1
    assert res["breaches"][0]["peak_value"] > 115.0

    chart = res["ui_chart"]
    assert chart["device_id"] == "INV-G120-01"
    assert len(chart["series"]) == 1
    series = chart["series"][0]
    assert len(series["timestamps"]) == len(series["values"])
    assert series["threshold_high"] == 115.0


def test_get_recent_workorders_ordered(db_session: Session) -> None:
    res = ops_service.get_recent_workorders(db_session, "SRV-V90-01", limit=5)
    assert res["ok"] is True
    assert res["count"] >= 1
    assert res["work_orders"][0]["fault_code"] == "F52984"


def test_check_spare_parts_detects_stockout(db_session: Session) -> None:
    out_res = ops_service.check_spare_parts(db_session, "SEAL-RSY-65")
    assert out_res["ok"] is True
    assert out_res["count"] == 1
    part = out_res["parts"][0]
    assert part["stock_qty"] == 0
    assert part["is_out_of_stock"] is True
    assert part["below_safety_stock"] is True
    assert part["lead_time_days"] == 10

    fan_res = ops_service.check_spare_parts(db_session, "风扇")
    assert fan_res["ok"] is True
    assert fan_res["count"] >= 2
    assert all(not p["is_out_of_stock"] for p in fan_res["parts"])


def test_create_maintenance_order_enforces_hitl_token(db_session: Session) -> None:
    before_count = db_session.query(WorkOrder).count()
    secret = "unit-test-secret"
    params = {
        "device_id": "INV-G120-01",
        "fault_code": "F07011",
        "severity": "critical",
        "title": "更换 G120 功率单元散热风扇并清理风道",
        "diagnosis_summary": "依据遥测绕组温度飙升至132°C及手册F07011/A05000诊断。",
        "spare_parts": [{"part_code": "FAN-G120-PM240", "qty": 1}],
    }

    # 1. Missing token rejected
    r_missing = ops_service.create_maintenance_order(
        db_session,
        thread_id="t-1",
        approval_token="",
        secret=secret,
        **params,
    )
    assert r_missing["ok"] is False
    assert r_missing["error_code"] == "APPROVAL_REQUIRED_OR_INVALID"

    # 2. Invalid/forged token rejected
    r_forged = ops_service.create_maintenance_order(
        db_session,
        thread_id="t-1",
        approval_token="fake.payload",
        secret=secret,
        **params,
    )
    assert r_forged["ok"] is False
    assert r_forged["error_code"] == "APPROVAL_REQUIRED_OR_INVALID"

    # 3. Valid token but tampered parameters rejected
    valid_token = create_approval_token(
        thread_id="t-1",
        device_id=params["device_id"],
        action_type="create_maintenance_order",
        params=params,
        secret=secret,
        ttl_seconds=600,
    )
    tampered_params = dict(params, spare_parts=[{"part_code": "FAN-G120-PM240", "qty": 99}])
    r_tampered = ops_service.create_maintenance_order(
        db_session,
        thread_id="t-1",
        approval_token=valid_token,
        secret=secret,
        **tampered_params,
    )
    assert r_tampered["ok"] is False
    assert "do not match" in r_tampered["message"]

    # 4. Expired token rejected
    expired_token = create_approval_token(
        thread_id="t-1",
        device_id=params["device_id"],
        action_type="create_maintenance_order",
        params=params,
        secret=secret,
        ttl_seconds=-10,
    )
    r_expired = ops_service.create_maintenance_order(
        db_session,
        thread_id="t-1",
        approval_token=expired_token,
        secret=secret,
        **params,
    )
    assert r_expired["ok"] is False
    assert "expired" in r_expired["message"]

    # Confirm NONE of the rejected attempts wrote to work_orders
    assert db_session.query(WorkOrder).count() == before_count

    # 5. Valid token succeeds and persists row
    r_ok = ops_service.create_maintenance_order(
        db_session,
        thread_id="t-1",
        approval_token=valid_token,
        secret=secret,
        **params,
    )
    assert r_ok["ok"] is True
    assert r_ok["work_order"]["created_by"] == "agent_hitl"
    assert r_ok["work_order"]["status"] == "open"
    assert db_session.query(WorkOrder).count() == before_count + 1


def test_manual_rag_sample_fallback_and_doc_filtering(tmp_path: Path) -> None:
    cache_db = tmp_path / "chunk_bboxes.db"
    svc = ManualRagService(rag_repo_path=None, bbox_cache_db=cache_db)
    assert svc.mode == "sample_fallback"

    # doc_id pre-filtering isolates g120 vs v90
    g120_res = svc.search_manual("电机过温 风扇", doc_id="g120", top_k=3)
    assert g120_res["ok"] is True
    assert g120_res["count"] >= 1
    assert all(h["doc_id"] == "g120" for h in g120_res["hits"])
    for hit in g120_res["hits"]:
        for box in hit["norm_bboxes"]:
            assert len(box) == 4
            assert all(0.0 <= coord <= 1.0 for coord in box)

    # Fault code lookup
    fc_g120 = svc.get_fault_code_spec("F07011", doc_id="g120")
    assert fc_g120["found"] is True
    assert fc_g120["specs"][0]["page_num"] == 612

    fc_wrong_doc = svc.get_fault_code_spec("F07011", doc_id="v90")
    assert fc_wrong_doc["found"] is False

    # Sample mode zero-dependency check for sv660n.sample
    sample_res = svc.get_fault_code_spec("AL.21", doc_id="sv660n.sample")
    assert sample_res["found"] is True
    assert sample_res["specs"][0]["doc_id"] == "sv660n.sample"


def test_bbox_locator_cache_roundtrip(tmp_path: Path) -> None:
    cache_db = tmp_path / "cache" / "chunk_bboxes.db"
    locator = BboxLocator(pdf_dirs=[], cache_db_path=cache_db)

    assert locator.read_cache("g120", 612, "F07011 电机过温") is None
    locator.write_cache("g120", 612, "F07011 电机过温", [[0.1, 0.2, 0.9, 0.4]], matched_page=615)
    assert locator.read_cache("g120", 612, "F07011 电机过温") == [[0.1, 0.2, 0.9, 0.4]]
    assert locator.read_cache_entry("g120", 612, "F07011 电机过温") == (
        615,
        [[0.1, 0.2, 0.9, 0.4]],
    )
    # Missing PDF gracefully returns (page_start, []) without crashing
    assert locator.locate_with_page("nonexistent", 1, "some text", page_end=3) == (1, [])
    assert locator.locate("nonexistent", 1, "some text") == []


def test_protocol_schemas_and_sse_serialization() -> None:
    citation = Citation(
        citation_id=1,
        doc_id="g120",
        doc_name="SINAMICS G120",
        section="4.2 故障和报警列表",
        page_num=612,
        norm_bboxes=[[0.09, 0.24, 0.89, 0.44]],
        snippet="F07011 电机过温",
        score=0.92,
    )
    report = DiagnosisReport(
        device_id="INV-G120-01",
        fault_code="F07011",
        severity="critical",
        summary="冷却风扇故障引发电机过温 [1]",
        root_causes=[
            RootCauseItem(
                rank=1,
                cause="功率单元散热风扇失效",
                confidence=0.88,
                evidence=["绕组温度升至132.1°C"],
                citation_ids=[1],
            )
        ],
        troubleshooting_steps=["检查散热风扇运行状态"],
        citations_used=[1],
    )
    assert report.citations_used == [1]

    events = [
        NodeStatusEvent(node="router", label="意图识别", status="completed"),
        ToolCallEvent(call_id="c1", tool_name="query_telemetry", args={"device_id": "INV-G120-01"}),
        ToolResultEvent(call_id="c1", tool_name="query_telemetry", duration_ms=18.5, summary="检测到过温越限"),
        UiChartEvent(
            title="温度曲线",
            device_id="INV-G120-01",
            series=[TelemetrySeriesPayload(metric_name="motor_temp_c", metric_label="温度", unit="°C")],
        ),
        CitationMapEvent(citations=[citation]),
        AnswerDeltaEvent(content="诊断结果..."),
        ApprovalRequiredEvent(
            thread_id="t1", approval_token="tok", action_type="create_maintenance_order", params={}
        ),
        DoneEvent(thread_id="t1", ttft_ms=320.0, total_ms=1450.0, token_usage={"prompt": 500, "completion": 200}),
        ErrorEvent(code="TOOL_TIMEOUT", message="Timeout", recoverable=True),
    ]
    for ev in events:
        wire = ev.to_sse()
        assert wire.startswith(f"event: {ev.event}\ndata: ")
        assert wire.endswith("\n\n")


async def test_mcp_servers_register_expected_tools() -> None:
    from mcp_servers.device_ops.server import mcp as device_ops_mcp
    from mcp_servers.manual_rag.server import mcp as manual_rag_mcp

    ops_tools = {t.name for t in await device_ops_mcp.list_tools()}
    assert ops_tools == {
        "get_device_profile",
        "query_telemetry",
        "get_recent_workorders",
        "check_spare_parts",
        "create_maintenance_order",
    }

    rag_tools = {t.name for t in await manual_rag_mcp.list_tools()}
    assert rag_tools == {
        "search_manual",
        "get_fault_code_spec",
    }


def test_full_rag_title_aware_rerank_helper(tmp_path: Path) -> None:
    # 1. Prepends section header when missing from passage prefix
    prefixed = _format_rerank_passage("9.7 低频振动抑制", "formula noise... p29035")
    assert prefixed.startswith("9.7 低频振动抑制\nformula noise... p29035")

    # 2. Does not duplicate section header when already at the start
    no_dup = _format_rerank_passage("9.7 低频振动抑制", "9.7 低频振动抑制\n正文内容")
    assert no_dup.count("9.7 低频振动抑制") == 1

    # 3. Respects max_chars=600 (preserves content beyond 400 chars)
    long_text = "A" * 450 + "TAIL_MARKER" + "B" * 300
    truncated = _format_rerank_passage("9.7 低频振动抑制", long_text, max_chars=600)
    assert len(truncated) == 600
    assert "TAIL_MARKER" in truncated

    # 4. End-to-end _rerank_full_rag uses expanded query + section-prefixed passages
    recorded: dict[str, object] = {}

    class _FakeReranker:
        def predict(self, pairs: list[tuple[str, str]], batch_size: int = 8) -> list[float]:
            recorded["pairs"] = pairs
            recorded["batch_size"] = batch_size
            return [0.91 if "9.7 低频振动抑制" in doc else 0.42 for _, doc in pairs]

    class _FakeRetriever:
        def __init__(self) -> None:
            self.reranker = _FakeReranker()
            self.children = [
                {"parent_id": 1, "section": "7.6 扭矩控制（T）", "text": "模拟量输入偏移量调整"},
                {"parent_id": 2, "section": "9.7 低频振动抑制", "text": "× fsp) p29035 p31585 抑制低频振动"},
            ]
            self.parents = {
                1: {"section": "7.6 扭矩控制（T）"},
                2: {"section": "9.7 低频振动抑制"},
            }

    svc = ManualRagService(rag_repo_path=None, bbox_cache_db=tmp_path / "chunk_bboxes.db")
    svc._retriever = _FakeRetriever()
    expanded_q = "电机低速转的时候有振动，调哪个参数能压下去 低频 振动抑制"
    ranked = svc._rerank_full_rag(
        query="电机低速转的时候有振动，调哪个参数能压下去",
        candidates=[(0, 0.015), (1, 0.032)],
        top_n=2,
        rerank_query=expanded_q,
    )

    assert recorded["batch_size"] == 8
    pairs = recorded["pairs"]
    assert isinstance(pairs, list)
    assert all(q == expanded_q for q, _ in pairs)
    assert pairs[0][1].startswith("7.6 扭矩控制（T）\n")
    assert pairs[1][1].startswith("9.7 低频振动抑制\n")
    assert ranked == [(1, 0.91), (0, 0.42)]

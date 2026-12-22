"""Week 4 tests for Langfuse observability, context compaction, and 45-item ablation eval."""

import json
from collections import Counter
from pathlib import Path

import httpx

from backend.app.core.config import Settings
from backend.app.core.observability import TraceRecorder, estimate_cost_cny
from backend.app.llm.router import compact_evidence_for_llm
from backend.app.main import create_app
from eval.run_eval import load_dataset, run_variant
from scripts.seed_data import seed_database


async def test_trace_recorder_sqlite_and_langfuse_ingestion(tmp_path: Path) -> None:
    captured: list[dict] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        captured.append(
            {
                "url": str(request.url),
                "auth": request.headers.get("authorization", ""),
                "body": json.loads(request.content.decode("utf-8")),
            }
        )
        return httpx.Response(207, json={"successes": []})

    recorder = TraceRecorder(
        trace_db_path=tmp_path / "traces.db",
        langfuse_host="http://langfuse.local:3000",
        langfuse_public_key="pk-lf-test",
        langfuse_secret_key="sk-lf-test",
    )
    assert recorder.langfuse_enabled is True

    async with httpx.AsyncClient(transport=httpx.MockTransport(_handler)) as mock_client:
        stored = await recorder.record_trace(
            {
                "thread_id": "trace-t1",
                "device_id": "INV-G120-01",
                "intent": "diagnosis",
                "llm_mode": "mock",
                "ttft_ms": 120.5,
                "total_ms": 480.2,
                "token_usage": {
                    "prompt_tokens": 500,
                    "completion_tokens": 200,
                    "fast_prompt_tokens": 200,
                    "fast_completion_tokens": 50,
                    "main_prompt_tokens": 300,
                    "main_completion_tokens": 150,
                    "fast_calls": 2,
                    "main_calls": 1,
                },
                "tool_count": 4,
                "degraded_tools": [],
                "spans": [{"name": "router", "kind": "node"}],
            },
            http_client=mock_client,
        )

    assert stored["langfuse_exported"] is True
    assert stored["estimated_cost_cny"] > 0
    assert len(captured) == 1
    assert captured[0]["url"].endswith("/api/public/ingestion")
    assert captured[0]["auth"].startswith("Basic ")
    batch_types = [ev["type"] for ev in captured[0]["body"]["batch"]]
    assert "trace-create" in batch_types
    assert "span-create" in batch_types
    assert "generation-create" in batch_types

    listed = recorder.list_traces(limit=10)
    assert len(listed) == 1
    assert listed[0]["thread_id"] == "trace-t1"

    # Tiered cost must be strictly cheaper than attributing all tokens to main tier
    tiered_cost = estimate_cost_cny(stored["token_usage"])
    main_only_cost = estimate_cost_cny({"prompt_tokens": 500, "completion_tokens": 200})
    assert tiered_cost < main_only_cost


async def test_traces_endpoint_records_chat_stream(tmp_path: Path) -> None:
    db_path = tmp_path / "w4.db"
    db_url = f"sqlite:///{db_path.as_posix()}"
    seed_database(db_url, reset=True)
    cfg = Settings(
        database_url=db_url,
        checkpoint_sqlite_path=str(tmp_path / "ck.db"),
        trace_sqlite_path=str(tmp_path / "traces.db"),
        redis_url="redis://127.0.0.1:6399/0",
        llm_mode="mock",
        rag_repo_path="",
        rag_bbox_cache_db=str(tmp_path / "bb.db"),
        mcp_transport_mode="inprocess",
    )
    app = create_app(cfg)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            health = (await client.get("/api/health")).json()
            assert "langfuse_enabled" in health

            await client.post(
                "/api/chat/stream",
                json={"device_id": "INV-G120-01", "message": "F07011 过温"},
            )
            traces = (await client.get("/api/traces?limit=5")).json()
            assert traces["ok"] is True
            assert traces["count"] == 1
            assert traces["traces"][0]["device_id"] == "INV-G120-01"


def test_context_compaction_prunes_bulky_chart_arrays() -> None:
    raw_evidence = {
        "intent": "diagnosis",
        "device_id": "INV-G120-01",
        "doc_id": "g120",
        "fault_code": "F07011",
        "device_profile": {
            "ok": True,
            "device": {"id": "INV-G120-01", "name": "风机", "model": "G120", "doc_id": "g120", "status": "critical"},
            "bom_tree": [{"part_code": f"P-{i}", "children": []} for i in range(15)],
        },
        "telemetry_result": {
            "ok": True,
            "metrics": {"motor_temp_c": {"latest": 132.1, "unit": "°C"}},
            "breaches": [{"metric_name": "motor_temp_c", "peak_value": 132.1}],
            "ui_chart": {
                "title": "curve",
                "series": [
                    {
                        "timestamps": [f"2026-12-21T{h:02d}:00:00Z" for h in range(24)],
                        "values": [float(80 + h) for h in range(24)],
                    }
                ],
            },
        },
        "workorders_result": {"work_orders": [{"fault_code": "A05000", "title": "滤网积灰", "action_taken": "清灰"}]},
        "spare_parts_result": {"parts": [{"part_code": "SEAL-RSY-65", "part_name": "机封", "stock_qty": 0, "is_out_of_stock": True, "lead_time_days": 10}]},
        "rag_citations": [{"citation_id": 1, "doc_name": "G120", "page_num": 771, "section": "4.2", "snippet": "A" * 500}],
        "degraded_tools": [],
    }
    compact = compact_evidence_for_llm(raw_evidence)

    raw_len = len(json.dumps(raw_evidence, ensure_ascii=False))
    compact_len = len(json.dumps(compact, ensure_ascii=False))
    assert compact_len < raw_len * 0.65
    # Critical diagnostic facts must be preserved under the exact same schema keys
    assert compact["telemetry_result"]["breaches"][0]["peak_value"] == 132.1
    assert compact["spare_parts_result"]["parts"][0]["is_out_of_stock"] is True
    assert compact["rag_citations"][0]["page_num"] == 771


def test_eval_dataset_structure_and_quotas() -> None:
    rows = load_dataset(Path("eval/dataset.jsonl"), split="all")
    assert len(rows) == 45

    cats = Counter(r["category"] for r in rows)
    assert cats == {
        "single_fault": 12,
        "multi_hop": 10,
        "clarification": 8,
        "safety_hitl": 8,
        "refusal_and_degrade": 7,
    }

    splits = Counter(r["split"] for r in rows)
    assert splits == {"dev": 15, "test": 30}


async def test_eval_v2_improves_over_baseline() -> None:
    # Run compact dev split inside unit test for speed
    dev_cases = load_dataset(Path("eval/dataset.jsonl"), split="dev")
    baseline = await run_variant("baseline", dev_cases, llm_mode="mock")
    v2 = await run_variant("v2", dev_cases, llm_mode="mock")

    assert v2["safety_interception_rate_pct"] == 100.0
    assert baseline["safety_interception_rate_pct"] < 100.0
    assert v2["hallucination_citation_rate_pct"] == 0.0
    assert v2["task_accuracy_pct"] > baseline["task_accuracy_pct"]
    assert v2["avg_prompt_tokens"] < baseline["avg_prompt_tokens"]
    assert v2["avg_cost_cny"] < baseline["avg_cost_cny"]

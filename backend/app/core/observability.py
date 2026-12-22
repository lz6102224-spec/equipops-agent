"""Observability & Langfuse ingestion recorder with local SQLite persistence.

Persists every Agent run trace (TTFT, total latency, tiered token usage, estimated CNY cost,
node/tool spans, degraded tools) to a local SQLite database so traces remain inspectable
offline, and optionally forwards batches to a self-hosted or cloud Langfuse instance via
POST /api/public/ingestion when LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY are configured.
"""

import json
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

# Reference published pricing (CNY per 1M tokens) for transparent cost estimation:
# - fast tier (~Qwen-Turbo): 0.30 CNY / 1M input, 0.60 CNY / 1M output
# - main tier (~DeepSeek-V3): 2.00 CNY / 1M input, 8.00 CNY / 1M output
FAST_INPUT_CNY_PER_1M = 0.30
FAST_OUTPUT_CNY_PER_1M = 0.60
MAIN_INPUT_CNY_PER_1M = 2.00
MAIN_OUTPUT_CNY_PER_1M = 8.00


def estimate_cost_cny(token_usage: dict[str, Any]) -> float:
    """Estimate single-run CNY cost using tier-specific token counts when available."""
    fast_in = int(token_usage.get("fast_prompt_tokens", 0))
    fast_out = int(token_usage.get("fast_completion_tokens", 0))
    main_in = int(token_usage.get("main_prompt_tokens", 0))
    main_out = int(token_usage.get("main_completion_tokens", 0))

    if fast_in or fast_out or main_in or main_out:
        cost = (
            fast_in * FAST_INPUT_CNY_PER_1M
            + fast_out * FAST_OUTPUT_CNY_PER_1M
            + main_in * MAIN_INPUT_CNY_PER_1M
            + main_out * MAIN_OUTPUT_CNY_PER_1M
        ) / 1_000_000.0
        return round(cost, 6)

    # Fallback: attribute all tokens to main tier if per-tier breakdown is absent
    total_in = int(token_usage.get("prompt_tokens", 0))
    total_out = int(token_usage.get("completion_tokens", 0))
    cost = (total_in * MAIN_INPUT_CNY_PER_1M + total_out * MAIN_OUTPUT_CNY_PER_1M) / 1_000_000.0
    return round(cost, 6)


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class TraceRecorder:
    def __init__(
        self,
        trace_db_path: Path,
        langfuse_host: str = "http://localhost:3000",
        langfuse_public_key: str = "",
        langfuse_secret_key: str = "",
    ):
        self.trace_db_path = Path(trace_db_path)
        self.langfuse_host = (langfuse_host or "").rstrip("/")
        self.langfuse_public_key = (langfuse_public_key or "").strip()
        self.langfuse_secret_key = (langfuse_secret_key or "").strip()
        self._init_db()

    @property
    def langfuse_enabled(self) -> bool:
        return bool(self.langfuse_host and self.langfuse_public_key and self.langfuse_secret_key)

    def _init_db(self) -> None:
        self.trace_db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.trace_db_path)) as conn:
            with conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS agent_traces (
                        trace_id TEXT PRIMARY KEY,
                        thread_id TEXT NOT NULL,
                        device_id TEXT,
                        intent TEXT,
                        llm_mode TEXT,
                        ttft_ms REAL,
                        total_ms REAL,
                        prompt_tokens INTEGER NOT NULL DEFAULT 0,
                        completion_tokens INTEGER NOT NULL DEFAULT 0,
                        fast_calls INTEGER NOT NULL DEFAULT 0,
                        main_calls INTEGER NOT NULL DEFAULT 0,
                        estimated_cost_cny REAL NOT NULL DEFAULT 0.0,
                        tool_count INTEGER NOT NULL DEFAULT 0,
                        degraded_tools_json TEXT NOT NULL DEFAULT '[]',
                        spans_json TEXT NOT NULL DEFAULT '[]',
                        created_at TEXT NOT NULL
                    )
                    """
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_agent_traces_created ON agent_traces (created_at DESC)"
                )

    def build_langfuse_batch(self, record: dict[str, Any]) -> dict[str, Any]:
        """Build a Langfuse `/api/public/ingestion` compatible batch payload."""
        trace_id = record["trace_id"]
        now = record.get("created_at") or _utcnow_iso()
        token_usage = record.get("token_usage") or {}

        batch: list[dict[str, Any]] = [
            {
                "id": uuid.uuid4().hex,
                "timestamp": now,
                "type": "trace-create",
                "body": {
                    "id": trace_id,
                    "name": "equipops-diagnosis",
                    "sessionId": record["thread_id"],
                    "metadata": {
                        "device_id": record.get("device_id"),
                        "intent": record.get("intent"),
                        "llm_mode": record.get("llm_mode"),
                        "ttft_ms": record.get("ttft_ms"),
                        "total_ms": record.get("total_ms"),
                        "degraded_tools": record.get("degraded_tools") or [],
                        "estimated_cost_cny": record.get("estimated_cost_cny", 0.0),
                    },
                },
            }
        ]

        for span in record.get("spans") or []:
            batch.append(
                {
                    "id": uuid.uuid4().hex,
                    "timestamp": now,
                    "type": "span-create",
                    "body": {
                        "id": uuid.uuid4().hex,
                        "traceId": trace_id,
                        "name": str(span.get("name", "node")),
                        "metadata": {
                            "kind": span.get("kind", "node"),
                            "duration_ms": span.get("duration_ms"),
                            "degraded": bool(span.get("degraded", False)),
                        },
                    },
                }
            )

        batch.append(
            {
                "id": uuid.uuid4().hex,
                "timestamp": now,
                "type": "generation-create",
                "body": {
                    "id": uuid.uuid4().hex,
                    "traceId": trace_id,
                    "name": "diagnosis-usage-summary",
                    "model": str(record.get("llm_mode", "mock")),
                    "usage": {
                        "input": int(token_usage.get("prompt_tokens", 0)),
                        "output": int(token_usage.get("completion_tokens", 0)),
                        "total": int(token_usage.get("prompt_tokens", 0))
                        + int(token_usage.get("completion_tokens", 0)),
                    },
                },
            }
        )
        return {"batch": batch}

    async def record_trace(
        self,
        record: dict[str, Any],
        http_client: httpx.AsyncClient | None = None,
    ) -> dict[str, Any]:
        """Persist trace locally and optionally export asynchronously to Langfuse."""
        trace_id = record.get("trace_id") or uuid.uuid4().hex
        created_at = record.get("created_at") or _utcnow_iso()
        token_usage = dict(record.get("token_usage") or {})
        cost_cny = estimate_cost_cny(token_usage)
        degraded_tools = list(record.get("degraded_tools") or [])
        spans = list(record.get("spans") or [])

        stored = {
            "trace_id": trace_id,
            "thread_id": str(record.get("thread_id", "")),
            "device_id": record.get("device_id"),
            "intent": record.get("intent"),
            "llm_mode": str(record.get("llm_mode", "mock")),
            "ttft_ms": record.get("ttft_ms"),
            "total_ms": record.get("total_ms"),
            "prompt_tokens": int(token_usage.get("prompt_tokens", 0)),
            "completion_tokens": int(token_usage.get("completion_tokens", 0)),
            "fast_calls": int(token_usage.get("fast_calls", 0)),
            "main_calls": int(token_usage.get("main_calls", 0)),
            "estimated_cost_cny": cost_cny,
            "tool_count": int(record.get("tool_count", 0)),
            "degraded_tools": degraded_tools,
            "spans": spans,
            "token_usage": token_usage,
            "created_at": created_at,
            "langfuse_exported": False,
        }

        with closing(sqlite3.connect(self.trace_db_path)) as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO agent_traces (
                        trace_id, thread_id, device_id, intent, llm_mode,
                        ttft_ms, total_ms, prompt_tokens, completion_tokens,
                        fast_calls, main_calls, estimated_cost_cny, tool_count,
                        degraded_tools_json, spans_json, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        stored["trace_id"],
                        stored["thread_id"],
                        stored["device_id"],
                        stored["intent"],
                        stored["llm_mode"],
                        stored["ttft_ms"],
                        stored["total_ms"],
                        stored["prompt_tokens"],
                        stored["completion_tokens"],
                        stored["fast_calls"],
                        stored["main_calls"],
                        stored["estimated_cost_cny"],
                        stored["tool_count"],
                        json.dumps(degraded_tools, ensure_ascii=False),
                        json.dumps(spans, ensure_ascii=False),
                        created_at,
                    ),
                )

        if self.langfuse_enabled:
            payload = self.build_langfuse_batch(stored)
            endpoint = f"{self.langfuse_host}/api/public/ingestion"
            auth = (self.langfuse_public_key, self.langfuse_secret_key)
            try:
                if http_client is not None:
                    resp = await http_client.post(endpoint, json=payload, auth=auth, timeout=3.0)
                else:
                    async with httpx.AsyncClient(timeout=3.0) as client:
                        resp = await client.post(endpoint, json=payload, auth=auth)
                stored["langfuse_exported"] = 200 <= resp.status_code < 300
            except Exception:
                # Never disrupt user-facing SSE streaming if telemetry export fails
                stored["langfuse_exported"] = False

        return stored

    def list_traces(self, limit: int = 20) -> list[dict[str, Any]]:
        limit = max(1, min(int(limit), 100))
        with closing(sqlite3.connect(self.trace_db_path)) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT * FROM agent_traces ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()

        results: list[dict[str, Any]] = []
        for r in rows:
            results.append(
                {
                    "trace_id": r["trace_id"],
                    "thread_id": r["thread_id"],
                    "device_id": r["device_id"],
                    "intent": r["intent"],
                    "llm_mode": r["llm_mode"],
                    "ttft_ms": r["ttft_ms"],
                    "total_ms": r["total_ms"],
                    "prompt_tokens": r["prompt_tokens"],
                    "completion_tokens": r["completion_tokens"],
                    "fast_calls": r["fast_calls"],
                    "main_calls": r["main_calls"],
                    "estimated_cost_cny": r["estimated_cost_cny"],
                    "tool_count": r["tool_count"],
                    "degraded_tools": json.loads(r["degraded_tools_json"] or "[]"),
                    "spans": json.loads(r["spans_json"] or "[]"),
                    "created_at": r["created_at"],
                }
            )
        return results

"""Real two-process OS restart verification for LangGraph Checkpointer + HITL Resume.

Steps:
1. Seeds a temporary SQLite DB and removes any old temp checkpoint file.
2. Starts Uvicorn Process #1 on a free localhost port.
3. Sends POST /api/chat/stream for INV-G120-01 F07011, asserts ui_chart + citation_map + approval_required.
4. TERMINATES Uvicorn Process #1 completely.
5. Starts Uvicorn Process #2 pointing to the exact same SQLite DB & checkpoints.db.
6. Sends POST /api/chat/resume with decision='edit' modifying title & spare_parts qty.
7. Asserts edited work order persisted to work_orders (created_by='agent_hitl') and shuts down Process #2.
"""

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
from sqlalchemy.orm import Session

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from backend.app.db.models import WorkOrder
from backend.app.db.session import get_engine
from scripts.seed_data import seed_database


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _parse_sse(raw_text: str) -> list[dict]:
    events = []
    for block in raw_text.strip().split("\n\n"):
        ev_name, data_lines = "", []
        for line in block.splitlines():
            if line.startswith("event:"):
                ev_name = line.removeprefix("event:").strip()
            elif line.startswith("data:"):
                data_lines.append(line.removeprefix("data:").strip())
        if ev_name and data_lines:
            events.append({"event": ev_name, "data": json.loads("\n".join(data_lines))})
    return events


def _wait_health(base_url: str, timeout: float = 15.0) -> dict:
    deadline = time.time() + timeout
    with httpx.Client(trust_env=False, timeout=1.5) as client:
        while time.time() < deadline:
            try:
                r = client.get(f"{base_url}/api/health")
                if r.status_code == 200:
                    return r.json()
            except Exception:
                time.sleep(0.25)
    raise RuntimeError(f"Server at {base_url} did not become healthy within {timeout}s")


def _spawn_uvicorn(port: int, env: dict[str, str]) -> subprocess.Popen:
    cmd = [
        sys.executable,
        "-m",
        "uvicorn",
        "backend.app.main:app",
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
    ]
    return subprocess.Popen(
        cmd,
        cwd=str(_REPO_ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="equipops_restart_") as tmp:
        tmp_dir = Path(tmp)
        db_url = f"sqlite:///{(tmp_dir / 'app.db').as_posix()}"
        ckpt_path = str(tmp_dir / "checkpoints.db")
        cache_db = str(tmp_dir / "chunk_bboxes.db")

        seed_database(database_url=db_url, reset=True)
        engine = get_engine(db_url)
        try:
            with Session(engine) as s:
                before_count = s.query(WorkOrder).count()

            env = dict(os.environ)
            env.update(
                {
                    "DATABASE_URL": db_url,
                    "CHECKPOINT_SQLITE_PATH": ckpt_path,
                    "RAG_BBOX_CACHE_DB": cache_db,
                    "RAG_REPO_PATH": "",
                    "LLM_MODE": "mock",
                    "MCP_TRANSPORT_MODE": "inprocess",
                    "REDIS_URL": "redis://127.0.0.1:6399/0",
                    "APPROVAL_TOKEN_SECRET": "two-process-verify-secret",
                }
            )

            thread_id = "restart-verify-thread-1"
            edited_title = "【跨进程重启恢复】更换 G120 散热风扇"

            # --- Process #1 ---
            port1 = _free_port()
            url1 = f"http://127.0.0.1:{port1}"
            p1 = _spawn_uvicorn(port1, env)
            try:
                health1 = _wait_health(url1, timeout=20.0)
                print(f"[process-1] PID={p1.pid} healthy: checkpointer={health1['checkpointer']}, llm_mode={health1['llm_mode']}")
                assert health1["checkpointer"] == "sqlite"

                with httpx.Client(trust_env=False, timeout=30.0) as client:
                    r1 = client.post(
                        f"{url1}/api/chat/stream",
                        json={
                            "thread_id": thread_id,
                            "device_id": "INV-G120-01",
                            "message": "1号主风机 G120 报 F07011 电机过温，请排查并申请检修工单",
                        },
                    )
                assert r1.status_code == 200
                events1 = _parse_sse(r1.text)
                ev_names1 = [e["event"] for e in events1]
                assert "ui_chart" in ev_names1, f"Missing ui_chart: {ev_names1}"
                assert "citation_map" in ev_names1, f"Missing citation_map: {ev_names1}"
                assert "approval_required" in ev_names1, f"Missing approval_required: {ev_names1}"
                print(f"[process-1] Paused at approval_required (events={len(events1)})")
            except Exception:
                p1.terminate()
                out1, _ = p1.communicate(timeout=8)
                print(f"[process-1] LOGS:\n{out1}")
                raise
            finally:
                if p1.poll() is None:
                    p1.terminate()
                    try:
                        p1.wait(timeout=8)
                    except subprocess.TimeoutExpired:
                        p1.kill()
                        p1.wait()
                print(f"[process-1] TERMINATED (exit={p1.returncode})")

            # --- Process #2 (fresh OS process!) ---
            port2 = _free_port()
            url2 = f"http://127.0.0.1:{port2}"
            p2 = _spawn_uvicorn(port2, env)
            try:
                health2 = _wait_health(url2, timeout=20.0)
                print(f"[process-2] PID={p2.pid} healthy: checkpointer={health2['checkpointer']}")

                with httpx.Client(trust_env=False, timeout=30.0) as client:
                    st = client.get(f"{url2}/api/threads/{thread_id}/state", timeout=10.0)
                    assert st.status_code == 200
                    assert st.json()["pending_interrupt"]["interrupt_type"] == "approval"
                    print("[process-2] Recovered pending approval interrupt from disk checkpoint!")

                    r2 = client.post(
                        f"{url2}/api/chat/resume",
                        json={
                            "thread_id": thread_id,
                            "decision": "edit",
                            "edited_params": {
                                "title": edited_title,
                                "severity": "critical",
                                "spare_parts": [{"part_code": "FAN-G120-PM240", "qty": 2}],
                            },
                        },
                    )
                assert r2.status_code == 200
                events2 = _parse_sse(r2.text)
                assert any(e["event"] == "done" for e in events2)
                answer2 = "".join(e["data"]["content"] for e in events2 if e["event"] == "answer_delta")
                assert edited_title in answer2
                print(f"[process-2] Resumed & completed (events={len(events2)})")
            except Exception:
                p2.terminate()
                out2, _ = p2.communicate(timeout=8)
                print(f"[process-2] LOGS:\n{out2}")
                raise
            finally:
                if p2.poll() is None:
                    p2.terminate()
                    try:
                        p2.wait(timeout=8)
                    except subprocess.TimeoutExpired:
                        p2.kill()
                        p2.wait()
                print(f"[process-2] TERMINATED (exit={p2.returncode})")

            with Session(engine) as s:
                after_count = s.query(WorkOrder).count()
                assert after_count == before_count + 1, f"Expected {before_count + 1}, got {after_count}"
                latest = s.query(WorkOrder).order_by(WorkOrder.id.desc()).first()
                assert latest is not None
                assert latest.title == edited_title
                assert latest.created_by == "agent_hitl"
                assert latest.spare_parts_json == [{"part_code": "FAN-G120-PM240", "qty": 2}]
                print(
                    f"[verify] WorkOrder #{latest.id} persisted cleanly: "
                    f"title={latest.title!r}, created_by={latest.created_by!r}, parts={latest.spare_parts_json}"
                )
        finally:
            engine.dispose()

    print("\n[verify] REAL TWO-PROCESS RESTART VERIFICATION PASSED!")


if __name__ == "__main__":
    main()

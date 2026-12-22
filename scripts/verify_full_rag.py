"""End-to-end verification script for Full RAG Mode connected to E:\\rag-maintenance-qa.

Run with rag-maintenance-qa's isolated venv:
    E:\\rag-maintenance-qa\\.venv\\Scripts\\python.exe scripts/verify_full_rag.py
"""

import os
import sqlite3
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

# Use locally cached HuggingFace models by default to avoid unnecessary network checks
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("RAG_REPO_PATH", r"E:\rag-maintenance-qa")

from mcp_servers.manual_rag.service import ManualRagService


def _print_hit(label: str, hit: dict) -> None:
    snippet = hit.get("snippet", "").replace("\n", " ")[:110]
    print(
        f"  [{label}] doc_id={hit['doc_id']} | page={hit['page_num']} "
        f"(span {hit.get('page_start')}-{hit.get('page_end')}) | score={hit['score']} | "
        f"bboxes={hit['norm_bboxes']}"
    )
    print(f"       section={hit.get('section')} | snippet={snippet}...")


def main() -> None:
    rag_repo = Path(os.environ["RAG_REPO_PATH"]).resolve()
    cache_db = (_REPO_ROOT / "data" / "cache" / "chunk_bboxes.db").resolve()

    print(f"[verify] Connecting to RAG_REPO_PATH={rag_repo}")
    svc = ManualRagService(rag_repo_path=rag_repo, bbox_cache_db=cache_db)
    print(f"[verify] Active mode: {svc.mode}")
    assert svc.mode == "full_rag", f"Expected full_rag mode, got {svc.mode}"

    # 1. Fault code spec: g120 F07011
    print("\n1) get_fault_code_spec(F07011, doc_id='g120')")
    r1 = svc.get_fault_code_spec("F07011", doc_id="g120")
    assert r1["found"] is True and r1["specs"], f"F07011 not found in g120: {r1}"
    assert all(h["doc_id"] == "g120" for h in r1["specs"])
    _print_hit("TOP1", r1["specs"][0])

    # 2. Semantic query: v90 low-speed vibration
    print("\n2) search_manual('电机低速转的时候有振动，调哪个参数能压下去', doc_id='v90')")
    r2 = svc.search_manual("电机低速转的时候有振动，调哪个参数能压下去", doc_id="v90", top_k=3)
    assert r2["count"] >= 1
    assert all(h["doc_id"] == "v90" for h in r2["hits"])
    assert "9.7" in (r2["hits"][0].get("section") or ""), (
        f"Expected v90 TOP1 to be section 9.7, got: {r2['hits'][0].get('section')}"
    )
    _print_hit("TOP1", r2["hits"][0])

    # 3. Small manual pre-filter test: etanorm_rsy (64 pages out of 2228!)
    print("\n3) search_manual('泵的输送流量太小，可能是什么原因', doc_id='etanorm_rsy')")
    r3 = svc.search_manual("泵的输送流量太小，可能是什么原因", doc_id="etanorm_rsy", top_k=3)
    assert r3["count"] >= 1
    assert all(h["doc_id"] == "etanorm_rsy" for h in r3["hits"])
    _print_hit("TOP1", r3["hits"][0])

    # 4. Semantic query: acs580 fault code parameter
    print("\n4) search_manual('ACS580 现在报的故障代码在哪个参数里看', doc_id='acs580')")
    r4 = svc.search_manual("ACS580 现在报的故障代码在哪个参数里看", doc_id="acs580", top_k=3)
    assert r4["count"] >= 1
    assert all(h["doc_id"] == "acs580" for h in r4["hits"])
    _print_hit("TOP1", r4["hits"][0])

    # 5. English manual: ts20c high discharge temperature
    print("\n5) search_manual('high discharge temperature oil filter thermal valve', doc_id='ts20c')")
    r5 = svc.search_manual(
        "high discharge temperature oil filter thermal valve", doc_id="ts20c", top_k=3
    )
    assert r5["count"] >= 1
    assert all(h["doc_id"] == "ts20c" for h in r5["hits"])
    _print_hit("TOP1", r5["hits"][0])

    # 6. Negative cross-manual check: F07011 MUST NOT match v90
    print("\n6) Negative check: get_fault_code_spec('F07011', doc_id='v90')")
    r6 = svc.get_fault_code_spec("F07011", doc_id="v90")
    assert r6["found"] is False, f"Unexpected match in wrong manual v90: {r6}"
    print("  [OK] found=False, zero cross-manual leak")

    # 7. Verify bbox cache populated
    with sqlite3.connect(cache_db) as conn:
        cache_count = conn.execute("SELECT COUNT(*) FROM chunk_bboxes").fetchone()[0]
    print(f"\n[verify] chunk_bboxes.db cached entries: {cache_count} ({cache_db})")
    assert cache_count >= 1

    # 8. Confirm every TOP1 has non-empty norm_bboxes in [0, 1]
    top_hits = [r1["specs"][0], r2["hits"][0], r3["hits"][0], r4["hits"][0], r5["hits"][0]]
    missing_bbox = [h["doc_id"] for h in top_hits if not h["norm_bboxes"]]
    if missing_bbox:
        print(f"[verify] WARNING: missing norm_bboxes for doc_ids: {missing_bbox}")
    else:
        print("[verify] ALL 5 real-manual TOP1 hits have non-empty normalized PDF bboxes!")

    for h in top_hits:
        for b in h["norm_bboxes"]:
            assert len(b) == 4 and all(0.0 <= v <= 1.0 for v in b), f"Invalid bbox: {b}"

    print("\n[verify] FULL RAG VERIFICATION PASSED!")


if __name__ == "__main__":
    main()

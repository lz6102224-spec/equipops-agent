"""Dual-mode Manual RAG service bridging rag-maintenance-qa without touching its chunk IDs.

Modes:
1. Full RAG Mode: Activated when RAG_REPO_PATH points to a local rag-maintenance-qa
   checkout containing built FAISS/SQLite/BM25 artifacts and its runtime deps are available.
   Applies EXACT doc_id pre-filtering for both BM25 and FAISS (via IDSelectorBatch) BEFORE
   RRF fusion and CrossEncoder reranking, and enriches results with exact page numbers and
   normalized PDF bounding boxes via BboxLocator.
2. Sample Fallback Mode: Automatic zero-dependency fallback using sample_corpus.py so
   tests, demos, and onboarding work immediately out of the box.
"""

import re
import sys
from pathlib import Path
from typing import Any

from mcp_servers.manual_rag.bbox_locator import BboxLocator
from mcp_servers.manual_rag.sample_corpus import SAMPLE_EXCERPTS

_TOKEN_RE = re.compile(r"[A-Za-z0-9._-]+|[\u4e00-\u9fa5]{2,}")


def _tokenize_simple(text: str) -> list[str]:
    return [t.lower() for t in _TOKEN_RE.findall(text or "")]


def _format_rerank_passage(section: str, text: str, max_chars: int = 600) -> str:
    """Prepend section heading to rerank passage without duplication and preserve up to max_chars."""
    sec = (section or "").strip()
    body = (text or "").strip()
    if sec and sec not in body[: len(sec) + 10]:
        return f"{sec}\n{body}"[:max_chars]
    return body[:max_chars]


def _score_excerpt(item: dict[str, Any], query: str, fault_code: str | None) -> float:
    q_lower = (query or "").lower()
    fc_lower = (fault_code or "").lower().strip()
    haystack = " ".join(
        [
            item.get("section", ""),
            " ".join(item.get("fault_codes", [])),
            " ".join(item.get("keywords", [])),
            item.get("text", ""),
        ]
    ).lower()

    score = 0.0
    if fc_lower:
        if any(fc_lower == code.lower() for code in item.get("fault_codes", [])):
            score += 10.0
        elif fc_lower in haystack:
            score += 5.0

    for kw in item.get("keywords", []):
        kw_l = kw.lower()
        if kw_l and kw_l in q_lower:
            score += 3.0

    for tok in _tokenize_simple(query):
        if tok in haystack:
            score += 1.0
        elif len(tok) >= 2:
            for i in range(0, len(tok) - 1):
                if tok[i : i + 2] in haystack:
                    score += 0.35

    return round(score, 4)


class ManualRagService:
    def __init__(
        self,
        rag_repo_path: Path | None = None,
        bbox_cache_db: Path | None = None,
    ):
        self.rag_repo_path = Path(rag_repo_path).resolve() if rag_repo_path else None
        cache_path = bbox_cache_db or Path("./data/cache/chunk_bboxes.db")

        pdf_dirs: list[Path] = []
        if self.rag_repo_path:
            pdf_dirs.extend([self.rag_repo_path / "data" / "raw", self.rag_repo_path / "data"])
        self.bbox_locator = BboxLocator(pdf_dirs=pdf_dirs, cache_db_path=cache_path)

        self._retriever = None
        self._rag_config = None
        self._doc_indices: dict[str, list[int]] | None = None
        self._mode = "sample_fallback"
        self._init_full_rag_if_available()

    @property
    def mode(self) -> str:
        return self._mode

    def _init_full_rag_if_available(self) -> None:
        if not self.rag_repo_path or not self.rag_repo_path.exists():
            return

        required = [
            self.rag_repo_path / "data" / "index.faiss",
            self.rag_repo_path / "data" / "kb.db",
            self.rag_repo_path / "data" / "children.jsonl",
        ]
        if not all(p.exists() for p in required):
            return

        repo_str = str(self.rag_repo_path)
        if repo_str not in sys.path:
            sys.path.insert(0, repo_str)

        try:
            from src import config as rag_config
            from src.retrieve import Retriever

            self._retriever = Retriever(
                use_bm25=True, use_rerank=True, use_parent=True, use_rewrite=True
            )
            self._rag_config = rag_config
            self._mode = "full_rag"
        except Exception:
            self._retriever = None
            self._rag_config = None
            self._mode = "sample_fallback"

    def _ensure_doc_index_map(self) -> dict[str, list[int]]:
        if self._doc_indices is None:
            mapping: dict[str, list[int]] = {}
            for i, c in enumerate(self._retriever.children):
                did = str(c.get("doc_id") or "")
                mapping.setdefault(did, []).append(i)
            self._doc_indices = mapping
        return self._doc_indices

    def _search_vec_filtered(
        self,
        query: str,
        k: int,
        doc_id: str | None,
        allowed_indices: list[int] | None,
    ) -> list[tuple[int, float]]:
        import faiss
        import numpy as np

        r = self._retriever
        q = r.model.encode([query], normalize_embeddings=True)
        q = np.asarray(q, dtype="float32")

        if not doc_id or not allowed_indices:
            scores, idx = r.index.search(q, min(k, r.index.ntotal))
            return [(int(i), float(s)) for i, s in zip(idx[0], scores[0]) if i >= 0]

        # Exact FAISS pre-filtering via IDSelectorBatch so small manuals (e.g. 64p etanorm_rsy)
        # achieve 100% recall inside their own doc_id pool.
        try:
            id_arr = np.asarray(allowed_indices, dtype="int64")
            params = faiss.SearchParameters(sel=faiss.IDSelectorBatch(id_arr))
            scores, idx = r.index.search(q, min(k, len(allowed_indices)), params=params)
            return [(int(i), float(s)) for i, s in zip(idx[0], scores[0]) if i >= 0]
        except Exception:
            allowed_set = set(allowed_indices)
            wide_k = min(2000, r.index.ntotal)
            scores, idx = r.index.search(q, wide_k)
            filtered = [
                (int(i), float(s))
                for i, s in zip(idx[0], scores[0])
                if i >= 0 and int(i) in allowed_set
            ]
            return filtered[:k]

    def _search_bm25_filtered(
        self,
        query: str,
        k: int,
        doc_id: str | None,
        allowed_indices: list[int] | None,
    ) -> list[tuple[int, float]]:
        import numpy as np
        from src.embed import tokenize

        r = self._retriever
        tokens = tokenize(query)
        scores = r.bm25.get_scores(tokens)

        if not doc_id or allowed_indices is None:
            top = np.argsort(scores)[::-1][:k]
            return [(int(i), float(scores[i])) for i in top if scores[i] > 0]

        # Exact BM25 pre-filtering restricted strictly to indices of target doc_id
        subset_scores = [(i, float(scores[i])) for i in allowed_indices if scores[i] > 0]
        subset_scores.sort(key=lambda pair: -pair[1])
        return subset_scores[:k]

    def _rerank_full_rag(
        self,
        query: str,
        candidates: list[tuple[int, float]],
        top_n: int,
        rerank_query: str | None = None,
    ) -> list[tuple[int, float]]:
        """Title-aware, expanded-query reranking over fused candidates."""
        r = self._retriever
        if getattr(r, "reranker", None) is None:
            return r._rerank(query, candidates, top_n)

        rq = rerank_query or query
        pairs: list[tuple[str, str]] = []
        for idx, _ in candidates:
            c = r.children[idx]
            p = r.parents.get(c["parent_id"], {})
            sec = str(p.get("section") or c.get("section") or "")
            pairs.append((rq, _format_rerank_passage(sec, c["text"], max_chars=600)))

        scores = r.reranker.predict(pairs, batch_size=8)
        ranked = sorted(zip(candidates, scores), key=lambda x: -float(x[1]))
        return [(idx, float(s)) for (idx, _), s in ranked[:top_n]]

    def _search_full_rag(
        self,
        query: str,
        doc_id: str | None = None,
        top_k: int = 5,
    ) -> list[dict[str, Any]]:
        """Invoke rag-maintenance-qa Retriever with EXACT doc_id pre-filtering before RRF/rerank."""
        from src.retrieve import rrf_fuse
        from src.rewrite import expand_query

        r = self._retriever
        cfg = self._rag_config
        r._load()

        doc_map = self._ensure_doc_index_map()
        allowed_indices: list[int] | None = None
        if doc_id:
            allowed_indices = doc_map.get(doc_id, [])
            if not allowed_indices:
                return []

        expanded_query = expand_query(query) if r.use_rewrite else query
        vec_hits = self._search_vec_filtered(query, cfg.K_VEC, doc_id, allowed_indices)
        rankings = [vec_hits] if vec_hits else []

        if r.use_bm25 and r.bm25 is not None:
            bm_hits = self._search_bm25_filtered(expanded_query, cfg.K_BM25, doc_id, allowed_indices)
            if bm_hits:
                rankings.append(bm_hits)

        if not rankings:
            return []

        fused = rrf_fuse(rankings, cfg.RRF_K)
        if not fused:
            return []

        pool = top_k * 2 if r.use_parent else top_k
        top = (
            self._rerank_full_rag(query, fused, pool, rerank_query=expanded_query)
            if r.use_rerank
            else fused[:pool]
        )

        hits: list[dict[str, Any]] = []
        seen_parents: set[int] = set()
        for idx, score in top:
            c = r.children[idx]
            pid = c["parent_id"]
            if r.use_parent and pid in seen_parents:
                continue
            seen_parents.add(pid)

            p = r.parents.get(pid, {})
            text = p.get("text", c["text"]) if r.use_parent else c["text"]
            page_start = int(p.get("page_start") or c.get("page_start") or 1)
            page_end = int(p.get("page_end") or page_start)
            hit_doc_id = str(c.get("doc_id") or "")

            matched_page, norm_bboxes = self.bbox_locator.locate_with_page(
                doc_id=hit_doc_id,
                page_start=page_start,
                text_snippet=c["text"],
                page_end=page_end,
            )

            hits.append(
                {
                    "doc_id": hit_doc_id,
                    "doc_name": hit_doc_id,
                    "section": p.get("section", c.get("section", "")),
                    "page_num": matched_page,
                    "page_start": page_start,
                    "page_end": page_end,
                    "norm_bboxes": norm_bboxes,
                    "snippet": c["text"][:400],
                    "text": text,
                    "score": round(float(score), 4),
                    "child_id": c["id"],
                    "parent_id": pid,
                }
            )
            if len(hits) >= top_k:
                break
        return hits

    def _search_sample(
        self,
        query: str,
        doc_id: str | None = None,
        fault_code: str | None = None,
        top_k: int = 5,
    ) -> list[dict[str, Any]]:
        candidates = [
            item
            for item in SAMPLE_EXCERPTS
            if not doc_id or item["doc_id"] == doc_id
        ]
        scored = []
        fc_lower = (fault_code or "").lower().strip()
        for item in candidates:
            if fc_lower:
                code_match = any(fc_lower == c.lower() for c in item.get("fault_codes", []))
                text_match = fc_lower in " ".join(
                    [item.get("section", ""), " ".join(item.get("keywords", [])), item.get("text", "")]
                ).lower()
                if not (code_match or text_match):
                    continue
            s = _score_excerpt(item, query=query, fault_code=fault_code)
            if s > 0:
                scored.append((s, item))

        scored.sort(key=lambda pair: -pair[0])
        hits: list[dict[str, Any]] = []
        for score, item in scored[:top_k]:
            cached = self.bbox_locator.read_cache_entry(item["doc_id"], item["page"], item["text"])
            if cached is not None:
                page_num, bboxes = cached
            else:
                page_num, bboxes = item["page"], item.get("norm_bboxes", [])
            hits.append(
                {
                    "doc_id": item["doc_id"],
                    "doc_name": item["doc_name"],
                    "section": item["section"],
                    "page_num": page_num,
                    "norm_bboxes": bboxes,
                    "snippet": item["text"],
                    "text": item["text"],
                    "score": score,
                }
            )
        return hits

    def search_manual(
        self,
        query: str,
        doc_id: str | None = None,
        fault_code: str | None = None,
        top_k: int = 5,
    ) -> dict[str, Any]:
        """Search maintenance manuals with optional doc_id pre-filtering and normalized bboxes."""
        top_k = max(1, min(int(top_k), 10))
        combined_query = f"{fault_code} {query}".strip() if fault_code else query.strip()
        if not combined_query:
            return {
                "ok": True,
                "mode": self._mode,
                "doc_id": doc_id,
                "count": 0,
                "hits": [],
            }

        if self._mode == "full_rag":
            hits = self._search_full_rag(query=combined_query, doc_id=doc_id, top_k=top_k)
        else:
            hits = self._search_sample(
                query=query, doc_id=doc_id, fault_code=fault_code, top_k=top_k
            )

        return {
            "ok": True,
            "mode": self._mode,
            "doc_id": doc_id,
            "query": combined_query,
            "count": len(hits),
            "hits": hits,
        }

    def get_fault_code_spec(
        self,
        fault_code: str,
        doc_id: str | None = None,
    ) -> dict[str, Any]:
        """Look up structured troubleshooting specifications for a specific fault/alarm code."""
        code = (fault_code or "").strip()
        if not code:
            return {
                "ok": False,
                "error_code": "INVALID_FAULT_CODE",
                "message": "fault_code must not be empty.",
            }

        res = self.search_manual(
            query=f"{code} 故障 原因 排查 处理",
            doc_id=doc_id,
            fault_code=code,
            top_k=3,
        )
        code_lower = code.lower()
        specs = res["hits"]
        # Ensure wrong-manual lookups in full_rag mode do not falsely report found=True
        if self._mode == "full_rag":
            matched_specs = [
                h
                for h in specs
                if code_lower in str(h.get("text", "")).lower()
                or code_lower in str(h.get("snippet", "")).lower()
                or code_lower in str(h.get("section", "")).lower()
            ]
            found = len(matched_specs) > 0
            specs = matched_specs
        else:
            found = len(specs) > 0

        return {
            "ok": res["ok"],
            "mode": res["mode"],
            "fault_code": code,
            "doc_id": doc_id,
            "found": found,
            "specs": specs,
        }

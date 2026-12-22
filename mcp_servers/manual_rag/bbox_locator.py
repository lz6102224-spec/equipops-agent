"""Zero-invasive normalized PDF bounding-box locator with SQLite sidecar caching.

Never modifies rag-maintenance-qa's chunk.py or parent/child IDs. When PyMuPDF and
the source PDF are available, scans [page_start..page_end] to pinpoint the exact page
and computes normalized [x0/w, y0/h, x1/w, y1/h] highlight boxes via page.search_for()
(with page.find_tables() fallback), caching results in chunk_bboxes.db.
"""

import hashlib
import json
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

_BRACKET_PREFIX_RE = re.compile(r"^\[[^\]]{1,80}\]\s*")
_FAULT_CODE_RE = re.compile(r"\b([FA]\.?\d{4,5}|AL\.\d{2})\b", re.IGNORECASE)
_PARAM_CODE_RE = re.compile(r"\b([pr]\d{4,5}|\d{2}\.\d{2})\b", re.IGNORECASE)


def _clamp01(value: float) -> float:
    return round(max(0.0, min(1.0, float(value))), 4)


def _normalize_rect(rect: tuple[float, float, float, float], w: float, h: float) -> list[float]:
    if w <= 0 or h <= 0:
        return [0.0, 0.0, 1.0, 1.0]
    x0, y0, x1, y1 = rect
    return [_clamp01(x0 / w), _clamp01(y0 / h), _clamp01(x1 / w), _clamp01(y1 / h)]


def _union_bbox(boxes: list[list[float]]) -> list[float]:
    return [
        min(b[0] for b in boxes),
        min(b[1] for b in boxes),
        max(b[2] for b in boxes),
        max(b[3] for b in boxes),
    ]


def _make_cache_key(doc_id: str, page_start: int, text_snippet: str) -> str:
    digest = hashlib.sha256(f"{doc_id}|{page_start}|{text_snippet[:240]}".encode("utf-8")).hexdigest()[:24]
    return f"{doc_id}:p{page_start}:{digest}"


def _extract_probes(text_snippet: str) -> tuple[list[str], list[str]]:
    """Build clean text search probes (content lines + fault/param codes) from a child chunk."""
    cleaned_lines: list[str] = []
    for raw in (text_snippet or "").splitlines():
        line = _BRACKET_PREFIX_RE.sub("", raw).strip()
        # Drop pure markdown table separator rows
        if not line or re.fullmatch(r"[\|\-\s:]+", line):
            continue
        # Strip leading/trailing pipe chars for table rows
        if line.startswith("|") and line.endswith("|"):
            cells = [c.strip() for c in line.strip("|").split("|") if len(c.strip()) >= 3]
            cleaned_lines.extend(cells[:3])
        elif len(line) >= 6:
            cleaned_lines.append(line)

    strong_probes: list[str] = []
    seen: set[str] = set()

    def _add(p: str) -> None:
        s = re.sub(r"\s+", " ", p).strip()
        if s and s not in seen:
            seen.add(s)
            strong_probes.append(s)

    for ln in cleaned_lines[:6]:
        _add(ln[:40])
        if len(ln) > 20:
            _add(ln[:20])
        if len(ln) > 40:
            _add(ln[10:36])

    code_tokens: list[str] = []
    for m in _FAULT_CODE_RE.findall(text_snippet or ""):
        if m not in code_tokens:
            code_tokens.append(m)
    for m in _PARAM_CODE_RE.findall(text_snippet or ""):
        if m not in code_tokens:
            code_tokens.append(m)

    # Short fallback tokens for table matching
    fallback_tokens = list(code_tokens)
    for ln in cleaned_lines[:3]:
        for tok in re.findall(r"[A-Za-z0-9._-]{3,}|[\u4e00-\u9fa5]{3,}", ln):
            if tok not in fallback_tokens:
                fallback_tokens.append(tok)

    return strong_probes[:10], fallback_tokens[:8]


class BboxLocator:
    def __init__(self, pdf_dirs: list[Path], cache_db_path: Path):
        self.pdf_dirs = [Path(d) for d in pdf_dirs]
        self.cache_db_path = Path(cache_db_path)
        self._init_cache_db()

    def _init_cache_db(self) -> None:
        self.cache_db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.cache_db_path)) as conn:
            with conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS chunk_bboxes (
                        cache_key TEXT PRIMARY KEY,
                        doc_id TEXT NOT NULL,
                        page_no INTEGER NOT NULL,
                        norm_bboxes_json TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    )
                    """
                )

    def read_cache_entry(
        self, doc_id: str, page_start: int, text_snippet: str
    ) -> tuple[int, list[list[float]]] | None:
        key = _make_cache_key(doc_id, page_start, text_snippet)
        with closing(sqlite3.connect(self.cache_db_path)) as conn:
            row = conn.execute(
                "SELECT page_no, norm_bboxes_json FROM chunk_bboxes WHERE cache_key = ?", (key,)
            ).fetchone()
        if row is None:
            return None
        stored_page, raw_json = int(row[0]), json.loads(row[1])
        # Backward compatible with legacy raw-list entries
        if isinstance(raw_json, dict) and "bboxes" in raw_json:
            return int(raw_json.get("page", stored_page)), raw_json["bboxes"]
        return stored_page, raw_json

    def read_cache(self, doc_id: str, page_no: int, text_snippet: str) -> list[list[float]] | None:
        entry = self.read_cache_entry(doc_id, page_no, text_snippet)
        return entry[1] if entry is not None else None

    def write_cache(
        self,
        doc_id: str,
        page_start: int,
        text_snippet: str,
        norm_bboxes: list[list[float]],
        matched_page: int | None = None,
    ) -> None:
        key = _make_cache_key(doc_id, page_start, text_snippet)
        actual_page = int(matched_page if matched_page is not None else page_start)
        payload = {"page": actual_page, "bboxes": norm_bboxes}
        now = datetime.now(timezone.utc).isoformat()
        with closing(sqlite3.connect(self.cache_db_path)) as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO chunk_bboxes (cache_key, doc_id, page_no, norm_bboxes_json, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(cache_key) DO UPDATE SET
                        page_no = excluded.page_no,
                        norm_bboxes_json = excluded.norm_bboxes_json,
                        updated_at = excluded.updated_at
                    """,
                    (key, doc_id, actual_page, json.dumps(payload), now),
                )

    def _find_pdf(self, doc_id: str) -> Path | None:
        candidates = [f"{doc_id}.pdf", doc_id]
        for directory in self.pdf_dirs:
            if not directory.exists():
                continue
            for name in candidates:
                p = directory / name
                if p.exists() and p.is_file():
                    return p
        return None

    def locate_with_page(
        self,
        doc_id: str,
        page_start: int,
        text_snippet: str,
        page_end: int | None = None,
        max_scan_pages: int = 40,
    ) -> tuple[int, list[list[float]]]:
        """Scan [page_start..page_end] to pinpoint exact matched page & normalized bboxes."""
        cached = self.read_cache_entry(doc_id, page_start, text_snippet)
        if cached is not None:
            return cached

        pdf_path = self._find_pdf(doc_id)
        if pdf_path is None:
            return page_start, []

        try:
            try:
                import pymupdf as fitz
            except ImportError:
                import fitz
        except ImportError:
            return page_start, []

        probes, fallback_tokens = _extract_probes(text_snippet)
        matched_page = page_start
        bboxes: list[list[float]] = []

        doc = None
        try:
            doc = fitz.open(pdf_path)
            total_pages = len(doc)
            if page_start < 1 or page_start > total_pages:
                return page_start, []

            end_limit = page_end if (page_end and page_end >= page_start) else page_start
            scan_end = min(total_pages, end_limit, page_start + max_scan_pages)

            # Pass 1: score pages by line-probe hits using fast page.search_for()
            best_page = None
            best_hits: list[list[float]] = []
            best_score = 0

            for pno in range(page_start, scan_end + 1):
                page = doc[pno - 1]
                pw, ph = page.rect.width, page.rect.height
                page_rects: list[list[float]] = []
                hit_count = 0
                for probe in probes:
                    rects = page.search_for(probe)
                    if rects:
                        hit_count += 1
                        for rect in rects[:4]:
                            page_rects.append(_normalize_rect((rect.x0, rect.y0, rect.x1, rect.y1), pw, ph))
                if hit_count > best_score:
                    best_score = hit_count
                    best_page = pno
                    best_hits = page_rects
                    # Early exit when multiple distinctive lines match strongly on the same page
                    if hit_count >= 2:
                        break

            if best_page is not None and best_hits:
                matched_page = best_page
                bboxes = [_union_bbox(best_hits)]
            else:
                # Pass 2: fallback to fault/param token search across the range
                short_tokens = [t for t in fallback_tokens if len(t) >= 3][:4]
                for pno in range(page_start, scan_end + 1):
                    page = doc[pno - 1]
                    pw, ph = page.rect.width, page.rect.height
                    tok_rects: list[list[float]] = []
                    for tok in short_tokens:
                        rects = page.search_for(tok)
                        if rects:
                            for rect in rects[:2]:
                                tok_rects.append(_normalize_rect((rect.x0, rect.y0, rect.x1, rect.y1), pw, ph))
                    if tok_rects:
                        matched_page = pno
                        bboxes = [_union_bbox(tok_rects)]
                        break

                # Pass 3: fallback to table bounding box match on page_start
                if not bboxes and short_tokens:
                    page = doc[page_start - 1]
                    pw, ph = page.rect.width, page.rect.height
                    try:
                        for tb in page.find_tables():
                            md = tb.to_markdown() or ""
                            if any(tok in md for tok in short_tokens):
                                x0, y0, x1, y1 = tb.bbox
                                bboxes = [_normalize_rect((x0, y0, x1, y1), pw, ph)]
                                matched_page = page_start
                                break
                    except Exception:
                        pass

                # Pass 4: zero-invasive repair for corrupted/inverted upstream page ranges
                # (e.g. ts20c parent with page_start=73, page_end=5 where actual text is on p120).
                if not bboxes and probes and total_pages <= 1000:
                    scan_probes = [p for p in probes if len(p) >= 12][:4]
                    for pno in range(1, total_pages + 1):
                        if page_start <= pno <= scan_end:
                            continue
                        page = doc[pno - 1]
                        pw, ph = page.rect.width, page.rect.height
                        doc_hits: list[list[float]] = []
                        hit_count = 0
                        for probe in scan_probes:
                            rects = page.search_for(probe)
                            if rects:
                                hit_count += 1
                                for rect in rects[:4]:
                                    doc_hits.append(
                                        _normalize_rect((rect.x0, rect.y0, rect.x1, rect.y1), pw, ph)
                                    )
                        if hit_count >= 1 and doc_hits:
                            matched_page = pno
                            bboxes = [_union_bbox(doc_hits)]
                            break
        except Exception:
            return page_start, []
        finally:
            if doc is not None:
                doc.close()

        self.write_cache(doc_id, page_start, text_snippet, bboxes, matched_page=matched_page)
        return matched_page, bboxes

    def locate(self, doc_id: str, page_no: int, text_snippet: str) -> list[list[float]]:
        """Backward-compatible helper returning only normalized bboxes."""
        _, bboxes = self.locate_with_page(doc_id, page_no, text_snippet)
        return bboxes

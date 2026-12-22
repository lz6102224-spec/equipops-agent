"""MCPServer exposing industrial maintenance manual RAG with normalized PDF bboxes.

Zero dependency on backend/ (no sqlalchemy / pydantic-settings needed), so it can run
cleanly inside rag-maintenance-qa's isolated Python venv (with torch/faiss/PyMuPDF<2.0).

Run (sample fallback mode — zero external setup):
    uv run python -m mcp_servers.manual_rag.server --transport streamable-http --port 8001

Run (full mode using rag-maintenance-qa's isolated venv):
    pwsh -File scripts/run_manual_rag_full.ps1
"""

import argparse
import os
import sys
from pathlib import Path
from typing import Any

# Ensure repo root is importable when executed from any working directory
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from mcp.server.mcpserver import MCPServer

from mcp_servers.manual_rag.service import ManualRagService

mcp = MCPServer("equipops-manual-rag")

_service: ManualRagService | None = None


def _load_dotenv_fallback(env_path: Path) -> None:
    """Lightweight .env reader so this server needs no python-dotenv / pydantic-settings."""
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


def _get_service() -> ManualRagService:
    global _service
    if _service is None:
        _load_dotenv_fallback(_REPO_ROOT / ".env")
        raw_repo = os.environ.get("RAG_REPO_PATH", "").strip()
        rag_repo_path = Path(raw_repo).expanduser().resolve() if raw_repo else None
        raw_cache = os.environ.get("RAG_BBOX_CACHE_DB", "./data/cache/chunk_bboxes.db").strip()
        cache_path = Path(raw_cache).expanduser()
        if not cache_path.is_absolute():
            cache_path = (_REPO_ROOT / cache_path).resolve()
        _service = ManualRagService(
            rag_repo_path=rag_repo_path,
            bbox_cache_db=cache_path,
        )
    return _service


@mcp.tool()
def search_manual(
    query: str,
    doc_id: str | None = None,
    fault_code: str | None = None,
    top_k: int = 5,
) -> dict[str, Any]:
    """Search industrial equipment maintenance manuals with exact doc_id pre-filtering.

    Returns citations containing page_num and normalized [x0, y0, x1, y1] norm_bboxes
    for PDF.js highlighting.
    """
    try:
        return _get_service().search_manual(
            query=query, doc_id=doc_id, fault_code=fault_code, top_k=top_k
        )
    except Exception as exc:
        return {"ok": False, "error_code": "RAG_ERROR", "message": str(exc)}


@mcp.tool()
def get_fault_code_spec(
    fault_code: str,
    doc_id: str | None = None,
) -> dict[str, Any]:
    """Look up official troubleshooting steps and page citations for a fault or alarm code."""
    try:
        return _get_service().get_fault_code_spec(fault_code=fault_code, doc_id=doc_id)
    except Exception as exc:
        return {"ok": False, "error_code": "RAG_ERROR", "message": str(exc)}


def main() -> None:
    parser = argparse.ArgumentParser(description="EquipOps manual_rag MCPServer.")
    parser.add_argument(
        "--transport",
        choices=["stdio", "sse", "streamable-http"],
        default="streamable-http",
        help="MCP transport protocol.",
    )
    parser.add_argument("--host", default="127.0.0.1", help="Bind host for HTTP transports.")
    parser.add_argument("--port", type=int, default=8001, help="Bind port for HTTP transports.")
    args = parser.parse_args()

    if args.transport == "stdio":
        mcp.run(transport="stdio")
    else:
        mcp.run(transport=args.transport, host=args.host, port=args.port)


if __name__ == "__main__":
    main()

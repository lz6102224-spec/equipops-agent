import { useEffect, useRef, useState } from "react";
import {
  ChevronLeft,
  ChevronRight,
  FileWarning,
  Loader2,
  X,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import * as pdfjsLib from "pdfjs-dist";
import pdfWorkerUrl from "pdfjs-dist/build/pdf.worker.min.mjs?url";
import { getPdfUrl } from "../lib/api";
import { useWorkbenchStore } from "../stores/useWorkbenchStore";

// Zero-CDN local worker bundled directly by Vite
pdfjsLib.GlobalWorkerOptions.workerSrc = pdfWorkerUrl;

export function PdfCitationViewer() {
  const pdfOpen = useWorkbenchStore((s) => s.pdfOpen);
  const setPdfOpen = useWorkbenchStore((s) => s.setPdfOpen);
  const citation = useWorkbenchStore((s) => s.activeCitation);

  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const overlayRef = useRef<HTMLDivElement | null>(null);
  const pdfDocRef = useRef<pdfjsLib.PDFDocumentProxy | null>(null);
  const loadedDocIdRef = useRef<string | null>(null);

  const [pageNum, setPageNum] = useState(1);
  const [totalPages, setTotalPages] = useState(0);
  const [scale, setScale] = useState(1.1);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [viewportSize, setViewportSize] = useState<{ w: number; h: number }>({ w: 0, h: 0 });

  // Load PDF when activeCitation.doc_id changes
  useEffect(() => {
    if (!pdfOpen || !citation) return;
    let cancelled = false;

    async function load() {
      const targetDocId = citation!.doc_id;
      const targetPage = Math.max(1, citation!.page_num || 1);

      if (loadedDocIdRef.current === targetDocId && pdfDocRef.current) {
        setPageNum(Math.min(targetPage, pdfDocRef.current.numPages));
        setLoadError(null);
        return;
      }

      setLoading(true);
      setLoadError(null);

      try {
        if (pdfDocRef.current) {
          await pdfDocRef.current.destroy();
          pdfDocRef.current = null;
          loadedDocIdRef.current = null;
        }
        const task = pdfjsLib.getDocument({
          url: getPdfUrl(targetDocId),
          rangeChunkSize: 65536,
          disableAutoFetch: true,
        });
        const doc = await task.promise;
        if (cancelled) {
          await doc.destroy();
          return;
        }
        pdfDocRef.current = doc;
        loadedDocIdRef.current = targetDocId;
        setTotalPages(doc.numPages);
        setPageNum(Math.min(targetPage, doc.numPages));
      } catch (err) {
        if (!cancelled) {
          setTotalPages(0);
          setLoadError((err as Error).message || "未能加载 PDF 原件");
        }
      } finally {
        if (!cancelled) {
          setLoading(false);
        }
      }
    }

    load();
    return () => {
      cancelled = true;
    };
  }, [pdfOpen, citation?.doc_id, citation?.page_num]);

  // Render current page onto HiDPI canvas
  useEffect(() => {
    const doc = pdfDocRef.current;
    const canvas = canvasRef.current;
    if (!pdfOpen || !doc || !canvas || loadError || pageNum < 1) return;

    let renderTask: pdfjsLib.RenderTask | null = null;
    let cancelled = false;

    async function render() {
      const page = await doc!.getPage(pageNum);
      if (cancelled) return;

      const dpr = window.devicePixelRatio || 1;
      const viewport = page.getViewport({ scale });
      const ctx = canvas!.getContext("2d");
      if (!ctx) return;

      canvas!.width = Math.floor(viewport.width * dpr);
      canvas!.height = Math.floor(viewport.height * dpr);
      canvas!.style.width = `${viewport.width}px`;
      canvas!.style.height = `${viewport.height}px`;

      setViewportSize({ w: viewport.width, h: viewport.height });
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

      renderTask = page.render({ canvasContext: ctx, viewport });
      try {
        await renderTask.promise;
      } catch {
        // cancelled render
      }
    }

    render();
    return () => {
      cancelled = true;
      renderTask?.cancel();
    };
  }, [pdfOpen, pageNum, scale, loadError, totalPages]);

  if (!pdfOpen) return null;

  const showBboxes =
    citation &&
    !loadError &&
    pageNum === citation.page_num &&
    viewportSize.w > 0 &&
    viewportSize.h > 0;

  return (
    <aside className="flex h-full w-[42%] min-w-[360px] max-w-[680px] shrink-0 flex-col border-l border-control-border bg-control-panel">
      {/* Header */}
      <div className="flex items-center justify-between gap-2 border-b border-control-border px-3 py-2.5">
        <div className="min-w-0">
          <div className="truncate text-xs font-semibold text-slate-100">
            {citation ? `[${citation.citation_id}] ${citation.doc_name || citation.doc_id}` : "PDF 原文溯源"}
          </div>
          {citation && (
            <div className="truncate text-[11px] text-slate-400">
              {citation.section} · 引用第 {citation.page_num} 页
            </div>
          )}
        </div>
        <button
          type="button"
          onClick={() => setPdfOpen(false)}
          className="rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-slate-100"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      {/* Controls */}
      {citation && !loadError && totalPages > 0 && (
        <div className="flex items-center justify-between border-b border-control-border bg-slate-900/60 px-3 py-1.5 text-xs">
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              disabled={pageNum <= 1}
              onClick={() => setPageNum((p) => Math.max(1, p - 1))}
              className="rounded p-1 text-slate-300 hover:bg-slate-800 disabled:opacity-40"
            >
              <ChevronLeft className="h-3.5 w-3.5" />
            </button>
            <span className="font-mono text-slate-200">
              {pageNum} / {totalPages}
            </span>
            <button
              type="button"
              disabled={pageNum >= totalPages}
              onClick={() => setPageNum((p) => Math.min(totalPages, p + 1))}
              className="rounded p-1 text-slate-300 hover:bg-slate-800 disabled:opacity-40"
            >
              <ChevronRight className="h-3.5 w-3.5" />
            </button>
          </div>

          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => setScale((s) => Math.max(0.6, Number((s - 0.15).toFixed(2))))}
              className="rounded p-1 text-slate-300 hover:bg-slate-800"
            >
              <ZoomOut className="h-3.5 w-3.5" />
            </button>
            <span className="w-11 text-center font-mono text-[11px] text-slate-300">
              {Math.round(scale * 100)}%
            </span>
            <button
              type="button"
              onClick={() => setScale((s) => Math.min(2.2, Number((s + 0.15).toFixed(2))))}
              className="rounded p-1 text-slate-300 hover:bg-slate-800"
            >
              <ZoomIn className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      )}

      {/* Body */}
      <div className="flex-1 overflow-auto bg-slate-950/70 p-3">
        {!citation ? (
          <div className="flex h-full items-center justify-center text-xs text-slate-400">
            点击诊断报告中的 <span className="mx-1 font-mono text-sky-300">[1]</span> 引用角标定位原文
          </div>
        ) : loading ? (
          <div className="flex h-full flex-col items-center justify-center gap-2 text-xs text-slate-400">
            <Loader2 className="h-5 w-5 animate-spin text-sky-400" />
            正在按 Range 分片加载手册 PDF…
          </div>
        ) : loadError ? (
          <div className="space-y-3 rounded-lg border border-amber-500/40 bg-amber-500/10 p-4 text-xs">
            <div className="flex items-center gap-2 font-semibold text-amber-300">
              <FileWarning className="h-4 w-4" />
              未加载到 PDF 原件（当前显示引用快照）
            </div>
            <p className="text-slate-300">{loadError}</p>
            <div className="rounded bg-slate-900/90 p-3 font-mono text-[11px] text-slate-300">
              <div>doc_id: {citation.doc_id}</div>
              <div>page_num: {citation.page_num}</div>
              <div>section: {citation.section}</div>
              <div>norm_bboxes: {JSON.stringify(citation.norm_bboxes)}</div>
            </div>
            <p className="rounded bg-slate-900/80 p-3 leading-relaxed text-slate-200">
              {citation.snippet}
            </p>
            <p className="text-[11px] text-slate-400">
              提示：在后端 `.env` 配置 `RAG_REPO_PATH=E:\rag-maintenance-qa` 后，此处将直接渲染真实 PDF 并绘制黄色高亮框。
            </p>
          </div>
        ) : (
          <div className="relative mx-auto w-fit shadow-2xl">
            <canvas ref={canvasRef} className="block rounded bg-white" />
            <div
              ref={overlayRef}
              className="pointer-events-none absolute inset-0"
              style={{ width: viewportSize.w, height: viewportSize.h }}
            >
              {showBboxes &&
                citation.norm_bboxes.map((box, idx) => {
                  const [x0, y0, x1, y1] = box;
                  const left = x0 * viewportSize.w;
                  const top = y0 * viewportSize.h;
                  const width = Math.max(4, (x1 - x0) * viewportSize.w);
                  const height = Math.max(4, (y1 - y0) * viewportSize.h);
                  return (
                    <div
                      key={idx}
                      className="bbox-highlight absolute rounded-sm border-2 border-amber-400 bg-yellow-300/25"
                      style={{ left, top, width, height }}
                    />
                  );
                })}
            </div>
          </div>
        )}
      </div>
    </aside>
  );
}

import { Fragment, type ReactNode } from "react";
import { FileText } from "lucide-react";
import type { Citation } from "../types/protocol";

interface MarkdownWithCitationsProps {
  text: string;
  citations: Citation[];
  onCitationClick: (citation: Citation) => void;
}

function renderInline(
  line: string,
  citationMap: Map<number, Citation>,
  onCitationClick: (citation: Citation) => void,
  keyPrefix: string,
): ReactNode[] {
  // Split on inline code, bold text, or `[1]` citation anchors
  const tokens = line.split(/(`[^`]+`|\*\*[^*]+\*\*|\[\d+\])/g);
  return tokens.map((tok, idx) => {
    const key = `${keyPrefix}-${idx}`;
    if (tok.startsWith("`") && tok.endsWith("`") && tok.length >= 2) {
      return (
        <code
          key={key}
          className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[12px] text-sky-300"
        >
          {tok.slice(1, -1)}
        </code>
      );
    }
    if (tok.startsWith("**") && tok.endsWith("**") && tok.length >= 4) {
      return (
        <strong key={key} className="font-semibold text-slate-100">
          {renderInline(tok.slice(2, -2), citationMap, onCitationClick, `${key}-b`)}
        </strong>
      );
    }
    const citeMatch = tok.match(/^\[(\d+)\]$/);
    if (citeMatch) {
      const id = Number(citeMatch[1]);
      const target = citationMap.get(id);
      if (target) {
        return (
          <button
            key={key}
            type="button"
            onClick={() => onCitationClick(target)}
            title={`查看《${target.doc_name}》第 ${target.page_num} 页`}
            className="mx-0.5 inline-flex items-center rounded bg-sky-500/20 px-1.5 py-0.5 align-baseline font-mono text-[11px] font-semibold text-sky-300 ring-1 ring-sky-500/40 transition hover:bg-sky-500/35 hover:text-white"
          >
            [{id}]
          </button>
        );
      }
    }
    return <Fragment key={key}>{tok}</Fragment>;
  });
}

export function MarkdownWithCitations({
  text,
  citations,
  onCitationClick,
}: MarkdownWithCitationsProps) {
  const citationMap = new Map<number, Citation>();
  for (const c of citations) {
    citationMap.set(c.citation_id, c);
  }

  const lines = text.split("\n");

  return (
    <div className="space-y-1.5 text-sm leading-relaxed text-slate-200">
      {lines.map((raw, idx) => {
        const line = raw.trimEnd();
        const trimmed = line.trim();
        if (!trimmed) {
          return <div key={idx} className="h-1" />;
        }
        if (trimmed.startsWith("### ")) {
          return (
            <h3
              key={idx}
              className="mt-3 border-b border-control-border/70 pb-1 text-sm font-semibold text-sky-300"
            >
              {renderInline(trimmed.slice(4), citationMap, onCitationClick, `h-${idx}`)}
            </h3>
          );
        }
        if (trimmed.startsWith("> ")) {
          return (
            <blockquote
              key={idx}
              className="rounded-r border-l-2 border-amber-400/70 bg-amber-500/10 px-3 py-1.5 text-xs text-amber-200"
            >
              {renderInline(trimmed.slice(2), citationMap, onCitationClick, `q-${idx}`)}
            </blockquote>
          );
        }
        if (/^\d+\.\s/.test(trimmed)) {
          return (
            <div key={idx} className="flex gap-2 pl-1">
              <span className="shrink-0 font-mono text-xs text-sky-400">
                {trimmed.match(/^\d+\./)?.[0]}
              </span>
              <span>
                {renderInline(
                  trimmed.replace(/^\d+\.\s*/, ""),
                  citationMap,
                  onCitationClick,
                  `ol-${idx}`,
                )}
              </span>
            </div>
          );
        }
        if (trimmed.startsWith("- ")) {
          const nested = raw.startsWith("  - ");
          return (
            <div key={idx} className={`flex gap-2 ${nested ? "pl-6 text-xs text-slate-300" : "pl-1"}`}>
              <span className="mt-2 h-1 w-1 shrink-0 rounded-full bg-slate-500" />
              <span>
                {renderInline(trimmed.slice(2), citationMap, onCitationClick, `ul-${idx}`)}
              </span>
            </div>
          );
        }
        return (
          <p key={idx}>
            {renderInline(line, citationMap, onCitationClick, `p-${idx}`)}
          </p>
        );
      })}

      {citations.length > 0 && (
        <div className="mt-3 flex flex-wrap gap-2 border-t border-control-border/70 pt-2.5">
          {citations.map((c) => (
            <button
              key={c.citation_id}
              type="button"
              onClick={() => onCitationClick(c)}
              className="inline-flex items-center gap-1.5 rounded-md bg-slate-800/90 px-2.5 py-1 text-xs text-slate-300 ring-1 ring-slate-700 transition hover:bg-sky-500/20 hover:text-sky-200 hover:ring-sky-500/40"
            >
              <FileText className="h-3.5 w-3.5 text-sky-400" />
              <span className="font-mono font-semibold text-sky-300">[{c.citation_id}]</span>
              <span className="max-w-[180px] truncate">{c.doc_name || c.doc_id}</span>
              <span className="font-mono text-[11px] text-slate-400">p.{c.page_num}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

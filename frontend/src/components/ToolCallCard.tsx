import { useState } from "react";
import { AlertTriangle, CheckCircle2, ChevronDown, ChevronRight, Loader2, Wrench } from "lucide-react";
import type { ToolCardItem } from "../types/protocol";

interface ToolCallCardProps {
  tool: ToolCardItem;
}

export function ToolCallCard({ tool }: ToolCallCardProps) {
  const [expanded, setExpanded] = useState(false);

  return (
    <div
      className={`rounded-lg border text-xs transition ${
        tool.degraded
          ? "border-amber-500/40 bg-amber-500/10"
          : "border-control-border bg-control-card/70"
      }`}
    >
      <button
        type="button"
        onClick={() => setExpanded((prev) => !prev)}
        className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left"
      >
        <div className="flex min-w-0 items-center gap-2">
          {tool.status === "running" ? (
            <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-sky-400" />
          ) : tool.degraded ? (
            <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-amber-400" />
          ) : (
            <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-400" />
          )}
          <Wrench className="h-3 w-3 shrink-0 text-slate-400" />
          <span className="truncate font-mono font-medium text-slate-200">{tool.tool_name}</span>
          {tool.degraded && (
            <span className="shrink-0 rounded bg-amber-500/20 px-1.5 py-0.5 text-[10px] font-medium text-amber-300 ring-1 ring-amber-500/40">
              已降级
            </span>
          )}
        </div>

        <div className="flex shrink-0 items-center gap-2 text-[11px] text-slate-400">
          {tool.duration_ms !== undefined && (
            <span className="font-mono">{tool.duration_ms.toFixed(1)} ms</span>
          )}
          {expanded ? (
            <ChevronDown className="h-3.5 w-3.5" />
          ) : (
            <ChevronRight className="h-3.5 w-3.5" />
          )}
        </div>
      </button>

      {tool.summary && (
        <div
          className={`border-t px-3 py-1.5 text-[11px] ${
            tool.degraded
              ? "border-amber-500/25 text-amber-200"
              : "border-control-border/70 text-slate-300"
          }`}
        >
          {tool.summary}
        </div>
      )}

      {expanded && (
        <pre className="max-h-40 overflow-auto border-t border-control-border/70 bg-slate-950/60 px-3 py-2 font-mono text-[11px] text-slate-300">
          {JSON.stringify(tool.args, null, 2)}
        </pre>
      )}
    </div>
  );
}

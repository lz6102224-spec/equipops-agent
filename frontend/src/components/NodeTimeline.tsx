import { CheckCircle2, ChevronRight, Loader2, AlertCircle } from "lucide-react";
import type { NodeItem } from "../types/protocol";

interface NodeTimelineProps {
  nodes: NodeItem[];
}

export function NodeTimeline({ nodes }: NodeTimelineProps) {
  if (nodes.length === 0) return null;

  return (
    <div className="flex flex-wrap items-center gap-1 rounded-lg border border-control-border bg-control-card/60 px-3 py-2">
      {nodes.map((n, idx) => (
        <div key={n.node} className="flex items-center gap-1">
          {idx > 0 && <ChevronRight className="h-3 w-3 text-slate-600" />}
          <span
            className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] ring-1 ${
              n.status === "completed"
                ? "bg-emerald-500/10 text-emerald-300 ring-emerald-500/30"
                : n.status === "error"
                  ? "bg-rose-500/15 text-rose-300 ring-rose-500/40"
                  : "bg-sky-500/15 text-sky-300 ring-sky-500/40"
            }`}
          >
            {n.status === "completed" ? (
              <CheckCircle2 className="h-3 w-3" />
            ) : n.status === "error" ? (
              <AlertCircle className="h-3 w-3" />
            ) : (
              <Loader2 className="h-3 w-3 animate-spin" />
            )}
            <span>{n.label}</span>
          </span>
        </div>
      ))}
    </div>
  );
}

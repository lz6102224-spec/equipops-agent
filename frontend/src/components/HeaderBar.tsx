import { Activity, BookOpen, Cpu, Database, ShieldAlert } from "lucide-react";
import { useWorkbenchStore } from "../stores/useWorkbenchStore";

export function HeaderBar() {
  const health = useWorkbenchStore((s) => s.health);
  const pdfOpen = useWorkbenchStore((s) => s.pdfOpen);
  const setPdfOpen = useWorkbenchStore((s) => s.setPdfOpen);
  const simulateTelemetryFailure = useWorkbenchStore((s) => s.simulateTelemetryFailure);
  const setSimulateTelemetryFailure = useWorkbenchStore((s) => s.setSimulateTelemetryFailure);

  return (
    <header className="flex h-12 shrink-0 items-center justify-between border-b border-control-border bg-control-panel px-4">
      <div className="flex items-center gap-3">
        <div className="flex h-7 w-7 items-center justify-center rounded-md bg-sky-500/20 text-sky-400 ring-1 ring-sky-500/40">
          <Cpu className="h-4 w-4" />
        </div>
        <div className="flex items-baseline gap-2">
          <h1 className="text-sm font-semibold tracking-wide text-slate-100">
            EquipOps-Agent
          </h1>
          <span className="hidden text-xs text-slate-400 sm:inline">
            工业设备智能运维与诊断工作台
          </span>
        </div>
      </div>

      <div className="flex items-center gap-2 text-xs">
        {health ? (
          <>
            <span className="hidden items-center gap-1 rounded-full bg-emerald-500/15 px-2.5 py-0.5 text-emerald-300 ring-1 ring-emerald-500/30 md:inline-flex">
              <Activity className="h-3 w-3" />
              后端在线
            </span>
            <span className="hidden items-center gap-1 rounded-full bg-slate-800 px-2.5 py-0.5 text-slate-300 ring-1 ring-slate-700 lg:inline-flex">
              <Database className="h-3 w-3 text-sky-400" />
              ckpt: {health.checkpointer}
            </span>
            <span className="hidden items-center gap-1 rounded-full bg-slate-800 px-2.5 py-0.5 text-slate-300 ring-1 ring-slate-700 lg:inline-flex">
              llm: {health.llm_mode}
            </span>
            <span className="hidden items-center gap-1 rounded-full bg-slate-800 px-2.5 py-0.5 text-slate-300 ring-1 ring-slate-700 xl:inline-flex">
              RAG: {health.rag_repo_configured ? "full_rag" : "sample"}
            </span>
          </>
        ) : (
          <span className="rounded-full bg-amber-500/15 px-2.5 py-0.5 text-amber-300 ring-1 ring-amber-500/30">
            连接后端中…
          </span>
        )}

        <button
          type="button"
          onClick={() => setSimulateTelemetryFailure(!simulateTelemetryFailure)}
          title="开启后下次诊断会模拟遥测接口超时，演示优雅降级"
          className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 transition ${
            simulateTelemetryFailure
              ? "bg-amber-500/20 text-amber-300 ring-1 ring-amber-400/50"
              : "bg-slate-800/80 text-slate-300 ring-1 ring-slate-700 hover:bg-slate-700"
          }`}
        >
          <ShieldAlert className="h-3.5 w-3.5" />
          <span className="hidden sm:inline">
            {simulateTelemetryFailure ? "降级模拟: 开" : "降级模拟"}
          </span>
        </button>

        <button
          type="button"
          onClick={() => setPdfOpen(!pdfOpen)}
          className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 transition ${
            pdfOpen
              ? "bg-sky-500/20 text-sky-300 ring-1 ring-sky-400/50"
              : "bg-slate-800/80 text-slate-300 ring-1 ring-slate-700 hover:bg-slate-700"
          }`}
        >
          <BookOpen className="h-3.5 w-3.5" />
          <span className="hidden sm:inline">{pdfOpen ? "收起手册" : "手册溯源"}</span>
        </button>
      </div>
    </header>
  );
}

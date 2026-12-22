import { useState } from "react";
import { AlertTriangle, Flame, History, Play, Zap } from "lucide-react";
import { fetchThreadState, injectFaultScenario } from "../lib/api";
import { useWorkbenchStore } from "../stores/useWorkbenchStore";
import type { FaultScenario } from "../types/protocol";

interface AlertSidebarProps {
  onStartDiagnosis: (params: { message: string; deviceId?: string | null; title?: string }) => void;
}

const SEVERITY_STYLE: Record<string, string> = {
  critical: "bg-rose-500/20 text-rose-300 ring-rose-500/40",
  high: "bg-amber-500/20 text-amber-300 ring-amber-500/40",
  medium: "bg-sky-500/20 text-sky-300 ring-sky-500/40",
  low: "bg-slate-600/30 text-slate-300 ring-slate-500/40",
};

export function AlertSidebar({ onStartDiagnosis }: AlertSidebarProps) {
  const scenarios = useWorkbenchStore((s) => s.scenarios);
  const sessions = useWorkbenchStore((s) => s.sessions);
  const sessionOrder = useWorkbenchStore((s) => s.sessionOrder);
  const activeThreadId = useWorkbenchStore((s) => s.activeThreadId);
  const setActiveThreadId = useWorkbenchStore((s) => s.setActiveThreadId);
  const setSelectedDeviceId = useWorkbenchStore((s) => s.setSelectedDeviceId);
  const hydrateThreadFromServer = useWorkbenchStore((s) => s.hydrateThreadFromServer);

  const [injectingKey, setInjectingKey] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  async function handleInjectAndOptionalDiagnose(scenario: FaultScenario, diagnoseNow: boolean) {
    setInjectingKey(scenario.scenario_key);
    setNotice(null);
    try {
      const res = await injectFaultScenario(scenario.scenario_key);
      setSelectedDeviceId(res.device_id);
      setNotice(`已注入：${res.device_id} (${res.fault_code})`);
      if (diagnoseNow) {
        onStartDiagnosis({
          deviceId: res.device_id,
          message: res.symptom_prompt,
          title: `${res.fault_code} · ${res.device_id}`,
        });
      }
    } catch (err) {
      setNotice(`注入失败：${(err as Error).message}`);
    } finally {
      setInjectingKey(null);
    }
  }

  async function handleSelectSession(threadId: string) {
    setActiveThreadId(threadId);
    try {
      const state = await fetchThreadState(threadId);
      hydrateThreadFromServer(state);
    } catch {
      // keep local session preview if server thread has expired or was reset
    }
  }

  return (
    <aside className="flex h-full w-72 shrink-0 flex-col border-r border-control-border bg-control-panel">
      {/* Fault injection scenarios */}
      <div className="border-b border-control-border px-3 py-2.5">
        <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-200">
          <Flame className="h-3.5 w-3.5 text-amber-400" />
          故障场景一键注入
        </div>
        {notice ? (
          <p className="mt-1 truncate text-[11px] text-emerald-300">{notice}</p>
        ) : (
          <p className="mt-0.5 text-[11px] text-slate-400">
            覆盖 7 本真实手册 + sv660n 演示样章
          </p>
        )}
      </div>

      <div className="flex-1 overflow-y-auto px-2.5 py-2 space-y-2">
        {scenarios.length === 0 ? (
          <div className="rounded-lg border border-dashed border-control-border p-3 text-xs text-slate-400">
            正在加载故障场景…请确认后端 `8000` 端口已启动。
          </div>
        ) : (
          scenarios.map((sc) => {
            const sevClass = SEVERITY_STYLE[sc.severity] ?? SEVERITY_STYLE.medium;
            const busy = injectingKey === sc.scenario_key;
            return (
              <div
                key={sc.scenario_key}
                className="rounded-lg border border-control-border bg-control-card/80 p-2.5 transition hover:border-slate-500/70"
              >
                <div className="flex items-center justify-between gap-1.5">
                  <span
                    className={`rounded px-1.5 py-0.5 text-[10px] font-medium uppercase ring-1 ${sevClass}`}
                  >
                    {sc.severity}
                  </span>
                  <span className="truncate font-mono text-[10px] text-slate-400">
                    {sc.doc_id} · {sc.fault_code}
                  </span>
                </div>
                <p className="mt-1.5 line-clamp-2 text-xs leading-snug text-slate-200">
                  {sc.title}
                </p>
                <div className="mt-2 flex items-center gap-1.5">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => handleInjectAndOptionalDiagnose(sc, false)}
                    className="inline-flex flex-1 items-center justify-center gap-1 rounded bg-slate-800 px-2 py-1 text-[11px] text-slate-300 ring-1 ring-slate-700 transition hover:bg-slate-700 disabled:opacity-50"
                  >
                    <Zap className="h-3 w-3 text-amber-400" />
                    仅注入
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => handleInjectAndOptionalDiagnose(sc, true)}
                    className="inline-flex flex-1 items-center justify-center gap-1 rounded bg-sky-500/20 px-2 py-1 text-[11px] font-medium text-sky-300 ring-1 ring-sky-500/40 transition hover:bg-sky-500/30 disabled:opacity-50"
                  >
                    <Play className="h-3 w-3" />
                    注入并诊断
                  </button>
                </div>
              </div>
            );
          })
        )}

        {/* Recent sessions */}
        <div className="pt-3">
          <div className="mb-1.5 flex items-center gap-1.5 px-1 text-xs font-semibold text-slate-300">
            <History className="h-3.5 w-3.5 text-sky-400" />
            诊断会话历史
          </div>
          {sessionOrder.length === 0 ? (
            <p className="px-1 text-[11px] text-slate-500">暂无会话记录</p>
          ) : (
            <div className="space-y-1">
              {sessionOrder.map((tid) => {
                const s = sessions[tid];
                if (!s) return null;
                const active = tid === activeThreadId;
                return (
                  <button
                    key={tid}
                    type="button"
                    onClick={() => handleSelectSession(tid)}
                    className={`w-full rounded-md px-2.5 py-2 text-left transition ${
                      active
                        ? "bg-sky-500/15 text-sky-200 ring-1 ring-sky-500/40"
                        : "text-slate-300 hover:bg-slate-800/80"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-1">
                      <span className="truncate text-xs font-medium">{s.title}</span>
                      {s.pendingApproval && !s.pendingApproval.submittedDecision && (
                        <AlertTriangle className="h-3 w-3 shrink-0 text-amber-400" />
                      )}
                    </div>
                    <div className="mt-0.5 truncate font-mono text-[10px] text-slate-500">
                      {s.deviceId ?? "未指定设备"} · {tid.slice(0, 8)}
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </aside>
  );
}

import { useEffect, useRef, useState } from "react";
import { Bot, Clock, Cpu, Send, Square, User } from "lucide-react";
import { useWorkbenchStore } from "../stores/useWorkbenchStore";
import { ApprovalCard } from "./ApprovalCard";
import { MarkdownWithCitations } from "./MarkdownWithCitations";
import { NodeTimeline } from "./NodeTimeline";
import { TelemetryChart } from "./TelemetryChart";
import { ToolCallCard } from "./ToolCallCard";

interface ChatWorkspaceProps {
  onStartDiagnosis: (params: { message: string; deviceId?: string | null; title?: string }) => void;
  onResumeWorkflow: (params: {
    threadId: string;
    decision: "approve" | "edit" | "reject" | "clarify";
    editedParams?: Record<string, unknown>;
    clarificationAnswer?: string;
  }) => void;
  onStopStream: () => void;
}

export function ChatWorkspace({
  onStartDiagnosis,
  onResumeWorkflow,
  onStopStream,
}: ChatWorkspaceProps) {
  const devices = useWorkbenchStore((s) => s.devices);
  const selectedDeviceId = useWorkbenchStore((s) => s.selectedDeviceId);
  const setSelectedDeviceId = useWorkbenchStore((s) => s.setSelectedDeviceId);
  const activeThreadId = useWorkbenchStore((s) => s.activeThreadId);
  const sessions = useWorkbenchStore((s) => s.sessions);
  const openCitation = useWorkbenchStore((s) => s.openCitation);

  const [input, setInput] = useState("");
  const scrollEndRef = useRef<HTMLDivElement | null>(null);

  const session = activeThreadId ? sessions[activeThreadId] : null;
  const isStreaming = Boolean(session?.isStreaming);

  useEffect(() => {
    scrollEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [
    session?.answerText,
    session?.tools.length,
    session?.pendingApproval,
    session?.doneMetrics,
  ]);

  function handleSend() {
    const text = input.trim();
    if (!text || isStreaming) return;
    setInput("");
    onStartDiagnosis({
      message: text,
      deviceId: selectedDeviceId || null,
    });
  }

  return (
    <main className="flex h-full min-w-0 flex-1 flex-col bg-control-bg">
      {/* Scrollable diagnostic canvas */}
      <div className="flex-1 overflow-y-auto px-5 py-4">
        {!session ? (
          <div className="mx-auto flex h-full max-w-xl flex-col items-center justify-center text-center">
            <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-sky-500/15 text-sky-400 ring-1 ring-sky-500/30">
              <Bot className="h-6 w-6" />
            </div>
            <h2 className="mt-4 text-base font-semibold text-slate-100">
              准备就绪 · 工业设备智能运维诊断 Agent
            </h2>
            <p className="mt-2 text-xs leading-relaxed text-slate-400">
              点击左侧任意故障场景的 <strong className="text-sky-300">「注入并诊断」</strong>{" "}
              即可体验完整闭环：并行采集遥测 / 工单 / 备件 / 手册 → ECharts 异常曲线 →
              PDF 原文 Bbox 高亮溯源 → HITL 人工审批建单。
            </p>
          </div>
        ) : (
          <div className="mx-auto max-w-4xl space-y-4 pb-6">
            {/* User query bubble */}
            <div className="flex items-start gap-3">
              <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-slate-800 text-slate-300 ring-1 ring-slate-700">
                <User className="h-4 w-4" />
              </div>
              <div className="min-w-0 flex-1 rounded-lg border border-control-border bg-control-panel px-4 py-2.5 text-sm text-slate-100">
                <div className="mb-1 flex items-center gap-2 text-[11px] text-slate-400">
                  <span className="font-mono">{session.deviceId ?? "未指定设备"}</span>
                  <span>·</span>
                  <span className="font-mono">thread: {session.threadId.slice(0, 10)}</span>
                </div>
                <p className="whitespace-pre-wrap">{session.userMessage}</p>
              </div>
            </div>

            {/* Agent streaming container */}
            <div className="flex items-start gap-3">
              <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-sky-500/20 text-sky-400 ring-1 ring-sky-500/40">
                <Bot className="h-4 w-4" />
              </div>
              <div className="min-w-0 flex-1 space-y-3">
                <NodeTimeline nodes={session.nodes} />

                {session.tools.length > 0 && (
                  <div className="grid gap-2 sm:grid-cols-2">
                    {session.tools.map((tool) => (
                      <ToolCallCard key={tool.call_id} tool={tool} />
                    ))}
                  </div>
                )}

                {session.uiChart && <TelemetryChart chart={session.uiChart} />}

                {session.answerText && (
                  <div className="rounded-lg border border-control-border bg-control-panel px-4 py-3">
                    <MarkdownWithCitations
                      text={session.answerText}
                      citations={session.citations}
                      onCitationClick={openCitation}
                    />
                  </div>
                )}

                {session.pendingApproval && (
                  <ApprovalCard
                    key={`${session.threadId}-${session.pendingApproval.action_type}-${session.pendingApproval.approval_token}`}
                    approval={session.pendingApproval}
                    disabled={isStreaming}
                    onSubmitApproval={({ decision, editedParams }) =>
                      onResumeWorkflow({
                        threadId: session.threadId,
                        decision,
                        editedParams,
                      })
                    }
                    onSubmitClarification={(answer) =>
                      onResumeWorkflow({
                        threadId: session.threadId,
                        decision: "clarify",
                        clarificationAnswer: answer,
                      })
                    }
                  />
                )}

                {session.errorMessage && (
                  <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-200">
                    {session.errorMessage}
                  </div>
                )}

                {session.doneMetrics && (
                  <div className="flex flex-wrap items-center gap-3 rounded-md bg-slate-900/70 px-3 py-1.5 font-mono text-[11px] text-slate-400 ring-1 ring-control-border">
                    <span className="inline-flex items-center gap-1">
                      <Clock className="h-3 w-3 text-sky-400" />
                      TTFT: {session.doneMetrics.ttft_ms?.toFixed(1) ?? "-"} ms
                    </span>
                    <span>总耗时: {session.doneMetrics.total_ms?.toFixed(1) ?? "-"} ms</span>
                    <span className="inline-flex items-center gap-1">
                      <Cpu className="h-3 w-3 text-emerald-400" />
                      tokens: {session.doneMetrics.token_usage.prompt_tokens ?? 0} in /{" "}
                      {session.doneMetrics.token_usage.completion_tokens ?? 0} out
                      (fast×{session.doneMetrics.token_usage.fast_calls ?? 0}, main×
                      {session.doneMetrics.token_usage.main_calls ?? 0})
                    </span>
                    {session.doneMetrics.degraded_tools.length > 0 && (
                      <span className="text-amber-300">
                        降级: {session.doneMetrics.degraded_tools.join(", ")}
                      </span>
                    )}
                  </div>
                )}
              </div>
            </div>

            <div ref={scrollEndRef} />
          </div>
        )}
      </div>

      {/* Bottom composer */}
      <div className="shrink-0 border-t border-control-border bg-control-panel px-4 py-3">
        <div className="mx-auto flex max-w-4xl items-end gap-2">
          <select
            value={selectedDeviceId}
            onChange={(e) => setSelectedDeviceId(e.target.value)}
            className="h-10 shrink-0 rounded-lg border border-control-border bg-slate-900 px-2.5 text-xs text-slate-200 focus:border-sky-400 focus:outline-none"
          >
            <option value="">自动识别设备</option>
            {devices.map((d) => (
              <option key={d.id} value={d.id}>
                {d.id} · {d.name}
              </option>
            ))}
          </select>

          <textarea
            rows={1}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                handleSend();
              }
            }}
            placeholder="输入故障码或运行异常（例如：F07011 报过温怎么排查）…"
            className="min-h-[40px] max-h-28 flex-1 resize-none rounded-lg border border-control-border bg-slate-900 px-3 py-2.5 text-xs text-slate-100 placeholder-slate-500 focus:border-sky-400 focus:outline-none"
          />

          {isStreaming ? (
            <button
              type="button"
              onClick={onStopStream}
              className="inline-flex h-10 shrink-0 items-center gap-1.5 rounded-lg bg-rose-500/20 px-4 text-xs font-medium text-rose-200 ring-1 ring-rose-500/40 transition hover:bg-rose-500/30"
            >
              <Square className="h-3.5 w-3.5 fill-current" />
              停止
            </button>
          ) : (
            <button
              type="button"
              disabled={!input.trim()}
              onClick={handleSend}
              className="inline-flex h-10 shrink-0 items-center gap-1.5 rounded-lg bg-sky-500 px-4 text-xs font-semibold text-slate-950 transition hover:bg-sky-400 disabled:opacity-45"
            >
              <Send className="h-3.5 w-3.5" />
              诊断
            </button>
          )}
        </div>
      </div>
    </main>
  );
}

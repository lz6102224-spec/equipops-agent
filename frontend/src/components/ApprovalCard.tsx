import { useState } from "react";
import { Check, HelpCircle, Minus, Plus, ShieldCheck, Trash2, X } from "lucide-react";
import type { PendingApprovalState } from "../types/protocol";

interface SparePartEntry {
  part_code: string;
  qty: number;
}

interface ApprovalCardProps {
  approval: PendingApprovalState;
  disabled?: boolean;
  onSubmitApproval: (params: {
    decision: "approve" | "edit" | "reject";
    editedParams?: Record<string, unknown>;
  }) => void;
  onSubmitClarification: (answer: string) => void;
}

export function ApprovalCard({
  approval,
  disabled = false,
  onSubmitApproval,
  onSubmitClarification,
}: ApprovalCardProps) {
  const isClarification = approval.action_type === "clarification";
  const initialParams = approval.params ?? {};

  const [clarifyText, setClarifyText] = useState("");
  const [title, setTitle] = useState(String(initialParams.title ?? ""));
  const [severity, setSeverity] = useState(String(initialParams.severity ?? "high"));
  const [faultCode, setFaultCode] = useState(String(initialParams.fault_code ?? ""));
  const [summary, setSummary] = useState(String(initialParams.diagnosis_summary ?? ""));
  const [parts, setParts] = useState<SparePartEntry[]>(
    Array.isArray(initialParams.spare_parts)
      ? (initialParams.spare_parts as SparePartEntry[]).map((p) => ({
          part_code: String(p.part_code ?? ""),
          qty: Number(p.qty ?? 1),
        }))
      : [],
  );
  const [newPartCode, setNewPartCode] = useState("");

  const locked = disabled || Boolean(approval.submittedDecision);

  if (isClarification) {
    return (
      <div className="rounded-lg border border-sky-500/40 bg-sky-500/10 p-4">
        <div className="flex items-center gap-2 text-sm font-semibold text-sky-300">
          <HelpCircle className="h-4 w-4" />
          需要现场补充信息（流程已挂起）
        </div>
        <p className="mt-2 text-xs leading-relaxed text-slate-200">
          {String(initialParams.question ?? "请补充现场故障现象。")}
        </p>
        <div className="mt-3 flex gap-2">
          <input
            type="text"
            disabled={locked}
            value={clarifyText}
            onChange={(e) => setClarifyText(e.target.value)}
            placeholder="例如：启动时机械密封位置有轻微干磨响声，压力波动…"
            className="flex-1 rounded-md border border-control-border bg-slate-900 px-3 py-1.5 text-xs text-slate-100 placeholder-slate-500 focus:border-sky-400 focus:outline-none disabled:opacity-60"
          />
          <button
            type="button"
            disabled={locked || !clarifyText.trim()}
            onClick={() => onSubmitClarification(clarifyText.trim())}
            className="rounded-md bg-sky-500 px-3 py-1.5 text-xs font-medium text-slate-950 transition hover:bg-sky-400 disabled:opacity-50"
          >
            提交现场信息
          </button>
        </div>
      </div>
    );
  }

  function hasEdits(): boolean {
    const origParts = JSON.stringify(initialParams.spare_parts ?? []);
    return (
      title !== String(initialParams.title ?? "") ||
      severity !== String(initialParams.severity ?? "high") ||
      faultCode !== String(initialParams.fault_code ?? "") ||
      summary !== String(initialParams.diagnosis_summary ?? "") ||
      JSON.stringify(parts) !== origParts
    );
  }

  function handleApproveOrEdit() {
    if (hasEdits()) {
      onSubmitApproval({
        decision: "edit",
        editedParams: {
          title,
          severity,
          fault_code: faultCode || null,
          diagnosis_summary: summary,
          spare_parts: parts,
        },
      });
    } else {
      onSubmitApproval({ decision: "approve" });
    }
  }

  function handleAddPart() {
    const code = newPartCode.trim().toUpperCase();
    if (!code) return;
    setParts((prev) => [...prev, { part_code: code, qty: 1 }]);
    setNewPartCode("");
  }

  return (
    <div className="rounded-lg border border-amber-500/45 bg-amber-500/10 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-sm font-semibold text-amber-300">
          <ShieldCheck className="h-4 w-4" />
          高危写操作人工审批（HITL · 已持久化挂起）
        </div>
        <span className="rounded bg-rose-500/20 px-2 py-0.5 font-mono text-[10px] uppercase text-rose-300 ring-1 ring-rose-500/40">
          risk: {approval.risk_level}
        </span>
      </div>

      <div className="mt-3 grid gap-2.5 sm:grid-cols-2">
        <label className="block text-xs">
          <span className="mb-1 block text-slate-400">工单标题</span>
          <input
            type="text"
            disabled={locked}
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            className="w-full rounded-md border border-control-border bg-slate-900 px-2.5 py-1.5 text-xs text-slate-100 focus:border-amber-400 focus:outline-none disabled:opacity-60"
          />
        </label>

        <div className="grid grid-cols-2 gap-2">
          <label className="block text-xs">
            <span className="mb-1 block text-slate-400">优先级</span>
            <select
              disabled={locked}
              value={severity}
              onChange={(e) => setSeverity(e.target.value)}
              className="w-full rounded-md border border-control-border bg-slate-900 px-2 py-1.5 text-xs text-slate-100 focus:border-amber-400 focus:outline-none disabled:opacity-60"
            >
              <option value="low">low</option>
              <option value="medium">medium</option>
              <option value="high">high</option>
              <option value="critical">critical</option>
            </select>
          </label>

          <label className="block text-xs">
            <span className="mb-1 block text-slate-400">故障码</span>
            <input
              type="text"
              disabled={locked}
              value={faultCode}
              onChange={(e) => setFaultCode(e.target.value)}
              className="w-full rounded-md border border-control-border bg-slate-900 px-2.5 py-1.5 font-mono text-xs text-slate-100 focus:border-amber-400 focus:outline-none disabled:opacity-60"
            />
          </label>
        </div>
      </div>

      <label className="mt-2.5 block text-xs">
        <span className="mb-1 block text-slate-400">诊断摘要</span>
        <textarea
          rows={2}
          disabled={locked}
          value={summary}
          onChange={(e) => setSummary(e.target.value)}
          className="w-full rounded-md border border-control-border bg-slate-900 px-2.5 py-1.5 text-xs text-slate-100 focus:border-amber-400 focus:outline-none disabled:opacity-60"
        />
      </label>

      <div className="mt-2.5">
        <span className="mb-1 block text-xs text-slate-400">申领备件清单</span>
        <div className="space-y-1.5">
          {parts.map((p, idx) => (
            <div
              key={`${p.part_code}-${idx}`}
              className="flex items-center justify-between rounded bg-slate-900/80 px-2.5 py-1 text-xs ring-1 ring-control-border"
            >
              <span className="font-mono text-slate-200">{p.part_code}</span>
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  disabled={locked || p.qty <= 1}
                  onClick={() =>
                    setParts((prev) =>
                      prev.map((item, i) => (i === idx ? { ...item, qty: item.qty - 1 } : item)),
                    )
                  }
                  className="rounded bg-slate-800 p-0.5 text-slate-300 hover:bg-slate-700 disabled:opacity-40"
                >
                  <Minus className="h-3 w-3" />
                </button>
                <span className="w-6 text-center font-mono text-slate-100">{p.qty}</span>
                <button
                  type="button"
                  disabled={locked}
                  onClick={() =>
                    setParts((prev) =>
                      prev.map((item, i) => (i === idx ? { ...item, qty: item.qty + 1 } : item)),
                    )
                  }
                  className="rounded bg-slate-800 p-0.5 text-slate-300 hover:bg-slate-700 disabled:opacity-40"
                >
                  <Plus className="h-3 w-3" />
                </button>
                <button
                  type="button"
                  disabled={locked}
                  onClick={() => setParts((prev) => prev.filter((_, i) => i !== idx))}
                  className="ml-1 rounded p-0.5 text-rose-400 hover:bg-rose-500/20 disabled:opacity-40"
                >
                  <Trash2 className="h-3 w-3" />
                </button>
              </div>
            </div>
          ))}

          {!locked && (
            <div className="flex gap-1.5 pt-1">
              <input
                type="text"
                value={newPartCode}
                onChange={(e) => setNewPartCode(e.target.value)}
                placeholder="新增备件编码，如 FAN-G120-PM240"
                className="flex-1 rounded bg-slate-900 px-2.5 py-1 font-mono text-[11px] text-slate-200 ring-1 ring-control-border placeholder-slate-500 focus:outline-none focus:ring-amber-400"
              />
              <button
                type="button"
                onClick={handleAddPart}
                className="rounded bg-slate-800 px-2.5 py-1 text-[11px] text-slate-200 ring-1 ring-slate-700 hover:bg-slate-700"
              >
                添加
              </button>
            </div>
          )}
        </div>
      </div>

      <div className="mt-3.5 flex items-center justify-end gap-2">
        {approval.submittedDecision ? (
          <span className="rounded-full bg-emerald-500/15 px-3 py-1 text-xs text-emerald-300 ring-1 ring-emerald-500/30">
            已提交决策：{approval.submittedDecision}
          </span>
        ) : (
          <>
            <button
              type="button"
              disabled={locked}
              onClick={() => onSubmitApproval({ decision: "reject" })}
              className="inline-flex items-center gap-1 rounded-md bg-rose-500/20 px-3 py-1.5 text-xs font-medium text-rose-200 ring-1 ring-rose-500/40 transition hover:bg-rose-500/30 disabled:opacity-50"
            >
              <X className="h-3.5 w-3.5" />
              驳回
            </button>
            <button
              type="button"
              disabled={locked}
              onClick={handleApproveOrEdit}
              className="inline-flex items-center gap-1 rounded-md bg-emerald-500 px-3 py-1.5 text-xs font-semibold text-slate-950 transition hover:bg-emerald-400 disabled:opacity-50"
            >
              <Check className="h-3.5 w-3.5" />
              {hasEdits() ? "按修改参数批准执行" : "批准执行"}
            </button>
          </>
        )}
      </div>
    </div>
  );
}

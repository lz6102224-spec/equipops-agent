import { create } from "zustand";
import type {
  AlertEventItem,
  Citation,
  DeviceSummary,
  DiagnosisSession,
  FaultScenario,
  HealthResponse,
  PendingApprovalState,
  SseEvent,
  ThreadStateResponse,
} from "../types/protocol";

const STORAGE_KEY = "equipops_recent_sessions_v1";

interface PersistedSessionMeta {
  threadId: string;
  title: string;
  deviceId: string | null;
  userMessage: string;
  createdAt: string;
}

function loadPersistedMeta(): PersistedSessionMeta[] {
  try {
    if (typeof window === "undefined" || !window.localStorage) return [];
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw) as unknown;
    return Array.isArray(parsed) ? (parsed.slice(0, 20) as PersistedSessionMeta[]) : [];
  } catch {
    return [];
  }
}

function savePersistedMeta(sessions: Record<string, DiagnosisSession>, order: string[]): void {
  try {
    if (typeof window === "undefined" || !window.localStorage) return;
    const metas: PersistedSessionMeta[] = order
      .map((id) => sessions[id])
      .filter((s): s is DiagnosisSession => Boolean(s))
      .slice(0, 20)
      .map((s) => ({
        threadId: s.threadId,
        title: s.title,
        deviceId: s.deviceId,
        userMessage: s.userMessage,
        createdAt: s.createdAt,
      }));
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(metas));
  } catch {
    // ignore storage quota errors
  }
}

export function createEmptySession(
  threadId: string,
  userMessage: string,
  deviceId: string | null,
  title?: string,
): DiagnosisSession {
  return {
    threadId,
    title: title || (userMessage.length > 26 ? `${userMessage.slice(0, 26)}…` : userMessage),
    deviceId,
    userMessage,
    createdAt: new Date().toISOString(),
    nodes: [],
    tools: [],
    uiChart: null,
    citations: [],
    answerText: "",
    pendingApproval: null,
    doneMetrics: null,
    errorMessage: null,
    isStreaming: false,
  };
}

/** Pure reducer applying a single typed SSE event onto a DiagnosisSession. */
export function reduceSessionEvent(session: DiagnosisSession, event: SseEvent): DiagnosisSession {
  switch (event.event) {
    case "node_status": {
      const idx = session.nodes.findIndex((n) => n.node === event.node);
      const nextNodes = [...session.nodes];
      if (idx === -1) {
        nextNodes.push({ node: event.node, label: event.label, status: event.status });
      } else {
        nextNodes[idx] = { node: event.node, label: event.label, status: event.status };
      }
      return { ...session, nodes: nextNodes };
    }
    case "tool_call": {
      if (session.tools.some((t) => t.call_id === event.call_id)) {
        return session;
      }
      return {
        ...session,
        tools: [
          ...session.tools,
          {
            call_id: event.call_id,
            tool_name: event.tool_name,
            args: event.args,
            status: "running",
          },
        ],
      };
    }
    case "tool_result": {
      const idx = session.tools.findIndex((t) => t.call_id === event.call_id);
      const nextTools = [...session.tools];
      if (idx === -1) {
        nextTools.push({
          call_id: event.call_id,
          tool_name: event.tool_name,
          args: {},
          status: "done",
          duration_ms: event.duration_ms,
          summary: event.summary,
          degraded: event.degraded,
        });
      } else {
        nextTools[idx] = {
          ...nextTools[idx],
          status: "done",
          duration_ms: event.duration_ms,
          summary: event.summary,
          degraded: event.degraded,
        };
      }
      return { ...session, tools: nextTools };
    }
    case "ui_chart":
      return { ...session, uiChart: event };
    case "citation_map":
      return { ...session, citations: event.citations };
    case "answer_delta":
      return { ...session, answerText: session.answerText + event.content };
    case "approval_required":
      return {
        ...session,
        pendingApproval: {
          ...event,
          submittedDecision: undefined,
        },
      };
    case "done":
      return {
        ...session,
        doneMetrics: event,
        isStreaming: false,
      };
    case "error":
      return {
        ...session,
        errorMessage: `[${event.code}] ${event.message}`,
        isStreaming: false,
      };
    default:
      return session;
  }
}

export interface WorkbenchState {
  health: HealthResponse | null;
  devices: DeviceSummary[];
  alerts: AlertEventItem[];
  scenarios: FaultScenario[];
  selectedDeviceId: string;
  simulateTelemetryFailure: boolean;

  sessions: Record<string, DiagnosisSession>;
  sessionOrder: string[];
  activeThreadId: string | null;

  pdfOpen: boolean;
  activeCitation: Citation | null;

  setHealth: (health: HealthResponse | null) => void;
  setDevices: (devices: DeviceSummary[]) => void;
  setAlertsData: (alerts: AlertEventItem[], scenarios: FaultScenario[]) => void;
  setSelectedDeviceId: (deviceId: string) => void;
  setSimulateTelemetryFailure: (enabled: boolean) => void;

  startSession: (threadId: string, userMessage: string, deviceId: string | null, title?: string) => void;
  setSessionStreaming: (threadId: string, isStreaming: boolean) => void;
  applySseEvent: (threadId: string, event: SseEvent) => void;
  appendAnswerBatch: (threadId: string, text: string) => void;
  markApprovalSubmitted: (
    threadId: string,
    decision: "approve" | "edit" | "reject" | "clarify",
  ) => void;
  setActiveThreadId: (threadId: string | null) => void;
  hydrateThreadFromServer: (state: ThreadStateResponse) => void;

  openCitation: (citation: Citation) => void;
  setPdfOpen: (open: boolean) => void;
}

const initialMetas = loadPersistedMeta();
const initialSessions: Record<string, DiagnosisSession> = {};
const initialOrder: string[] = [];
for (const meta of initialMetas) {
  initialSessions[meta.threadId] = {
    ...createEmptySession(meta.threadId, meta.userMessage, meta.deviceId, meta.title),
    createdAt: meta.createdAt,
  };
  initialOrder.push(meta.threadId);
}

export const useWorkbenchStore = create<WorkbenchState>((set, get) => ({
  health: null,
  devices: [],
  alerts: [],
  scenarios: [],
  selectedDeviceId: "INV-G120-01",
  simulateTelemetryFailure: false,

  sessions: initialSessions,
  sessionOrder: initialOrder,
  activeThreadId: initialOrder[0] ?? null,

  pdfOpen: false,
  activeCitation: null,

  setHealth: (health) => set({ health }),
  setDevices: (devices) => set({ devices }),
  setAlertsData: (alerts, scenarios) => set({ alerts, scenarios }),
  setSelectedDeviceId: (selectedDeviceId) => set({ selectedDeviceId }),
  setSimulateTelemetryFailure: (simulateTelemetryFailure) => set({ simulateTelemetryFailure }),

  startSession: (threadId, userMessage, deviceId, title) => {
    const nextSession: DiagnosisSession = {
      ...createEmptySession(threadId, userMessage, deviceId, title),
      isStreaming: true,
    };
    const nextSessions = { ...get().sessions, [threadId]: nextSession };
    const nextOrder = [threadId, ...get().sessionOrder.filter((id) => id !== threadId)];
    savePersistedMeta(nextSessions, nextOrder);
    set({
      sessions: nextSessions,
      sessionOrder: nextOrder,
      activeThreadId: threadId,
    });
  },

  setSessionStreaming: (threadId, isStreaming) => {
    const cur = get().sessions[threadId];
    if (!cur) return;
    set({
      sessions: {
        ...get().sessions,
        [threadId]: { ...cur, isStreaming },
      },
    });
  },

  applySseEvent: (threadId, event) => {
    const cur = get().sessions[threadId];
    if (!cur) return;
    const updated = reduceSessionEvent(cur, event);
    set({
      sessions: {
        ...get().sessions,
        [threadId]: updated,
      },
    });
  },

  appendAnswerBatch: (threadId, text) => {
    if (!text) return;
    const cur = get().sessions[threadId];
    if (!cur) return;
    set({
      sessions: {
        ...get().sessions,
        [threadId]: { ...cur, answerText: cur.answerText + text },
      },
    });
  },

  markApprovalSubmitted: (threadId, decision) => {
    const cur = get().sessions[threadId];
    if (!cur || !cur.pendingApproval) return;
    set({
      sessions: {
        ...get().sessions,
        [threadId]: {
          ...cur,
          pendingApproval: {
            ...cur.pendingApproval,
            submittedDecision: decision,
          },
        },
      },
    });
  },

  setActiveThreadId: (activeThreadId) => set({ activeThreadId }),

  hydrateThreadFromServer: (server) => {
    const existing = get().sessions[server.thread_id];
    const base =
      existing ??
      createEmptySession(
        server.thread_id,
        `会话 ${server.thread_id.slice(0, 8)}`,
        server.device_id,
      );

    let pendingApproval: PendingApprovalState | null = null;
    if (server.pending_interrupt) {
      const intr = server.pending_interrupt;
      const isClarify = intr.interrupt_type === "clarification";
      pendingApproval = {
        event: "approval_required",
        thread_id: server.thread_id,
        approval_token: String(intr.approval_token ?? ""),
        action_type: isClarify
          ? "clarification"
          : String(intr.action_type ?? "create_maintenance_order"),
        risk_level: (intr.risk_level as "medium" | "high" | "critical") ?? "high",
        params: isClarify
          ? { question: String(intr.question ?? "请补充现场信息") }
          : ((intr.params as Record<string, unknown>) ?? {}),
      };
    }

    const tools = (server.tool_events ?? []).map((ev) => ({
      call_id: ev.call_id,
      tool_name: ev.tool_name,
      args: ev.args ?? {},
      status: "done" as const,
      duration_ms: ev.duration_ms,
      summary: ev.summary,
      degraded: ev.degraded,
    }));

    const nextSessions = {
      ...get().sessions,
      [server.thread_id]: {
        ...base,
        deviceId: server.device_id ?? base.deviceId,
        answerText: server.answer_text || base.answerText,
        citations: server.rag_citations.length ? server.rag_citations : base.citations,
        tools: tools.length ? tools : base.tools,
        pendingApproval,
        isStreaming: false,
      },
    };
    set({ sessions: nextSessions });
  },

  openCitation: (citation) => set({ activeCitation: citation, pdfOpen: true }),
  setPdfOpen: (pdfOpen) => set({ pdfOpen }),
}));

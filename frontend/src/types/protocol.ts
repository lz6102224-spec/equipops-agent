export interface Citation {
  citation_id: number;
  doc_id: string;
  doc_name: string;
  section: string;
  page_num: number;
  norm_bboxes: number[][];
  snippet: string;
  score?: number | null;
}

export interface TelemetrySeriesPayload {
  metric_name: string;
  metric_label: string;
  unit: string;
  threshold_low?: number | null;
  threshold_high?: number | null;
  timestamps: string[];
  values: number[];
}

export interface NodeStatusEvent {
  event: "node_status";
  node: string;
  label: string;
  status: "running" | "completed" | "skipped" | "error";
}

export interface ToolCallEvent {
  event: "tool_call";
  call_id: string;
  tool_name: string;
  args: Record<string, unknown>;
}

export interface ToolResultEvent {
  event: "tool_result";
  call_id: string;
  tool_name: string;
  duration_ms: number;
  summary: string;
  degraded: boolean;
}

export interface UiChartEvent {
  event: "ui_chart";
  title: string;
  device_id: string;
  series: TelemetrySeriesPayload[];
}

export interface CitationMapEvent {
  event: "citation_map";
  citations: Citation[];
}

export interface AnswerDeltaEvent {
  event: "answer_delta";
  content: string;
}

export interface ApprovalRequiredEvent {
  event: "approval_required";
  thread_id: string;
  approval_token: string;
  action_type: string;
  risk_level: "medium" | "high" | "critical";
  params: Record<string, unknown>;
}

export interface DoneEvent {
  event: "done";
  thread_id: string;
  ttft_ms?: number | null;
  total_ms?: number | null;
  token_usage: Record<string, number>;
  degraded_tools: string[];
}

export interface ErrorEvent {
  event: "error";
  code: string;
  message: string;
  recoverable: boolean;
}

export type SseEvent =
  | NodeStatusEvent
  | ToolCallEvent
  | ToolResultEvent
  | UiChartEvent
  | CitationMapEvent
  | AnswerDeltaEvent
  | ApprovalRequiredEvent
  | DoneEvent
  | ErrorEvent;

export interface HealthResponse {
  status: string;
  checkpointer: string;
  cache: string;
  llm_mode: string;
  rag_repo_configured: boolean;
  mcp_transport_mode: string;
}

export interface DeviceSummary {
  id: string;
  name: string;
  category: string;
  brand: string;
  model: string;
  line_name: string;
  doc_id: string;
  status: "normal" | "warning" | "critical" | string;
}

export interface FaultScenario {
  scenario_key: string;
  device_id: string;
  doc_id: string;
  fault_code: string;
  severity: "low" | "medium" | "high" | "critical" | string;
  title: string;
  symptom_prompt: string;
}

export interface AlertEventItem {
  id: number;
  scenario_key: string;
  device_id: string;
  fault_code: string | null;
  severity: string;
  title: string;
  symptom_prompt: string;
  status: string;
  triggered_at: string | null;
}

export interface AlertsResponse {
  ok: boolean;
  alerts: AlertEventItem[];
  scenarios: FaultScenario[];
}

export interface ThreadStateResponse {
  ok: boolean;
  thread_id: string;
  device_id: string | null;
  doc_id: string | null;
  intent: string | null;
  answer_text: string;
  rag_citations: Citation[];
  tool_events: Array<{
    call_id: string;
    tool_name: string;
    args: Record<string, unknown>;
    duration_ms: number;
    summary: string;
    degraded: boolean;
  }>;
  degraded_tools: string[];
  execution_result: Record<string, unknown> | null;
  pending_interrupt: Record<string, unknown> | null;
  next: string[];
}

export interface NodeItem {
  node: string;
  label: string;
  status: "running" | "completed" | "skipped" | "error";
}

export interface ToolCardItem {
  call_id: string;
  tool_name: string;
  args: Record<string, unknown>;
  status: "running" | "done";
  duration_ms?: number;
  summary?: string;
  degraded?: boolean;
}

export interface PendingApprovalState extends ApprovalRequiredEvent {
  submittedDecision?: "approve" | "edit" | "reject" | "clarify";
}

export interface DiagnosisSession {
  threadId: string;
  title: string;
  deviceId: string | null;
  userMessage: string;
  createdAt: string;
  nodes: NodeItem[];
  tools: ToolCardItem[];
  uiChart: UiChartEvent | null;
  citations: Citation[];
  answerText: string;
  pendingApproval: PendingApprovalState | null;
  doneMetrics: DoneEvent | null;
  errorMessage: string | null;
  isStreaming: boolean;
}

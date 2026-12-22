import type {
  AlertsResponse,
  DeviceSummary,
  HealthResponse,
  ThreadStateResponse,
} from "../types/protocol";

const API_BASE = "";

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(`${API_BASE}${url}`, {
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    ...init,
  });
  if (!resp.ok) {
    const detail = await resp.text().catch(() => "");
    throw new Error(`HTTP ${resp.status}: ${detail || resp.statusText}`);
  }
  return (await resp.json()) as T;
}

export function fetchHealth(): Promise<HealthResponse> {
  return requestJson<HealthResponse>("/api/health");
}

export function fetchDevices(): Promise<{ ok: boolean; count: number; devices: DeviceSummary[] }> {
  return requestJson("/api/devices");
}

export function fetchAlerts(): Promise<AlertsResponse> {
  return requestJson<AlertsResponse>("/api/alerts");
}

export function injectFaultScenario(scenarioKey: string): Promise<{
  ok: boolean;
  scenario_key: string;
  device_id: string;
  doc_id: string;
  fault_code: string;
  severity: string;
  title: string;
  symptom_prompt: string;
}> {
  return requestJson("/api/alerts/inject", {
    method: "POST",
    body: JSON.stringify({ scenario_key: scenarioKey }),
  });
}

export function fetchThreadState(threadId: string): Promise<ThreadStateResponse> {
  return requestJson<ThreadStateResponse>(`/api/threads/${encodeURIComponent(threadId)}/state`);
}

export function getPdfUrl(docId: string): string {
  return `${API_BASE}/api/docs/${encodeURIComponent(docId)}/pdf`;
}

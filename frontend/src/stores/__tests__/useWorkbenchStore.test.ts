import { describe, expect, it } from "vitest";
import { createEmptySession, reduceSessionEvent, useWorkbenchStore } from "../useWorkbenchStore";
import type { SseEvent } from "../../types/protocol";

describe("reduceSessionEvent & useWorkbenchStore", () => {
  it("reduces full SSE diagnosis sequence into structured session state", () => {
    let session = createEmptySession("t-100", "F07011 电机过温", "INV-G120-01");

    const seq: SseEvent[] = [
      { event: "node_status", node: "router", label: "意图识别", status: "running" },
      { event: "node_status", node: "router", label: "意图识别", status: "completed" },
      { event: "tool_call", call_id: "c1", tool_name: "query_telemetry", args: { device_id: "INV-G120-01" } },
      { event: "tool_result", call_id: "c1", tool_name: "query_telemetry", duration_ms: 12.3, summary: "越限 2 项", degraded: false },
      {
        event: "ui_chart",
        title: "遥测曲线",
        device_id: "INV-G120-01",
        series: [
          {
            metric_name: "motor_temp_c",
            metric_label: "电机温度",
            unit: "°C",
            threshold_high: 115,
            timestamps: ["2026-12-21T01:00:00Z"],
            values: [132.1],
          },
        ],
      },
      {
        event: "citation_map",
        citations: [
          {
            citation_id: 1,
            doc_id: "g120",
            doc_name: "SINAMICS G120",
            section: "4.2 故障和报警列表",
            page_num: 771,
            norm_bboxes: [[0.27, 0.5, 0.79, 0.84]],
            snippet: "F07011 电机超温",
          },
        ],
      },
      { event: "answer_delta", content: "初判散热故障 " },
      { event: "answer_delta", content: "[1]" },
      {
        event: "approval_required",
        thread_id: "t-100",
        approval_token: "sig-tok",
        action_type: "create_maintenance_order",
        risk_level: "critical",
        params: { title: "更换风扇" },
      },
      {
        event: "done",
        thread_id: "t-100",
        ttft_ms: 180,
        total_ms: 640,
        token_usage: { prompt_tokens: 100, completion_tokens: 50, fast_calls: 2, main_calls: 1 },
        degraded_tools: [],
      },
    ];

    for (const ev of seq) {
      session = reduceSessionEvent(session, ev);
    }

    expect(session.nodes).toHaveLength(1);
    expect(session.nodes[0].status).toBe("completed");
    expect(session.tools).toHaveLength(1);
    expect(session.tools[0].status).toBe("done");
    expect(session.uiChart?.series[0].values).toEqual([132.1]);
    expect(session.citations[0].page_num).toBe(771);
    expect(session.answerText).toBe("初判散热故障 [1]");
    expect(session.pendingApproval?.approval_token).toBe("sig-tok");
    expect(session.doneMetrics?.ttft_ms).toBe(180);
    expect(session.isStreaming).toBe(false);
  });

  it("opens right PDF drawer when citation is selected", () => {
    const store = useWorkbenchStore.getState();
    store.openCitation({
      citation_id: 1,
      doc_id: "g120",
      doc_name: "SINAMICS G120",
      section: "4.2 故障和报警列表",
      page_num: 771,
      norm_bboxes: [[0.27, 0.5, 0.79, 0.84]],
      snippet: "F07011",
    });
    const next = useWorkbenchStore.getState();
    expect(next.pdfOpen).toBe(true);
    expect(next.activeCitation?.page_num).toBe(771);
  });
});

import { describe, expect, it } from "vitest";
import { createSseParser } from "../sseParser";
import type { SseEvent } from "../../types/protocol";

describe("createSseParser", () => {
  it("handles arbitrary chunk splits across event boundaries and UTF-8 text", () => {
    const events: SseEvent[] = [];
    const parser = createSseParser((e) => events.push(e));

    parser.feed('event: node_st');
    parser.feed('atus\ndata: {"node":"router","label":"意图识别","status":"running"}\n\n');
    parser.feed('event: answer_delta\r\ndata: {"content":"电机过温 [1]"}\r\n\r\n');
    parser.feed('event: done\ndata: {"thread_id":"t1","ttft_ms":12.5,"total_ms":48.2,"token_usage":{},"degraded_tools":[]}');
    parser.flush();

    expect(events).toHaveLength(3);
    expect(events[0]).toEqual({
      event: "node_status",
      node: "router",
      label: "意图识别",
      status: "running",
    });
    expect(events[1]).toEqual({
      event: "answer_delta",
      content: "电机过温 [1]",
    });
    expect(events[2]).toMatchObject({
      event: "done",
      thread_id: "t1",
      ttft_ms: 12.5,
    });
  });

  it("handles multiple events inside a single chunk and tolerates malformed JSON", () => {
    const events: SseEvent[] = [];
    const parser = createSseParser((e) => events.push(e));

    const chunk =
      'event: tool_call\ndata: {"call_id":"c1","tool_name":"query_telemetry","args":{"device_id":"INV-G120-01"}}\n\n' +
      'event: tool_result\ndata: {not-valid-json}\n\n' +
      'event: unknown_custom\ndata: {"foo":"bar"}\n\n' +
      ': heartbeat comment\n\n' +
      'event: tool_result\ndata: {"call_id":"c1","tool_name":"query_telemetry","duration_ms":9.4,"summary":"ok","degraded":false}\n\n';

    parser.feed(chunk);
    parser.flush();

    expect(events).toHaveLength(3);
    expect(events[0].event).toBe("tool_call");
    expect(events[1].event).toBe("error");
    expect(events[2]).toMatchObject({
      event: "tool_result",
      call_id: "c1",
      duration_ms: 9.4,
      degraded: false,
    });
  });
});

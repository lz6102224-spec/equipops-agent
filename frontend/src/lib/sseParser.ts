import type { SseEvent } from "../types/protocol";

const KNOWN_EVENTS = new Set<string>([
  "node_status",
  "tool_call",
  "tool_result",
  "ui_chart",
  "citation_map",
  "answer_delta",
  "approval_required",
  "done",
  "error",
]);

export interface SseParser {
  feed(chunk: string): void;
  flush(): void;
}

/**
 * Incremental SSE frame parser handling arbitrary TCP chunk splits,
 * CRLF normalization, multi-line `data:` fields, and malformed JSON resilience.
 */
export function createSseParser(onEvent: (event: SseEvent) => void): SseParser {
  let buffer = "";

  function emitBlock(block: string): void {
    const trimmed = block.trim();
    if (!trimmed) return;

    let eventName = "";
    const dataLines: string[] = [];

    for (const rawLine of trimmed.split("\n")) {
      const line = rawLine.trimEnd();
      if (!line || line.startsWith(":")) continue;

      if (line.startsWith("event:")) {
        eventName = line.slice("event:".length).trim();
      } else if (line.startsWith("data:")) {
        // SSE spec strips a single optional leading space after `data:`
        const value = line.slice("data:".length);
        dataLines.push(value.startsWith(" ") ? value.slice(1) : value);
      }
    }

    if (!eventName || !KNOWN_EVENTS.has(eventName) || dataLines.length === 0) {
      return;
    }

    try {
      const parsed = JSON.parse(dataLines.join("\n")) as Record<string, unknown>;
      onEvent({ ...parsed, event: eventName } as SseEvent);
    } catch {
      onEvent({
        event: "error",
        code: "SSE_PARSE_ERROR",
        message: `无法解析事件 ${eventName} 的 JSON 载荷`,
        recoverable: true,
      });
    }
  }

  return {
    feed(chunk: string): void {
      buffer += chunk.replace(/\r\n/g, "\n").replace(/\r/g, "\n");
      let sepIndex = buffer.indexOf("\n\n");
      while (sepIndex !== -1) {
        const block = buffer.slice(0, sepIndex);
        buffer = buffer.slice(sepIndex + 2);
        emitBlock(block);
        sepIndex = buffer.indexOf("\n\n");
      }
    },
    flush(): void {
      if (buffer.trim()) {
        emitBlock(buffer);
      }
      buffer = "";
    },
  };
}

import { useCallback, useRef } from "react";
import { createSseParser } from "../lib/sseParser";
import { useWorkbenchStore } from "../stores/useWorkbenchStore";
import type { SseEvent } from "../types/protocol";

function makeThreadId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID().replace(/-/g, "");
  }
  return `t_${Date.now()}_${Math.random().toString(16).slice(2, 10)}`;
}

/**
 * Hand-written SSE streaming hook built on fetch + ReadableStream + AbortController.
 * Batches high-frequency `answer_delta` chunks via requestAnimationFrame to eliminate reflow jank.
 */
export function useSseStream() {
  const abortRef = useRef<AbortController | null>(null);
  const deltaBufferRef = useRef("");
  const rafRef = useRef<number | null>(null);

  const flushBufferedDelta = useCallback((threadId: string) => {
    if (rafRef.current !== null) {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
    const text = deltaBufferRef.current;
    if (text) {
      deltaBufferRef.current = "";
      useWorkbenchStore.getState().appendAnswerBatch(threadId, text);
    }
  }, []);

  const scheduleDelta = useCallback((threadId: string, content: string) => {
    deltaBufferRef.current += content;
    if (rafRef.current !== null) return;
    rafRef.current = requestAnimationFrame(() => {
      rafRef.current = null;
      const text = deltaBufferRef.current;
      if (text) {
        deltaBufferRef.current = "";
        useWorkbenchStore.getState().appendAnswerBatch(threadId, text);
      }
    });
  }, []);

  const consumeStream = useCallback(
    async (threadId: string, url: string, body: Record<string, unknown>) => {
      // Abort any previous active stream cleanly
      if (abortRef.current) {
        abortRef.current.abort();
      }
      const controller = new AbortController();
      abortRef.current = controller;

      const store = useWorkbenchStore.getState();
      store.setSessionStreaming(threadId, true);

      try {
        const resp = await fetch(url, {
          method: "POST",
          headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
          body: JSON.stringify(body),
          signal: controller.signal,
        });

        if (!resp.ok || !resp.body) {
          const detail = await resp.text().catch(() => resp.statusText);
          store.applySseEvent(threadId, {
            event: "error",
            code: `HTTP_${resp.status}`,
            message: detail || "流式请求失败",
            recoverable: true,
          });
          return;
        }

        const reader = resp.body.getReader();
        const decoder = new TextDecoder("utf-8");

        const parser = createSseParser((event: SseEvent) => {
          if (event.event === "answer_delta") {
            scheduleDelta(threadId, event.content);
            return;
          }
          // Ensure buffered text appears strictly in order before terminal/approval cards
          flushBufferedDelta(threadId);
          useWorkbenchStore.getState().applySseEvent(threadId, event);
        });

        while (true) {
          const { value, done } = await reader.read();
          if (done) break;
          parser.feed(decoder.decode(value, { stream: true }));
        }
        parser.feed(decoder.decode());
        parser.flush();
        flushBufferedDelta(threadId);
      } catch (err) {
        flushBufferedDelta(threadId);
        if ((err as Error).name === "AbortError") {
          useWorkbenchStore
            .getState()
            .appendAnswerBatch(threadId, "\n\n> ⏹ 已手动中止生成。");
        } else {
          useWorkbenchStore.getState().applySseEvent(threadId, {
            event: "error",
            code: "NETWORK_ERROR",
            message: (err as Error).message || "网络连接异常",
            recoverable: true,
          });
        }
      } finally {
        useWorkbenchStore.getState().setSessionStreaming(threadId, false);
        if (abortRef.current === controller) {
          abortRef.current = null;
        }
      }
    },
    [flushBufferedDelta, scheduleDelta],
  );

  const startDiagnosis = useCallback(
    async (params: { message: string; deviceId?: string | null; title?: string }) => {
      const store = useWorkbenchStore.getState();
      const threadId = makeThreadId();
      const deviceId = params.deviceId ?? null;
      store.startSession(threadId, params.message, deviceId, params.title);

      const simulateFailures = store.simulateTelemetryFailure ? ["query_telemetry"] : [];
      await consumeStream(threadId, "/api/chat/stream", {
        thread_id: threadId,
        device_id: deviceId,
        message: params.message,
        simulate_tool_failures: simulateFailures,
      });
    },
    [consumeStream],
  );

  const resumeWorkflow = useCallback(
    async (params: {
      threadId: string;
      decision: "approve" | "edit" | "reject" | "clarify";
      editedParams?: Record<string, unknown>;
      clarificationAnswer?: string;
    }) => {
      useWorkbenchStore.getState().markApprovalSubmitted(params.threadId, params.decision);
      await consumeStream(params.threadId, "/api/chat/resume", {
        thread_id: params.threadId,
        decision: params.decision,
        edited_params: params.editedParams,
        clarification_answer: params.clarificationAnswer,
      });
    },
    [consumeStream],
  );

  const stopStream = useCallback(() => {
    if (abortRef.current) {
      abortRef.current.abort();
      abortRef.current = null;
    }
  }, []);

  return { startDiagnosis, resumeWorkflow, stopStream };
}

// SPDX-License-Identifier: AGPL-3.0-or-later
import { useQuery } from "@tanstack/react-query";
import { useCallback, useRef, useState } from "react";

export interface ChatMessage {
  role: "user" | "assistant";
  content: string;
}

export interface CitationBlock {
  text: string;
  citations: { type: string; id: string; span: string }[];
}

export interface ToolStep {
  id: string;
  name: string;
  summary: string;
  open: boolean;
}

export type CopilotStatus = "idle" | "thinking" | "done" | "error";

export interface CopilotTurn {
  messages: ChatMessage[];
  toolSteps: ToolStep[];
  blocks: CitationBlock[];
  status: CopilotStatus;
  error: string | null;
}

function emptyTurn(userMsg: string): CopilotTurn {
  return {
    messages: [{ role: "user", content: userMsg }],
    toolSteps: [],
    blocks: [],
    status: "thinking",
    error: null,
  };
}

export function useCopilotStatus() {
  return useQuery<{ available: boolean; missing_capabilities: string[] }>({
    queryKey: ["copilot", "status"],
    queryFn: () => fetch("/api/v1/copilot/status").then((r) => r.json()),
    staleTime: 30_000,
  });
}

export function useCopilotChat(pageContext: string = "") {
  const [turns, setTurns] = useState<CopilotTurn[]>([]);
  const [status, setStatus] = useState<CopilotStatus>("idle");
  const abortRef = useRef<AbortController | null>(null);

  const updateLast = (updater: (prev: CopilotTurn) => CopilotTurn) => {
    setTurns((prev) => {
      const last = prev[prev.length - 1];
      if (!last) return prev;
      const copy = [...prev];
      copy[copy.length - 1] = updater(last);
      return copy;
    });
  };

  const submit = useCallback(
    async (userMessage: string) => {
      if (status === "thinking") return;

      const historyMessages: ChatMessage[] = [
        ...turns.flatMap((t) => t.messages),
        { role: "user", content: userMessage },
      ];

      setTurns((prev) => [...prev, emptyTurn(userMessage)]);
      setStatus("thinking");

      abortRef.current?.abort();
      const ctrl = new AbortController();
      abortRef.current = ctrl;

      try {
        const res = await fetch("/api/v1/copilot/chat", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            messages: historyMessages,
            page_context: pageContext,
          }),
          signal: ctrl.signal,
        });

        if (!res.ok || !res.body) {
          throw new Error(`HTTP ${res.status}`);
        }

        const reader = res.body.getReader();
        const decoder = new TextDecoder();
        let buf = "";

        while (true) {
          const { done, value } = await reader.read();
          if (done) break;
          buf += decoder.decode(value, { stream: true });

          const frames = buf.split("\n\n");
          buf = frames.pop() ?? "";

          for (const frame of frames) {
            const eventLine = frame.match(/^event: (.+)$/m)?.[1];
            const dataLine = frame.match(/^data: (.+)$/m)?.[1];
            if (!eventLine || !dataLine) continue;

            let payload: Record<string, unknown>;
            try {
              payload = JSON.parse(dataLine) as Record<string, unknown>;
            } catch {
              continue;
            }

            if (eventLine === "tool_result") {
              updateLast((t) => ({
                ...t,
                toolSteps: [
                  ...t.toolSteps,
                  {
                    id: String(payload.id ?? ""),
                    name: String(payload.name ?? ""),
                    summary: String(payload.summary ?? ""),
                    open: false,
                  },
                ],
              }));
            } else if (eventLine === "token") {
              const text = String(payload.text ?? "");
              updateLast((t) => {
                const hasAssistant = t.messages.some((m) => m.role === "assistant");
                return {
                  ...t,
                  messages: hasAssistant
                    ? t.messages.map((m) =>
                        m.role === "assistant" ? { ...m, content: m.content + text } : m,
                      )
                    : [...t.messages, { role: "assistant" as const, content: text }],
                };
              });
            } else if (eventLine === "done") {
              const blocks = (payload.blocks ?? []) as CitationBlock[];
              updateLast((t) => ({ ...t, blocks, status: "done" }));
            } else if (eventLine === "error") {
              const msg = String(payload.message ?? "Unknown error");
              updateLast((t) => ({ ...t, error: msg, status: "error" }));
            }
          }
        }
      } catch (err) {
        if ((err as Error).name === "AbortError") return;
        updateLast((t) => ({ ...t, status: "error", error: String(err) }));
      } finally {
        setStatus("done");
      }
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [turns, status, pageContext],
  );

  const clear = useCallback(() => {
    abortRef.current?.abort();
    setTurns([]);
    setStatus("idle");
  }, []);

  const stop = useCallback(() => {
    abortRef.current?.abort();
    setStatus("idle");
  }, []);

  return { turns, status, submit, clear, stop };
}

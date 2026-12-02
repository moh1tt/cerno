// SPDX-License-Identifier: AGPL-3.0-or-later
import { ChevronDown, ChevronRight, Loader2, Send, Square, Trash2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { cn } from "@cerno/ui";

import { type CitationBlock, type CopilotTurn, useCopilotChat } from "../lib/api/use-copilot";

// ---------------------------------------------------------------------------
// Citation rendering
// ---------------------------------------------------------------------------

function CitedText({ blocks }: { blocks: CitationBlock[] }) {
  if (!blocks.length) return null;
  return (
    <div className="prose prose-sm max-w-none dark:prose-invert">
      {blocks.map((b, i) => (
        <span key={i}>
          {b.text}
          {b.citations.map((c) => (
            <sup key={c.id} title={c.id} className="ml-0.5 text-micro text-link">
              [{c.id.replace("tr_", "")}]
            </sup>
          ))}
        </span>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Tool step (collapsible)
// ---------------------------------------------------------------------------

function ToolStep({ name, summary }: { name: string; summary: string }) {
  const [open, setOpen] = useState(false);
  return (
    <button
      type="button"
      onClick={() => setOpen((v) => !v)}
      className="flex w-full items-start gap-1.5 rounded-sm px-2 py-1 text-left text-micro text-secondary hover:bg-hover"
    >
      {open ? (
        <ChevronDown aria-hidden className="mt-0.5 size-3 shrink-0" />
      ) : (
        <ChevronRight aria-hidden className="mt-0.5 size-3 shrink-0" />
      )}
      <span className="font-mono text-tertiary">{name}</span>
      <span className="truncate">{summary}</span>
    </button>
  );
}

// ---------------------------------------------------------------------------
// Message bubble
// ---------------------------------------------------------------------------

function TurnBubble({ turn }: { turn: CopilotTurn }) {
  const user = turn.messages.find((m) => m.role === "user");
  const assistant = turn.messages.find((m) => m.role === "assistant");

  return (
    <div className="flex flex-col gap-2">
      {/* User message */}
      {user && (
        <div className="ml-6 rounded-bubble bg-accent/10 px-3 py-2 text-sm text-primary">
          {user.content}
        </div>
      )}

      {/* Tool steps */}
      {turn.toolSteps.length > 0 && (
        <div className="rounded-sm border border-subtle bg-surface-alt px-1 py-0.5">
          {turn.toolSteps.map((s) => (
            <ToolStep key={s.id} name={s.name} summary={s.summary} />
          ))}
        </div>
      )}

      {/* Assistant answer */}
      {turn.status === "thinking" && !assistant && (
        <div className="flex items-center gap-1.5 px-1 py-1 text-micro text-secondary">
          <Loader2 aria-hidden className="size-3 animate-spin" />
          <span>Thinking…</span>
        </div>
      )}

      {assistant && (
        <div className="rounded-sm px-1 py-1 text-sm text-primary">
          {turn.blocks.length > 0 ? (
            <CitedText blocks={turn.blocks} />
          ) : (
            <span>{assistant.content}</span>
          )}
        </div>
      )}

      {turn.status === "error" && turn.error && (
        <div className="rounded-sm border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700 dark:border-red-800 dark:bg-red-950 dark:text-red-300">
          {turn.error}
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Suggested prompts
// ---------------------------------------------------------------------------

const SUGGESTIONS = [
  "What's moving the market today?",
  "Compare NVDA vs AMD on quality and valuation",
  "Find small-cap suppliers to hyperscalers",
  "Prep me for the next AAPL earnings",
];

function Suggestions({ onSelect }: { onSelect: (s: string) => void }) {
  return (
    <div className="flex flex-col gap-1.5 px-2 py-4">
      <p className="mb-2 text-micro text-secondary">Try asking:</p>
      {SUGGESTIONS.map((s) => (
        <button
          key={s}
          type="button"
          onClick={() => onSelect(s)}
          className="rounded-sm border border-subtle px-3 py-1.5 text-left text-sm text-primary hover:bg-hover"
        >
          {s}
        </button>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Main chat component
// ---------------------------------------------------------------------------

export function CopilotChat({ pageContext = "" }: { pageContext?: string }) {
  const { turns, status, submit, clear, stop } = useCopilotChat(pageContext);
  const [input, setInput] = useState("");
  const bottomRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  // Auto-scroll
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [turns]);

  const handleSubmit = () => {
    const text = input.trim();
    if (!text || status === "thinking") return;
    setInput("");
    void submit(text);
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSubmit();
    }
  };

  return (
    <div className="flex flex-1 flex-col overflow-hidden">
      {/* Message area */}
      <div className="flex-1 overflow-y-auto px-4 py-3">
        {turns.length === 0 ? (
          <Suggestions
            onSelect={(s) => {
              setInput(s);
              inputRef.current?.focus();
            }}
          />
        ) : (
          <div className="flex flex-col gap-4">
            {turns.map((t, i) => (
              <TurnBubble key={i} turn={t} />
            ))}
            <div ref={bottomRef} />
          </div>
        )}
      </div>

      {/* Controls */}
      <footer className="flex flex-col gap-1 border-t border-subtle px-3 py-2">
        {/* Clear button */}
        {turns.length > 0 && (
          <div className="flex justify-end">
            <button
              type="button"
              onClick={clear}
              className="flex items-center gap-1 text-micro text-tertiary hover:text-primary"
            >
              <Trash2 aria-hidden className="size-3" />
              Clear
            </button>
          </div>
        )}

        {/* Input */}
        <div className="flex items-end gap-2 rounded-input border border-subtle bg-input px-3 py-2 focus-within:border-focus">
          <textarea
            ref={inputRef}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            rows={1}
            placeholder="Ask a research question…"
            className={cn(
              "flex-1 resize-none bg-transparent text-sm text-primary outline-none placeholder:text-tertiary",
              "max-h-32 overflow-y-auto",
            )}
            style={{ height: "auto" }}
            onInput={(e) => {
              const t = e.currentTarget;
              t.style.height = "auto";
              t.style.height = `${t.scrollHeight}px`;
            }}
          />
          {status === "thinking" ? (
            <button
              type="button"
              onClick={stop}
              aria-label="Stop"
              className="shrink-0 grid size-7 place-items-center rounded-button text-secondary hover:bg-hover hover:text-primary"
            >
              <Square aria-hidden className="size-4" />
            </button>
          ) : (
            <button
              type="button"
              onClick={handleSubmit}
              disabled={!input.trim()}
              aria-label="Send"
              className="shrink-0 grid size-7 place-items-center rounded-button text-secondary hover:bg-hover hover:text-primary disabled:opacity-30"
            >
              <Send aria-hidden className="size-4" />
            </button>
          )}
        </div>
        <p className="text-center text-micro text-tertiary">
          Research only · Numbers are cited from live data
        </p>
      </footer>
    </div>
  );
}

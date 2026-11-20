// SPDX-License-Identifier: AGPL-3.0-or-later
import { useNavigate } from "@tanstack/react-router";
import { useEffect, useRef } from "react";

import { NAV } from "./commands";
import { useShell } from "./store";

const CHORD_TIMEOUT_MS = 1000;

function isTyping(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  return (
    target.isContentEditable ||
    target.tagName === "INPUT" ||
    target.tagName === "TEXTAREA" ||
    target.tagName === "SELECT"
  );
}

/** Global keyboard map (§4): ⌘K / Ctrl+K, `/`, ⌘J, ⌘\, `?`, and `g` chords. */
export function useShortcuts(): void {
  const navigate = useNavigate();
  const chordAt = useRef(0);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const shell = useShell.getState();
      const mod = e.metaKey || e.ctrlKey;
      const key = e.key.toLowerCase();

      if (mod && key === "k") {
        e.preventDefault();
        shell.setPaletteOpen(!shell.paletteOpen);
        return;
      }
      if (mod && key === "j") {
        e.preventDefault();
        shell.setCopilotOpen(!shell.copilotOpen);
        return;
      }
      if (mod && e.key === "\\") {
        e.preventDefault();
        shell.toggleSidebar();
        return;
      }
      if (mod || e.altKey || isTyping(e.target) || shell.paletteOpen) return;

      if (e.key === "/") {
        e.preventDefault();
        shell.setPaletteOpen(true);
        return;
      }
      if (e.key === "?") {
        e.preventDefault();
        shell.setShortcutsOpen(true);
        return;
      }
      const now = performance.now();
      if (now - chordAt.current < CHORD_TIMEOUT_MS) {
        chordAt.current = 0;
        const item = NAV.find((n) => n.chord === key);
        if (item) {
          e.preventDefault();
          void navigate({ to: item.to });
        }
        return;
      }
      if (key === "g") chordAt.current = now;
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [navigate]);
}

"use client";

import { useState } from "react";
import { copyPlain } from "@/lib/export";

/** The AI's text as plain text: **bold** markers dropped, [3:15] times kept. */
export function plainAiText(text: string): string {
  return text.replace(/\*\*(.+?)\*\*/g, "$1").trim();
}

/** A small copy icon; shows a check mark for a moment once copied. */
export function CopyButton({ text, title = "Copy", className = "" }: { text: () => string; title?: string; className?: string }) {
  const [state, setState] = useState<"idle" | "done" | "failed">("idle");

  async function copy() {
    try {
      await copyPlain(text());
      setState("done");
    } catch {
      setState("failed");
    }
    setTimeout(() => setState("idle"), 1500);
  }

  return (
    <button
      type="button"
      onClick={copy}
      title={state === "done" ? "Copied" : state === "failed" ? "Could not copy" : title}
      aria-label={title}
      className={`inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md border border-line text-muted hover:border-accent hover:text-accent ${
        state === "done" ? "border-emerald-500/60 text-emerald-500" : state === "failed" ? "text-danger" : ""
      } ${className}`}
    >
      {state === "done" ? (
        <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
          <path d="M20 6 9 17l-5-5" />
        </svg>
      ) : (
        <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
          <rect x="9" y="9" width="12" height="12" rx="2" />
          <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1" />
        </svg>
      )}
    </button>
  );
}

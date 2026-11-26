"use client";

import { useEffect, useState } from "react";
import { transcriptSource, type TranscriptSource } from "@/lib/api";
import { isNativeApp } from "@/lib/native";

/**
 * Where new videos' transcripts come from: ScriptHaul (with the fetches left), YouTube directly,
 * or, in the installed app, the phone itself. `refresh` changes after each video load.
 */
export function TranscriptSourceBadge({ refresh = 0 }: { refresh?: number }) {
  const [source, setSource] = useState<TranscriptSource | null>(null);
  const [native, setNative] = useState(false);

  useEffect(() => setNative(isNativeApp()), []);
  useEffect(() => {
    let stopped = false;
    transcriptSource().then((s) => !stopped && setSource(s));
    return () => {
      stopped = true;
    };
  }, [refresh]);

  if (native) return <Chip tone="ok" title="Captions are fetched by this phone, over its own internet">📄 Transcripts: this phone</Chip>;
  if (!source) return null;
  if (source.provider === "youtube") {
    return <Chip tone="ok" title="Captions are read straight from YouTube">📄 Transcripts: YouTube</Chip>;
  }
  const left = source.credits;
  const tone = left === null ? "ok" : left <= 0 ? "bad" : left < 10 ? "low" : "ok";
  return (
    <Chip
      tone={tone}
      title="New videos' transcripts are fetched through ScriptHaul (scripthaul.com). A video loaded before costs nothing. When the fetches run out, paste the transcript instead."
    >
      📄 Transcripts: ScriptHaul{left !== null && ` · ${left <= 0 ? "none" : left} left`}
    </Chip>
  );
}

function Chip({ tone, title, children }: { tone: "ok" | "low" | "bad"; title: string; children: React.ReactNode }) {
  const style =
    tone === "bad"
      ? "border-danger/50 bg-danger/10 text-danger"
      : tone === "low"
        ? "border-amber-500/50 bg-amber-500/10 text-amber-700 dark:text-amber-300"
        : "border-line text-muted";
  return (
    <span title={title} className={`inline-flex shrink-0 items-center gap-1.5 rounded-full border px-3 py-1 text-xs ${style}`}>
      {children}
    </span>
  );
}

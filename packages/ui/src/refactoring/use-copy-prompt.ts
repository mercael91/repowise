"use client";

import { useEffect, useState } from "react";

const SHOWN_MS = 2400;

/** The state of a "Copy prompt" button. The host copies, and may say that it failed. */
export function useCopyPrompt(onCopy: () => void | Promise<void>) {
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");
  useEffect(() => {
    if (state !== "copied") return;
    const timer = window.setTimeout(() => setState("idle"), SHOWN_MS);
    return () => window.clearTimeout(timer);
  }, [state]);
  const copyPrompt = async () => {
    try {
      await onCopy();
      setState("copied");
    } catch {
      setState("failed");
    }
  };
  return { state, copyPrompt };
}

"use client";

import { useEffect, useRef, useState, type PointerEvent, type ReactNode } from "react";

interface Tip {
  x: number;
  y: number;
  content: ReactNode;
}

const HALF_WIDTH = 160;

/**
 * One small label that follows the pointer over a drawing of many marks, where a
 * tooltip per mark would be hundreds of them. The drawing's text says the same in
 * sum, so nothing is only here.
 */
export function usePointerTip(onHide?: () => void) {
  const [tip, setTip] = useState<Tip | null>(null);
  const show = (event: PointerEvent, content: ReactNode) => setTip({ x: event.clientX, y: event.clientY, content });
  const hide = useRef(() => {});
  hide.current = () => {
    setTip(null);
    onHide?.();
  };
  const open = tip !== null;
  useEffect(() => {
    if (!open) return;
    // Caught on the way down, so a tap on the next mark hides this tip and then shows its own.
    const close = () => hide.current();
    window.addEventListener("pointerdown", close, true);
    window.addEventListener("scroll", close, true);
    return () => {
      window.removeEventListener("pointerdown", close, true);
      window.removeEventListener("scroll", close, true);
    };
  }, [open]);
  /** A mark answers to a mouse over it and to a tap. */
  const on = (point: (event: PointerEvent) => void) => ({ onPointerMove: point, onPointerDown: point });
  /** A finger leaves as soon as it is lifted, and its tip has to stay to be read. */
  const leave = (event: PointerEvent) => {
    if (event.pointerType !== "touch") hide.current();
  };
  const node = tip ? (
    <div
      aria-hidden
      data-tip=""
      style={{
        left: Math.max(HALF_WIDTH + 8, Math.min(tip.x, window.innerWidth - HALF_WIDTH - 8)),
        top: tip.y < 80 ? tip.y + 20 : tip.y - 12,
      }}
      className={`panel-overlay pointer-events-none border-[var(--color-border-default)] bg-[var(--color-bg-overlay)] fixed z-[var(--z-dropdown)] w-max max-w-[320px] -translate-x-1/2 rounded-lg border px-3 py-1.5 text-xs leading-normal text-[var(--color-text-secondary)] shadow-lg [overflow-wrap:anywhere] ${tip.y < 80 ? "" : "-translate-y-full"}`}
    >
      {tip.content}
    </div>
  ) : null;
  return { show, on, leave, node };
}

/** The name in a tip, above its facts. */
export function TipName({ children }: { children: ReactNode }) {
  return <b className="block font-mono font-medium text-[var(--color-text-primary)]">{children}</b>;
}

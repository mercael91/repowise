"use client";

import { useEffect, useRef, type ReactNode } from "react";
import { ArrowLeft } from "lucide-react";
import type { RefactoringPlace, TargetDetail } from "@repowise-dev/types/refactoring";
import { SoftBreaks } from "../docs/page-name";
import { cn } from "../lib/cn";
import { ACTION_LINK } from "../shared/link-styles";
import { Button } from "../ui/button";
import type { RefactoringCopy } from "./page-copy";
import { FOCUS_RING } from "./place-groups";
import { fact, fileName, offListStory, story } from "./place-words";
import { useCopyPrompt } from "./use-copy-prompt";

export interface PlaceSummaryProps {
  /** What is chosen: a place's target, or any file on the map. */
  target: string;
  places: RefactoringPlace[];
  /** Undefined while it loads. A place already says why it is here without it. */
  detail?: TargetDetail | undefined;
  onSelect: (target: string | null) => void;
  onOpen: (target: string) => void;
  onCopyPrompt?: ((target: string) => void | Promise<void>) | undefined;
  copy: RefactoringCopy;
}

const QUIET = "min-h-7 rounded text-xs text-[var(--color-text-secondary)] hover:text-[var(--color-text-primary)]";

/** One chosen place beside the map: why it is here, and the key to what the map lights. */
export function PlaceSummary({ target, places, detail, onSelect, onOpen, onCopyPrompt, copy }: PlaceSummaryProps) {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => heading.current?.focus({ preventScroll: true }), [target]);

  const index = places.findIndex((p) => p.target === target);
  const place = places[index];
  const facts = detail?.target === target ? detail : undefined;
  const file = place?.file ?? facts?.file ?? target;
  const line = place?.line_start ?? facts?.line_start;
  const step = (by: number) => places[(index + by + places.length) % places.length]!.target;
  const also = places.filter((p) => p.file === file && p.target !== target);
  return (
    <div>
      <div className="flex justify-between">
        <button type="button" onClick={() => onSelect(null)} className={cn("flex items-center gap-1.5", QUIET, FOCUS_RING)}>
          <ArrowLeft aria-hidden className="h-3.5 w-3.5" />
          {copy.allPlaces(places.length)}
        </button>
        {place && places.length > 1 ? (
          <span className="flex gap-4">
            <button type="button" onClick={() => onSelect(step(-1))} className={cn(QUIET, FOCUS_RING)}>
              {copy.previous}
            </button>
            <button type="button" onClick={() => onSelect(step(1))} className={cn(QUIET, FOCUS_RING)}>
              {copy.next}
            </button>
          </span>
        ) : null}
      </div>
      <h2
        ref={heading}
        tabIndex={-1}
        className="mt-3 font-mono text-[22px] font-semibold leading-[1.3] tracking-[-.03em] text-[var(--color-text-primary)] outline-none [overflow-wrap:anywhere]"
      >
        <SoftBreaks text={place?.name ?? facts?.name ?? fileName(target)} />
      </h2>
      <p className="mt-1 font-mono text-xs text-[var(--color-text-tertiary)] [overflow-wrap:anywhere]">
        <SoftBreaks text={file} />
        {line ? `:${line}` : null}
      </p>
      <p className="mt-4 text-[15px] leading-[1.55] text-[var(--color-text-secondary)]">
        {place
          ? story(place, facts?.evidence, copy)
          : [facts ? offListStory(facts, copy) : "", facts ? copy.offListLines(facts.lines) : "", copy.notOnListPlan]
              .filter(Boolean)
              .join(" ")}
      </p>
      <div className="mt-5 mb-6 flex items-center gap-[18px]">
        <Button className="max-md:h-11 max-md:flex-1" onClick={() => onOpen(target)}>
          {copy.openPlan}
        </Button>
        {onCopyPrompt ? <CopyPromptLink onCopy={() => onCopyPrompt(target)} copy={copy} /> : null}
      </div>
      {facts ? <Nearby detail={facts} copy={copy} /> : null}
      {also.length > 0 ? (
        <p className="mt-3.5 text-xs text-[var(--color-text-secondary)]">
          {copy.alsoInFile}{" "}
          {also.map((p, i) => (
            <span key={p.id}>
              {i > 0 ? ", " : null}
              <button type="button" onClick={() => onSelect(p.target)} className={cn("rounded", ACTION_LINK, FOCUS_RING)}>
                {p.name}, {fact(p, copy)}
              </button>
            </span>
          ))}
        </p>
      ) : null}
    </div>
  );
}

function CopyPromptLink({ onCopy, copy }: { onCopy: () => void | Promise<void>; copy: RefactoringCopy }) {
  const { state, copyPrompt } = useCopyPrompt(onCopy);
  return (
    <span className="min-w-0">
      <button type="button" onClick={() => void copyPrompt()} className={cn("rounded text-xs", ACTION_LINK, FOCUS_RING)}>
        {state === "copied" ? copy.copied : copy.copyPrompt}
      </button>
      <span role="status" className={state === "failed" ? "block text-xs text-[var(--color-text-secondary)]" : "sr-only"}>
        {state === "copied" ? copy.copiedNote : state === "failed" ? copy.copyFailedHere : ""}
      </span>
    </span>
  );
}

/** The key of what the map lights for the chosen place. */
function Nearby({ detail, copy }: { detail: TargetDetail; copy: RefactoringCopy }) {
  const { imports, copies, together, tests } = detail.nearby;
  return (
    <ul className="divide-y divide-[var(--color-border-default)] border-y border-[var(--color-border-default)] text-[15px] text-[var(--color-text-primary)]">
      <Lit mark={imports.length > 0 ? <path d="M1 10Q14-4 27 10" fill="none" stroke="currentColor" strokeWidth="1.4" /> : null}>
        {copy.importsItsFile(imports.length)}
      </Lit>
      {copies.length > 0 ? (
        <Lit
          mark={
            <path d="M1 6H27" className="stroke-[var(--color-accent-secondary)]" strokeWidth="2.2" strokeDasharray="5 3" />
          }
        >
          {copy.sameCode(copies.length)}
        </Lit>
      ) : null}
      {together.length > 0 ? (
        <Lit
          mark={
            <rect x="8" y="1" width="12" height="10" rx="2" fill="none" stroke="currentColor" strokeDasharray="2 2" />
          }
        >
          {copy.changesTogether(together.length)}
        </Lit>
      ) : null}
      <Lit mark={null}>{copy.testsImport(tests)}</Lit>
    </ul>
  );
}

function Lit({ mark, children }: { mark: ReactNode; children: ReactNode }) {
  return (
    <li className="flex items-center gap-3 py-2.5">
      <svg aria-hidden width="28" height="12" className="shrink-0">
        {mark}
      </svg>
      <span className="min-w-0">{children}</span>
    </li>
  );
}

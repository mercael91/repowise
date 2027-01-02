"use client";

import { useEffect, useRef, type ReactNode } from "react";
import { ArrowLeft, ExternalLink, Link2, Map as MapIcon } from "lucide-react";
import type { ChangeAnswers, ChangeKind, Reach, TargetDetail } from "@repowise-dev/types/refactoring";
import { SoftBreaks } from "../docs/page-name";
import { cn } from "../lib/cn";
import { formatShortDate } from "../lib/format";
import { ApiError } from "../shared/api-error";
import { CollapsibleSection } from "../shared/collapsible-section";
import { FoldedList } from "../shared/folded-list";
import { PageFrame } from "../shared/page-shell";
import { RowOverflow, type RowOverflowItem } from "../shared/row-overflow";
import { Button } from "../ui/button";
import { Skeleton, SkeletonRegion } from "../ui/skeleton";
import { ChangeForm, ChangeTabs, hasCopies, waitsForAnswer } from "./change-form";
import { PlaceDrawing } from "./place-drawings";
import { FOCUS_RING } from "./place-groups";
import { copiesReason, DEFAULT_COPY, offListStory, type RefactoringCopy, story } from "./place-words";
import { PathLink, ReachPicture } from "./reach-picture";
import { ReachLimits, ReachSentence } from "./reach-summary";
import { useCopyPrompt } from "./use-copy-prompt";

export interface TargetPlanProps {
  detail?: TargetDetail | undefined;
  /** The facts about the target did not load. What hangs on it may still be there. */
  error?: boolean;
  /** Who the chosen change affects. Undefined while it loads. */
  reach?: Reach | undefined;
  reachError?: boolean;
  onRetry?: (() => void) | undefined;
  change: ChangeKind;
  onChange: (change: ChangeKind) => void;
  /** Kept by the host, in the address: core and the prompt need them too. */
  answers: ChangeAnswers;
  onAnswers: (answers: ChangeAnswers) => void;
  /** Places on the list, for the way back. */
  total: number;
  onBack: () => void;
  onPrev?: (() => void) | undefined;
  onNext?: (() => void) | undefined;
  /** The whole text an agent gets. */
  prompt?: string | undefined;
  /** Copies it. A rejected promise says that the browser did not allow it. */
  onCopyPrompt?: (() => void | Promise<void>) | undefined;
  onCopyLink?: (() => void) | undefined;
  onShowOnMap?: (() => void) | undefined;
  fileHref?: ((path: string, line?: number) => string) | undefined;
  copy?: Partial<RefactoringCopy> | undefined;
}

/** One opened target: why it is on the list, and what a change to it touches. */
export function TargetPlan(props: TargetPlanProps) {
  const { detail, error = false, onBack, onRetry } = props;
  const copy: RefactoringCopy = { ...DEFAULT_COPY, ...props.copy };
  const root = useRef<HTMLDivElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  useEscape(onBack, root);

  const target = detail?.target;
  useEffect(() => {
    if (target) heading.current?.focus({ preventScroll: true });
  }, [target]);

  if (detail?.status === "unknown") {
    return (
      <PageFrame className="pt-14">
        <div ref={root} className="max-w-[60ch]">
          <h1 ref={heading} tabIndex={-1} className="text-lg font-semibold text-[var(--color-text-primary)] outline-none">
            {copy.unknownTitle}
          </h1>
          <p className="mt-1.5 text-[15px] text-[var(--color-text-secondary)]">{copy.unknownLine}</p>
          <Button className="mt-[18px]" onClick={onBack}>
            {copy.goToPage}
          </Button>
        </div>
      </PageFrame>
    );
  }

  return (
    <PageFrame className="space-y-0 pt-0 max-md:pb-28">
      <div ref={root}>
        <PlanBar {...props} copy={copy} />
        {error && !detail ? (
          <ApiError
            title={copy.planErrorTitle}
            message={copy.errorLine}
            retryLabel={copy.retry}
            {...(onRetry ? { onRetry } : {})}
          />
        ) : detail ? (
          <>
            <TargetHead detail={detail} heading={heading} fileHref={props.fileHref} copy={copy} />
            <ChangeSection {...props} detail={detail} copy={copy} />
          </>
        ) : (
          <PlanSkeleton label={copy.loadingPlan} />
        )}
      </div>
    </PageFrame>
  );
}

/** Escape goes back, unless something in front of the page or a field took it first. */
function useEscape(onEscape: () => void, root: React.RefObject<HTMLElement | null>) {
  const latest = useRef(onEscape);
  latest.current = onEscape;
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || event.defaultPrevented) return;
      const at = event.target instanceof Element ? event.target : null;
      if (at && at !== document.body && !root.current?.contains(at)) return;
      if (at?.closest("input:not([type=radio]), textarea, select")) return;
      latest.current();
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [root]);
}

const QUIET =
  "rounded text-xs text-[var(--color-text-secondary)] transition-colors hover:text-[var(--color-text-primary)]";

function PlanBar({
  detail,
  total,
  onBack,
  onPrev,
  onNext,
  onCopyPrompt,
  onCopyLink,
  onShowOnMap,
  fileHref,
  copy,
}: TargetPlanProps & { copy: RefactoringCopy }) {
  const more: RowOverflowItem[] = [];
  if (fileHref && detail) {
    const href = fileHref(detail.file, detail.line_start ?? undefined);
    more.push({ label: copy.openFile, icon: ExternalLink, onSelect: () => window.location.assign(href) });
  }
  if (onShowOnMap) more.push({ label: copy.showOnMap, icon: MapIcon, onSelect: onShowOnMap });
  if (onCopyLink) more.push({ label: copy.copyLink, icon: Link2, onSelect: onCopyLink });
  return (
    <div className="sticky top-0 z-[var(--z-elevated)] -mx-[var(--page-pad)] flex min-h-12 items-center justify-between gap-4 border-b border-[var(--color-border-default)] bg-[var(--color-bg-root)] px-[var(--page-pad)] md:min-h-[60px]">
      <button type="button" onClick={onBack} className={cn("flex min-h-8 items-center gap-1.5", QUIET, FOCUS_RING)}>
        <ArrowLeft aria-hidden className="h-3.5 w-3.5" />
        {copy.allPlaces(total)}
      </button>
      <div className="flex items-center gap-[18px]">
        {onPrev ? (
          <button type="button" onClick={onPrev} className={cn("min-h-8", QUIET, FOCUS_RING)}>
            {copy.previous}
          </button>
        ) : null}
        {onNext ? (
          <button type="button" onClick={onNext} className={cn("min-h-8", QUIET, FOCUS_RING)}>
            {copy.next}
          </button>
        ) : null}
        {more.length > 0 ? <RowOverflow label={copy.more} items={more} /> : null}
        {onCopyPrompt && detail ? <CopyPromptButton onCopy={onCopyPrompt} copy={copy} /> : null}
      </div>
    </div>
  );
}

/** The page's one filled button. On a phone it stays at the bottom, under the thumb. */
function CopyPromptButton({ onCopy, copy }: { onCopy: () => void | Promise<void>; copy: RefactoringCopy }) {
  const { state, copyPrompt } = useCopyPrompt(onCopy);
  return (
    <div className="max-md:fixed max-md:inset-x-0 max-md:bottom-0 max-md:z-[var(--z-sidebar)] max-md:bg-[var(--color-bg-root)] max-md:px-[var(--page-pad)] max-md:py-4">
      <Button onClick={() => void copyPrompt()} className="max-md:h-11 max-md:w-full md:min-w-[112px]">
        {state === "copied" ? copy.copied : copy.copyPrompt}
      </Button>
      <p
        role="status"
        className={cn(
          state === "failed"
            ? "text-xs text-[var(--color-text-secondary)] max-md:mt-2 md:absolute md:right-[var(--page-pad)] md:top-full md:mt-2"
            : "sr-only",
        )}
      >
        {state === "copied" ? copy.copiedNote : state === "failed" ? copy.copyFailed : ""}
      </p>
    </div>
  );
}

function TargetHead({
  detail,
  heading,
  fileHref,
  copy,
}: {
  detail: TargetDetail;
  heading: React.RefObject<HTMLHeadingElement | null>;
  fileHref: TargetPlanProps["fileHref"];
  copy: RefactoringCopy;
}) {
  const place = detail.status === "ready" ? detail.place : null;
  const note = detail.status === "left_list" ? copy.leftList : detail.status === "retired" ? copy.retired : null;
  const copies = place && copiesReason(place);
  const offList = offListStory(detail, copy);
  return (
    <>
      <header className="mt-5 md:mt-[30px]">
        <h1
          ref={heading}
          tabIndex={-1}
          className="font-mono text-[22px] font-semibold leading-tight tracking-[-.035em] text-[var(--color-text-primary)] outline-none [overflow-wrap:anywhere] md:text-[26px]"
        >
          <SoftBreaks text={detail.name} />
        </h1>
        <p className="mt-1">
          <PathLink quiet path={detail.file} line={detail.line_start} fileHref={fileHref} />
        </p>
        <p className="mt-0.5 text-xs text-[var(--color-text-secondary)]">
          {!place
            ? copy.kind(detail.kind, detail.lines, detail.methods)
            : copies && place.group === "copies"
              ? copy.sameCodeIn(new Set(copies.members.map((m) => m.path)).size)
              : copy.group[place.group]}
        </p>
      </header>
      {note ? (
        <p className="mt-5 border-l-2 border-[var(--color-border-hover)] py-0.5 pl-3 text-[15px] text-[var(--color-text-secondary)]">
          {note}
        </p>
      ) : null}
      <p className="mt-3.5 max-w-[68ch] text-[15px] leading-normal text-[var(--color-text-secondary)] md:mt-[18px] md:text-lg">
        {place ? story(place, detail.evidence, copy) : [offList, note ? "" : copy.notOnList].filter(Boolean).join(" ")}
      </p>
      {place ? (
        <div className="mt-[22px] empty:hidden md:mt-[30px]">
          <PlaceDrawing place={place} detail={detail} copy={copy} />
        </div>
      ) : null}
    </>
  );
}

function ChangeSection({
  detail,
  reach,
  reachError = false,
  onRetry,
  change,
  onChange,
  answers,
  onAnswers,
  prompt,
  fileHref,
  copy,
}: TargetPlanProps & { detail: TargetDetail; copy: RefactoringCopy }) {
  // An answer for another target or another choice says nothing about this one.
  const shown = reach?.target === detail.target && reach.kind === change ? reach : undefined;
  const waiting = waitsForAnswer(detail, change, shown?.asks);
  const decide = change === "merge" ? copy.askMergeOrApart : change === "remove" ? copy.askOutside : null;
  return (
    <>
      <section className="mt-11 border-t border-[var(--color-border-default)] pt-7 md:mt-16 md:pt-9">
        <h2 className="text-[22px] font-semibold leading-[1.3] text-[var(--color-text-primary)]">{copy.changeTitle}</h2>
        <ChangeTabs change={change} mergeable={hasCopies(detail)} onChange={onChange} copy={copy} />
        <ChangeForm
          detail={detail}
          change={change}
          answers={answers}
          asks={shown?.asks}
          onAnswers={onAnswers}
          copy={copy}
        />
        {shown ? (
          <>
            <ReachSentence reach={shown} waiting={waiting} copy={copy} />
            <ReachPicture
              key={`${shown.target}:${shown.kind}`}
              reach={shown}
              name={detail.name}
              kind={copy.kind(detail.kind, detail.lines, detail.methods)}
              fileHref={fileHref}
              copy={copy}
            />
            <ReachLimits reach={shown} name={detail.name} copy={copy} />
          </>
        ) : reachError ? (
          <ApiError
            size="compact"
            className="mt-4"
            title={copy.reachErrorTitle}
            message={copy.errorLine}
            retryLabel={copy.retry}
            {...(onRetry ? { onRetry } : {})}
          />
        ) : (
          <SkeletonRegion label={copy.loadingReach} className="mt-6 space-y-6">
            <Skeleton className="h-6 w-72 max-w-full" />
            <Skeleton className="h-60 w-full" />
          </SkeletonRegion>
        )}
        {decide ? (
          <div className="mt-6">
            <h3 className="text-[15px] font-semibold text-[var(--color-text-primary)]">{copy.decideFirst}</h3>
            <p className="mt-0.5 max-w-[80ch] text-[15px] text-[var(--color-text-secondary)]">{decide}</p>
          </div>
        ) : null}
      </section>
      <PlanFolds detail={detail} reach={shown} prompt={prompt} fileHref={fileHref} copy={copy} />
    </>
  );
}

/** What is known beyond the picture, closed, each with its count. An empty one is not drawn. */
function PlanFolds({
  detail,
  reach,
  prompt,
  fileHref,
  copy,
}: {
  detail: TargetDetail;
  reach: Reach | undefined;
  prompt: string | undefined;
  fileHref: TargetPlanProps["fileHref"];
  copy: RefactoringCopy;
}) {
  const differences = detail.evidence?.differences ?? [];
  const lastFixes = detail.evidence?.last_fixes ?? [];
  const names = reach?.names_used ?? [];
  const parts = detail.class_parts ?? [];
  return (
    <div className="mt-10 border-b border-[var(--color-border-default)]">
      {differences.length > 0 ? (
        <Fold title={copy.foldDiffer} hint={copy.examples(differences.length)}>
          {differences.map((sides, i) => (
            <div key={i} className="grid min-w-0 gap-3 md:grid-cols-2">
              {sides.map((side) => (
                <div key={`${side.path}:${side.line}`} className="min-w-0">
                  <PathLink path={side.path} line={side.line} fileHref={fileHref} />
                  <Code>{side.text}</Code>
                </div>
              ))}
            </div>
          ))}
        </Fold>
      ) : null}
      {lastFixes.length > 0 ? (
        <Fold title={copy.foldLast} hint={lastFixes.length}>
          <FoldedList>
            {lastFixes.map((fix, i) => (
              <Pair key={i} value={formatShortDate(fix.at)}>
                {fix.title}
              </Pair>
            ))}
          </FoldedList>
        </Fold>
      ) : null}
      {names.length > 0 ? (
        <Fold title={copy.foldNames} hint={names.length}>
          <FoldedList>
            {names.map((used) => (
              <Pair key={used.name} value={copy.usedIn(used.files)}>
                <span className="font-mono">
                  <SoftBreaks text={used.name} />
                </span>
              </Pair>
            ))}
          </FoldedList>
        </Fold>
      ) : null}
      {parts.length > 0 ? (
        <Fold title={copy.foldParts} hint={parts.length}>
          <p className="text-[15px] text-[var(--color-text-secondary)]">{copy.partsLine(parts.length)}</p>
          <FoldedList>
            {parts.map((part) => (
              <Pair key={part.name} value={copy.factLines(part.lines)}>
                <span className="block font-medium">{part.name}</span>
                <span className="block font-mono text-[var(--color-text-secondary)]">{part.methods.join(", ")}</span>
              </Pair>
            ))}
          </FoldedList>
        </Fold>
      ) : null}
      {reach ? <TestFold tests={reach.run_first} fileHref={fileHref} copy={copy} /> : null}
      {reach && reach.decisions.length > 0 ? (
        <Fold title={copy.foldDecisions} hint={reach.decisions.length}>
          <FoldedList>
            {reach.decisions.map((decision) => (
              <Pair key={decision.id}>{decision.title}</Pair>
            ))}
          </FoldedList>
        </Fold>
      ) : null}
      {prompt ? (
        <Fold title={copy.foldPrompt} hint={copy.wholePrompt}>
          <Code>{prompt}</Code>
        </Fold>
      ) : null}
    </div>
  );
}

function TestFold({ tests, fileHref, copy }: { tests: string[]; fileHref: TargetPlanProps["fileHref"]; copy: RefactoringCopy }) {
  if (tests.length === 0) {
    return (
      <p className="border-t border-[var(--color-border-default)] py-2.5 pl-[22px] text-[15px] text-[var(--color-text-secondary)]">
        {copy.noTests}
      </p>
    );
  }
  return (
    <Fold title={copy.foldTests} hint={copy.files(tests.length)}>
      <FoldedList>
        {tests.map((path) => (
          <Pair key={path}>
            <PathLink path={path} fileHref={fileHref} />
          </Pair>
        ))}
      </FoldedList>
    </Fold>
  );
}

function Fold({ title, hint, children }: { title: string; hint: ReactNode; children: ReactNode }) {
  return (
    <CollapsibleSection
      headingLevel="h3"
      title={<span className="text-[var(--color-text-primary)]">{title}</span>}
      hint={hint}
    >
      {children}
    </CollapsibleSection>
  );
}

function Pair({ value, children }: { value?: string; children: ReactNode }) {
  return (
    <li className="flex flex-wrap justify-between gap-x-6 gap-y-0.5 py-2 text-xs text-[var(--color-text-primary)]">
      <span className="min-w-0 flex-1 [overflow-wrap:anywhere]">{children}</span>
      {value ? <span className="shrink-0 tabular-nums text-[var(--color-text-tertiary)]">{value}</span> : null}
    </li>
  );
}

/** Code and prompts wrap, so nothing scrolls sideways and nothing is cut. */
function Code({ children }: { children: string }) {
  return (
    <pre className="mt-1 whitespace-pre-wrap rounded-md bg-[var(--color-bg-inset)] px-3.5 py-3 font-mono text-xs leading-relaxed text-[var(--color-text-primary)] [overflow-wrap:anywhere]">
      {children}
    </pre>
  );
}

function PlanSkeleton({ label }: { label: string }) {
  return (
    <SkeletonRegion label={label} className="mt-[30px] space-y-6">
      <Skeleton className="h-8 w-64 max-w-full" />
      <Skeleton className="h-16 w-[68ch] max-w-full" />
      <Skeleton className="h-32 w-full" />
    </SkeletonRegion>
  );
}

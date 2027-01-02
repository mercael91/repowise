"use client";

import { useMemo, useState } from "react";
import type { ChangeKind, Reach } from "@repowise-dev/types/refactoring";
import { SoftBreaks } from "../docs/page-name";
import { cn } from "../lib/cn";
import { AdaptivePanel } from "../shared/adaptive-panel";
import { FoldedList } from "../shared/folded-list";
import type { RefactoringCopy } from "./page-copy";
import { FOCUS_RING } from "./place-groups";
import { type Claim, claimOf, keepsForSure } from "./place-words";
import {
  PHONE_FAN,
  phoneThreads,
  type ReachGroup,
  type ReachItem,
  reachGroups,
  type Thread,
  wideLayout,
} from "./reach-layout";
import { useWidth } from "./use-width";

/** Below this the labels stand under the plate instead of beside it. */
const PHONE_WIDTH = 680;
const MAX_NAMES = 6;
const NAME_ROW = 26;
const MANY_THREADS = 150;

export interface ReachPictureProps {
  reach: Reach;
  name: string;
  /** What it is: "Class, 2,286 lines, 98 methods". */
  kind: string;
  fileHref?: ((path: string, line?: number) => string) | undefined;
  copy: RefactoringCopy;
}

/**
 * The changed thing in the middle with a thread to every file tied to it: straight
 * where the file changes, loose where it keeps working, dotted where nobody can tell.
 */
export function ReachPicture({ reach, name, kind, fileHref, copy }: ReachPictureProps) {
  const [ref, width] = useWidth<HTMLDivElement>(1128);
  const [lit, setLit] = useState<number | null>(null);
  const [openKey, setOpenKey] = useState<string | null>(null);
  const claim = claimOf(reach);
  const groups = useMemo(() => reachGroups(reach, claim, copy), [reach, claim, copy]);
  const phone = width < PHONE_WIDTH;
  const names = reach.names_used.filter((used) => used.name !== name);
  const shownNames = names.slice(0, MAX_NAMES);
  const plateHeight =
    76 + (shownNames.length ? shownNames.length * NAME_ROW + 10 : 0) + (names.length > MAX_NAMES ? 24 : 0);
  const wide = useMemo(() => wideLayout(groups, width, plateHeight), [groups, width, plateHeight]);
  const threads = useMemo(() => (phone ? phoneThreads(groups, width) : wide.threads), [phone, groups, width, wide]);
  const open = groups.find((g) => g.key === openKey);
  if (groups.length === 0) return null;

  const plate = (
    <Plate
      change={reach.kind}
      name={name}
      kind={kind}
      names={shownNames}
      more={names.length - shownNames.length}
      roomy={phone || wide.roomy}
      copy={copy}
      {...(phone ? {} : { box: wide.plate })}
    />
  );
  const svg = (
    <Threads
      threads={threads}
      lit={lit}
      dense={threads.length > MANY_THREADS}
      {...(phone ? { height: PHONE_FAN } : { height: wide.height })}
    />
  );
  const button = (group: ReachGroup, i: number) => (
    <button
      key={group.key}
      type="button"
      aria-haspopup="dialog"
      onClick={() => setOpenKey(group.key)}
      onPointerEnter={() => setLit(i)}
      onPointerLeave={() => setLit(null)}
      onFocus={() => setLit(i)}
      onBlur={() => setLit(null)}
      style={phone ? undefined : { left: wide.labels[i]!.x, top: wide.labels[i]!.y, width: wide.labels[i]!.width }}
      className={cn(
        "leading-[1.3] hover:bg-[var(--color-bg-selected)]",
        FOCUS_RING,
        phone
          ? "grid w-full grid-cols-[minmax(0,1fr)_auto] items-center gap-2.5 border-t border-[var(--color-table-divider)] py-2.5 text-left text-[15px]"
          : cn(
              "absolute -translate-y-1/2 rounded-md px-2 py-[3px]",
              wide.roomy ? "text-[15px]" : "text-xs",
              group.side === "left" ? "text-right" : "text-left",
            ),
      )}
    >
      <span
        className={cn(
          "min-w-0 [overflow-wrap:anywhere]",
          group.quiet ? "text-[var(--color-text-secondary)]" : "font-medium text-[var(--color-text-primary)]",
        )}
      >
        <SoftBreaks text={group.name} />
      </span>
      <span className={cn("text-xs text-[var(--color-text-tertiary)]", !phone && "block")}>{group.sub}</span>
    </button>
  );

  const inCode = groups.filter((g) => g.side === "left").reduce((sum, g) => sum + g.items.length, 0);
  const inTests = threads.length - inCode;
  return (
    <div ref={ref} role="group" aria-label={copy.picture(name, groups.length)} className={cn("min-w-0", phone ? "mt-5" : "mt-2")}>
      {phone ? (
        <>
          {plate}
          {svg}
          {claim === "copies" ? null : (
            <p className="mt-0.5 mb-2 flex justify-between text-xs text-[var(--color-text-tertiary)]">
              <span>{copy.filesInCode(inCode)}</span>
              <span>{copy.tests(inTests)}</span>
            </p>
          )}
          {groups.map(button)}
        </>
      ) : (
        <div className="relative" style={{ height: wide.height }}>
          {svg}
          {plate}
          {groups.map(button)}
        </div>
      )}
      <AdaptivePanel
        open={open !== undefined}
        onOpenChange={(next) => {
          if (!next) setOpenKey(null);
        }}
        title={open?.name ?? ""}
        titleClassName="text-lg font-semibold leading-snug text-[var(--color-text-primary)] [overflow-wrap:anywhere]"
        closeLabel={copy.closePanel}
      >
        {open ? (
          <GroupFiles group={open} claim={claim} keepsSure={keepsForSure(reach)} fileHref={fileHref} copy={copy} />
        ) : null}
      </AdaptivePanel>
    </div>
  );
}

function Threads({ threads, lit, dense, height }: { threads: Thread[]; lit: number | null; dense: boolean; height: number }) {
  return (
    <svg
      aria-hidden
      width="100%"
      height={height}
      className={cn("pointer-events-none block overflow-visible", height !== PHONE_FAN && "absolute inset-0")}
    >
      {threads.map((thread, i) => (
        <ThreadLine
          key={i}
          thread={thread}
          light={lit === null ? "all" : thread.group === lit ? "on" : "off"}
          dense={dense}
          dotRadius={threads.length > 70 ? 1.4 : 2.4}
        />
      ))}
    </svg>
  );
}

interface ThreadLook {
  strength: number;
  denseStrength: number;
  dot: number;
  tone: string;
  dash?: string;
}

const SOLID = "text-[var(--color-text-primary)]";
/** What a file has to do is told by its line: solid, faint or dotted. */
const THREAD_LOOK: Record<NonNullable<Thread["state"]> | "tied", ThreadLook> = {
  changes: { strength: 0.72, denseStrength: 0.4, dot: 1, tone: SOLID },
  keeps_working: { strength: 0.34, denseStrength: 0.2, dot: 0.6, tone: "text-[var(--color-text-tertiary)]" },
  look: { strength: 0.6, denseStrength: 0.6, dot: 1, tone: SOLID, dash: "2 4" },
  tied: { strength: 0.45, denseStrength: 0.45, dot: 1, tone: SOLID },
};

/** One file: its line from the plate, and its dot. Pointing at a group dims the others. */
function ThreadLine({
  thread,
  light,
  dense,
  dotRadius,
}: {
  thread: Thread;
  light: "all" | "on" | "off";
  dense: boolean;
  dotRadius: number;
}) {
  const state = thread.state ?? "tied";
  const look = THREAD_LOOK[state];
  const strength = { all: dense ? look.denseStrength : look.strength, on: 0.95, off: 0.07 }[light];
  return (
    <g className={look.tone}>
      <path
        d={thread.path}
        data-state={state}
        fill="none"
        stroke="currentColor"
        strokeWidth={dense ? 1 : 1.25}
        strokeOpacity={strength}
        strokeDasharray={look.dash}
        className="transition-[stroke-opacity] motion-reduce:transition-none"
      />
      <circle
        cx={thread.dot.x}
        cy={thread.dot.y}
        r={dotRadius}
        opacity={light === "off" ? 0.18 : look.dot}
        {...(state === "look"
          ? { className: "fill-[var(--color-bg-root)] stroke-[var(--color-text-primary)]" }
          : { fill: "currentColor" })}
      />
    </g>
  );
}

const PLUM = "border-[var(--color-accent-secondary)]";

/** The mark of each change on the plate: a cut, an empty outline left behind, a second copy. */
const PLATE_MARK: Record<ChangeKind, string> = {
  split: "",
  move: `before:absolute before:-inset-[1.5px] before:-z-10 before:rounded-[10px] before:border-[1.5px] before:border-dashed before:opacity-75 before:content-[''] before:translate-x-1 before:-translate-y-1 md:before:translate-x-0 md:before:-translate-y-[22px] md:before:scale-[.97] before:border-[var(--color-accent-secondary)]`,
  merge: `before:absolute before:-inset-[1.5px] before:-z-10 before:rounded-[10px] before:border-[1.5px] before:opacity-80 before:content-[''] before:translate-x-[9px] before:-translate-y-[9px] before:border-[var(--color-accent-secondary)]`,
  rename: "",
  remove: "border-dashed",
};
const NAME_MARK: Partial<Record<ChangeKind, string>> = {
  rename: "underline decoration-dashed decoration-[1.5px] underline-offset-[6px] decoration-[var(--color-accent-secondary)]",
  remove: "line-through decoration-2 decoration-[var(--color-accent-secondary)]",
};

function Plate({
  change,
  name,
  kind,
  names,
  more,
  roomy,
  box,
  copy,
}: {
  change: ChangeKind;
  name: string;
  kind: string;
  names: Reach["names_used"];
  more: number;
  roomy: boolean;
  box?: { x: number; y: number; width: number; height: number };
  copy: RefactoringCopy;
}) {
  return (
    <div
      // Its own layer, so the outline a mark leaves behind stays above the page's ground.
      className={cn("isolate", box ? "absolute" : "relative")}
      style={box ? { left: box.x, top: box.y, width: box.width } : undefined}
    >
      <div
        style={box ? { minHeight: box.height } : undefined}
        className={cn(
          "relative rounded-[10px] border-[1.5px] bg-[var(--color-bg-surface)] pt-4 pb-2.5 shadow-[0_0_0_6px_color-mix(in_srgb,var(--color-accent-secondary)_9%,transparent)]",
          PLUM,
          PLATE_MARK[change],
        )}
      >
        <div
          className={cn(
            "relative px-[18px] pb-3",
            change === "split" &&
              "after:absolute after:-inset-x-3 after:bottom-0 after:border-t-[1.5px] after:border-dashed after:border-[var(--color-accent-secondary)] after:content-['']",
          )}
        >
          <strong
            className={cn(
              "block font-mono font-semibold leading-[1.3] text-[var(--color-text-primary)] [overflow-wrap:anywhere]",
              roomy ? "text-xl" : "text-lg",
              NAME_MARK[change],
            )}
          >
            <SoftBreaks text={name} />
          </strong>
          <span className="mt-1 block text-xs text-[var(--color-text-tertiary)]">{kind}</span>
        </div>
        {names.map((used) => (
          <div
            key={used.name}
            className="flex min-h-[26px] items-center justify-between gap-3 border-t border-[var(--color-table-divider)] px-[18px] py-1 text-xs"
          >
            <span className="min-w-0 font-mono text-[var(--color-text-primary)] [overflow-wrap:anywhere]">
              <SoftBreaks text={used.name} />
            </span>
            <span className="shrink-0 text-[var(--color-text-tertiary)]">{copy.files(used.files)}</span>
          </div>
        ))}
        {more > 0 ? (
          <div className="border-t border-[var(--color-table-divider)] px-[18px] py-1 text-xs text-[var(--color-text-tertiary)]">
            {copy.moreNames(more)}
          </div>
        ) : null}
      </div>
    </div>
  );
}

/** The files behind one label, by what the change asks of them. */
function GroupFiles({
  group,
  claim,
  keepsSure,
  fileHref,
  copy,
}: {
  group: ReachGroup;
  claim: Claim;
  keepsSure: boolean;
  fileHref: ReachPictureProps["fileHref"];
  copy: RefactoringCopy;
}) {
  const parts: Array<{ title: string; items: ReachItem[] }> = [
    { title: copy.panelTied, items: group.items.filter((i) => i.state === null) },
    { title: copy.panelChanges(claim === "probably"), items: group.items.filter((i) => i.state === "changes") },
    { title: copy.panelLook, items: group.items.filter((i) => i.state === "look") },
    { title: copy.panelKeeps(keepsSure), items: group.items.filter((i) => i.state === "keeps_working") },
  ];
  return (
    <div className="space-y-6 px-4 py-5">
      {parts
        .filter((part) => part.items.length > 0)
        .map((part) => (
          <section key={part.title}>
            <h3 className="mb-2 text-[15px] font-semibold text-[var(--color-text-primary)]">{part.title}</h3>
            <FoldedList limit={12}>
              {part.items.map((item) => (
                <li key={item.path} className="py-2">
                  <PathLink path={item.path} line={item.line} fileHref={fileHref} />
                  {item.role ? <p className="text-xs text-[var(--color-text-secondary)]">{item.role}</p> : null}
                </li>
              ))}
            </FoldedList>
          </section>
        ))}
    </div>
  );
}

/** A path in full, a link only where the host can open files. */
export function PathLink({
  path,
  line,
  quiet = false,
  fileHref,
}: {
  path: string;
  line?: number | null;
  /** Under a title, where the title carries the weight. */
  quiet?: boolean;
  fileHref: ReachPictureProps["fileHref"];
}) {
  const text = (
    <>
      <SoftBreaks text={path} />
      {line ? <span className={quiet ? undefined : "text-[var(--color-text-tertiary)]"}>:{line}</span> : null}
    </>
  );
  const look = cn(
    "font-mono text-xs leading-normal [overflow-wrap:anywhere]",
    quiet ? "text-[var(--color-text-secondary)]" : "text-[var(--color-text-primary)]",
  );
  return fileHref ? (
    <a href={fileHref(path, line ?? undefined)} className={cn(look, "rounded hover:underline", FOCUS_RING)}>
      {text}
    </a>
  ) : (
    <span className={look}>{text}</span>
  );
}

"use client";

import { useState } from "react";
import type { CopyLine, PlaceEvidence, RefactoringPlace, TargetDetail } from "@repowise-dev/types/refactoring";
import { SoftBreaks } from "../docs/page-name";
import { formatDateWith, formatShortDate, parseDate } from "../lib/format";
import type { RefactoringCopy } from "./page-copy";
import { fileNames, partsTell, sizeReason } from "./place-words";
import { TipName, usePointerTip } from "./pointer-tip";
import { useWidth } from "./use-width";

const DAY_MS = 86_400_000;
const NOTE = "mt-2.5 max-w-[100ch] text-xs leading-normal text-[var(--color-text-tertiary)]";
/** Ink at a share of its strength on the page's own ground. */
const ink = (percent: number) =>
  `color-mix(in srgb, var(--color-text-primary) ${percent}%, var(--color-bg-root))`;

type Fixes = NonNullable<PlaceEvidence["fixes"]>;
type Parts = NonNullable<PlaceEvidence["parts"]>;

interface FixDaysProps {
  fixes: Fixes;
  /** The newest commit, where the window ends. */
  until: string;
  windowDays: number;
  /** The parts a fix can be tied to. Without them a dot has nothing more to say. */
  parts?: Parts | undefined;
  /** The part pointed at elsewhere: fixes that did not touch it step back. */
  litPart?: number | null;
  onPoint?: (fix: number | null) => void;
  copy: RefactoringCopy;
}

/** Fixes over time: one dot each, stacked by day. */
export function FixDays({ fixes, until, windowDays, parts, litPart = null, onPoint, copy }: FixDaysProps) {
  const [ref, width] = useWidth<HTMLDivElement>(1128);
  const point = (index: number | null) => onPoint?.(index);
  const tip = usePointerTip(() => point(null));
  // The window is cut into whole days, the newest commit in the last one.
  const start = Math.floor(parseDate(until).getTime() / DAY_MS) - windowDays + 1;
  const dayWidth = width / windowDays;
  const radius = Math.max(1, Math.min(dayWidth / 2 - 0.35, width < 600 ? 2.6 : 3.7));
  const step = 2 * radius + 1;
  const stacked = new Map<number, number>();
  const dots = fixes.map((fix) => {
    const day = Math.min(windowDays - 1, Math.max(0, Math.floor(parseDate(fix.at).getTime() / DAY_MS) - start));
    const height = stacked.get(day) ?? 0;
    stacked.set(day, height + 1);
    return { x: (day + 0.5) * dayWidth, height };
  });
  const axis = Math.max(5, ...stacked.values()) * step + 7;
  const months = monthStarts(start, windowDays);
  return (
    <div ref={ref} className="min-w-0">
      <svg
        role="img"
        aria-label={copy.fixDays(fixes.length, windowDays)}
        width="100%"
        height={axis + 20}
        className="block"
        onPointerLeave={tip.leave}
      >
        {months.map(({ day, date }) => (
          <g key={day}>
            <line x1={day * dayWidth} x2={day * dayWidth} y1={0} y2={axis} className="stroke-[var(--color-border-default)]" />
            <text x={day * dayWidth} y={axis + 16} className="fill-[var(--color-text-tertiary)] text-xs">
              {formatDateWith(date, {
                month: months.length > 6 || width < 600 ? "short" : "long",
                timeZone: "UTC",
              })}
            </text>
          </g>
        ))}
        <line x1={0} x2={width} y1={axis + 0.5} y2={axis + 0.5} className="stroke-[var(--color-border-hover)]" />
        {dots.map((dot, i) => {
          const fix = fixes[i]!;
          const off = litPart !== null && !fix.parts.includes(litPart);
          return (
            <circle
              key={i}
              cx={dot.x}
              cy={axis - 1 - (dot.height + 0.5) * step}
              r={radius}
              opacity={off ? 0.16 : 1}
              className="fill-[var(--color-text-primary)] hover:fill-[var(--color-accent-secondary)]"
              {...(parts
                ? tip.on((event) => {
                    const names = fix.parts.flatMap((p) => parts[p]?.name ?? []);
                    tip.show(event, copy.fixTip(formatShortDate(fix.at), copy.fixTouched(names)));
                    point(i);
                  })
                : {})}
            />
          );
        })}
      </svg>
      {tip.node}
      <p className={NOTE}>{copy.fixDaysNote(Boolean(parts))}</p>
    </div>
  );
}

/** The firsts of a month inside the window, thinned out for a year. */
function monthStarts(start: number, windowDays: number): Array<{ day: number; date: Date }> {
  const out = [];
  for (let day = 0; day < windowDays; day++) {
    const date = new Date((start + day) * DAY_MS);
    if (date.getUTCDate() === 1) out.push({ day, date });
  }
  return windowDays > 200 ? out.filter((_, i) => i % 2 === 0) : out;
}

interface MethodBlocksProps {
  parts: Parts;
  /** Fixes in all, and how many of them could be tied to a part. */
  total: number;
  tied: number;
  ofClass: boolean;
  lit?: ReadonlySet<number> | undefined;
  onPoint?: (part: number | null) => void;
  copy: RefactoringCopy;
}

/** A class or file as its parts: as wide as they are long, stronger with more fixes. */
export function MethodBlocks({ parts, total, tied, ofClass, lit, onPoint, copy }: MethodBlocksProps) {
  const [ref, width] = useWidth<HTMLDivElement>(1128);
  const tip = usePointerTip(() => onPoint?.(null));
  const most = Math.max(1, ...parts.map((p) => p.fixes));
  const lines = parts.reduce((sum, p) => sum + p.lines, 0) || 1;
  const rows = width < 600 ? 6 : 4;
  const perLine = (width * rows) / lines;
  return (
    <div className="mt-[30px]">
      <div
        ref={ref}
        role="img"
        aria-label={copy.blocks(
          parts.filter((p) => p.fixes > 0).length,
          parts.length,
          ofClass ? copy.methods : copy.functions,
        )}
        className="flex flex-wrap gap-[3px]"
        onPointerLeave={tip.leave}
      >
        {parts.map((part, i) => (
          <i
            key={i}
            data-part=""
            className="block h-[15px] rounded-[2px] md:h-[22px]"
            style={{
              flex: `${part.lines} 0 ${Math.max(4, part.lines * perLine * 0.86)}px`,
              maxWidth: "100%",
              ...(lit?.has(i)
                ? { background: "var(--color-accent-secondary)" }
                : part.fixes === 0
                  ? { boxShadow: "inset 0 0 0 1px var(--color-border-hover)" }
                  : { background: ink(Math.round(14 + (part.fixes / most) * 72)) }),
            }}
            {...tip.on((event) => {
              tip.show(
                event,
                <>
                  <TipName>{part.name}</TipName>
                  {copy.partTip(part.lines, part.fixes)}
                </>,
              );
              onPoint?.(i);
            })}
          />
        ))}
      </div>
      {tip.node}
      <p className={NOTE}>{copy.blocksNote(ofClass, tied, total)}</p>
    </div>
  );
}

/** Lines of one screen, which the bands under a function stand for. */
const SCREEN = 50;
/** Nesting is drawn solid above this many levels, and no higher than the cap. */
const DEEP_FROM = 3;
const DEPTH_CAP = 10;

/** A function as a skyline: how deep each line is nested. */
export function DepthSkyline({ depth, lineStart, copy }: { depth: number[]; lineStart: number; copy: RefactoringCopy }) {
  const count = depth.length;
  if (count === 0) return null;
  const top = (level: number) => DEPTH_CAP - Math.min(level, DEPTH_CAP);
  const hills = (from: number) =>
    `M0 ${top(from)}${depth.map((d, i) => `V${top(Math.max(d, from))}H${i + 1}`).join("")}V${top(from)}Z`;
  const bands = Array.from({ length: Math.ceil(count / (2 * SCREEN)) }, (_, i) => i * 2 * SCREEN);
  return (
    <div>
      <svg
        role="img"
        aria-label={copy.depth(count)}
        // A short function is drawn short: 240 lines fill the width.
        style={{ width: `${Math.min(100, (count / 240) * 100)}%` }}
        viewBox={`0 0 ${count} ${DEPTH_CAP}`}
        preserveAspectRatio="none"
        className="block h-[90px] min-w-[min(100%,20rem)] border-b border-[var(--color-border-hover)] md:h-[130px]"
      >
        {bands.map((at) => (
          <rect
            key={at}
            x={at}
            y={0}
            width={Math.min(SCREEN, count - at)}
            height={DEPTH_CAP}
            opacity={0.045}
            className="fill-[var(--color-text-primary)]"
          />
        ))}
        <path d={hills(0)} style={{ fill: ink(26) }} />
        <path d={hills(DEEP_FROM)} className="fill-[var(--color-text-primary)]" />
      </svg>
      <p className={NOTE}>{copy.depthNote(lineStart, lineStart + count - 1)}</p>
    </div>
  );
}

/** Characters a line of a copy may take before it is drawn at full width. */
const COPY_COLUMNS = 110;
const COPY_LINE_PX = 4;

/** Copies side by side as line bars: faint where they are the same, strong where they differ. */
export function CopyBars({ copies, copy }: { copies: NonNullable<PlaceEvidence["copies"]>; copy: RefactoringCopy }) {
  const names = fileNames(copies.map((one) => one.path));
  const nameOf = (path: string) => names.get(path) ?? path;
  return (
    <div>
      <div className="grid grid-cols-2 gap-x-4 gap-y-5 md:grid-cols-[repeat(auto-fit,minmax(180px,240px))] md:gap-9">
        {copies.map((one) => (
          <div key={`${one.path}:${one.line}`} className="min-w-0">
            <p className="mb-2.5 font-mono text-xs leading-normal text-[var(--color-text-secondary)] [overflow-wrap:anywhere]">
              <SoftBreaks text={`${nameOf(one.path)}:${one.line}`} />
              {one.fixes === undefined ? null : <span className="block">{copy.bugFixes(one.fixes)}</span>}
            </p>
            <svg
              role="img"
              aria-label={copy.copyBars(
                nameOf(one.path),
                one.lines.filter((l) => !l.same).length,
                one.lines.length,
              )}
              viewBox={`0 0 ${COPY_COLUMNS} ${one.lines.length * COPY_LINE_PX}`}
              preserveAspectRatio="none"
              height={one.lines.length * COPY_LINE_PX}
              className="block w-full"
            >
              {one.lines.map((line, i) => (
                <CopyBar key={i} line={line} at={i} />
              ))}
            </svg>
          </div>
        ))}
      </div>
      <p className={NOTE}>{copy.copyBarsNote}</p>
    </div>
  );
}

function CopyBar({ line, at }: { line: CopyLine; at: number }) {
  if (line.length === 0) return null;
  const x = Math.min(line.indent, COPY_COLUMNS - 2);
  return (
    <rect
      x={x}
      y={at * COPY_LINE_PX}
      width={Math.min(COPY_COLUMNS - x, Math.max(2, line.length))}
      height={COPY_LINE_PX - 1}
      style={{ fill: line.same ? ink(17) : "var(--color-text-primary)" }}
    />
  );
}

/** The one drawing of an opened place, or nothing where its facts do not carry one. */
export function PlaceDrawing({ place, detail, copy }: { place: RefactoringPlace; detail: TargetDetail; copy: RefactoringCopy }) {
  const evidence = detail.evidence;
  if (!evidence) return null;
  if (place.group === "bugs") return <FixPicture evidence={evidence} place={place} detail={detail} copy={copy} />;
  if (place.group === "size") {
    const lineStart = sizeReason(place)?.line_start ?? detail.line_start;
    return evidence.depth && lineStart !== null ? (
      <DepthSkyline depth={evidence.depth} lineStart={lineStart} copy={copy} />
    ) : null;
  }
  return evidence.copies?.length ? <CopyBars copies={evidence.copies} copy={copy} /> : null;
}

function FixPicture({
  evidence,
  place,
  detail,
  copy,
}: {
  evidence: PlaceEvidence;
  place: RefactoringPlace;
  detail: TargetDetail;
  copy: RefactoringCopy;
}) {
  const [fix, setFix] = useState<number | null>(null);
  const [part, setPart] = useState<number | null>(null);
  const { fixes, until, parts } = evidence;
  if (!fixes?.length || !until) return null;
  const shown = partsTell(evidence) ? parts : undefined;
  return (
    <>
      <FixDays
        fixes={fixes}
        until={until}
        windowDays={place.window_days}
        parts={shown}
        litPart={part}
        onPoint={setFix}
        copy={copy}
      />
      {shown ? (
        <MethodBlocks
          parts={shown}
          total={fixes.length}
          tied={fixes.filter((f) => f.parts.length > 0).length}
          ofClass={detail.kind !== "file"}
          lit={fix === null ? undefined : new Set(fixes[fix]?.parts)}
          onPoint={setPart}
          copy={copy}
        />
      ) : null}
    </>
  );
}

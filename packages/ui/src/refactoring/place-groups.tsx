"use client";

import { useState, type ReactNode } from "react";
import type { PlaceGroup, RefactoringPlace } from "@repowise-dev/types/refactoring";
import { SoftBreaks } from "../docs/page-name";
import { cn } from "../lib/cn";
import { formatNumber } from "../lib/format";
import { ACTION_LINK } from "../shared/link-styles";
import type { RefactoringCopy } from "./page-copy";
import { fact, GROUP_ORDER, sizeReason, whereabouts } from "./place-words";

/** Rows open at first, by group. */
const OPEN_ROWS: Record<PlaceGroup, number> = { bugs: 7, size: 5, copies: 4 };

export const FOCUS_RING =
  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--color-focus-ring)]";

/** A name with where it is and one fact. The whole row is the button. */
export function TargetRow({
  target,
  name,
  where,
  value,
  onSelect,
}: {
  target: string;
  name: string;
  where: string;
  value: string;
  onSelect: (target: string) => void;
}) {
  return (
    <li>
      <button
        type="button"
        data-target={target}
        onClick={() => onSelect(target)}
        className={cn(
          "-mx-2 flex min-h-11 w-[calc(100%+1rem)] items-center justify-between gap-4 rounded-md px-2 py-1.5 text-left hover:bg-[var(--color-bg-selected)] md:min-h-0 md:items-baseline",
          FOCUS_RING,
        )}
      >
        <span className="min-w-0 font-mono [overflow-wrap:anywhere]">
          <span className="block text-sm font-medium leading-[1.45] text-[var(--color-text-primary)]">
            <SoftBreaks text={name} />
          </span>
          <span className="block text-xs leading-normal text-[var(--color-text-tertiary)]">
            <SoftBreaks text={where} />
          </span>
        </span>
        <span className="shrink-0 whitespace-nowrap text-xs tabular-nums text-[var(--color-text-secondary)]">
          {value}
        </span>
      </button>
    </li>
  );
}

/** A group's title with its count, one line, and what it holds. */
export function RowSection({
  title,
  count,
  line,
  className,
  children,
}: {
  title: string;
  count?: number;
  line?: string;
  className?: string;
  children: ReactNode;
}) {
  return (
    <section className={cn("min-w-0", className)}>
      <h2 className="text-lg font-semibold leading-snug text-[var(--color-text-primary)]">
        {title}
        {count === undefined ? null : (
          <span className="ml-2 font-normal tabular-nums text-[var(--color-text-tertiary)]">{formatNumber(count)}</span>
        )}
      </h2>
      {line ? <p className="mt-0.5 text-xs text-[var(--color-text-secondary)]">{line}</p> : null}
      {children}
    </section>
  );
}

export interface PlaceGroupsProps {
  places: RefactoringPlace[];
  onSelect: (target: string) => void;
  /** Opens the group that folds this target away, so that focus can return to its row. */
  reveal?: string | null | undefined;
  /** Two columns where there is room, for a page without a map. */
  wide?: boolean;
  copy: RefactoringCopy;
}

/** Every place as a plain row, in the group of its first reason. An empty group is not drawn. */
export function PlaceGroups({ places, onSelect, reveal, wide = false, copy }: PlaceGroupsProps) {
  const groups = GROUP_ORDER.map((group) => ({ group, rows: places.filter((p) => p.group === group) })).filter(
    (g) => g.rows.length > 0,
  );
  return (
    <div
      className={cn(
        "grid min-w-0 grid-cols-[minmax(0,1fr)] gap-y-8",
        // The second group takes the height of its column, so opening it moves nothing beside it.
        wide &&
          "md:grid-cols-2 md:grid-rows-[auto_1fr] md:gap-x-18 md:[&>:nth-child(2)]:col-start-2 md:[&>:nth-child(2)]:row-span-2 md:[&>:nth-child(2)]:row-start-1",
      )}
    >
      {groups.map(({ group, rows }) => (
        <PlaceGroupRows key={group} group={group} rows={rows} onSelect={onSelect} reveal={reveal} copy={copy} />
      ))}
    </div>
  );
}

function PlaceGroupRows({
  group,
  rows,
  onSelect,
  reveal,
  copy,
}: {
  group: PlaceGroup;
  rows: RefactoringPlace[];
  onSelect: (target: string) => void;
  reveal: string | null | undefined;
  copy: RefactoringCopy;
}) {
  const limit = OPEN_ROWS[group];
  const [open, setOpen] = useState(() => rows.findIndex((p) => p.target === reveal) >= limit);
  const shown = open ? rows : rows.slice(0, limit);
  const hasClass = rows.some((p) => sizeReason(p)?.symbol_kind === "class");
  return (
    <RowSection title={copy.group[group]} count={rows.length} line={copy.groupLine(group, hasClass)}>
      <ul className="mt-2">
        {shown.map((place) => (
          <TargetRow
            key={place.id}
            target={place.target}
            name={place.name}
            where={whereabouts(place)}
            value={fact(place, copy)}
            onSelect={onSelect}
          />
        ))}
      </ul>
      {rows.length > limit ? (
        <button
          type="button"
          aria-expanded={open}
          onClick={() => setOpen((v) => !v)}
          className={cn("mt-2.5 rounded text-xs", ACTION_LINK, FOCUS_RING)}
        >
          {open ? copy.showFewer : copy.showAll(rows.length)}
        </button>
      ) : null}
    </RowSection>
  );
}

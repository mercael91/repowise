"use client";

import { useEffect, useRef, type ReactNode } from "react";
import type { PlacesPage, TargetDetail } from "@repowise-dev/types/refactoring";
import { cn } from "../lib/cn";
import { ApiError } from "../shared/api-error";
import { CommandLine } from "../shared/command-line";
import { ACTION_LINK, INLINE_LINK } from "../shared/link-styles";
import { PageFrame } from "../shared/page-shell";
import { Skeleton, SkeletonRegion } from "../ui/skeleton";
import { FunctionSkyline } from "./function-skyline";
import { FOCUS_RING, PlaceGroups, RowSection, TargetRow } from "./place-groups";
import { PlaceSummary } from "./place-summary";
import { DEFAULT_COPY, GROUP_ORDER, headline, type RefactoringCopy, shortPath } from "./place-words";
import { TargetField, type TargetHit } from "./target-field";

export interface RefactoringPageProps {
  page?: PlacesPage | undefined;
  error?: boolean;
  onRetry?: (() => void) | undefined;
  /** The chosen place or file, when there is a map to show it on. */
  selected?: string | null | undefined;
  /** What is known about the chosen one. */
  selectedDetail?: TargetDetail | undefined;
  onSelect?: ((target: string | null) => void) | undefined;
  onOpen: (target: string) => void;
  search: (query: string) => Promise<TargetHit[]>;
  onCopyPrompt?: ((target: string) => void | Promise<void>) | undefined;
  onShowSkipped?: (() => void) | undefined;
  /** The map of the code. Without it the rows take the width and open the plan. */
  map?: ReactNode;
  /** How this index gets newer: a sentence, and a command where a person runs one. */
  updateHint: { text: string; command?: string };
  /** The target a person comes back from: focus returns to its row, or to the field. */
  returnTo?: string | null | undefined;
  copy?: Partial<RefactoringCopy> | undefined;
}

/** The places of a repository worth a look, and the way to plan any other change. */
export function RefactoringPage(props: RefactoringPageProps) {
  const { page, error = false, onRetry } = props;
  const copy: RefactoringCopy = { ...DEFAULT_COPY, ...props.copy };
  return (
    <PageFrame maxWidth="wide" className="space-y-0">
      {page ? (
        <LoadedPage {...props} page={page} copy={copy} />
      ) : error ? (
        <ApiError
          title={copy.errorTitle}
          message={copy.errorLine}
          retryLabel={copy.retry}
          {...(onRetry ? { onRetry } : {})}
        />
      ) : (
        <PageSkeleton label={copy.loading} />
      )}
    </PageFrame>
  );
}

const COLUMNS =
  "grid grid-cols-[minmax(0,1fr)] items-start gap-y-5 md:grid-cols-[minmax(0,1fr)_320px] md:gap-x-8 md:gap-y-6 min-[77.5rem]:grid-cols-[minmax(0,1fr)_384px] min-[77.5rem]:gap-x-14 min-[112.5rem]:grid-cols-[minmax(0,1fr)_440px] min-[112.5rem]:gap-x-18";

type LoadedProps = Omit<RefactoringPageProps, "page" | "copy"> & { page: PlacesPage; copy: RefactoringCopy };

function LoadedPage(props: LoadedProps) {
  const { page, selected, onSelect, map, returnTo, copy } = props;
  const root = useRef<HTMLDivElement>(null);
  const hasMap = Boolean(map) && page.state === "ready" && page.places.length > 0 && !page.small;
  const chosen = hasMap && onSelect ? (selected ?? null) : null;
  const left = useReturnFocus(root, chosen, returnTo ?? null);
  return (
    <div
      ref={root}
      onKeyDown={(event) => {
        if (event.key === "Escape" && chosen !== null && !event.defaultPrevented) onSelect?.(null);
      }}
    >
      <PageHead {...props} className={chosen === null ? undefined : "max-md:hidden"} />
      <SkippedNote {...props} />
      {page.state === "needs_index" ? (
        <NeedsIndex hint={props.updateHint} copy={copy} />
      ) : hasMap ? (
        <MapAndPlaces {...props} chosen={chosen} reveal={left.current ?? returnTo} />
      ) : (
        <PlacesOnly {...props} />
      )}
    </div>
  );
}

/** The headline, and the field beside it. */
function PageHead({ page, onOpen, search, copy, className }: LoadedProps & { className: string | undefined }) {
  const { title, lead, place } = headline(page, copy);
  return (
    <header className={cn(COLUMNS, className)}>
      <div className="min-w-0">
        <h1 className="max-w-[26ch] text-[26px] font-semibold leading-[1.18] tracking-[-.022em] text-[var(--color-text-primary)] [overflow-wrap:anywhere] [text-wrap:balance] md:text-[32px]">
          {title}
        </h1>
        <p className="mt-2.5 max-w-[72ch] text-[15px] leading-relaxed text-[var(--color-text-secondary)]">
          {lead}{" "}
          {place ? (
            <button
              type="button"
              onClick={() => onOpen(place.target)}
              className={cn("rounded", INLINE_LINK, FOCUS_RING)}
            >
              {copy.openPlan}
            </button>
          ) : null}
        </p>
      </div>
      <TargetField search={search} mostUsed={page.most_used} onOpen={onOpen} copy={copy} />
    </header>
  );
}

function SkippedNote({ page, onShowSkipped, copy }: LoadedProps) {
  if (page.skipped_files === 0 || page.state !== "ready") return null;
  return (
    <p className="mt-8 border-l-2 border-[var(--color-warning)] py-0.5 pl-3 text-xs text-[var(--color-text-secondary)]">
      {copy.skipped(page.skipped_files)}{" "}
      {onShowSkipped ? (
        <button type="button" onClick={onShowSkipped} className={cn("rounded", ACTION_LINK, FOCUS_RING)}>
          {copy.seeSkipped}
        </button>
      ) : null}
    </p>
  );
}

function NeedsIndex({ hint, copy }: { hint: RefactoringPageProps["updateHint"]; copy: RefactoringCopy }) {
  return (
    <section className="mt-14 max-w-[60ch]">
      <h2 className="text-lg font-semibold text-[var(--color-text-primary)]">{copy.oldTitle}</h2>
      <p className="mt-1.5 text-[15px] text-[var(--color-text-secondary)]">
        {copy.oldLine} {hint.text}
      </p>
      {hint.command ? <CommandLine command={hint.command} /> : null}
    </section>
  );
}

function MapAndPlaces({
  page,
  map,
  chosen,
  reveal,
  selectedDetail,
  onSelect,
  onOpen,
  onCopyPrompt,
  copy,
}: LoadedProps & { chosen: string | null; reveal: string | null | undefined }) {
  return (
    <div className={cn(COLUMNS, "mt-9 md:mt-5", chosen !== null && "max-md:mt-0")}>
      <div
        data-map=""
        className="mx-auto w-full min-w-0 md:sticky md:top-4 md:max-w-[calc((100vh-130px)*1.163)]"
      >
        {map}
      </div>
      <div className="min-w-0">
        {chosen !== null && onSelect ? (
          <PlaceSummary
            target={chosen}
            places={page.places}
            detail={selectedDetail}
            onSelect={onSelect}
            onOpen={onOpen}
            onCopyPrompt={onCopyPrompt}
            copy={copy}
          />
        ) : (
          <PlaceGroups places={page.places} onSelect={onSelect ?? onOpen} reveal={reveal} copy={copy} />
        )}
      </div>
    </div>
  );
}

function PlacesOnly({ page, onOpen, returnTo, copy }: LoadedProps) {
  const small = page.state === "ready" ? page.small : undefined;
  if (small || page.places.length === 0) {
    return <QuietPage page={page} small={small} onOpen={onOpen} reveal={returnTo} copy={copy} />;
  }
  return (
    <div className="mt-11">
      <PlaceGroups wide places={page.places} onSelect={onOpen} reveal={returnTo} copy={copy} />
    </div>
  );
}

/**
 * Puts the focus back where a person left: on the row of the place, on the map, or
 * on the field for something that is in neither. Returns what was chosen last.
 */
function useReturnFocus(root: React.RefObject<HTMLElement | null>, chosen: string | null, returnTo: string | null) {
  const last = useRef<string | null>(returnTo);
  const mounted = useRef(false);
  useEffect(() => {
    const comesBack = mounted.current ? chosen === null && last.current !== null : returnTo !== null;
    mounted.current = true;
    if (chosen === null && comesBack && root.current) {
      const rows = [...root.current.querySelectorAll<HTMLElement>("[data-target]")];
      const row = rows.find((el) => el.dataset.target === last.current);
      const map = root.current.querySelector<HTMLElement>('[data-map] [tabindex="0"]');
      const field = root.current.querySelector<HTMLElement>("[data-target-field] input");
      (row ?? map ?? field)?.focus({ preventScroll: row === undefined });
    }
    last.current = chosen;
  }, [chosen, returnTo, root]);
  return last;
}

/** A repository with little or nothing on the list: still every function, and what hangs on most. */
function QuietPage({
  page,
  small,
  onOpen,
  reveal,
  copy,
}: {
  page: PlacesPage;
  small: PlacesPage["small"];
  onOpen: (target: string) => void;
  reveal: string | null | undefined;
  copy: RefactoringCopy;
}) {
  const missing = GROUP_ORDER.filter((group) => !page.places.some((p) => p.group === group));
  return (
    <>
      {small?.length ? (
        <div className="mt-7 md:mt-10">
          <FunctionSkyline functions={small} places={page.places} onOpen={onOpen} copy={copy} />
        </div>
      ) : null}
      <div className="mt-12 grid grid-cols-[minmax(0,1fr)] gap-x-18 gap-y-9 md:grid-cols-2">
        {page.state === "ready" ? (
          <div className="min-w-0 space-y-9">
            {page.places.length > 0 ? (
              <PlaceGroups places={page.places} onSelect={onOpen} reveal={reveal} copy={copy} />
            ) : null}
            {missing.length > 0 ? (
              <RowSection title={copy.lookedFor}>
                <ul className="mt-2 text-[15px] leading-relaxed text-[var(--color-text-secondary)]">
                  {missing.map((group) => (
                    <li key={group} className="py-1.5">
                      <b className="font-medium text-[var(--color-text-primary)]">{copy.group[group]}.</b>{" "}
                      {copy.notFound[group]}
                    </li>
                  ))}
                </ul>
              </RowSection>
            ) : null}
          </div>
        ) : null}
        {page.most_used.length > 0 ? (
          <RowSection title={copy.usedMost} line={copy.usedMostLine}>
            <ul className="mt-2">
              {page.most_used.map((used) => (
                <TargetRow
                  key={used.target}
                  target={used.target}
                  name={used.name}
                  where={shortPath(used.file)}
                  value={copy.files(used.files)}
                  onSelect={onOpen}
                />
              ))}
            </ul>
          </RowSection>
        ) : null}
      </div>
    </>
  );
}

function PageSkeleton({ label }: { label: string }) {
  return (
    <SkeletonRegion label={label}>
      <div className={COLUMNS}>
        <div className="space-y-3.5">
          <Skeleton className="h-[38px] w-[520px] max-w-[90%]" />
          <Skeleton className="h-[18px] w-[420px] max-w-[70%]" />
        </div>
        <Skeleton className="h-11 w-full md:mt-7" />
      </div>
      <div className="mt-11 grid gap-x-18 md:grid-cols-2">
        {[0, 1].map((column) => (
          <div key={column} className="space-y-3.5">
            {Array.from({ length: 7 }, (_, i) => (
              <Skeleton key={i} className="h-[34px]" />
            ))}
          </div>
        ))}
      </div>
    </SkeletonRegion>
  );
}

"use client";

import { useId } from "react";
import { Search } from "lucide-react";
import type { PlacesPage } from "@repowise-dev/types/refactoring";
import type { RefactoringCopy } from "./page-copy";
import { shortPath } from "./place-words";
import { SuggestField, type SuggestOption } from "./suggest-field";

/** A file or symbol the field can open. */
export interface TargetHit {
  target: string;
  name: string;
  file: string;
  /** Files that use it, when the search knows. */
  files?: number | undefined;
}

export interface TargetFieldProps {
  search: (query: string) => Promise<TargetHit[]>;
  /** Shown before anything is typed. */
  mostUsed?: PlacesPage["most_used"] | undefined;
  onOpen: (target: string) => void;
  copy: RefactoringCopy;
}

/** "What do you want to change?": opens the plan of any file, class or function, listed or not. */
export function TargetField({ search, mostUsed, onOpen, copy }: TargetFieldProps) {
  const id = useId();
  const option = (hit: TargetHit): SuggestOption => ({
    key: hit.target,
    name: hit.name,
    where: shortPath(hit.file),
    fact: hit.files === undefined ? undefined : copy.files(hit.files),
  });
  return (
    <div className="min-w-0 pt-1" data-target-field="">
      <label htmlFor={id} className="block text-[15px] font-semibold leading-snug text-[var(--color-text-primary)]">
        {copy.fieldLabel}
      </label>
      <SuggestField
        id={id}
        className="mt-2"
        placeholder={copy.fieldPlaceholder}
        listLabel={copy.fieldResults}
        find={async (query) => (await search(query)).map(option)}
        onPick={(picked) => onOpen(picked.key)}
        start={mostUsed?.length ? { heading: copy.usedMost, options: mostUsed.map(option) } : undefined}
        noneText={copy.fieldNone}
        failedText={copy.fieldFailed}
        icon={<Search aria-hidden className="h-[17px] w-[17px] shrink-0" />}
      />
    </div>
  );
}

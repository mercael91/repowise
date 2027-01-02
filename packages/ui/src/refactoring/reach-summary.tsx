import type { ReactNode } from "react";
import type { Reach } from "@repowise-dev/types/refactoring";
import { formatShortDate } from "../lib/format";
import type { RefactoringCopy } from "./page-copy";
import { claimOf, keepsForSure } from "./place-words";

/** The line a file is drawn with, beside the sentence that speaks of it. */
function Mark({ loose = false }: { loose?: boolean }) {
  return (
    <svg aria-hidden width="34" height="14" className="mr-2.5 inline-block align-middle">
      <path
        d={loose ? "M1 3Q17 20 33 3" : "M1 7L33 7"}
        fill="none"
        strokeWidth={1.4}
        className={loose ? "stroke-[var(--color-text-tertiary)]" : "stroke-[var(--color-text-primary)]"}
      />
    </svg>
  );
}

interface Words {
  title: ReactNode;
  line?: ReactNode;
}

/**
 * Who the change affects, in one sentence. It claims only what core can carry: "at
 * least" while something was not searched, "probably" where the rule is not proven, and
 * no "change" at all while a question is open.
 */
export function ReachSentence({ reach, waiting, copy }: { reach: Reach; waiting: boolean; copy: RefactoringCopy }) {
  const { title, line } = wordsOf(reach, waiting, copy);
  return (
    <div aria-live="polite" className="mt-6 flex flex-wrap items-baseline gap-x-7 gap-y-1">
      <h3 className="text-lg font-semibold leading-snug text-[var(--color-text-primary)]">{title}</h3>
      {line ? <p className="text-[15px] text-[var(--color-text-secondary)]">{line}</p> : null}
    </div>
  );
}

function wordsOf(reach: Reach, waiting: boolean, copy: RefactoringCopy): Words {
  if (reach.status === "not_found") return { title: copy.notStored };
  const claim = claimOf(reach);
  const least = !reach.complete;
  if (claim === "copies") {
    const users = new Set(reach.copies.flatMap((c) => c.users)).size;
    const unknown = reach.copies.filter((c) => !c.found).length;
    return {
      title: copy.copiesUsed(reach.copies.length, users || (unknown > 0 ? null : 0), least || unknown > 0),
      line: `${unknown > 0 && users > 0 ? `${copy.copiesUnknown(unknown)} ` : ""}${copy.tiedCheck}`,
    };
  }
  const tied = reach.files.length;
  if (tied === 0) return { title: copy.noUse, line: copy.noUseLine };
  if (claim === "open") return { title: copy.tied(tied, least), line: waiting ? copy.tiedOpen : copy.tiedCheck };
  const { changes, keeps_working: keeps } = reach.counts;
  return {
    title: (
      <>
        <Mark />
        {copy.changing(changes, least, claim === "probably")}
      </>
    ),
    line:
      keeps > 0 ? (
        <>
          <Mark loose />
          {copy.keeping(keeps, keepsForSure(reach), least)}
        </>
      ) : null,
  };
}

/** What the counts do not hold, in one quiet paragraph under the picture. */
export function ReachLimits({ reach, name, copy }: { reach: Reach; name: string; copy: RefactoringCopy }) {
  const open = claimOf(reach) === "open";
  const sentences = [
    !open && reach.counts.look > 0 ? copy.look(reach.counts.look) : "",
    reach.indexed_at ? copy.indexOf(formatShortDate(reach.indexed_at)) : "",
    reach.not_searched.length > 0 ? copy.notSearched(reach.not_searched) : "",
    reach.same_name > 0 ? copy.sameName(reach.same_name, name) : "",
    reach.counts.same_file_only > 0 ? copy.sameFileOnly(reach.counts.same_file_only) : "",
    // While a question is open the form already asks what a condition would say.
    ...(open ? [] : reach.conditions),
    copy.runtime,
  ];
  return (
    <p className="mt-2 max-w-[100ch] text-xs leading-normal text-[var(--color-text-tertiary)]">
      {sentences.filter(Boolean).join(" ")}
    </p>
  );
}

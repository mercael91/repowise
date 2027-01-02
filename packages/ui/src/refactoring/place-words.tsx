import type { ReactNode } from "react";
import type {
  BugsReason,
  CopiesReason,
  PlaceEvidence,
  PlaceGroup,
  PlacesPage,
  Reach,
  RefactoringPlace,
  SizeReason,
  TargetDetail,
} from "@repowise-dev/types/refactoring";
import { disambiguateBasenames } from "../lib/format";
import { foldPackagePrefix, splitPath } from "../lib/path-parts";
import type { RefactoringCopy } from "./page-copy";

export { DEFAULT_COPY, type RefactoringCopy } from "./page-copy";

export const GROUP_ORDER: readonly PlaceGroup[] = ["bugs", "size", "copies"];

/** A part must take over this share of the fixes, and this many, to be named as the worst. */
const WORST_PART_SHARE = 0.25;
const WORST_PART_FIXES = 6;
/** Fewer parts say nothing as a picture, nor do parts few fixes could be tied to. */
const MIN_PARTS = 8;
const MIN_TIED_SHARE = 1 / 3;
/** A good-shape headline holds for a small repository with no more places than this. */
const FEW_PLACES = 3;
/** More copies than this are counted, not named one by one. */
const MAX_NAMED_COPIES = 4;

export function bugsReason(place: RefactoringPlace): BugsReason | undefined {
  return place.reasons.find((r): r is BugsReason => r.kind === "bugs");
}
export function sizeReason(place: RefactoringPlace): SizeReason | undefined {
  return place.reasons.find((r): r is SizeReason => r.kind === "size");
}
export function copiesReason(place: RefactoringPlace): CopiesReason | undefined {
  return place.reasons.find((r): r is CopiesReason => r.kind === "copies");
}

/** The fixes a place is described by, with the window they were counted in. */
export function fixesOf(place: RefactoringPlace, reason: BugsReason): { count: number; days: number } {
  return reason.fixes_in_window === undefined
    ? { count: reason.fixes, days: reason.fix_window_days }
    : { count: reason.fixes_in_window, days: place.window_days };
}

/** `packages/core/src/repowise/core/x` as `core/x`. */
export function shortPath(path: string): string {
  const { pkg, rest } = foldPackagePrefix(path);
  return pkg ? `${pkg}/${rest}` : path;
}

export const fileName = (path: string): string => splitPath(path).name;

/** File names that stand side by side: as short as they can be and still tell the files apart. */
export const fileNames = disambiguateBasenames;

/** Over a whole year changes are read from the lines that are left, so some are not seen. */
const countsAtLeast = (place: RefactoringPlace): boolean => place.window_days >= 365;

const isClassTarget = (place: RefactoringPlace): boolean => place.target.includes("::");

/** The number at the right of a row. */
export function fact(place: RefactoringPlace, copy: RefactoringCopy): string {
  const bugs = bugsReason(place);
  const size = sizeReason(place);
  const copies = copiesReason(place);
  if (place.group === "bugs" && bugs) return copy.factFixes(fixesOf(place, bugs).count);
  if (place.group === "size" && size) return copy.factLines(size.lines);
  if (place.group === "copies" && copies) return copy.factCopies(copies.members.length);
  return "";
}

/** The line under a row's name: where it is, or for copies the files that hold one. */
export function whereabouts(place: RefactoringPlace): string {
  const copies = copiesReason(place);
  if (place.group === "copies" && copies) return [...fileNames(copies.members.map((m) => m.path)).values()].join(", ");
  const short = shortPath(place.file);
  return place.group === "bugs" ? splitPath(short).dir || short : short;
}

/** Whether the parts of a file say enough to be drawn: many, and most fixes tied to one. */
export function partsTell(evidence: PlaceEvidence | null | undefined): boolean {
  const { parts, fixes } = evidence ?? {};
  if (!parts || !fixes || parts.length < MIN_PARTS) return false;
  return fixes.filter((f) => f.parts.length > 0).length >= fixes.length * MIN_TIED_SHARE;
}

function touchedParts(
  place: RefactoringPlace,
  reason: BugsReason,
  copy: RefactoringCopy,
): { touched: number; total: number; noun: string } | undefined {
  const { parts } = reason;
  if (!parts || parts.total < MIN_PARTS || parts.touched === 0) return undefined;
  return { ...parts, noun: isClassTarget(place) ? copy.methods : copy.functions };
}

/** Why a place is on the list, as sentences. Says only what the facts at hand carry. */
export function story(
  place: RefactoringPlace,
  evidence: PlaceEvidence | null | undefined,
  copy: RefactoringCopy,
): ReactNode {
  const sentences = SENTENCES[place.group](place, evidence ?? null, copy);
  return sentences.map((sentence, i) => (
    <span key={i}>
      {i > 0 ? " " : null}
      {sentence}
    </span>
  ));
}

type Sentences = (place: RefactoringPlace, evidence: PlaceEvidence | null, copy: RefactoringCopy) => ReactNode[];

const bugsSentences: Sentences = (place, evidence, copy) => {
  const reason = bugsReason(place);
  if (!reason) return [];
  const { count, days } = fixesOf(place, reason);
  const out: ReactNode[] = [copy.bugsStory(count, days)];
  const worst = partsTell(evidence)
    ? evidence?.parts?.reduce((a, b) => (b.fixes > a.fixes ? b : a))
    : undefined;
  const spread = touchedParts(place, reason, copy);
  if (worst && worst.fixes >= WORST_PART_FIXES && worst.fixes > count * WORST_PART_SHARE) {
    out.push(copy.bugsOnePart(worst.fixes, worst.name));
  } else if (spread) {
    out.push(copy.bugsSpread(spread.touched, spread.total, spread.noun));
  } else if (reason.size_explains > 0) {
    out.push(copy.bugsShare(reason.fixes, reason.fix_window_days, reason.size_explains));
  }
  return out;
};

const sizeSentences: Sentences = (place, _evidence, copy) => {
  const reason = sizeReason(place);
  if (!reason) return [];
  return [
    copy.sizeStory(reason.symbol_kind, reason.lines, reason.paths),
    reason.fixes
      ? copy.sizeFixes(reason.fixes, place.window_days)
      : copy.sizeChanges(reason.changes, place.window_days, countsAtLeast(place)),
  ];
};

const copiesSentences: Sentences = (place, evidence, copy) => {
  const reason = copiesReason(place);
  if (!reason) return [];
  const { members } = reason;
  const files = new Set(members.map((m) => m.path)).size;
  const differ = evidence?.copies?.some((c) => c.lines.some((l) => !l.same)) ?? false;
  const out: ReactNode[] = [copy.copiesStory(members.length, files < members.length, differ, reason.lines)];
  if (members.length <= MAX_NAMED_COPIES && members.some((m) => m.fixes) && members.every((m) => m.fixes !== undefined)) {
    const names = fileNames(members.map((m) => m.path));
    const counted = members.map((m) => ({ name: names.get(m.path) ?? m.path, fixes: m.fixes ?? 0 }));
    out.push(copy.copiesFixes(place.window_days, counted));
  }
  return out;
};

const SENTENCES: Record<PlaceGroup, Sentences> = {
  bugs: bugsSentences,
  size: sizeSentences,
  copies: copiesSentences,
};

/** What is known about something that is not on the list. Empty without a history. */
export function offListStory(detail: TargetDetail, copy: RefactoringCopy): string {
  const fixes = detail.file_fixes;
  return fixes ? copy.offList(fixes.count, fixes.window_days) : "";
}

export interface Headline {
  title: string;
  lead: string;
  /** The place the lead speaks about, to open from it. */
  place?: RefactoringPlace;
}

/** The first thing the page says. Never "good shape" without a history to judge from. */
export function headline(page: PlacesPage, copy: RefactoringCopy): Headline {
  if (page.state === "needs_index") return { title: copy.planAny, lead: copy.planAnyLead };
  if (page.state === "no_history") return { title: copy.noHistory, lead: copy.noHistoryLead };
  const { places } = page;
  const [top] = places;
  // "Good shape" speaks of the whole repository, so nothing may have been left unread.
  const allRead = page.skipped_files === 0;
  if (!top) {
    return { title: allRead ? `${copy.goodShape} ${copy.nothingNow}` : copy.nothingInRead, lead: copy.planAnyLead };
  }
  const functionsOnly = places.every((p) => p.group === "size" && sizeReason(p)?.symbol_kind !== "class");
  if (page.small && places.length <= FEW_PLACES) {
    return {
      title: `${allRead ? `${copy.goodShape} ` : ""}${copy.fewPlaces(places.length, functionsOnly)}`,
      lead: functionsOnly ? copy.standOut(places.length, page.function_count) : leadOf(top, copy),
      ...(functionsOnly ? {} : { place: top }),
    };
  }
  return { title: copy.placesHeadline(places.length, top.name), lead: leadOf(top, copy), place: top };
}

function leadOf(place: RefactoringPlace, copy: RefactoringCopy): string {
  const bugs = bugsReason(place);
  const size = sizeReason(place);
  const copies = copiesReason(place);
  if (place.group === "bugs" && bugs) {
    const { count, days } = fixesOf(place, bugs);
    return copy.bugsLead(count, days, touchedParts(place, bugs, copy));
  }
  if (place.group === "size" && size) {
    return copy.sizeLead(size.lines, size.changes, place.window_days, countsAtLeast(place));
  }
  return copies ? copy.copiesLead(new Set(copies.members.map((m) => m.path)).size) : "";
}

/**
 * How much may be said about who a change affects.
 * - `plain`: "47 files change with it"; `probably`: the rule is not proven for this kind or language
 * - `open`: a question is not answered yet, so the files are only tied to it
 * - `copies`: a merge, which has no rule, so its copies and their users are listed
 */
export type Claim = "plain" | "probably" | "open" | "copies";

export function claimOf(reach: Reach): Claim {
  if (reach.status === "not_supported") return "copies";
  // With the old name in place nothing a user writes changes, whatever is still open.
  if (reach.questions.length > 0 && !reach.keeps_old_name) return "open";
  return reach.confidence;
}

/** "Keeps working" was measured for moves, and holds by itself where the old name stays. */
export function keepsForSure(reach: Reach): boolean {
  return reach.keeps_old_name === true || (reach.kind === "move" && reach.confidence === "plain");
}

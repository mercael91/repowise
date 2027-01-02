import type { ReactNode } from "react";
import type { AffectedWhy, ChangeKind, PlaceGroup } from "@repowise-dev/types/refactoring";
import { formatNumber } from "../lib/format";

const n = formatNumber;
const of = (count: number, one: string, many = `${one}s`) => `${n(count)} ${count === 1 ? one : many}`;
const files = (count: number) => of(count, "file");
const fixes = (count: number) => of(count, "bug fix", "bug fixes");
const days = (count: number) => (count === 365 ? "a year" : `${n(count)} days`);
const strong = (text: string) => (
  <b className="font-medium text-[var(--color-text-primary)]">{text}</b>
);

const SMALL_NUMBERS = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine"];
/** A count that opens a sentence. */
const first = (count: number) => SMALL_NUMBERS[count] ?? n(count);

const GROUPS: Record<PlaceGroup, string> = {
  bugs: "Bugs keep coming back",
  size: "Too big and still changing",
  copies: "The same code in several files",
};

const VERBS: Record<ChangeKind, string> = {
  split: "Split it",
  move: "Move it",
  rename: "Rename it",
  merge: "Merge copies",
  remove: "Remove it",
};

/** What a file has to do with the target. Said as a fact, never as an instruction. */
const WHY: Record<AffectedWhy, string> = {
  passes_it_on: "passes it on to others",
  imports_it_directly: "imports it",
  names_it: "uses it by name",
  passes_everything_on: "passes everything on to others",
  through_a_re_export: "imports it through another file",
  everything_through_a_re_export: "imports everything from a file that passes it on",
  member_only: "calls a method of it",
  same_contract: "declares the same method of one contract",
  calls_same_contract: "calls that method elsewhere in the contract",
  guessed_call: "calls something of that name",
  imports_everything: "imports everything from its file",
  import_names_unknown: "imports its file, for which names is not known",
  doc_link: "a document links to it",
  text_in_code: "writes its name in code",
  text: "writes its name in text",
  path_in_text: "writes its path in text",
};

/**
 * Every word of the Refactoring page, in English. A host that translates
 * passes its own functions for the same numbers.
 */
export const DEFAULT_COPY = {
  // Headline
  placesHeadline: (count: number, name: string): string =>
    count === 1
      ? `One place is worth a look: ${name}.`
      : `${n(count)} places are worth a look. Start with ${name}.`,
  goodShape: "This code base is in good shape.",
  nothingNow: "Nothing needs changing now.",
  nothingInRead: "Nothing stands out in the files that could be read.",
  fewPlaces: (count: number, functionsOnly: boolean): string =>
    `${first(count)} ${functionsOnly ? "function" : "place"}${count === 1 ? " is" : "s are"} worth a look.`,
  standOut: (count: number, total: number): string =>
    `${first(count)} of ${of(total, "function")} stand${count === 1 ? "s" : ""} out.`,
  noHistory: "No history to judge from",
  noHistoryLead:
    "The places come from bug fixes and changes over time, and this copy of the code has too few commits to tell. You can still plan any change.",
  planAny: "Plan any change",
  planAnyLead: "Pick a file, class or function and see what hangs on it.",
  bugsLead: (count: number, window: number, parts?: { touched: number; total: number; noun: string }): string =>
    `${fixes(count)} went through it in ${days(window)}${
      parts ? `, and ${count === 1 ? "it" : "they"} touched ${n(parts.touched)} of its ${n(parts.total)} ${parts.noun}` : ""
    }.`,
  sizeLead: (lines: number, changes: number, window: number, least: boolean): string =>
    `${of(lines, "line")}, changed ${least ? "at least " : ""}${of(changes, "time")} in ${days(window)}.`,
  copiesLead: (count: number): string => `${files(count)} carry the same function.`,
  openPlan: "Open the plan",

  // Field
  fieldLabel: "What do you want to change?",
  fieldPlaceholder: "Any file, class or function",
  fieldResults: "Names in this code base",
  fieldNone: "No file, class or function with that name.",
  fieldFailed: "The search did not answer. Try again.",
  usedMost: "Used most",
  usedMostLine: "Nothing is wrong with these. See what hangs on them before you change one.",
  files,

  // Groups
  group: GROUPS,
  groupLine: (group: PlaceGroup, hasClass: boolean): string =>
    group === "bugs"
      ? "The same files are fixed again and again."
      : group === "size"
        ? `Long functions ${hasClass ? "and large classes " : ""}that keep being changed.`
        : "A fix in one copy does not reach the others.",
  showAll: (count: number): string => `Show all ${n(count)}`,
  showFewer: "Show fewer",
  factFixes: (count: number): string => of(count, "fix", "fixes"),
  factLines: (count: number): string => of(count, "line"),
  factCopies: (count: number): string => of(count, "copy", "copies"),
  skipped: (count: number): string =>
    `${files(count)} could not be read at the last update, so something may be missing here.`,
  seeSkipped: "See the files",
  lookedFor: "What we looked for and did not find",
  notFound: {
    bugs: "No file is fixed far more often than its size explains.",
    size: "No long function or large class keeps being changed.",
    copies: "No function stands in several files.",
  } satisfies Record<PlaceGroup, string> as Record<PlaceGroup, string>,
  skyline: (count: number): string => `${of(count, "function")}, as tall as they are long`,
  skylineNote:
    "Every function, as tall as it is long, grouped by file. Point at or tap one to see its name.",

  // One chosen place
  allPlaces: (count: number): string => (count > 0 ? `All ${of(count, "place")}` : "Refactoring"),
  previous: "Previous",
  next: "Next",
  importsItsFile: (count: number): string =>
    count === 0
      ? "No file in the code imports its file"
      : `${files(count)} ${count === 1 ? "imports" : "import"} its file`,
  sameCode: (count: number): string => `${files(count)} with the same code`,
  changesTogether: (count: number): string =>
    `${files(count)} often ${count === 1 ? "changes" : "change"} with it`,
  testsImport: (count: number): string =>
    count === 0
      ? "No test file imports it"
      : `${of(count, "test file")} ${count === 1 ? "imports" : "import"} it, not on the map`,
  alsoInFile: "Also in this file:",

  // Stories
  bugsStory: (count: number, window: number): string =>
    `${fixes(count)} in ${days(window)} went through its file.`,
  bugsSpread: (touched: number, total: number, noun: string): ReactNode => (
    <>
      They touched {strong(`${n(touched)} of its ${n(total)} ${noun}`)}, so there is no single bad spot to
      repair.
    </>
  ),
  bugsOnePart: (count: number, part: string): ReactNode => (
    <>
      {n(count)} of them touched <span className="font-mono text-[0.9em]">{part}</span>, more than any
      other part.
    </>
  ),
  bugsShare: (count: number, window: number, expected: number): string =>
    `In ${days(window)} it had ${n(count)}, and its size explains about ${n(Math.max(1, Math.round(expected)))}.`,
  sizeStory: (noun: string, lines: number, paths?: number): string =>
    `One ${noun} of ${of(lines, "line")}${paths ? ` with ${of(paths, "path")} through it` : ""}. That is ${of(
      Math.max(1, Math.round(lines / 50)),
      "screen",
    )} to keep in your head.`,
  sizeFixes: (count: number, window: number): string => `${fixes(count)} touched it in ${days(window)}.`,
  sizeChanges: (count: number, window: number, least: boolean): string =>
    `It was changed ${least ? "at least " : ""}${of(count, "time")} in ${days(window)}.`,
  copiesStory: (count: number, sameFile: boolean, differ: boolean, lines: number): string =>
    `${first(count)} ${sameFile ? "places" : "files"} carry the same function${
      differ ? " with small differences" : ""
    }, at least ${of(lines, "equal line")} each.`,
  copiesFixes: (window: number, copies: Array<{ name: string; fixes: number }>): string => {
    const [lead, ...others] = copies;
    if (!lead) return "";
    const same = others.length > 1 && others.every((c) => c.fixes === others[0]?.fixes);
    const rest = same
      ? `the others ${n(others[0]?.fixes ?? 0)} each`
      : others.map((c) => `${c.name} had ${n(c.fixes)}`).join(", ");
    return `In ${days(window)} ${lead.name} had ${fixes(lead.fixes)}, ${rest}.`;
  },
  offList: (count: number, window: number): string =>
    `${count === 0 ? "No bug fix" : fixes(count)} in ${days(window)} in its file.`,
  offListLines: (lines: number): string => `It has ${of(lines, "line")}.`,
  notOnList: "It is not on the list.",
  notOnListPlan: "It is not on the list, and you can still plan a change to it.",

  // Drawings
  fixDays: (count: number, window: number): string => `${fixes(count)} in ${days(window)}, one dot each`,
  fixDaysNote: (pointable: boolean): string =>
    `Each dot is a bug fix.${pointable ? " Point at or tap one to see what it touched." : ""}`,
  fixTip: (date: string, touched: string): string => `${date}. ${touched}`,
  fixTouched: (names: string[]): string =>
    names.length === 0
      ? "Could not be tied to a part"
      : `Touched ${names.slice(0, 3).join(", ")}${names.length > 3 ? ` and ${n(names.length - 3)} more` : ""}`,
  partTip: (lines: number, count: number): string =>
    `${of(lines, "line")}, ${count === 0 ? "no bug fix" : fixes(count)}`,
  blocks: (touched: number, total: number, noun: string): string =>
    `${n(touched)} of ${n(total)} ${noun} had a fix`,
  blocksNote: (ofClass: boolean, tied: number, total: number): string =>
    `The ${ofClass ? "class" : "file"} itself. Each block is a ${ofClass ? "method" : "function"}, as wide as it is long, and stronger in colour the more fixes it had. ${n(tied)} of the ${of(total, "fix", "fixes")} could be tied to one.`,
  methods: "methods",
  functions: "functions",
  depth: (lines: number): string => `${of(lines, "line")}, drawn by how deep each one is nested`,
  depthNote: (from: number, to: number): string =>
    `Lines ${n(from)} to ${n(to)}. The height is how deep a line sits inside other blocks, solid from the fourth level on. Each band is one screen of 50 lines.`,
  copyBars: (name: string, differ: number, total: number): string =>
    `${name}: ${n(differ)} of ${of(total, "line")} differ`,
  copyBarsNote: "Faint lines are the same, strong lines differ. Each strong line is either meant, or a fix one copy never got.",
  bugFixes: fixes,

  // One opened target
  kind: (kind: string, lines: number, methods?: number): string => {
    const noun = kind.replace(/_/g, " ");
    return `${noun.charAt(0).toUpperCase()}${noun.slice(1)}, ${of(lines, "line")}${kind === "file" ? " of code" : ""}${
      methods ? `, ${of(methods, "method")}` : ""
    }`;
  },
  sameCodeIn: (count: number): string => `Same code in ${files(count)}`,
  more: "More",
  openFile: "Open file",
  showOnMap: "Show on the map",
  copyLink: "Copy link",
  copyPrompt: "Copy prompt",
  copied: "Copied",
  copiedNote: "Prompt copied. Paste it to your agent.",
  copyFailedHere: "The browser did not allow copying. Open the plan to copy the prompt by hand.",
  copyFailed: "The browser did not allow copying. Open \u201cWhat your agent gets\u201d and copy it there.",
  leftList: "This place is no longer on the list. You can still plan a change to it.",
  retired: "We no longer suggest this kind of change. Nothing was marked as done. You can still plan a change to it.",
  unknownTitle: "Nothing is stored under this link",
  unknownLine:
    "The name may have changed since the link was made. Find it again with the field on the Refactoring page.",
  goToPage: "Go to Refactoring",

  // The change
  changeTitle: "What do you want to do with it?",
  verb: VERBS,
  noCopies: "No copies to merge",
  decideFirst: "Decide first",
  askMergeOrApart: "Should the copies share one version, or are they apart on purpose?",
  askOutside: "Does anyone use it from outside this repository? That can't be seen from here.",
  askTo: "Where does it go?",
  askPartsTo: "Where do they go?",
  askName: "What is the new name?",
  toPlaceholder: "A folder or file",
  askParts: "Which parts leave?",
  partsPlaceholder: "Add a name",
  partsNone: "No name like that in it.",
  partsGroups: "Parts that belong together:",
  removePart: (name: string): string => `Take ${name} out again`,
  askOldName: (file: string): string => `Does the old name stay usable from ${file}?`,
  askNamespace: "Does the namespace stay the same?",
  askFamily: "Change the whole family, or only this one?",
  familyLine: "Other methods of the same contract have this name.",
  yes: "Yes",
  no: "No",
  wholeFamily: "The whole family",
  onlyThis: "Only this one",

  // Who it affects
  tied: (count: number, least: boolean): string => `${least ? "At least " : ""}${files(count)} ${count === 1 ? "is" : "are"} tied to it`,
  tiedOpen: "Which of them change depends on your answers above.",
  tiedCheck: "Which of them have to change for this, your agent has to check. The prompt lists them all.",
  noUse: "No use of it was found",
  noUseLine: "That is no proof that there is none: strings, config and calls built at run time are often missing.",
  notStored: "The index does not hold it, so no file is listed",
  changing: (count: number, least: boolean, probably: boolean): string =>
    count === 0
      ? least
        ? "No file was found that has to change with it"
        : "No other file has to change"
      : `${least ? "At least " : ""}${files(count)} ${probably ? "probably " : ""}${count === 1 ? "changes" : "change"} with it`,
  keeping: (count: number, sure: boolean, least: boolean): string =>
    `${least ? "at least " : ""}${n(count)} ${sure ? (count === 1 ? "keeps" : "keep") : "should keep"} working`,
  /** `users` is null when none was found and some copies could not be looked up. */
  copiesUsed: (copies: number, users: number | null, least: boolean): string =>
    `${of(copies, "copy", "copies")}, ${
      users === null
        ? "their users are not known"
        : users === 0
          ? "no use found"
          : `used by ${least ? "at least " : ""}${files(users)}`
    }`,
  copiesUnknown: (count: number): string => `Who uses ${n(count)} of them is not known.`,
  copyUsers: (count: number, found: boolean, least: boolean): string =>
    !found
      ? "its users are not known"
      : count === 0
        ? "no use found"
        : `used by ${least ? "at least " : ""}${files(count)}`,
  groupChanges: (count: number, total: number, probably: boolean): string =>
    `${count < total ? `${n(count)} of ${n(total)}` : total === 1 ? "" : `all ${n(total)}`} ${probably ? "probably " : ""}${
      count === total && total === 1 ? "changes" : "change"
    }`.trim(),
  groupLook: (count: number, total: number): string =>
    count < total ? `${n(count)} of ${n(total)} to look at` : `${n(count)} to look at`,
  docsAndConfig: "Docs and config",
  moreFolders: (count: number): string => of(count, "more folder"),
  topFolder: "top folder",
  moreNames: (count: number): string => of(count, "more name"),
  why: WHY,
  isTheCopy: "holds the copy",
  usesTheCopy: "uses it",
  panelTied: "Tied to it",
  panelChanges: (probably: boolean): string => (probably ? "Probably changes with it" : "Changes with it"),
  panelKeeps: (sure: boolean): string => (sure ? "Keeps working" : "Should keep working"),
  panelLook: "Look at these by eye",
  closePanel: "Close",
  filesInCode: (count: number): string => `${files(count)} in the code`,
  tests: (count: number): string => of(count, "test"),
  picture: (name: string, groups: number): string => `${name} in the middle, tied to ${of(groups, "group")} of files`,

  // What the count does not hold
  look: (count: number): string =>
    `${of(count, "more file")} may be worth a look by eye: the index can't tell whether ${count === 1 ? "it changes" : "they change"}.`,
  indexOf: (date: string): string => `Index of ${date}.`,
  sameName: (count: number, name: string): string =>
    `${of(count, "other thing")} in this code ${count === 1 ? "is" : "are"} called ${name}, so text that names it is left out.`,
  notSearched: (sources: string[]): string => `Not searched: ${sources.join(", ")}.`,
  sameFileOnly: (count: number): string =>
    `${files(count)} ${count === 1 ? "imports" : "import"} its file for something else.`,
  runtime: "Calls built at run time can't be seen.",

  // Folds
  foldDiffer: "Where the copies differ",
  examples: (count: number): string => of(count, "example"),
  foldLast: "The last bug fixes here",
  foldNames: "Names other files use",
  usedIn: (count: number): string => `used in ${files(count)}`,
  foldParts: "Parts of this class",
  partsLine: (count: number): string => `Its methods fall roughly into ${of(count, "group")}.`,
  foldTests: "Tests to run first",
  noTests: "No test was found that uses it",
  foldDecisions: "Decisions that apply",
  foldPrompt: "What your agent gets",
  wholePrompt: "the whole prompt",

  // States
  loading: "Loading the places",
  loadingPlan: "Loading the plan",
  loadingReach: "Finding what hangs on it",
  errorTitle: "The page did not load",
  errorLine: "The server did not answer. Nothing was lost.",
  planErrorTitle: "The facts about this place did not load",
  reachErrorTitle: "What hangs on it did not load",
  retry: "Try again",
  oldTitle: "The map and the list need a newer index",
  oldLine: "This index was made before they existed. Everything else keeps working.",
};

export type RefactoringCopy = typeof DEFAULT_COPY;

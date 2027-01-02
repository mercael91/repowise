import type { AffectedFile, Reach } from "@repowise-dev/types/refactoring";
import type { RefactoringCopy } from "./page-copy";
import { type Claim, fileNames, keepsForSure, shortPath } from "./place-words";

/** One file at the end of a thread. `state` is null where nothing is claimed about it. */
export interface ReachItem {
  path: string;
  line: number | null;
  state: AffectedFile["state"] | null;
  role: string;
}

/** What one label in the picture stands for: a file, a folder, or a copy with its users. */
export interface ReachGroup {
  key: string;
  side: "left" | "right";
  name: string;
  sub: string;
  /** Nothing in it has to be touched, so its name steps back. */
  quiet: boolean;
  items: ReachItem[];
}

/** A side with more files than this names folders instead. */
const MAX_NAMED = 7;
const MAX_FOLDERS = { left: 8, right: 7 } as const;
/** File names that say little without their folder. */
const GENERIC = /^(__init__|index|command|conftest|main|mod|lib|README)\./;
const TEXT_TIES = new Set<AffectedFile["why"]>(["doc_link", "text", "path_in_text"]);

/** What each file is called beside the others. */
function namesOf(paths: string[]): (path: string) => string {
  const names = fileNames(paths);
  return (path) => {
    const name = names.get(path) ?? path;
    return GENERIC.test(name) ? path.split("/").slice(-2).join("/") : name;
  };
}

/** The files of a change as the groups the picture draws: code left, tests right. */
export function reachGroups(reach: Reach, claim: Claim, copy: RefactoringCopy): ReachGroup[] {
  if (claim === "copies") return copyGroups(reach, copy);
  const items = (files: AffectedFile[]) => files.map((file) => toItem(file, claim, copy));
  const text = reach.files.filter((f) => TEXT_TIES.has(f.why));
  const rest = reach.files.filter((f) => !TEXT_TIES.has(f.why));
  const words = (list: ReachItem[]) => groupWords(list, claim, keepsForSure(reach), copy);
  const groups = [
    ...sideGroups("left", items(rest.filter((f) => !f.is_test)), words, copy),
    ...sideGroups("right", items(rest.filter((f) => f.is_test)), words, copy),
  ];
  if (text.length > 0) groups.push(group("left", "text", copy.docsAndConfig, items(text), words));
  return groups;
}

function toItem(file: AffectedFile, claim: Claim, copy: RefactoringCopy): ReachItem {
  return {
    path: file.path,
    line: file.lines[0] ?? null,
    state: claim === "open" ? null : file.state,
    role: copy.why[file.why] ?? "",
  };
}

function copyGroups(reach: Reach, copy: RefactoringCopy): ReachGroup[] {
  const pathOf = (symbol: string) => symbol.split("::")[0] ?? symbol;
  const nameOf = namesOf(reach.copies.map((one) => pathOf(one.symbol)));
  return reach.copies.map((one, i) => {
    const path = pathOf(one.symbol);
    const item = (file: string, role: string): ReachItem => ({ path: file, line: null, state: null, role });
    return {
      key: one.symbol,
      side: i % 2 === 0 ? "left" : "right",
      name: nameOf(path),
      sub: copy.copyUsers(one.users.length, one.found, !reach.complete),
      quiet: false,
      items: [item(path, copy.isTheCopy), ...one.users.map((user) => item(user, copy.usesTheCopy))],
    };
  });
}

function group(
  side: ReachGroup["side"],
  key: string,
  name: string,
  items: ReachItem[],
  words: (items: ReachItem[]) => string,
): ReachGroup {
  return {
    key: `${side}:${key}`,
    side,
    name,
    sub: words(items),
    quiet: items.every((i) => i.state === "keeps_working"),
    items: [...items].sort(byState),
  };
}

const STATE_ORDER = { changes: 0, look: 1, keeps_working: 2 } as const;
const byState = (a: ReachItem, b: ReachItem) =>
  (a.state ? STATE_ORDER[a.state] : 0) - (b.state ? STATE_ORDER[b.state] : 0) || a.path.localeCompare(b.path);

function sideGroups(
  side: ReachGroup["side"],
  items: ReachItem[],
  words: (items: ReachItem[]) => string,
  copy: RefactoringCopy,
): ReachGroup[] {
  if (items.length <= MAX_NAMED) {
    const nameOf = namesOf(items.map((item) => item.path));
    return [...items]
      .sort(byState)
      .map((item) => ({ ...group(side, item.path, nameOf(item.path), [item], words), sub: item.role }));
  }
  const folders = new Map<string, ReachItem[]>();
  for (const item of items) {
    const folder = shortPath(item.path).split("/").slice(0, -1);
    // `tests/unit/ingestion` says something, `tests/unit` does not.
    const key = folder.slice(0, folder[0] === "tests" ? 3 : 2).join("/") || copy.topFolder;
    folders.set(key, [...(folders.get(key) ?? []), item]);
  }
  const sorted = [...folders].sort((a, b) => b[1].length - a[1].length || a[0].localeCompare(b[0]));
  const max = MAX_FOLDERS[side];
  const named = sorted.length > max ? sorted.slice(0, max - 1) : sorted;
  const others = sorted.slice(named.length);
  const groups = named.map(([name, members]) => group(side, name, name, members, words));
  if (others.length > 0) {
    groups.push(group(side, "more folders", copy.moreFolders(others.length), others.flatMap((o) => o[1]), words));
  }
  return groups;
}

function groupWords(items: ReachItem[], claim: Claim, keepsSure: boolean, copy: RefactoringCopy): string {
  const total = items.length;
  const count = (state: AffectedFile["state"]) => items.filter((i) => i.state === state).length;
  if (claim === "open" || claim === "copies") return copy.files(total);
  const changes = count("changes");
  if (changes > 0) return copy.groupChanges(changes, total, claim === "probably");
  const look = count("look");
  return look > 0 ? copy.groupLook(look, total) : copy.keeping(total, keepsSure, false);
}

export interface Thread {
  group: number;
  state: ReachItem["state"];
  path: string;
  dot: { x: number; y: number };
}

export interface WideLayout {
  height: number;
  plate: { x: number; y: number; width: number; height: number };
  labels: Array<{ x: number; y: number; width: number }>;
  threads: Thread[];
  /** Few groups have room for larger words. */
  roomy: boolean;
}

const ROOMY_GROUPS = 9;
const SIDE_HEIGHT = 430;

/** Where everything stands beside a plate of `plateHeight`, in `width` pixels. */
export function wideLayout(groups: ReachGroup[], width: number, plateHeight: number): WideLayout {
  const plateWidth = Math.min(300, Math.max(216, width * 0.24));
  const labelWidth = Math.min(230, width * 0.2);
  const roomy = groups.length <= ROOMY_GROUPS;
  const sides = { left: stack("left"), right: stack("right") };

  function stack(side: ReachGroup["side"]) {
    const mine = groups.flatMap((g, index) => (g.side === side ? [{ g, index }] : []));
    const files = Math.max(1, mine.reduce((sum, { g }) => sum + g.items.length, 0));
    const pitch = Math.min(9, Math.max(1.2, (SIDE_HEIGHT - mine.length * (roomy ? 62 : 44)) / files));
    const rows = mine.map((m) => ({
      ...m,
      height: Math.max(roomy ? 62 : 44, m.g.items.length * pitch + 14),
    }));
    return { rows, pitch, height: rows.reduce((sum, r) => sum + r.height, 0) };
  }

  const height = Math.max(180, sides.left.height, sides.right.height, plateHeight + 70) + 34;
  const plate = { x: (width - plateWidth) / 2, y: (height - plateHeight) / 2 - 4, width: plateWidth, height: plateHeight };
  const end = plate.y + Math.min(36, plateHeight / 2);
  const labels: WideLayout["labels"] = [];
  const threads: Thread[] = [];
  for (const side of ["left", "right"] as const) {
    const { rows, pitch, height: total } = sides[side];
    let top = (height - total) / 2 - 4;
    for (const { g, index, height: rowHeight } of rows) {
      const middle = top + rowHeight / 2;
      labels[index] = { x: side === "left" ? 0 : width - labelWidth, y: middle, width: labelWidth };
      g.items.forEach((item, i) => {
        const dot = {
          x: side === "left" ? labelWidth + 10 : width - labelWidth - 10,
          y: middle + (i - (g.items.length - 1) / 2) * pitch,
        };
        const to = { x: side === "left" ? plate.x : plate.x + plateWidth, y: end };
        threads.push({ group: index, state: item.state, dot, path: thread(dot, to, item.state, threads.length) });
      });
      top += rowHeight;
    }
  }
  return { height, plate, labels, threads, roomy };
}

export const PHONE_FAN = 150;

/** All files in one row under the plate, for a phone. */
export function phoneThreads(groups: ReachGroup[], width: number): Thread[] {
  const all = groups.flatMap((g, group) => g.items.map((item) => ({ group, item })));
  return all.map(({ group, item }, i) => {
    const dot = { x: all.length === 1 ? width / 2 : 6 + (i * (width - 12)) / (all.length - 1), y: PHONE_FAN - 10 };
    const to = { x: width / 2 + (i / all.length - 0.5) * width * 0.5, y: 0 };
    const sag = item.state === "keeps_working" ? (i % 2 ? 26 : -26) : 0;
    const path = `M${f(dot.x)} ${dot.y}Q${f((dot.x + to.x) / 2 + sag)} ${f(dot.y * 0.55)} ${f(to.x)} ${to.y}`;
    return { group, state: item.state, dot, path };
  });
}

const f = (value: number) => value.toFixed(1);

/** A file that keeps working hangs loose, the others pull. */
function thread(
  from: { x: number; y: number },
  to: { x: number; y: number },
  state: ReachItem["state"],
  index: number,
): string {
  // The same spread at every render, so that a bundle does not fall into one line.
  const spread = ((index * 7919) % 97) / 97;
  const sag = state === "keeps_working" ? Math.hypot(to.x - from.x, to.y - from.y) * 0.16 + 10 + spread * 16 : 0;
  return `M${f(from.x)} ${f(from.y)}Q${f((from.x + to.x) / 2)} ${f((from.y + to.y) / 2 + sag)} ${f(to.x)} ${f(to.y)}`;
}

import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import axe from "axe-core";
import type { Reach, TargetDetail } from "@repowise-dev/types/refactoring";
import { firstChange } from "../../src/refactoring/change-form.js";
import { TargetPlan, type TargetPlanProps } from "../../src/refactoring/target-plan.js";
import fixtures from "./fixtures/places.json";

const detail = (key: "bugs" | "size" | "copies" | "other") => fixtures[key] as unknown as TargetDetail;
const BUGS = detail("bugs");
const reachOf = fixtures.bugsReach as unknown as Record<
  "split" | "move" | "moveAnswered" | "moveKept" | "rename" | "remove",
  Reach
>;

function show(props: Partial<TargetPlanProps> = {}) {
  const all: TargetPlanProps = {
    detail: BUGS,
    reach: reachOf.moveAnswered,
    change: "move",
    onChange: vi.fn(),
    answers: { to: "core/resolution", keeps_old_name: false },
    onAnswers: vi.fn(),
    total: 57,
    onBack: vi.fn(),
    ...props,
  };
  const view = render(<TargetPlan {...all} />);
  return { ...view, props: all, again: (next: Partial<TargetPlanProps>) => view.rerender(<TargetPlan {...all} {...next} />) };
}

// A name that may wrap has break points in it, which the test DOM reads as spaces.
const INGESTION = /tests\/ ?unit\/ ?ingestion/;
const text = () => document.body.textContent ?? "";
const violations = async () =>
  (await axe.run(document.body, { rules: { "color-contrast": { enabled: false }, region: { enabled: false } } })).violations;

describe("what a plan claims", () => {
  it("a settled move counts the files that change, with 'at least' while text was not searched", async () => {
    const { again } = show();
    expect(screen.getByRole("heading", { name: "At least 20 files change with it" })).toBeInTheDocument();
    expect(text()).toContain("Not searched: strings, mocks, config");
    expect(await violations()).toEqual([]);
    again({ reach: { ...reachOf.moveAnswered, complete: true, not_searched: [] } });
    expect(screen.getByRole("heading", { name: "20 files change with it" })).toBeInTheDocument();
  });

  it("a rename only says probably", () => {
    show({ change: "rename", reach: reachOf.rename, answers: {} });
    expect(screen.getByRole("heading", { name: "At least 20 files probably change with it" })).toBeInTheDocument();
  });

  it("an open question claims no change, asks, and hands each answer on", () => {
    const { props } = show({ reach: reachOf.move, answers: {} });
    expect(screen.getByRole("heading", { name: "At least 22 files are tied to it" })).toBeInTheDocument();
    expect(text()).not.toMatch(/files? (probably )?changes? with it|keeps? working/);

    fireEvent.click(screen.getByRole("radio", { name: "No" }));
    expect(props.onAnswers).toHaveBeenLastCalledWith({ keeps_old_name: false });
    const to = screen.getByLabelText("Where does it go?");
    fireEvent.change(to, { target: { value: " core/resolution " } });
    expect(props.onAnswers).toHaveBeenCalledTimes(1);
    fireEvent.keyDown(to, { key: "Enter" });
    expect(props.onAnswers).toHaveBeenLastCalledWith({ to: "core/resolution" });
  });

  it("shows the question that core asks, not one worked out from their number", () => {
    const question = { name: /Does the old name stay usable/ };
    const { again } = show({ reach: { ...reachOf.move, questions: ["?"], asks: ["old_name"] }, answers: {} });
    expect(screen.getByRole("group", question)).toBeInTheDocument();
    again({ reach: { ...reachOf.move, questions: ["?"], asks: ["destination"] }, answers: {} });
    expect(screen.queryByRole("group", question)).toBeNull();
    again({ change: "rename", reach: { ...reachOf.rename, questions: ["?"], asks: ["family"] }, answers: {} });
    expect(screen.getByRole("group", { name: "Change the whole family, or only this one?" })).toBeInTheDocument();
  });

  it("a split asks for the parts, one by one or a whole group at once", async () => {
    const { props } = show({ change: "split", reach: reachOf.split, answers: {} });
    const [part] = BUGS.class_parts!;
    fireEvent.click(screen.getByRole("button", { name: part!.name }));
    expect(props.onAnswers).toHaveBeenLastCalledWith({ parts: part!.methods });
    const field = screen.getByRole("combobox", { name: "Which parts leave?" });
    fireEvent.change(field, { target: { value: "resolve_file" } });
    fireEvent.keyDown(field, { key: "Enter" });
    await waitFor(() => expect(props.onAnswers).toHaveBeenLastCalledWith({ parts: ["resolve_file"] }));
  });

  it("an old name that stays keeps its users working", () => {
    show({ reach: reachOf.moveKept, answers: { to: "x", keeps_old_name: true } });
    expect(screen.getByRole("heading", { name: "No file was found that has to change with it" })).toBeInTheDocument();
    expect(text()).toContain("at least 21 keep working");
  });

  it("copies are listed with who uses them, without any claim", () => {
    const merge = fixtures.copiesReach.merge as unknown as Reach;
    const { again } = show({ detail: detail("copies"), change: "merge", reach: merge, answers: {} });
    expect(screen.getByRole("heading", { name: "4 copies, used by at least 1 file" })).toBeInTheDocument();
    expect(text()).not.toMatch(/change with it|keep working/);
    const [first, ...others] = merge.copies;
    again({ reach: { ...merge, complete: true, copies: [first!, ...others.map((c) => ({ ...c, users: [], found: false }))] } });
    expect(screen.getByRole("heading", { name: "4 copies, used by at least 1 file" })).toBeInTheDocument();
    expect(text()).toContain("Who uses 3 of them is not known.");
    again({ reach: { ...merge, copies: merge.copies.map((c) => ({ ...c, users: [], found: false })) } });
    expect(screen.getByRole("heading", { name: "4 copies, their users are not known" })).toBeInTheDocument();
  });

  it("tells copies with the same file name apart", () => {
    const merge = fixtures.copiesReach.merge as unknown as Reach;
    const paths = ["a/index.ts", "b/index.ts"];
    const copies = detail("copies");
    const members = paths.map((path, i) => ({ path, name: "generate", start: 1, end: 9, fixes: i + 1 }));
    show({
      detail: { ...copies, place: { ...copies.place!, reasons: [{ kind: "copies", lines: 9, members }] }, evidence: null },
      change: "merge",
      reach: { ...merge, copies: paths.map((path) => ({ symbol: `${path}::generate`, users: [], found: true })) },
      answers: {},
    });
    expect(text()).toContain("a/index.ts had 1 bug fix, b/index.ts had 2.");
    expect(within(screen.getByRole("group", { name: /in the middle/ })).getAllByRole("button").map((b) => b.textContent)).toEqual([
      "a/index.tsno use found",
      "b/index.tsno use found",
    ]);
  });

  it("no use found is not proof that there is none", () => {
    show({ detail: detail("size"), change: "remove", reach: fixtures.sizeReach.remove as unknown as Reach, answers: {} });
    expect(screen.getByRole("heading", { name: "No use of it was found" })).toBeInTheDocument();
    expect(text()).toContain("That is no proof that there is none");
  });

  it("keeps what to look at by eye out of the headline", () => {
    show();
    expect(screen.getByRole("heading", { name: /files change with it/ }).textContent).not.toContain("look");
    expect(text()).toContain("1 more file may be worth a look by eye");
  });

  it("never shows the answer for another choice or another target", () => {
    const { again } = show({ change: "remove", reach: reachOf.moveAnswered, answers: {} });
    expect(text()).not.toContain("change with it");
    again({ detail: detail("other"), change: "move", reach: reachOf.moveAnswered });
    expect(text()).not.toContain("change with it");
    expect(screen.getByText("Finding what hangs on it")).toBeInTheDocument();
  });
});

describe("TargetPlan", () => {
  it("opens the files behind a group of the picture", () => {
    show();
    const picture = screen.getByRole("group", { name: /in the middle/ });
    fireEvent.click(within(picture).getByRole("button", { name: INGESTION }));
    const panel = screen.getByRole("dialog", { name: "tests/unit/ingestion" });
    expect(within(panel).getByRole("heading", { name: "Changes with it" })).toBeInTheDocument();
  });

  it("offers a merge only where there are copies", () => {
    const { again } = show();
    expect(screen.getByRole("radio", { name: "No copies to merge" })).toBeDisabled();
    again({ detail: detail("copies") });
    expect(screen.getByRole("radio", { name: "Merge copies" })).toBeEnabled();
  });

  it("hides every control whose callback is missing, and a fold without content", () => {
    const { again } = show({ detail: { ...BUGS, evidence: null } });
    for (const name of ["Previous", "Next", "More", "Copy prompt"]) {
      expect(screen.queryByRole("button", { name })).toBeNull();
    }
    expect(screen.queryByRole("button", { name: /The last bug fixes here/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /What your agent gets/ })).toBeNull();
    again({ detail: BUGS, onPrev: vi.fn(), onCopyPrompt: vi.fn(), onCopyLink: vi.fn(), prompt: "Split it." });
    for (const name of ["Previous", "More", "Copy prompt", /The last bug fixes here/, /What your agent gets/]) {
      expect(screen.getByRole("button", { name })).toBeInTheDocument();
    }
  });

  it("says that the prompt was copied, or that the browser refused", async () => {
    const onCopyPrompt = vi.fn().mockResolvedValueOnce(undefined).mockRejectedValueOnce(new Error("denied"));
    show({ onCopyPrompt });
    fireEvent.click(screen.getByRole("button", { name: "Copy prompt" }));
    await screen.findByText("Prompt copied. Paste it to your agent.");
    fireEvent.click(screen.getByRole("button", { name: "Copied" }));
    await screen.findByText(/The browser did not allow copying/);
  });

  it("Escape goes back, but not out of a field or an open panel", () => {
    const { props } = show();
    expect(screen.getByRole("heading", { level: 1 })).toHaveFocus();
    fireEvent.keyDown(screen.getByLabelText("Where does it go?"), { key: "Escape" });
    fireEvent.click(screen.getByRole("button", { name: INGESTION }));
    fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
    expect(props.onBack).not.toHaveBeenCalled();
    fireEvent.keyDown(screen.getByRole("heading", { level: 1 }), { key: "Escape" });
    expect(props.onBack).toHaveBeenCalledTimes(1);
  });

  it("says when a place left the list, is no longer suggested, or is not known", () => {
    const gone = { ...BUGS, place: null };
    const { again } = show({ detail: { ...gone, status: "left_list" } });
    expect(text()).toContain("This place is no longer on the list.");
    again({ detail: { ...gone, status: "retired" } });
    expect(text()).toContain("Nothing was marked as done.");
    again({ detail: { ...gone, status: "unknown" } });
    expect(screen.getByRole("heading", { name: "Nothing is stored under this link" })).toBeInTheDocument();
  });

  it("one half can fail without the other", () => {
    const { again } = show({ reach: undefined, reachError: true });
    expect(screen.getByText("What hangs on it did not load")).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1, name: /^Call ?Resolver$/ })).toBeInTheDocument();
    again({ detail: undefined, error: true });
    expect(screen.getByText("The facts about this place did not load")).toBeInTheDocument();
  });

  it("starts with the change that fits the target", () => {
    expect(firstChange(BUGS)).toBe("split");
    expect(firstChange(detail("copies"))).toBe("merge");
    expect(firstChange({ ...detail("other"), lines: 30 })).toBe("rename");
  });
});

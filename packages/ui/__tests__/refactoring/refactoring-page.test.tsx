import { describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import axe from "axe-core";
import type { PlacesPage, TargetDetail } from "@repowise-dev/types/refactoring";
import { RefactoringPage, type RefactoringPageProps } from "../../src/refactoring/refactoring-page.js";
import type { TargetHit } from "../../src/refactoring/target-field.js";
import fixtures from "./fixtures/places.json";

const PAGE = fixtures.page as unknown as PlacesPage;
const SMALL = fixtures.small as unknown as PlacesPage;
const BUGS = fixtures.bugs as unknown as TargetDetail;

function show(props: Partial<RefactoringPageProps> = {}) {
  const all: RefactoringPageProps = {
    page: PAGE,
    onOpen: vi.fn(),
    search: async () => [],
    updateHint: { text: "Update the index to get them:", command: "repowise update" },
    ...props,
  };
  const view = render(<RefactoringPage {...all} />);
  return { ...view, props: all, again: (next: Partial<RefactoringPageProps>) => view.rerender(<RefactoringPage {...all} {...next} />) };
}

const violations = async () =>
  (await axe.run(document.body, { rules: { "color-contrast": { enabled: false }, region: { enabled: false } } })).violations;

const title = () => screen.getByRole("heading", { level: 1 }).textContent;

describe("RefactoringPage", () => {
  it("counts the places, names the first and opens its plan", async () => {
    const { props } = show();
    expect(title()).toBe(`${PAGE.places.length} places are worth a look. Start with CallResolver.`);
    fireEvent.click(screen.getByRole("button", { name: "Open the plan" }));
    expect(props.onOpen).toHaveBeenCalledWith(BUGS.target);
    expect(await violations()).toEqual([]);
  });

  it("opens seven rows of a group and shows the rest on request, however many there are", () => {
    show();
    const group = screen.getByRole("heading", { name: /Bugs keep coming back/ }).closest("section")!;
    expect(within(group).getAllByRole("listitem")).toHaveLength(7);
    fireEvent.click(within(group).getByRole("button", { name: "Show all 9" }));
    expect(within(group).getAllByRole("listitem")).toHaveLength(9);
  });

  it("without a map a row opens the plan; with one it is chosen first", () => {
    const { props, again } = show();
    const row = () => document.querySelector<HTMLElement>(`[data-target="${BUGS.target}"]`)!;
    fireEvent.click(row());
    expect(props.onOpen).toHaveBeenCalledWith(BUGS.target);
    const onSelect = vi.fn();
    again({ map: <div tabIndex={0} />, onSelect });
    fireEvent.click(row());
    expect(onSelect).toHaveBeenCalledWith(BUGS.target);
  });

  it("Escape leaves the chosen place, and the focus is back on its row", () => {
    const onSelect = vi.fn();
    const map = <div tabIndex={0} />;
    const { again } = show({ map, onSelect, selected: BUGS.target, selectedDetail: BUGS });
    const heading = screen.getByRole("heading", { level: 2, name: /^Call ?Resolver$/ });
    expect(heading).toHaveFocus();
    fireEvent.keyDown(heading, { key: "Escape" });
    expect(onSelect).toHaveBeenCalledWith(null);
    again({ map, onSelect, selected: null });
    expect(document.activeElement).toHaveAttribute("data-target", BUGS.target);
  });

  it("returns the focus to the field for something that has no row", () => {
    show({ returnTo: "src/not/listed.py::Thing" });
    expect(screen.getByRole("combobox")).toHaveFocus();
  });

  it("a refused copy beside the map points to the plan, where the prompt can be read", async () => {
    const onCopyPrompt = vi.fn().mockRejectedValue(new Error("denied"));
    show({ map: <div />, onSelect: vi.fn(), selected: BUGS.target, selectedDetail: BUGS, onCopyPrompt });
    fireEvent.click(screen.getByRole("button", { name: "Copy prompt" }));
    await screen.findByText(/Open the plan to copy the prompt by hand/);
    expect(document.body.textContent).not.toContain("What your agent gets");
  });

  it("hides the prompt of a chosen place when the host cannot copy", () => {
    const base = { map: <div />, onSelect: vi.fn(), selected: BUGS.target, selectedDetail: BUGS };
    const { again } = show(base);
    expect(screen.queryByRole("button", { name: "Copy prompt" })).toBeNull();
    again({ ...base, onCopyPrompt: async () => {} });
    expect(screen.getByRole("button", { name: "Copy prompt" })).toBeInTheDocument();
  });

  it("the field opens the first hit on Enter, also when the answer is still on its way", async () => {
    const search = vi.fn(async () => [{ target: "a.py::Found", name: "Found", file: "a.py" }]);
    const { props } = show({ search });
    const field = screen.getByRole("combobox", { name: "What do you want to change?" });
    fireEvent.change(field, { target: { value: "fou" } });
    fireEvent.keyDown(field, { key: "Enter" });
    await waitFor(() => expect(props.onOpen).toHaveBeenCalledWith("a.py::Found"));
  });

  it.each([
    ["Escape", (field: HTMLElement) => fireEvent.keyDown(field, { key: "Escape" })],
    ["leaving the field", (field: HTMLElement) => fireEvent.blur(field)],
  ])("%s takes back an Enter that still waits", async (_how, giveUp) => {
    let answer = (_: TargetHit[]) => {};
    const search = vi.fn(() => new Promise<TargetHit[]>((resolve) => (answer = resolve)));
    const { props } = show({ search });
    const field = screen.getByRole("combobox");
    fireEvent.change(field, { target: { value: "fou" } });
    fireEvent.keyDown(field, { key: "Enter" });
    await waitFor(() => expect(search).toHaveBeenCalled());
    giveUp(field);
    await act(async () => answer([{ target: "a.py::Found", name: "Found", file: "a.py" }]));
    expect(props.onOpen).not.toHaveBeenCalled();
    expect(field).toHaveAttribute("aria-expanded", "false");
  });

  it("the field says when nothing has the name, and when the search failed", async () => {
    const search = vi.fn(async (q: string) => {
      if (q === "boom") throw new Error("down");
      return [];
    });
    show({ search });
    const field = screen.getByRole("combobox");
    fireEvent.change(field, { target: { value: "nope" } });
    await screen.findByText("No file, class or function with that name.");
    fireEvent.change(field, { target: { value: "boom" } });
    await screen.findByText("The search did not answer. Try again.");
  });

  it("a small repository is in good shape, and shows every function", async () => {
    show({ page: SMALL });
    expect(title()).toBe("This code base is in good shape. Two functions are worth a look.");
    expect(screen.getByText("What we looked for and did not find")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Used most" })).toBeInTheDocument();
    expect(await violations()).toEqual([]);
  });

  it("nothing found is good news; no history is not called good shape", () => {
    const { again } = show({ page: { ...PAGE, places: [] } });
    expect(title()).toBe("This code base is in good shape. Nothing needs changing now.");
    again({ page: { ...PAGE, state: "no_history", places: [] } });
    expect(title()).toBe("No history to judge from");
    expect(document.body.textContent).not.toMatch(/good shape|did not find/);
  });

  it("does not call a repository in good shape when files were skipped", () => {
    const { again } = show({ page: { ...PAGE, places: [], skipped_files: 12 } });
    expect(title()).toBe("Nothing stands out in the files that could be read.");
    again({ page: { ...SMALL, skipped_files: 1 } });
    expect(title()).toBe("Two functions are worth a look.");
  });

  it("says at least for changes counted over a whole year", () => {
    const size = PAGE.places.filter((p) => p.group === "size");
    show({ page: { ...PAGE, places: size.map((p) => ({ ...p, window_days: 365 })) } });
    expect(screen.getByText(/changed at least \d+ times in a year/)).toBeInTheDocument();
  });

  it("a tap names a function, and the name stays when the finger is lifted", () => {
    show({ page: SMALL });
    const bar = document.querySelector("svg rect")!;
    fireEvent(bar, new MouseEvent("pointerdown", { bubbles: true }));
    const leave = new MouseEvent("pointerout", { bubbles: true, relatedTarget: document.body });
    Object.defineProperty(leave, "pointerType", { value: "touch" });
    fireEvent(bar, leave);
    expect(document.querySelector("[data-tip]")).toHaveTextContent(SMALL.small![0]!.name);
    fireEvent(document.body, new MouseEvent("pointerdown", { bubbles: true }));
    expect(document.querySelector("[data-tip]")).toBeNull();
  });

  it("an old index says how to update and keeps the field", () => {
    show({ page: { ...PAGE, state: "needs_index", places: [] } });
    expect(title()).toBe("Plan any change");
    expect(screen.getByText("repowise update")).toBeInTheDocument();
    expect(screen.getByRole("combobox")).toBeInTheDocument();
  });

  it("says that files were skipped, and links to them only where the host can", () => {
    const page = { ...PAGE, skipped_files: 12 };
    const { again } = show({ page });
    expect(screen.getByText(/12 files could not be read/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "See the files" })).toBeNull();
    again({ page, onShowSkipped: vi.fn() });
    expect(screen.getByRole("button", { name: "See the files" })).toBeInTheDocument();
  });

  it("loads, fails and tries again", () => {
    const onRetry = vi.fn();
    const { again } = show({ page: undefined });
    expect(screen.getByText("Loading the places")).toBeInTheDocument();
    again({ page: undefined, error: true, onRetry });
    fireEvent.click(screen.getByRole("button", { name: /Try again/ }));
    expect(onRetry).toHaveBeenCalled();
  });
});

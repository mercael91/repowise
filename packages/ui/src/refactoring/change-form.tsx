"use client";

import { useEffect, useId, useState, type ReactNode } from "react";
import { X } from "lucide-react";
import type { ChangeAnswers, ChangeAsk, ChangeKind, TargetDetail } from "@repowise-dev/types/refactoring";
import { cn } from "../lib/cn";
import { ACTION_LINK } from "../shared/link-styles";
import type { RefactoringCopy } from "./page-copy";
import { FOCUS_RING } from "./place-groups";
import { fileName } from "./place-words";
import { SuggestField } from "./suggest-field";

export const CHANGES: readonly ChangeKind[] = ["split", "move", "rename", "merge", "remove"];

/** From this length on, splitting a function comes before renaming it. */
const LONG = 200;

/** What a target is opened with, when its address does not say. */
export function firstChange(detail: TargetDetail): ChangeKind {
  if (detail.place?.group === "copies") return "merge";
  return detail.place || detail.kind === "file" || detail.lines >= LONG ? "split" : "rename";
}

export const hasCopies = (detail: TargetDetail): boolean =>
  detail.place?.group === "copies" || detail.nearby.copies.length > 0;

/** The one choice of what to do, as a row of words. */
export function ChangeTabs({
  change,
  mergeable,
  onChange,
  copy,
}: {
  change: ChangeKind;
  mergeable: boolean;
  onChange: (change: ChangeKind) => void;
  copy: RefactoringCopy;
}) {
  const name = useId();
  return (
    <fieldset className="mt-3 flex flex-wrap gap-x-[26px]">
      <legend className="sr-only">{copy.changeTitle}</legend>
      {CHANGES.map((kind) => {
        const off = kind === "merge" && !mergeable;
        return (
          <label
            key={kind}
            className={cn(
              "relative whitespace-nowrap border-b-2 border-transparent pt-1 pb-2 text-[15px]",
              "has-[:focus-visible]:rounded has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-4 has-[:focus-visible]:outline-[var(--color-focus-ring)]",
              off
                ? "text-[var(--color-text-tertiary)]"
                : "cursor-pointer text-[var(--color-text-secondary)] hover:text-[var(--color-text-primary)] has-[:checked]:border-[var(--color-text-primary)] has-[:checked]:font-medium has-[:checked]:text-[var(--color-text-primary)]",
            )}
          >
            <input
              type="radio"
              name={name}
              value={kind}
              checked={kind === change}
              disabled={off}
              onChange={() => onChange(kind)}
              className="absolute inset-0 m-0 cursor-[inherit] appearance-none"
            />
            {off ? copy.noCopies : copy.verb[kind]}
          </label>
        );
      })}
    </fieldset>
  );
}

/** Which questions to show: those that core waits for, and those already answered here. */
function shownQuestions(
  detail: TargetDetail,
  change: ChangeKind,
  answers: ChangeAnswers,
  asks: readonly ChangeAsk[],
): Record<ChangeAsk, boolean> {
  // Inside a function there are no names to choose from: what counts is whether its own stays.
  const parts = change === "split" && detail.names.length > 0;
  const relocates = change === "move" || change === "split";
  const spreads = change === "rename" || change === "remove";
  return {
    parts,
    destination: parts || change === "move" || change === "rename",
    old_name: relocates && (answers.keeps_old_name !== undefined || asks.includes("old_name")),
    family: spreads && (answers.whole_family !== undefined || asks.includes("family")),
  };
}

/** Whether core waits for an answer that the form can take. */
export function waitsForAnswer(
  detail: TargetDetail,
  change: ChangeKind,
  asks: readonly ChangeAsk[] = [],
): boolean {
  const shown = shownQuestions(detail, change, {}, asks);
  return asks.some((ask) => shown[ask]);
}

export interface ChangeFormProps {
  detail: TargetDetail;
  change: ChangeKind;
  answers: ChangeAnswers;
  /** What core still waits for. Undefined until its answer is there. */
  asks: readonly ChangeAsk[] | undefined;
  onAnswers: (answers: ChangeAnswers) => void;
  copy: RefactoringCopy;
}

/**
 * What only a person can settle, asked before anything is said about other files.
 * Which questions are still open comes from core: here stands only how each is asked.
 */
export function ChangeForm({ detail, change, answers, asks, onAnswers, copy }: ChangeFormProps) {
  const set = (next: ChangeAnswers) => onAnswers({ ...answers, ...next });
  const shown = shownQuestions(detail, change, answers, asks ?? []);
  if (!Object.values(shown).some(Boolean)) return null;
  return (
    <div role="group" aria-label={copy.decideFirst} className="mt-6 flex flex-wrap items-start gap-x-10 gap-y-5">
      {shown.parts ? (
        <PartsQuestion detail={detail} chosen={answers.parts ?? []} onChange={(parts) => set({ parts })} copy={copy} />
      ) : null}
      {shown.destination ? (
        <TextQuestion
          key={change}
          label={change === "rename" ? copy.askName : change === "split" ? copy.askPartsTo : copy.askTo}
          placeholder={change === "rename" ? "" : copy.toPlaceholder}
          value={answers.to ?? ""}
          onCommit={(to) => {
            const { to: _old, ...rest } = answers;
            onAnswers(to ? { ...rest, to } : rest);
          }}
        />
      ) : null}
      {shown.old_name ? (
        <ChoiceQuestion
          label={
            detail.file.endsWith(".cs") ? copy.askNamespace : copy.askOldName(fileName(detail.file))
          }
          options={[copy.yes, copy.no]}
          value={answers.keeps_old_name}
          onChange={(keeps_old_name) => set({ keeps_old_name })}
        />
      ) : null}
      {shown.family ? (
        <ChoiceQuestion
          label={copy.askFamily}
          line={copy.familyLine}
          options={[copy.wholeFamily, copy.onlyThis]}
          value={answers.whole_family}
          onChange={(whole_family) => set({ whole_family })}
        />
      ) : null}
    </div>
  );
}

const LABEL = "block text-[15px] font-medium leading-snug text-[var(--color-text-primary)]";
const FIELD =
  "h-10 w-full rounded-[10px] border border-[var(--color-border-hover)] bg-[var(--color-bg-surface)] px-3 font-mono text-base text-[var(--color-text-primary)] placeholder:font-sans placeholder:text-[var(--color-text-tertiary)] md:text-sm";

/** One line of text, taken over on Enter or when the field is left: each answer asks core again. */
function TextQuestion({
  label,
  placeholder,
  value,
  onCommit,
}: {
  label: string;
  placeholder: string;
  value: string;
  onCommit: (value: string) => void;
}) {
  const id = useId();
  const [text, setText] = useState(value);
  useEffect(() => setText(value), [value]);
  const commit = () => {
    if (text.trim() !== value) onCommit(text.trim());
  };
  return (
    <div className="w-full sm:w-96">
      <label htmlFor={id} className={LABEL}>
        {label}
      </label>
      <input
        id={id}
        value={text}
        placeholder={placeholder}
        autoComplete="off"
        spellCheck={false}
        onChange={(event) => setText(event.target.value)}
        onBlur={commit}
        onKeyDown={(event) => {
          if (event.key === "Enter") commit();
        }}
        className={cn(FIELD, FOCUS_RING, "mt-2")}
      />
    </div>
  );
}

function ChoiceQuestion({
  label,
  line,
  options,
  value,
  onChange,
}: {
  label: string;
  line?: string;
  options: [whenTrue: string, whenFalse: string];
  value: boolean | undefined;
  onChange: (value: boolean) => void;
}) {
  const name = useId();
  return (
    <fieldset className="min-w-0 max-w-[26rem]">
      <legend className={LABEL}>{label}</legend>
      {line ? <p className="mt-0.5 text-xs text-[var(--color-text-secondary)]">{line}</p> : null}
      <div className="mt-2 flex min-h-10 flex-wrap items-center gap-x-6">
        {options.map((option, i) => {
          const means = i === 0;
          return (
            <label
              key={option}
              className="flex min-h-8 cursor-pointer items-center gap-2 text-[15px] text-[var(--color-text-secondary)] has-[:checked]:text-[var(--color-text-primary)]"
            >
              <input
                type="radio"
                name={name}
                checked={value === means}
                onChange={() => onChange(means)}
                className={cn("h-4 w-4 accent-[var(--color-text-primary)]", FOCUS_RING)}
              />
              {option}
            </label>
          );
        })}
      </div>
    </fieldset>
  );
}

/** The names that leave, one by one or a whole part of the class at once. */
function PartsQuestion({
  detail,
  chosen,
  onChange,
  copy,
}: {
  detail: TargetDetail;
  chosen: string[];
  onChange: (parts: string[]) => void;
  copy: RefactoringCopy;
}) {
  const id = useId();
  const add = (names: string[]) => onChange([...new Set([...chosen, ...names])]);
  const find = (query: string) => {
    const q = query.toLowerCase();
    return detail.names
      .filter((name) => !chosen.includes(name) && name.toLowerCase().includes(q))
      .sort((a, b) => Number(b.toLowerCase().startsWith(q)) - Number(a.toLowerCase().startsWith(q)))
      .map((name) => ({ key: name, name }));
  };
  const suggested = (detail.class_parts ?? []).filter((part) => part.methods.some((m) => !chosen.includes(m)));
  return (
    <div className="w-full sm:w-72">
      <label htmlFor={id} className={LABEL}>
        {copy.askParts}
      </label>
      <SuggestField
        id={id}
        className="mt-2"
        inputClassName="h-10 px-3"
        placeholder={copy.partsPlaceholder}
        listLabel={copy.askParts}
        find={find}
        onPick={(option) => add([option.key])}
        noneText={copy.partsNone}
        failedText={copy.partsNone}
      />
      {chosen.length > 0 ? (
        <ul className="mt-2 flex flex-wrap gap-x-4 gap-y-1">
          {chosen.map((name) => (
            <li key={name} className="flex min-w-0 items-center gap-1 font-mono text-xs text-[var(--color-text-primary)]">
              <span className="min-w-0 [overflow-wrap:anywhere]">{name}</span>
              <button
                type="button"
                aria-label={copy.removePart(name)}
                onClick={() => onChange(chosen.filter((n) => n !== name))}
                className={cn("rounded p-1 text-[var(--color-text-tertiary)] hover:text-[var(--color-text-primary)]", FOCUS_RING)}
              >
                <X aria-hidden className="h-3 w-3" />
              </button>
            </li>
          ))}
        </ul>
      ) : null}
      {suggested.length > 0 ? (
        <p className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-xs text-[var(--color-text-secondary)]">
          <span>{copy.partsGroups}</span>
          {suggested.map((part) => (
            <Choice key={part.name} onClick={() => add(part.methods)}>
              {part.name}
            </Choice>
          ))}
        </p>
      ) : null}
    </div>
  );
}

function Choice({ onClick, children }: { onClick: () => void; children: ReactNode }) {
  return (
    <button type="button" onClick={onClick} className={cn("rounded text-left", ACTION_LINK, FOCUS_RING)}>
      {children}
    </button>
  );
}

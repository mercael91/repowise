"use client";

import { useEffect, useId, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { SoftBreaks } from "../docs/page-name";
import { cn } from "../lib/cn";

export interface SuggestOption {
  key: string;
  name: string;
  /** Where it is, under the name. */
  where?: string | undefined;
  /** A short fact at the right. */
  fact?: string | undefined;
}

export interface SuggestFieldProps {
  id: string;
  placeholder: string;
  /** Accessible name of the list of suggestions. */
  listLabel: string;
  /** Finds options for a text that is not empty. May answer late or fail. */
  find: (query: string) => Promise<SuggestOption[]> | SuggestOption[];
  onPick: (option: SuggestOption) => void;
  /** Shown before anything is typed, under this heading. */
  start?: { heading: string; options: SuggestOption[] } | undefined;
  noneText: string;
  failedText: string;
  icon?: ReactNode;
  className?: string;
  inputClassName?: string;
}

const DEBOUNCE_MS = 120;
const MAX_SHOWN = 7;

interface Found {
  query: string;
  options: SuggestOption[];
  failed: boolean;
}

/** The options for a text, found once typing rests, and the one that Enter takes. */
function useFound(text: string, find: SuggestFieldProps["find"], onPick: (option: SuggestOption) => void) {
  const [found, setFound] = useState<Found | null>(null);
  const [active, setActive] = useState(0);
  const enterWaits = useRef(false);
  const latest = useRef({ find, onPick });
  latest.current = { find, onPick };

  useEffect(() => {
    enterWaits.current = false;
    if (!text) {
      setActive(0);
      setFound(null);
      return;
    }
    let stale = false;
    const answer = (options: SuggestOption[], failed: boolean) => {
      if (stale) return;
      const shown = options.slice(0, MAX_SHOWN);
      setActive(0);
      setFound({ query: text, options: shown, failed });
      if (enterWaits.current && shown[0]) latest.current.onPick(shown[0]);
      enterWaits.current = false;
    };
    const timer = window.setTimeout(() => {
      Promise.resolve()
        .then(() => latest.current.find(text))
        .then(
          (options) => answer(options, false),
          () => answer([], true),
        );
    }, DEBOUNCE_MS);
    return () => {
      stale = true;
      window.clearTimeout(timer);
    };
  }, [text]);

  const pickWhenFound = (waits: boolean) => {
    enterWaits.current = waits;
  };
  return { found, active, setActive, pickWhenFound };
}

/** A text field that suggests names as one types. Enter takes the first, also when it is still on its way. */
export function SuggestField({
  id,
  placeholder,
  listLabel,
  find,
  onPick,
  start,
  noneText,
  failedText,
  icon,
  className,
  inputClassName,
}: SuggestFieldProps) {
  const listId = useId();
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const text = query.trim();
  const pick = (option: SuggestOption) => {
    setQuery("");
    setOpen(false);
    onPick(option);
  };
  const { found, active, setActive, pickWhenFound } = useFound(text, find, pick);

  const current = found?.query === text ? found : null;
  // The last answer stays until the next one is there, so the list does not blink.
  const options = (text ? found?.options : start?.options) ?? [];
  const message = current?.options.length === 0 ? (current.failed ? failedText : noneText) : null;
  const shown = open && (options.length > 0 || message !== null);

  // Who closes the list no longer waits for what Enter asked for.
  const close = () => {
    setOpen(false);
    pickWhenFound(false);
  };
  const step = (by: number) => {
    if (!shown) setOpen(true);
    else if (options.length > 0) setActive((active + by + options.length) % options.length);
  };
  const enter = () => {
    const option = options[active];
    if (text && !current) pickWhenFound(true);
    else if (option && (text || shown)) pick(option);
  };
  const keys: Record<string, () => void> = {
    ArrowDown: () => step(1),
    ArrowUp: () => step(-1),
    Enter: enter,
    ...(open ? { Escape: close } : {}),
  };
  const onKeyDown = (event: KeyboardEvent) => {
    const act = keys[event.key];
    if (!act) return;
    // Inside a form, Enter belongs to the suggestion, and Escape to the open list.
    event.preventDefault();
    act();
  };

  return (
    <div className={cn("relative", className)}>
      <div
        className={cn(
          "flex min-w-0 items-center gap-2.5 rounded-[10px] border border-[var(--color-border-hover)] bg-[var(--color-bg-surface)] px-3.5 text-[var(--color-text-tertiary)] focus-within:outline-2 focus-within:outline-offset-1 focus-within:outline-[var(--color-focus-ring)]",
          inputClassName ?? "h-11",
        )}
      >
        {icon}
        <input
          id={id}
          role="combobox"
          aria-expanded={shown}
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={shown && options[active] ? `${listId}-${active}` : undefined}
          autoComplete="off"
          spellCheck={false}
          placeholder={placeholder}
          value={query}
          onChange={(event) => {
            setQuery(event.target.value);
            setOpen(true);
          }}
          onClick={() => setOpen(true)}
          onBlur={close}
          onKeyDown={onKeyDown}
          className="h-full min-w-0 flex-1 bg-transparent font-mono text-base font-medium text-[var(--color-text-primary)] outline-none placeholder:font-sans placeholder:font-normal placeholder:text-[var(--color-text-tertiary)] md:text-[15px]"
        />
      </div>
      <div
        hidden={!shown}
        className="panel-overlay absolute inset-x-0 border-[var(--color-border-default)] bg-[var(--color-bg-overlay)] top-[calc(100%+6px)] z-[var(--z-elevated)] rounded-[10px] border p-1.5 shadow-xl"
      >
        {!text && start ? (
          <p className="px-2.5 py-1 text-xs text-[var(--color-text-tertiary)]">{start.heading}</p>
        ) : null}
        <Options
          listId={listId}
          label={listLabel}
          options={options}
          active={active}
          onPoint={setActive}
          onPick={pick}
        />
        <p role="status" className={message ? "px-2.5 py-1.5 text-xs text-[var(--color-text-secondary)]" : "sr-only"}>
          {message}
        </p>
      </div>
    </div>
  );
}

function Options({
  listId,
  label,
  options,
  active,
  onPoint,
  onPick,
}: {
  listId: string;
  label: string;
  options: SuggestOption[];
  active: number;
  onPoint: (index: number) => void;
  onPick: (option: SuggestOption) => void;
}) {
  return (
    <ul id={listId} role="listbox" aria-label={label}>
      {options.map((option, i) => (
        <li
          key={option.key}
          id={`${listId}-${i}`}
          role="option"
          aria-selected={i === active}
          // The field keeps the focus, so its blur does not close the list first.
          onMouseDown={(event) => event.preventDefault()}
          onClick={() => onPick(option)}
          onPointerMove={() => onPoint(i)}
          className={cn(
            "flex cursor-pointer items-baseline justify-between gap-4 rounded-md px-2.5 py-1.5",
            i === active && "bg-[var(--color-bg-selected)]",
          )}
        >
          <span className="min-w-0 font-mono [overflow-wrap:anywhere]">
            <span className="block text-sm font-medium text-[var(--color-text-primary)]">
              <SoftBreaks text={option.name} />
            </span>
            {option.where ? (
              <span className="block text-xs text-[var(--color-text-tertiary)]">
                <SoftBreaks text={option.where} />
              </span>
            ) : null}
          </span>
          {option.fact ? (
            <span className="shrink-0 text-xs tabular-nums text-[var(--color-text-secondary)]">{option.fact}</span>
          ) : null}
        </li>
      ))}
    </ul>
  );
}

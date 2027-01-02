"use client";

import type { PlacesPage, RefactoringPlace } from "@repowise-dev/types/refactoring";
import type { RefactoringCopy } from "./page-copy";
import { fileName, sizeReason } from "./place-words";
import { TipName, usePointerTip } from "./pointer-tip";
import { useWidth } from "./use-width";

const HEIGHT = 190;
/** Room above the tallest function, for its name. */
const TOP = 22;
const LABEL_CHAR = 6.4;

/** Every function of a small repository in one picture, as tall as it is long, grouped by file. */
export function FunctionSkyline({
  functions,
  places,
  onOpen,
  copy,
}: {
  functions: NonNullable<PlacesPage["small"]>;
  places: RefactoringPlace[];
  onOpen: (target: string) => void;
  copy: RefactoringCopy;
}) {
  const [ref, width] = useWidth<HTMLDivElement>(1128);
  const tip = usePointerTip();
  if (functions.length === 0) return null;

  const files = new Map<string, typeof functions>();
  for (const fn of functions) files.set(fn.file, [...(files.get(fn.file) ?? []), fn]);
  // The gaps never take more than a fifth of the width.
  const gap = files.size > 1 ? Math.min(8, width / 5 / (files.size - 1)) : 0;
  const bar = (width - gap * (files.size - 1)) / functions.length;
  const tallest = Math.max(...functions.map((f) => f.lines));

  let x = 0;
  const columns = [...files].map(([file, members]) => {
    const column = { file, x, width: members.length * bar, members };
    x += column.width + gap;
    return column;
  });
  const placeOf = (fn: (typeof functions)[number]) =>
    places.find((p) => p.file === fn.file && sizeReason(p)?.line_start === fn.line_start);

  return (
    <div ref={ref} className="min-w-0">
      <svg
        role="img"
        aria-label={copy.skyline(functions.length)}
        width="100%"
        height={HEIGHT + 20}
        className="block overflow-visible"
        onPointerLeave={tip.leave}
      >
        <line x1={0} x2={width} y1={HEIGHT} y2={HEIGHT} className="stroke-[var(--color-border-hover)]" />
        {columns.map((column) => (
          <g key={column.file}>
            {column.members.map((fn, i) => {
              const left = column.x + i * bar;
              const height = Math.max(1.5, (fn.lines / tallest) * (HEIGHT - TOP));
              const place = placeOf(fn);
              return (
                <g key={`${fn.line_start}:${fn.name}`}>
                  <rect
                    x={left}
                    y={HEIGHT - height}
                    width={Math.max(0.5, bar - Math.min(1, bar / 4))}
                    height={height}
                    {...tip.on((event) =>
                      tip.show(
                        event,
                        <>
                          <TipName>{fn.name}</TipName>
                          {fileName(fn.file)}, {copy.factLines(fn.lines)}
                        </>,
                      ),
                    )}
                    // Its row below is the button for a keyboard.
                    onClick={place ? () => onOpen(place.target) : undefined}
                    className={
                      place
                        ? "cursor-pointer fill-[var(--color-text-primary)]"
                        : "fill-[color-mix(in_srgb,var(--color-text-primary)_24%,var(--color-bg-root))] hover:fill-[var(--color-accent-secondary)]"
                    }
                  />
                  {place ? (
                    <SkylineName name={fn.name} x={left} bar={bar} y={HEIGHT - height + 9} width={width} />
                  ) : null}
                </g>
              );
            })}
            {column.width > fileName(column.file).length * LABEL_CHAR ? (
              <text x={column.x} y={HEIGHT + 16} className="fill-[var(--color-text-tertiary)] text-xs">
                {fileName(column.file)}
              </text>
            ) : null}
          </g>
        ))}
      </svg>
      {tip.node}
      <p className="mt-2.5 text-xs text-[var(--color-text-tertiary)]">{copy.skylineNote}</p>
    </div>
  );
}

/** A place's name beside its bar, on the side that has room. */
function SkylineName({ name, x, bar, y, width }: { name: string; x: number; bar: number; y: number; width: number }) {
  const fits = x + bar + 4 + name.length * LABEL_CHAR < width;
  return (
    <text
      x={fits ? x + bar + 4 : x - 4}
      y={y}
      textAnchor={fits ? "start" : "end"}
      className="pointer-events-none fill-[var(--color-text-primary)] text-xs font-medium"
    >
      {name}
    </text>
  );
}

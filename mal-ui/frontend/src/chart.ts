// Pure geometry and colour of the page's map and series: no DOM, so the scales and the lines are unit-tested with Node.
// The page draws them (ui.ts): a log colour scale for the map, and simple SVG line charts for the series.

/** Log-scale colour of a cell: 0 adults = very light, the busiest cell = dark red (a yellow-to-red sequential ramp). */
export function cellColor(adults: number, max: number): string {
  const t = max <= 0 || adults <= 0 ? 0 : Math.log1p(adults) / Math.log1p(max);
  const light = Math.round(95 - 60 * t);
  return `hsl(${Math.round(50 - 50 * t)}, 85%, ${light}%)`;
}

/** Position in [0, 1] of a value on the log scale that runs from 0 to `max` (0 for an empty value). */
export function logPosition(value: number, max: number): number {
  if (max <= 0 || value <= 0) return 0;
  return Math.min(1, Math.log1p(value) / Math.log1p(max));
}

/**
 * The tick marks of the map legend: 1, 10, 100, ... up to `max`, each with its position on the scale. A tick that
 * would sit on the "max" label at the right end is left out.
 */
export function legendTicks(max: number): { value: number; pos: number }[] {
  const ticks: { value: number; pos: number }[] = [];
  for (let v = 1; v <= max; v *= 10) {
    const pos = logPosition(v, max);
    if (pos <= 0.85) ticks.push({ value: v, pos });
  }
  return ticks;
}

/** The colours of the legend ramp: `steps` shades from 0 to `max` adults, in the log scale of the map. */
export function rampColors(max: number, steps = 7): string[] {
  return Array.from({ length: steps }, (_, i) => {
    const t = steps <= 1 ? 0 : i / (steps - 1);
    return cellColor(Math.expm1(t * Math.log1p(Math.max(0, max))), max);
  });
}

/** How a line chart maps values to [0, 1]: `log` (log1p, zero at the bottom), `zero` (linear from 0) or `range`
 * (linear from the smallest to the largest value). */
export type AxisKind = "log" | "zero" | "range";

/** The mapping to [0, 1] of the values that share one axis. `null` values are not part of the axis. */
export function axisOf(values: readonly (number | null)[], kind: AxisKind): (v: number) => number {
  const present = values.filter((v): v is number => v !== null && Number.isFinite(v));
  const max = present.reduce((m, v) => Math.max(m, v), 0);
  const min = present.reduce((m, v) => Math.min(m, v), Number.POSITIVE_INFINITY);
  if (kind === "log") return (v) => logPosition(v, max);
  if (kind === "zero") return (v) => (max <= 0 ? 0 : Math.min(1, Math.max(0, v) / max));
  return (v) => (present.length === 0 || max === min ? 0.5 : (v - min) / (max - min));
}

export interface Point { readonly x: number; readonly y: number }

/**
 * The points of one line on a box of `width` x `height` (SVG units, y grows downwards), one x per index of `values`.
 * A `null` breaks the line: the result is one run of points per unbroken stretch (a run of one point is a dot).
 */
export function lineRuns(values: readonly (number | null)[], toUnit: (v: number) => number, width: number, height: number,
  pad = 4): Point[][] {
  const n = values.length;
  const runs: Point[][] = [];
  let run: Point[] = [];
  values.forEach((v, i) => {
    if (v === null || !Number.isFinite(v)) {
      if (run.length > 0) runs.push(run);
      run = [];
      return;
    }
    const x = n <= 1 ? width / 2 : pad + (i / (n - 1)) * (width - 2 * pad);
    const y = height - pad - toUnit(v) * (height - 2 * pad);
    run.push({ x: round(x), y: round(y) });
  });
  if (run.length > 0) runs.push(run);
  return runs;
}

const round = (x: number): number => Math.round(x * 100) / 100;

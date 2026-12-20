// Scale and metres of the zoom view. Pure (no DOM): the side of a cell in metres, the scale bar, the metric window (a part
// of one cell drawn at its real size) and the place of a male inside its swarm. Unit-tested in scale.test.ts.
//
// The engine's local frame is metric and its cells are squares of `resolution_m` metres (aoi.hpp: cell (row, col) spans
// x in [col*res, (col+1)*res) and y in [(H-1-row)*res, (H-row)*res)). So a cell is drawn square, and every fraction
// [fx, fy] of a cell is `fx * cellM` metres from its west border and `fy * cellM` from its north border.

/** The side of a cell when the page has no `cell_m` (the engine's default `resolution_m`, 1 km). */
export const DEFAULT_CELL_M = 1000;

/** `mating.swarm_radius_m` (model_constants.yaml): the radius of the swarm that holds 95 % of its males. Used only when
 * the engine's constants are not read; the page reads the value of the engine. */
export const SWARM_RADIUS_M = 0.5;

/** `mating.swarm_capture_radius_m`: the zone of presence and landing of a male or a female at a swarm (0,5 + 0,2 m). */
export const SWARM_CAPTURE_M = 0.7;

/** The smallest side of the metric window, in metres (the window zooms in from the whole cell down to this side). */
export const METRIC_MIN_SIDE_M = 10;

/** The fraction of the males that the swarm's radius contains (the envelope definition of swarm_radius_m). */
export const SWARM_ENVELOPE_SHARE = 0.95;

// ---------------------------------------------------------------------------------------------
// Lengths

/** A length in words: "0.5 m", "250 m", "1 km", "2.5 km". Metres below a kilometre, kilometres from it. */
export function lengthText(metres: number): string {
  if (!(metres > 0)) return "0 m";
  if (metres >= 1000) {
    const km = metres / 1000;
    return `${Number.isInteger(km) ? km : Number(km.toFixed(3))} km`;
  }
  return `${Number.isInteger(metres) ? metres : Number(metres.toFixed(3))} m`;
}

/** The size of a cell in words, width times height: "1 km × 1 km". */
export function cellSizeText(widthM: number, heightM: number): string {
  return `${lengthText(widthM)} × ${lengthText(heightM)}`;
}

/** The largest length of the 1, 2, 5 × 10^n series that is not longer than `target` metres (target > 0). */
export function niceLength(target: number): number {
  if (!(target > 0) || !Number.isFinite(target)) return 0;
  const decade = 10 ** Math.floor(Math.log10(target));
  for (const k of [5, 2, 1]) {
    if (k * decade <= target * (1 + 1e-9)) return k * decade;
  }
  return decade / 2;
}

export interface ScaleBar { metres: number; px: number; label: string }

/**
 * The scale bar of a view: the nice length that fits in at most `maxPx` px, with its own length in px. `mPerPx` is the
 * metres of one CSS px of the view. Null when the view has no size yet (no px per metre).
 */
export function scaleBar(mPerPx: number, maxPx = 120): ScaleBar | null {
  if (!(mPerPx > 0) || !Number.isFinite(mPerPx)) return null;
  const metres = niceLength(mPerPx * maxPx);
  if (metres <= 0) return null;
  return { metres, px: metres / mPerPx, label: lengthText(metres) };
}

/** Metres per CSS px of a view where one cell of `cellM` metres is `cellPx` px wide. Null without a size. */
export function metresPerPx(cellM: number, cellPx: number): number | null {
  if (!(cellPx > 0) || !(cellM > 0)) return null;
  return cellM / cellPx;
}

// ---------------------------------------------------------------------------------------------
// Frames: the px transform of a view of one cell. The whole cell is the window of side cellM; a metric window is a part
// of it. Every point is `pointIn(rect, s, b, cell, frac)` of gif.ts, with `s` the px of the cell side in that view.

export interface Window { left: number; top: number; side: number }
export interface Frame { x: number; y: number; w: number; h: number; s: number }

/** The window of the whole cell (the cell view without the metric zoom). */
export function wholeCell(cellM: number): Window {
  return { left: 0, top: 0, side: cellM };
}

/** The window kept inside the cell: its side is at most the cell's, and it does not leave the cell. */
export function clampWindow(w: Window, cellM: number): Window {
  const side = Math.min(cellM, Math.max(Math.min(METRIC_MIN_SIDE_M, cellM), w.side));
  const room = cellM - side;
  return {
    side,
    left: Math.min(room, Math.max(0, w.left)),
    top: Math.min(room, Math.max(0, w.top)),
  };
}

/**
 * One zoom step of the window by halves (in, down to METRIC_MIN_SIDE_M) or doubles (out, up to the whole cell), keeping
 * the point (u, v) of the visible square under the pointer where it is. `u` and `v` are the fraction of the window across
 * and down (clamped to [0, 1]): the metre under them does not move on the page.
 */
export function windowZoomAt(w: Window, cellM: number, u: number, v: number, zoomIn: boolean): Window {
  const side = zoomIn
    ? Math.max(Math.min(METRIC_MIN_SIDE_M, cellM), w.side / 2)
    : Math.min(cellM, w.side * 2);
  const fu = Math.min(1, Math.max(0, u)), fv = Math.min(1, Math.max(0, v));
  const east = w.left + fu * w.side, south = w.top + fv * w.side;
  return clampWindow({ side, left: east - fu * side, top: south - fv * side }, cellM);
}

/** The window zoomed in by a half around its centre (down to METRIC_MIN_SIDE_M). */
export function windowZoomIn(w: Window, cellM: number): Window {
  return windowZoomAt(w, cellM, 0.5, 0.5, true);
}

/** The window zoomed out by twice around its centre (up to the whole cell). */
export function windowZoomOut(w: Window, cellM: number): Window {
  return windowZoomAt(w, cellM, 0.5, 0.5, false);
}

/** The window moved by a quarter of its side: `dx` to the east, `dy` to the south (each -1, 0 or 1). */
export function windowPan(w: Window, cellM: number, dx: number, dy: number): Window {
  return clampWindow({ side: w.side, left: w.left + dx * w.side / 4, top: w.top + dy * w.side / 4 }, cellM);
}

/** The window placed at `left`, `top` metres from the cell's north-west corner, kept inside the cell (a drag's place). */
export function windowMoveTo(w: Window, cellM: number, left: number, top: number): Window {
  return clampWindow({ side: w.side, left, top }, cellM);
}

/**
 * The frame of a view of one cell in a stage of `stageW` x `stageH` px: the window is a square in the stage (letterboxed,
 * centred), and the whole cell is drawn with the px of that window. A window of the whole cell gives the square of the
 * cell view, so the cell is never stretched.
 */
export function windowFrame(stageW: number, stageH: number, cellM: number, w: Window): Frame & { ppm: number } {
  const box = Math.min(stageW, stageH);
  const ppm = box > 0 && w.side > 0 ? box / w.side : 0;
  const x0 = (stageW - box) / 2, y0 = (stageH - box) / 2;
  const cellPx = cellM * ppm;
  return { x: x0 - w.left * ppm, y: y0 - w.top * ppm, w: cellPx, h: cellPx, s: cellPx, ppm };
}

// ---------------------------------------------------------------------------------------------
// Swarm males: where a male is inside his swarm. The engine keeps the site only (male_swarm_flight_pass puts every male on
// `site.x_m, site.y_m`), so the spread is an illustration, drawn the same at every zoom and every time.

/** The standard deviation of each axis of the males' cloud, so that the envelope holds 95 % of them (a 2-D Gaussian: the
 * radius of its 95th percentile is sigma * sqrt(-2 ln 0,05)). */
export function swarmSigma(radiusM: number): number {
  return radiusM / Math.sqrt(-2 * Math.log(1 - SWARM_ENVELOPE_SHARE));
}

/** A 32-bit seed from two integers (a male's id and a swarm's id): the same pair always gives the same seed. */
export function hashSeed(a: number, b: number): number {
  let h = 0x811c9dc5;
  for (const v of [a, b]) {
    h ^= v >>> 0;
    h = Math.imul(h, 0x01000193);
    h ^= h >>> 15;
    h = Math.imul(h, 0x2c1b3c6d);
  }
  return (h >>> 0) || 1;
}

/** A seeded generator of numbers in [0, 1) (mulberry32): the same seed, the same sequence. */
export function mulberry32(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/**
 * The offset of a male from the site of his swarm, in metres: [east, north]. A 2-D Gaussian around the site whose sigma
 * puts 95 % of the cloud inside `radiusM` (swarmSigma); the draws beyond the envelope are drawn again, so every male is
 * inside it (the 5 % tail is folded in, not dropped). Deterministic in (maleId, swarmId).
 */
export function swarmOffset(maleId: number, swarmId: number, radiusM: number = SWARM_RADIUS_M): [number, number] {
  if (!(radiusM > 0)) return [0, 0];
  const rnd = mulberry32(hashSeed(maleId, swarmId));
  const sigma = swarmSigma(radiusM);
  for (let k = 0; k < 64; k++) {
    const u = Math.max(rnd(), 1e-12);
    const r = sigma * Math.sqrt(-2 * Math.log(u));          // Rayleigh: the radius of a 2-D Gaussian
    const theta = 2 * Math.PI * rnd();
    if (r <= radiusM) return [r * Math.cos(theta), r * Math.sin(theta)];
  }
  return [0, 0];   // not reached: 64 draws outside the envelope have probability 0,05^64
}

/** Metres of a fraction [fx, fy] of a cell (fy from its north border): [east, south] from the cell's north-west corner. */
export function fracToMetres(frac: readonly [number, number], cellM: number): [number, number] {
  return [frac[0] * cellM, frac[1] * cellM];
}

/** The fraction of a metric position of a cell (inverse of fracToMetres). */
export function metresToFrac(east: number, south: number, cellM: number): [number, number] {
  return [east / cellM, south / cellM];
}

// The look of the GIF of `malariasim abm --gif` (mal-core/src/mal_core/abm/src/viz.cpp and viz_tx.cpp), drawn on a
// <canvas> in the live page. Pure parts first (palette, scales, layout: unit-tested with Node), then the drawing, which
// takes a 2D context and nothing else from the DOM. No external library and no CDN.
//
// The rules copied from the GIF: adults per km2 on a FIXED log scale (1 to 1 000 000 per km2, the sequential ramp of palette.ts); the breeding
// water as a second map of the same extent (share of wet pools per cell, cells with immatures marked); the weather
// strip (rain bars, temperature line); the population curves on a log axis; in the transmission view the human SEIR,
// the bites of the day and the infectious females. Individuals are drawn when the view holds few cells (see zoomLevel).

import type { Detail, DetailMosquito, DetailPool, Layers, MapCell, Summary, Transmission } from "./backend.ts";
import { alpha, CATEGORY, mixHex, OKABE_ITO, PATTERN, rampColor, SCENE, SERIES_SCENE } from "./palette.ts";
import { DEFAULT_CELL_M, SWARM_CAPTURE_M, SWARM_RADIUS_M, swarmOffset } from "./scale.ts";

/** The most cells in view for which the page draws the individuals (the engine reads them for at most this many). */
export const DETAIL_MAX_CELLS = 36;

/** What the map shows at a zoom: the aggregates of the whole view, the individuals of a few cells, or one cell in full. */
export type Level = "map" | "cells" | "cell";

export function zoomLevel(cellCount: number): Level {
  if (cellCount === 1) return "cell";
  if (cellCount >= 2 && cellCount <= DETAIL_MAX_CELLS) return "cells";
  return "map";
}

/** The two views of the page: the base view (mosquitoes, water) and the transmission view (humans, bites). */
export type Modality = "base" | "transmission";

// ---------------------------------------------------------------------------------------------
// Palette: every colour comes from palette.ts (the one place); PAL names the roles the drawing uses.

export const PAL = {
  bg: SCENE.bg,
  panel: SCENE.panel,
  panelBorder: SCENE.panelBorder,
  text: SCENE.text,
  dim: SCENE.dim,
  land: SCENE.empty,
  cellLine: SCENE.cellLine,
  frame: SCENE.frame,
  cluster: SCENE.cluster,
  white: SCENE.white,
  outline: OKABE_ITO.black,            // the black contour of the symbols
  imm: SCENE.white,                    // the immature dot of a pool: white with a black contour
  wet: CATEGORY.wetPool,
  dryPool: CATEGORY.dryPool,
  swarm: CATEGORY.swarm,
  bite: CATEGORY.bite,
  bitesHuman: SERIES_SCENE.bitesHuman,
  bitesAnimal: SERIES_SCENE.bitesAnimal,
  flight: CATEGORY.flight,
  hostSeek: CATEGORY.femaleHostSeeking,
  bloodFed: CATEGORY.femaleBloodFed,
  gravid: CATEGORY.femaleGravid,
  male: CATEGORY.male,
  infectious: CATEGORY.infectious,
  seirS: CATEGORY.personS,
  seirE: CATEGORY.personE,
  seirI: CATEGORY.personI,
  seirR: CATEGORY.personR,
  adult: SERIES_SCENE.adults,
  egg: SERIES_SCENE.eggs,
  larva: SERIES_SCENE.larvae,
  pupa: SERIES_SCENE.pupae,
  rain: SERIES_SCENE.rain,
  temp: SERIES_SCENE.temp,
} as const;

/** The fixed log scale of the density map: decades of adults per km2, 1 to 1e6 (kDensLoDec = 0, kDensHiDec = 6). */
export const DENSITY_DECADES = 6;

/** Position in [0, 1] of a density (adults per km2) on the fixed log scale; 0 for an empty cell. */
export function densityT(perKm2: number): number {
  if (perKm2 <= 0) return 0;
  return Math.min(1, Math.max(0, Math.log10(Math.max(perKm2, 1e-9)) / DENSITY_DECADES));
}

/** The colour of a cell with `adults` on `cellKm2` km2; null for a cell without adults (the basemap shows). */
export function densityColor(adults: number, cellKm2: number): string | null {
  if (adults <= 0 || cellKm2 <= 0) return null;
  return rampColor(densityT(adults / cellKm2));
}

/** Decade label of the density scale: 1, 10, 100, 1k, 10k, 100k, 1M (fmt_decade of viz.cpp). */
export function decadeLabel(d: number): string {
  const v = 10 ** d;
  if (d < 3) return `${Math.round(v)}`;
  if (d < 6) return `${Math.round(v / 1e3)}k`;
  if (d < 9) return `${Math.round(v / 1e6)}M`;
  return `${Math.round(v / 1e9)}B`;
}

/** Short count for the panels (fmt_big of viz.cpp): 9682, 12.6k, 29.7M, 2.5B. */
export function shortCount(v: number): string {
  if (v >= 1e9) return `${(v / 1e9).toFixed(1)}B`;
  if (v >= 1e6) return `${(v / 1e6).toFixed(1)}M`;
  if (v >= 1e4) return `${(v / 1e3).toFixed(1)}k`;
  return `${Math.round(v)}`;
}

// ---------------------------------------------------------------------------------------------
// Layout

export interface Rect { x: number; y: number; w: number; h: number }

/**
 * The square-cell rectangle of a view of `nc` columns and `nr` rows inside a box of `boxW` x `boxH` (letterboxed,
 * centred). Each cell is `s` px wide and high.
 */
export function fitRect(boxW: number, boxH: number, nc: number, nr: number): Rect & { s: number } {
  if (nc <= 0 || nr <= 0 || boxW <= 0 || boxH <= 0) return { x: 0, y: 0, w: 0, h: 0, s: 0 };
  const s = Math.min(boxW / nc, boxH / nr);
  const w = s * nc;
  const h = s * nr;
  return { x: (boxW - w) / 2, y: (boxH - h) / 2, w, h, s };
}

/** The view of the page as inclusive bounds, from the cells the backend sent. */
export interface ViewBounds { r0: number; r1: number; c0: number; c1: number }

export function boundsOf(cells: readonly MapCell[]): ViewBounds | null {
  if (cells.length === 0) return null;
  let r0 = Infinity, r1 = -Infinity, c0 = Infinity, c1 = -Infinity;
  for (const c of cells) {
    r0 = Math.min(r0, c.row); r1 = Math.max(r1, c.row);
    c0 = Math.min(c0, c.col); c1 = Math.max(c1, c.col);
  }
  return { r0, r1, c0, c1 };
}

export const countOf = (b: ViewBounds): number => (b.r1 - b.r0 + 1) * (b.c1 - b.c0 + 1);

/** The canvas point of a fraction [fx, fy] (fy from the north) of a cell of the view. */
export function pointIn(rect: Rect, s: number, b: ViewBounds, cell: readonly [number, number], frac: readonly [number, number]): [number, number] {
  return [rect.x + (cell[1] - b.c0 + frac[0]) * s, rect.y + (cell[0] - b.r0 + frac[1]) * s];
}

// ---------------------------------------------------------------------------------------------
// Drawing

type Ctx = CanvasRenderingContext2D;

function clear(ctx: Ctx, w: number, h: number): void {
  ctx.fillStyle = PAL.bg;
  ctx.fillRect(0, 0, w, h);
}

/** The cells of the view as squares of the basemap, with the thin cell lines of the GIF. */
function basemap(ctx: Ctx, rect: Rect, s: number, b: ViewBounds): void {
  ctx.fillStyle = PAL.land;
  ctx.fillRect(rect.x, rect.y, rect.w, rect.h);
  ctx.strokeStyle = PAL.cellLine;
  ctx.lineWidth = 1;
  basemapLines(ctx, rect, s, b);
}

/** The thin lines between the cells of the view. */
function basemapLines(ctx: Ctx, rect: Rect, s: number, b: ViewBounds): void {
  const nc = b.c1 - b.c0 + 1, nr = b.r1 - b.r0 + 1;
  if (s < 4) return;
  ctx.beginPath();
  for (let i = 0; i <= nc; i++) { const x = Math.round(rect.x + i * s) + 0.5; ctx.moveTo(x, rect.y); ctx.lineTo(x, rect.y + rect.h); }
  for (let j = 0; j <= nr; j++) { const y = Math.round(rect.y + j * s) + 0.5; ctx.moveTo(rect.x, y); ctx.lineTo(rect.x + rect.w, y); }
  ctx.stroke();
}

/** The density map: adults per km2 on the fixed log scale, every cell of the view (the basemap where there are none). */
export function drawDensity(ctx: Ctx, rect: Rect, s: number, b: ViewBounds, cells: readonly MapCell[], cellKm2: number,
  w: number, h: number): void {
  clear(ctx, w, h);
  basemap(ctx, rect, s, b);
  for (const c of cells) {
    const color = densityColor(c.adults, cellKm2);
    if (color === null) continue;
    ctx.fillStyle = color;
    ctx.fillRect(rect.x + (c.col - b.c0) * s, rect.y + (c.row - b.r0) * s, s, s);
  }
}

/** The wet share of a cell as a colour of one blue ramp: 0 = pale, 1 = intense. */
export function waterColor(share: number): string {
  return rampColor(Math.min(1, Math.max(0, share)));
}

/**
 * The breeding-water map of the base view: the blue of each cell is its share of wet pools; no pools = dark grey. The
 * cell is its colour only: the immatures of a cell (layers.pools[4]) are not marked here (the zoom view marks them, on
 * the pool itself).
 */
export function drawWater(ctx: Ctx, rect: Rect, s: number, b: ViewBounds, layers: Layers | null, w: number, h: number): void {
  clear(ctx, w, h);
  ctx.fillStyle = PAL.land;
  ctx.fillRect(rect.x, rect.y, rect.w, rect.h);
  for (const [row, col, pools, wet] of layers?.pools ?? []) {
    if (row < b.r0 || row > b.r1 || col < b.c0 || col > b.c1 || pools <= 0) continue;
    const x = rect.x + (col - b.c0) * s, y = rect.y + (row - b.r0) * s;
    ctx.fillStyle = waterColor(wet / pools);
    ctx.fillRect(x, y, s, s);
  }
  ctx.strokeStyle = PAL.cellLine;
  ctx.lineWidth = 1;
  basemapLines(ctx, rect, s, b);
}

/** The human layer of the transmission view: red for the infectious share of the people of a cell, yellow for exposed. */
export function drawHumans(ctx: Ctx, rect: Rect, s: number, b: ViewBounds, layers: Layers | null, w: number, h: number): void {
  clear(ctx, w, h);
  basemap(ctx, rect, s, b);
  for (const [row, col, sS, sE, sI, sR] of layers?.humans ?? []) {
    if (row < b.r0 || row > b.r1 || col < b.c0 || col > b.c1) continue;
    const n = sS + sE + sI + sR;
    if (n <= 0) continue;
    const x = rect.x + (col - b.c0) * s, y = rect.y + (row - b.r0) * s;
    ctx.fillStyle = mixHex(PAL.land, PAL.seirI, Math.min(1, sI / n * 4));
    ctx.fillRect(x, y, s, s);
    if (sE > 0) {
      ctx.fillStyle = alpha(PAL.seirE, Math.min(0.85, 0.25 + (sE / n) * 3));
      ctx.fillRect(x, y, s, s);
    }
  }
}

// ---- The zoom view (individuals). Hierarchy, back to front: the cells (faint, with their coordinates), the breeding
// water and the swarm sites (context), the people (transmission), the mosquitoes (the subject), and the interactions
// (flights and bites: thin and faint, strong only for the focused individual). Each kind has its own shape, not only
// its colour; crowded points are grouped into a cluster with a count (x37).

export type Layer = "mosquitoes" | "pools" | "swarms" | "people" | "interactions";
export const ALL_LAYERS: readonly Layer[] = ["mosquitoes", "pools", "swarms", "people", "interactions"];

/**
 * What the zoom draws: the shown layers, and the individual in focus (hovered or selected), as a key. The metres of the
 * view (scale.ts): the side of a cell, and the swarm radii of the engine's configuration (the defaults when absent).
 */
export interface DetailView {
  layers: ReadonlySet<Layer>; focus: string | null;
  cellM?: number; swarmRadiusM?: number; swarmCaptureM?: number;
}

/** The key of an individual: "m:<id>" mosquito, "p:<id>" pool, "s:<id>" swarm site, "h:<id>" person. */
type Point = { key: string; x: number; y: number; m?: DetailMosquito };

const SHAPE_R = { cell: { pool: 7, mos: 4.2, person: 3.6 }, cells: { pool: 3, mos: 2.4, person: 1.8 } };

function sizes(level: Level, s: number) {
  const base = level === "cell" ? SHAPE_R.cell : SHAPE_R.cells;
  const k = level === "cell" ? Math.min(1.3, Math.max(0.8, s / 170)) : 1;
  return { pool: base.pool * k, mos: base.mos * k, person: base.person * k };
}

/**
 * The radius of a pool in px: a circle of its real area (pi r^2 = area) at `pxPerM` px per metre of the view, and never
 * below the mark of the level (the accessibility floor: 7 px in one cell, 4.5 px in several). A pool smaller than its mark
 * is drawn at the mark, enlarged (the legend says so once). `pxPerM` 0 gives the mark.
 */
export function poolRadius(areaM2: number, level: Level, pxPerM = 0): number {
  const mark = level === "cell" ? 7 : 4.5;
  const real = pxPerM > 0 ? Math.sqrt(Math.max(areaM2, 0) / Math.PI) * pxPerM : 0;
  return Math.max(mark, real);
}

/** The bin (px) inside which individuals are grouped: a seventh of a cell in one cell, a third of it in several. */
function binOf(level: Level, s: number): number {
  return Math.max(9, level === "cell" ? s / 7 : s / 1.5);
}

/** Groups points that fall in one bin of `bin` px: a bin of at least `min` points is a cluster with its count. */
export function groupPoints<T extends { x: number; y: number }>(items: T[], bin: number, min = 4):
  { singles: T[]; clusters: { x: number; y: number; items: T[] }[] } {
  const bins = new Map<string, T[]>();
  for (const it of items) {
    const k = `${Math.floor(it.x / bin)}:${Math.floor(it.y / bin)}`;
    const list = bins.get(k);
    if (list) list.push(it); else bins.set(k, [it]);
  }
  const singles: T[] = [];
  const clusters: { x: number; y: number; items: T[] }[] = [];
  for (const list of bins.values()) {
    if (list.length < min) { singles.push(...list); continue; }
    const x = list.reduce((a, p) => a + p.x, 0) / list.length;
    const y = list.reduce((a, p) => a + p.y, 0) / list.length;
    clusters.push({ x, y, items: list });
  }
  return { singles, clusters };
}

/**
 * Points of the view in canvas px, per kind (mosquitoes, pools, swarm sites, people). A male inside a swarm with its site
 * in view is drawn at his illustrative place around the site (scale.ts: swarmOffset), in metres of the view.
 */
function pointsOf(rect: Rect, s: number, b: ViewBounds, d: Detail, view: DetailView): {
  mos: Point[]; pools: Point[]; swarms: Point[]; people: Point[];
} {
  const at = (cell: [number, number], frac: [number, number]): [number, number] => pointIn(rect, s, b, cell, frac);
  const ppm = s / (view.cellM ?? DEFAULT_CELL_M);            // px per metre of this view
  const swarmAt = new Map(d.swarms.map((w) => [w.id, at(w.cell, w.frac)]));
  const radius = view.swarmRadiusM ?? SWARM_RADIUS_M;
  const mos = d.mosquitoes.map((m) => {
    let [x, y] = at(m.cell, m.frac);
    const site = m.swarm_site_id !== null ? swarmAt.get(m.swarm_site_id) : undefined;
    if (m.sex === "male" && site !== undefined && m.swarm_site_id !== null) {
      const [east, north] = swarmOffset(m.id, m.swarm_site_id, radius);
      x = site[0] + east * ppm;
      y = site[1] - north * ppm;
    }
    return { key: `m:${m.id}`, x, y, m };
  });
  const pools = d.pools.map((p) => { const [x, y] = at(p.cell, p.frac); return { key: `p:${p.id}`, x, y }; });
  const swarms = d.swarms.map((w) => { const [x, y] = at(w.cell, w.frac); return { key: `s:${w.id}`, x, y }; });
  const people = d.people.map((p) => { const [x, y] = at(p.cell, p.frac); return { key: `h:${p.id}`, x, y }; });
  return { mos, pools, swarms, people };
}

/** The half side of a person's square in px, by level: a floor that holds at any zoom (the letter needs 10 px). */
export const PERSON_HALF: Record<Level, number> = { map: 4, cells: 4, cell: 7 };

/** A person's footprint in metres (the half side: 0,5 m square). Drawn at this size where the view is large enough. */
export const PERSON_HALF_M = 0.25;

/** The half side of a person in px of a view: the floor of the level, or the footprint at its real size when larger. */
export function personHalf(level: Level, ppm: number): number {
  return Math.max(PERSON_HALF[level], PERSON_HALF_M * ppm);
}

const STATE_COLOUR: Record<string, string> = { susceptible: PAL.seirS, exposed: PAL.seirE, infectious: PAL.seirI, recovered: PAL.seirR };
export const STATE_LETTER: Record<string, string> = { susceptible: "S", exposed: "E", infectious: "I", recovered: "R" };

/** The cell grid with the coordinates of each cell (row, column), faint: the frame the individuals sit in. */
function cellFrame(ctx: Ctx, rect: Rect, s: number, b: ViewBounds, level: Level): void {
  const nc = b.c1 - b.c0 + 1, nr = b.r1 - b.r0 + 1;
  ctx.strokeStyle = PAL.frame;
  ctx.lineWidth = 1;
  ctx.beginPath();
  for (let i = 0; i <= nc; i++) { const x = Math.round(rect.x + i * s) + 0.5; ctx.moveTo(x, rect.y); ctx.lineTo(x, rect.y + rect.h); }
  for (let j = 0; j <= nr; j++) { const y = Math.round(rect.y + j * s) + 0.5; ctx.moveTo(rect.x, y); ctx.lineTo(rect.x + rect.w, y); }
  ctx.stroke();
  ctx.font = `${level === "cell" ? 12 : 10}px system-ui, sans-serif`;
  ctx.textBaseline = "top";
  ctx.lineWidth = 3;
  ctx.strokeStyle = alpha(SCENE.bg, 0.85);
  ctx.fillStyle = alpha(SCENE.text, 0.95);
  for (let r = b.r0; r <= b.r1; r++) {
    for (let c = b.c0; c <= b.c1; c++) {
      const x = rect.x + (c - b.c0) * s, y = rect.y + (r - b.r0) * s;
      const text = level === "cell" ? `row ${r}, col ${c}` : s >= 30 ? `${r},${c}` : "";
      if (text === "") continue;
      ctx.strokeText(text, x + 4, y + 3);
      ctx.fillText(text, x + 4, y + 3);
    }
  }
  ctx.textBaseline = "alphabetic";
}

/** Draws the zoom view: the layers asked for, the interactions of the focused individual strong, the rest faint. */
export function drawDetail(ctx: Ctx, rect: Rect, s: number, b: ViewBounds, d: Detail, modality: Modality,
  level: Level, view: DetailView): void {
  const sz = sizes(level, s);
  const P = pointsOf(rect, s, b, d, view);
  const ppm = s / (view.cellM ?? DEFAULT_CELL_M);   // px per metre: the real sizes (pools, persons, swarm circles)
  const swarmR = view.swarmRadiusM ?? SWARM_RADIUS_M;
  const swarmC = view.swarmCaptureM ?? SWARM_CAPTURE_M;
  const focusKey = view.focus;
  // the focused mosquito, or the mosquitoes that relate to a focused pool, swarm site or bite
  const focusMos = new Set<number>();
  if (focusKey?.startsWith("m:")) focusMos.add(Number(focusKey.slice(2)));
  if (focusKey?.startsWith("p:")) for (const m of d.mosquitoes) if (m.destination_pool === Number(focusKey.slice(2))) focusMos.add(m.id);
  if (focusKey?.startsWith("s:")) for (const m of d.mosquitoes) if (m.swarm_site_id === Number(focusKey.slice(2))) focusMos.add(m.id);
  if (focusKey?.startsWith("h:")) for (const bt of d.bites) if (bt.person === Number(focusKey.slice(2))) focusMos.add(bt.mosquito);

  // 1. the cells: the density under it is dimmed so the individuals read above it
  ctx.fillStyle = alpha(SCENE.bg, 0.7);
  ctx.fillRect(rect.x, rect.y, rect.w, rect.h);
  cellFrame(ctx, rect, s, b, level);

  // 2. context: the breeding water (wet = filled, dry = hollow and dashed; urban = hatched) and the swarm sites (diamonds).
  // Crowded pools are a cluster, coloured by the share of wet ones.
  if (view.layers.has("pools")) {
    const { singles, clusters } = groupPoints(P.pools, Math.max(binOf(level, s), 2 * sz.pool + 2), Infinity);
    const poolByKey = new Map(d.pools.map((p) => [`p:${p.id}`, p]));
    for (const c of clusters) {
      const wet = c.items.filter((q) => poolByKey.get(q.key)?.wet === true).length;
      const r = Math.min(14, 4 + 2 * Math.log10(c.items.length + 1));
      ctx.beginPath();
      ctx.arc(c.x, c.y, r, 0, Math.PI * 2);
      const wetCluster = wet / c.items.length >= 0.5;
      if (wetCluster) { ctx.fillStyle = PAL.wet; ctx.fill(); }   // wet: solid (never see-through); dry: hollow, dashed
      ctx.strokeStyle = wetCluster ? PAL.outline : PAL.dryPool;
      ctx.lineWidth = 1;
      ctx.setLineDash(wetCluster ? [] : PATTERN.dash);
      ctx.stroke();
      ctx.setLineDash([]);
      if (r >= 8) {
        ctx.font = "bold 9px system-ui, sans-serif";
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillStyle = wetCluster ? PAL.outline : PAL.text;
        ctx.fillText(`x${c.items.length}`, c.x, c.y + 0.5);
        ctx.textAlign = "start";
        ctx.textBaseline = "alphabetic";
      }
    }
    for (const q of singles) {
      const p = poolByKey.get(q.key);
      if (p === undefined) continue;
      const [x, y] = pointIn(rect, s, b, p.cell, p.frac);
      const r = poolRadius(p.area_m2, level, ppm);
      drawPool(ctx, x, y, r, p);
      if (p.eggs + p.larvae + p.pupae > 0) {   // immatures: a white dot with a black contour, always a circle
        ctx.beginPath();
        // on the edge, not in the centre: a wet pool has no mark inside (the blood-fed female keeps her dot)
        ctx.arc(x + r * 0.72, y - r * 0.72, Math.max(3, r * 0.28), 0, Math.PI * 2);
        ctx.fillStyle = PAL.imm;
        ctx.fill();
        ctx.lineWidth = 1;
        ctx.strokeStyle = PAL.outline;
        ctx.stroke();
      }
    }
  }
  if (view.layers.has("swarms")) {
    for (const w of d.swarms) {
      const [x, y] = pointIn(rect, s, b, w.cell, w.frac);
      const r = Math.max(4, sz.mos * 1.6);
      ctx.beginPath();
      ctx.moveTo(x, y - r); ctx.lineTo(x + r, y); ctx.lineTo(x, y + r); ctx.lineTo(x - r, y); ctx.closePath();
      ctx.fillStyle = PAL.swarm;   // solid: a swarm site is not a faint mark
      ctx.fill();
      ctx.strokeStyle = PAL.outline;
      ctx.lineWidth = 2;
      ctx.stroke();
      // the zone of the swarm at its real size, where it is at least 2 px: the envelope of its males (solid-ish, thin)
      // and the zone of capture (dashed). Smaller than that they would be a dot: the diamond stands for the site.
      if (swarmR * ppm >= 2) {
        ctx.beginPath();
        ctx.arc(x, y, swarmR * ppm, 0, Math.PI * 2);
        ctx.strokeStyle = PAL.swarm;
        ctx.lineWidth = 1.2;
        ctx.stroke();
      }
      if (swarmC * ppm >= 2) {
        ctx.beginPath();
        ctx.arc(x, y, swarmC * ppm, 0, Math.PI * 2);
        ctx.strokeStyle = PAL.swarm;
        ctx.lineWidth = 1;
        ctx.setLineDash(PATTERN.dryDash);
        ctx.stroke();
        ctx.setLineDash([]);
      }
      if (level === "cell") {
        ctx.font = "11px system-ui, sans-serif";
        ctx.fillStyle = PAL.swarm;
        const label = `swarm ${w.occupancy} males`;
        const tw = ctx.measureText(label).width;
        const lx = x + r + 3 + tw > rect.x + rect.w ? x - r - 3 - tw : x + r + 3;   // never past the map's edge
        ctx.fillText(label, lx, y + 4);
      }
    }
  }

  // 3. interactions: flights to the destination (pool, swarm site), bites. Faint by default; strong when focused.
  if (view.layers.has("interactions")) {
    const flight = (x0: number, y0: number, x1: number, y1: number, strong: boolean): void => {
      ctx.beginPath();
      ctx.moveTo(x0, y0);
      ctx.lineTo(x1, y1);
      ctx.strokeStyle = strong ? PAL.flight : alpha(PAL.flight, 0.85);
      ctx.lineWidth = strong ? 2.4 : 1.8;
      ctx.setLineDash(PATTERN.flightDash);   // dashed: a flight is a line of its own, not a solid stroke
      ctx.stroke();
      ctx.setLineDash([]);
    };
    const poolAt = new Map(d.pools.map((p) => [p.id, p]));
    const swarmAt = new Map(d.swarms.map((w) => [w.id, w]));
    for (const m of d.mosquitoes) {
      const [x, y] = pointIn(rect, s, b, m.cell, m.frac);
      let t: [number, number] | undefined;
      if (m.destination_pool !== null && poolAt.has(m.destination_pool)) {
        const p = poolAt.get(m.destination_pool)!;
        t = pointIn(rect, s, b, p.cell, p.frac);
      } else if (m.swarm_site_id !== null && swarmAt.has(m.swarm_site_id)) {
        const w = swarmAt.get(m.swarm_site_id)!;
        t = pointIn(rect, s, b, w.cell, w.frac);
      }
      if (t !== undefined) flight(x, y, t[0], t[1], focusMos.has(m.id));
    }
    if (modality === "transmission") {
      for (const bt of d.bites) {
        const [x, y] = pointIn(rect, s, b, bt.cell, bt.frac);
        const strong = focusMos.has(bt.mosquito) || focusKey === `h:${bt.person}`;
        ctx.strokeStyle = strong ? PAL.bite : alpha(PAL.bite, 0.6);
        ctx.lineWidth = strong ? 1.6 : 0.8;
        const k = strong ? 4 : 2.5;
        ctx.beginPath();
        ctx.moveTo(x - k, y - k); ctx.lineTo(x + k, y + k); ctx.moveTo(x + k, y - k); ctx.lineTo(x - k, y + k);
        ctx.stroke();
      }
    }
  }

  // 4. people: a square with its SEIR letter (without transmission they are all S). Clusters count them.
  if (view.layers.has("people")) {
    const people = P.people.map((p, i) => ({ ...p, state: d.people[i]!.state }));
    const { singles, clusters } = groupPoints(people, binOf(level, s), Infinity);
    const half = personHalf(level, ppm);   // the floor in px (never smaller at any zoom), or the footprint when larger
    for (const p of singles) {
      const state = (p as { state: string }).state;
      drawPerson(ctx, p.x, p.y, half, state, level);
    }
    for (const c of clusters) drawCluster(ctx, c.x, c.y, c.items.length, PAL.cluster, "sq", level);
  }

  // 5. mosquitoes: females are discs (colour = state), males triangles, infectious ones a red outline, inseminated a dashed
  // ring. Crowded spots are clusters with the count (x37).
  if (view.layers.has("mosquitoes")) {
    // the focused mosquito is never in a cluster: it is drawn alone, with its halo
    const focusPt = P.mos.find((p) => p.key === focusKey);
    const { singles, clusters } = groupPoints(P.mos.filter((p) => p !== focusPt), binOf(level, s), Infinity);
    if (focusPt !== undefined) singles.push(focusPt);
    for (const p of singles) drawMosquito(ctx, p.x, p.y, p.m!, sz.mos, focusKey === p.key || focusMos.has(p.m!.id));
    for (const c of clusters) drawCluster(ctx, c.x, c.y, c.items.length, PAL.cluster, "disc", level);
  }

  // 6. the focused individual: a white ring just outside its own symbol (its size is not changed)
  if (focusKey !== null) {
    const pick = (pts: Point[], r: number) => {
      const hit = pts.find((p) => p.key === focusKey);
      return hit === undefined ? null : { x: hit.x, y: hit.y, r };
    };
    const halo = pick(P.mos, sz.mos + 3)
      ?? pick(P.people, personHalf(level, ppm) + 3)
      ?? pick(P.swarms, Math.max(4, sz.mos * 1.6) + 4)
      ?? (() => {
        const pool = d.pools.find((p) => `p:${p.id}` === focusKey);
        if (pool === undefined) return null;
        const [x, y] = pointIn(rect, s, b, pool.cell, pool.frac);
        return { x, y, r: poolRadius(pool.area_m2, level, ppm) + 3 };
      })();
    if (halo !== null) {
      ctx.beginPath();
      ctx.arc(halo.x, halo.y, halo.r, 0, Math.PI * 2);
      ctx.setLineDash(PATTERN.haloDash);
      ctx.strokeStyle = PAL.white;
      ctx.lineWidth = 1.5;
      ctx.stroke();
      ctx.setLineDash([]);
    }
  }
}

/**
 * One element the zoom draws in the one cell in view, in metres from the cell's north-west corner: the places and radii
 * the canvas uses (drawDetail), published by the page as a list (contract, section "Geometria del dibujo").
 */
export interface DrawnItem {
  kind: "pool" | "swarm" | "swarm-male" | "mosquito" | "person";
  id: number;
  xM: number; yM: number;
  rM?: number;         // a pool: its circle's radius as drawn (real metres); a swarm site: its radius, when drawn (2 px or more)
  captureM?: number;   // a swarm site: its zone of capture, when drawn
  areaM2?: number;     // a pool: its area in the record
  swarm?: number;      // a swarm male: the site it belongs to
  illustrative?: boolean; // a swarm male: its place is illustrative (scale.ts, swarmOffset)
  state?: string;      // a person: its SEIR state; a mosquito: its infection state
  occupancy?: number;  // a swarm site: its males
}

/**
 * The elements drawDetail draws in the one cell of the view, with their metres from the cell's north-west corner. It
 * reads the same points (pointsOf), the same radii (poolRadius, the swarm radii) and the same layers as drawDetail, so
 * what the list says is what the canvas draws. Every element is drawn alone: drawDetail's grouping has no clusters.
 */
export function drawnGeometry(rect: Rect, s: number, b: ViewBounds, d: Detail, view: DetailView, level: Level): DrawnItem[] {
  const P = pointsOf(rect, s, b, d, view);
  const ppm = s / (view.cellM ?? DEFAULT_CELL_M);
  const out: DrawnItem[] = [];
  const at = (x: number, y: number): { xM: number; yM: number } => ({ xM: (x - rect.x) / ppm, yM: (y - rect.y) / ppm });
  if (view.layers.has("pools")) {
    const poolById = new Map(d.pools.map((p) => [p.id, p]));
    for (const q of P.pools) {
      const p = poolById.get(Number(q.key.slice(2)));
      if (p === undefined) continue;
      out.push({ kind: "pool", id: p.id, ...at(q.x, q.y), rM: poolRadius(p.area_m2, level, ppm) / ppm, areaM2: p.area_m2 });
    }
  }
  if (view.layers.has("swarms")) {
    const swarmR = view.swarmRadiusM ?? SWARM_RADIUS_M;
    const swarmC = view.swarmCaptureM ?? SWARM_CAPTURE_M;
    d.swarms.forEach((w, i) => {
      const q = P.swarms[i]!;
      const item: DrawnItem = { kind: "swarm", id: w.id, ...at(q.x, q.y), occupancy: w.occupancy };
      if (swarmR * ppm >= 2) item.rM = swarmR;          // drawn at its real size only where it is 2 px or more
      if (swarmC * ppm >= 2) item.captureM = swarmC;
      out.push(item);
    });
  }
  const swarmIds = new Set(d.swarms.map((w) => w.id));
  if (view.layers.has("mosquitoes")) {
    for (const p of P.mos) {
      const m = p.m!;
      const inSwarm = m.sex === "male" && m.swarm_site_id !== null && swarmIds.has(m.swarm_site_id);
      if (inSwarm) out.push({ kind: "swarm-male", id: m.id, ...at(p.x, p.y), swarm: m.swarm_site_id!, illustrative: true });
      else out.push({ kind: "mosquito", id: m.id, ...at(p.x, p.y), state: m.infection_state });
    }
  }
  if (view.layers.has("people")) {
    P.people.forEach((p, i) => out.push({ kind: "person", id: d.people[i]!.id, ...at(p.x, p.y), state: d.people[i]!.state }));
  }
  return out;
}

/**
 * How a pool is drawn, from its two facts: always a circle; an urban pool (the engine's "urban" habitat) is hatched; a wet
 * pool is filled and a dry one hollow and dashed (the state is the fill, so it does not rest on the colour alone).
 */
export function poolMark(p: { habitat: string; wet: boolean }): { hatched: boolean; filled: boolean } {
  return { hatched: p.habitat === "urban", filled: p.wet };
}

function drawPool(ctx: Ctx, x: number, y: number, r: number, p: { habitat: string; wet: boolean }): void {
  const mark = poolMark(p);
  ctx.beginPath();
  ctx.arc(x, y, r, 0, Math.PI * 2);
  if (mark.filled) { ctx.fillStyle = PAL.wet; ctx.fill(); }
  // wet: a white contour (it tells it from a female disc of similar lightness); dry: long dashes, a thicker line
  ctx.lineWidth = mark.filled ? 1.2 : 1.6;
  ctx.strokeStyle = mark.filled ? PAL.white : PAL.dryPool;
  ctx.setLineDash(mark.filled ? [] : PATTERN.dryDash);
  ctx.stroke();
  ctx.setLineDash([]);
  // wet urban: thick solid stripes in black; dry urban: fine stripes in the dry colour (grey: the two never look alike)
  if (mark.hatched && mark.filled) hatchCircle(ctx, x, y, r, PAL.outline, PATTERN.hatchWetStep, PATTERN.hatchWetWidth);
  if (mark.hatched && !mark.filled) hatchCircle(ctx, x, y, r, PAL.dryPool, PATTERN.hatchDryStep, PATTERN.hatchDryWidth);
}

/** Diagonal stripes inside a circle, clipped to it: the mark of an urban pool (no DOM pattern needed). */
function hatchCircle(ctx: Ctx, x: number, y: number, r: number, colour: string, step: number, width: number): void {
  ctx.save();
  ctx.beginPath();
  ctx.arc(x, y, r, 0, Math.PI * 2);
  ctx.clip();
  ctx.strokeStyle = colour;
  ctx.lineWidth = width;
  ctx.beginPath();
  for (let c = -2 * r; c <= 2 * r; c += step) {
    ctx.moveTo(x + c - 2 * r, y - 2 * r);
    ctx.lineTo(x + c + 2 * r, y + 2 * r);
  }
  ctx.stroke();
  ctx.restore();
}

/**
 * A person: a square in the colour of its state, with a contour that tells the state apart without the colour: S plain,
 * E a thick black contour, I a white outer contour, R a white inner contour. At the cell level
 * the letter is written too, but the mark does not depend on it.
 */
/** The contour of a person's state: a mark that does not need the colour (the four differ). */
export type PersonMark = "plain" | "thick" | "outer-white" | "inner-white";
export function personMark(state: string): PersonMark {
  if (state === "exposed") return "thick";
  if (state === "infectious") return "outer-white";
  if (state === "recovered") return "inner-white";
  return "plain";
}

function drawPerson(ctx: Ctx, x: number, y: number, half: number, state: string, level: Level): void {
  ctx.fillStyle = STATE_COLOUR[state] ?? PAL.seirS;
  ctx.fillRect(x - half, y - half, 2 * half, 2 * half);
  const thick = level === "cell" ? 2.2 : 1.1;
  const mark = personMark(state);
  if (mark === "thick") {
    ctx.lineWidth = thick;
    ctx.strokeStyle = PAL.outline;
    ctx.strokeRect(x - half + thick / 2, y - half + thick / 2, 2 * half - thick, 2 * half - thick);
  } else if (mark === "outer-white") {
    ctx.lineWidth = 1.4;
    ctx.strokeStyle = PAL.white;
    ctx.strokeRect(x - half - 1.2, y - half - 1.2, 2 * half + 2.4, 2 * half + 2.4);
    ctx.lineWidth = 1;
    ctx.strokeStyle = PAL.outline;
    ctx.strokeRect(x - half, y - half, 2 * half, 2 * half);
  } else if (mark === "inner-white") {
    ctx.lineWidth = 1;
    ctx.strokeStyle = PAL.outline;
    ctx.strokeRect(x - half, y - half, 2 * half, 2 * half);
    ctx.lineWidth = 2.2;
    ctx.strokeStyle = PAL.white;
    ctx.strokeRect(x - half + 2, y - half + 2, 2 * half - 4, 2 * half - 4);
  } else {
    ctx.lineWidth = 1;
    ctx.strokeStyle = PAL.outline;
    ctx.strokeRect(x - half, y - half, 2 * half, 2 * half);
  }
  if (level === "cell") {
    ctx.font = "bold 10px system-ui, sans-serif";   // 10 px: the letter reads at the cell's size, not only with the mark
    ctx.fillStyle = PAL.outline;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(STATE_LETTER[state] ?? "S", x, y + 0.5);
    ctx.textAlign = "start";
    ctx.textBaseline = "alphabetic";
  }
}

/** A cluster: one shape with its count when it is large enough to hold the figure; a dot otherwise. */
function drawCluster(ctx: Ctx, x: number, y: number, n: number, colour: string, shape: "disc" | "sq", level: Level): void {
  // big enough for its figure: a count is printed on every cluster, so that "x37" reads at a glance
  const r = Math.min(11, 5.5 + 2 * Math.log10(n + 1));
  ctx.beginPath();
  if (shape === "disc") ctx.arc(x, y, r, 0, Math.PI * 2);
  else ctx.rect(x - r, y - r, 2 * r, 2 * r);
  ctx.globalAlpha = 0.6;
  ctx.fillStyle = colour;
  ctx.fill();
  ctx.globalAlpha = 1;
  ctx.lineWidth = 0.6;
  ctx.strokeStyle = PAL.outline;
  ctx.stroke();
  ctx.font = `bold ${r >= 8 ? 9 : 8}px system-ui, sans-serif`;
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.lineWidth = 2.5;
  ctx.strokeStyle = alpha(PAL.outline, 0.8);
  ctx.strokeText(`x${n}`, x, y + 0.5);
  ctx.fillStyle = PAL.white;
  ctx.fillText(`x${n}`, x, y + 0.5);
  ctx.textAlign = "start";
  ctx.textBaseline = "alphabetic";
}

/** The group of a female by her gonotrophic state: host seeking (plain disc), blood-fed (dot), gravid (double ring). */
export type FemaleGroup = "host" | "blood" | "gravid";
export function femaleGroup(state: string): FemaleGroup {
  if (["oviposition_seeking", "ovipositing", "gravid"].includes(state)) return "gravid";
  if (["fed", "resting", "egg_maturing", "blood_fed"].includes(state)) return "blood";
  return "host";
}

/** The colour of a female by her group (the colour and the mark tell the three groups apart). */
export function femaleColor(state: string): string {
  const g = femaleGroup(state);
  return g === "gravid" ? PAL.gravid : g === "blood" ? PAL.bloodFed : PAL.hostSeek;
}

function drawMosquito(ctx: Ctx, x: number, y: number, m: DetailMosquito, r: number, focused: boolean): void {
  const infectious = m.infection_state === "infeccioso";
  ctx.beginPath();
  if (m.sex === "female") {
    ctx.arc(x, y, r, 0, Math.PI * 2);
    ctx.fillStyle = femaleColor(m.gonotrophic_state);
    ctx.fill();
  } else {
    // a male: an upward triangle, the shape that says "male" without the colour
    ctx.moveTo(x, y - r * 1.2); ctx.lineTo(x + r, y + r * 0.8); ctx.lineTo(x - r, y + r * 0.8); ctx.closePath();
    ctx.fillStyle = PAL.male;
    ctx.fill();
  }
  // the contour: black on a female; a male is black too, so its contour is white (it must show on the dark map)
  // a host-seeking female has a thick black contour (it is told from the yellow and the orange of the family)
  const host = m.sex === "female" && femaleGroup(m.gonotrophic_state) === "host";
  ctx.lineWidth = m.sex === "female" ? (host ? 2.2 : 1) : 1.2;
  ctx.strokeStyle = m.sex === "female" ? PAL.outline : PAL.white;
  ctx.stroke();
  if (m.sex === "female") {
    // the mark of the group, inside the disc: blood-fed a black dot; gravid an inner double ring
    const g = femaleGroup(m.gonotrophic_state);
    ctx.beginPath();
    if (g === "blood") {
      ctx.arc(x, y, r * 0.35, 0, Math.PI * 2);
      ctx.fillStyle = PAL.outline;
      ctx.fill();
    } else if (g === "gravid") {
      ctx.arc(x, y, r * 0.62, 0, Math.PI * 2);
      ctx.strokeStyle = PAL.outline;
      ctx.lineWidth = 1;
      ctx.stroke();
      ctx.beginPath();
      ctx.arc(x, y, r * 0.3, 0, Math.PI * 2);
      ctx.strokeStyle = PAL.white;
      ctx.lineWidth = 0.9;
      ctx.stroke();
      // a light halo: the gravid disc is the darkest of the females, so it keeps a light edge outside
      ctx.beginPath();
      ctx.arc(x, y, r + 2.6, 0, Math.PI * 2);
      ctx.strokeStyle = PAL.white;
      ctx.lineWidth = 1.4;
      ctx.stroke();
    }
  }
  if (infectious) {
    // a thick white band with a black line inside it: a ring of its own (the halo of the focus is dashed, not thick)
    ctx.beginPath();
    ctx.arc(x, y, r + 3.4, 0, Math.PI * 2);
    ctx.strokeStyle = PAL.infectious;
    ctx.lineWidth = 4;
    ctx.stroke();
    ctx.beginPath();
    ctx.arc(x, y, r + 1.5, 0, Math.PI * 2);
    ctx.strokeStyle = PAL.outline;
    ctx.lineWidth = 0.9;
    ctx.stroke();
  }
  if (m.sex === "female" && m.inseminated === true) {
    // inseminated: a ring of fine dots and a white centre dot (not the long dashes of a dry pool)
    ctx.save();
    ctx.setLineDash(PATTERN.inseminatedDash);
    ctx.beginPath();
    ctx.arc(x, y, r + 4.5, 0, Math.PI * 2);
    ctx.strokeStyle = PAL.white;
    ctx.lineWidth = 1.2;
    ctx.stroke();
    ctx.restore();
    ctx.beginPath();
    ctx.arc(x, y, Math.max(1, r * 0.22), 0, Math.PI * 2);
    ctx.fillStyle = PAL.white;
    ctx.fill();
  }
  if (focused) {
    // the focus: a dashed white ring (the infectious ring is a thick band, so the two never look alike)
    ctx.save();
    ctx.setLineDash(PATTERN.haloDash);
    ctx.beginPath();
    ctx.arc(x, y, r + 7, 0, Math.PI * 2);
    ctx.strokeStyle = PAL.white;
    ctx.lineWidth = 1.4;
    ctx.stroke();
    ctx.restore();
  }
}

/** The individual under a point of the canvas (CSS px), or the cluster there: what the tooltip says. */
export interface Hit { key: string | null; lines: string[] }

export function hitDetail(rect: Rect, s: number, b: ViewBounds, d: Detail, level: Level, view: DetailView,
  px: number, py: number): Hit | null {
  const sz = sizes(level, s);
  const P = pointsOf(rect, s, b, d, view);
  const ppm = s / (view.cellM ?? DEFAULT_CELL_M);
  // the nearest point whose own radius (`radiusOf`, as drawn) reaches the pointer; a point with no radius takes `r`
  const near = (pts: Point[], r: number, radiusOf: (p: Point) => number = () => r): Point | null => {
    let best: Point | null = null, bd = Infinity;
    for (const p of pts) {
      const reach = radiusOf(p);
      const dd = (p.x - px) ** 2 + (p.y - py) ** 2;
      if (dd <= reach * reach && dd < bd) { bd = dd; best = p; }
    }
    return best;
  };
  const cell = (c: [number, number]): string => `row ${c[0]}, col ${c[1]}`;
  if (view.layers.has("mosquitoes")) {
    const mh = near(P.mos, sz.mos + 4);
    if (mh?.m !== undefined) {
      const m = mh.m;
      return { key: mh.key, lines: [
        `${m.sex === "female" ? "Female" : "Male"} ${m.id} · ${m.age_days} days old`,
        `${m.gonotrophic_state.replace(/_/g, " ")} · ${m.infection_state}` +
          (m.sex === "female" && m.inseminated === true ? " · inseminated" : ""),
        m.swarm_site_id !== null ? `in swarm ${m.swarm_site_id}` : m.destination_pool !== null ? `flying to pool ${m.destination_pool}` : "",
        cell(m.cell),
      ].filter((l) => l !== "") };
    }
  }
  if (view.layers.has("people") && d.people.length > 0) {
    const ph = near(P.people, 0, () => personHalf(level, ppm) + 4);
    if (ph !== null) {
      const p = d.people.find((q) => `h:${q.id}` === ph.key)!;
      return { key: ph.key, lines: [`Person ${p.id} · ${p.state}`, cell(p.cell)] };
    }
  }
  if (view.layers.has("pools")) {
    const areaOf = new Map(d.pools.map((q) => [`p:${q.id}`, q.area_m2]));
    const ph = near(P.pools, 0, (p) => poolRadius(areaOf.get(p.key) ?? 0, level, ppm) + 4);
    if (ph !== null) {
      const p = d.pools.find((q) => `p:${q.id}` === ph.key)!;
      return { key: ph.key, lines: [
        `Pool ${p.id} · ${p.wet ? "wet" : "dry"} · ${p.habitat} · ${Math.round(p.area_m2)} m²`,
        `eggs ${p.eggs} · larvae ${p.larvae} · pupae ${p.pupae}`, cell(p.cell),
      ] };
    }
  }
  if (view.layers.has("swarms")) {
    const sh = near(P.swarms, Math.max(6, sz.mos * 2));
    if (sh !== null) {
      const w = d.swarms.find((q) => `s:${q.id}` === sh.key)!;
      return { key: sh.key, lines: [`Swarm site ${w.id} · ${w.occupancy} males of ${w.capacity}`, cell(w.cell)] };
    }
  }
  // a crowded spot: say how many are there, without choosing one
  if (view.layers.has("mosquitoes")) {
    const near2 = P.mos.filter((p) => Math.hypot(p.x - px, p.y - py) <= 14);
    if (near2.length >= 4) {
      const f = near2.filter((p) => p.m?.sex === "female").length;
      return { key: null, lines: [`${near2.length} mosquitoes here (${f} female, ${near2.length - f} male)`,
        "zoom in to tell them apart"] };
    }
  }
  return null;
}

// ---------------------------------------------------------------------------------------------
// Panels: the series of the GIF, on a canvas strip under the maps. Every line ends with its current value; a pointer
// over a panel draws a guide at its day and a tooltip with the exact value of each series that day (panelTip).

type Kind = "line" | "bar";
interface Ser {
  name: string; color: string; kind: Kind; values: (number | null)[];
  fmt: (v: number) => string; unit: (v: number) => number;     // unit: value in [0, 1] on the panel's axis
  dash?: readonly number[];   // a line drawn dashed: the second cue, besides the colour (the key shows the dashes too)
}
interface PanelBox { title: string; r: Rect; start: number; n: number; series: Ser[] }

let laidOut: { panels: PanelBox[]; plots: Rect[]; history: readonly Summary[] } | null = null;

const fmtInt = (v: number): string => Math.round(v).toLocaleString("en-US");
const fmt1 = (v: number): string => v.toFixed(1);
const logUnit = (top: number) => (v: number): number => Math.min(1, Math.log10(Math.max(v, 1)) / top);

/** The x of day index `i` on a panel's plot (the plot has the panel's own days from `start`). */
function xOf(p: PanelBox, plot: Rect, i: number): number {
  const k = i - p.start;
  return p.n <= 1 ? plot.x + plot.w / 2 : plot.x + 6 + (k / (p.n - 1)) * (plot.w - 12);
}

function drawPanel(ctx: Ctx, p: PanelBox, plot: Rect, hover: number | null): void {
  ctx.fillStyle = PAL.panel;
  ctx.fillRect(p.r.x, p.r.y, p.r.w, p.r.h);
  ctx.strokeStyle = PAL.panelBorder;
  ctx.lineWidth = 1;
  ctx.strokeRect(p.r.x + 0.5, p.r.y + 0.5, p.r.w - 1, p.r.h - 1);
  ctx.fillStyle = PAL.text;
  ctx.font = "600 13px system-ui, sans-serif";
  ctx.fillText(p.title, p.r.x + 10, p.r.y + 18);
  // the key: each series by its colour and name
  let kx = p.r.x + 10;
  ctx.font = "12px system-ui, sans-serif";
  for (const sr of p.series) {
    ctx.fillStyle = sr.color;
    if (sr.dash) {   // a dashed line: its key is a dashed stroke
      ctx.strokeStyle = sr.color;
      ctx.lineWidth = 2;
      ctx.setLineDash([...sr.dash]);
      ctx.beginPath();
      ctx.moveTo(kx, p.r.y + 33);
      ctx.lineTo(kx + 10, p.r.y + 33);
      ctx.stroke();
      ctx.setLineDash([]);
    } else {
      ctx.fillRect(kx, p.r.y + 28, 10, 10);
    }
    ctx.fillStyle = PAL.dim;
    ctx.fillText(sr.name, kx + 14, p.r.y + 37);
    kx += 14 + ctx.measureText(sr.name).width + 14;
  }
  if (p.n === 0 || p.series.every((s) => s.values.every((v) => v === null))) {
    ctx.fillStyle = PAL.dim;
    ctx.font = "12px system-ui, sans-serif";
    ctx.fillText("no completed day yet", p.r.x + 10, p.r.y + p.r.h / 2 + 10);
    return;
  }
  // bars first, then the lines, then the end values and the guide of the hovered day
  for (const sr of p.series.filter((s) => s.kind === "bar")) {
    const bw = Math.max(1, (plot.w - 12) / Math.max(p.n, 1) - 1);
    ctx.fillStyle = sr.color;
    sr.values.forEach((v, k) => {
      if (v === null) return;
      const x = xOf(p, plot, p.start + k) - bw / 2;
      const bh = Math.max(0, sr.unit(v)) * (plot.h - 8);
      ctx.fillRect(x, plot.y + plot.h - 4 - bh, bw, bh);
    });
  }
  const pointAt = (sr: Ser, k: number): [number, number] | null => {
    const v = sr.values[k];
    if (v === null || v === undefined) return null;
    return [xOf(p, plot, p.start + k), plot.y + plot.h - 4 - sr.unit(v) * (plot.h - 8)];
  };
  const ends: { text: string; color: string; x: number; y: number }[] = [];
  for (const sr of p.series.filter((s) => s.kind === "line")) {
    ctx.strokeStyle = sr.color;
    ctx.lineWidth = 2;
    ctx.lineJoin = "round";
    ctx.setLineDash(sr.dash ? [...sr.dash] : []);
    ctx.beginPath();
    let open = false;
    sr.values.forEach((_, k) => {
      const pt = pointAt(sr, k);
      if (pt === null) { open = false; return; }
      if (open) ctx.lineTo(pt[0], pt[1]); else ctx.moveTo(pt[0], pt[1]);
      open = true;
    });
    ctx.stroke();
    ctx.setLineDash([]);
    // the current value, at the end of the line, in its colour
    const last = sr.values.map((v, k) => (v === null ? -1 : k)).filter((k) => k >= 0).pop();
    if (last !== undefined) {
      const pt = pointAt(sr, last)!;
      ends.push({ text: sr.fmt(sr.values[last]!), color: sr.color, x: pt[0], y: pt[1] });
    }
  }
  // the end values, pushed apart so that two close lines keep both numbers readable: a 13 px step, kept inside the plot
  // (pushed down first, then up from the bottom when the stack reaches the foot)
  const STEP = 13;
  ends.sort((a, b) => a.y - b.y);
  for (let k = 1; k < ends.length; k++) ends[k]!.y = Math.max(ends[k]!.y, ends[k - 1]!.y + STEP);
  const foot = plot.y + plot.h;
  if (ends.length > 0 && ends[ends.length - 1]!.y > foot) ends[ends.length - 1]!.y = foot;
  for (let k = ends.length - 2; k >= 0; k--) ends[k]!.y = Math.min(ends[k]!.y, ends[k + 1]!.y - STEP);
  ctx.font = "bold 11px system-ui, sans-serif";
  ctx.lineJoin = "round";
  for (const e of ends) {
    const tw = ctx.measureText(e.text).width;
    const tx = Math.min(e.x + 5, p.r.x + p.r.w - tw - 6);
    const ty = e.y + 4;
    // a halo in the panel colour: the figure stays readable where a line crosses it
    ctx.strokeStyle = PAL.panel;
    ctx.lineWidth = 3;
    ctx.strokeText(e.text, tx, ty);
    ctx.fillStyle = e.color;
    ctx.fillText(e.text, tx, ty);
  }
  for (const sr of p.series.filter((s) => s.kind === "bar")) {
    const last = sr.values.map((v, k) => (v === null ? -1 : k)).filter((k) => k >= 0).pop();
    if (last === undefined) continue;
    const v = sr.values[last]!;
    ctx.font = "bold 11px system-ui, sans-serif";
    ctx.fillStyle = sr.color;
    const tw = ctx.measureText(sr.fmt(v)).width;
    ctx.fillText(sr.fmt(v), Math.min(xOf(p, plot, p.start + last) + 4, p.r.x + p.r.w - tw - 6), plot.y + 10);
  }
  if (hover !== null && hover >= p.start && hover < p.start + p.n) {
    const gx = xOf(p, plot, hover);
    ctx.strokeStyle = alpha(PAL.white, 0.45);
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(gx + 0.5, plot.y);
    ctx.lineTo(gx + 0.5, plot.y + plot.h);
    ctx.stroke();
    for (const sr of p.series.filter((s) => s.kind === "line")) {
      const pt = pointAt(sr, hover - p.start);
      if (pt === null) continue;
      ctx.beginPath();
      ctx.arc(pt[0], pt[1], 3.5, 0, Math.PI * 2);
      ctx.fillStyle = sr.color;
      ctx.fill();
      ctx.strokeStyle = PAL.outline;
      ctx.lineWidth = 1;
      ctx.stroke();
    }
  }
}

/**
 * The series of the bites panel. With the split (every day carries bites_human and bites_animal) the bites on people
 * and on animals are two lines on one axis from zero, the animal one dashed. A recording made before the split has the
 * total only: one bar, as before.
 */
export function bitesSeries(tx: readonly (Transmission | null)[]): Ser[] {
  const split = tx.every((t) => t === null || (t.bites_human !== undefined && t.bites_animal !== undefined));
  if (split) {
    const human = tx.map((t) => t?.bites_human ?? null), animal = tx.map((t) => t?.bites_animal ?? null);
    const top = Math.max(1, ...human.map((v) => v ?? 0), ...animal.map((v) => v ?? 0));
    const unit = (v: number): number => v / top;
    return [
      { name: "human bites", color: PAL.bitesHuman, kind: "line", values: human, fmt: fmtInt, unit },
      { name: "animal bites", color: PAL.bitesAnimal, kind: "line", values: animal, fmt: fmtInt, unit, dash: PATTERN.animalBitesDash },
    ];
  }
  return [{
    name: "bites", color: SERIES_SCENE.bites, kind: "bar", values: tx.map((t) => t?.bites ?? null), fmt: fmtInt,
    unit: (v) => v / Math.max(1, ...tx.map((t) => t?.bites ?? 0)),
  }];
}

/** The panels for a history: base (population, weather) or transmission (SEIR, bites, infectious females). */
export function buildPanels(history: readonly Summary[], modality: Modality, w: number, h: number): PanelBox[] {
  const n = history.length;
  const gap = 8;
  if (modality === "transmission") {
    const pw = (w - 2 * gap) / 3;
    const tx = history.map((t) => t.transmission);
    const top = Math.max(1, Math.ceil(Math.log10(Math.max(1, ...tx.flatMap((t) => (t ? [t.human_s, t.human_e, t.human_i, t.human_r] : [])), 1))));
    return [
      { title: "Human SEIR", r: { x: 0, y: 0, w: pw, h }, start: 0, n, series: [
        { name: "S", color: PAL.seirS, kind: "line", values: tx.map((t) => t?.human_s ?? null), fmt: fmtInt, unit: logUnit(top) },
        { name: "E", color: PAL.seirE, kind: "line", values: tx.map((t) => t?.human_e ?? null), fmt: fmtInt, unit: logUnit(top) },
        { name: "I", color: PAL.seirI, kind: "line", values: tx.map((t) => t?.human_i ?? null), fmt: fmtInt, unit: logUnit(top) },
        { name: "R", color: PAL.seirR, kind: "line", values: tx.map((t) => t?.human_r ?? null), fmt: fmtInt, unit: logUnit(top) },
      ] },
      { title: "Bites per day", r: { x: pw + gap, y: 0, w: pw, h }, start: 0, n, series: bitesSeries(tx) },
      { title: "Infectious females", r: { x: 2 * (pw + gap), y: 0, w: pw, h }, start: 0, n, series: [
        { name: "infectious females", color: PAL.infectious, kind: "line", values: tx.map((t) => t?.vector_i ?? null), fmt: fmtInt,
          unit: (v) => v / Math.max(1, ...tx.map((t) => t?.vector_i ?? 0)) },
      ] },
    ];
  }
  const pw = (w - gap) * 0.6;
  const adults = history.map((h2) => h2.females + h2.males);
  const top = Math.max(1, Math.ceil(Math.log10(Math.max(1, ...adults, ...history.flatMap((h2) => [h2.eggs, h2.larvae, h2.pupae])))));
  const days = history.slice(-90);
  const start = n - days.length;
  const rainMax = Math.max(1, ...days.map((h2) => h2.rain_mm ?? 0));
  const tv = days.map((h2) => h2.temperature_c).filter((v): v is number => v !== null);
  const lo = tv.length ? Math.min(...tv) : 0, hi = tv.length ? Math.max(...tv) : 1, span = Math.max(hi - lo, 1);
  return [
    { title: "Population", r: { x: 0, y: 0, w: pw, h }, start: 0, n, series: [
      { name: "adults", color: PAL.adult, kind: "line", values: adults, fmt: fmtInt, unit: logUnit(top) },
      { name: "eggs", color: PAL.egg, kind: "line", values: history.map((h2) => h2.eggs), fmt: fmtInt, unit: logUnit(top) },
      { name: "larvae", color: PAL.larva, kind: "line", values: history.map((h2) => h2.larvae), fmt: fmtInt, unit: logUnit(top) },
      { name: "pupae", color: PAL.pupa, kind: "line", values: history.map((h2) => h2.pupae), fmt: fmtInt, unit: logUnit(top) },
    ] },
    { title: "Weather, last 90 days", r: { x: pw + gap, y: 0, w: w - pw - gap, h }, start, n: days.length, series: [
      { name: "rain", color: PAL.rain, kind: "bar", values: days.map((h2) => h2.rain_mm), fmt: (v) => `${fmt1(v)} mm`, unit: (v) => v / rainMax },
      { name: "temperature", color: PAL.temp, kind: "line", values: days.map((h2) => h2.temperature_c),
        fmt: (v) => `${fmt1(v)} °C`, unit: (v) => (v - lo) / span },
    ] },
  ];
}

/** The plot area of a panel (below its title and key). */
const plotOf = (p: PanelBox): Rect => ({ x: p.r.x, y: p.r.y + 46, w: p.r.w, h: p.r.h - 46 });

/**
 * The strip of panels under the maps. `hover` is the day index of the pointer (history index), or null. The layout is
 * kept for panelTip.
 */
export function drawPanels(ctx: Ctx, w: number, h: number, history: readonly Summary[], modality: Modality,
  hover: number | null = null): void {
  clear(ctx, w, h);
  const panels = buildPanels(history, modality, w, h);
  laidOut = { panels, plots: panels.map(plotOf), history };
  panels.forEach((p, k) => drawPanel(ctx, p, laidOut!.plots[k]!, hover));
}

/** The day under a pointer x (canvas px) and the exact values of that day, or null when no day is there. */
export function panelTip(px: number): { index: number; lines: string[] } | null {
  if (laidOut === null || laidOut.history.length === 0) return null;
  const k = laidOut.plots.findIndex((pl) => px >= pl.x && px <= pl.x + pl.w);
  if (k < 0) return null;
  const p = laidOut.panels[k]!;
  if (p.n === 0) return null;
  const plot = laidOut.plots[k]!;
  const f = p.n <= 1 ? 0 : Math.round(((px - plot.x - 6) / (plot.w - 12)) * (p.n - 1));
  const index = p.start + Math.min(p.n - 1, Math.max(0, f));
  const lines = [`day ${laidOut.history[index]?.day ?? index + 1}`];
  for (const pan of laidOut.panels) {
    for (const sr of pan.series) {
      const v = sr.values[index - pan.start];
      if (v === null || v === undefined) continue;
      lines.push(`${sr.name}: ${sr.fmt(v)}`);
    }
  }
  return { index, lines };
}

/** The colour ramp of the density legend (CSS gradient stops) and its decade ticks. */
export function densityRamp(steps = 7): string[] {
  return Array.from({ length: steps }, (_, i) => rampColor(i / (steps - 1)));
}

/** The note of a sampled view: how many of each kind are drawn (the engine lists at most the limit of each kind). */
export function sampleNote(d: Detail): string | null {
  const parts: string[] = [];
  const kinds: [string, number, number][] = [
    ["mosquitoes", d.mosquitoes.length, d.mosquitoes_total], ["people", d.people.length, d.people_total],
    ["pools", d.pools.length, d.pools_total], ["bites", d.bites.length, d.bites_total],
  ];
  for (const [name, shown, total] of kinds) {
    if (total > shown) parts.push(`${name} ${shown.toLocaleString("en-US")} of ${total.toLocaleString("en-US")}`);
  }
  return parts.length === 0 ? null : `Showing ${parts.join(", ")}.`;
}

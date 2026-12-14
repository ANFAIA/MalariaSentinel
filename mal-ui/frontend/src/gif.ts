// The look of the GIF of `malariasim abm --gif` (mal-core/src/mal_core/abm/src/viz.cpp and viz_tx.cpp), drawn on a
// <canvas> in the live page. Pure parts first (palette, scales, layout: unit-tested with Node), then the drawing, which
// takes a 2D context and nothing else from the DOM. No external library and no CDN.
//
// The rules copied from the GIF: adults per km2 on a FIXED log scale (1 to 1 000 000 per km2, viridis); the breeding
// water as a second map of the same extent (share of wet pools per cell, cells with immatures marked); the weather
// strip (rain bars, temperature line); the population curves on a log axis; in the transmission view the human SEIR,
// the bites of the day and the infectious females. Individuals are drawn when the view holds few cells (see zoomLevel).

import type { Detail, DetailMosquito, DetailPool, Layers, MapCell, Summary } from "./backend.ts";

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
// Palette (the GIF's tokens, viz.cpp / viz_common.cpp / viz_tx.cpp)

export const PAL = {
  bg: "#0d0f13",
  panel: "#171a20",
  panelBorder: "#303642",
  text: "#e4e7ee",
  dim: "#949ba8",
  land: "#3a3e46",
  grid: "rgba(46, 49, 58, 0.9)",
  cellLine: "rgba(72, 77, 87, 0.8)",
  sandDry: "#dec48c",
  wet: "#1e78d2",
  imm: "#ff9628",
  adult: "#ffd680",
  egg: "#ffaa28",
  larva: "#3cc878",
  pupa: "#e650b4",
  rain: "rgba(70, 130, 220, 0.75)",
  temp: "#ff785a",
  hostSeek: "#ffbe3c",
  bloodFed: "#be6ef0",
  gravid: "#ff3ca0",
  infectious: "#ff2828",
  male: "#e2dccd",
  outline: "#0a0a0c",
  seirS: "#7896c8",
  seirE: "#ebb43c",
  seirI: "#dc3c3c",
  seirR: "#5abe78",
  biteHuman: "#ffd25a",
  biteAnimal: "#a0c85a",
  incidence: "#ff9650",
} as const;

// Viridis (colour-blind safe), five stops, as in viz.cpp.
const VIRIDIS: [number, number, number][] = [
  [68, 1, 84], [59, 82, 139], [33, 145, 140], [94, 201, 98], [253, 231, 37],
];

const mix = (a: readonly number[], b: readonly number[], t: number): string => {
  const c = a.map((v, i) => Math.round(v + (b[i]! - v) * t));
  return `rgb(${c[0]}, ${c[1]}, ${c[2]})`;
};

export function viridis(t: number): string {
  const x = Math.min(1, Math.max(0, t)) * 4;
  const i = Math.min(3, Math.floor(x));
  return mix(VIRIDIS[i]!, VIRIDIS[i + 1]!, x - i);
}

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
  return viridis(densityT(adults / cellKm2));
}

/** The colour of a share of wet pools: dry pools are pale sand, wet pools a strong blue (the GIF's two states). */
export function wetColor(share: number): string {
  return mix([222, 196, 140], [30, 120, 210], Math.min(1, Math.max(0, share)));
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
  const nc = b.c1 - b.c0 + 1, nr = b.r1 - b.r0 + 1;
  if (s >= 4) {
    ctx.beginPath();
    for (let i = 0; i <= nc; i++) { const x = Math.round(rect.x + i * s) + 0.5; ctx.moveTo(x, rect.y); ctx.lineTo(x, rect.y + rect.h); }
    for (let j = 0; j <= nr; j++) { const y = Math.round(rect.y + j * s) + 0.5; ctx.moveTo(rect.x, y); ctx.lineTo(rect.x + rect.w, y); }
    ctx.stroke();
  }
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

/** The breeding-water map of the base view: share of wet pools per cell; a dot where the cell holds immatures. */
export function drawWater(ctx: Ctx, rect: Rect, s: number, b: ViewBounds, layers: Layers | null, w: number, h: number): void {
  clear(ctx, w, h);
  basemap(ctx, rect, s, b);
  for (const [row, col, pools, wet, imm] of layers?.pools ?? []) {
    if (row < b.r0 || row > b.r1 || col < b.c0 || col > b.c1 || pools <= 0) continue;
    const x = rect.x + (col - b.c0) * s, y = rect.y + (row - b.r0) * s;
    // a stacked bar: sand for the dry share, blue for the wet share (the bar's length is the share, not a grey blend)
    ctx.fillStyle = PAL.sandDry;
    ctx.fillRect(x, y, s, s);
    ctx.fillStyle = PAL.wet;
    ctx.fillRect(x, y, s * (wet / pools), s);
    if (imm > 0 && s >= 5) {
      ctx.fillStyle = PAL.imm;
      ctx.beginPath();
      ctx.arc(x + s / 2, y + s / 2, Math.max(1.5, Math.min(s / 5, 4)), 0, Math.PI * 2);
      ctx.fill();
    }
  }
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
    ctx.fillStyle = mix([58, 62, 70], [214, 48, 48], Math.min(1, sI / n * 4));
    ctx.fillRect(x, y, s, s);
    if (sE > 0) {
      ctx.fillStyle = `rgba(235, 180, 60, ${Math.min(0.85, 0.25 + (sE / n) * 3).toFixed(2)})`;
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

/** What the zoom draws: the shown layers, and the individual in focus (hovered or selected), as a key. */
export interface DetailView { layers: ReadonlySet<Layer>; focus: string | null }

/** The key of an individual: "m:<id>" mosquito, "p:<id>" pool, "s:<id>" swarm site, "h:<id>" person. */
type Point = { key: string; x: number; y: number; m?: DetailMosquito };

const SHAPE_R = { cell: { pool: 7, mos: 4.2, person: 3.6 }, cells: { pool: 3, mos: 2.4, person: 1.8 } };

function sizes(level: Level, s: number) {
  const base = level === "cell" ? SHAPE_R.cell : SHAPE_R.cells;
  const k = level === "cell" ? Math.min(1.3, Math.max(0.8, s / 170)) : 1;
  return { pool: base.pool * k, mos: base.mos * k, person: base.person * k };
}

/** The radius of a pool in px, by its area: 1 m2 is the minimum that shows, 100 m2 and more the largest. */
export function poolRadius(areaM2: number, level: Level): number {
  const a = Math.sqrt(Math.max(areaM2, 0));
  return level === "cell" ? Math.min(10, Math.max(4, 0.9 * a + 2.5)) : Math.min(5, Math.max(2.5, 0.5 * a + 1.8));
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

/** Points of the view in canvas px, per kind (mosquitoes, pools, swarm sites, people). */
function pointsOf(rect: Rect, s: number, b: ViewBounds, d: Detail): {
  mos: Point[]; pools: Point[]; swarms: Point[]; people: Point[];
} {
  const at = (cell: [number, number], frac: [number, number]): [number, number] => pointIn(rect, s, b, cell, frac);
  const mos = d.mosquitoes.map((m) => { const [x, y] = at(m.cell, m.frac); return { key: `m:${m.id}`, x, y, m }; });
  const pools = d.pools.map((p) => { const [x, y] = at(p.cell, p.frac); return { key: `p:${p.id}`, x, y }; });
  const swarms = d.swarms.map((w) => { const [x, y] = at(w.cell, w.frac); return { key: `s:${w.id}`, x, y }; });
  const people = d.people.map((p) => { const [x, y] = at(p.cell, p.frac); return { key: `h:${p.id}`, x, y }; });
  return { mos, pools, swarms, people };
}

const STATE_COLOUR: Record<string, string> = { susceptible: PAL.seirS, exposed: PAL.seirE, infectious: PAL.seirI, recovered: PAL.seirR };
export const STATE_LETTER: Record<string, string> = { susceptible: "S", exposed: "E", infectious: "I", recovered: "R" };

/** The cell grid with the coordinates of each cell (row, column), faint: the frame the individuals sit in. */
function cellFrame(ctx: Ctx, rect: Rect, s: number, b: ViewBounds, level: Level): void {
  const nc = b.c1 - b.c0 + 1, nr = b.r1 - b.r0 + 1;
  ctx.strokeStyle = "rgba(160, 170, 185, 0.22)";
  ctx.lineWidth = 1;
  ctx.beginPath();
  for (let i = 0; i <= nc; i++) { const x = Math.round(rect.x + i * s) + 0.5; ctx.moveTo(x, rect.y); ctx.lineTo(x, rect.y + rect.h); }
  for (let j = 0; j <= nr; j++) { const y = Math.round(rect.y + j * s) + 0.5; ctx.moveTo(rect.x, y); ctx.lineTo(rect.x + rect.w, y); }
  ctx.stroke();
  ctx.font = `${level === "cell" ? 12 : 10}px system-ui, sans-serif`;
  ctx.textBaseline = "top";
  ctx.lineWidth = 3;
  ctx.strokeStyle = "rgba(13, 15, 19, 0.85)";
  ctx.fillStyle = "rgba(236, 240, 246, 0.95)";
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
  const P = pointsOf(rect, s, b, d);
  const focusKey = view.focus;
  // the focused mosquito, or the mosquitoes that relate to a focused pool, swarm site or bite
  const focusMos = new Set<number>();
  if (focusKey?.startsWith("m:")) focusMos.add(Number(focusKey.slice(2)));
  if (focusKey?.startsWith("p:")) for (const m of d.mosquitoes) if (m.destination_pool === Number(focusKey.slice(2))) focusMos.add(m.id);
  if (focusKey?.startsWith("s:")) for (const m of d.mosquitoes) if (m.swarm_site_id === Number(focusKey.slice(2))) focusMos.add(m.id);
  if (focusKey?.startsWith("h:")) for (const bt of d.bites) if (bt.person === Number(focusKey.slice(2))) focusMos.add(bt.mosquito);

  // 1. the cells: the density under it is dimmed so the individuals read above it
  ctx.fillStyle = "rgba(13, 15, 19, 0.7)";
  ctx.fillRect(rect.x, rect.y, rect.w, rect.h);
  cellFrame(ctx, rect, s, b, level);

  // 2. context: the breeding water (wet = filled blue, dry = hollow sand dashed) and the swarm sites (diamonds).
  // Crowded pools are a cluster, coloured by the share of wet ones.
  if (view.layers.has("pools")) {
    const { singles, clusters } = groupPoints(P.pools, Math.max(binOf(level, s), 2 * sz.pool + 2));
    const poolByKey = new Map(d.pools.map((p) => [`p:${p.id}`, p]));
    for (const c of clusters) {
      const wet = c.items.filter((q) => poolByKey.get(q.key)?.wet === true).length;
      const r = Math.min(14, 4 + 2 * Math.log10(c.items.length + 1));
      ctx.beginPath();
      ctx.arc(c.x, c.y, r, 0, Math.PI * 2);
      const wetCluster = wet / c.items.length >= 0.5;
      ctx.fillStyle = wetCluster ? PAL.wet : PAL.sandDry;   // solid: a pool cluster is never see-through
      ctx.fill();
      ctx.strokeStyle = wetCluster ? "#0a1a2e" : "#5b4a2a";
      ctx.lineWidth = 1;
      ctx.stroke();
      if (r >= 8) {
        ctx.font = "bold 9px system-ui, sans-serif";
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillStyle = wetCluster ? "#ffffff" : "#1b1408";
        ctx.fillText(`x${c.items.length}`, c.x, c.y + 0.5);
        ctx.textAlign = "start";
        ctx.textBaseline = "alphabetic";
      }
    }
    for (const q of singles) {
      const p = poolByKey.get(q.key);
      if (p === undefined) continue;
      const [x, y] = pointIn(rect, s, b, p.cell, p.frac);
      const r = poolRadius(p.area_m2, level);
      ctx.fillStyle = p.wet ? PAL.wet : PAL.sandDry;
      ctx.strokeStyle = p.wet ? "#0a1a2e" : "#5b4a2a";
      ctx.lineWidth = 1;
      ctx.beginPath();
      if (p.habitat === "urban") ctx.rect(x - r, y - r, 2 * r, 2 * r);   // urban containers: a square, the open ones a disc
      else ctx.arc(x, y, r, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
      if (p.eggs + p.larvae + p.pupae > 0) {
        ctx.beginPath();
        ctx.arc(x, y, Math.max(1.6, r * 0.28), 0, Math.PI * 2);
        ctx.fillStyle = PAL.imm;
        ctx.fill();
      }
    }
  }
  if (view.layers.has("swarms")) {
    for (const w of d.swarms) {
      const [x, y] = pointIn(rect, s, b, w.cell, w.frac);
      const r = Math.max(4, sz.mos * 1.6);
      ctx.beginPath();
      ctx.moveTo(x, y - r); ctx.lineTo(x + r, y); ctx.lineTo(x, y + r); ctx.lineTo(x - r, y); ctx.closePath();
      ctx.fillStyle = "rgba(226, 220, 205, 0.12)";
      ctx.fill();
      ctx.strokeStyle = PAL.male;
      ctx.lineWidth = 1;
      ctx.setLineDash([3, 2]);
      ctx.stroke();
      ctx.setLineDash([]);
      if (level === "cell") {
        ctx.font = "11px system-ui, sans-serif";
        ctx.fillStyle = PAL.male;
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
      ctx.strokeStyle = strong ? "rgba(255, 220, 120, 0.95)" : "rgba(255, 190, 60, 0.14)";
      ctx.lineWidth = strong ? 1.3 : 0.6;
      ctx.stroke();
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
        ctx.strokeStyle = strong ? PAL.biteHuman : "rgba(255, 210, 90, 0.35)";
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
    const { singles, clusters } = groupPoints(people, binOf(level, s));
    const half = level === "cell" ? 5.5 : 3.2;
    for (const p of singles) {
      const state = (p as { state: string }).state;
      ctx.fillStyle = STATE_COLOUR[state] ?? PAL.seirS;
      ctx.fillRect(p.x - half, p.y - half, 2 * half, 2 * half);
      ctx.lineWidth = 1;
      ctx.strokeStyle = PAL.outline;
      ctx.strokeRect(p.x - half, p.y - half, 2 * half, 2 * half);
      if (level === "cell") {
        ctx.font = "bold 8px system-ui, sans-serif";
        ctx.fillStyle = "#0a0a0c";
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText(STATE_LETTER[state] ?? "S", p.x, p.y + 0.5);
        ctx.textAlign = "start";
        ctx.textBaseline = "alphabetic";
      }
    }
    for (const c of clusters) drawCluster(ctx, c.x, c.y, c.items.length, PAL.seirS, "sq", level);
  }

  // 5. mosquitoes: females are discs (colour = state), males triangles, infectious ones a red outline, inseminated a dashed
  // ring. Crowded spots are clusters with the count (x37).
  if (view.layers.has("mosquitoes")) {
    // the focused mosquito is never in a cluster: it is drawn alone, with its halo
    const focusPt = P.mos.find((p) => p.key === focusKey);
    const { singles, clusters } = groupPoints(P.mos.filter((p) => p !== focusPt), binOf(level, s));
    if (focusPt !== undefined) singles.push(focusPt);
    for (const p of singles) drawMosquito(ctx, p.x, p.y, p.m!, sz.mos, focusKey === p.key || focusMos.has(p.m!.id));
    for (const c of clusters) drawCluster(ctx, c.x, c.y, c.items.length, "#c9d1dd", "disc", level);
  }

  // 6. the focused individual: a white ring just outside its own symbol (its size is not changed)
  if (focusKey !== null) {
    const pick = (pts: Point[], r: number) => {
      const hit = pts.find((p) => p.key === focusKey);
      return hit === undefined ? null : { x: hit.x, y: hit.y, r };
    };
    const halo = pick(P.mos, sz.mos + 3)
      ?? pick(P.people, (level === "cell" ? 5.5 : 3.2) + 3)
      ?? pick(P.swarms, Math.max(4, sz.mos * 1.6) + 4)
      ?? (() => {
        const pool = d.pools.find((p) => `p:${p.id}` === focusKey);
        if (pool === undefined) return null;
        const [x, y] = pointIn(rect, s, b, pool.cell, pool.frac);
        return { x, y, r: poolRadius(pool.area_m2, level) + 3 };
      })();
    if (halo !== null) {
      ctx.beginPath();
      ctx.arc(halo.x, halo.y, halo.r, 0, Math.PI * 2);
      ctx.strokeStyle = "#ffffff";
      ctx.lineWidth = 1.5;
      ctx.stroke();
    }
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
  ctx.strokeStyle = "rgba(0, 0, 0, 0.8)";
  ctx.strokeText(`x${n}`, x, y + 0.5);
  ctx.fillStyle = "#ffffff";
  ctx.fillText(`x${n}`, x, y + 0.5);
  ctx.textAlign = "start";
  ctx.textBaseline = "alphabetic";
}

/** The colour of a female by her gonotrophic state (host seeking, blood-fed, gravid). */
export function femaleColor(state: string): string {
  if (["oviposition_seeking", "ovipositing", "gravid"].includes(state)) return PAL.gravid;
  if (["fed", "resting", "egg_maturing", "blood_fed"].includes(state)) return PAL.bloodFed;
  return PAL.hostSeek;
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
  ctx.lineWidth = 1;
  ctx.strokeStyle = PAL.outline;
  ctx.stroke();
  if (infectious) {
    ctx.beginPath();
    ctx.arc(x, y, r + 2.2, 0, Math.PI * 2);
    ctx.strokeStyle = PAL.infectious;
    ctx.lineWidth = 1.8;
    ctx.stroke();
  }
  if (m.sex === "female" && m.inseminated === true) {
    ctx.save();
    ctx.setLineDash([1.5, 1.5]);
    ctx.beginPath();
    ctx.arc(x, y, r + 4.5, 0, Math.PI * 2);
    ctx.strokeStyle = PAL.male;
    ctx.lineWidth = 0.8;
    ctx.stroke();
    ctx.restore();
  }
  if (focused) {
    ctx.beginPath();
    ctx.arc(x, y, r + 7, 0, Math.PI * 2);
    ctx.strokeStyle = "#ffffff";
    ctx.lineWidth = 1.2;
    ctx.stroke();
  }
}

/** The individual under a point of the canvas (CSS px), or the cluster there: what the tooltip says. */
export interface Hit { key: string | null; lines: string[] }

export function hitDetail(rect: Rect, s: number, b: ViewBounds, d: Detail, level: Level, view: DetailView,
  px: number, py: number): Hit | null {
  const sz = sizes(level, s);
  const P = pointsOf(rect, s, b, d);
  const near = (pts: Point[], r: number): Point | null => {
    let best: Point | null = null, bd = r * r;
    for (const p of pts) {
      const dd = (p.x - px) ** 2 + (p.y - py) ** 2;
      if (dd <= bd) { bd = dd; best = p; }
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
    const ph = near(P.people, sz.person + 4);
    if (ph !== null) {
      const p = d.people.find((q) => `h:${q.id}` === ph.key)!;
      return { key: ph.key, lines: [`Person ${p.id} · ${p.state}`, cell(p.cell)] };
    }
  }
  if (view.layers.has("pools")) {
    const ph = near(P.pools, sz.pool + 4);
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
// Panels: the series of the GIF, on a canvas strip under the maps

interface Series { name: string; color: string; values: (number | null)[] }

/** A line on a log10 axis from 1 to the largest value of the series (the GIF's population curves). */
function logAxis(values: readonly (number | null)[]): { top: number } {
  const max = values.reduce<number>((m, v) => (v !== null && v > 0 ? Math.max(m, v) : m), 1);
  return { top: Math.max(1, Math.ceil(Math.log10(max))) };
}

function key(ctx: Ctx, x: number, y: number, series: readonly Series[]): void {
  ctx.font = "12px system-ui, sans-serif";
  let cx = x;
  for (const sr of series) {
    ctx.fillStyle = sr.color;
    ctx.fillRect(cx, y - 8, 10, 10);
    ctx.fillStyle = PAL.dim;
    ctx.fillText(sr.name, cx + 14, y);
    cx += 14 + ctx.measureText(sr.name).width + 14;
  }
}

function panelFrame(ctx: Ctx, r: Rect, title: string): void {
  ctx.fillStyle = PAL.panel;
  ctx.fillRect(r.x, r.y, r.w, r.h);
  ctx.strokeStyle = PAL.panelBorder;
  ctx.lineWidth = 1;
  ctx.strokeRect(r.x + 0.5, r.y + 0.5, r.w - 1, r.h - 1);
  ctx.fillStyle = PAL.text;
  ctx.font = "600 13px system-ui, sans-serif";
  ctx.fillText(title, r.x + 10, r.y + 18);
}

function lineOn(ctx: Ctx, r: Rect, values: readonly (number | null)[], toUnit: (v: number) => number, color: string): void {
  const n = values.length;
  if (n === 0) return;
  ctx.strokeStyle = color;
  ctx.lineWidth = 2;
  ctx.lineJoin = "round";
  ctx.beginPath();
  let open = false;
  values.forEach((v, i) => {
    if (v === null || !Number.isFinite(v)) { open = false; return; }
    const x = n <= 1 ? r.x + r.w / 2 : r.x + 8 + (i / (n - 1)) * (r.w - 16);
    const y = r.y + r.h - 6 - toUnit(v) * (r.h - 40);
    if (open) ctx.lineTo(x, y); else ctx.moveTo(x, y);
    open = true;
  });
  ctx.stroke();
}

/** The population panel: adults, eggs, larvae and pupae on one log axis from 1 (the GIF's curves). */
function populationPanel(ctx: Ctx, r: Rect, history: readonly Summary[]): void {
  panelFrame(ctx, r, "Population");
  const adults = history.map((h) => h.females + h.males);
  const series: Series[] = [
    { name: "adults", color: PAL.adult, values: adults },
    { name: "eggs", color: PAL.egg, values: history.map((h) => h.eggs) },
    { name: "larvae", color: PAL.larva, values: history.map((h) => h.larvae) },
    { name: "pupae", color: PAL.pupa, values: history.map((h) => h.pupae) },
  ];
  key(ctx, r.x + 10, r.y + 36, series);
  if (history.length === 0) {
    ctx.fillStyle = PAL.dim;
    ctx.font = "12px system-ui, sans-serif";
    ctx.fillText("no completed day yet", r.x + 10, r.y + r.h / 2);
    return;
  }
  const all = series.flatMap((sr) => sr.values);
  const top = logAxis(all).top;
  const toUnit = (v: number): number => Math.min(1, Math.log10(Math.max(v, 1)) / top);
  const plot: Rect = { x: r.x, y: r.y + 46, w: r.w, h: r.h - 46 };
  ctx.fillStyle = PAL.dim;
  ctx.font = "11px system-ui, sans-serif";
  ctx.fillText(`max ${shortCount(10 ** top)}`, r.x + r.w - 80, r.y + 36);
  for (const sr of series) lineOn(ctx, plot, sr.values, toUnit, sr.color);
}

/** The weather panel: rain bars (mm) and the temperature line (C) over the last 90 days (the GIF's strip). */
function weatherPanel(ctx: Ctx, r: Rect, history: readonly Summary[]): void {
  panelFrame(ctx, r, "Weather, last 90 days");
  const days = history.slice(-90);
  const rain = days.map((h) => h.rain_mm);
  const temp = days.map((h) => h.temperature_c);
  const series: Series[] = [
    { name: "rain mm", color: PAL.rain, values: rain },
    { name: "temperature C", color: PAL.temp, values: temp },
  ];
  key(ctx, r.x + 10, r.y + 36, series);
  if (days.length === 0) {
    ctx.fillStyle = PAL.dim;
    ctx.font = "12px system-ui, sans-serif";
    ctx.fillText("no completed day yet", r.x + 10, r.y + r.h / 2);
    return;
  }
  const plot: Rect = { x: r.x, y: r.y + 46, w: r.w, h: r.h - 46 };
  const rainMax = Math.max(1, ...rain.map((v) => v ?? 0));
  const barW = Math.max(1, (plot.w - 16) / Math.max(days.length, 1) - 1);
  ctx.fillStyle = PAL.rain;
  days.forEach((h, i) => {
    if (h.rain_mm === null) return;
    const x = plot.x + 8 + (i / Math.max(days.length - 1, 1)) * (plot.w - 16 - barW);
    const bh = (h.rain_mm / rainMax) * (plot.h - 10) * 0.6;
    ctx.fillRect(x, plot.y + plot.h - 6 - bh, barW, bh);
  });
  const tv = temp.filter((v): v is number => v !== null);
  if (tv.length > 0) {
    const lo = Math.min(...tv), hi = Math.max(...tv);
    const span = Math.max(hi - lo, 1);
    lineOn(ctx, plot, temp, (v) => (v - lo) / span, PAL.temp);
  }
}

/** The transmission panels: human SEIR on a log axis, bites per day, infectious females (viz_tx.cpp). */
function transmissionPanels(ctx: Ctx, rs: [Rect, Rect, Rect], history: readonly Summary[]): void {
  const tx = history.map((h) => h.transmission);
  const [seirR, bitesR, vecR] = rs;
  panelFrame(ctx, seirR, "Human SEIR");
  panelFrame(ctx, bitesR, "Bites per day");
  panelFrame(ctx, vecR, "Infectious females");
  if (history.length === 0 || tx.every((t) => t === null)) {
    for (const r of rs) {
      ctx.fillStyle = PAL.dim;
      ctx.font = "12px system-ui, sans-serif";
      ctx.fillText("no completed day yet", r.x + 10, r.y + r.h / 2);
    }
    return;
  }
  const seir: Series[] = [
    { name: "S", color: PAL.seirS, values: tx.map((t) => t?.human_s ?? null) },
    { name: "E", color: PAL.seirE, values: tx.map((t) => t?.human_e ?? null) },
    { name: "I", color: PAL.seirI, values: tx.map((t) => t?.human_i ?? null) },
    { name: "R", color: PAL.seirR, values: tx.map((t) => t?.human_r ?? null) },
  ];
  key(ctx, seirR.x + 10, seirR.y + 36, seir);
  const seirTop = logAxis(seir.flatMap((sr) => sr.values)).top;
  const seirPlot: Rect = { x: seirR.x, y: seirR.y + 46, w: seirR.w, h: seirR.h - 46 };
  for (const sr of seir) lineOn(ctx, seirPlot, sr.values, (v) => Math.min(1, Math.log10(Math.max(v, 1)) / seirTop), sr.color);

  key(ctx, bitesR.x + 10, bitesR.y + 36, [{ name: "bites", color: PAL.biteHuman, values: [] }]);
  const bites = tx.map((t) => t?.bites ?? 0);
  const bMax = Math.max(1, ...bites);
  const bPlot: Rect = { x: bitesR.x, y: bitesR.y + 46, w: bitesR.w, h: bitesR.h - 46 };
  ctx.fillStyle = PAL.biteHuman;
  const bw = Math.max(1, (bPlot.w - 16) / Math.max(bites.length, 1) - 1);
  bites.forEach((v, i) => {
    const x = bPlot.x + 8 + (i / Math.max(bites.length - 1, 1)) * (bPlot.w - 16 - bw);
    const bh = (v / bMax) * (bPlot.h - 10);
    ctx.fillRect(x, bPlot.y + bPlot.h - 6 - bh, bw, bh);
  });

  key(ctx, vecR.x + 10, vecR.y + 36, [{ name: "infectious females", color: PAL.infectious, values: [] }]);
  const vi = tx.map((t) => t?.vector_i ?? null);
  const vMax = Math.max(1, ...vi.map((v) => v ?? 0));
  lineOn(ctx, { x: vecR.x, y: vecR.y + 46, w: vecR.w, h: vecR.h - 46 }, vi, (v) => v / vMax, PAL.infectious);
}

/**
 * The strip of panels under the maps. Base view: population and weather side by side. Transmission view: the three
 * transmission panels. The same frame on every redraw; nothing is kept between frames.
 */
export function drawPanels(ctx: Ctx, w: number, h: number, history: readonly Summary[], modality: Modality): void {
  clear(ctx, w, h);
  const gap = 8;
  if (modality === "transmission") {
    const pw = (w - 2 * gap) / 3;
    const rs: [Rect, Rect, Rect] = [0, 1, 2].map((i) => ({ x: i * (pw + gap), y: 0, w: pw, h })) as [Rect, Rect, Rect];
    transmissionPanels(ctx, rs, history);
    return;
  }
  const pw = (w - gap) * 0.6;
  populationPanel(ctx, { x: 0, y: 0, w: pw, h }, history);
  weatherPanel(ctx, { x: pw + gap, y: 0, w: w - pw - gap, h }, history);
}

/** The colour ramp of the density legend (CSS gradient stops) and its decade ticks. */
export function densityRamp(steps = 7): string[] {
  return Array.from({ length: steps }, (_, i) => viridis(i / (steps - 1)));
}

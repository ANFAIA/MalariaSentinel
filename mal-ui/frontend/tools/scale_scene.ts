// The scale preview's scenes (mal-ui/tools/scale_preview.py): the cell view and the metric zoom of one cell, drawn by the
// page's own drawing code (gif.ts drawDensity and drawDetail, scale.ts) on a canvas that writes SVG instead of pixels.
// The scene is a made-up cell with a swarm (40 males around its site), a pool, females, a flight and people; the scale
// bar is the page's (scaleBar of scale.ts), drawn here the way the page draws it.
//
// Usage: node frontend/tools/scale_scene.ts <out-dir>   (writes scale_cell.svg and scale_metric.svg)

import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import type { Detail, DetailMosquito, DetailPool, DetailPerson, DetailSwarm, MapCell } from "../src/backend.ts";
import { drawDensity, drawDetail, PAL, type DetailView, type Rect, type Layer, type ViewBounds } from "../src/gif.ts";
import { scaleBar, windowFrame, type Window } from "../src/scale.ts";

// ---- a minimal canvas that writes SVG --------------------------------------------------------------------------

interface State { fillStyle: string; strokeStyle: string; lineWidth: number; globalAlpha: number; dash: number[];
  font: string; textAlign: string; clip: string | null }

function paint(c: string): { color: string; opacity: number } {
  const m = /^rgba\((\d+),\s*(\d+),\s*(\d+),\s*([\d.]+)\)$/.exec(c);
  if (m) {
    const [, r, g, b, a] = m;
    return { color: `rgb(${r},${g},${b})`, opacity: Number(a) };
  }
  return { color: c, opacity: 1 };
}

class SvgCanvas {
  width: number; height: number;
  out: string[] = [];
  #state: State = { fillStyle: "#000", strokeStyle: "#000", lineWidth: 1, globalAlpha: 1, dash: [], font: "10px sans-serif",
    textAlign: "start", clip: null };
  #stack: State[] = [];
  #path = "";
  #clipN = 0;
  #defs: string[] = [];

  constructor(width: number, height: number) { this.width = width; this.height = height; }

  get fillStyle(): string { return this.#state.fillStyle; }
  set fillStyle(v: string) { this.#state.fillStyle = v; }
  get strokeStyle(): string { return this.#state.strokeStyle; }
  set strokeStyle(v: string) { this.#state.strokeStyle = v; }
  get lineWidth(): number { return this.#state.lineWidth; }
  set lineWidth(v: number) { this.#state.lineWidth = v; }
  get globalAlpha(): number { return this.#state.globalAlpha; }
  set globalAlpha(v: number) { this.#state.globalAlpha = v; }
  get font(): string { return this.#state.font; }
  set font(v: string) { this.#state.font = v; }
  get textAlign(): string { return this.#state.textAlign; }
  set textAlign(v: string) { this.#state.textAlign = v; }
  textBaseline = "alphabetic";
  lineJoin = "miter";

  setLineDash(d: number[]): void { this.#state.dash = [...d]; }
  save(): void { this.#stack.push({ ...this.#state, dash: [...this.#state.dash] }); }
  restore(): void { const s = this.#stack.pop(); if (s) this.#state = s; }
  beginPath(): void { this.#path = ""; }
  closePath(): void { this.#path += "Z "; }
  moveTo(x: number, y: number): void { this.#path += `M${f(x)} ${f(y)} `; }
  lineTo(x: number, y: number): void { this.#path += `L${f(x)} ${f(y)} `; }
  rect(x: number, y: number, w: number, h: number): void { this.#path += `M${f(x)} ${f(y)} h${f(w)} v${f(h)} h${f(-w)} Z `; }
  arc(x: number, y: number, r: number, a0: number, a1: number): void {
    // the page draws whole circles only: two half arcs
    if (Math.abs(Math.abs(a1 - a0) - 2 * Math.PI) > 1e-9) throw new Error("only whole circles are drawn");
    this.#path += `M${f(x + r)} ${f(y)} A${f(r)} ${f(r)} 0 1 1 ${f(x - r)} ${f(y)} A${f(r)} ${f(r)} 0 1 1 ${f(x + r)} ${f(y)} Z `;
  }
  fill(): void {
    const p = paint(this.#state.fillStyle);
    this.#emit(`<path d="${this.#path}" fill="${p.color}" fill-opacity="${p.opacity * this.#state.globalAlpha}" stroke="none"/>`);
  }
  stroke(): void {
    const p = paint(this.#state.strokeStyle);
    const dash = this.#state.dash.length > 0 ? ` stroke-dasharray="${this.#state.dash.join(" ")}"` : "";
    this.#emit(`<path d="${this.#path}" fill="none" stroke="${p.color}" stroke-opacity="${p.opacity * this.#state.globalAlpha}" ` +
      `stroke-width="${this.#state.lineWidth}"${dash}/>`);
  }
  clip(): void {
    const id = `c${++this.#clipN}`;
    this.#defs.push(`<clipPath id="${id}"><path d="${this.#path}"/></clipPath>`);
    this.#state.clip = id;
  }
  fillRect(x: number, y: number, w: number, h: number): void {
    const p = paint(this.#state.fillStyle);
    this.#emit(`<rect x="${f(x)}" y="${f(y)}" width="${f(w)}" height="${f(h)}" fill="${p.color}" fill-opacity="${p.opacity * this.#state.globalAlpha}"/>`);
  }
  strokeRect(x: number, y: number, w: number, h: number): void {
    const p = paint(this.#state.strokeStyle);
    this.#emit(`<rect x="${f(x)}" y="${f(y)}" width="${f(w)}" height="${f(h)}" fill="none" stroke="${p.color}" stroke-width="${this.#state.lineWidth}"/>`);
  }
  clearRect(): void { /* the canvas starts empty */ }
  #text(text: string, x: number, y: number, fill: boolean): void {
    const size = Number(/([\d.]+)px/.exec(this.#state.font)?.[1] ?? 10);
    const weight = /bold/.test(this.#state.font) ? ' font-weight="bold"' : "";
    const anchor = this.#state.textAlign === "center" ? "middle" : this.#state.textAlign === "end" ? "end" : "start";
    const base = this.textBaseline === "middle" ? ' dominant-baseline="middle"' : "";
    const p = paint(fill ? this.#state.fillStyle : this.#state.strokeStyle);
    const extra = fill ? `fill="${p.color}"` : `fill="none" stroke="${p.color}" stroke-width="${this.#state.lineWidth}"`;
    this.#emit(`<text x="${f(x)}" y="${f(y)}" font-family="sans-serif" font-size="${size}"${weight} text-anchor="${anchor}"${base} ${extra} ` +
      `fill-opacity="${p.opacity * this.#state.globalAlpha}">${escape(text)}</text>`);
  }
  fillText(text: string, x: number, y: number): void { this.#text(text, x, y, true); }
  strokeText(text: string, x: number, y: number): void { this.#text(text, x, y, false); }
  measureText(text: string): { width: number } {
    const size = Number(/([\d.]+)px/.exec(this.#state.font)?.[1] ?? 10);
    return { width: text.length * size * 0.55 };
  }

  #emit(el: string): void {
    const s = this.#state;
    const clip = s.clip !== null ? ` clip-path="url(#${s.clip})"` : "";
    this.out.push(`<g${clip}>${el}</g>`);
  }

  toSvg(): string {
    return `<svg xmlns="http://www.w3.org/2000/svg" width="${this.width}" height="${this.height}" ` +
      `viewBox="0 0 ${this.width} ${this.height}"><defs>${this.#defs.join("")}</defs>${this.out.join("\n")}</svg>\n`;
  }
}

function f(n: number): string { return Number(n.toFixed(2)).toString(); }
function escape(s: string): string { return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;"); }

// ---- the scene -------------------------------------------------------------------------------------------------

const CELL_M = 1000;
const STAGE_W = 720, STAGE_H = 495;
const SITE: [number, number] = [0.55, 0.5];                  // the swarm's site, in fractions of the cell (500 m south)

function scene(): Detail {
  const cell: [number, number] = [0, 0];
  const males: DetailMosquito[] = [];
  for (let k = 0; k < 40; k++) {
    males.push({ id: 1000 + k, sex: "male", cell, frac: SITE, age_days: 4, gonotrophic_state: "", infection_state: "susceptible",
      destination_pool: null, swarm_site_id: 9, inseminated: null });
  }
  const females: DetailMosquito[] = [
    { id: 1, sex: "female", cell, frac: [0.53, 0.52], age_days: 6, gonotrophic_state: "host_seeking", infection_state: "susceptible",
      destination_pool: null, swarm_site_id: null, inseminated: false },
    { id: 2, sex: "female", cell, frac: [0.50, 0.47], age_days: 9, gonotrophic_state: "fed", infection_state: "expuesto",
      destination_pool: null, swarm_site_id: null, inseminated: true },
    { id: 3, sex: "female", cell, frac: [0.57, 0.55], age_days: 12, gonotrophic_state: "gravid", infection_state: "infeccioso",
      destination_pool: 21, swarm_site_id: null, inseminated: true },
  ];
  const pools: DetailPool[] = [
    { id: 20, cell, frac: [0.546, 0.494], area_m2: 9, habitat: "open", wet: true, eggs: 0, larvae: 12, pupae: 0 },
    { id: 21, cell, frac: [0.44, 0.60], area_m2: 25, habitat: "urban", wet: false, eggs: 0, larvae: 0, pupae: 0 },
  ];
  const swarms: DetailSwarm[] = [{ id: 9, cell, frac: SITE, capacity: 100, occupancy: males.length }];
  const people: DetailPerson[] = [
    { id: 60, cell, frac: [0.36, 0.40], state: "infectious" },
    { id: 61, cell, frac: [0.70, 0.31], state: "susceptible" },
  ];
  return {
    rows: [0, 0], cols: [0, 0],
    mosquitoes: [...males, ...females], mosquitoes_total: males.length + females.length,
    people, people_total: people.length, pools, pools_total: pools.length, swarms,
    bites: [], bites_total: 0,
  };
}

const ALL: ReadonlySet<Layer> = new Set<Layer>(["mosquitoes", "pools", "swarms", "people", "interactions"]);
const view = (over: Partial<DetailView> = {}): DetailView => ({ layers: ALL, focus: null, cellM: CELL_M, ...over });

function bar(c: SvgCanvas, rectX: number, rectY: number, stageH: number, mPerPx: number): void {
  const b = scaleBar(mPerPx, 120);
  if (b === null) return;
  const x = rectX, y = stageH - 26;
  c.fillStyle = "rgba(11, 16, 23, 0.85)";
  c.fillRect(x - 8, y - 14, b.px + 16, 36);
  c.fillStyle = "#ffffff";
  c.fillRect(x, y, b.px, 4);
  c.fillRect(x, y - 6, 2, 10);
  c.fillRect(x + b.px - 2, y - 6, 2, 10);
  c.font = "bold 12px sans-serif";
  c.fillText(`${b.label}`, x, y - 10);
}

function render(frame: Rect & { s: number }, b: ViewBounds, level: "cell", v: DetailView, d: Detail, mPerPx: number,
  cells: MapCell[], title: string): string {
  const c = new SvgCanvas(STAGE_W, STAGE_H + 28);
  c.fillStyle = PAL.bg;
  c.fillRect(0, 0, STAGE_W, STAGE_H + 28);
  drawDensity(c as unknown as CanvasRenderingContext2D, frame, frame.s, b, cells, 1, STAGE_W, STAGE_H);
  drawDetail(c as unknown as CanvasRenderingContext2D, frame, frame.s, b, d, "base", level, v);
  bar(c, 16, 0, STAGE_H, mPerPx);
  c.font = "11px sans-serif";
  c.fillStyle = "#e8edf4";
  c.fillText(title, 12, STAGE_H + 19);   // a band under the map: the title never covers the cell
  return c.toSvg();
}

export function scenes(): Record<string, string> {
  const d = scene();
  const b: ViewBounds = { r0: 0, r1: 0, c0: 0, c1: 0 };
  const cells: MapCell[] = [{ row: 0, col: 0, adults: 60 }];
  // the cell view: the whole cell, its square in the stage
  const cellFrame = windowFrame(STAGE_W, STAGE_H, CELL_M, { left: 0, top: 0, side: CELL_M } as Window);
  const cellSvg = render(cellFrame, b, "cell", view(), d, CELL_M / cellFrame.s, cells,
    `cell 1 km x 1 km: the cell view (bar: true length)`);
  // the metric zoom: a 12 m window centred on the swarm site
  const sx = SITE[0] * CELL_M, sy = SITE[1] * CELL_M;
  const side = 12;
  const win: Window = { left: sx - side / 2, top: sy - side / 2, side };
  const metricFrame = windowFrame(STAGE_W, STAGE_H, CELL_M, win);
  const metricSvg = render(metricFrame, b, "cell", view(), d, side / STAGE_H, cells,
    `metric zoom: 12 m window, swarm radius 0.5 m, capture 0.7 m`);
  return { scale_cell: cellSvg, scale_metric: metricSvg };
}

if (process.argv[1] !== undefined && import.meta.url === new URL(`file://${process.argv[1]}`).href) {
  const out = process.argv[2];
  if (!out) throw new Error("usage: node frontend/tools/scale_scene.ts <out-dir>");
  mkdirSync(out, { recursive: true });
  for (const [name, svg] of Object.entries(scenes())) writeFileSync(join(out, `${name}.svg`), svg);
}

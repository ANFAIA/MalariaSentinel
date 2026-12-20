import { test } from "node:test";
import assert from "node:assert/strict";
import { parseHTML } from "linkedom";
import { MockBackend } from "./backend.ts";
import { mount, type App } from "./ui.ts";

// The scale on the page (ui.ts, scale.ts): the bar of the view's true length, the size of the cell, and the zoom of the map
// by the wheel, by the drag and by the keys (the metric zoom of one cell included). The map has no zoom buttons. The stage
// has no layout in the tests: its size is stubbed, and the canvas draws nothing (a context that ignores every call).

interface Page { doc: Document; app: App; q: (sel: string) => HTMLElement; all: (sel: string) => HTMLElement[] }

function page(): Page {
  const { document } = parseHTML('<!doctype html><html><body><main id="app"></main></body></html>');
  const doc = document as unknown as Document;
  const backend = new MockBackend({ tickMs: 0, rows: 4, cols: 5 });
  const app = mount(doc, doc.getElementById("app") as HTMLElement, backend);
  const q = (sel: string): HTMLElement => {
    const e = doc.querySelector(sel);
    assert.ok(e, `missing ${sel}`);
    return e as HTMLElement;
  };
  return { doc, app, q, all: (sel) => [...doc.querySelectorAll(sel)] as HTMLElement[] };
}

const label = (name: string): string => `[aria-label="${name}"]`;
const Ev = (p: Page): typeof globalThis.Event => (p.doc.defaultView as unknown as typeof globalThis).Event;

/** Launches the simulation. The stage is sized before the first paint: the map's geometry is read from it then. */
async function launch(p: Page): Promise<void> {
  stubStage(p);
  p.q(label("launch form")).dispatchEvent(new (Ev(p))("submit", { cancelable: true }));
  await p.app.settled();
}

/** A 600 px square stage with a drawing context that draws nothing. */
function stubStage(p: Page, px = 600): void {
  const stage = p.q(".map-stage") as unknown as { getBoundingClientRect: () => object };
  stage.getBoundingClientRect = () => ({ left: 0, top: 0, width: px, height: px, right: px, bottom: px });
  Object.defineProperty(stage, "clientWidth", { value: px });
  Object.defineProperty(stage, "clientHeight", { value: px });
  const target: Record<PropertyKey, unknown> = {};
  const ctx = new Proxy(target, { get: (t, k) => (k === "measureText" ? () => ({ width: 10 }) : k in t ? t[k] : () => undefined) });
  for (const canvas of p.all("canvas")) (canvas as unknown as { getContext: () => unknown }).getContext = () => ctx;
}

function zoom(p: Page, rows: [string, string], cols: [string, string]): void {
  (p.q(label("zoom rows from")) as HTMLInputElement).value = rows[0];
  (p.q(label("zoom rows to")) as HTMLInputElement).value = rows[1];
  (p.q(label("zoom columns from")) as HTMLInputElement).value = cols[0];
  (p.q(label("zoom columns to")) as HTMLInputElement).value = cols[1];
  p.q(label("zoom")).click();
}

/** A key pressed on `target` (the zoom fields' box by default, which is on the map panel). */
function keyOn(p: Page, target: Element, k: string, shiftKey = false): void {
  const ev = new (Ev(p))("keydown", { bubbles: true, cancelable: true });
  Object.defineProperty(ev, "key", { value: k });
  Object.defineProperty(ev, "shiftKey", { value: shiftKey });
  target.dispatchEvent(ev);
}

function key(p: Page, k: string, shiftKey = false): void {
  keyOn(p, p.q(label("zoom controls")), k, shiftKey);
}

/** One wheel movement over the stage, at the pointer (x, y) px of the stage. */
function wheel(p: Page, deltaY: number, x: number, y: number): void {
  const ev = new (Ev(p))("wheel", { bubbles: true, cancelable: true });
  for (const [name, value] of Object.entries({ deltaY, deltaMode: 0, clientX: x, clientY: y })) {
    Object.defineProperty(ev, name, { value });
  }
  p.q(".map-stage").dispatchEvent(ev);
}

/** A pointer event over the stage: the press, the move and the release of a drag, or a plain click's press and release. */
function pointer(p: Page, type: "pointerdown" | "pointermove" | "pointerup", x: number, y: number): void {
  const ev = new (Ev(p))(type, { bubbles: true, cancelable: true });
  for (const [name, value] of Object.entries({ button: 0, clientX: x, clientY: y, shiftKey: false })) {
    Object.defineProperty(ev, name, { value });
  }
  p.q(".map-stage").dispatchEvent(ev);
}

/** A click on the cell (row, col), as a reader's click: it opens the cell's menu unless a drag came before it. */
function clickCell(p: Page, row: number, col: number): void {
  p.q(`[role="gridcell"][data-row="${row}"][data-col="${col}"]`).dispatchEvent(new (Ev(p))("click", { bubbles: true, cancelable: true }));
}

/** The cells the map holds now, as "row,col" (sorted). */
const held = (p: Page): string[] => p.all('[role="gridcell"]')
  .map((c) => `${c.getAttribute("data-row")},${c.getAttribute("data-col")}`).sort();
const menuOpen = (p: Page): boolean => p.doc.querySelector('[role="dialog"][aria-label="cell menu"]') !== null;
const note = (p: Page): HTMLElement => p.q('[aria-label="metric window"]');
const bar = (p: Page): HTMLElement => p.q('[aria-label="scale bar"]');
const visible = (e: HTMLElement): boolean => !e.hasAttribute("hidden");

test("the scale bar of the whole map is the true length of its px, and the cell's size is shown in metres", async () => {
  const p = page();
  await launch(p);
  stubStage(p);
  zoom(p, ["0", "3"], ["0", "4"]);   // the whole map again, through the fields: the view repaints
  await p.app.settled();
  assert.ok(visible(bar(p)), "the bar shows with the map");
  // 5 cells of 1 km in 600 px: 120 px a cell, 8,33 m a px; a bar of at most 120 px is 1 km
  assert.equal(bar(p).getAttribute("data-m"), "1000");
  assert.equal(p.q('[aria-label="scale bar"] .scale-text').textContent, "1 km");
  assert.equal(p.q('[aria-label="cell size"]').textContent, "Cell size: 1 km × 1 km (square)");
  assert.equal(p.q('[aria-label="cell size"]').getAttribute("data-width-m"), "1000");
  assert.equal(p.q('[aria-label="cell size"]').getAttribute("data-height-m"), "1000");
});

test("one cell: the bar is in metres, and the map has no zoom buttons: the metric zoom is the wheel's, and it is not offered by a button", async () => {
  const p = page();
  await launch(p);
  stubStage(p);
  zoom(p, ["1", "1"], ["2", "2"]);
  await p.app.settled();
  // one cell of 1 km in 600 px: 1,67 m a px, a bar of 120 px is 200 m
  assert.equal(bar(p).getAttribute("data-m"), "200");
  assert.equal(bar(p).getAttribute("data-px"), "120.0");
  for (const name of ["metric zoom", "metric zoom in", "metric zoom out", "metric pan north", "metric pan south",
    "metric pan west", "metric pan east", "metric back to cell"]) {
    assert.equal(p.doc.querySelector(label(name)), null, `no button "${name}"`);
  }
  assert.equal(p.doc.querySelector('[role="group"][aria-label="metric zoom controls"]'), null);
  // the metric zoom is on with the one cell: its window is the whole cell, and the note says so
  assert.ok(visible(note(p)));
  assert.match(note(p).textContent ?? "", /a window 1 km × 1 km of the cell/);
});

test("the wheel in on one cell opens its metric window at half the side, centred on the pointer, and the bar follows it", async () => {
  const p = page();
  await launch(p);
  stubStage(p);
  zoom(p, ["1", "1"], ["2", "2"]);
  await p.app.settled();
  wheel(p, -100, 300, 300);
  await p.app.settled();
  assert.ok(visible(note(p)), "the note of the window");
  assert.match(note(p).textContent ?? "", /a window 500 m × 500 m of the cell, from its north-west corner 250 m east and 250 m south/);
  // 500 m in 600 px: 0,83 m a px; a bar of 120 px is 100 m
  assert.equal(bar(p).getAttribute("data-m"), "100");
});

test("the wheel zooms around the pointer: the metre under it stays put, in and out", async () => {
  const p = page();
  await launch(p);
  stubStage(p);
  zoom(p, ["1", "1"], ["2", "2"]);
  await p.app.settled();
  wheel(p, -100, 300, 300);   // the window 500 m: (250, 250) m
  await p.app.settled();
  // the pointer at a quarter of the square (150 px of 600): the metre 375 m east and 375 m south stays under it
  wheel(p, -100, 150, 150);
  await p.app.settled();
  assert.match(note(p).textContent ?? "", /a window 250 m × 250 m of the cell, from its north-west corner 312.5 m east and 312.5 m south/);
  assert.equal(note(p).getAttribute("data-left-m"), "312.5");
  assert.equal(note(p).getAttribute("data-side-m"), "250");
  wheel(p, 100, 150, 150);
  await p.app.settled();
  assert.match(note(p).textContent ?? "", /a window 500 m × 500 m of the cell, from its north-west corner 250 m east and 250 m south/);
});

test("the wheel out goes from the window to the whole cell, then to the cells around it (2 by 2)", async () => {
  const p = page();
  await launch(p);
  stubStage(p);
  zoom(p, ["1", "1"], ["2", "2"]);
  await p.app.settled();
  wheel(p, -100, 300, 300);
  await p.app.settled();
  wheel(p, 100, 300, 300);   // the whole cell: the window is the cell, and the bar of the whole cell
  await p.app.settled();
  assert.match(note(p).textContent ?? "", /a window 1 km × 1 km of the cell/);
  assert.equal(bar(p).getAttribute("data-m"), "200");
  wheel(p, 100, 300, 300);   // out of the cell: the cells around the one under the pointer, row 1 and 2, column 2 and 3
  await p.app.settled();
  assert.deepEqual(held(p), ["1,2", "1,3", "2,2", "2,3"]);
});

test("the wheel on the cells halves the range around the cell under the pointer", async () => {
  const p = page();
  await launch(p);
  stubStage(p);
  await p.app.settled();
  assert.equal(held(p).length, 20, "the whole map of 4 by 5 cells");
  // the whole map is 120 px a cell, its top 60 px empty: the pointer at (130, 190) is on the cell (1, 1)
  wheel(p, -100, 130, 190);
  await p.app.settled();
  // rows 4 -> 2 around row 1 (rows 1 to 2); columns 5 -> 3 around column 1 (columns 0 to 2)
  assert.deepEqual(held(p), ["1,0", "1,1", "1,2", "2,0", "2,1", "2,2"]);
});

test("a wheel movement of a trackpad adds up: one step per 100 px", async () => {
  const p = page();
  await launch(p);
  stubStage(p);
  await p.app.settled();
  for (let k = 0; k < 3; k++) wheel(p, -30, 300, 300);
  await p.app.settled();
  assert.equal(held(p).length, 20, "90 px is not a step yet");
  wheel(p, -30, 300, 300);
  await p.app.settled();
  assert.equal(held(p).length, 6, "120 px is a step: the cells of the half around the pointer's cell (2, 2)");
});

test("a drag over the cells pans them, and the drag opens no cell menu", async () => {
  const p = page();
  await launch(p);
  stubStage(p);
  zoom(p, ["0", "1"], ["0", "1"]);   // 2 by 2 cells of 300 px
  await p.app.settled();
  pointer(p, "pointerdown", 150, 150);
  pointer(p, "pointermove", 0, 150);   // 150 px to the left: the cells move so that the view goes one column east
  pointer(p, "pointermove", -150, 150);
  pointer(p, "pointerup", -150, 150);
  await p.app.settled();
  assert.deepEqual(held(p), ["0,1", "0,2", "1,1", "1,2"]);
  clickCell(p, 0, 1);   // the click that ends a drag is not the cell's
  await p.app.settled();
  assert.equal(menuOpen(p), false, "a drag opens no menu");
});

test("a click that does not pass the threshold is still the cell's click, and opens its menu", async () => {
  const p = page();
  await launch(p);
  stubStage(p);
  zoom(p, ["0", "1"], ["0", "1"]);
  await p.app.settled();
  pointer(p, "pointerdown", 150, 150);
  pointer(p, "pointermove", 152, 150);   // 2 px: below the threshold of 6 px
  pointer(p, "pointerup", 152, 150);
  clickCell(p, 0, 0);
  await p.app.settled();
  assert.equal(menuOpen(p), true, "the cell's menu opens");
  assert.deepEqual(held(p), ["0,0", "0,1", "1,0", "1,1"], "the view did not move");
});

test("a drag in the metric window moves the window by the metres dragged, and opens no menu", async () => {
  const p = page();
  await launch(p);
  stubStage(p);
  zoom(p, ["1", "1"], ["2", "2"]);
  await p.app.settled();
  wheel(p, -100, 300, 300);   // the window 500 m, at (250, 250) m; 1,2 px a metre
  await p.app.settled();
  pointer(p, "pointerdown", 300, 300);
  pointer(p, "pointermove", 180, 300);   // 120 px to the left: 100 m east
  pointer(p, "pointerup", 180, 300);
  clickCell(p, 1, 2);
  await p.app.settled();
  assert.match(note(p).textContent ?? "", /350 m east and 250 m south/);
  assert.equal(menuOpen(p), false, "a drag opens no menu");
});

test("the keys: + and - zoom the window, the arrows pan it a quarter, Escape leaves it; Shift+arrows pan the cells", async () => {
  const p = page();
  await launch(p);
  stubStage(p);
  zoom(p, ["1", "1"], ["2", "2"]);
  await p.app.settled();
  wheel(p, -100, 300, 300);
  await p.app.settled();
  key(p, "+");   // 250 m, centred: 375 m east and south
  await p.app.settled();
  assert.match(note(p).textContent ?? "", /a window 250 m × 250 m of the cell, from its north-west corner 375 m east and 375 m south/);
  key(p, "ArrowRight");   // a quarter of 250 m
  await p.app.settled();
  assert.match(note(p).textContent ?? "", /437\.5 m east and 375 m south/);
  keyOn(p, p.doc.body, "Escape");   // back to the whole cell, with the focus on the page (as a reader's Escape)
  await p.app.settled();
  assert.match(note(p).textContent ?? "", /a window 1 km × 1 km of the cell/, "Escape goes back to the whole cell");
  assert.equal(bar(p).getAttribute("data-m"), "200");
  // the cells: 2 by 2 from rows 0-1 and columns 0-1; Shift+ArrowRight moves them one column east
  zoom(p, ["0", "1"], ["0", "1"]);
  await p.app.settled();
  key(p, "ArrowRight", true);
  await p.app.settled();
  assert.deepEqual(held(p), ["0,1", "0,2", "1,1", "1,2"]);
});

test("the keys reach the map when the focus is on the page itself (the body)", async () => {
  const p = page();
  await launch(p);
  stubStage(p);
  zoom(p, ["1", "1"], ["2", "2"]);
  await p.app.settled();
  wheel(p, -100, 300, 300);
  await p.app.settled();
  keyOn(p, p.doc.body, "+");
  await p.app.settled();
  assert.match(note(p).textContent ?? "", /a window 250 m × 250 m/);
});

test("a zoom to more cells leaves the metric zoom: the window and its note go with the cell view", async () => {
  const p = page();
  await launch(p);
  stubStage(p);
  zoom(p, ["1", "1"], ["2", "2"]);
  await p.app.settled();
  wheel(p, -100, 300, 300);
  await p.app.settled();
  zoom(p, ["0", "1"], ["0", "1"]);
  await p.app.settled();
  assert.ok(!visible(note(p)), "the window's note is gone with several cells");
  assert.equal(p.doc.querySelector('[role="group"][aria-label="metric zoom controls"]'), null);
});

import { test } from "node:test";
import assert from "node:assert/strict";
import { parseHTML } from "linkedom";
import { MockBackend } from "./backend.ts";
import { mount, type App } from "./ui.ts";

// The map's cells as controls (U2): rows, names, one cell in the tab order, the arrows, and Enter/Space.

interface Page { doc: Document; app: App; backend: MockBackend; q: (sel: string) => HTMLElement; all: (sel: string) => HTMLElement[] }

function page(tickMs = 0, size = { rows: 4, cols: 5 }): Page {
  const { document } = parseHTML('<!doctype html><html><body><main id="app"></main></body></html>');
  const doc = document as unknown as Document;
  const backend = new MockBackend({ tickMs, rows: size.rows, cols: size.cols });
  const app = mount(doc, doc.getElementById("app") as HTMLElement, backend);
  const q = (sel: string): HTMLElement => {
    const e = doc.querySelector(sel);
    assert.ok(e, `missing ${sel}`);
    return e as HTMLElement;
  };
  return { doc, app, backend, q, all: (sel) => [...doc.querySelectorAll(sel)] as HTMLElement[] };
}

const label = (name: string): string => `[aria-label="${name}"]`;
const cell = (p: Page, row: number, col: number): HTMLElement => p.q(`[role="gridcell"][data-row="${row}"][data-col="${col}"]`);
const stops = (p: Page): string[] => p.all('[role="gridcell"][tabindex="0"]').map((c) => `${c.getAttribute("data-row")},${c.getAttribute("data-col")}`);

async function launch(p: Page): Promise<void> {
  p.q(label("launch form")).dispatchEvent(new (p.doc.defaultView as unknown as typeof globalThis).Event("submit", { cancelable: true }));
  await p.app.settled();
}

function keydown(p: Page, target: HTMLElement, key: string): void {
  const Ev = (p.doc.defaultView as unknown as typeof globalThis).Event;
  const ev = new Ev("keydown", { bubbles: true, cancelable: true }) as Event & { key: string };
  Object.defineProperty(ev, "key", { value: key });
  target.dispatchEvent(ev);
}

/** Records the focus the element is given (linkedom keeps no focus of its own). */
function spyFocus(e: HTMLElement): () => boolean {
  let focused = false;
  (e as unknown as { focus: () => void }).focus = () => { focused = true; };
  return () => focused;
}

test("U2: the map is rows (role=row) of cells, and each cell has a name with its row, column and adults", async () => {
  const p = page();
  await launch(p);
  await p.app.settled();
  const rows = p.all('[role="grid"] > [role="row"]');
  assert.equal(rows.length, 4);
  for (const r of rows) assert.equal(r.querySelectorAll('[role="gridcell"]').length, 5);
  const c = cell(p, 3, 4);
  const adults = c.getAttribute("data-adults");
  assert.equal(c.getAttribute("aria-label"), `fila 3, columna 4, ${adults} ${adults === "1" ? "adulto" : "adultos"}`);
});

test("U2: exactly one cell is in the tab order at first: the first one of the view", async () => {
  const p = page();
  await launch(p);
  assert.deepEqual(stops(p), ["0,0"]);
  assert.equal(cell(p, 0, 1).getAttribute("tabindex"), "-1");
});

test("U2: the arrow keys move the tab stop and the focus between cells, and stop at the edges", async () => {
  const p = page();
  await launch(p);
  const right = cell(p, 0, 1);
  const focused = spyFocus(right);
  keydown(p, cell(p, 0, 0), "ArrowRight");
  assert.deepEqual(stops(p), ["0,1"]);
  assert.equal(focused(), true);
  keydown(p, right, "ArrowDown");
  assert.deepEqual(stops(p), ["1,1"]);
  keydown(p, cell(p, 1, 1), "End");
  assert.deepEqual(stops(p), ["1,4"]);
  keydown(p, cell(p, 1, 4), "ArrowRight");
  assert.deepEqual(stops(p), ["1,4"], "no cell past the last column");
  keydown(p, cell(p, 1, 4), "Home");
  assert.deepEqual(stops(p), ["1,0"]);
});

test("U2: Enter and Space on a cell open its menu (U1)", async () => {
  const p = page();
  await launch(p);
  keydown(p, cell(p, 2, 2), "Enter");
  assert.equal(p.q('[role="dialog"][aria-label="cell menu"]').getAttribute("data-row"), "2");
  p.q('[aria-label="cell menu"] [data-action="close"]').click();
  keydown(p, cell(p, 1, 3), " ");
  assert.equal(p.q('[role="dialog"][aria-label="cell menu"]').getAttribute("data-col"), "3");
});

test("U2: the tab stop stays on its cell while the map is updated", async () => {
  const p = page();
  await launch(p);
  cell(p, 2, 2).click();
  p.q('[aria-label="cell menu"] [data-action="close"]').click();
  assert.deepEqual(stops(p), ["2,2"]);
  p.q(label("continue")).click();
  await p.app.settled();
  for (let i = 0; i < 400 && Number(p.q('[role="status"]').getAttribute("data-day")) < 2; i++) await new Promise((r) => setTimeout(r, 5));
  await p.app.settled();
  assert.ok(Number(p.q('[role="status"]').getAttribute("data-day")) >= 2, "the map was updated");
  assert.deepEqual(stops(p), ["2,2"]);
});

test("P4: each cell has a title with its row, column and adults, so the value shows on hover", async () => {
  // an aggregate view: more than 36 cells (above that the view shows individuals, which have their own tooltip)
  const p = page(0, { rows: 8, cols: 8 });
  await launch(p);
  for (const c of p.all('[role="gridcell"]')) {
    const row = c.getAttribute("data-row");
    const col = c.getAttribute("data-col");
    const adults = c.getAttribute("data-adults");
    assert.equal(c.getAttribute("title"), `row ${row}, column ${col}: ${adults} ${adults === "1" ? "adult" : "adults"}`);
  }
  assert.equal(p.all('[role="gridcell"][title]').length, p.all('[role="gridcell"]').length);
});

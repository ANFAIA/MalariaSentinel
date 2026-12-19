import { test } from "node:test";
import assert from "node:assert/strict";
import { parseHTML } from "linkedom";
import { MockBackend } from "./backend.ts";
import { mount, type App } from "./ui.ts";

// The scale on the page (ui.ts, scale.ts): the bar of the view's true length, the size of the cell, and the metric zoom of
// one cell (its buttons, its keys, its note). The stage has no layout in the tests: its size is stubbed, and the canvas
// draws nothing (a context that ignores every call), as in ui.zoom.test.ts.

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

async function launch(p: Page): Promise<void> {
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

function key(p: Page, k: string): void {
  const ev = new (Ev(p))("keydown", { bubbles: true, cancelable: true });
  Object.defineProperty(ev, "key", { value: k });
  p.q(label("zoom controls")).dispatchEvent(ev);
}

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

test("one cell: the bar is in metres, and the metric zoom is offered only there", async () => {
  const p = page();
  await launch(p);
  stubStage(p);
  zoom(p, ["1", "1"], ["2", "2"]);
  await p.app.settled();
  // one cell of 1 km in 600 px: 1,67 m a px, a bar of 120 px is 200 m
  assert.equal(bar(p).getAttribute("data-m"), "200");
  assert.equal(bar(p).getAttribute("data-px"), "120.0");
  assert.ok(visible(p.q('[role="group"][aria-label="metric zoom controls"]')));
  assert.ok(visible(p.q(label("metric zoom"))), "the metric zoom is offered");
  assert.ok(!visible(p.q(label("metric zoom in"))), "its controls wait for it");
});

test("the metric zoom: its window is at its real size, the bar follows it, and Escape goes back to the cell", async () => {
  const p = page();
  await launch(p);
  stubStage(p);
  zoom(p, ["1", "1"], ["2", "2"]);
  await p.app.settled();
  p.q(label("metric zoom")).click();
  await p.app.settled();
  assert.ok(visible(p.q('[aria-label="metric window"]')), "the note of the window");
  assert.match(p.q('[aria-label="metric window"]').textContent ?? "", /a window 1 km × 1 km of the cell/);
  assert.ok(!visible(p.q(label("metric zoom"))), "the metric zoom is on");
  // zoom in: the window is 500 m, and 600 px hold it at 0,83 m a px: a bar of 120 px is 100 m
  p.q(label("metric zoom in")).click();
  await p.app.settled();
  assert.equal(bar(p).getAttribute("data-m"), "100");
  assert.match(p.q('[aria-label="metric window"]').textContent ?? "", /a window 500 m × 500 m/);
  // a pan east moves the window a quarter of its side, and it stays inside the cell
  p.q(label("metric pan east")).click();
  await p.app.settled();
  assert.match(p.q('[aria-label="metric window"]').textContent ?? "", /375 m east and 250 m south/);
  // the keys: - zooms out; Escape leaves the metric zoom
  key(p, "-");
  await p.app.settled();
  assert.equal(bar(p).getAttribute("data-m"), "200");
  key(p, "Escape");
  await p.app.settled();
  assert.ok(!visible(p.q('[aria-label="metric window"]')), "the window's note is gone");
  assert.ok(visible(p.q(label("metric zoom"))), "the metric zoom is offered again");
  assert.equal(bar(p).getAttribute("data-m"), "200");
});

test("the keys + and 0 of the metric zoom work while it is on", async () => {
  const p = page();
  await launch(p);
  stubStage(p);
  zoom(p, ["1", "1"], ["2", "2"]);
  await p.app.settled();
  p.q(label("metric zoom")).click();
  await p.app.settled();
  key(p, "+");
  await p.app.settled();
  assert.equal(bar(p).getAttribute("data-m"), "100");
  key(p, "0");
  await p.app.settled();
  assert.equal(bar(p).getAttribute("data-m"), "200");
});

test("a zoom to more cells leaves the metric zoom: its controls go with the cell view", async () => {
  const p = page();
  await launch(p);
  stubStage(p);
  zoom(p, ["1", "1"], ["2", "2"]);
  await p.app.settled();
  p.q(label("metric zoom")).click();
  await p.app.settled();
  zoom(p, ["0", "1"], ["0", "1"]);
  await p.app.settled();
  assert.ok(!visible(p.q('[role="group"][aria-label="metric zoom controls"]')), "the metric controls are hidden with several cells");
  assert.ok(!visible(p.q('[aria-label="metric window"]')));
});

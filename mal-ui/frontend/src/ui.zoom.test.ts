import { test } from "node:test";
import assert from "node:assert/strict";
import { parseHTML } from "linkedom";
import { MockBackend } from "./backend.ts";
import { mount, type App } from "./ui.ts";
import { zoomRange, zoomWhole } from "./test-zoom.ts";

// The zoom of the map without the numeric fields (2026-12-20: the "Precise zoom" block is retired). A range of cells is
// taken by the keyboard (Shift+Enter on two cells, in either order); the whole territory by "Show whole map" or Escape.
// The zoom by the wheel and the drag is in ui.scale.test.ts.

interface Page { doc: Document; app: App; backend: MockBackend; q: (sel: string) => HTMLElement; all: (sel: string) => HTMLElement[] }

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
  return { doc, app, backend, q, all: (sel) => [...doc.querySelectorAll(sel)] as HTMLElement[] };
}

const label = (name: string): string => `[aria-label="${name}"]`;

async function launch(p: Page): Promise<void> {
  p.q(label("launch form")).dispatchEvent(new (p.doc.defaultView as unknown as typeof globalThis).Event("submit", { cancelable: true }));
  await p.app.settled();
}

/** The cells the map holds, as "row,col" (sorted). */
const held = (p: Page): string[] => p.all('[role="gridcell"]')
  .map((c) => `${c.getAttribute("data-row")},${c.getAttribute("data-col")}`).sort();

test("U3 (2026-12-20): a range of cells is taken by the keyboard, and its corners give the same range in either order", async () => {
  const p = page();
  await launch(p);
  assert.equal(p.all('[role="gridcell"]').length, 20);
  zoomRange(p, ["3", "1"], ["0", "4"]);   // rows 1 to 3, columns 0 to 4: the corners read backwards
  await p.app.settled();
  assert.equal(p.all('[role="gridcell"]').length, 15);
  assert.equal(p.doc.querySelector('[role="alert"]'), null, "not an error");
});

test("U3 (2026-12-20): Show whole map returns to every cell, and Escape does the same", async () => {
  const p = page();
  await launch(p);
  zoomRange(p, ["0", "1"], ["0", "1"]);
  await p.app.settled();
  assert.equal(p.all('[role="gridcell"]').length, 4);
  zoomWhole(p);
  await p.app.settled();
  assert.equal(p.all('[role="gridcell"]').length, 20);
  zoomRange(p, ["2", "2"], ["3", "3"]);
  await p.app.settled();
  assert.deepEqual(held(p), ["2,3"]);
  const ev = new (p.doc.defaultView as unknown as typeof globalThis).Event("keydown", { bubbles: true, cancelable: true });
  Object.defineProperty(ev, "key", { value: "Escape" });
  p.q(label("map")).dispatchEvent(ev);
  await p.app.settled();
  assert.equal(p.all('[role="gridcell"]').length, 20, "Escape goes back to the whole map");
});

test("U3 (2026-12-20): the page has no numeric zoom fields and no zoom buttons: the wheel, the drag and the keys zoom the map", async () => {
  const p = page();
  await launch(p);
  for (const name of ["zoom rows from", "zoom rows to", "zoom columns from", "zoom columns to", "zoom", "zoom out", "zoom controls"]) {
    assert.equal(p.doc.querySelector(label(name)), null, `no "${name}"`);
  }
  assert.equal(p.doc.querySelector("details.precise-zoom"), null, "the precise zoom block is retired");
  assert.ok(p.doc.querySelector(label("show whole map")), "Show whole map stays");
});

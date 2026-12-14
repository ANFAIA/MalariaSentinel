import { test } from "node:test";
import assert from "node:assert/strict";
import { parseHTML } from "linkedom";
import { MockBackend } from "./backend.ts";
import { mount, type App } from "./ui.ts";

// The addition (U5): the hint follows the state and names the row and column chosen; the positions read in words.

interface Page { doc: Document; app: App; q: (sel: string) => HTMLElement; all: (sel: string) => HTMLElement[] }

function page(): Page {
  const { document } = parseHTML('<!doctype html><html><body><main id="app"></main></body></html>');
  const doc = document as unknown as Document;
  const app = mount(doc, doc.getElementById("app") as HTMLElement, new MockBackend({ tickMs: 0, rows: 4, cols: 5 }));
  const q = (sel: string): HTMLElement => {
    const e = doc.querySelector(sel);
    assert.ok(e, `missing ${sel}`);
    return e as HTMLElement;
  };
  return { doc, app, q, all: (sel) => [...doc.querySelectorAll(sel)] as HTMLElement[] };
}

const label = (name: string): string => `[aria-label="${name}"]`;
const hint = (p: Page): string => p.q(`form[aria-label="add form"] p.help`).textContent ?? "";

test("U5: the hint asks for a cell, then names the row and column chosen", async () => {
  const p = page();
  p.q(label("launch form")).dispatchEvent(new (p.doc.defaultView as unknown as typeof globalThis).Event("submit", { cancelable: true }));
  await p.app.settled();
  p.q('[aria-label="edit tools"] [aria-label="add"]').click();
  await p.app.settled();
  assert.equal(hint(p), "Choose a cell on the map: click it.");
  (p.q('[role="gridcell"][data-row="0"][data-col="3"]')).click();
  await p.app.settled();
  assert.equal(hint(p), "Cell row 0, column 3. Click inside the cell to place each position.");
});

test("U5: each position is listed in words by its third of the cell, and the hint counts them", async () => {
  const p = page();
  p.q(label("launch form")).dispatchEvent(new (p.doc.defaultView as unknown as typeof globalThis).Event("submit", { cancelable: true }));
  await p.app.settled();
  p.q('[aria-label="edit tools"] [aria-label="add"]').click();
  p.q('[role="gridcell"][data-row="0"][data-col="3"]').click();
  await p.app.settled();
  // the placement cell has a box in the page: 100 px square at the origin (the page has no layout in the tests)
  const cellEl = p.q('[aria-label="placement cell"]') as unknown as { getBoundingClientRect: () => object };
  cellEl.getBoundingClientRect = () => ({ left: 0, top: 0, width: 100, height: 100 });
  const Ev = (p.doc.defaultView as unknown as typeof globalThis).Event;
  const click = (x: number, y: number): void => {
    const ev = new Ev("click", { bubbles: true, cancelable: true });
    Object.defineProperty(ev, "clientX", { value: x });
    Object.defineProperty(ev, "clientY", { value: y });
    p.q('[aria-label="placement"]').dispatchEvent(ev);
  };
  click(50, 50);
  assert.equal(p.all('[aria-label="pending positions"] li')[0]?.textContent, "position 1, center");
  assert.equal(p.all('[aria-label="pending positions"] li')[0]?.getAttribute("data-fx"), "0.5000");
  assert.equal(hint(p), "Cell row 0, column 3. 1 position placed. Click inside the cell to add another.");
  click(5, 5);
  const items = p.all('[aria-label="pending positions"] li').map((li) => li.textContent);
  assert.deepEqual(items, ["position 1, center", "position 2, northwest"]);
  assert.equal(hint(p), "Cell row 0, column 3. 2 positions placed. Click inside the cell to add another.");
});

// P3: confirming an addition with no cell chosen says so beside the form, and the focus goes to the map.

test("P3: confirming an addition with no cell chosen shows an alert in the add form and moves the focus to the map", async () => {
  const p = page();
  p.q(label("launch form")).dispatchEvent(new (p.doc.defaultView as unknown as typeof globalThis).Event("submit", { cancelable: true }));
  await p.app.settled();
  p.q('[aria-label="edit tools"] [aria-label="add"]').click();
  await p.app.settled();
  const stop = p.q('[role="gridcell"][tabindex="0"]');
  let focused = false;
  (stop as unknown as { focus: () => void }).focus = () => { focused = true; };
  p.q(label("confirm add")).click();
  await p.app.settled();
  const alert = p.q('form[aria-label="add form"] [role="alert"]');
  assert.equal(alert.getAttribute("data-reason"), "choose a cell first");
  assert.equal(alert.getAttribute("data-option"), "cell");
  assert.equal(p.all('[role="alert"]').length, 1, "the only alert of the page");
  assert.equal(focused, true, "the focus goes to the map");
});

test("P3: the alert of the addition goes at the next action", async () => {
  const p = page();
  p.q(label("launch form")).dispatchEvent(new (p.doc.defaultView as unknown as typeof globalThis).Event("submit", { cancelable: true }));
  await p.app.settled();
  p.q('[aria-label="edit tools"] [aria-label="add"]').click();
  p.q(label("confirm add")).click();
  await p.app.settled();
  assert.equal(p.all('[role="alert"]').length, 1);
  p.q('[role="gridcell"][data-row="0"][data-col="3"]').click();
  await p.app.settled();
  assert.equal(p.all('[role="alert"]').length, 0);
});

test("U11: a typed position is listed like a click inside the cell; a position outside it is refused", async () => {
  const p = page();
  p.q(label("launch form")).dispatchEvent(new (p.doc.defaultView as unknown as typeof globalThis).Event("submit", { cancelable: true }));
  await p.app.settled();
  p.q('[aria-label="edit tools"] [aria-label="add"]').click();
  p.q('[role="gridcell"][data-row="0"][data-col="3"]').click();
  await p.app.settled();
  const set = (name: string, v: string): void => {
    (p.q(label(name)) as HTMLInputElement).value = v;
  };
  set("add x in cell", "0.25");
  set("add y in cell", "0.75");
  p.q(label("add position")).click();
  await p.app.settled();
  const item = p.q('[aria-label="pending positions"] li');
  assert.equal(item.getAttribute("data-fx"), "0.2500");
  assert.equal(item.getAttribute("data-fy"), "0.7500");
  set("add x in cell", "1.5");
  set("add y in cell", "0.2");
  p.q(label("add position")).click();
  await p.app.settled();
  assert.equal(p.all('[aria-label="pending positions"] li').length, 1, "the refused position is not placed");
  assert.equal(p.q('[role="alert"]').getAttribute("data-reason"), "position outside the cell");
});

test("U11: with the view on the cell being added to, the placement frame is that cell, drawn (data-drawn)", async () => {
  const p = page();
  p.q(label("launch form")).dispatchEvent(new (p.doc.defaultView as unknown as typeof globalThis).Event("submit", { cancelable: true }));
  await p.app.settled();
  // the view on one cell (the zoom fields), then the addition of that cell
  (p.q(label("zoom rows from")) as HTMLInputElement).value = "0";
  (p.q(label("zoom rows to")) as HTMLInputElement).value = "0";
  (p.q(label("zoom columns from")) as HTMLInputElement).value = "3";
  (p.q(label("zoom columns to")) as HTMLInputElement).value = "3";
  p.q(label("zoom")).click();
  await p.app.settled();
  assert.equal(p.q('[aria-label="placement"]').hasAttribute("data-drawn"), false, "no addition yet");
  p.q('[aria-label="edit tools"] [aria-label="add"]').click();
  p.q('[role="gridcell"][data-row="0"][data-col="3"]').click();
  await p.app.settled();
  assert.equal(p.q('[aria-label="placement"]').hasAttribute("data-drawn"), true);
  assert.equal(p.q('[aria-label="placement"]').getAttribute("data-row"), "0");
});

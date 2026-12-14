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
  assert.equal(hint(p), "Elige una celda del mapa: haz clic en ella.");
  (p.q('[role="gridcell"][data-row="0"][data-col="3"]')).click();
  await p.app.settled();
  assert.equal(hint(p), "Celda fila 0, columna 3. Haz clic dentro de la celda para colocar cada posición.");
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
  assert.equal(p.all('[aria-label="pending positions"] li')[0]?.textContent, "posición 1, centro");
  assert.equal(p.all('[aria-label="pending positions"] li')[0]?.getAttribute("data-fx"), "0.5000");
  assert.equal(hint(p), "Celda fila 0, columna 3. 1 posición colocada. Haz clic dentro de la celda para añadir otra.");
  click(5, 5);
  const items = p.all('[aria-label="pending positions"] li').map((li) => li.textContent);
  assert.deepEqual(items, ["posición 1, centro", "posición 2, noroeste"]);
  assert.equal(hint(p), "Celda fila 0, columna 3. 2 posiciones colocadas. Haz clic dentro de la celda para añadir otra.");
});

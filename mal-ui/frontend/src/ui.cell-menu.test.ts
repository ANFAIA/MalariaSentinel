import { test } from "node:test";
import assert from "node:assert/strict";
import { parseHTML } from "linkedom";
import { MockBackend } from "./backend.ts";
import { mount, type App } from "./ui.ts";

// The cell menu (U1): a click on a cell in view mode opens a bubble beside it; Escape closes it and gives the focus back.

interface Page { doc: Document; app: App; backend: MockBackend; q: (sel: string) => HTMLElement; all: (sel: string) => HTMLElement[] }

function page(tickMs = 0): Page {
  const { document } = parseHTML('<!doctype html><html><body><main id="app"></main></body></html>');
  const doc = document as unknown as Document;
  const backend = new MockBackend({ tickMs, rows: 4, cols: 5 });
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
const menu = (p: Page): HTMLElement | null => p.doc.querySelector('[role="dialog"][aria-label="cell menu"]') as HTMLElement | null;
const action = (p: Page, name: string): HTMLElement => p.q(`[aria-label="cell menu"] [data-action="${name}"]`);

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

test("U1: a click on a cell in view mode opens a menu with four actions, beside the cell", async () => {
  const p = page();
  await launch(p);
  cell(p, 1, 2).click();
  const box = menu(p);
  assert.ok(box, "the menu is open");
  assert.equal(box.getAttribute("role"), "dialog");
  assert.equal(box.getAttribute("data-row"), "1");
  assert.equal(box.getAttribute("data-col"), "2");
  assert.deepEqual(
    [...box.querySelectorAll("button")].map((b) => b.getAttribute("data-action")),
    ["zoom", "individuals", "add", "close"],
  );
  assert.equal(box.querySelector("button[data-action=zoom]")?.textContent, "Zoom to this cell");
  assert.equal(box.querySelector("button[data-action=add]")?.textContent, "Add here");
  assert.equal(box.querySelector("button[data-action=close]")?.textContent, "Close");
  assert.equal(box.querySelector(".cell-menu-title")?.textContent, "row 1, column 2: 0 adults");
  assert.match(box.getAttribute("style") ?? "", /left:/);
  assert.ok(box.hasAttribute("data-side"));
});

test("U1: the numeric zoom fields stay and the menu's zoom sets them and shows only that cell", async () => {
  const p = page();
  await launch(p);
  cell(p, 1, 2).click();
  action(p, "zoom").click();
  await p.app.settled();
  assert.equal(menu(p), null, "the menu closes");
  assert.equal((p.q(label("zoom rows from")) as HTMLInputElement).value, "1");
  assert.equal((p.q(label("zoom rows to")) as HTMLInputElement).value, "1");
  assert.equal((p.q(label("zoom columns from")) as HTMLInputElement).value, "2");
  assert.equal((p.q(label("zoom columns to")) as HTMLInputElement).value, "2");
  assert.equal(p.all('[role="gridcell"]').length, 1);
  assert.ok(p.doc.querySelector('[role="gridcell"][data-row="1"][data-col="2"]'));
});

test("U1: Escape closes the menu and gives the focus back to its cell", async () => {
  const p = page();
  await launch(p);
  const c = cell(p, 2, 3);
  c.click();
  let focusedCell = "";
  // the cell element is the one that was clicked: record the focus it is given
  (c as unknown as { focus: () => void }).focus = () => { focusedCell = `${c.getAttribute("data-row")},${c.getAttribute("data-col")}`; };
  keydown(p, action(p, "zoom"), "Escape");
  assert.equal(menu(p), null, "the menu is closed");
  assert.equal(focusedCell, "2,3");
});

test("U1: Close closes the menu and gives the focus back to its cell", async () => {
  const p = page();
  await launch(p);
  const c = cell(p, 0, 0);
  c.click();
  let focused = false;
  (c as unknown as { focus: () => void }).focus = () => { focused = true; };
  action(p, "close").click();
  assert.equal(menu(p), null);
  assert.equal(focused, true);
});

test("U1: Add here opens the add mode with that cell chosen", async () => {
  const p = page();
  await launch(p);
  cell(p, 0, 3).click();
  action(p, "add").click();
  await p.app.settled();
  assert.equal(menu(p), null);
  assert.equal(p.q(label("add form")).hasAttribute("hidden"), false);
  const placement = p.q(label("placement"));
  assert.equal(placement.getAttribute("data-row"), "0");
  assert.equal(placement.getAttribute("data-col"), "3");
  assert.equal(placement.hasAttribute("hidden"), false);
  assert.equal(p.q('[role="grid"]').hasAttribute("data-zoomed"), true);
});

test("U1: Add here is not offered while the simulation runs (it is an edit)", async () => {
  const p = page(200);
  await launch(p);
  cell(p, 1, 1).click();
  assert.equal(action(p, "add").hasAttribute("hidden"), false, "offered while idle");
  p.q(label("continue")).click();
  await p.app.settled();
  assert.equal(p.q('[role="status"]').getAttribute("data-state"), "running");
  assert.equal(action(p, "add").hasAttribute("hidden"), true, "hidden while running");
  p.q(label("pause")).click();
  for (let i = 0; i < 400 && p.q('[role="status"]').getAttribute("data-state") !== "paused"; i++) await new Promise((r) => setTimeout(r, 5));
  await p.app.settled();
});

test("U1: a second click on another cell moves the menu to that cell", async () => {
  const p = page();
  await launch(p);
  cell(p, 0, 0).click();
  cell(p, 3, 4).click();
  assert.equal(p.all('[aria-label="cell menu"]').length, 1);
  assert.equal(menu(p)?.getAttribute("data-row"), "3");
  assert.equal(menu(p)?.getAttribute("data-col"), "4");
});

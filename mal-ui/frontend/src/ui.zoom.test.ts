import { test } from "node:test";
import assert from "node:assert/strict";
import { parseHTML } from "linkedom";
import { MockBackend } from "./backend.ts";
import { mount, type App } from "./ui.ts";

// The zoom fields (U3): a range read backwards is refused with a message; a range past the map is clipped, or says
// that the view is empty. The fields and their labels are the contract's (section 4).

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

function zoom(p: Page, rows: [string, string], cols: [string, string]): void {
  (p.q(label("zoom rows from")) as HTMLInputElement).value = rows[0];
  (p.q(label("zoom rows to")) as HTMLInputElement).value = rows[1];
  (p.q(label("zoom columns from")) as HTMLInputElement).value = cols[0];
  (p.q(label("zoom columns to")) as HTMLInputElement).value = cols[1];
  p.q(label("zoom")).click();
}

const alertOf = (p: Page): HTMLElement | null => p.doc.querySelector('[role="alert"]') as HTMLElement | null;

test("U3: rows read backwards are refused with a message, the fields marked, and the map keeps its view", async () => {
  const p = page();
  await launch(p);
  await p.app.settled();
  assert.equal(p.all('[role="gridcell"]').length, 20);
  zoom(p, ["3", "1"], ["0", "4"]);
  await p.app.settled();
  const alert = alertOf(p);
  assert.ok(alert, "an alert");
  assert.equal(alert.getAttribute("role"), "alert");
  assert.equal(alert.textContent, "rows: the first number must be less than or equal to the second");
  assert.equal(p.q(label("zoom rows from")).getAttribute("aria-invalid"), "true");
  assert.equal(p.q(label("zoom rows to")).getAttribute("aria-invalid"), "true");
  assert.equal(p.q(label("zoom columns from")).hasAttribute("aria-invalid"), false);
  assert.equal(p.all('[role="gridcell"]').length, 20, "the view is unchanged");
});

test("U3: columns read backwards get their own message", async () => {
  const p = page();
  await launch(p);
  zoom(p, ["0", "1"], ["4", "2"]);
  await p.app.settled();
  assert.equal(alertOf(p)?.textContent, "columns: the first number must be less than or equal to the second");
});

test("U3: a range that ends past the map is clipped to it, and the note says so", async () => {
  const p = page();
  await launch(p);
  zoom(p, ["2", "9"], ["0", "1"]);
  await p.app.settled();
  assert.equal(alertOf(p), null, "not an error");
  assert.equal(p.all('[role="gridcell"]').length, 4, "rows 2 and 3, columns 0 and 1");
  assert.equal(p.q(".zoom-note").textContent, "the range is clipped to the size of the territory: rows 2 to 3");
});

test("U3: a range that starts past the map holds no cell, and the view says it is empty", async () => {
  const p = page();
  await launch(p);
  zoom(p, ["6", "7"], ["0", "1"]);
  await p.app.settled();
  assert.equal(p.all('[role="gridcell"]').length, 0);
  assert.match(p.q(".zoom-note").textContent ?? "", /^empty view: rows 6 to 7 outside the territory/);
});

test("U3: a zoom that shows as asked has no message, and zooming out clears the note", async () => {
  const p = page();
  await launch(p);
  zoom(p, ["2", "9"], ["0", "1"]);
  await p.app.settled();
  assert.ok(p.doc.querySelector(".zoom-note"));
  zoom(p, ["0", "1"], ["0", "1"]);
  await p.app.settled();
  assert.equal(p.doc.querySelector(".zoom-note"), null);
  assert.equal(alertOf(p), null);
  p.q(label("zoom out")).click();
  await p.app.settled();
  assert.equal(p.all('[role="gridcell"]').length, 20);
});

test("M2: a missing number names its range, and only the empty field is marked", async () => {
  const p = page();
  await launch(p);
  zoom(p, ["0", "1"], ["", "2"]);
  await p.app.settled();
  assert.equal(alertOf(p)?.textContent, "columns: enter a number");
  assert.equal(alertOf(p)?.getAttribute("data-option"), "zoom");
  assert.equal(p.q(label("zoom columns from")).getAttribute("aria-invalid"), "true");
  assert.equal(p.q(label("zoom columns to")).hasAttribute("aria-invalid"), false);
  assert.equal(p.q(label("zoom rows from")).hasAttribute("aria-invalid"), false);
  assert.equal(p.all('[role="gridcell"]').length, 20, "the view is unchanged");
});

test("M2: a range read backwards with an empty range beside it shows both messages, and marks its fields", async () => {
  const p = page();
  await launch(p);
  zoom(p, ["3", "1"], ["", ""]);
  await p.app.settled();
  assert.equal(
    alertOf(p)?.textContent,
    "rows: the first number must be less than or equal to the second. columns: enter a number",
  );
  assert.equal(p.q(label("zoom rows from")).getAttribute("aria-invalid"), "true");
  assert.equal(p.q(label("zoom rows to")).getAttribute("aria-invalid"), "true");
  assert.equal(p.q(label("zoom columns from")).getAttribute("aria-invalid"), "true");
  assert.equal(p.q(label("zoom columns to")).getAttribute("aria-invalid"), "true");
  assert.equal(p.all('[role="gridcell"]').length, 20, "the view is unchanged");
});

test("M2: a backwards range is reported even when the other range holds an invalid value", async () => {
  const p = page();
  await launch(p);
  zoom(p, ["-1", "2"], ["4", "2"]);
  await p.app.settled();
  assert.equal(
    alertOf(p)?.textContent,
    "zoom needs whole cell numbers from 0. columns: the first number must be less than or equal to the second",
  );
  assert.equal(p.q(label("zoom rows from")).getAttribute("aria-invalid"), "true");
  assert.equal(p.q(label("zoom columns from")).getAttribute("aria-invalid"), "true");
});

test("U3: a value that is not a whole number from 0 is still refused with its alert", async () => {
  const p = page();
  await launch(p);
  zoom(p, ["-1", "2"], ["0", "1"]);
  await p.app.settled();
  assert.equal(alertOf(p)?.textContent, "zoom needs whole cell numbers from 0");
  assert.equal(p.q(label("zoom rows from")).getAttribute("aria-invalid"), "true");
});

test("zoomed on individuals, the cells carry no title: the individual's tooltip is not covered by the cell's", async () => {
  const p = page();
  await launch(p);
  zoom(p, ["0", "1"], ["0", "1"]);
  await p.app.settled();
  const cells = p.all('[role="gridcell"]');
  assert.ok(cells.length > 0);
  assert.ok(cells.every((c) => !c.hasAttribute("title")), "no title on the cells of the individuals view");
  // the contract's attributes stay
  for (const c of cells) assert.ok(c.getAttribute("aria-label") && c.hasAttribute("data-row") && c.hasAttribute("data-adults"));
});

test("U9: the list of the cell narrows by kind and by the words typed; every entry stays in the page (its controls too)", async () => {
  const p = page();
  await launch(p);
  // two days, then paused: the mock's cells hold adults (none on day 0), editable in paused
  await p.backend.continueRun(2);
  for (let i = 0; i < 400 && p.q('[role="status"]').getAttribute("data-state") !== "paused"; i++) {
    await new Promise((r) => setTimeout(r, 5));
  }
  await p.app.settled();
  // a cell with adults: its mosquitoes are listed with the person of the cell
  const busy = p.all('[role="gridcell"]').find((c) => Number(c.getAttribute("data-adults")) > 0);
  assert.ok(busy, "the mock has a cell with adults");
  const r = busy.getAttribute("data-row"), c = busy.getAttribute("data-col");
  zoom(p, [r ?? "0", r ?? "0"], [c ?? "0", c ?? "0"]);
  await p.app.settled();
  const Ev = (p.doc.defaultView as unknown as typeof globalThis).Event;
  const entries = (): HTMLElement[] => p.all('section[aria-label="individuals"] li[data-kind]');
  // an entry is shown when neither it nor its group is hidden
  const shown = (): string[] => entries()
    .filter((li) => !li.hasAttribute("hidden") && !li.closest("details")?.hasAttribute("hidden"))
    .map((li) => li.getAttribute("data-kind") ?? "");
  const total = entries().length;
  assert.ok(total >= 2, "the cell lists mosquitoes and a person");
  assert.equal(shown().length, total, "nothing is narrowed at first");
  const kind = p.q('[aria-label="individual kind"]') as HTMLSelectElement;
  const choose = (s: HTMLSelectElement, v: string): void => {
    for (const o of s.querySelectorAll("option")) {
      if (o.getAttribute("value") === v) o.setAttribute("selected", ""); else o.removeAttribute("selected");
    }
    s.dispatchEvent(new Ev("change"));
  };
  choose(kind, "person");
  assert.ok(shown().every((k) => k === "person") && shown().length > 0, "only the people, with the kind chosen");
  assert.equal(p.q('details[data-group="mosquito"]').hasAttribute("hidden"), true);
  choose(kind, "all");
  const find = p.q('[aria-label="find individual"]') as HTMLInputElement;
  find.value = "female";
  find.dispatchEvent(new Ev("input"));
  assert.ok(shown().length > 0 && shown().every((k) => k === "mosquito"), "the females are mosquitoes");
  assert.equal(p.q('details[data-group="mosquito"] span.count').textContent?.includes(" of "), true);
  find.value = "zzz-no-entry";
  find.dispatchEvent(new Ev("input"));
  assert.equal(shown().length, 0);
  assert.equal(entries().length, total, "the entries are narrowed, not removed");
  // idle: each entry keeps its remove button, hidden with it
  assert.equal(p.all('section[aria-label="individuals"] button[aria-label="remove"]').length, total);
});

test("U10: a click on an individual drawn in the zoom chooses it: its list entry is marked and its controls are there", async () => {
  const p = page();
  await launch(p);
  await p.backend.continueRun(2);
  for (let i = 0; i < 400 && p.q('[role="status"]').getAttribute("data-state") !== "paused"; i++) {
    await new Promise((r) => setTimeout(r, 5));
  }
  await p.app.settled();
  const busy = p.all('[role="gridcell"]').find((c) => Number(c.getAttribute("data-adults")) > 0);
  assert.ok(busy, "the mock has a cell with adults");
  const r = busy.getAttribute("data-row") ?? "0";
  const c = busy.getAttribute("data-col") ?? "0";
  // no layout in the tests: the stage is a 400 px square, so the pixels of the click are known
  const stage = p.q(".map-stage") as unknown as { getBoundingClientRect: () => object };
  stage.getBoundingClientRect = () => ({ left: 0, top: 0, width: 400, height: 400, right: 400, bottom: 400 });
  Object.defineProperty(stage, "clientWidth", { value: 400 });
  Object.defineProperty(stage, "clientHeight", { value: 400 });
  // a 2D context that draws nothing (linkedom has none): the zoom is drawn, so its individuals can be hit
  const target: Record<PropertyKey, unknown> = {};
  const ctx = new Proxy(target, { get: (t, k) => (k === "measureText" ? () => ({ width: 10 }) : k in t ? t[k] : () => undefined) });
  for (const canvas of p.all("canvas")) (canvas as unknown as { getContext: () => unknown }).getContext = () => ctx;
  zoom(p, [r, r], [c, c]);
  await p.app.settled();
  const Ev = (p.doc.defaultView as unknown as typeof globalThis).Event;
  const clickAt = (x: number, y: number): void => {
    const ev = new Ev("click", { bubbles: true, cancelable: true });
    Object.defineProperty(ev, "clientX", { value: x });
    Object.defineProperty(ev, "clientY", { value: y });
    p.q(".map-stage").dispatchEvent(ev);
  };
  // sweep the stage until a click lands on an individual
  let found = false;
  for (let y = 0; y < 400 && !found; y += 4) {
    for (let x = 0; x < 400 && !found; x += 4) {
      clickAt(x, y);
      found = p.doc.querySelector('section[aria-label="individuals"] li[data-selected="true"]') !== null;
    }
  }
  assert.ok(found, "a click on an individual chooses it");
  const chosen = p.q('section[aria-label="individuals"] li[data-selected="true"]');
  // that click is the individual's, not the cell's: no cell menu
  assert.equal(p.doc.querySelector('[role="dialog"][aria-label="cell menu"]'), null);
  if (chosen.getAttribute("data-kind") === "mosquito") {
    assert.ok(p.doc.querySelector('section[aria-label="individual detail"][data-kind="mosquito"]'), "its detail opens");
  } else {
    assert.ok(chosen.querySelector("select, button, input"), "its controls are on its entry");
  }
});

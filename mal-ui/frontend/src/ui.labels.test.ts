import { test } from "node:test";
import assert from "node:assert/strict";
import { parseHTML } from "linkedom";
import { MockBackend } from "./backend.ts";
import { mount, type App } from "./ui.ts";

// The readable labels of the "Now" panel and of "Options shown" (N2): the technical names stay in the attributes the
// contract fixes (data-metric, data-option, data-value), and the words the reader sees come from data-label and the
// field's label.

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

test("N2: each metric of the Now panel has a readable label and keeps its technical name and its value", async () => {
  const p = page();
  p.q('[aria-label="launch form"]').dispatchEvent(new (p.doc.defaultView as unknown as typeof globalThis).Event("submit", { cancelable: true }));
  await p.app.settled();
  const expected: [string, string][] = [
    ["wet_pools", "Wet pools"], ["pools_with_immatures", "Pools with immatures"], ["females", "Females"], ["people", "People"],
  ];
  for (const [metric, label] of expected) {
    const dd = p.q(`dl[aria-label="now summary"] dd[data-metric="${metric}"]`);
    assert.equal(dd.getAttribute("data-label"), label);
    assert.match(dd.textContent ?? "", /^\d+$/, "the visible text of the metric is its value");
  }
  assert.equal(p.all('dl[aria-label="now summary"] dd').length, 10);
});

test("N2: options shown reads the field's label, the attributes keep the option's name and value", async () => {
  const p = page();
  p.q('[aria-label="launch form"]').dispatchEvent(new (p.doc.defaultView as unknown as typeof globalThis).Event("submit", { cancelable: true }));
  await p.app.settled();
  const dd = p.q('dl[aria-label="options shown"] dd[data-option="seeding_mode"]');
  assert.equal(dd.getAttribute("data-value"), "random-viable");
  assert.equal(dd.textContent, "seeding mode: random-viable");
  assert.equal(p.q('dl[aria-label="options shown"] dd[data-option="population_limit"]').textContent, "population limit: 0");
});

test("N7: a listed person shows its state once, in the state select; without the select the text gives the state", async () => {
  const p = page();
  p.q('[aria-label="launch form"]').dispatchEvent(new (p.doc.defaultView as unknown as typeof globalThis).Event("submit", { cancelable: true }));
  await p.app.settled();
  // one cell in view: its individuals (the mock places one person, id 102, in cell 1,2)
  (p.q('[aria-label="zoom rows from"]') as HTMLInputElement).value = "1";
  (p.q('[aria-label="zoom rows to"]') as HTMLInputElement).value = "1";
  (p.q('[aria-label="zoom columns from"]') as HTMLInputElement).value = "2";
  (p.q('[aria-label="zoom columns to"]') as HTMLInputElement).value = "2";
  p.q('[aria-label="zoom"]').click();
  await p.app.settled();
  const li = p.q('li[data-kind="person"][data-id="102"]');
  assert.equal(li.getAttribute("data-state"), "susceptible");
  // the row's own text (not the options of the select): the id only, the select gives the state
  const own = [...li.childNodes].filter((n) => n.nodeType === 3).map((n) => n.textContent ?? "").join("").trim();
  assert.equal(own, "person 102");
  const select = li.querySelector('select[aria-label="state"]') as HTMLSelectElement;
  assert.ok(select, "the state select");
  assert.equal(select.value, "susceptible");
});

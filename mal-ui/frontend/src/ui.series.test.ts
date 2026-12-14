import { test } from "node:test";
import assert from "node:assert/strict";
import { parseHTML } from "linkedom";
import { MockBackend } from "./backend.ts";
import { mount, type App } from "./ui.ts";

// The population series (N4): the adults and the immatures in two charts, each on its own axis with its marks, and the
// daily list kept as the contract has it (li[data-day] with data-adults, data-eggs, data-larvae, data-pupae).

interface Page { doc: Document; app: App; q: (sel: string) => HTMLElement }

function page(): Page {
  const { document } = parseHTML('<!doctype html><html><body><main id="app"></main></body></html>');
  const doc = document as unknown as Document;
  const app = mount(doc, doc.getElementById("app") as HTMLElement, new MockBackend({ tickMs: 0, rows: 4, cols: 5 }));
  const q = (sel: string): HTMLElement => {
    const e = doc.querySelector(sel);
    assert.ok(e, `missing ${sel}`);
    return e as HTMLElement;
  };
  return { doc, app, q };
}

test("N4: the population series has an adults chart and an immatures chart, each with its axis marks", async () => {
  const p = page();
  p.q('[aria-label="launch form"]').dispatchEvent(new (p.doc.defaultView as unknown as typeof globalThis).Event("submit", { cancelable: true }));
  await p.app.settled();
  p.q('button[aria-label="continue"]').click();
  for (let i = 0; i < 400 && p.q('[role="status"]').getAttribute("data-state") !== "finished"; i++) {
    await new Promise((r) => setTimeout(r, 5));
    await p.app.settled();
  }
  const population = p.q('[aria-label="population series"]');
  const pair = population.querySelector(".chart-pair");
  assert.ok(pair, "the two charts of the population");
  const figures = pair.querySelectorAll("figure.chart-figure");
  assert.equal(figures.length, 2);
  const [adults, immatures] = [...figures] as HTMLElement[];
  assert.equal(adults?.querySelectorAll(".chart .line, .chart circle").length, 1, "the adults chart has one line");
  assert.equal(immatures?.querySelectorAll(".chart .line, .chart circle").length, 3, "the immatures chart has the three lines");
  for (const f of [adults, immatures]) {
    const marks = [...(f?.querySelectorAll("text.axis-mark") ?? [])].map((t) => t.textContent ?? "");
    assert.equal(marks.length, 2);
    assert.equal(marks[1], "0", "zero at the foot");
    assert.match(marks[0] ?? "", /^max \d+$/, "the largest value at the top");
  }
  const svg = pair.querySelector("svg");
  assert.equal(svg?.getAttribute("viewBox"), "0 0 640 220", "taller than before");
  assert.equal(svg?.getAttribute("aria-hidden"), "true");
  // the daily list is as the contract has it
  const day = population.querySelector("li[data-day]") as HTMLElement;
  assert.ok(day, "a day");
  for (const attr of ["data-adults", "data-eggs", "data-larvae", "data-pupae"]) assert.ok(day.hasAttribute(attr), attr);
  p.app.destroy();
});

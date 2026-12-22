import { test } from "node:test";
import assert from "node:assert/strict";
import { parseHTML } from "linkedom";
import { MockBackend } from "./backend.ts";
import { mount, type App } from "./ui.ts";

// The bites per day of the transmission view, as the page shows it: the bites on people and on animals as two lines
// (the animal one dashed) with a key, and in the daily list one item per day with the total and the split.

function page(): { doc: Document; app: App; q: (sel: string) => HTMLElement } {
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

test("the bites chart shows the bites on people and on animals as two lines, and the list splits each day", async () => {
  const p = page();
  const field = p.q('[aria-label="transmission"]') as HTMLInputElement;
  field.checked = true;
  p.q('[aria-label="launch form"]').dispatchEvent(new (p.doc.defaultView as unknown as typeof globalThis).Event("submit", { cancelable: true }));
  await p.app.settled();
  const until = p.q('[aria-label="continue until day"]') as HTMLInputElement;
  until.value = "10";
  p.q('[aria-label="continue until"]').click();
  for (let i = 0; i < 400 && p.q('[role="status"]').getAttribute("data-state") !== "paused"; i++) {
    await new Promise((r) => setTimeout(r, 5));
    await p.app.settled();
  }
  const block = p.q('[aria-label="bites per day series"]');
  const chart = block.querySelector("figure.chart-figure svg.chart");
  assert.ok(chart, "the chart is there");
  const lines = [...chart!.querySelectorAll("polyline.line")];
  assert.equal(lines.length, 2, "two lines: people and animals");
  const dashed = lines.filter((l) => (l.getAttribute("style") ?? "").includes("stroke-dasharray"));
  assert.equal(dashed.length, 1, "one of them dashed: the bites on animals");
  const keys = [...block.querySelectorAll(".chart-key li")].map((li) => li.textContent ?? "");
  assert.ok(keys.some((k) => k.includes("human bites")), "the key names the bites on people");
  assert.ok(keys.some((k) => k.includes("animal bites")), "the key names the bites on animals");

  const items = [...block.querySelectorAll("li[data-day]")] as HTMLElement[];
  assert.ok(items.length > 0);
  for (const li of items) {
    const total = Number(li.getAttribute("data-bites"));
    const people = Number(li.getAttribute("data-bites-human"));
    const animals = Number(li.getAttribute("data-bites-animal"));
    assert.equal(people + animals, total, `day ${li.getAttribute("data-day")}: the split adds up to the total`);
  }
  p.app.destroy();
});

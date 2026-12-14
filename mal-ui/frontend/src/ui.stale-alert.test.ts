import { test } from "node:test";
import assert from "node:assert/strict";
import { parseHTML } from "linkedom";
import { MockBackend } from "./backend.ts";
import { mount, type App } from "./ui.ts";

// M1: every action of the user takes the alert of the previous action away before it starts (contract section 4,
// "Reglas de actualización"). The stale alert is "the day has passed", made by a continue-until to a past day.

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
const alertOf = (p: Page): HTMLElement | null => p.doc.querySelector('[role="alert"]') as HTMLElement | null;

async function until(p: Page, cond: () => boolean): Promise<void> {
  for (let i = 0; i < 400 && !cond(); i++) await new Promise((r) => setTimeout(r, 5));
  assert.ok(cond(), "condition not reached in time");
  await p.app.settled();
}

/** A simulation paused at day 10, then a continue-until to day 4: the alert "the day has passed" is shown. */
async function pausedWithStaleAlert(p: Page): Promise<void> {
  p.q(label("launch form")).dispatchEvent(new (p.doc.defaultView as unknown as typeof globalThis).Event("submit", { cancelable: true }));
  await p.app.settled();
  (p.q(`input${label("continue until day")}`) as HTMLInputElement).value = "10";
  p.q(label("continue until")).click();
  await until(p, () => p.q('[role="status"]').getAttribute("data-state") === "paused");
  await staleAgain(p);
}

async function staleAgain(p: Page): Promise<void> {
  (p.q(`input${label("continue until day")}`) as HTMLInputElement).value = "4";
  p.q(label("continue until")).click();
  await p.app.settled();
  assert.equal(alertOf(p)?.getAttribute("data-reason"), "the day has passed", "the stale alert is shown");
}

test("M1: a zoom to a valid range takes the alert away", async () => {
  const p = page();
  await pausedWithStaleAlert(p);
  (p.q(label("zoom rows from")) as HTMLInputElement).value = "0";
  (p.q(label("zoom rows to")) as HTMLInputElement).value = "1";
  (p.q(label("zoom columns from")) as HTMLInputElement).value = "0";
  (p.q(label("zoom columns to")) as HTMLInputElement).value = "1";
  p.q(label("zoom")).click();
  await p.app.settled();
  assert.equal(alertOf(p), null);
});

test("M1: zoom out takes the alert away", async () => {
  const p = page();
  await pausedWithStaleAlert(p);
  p.q(label("zoom out")).click();
  await p.app.settled();
  assert.equal(alertOf(p), null);
});

test("M1: a zoom refused for its own reason shows that reason, not the stale one", async () => {
  const p = page();
  await pausedWithStaleAlert(p);
  (p.q(label("zoom rows from")) as HTMLInputElement).value = "3";
  (p.q(label("zoom rows to")) as HTMLInputElement).value = "1";
  (p.q(label("zoom columns from")) as HTMLInputElement).value = "0";
  (p.q(label("zoom columns to")) as HTMLInputElement).value = "1";
  p.q(label("zoom")).click();
  await p.app.settled();
  assert.equal(alertOf(p)?.getAttribute("data-option"), "zoom");
  assert.equal(p.doc.querySelectorAll('[role="alert"]').length, 1, "only one alert");
});

test("M1: opening the addition takes the alert away", async () => {
  const p = page();
  await pausedWithStaleAlert(p);
  p.q('[aria-label="edit tools"] [aria-label="add"]').click();
  await p.app.settled();
  assert.equal(alertOf(p), null);
});

test("M1: confirming an addition without a cell takes the alert away", async () => {
  const p = page();
  await pausedWithStaleAlert(p);
  p.q('[aria-label="edit tools"] [aria-label="add"]').click();
  await p.app.settled();
  await staleAgain(p);
  p.q(label("confirm add")).click();
  await p.app.settled();
  // P3: the stale alert is gone, and the addition's own alert ("choose a cell first") is the only one
  assert.equal(alertOf(p)?.getAttribute("data-reason"), "choose a cell first");
  assert.equal(p.doc.querySelectorAll('[role="alert"]').length, 1, "only one alert");
});

test("M1: choosing a cell takes the alert away, and so does opening the set constant form", async () => {
  const p = page();
  await pausedWithStaleAlert(p);
  p.q('[role="gridcell"][data-row="0"][data-col="0"]').click();
  await p.app.settled();
  assert.equal(alertOf(p), null);
  await staleAgain(p);
  p.q('[aria-label="edit tools"] [aria-label="set constant"]').click();
  await p.app.settled();
  assert.equal(alertOf(p), null);
});

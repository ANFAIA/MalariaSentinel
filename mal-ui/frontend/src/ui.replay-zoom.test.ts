import { test } from "node:test";
import assert from "node:assert/strict";
import { parseHTML } from "linkedom";
import type { SimUpdate, Summary } from "./backend.ts";
import type { Census, PoolTable } from "./census.ts";
import { RecordingBackend, type Recording } from "./replay.ts";
import { mount } from "./ui.ts";
import { zoomRange } from "./test-zoom.ts";

// The replayed viewer behaves as the live one when the view is a single cell: it lists that cell's individuals. When the
// recording keeps only a sample of the cell, or none, the page says so (it never shows a smaller list in silence).

const summary = (day: number): Summary => ({
  day, females: 1, males: 1, infectious: 0, eggs: 0, larvae: 0, pupae: 0, wet_pools: 1, pools: 3, pools_with_immatures: 1,
  people: 1, rain_mm: null, temperature_c: 25, moisture_z: 0, transmission: null,
});

const CENSUS: Census = {
  per_cell: 2,
  cells: [{
    cell: [0, 1],
    m: [[7, 1, 3, "host_seeking", "susceptible", 1250, 1750, null, null, 0], [8, 0, 5, "resting", "susceptible", 1500, 1500, null, null, null]],
    m_total: 5, p: [[1, "exposed", 1750, 1250]], p_total: 1, l: [[100, 1, 5, 0, 0]],
  }],
};
const POOLS: PoolTable = { per_cell: 2, cells: [{ cell: [0, 1], total: 3, items: [[100, "open", 1100, 1900, 25], [101, "urban", 1200, 1800, 10]] }] };

function recording(census: boolean): Recording {
  const frame = (i: number): SimUpdate & { census?: Census } => ({
    state: i === 1 ? "finished" : "running", day: i, days_total: 1, summary: summary(i),
    history: Array.from({ length: i }, (_, k) => summary(k + 1)),
    map: { rows: 2, cols: 2, cell_m: 1000, cells: [0, 1, 2, 3].map((k) => ({ row: k >> 1, col: k & 1, adults: 3 + i })) },
    individuals: null, ...(census ? { census: CENSUS } : {}),
  });
  return { id: "Z", version: 2, frames: [frame(0), frame(1)], ...(census ? { pools: POOLS } : {}) };
}

async function zoomed(rec: Recording) {
  const { document } = parseHTML('<!doctype html><html><body><main id="app"></main></body></html>');
  const doc = document as unknown as Document;
  const app = mount(doc, doc.getElementById("app") as HTMLElement, new RecordingBackend(rec, { intervalMs: 0 }), { readOnly: true });
  await app.settled();
  const q = (sel: string): HTMLElement => {
    const e = doc.querySelector(sel);
    assert.ok(e, `missing ${sel}`);
    return e as HTMLElement;
  };
  zoomRange({ doc, q }, [0, 0], [1, 1]);
  await app.settled();
  return { doc, app };
}

test("a replayed viewer zoomed on one cell lists the cell's mosquitoes, people and pools, and says it holds a sample", async () => {
  const { doc, app } = await zoomed(recording(true));
  const section = doc.querySelector('section[aria-label="individuals"]');
  assert.ok(section, "the individuals of the cell are listed");
  assert.equal(section.getAttribute("data-row"), "0");
  assert.equal(section.getAttribute("data-col"), "1");
  assert.equal(section.querySelectorAll('ul[aria-label="mosquitoes"] li').length, 2);
  assert.equal(section.querySelectorAll('ul[aria-label="people"] li').length, 1);
  assert.equal(section.querySelectorAll('ul[aria-label="pools"] li').length, 2);
  assert.equal(section.querySelector('li[data-kind="pool"][data-id="100"]')?.getAttribute("data-wet"), "true");
  const note = section.querySelector('p[aria-label="sample note"]')?.textContent ?? "";
  assert.match(note, /mosquitoes 2 of 5, pools 2 of 3/);
  assert.equal(section.querySelector("[data-no-mosquitoes]"), null);
  app.destroy();
});

test("a recording with no individuals says so when the view is one cell", async () => {
  const { doc, app } = await zoomed(recording(false));
  const section = doc.querySelector('section[aria-label="individuals"]');
  assert.ok(section);
  assert.match(section.querySelector('p[aria-label="sample note"]')?.textContent ?? "", /holds no individuals.*run the scenario again/);
  assert.equal(section.querySelector("[data-no-mosquitoes]"), null, "it does not claim the cell is empty");
  app.destroy();
});

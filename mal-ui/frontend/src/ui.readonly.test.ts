import { test } from "node:test";
import assert from "node:assert/strict";
import { parseHTML } from "linkedom";
import { MockBackend, type MapCell, type SimUpdate, type Summary } from "./backend.ts";
import { RecordingBackend, type Recording } from "./replay.ts";
import { mount } from "./ui.ts";

// The read-only page (scenarios viewer): the launch form, the edit tools, the engine's controls and the per-individual
// edits are not in the page; the map and the summary stay. The default page is unchanged.

const label = (name: string): string => `[aria-label="${name}"]`;

function summary(day: number): Summary {
  return {
    day, females: 10 + day, males: 5, infectious: day % 3, eggs: 100, larvae: 20, pupae: 4, wet_pools: 2, pools: 3,
    pools_with_immatures: 1, people: 50, rain_mm: null, temperature_c: 25, moisture_z: 0.5, transmission: null,
  };
}

function frame(i: number, total: number): SimUpdate {
  const cells: MapCell[] = [];
  for (let row = 0; row < 3; row++) {
    for (let col = 0; col < 3; col++) cells.push({ row, col, adults: i * (row + col + 1) });
  }
  return {
    state: i === total - 1 ? "finished" : "running", day: i, days_total: total, summary: summary(i),
    history: Array.from({ length: i }, (_, k) => summary(k + 1)),
    map: { rows: 3, cols: 3, cells, cell_m: 1000 }, individuals: null,
  };
}

function recording(n: number): Recording {
  return { id: "R-readonly", version: 1, frames: Array.from({ length: n }, (_, i) => frame(i, n)) };
}

function pageDocument(): Document {
  const { document } = parseHTML('<!doctype html><html><body><main id="app"></main></body></html>');
  return document as unknown as Document;
}

test("the default mount still has the launch form, the edit tools and the continue and pause controls", () => {
  const doc = pageDocument();
  mount(doc, doc.getElementById("app") as HTMLElement, new MockBackend({ tickMs: 0, rows: 4, cols: 5 }));
  assert.ok(doc.querySelector(label("launch form")), "launch form");
  assert.ok(doc.querySelector(label("edit tools")), "edit tools");
  assert.ok(doc.querySelector(label("continue")), "continue");
  assert.ok(doc.querySelector(label("pause")), "pause");
});

test("a read-only mount has no launch form, no edit tools and no continue or pause", async () => {
  const doc = pageDocument();
  const root = doc.getElementById("app") as HTMLElement;
  const app = mount(doc, root, new RecordingBackend(recording(5), { intervalMs: 0 }), { readOnly: true });
  await app.settled();
  for (const name of ["launch form", "edit tools", "continue", "pause", "continue until", "toggle launch panel"]) {
    assert.equal(doc.querySelector(label(name)), null, `${name} is not in the read-only page`);
  }
  assert.equal(doc.querySelector('[aria-label="launch"]'), null, "no launch button");
  app.destroy();
});

test("a read-only mount renders the map and the summary of the recording's first frame", async () => {
  const doc = pageDocument();
  const root = doc.getElementById("app") as HTMLElement;
  const backend = new RecordingBackend(recording(5), { intervalMs: 0 });
  const app = mount(doc, root, backend, { readOnly: true });
  await app.settled();
  const map = doc.querySelector(label("map"));
  assert.ok(map, "the map is there");
  const cells = map.querySelectorAll('[role="gridcell"]');
  assert.equal(cells.length, 9, "the nine cells of the 3 by 3 map");
  assert.ok((doc.querySelector(label("now summary"))?.children.length ?? 0) > 0, "the summary is filled");
  assert.equal(doc.querySelector('[role="status"]')?.getAttribute("data-day"), "0", "the first frame, day 0");
  assert.ok(doc.querySelector(label("zoom hint")), "the zoom stays (the wheel and the drag; the hint is shown)");
  app.destroy();
  await backend.close();
});

test("a read-only mount cannot launch: the launch path does nothing", async () => {
  const doc = pageDocument();
  const root = doc.getElementById("app") as HTMLElement;
  const backend = new MockBackend({ tickMs: 0, rows: 4, cols: 5 });
  const launches: unknown[] = [];
  const original = backend.launch.bind(backend);
  backend.launch = (opts) => {
    launches.push(opts);
    return original(opts);
  };
  const app = mount(doc, root, backend, { readOnly: true });
  await app.settled();
  assert.equal(launches.length, 0, "no launch at the start");
  assert.equal(doc.querySelector(label("launch form")), null);
  app.destroy();
});

test("a read-only mount does not repeat the application header; the default mount keeps it", async () => {
  const doc = pageDocument();
  const root = doc.getElementById("app") as HTMLElement;
  const app = mount(doc, root, new RecordingBackend(recording(3), { intervalMs: 0 }), { readOnly: true });
  await app.settled();
  assert.equal(doc.querySelector("header.app-header"), null, "no header inside a tab");
  assert.equal(doc.querySelector("h1"), null, "no MalariaSentinel title either");
  assert.ok(doc.querySelector("div.layout"), "the layout is there");
  app.destroy();

  const live = pageDocument();
  mount(live, live.getElementById("app") as HTMLElement, new MockBackend({ tickMs: 0, rows: 4, cols: 5 }));
  assert.ok(live.querySelector("header.app-header"), "the live page keeps its header");
});

import { test } from "node:test";
import assert from "node:assert/strict";
import { parseHTML } from "linkedom";
import { MockBackend } from "./backend.ts";
import { cellColor, mount, offeredIn, type App } from "./ui.ts";
import { FIELDS } from "./options.ts";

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

function setField(p: Page, name: string, value: string | boolean): void {
  const input = p.q(label(name)) as HTMLInputElement;
  if (typeof value === "boolean") input.checked = value;
  else input.value = value;
}

async function launch(p: Page): Promise<void> {
  p.q(label("launch form")).dispatchEvent(new (p.doc.defaultView as unknown as typeof globalThis).Event("submit", { cancelable: true }));
  await p.app.settled();
}

async function click(p: Page, name: string): Promise<void> {
  p.q(label(name)).click();
  await p.app.settled();
}

async function until(p: Page, cond: () => boolean): Promise<void> {
  for (let i = 0; i < 400 && !cond(); i++) await new Promise((r) => setTimeout(r, 5));
  assert.ok(cond(), "condition not reached in time");
  await p.app.settled();
}

const status = (p: Page): HTMLElement => p.q('[role="status"]');
const state = (p: Page): string | null => status(p).getAttribute("data-state");
const offered = (p: Page, name: string): boolean => p.q(label(name)).getAttribute("data-offered") === "true";

// --- DOM of the contract, row by row -------------------------------------------------------

test("DOM: the launch form has the aria-labelled fields and the launch button", () => {
  const p = page();
  p.q('form[aria-label="launch form"]');
  for (const name of ["region", "year", "month", "seed", "days", "threads", "seeding mode", "transmission", "population limit", "rollouts", "gif"]) {
    p.q(`form[aria-label="launch form"] ${label(name)}`);
  }
  assert.equal(p.q(label("transmission")).getAttribute("type"), "checkbox");
  p.q(`button${label("launch")}`);
});

test("DOM: the form offers every option of malariasim abm, each with its default (options.ts)", () => {
  const p = page();
  for (const fld of FIELDS) {
    const input = p.q(`form[aria-label="launch form"] ${label(fld.label)}`) as HTMLInputElement;
    assert.equal(input.getAttribute("type"), fld.kind === "bool" ? "checkbox" : fld.kind === "text" ? "text" : "number", fld.key);
    if (fld.kind === "bool") assert.equal(input.checked, fld.def === true, fld.key);
    else assert.equal(input.value, String(fld.def), fld.key);
  }
  assert.equal(p.q(label("gif every")).closest("details")?.getAttribute("class"), "advanced");
});

test("DOM: before launching, status is none, day 0 of 0, nothing offered, no alert", async () => {
  const p = page();
  await p.app.settled();
  assert.equal(state(p), "none");
  assert.equal(status(p).getAttribute("data-day"), "0");
  assert.equal(status(p).getAttribute("data-days-total"), "0");
  assert.equal(status(p).getAttribute("aria-live"), "polite");
  assert.equal(p.doc.querySelector('[role="alert"]'), null);
  assert.equal(p.all("[data-offered]").length, 0);
});

test("DOM: options shown has one dd per option with data-option and data-value (L3)", async () => {
  const p = page();
  setField(p, "region", "accra-coastal-test");
  setField(p, "seed", "20261117");
  setField(p, "days", "30");
  setField(p, "transmission", true);
  await launch(p);
  const dl = p.q('dl[aria-label="options shown"]');
  const dds = [...dl.querySelectorAll("dd")];
  assert.ok(dds.length >= 11);
  const shown = Object.fromEntries(dds.map((d) => [d.getAttribute("data-option"), d.getAttribute("data-value")]));
  assert.equal(shown["region"], "accra-coastal-test");
  assert.equal(shown["seed"], "20261117");
  assert.equal(shown["days"], "30");
  assert.equal(shown["enable_transmission"], "true");
  assert.equal(shown["n_rollouts"], "1");
  assert.equal(shown["gif"], "false");
});

test("DOM: after launching, state is idle at day 0 of 30 (L3)", async () => {
  const p = page();
  setField(p, "days", "30");
  await launch(p);
  assert.equal(state(p), "idle");
  assert.equal(status(p).getAttribute("data-day"), "0");
  assert.equal(status(p).getAttribute("data-days-total"), "30");
});

test("DOM: the controls exist with the exact aria-labels and input type", async () => {
  const p = page();
  p.q(`button${label("continue")}`);
  p.q(`button${label("pause")}`);
  p.q(`button${label("continue until")}`);
  assert.equal(p.q(`input${label("continue until day")}`).getAttribute("type"), "number");
  p.q(label("edit tools"));
  for (const t of ["add", "edit", "remove", "set constant"]) p.q(`${label("edit tools")} button${label(t)}`);
});

test("DOM: the four edit tools sit inside the container and follow the edit offer by state", async () => {
  const p = page(10);
  const tools = ["add", "edit", "remove", "set constant"];
  const check = (on: boolean): void => {
    for (const t of tools) {
      const e = p.q(`${label("edit tools")} button${label(t)}`);
      assert.equal(e.getAttribute("data-offered"), on ? "true" : null, `${state(p)}: ${t} data-offered`);
      assert.equal(e.hasAttribute("disabled"), !on, `${state(p)}: ${t} disabled`);
    }
  };
  check(false);
  await launch(p);
  check(true);
  await click(p, "continue");
  check(false);
  await click(p, "pause");
  await until(p, () => state(p) === "paused");
  check(true);
  await click(p, "add"); // F1: the tools are only offered, a click changes nothing
  assert.equal(state(p), "paused");
});

test("the failed status carries data-failed-day", async () => {
  const p = page();
  setField(p, "population limit", "1");
  await launch(p);
  assert.equal(status(p).hasAttribute("data-failed-day"), false);
  await click(p, "continue");
  await until(p, () => state(p) === "failed");
  await until(p, () => status(p).hasAttribute("data-failed-day"));
  assert.equal(Number(status(p).getAttribute("data-failed-day")) >= 1, true);
});

test("DOM: the map is a grid with data-rows/cols/day, gridcells with data-row/col/adults, and a log legend", async () => {
  const p = page();
  await launch(p);
  const grid = p.q('[role="grid"]');
  assert.equal(grid.getAttribute("aria-label"), "map");
  assert.equal(grid.getAttribute("data-rows"), "4");
  assert.equal(grid.getAttribute("data-cols"), "5");
  assert.equal(grid.getAttribute("data-day"), "0");
  await click(p, "continue");
  await until(p, () => Number(grid.getAttribute("data-day")) >= 2);
  const cells = p.all('[role="gridcell"]');
  assert.equal(cells.length, 20);
  for (const c of cells) {
    assert.ok(c.hasAttribute("data-row") && c.hasAttribute("data-col") && c.hasAttribute("data-adults"));
  }
  const legend = p.q(label("map scale"));
  assert.equal(legend.getAttribute("data-log"), "true");
  assert.equal(legend.textContent, "adults per cell");
});

test("map colour is log scale: zero is lightest and each decade darkens by about the same step", () => {
  const lightness = (c: string): number => Number(/(\d+)%\)$/.exec(c)?.[1]);
  const max = 10000;
  assert.ok(lightness(cellColor(0, max)) > lightness(cellColor(1, max)));
  assert.ok(lightness(cellColor(1, max)) > lightness(cellColor(max, max)));
  const step1 = lightness(cellColor(10, max)) - lightness(cellColor(100, max));
  const step2 = lightness(cellColor(100, max)) - lightness(cellColor(1000, max));
  assert.ok(Math.abs(step1 - step2) <= 3);
});

test("DOM: the summary has one dd per metric and its sum matches the map (L28)", async () => {
  const p = page();
  await launch(p);
  await click(p, "continue");
  await until(p, () => state(p) === "finished");
  const metrics = p.all('dl[aria-label="now summary"] dd[data-metric]').map((d) => d.getAttribute("data-metric"));
  assert.deepEqual(metrics, ["females", "males", "infectious", "eggs", "larvae", "pupae", "wet_pools", "pools", "pools_with_immatures", "people"]);
  const val = (m: string): number => Number(p.q(`[data-metric="${m}"]`).textContent);
  const total = p.all('[role="gridcell"]').reduce((a, c) => a + Number(c.getAttribute("data-adults")), 0);
  assert.equal(val("females") + val("males"), total);
});

// --- flows ---------------------------------------------------------------------------------

test("flow: launch -> idle -> continue -> running with updates -> pause -> paused -> continue until -> finished", async () => {
  const p = page(5);
  setField(p, "days", "40");
  await launch(p);
  assert.equal(state(p), "idle");
  await click(p, "continue");
  assert.equal(state(p), "running");
  await until(p, () => Number(status(p).getAttribute("data-day")) > 2);
  await click(p, "pause");
  await until(p, () => state(p) === "paused");
  const d = Number(status(p).getAttribute("data-day"));
  await new Promise((r) => setTimeout(r, 40));
  assert.equal(Number(status(p).getAttribute("data-day")), d, "the day stays while paused");
  assert.equal(p.q('[role="grid"]').getAttribute("data-day"), String(d));
  (p.q(`input${label("continue until day")}`) as HTMLInputElement).value = String(d + 3);
  await click(p, "continue until");
  await until(p, () => state(p) === "paused" && Number(status(p).getAttribute("data-day")) === d + 3);
  await click(p, "continue");
  await until(p, () => state(p) === "finished");
  assert.equal(status(p).getAttribute("data-day"), "40");
});

test("flow: pause shows pausing first, then paused at a whole day", async () => {
  const p = page(20);
  await launch(p);
  await click(p, "continue");
  await click(p, "pause");
  assert.equal(state(p), "pausing");
  await until(p, () => state(p) === "paused");
});

test("L12: continue until a day already passed is rejected with 'the day has passed' and stays paused", async () => {
  for (const n of [10, 4]) {
    const p = page();
    await launch(p);
    (p.q(`input${label("continue until day")}`) as HTMLInputElement).value = "10";
    await click(p, "continue until");
    await until(p, () => state(p) === "paused");
    (p.q(`input${label("continue until day")}`) as HTMLInputElement).value = String(n);
    await click(p, "continue until");
    const alert = p.q('[role="alert"]');
    assert.equal(alert.getAttribute("data-reason"), "the day has passed");
    assert.equal(state(p), "paused");
    assert.equal(status(p).getAttribute("data-day"), "10");
  }
});

test("L13: pausing a paused or finished simulation shows no error and keeps the state", async () => {
  const p = page();
  await launch(p);
  (p.q(`input${label("continue until day")}`) as HTMLInputElement).value = "10";
  await click(p, "continue until");
  await until(p, () => state(p) === "paused");
  await click(p, "pause");
  assert.equal(p.doc.querySelector('[role="alert"]'), null);
  assert.equal(state(p), "paused");
  await click(p, "continue");
  await until(p, () => state(p) === "finished");
  await click(p, "pause");
  assert.equal(p.doc.querySelector('[role="alert"]'), null);
  assert.equal(state(p), "finished");
});

test("L11: when finished, continuing is not offered and the state can still be read", async () => {
  const p = page();
  await launch(p);
  await click(p, "continue");
  await until(p, () => state(p) === "finished");
  for (const name of ["continue", "continue until"]) {
    assert.ok(p.q(label(name)).hasAttribute("disabled"));
    assert.equal(p.q(label(name)).hasAttribute("data-offered"), false);
  }
  assert.ok(p.all('[role="gridcell"]').length > 0);
  assert.equal(p.all("[data-metric]").length, 10);
});

test("L6: launching with a simulation active shows the alert and the first one is untouched", async () => {
  const p = page();
  await launch(p);
  (p.q(`input${label("continue until day")}`) as HTMLInputElement).value = "5";
  await click(p, "continue until");
  await until(p, () => state(p) === "paused");
  await launch(p);
  assert.equal(p.q('[role="alert"]').getAttribute("data-reason"), "a simulation is already active");
  assert.equal(state(p), "paused");
  assert.equal(status(p).getAttribute("data-day"), "5");
});

// --- form errors (L5) ----------------------------------------------------------------------

const faults: Array<[string, string, string | boolean, string]> = [
  ["seeding mode banana", "seeding mode", "banana", "seeding mode"],
  ["0 days", "days", "0", "days"],
  ["unknown region", "region", "atlantis", "region"],
  ["3 rollouts", "rollouts", "3", "rollouts"],
  ["a gif requested", "gif", true, "gif"],
];
for (const [name, field, value, option] of faults) {
  test(`L5: ${name} shows an alert naming "${option}" and creates no simulation`, async () => {
    const p = page();
    setField(p, field, value);
    await launch(p);
    const alert = p.q('[role="alert"]');
    assert.equal(alert.getAttribute("data-option"), option);
    assert.ok((alert.getAttribute("data-reason") ?? "").length > 0);
    assert.equal(state(p), "none");
    assert.equal(p.q('dl[aria-label="options shown"]').children.length, 0);
  });
}

test("form: a value the command refuses is marked on its field too (aria-invalid and the text beside it), once", async () => {
  const p = page();
  setField(p, "beta hv", "1.5");
  await launch(p);
  assert.equal(p.q('[aria-label="beta hv"]').getAttribute("aria-invalid"), "true");
  const inline = p.q('.field-error[data-option="beta hv"]');
  assert.equal(inline.textContent, "beta hv must be a number from 0 to 1");
  assert.equal(inline.hasAttribute("hidden"), false);
  assert.equal(p.doc.querySelectorAll('[role="alert"]').length, 1, "one alert, not one per place");
  // the next attempt clears the marks
  setField(p, "beta hv", "0.5");
  await launch(p);
  assert.equal(p.q('[aria-label="beta hv"]').hasAttribute("aria-invalid"), false);
  assert.equal(p.q('.field-error[data-option="beta hv"]').hasAttribute("hidden"), true);
});

test("form: a non-numeric or out-of-range value is rejected in the form itself, naming the field", async () => {
  const p = page();
  setField(p, "month", "13");
  await launch(p);
  assert.equal(p.q('[role="alert"]').getAttribute("data-option"), "month");
  assert.equal(state(p), "none");
  setField(p, "month", "1");
  setField(p, "seed", "1.5");
  await launch(p);
  assert.equal(p.q('[role="alert"]').getAttribute("data-option"), "seed");
});

test("form: a successful launch removes an earlier alert; the form has defaults and help text", async () => {
  const p = page();
  assert.equal((p.q(label("days")) as HTMLInputElement).value, "30");
  assert.equal((p.q(label("seeding mode")) as HTMLInputElement).value, "random-viable");
  assert.ok(p.q(label("seeding mode")).getAttribute("title"));
  setField(p, "days", "0");
  await launch(p);
  p.q('[role="alert"]');
  setField(p, "days", "5");
  await launch(p);
  assert.equal(p.doc.querySelector('[role="alert"]'), null);
});

test("the engine breaking on the population limit leaves the page failed with the domain reason", async () => {
  const p = page();
  setField(p, "population limit", "1");
  await launch(p);
  await click(p, "continue");
  await until(p, () => state(p) === "failed");
  await until(p, () => p.doc.querySelector('[role="alert"]') !== null);
  assert.equal(p.q('[role="alert"]').getAttribute("data-reason"), "population limit exceeded");
});

// --- offered controls by state -------------------------------------------------------------

test("controls offered by state: data-offered only on the offered ones, disabled on the rest", async () => {
  const p = page(10);
  const names = ["continue", "pause", "continue until day", "continue until", "edit tools"];
  const check = (expected: string[]): void => {
    for (const n of names) {
      const e = p.q(label(n));
      const on = expected.includes(n);
      assert.equal(e.getAttribute("data-offered"), on ? "true" : null, `${state(p)}: ${n} data-offered`);
      assert.equal(e.hasAttribute("disabled"), !on, `${state(p)}: ${n} disabled`);
    }
  };
  check([]);
  await launch(p);
  check(["continue", "continue until day", "continue until", "edit tools"]);
  await click(p, "continue");
  check(["pause"]); // running: no edits
  await click(p, "pause");
  assert.equal(state(p), "pausing");
  check([]); // pausing: nothing, no edits
  await until(p, () => state(p) === "paused");
  check(["continue", "pause", "continue until day", "continue until", "edit tools"]);
});

test("offeredIn: no state offers edits while running or pausing", () => {
  assert.equal(offeredIn("running").edit, false);
  assert.equal(offeredIn("pausing").edit, false);
  assert.equal(offeredIn("idle").edit, true);
  assert.equal(offeredIn("paused").edit, true);
  assert.equal(offeredIn("failed").continue, false);
});

test("no pause offered in idle: nothing running to pause", async () => {
  const p = page();
  await launch(p);
  assert.equal(offered(p, "pause"), false);
});

// --- series of the GIF metrics (contract section 4; L29-L33) ------------------------------------

test("DOM: population and weather have one point per day, weather the last 90, no transmission blocks without it (L29-L33)", async () => {
  const p = page(0);
  await p.app.settled();
  assert.ok(p.q('[aria-label="population series"] [data-no-days]'), "day 0: no days yet (L33)");
  assert.ok(p.q('[aria-label="weather series"] [data-no-days]'), "day 0: no days yet (L33)");
  assert.equal(p.doc.querySelector('[aria-label="SEIR series"]'), null);
  setField(p, "region", "accra-coastal-test");
  setField(p, "days", "91");
  await launch(p);
  setField(p, "continue until day", "10");
  await click(p, "continue until");
  await until(p, () => state(p) === "paused");
  assert.equal(p.all('[aria-label="population series"] li[data-day]').length, 10, "L29: one point per day");
  assert.ok(p.q('[aria-label="population scale"]').getAttribute("data-log") === "true", "L29: log scale");
  // M4: the words match the chart, which is a line chart on a log axis (not bars)
  assert.equal(p.q('[aria-label="population scale"]').textContent, "adults per day, log scale");
  for (const f of ["data-adults", "data-eggs", "data-larvae", "data-pupae"]) {
    assert.ok(p.q('[aria-label="population series"] li[data-day]').hasAttribute(f), `L29: ${f}`);
  }
  await click(p, "continue");
  await until(p, () => state(p) === "finished");
  const weather = p.all('[aria-label="weather series"] li[data-day]');
  assert.equal(weather.length, 90, "L30: at most 90 days");
  assert.equal(weather[0]?.getAttribute("data-day"), "2");
  assert.equal(weather[89]?.getAttribute("data-day"), "91");
  for (const f of ["data-rain", "data-temperature", "data-moisture"]) assert.ok(weather[0]?.hasAttribute(f), `L30: ${f}`);
});

test("DOM: with transmission the SEIR, bites and infectious-vector blocks are shown (L31, L32)", async () => {
  const p = page(0);
  setField(p, "region", "accra-coastal-test");
  setField(p, "transmission", true);
  await launch(p);
  setField(p, "continue until day", "10");
  await click(p, "continue until");
  await until(p, () => state(p) === "paused");
  for (const name of ["SEIR series", "bites per day series", "infectious vectors series"]) {
    assert.ok(p.doc.querySelector(`[aria-label="${name}"]`), `L31: ${name} shown`);
  }
  assert.ok(p.q('[aria-label="bites per day series"] li[data-day]').hasAttribute("data-bites"));
});

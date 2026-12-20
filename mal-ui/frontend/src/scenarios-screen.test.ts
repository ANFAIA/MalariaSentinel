import { test } from "node:test";
import assert from "node:assert/strict";
import { parseHTML } from "linkedom";
import type { MapCell, SimUpdate, Summary } from "./backend.ts";
import type { Recording } from "./replay.ts";
import {
  FetchScenarioSource, filterScenarios, mountScenariosScreen, StaticScenarioSource, type RunAvailability, type RunEvent,
  type RunReply, type ScenarioEntry, type ScenarioRefresh, type ScenarioScreen, type ScenarioSource,
} from "./scenarios-screen.ts";

// The Scenarios screen (mal-ui-escenarios, V4 to V16): the search, the blog list, the read-only viewer and its sidebar.

// --- fixtures ----------------------------------------------------------------------------------

function summary(day: number): Summary {
  return {
    day, females: 10 + day, males: 5, infectious: day % 3, eggs: 100, larvae: 20, pupae: 4, wet_pools: 2, pools: 3,
    pools_with_immatures: 1, people: 50, rain_mm: null, temperature_c: 25, moisture_z: 0.5, transmission: null,
  };
}

/** Frame `i` of a run of `total` steps: the day is `i`, the map 3 by 3 with the adults growing with the day. */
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

function recording(id: string, n: number): Recording {
  return { id, version: 1, frames: Array.from({ length: n }, (_, i) => frame(i, n)) };
}

const L56: ScenarioEntry = {
  id: "L56", title: "Males find a swarm by flight", description: "A male flies to the swarm site of its cell",
  text: "Scenario L56: Males find a swarm by flight\n  Given a swarm site\n  When a male searches\n  Then he joins it",
  steps: [
    { kind: "Given", text: "a swarm site" },
    { kind: "When", text: "a male searches" },
    { kind: "Then", text: "he joins it" },
  ],
  status: "passed", reason: null, level: "UI", has_recording: true,
};

const L12: ScenarioEntry = {
  id: "L12", title: "Water pools dry out", description: "Pools lose their water in the dry season",
  text: "L12: Water pools dry out\n  Given pools\n  When the dry season comes\n  Then they are dry",
  steps: [
    { kind: "Given", text: "pools" },
    { kind: "When", text: "the dry season comes" },
    { kind: "Then", text: "they are dry" },
  ],
  status: "failed", reason: "assert 2 == 0: the pools were not dry", level: "host", has_recording: true,
};

const DA7: ScenarioEntry = {
  id: "DA7", title: "Data prepare reads the region", description: "The data job names the region it prepares",
  text: "DA7: Data prepare reads the region\n  Given a region\n  Then the job names it",
  steps: [{ kind: "Given", text: "a region" }, { kind: "Then", text: "the job names it" }],
  status: "not run", reason: null, level: "view", has_recording: false,
};

function fixtureSource(): StaticScenarioSource {
  return new StaticScenarioSource([L56, L12, DA7], [recording("L56", 5), recording("L12", 12)]);
}

interface Page {
  doc: Document;
  root: HTMLElement;
  screen: ScenarioScreen;
  q: (sel: string) => HTMLElement;
  all: (sel: string) => HTMLElement[];
  settle: () => Promise<void>;
  type: (text: string) => void;
  event: (name: string, target: Element) => void;
}

function page(source: ScenarioSource = fixtureSource()): Page {
  const { document } = parseHTML('<!doctype html><html><body><main id="scenarios-app" hidden></main></body></html>');
  const doc = document as unknown as Document;
  const root = doc.getElementById("scenarios-app") as HTMLElement;
  const screen = mountScenariosScreen(doc, root, source, { intervalMs: 0 });
  const q = (sel: string): HTMLElement => {
    const e = doc.querySelector(sel);
    assert.ok(e, `missing ${sel}`);
    return e as HTMLElement;
  };
  const event = (name: string, target: Element): void => {
    target.dispatchEvent(new (doc.defaultView as unknown as typeof globalThis).Event(name));
  };
  return {
    doc, root, screen, q,
    all: (sel) => [...doc.querySelectorAll(sel)] as HTMLElement[],
    settle: () => screen.settled(),
    type: (text) => {
      const search = q('[aria-label="search scenarios"]') as HTMLInputElement;
      search.value = text;
      event("input", search);
    },
    event,
  };
}

/** The entries shown in the list, by id, in order. */
const listed = (p: Page): string[] => p.all('[aria-label="scenario"]').map((a) => a.getAttribute("data-id") ?? "");

const isHidden = (e: Element): boolean => e.hasAttribute("hidden");

/** Opens the scenario of the list by its id, and waits for the viewer. */
async function open(p: Page, id: string): Promise<void> {
  const article = p.q(`[aria-label="scenario"][data-id="${id}"]`);
  article.querySelector<HTMLButtonElement>("[data-open]")?.click();
  await p.settle();
}

/** The data of the map on the page: the adults of each cell, in order. */
const mapSnapshot = (p: Page): string => p.all('[role="gridcell"]').map((c) => c.getAttribute("data-adults")).join(",");
const summarySnapshot = (p: Page): string => p.q('[aria-label="now summary"]').textContent ?? "";

// --- V4: the search -----------------------------------------------------------------------------

test("V4: filterScenarios matches the id, the title and the description, whatever the letter case", () => {
  const all = [L56, L12, DA7];
  assert.deepEqual(filterScenarios(all, "swarm").map((e) => e.id), ["L56"], "in the description and title");
  assert.deepEqual(filterScenarios(all, "SWARM").map((e) => e.id), ["L56"], "the letter case does not matter");
  assert.deepEqual(filterScenarios(all, "dry").map((e) => e.id), ["L12"], "in the description");
  assert.deepEqual(filterScenarios(all, "da7").map((e) => e.id), ["DA7"], "in the id");
  assert.deepEqual(filterScenarios(all, "data").map((e) => e.id), ["DA7"], "in the title");
});

test("V4: an exact id lists that scenario only, and an empty query lists all", () => {
  const all = [L56, L12, { ...L12, id: "L1", title: "one" }, DA7];
  assert.deepEqual(filterScenarios(all, "L12").map((e) => e.id), ["L12"]);
  assert.deepEqual(filterScenarios(all, "l1").map((e) => e.id), ["L1"], "an exact id, not a substring of L12");
  assert.deepEqual(filterScenarios(all, "").map((e) => e.id), ["L56", "L12", "L1", "DA7"]);
  assert.deepEqual(filterScenarios(all, "   ").map((e) => e.id), ["L56", "L12", "L1", "DA7"]);
});

test("V4: with several words every word must appear", () => {
  const all = [L56, L12, DA7];
  assert.deepEqual(filterScenarios(all, "swarm flight").map((e) => e.id), ["L56"]);
  assert.deepEqual(filterScenarios(all, "swarm dry").map((e) => e.id), []);
  assert.deepEqual(filterScenarios(all, "pools dry").map((e) => e.id), ["L12"]);
});

test("V4: the search narrows the list on the page", async () => {
  const p = page();
  await p.settle();
  assert.deepEqual(listed(p), ["L56", "L12", "DA7"]);
  p.type("swarm");
  assert.deepEqual(listed(p), ["L56"]);
  p.type("l12");
  assert.deepEqual(listed(p), ["L12"]);
});

// --- V5: no match ---------------------------------------------------------------------------------

test("V5: a search that matches nothing lists no entry and says so", async () => {
  const p = page();
  await p.settle();
  p.type("zzz-nothing");
  assert.deepEqual(listed(p), []);
  const message = p.q('p[role="status"]');
  assert.equal(message.textContent, "No scenario matches");
  assert.equal(isHidden(message), false);
  p.type("swarm");
  assert.equal(isHidden(message), true, "the message goes when there are matches");
});

// --- V6: the list reads like a blog -------------------------------------------------------------

test("V6: each entry shows its title, its description, its id and its result, and no simulation control", async () => {
  const p = page();
  await p.settle();
  const article = p.q('[aria-label="scenario"][data-id="L12"]');
  assert.equal(article.tagName, "ARTICLE");
  assert.equal(article.querySelector("h3")?.textContent, "Water pools dry out");
  assert.equal(article.querySelector("p")?.textContent, "Pools lose their water in the dry season");
  assert.equal(article.querySelector(".scenario-id")?.textContent, "L12");
  assert.equal(article.querySelector(".badge")?.textContent, "failed");
  assert.equal(p.all('[aria-label="scenario"]').length, 3);
  // the list pane (the viewer, with its replay controls, is another pane of the page)
  const listPane = p.q('[aria-label="scenario list"]');
  for (const name of ["play", "pause playback", "step back", "step forward", "continue", "pause", "launch"]) {
    assert.ok(!listPane.querySelector(`[aria-label="${name}"]`), `no ${name} in the list`);
  }
});

// --- V7: choosing a scenario opens the viewer, read only, at its first step -----------------------

test("V7: choosing a scenario with a recording shows the viewer at its first step, read only", async () => {
  const p = page();
  await p.settle();
  await open(p, "L56");
  assert.equal(isHidden(p.q('[aria-label="scenario list"]')), true, "the list is hidden");
  assert.equal(isHidden(p.q('[aria-label="scenario viewer"]')), false, "the viewer is shown");
  assert.equal(p.q(".step-indicator").textContent, "step 1 of 5");
  assert.equal(p.doc.querySelectorAll('[role="gridcell"]').length, 9, "the map of the first frame");
  assert.equal(p.q('[role="status"][data-day]').getAttribute("data-day"), "0");
  assert.ok(!p.doc.querySelector('[aria-label="launch form"]'), "no launch form");
  assert.ok(!p.doc.querySelector('[aria-label="toggle launch panel"]'), "no left sidebar");
  assert.ok(!p.doc.querySelector('[aria-label="edit tools"]'), "no edit tools");
  assert.ok(!p.doc.querySelector('[aria-label="continue"]'), "no continue");
  assert.ok(!p.doc.querySelector('[aria-label="pause"]'), "no pause of the engine");
  assert.ok(p.doc.querySelector('[aria-label="now summary"]'), "the summary stays");
  assert.ok(p.doc.querySelector('[aria-label$="series"]'), "the series stay");
});

// --- V8: the sidebar holds only the test's information ----------------------------------------

test("V8: the right sidebar shows the id, the title, the text, the steps and the result, and nothing else", async () => {
  const p = page();
  await p.settle();
  await open(p, "L56");
  const aside = p.q('aside[aria-label="test info"]');
  assert.deepEqual([...aside.children].map((c) => c.tagName), ["P", "H2", "PRE", "OL", "P", "P"]);
  assert.equal(aside.querySelector("p")?.textContent, "L56");
  assert.equal(aside.querySelector("h2")?.textContent, "Males find a swarm by flight");
  assert.equal(aside.querySelector("pre")?.textContent, L56.text);
  assert.deepEqual([...aside.querySelectorAll("ol > li")].map((li) => li.textContent), ["Given a swarm site", "When a male searches", "Then he joins it"]);
  assert.equal(aside.querySelector('[aria-label="test result"]')?.textContent, "passed");
  assert.equal(aside.querySelector("button, input, select, form"), null, "no control in the sidebar");
});

// --- V9: play advances, and stops at the last step ---------------------------------------------

test("V9: play shows the steps in order up to the last one, and then stops by itself", async () => {
  const p = page();
  await p.settle();
  await open(p, "L56");
  const player = p.screen.player();
  assert.ok(player);
  p.q('[aria-label="play"]').click();
  assert.equal(player.playing, true);
  const days: string[] = [];
  let guard = 0;
  while (player.playing && guard++ < 20) {
    player.tick();
    days.push(p.q('[role="status"][data-day]').getAttribute("data-day") ?? "");
  }
  assert.deepEqual(days, ["1", "2", "3", "4"], "one step after the other, the last shown is the last step");
  assert.equal(p.q('[aria-label="replay controls"] .step-indicator').textContent, "step 5 of 5");
  assert.equal(p.q('[aria-label="play"]').hasAttribute("disabled"), true, "play is not offered at the last step");
  assert.equal(p.q('[aria-label="pause playback"]').hasAttribute("disabled"), true, "nothing to pause once stopped");
});

// --- V10: pause holds the step --------------------------------------------------------------------

test("V10: pause holds the step shown", async () => {
  const p = page();
  await p.settle();
  await open(p, "L12");
  const player = p.screen.player();
  assert.ok(player);
  p.q('[aria-label="play"]').click();
  player.tick();
  player.tick();
  assert.equal(p.q('[role="status"][data-day]').getAttribute("data-day"), "2");
  p.q('[aria-label="pause playback"]').click();
  assert.equal(player.playing, false);
  for (let i = 0; i < 5; i++) player.tick();
  assert.equal(p.q('[role="status"][data-day]').getAttribute("data-day"), "2", "the step does not move while paused");
  assert.equal(p.q('[aria-label="play"]').hasAttribute("disabled"), false, "play is offered again");
});

// --- V11: step forward and back, one step at a time --------------------------------------------

test("V11: stepping forward and back moves one step at a time", async () => {
  const p = page();
  await p.settle();
  await open(p, "L12");
  const player = p.screen.player();
  assert.ok(player);
  for (let i = 0; i < 9; i++) p.q('[aria-label="step forward"]').click();
  assert.equal(p.q('[aria-label="replay controls"] .step-indicator').textContent, "step 10 of 12");
  p.q('[aria-label="step forward"]').click();
  assert.equal(p.q('[aria-label="replay controls"] .step-indicator').textContent, "step 11 of 12");
  p.q('[aria-label="step back"]').click();
  p.q('[aria-label="step back"]').click();
  assert.equal(player.index, 8, "step 9 of 12 (index 8)");
  assert.equal(p.q('[role="status"][data-day]').getAttribute("data-day"), "8");
});

// --- V12: going back shows exactly what was shown before ---------------------------------------

test("V12: going back from step 11 to step 10 shows the map and the summary of the first time at step 10", async () => {
  const p = page();
  await p.settle();
  await open(p, "L12");
  const player = p.screen.player();
  assert.ok(player);
  p.q('[aria-label="play"]').click();
  while (player.index < 9) player.tick();
  const firstMap = mapSnapshot(p);
  const firstSummary = summarySnapshot(p);
  p.q('[aria-label="pause playback"]').click();
  p.q('[aria-label="step forward"]').click();
  p.q('[aria-label="step back"]').click();
  assert.equal(mapSnapshot(p), firstMap);
  assert.equal(summarySnapshot(p), firstSummary);
});

// --- V13: the first and the last step are the limits ------------------------------------------------

test("V13: at the first step stepping back is not offered; at the last step stepping forward and play are not", async () => {
  const p = page();
  await p.settle();
  await open(p, "L56");
  const player = p.screen.player();
  assert.ok(player);
  assert.equal(p.q('[aria-label="step back"]').hasAttribute("disabled"), true, "first step");
  assert.equal(p.q('[aria-label="step forward"]').hasAttribute("disabled"), false);
  assert.equal(p.q('[aria-label="play"]').hasAttribute("disabled"), false);
  player.seek(4);
  assert.equal(p.q('[aria-label="step back"]').hasAttribute("disabled"), false);
  assert.equal(p.q('[aria-label="step forward"]').hasAttribute("disabled"), true, "last step");
  assert.equal(p.q('[aria-label="play"]').hasAttribute("disabled"), true, "last step");
});

// --- V14: a scenario without recording still shows its information ------------------------------

test("V14: a scenario without a recording shows its information and says so; no playback control", async () => {
  const p = page();
  await p.settle();
  await open(p, "DA7");
  assert.equal(p.q('[aria-label="scenario viewer"]').hasAttribute("hidden"), false);
  assert.equal(p.q('[aria-label="scenario viewer"] p.empty').textContent, "This scenario has no recording");
  assert.equal(isHidden(p.q('[aria-label="scenario viewer"] p.empty')), false);
  assert.equal(isHidden(p.q('[aria-label="replay controls"]')), true, "no playback control is offered");
  assert.equal(p.doc.querySelectorAll('[role="gridcell"]').length, 0, "no map");
  const aside = p.q('aside[aria-label="test info"]');
  assert.equal(aside.querySelector("h2")?.textContent, "Data prepare reads the region");
  assert.equal(aside.querySelector('[aria-label="test result"]')?.textContent, "not run");
});

// --- V15: a failing test is shown as failed, with its reason; its steps play -----------------

test("V15: a failed scenario says failed with its reason, and its recorded steps can be played", async () => {
  const p = page();
  await p.settle();
  await open(p, "L12");
  const aside = p.q('aside[aria-label="test info"]');
  assert.equal(aside.querySelector('[aria-label="test result"]')?.textContent, "failed");
  assert.equal(aside.querySelector('[aria-label="test reason"]')?.textContent, "assert 2 == 0: the pools were not dry");
  const player = p.screen.player();
  assert.ok(player);
  p.q('[aria-label="play"]').click();
  let guard = 0;
  while (player.playing && guard++ < 30) player.tick();
  assert.equal(player.index, 11, "the playback reaches the last recorded step");
});

// --- V16: going back to the list keeps the search ----------------------------------------------

test("V16: going back to the list keeps the search as it was", async () => {
  const p = page();
  await p.settle();
  p.type("swarm");
  await open(p, "L56");
  p.q('[aria-label="back to list"]').click();
  await p.settle();
  assert.equal((p.q('[aria-label="search scenarios"]') as HTMLInputElement).value, "swarm");
  assert.deepEqual(listed(p), ["L56"]);
  assert.equal(isHidden(p.q('[aria-label="scenario list"]')), false);
  assert.equal(isHidden(p.q('[aria-label="scenario viewer"]')), true);
  assert.equal(p.screen.player(), null, "the recording is closed");
});

// --- the sources ------------------------------------------------------------------------------------

test("the list shows an error when the catalogue cannot be loaded", async () => {
  const failing = {
    catalogue: async (): Promise<ScenarioEntry[]> => { throw new Error("scenarios/catalogue.json: HTTP 404"); },
    recording: async (): Promise<Recording | null> => null,
  };
  const p = page(failing);
  await p.settle();
  const alert = p.q('[role="alert"]');
  assert.equal(isHidden(alert), false);
  assert.match(alert.textContent ?? "", /could not be loaded: scenarios\/catalogue.json: HTTP 404/);
});

test("a hidden alert is not an alert: without an error the screen holds no role=alert, and hiding it again removes it", async () => {
  // The screen is always mounted (its tab hidden): a hidden role="alert" would be the first one of the page
  // and the driver (and a screen reader) would read it as the page's alert, with an empty reason (AT).
  const source = new FakeRunSource([L12], [recording("L12", 12)]);
  const p = page(source);
  await p.settle();
  assert.equal(p.all('[role="alert"]').length, 0, "no alert at rest");
  await open(p, "L12");
  runButton(p).click();
  await p.settle();
  source.emit({ id: "L12", state: "failed", message: "the engine exited with code 1" });
  await p.settle();
  assert.equal(p.all('[role="alert"]').length, 1, "one alert while the failure is shown");
  runButton(p).click();
  await p.settle();
  assert.equal(p.all('[role="alert"]').length, 0, "no alert once it is hidden again");
});

test("FetchScenarioSource reads the catalogue and the recordings, and a missing recording is null", async () => {
  const realFetch = globalThis.fetch;
  const asked: string[] = [];
  globalThis.fetch = (async (input: string | URL | Request): Promise<Response> => {
    const url = String(input);
    asked.push(url);
    if (url === "scenarios/catalogue.json") return new Response(JSON.stringify({ scenarios: [L56] }), { status: 200 });
    if (url === "scenarios/recordings/L56.json") {
      return new Response(JSON.stringify(recording("L56", 2)), { status: 200 });
    }
    return new Response("", { status: 404 });
  }) as typeof fetch;
  try {
    const source = new FetchScenarioSource();
    assert.deepEqual((await source.catalogue()).map((e) => e.id), ["L56"]);
    const rec = await source.recording("L56");
    assert.equal(rec?.frames.length, 2);
    assert.equal(await source.recording("DA9"), null);
    assert.deepEqual(asked, ["scenarios/catalogue.json", "scenarios/recordings/L56.json", "scenarios/recordings/DA9.json"]);
  } finally {
    globalThis.fetch = realFetch;
  }
});

// --- the runs (launch from the viewer; the result after a run replaces the bundled one) --------------

/** A source that can launch: the test drives its run events, and says what the refresh reads back. */
class FakeRunSource implements ScenarioSource {
  entries: ScenarioEntry[];
  readonly recordings: Map<string, Recording>;
  availability: RunAvailability = { available: true };
  runReply: RunReply = { ok: true };
  refreshReply: ScenarioRefresh | null = null;
  readonly runs: string[] = [];
  readonly #listeners = new Set<(e: RunEvent) => void>();

  constructor(entries: ScenarioEntry[], recordings: Recording[]) {
    this.entries = entries;
    this.recordings = new Map(recordings.map((r) => [r.id, r]));
  }

  async catalogue(): Promise<ScenarioEntry[]> {
    return this.entries.map((e) => ({ ...e }));
  }

  async recording(id: string): Promise<Recording | null> {
    return this.recordings.get(id) ?? null;
  }

  async runAvailability(): Promise<RunAvailability> {
    return this.availability;
  }

  async run(id: string): Promise<RunReply> {
    this.runs.push(id);
    return this.runReply;
  }

  onRunEvent(listener: (e: RunEvent) => void): () => void {
    this.#listeners.add(listener);
    return () => void this.#listeners.delete(listener);
  }

  async refresh(): Promise<ScenarioRefresh | null> {
    return this.refreshReply;
  }

  /** The source announces a run event to the screen. */
  emit(e: RunEvent): void {
    for (const l of [...this.#listeners]) l(e);
  }

  get listening(): number {
    return this.#listeners.size;
  }
}

const runButton = (p: Page): HTMLElement => p.q('[aria-label="run scenario"]');

test("runs: without run support there is no run button and no note", async () => {
  const p = page(fixtureSource());
  await p.settle();
  await open(p, "L12");
  assert.equal(isHidden(runButton(p)), true, "no run button");
  assert.equal(isHidden(p.q('[aria-label="run unavailable"]')), true, "no note");
  assert.equal(isHidden(p.q('[aria-label="run status"]')), true);
  assert.equal(p.all('[data-running]').every(isHidden), true, "no running mark");
});

test("runs: an unavailable launch shows the reason in a note, and no run button", async () => {
  const source = new FakeRunSource([L12], [recording("L12", 12)]);
  source.availability = { available: false, reason: "the scenario runner is not installed" };
  const p = page(source);
  await p.settle();
  await open(p, "L12");
  assert.equal(isHidden(runButton(p)), true);
  const note = p.q('[aria-label="run unavailable"]');
  assert.equal(isHidden(note), false);
  assert.match(note.textContent ?? "", /the scenario runner is not installed$/);
});

test("runs: a run is disabled while it runs; its finished result replaces the old one in the sidebar, the list and the viewer", async () => {
  const source = new FakeRunSource([L12], [recording("L12", 12)]);
  source.refreshReply = { entry: { ...L12, status: "passed", reason: null }, recording: recording("L12", 7) };
  const p = page(source);
  await p.settle();
  assert.equal(source.listening, 1, "the screen listens to the run events");
  await open(p, "L12");
  const button = runButton(p);
  assert.equal(isHidden(button), false, "the run button is shown");
  assert.equal(button.hasAttribute("disabled"), false);
  assert.equal(p.q('aside[aria-label="test info"] [aria-label="test result"]').textContent, "failed");
  assert.equal(p.q(".step-indicator").textContent, "step 1 of 12");

  button.click();
  await p.settle();
  assert.deepEqual(source.runs, ["L12"]);
  assert.equal(button.hasAttribute("disabled"), true, "disabled while running");
  assert.equal(isHidden(p.q('[aria-label="run status"]')), false);
  assert.equal(p.q('[aria-label="run status"]').textContent, "Running…");

  source.emit({ id: "L12", state: "running" });
  await p.settle();
  p.q('[aria-label="back to list"]').click();
  await p.settle();
  assert.equal(isHidden(p.q('[aria-label="scenario"][data-id="L12"] [data-running]')), false, "the list shows running");
  await open(p, "L12");
  assert.equal(button.hasAttribute("disabled"), true, "still disabled when the scenario is opened again");

  source.emit({ id: "L12", state: "finished" });
  await p.settle();
  assert.equal(p.q('aside[aria-label="test info"] [aria-label="test result"]').textContent, "passed", "the new result in the sidebar");
  assert.equal(p.q('aside[aria-label="test info"] [aria-label="test result"]').getAttribute("data-status"), "passed");
  assert.equal(isHidden(p.q('aside[aria-label="test info"] [aria-label="test reason"]')), true, "the old reason is gone");
  assert.equal(p.q(".step-indicator").textContent, "step 1 of 7", "the viewer shows the new recording at step 1");
  assert.equal(p.q('[role="status"][data-day]').getAttribute("data-day"), "0");
  assert.equal(button.hasAttribute("disabled"), false, "enabled again");
  assert.equal(isHidden(p.q('[aria-label="run status"]')), true);

  p.q('[aria-label="back to list"]').click();
  await p.settle();
  const article = p.q('[aria-label="scenario"][data-id="L12"]');
  assert.equal(article.querySelector(".badge")?.textContent, "passed", "the list badge is the new result");
  assert.equal(isHidden(article.querySelector("[data-running]") as HTMLElement), true, "the running mark is gone");
  assert.equal(isHidden(p.q('[aria-label="run failed"]')), true, "no alert");
});

test("runs: a finished run of another scenario updates the list only, the viewer stays", async () => {
  const source = new FakeRunSource([L56, L12], [recording("L56", 5), recording("L12", 12)]);
  source.refreshReply = { entry: { ...L12, status: "passed", reason: null }, recording: recording("L12", 3) };
  const p = page(source);
  await p.settle();
  await open(p, "L56");
  source.emit({ id: "L12", state: "running" });
  source.emit({ id: "L12", state: "finished" });
  await p.settle();
  assert.equal(p.q(".step-indicator").textContent, "step 1 of 5", "the open scenario is unchanged");
  assert.equal(p.q('aside[aria-label="test info"] h2').textContent, "Males find a swarm by flight");
  p.q('[aria-label="back to list"]').click();
  await p.settle();
  assert.equal(p.q('[aria-label="scenario"][data-id="L12"] .badge').textContent, "passed");
});

test("runs: a failed run shows its message in an alert, and the run is no longer running", async () => {
  const source = new FakeRunSource([L12], [recording("L12", 12)]);
  const p = page(source);
  await p.settle();
  await open(p, "L12");
  runButton(p).click();
  await p.settle();
  source.emit({ id: "L12", state: "failed", message: "the engine exited with code 1" });
  await p.settle();
  const alert = p.q('[aria-label="run failed"]');
  assert.equal(alert.getAttribute("role"), "alert");
  assert.equal(isHidden(alert), false);
  assert.equal(alert.textContent, "the engine exited with code 1");
  assert.equal(runButton(p).hasAttribute("disabled"), false, "the button is enabled again");
  assert.equal(p.q('aside[aria-label="test info"] [aria-label="test result"]').textContent, "failed", "the result is unchanged");
});

test("runs: a launch that is refused shows the reason in the alert", async () => {
  const source = new FakeRunSource([L12], [recording("L12", 12)]);
  source.runReply = { ok: false, reason: "a run is already active" };
  const p = page(source);
  await p.settle();
  await open(p, "L12");
  runButton(p).click();
  await p.settle();
  const alert = p.q('[aria-label="run failed"]');
  assert.equal(isHidden(alert), false);
  assert.equal(alert.textContent, "a run is already active");
  assert.equal(runButton(p).hasAttribute("disabled"), false);
});

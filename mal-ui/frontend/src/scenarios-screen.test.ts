import { test } from "node:test";
import assert from "node:assert/strict";
import { parseHTML } from "linkedom";
import type { MapCell, SimUpdate, Summary } from "./backend.ts";
import { parseRecording, type Recording } from "./replay.ts";
import {
  badgeText, expectationLine, FetchScenarioSource, filterScenarios, fmtNum, fmtSigned, isReportScenario, mismatchLine,
  mountScenariosScreen, reportLines, StaticScenarioSource, verdictText, type RunAvailability, type RunEvent,
  type RunReply, type ScenarioCheck, type ScenarioEntry, type ScenarioRefresh, type ScenarioScreen, type ScenarioSource,
  type ScenarioTarget, type TargetMismatch,
} from "./scenarios-screen.ts";

// The Scenarios screen: the search, the list of scenarios as blog entries, the read-only viewer and the scenario's
// information beside it. The tab lists scenarios (the 31 ABM behaviour cases), never the tests of the application.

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
  return { id, version: 2, frames: Array.from({ length: n }, (_, i) => frame(i, n)) };
}

/** A declared check of the catalogue (an expectation of the scenario's spec). */
function declared(name: string): ScenarioCheck {
  return { source: "expectation", name, asserts: `${name}: the expectation the spec states` };
}

/** An entry of the catalogue with the fields the screen does not vary; `over` sets the rest. */
function scenario(id: string, over: Partial<ScenarioEntry> = {}): ScenarioEntry {
  return {
    id, title: `title ${id}`, description: `description ${id}`, setup: `setup ${id}`, implies: `implies ${id}`,
    expected: `expected ${id}`, closes: "Step 1", today: "", implemented: true, executable_today: true, mode: "gate",
    seed: 20261117, days: 5, variant: null, variants: [], seeded: { mosquitoes: 1, people: 0, aquatic: 0 },
    paper_refs: [], checks: [declared(`check of ${id}`)], status: "not run", reason: null, has_recording: false,
    ...over,
  };
}

const E00 = scenario("E00", {
  title: "Minimum harness case: one seeded female",
  description: "Checks the scenario harness itself with the smallest possible world",
  setup: "One host-seeking female adult of age zero, seeded at a known position.",
  implies: "If the seeded female is not where it was seeded, the harness is not reproducing its inputs.",
  expected: "Position, sex and state after one day match the seeded values.",
  today: "The harness places the seeded female and the one-day step keeps her where she was.",
  closes: "Step 0",
  paper_refs: ["Kelly et al. (2012)"],
  mode: "gate", seed: 20261117, days: 1,
  checks: [
    declared("Seeded female placed"),
    { source: "test", name: "test_adult_conservation_identity", asserts: "adults(d) = adults(d-1) - deaths(d) + emerged(d)" },
  ],
  status: "passed", reason: null, has_recording: true,
});

const E09 = scenario("E09", {
  title: "Water pools dry out",
  description: "Pools lose their water in the dry season",
  setup: "Pools with water at the start of the dry season, and no rain.",
  implies: "If the pools keep their water, the drying of the habitat is not modelled.",
  expected: "No wet pool is left at the end of the dry season.",
  closes: "Step 7",
  mode: "behaviour", seed: 7, days: 12,
  checks: [declared("Pools drain in the dry season"), { source: "test", name: "test_pools_dry_in_season", asserts: "wet pools fall to zero" }],
  status: "failed",
  reason: "assert 2 == 0: the pools were not dry",
  failures: [
    {
      source: "test", name: "test_pools_dry_in_season", assertion: "wet pools are zero on day 12", observed: 2, expected: 0,
      message: "2 pools still hold water", node_id: "test_scenarios.py::test_pools_dry_in_season[E09]",
    },
    { source: "expectation", name: "Pools drain in the dry season", assertion: "no pool refills", observed: null, expected: "none", message: null },
  ],
  duration_s: 1.2,
  has_recording: true,
  variant: "drought",
});

/** A scenario the chain does not implement yet: listed and greyed, never opened or run. */
const E04 = scenario("E04", {
  title: "Partial meal does not start the cycle",
  description: "Checks that a female whose blood meal is below target does not start the cycle",
  implemented: false,
  today: "Not implemented: needs Step 3 (the blood-meal volume and the gonotrophic cycle clock).",
  checks: [declared("No cycle after a partial meal")],
});

const E21 = scenario("E21", {
  title: "Males wait at the swarm site",
  description: "Males gather at the swarm site of their cell and wait for females",
  mode: "behaviour",
  checks: [declared("Males stay at the swarm site")],
  seeded: { mosquitoes: 4, people: 0, aquatic: 0 },
});

/** The three-scenario catalogue of the tests: one passed with a recording, one failed with failures, one not run. */
const CATALOGUE: ScenarioEntry[] = [E00, E09, E21];

function fixtureSource(): StaticScenarioSource {
  return new StaticScenarioSource(CATALOGUE, [recording("E00", 5), recording("E09", 12)]);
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

/** The text of the scenario's information (the sidebar) and of the list: a test id (L1, DA1, V1) is never in them. */
const TEST_ID = /\b(L|DA|V)\d+\b/;

// --- the search -----------------------------------------------------------------------------------

test("search: filterScenarios matches the id, the title and the description, whatever the letter case", () => {
  assert.deepEqual(filterScenarios(CATALOGUE, "dry").map((e) => e.id), ["E09"], "in the description and title");
  assert.deepEqual(filterScenarios(CATALOGUE, "SWARM").map((e) => e.id), ["E21"], "the letter case does not matter");
  assert.deepEqual(filterScenarios(CATALOGUE, "minimum").map((e) => e.id), ["E00"], "in the title");
  assert.deepEqual(filterScenarios(CATALOGUE, "e21").map((e) => e.id), ["E21"], "in the id");
  assert.deepEqual(filterScenarios(CATALOGUE, "gather").map((e) => e.id), ["E21"], "in the description");
});

test("search: an exact id lists that scenario only, and an empty query lists all", () => {
  const all = [...CATALOGUE, scenario("E-DF", { title: "dry fallback" })];
  assert.deepEqual(filterScenarios(all, "E09").map((e) => e.id), ["E09"]);
  assert.deepEqual(filterScenarios(all, "e-df").map((e) => e.id), ["E-DF"], "an exact id, with its hyphen");
  assert.deepEqual(filterScenarios(all, "").map((e) => e.id), ["E00", "E09", "E21", "E-DF"]);
  assert.deepEqual(filterScenarios(all, "   ").map((e) => e.id), ["E00", "E09", "E21", "E-DF"]);
});

test("search: with several words every word must appear", () => {
  assert.deepEqual(filterScenarios(CATALOGUE, "swarm site").map((e) => e.id), ["E21"]);
  assert.deepEqual(filterScenarios(CATALOGUE, "swarm dry").map((e) => e.id), []);
  assert.deepEqual(filterScenarios(CATALOGUE, "pools dry").map((e) => e.id), ["E09"]);
});

test("search: the search narrows the list on the page", async () => {
  const p = page();
  await p.settle();
  assert.deepEqual(listed(p), ["E00", "E09", "E21"]);
  p.type("swarm");
  assert.deepEqual(listed(p), ["E21"]);
  p.type("e09");
  assert.deepEqual(listed(p), ["E09"]);
});

test("search: a search that matches nothing lists no entry and says so", async () => {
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

// --- the list reads like a blog ------------------------------------------------------------------

test("list: each entry is a blog post with its title, its description, its id and its status; no control of a run in the list", async () => {
  const p = page();
  await p.settle();
  const article = p.q('[aria-label="scenario"][data-id="E09"]');
  assert.equal(article.tagName, "ARTICLE");
  assert.equal(article.querySelector("h3 button")?.textContent, "Water pools dry out", "the title opens the scenario");
  assert.equal(article.querySelector("p.scenario-description")?.textContent, "Pools lose their water in the dry season");
  assert.equal(article.querySelector(".scenario-id")?.textContent, "E09");
  assert.equal(article.querySelector(".badge")?.textContent, "failed");
  assert.equal(p.all('[aria-label="scenario"]').length, 3);
  const listPane = p.q('[aria-label="scenario list"]');
  for (const name of ["play", "pause playback", "step back", "step forward", "continue", "pause", "launch"]) {
    assert.ok(!listPane.querySelector(`[aria-label="${name}"]`), `no ${name} in the list`);
  }
});

test("list: a failed scenario says how many checks failed, in one line; a passed one says nothing of the kind", async () => {
  const p = page();
  await p.settle();
  assert.equal(p.q('[aria-label="scenario"][data-id="E09"] .scenario-failures').textContent, "2 failed checks");
  assert.equal(p.doc.querySelectorAll('[aria-label="scenario"][data-id="E00"] .scenario-failures').length, 0);
});

test("list: the screen renders exactly the entries the source gives, and never a test", async () => {
  const p = page(new StaticScenarioSource([E21, E00]));
  await p.settle();
  assert.deepEqual(listed(p), ["E21", "E00"], "the entries of the source, in its order");
  for (const id of listed(p)) assert.match(id, /^E(\d{2}|-DF)$/, `${id} is a scenario id`);
  const text = p.q('[aria-label="scenario list"]').textContent ?? "";
  assert.doesNotMatch(text, TEST_ID, "no test id in the list");
  assert.doesNotMatch(text, /test_/, "no test name in the list");
});

// --- the viewer -------------------------------------------------------------------------------

test("viewer: choosing a scenario with a recording shows the viewer at its first step, read only, with no zoom fields", async () => {
  const p = page();
  await p.settle();
  await open(p, "E00");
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
  // the zoom is the wheel, the drag and the keys: no numeric zoom fields and no zoom buttons
  for (const name of ["zoom rows from", "zoom rows to", "zoom columns from", "zoom columns to", "zoom", "zoom out", "zoom controls"]) {
    assert.equal(p.doc.querySelector(`[aria-label="${name}"]`), null, `no ${name} in the viewer`);
  }
  const viewer = p.q('[aria-label="scenario viewer"]');
  assert.doesNotMatch(viewer.textContent ?? "", /precise zoom/i, "no precise zoom block");
  const zoomButtons = [...viewer.querySelectorAll("button, input")].filter((c) => /zoom/i.test(c.getAttribute("aria-label") ?? c.textContent ?? ""));
  assert.equal(zoomButtons.length, 0, "no zoom button or field");
});

test("viewer: the right sidebar shows the scenario's information and nothing else", async () => {
  const p = page();
  await p.settle();
  await open(p, "E00");
  const aside = p.q('aside[aria-label="scenario info"]');
  assert.equal(aside.className, "scenario-info");
  assert.equal(aside.querySelector("p.scenario-id")?.textContent, "E00");
  assert.equal(aside.querySelector("h2")?.textContent, "Minimum harness case: one seeded female");
  const section = (label: string): HTMLElement => {
    const s = aside.querySelector<HTMLElement>(`section[aria-label="${label}"]`);
    assert.ok(s, `the ${label} section`);
    return s;
  };
  assert.equal(section("purpose").querySelector("p")?.textContent, E00.description, "Purpose");
  assert.equal(section("setup").querySelector("p")?.textContent, E00.setup, "Setup");
  assert.equal(section("implies").querySelector("h3")?.textContent, "What a pass or a fail implies");
  assert.equal(section("implies").querySelector("p")?.textContent, E00.implies, "What a pass or a fail implies");
  assert.equal(section("expected").querySelector("p")?.textContent, E00.expected, "Expected");
  assert.equal(section("today").querySelector("h3")?.textContent, "What the system does today");
  assert.equal(section("today").querySelector("p")?.textContent, E00.today, "What the system does today");
  assert.equal(aside.querySelector('[aria-label="run scenario"]'), null, "the Run scenario control is in the viewer column, not the sidebar");
  assert.equal(section("closes").querySelector("p")?.textContent, "Step 0", "Closes");
  assert.equal(isHidden(section("paper references")), false, "the paper references are shown");
  assert.deepEqual([...section("paper references").querySelectorAll("li")].map((li) => li.textContent), ["Kelly et al. (2012)"]);
  assert.equal(section("seeded").querySelector('[data-field="mosquitoes"]')?.textContent, "1");
  assert.equal(section("seeded").querySelector('[data-field="people"]')?.textContent, "0");
  assert.equal(section("seeded").querySelector('[data-field="aquatic"]')?.textContent, "0");
  assert.equal(section("seeded").querySelector('[data-field="mode"]')?.textContent, "gate");
  assert.equal(section("seeded").querySelector('[data-field="seed"]')?.textContent, "20261117");
  assert.equal(section("seeded").querySelector('[data-field="days"]')?.textContent, "1");
  assert.equal(isHidden(section("seeded").querySelector("[data-variant]") as HTMLElement), true, "no variant shown");
  const checks = [...section("checks").querySelectorAll("li")];
  assert.deepEqual(checks.map((c) => c.querySelector(".check-name")?.textContent), ["Seeded female placed", "test_adult_conservation_identity"]);
  assert.deepEqual(checks.map((c) => c.querySelector(".source-badge")?.textContent), ["expectation", "test"]);
  assert.equal(checks[1]?.querySelector(".check-asserts")?.textContent, "adults(d) = adults(d-1) - deaths(d) + emerged(d)");
  assert.equal(aside.querySelector('[aria-label="scenario result"]')?.textContent, "passed");
  assert.equal(isHidden(aside.querySelector('[aria-label="scenario reason"]') as HTMLElement), true, "no reason");
  assert.equal(isHidden(section("failed checks")), true, "no failed checks");
  assert.equal(aside.querySelector("button, input, select, form"), null, "no control in the sidebar");
  assert.equal(p.doc.querySelector('aside[aria-label="test info"]'), null, "the sidebar is not the test one");
});

test("viewer: a variant is shown with its name, and a scenario with no variant shows none", async () => {
  const p = page(new StaticScenarioSource([E09], [recording("E09", 3)]));
  await p.settle();
  await open(p, "E09");
  const note = p.q('aside[aria-label="scenario info"] [data-variant]');
  assert.equal(isHidden(note), false);
  assert.equal(note.textContent, "Variant shown: drought");
});

test("viewer: play advances the steps in order up to the last one, and then stops by itself", async () => {
  const p = page();
  await p.settle();
  await open(p, "E00");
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

test("viewer: pause holds the step shown, and play is offered again", async () => {
  const p = page();
  await p.settle();
  await open(p, "E09");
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

test("viewer: stepping forward and back moves one step at a time, and going back shows what was shown before", async () => {
  const p = page();
  await p.settle();
  await open(p, "E09");
  const player = p.screen.player();
  assert.ok(player);
  for (let i = 0; i < 9; i++) p.q('[aria-label="step forward"]').click();
  assert.equal(p.q('[aria-label="replay controls"] .step-indicator').textContent, "step 10 of 12");
  p.q('[aria-label="step forward"]').click();
  assert.equal(p.q('[aria-label="replay controls"] .step-indicator').textContent, "step 11 of 12");
  const firstMap = mapSnapshot(p);
  const firstSummary = summarySnapshot(p);
  p.q('[aria-label="step back"]').click();
  p.q('[aria-label="step back"]').click();
  assert.equal(player.index, 8, "step 9 of 12 (index 8)");
  assert.equal(p.q('[role="status"][data-day]').getAttribute("data-day"), "8");
  p.q('[aria-label="step forward"]').click();
  p.q('[aria-label="step forward"]').click();
  assert.equal(mapSnapshot(p), firstMap, "step 11 again shows the map of its first time");
  assert.equal(summarySnapshot(p), firstSummary);
});

test("viewer: at the first step stepping back is not offered; at the last step stepping forward and play are not", async () => {
  const p = page();
  await p.settle();
  await open(p, "E00");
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

test("viewer: a recording with no frame says that the run recorded no frames; no replay control", async () => {
  const p = page(new StaticScenarioSource(CATALOGUE, [{ id: "E09", version: 2, frames: [] }]));
  await p.settle();
  await open(p, "E09");
  const note = p.q('[aria-label="scenario viewer"] p.empty');
  assert.equal(note.textContent, "The run recorded no frames");
  assert.equal(isHidden(note), false);
  assert.equal(isHidden(p.q('[aria-label="replay controls"]')), true, "nothing to play");
  assert.equal(p.q('aside[aria-label="scenario info"] [aria-label="scenario result"]').textContent, "failed", "the result is shown");
});

test("viewer: a scenario with no recording shows its information and says so; no replay control", async () => {
  const p = page();
  await p.settle();
  await open(p, "E21");
  assert.equal(p.q('[aria-label="scenario viewer"]').hasAttribute("hidden"), false);
  assert.equal(p.q('[aria-label="scenario viewer"] p.empty').textContent, "This scenario has no recording yet");
  assert.equal(isHidden(p.q('[aria-label="scenario viewer"] p.empty')), false);
  assert.equal(isHidden(p.q('[aria-label="replay controls"]')), true, "no replay control is offered");
  assert.equal(p.doc.querySelectorAll('[role="gridcell"]').length, 0, "no map");
  const aside = p.q('aside[aria-label="scenario info"]');
  assert.equal(aside.querySelector("h2")?.textContent, "Males wait at the swarm site");
  assert.equal(aside.querySelector('[aria-label="scenario result"]')?.textContent, "not run");
  assert.equal(isHidden(p.q('section[aria-label="paper references"]')), true, "no paper references: the section is hidden");
});

test("viewer: a failed scenario shows its result and reason, and its recorded steps can be played", async () => {
  const p = page();
  await p.settle();
  await open(p, "E09");
  const aside = p.q('aside[aria-label="scenario info"]');
  assert.equal(aside.querySelector('[aria-label="scenario result"]')?.textContent, "failed");
  assert.equal(aside.querySelector('[aria-label="scenario result"]')?.getAttribute("data-status"), "failed");
  assert.equal(aside.querySelector('[aria-label="scenario reason"]')?.textContent, "assert 2 == 0: the pools were not dry");
  const player = p.screen.player();
  assert.ok(player);
  p.q('[aria-label="play"]').click();
  let guard = 0;
  while (player.playing && guard++ < 30) player.tick();
  assert.equal(player.index, 11, "the playback reaches the last recorded step");
});

test("viewer: the failed checks show each name, its assertion, its observed and expected values, and its message", async () => {
  const p = page();
  await p.settle();
  await open(p, "E09");
  const failed = p.q('section[aria-label="failed checks"]');
  assert.equal(isHidden(failed), false);
  const items = [...failed.querySelectorAll("li")];
  assert.equal(items.length, 2);
  const first = items[0] as HTMLElement;
  assert.equal(first.querySelector(".check-name")?.textContent, "test_pools_dry_in_season");
  assert.equal(first.querySelector(".source-badge")?.textContent, "test");
  assert.equal(first.querySelector(".check-assertion")?.textContent, "wet pools are zero on day 12");
  const values = [...first.querySelectorAll("dt, dd")].map((n) => n.textContent);
  assert.deepEqual(values, ["observed", "2", "expected", "0"], "observed and expected, JSON-stringified");
  assert.equal(first.querySelector(".check-message")?.textContent, "2 pools still hold water");
  const second = items[1] as HTMLElement;
  assert.equal(second.querySelector(".check-name")?.textContent, "Pools drain in the dry season");
  assert.equal(second.querySelector("[data-observed]")?.textContent, "null", "a null observed value is written as null");
  assert.equal(second.querySelector("[data-expected]")?.textContent, '"none"');
  assert.equal(second.querySelector(".check-message"), null, "no message when there is none");
});

test("viewer: the failed checks are hidden when no check failed", async () => {
  const p = page();
  await p.settle();
  await open(p, "E00");
  assert.equal(isHidden(p.q('section[aria-label="failed checks"]')), true);
});

test("viewer: the sidebar and the list hold no text that looks like a test id (L1, DA1, V1)", async () => {
  const p = page();
  await p.settle();
  await open(p, "E09");
  const aside = p.q('aside[aria-label="scenario info"]');
  assert.doesNotMatch(aside.textContent ?? "", TEST_ID);
  p.q('[aria-label="back to list"]').click();
  await p.settle();
  assert.doesNotMatch(p.q('[aria-label="scenario list"]').textContent ?? "", TEST_ID);
});

test("viewer: going back to the list keeps the search as it was and closes the recording", async () => {
  const p = page();
  await p.settle();
  p.type("swarm");
  await open(p, "E21");
  p.q('[aria-label="back to list"]').click();
  await p.settle();
  assert.equal((p.q('[aria-label="search scenarios"]') as HTMLInputElement).value, "swarm");
  assert.deepEqual(listed(p), ["E21"]);
  assert.equal(isHidden(p.q('[aria-label="scenario list"]')), false);
  assert.equal(isHidden(p.q('[aria-label="scenario viewer"]')), true);
  assert.equal(p.screen.player(), null, "the recording is closed");
});

// --- the sources and the load -------------------------------------------------------------------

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
  const source = new FakeRunSource([E09], [recording("E09", 12)]);
  const p = page(source);
  await p.settle();
  assert.equal(p.all('[role="alert"]').length, 0, "no alert at rest");
  await open(p, "E09");
  runButton(p).click();
  await p.settle();
  source.emit({ id: "E09", state: "failed", message: "the engine exited with code 1" });
  await p.settle();
  assert.equal(p.all('[role="alert"]').length, 1, "one alert while the failure is shown");
  runButton(p).click();
  await p.settle();
  assert.equal(p.all('[role="alert"]').length, 0, "no alert once it is hidden again");
});

test("FetchScenarioSource reads the catalogue (a list, or an object with scenarios) and the recordings, and a missing recording is null", async () => {
  const realFetch = globalThis.fetch;
  const asked: string[] = [];
  globalThis.fetch = (async (input: string | URL | Request): Promise<Response> => {
    const url = String(input);
    asked.push(url);
    if (url === "scenarios/catalogue.json") return new Response(JSON.stringify({ scenarios: [E00] }), { status: 200 });
    if (url === "scenarios/recordings/E00.recording.json") {
      return new Response(JSON.stringify(recording("E00", 2)), { status: 200 });
    }
    return new Response("", { status: 404 });
  }) as typeof fetch;
  try {
    const source = new FetchScenarioSource();
    assert.deepEqual((await source.catalogue()).map((e) => e.id), ["E00"]);
    const rec = await source.recording("E00");
    assert.equal(rec?.frames.length, 2);
    assert.equal(await source.recording("E99"), null);
    assert.deepEqual(asked, [
      "scenarios/catalogue.json", "scenarios/recordings/E00.recording.json", "scenarios/recordings/E99.recording.json",
    ]);
  } finally {
    globalThis.fetch = realFetch;
  }
});

test("FetchScenarioSource accepts a bare list as the catalogue", async () => {
  const realFetch = globalThis.fetch;
  globalThis.fetch = (async (): Promise<Response> => new Response(JSON.stringify([E21]), { status: 200 })) as typeof fetch;
  try {
    assert.deepEqual((await new FetchScenarioSource().catalogue()).map((e) => e.id), ["E21"]);
  } finally {
    globalThis.fetch = realFetch;
  }
});

// --- the runs (launch from the viewer; the result after a run replaces the declared one's result) ----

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

test("run: without run support there is no run button and no note", async () => {
  const p = page(fixtureSource());
  await p.settle();
  await open(p, "E09");
  assert.equal(isHidden(runButton(p)), true, "no run button");
  assert.equal(isHidden(p.q('[aria-label="run unavailable"]')), true, "no note");
  assert.equal(isHidden(p.q('[aria-label="run status"]')), true);
  assert.equal(p.all('[data-running]').every(isHidden), true, "no running mark");
});

test("run: without a development workspace the run button is shown but disabled, the page says it needs the workspace, and the recording still plays", async () => {
  const source = new FakeRunSource([E09], [recording("E09", 12)]);
  source.availability = { available: false, reason: "no workspace is saved: choose the folder of the repository" };
  const p = page(source);
  await p.settle();
  await open(p, "E09");
  assert.equal(isHidden(runButton(p)), false, "the run button is shown, not hidden");
  assert.equal(runButton(p).hasAttribute("disabled"), true, "and disabled");
  const note = p.q('[aria-label="run unavailable"]');
  assert.equal(isHidden(note), false);
  assert.match(note.textContent ?? "", /^Running a scenario needs the development workspace \(no workspace is saved/);
  runButton(p).click();
  await p.settle();
  assert.deepEqual(source.runs, [], "a disabled control launches nothing");
  assert.equal(p.q(".step-indicator").textContent, "step 1 of 12", "the stored recording still plays");
  p.q('[aria-label="play"]').click();
  assert.equal(p.screen.player()?.playing, true);
});

test("run: a workspace chosen after the tab was mounted enables the run button when a scenario is opened", async () => {
  const source = new FakeRunSource([E09], [recording("E09", 12)]);
  source.availability = { available: false, reason: "no workspace is saved: choose the folder of the repository" };
  const p = page(source);
  await p.settle();
  await open(p, "E09");
  assert.equal(runButton(p).hasAttribute("disabled"), true, "no workspace yet");
  source.availability = { available: true };            // the author chooses the workspace on the Data screen
  p.q('[aria-label="back to list"]').click();
  await p.settle();
  await open(p, "E09");
  await p.settle();
  assert.equal(runButton(p).hasAttribute("disabled"), false, "the availability is asked again when a scenario is opened");
  assert.equal(isHidden(p.q('[aria-label="run unavailable"]')), true, "and the note is gone");
});

test("run: while a run is in progress the Run scenario control of the viewer is disabled for every scenario, and the list has none", async () => {
  const source = new FakeRunSource(CATALOGUE, [recording("E00", 5), recording("E09", 12)]);
  const p = page(source);
  await p.settle();
  await open(p, "E00");
  source.emit({ id: "E09", state: "running" });
  await p.settle();
  assert.equal(runButton(p).hasAttribute("disabled"), true, "E00 is open: disabled while E09 runs");
  assert.equal(isHidden(p.q('[aria-label="run status"]')), true, "the progress is E09's, not E00's");
  p.q('[aria-label="back to list"]').click();
  await p.settle();
  assert.equal(p.all('[aria-label="scenario list"] [aria-label="run scenario"]').length, 0, "no run control in the list");
  assert.equal(isHidden(p.q('[aria-label="scenario"][data-id="E09"] [data-running]')), false, "the list shows E09 running");
  await open(p, "E09");
  assert.equal(isHidden(p.q('[aria-label="run status"]')), false, "the progress of E09 is shown in its viewer");
  assert.equal(runButton(p).hasAttribute("disabled"), true);
  source.emit({ id: "E09", state: "finished" });
  await p.settle();
  assert.equal(runButton(p).hasAttribute("disabled"), false, "enabled again when the run ends");
});

test("run: with no recording and runs available the viewer says how to run it", async () => {
  const source = new FakeRunSource([E21], []);
  const p = page(source);
  await p.settle();
  await open(p, "E21");
  assert.equal(p.q('[aria-label="scenario viewer"] p.empty').textContent, "This scenario has no recording yet");
  assert.equal(isHidden(runButton(p)), false, "the run button is offered");
  const hint = p.all('[aria-label="scenario viewer"] p.empty')[1] as HTMLElement;
  assert.equal(hint.textContent, "Press Run scenario to run it");
  assert.equal(isHidden(hint), false, "the hint is shown");
});

test("run: a run is disabled while it runs; its finished result replaces the old one in the sidebar, the list and the viewer", async () => {
  const source = new FakeRunSource([E09], [recording("E09", 12)]);
  source.refreshReply = { entry: { ...E09, status: "passed", reason: null, failures: [] }, recording: recording("E09", 7) };
  const p = page(source);
  await p.settle();
  assert.equal(source.listening, 1, "the screen listens to the run events");
  await open(p, "E09");
  const button = runButton(p);
  assert.equal(isHidden(button), false, "the run button is shown");
  assert.equal(button.hasAttribute("disabled"), false);
  assert.equal(p.q('aside[aria-label="scenario info"] [aria-label="scenario result"]').textContent, "failed");
  assert.equal(p.q('section[aria-label="failed checks"]').hasAttribute("hidden"), false);
  assert.equal(p.q(".step-indicator").textContent, "step 1 of 12");

  button.click();
  await p.settle();
  assert.deepEqual(source.runs, ["E09"]);
  assert.equal(button.hasAttribute("disabled"), true, "disabled while running");
  assert.equal(isHidden(p.q('[aria-label="run status"]')), false);
  assert.equal(p.q('[aria-label="run status"]').textContent, "Running…");

  source.emit({ id: "E09", state: "running" });
  await p.settle();
  p.q('[aria-label="back to list"]').click();
  await p.settle();
  assert.equal(isHidden(p.q('[aria-label="scenario"][data-id="E09"] [data-running]')), false, "the list shows running");
  await open(p, "E09");
  assert.equal(button.hasAttribute("disabled"), true, "still disabled when the scenario is opened again");

  source.emit({ id: "E09", state: "finished" });
  await p.settle();
  const result = p.q('aside[aria-label="scenario info"] [aria-label="scenario result"]');
  assert.equal(result.textContent, "passed", "the new result in the sidebar");
  assert.equal(result.getAttribute("data-status"), "passed");
  assert.equal(isHidden(p.q('aside[aria-label="scenario info"] [aria-label="scenario reason"]')), true, "the old reason is gone");
  assert.equal(isHidden(p.q('section[aria-label="failed checks"]')), true, "the old failed checks are gone");
  assert.equal(p.q(".step-indicator").textContent, "step 1 of 7", "the viewer shows the new recording at step 1");
  assert.equal(p.q('[role="status"][data-day]').getAttribute("data-day"), "0");
  assert.equal(button.hasAttribute("disabled"), false, "enabled again");
  assert.equal(isHidden(p.q('[aria-label="run status"]')), true);

  p.q('[aria-label="back to list"]').click();
  await p.settle();
  const article = p.q('[aria-label="scenario"][data-id="E09"]');
  assert.equal(article.querySelector(".badge")?.textContent, "passed", "the list badge is the new result");
  assert.equal(isHidden(article.querySelector("[data-running]") as HTMLElement), true, "the running mark is gone");
  assert.equal(article.querySelector(".scenario-failures"), null, "no failure note once the result is passed");
  assert.equal(isHidden(p.q('[aria-label="run failed"]')), true, "no alert");
});

test("run: a finished run of another scenario updates the list only, the viewer stays", async () => {
  const source = new FakeRunSource(CATALOGUE, [recording("E00", 5), recording("E09", 12)]);
  source.refreshReply = { entry: { ...E09, status: "passed", reason: null, failures: [] }, recording: recording("E09", 3) };
  const p = page(source);
  await p.settle();
  await open(p, "E00");
  source.emit({ id: "E09", state: "running" });
  source.emit({ id: "E09", state: "finished" });
  await p.settle();
  assert.equal(p.q(".step-indicator").textContent, "step 1 of 5", "the open scenario is unchanged");
  assert.equal(p.q('aside[aria-label="scenario info"] h2').textContent, "Minimum harness case: one seeded female");
  p.q('[aria-label="back to list"]').click();
  await p.settle();
  assert.equal(p.q('[aria-label="scenario"][data-id="E09"] .badge').textContent, "passed");
});

test("run: a failed run shows its message in an alert, and the run is no longer running", async () => {
  const source = new FakeRunSource([E09], [recording("E09", 12)]);
  const p = page(source);
  await p.settle();
  await open(p, "E09");
  runButton(p).click();
  await p.settle();
  source.emit({ id: "E09", state: "failed", message: "the engine exited with code 1" });
  await p.settle();
  const alert = p.q('[aria-label="run failed"]');
  assert.equal(alert.getAttribute("role"), "alert");
  assert.equal(isHidden(alert), false);
  assert.equal(alert.textContent, "the engine exited with code 1");
  assert.equal(runButton(p).hasAttribute("disabled"), false, "the button is enabled again");
  assert.equal(p.q('aside[aria-label="scenario info"] [aria-label="scenario result"]').textContent, "failed", "the result is unchanged");
});

test("run: a launch that is refused shows the reason in the alert", async () => {
  const source = new FakeRunSource([E09], [recording("E09", 12)]);
  source.runReply = { ok: false, reason: "a run is already active" };
  const p = page(source);
  await p.settle();
  await open(p, "E09");
  runButton(p).click();
  await p.settle();
  const alert = p.q('[aria-label="run failed"]');
  assert.equal(isHidden(alert), false);
  assert.equal(alert.textContent, "a run is already active");
  assert.equal(runButton(p).hasAttribute("disabled"), false);
});

test("viewer: a recording of an older format says so and asks to run the scenario again", async () => {
  class OldRecordings extends StaticScenarioSource {
    override async recording(): Promise<Recording | null> {
      return parseRecording({ id: "E00", version: 1, frames: [] });
    }
  }
  const p = page(new OldRecordings(CATALOGUE, []));
  await p.settle();
  await open(p, "E00");
  const empty = p.all('section[aria-label="scenario viewer"] p.empty')[0];
  assert.match(empty?.textContent ?? "", /could not be loaded.*older version of the recorder.*run the scenario again/);
  assert.equal(isHidden(empty as HTMLElement), false);
  assert.equal(p.doc.querySelector(".viewer-app")?.children.length, 0, "nothing is played");
});

// --- layout and the status of each check -----------------------------------------------------------------------

test("viewer: the controls (back, run, replay) are in one bar above the viewer, and the card is the layout's own column", async () => {
  const p = page(new StaticScenarioSource(CATALOGUE, [recording("E00", 5)]));
  await p.settle();
  await open(p, "E00");
  const bar = p.q(".viewer-bar");
  for (const sel of ['[aria-label="back to list"]', '[aria-label="replay controls"]', '[aria-label="step forward"]', "span.step-indicator"]) {
    assert.ok(bar.querySelector(sel), `${sel} is in the bar`);
  }
  const main = p.q(".viewer-main");
  assert.equal(main.firstElementChild, bar, "the bar comes first in the viewer column");
  assert.ok(main.querySelector(".viewer-app"), "the viewer follows");
  assert.equal(p.root.querySelectorAll("header.app-header").length, 0, "the application header is not repeated in the tab");
  const info = p.q('aside[aria-label="scenario info"]');
  assert.ok(p.q(".viewer-layout").contains(info), "the card is in the layout");
  assert.ok(!main.contains(info), "the card is not inside the viewer column");
});

const TEST_CHECKS: ScenarioCheck[] = [
  { source: "test", name: "test_green", asserts: "a" },
  { source: "test", name: "test_red", asserts: "b" },
  { source: "test", name: "test_skipped", asserts: "c" },
  { source: "test", name: "test_pending", asserts: "d" },
];

async function openChecks(over: Partial<ScenarioEntry>): Promise<Page> {
  const entry = scenario("E50", { checks: TEST_CHECKS, has_recording: true, ...over });
  const p = page(new StaticScenarioSource([entry], [recording("E50", 3)]));
  await p.settle();
  await open(p, "E50");
  return p;
}

const statusOf = (p: Page, name: string): { item: string | null; word: string; label: string | null } => {
  const item = p.all('section[aria-label="checks"] li').find((li) => li.querySelector(".check-name")?.textContent === name);
  assert.ok(item, `${name} is listed`);
  const badge = item.querySelector(".check-status");
  assert.ok(badge, `${name} has a status word`);
  return { item: item.getAttribute("data-status"), word: badge.textContent ?? "", label: badge.getAttribute("data-status") };
};

test("checks: before a run every check shows the status 'not run'", async () => {
  const p = await openChecks({});
  for (const c of TEST_CHECKS) assert.deepEqual(statusOf(p, c.name), { item: "not run", word: "not run", label: "not run" });
});

test("checks: after a run each check shows its own status, as a word and as data-status", async () => {
  const results: ScenarioCheck[] = [
    { source: "test", name: "test_green", status: "passed", assertion: "a" },
    { source: "test", name: "test_red", status: "failed", assertion: "b", observed: 2, expected: 0, message: "2 left" },
    { source: "test", name: "test_skipped", status: "skipped", assertion: "c" },
    { source: "test", name: "test_pending", status: "pending", assertion: "d" },
  ];
  const p = await openChecks({ status: "failed", failures: [results[1]!], check_results: results });
  assert.deepEqual(statusOf(p, "test_green"), { item: "passed", word: "passed", label: "passed" });
  assert.deepEqual(statusOf(p, "test_red"), { item: "failed", word: "failed", label: "failed" });
  assert.deepEqual(statusOf(p, "test_skipped"), { item: "skipped", word: "skipped", label: "skipped" });
  assert.deepEqual(statusOf(p, "test_pending"), { item: "not run", word: "not run", label: "not run" });
  // a failed check keeps its assertion, its observed and expected values and its message in the failed checks
  const failed = p.q('section[aria-label="failed checks"]');
  assert.equal(failed.querySelector(".check-name")?.textContent, "test_red");
  assert.equal(failed.querySelector("[data-observed]")?.textContent, "2");
  assert.equal(failed.querySelector(".check-message")?.textContent, "2 left");
});

test("checks: a failed check known only by the failures list is still shown failed", async () => {
  const p = await openChecks({ status: "failed", failures: [{ source: "test", name: "test_red", assertion: "b" }] });
  assert.equal(statusOf(p, "test_red").word, "failed");
  assert.equal(statusOf(p, "test_green").word, "not run");
});

// --- not implemented: listed, greyed, never opened or run ------------------------------------------

test("not implemented: the entry is greyed; its title is plain text, it has no open control, and a badge says Not implemented", async () => {
  const p = page(new StaticScenarioSource([E00, E04]));
  await p.settle();
  const article = p.q('[aria-label="scenario"][data-id="E04"]');
  assert.equal(article.getAttribute("aria-disabled"), "true", "the entry is disabled");
  assert.equal(article.querySelector("[data-open]"), null, "no open control");
  assert.equal(article.querySelector("button"), null, "no button in the entry");
  assert.equal(article.querySelector("h3")?.textContent, "Partial meal does not start the cycle", "the title is text");
  assert.equal(article.querySelector('[data-implemented="false"]')?.textContent, "Not implemented", "the badge");
  assert.equal(article.querySelector(".scenario-description")?.textContent,
    "Checks that a female whose blood meal is below target does not start the cycle");
  assert.doesNotMatch(article.textContent ?? "", /Run scenario/, "no run control in the entry");
  const implemented = p.q('[aria-label="scenario"][data-id="E00"]');
  assert.equal(implemented.hasAttribute("aria-disabled"), false, "an implemented entry is not disabled");
  assert.ok(implemented.querySelector("[data-open]"), "an implemented entry opens");
  assert.equal(implemented.querySelector('[data-implemented="false"]'), null, "and has no badge");
});

test("not implemented: a click on the entry opens nothing, and the entry stays in the list and in the search", async () => {
  const p = page(new StaticScenarioSource([E00, E04]));
  await p.settle();
  p.event("click", p.q('[aria-label="scenario"][data-id="E04"]'));
  p.event("click", p.q('[aria-label="scenario"][data-id="E04"] h3'));
  await p.settle();
  assert.equal(isHidden(p.q('[aria-label="scenario list"]')), false, "the list is still shown");
  assert.equal(isHidden(p.q('[aria-label="scenario viewer"]')), true, "the viewer is not opened");
  assert.deepEqual(listed(p), ["E00", "E04"], "listed");
  p.type("cycle");
  assert.deepEqual(listed(p), ["E04"], "the search finds it by its description");
  p.type("e04");
  assert.deepEqual(listed(p), ["E04"], "and by its id");
});

test("not implemented: the filter matches it like any scenario", () => {
  assert.deepEqual(filterScenarios([E00, E04], "partial").map((e) => e.id), ["E04"]);
  assert.deepEqual(filterScenarios([E00, E04], "E04").map((e) => e.id), ["E04"]);
});

// --- the scenarios that report paper values (targets and mismatches) -----------------------------

/** A point with its standard error, stated by a paper (the target of a report scenario). */
const MINAKAWA: ScenarioTarget = {
  id: "T1", quantity: "Days with water per pool", unit: "days",
  expected: { point: 61.8, se: 10.5, low: null, high: null, stated_as: "point_se" },
  source: { ref: "Minakawa 2005", locator: "Table 1" }, seeds: { first: 1, count: 10 },
};

/** An interval stated by a paper, with no point. */
const ADULTS_INTERVAL: ScenarioTarget = {
  id: "T2", quantity: "Adults per cell", unit: "adults",
  expected: { point: null, se: null, low: 40, high: 80, stated_as: "interval" },
  source: { ref: "Kelly et al. (2012)", locator: "Figure 3" }, seeds: { first: 1, count: 5 },
};

/** The mismatch of the point target: the simulated mean 58.2, its 95 % interval, 10 seeds, a signed -3.6 (-6 %). */
const MM_POINT: TargetMismatch = {
  target: "T1", quantity: "Days with water per pool", unit: "days", expected: MINAKAWA.expected, source: MINAKAWA.source,
  simulated: { mean: 58.2, sd: 4.1, se: 1.3, n: 10, ci95: [55.6, 60.8], values: [] },
  mismatch: { signed: -3.6, relative_pct: -6, interval_distance: null, interval_status: null, z: -0.34 },
};

/** The mismatch of the interval target: the simulated mean 88 lies outside 40 to 80 (signed against its midpoint 60). */
const MM_INTERVAL: TargetMismatch = {
  target: "T2", quantity: "Adults per cell", unit: "adults", expected: ADULTS_INTERVAL.expected, source: ADULTS_INTERVAL.source,
  simulated: { mean: 88, sd: 2.5, se: 1.1, n: 5, ci95: [84.2, 91.8], values: [] },
  mismatch: { signed: 28, relative_pct: null, interval_distance: 8, interval_status: "outside", z: null },
};

/** A report scenario before its run: its declared targets, status not run, no result. */
const R30_BEFORE = scenario("R30", {
  title: "Water pools against the field table", description: "Days with water per pool and adults per cell, against the papers",
  mode: "behaviour", targets: [MINAKAWA, ADULTS_INTERVAL], has_recording: false,
});

/** The same report scenario after its run: reported, with its mismatches and a recording. */
const R30_RUN: ScenarioEntry = {
  ...R30_BEFORE, status: "reported", reason: null, has_recording: true, mismatches: [MM_POINT, MM_INTERVAL],
};

/** The verdict words that must never read as a pass or a fail on a report card. */
const VERDICT_WORDS = /\b(passed|failed|pass|fail)\b/;

test("report: before a run the card shows the declared expectation, no verdict, and the badge says reported", async () => {
  const p = page(new StaticScenarioSource([R30_BEFORE]));
  await p.settle();
  const article = p.q('[aria-label="scenario"][data-id="R30"]');
  assert.equal(article.querySelector(".badge")?.textContent, "reported", "the badge text");
  assert.equal(article.querySelector(".badge")?.getAttribute("data-status"), "not run", "the status is still not run");
  const lines = [...article.querySelectorAll("ul.target-lines > li")].map((li) => li.textContent);
  assert.deepEqual(lines, [
    "Days with water per pool: Expected 61.8 (Minakawa 2005)",
    "Adults per cell: Expected interval 40 to 80 (Kelly et al. (2012))",
  ], "one line per target, the declared expectation");
  assert.doesNotMatch(article.textContent ?? "", /mismatch|inside|outside|overlap-only/, "no verdict before the run");
  assert.doesNotMatch(article.textContent ?? "", VERDICT_WORDS, "no passed or failed on the card");
  assert.equal(article.querySelector(".scenario-failures"), null, "no failed-checks note");
});

test("report: after a run the card shows each mismatch in place of a pass or a fail, with its sign and its verdict in text", async () => {
  const p = page(new StaticScenarioSource([R30_RUN], [recording("R30", 3)]));
  await p.settle();
  const article = p.q('[aria-label="scenario"][data-id="R30"]');
  assert.equal(article.querySelector(".badge")?.textContent, "reported");
  assert.equal(article.querySelector(".badge")?.getAttribute("data-status"), "reported");
  const lines = [...article.querySelectorAll("ul.target-lines > li")].map((li) => li.textContent);
  assert.deepEqual(lines, [
    "Days with water per pool: expected 61.8, simulated 58.2, mismatch -3.6 (-6 %)",
    "Adults per cell: expected interval 40 to 80, simulated 88, mismatch +28, outside",
  ]);
  assert.doesNotMatch(article.textContent ?? "", VERDICT_WORDS, "no passed or failed on the card");
});

test("report: an old result without mismatches still renders, with the expectation and no verdict", async () => {
  const old: ScenarioEntry = { ...R30_BEFORE, status: "reported", has_recording: true };
  const p = page(new StaticScenarioSource([old], [recording("R30", 2)]));
  await p.settle();
  const article = p.q('[aria-label="scenario"][data-id="R30"]');
  assert.equal(article.querySelectorAll("ul.target-lines > li").length, 2, "the two targets are listed");
  assert.equal(article.querySelector("ul.target-lines > li")?.textContent, "Days with water per pool: Expected 61.8 (Minakawa 2005)");
  await open(p, "R30");
  assert.equal(p.doc.querySelector('section[aria-label="mismatch"]')?.hasAttribute("hidden"), true, "no mismatch section");
  assert.equal(p.q('[aria-label="scenario result"]').textContent, "reported", "the sidebar says reported");
});

test("report: an ordinary scenario is unchanged, with no target lines and its pass or fail", async () => {
  const p = page();
  await p.settle();
  assert.equal(p.doc.querySelectorAll('[aria-label="scenario"][data-id="E00"] ul.target-lines').length, 0);
  assert.equal(p.q('[aria-label="scenario"][data-id="E00"] .badge').textContent, "passed");
  assert.equal(p.q('[aria-label="scenario"][data-id="E09"] .badge').textContent, "failed");
});

test("report: the viewer of the first run shows the point target with its SE, source, simulated interval, seeds and signed mismatch", async () => {
  const p = page(new StaticScenarioSource([R30_RUN], [recording("R30", 3)]));
  await p.settle();
  await open(p, "R30");
  const section = p.q('section[aria-label="mismatch"]');
  assert.equal(isHidden(section), false, "the mismatch section is shown");
  const viewerApp = p.q(".viewer-app");
  assert.equal(section.previousElementSibling, viewerApp, "the section sits after the recording");
  const item = section.querySelector('li[data-target="T1"]');
  assert.ok(item, "the item of the point target");
  assert.equal(item?.querySelector(".target-quantity")?.textContent, "Days with water per pool (days)");
  assert.equal(item?.querySelector("dd[data-expected]")?.textContent, "61.8, SE 10.5, Minakawa 2005, Table 1");
  assert.equal(item?.querySelector("dd[data-simulated]")?.textContent, "58.2, 95 % CI 55.6 to 60.8, 10 seeds");
  assert.equal(item?.querySelector("dd[data-mismatch]")?.textContent, "-3.6 (-6 %)", "the sign is in the text");
});

test("report: the interval target shows its verdict in text, and its plot is an image with the same sentence", async () => {
  const p = page(new StaticScenarioSource([R30_RUN], [recording("R30", 3)]));
  await p.settle();
  await open(p, "R30");
  const item = p.q('section[aria-label="mismatch"] li[data-target="T2"]');
  assert.equal(item.querySelector("dd[data-mismatch]")?.textContent, "+28, outside");
  assert.equal(item.querySelector("dd[data-expected]")?.textContent, "interval 40 to 80, Kelly et al. (2012), Figure 3");
  assert.equal(item.querySelector("dd[data-simulated]")?.textContent, "88, 95 % CI 84.2 to 91.8, 5 seeds");
  const svg = item.querySelector("svg.mismatch-plot") as HTMLElement;
  assert.ok(svg, "the plot");
  assert.equal(svg.getAttribute("role"), "img");
  assert.equal(svg.getAttribute("aria-label"), mismatchLine(MM_INTERVAL), "the plot is named by the sentence of the mismatch");
  assert.ok(svg.querySelector("line.plot-zero"), "the zero line");
  assert.ok(svg.querySelector("rect.plot-expected"), "the expected band");
  assert.ok(svg.querySelector("circle.plot-mean"), "the simulated mean");
  assert.equal(svg.querySelectorAll("line.plot-ci").length, 3, "the simulated interval whisker with its caps");
});

test("report: the mismatch section has no live region, and its values carry no aria-live", async () => {
  const p = page(new StaticScenarioSource([R30_RUN], [recording("R30", 3)]));
  await p.settle();
  await open(p, "R30");
  const section = p.q('section[aria-label="mismatch"]');
  assert.equal(section.querySelectorAll("[aria-live]").length, 0, "no aria-live on the values");
  assert.equal(section.hasAttribute("role"), false, "the section is not a status");
});

test("report: a mismatch of a target the catalogue does not declare is listed after the targets", () => {
  const extra: TargetMismatch = { ...MM_POINT, target: "T9", quantity: "Extra" };
  const lines = reportLines({ ...R30_RUN, mismatches: [MM_POINT, extra] });
  assert.equal(lines.length, 3);
  assert.equal(lines[2], "Extra: expected 61.8, simulated 58.2, mismatch -3.6 (-6 %)");
});

test("report: the helpers give the sign, the verdict and the relative value in text", () => {
  assert.equal(fmtSigned(-3.6), "-3.6");
  assert.equal(fmtSigned(28), "+28");
  assert.equal(fmtNum(58.2345), "58.23");
  assert.equal(fmtNum(null), "n/a");
  assert.equal(verdictText(MM_POINT.mismatch), "-3.6 (-6 %)", "no verdict word for a point target");
  assert.equal(verdictText(MM_INTERVAL.mismatch), "+28, outside");
  assert.equal(expectationLine(MINAKAWA), "Days with water per pool: Expected 61.8 (Minakawa 2005)");
  assert.equal(badgeText(R30_RUN), "reported");
  assert.equal(badgeText(E00), "passed", "an ordinary scenario keeps its status");
  assert.equal(isReportScenario(E00), false);
  assert.equal(isReportScenario(R30_BEFORE), true);
});

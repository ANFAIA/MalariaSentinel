import { test } from "node:test";
import assert from "node:assert/strict";
import { TauriScenarioSource, createScenarioSource } from "./scenarios-backend.ts";
import { FetchScenarioSource, type RunEvent, type ScenarioCheck, type ScenarioEntry } from "./scenarios-screen.ts";

// The Tauri source of the Scenarios tab (scenarios-backend.ts): the bundled catalogue with the overlay of the runs over
// it, the launch and its events. `invoke` and `listen` are stubbed; the bundled files are stubbed through fetch.

const entry = (id: string, over: Partial<ScenarioEntry> = {}): ScenarioEntry => ({
  id, title: `title ${id}`, description: `description ${id}`, setup: "", implies: "", expected: "", closes: "",
  today: "", implemented: true, executable_today: true, mode: "gate", seed: 1, days: 1, variant: null, variants: [],
  seeded: { mosquitoes: 0, people: 0, aquatic: 0 }, paper_refs: [],
  checks: [{ source: "expectation", name: `check of ${id}`, asserts: "holds" }],
  status: "passed", reason: null, has_recording: false, ...over,
});

/** A recording the parser accepts: `frames` frames (the screen does not read them here). */
const recordingJson = (id: string, frames: number): unknown => ({
  id, version: 2,
  frames: Array.from({ length: frames }, (_, day) => ({
    state: "running", day, days_total: frames, summary: {}, map: { rows: 0, cols: 0, cells: [] }, history: [],
  })),
});

const failedCheck: ScenarioCheck = {
  source: "test", name: "test_pools_dry_in_season", assertion: "wet pools are zero", observed: 2, expected: 0,
  message: "2 pools still hold water", node_id: "test_scenarios.py::test_pools_dry_in_season[E2]",
};

/** The bundled catalogue of the tests: E1 passed, E2 failed (with its failed check), E3 not run and with a recording. */
const BUNDLED: ScenarioEntry[] = [
  entry("E1"),
  entry("E2", { status: "passed", checks: [{ source: "test", name: "test_pools_dry_in_season", asserts: "wet pools fall to zero" }] }),
  entry("E3", { status: "not run", has_recording: true }),
];

/** Replaces `fetch` for the bundled files of the page: the catalogue, and the recording of E3 (none for the others). */
function stubFetch(): () => void {
  const realFetch = globalThis.fetch;
  globalThis.fetch = (async (input: string | URL | Request): Promise<Response> => {
    const url = String(input);
    if (url === "scenarios/catalogue.json") return new Response(JSON.stringify({ scenarios: BUNDLED }), { status: 200 });
    if (url === "scenarios/recordings/E3.recording.json") return new Response(JSON.stringify(recordingJson("E3", 2)), { status: 200 });
    return new Response("", { status: 404 });
  }) as typeof fetch;
  return () => {
    globalThis.fetch = realFetch;
  };
}

type Handler = (args: Record<string, unknown> | undefined) => unknown;

/** `invoke` by command: an unknown command fails the test. */
function stubInvoke(handlers: Record<string, Handler>): { invoke: (cmd: string, args?: Record<string, unknown>) => Promise<unknown>; calls: string[] } {
  const calls: string[] = [];
  return {
    calls,
    invoke: async (cmd, args) => {
      calls.push(cmd);
      const handler = handlers[cmd];
      if (handler === undefined) throw new Error(`unexpected command ${cmd}`);
      return handler(args);
    },
  };
}

const OVERLAY = {
  ok: true,
  report: {
    generated: "2026-12-20T10:00:00+00:00",
    results: {
      E2: { status: "failed", reason: "assert 2 == 0: the pools were not dry", duration_s: 3.5, failed: [failedCheck] },
    },
  },
  recordings: ["E3"],
};

test("the catalogue is the bundled one with the overlay's result (status, reason, duration and failed checks) merged in", async () => {
  const restore = stubFetch();
  try {
    const { invoke } = stubInvoke({ scenario_overlay: () => OVERLAY });
    const source = new TauriScenarioSource(invoke, async () => () => undefined);
    const list = await source.catalogue();
    assert.deepEqual(list.map((e) => e.id), ["E1", "E2", "E3"]);
    const failed = list[1];
    assert.equal(failed?.status, "failed", "the overlay's result wins");
    assert.equal(failed?.reason, "assert 2 == 0: the pools were not dry");
    assert.equal(failed?.duration_s, 3.5);
    assert.deepEqual(failed?.failures, [failedCheck], "the failed checks of the result");
    assert.deepEqual(failed?.checks, BUNDLED[1]?.checks, "the declared checks of the catalogue are kept");
    assert.equal(failed?.title, "title E2", "the rest of the entry is the bundled one");
    assert.equal(list[0]?.status, "passed", "no overlay result: the bundled status stays");
    assert.equal(list[0]?.failures, undefined, "and no failures");
    assert.equal(list[0]?.has_recording, false, "no recording in the overlay: the bundled flag stays");
    assert.equal(list[2]?.status, "not run");
    assert.equal(list[2]?.has_recording, true, "a bundled recording stays");
  } finally {
    restore();
  }
});

test("the checks of a result become the entry's check_results, so each check shows its own status", async () => {
  const restore = stubFetch();
  try {
    const checks = [{ source: "test", name: "test_a", status: "passed" }, { source: "test", name: "test_b", status: "skipped" }];
    const overlay = { ok: true, report: { results: { E1: { status: "passed", reason: null, checks } } }, recordings: [] };
    const { invoke } = stubInvoke({ scenario_overlay: () => overlay });
    const list = await new TauriScenarioSource(invoke, async () => () => undefined).catalogue();
    assert.deepEqual(list[0]?.check_results, checks);
    assert.equal(list[1]?.check_results, undefined, "no result: no per-check status");
  } finally {
    restore();
  }
});

test("a result without failed checks has no failures, and a recording in the overlay marks the entry", async () => {
  const restore = stubFetch();
  try {
    const overlay = { ok: true, report: { results: { E1: { status: "passed", reason: null } } }, recordings: ["E1"] };
    const { invoke } = stubInvoke({ scenario_overlay: () => overlay });
    const list = await new TauriScenarioSource(invoke, async () => () => undefined).catalogue();
    assert.deepEqual(list[0]?.failures, [], "no failed check");
    assert.equal(list[0]?.reason, null);
    assert.equal(list[0]?.duration_s, undefined, "no duration when the report has none");
    assert.equal(list[0]?.has_recording, true, "a recording in the overlay");
  } finally {
    restore();
  }
});

test("the catalogue is the bundled one when the overlay cannot be read", async () => {
  const restore = stubFetch();
  try {
    const { invoke } = stubInvoke({ scenario_overlay: () => { throw new Error("no overlay command"); } });
    const list = await new TauriScenarioSource(invoke, async () => () => undefined).catalogue();
    assert.deepEqual(list.map((e) => e.status), ["passed", "passed", "not run"]);
    assert.deepEqual(list.map((e) => e.failures), [undefined, undefined, undefined]);
  } finally {
    restore();
  }
});

test("a recording is the overlay's when a run wrote one, else the bundled one", async () => {
  const restore = stubFetch();
  try {
    const { invoke } = stubInvoke({
      scenario_overlay_recording: (args) => ({ ok: true, recording: args?.["id"] === "E2" ? recordingJson("E2", 4) : null }),
    });
    const source = new TauriScenarioSource(invoke, async () => () => undefined);
    assert.equal((await source.recording("E2"))?.frames.length, 4, "the overlay's");
    assert.equal((await source.recording("E3"))?.frames.length, 2, "the bundled one: the overlay has none");
    assert.equal(await source.recording("E1"), null, "neither has one");
  } finally {
    restore();
  }
});

test("the launch: availability, the reply of a run, and a refused or failed command as a reason", async () => {
  const { invoke } = stubInvoke({
    scenario_run_available: () => ({ ok: true, available: false, reason: "no runner" }),
    scenario_run: (args) => (args?.["id"] === "E1" ? { ok: true } : { ok: false, reason: "a run is already active" }),
  });
  const source = new TauriScenarioSource(invoke, async () => () => undefined);
  assert.deepEqual(await source.runAvailability(), { available: false, reason: "no runner" });
  assert.deepEqual(await source.run("E1"), { ok: true });
  assert.deepEqual(await source.run("E2"), { ok: false, reason: "a run is already active" });

  const broken = new TauriScenarioSource(
    async () => { throw new Error("command scenario_run not found"); },
    async () => () => undefined,
  );
  assert.deepEqual(await broken.run("E1"), { ok: false, reason: "command scenario_run not found" });
  assert.deepEqual(await broken.runAvailability(), { available: false, reason: "command scenario_run not found" });
});

test("the run events are passed to the listener, and the stop function ends them", async () => {
  let deliver: ((e: RunEvent) => void) | null = null;
  let unlistened = 0;
  const source = new TauriScenarioSource(
    async () => undefined,
    async (cb) => {
      deliver = cb;
      return () => { unlistened++; };
    },
  );
  const seen: RunEvent[] = [];
  const stop = source.onRunEvent((e) => seen.push(e));
  await new Promise((r) => setTimeout(r, 0));
  assert.ok(deliver);
  (deliver as (e: RunEvent) => void)({ id: "E1", state: "running" });
  (deliver as (e: RunEvent) => void)({ id: "E1", state: "failed", message: "boom" });
  assert.deepEqual(seen, [{ id: "E1", state: "running" }, { id: "E1", state: "failed", message: "boom" }]);
  stop();
  assert.equal(unlistened, 1);
});

test("refresh reads the scenario again: its overlay result, its failed checks and its recording", async () => {
  const restore = stubFetch();
  try {
    const overlay = {
      ok: true,
      report: { results: { E1: { status: "passed", reason: null } } },
      recordings: ["E1"],
    };
    const { invoke } = stubInvoke({
      scenario_overlay: () => overlay,
      scenario_overlay_recording: (args) => ({ ok: true, recording: args?.["id"] === "E1" ? recordingJson("E1", 3) : null }),
    });
    const source = new TauriScenarioSource(invoke, async () => () => undefined);
    const fresh = await source.refresh("E1");
    assert.equal(fresh?.entry.status, "passed");
    assert.equal(fresh?.entry.has_recording, true);
    assert.equal(fresh?.recording?.frames.length, 3);
    assert.equal(await source.refresh("E99"), null);
  } finally {
    restore();
  }
});

test("createScenarioSource gives the plain bundled source in a browser", async () => {
  assert.ok((await createScenarioSource(false)) instanceof FetchScenarioSource);
  assert.equal(typeof (await createScenarioSource(false)).run, "undefined", "a browser page cannot launch");
});

test("the implemented flag is the bundled catalogue's, and an overlay result does not change it", async () => {
  const realFetch = globalThis.fetch;
  const bundled = [entry("E1"), entry("E4", { implemented: false, status: "not run", today: "Not implemented: needs Step 3 (x)." })];
  globalThis.fetch = (async (input: string | URL | Request): Promise<Response> => {
    if (String(input) === "scenarios/catalogue.json") return new Response(JSON.stringify({ scenarios: bundled }), { status: 200 });
    return new Response("", { status: 404 });
  }) as typeof fetch;
  try {
    const { invoke } = stubInvoke({
      scenario_overlay: () => ({ ok: true, report: { results: { E1: { status: "failed", reason: "x", failed: [] } } }, recordings: [] }),
    });
    const source = new TauriScenarioSource(invoke, async () => () => undefined);
    const list = await source.catalogue();
    assert.deepEqual(list.map((e) => e.implemented), [true, false], "the flag of each entry");
    assert.equal(list[0]?.status, "failed", "the overlay's result is merged into the implemented entry");
    assert.equal(list[1]?.status, "not run", "the unimplemented entry has no result");
    assert.equal(list[1]?.today, "Not implemented: needs Step 3 (x).", "its text is the bundled one");
  } finally {
    globalThis.fetch = realFetch;
  }
});

test("the overlay's mismatches of a report scenario replace the bundled entry's; an old result has none", async () => {
  const restore = stubFetch();
  try {
    const mismatch = {
      target: "T1", quantity: "Days with water per pool", unit: "days",
      expected: { point: 61.8, se: 10.5, low: null, high: null, stated_as: "point_se" },
      source: { ref: "Minakawa 2005", locator: "Table 1" },
      simulated: { mean: 58.2, sd: 4.1, se: 1.3, n: 10, ci95: [55.6, 60.8], values: [] },
      mismatch: { signed: -3.6, relative_pct: -6, interval_distance: null, interval_status: null, z: -0.34 },
    };
    const overlay = {
      ok: true,
      report: { results: { E1: { status: "reported", reason: null, mismatches: [mismatch] }, E2: { status: "failed", reason: null } } },
      recordings: [],
    };
    const { invoke } = stubInvoke({ scenario_overlay: () => overlay });
    const list = await new TauriScenarioSource(invoke, async () => () => undefined).catalogue();
    assert.equal(list[0]?.status, "reported");
    assert.deepEqual(list[0]?.mismatches, [mismatch], "the mismatches of the run");
    assert.equal(list[1]?.mismatches, undefined, "an ordinary result has no mismatches");
  } finally {
    restore();
  }
});

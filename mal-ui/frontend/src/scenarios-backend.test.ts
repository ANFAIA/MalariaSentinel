import { test } from "node:test";
import assert from "node:assert/strict";
import { TauriScenarioSource, createScenarioSource } from "./scenarios-backend.ts";
import { FetchScenarioSource, type RunEvent, type ScenarioEntry } from "./scenarios-screen.ts";

// The Tauri source of the Scenarios tab (scenarios-backend.ts): the bundled catalogue with the overlay of the runs over
// it, the launch and its events. `invoke` and `listen` are stubbed; the bundled files are stubbed through fetch.

const entry = (id: string, over: Partial<ScenarioEntry> = {}): ScenarioEntry => ({
  id, title: `title ${id}`, description: `description ${id}`, text: `Scenario ${id}`, steps: [],
  status: "passed", reason: null, level: "host", has_recording: false, ...over,
});

/** A recording the parser accepts: one frame (the screen does not read it here). */
const recordingJson = (id: string, frames: number): unknown => ({
  id, version: 1,
  frames: Array.from({ length: frames }, (_, day) => ({
    state: "running", day, days_total: frames, summary: {}, map: { rows: 0, cols: 0, cells: [] }, history: [],
  })),
});

const BUNDLED = [entry("L1"), entry("L2", { status: "not run" }), entry("L3", { has_recording: true })];

/** Replaces `fetch` for the bundled files of the page: the catalogue, and the recordings L3 and L2 (none for L2). */
function stubFetch(): () => void {
  const realFetch = globalThis.fetch;
  globalThis.fetch = (async (input: string | URL | Request): Promise<Response> => {
    const url = String(input);
    if (url === "scenarios/catalogue.json") return new Response(JSON.stringify({ scenarios: BUNDLED }), { status: 200 });
    if (url === "scenarios/recordings/L3.json") return new Response(JSON.stringify(recordingJson("L3", 2)), { status: 200 });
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
    results: { L1: { status: "failed", reason: "assert 1 == 2" } },
  },
  recordings: ["L2"],
};

test("the catalogue is the bundled one with the overlay report over each status and reason", async () => {
  const restore = stubFetch();
  try {
    const { invoke } = stubInvoke({ scenario_overlay: () => OVERLAY });
    const source = new TauriScenarioSource(invoke, async () => () => undefined);
    const list = await source.catalogue();
    assert.deepEqual(list.map((e) => e.id), ["L1", "L2", "L3"]);
    assert.equal(list[0]?.status, "failed", "the overlay's result wins");
    assert.equal(list[0]?.reason, "assert 1 == 2");
    assert.equal(list[0]?.title, "title L1", "the rest of the entry is the bundled one");
    assert.equal(list[1]?.status, "not run", "no overlay result: the bundled status stays");
    assert.equal(list[1]?.has_recording, true, "a recording in the overlay");
    assert.equal(list[2]?.has_recording, true, "a bundled recording stays");
  } finally {
    restore();
  }
});

test("the catalogue is the bundled one when the overlay cannot be read", async () => {
  const restore = stubFetch();
  try {
    const { invoke } = stubInvoke({ scenario_overlay: () => { throw new Error("no overlay command"); } });
    const list = await new TauriScenarioSource(invoke, async () => () => undefined).catalogue();
    assert.deepEqual(list.map((e) => e.status), ["passed", "not run", "passed"]);
  } finally {
    restore();
  }
});

test("a recording is the overlay's when a run wrote one, else the bundled one", async () => {
  const restore = stubFetch();
  try {
    const { invoke } = stubInvoke({
      scenario_overlay_recording: (args) => ({ ok: true, recording: args?.["id"] === "L2" ? recordingJson("L2", 4) : null }),
    });
    const source = new TauriScenarioSource(invoke, async () => () => undefined);
    assert.equal((await source.recording("L2"))?.frames.length, 4, "the overlay's");
    assert.equal((await source.recording("L3"))?.frames.length, 2, "the bundled one: the overlay has none");
    assert.equal(await source.recording("L1"), null, "neither has one");
  } finally {
    restore();
  }
});

test("the launch: availability, the reply of a run, and a refused or failed command as a reason", async () => {
  const { invoke } = stubInvoke({
    scenario_run_available: () => ({ ok: true, available: false, reason: "no runner" }),
    scenario_run: (args) => (args?.["id"] === "L1" ? { ok: true } : { ok: false, reason: "a run is already active" }),
  });
  const source = new TauriScenarioSource(invoke, async () => () => undefined);
  assert.deepEqual(await source.runAvailability(), { available: false, reason: "no runner" });
  assert.deepEqual(await source.run("L1"), { ok: true });
  assert.deepEqual(await source.run("L2"), { ok: false, reason: "a run is already active" });

  const broken = new TauriScenarioSource(
    async () => { throw new Error("command scenario_run not found"); },
    async () => () => undefined,
  );
  assert.deepEqual(await broken.run("L1"), { ok: false, reason: "command scenario_run not found" });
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
  (deliver as (e: RunEvent) => void)({ id: "L1", state: "running" });
  (deliver as (e: RunEvent) => void)({ id: "L1", state: "failed", message: "boom" });
  assert.deepEqual(seen, [{ id: "L1", state: "running" }, { id: "L1", state: "failed", message: "boom" }]);
  stop();
  assert.equal(unlistened, 1);
});

test("refresh reads the scenario again: its overlay result and its recording", async () => {
  const restore = stubFetch();
  try {
    const overlay = { ok: true, report: { results: { L1: { status: "passed", reason: null } } }, recordings: ["L1"] };
    const { invoke } = stubInvoke({
      scenario_overlay: () => overlay,
      scenario_overlay_recording: (args) => ({ ok: true, recording: args?.["id"] === "L1" ? recordingJson("L1", 3) : null }),
    });
    const source = new TauriScenarioSource(invoke, async () => () => undefined);
    const fresh = await source.refresh("L1");
    assert.equal(fresh?.entry.status, "passed");
    assert.equal(fresh?.entry.has_recording, true);
    assert.equal(fresh?.recording?.frames.length, 3);
    assert.equal(await source.refresh("NOPE"), null);
  } finally {
    restore();
  }
});

test("createScenarioSource gives the plain bundled source in a browser", async () => {
  assert.ok((await createScenarioSource(false)) instanceof FetchScenarioSource);
  assert.equal(typeof (await createScenarioSource(false)).run, "undefined", "a browser page cannot launch");
});

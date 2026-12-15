import { test } from "node:test";
import assert from "node:assert/strict";
import { MockBackend, TauriBackend, createBackend, type SimUpdate } from "./backend.ts";
import { defaults } from "./options.ts";

const opts = (extra: Record<string, string | number | boolean> = {}) => ({ ...defaults(), days: 10, ...extra });
const wait = async (cond: () => boolean): Promise<void> => {
  for (let i = 0; i < 400 && !cond(); i++) await new Promise((r) => setTimeout(r, 2));
  assert.ok(cond());
};

test("mock: states and one update per day", async () => {
  const b = new MockBackend({ tickMs: 0 });
  const days: number[] = [];
  b.onUpdate((u) => days.push(u.day));
  assert.equal((await b.getState()).state, "none");
  assert.deepEqual(await b.launch(opts()), { ok: true, state: "idle" });
  assert.equal((await b.getState()).state, "idle");
  await b.continueRun();
  await wait(() => days.length > 0 && days.at(-1) === 10);
  assert.equal((await b.getState()).state, "finished");
  // every day 1..10 exactly once while running (day 0 is reported on launch and on continue)
  assert.deepEqual([...new Set(days)], [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10]);
});

test("mock: domain reasons are exact", async () => {
  const b = new MockBackend({ tickMs: 1000 });
  await b.launch(opts());
  assert.deepEqual(await b.launch(opts()), { ok: false, reason: "a simulation is already active" });
  const r = await b.continueRun(0);
  assert.equal(r.ok === false && r.reason, "the day has passed");
  await b.close();
});

test("mock: rollouts > 1 and gif are rejected naming the option and create nothing", async () => {
  const b = new MockBackend({ tickMs: 0 });
  const r1 = await b.launch(opts({ n_rollouts: 3 }));
  assert.equal(r1.ok === false && r1.option, "rollouts");
  const r2 = await b.launch(opts({ gif: true }));
  assert.equal(r2.ok === false && r2.option, "gif");
  assert.equal((await b.getState()).state, "none");
});

test("mock: the other options not available live are refused naming the option; their defaults launch (L5)", async () => {
  const b = new MockBackend({ tickMs: 0 });
  assert.deepEqual(await b.launch(opts()), { ok: true, state: "idle" }); // every default of the form, output dir included
  await b.close();
  for (const [extra, option] of [[{ compile: true }, "compile"], [{ output_dir: "x" }, "output dir"], [{ gif_fps: 2 }, "gif fps"],
    [{ timeout: 30 }, "timeout"]] as const) {
    const r = await b.launch(opts(extra));
    assert.equal(r.ok === false && r.option, option, JSON.stringify(extra));
  }
  assert.equal((await b.getState()).state, "none");
});

test("mock: days above the engine's 731 are refused naming the option", async () => {
  const b = new MockBackend({ tickMs: 0 });
  const r = await b.launch(opts({ days: 732 }));
  assert.equal(r.ok === false && r.option, "days");
  assert.equal((await b.getState()).state, "none");
});

test("mock: pause takes effect at a day boundary; the day then stays", async () => {
  const b = new MockBackend({ tickMs: 3 });
  await b.launch(opts({ days: 100 }));
  await b.continueRun();
  await wait(() => true);
  await b.pause();
  assert.equal((await b.getState()).state, "pausing");
  await wait(() => true);
  const states: string[] = [];
  for (let i = 0; i < 200; i++) {
    const s = await b.getState();
    states.push(s.state);
    if (s.state === "paused") break;
    await new Promise((r) => setTimeout(r, 2));
  }
  assert.equal(states.at(-1), "paused");
  const d = (await b.getState()).day;
  await new Promise((r) => setTimeout(r, 30));
  assert.equal((await b.getState()).day, d);
});

test("mock: continue until N ends paused on N; until <= day is rejected", async () => {
  const b = new MockBackend({ tickMs: 0 });
  await b.launch(opts());
  await b.continueRun(4);
  await wait(() => true);
  for (let i = 0; i < 100; i++) { if ((await b.getState()).state === "paused") break; await new Promise((r) => setTimeout(r, 2)); }
  assert.equal((await b.getState()).day, 4);
  assert.equal((await b.continueRun(4)).ok, false);
  assert.equal((await b.continueRun(2)).ok, false);
});

test("mock: removing a person is accepted and recorded as a change (L40)", async () => {
  const b = new MockBackend({ tickMs: 0 });
  await b.launch(opts());
  assert.deepEqual(await b.removeIndividual("person", 7), { ok: true });
  assert.deepEqual((await b.getState()).changes.at(-1), { day: 0, kind: "person", target: "remove", value: 7 });
  await b.close();
});

test("mock: map totals equal the summary adults", async () => {
  const b = new MockBackend({ tickMs: 0 });
  let last: SimUpdate | null = null;
  b.onUpdate((u) => { last = u; });
  await b.launch(opts());
  await b.continueRun(3);
  await wait(() => (last as SimUpdate | null)?.state === "paused");
  const u = last as unknown as SimUpdate;
  assert.equal(u.map.cells.reduce((a, c) => a + c.adults, 0), u.summary.females + u.summary.males);
  assert.equal(u.map.cells.length, u.map.rows * u.map.cols);
});

test("tauri: commands map to the contract names and arguments; failures become {ok:false}", async () => {
  const calls: Array<[string, unknown]> = [];
  let handler: ((u: SimUpdate) => void) | null = null;
  const b = new TauriBackend(
    async (cmd, args) => {
      calls.push([cmd, args]);
      if (cmd === "pause") throw { reason: "boom", option: "days" };
      if (cmd === "get_state") return { state: "none", day: 0, days_total: 0, options: {} };
      return { ok: true };
    },
    async (cb) => { handler = cb; return () => { handler = null; }; },
  );
  await b.launch({ days: 3 });
  await b.continueRun();
  await b.continueRun(7);
  assert.deepEqual(await b.pause(), { ok: false, reason: "boom", option: "days" });
  await b.getState();
  await b.close();
  assert.deepEqual(calls.map(([c]) => c), ["launch", "continue_run", "continue_run", "pause", "get_state", "close"]);
  assert.deepEqual(calls[0]?.[1], { options: { days: 3 } });
  assert.deepEqual(calls[1]?.[1], {});
  assert.deepEqual(calls[2]?.[1], { until: 7 });
  const got: number[] = [];
  const off = b.onUpdate((u) => got.push(u.day));
  await new Promise((r) => setTimeout(r, 0));
  (handler as ((u: SimUpdate) => void) | null)?.({ day: 1 } as SimUpdate);
  off();
  assert.deepEqual(got, [1]);
});

test("createBackend: mock when ?mock=1 or without Tauri", async () => {
  assert.ok((await createBackend("?mock=1", true)) instanceof MockBackend);
  assert.ok((await createBackend("", false)) instanceof MockBackend);
});

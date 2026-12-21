import { test } from "node:test";
import assert from "node:assert/strict";
import type { MapCell, SimUpdate, Summary } from "./backend.ts";
import {
  compactRecording, expandRecording, parseRecording, Player, RecordingBackend, type Recording, type Timers,
} from "./replay.ts";

// --- helpers -----------------------------------------------------------------------------------

function summary(day: number): Summary {
  return {
    day, females: 10 + day, males: 5, infectious: day % 3, eggs: 100, larvae: 20, pupae: 4, wet_pools: 2, pools: 3,
    pools_with_immatures: 1, people: 50, rain_mm: null, temperature_c: 25, moisture_z: 0.5, transmission: null,
  };
}

/** Frame `i` of a run of `total` steps: the day is `i`, its history the summaries of days 1..i. */
function frame(i: number, total: number, rows = 3, cols = 3): SimUpdate {
  const cells: MapCell[] = [];
  for (let row = 0; row < rows; row++) {
    for (let col = 0; col < cols; col++) cells.push({ row, col, adults: i * (row + col + 1) });
  }
  return {
    state: i === total - 1 ? "finished" : "running", day: i, days_total: total, summary: summary(i),
    history: Array.from({ length: i }, (_, k) => summary(k + 1)),
    map: { rows, cols, cells, cell_m: 1000 }, individuals: null,
  };
}

function recording(n: number): Recording {
  return { id: "test-run", version: 2, frames: Array.from({ length: n }, (_, i) => frame(i, n)) };
}

/** A fake interval clock: `fire()` runs every active interval once. */
function fakeTimers() {
  const active = new Map<number, { fn: () => void; ms: number }>();
  let next = 1;
  const timers: Timers = {
    setInterval(fn, ms) {
      const h = next++;
      active.set(h, { fn, ms });
      return h;
    },
    clearInterval(handle) {
      active.delete(handle as number);
    },
  };
  return {
    timers,
    count: () => active.size,
    intervals: () => [...active.values()].map((x) => x.ms),
    fire: () => {
      for (const { fn } of [...active.values()]) fn();
    },
  };
}

/** Subscribes and keeps the days shown, in order. */
function watch(backend: RecordingBackend) {
  const shown: SimUpdate[] = [];
  const off = backend.onUpdate((u) => shown.push(structuredClone(u)));
  return { shown, off, last: () => shown[shown.length - 1] };
}

const REFUSAL = { ok: false, reason: "not available in the replay" };

// --- the player ----------------------------------------------------------------------------------

test("player: steps stay within the recording and notify only on change", () => {
  const p = new Player(3);
  let calls = 0;
  p.onChange(() => calls++);
  assert.equal(p.index, 0);
  p.stepBack();
  assert.equal(p.index, 0);
  assert.equal(calls, 0);
  p.seek(99);
  assert.equal(p.index, 2);
  assert.equal(calls, 1);
  p.seek(-5);
  assert.equal(p.index, 0);
  assert.equal(calls, 2);
  assert.throws(() => new Player(0), /at least one step/);
});

test("player: pause without play is a no-op and tick does nothing while paused", () => {
  const p = new Player(5);
  let calls = 0;
  p.onChange(() => calls++);
  p.pause();
  p.tick();
  assert.equal(calls, 0);
  assert.equal(p.index, 0);
});

test("player: the unsubscribe function stops the notifications", () => {
  const p = new Player(4);
  let calls = 0;
  const off = p.onChange(() => calls++);
  p.stepForward();
  off();
  p.stepForward();
  assert.equal(calls, 1);
  assert.equal(p.index, 2);
});

// --- V9 to V13 on the backend --------------------------------------------------------------------

test("V9: play with 30 steps reaches the last step and stops by itself", () => {
  const backend = new RecordingBackend(recording(30), { intervalMs: 0 });
  const { shown, off } = watch(backend);
  backend.play();
  assert.equal(backend.player.playing, true);
  let guard = 0;
  while (backend.player.playing && guard++ < 100) backend.player.tick();
  assert.equal(guard, 29);
  assert.equal(backend.player.index, 29);
  assert.equal(backend.player.playing, false);
  assert.deepEqual(shown.map((u) => u.day), Array.from({ length: 30 }, (_, i) => i));
  off();
});

test("V9: the playback runs on the interval and stops at the last step", () => {
  const clock = fakeTimers();
  const backend = new RecordingBackend(recording(4), { intervalMs: 400, timers: clock.timers });
  backend.play();
  assert.deepEqual(clock.intervals(), [400]);
  clock.fire();
  clock.fire();
  assert.equal(backend.player.index, 2);
  clock.fire();
  assert.equal(backend.player.index, 3);
  assert.equal(backend.player.playing, false);
  assert.equal(clock.count(), 0);
});

test("V10: pause holds the step and stops the interval", () => {
  const clock = fakeTimers();
  const backend = new RecordingBackend(recording(30), { intervalMs: 400, timers: clock.timers });
  const { shown, off } = watch(backend);
  backend.play();
  clock.fire();
  clock.fire();
  clock.fire();
  assert.equal(backend.player.index, 3);
  backend.pausePlayback();
  assert.equal(clock.count(), 0);
  const emitted = shown.length;
  for (let i = 0; i < 5; i++) clock.fire();
  assert.equal(backend.player.index, 3);
  assert.equal(backend.player.playing, false);
  assert.equal(shown.length, emitted);
  off();
});

test("V11: stepping forward and back moves one step at a time", () => {
  const backend = new RecordingBackend(recording(20), { intervalMs: 0 });
  const { last, off } = watch(backend);
  backend.player.seek(10);
  assert.equal(last()?.day, 10);
  backend.stepForward();
  assert.equal(last()?.day, 11);
  backend.stepBack();
  backend.stepBack();
  assert.equal(last()?.day, 9);
  off();
});

test("V12: going back shows exactly what was shown the first time at step 10", () => {
  const backend = new RecordingBackend(recording(20), { intervalMs: 0 });
  const { shown, off } = watch(backend);
  while (backend.player.index < 10) backend.stepForward();
  const first = shown.find((u) => u.day === 10);
  assert.ok(first);
  backend.stepForward();
  backend.stepBack();
  const again = shown[shown.length - 1];
  assert.deepEqual(again, first);
  off();
});

test("V12: getState at a step equals the state of the same step going back", async () => {
  const backend = new RecordingBackend(recording(12), { intervalMs: 0 });
  backend.player.seek(6);
  const first = await backend.getState();
  backend.player.seek(7);
  backend.player.seek(6);
  assert.deepEqual(await backend.getState(), first);
});

test("V13: the first and the last step are the limits", () => {
  const backend = new RecordingBackend(recording(5), { intervalMs: 0 });
  assert.equal(backend.player.canStepBack(), false);
  backend.stepBack();
  assert.equal(backend.player.index, 0);

  backend.player.seek(4);
  assert.equal(backend.player.canStepForward(), false);
  assert.equal(backend.player.canPlay(), false);
  backend.stepForward();
  backend.play();
  assert.equal(backend.player.index, 4);
  assert.equal(backend.player.playing, false);
});

test("V13: a one-step recording offers neither play nor forward", () => {
  const p = new Player(1);
  assert.equal(p.canStepBack(), false);
  assert.equal(p.canStepForward(), false);
  assert.equal(p.canPlay(), false);
  p.play();
  assert.equal(p.playing, false);
});

test("the states: every step but the last is paused, the last shows its own state", async () => {
  const backend = new RecordingBackend(recording(3), { intervalMs: 0 });
  assert.equal((await backend.getState()).state, "paused");
  assert.equal((await backend.getState()).day, 0);
  assert.deepEqual((await backend.getState()).history, []);
  backend.player.seek(2);
  const last = await backend.getState();
  assert.equal(last.state, "finished");
  assert.equal(last.day, 2);
  assert.deepEqual(last.changes, []);
  assert.equal(last.history.length, 2);
});

test("setView crops the cells of the emitted map and emits again", () => {
  const backend = new RecordingBackend(recording(3), { intervalMs: 0 });
  const { shown, off } = watch(backend);
  assert.equal(shown[0]?.map.cells.length, 9);
  backend.setView([0, 1], [1, 2]);
  const cropped = shown[shown.length - 1]!;
  assert.equal(shown.length, 2);
  assert.equal(cropped.map.cells.length, 4);
  for (const c of cropped.map.cells) {
    assert.ok(c.row <= 1 && c.col >= 1 && c.col <= 2);
  }
  backend.setView([2, 0], [0, 0]);
  assert.equal(shown[shown.length - 1]?.map.cells.length, 0);
  off();
});

// --- the recording format ------------------------------------------------------------------------

test("compact form: non-last frames carry history_len, the last carries the history", () => {
  const rec = recording(6);
  const compact = compactRecording(rec);
  assert.equal(compact.frames.length, 6);
  assert.equal("history" in compact.frames[0]!, false);
  assert.equal((compact.frames[0] as { history_len: number }).history_len, 0);
  assert.equal((compact.frames[4] as { history_len: number }).history_len, 4);
  assert.equal(compact.frames[5] && "history" in compact.frames[5] ? compact.frames[5].history.length : -1, 5);
});

test("compact form: round trip through JSON gives back the same recording", () => {
  const rec = recording(6);
  rec.result = { status: "passed", reason: null };
  const compact = compactRecording(rec);
  const viaJson = JSON.parse(JSON.stringify(compact));
  assert.deepEqual(expandRecording(viaJson), rec);
  assert.deepEqual(compactRecording(expandRecording(compact)), compact);
});

test("compact form: refuses a frame whose history is not a prefix of the last one", () => {
  const rec = recording(4);
  rec.frames[2]!.history[0]!.infectious = 99;
  assert.throws(() => compactRecording(rec), /not a prefix/);
});

test("parseRecording: accepts the full and the compact form alike", () => {
  const rec = recording(5);
  rec.result = { status: "failed", reason: "no infection" };
  assert.deepEqual(parseRecording(JSON.parse(JSON.stringify(rec))), rec);
  assert.deepEqual(parseRecording(JSON.parse(JSON.stringify(compactRecording(rec)))), rec);
});

test("parseRecording: throws a clear message on each invalid shape", () => {
  const valid = JSON.parse(JSON.stringify(compactRecording(recording(3))));
  assert.throws(() => parseRecording(null), /must be a JSON object/);
  assert.throws(() => parseRecording({ ...valid, version: 3 }), /unsupported recording version 3/);
  assert.throws(() => parseRecording({ ...valid, version: 1 }), /older version of the recorder.*run the scenario again/);
  assert.throws(() => parseRecording({ ...valid, frames: {} }), /frames must be a non-empty array/);
  assert.throws(() => parseRecording({ ...valid, frames: [] }), /frames must be a non-empty array/);
  assert.throws(() => parseRecording({ ...valid, frames: [null] }), /frame 0 is not an object/);
  assert.throws(() => parseRecording({ ...valid, result: { status: "maybe" } }), /result.status/);
  const noHistory = JSON.parse(JSON.stringify(valid));
  const lastIndex = noHistory.frames.length - 1;
  noHistory.frames[lastIndex] = { ...noHistory.frames[lastIndex], history_len: 1 };
  delete noHistory.frames[lastIndex].history;
  assert.throws(() => parseRecording(noHistory), /last frame of a recording must carry the full history/);
});

// --- read-only refusals --------------------------------------------------------------------------

test("read-only: every command the replay does not run is refused", async () => {
  const backend = new RecordingBackend(recording(4), { intervalMs: 0 });
  assert.deepEqual(await backend.launch({}), REFUSAL);
  assert.deepEqual(await backend.continueRun(), REFUSAL);
  assert.deepEqual(await backend.pause(), REFUSAL);
  assert.deepEqual(await backend.setConstant("a.b", 1), REFUSAL);
  assert.deepEqual(await backend.readConstants(), REFUSAL);
  assert.deepEqual(await backend.addMosquitoes([0, 0], [[0.5, 0.5]], "female"), REFUSAL);
  assert.deepEqual(await backend.addPools([0, 0], [[0.5, 0.5]]), REFUSAL);
  assert.deepEqual(await backend.removeIndividual("mosquito", 1), REFUSAL);
  assert.deepEqual(await backend.editIndividual("person", 1, { state: "recovered" }), REFUSAL);
  assert.deepEqual(await backend.initialOptions(), { ok: true, options: null });
  // A refusal changes nothing: the cursor and the playback stay where they were.
  assert.equal(backend.player.index, 0);
  assert.equal(backend.player.playing, false);
});

test("close resolves and stops a running playback", async () => {
  const clock = fakeTimers();
  const backend = new RecordingBackend(recording(10), { intervalMs: 400, timers: clock.timers });
  backend.play();
  assert.equal(clock.count(), 1);
  await backend.close();
  assert.equal(clock.count(), 0);
  assert.equal(backend.player.playing, false);
});

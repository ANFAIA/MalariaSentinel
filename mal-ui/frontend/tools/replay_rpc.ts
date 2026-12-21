// JSON-lines bridge to the replay of a recording (src/replay.ts), used by the Python ReplayDriver of the Scenarios
// harness (mal-ui/tests/live/real_scenarios.py). One request per line: {"op": "seek", "args": [10]}.
// One reply per line: {"ok": true, "result": ...} or {"ok": false, "error": "..."}.
//
// Steps are 1-based on the Python side: step n is the frame at index n-1, and its day is n (the synthetic recording
// shows day n at step n). The playback runs on manual ticks only (intervalMs 0): nothing here reads a clock.
import { readFileSync } from "node:fs";
import { createInterface } from "node:readline";
import type { MapCell, SimUpdate, Summary } from "../src/backend.ts";
import { RecordingBackend, parseRecording, type Recording } from "../src/replay.ts";

let backend: RecordingBackend | null = null;
/** The days the viewer showed since the last play, in order (1-based steps). */
let log: number[] = [];

function summary(day: number): Summary {
  return {
    day, females: 10 + day, males: 5, infectious: day % 3, eggs: 100, larvae: 20, pupae: 4, wet_pools: 2, pools: 3,
    pools_with_immatures: 1, people: 50, rain_mm: null, temperature_c: 25, moisture_z: 0.5, transmission: null,
  };
}

/** Step `n` (1-based) of a synthetic run of `total` steps: day n, its history the summaries of days 1..n-1. */
function frame(n: number, total: number): SimUpdate {
  const rows = 3;
  const cols = 3;
  const cells: MapCell[] = [];
  for (let row = 0; row < rows; row++) {
    for (let col = 0; col < cols; col++) cells.push({ row, col, adults: n * (row + col + 1) });
  }
  return {
    state: n === total ? "finished" : "running", day: n, days_total: total, summary: summary(n),
    history: Array.from({ length: n - 1 }, (_, k) => summary(k + 1)),
    map: { rows, cols, cells, cell_m: 1000 }, individuals: null,
  };
}

function current(): RecordingBackend {
  if (backend === null) throw new Error("load_recording has not been called");
  return backend;
}

/** The update the viewer shows now: a full copy taken through the Backend's own subscription. */
function shownUpdate(): SimUpdate {
  let shown: SimUpdate | null = null;
  const off = current().onUpdate((u) => { shown = u; });
  off();
  if (shown === null) throw new Error("the viewer shows no update");
  return shown;
}

function shownStep(): number {
  return current().player.index + 1;
}

function controlsOffered(): string[] {
  if (backend === null) return []; // no recording: no playback control is offered
  const p = backend.player;
  const offered: string[] = [];
  if (p.playing) offered.push("pause");
  if (p.canPlay() && !p.playing) offered.push("play");
  if (p.canStepBack()) offered.push("back");
  if (p.canStepForward()) offered.push("forward");
  return offered;
}

function loadRecording(steps: number): null {
  install({ id: "synthetic", version: 2, frames: Array.from({ length: steps }, (_, i) => frame(i + 1, steps)) });
  return null;
}

/** A recording written by the scenario recorder (compact or full form), read from a file. */
function loadFile(path: string): null {
  install(parseRecording(JSON.parse(readFileSync(path, "utf8")) as unknown));
  return null;
}

function install(recording: Recording): void {
  const fresh = new RecordingBackend(recording, { intervalMs: 0 });
  backend = fresh;
  log = [];
  // the subscription lives as long as the backend: it records every step the viewer shows (once per change)
  // (the step, not the day: a recorded run starts at day 0 and a failed run repeats its last day in its last frame)
  fresh.onUpdate(() => {
    const step = fresh.player.index + 1;
    if (log.length === 0 || log[log.length - 1] !== step) log.push(step);
  });
  log = [];
}

function handle(op: string, args: unknown[]): unknown {
  const player = () => current().player;
  switch (op) {
    case "load_recording":
      return loadRecording(args[0] as number);
    case "load_file":
      return loadFile(args[0] as string);
    case "recording_length":
      return player().length;
    case "seek":
      current().pausePlayback();
      player().seek((args[0] as number) - 1);
      return null;
    case "seek_last":
      current().pausePlayback();
      player().seek(player().length - 1);
      return null;
    case "shown_step":
      return shownStep();
    case "shown_log":
      return [...log];
    case "play":
      log = [shownStep()];
      current().play();
      return null;
    case "pause":
      current().pausePlayback();
      return null;
    case "play_until": {
      const target = args[0] as number;
      log = [shownStep()];
      current().play();
      while (player().playing && shownStep() < target) player().tick();
      current().pausePlayback();
      return null;
    }
    case "tick": {
      const n = args[0] as number;
      for (let i = 0; i < n; i++) player().tick();
      return null;
    }
    case "playing":
      return player().playing;
    case "step_forward":
      current().stepForward();
      return null;
    case "step_back":
      current().stepBack();
      return null;
    case "controls_offered":
      return controlsOffered();
    case "view_snapshot": {
      const u = shownUpdate();
      return { day: u.day, summary: u.summary, map: u.map };
    }
    default:
      throw new Error(`unknown operation: ${op}`);
  }
}

const rl = createInterface({ input: process.stdin });
rl.on("line", (line) => {
  let reply: unknown;
  try {
    const req = JSON.parse(line) as { op: string; args: unknown[] };
    reply = { ok: true, result: handle(req.op, req.args) };
  } catch (e) {
    reply = { ok: false, error: e instanceof Error ? e.message : String(e) };
  }
  process.stdout.write(JSON.stringify(reply) + "\n");
});

// Replay of a recorded run: the recording format, a pure step player and a read-only Backend over a recording.
// Contract: backend.ts (Backend, SimUpdate); plan docs/plans/in-process/mal-ui-escenarios.md section 4.2.

import type {
  Backend, ConstantEntry, ConstantValue, Failure, IndividualChange, Reply, StateReply, Summary, SimUpdate, SimState,
} from "./backend.ts";
import type { LaunchOptions } from "./options.ts";
import { viewIndividuals, type Census, type PoolTable } from "./census.ts";

// ---------------------------------------------------------------------------------------------
// The recording format

export type RecordingStatus = "passed" | "failed" | "not run" | "reported";
export interface RecordingResult { status: RecordingStatus; reason?: string | null }

/** The version of the recording format. Version 2 adds the individuals (`census` of each frame and the `pools` table). */
export const RECORDING_VERSION = 2;

/** A recorded frame: the `sim-update` the application published, and the individuals of its state when they were recorded. */
export type RecordedFrame = SimUpdate & { census?: Census };

/** A recorded run: one frame per `sim-update` the application published, in order. */
export interface Recording {
  id: string;
  version: 2;
  frames: RecordedFrame[];
  /** The breeding pools of the run (their place does not change), once; the frames list only the pools that hold water. */
  pools?: PoolTable;
  result?: RecordingResult;
}

/** A frame of the compact form: every frame but the last carries `history_len` instead of its history. */
export type CompactFrame =
  | (Omit<RecordedFrame, "history"> & { history: Summary[] })
  | (Omit<RecordedFrame, "history"> & { history_len: number });

/** The compact form: the history of each frame is the prefix of the last frame's history of that length. */
export interface CompactRecording {
  id: string;
  version: 2;
  frames: CompactFrame[];
  pools?: PoolTable;
  result?: RecordingResult;
}

const STATUSES: readonly RecordingStatus[] = ["passed", "failed", "not run", "reported"];

function sameJson(a: unknown, b: unknown): boolean {
  return JSON.stringify(a) === JSON.stringify(b);
}

/** Recomposes the full frames of a compact recording: each history is the prefix of the last frame's history. */
export function expandRecording(c: CompactRecording): Recording {
  const last = c.frames[c.frames.length - 1];
  if (!last) throw new Error("a recording needs at least one frame");
  if (!("history" in last)) throw new Error("the last frame of a recording must carry the full history");
  const full = last.history;
  const frames = c.frames.map((f, i): RecordedFrame => {
    if ("history" in f) return f;
    const { history_len: n, ...rest } = f;
    if (!Number.isInteger(n) || n < 0 || n > full.length) {
      throw new Error(`frame ${i}: history_len ${n} is not in 0..${full.length}`);
    }
    return { ...rest, history: full.slice(0, n) };
  });
  return { id: c.id, version: c.version, frames, ...(c.pools ? { pools: c.pools } : {}), ...(c.result ? { result: c.result } : {}) };
}

/** The compact form of a recording. Throws when a frame's history is not a prefix of the last frame's history. */
export function compactRecording(r: Recording): CompactRecording {
  const lastIndex = r.frames.length - 1;
  const last = r.frames[lastIndex];
  if (!last) throw new Error("a recording needs at least one frame");
  const full = last.history;
  const frames = r.frames.map((f, i): CompactFrame => {
    const { history, ...rest } = f;
    if (i === lastIndex) return { ...rest, history };
    if (history.length > full.length || !sameJson(history, full.slice(0, history.length))) {
      throw new Error(`frame ${i}: its history is not a prefix of the last frame's history, so it cannot be compacted`);
    }
    return { ...rest, history_len: history.length };
  });
  return { id: r.id, version: r.version, frames, ...(r.pools ? { pools: r.pools } : {}), ...(r.result ? { result: r.result } : {}) };
}

// --- parsing (the JSON written by the recorder, full or compact) ---------------------------------

function isObject(v: unknown): v is Record<string, unknown> {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}

function checkFrame(f: unknown, i: number): CompactFrame {
  if (!isObject(f)) throw new Error(`frame ${i} is not an object`);
  if (typeof f["state"] !== "string") throw new Error(`frame ${i}: state must be a string`);
  if (typeof f["day"] !== "number") throw new Error(`frame ${i}: day must be a number`);
  if (typeof f["days_total"] !== "number") throw new Error(`frame ${i}: days_total must be a number`);
  if (!isObject(f["summary"])) throw new Error(`frame ${i}: summary must be an object`);
  if (!isObject(f["map"]) || !Array.isArray(f["map"]["cells"])) throw new Error(`frame ${i}: map.cells must be an array`);
  if (!Array.isArray(f["history"]) && typeof f["history_len"] !== "number") {
    throw new Error(`frame ${i} has neither history nor history_len`);
  }
  return f as unknown as CompactFrame;
}

function parseResult(v: unknown): RecordingResult | undefined {
  if (v === undefined) return undefined;
  if (!isObject(v)) throw new Error("result must be an object");
  const status = v["status"];
  if (typeof status !== "string" || !STATUSES.includes(status as RecordingStatus)) {
    throw new Error(`result.status must be one of ${STATUSES.join(", ")}`);
  }
  const reason = v["reason"];
  if (reason !== undefined && reason !== null && typeof reason !== "string") {
    throw new Error("result.reason must be a string or null");
  }
  return { status: status as RecordingStatus, ...(reason !== undefined ? { reason } : {}) };
}

/** Validates a parsed JSON recording (full or compact) and returns it in the full form. */
export function parseRecording(json: unknown): Recording {
  if (!isObject(json)) throw new Error("a recording must be a JSON object");
  if (typeof json["id"] !== "string") throw new Error("a recording needs a string id");
  const version = json["version"];
  if (typeof version === "number" && version < RECORDING_VERSION) {
    throw new Error(`this recording was made by an older version of the recorder (version ${version}, expected ${RECORDING_VERSION}): run the scenario again`);
  }
  if (version !== RECORDING_VERSION) throw new Error(`unsupported recording version ${String(version)} (expected ${RECORDING_VERSION})`);
  const rawFrames = json["frames"];
  if (!Array.isArray(rawFrames) || rawFrames.length === 0) {
    throw new Error("a recording's frames must be a non-empty array");
  }
  const frames = rawFrames.map((f, i) => checkFrame(f, i));
  const result = parseResult(json["result"]);
  const pools = json["pools"] === undefined ? undefined : (json["pools"] as PoolTable);
  return expandRecording({ id: json["id"], version: 2, frames, ...(pools ? { pools } : {}), ...(result ? { result } : {}) });
}

// ---------------------------------------------------------------------------------------------
// The step player: pure logic, no timers, no DOM

export class Player {
  readonly length: number;
  #index = 0;
  #playing = false;
  readonly #listeners = new Set<() => void>();

  constructor(length: number) {
    if (!Number.isInteger(length) || length < 1) throw new Error(`a player needs at least one step, got ${length}`);
    this.length = length;
  }

  /** The 0-based current step. */
  get index(): number { return this.#index; }
  get playing(): boolean { return this.#playing; }

  canStepBack(): boolean { return this.#index > 0; }
  canStepForward(): boolean { return this.#index < this.length - 1; }
  /** Play is not offered at the last step. */
  canPlay(): boolean { return this.canStepForward(); }

  stepForward(): void {
    if (this.canStepForward()) this.#set(this.#index + 1, this.#playing);
  }
  stepBack(): void {
    if (this.canStepBack()) this.#set(this.#index - 1, this.#playing);
  }
  /** Moves to step `i`, clamped to the steps of the recording. */
  seek(i: number): void {
    if (Number.isNaN(i)) throw new Error("seek needs a step number");
    this.#set(Math.min(this.length - 1, Math.max(0, Math.trunc(i))), this.#playing);
  }
  play(): void {
    if (this.canPlay()) this.#set(this.#index, true);
  }
  pause(): void {
    this.#set(this.#index, false);
  }
  /** Advances one step while playing; at the last step playing stops. */
  tick(): void {
    if (this.#playing) this.#set(Math.min(this.#index + 1, this.length - 1), true);
  }

  /** Calls the listener whenever the index or the playing state changes. Returns the unsubscribe function. */
  onChange(listener: () => void): () => void {
    this.#listeners.add(listener);
    return () => void this.#listeners.delete(listener);
  }

  #set(index: number, playing: boolean): void {
    const nextPlaying = playing && index < this.length - 1;
    if (index === this.#index && nextPlaying === this.#playing) return;
    this.#index = index;
    this.#playing = nextPlaying;
    for (const l of [...this.#listeners]) l();
  }
}

// ---------------------------------------------------------------------------------------------
// The read-only Backend over a recording

/** The timer functions used by autoplay; injectable so tests need no real clock. */
export interface Timers {
  setInterval(fn: () => void, ms: number): unknown;
  clearInterval(handle: unknown): void;
}
export interface ReplayOptions {
  /** Milliseconds per step while playing (default 400); 0 means manual ticks only (`player.tick()`). */
  intervalMs?: number;
  timers?: Timers;
}

const defaultTimers: Timers = {
  setInterval: (fn, ms) => setInterval(fn, ms),
  clearInterval: (handle) => clearInterval(handle as ReturnType<typeof setInterval>),
};

const NOT_IN_REPLAY = "not available in the replay";
function refused(): Failure {
  return { ok: false, reason: NOT_IN_REPLAY };
}

export class RecordingBackend implements Backend {
  readonly player: Player;
  readonly #frames: readonly RecordedFrame[];
  readonly #pools: PoolTable | undefined;
  readonly #intervalMs: number;
  readonly #timers: Timers;
  readonly #listeners = new Set<(u: SimUpdate) => void>();
  #handle: unknown = null;
  #shown = 0;
  #view: { rows: [number, number]; cols: [number, number] } | null = null;

  constructor(recording: Recording, options: ReplayOptions = {}) {
    this.#frames = recording.frames;
    this.#pools = recording.pools;
    this.player = new Player(recording.frames.length);
    this.#intervalMs = options.intervalMs ?? 400;
    this.#timers = options.timers ?? defaultTimers;
    this.player.onChange(() => {
      this.#followTimer();
      if (this.player.index !== this.#shown) {
        this.#shown = this.player.index;
        this.#broadcast();
      }
    });
  }

  // --- playback (convenience, not part of Backend) ------------------------------------------

  play(): void { this.player.play(); }
  /** Pauses the playback. Named apart from the Backend's `pause`, which is refused in the replay. */
  pausePlayback(): void { this.player.pause(); }
  stepForward(): void { this.player.stepForward(); }
  stepBack(): void { this.player.stepBack(); }

  // --- Backend: what the replay answers ------------------------------------------------------

  async getState(): Promise<StateReply> {
    const frame = this.#frame();
    return {
      state: this.#stateNow(frame), day: frame.day, days_total: frame.days_total, options: {},
      summary: frame.summary, history: [...frame.history], changes: [],
    };
  }

  async setView(rows: readonly [number, number], cols: readonly [number, number]): Promise<Reply> {
    this.#view = { rows: [rows[0], rows[1]], cols: [cols[0], cols[1]] };
    this.#broadcast();
    return { ok: true };
  }

  onUpdate(listener: (update: SimUpdate) => void): () => void {
    this.#listeners.add(listener);
    listener(this.#current());
    return () => void this.#listeners.delete(listener);
  }

  async close(): Promise<void> {
    this.player.pause();
    this.#stopTimer();
  }

  async initialOptions(): Promise<Reply<{ options: Record<string, unknown> | null }>> {
    return { ok: true, options: null };
  }

  // --- Backend: the commands the replay refuses ----------------------------------------------

  async launch(_options?: LaunchOptions): Promise<Reply<{ state: "idle" }>> { return refused(); }
  async continueRun(_until?: number): Promise<Reply> { return refused(); }
  async pause(): Promise<Reply> { return refused(); }
  async setConstant(_path: string, _value: ConstantValue): Promise<Reply> { return refused(); }
  async readConstants(): Promise<Reply<{ constants: ConstantEntry[] }>> { return refused(); }
  async addMosquitoes(_cell: [number, number], _positions: [number, number][], _sex: "female" | "male"): Promise<Reply> {
    return refused();
  }
  async addPools(_cell: [number, number], _positions: [number, number][]): Promise<Reply> { return refused(); }
  async removeIndividual(_kind: string, _id: number): Promise<Reply> { return refused(); }
  async editIndividual(_kind: string, _id: number, _changes: IndividualChange): Promise<Reply> { return refused(); }

  // --- internals -----------------------------------------------------------------------------

  #frame(): RecordedFrame {
    const frame = this.#frames[this.player.index];
    if (!frame) throw new Error(`no frame at step ${this.player.index}`);
    return frame;
  }

  /** Every step but the last is shown as paused; the last shows the state the frame recorded. */
  #stateNow(frame: SimUpdate): SimState {
    return this.player.index === this.#frames.length - 1 ? frame.state : "paused";
  }

  #current(): SimUpdate {
    const frame = this.#frame();
    const view = this.#view;
    const cells = view
      ? frame.map.cells.filter((c) =>
        c.row >= view.rows[0] && c.row <= view.rows[1] && c.col >= view.cols[0] && c.col <= view.cols[1])
      : frame.map.cells;
    // a view of one cell answers with that cell's individuals, 2 to 36 cells with the detail, as the live backend does;
    // the census itself (the whole map's individuals) is not part of the update
    const { census, ...update } = frame;
    const shown = viewIndividuals(census, this.#pools, frame.map, view);
    return {
      ...update, state: this.#stateNow(frame), map: { ...frame.map, cells },
      individuals: shown.individuals, detail: shown.detail,
    };
  }

  #broadcast(): void {
    const update = this.#current();
    for (const l of [...this.#listeners]) l(update);
  }

  /** Runs the interval while the player plays (and `intervalMs` > 0); stops it otherwise. */
  #followTimer(): void {
    if (this.player.playing && this.#intervalMs > 0) {
      if (this.#handle === null) {
        this.#handle = this.#timers.setInterval(() => this.player.tick(), this.#intervalMs);
      }
    } else {
      this.#stopTimer();
    }
  }

  #stopTimer(): void {
    if (this.#handle !== null) {
      this.#timers.clearInterval(this.#handle);
      this.#handle = null;
    }
  }
}

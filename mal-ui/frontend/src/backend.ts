// Communication layer: the Backend interface, the Tauri implementation and an in-memory simulated one.
// Contract: mal-ui/docs/ui-contract.md sections 1, 3 and 5.

import { DAYS_RANGE, notLiveFault, type LaunchOptions } from "./options.ts";

export type SimState = "none" | "idle" | "running" | "pausing" | "paused" | "finished" | "failed";

/** Transmission of the completed day (contract section 3); `null` in the summary when the run has no transmission. */
export interface Transmission {
  human_s: number; human_e: number; human_i: number; human_r: number; vector_i: number; bites: number;
}
export interface Summary {
  day: number; females: number; males: number; infectious: number; eggs: number; larvae: number;
  pupae: number; wet_pools: number; pools: number; pools_with_immatures: number; people: number;
  /** Weather of the day: land means (null when the grid does not carry them) and the pluvial moisture z in [0,1]. */
  rain_mm: number | null; temperature_c: number | null; moisture_z: number | null;
  transmission: Transmission | null;
}
/** One accepted change of the simulation (contract section 3): a constant, or one addition of mosquitoes. */
export interface Change { day: number; kind: string; target?: string; value: number }
export interface MapCell { row: number; col: number; adults: number }
export interface MapData { rows: number; cols: number; cells: MapCell[] }

export interface MosquitoEntry {
  id: number; sex: string; age: number; gonotrophic_state: string; infection_state: string;
  position: [number, number]; cell: [number, number];
}
/** A person of the cell; `state` is the contract's name (susceptible | exposed | infectious | recovered). */
export interface PersonEntry { id: number; cell: [number, number]; state: string }
export interface PoolEntry {
  id: number; cell: [number, number]; habitat: string; wet: boolean; eggs: number; larvae: number; pupae: number;
}
/** The individuals of the one cell in view (contract section 3). */
export interface Individuals { cell: [number, number]; mosquitoes: MosquitoEntry[]; people: PersonEntry[]; pools: PoolEntry[] }

/** Payload of the `sim-update` event. `history` = the summaries of the completed days (day 1 on); `map` holds only the
 * cells in view; `individuals` only when one cell is in view. */
export interface SimUpdate {
  state: SimState; day: number; days_total: number; summary: Summary; history: Summary[]; map: MapData;
  individuals: Individuals | null;
}

export interface StateReply {
  state: SimState; day: number; days_total: number; options: LaunchOptions;
  summary?: Summary; history: Summary[]; failed_day?: number; reason?: string; changes: Change[];
}

export type Failure = { ok: false; reason: string; option?: string };
export type Reply<T extends object = object> = ({ ok: true } & T) | Failure;

export const REASONS = {
  active: "a simulation is already active",
  dayPassed: "the day has passed",
  populationLimit: "population limit exceeded",
  outside: "position outside the cell",
  people: "people cannot be removed",
} as const;

export interface Backend {
  launch(options: LaunchOptions): Promise<Reply<{ state: "idle" }>>;
  continueRun(until?: number): Promise<Reply>;
  pause(): Promise<Reply>;
  /** The view as inclusive ranges (`[lo, hi]`, lo > hi for an empty view); the updates then carry the cells in view. */
  setView(rows: readonly [number, number], cols: readonly [number, number]): Promise<Reply>;
  getState(): Promise<StateReply>;
  close(): Promise<void>;
  /** Edit tools (F5): a constant of the engine, by its engine path, in an idle or paused simulation. */
  setConstant(path: string, value: number): Promise<Reply>;
  /** One action: one mosquito per position, each a fraction [fx, fy) of `cell` ([row, col]), fy from the north. */
  addMosquitoes(cell: [number, number], positions: [number, number][], sex: "female" | "male"): Promise<Reply>;
  /** One action: one breeding pool per position, placed as `addMosquitoes` places them (L41). */
  addPools(cell: [number, number], positions: [number, number][]): Promise<Reply>;
  /** Removes one individual of the cell in view by its kind (mosquito | person | pool) and id (L38, L40). */
  removeIndividual(kind: string, id: number): Promise<Reply>;
  /** Edits one individual: a person's state (L39). */
  editIndividual(kind: string, id: number, changes: { state?: string }): Promise<Reply>;
  /** The launch options given to the app at start (`--options`, contract section 3); `options` null when none. */
  initialOptions(): Promise<Reply<{ options: Record<string, unknown> | null }>>;
  /** Subscribe to `sim-update`; returns the unsubscribe function. */
  onUpdate(listener: (update: SimUpdate) => void): () => void;
}

// ---------------------------------------------------------------------------------------------
// Tauri implementation

type Invoke = (cmd: string, args?: Record<string, unknown>) => Promise<unknown>;

function asFailure(e: unknown): Failure {
  if (typeof e === "object" && e !== null && "reason" in e) {
    const x = e as { reason: unknown; option?: unknown };
    return { ok: false, reason: String(x.reason), ...(typeof x.option === "string" ? { option: x.option } : {}) };
  }
  return { ok: false, reason: typeof e === "string" ? e : e instanceof Error ? e.message : "the command failed" };
}

export class TauriBackend implements Backend {
  readonly #invoke: Invoke;
  readonly #listen: (cb: (u: SimUpdate) => void) => Promise<() => void>;

  constructor(invoke: Invoke, listen: (cb: (u: SimUpdate) => void) => Promise<() => void>) {
    this.#invoke = invoke;
    this.#listen = listen;
  }

  /** Load @tauri-apps/api lazily so the mock page and the tests never need it. */
  static async create(): Promise<TauriBackend> {
    const core = await import("@tauri-apps/api/core");
    const event = await import("@tauri-apps/api/event");
    return new TauriBackend(
      (cmd, args) => core.invoke(cmd, args),
      (cb) => event.listen<SimUpdate>("sim-update", (e) => cb(e.payload)),
    );
  }

  async #call<T extends object>(cmd: string, args: Record<string, unknown> = {}): Promise<Reply<T>> {
    try {
      return (await this.#invoke(cmd, args)) as Reply<T>;
    } catch (e) {
      return asFailure(e);
    }
  }

  launch(options: LaunchOptions): Promise<Reply<{ state: "idle" }>> {
    return this.#call("launch", { options });
  }
  continueRun(until?: number): Promise<Reply> {
    return this.#call("continue_run", until === undefined ? {} : { until });
  }
  pause(): Promise<Reply> {
    return this.#call("pause");
  }
  setView(rows: readonly [number, number], cols: readonly [number, number]): Promise<Reply> {
    return this.#call("set_view", { rows: [...rows], cols: [...cols] });
  }
  async getState(): Promise<StateReply> {
    return (await this.#invoke("get_state", {})) as StateReply;
  }
  async close(): Promise<void> {
    await this.#invoke("close", {});
  }
  initialOptions(): Promise<Reply<{ options: Record<string, unknown> | null }>> {
    return this.#call("initial_options");
  }
  setConstant(path: string, value: number): Promise<Reply> {
    return this.#call("set_constant", { path, value });
  }
  addMosquitoes(cell: [number, number], positions: [number, number][], sex: "female" | "male"): Promise<Reply> {
    return this.#call("add_mosquitoes", { cell, positions, sex });
  }
  addPools(cell: [number, number], positions: [number, number][]): Promise<Reply> {
    return this.#call("add_pools", { cell, positions });
  }
  removeIndividual(kind: string, id: number): Promise<Reply> {
    return this.#call("remove_individual", { kind, id });
  }
  editIndividual(kind: string, id: number, changes: { state?: string }): Promise<Reply> {
    return this.#call("edit_individual", { kind, id, changes });
  }
  onUpdate(listener: (update: SimUpdate) => void): () => void {
    let off: (() => void) | null = null;
    let cancelled = false;
    void this.#listen(listener).then((fn) => {
      if (cancelled) fn(); else off = fn;
    });
    return () => {
      cancelled = true;
      off?.();
    };
  }
}

// ---------------------------------------------------------------------------------------------
// Simulated implementation (same rules as the contract; no engine)

export interface MockConfig {
  /** Milliseconds per simulated day (default 200). */
  tickMs?: number;
  rows?: number;
  cols?: number;
  /** The launch options the mock starts with, as if the app had been given `--options` (default: none). */
  initialOptions?: Record<string, unknown>;
}

const KNOWN_REGIONS = ["ghana", "accra-coastal-test", "synth-10x10"];
const SEEDING = ["uniform", "random-viable", "explicit", "host-weighted"];

function fail(reason: string, option?: string): Failure {
  return option === undefined ? { ok: false, reason } : { ok: false, reason, option };
}

/** First fault of the options, as the engine front-end would report it (option names as in section 5). */
export function checkOptions(o: LaunchOptions): Failure | null {
  const num = (k: string): number => Number(o[k]);
  const region = String(o["region"] ?? "");
  const bbox = String(o["bbox"] ?? "").trim();
  if (region === "" || (!KNOWN_REGIONS.includes(region) && bbox === "")) {
    return fail(`unknown region "${region}" without a bounding box`, "region");
  }
  if (!Number.isInteger(num("year"))) return fail("year must be a whole number", "year");
  if (!(num("month") >= 1 && num("month") <= 12)) return fail("month must be between 1 and 12", "month");
  if (!Number.isInteger(num("seed"))) return fail("seed must be a whole number", "seed");
  if (!(Number.isInteger(num("days")) && num("days") >= DAYS_RANGE.min)) return fail("days must be at least 1", "days");
  if (num("days") > DAYS_RANGE.max) return fail(`days must be at most ${DAYS_RANGE.max}`, "days");
  if (!(Number.isInteger(num("threads")) && num("threads") >= 1)) return fail("threads must be at least 1", "threads");
  if (!SEEDING.includes(String(o["seeding_mode"]))) {
    return fail(`seeding mode "${String(o["seeding_mode"])}" is not one of ${SEEDING.join(", ")}`, "seeding_mode");
  }
  if (!(num("population_limit") >= 0)) return fail("population limit must be 0 or more", "population_limit");
  if (num("n_rollouts") > 1) return fail("more than one rollout is not available live", "n_rollouts");
  if (o["gif"] === true || (typeof o["gif"] === "string" && o["gif"] !== "")) {
    return fail("a GIF output is not available live", "gif");
  }
  // the other options a live run cannot take (`notLive` in options.ts): refused unless left at their default
  const off = notLiveFault(o);
  return off === null ? null : fail(off.reason, off.option);
}

export class MockBackend implements Backend {
  readonly #tickMs: number;
  readonly #rows: number;
  readonly #cols: number;
  readonly #listeners = new Set<(u: SimUpdate) => void>();
  #state: SimState = "none";
  #day = 0;
  #daysTotal = 0;
  #options: LaunchOptions = {};
  #seed = 0;
  #limit = 0;
  #stopAt: number | null = null;
  #pauseRequested = false;
  #failedDay: number | undefined;
  #reason: string | undefined;
  #history: Summary[] = [];
  #changes: Change[] = [];
  #timer: ReturnType<typeof setTimeout> | null = null;
  /** Inclusive view ranges as set by `setView`; null = the whole territory. */
  #view: [number, number, number, number] | null = null;
  readonly #initial: Record<string, unknown> | null;

  constructor(config: MockConfig = {}) {
    this.#tickMs = config.tickMs ?? 200;
    this.#rows = config.rows ?? 8;
    this.#cols = config.cols ?? 10;
    this.#initial = config.initialOptions ?? null;
  }

  async initialOptions(): Promise<Reply<{ options: Record<string, unknown> | null }>> {
    return { ok: true, options: this.#initial };
  }

  async launch(options: LaunchOptions): Promise<Reply<{ state: "idle" }>> {
    if (this.#isActive()) return fail(REASONS.active);
    const bad = checkOptions(options);
    if (bad !== null) return bad;
    this.#stopTimer();
    this.#options = { ...options };
    this.#seed = Number(options["seed"]);
    this.#limit = Number(options["population_limit"] ?? 0);
    this.#daysTotal = Number(options["days"]);
    this.#day = 0;
    this.#stopAt = null;
    this.#pauseRequested = false;
    this.#failedDay = undefined;
    this.#reason = undefined;
    this.#history = [];
    this.#changes = [];
    this.#setState("idle");
    return { ok: true, state: "idle" };
  }

  async continueRun(until?: number): Promise<Reply> {
    if (this.#state === "running" || this.#state === "pausing") return { ok: true };
    if (this.#state !== "idle" && this.#state !== "paused") return fail("there is no simulation that can continue");
    if (until !== undefined && until <= this.#day) return fail(REASONS.dayPassed, "continue until day");
    this.#stopAt = until === undefined ? null : Math.min(until, this.#daysTotal);
    this.#pauseRequested = false;
    this.#setState("running");
    this.#schedule();
    return { ok: true };
  }

  async setView(rows: readonly [number, number], cols: readonly [number, number]): Promise<Reply> {
    this.#view = [rows[0], rows[1], cols[0], cols[1]];
    if (this.#state !== "none") this.#emit();
    return { ok: true };
  }

  async pause(): Promise<Reply> {
    if (this.#state === "running") {
      this.#pauseRequested = true;
      this.#setState("pausing");
    }
    return { ok: true };
  }

  async getState(): Promise<StateReply> {
    const reply: StateReply = {
      state: this.#state, day: this.#day, days_total: this.#daysTotal, options: { ...this.#options },
      history: [...this.#history], changes: this.#changes.map((c) => ({ ...c })),
    };
    if (this.#state !== "none") reply.summary = this.#summary();
    if (this.#failedDay !== undefined) reply.failed_day = this.#failedDay;
    if (this.#reason !== undefined) reply.reason = this.#reason;
    return reply;
  }

  async setConstant(path: string, value: number): Promise<Reply> {
    if (!this.#isEditable()) return fail("the simulation is running");
    this.#changes.push({ day: this.#day, kind: "constant", target: path, value });
    return { ok: true };
  }

  async addMosquitoes(cell: [number, number], positions: [number, number][], sex: "female" | "male"): Promise<Reply> {
    if (!this.#isEditable()) return fail("the simulation is running");
    if (positions.some(([fx, fy]) => !(fx >= 0 && fx < 1 && fy >= 0 && fy < 1))) return fail(REASONS.outside);
    void cell;
    void sex;
    this.#changes.push({ day: this.#day, kind: "mosquito", value: positions.length });
    return { ok: true };
  }

  async addPools(cell: [number, number], positions: [number, number][]): Promise<Reply> {
    if (!this.#isEditable()) return fail("the simulation is running");
    if (positions.some(([fx, fy]) => !(fx >= 0 && fx < 1 && fy >= 0 && fy < 1))) return fail(REASONS.outside);
    void cell;
    this.#changes.push({ day: this.#day, kind: "pool", value: positions.length });
    return { ok: true };
  }

  async removeIndividual(kind: string, id: number): Promise<Reply> {
    if (!this.#isEditable()) return fail("the simulation is running");
    if (kind === "person") return fail(REASONS.people);
    this.#changes.push({ day: this.#day, kind, target: "remove", value: id });
    return { ok: true };
  }

  async editIndividual(kind: string, id: number, changes: { state?: string }): Promise<Reply> {
    if (!this.#isEditable()) return fail("the simulation is running");
    if (kind !== "person" || changes.state === undefined) return fail("this kind of individual cannot be edited");
    this.#changes.push({ day: this.#day, kind: "person", target: `state=${changes.state}`, value: id });
    return { ok: true };
  }

  #isEditable(): boolean {
    return this.#state === "idle" || this.#state === "paused";
  }

  async close(): Promise<void> {
    this.#stopTimer();
    this.#state = "none";
    this.#day = 0;
    this.#daysTotal = 0;
    this.#options = {};
  }

  onUpdate(listener: (update: SimUpdate) => void): () => void {
    this.#listeners.add(listener);
    return () => void this.#listeners.delete(listener);
  }

  #isActive(): boolean {
    return this.#state === "idle" || this.#state === "running" || this.#state === "pausing" || this.#state === "paused";
  }

  #stopTimer(): void {
    if (this.#timer !== null) clearTimeout(this.#timer);
    this.#timer = null;
  }

  #schedule(): void {
    this.#timer = setTimeout(() => this.#tick(), this.#tickMs);
  }

  /** One day per tick; the pause and the stop day take effect at the day boundary. */
  #tick(): void {
    this.#timer = null;
    if (this.#state !== "running" && this.#state !== "pausing") return;
    this.#day += 1;
    if (this.#limit > 0 && this.#summary().females + this.#summary().males > this.#limit) {
      this.#failedDay = this.#day;
      this.#reason = REASONS.populationLimit;
      this.#setState("failed");
      return;
    }
    this.#history.push(this.#summary());
    if (this.#day >= this.#daysTotal) this.#setState("finished");
    else if (this.#stopAt !== null && this.#day >= this.#stopAt) this.#setState("paused");
    else if (this.#pauseRequested) this.#setState("paused");
    else {
      this.#emit();
      this.#schedule();
      return;
    }
    this.#pauseRequested = false;
    this.#stopAt = null;
  }

  #setState(s: SimState): void {
    this.#state = s;
    this.#emit();
  }

  #cells(): MapCell[] {
    const cells: MapCell[] = [];
    for (let row = 0; row < this.#rows; row++) {
      for (let col = 0; col < this.#cols; col++) {
        const weight = ((row * 7 + col * 3 + this.#seed) % 5 + 1) * (row + col + 1);
        cells.push({ row, col, adults: this.#day === 0 ? 0 : weight * this.#day * this.#day });
      }
    }
    return cells;
  }

  /** The bounds of the view, clipped to the grid (lo > hi when empty). */
  #bounds(): [number, number, number, number] {
    const [r0, r1, c0, c1] = this.#view ?? [0, this.#rows - 1, 0, this.#cols - 1];
    return [Math.max(r0, 0), Math.min(r1, this.#rows - 1), Math.max(c0, 0), Math.min(c1, this.#cols - 1)];
  }

  #individuals(cells: MapCell[]): Individuals | null {
    const [r0, r1, c0, c1] = this.#bounds();
    if (!(r0 === r1 && c0 === c1)) return null;
    const cell = cells.find((c) => c.row === r0 && c.col === c0);
    const n = Math.min(cell?.adults ?? 0, 5);
    const at: [number, number] = [r0, c0];
    const mosquitoes: MosquitoEntry[] = Array.from({ length: n }, (_, i) => ({
      id: (r0 * 100 + c0) * 100 + i, sex: i % 2 === 0 ? "female" : "male", age: this.#day,
      gonotrophic_state: "host_seeking", infection_state: "susceptible", position: [c0 * 100 + i, r0 * 100], cell: at,
    }));
    const people: PersonEntry[] = [{ id: r0 * 100 + c0, cell: at, state: "susceptible" }];
    return { cell: at, mosquitoes, people, pools: [] };
  }

  #summary(): Summary {
    const total = this.#cells().reduce((a, c) => a + c.adults, 0);
    const males = Math.floor(total * 0.4);
    const d = this.#day;
    const infectious = Math.floor(total * 0.05 * (d / Math.max(this.#daysTotal, 1)));
    return {
      day: d, females: total - males, males, infectious,
      eggs: d * 120, larvae: d * 90, pupae: d * 30, wet_pools: 12, pools: 20, pools_with_immatures: d === 0 ? 0 : 9,
      people: 0,
      rain_mm: d === 0 ? null : 2 + (d % 5), temperature_c: d === 0 ? null : 26 + (d % 3), moisture_z: d === 0 ? null : 0.5,
      transmission: this.#options["enable_transmission"] === true
        ? { human_s: 100 - d, human_e: d, human_i: 0, human_r: 0, vector_i: infectious, bites: d }
        : null,
    };
  }

  #emit(): void {
    const [r0, r1, c0, c1] = this.#bounds();
    const all = this.#cells();
    const cells = all.filter((c) => c.row >= r0 && c.row <= r1 && c.col >= c0 && c.col <= c1);
    const update: SimUpdate = {
      state: this.#state, day: this.#day, days_total: this.#daysTotal, summary: this.#summary(),
      history: [...this.#history], map: { rows: this.#rows, cols: this.#cols, cells }, individuals: this.#individuals(all),
    };
    for (const l of [...this.#listeners]) l(update);
  }
}

// ---------------------------------------------------------------------------------------------

/** Mock when `?mock=1` or when there is no Tauri; otherwise the Tauri backend. */
export async function createBackend(search: string, hasTauri: boolean): Promise<Backend> {
  const params = new URLSearchParams(search);
  if (params.get("mock") === "1" || !hasTauri) {
    const tick = params.get("tick");
    return new MockBackend(tick === null ? {} : { tickMs: Number(tick) });
  }
  return TauriBackend.create();
}

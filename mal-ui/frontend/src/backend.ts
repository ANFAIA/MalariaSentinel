// Communication layer: the Backend interface, the Tauri implementation and an in-memory simulated one.
// Contract: mal-ui/docs/ui-contract.md sections 1, 3 and 5.

import { notLiveFault, valueFault, type LaunchOptions } from "./options.ts";

export type SimState = "none" | "idle" | "running" | "pausing" | "paused" | "finished" | "failed";

/** Transmission of the completed day (contract section 3); `null` in the summary when the run has no transmission. */
export interface Transmission {
  human_s: number; human_e: number; human_i: number; human_r: number; vector_i: number;
  /** The bites of the day, all hosts. */
  bites: number;
  /** The same bites split by host (added after the contract; absent in recordings made before the split):
   * `bites_human + bites_animal === bites`. */
  bites_human?: number; bites_animal?: number;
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
/** A value the engine takes for a constant: a number, a boolean or a list of numbers (`change_constant`). */
export type ConstantValue = number | boolean | number[];
/** One constant of the engine (contract section 3, `read_constants`): its value, its type, and why an edit is refused
 * now whatever the value (`edit_refusal`, null when it can be changed). `initial_condition`: only before the first day. */
export interface ConstantEntry {
  path: string; value: ConstantValue | string | Record<string, unknown> | null; type: "number" | "integer" | "boolean" | "list" | "string" | "table";
  unused: boolean; python_only: boolean; construction_only: boolean; identity_only: boolean; initial_condition: boolean;
  edit_refusal: string | null;
}
export interface MapCell { row: number; col: number; adults: number }
/** The map of the view. `cell_m` is the side of a cell in metres (added after the contract: the density is per km2). */
export interface MapData { rows: number; cols: number; cells: MapCell[]; cell_m?: number }

/** One item of the individuals of a view (`read_view`, contract section 3): its cell and its fraction inside the
 * cell, `frac` = [fx, fy] with fx from the west border and fy from the north border, both in [0, 1). */
export interface DetailMosquito {
  id: number; sex: "female" | "male"; cell: [number, number]; frac: [number, number]; age_days: number;
  gonotrophic_state: string; infection_state: string; destination_pool: number | null; swarm_site_id: number | null;
  inseminated: boolean | null;
}
export interface DetailPerson { id: number; cell: [number, number]; frac: [number, number]; state: string }
export interface DetailPool {
  id: number; cell: [number, number]; frac: [number, number]; area_m2: number; habitat: string; wet: boolean;
  eggs: number; larvae: number; pupae: number;
}
export interface DetailSwarm { id: number; cell: [number, number]; frac: [number, number]; capacity: number; occupancy: number }
export interface DetailBite {
  mosquito: number; person: number | "animal"; cell: [number, number]; frac: [number, number]; exposed: boolean;
}
/** The individuals of a small view (2 to 36 cells, or one cell): a sample of each kind when there are more than the
 * engine's limit (`*_stride` > 1); the `*_total` fields count every item in view. */
export interface Detail {
  rows: [number, number]; cols: [number, number];
  mosquitoes: DetailMosquito[]; mosquitoes_total: number; mosquitoes_stride?: number;
  people: DetailPerson[]; people_total: number; people_stride?: number;
  pools: DetailPool[]; pools_total: number; pools_stride?: number;
  swarms: DetailSwarm[];
  bites: DetailBite[]; bites_total: number;
}
/** Per-cell layers of the whole map (`read_cell_layers`): [row, col, pools, wet, with immatures] and, with a human
 * population, [row, col, S, E, I, R]. */
export interface Layers {
  pools: [number, number, number, number, number][];
  humans: [number, number, number, number, number, number][] | null;
}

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
export interface Individuals {
  cell: [number, number]; mosquitoes: MosquitoEntry[]; people: PersonEntry[]; pools: PoolEntry[];
  /** Said by the replay only, when the lists are a sample or the recording holds none (the live backend lists them all). */
  note?: string;
}

/** Payload of the `sim-update` event. `history` = the summaries of the completed days (day 1 on); `map` holds only the
 * cells in view; `individuals` only when one cell is in view. */
export interface SimUpdate {
  state: SimState; day: number; days_total: number; summary: Summary; history: Summary[]; map: MapData;
  individuals: Individuals | null;
  /** The individuals of a view of 1 to 36 cells, with positions (null otherwise). Added after the contract. */
  detail?: Detail | null;
  /** The per-cell layers of the whole map (added after the contract). */
  layers?: Layers | null;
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
} as const;

/** One field of an individual to change (`edit_individual`). Positions are `{cell, at}`: `at` = [fx, fy] fractions of the cell. */
export type IndividualChange =
  | { state: string }
  | { home_cell: [number, number] }
  | { gonotrophic_state: string }
  | { infection_state: string }
  | { age_days: number }
  | { position: { cell: [number, number]; at: [number, number] } }
  | { area_m2: number };

export interface Backend {
  launch(options: LaunchOptions): Promise<Reply<{ state: "idle" }>>;
  continueRun(until?: number): Promise<Reply>;
  pause(): Promise<Reply>;
  /** The view as inclusive ranges (`[lo, hi]`, lo > hi for an empty view); the updates then carry the cells in view. */
  setView(rows: readonly [number, number], cols: readonly [number, number]): Promise<Reply>;
  getState(): Promise<StateReply>;
  close(): Promise<void>;
  /** Edit tools (F5): a constant of the engine, by its engine path, in an idle or paused simulation. */
  setConstant(path: string, value: ConstantValue): Promise<Reply>;
  /** Every constant of the engine with its value and its refusal reason (`read_constants`); not while it runs. */
  readConstants(): Promise<Reply<{ constants: ConstantEntry[] }>>;
  /** One action: one mosquito per position, each a fraction [fx, fy) of `cell` ([row, col]), fy from the north. */
  addMosquitoes(cell: [number, number], positions: [number, number][], sex: "female" | "male"): Promise<Reply>;
  /** One action: one breeding pool per position, placed as `addMosquitoes` places them (L41). */
  addPools(cell: [number, number], positions: [number, number][]): Promise<Reply>;
  /** Removes one individual of the cell in view by its kind (mosquito | person | pool) and id (L38, L40). */
  removeIndividual(kind: string, id: number): Promise<Reply>;
  /** Edits one field of one individual (L39, L52-L54): a person's state or cell, a mosquito's gonotrophic or infection
   * state, age or position, a pool's area or position. One field per call. */
  editIndividual(kind: string, id: number, changes: IndividualChange): Promise<Reply>;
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
  setConstant(path: string, value: ConstantValue): Promise<Reply> {
    return this.#call("set_constant", { path, value });
  }
  readConstants(): Promise<Reply<{ constants: ConstantEntry[] }>> {
    return this.#call("read_constants");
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
  editIndividual(kind: string, id: number, changes: IndividualChange): Promise<Reply> {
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

const PERSON_STATES = ["susceptible", "exposed", "infectious", "recovered"];

/** The mock's constants: a few of the engine's, with the engine's reasons for the refusals (`read_constants`). */
const MOCK_CONSTANTS: ConstantEntry[] = [
  { path: "species.coluzzii.male_daily_survival", value: 0.773, type: "number", unused: false, python_only: false,
    construction_only: false, identity_only: false, initial_condition: false, edit_refusal: null },
  { path: "geodesy.metres_per_deg_lat", value: 111195.08, type: "number", unused: true, python_only: false,
    construction_only: false, identity_only: false, initial_condition: false,
    edit_refusal: "no reader of it reaches the state or an output" },
  { path: "contracts.env_nc", value: "3.0", type: "string", unused: false, python_only: false, construction_only: false,
    identity_only: false, initial_condition: false,
    edit_refusal: "a string constant: the state API edits numbers, booleans and lists only" },
  { path: "transmission.initial_vector_infected_frac", value: 0, type: "number", unused: false, python_only: false,
    construction_only: false, identity_only: false, initial_condition: true, edit_refusal: null },
];

function fail(reason: string, option?: string): Failure {
  return option === undefined ? { ok: false, reason } : { ok: false, reason, option };
}

/**
 * First fault of the options, as the engine front-end would report it (option names as in section 5). The value rules
 * are the form's (`valueFault`, the command's rules); then the region, the rollouts, the GIF and the options a live run
 * cannot take (`notLiveFault`).
 */
export function checkOptions(o: LaunchOptions): Failure | null {
  const num = (k: string): number => Number(o[k]);
  const region = String(o["region"] ?? "");
  const bbox = String(o["bbox"] ?? "").trim();
  if (region === "" || (!KNOWN_REGIONS.includes(region) && bbox === "")) {
    return fail(`unknown region "${region}" without a bounding box`, "region");
  }
  const value = valueFault(o);
  if (value !== null) return fail(value.reason, value.option);
  if (num("n_rollouts") > 1) return fail("more than one rollout is not available live", "rollouts");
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
  /** The mock's own copy of the constants (a set constant changes it). */
  readonly #constants: ConstantEntry[] = MOCK_CONSTANTS.map((c) => ({ ...c }));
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

  async setConstant(path: string, value: ConstantValue): Promise<Reply> {
    if (!this.#isEditable()) return fail("the simulation is running");
    // the alias `species.active.<key>` is the active row (the species the engine was built with: coluzzii here)
    const key = path.startsWith("species.active.") ? `species.coluzzii.${path.slice("species.active.".length)}` : path;
    const entry = this.#constants.find((c) => c.path === key);
    if (entry === undefined) return fail("the constant is not known", "constant");
    if (entry.edit_refusal !== null) return fail(`the constant cannot be changed now: ${entry.edit_refusal}`);
    if (typeof value !== "number") return fail("the value is not valid: a number was expected");
    entry.value = value;
    this.#changes.push({ day: this.#day, kind: "constant", target: path, value: value as number });
    return { ok: true };
  }

  async readConstants(): Promise<Reply<{ constants: ConstantEntry[] }>> {
    if (this.#state === "running" || this.#state === "pausing") return fail("the simulation is running");
    if (this.#state === "none") return fail("there is no simulation");
    return { ok: true, constants: this.#constants.map((c) => ({ ...c })) };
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
    this.#changes.push({ day: this.#day, kind, target: "remove", value: id });
    return { ok: true };
  }

  async editIndividual(kind: string, id: number, changes: IndividualChange): Promise<Reply> {
    if (!this.#isEditable()) return fail("the simulation is running");
    const [field, value] = Object.entries(changes)[0] ?? [];
    if (field === undefined) return fail("one field is changed at a time");
    const allowed: Record<string, string> = {
      person: "state home_cell", mosquito: "gonotrophic_state infection_state age_days position", pool: "area_m2 position",
    };
    if (allowed[kind] === undefined) return fail("this kind of individual cannot be edited", "kind");
    if (!allowed[kind].split(" ").includes(field)) return fail("this field cannot be edited", field);
    if (field === "state" && kind === "person" && !PERSON_STATES.includes(String(value))) return fail("the state is not valid", "state");
    const target = field === "position" ? "position" : `${field}=${String(value)}`;
    this.#changes.push({ day: this.#day, kind, target, value: id });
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
        ? { human_s: 100 - d, human_e: d, human_i: 0, human_r: 0, vector_i: infectious, bites: d,
          bites_human: d - Math.floor(d / 3), bites_animal: Math.floor(d / 3) }
        : null,
    };
  }

  /** A deterministic number in [0, 1) for the mock's individuals (no RNG state). */
  #rand(...keys: number[]): number {
    let h = 2166136261 + this.#seed;
    for (const k of keys) h = Math.imul(h ^ (k + 0x9e3779b9), 16777619);
    return ((h >>> 0) % 10000) / 10000;
  }

  /** The mock's individuals of a view of at most 36 cells (contract-shaped `detail`, positions in cells). */
  #detail(cells: MapCell[]): Detail | null {
    const [r0, r1, c0, c1] = this.#bounds();
    const n = (r1 - r0 + 1) * (c1 - c0 + 1);
    if (n < 1 || n > 36) return null;
    const mosquitoes: DetailMosquito[] = [];
    const people: DetailPerson[] = [];
    const pools: DetailPool[] = [];
    const swarms: DetailSwarm[] = [];
    const bites: DetailBite[] = [];
    const states = ["teneral", "host_seeking", "fed", "gravid", "ovipositing", "host_approach"];
    const pstates = ["susceptible", "susceptible", "susceptible", "exposed", "infectious", "recovered"];
    for (const cell of cells) {
      const at: [number, number] = [cell.row, cell.col];
      const k = Math.min(40, Math.floor(cell.adults / 40) + 4);
      for (let i = 0; i < k; i++) {
        const id = (cell.row * 100 + cell.col) * 1000 + i;
        const female = this.#rand(id, 1) < 0.6;
        mosquitoes.push({
          id, sex: female ? "female" : "male", cell: at, frac: [this.#rand(id, 2), this.#rand(id, 3)],
          age_days: 3 + (i % 9), gonotrophic_state: female ? states[Math.floor(this.#rand(id, 4) * states.length)]! : "host_seeking",
          infection_state: this.#rand(id, 5) < 0.12 ? "infeccioso" : "susceptible",
          destination_pool: female && this.#rand(id, 6) < 0.3 ? id + 1 : null,
          swarm_site_id: !female && this.#rand(id, 7) < 0.5 ? cell.row * 10 + cell.col : null,
          inseminated: female ? this.#rand(id, 8) < 0.5 : null,
        });
      }
      for (let j = 0; j < 3; j++) {
        const id = (cell.row * 100 + cell.col) * 10 + j + 1;
        pools.push({
          id, cell: at, frac: [0.15 + 0.3 * j, 0.2 + 0.25 * j], area_m2: 25, habitat: "open", wet: this.#rand(id, 9) < 0.6,
          eggs: j * 4, larvae: j * 3, pupae: 0,
        });
      }
      if (this.#rand(cell.row, cell.col, 10) < 0.4) {
        swarms.push({ id: cell.row * 10 + cell.col, cell: at, frac: [0.5, 0.5], capacity: 40, occupancy: 6 });
      }
      if (this.#options["enable_transmission"] === true) {
        for (let p = 0; p < 6; p++) {
          const id = (cell.row * 100 + cell.col) * 100 + p;
          people.push({ id, cell: at, frac: [this.#rand(id, 11), this.#rand(id, 12)], state: pstates[p]! });
          if (p < 2) {
            bites.push({ mosquito: (cell.row * 100 + cell.col) * 1000 + p, person: id, cell: at,
              frac: [this.#rand(id, 13), this.#rand(id, 14)], exposed: p === 0 && this.#day > 2 });
          }
        }
      }
    }
    return {
      rows: [r0, r1], cols: [c0, c1], mosquitoes, mosquitoes_total: mosquitoes.length, people, people_total: people.length,
      pools, pools_total: pools.length, swarms, bites, bites_total: bites.length,
    };
  }

  /** The mock's per-cell layers of the whole map. */
  #layers(all: MapCell[]): Layers {
    const pools: [number, number, number, number, number][] = [];
    const humans: [number, number, number, number, number, number][] = [];
    for (const c of all) {
      const n = 3;
      const wet = Math.min(n, Math.floor(this.#rand(c.row, c.col, 20) * (n + 1)));
      pools.push([c.row, c.col, n, wet, this.#day > 3 ? (c.row + c.col) % 3 : 0]);
      if (this.#options["enable_transmission"] === true) {
        const e = this.#day > 2 ? Math.floor(this.#rand(c.row, c.col, 21) * 4) : 0;
        humans.push([c.row, c.col, 40 - e, e, this.#day > 5 ? e % 2 : 0, 0]);
      }
    }
    return { pools, humans: this.#options["enable_transmission"] === true ? humans : null };
  }

  #emit(): void {
    const [r0, r1, c0, c1] = this.#bounds();
    const all = this.#cells();
    const cells = all.filter((c) => c.row >= r0 && c.row <= r1 && c.col >= c0 && c.col <= c1);
    const update: SimUpdate = {
      state: this.#state, day: this.#day, days_total: this.#daysTotal, summary: this.#summary(),
      history: [...this.#history],
      map: { rows: this.#rows, cols: this.#cols, cells, cell_m: 1000 },
      individuals: this.#individuals(all),
      detail: this.#detail(cells),
      layers: this.#layers(all),
    };
    for (const l of [...this.#listeners]) l(update);
  }
}

// ---------------------------------------------------------------------------------------------

/** Mock when `?mock=1` or when there is no Tauri; otherwise the Tauri backend. */
/**
 * Replay of a snapshot of the real engine (`?replay=<url>`, a JSON written by a script from the engine's readings):
 * the page is shown as the run was at that day, and a view change emits the update of that view when the snapshot
 * has it. A test harness for the page with real data; the app never uses it.
 */
export class ReplayBackend implements Backend {
  readonly #snap: Record<string, any>;
  readonly #listeners = new Set<(u: SimUpdate) => void>();
  constructor(snap: Record<string, any>) { this.#snap = snap; }

  #emit(key: string | null): void {
    const v = key !== null ? this.#snap["views"]?.[key] : undefined;
    const update: SimUpdate = {
      state: this.#snap["state"], day: this.#snap["day"], days_total: this.#snap["days_total"],
      summary: this.#snap["summary"], history: this.#snap["history"],
      map: v?.map ?? this.#snap["map_full"], individuals: v?.individuals ?? null,
      detail: v?.detail ?? null, layers: this.#snap["layers"],
    };
    for (const l of [...this.#listeners]) l(update);
  }
  async initialOptions(): Promise<Reply<{ options: Record<string, unknown> | null }>> { return { ok: true, options: null }; }
  async launch(): Promise<Reply<{ state: "idle" }>> { this.#emit(null); return { ok: true, state: "idle" }; }
  async continueRun(): Promise<Reply> { return { ok: true }; }
  async pause(): Promise<Reply> { return { ok: true }; }
  async setView(rows: readonly [number, number], cols: readonly [number, number]): Promise<Reply> {
    this.#emit(`${rows[0]},${rows[1]},${cols[0]},${cols[1]}`);
    return { ok: true };
  }
  async getState(): Promise<StateReply> {
    return { state: this.#snap["state"], day: this.#snap["day"], days_total: this.#snap["days_total"],
      options: this.#snap["options"], summary: this.#snap["summary"], history: this.#snap["history"], changes: [] };
  }
  async close(): Promise<void> { /* nothing to close */ }
  async setConstant(): Promise<Reply> { return { ok: true }; }
  async readConstants(): Promise<Reply<{ constants: ConstantEntry[] }>> { return { ok: true, constants: [] }; }
  async addMosquitoes(): Promise<Reply> { return { ok: true }; }
  async addPools(): Promise<Reply> { return { ok: true }; }
  async removeIndividual(): Promise<Reply> { return { ok: true }; }
  async editIndividual(): Promise<Reply> { return { ok: true }; }
  onUpdate(listener: (update: SimUpdate) => void): () => void {
    this.#listeners.add(listener);
    return () => void this.#listeners.delete(listener);
  }
}

export async function createBackend(search: string, hasTauri: boolean): Promise<Backend> {
  const params = new URLSearchParams(search);
  const replay = params.get("replay");
  if (replay !== null) return new ReplayBackend(await (await fetch(replay)).json());
  if (params.get("mock") === "1" || !hasTauri) {
    const tick = params.get("tick");
    return new MockBackend(tick === null ? {} : { tickMs: Number(tick) });
  }
  return TauriBackend.create();
}

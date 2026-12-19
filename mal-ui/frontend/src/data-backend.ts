// The data jobs' side of the IPC (plan mal-ui-datos, phase 2): the commands `data_*` and the event `data-update`.
// The simulation's backend (backend.ts) is separate: a data job and a live simulation run at the same time.

/** A job ends `finished` (every step ran) or `failed` (in the step `failed_step`: the ingest does not run after a failed download). */
export type DataStatus = "idle" | "running" | "finished" | "failed" | "stopped";
export type DataStepName = "download" | "ingest";

export interface DataLine {
  step: string;
  stream: "app" | "out" | "err";
  text: string;
}

/** What the download did with one item (a dataset output, `dataset.output`, or an artefact name). */
export interface DataItem {
  item: string;
  status: "downloaded" | "present" | "failed";
  reason: string | null;
}

/** The download's summary (the CLI's `MALARIASIM_DOWNLOAD_SUMMARY` line): `complete` (exit 0) or `failed` (exit 4). */
export interface DataResult {
  status: "complete" | "failed";
  counts: Record<string, number>;
  items: DataItem[];
}

export interface DataState {
  status: DataStatus;
  steps: string[];
  step: string | null;
  failed_step: string | null;
  reason: string | null;
  /** null until a download has printed its summary. */
  result: DataResult | null;
  log: DataLine[];
}

/** `data_workspace`: the saved workspace (when valid), where `malariasim` comes from, a candidate, and why the saved one fails.
 * `embedded`: the application runs its own Python (no folder is asked for); `data_root`: the folder the data are kept in. */
export interface WorkspaceInfo {
  workspace: string | null;
  source: string | null;
  candidate: string | null;
  error: string | null;
  embedded: boolean;
  data_root: string | null;
}

/** `{kind:"state"}` (a state without its log) and `{kind:"line"}` (one line of the output). */
export type DataUpdate =
  | ({ kind: "state" } & Omit<DataState, "log">)
  | ({ kind: "line" } & DataLine);

export type DataOptions = Record<string, string>;

/** `data_years`: the default of the years field of a region: the years its manifest registers, else the previous year. */
export interface YearsDefault {
  years: string;
  source: "manifest" | "previous-year";
}

export type YearsReply = ({ ok: true } & YearsDefault) | { ok: false; reason: string };

export type DataReply = ({ ok: true } & Record<string, unknown>) | { ok: false; reason: string; option?: string };

export interface DataBackend {
  workspace(): Promise<WorkspaceInfo>;
  setWorkspace(path: string): Promise<DataReply>;
  prepare(options: DataOptions): Promise<DataReply>;
  download(options: DataOptions): Promise<DataReply>;
  ingest(options: DataOptions): Promise<DataReply>;
  stop(): Promise<DataReply>;
  state(): Promise<DataState>;
  yearsDefault(region: string): Promise<YearsReply>;
  onUpdate(cb: (u: DataUpdate) => void): Promise<() => void>;
}

type Invoke = (cmd: string, args?: Record<string, unknown>) => Promise<unknown>;

function asFailure(e: unknown): { ok: false; reason: string } {
  return { ok: false, reason: e instanceof Error ? e.message : String(e) };
}

/** The time series of the registry: `[dataset, output, in the ABM profile]`. A copy of data_jobs.rs `TIME_SERIES`. */
const TIME_SERIES: ReadonlyArray<readonly [string, string, boolean]> = [
  ["chirps", "rainfall_daily", true],
  ["chirps", "v2_rainfall_daily", false],
  ["dynamic_world", "class_fractions", true],
  ["era5", "air_temp_daily", true],
  ["era5", "wind_6hourly", true],
  ["modis", "ndvi", false],
  ["smap", "salinity", false],
];

/** Whether a request includes a time series, so it needs years: the rule of data_jobs.rs `time_series_requested`. */
function needsYears(options: DataOptions): boolean {
  const ds = options.datasets ? options.datasets.split(",").map((s) => s.trim()) : null;
  const outs = options.outputs ? options.outputs.split(",").map((s) => s.trim()) : null;
  const profile = ds === null && outs === null;
  if (profile || ds?.includes("lc_class_fractions_100m")) return true;
  return TIME_SERIES.some(
    ([dataset, output, inProfile]) =>
      (ds === null || ds.includes(dataset)) && (outs === null || outs.includes(output)) && (!profile || inProfile),
  );
}

/** The window's backend: `invoke` and `listen` of Tauri, loaded lazily so the browser mock never imports them. */
export class TauriDataBackend implements DataBackend {
  readonly #invoke: Invoke;
  readonly #listen: (cb: (u: DataUpdate) => void) => Promise<() => void>;

  constructor(invoke: Invoke, listen: (cb: (u: DataUpdate) => void) => Promise<() => void>) {
    this.#invoke = invoke;
    this.#listen = listen;
  }

  static async create(): Promise<TauriDataBackend> {
    const core = await import("@tauri-apps/api/core");
    const event = await import("@tauri-apps/api/event");
    return new TauriDataBackend(
      (cmd, args) => core.invoke(cmd, args),
      (cb) => event.listen<DataUpdate>("data-update", (e) => cb(e.payload)),
    );
  }

  async #call(cmd: string, args: Record<string, unknown> = {}): Promise<unknown> {
    try {
      return await this.#invoke(cmd, args);
    } catch (e) {
      return asFailure(e);
    }
  }

  workspace(): Promise<WorkspaceInfo> {
    return this.#call("data_workspace") as Promise<WorkspaceInfo>;
  }
  setWorkspace(path: string): Promise<DataReply> {
    return this.#call("data_set_workspace", { path }) as Promise<DataReply>;
  }
  prepare(options: DataOptions): Promise<DataReply> {
    return this.#call("data_prepare", { options }) as Promise<DataReply>;
  }
  download(options: DataOptions): Promise<DataReply> {
    return this.#call("data_download", { options }) as Promise<DataReply>;
  }
  ingest(options: DataOptions): Promise<DataReply> {
    return this.#call("data_ingest", { options }) as Promise<DataReply>;
  }
  stop(): Promise<DataReply> {
    return this.#call("data_stop") as Promise<DataReply>;
  }
  state(): Promise<DataState> {
    return this.#call("data_state") as Promise<DataState>;
  }
  yearsDefault(region: string): Promise<YearsReply> {
    return this.#call("data_years", { region }) as Promise<YearsReply>;
  }
  onUpdate(cb: (u: DataUpdate) => void): Promise<() => void> {
    return this.#listen(cb);
  }
}

export interface MockDataConfig {
  /** The workspace the mock reports; null = none saved, with this error and candidate. */
  workspace?: string | null;
  candidate?: string | null;
  /** The application runs its embedded Python (no workspace is needed); the data root it reports. */
  embedded?: boolean;
  dataRoot?: string | null;
  /** Lines each step prints (the mock prints them with `tickMs` between them). */
  lines?: string[];
  tickMs?: number;
  /** A step that fails at its end (the job then ends as failed in that step). */
  failStep?: DataStepName | null;
  /** The download does not obtain this item (a missing credential, say): the job fails in the step `download`, names
   * the item and its cause, and the ingest does not run. */
  fail?: { item: string; reason: string } | null;
  /** Items the download finds present and valid (a resumed run): they are not downloaded again. */
  present?: string[];
  /** The default of the years field the backend gives for a region (the region's manifest, else the previous year). */
  yearsDefault?: YearsDefault;
}

/** A scripted data backend: the browser mock and the unit tests of the screen. It checks only that a region is given. */
export class MockDataBackend implements DataBackend {
  #config: Required<MockDataConfig>;
  #state: DataState = { status: "idle", steps: [], step: null, failed_step: null, reason: null, result: null, log: [] };
  #listeners: Array<(u: DataUpdate) => void> = [];
  #timers: ReturnType<typeof setTimeout>[] = [];
  /** Every call, in order: `{op, options}` (the tests read it). */
  readonly calls: Array<{ op: string; options?: DataOptions }> = [];

  constructor(config: MockDataConfig = {}) {
    this.#config = {
      workspace: "workspace" in config ? (config.workspace ?? null) : "/mock/repo",
      candidate: config.candidate ?? null,
      lines: config.lines ?? ["mock: starting", "mock: done"],
      tickMs: config.tickMs ?? 0,
      failStep: config.failStep ?? null,
      fail: config.fail ?? null,
      present: config.present ?? [],
      embedded: config.embedded ?? false,
      dataRoot: config.dataRoot ?? null,
      yearsDefault: config.yearsDefault ?? { years: "2025", source: "previous-year" },
    };
  }

  async workspace(): Promise<WorkspaceInfo> {
    this.calls.push({ op: "workspace" });
    const embedded = this.#config.embedded;
    return {
      workspace: this.#config.workspace,
      source: this.#config.workspace ? "workspace" : embedded ? "embedded" : null,
      candidate: this.#config.candidate,
      error: this.#config.workspace || embedded ? null : "a workspace is needed: choose the folder of the repository",
      embedded,
      data_root: this.#config.dataRoot,
    };
  }

  async setWorkspace(path: string): Promise<DataReply> {
    this.calls.push({ op: "setWorkspace" });
    if (!path.trim()) return { ok: false, reason: "no malariasim in the folder", option: "workspace" };
    this.#config.workspace = path.trim();
    return { ok: true, workspace: path.trim() };
  }

  prepare(options: DataOptions): Promise<DataReply> {
    return this.#start("prepare", ["download", "ingest"], options);
  }
  download(options: DataOptions): Promise<DataReply> {
    return this.#start("download", ["download"], options);
  }
  ingest(options: DataOptions): Promise<DataReply> {
    return this.#start("ingest", ["ingest"], options);
  }

  async yearsDefault(region: string): Promise<YearsReply> {
    this.calls.push({ op: "yearsDefault" });
    if (!region) return { ok: false, reason: "a region is needed" };
    return { ok: true, ...this.#config.yearsDefault };
  }

  #start(op: string, steps: string[], options: DataOptions): Promise<DataReply> {
    this.calls.push({ op, options });
    if (this.#state.status === "running") {
      return Promise.resolve({ ok: false, reason: "a data job is already active" });
    }
    if (!options.region) {
      return Promise.resolve({ ok: false, reason: "a region is needed", option: "region" });
    }
    // the years are refused before anything starts: a blank field (DA18), or an absent one when the request includes a
    // time series (the backend does the same: data_jobs.rs `download_args`)
    const yearsMissing = !options.years && ("years" in options || needsYears(options));
    if (steps.includes("download") && yearsMissing) {
      return Promise.resolve({ ok: false, reason: "the years are needed: name the years the download covers, e.g. 2024", option: "years" });
    }
    this.#state = { status: "running", steps, step: null, failed_step: null, reason: null, result: null, log: [] };
    this.#publishState();
    // a failed download stops the job there: the steps after it do not run (the ingest is not started)
    const failed = this.#config.fail !== null && steps.includes("download");
    const ran = failed ? steps.slice(0, steps.indexOf("download") + 1) : steps;
    let t = 0;
    for (const step of ran) {
      this.#later(() => this.#set({ step }), t);
      for (const text of this.#config.lines) {
        t += this.#config.tickMs;
        this.#later(() => this.#line(step, text), t);
      }
    }
    const failStep = this.#config.failStep;
    if (failStep !== null && steps.includes(failStep)) {
      this.#later(
        () => this.#set({ status: "failed", step: null, failed_step: failStep, reason: `the ${failStep} step ended with code 1` }),
        t,
      );
    } else if (failed) {
      const { item, reason } = this.#config.fail!;
      const items: DataItem[] = [
        ...this.#config.present.map((p) => ({ item: p, status: "present" as const, reason: null })),
        { item, status: "failed" as const, reason },
      ];
      const result: DataResult = {
        status: "failed",
        counts: { failed: 1, present: this.#config.present.length },
        items,
      };
      this.#later(
        () => this.#set({ status: "failed", step: null, failed_step: "download", reason: `${item}: ${reason}`, result }),
        t,
      );
    } else {
      this.#later(() => this.#set({ status: "finished", step: null }), t);
    }
    return Promise.resolve({ ok: true, status: "running", steps });
  }

  stop(): Promise<DataReply> {
    this.calls.push({ op: "stop" });
    if (this.#state.status !== "running") return Promise.resolve({ ok: true, status: this.#state.status });
    this.#timers.forEach(clearTimeout);
    this.#timers = [];
    this.#set({ status: "stopped", step: null, reason: "stopped by the user" });
    return Promise.resolve({ ok: true, status: "stopped" });
  }

  async state(): Promise<DataState> {
    return { ...this.#state, log: [...this.#state.log] };
  }

  async onUpdate(cb: (u: DataUpdate) => void): Promise<() => void> {
    this.#listeners.push(cb);
    return () => {
      this.#listeners = this.#listeners.filter((l) => l !== cb);
    };
  }

  #later(fn: () => void, ms: number): void {
    this.#timers.push(setTimeout(fn, ms));
  }

  #set(patch: Partial<DataState>): void {
    this.#state = { ...this.#state, ...patch };
    this.#publishState();
  }

  #line(step: string, text: string): void {
    if (this.#state.status !== "running") return;
    const line = { step, stream: "out" as const, text };
    this.#state = { ...this.#state, log: [...this.#state.log, line] };
    for (const l of this.#listeners) l({ kind: "line", ...line });
  }

  #publishState(): void {
    const { log: _log, ...rest } = this.#state;
    for (const l of this.#listeners) l({ kind: "state", ...rest });
  }
}

/** The backend of the page: the Tauri one inside the application, the scripted one in a browser. */
export async function createDataBackend(hasTauri: boolean): Promise<DataBackend> {
  if (!hasTauri) return new MockDataBackend();
  return TauriDataBackend.create();
}

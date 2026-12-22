// The Scenarios tab's side of the IPC (plan mal-ui-escenarios): the commands `scenario_*` and the event `scenario-run`.
// The bundled catalogue (scenarios/catalogue.json, shipped with the page) is what the build knows; the overlay is what
// this application's own runs wrote since (a report of results, and the recordings of the runs). The overlay wins over
// the bundled catalogue. A browser page has no overlay and no launch: it gets the plain FetchScenarioSource.

import { parseRecording, type Recording } from "./replay.ts";
import {
  FetchScenarioSource,
  type RunAvailability,
  type RunEvent,
  type RunReply,
  type ScenarioCheck,
  type ScenarioEntry,
  type ScenarioRefresh,
  type ScenarioSource,
  type TargetMismatch,
} from "./scenarios-screen.ts";

/**
 * One scenario's result in the overlay report (`scenario_overlay`, the `results` of the report). The merged entry takes
 * `status`, `reason` and `duration_s` from it, and its `failed` checks as the entry's `failures`; the declared checks of
 * the catalogue stay as they are.
 */
export interface OverlayResult {
  status: ScenarioEntry["status"];
  reason?: string | null;
  duration_s?: number;
  checks?: ScenarioCheck[];
  failed?: ScenarioCheck[];
  /** The mismatches of a report scenario's run (absent in a result written before them, and for an ordinary scenario). */
  mismatches?: TargetMismatch[];
}

/** `scenario_overlay`: the report of the runs (null when there is none) and the ids that have an overlay recording. */
export interface ScenarioOverlay { report: { generated?: string; results: Record<string, OverlayResult> } | null; recordings: string[] }

type Invoke = (cmd: string, args?: Record<string, unknown>) => Promise<unknown>;
type Listen = (cb: (e: RunEvent) => void) => Promise<() => void>;

const NO_OVERLAY: ScenarioOverlay = { report: null, recordings: [] };

function failure(e: unknown): { ok: false; reason: string } {
  return { ok: false, reason: e instanceof Error ? e.message : String(e) };
}

/** The fields of an overlay result that replace the bundled entry's: its status, reason, duration, failed checks and mismatches. */
function merged(result: OverlayResult): Partial<ScenarioEntry> {
  return {
    status: result.status,
    reason: result.reason ?? null,
    failures: result.failed ?? [],
    ...(result.checks !== undefined ? { check_results: result.checks } : {}),
    ...(result.duration_s !== undefined ? { duration_s: result.duration_s } : {}),
    ...(result.mismatches !== undefined ? { mismatches: result.mismatches } : {}),
  };
}

/** The window's source: the bundled catalogue and recordings, the overlay of the runs, and the launch. */
export class TauriScenarioSource implements ScenarioSource {
  readonly #invoke: Invoke;
  readonly #listen: Listen;
  readonly #bundled: ScenarioSource;

  constructor(invoke: Invoke, listen: Listen, bundled: ScenarioSource = new FetchScenarioSource()) {
    this.#invoke = invoke;
    this.#listen = listen;
    this.#bundled = bundled;
  }

  /** The window's `invoke` and `listen`, loaded lazily so the browser page never imports them. */
  static async create(): Promise<TauriScenarioSource> {
    const core = await import("@tauri-apps/api/core");
    const event = await import("@tauri-apps/api/event");
    return new TauriScenarioSource(
      (cmd, args) => core.invoke(cmd, args),
      (cb) => event.listen<RunEvent>("scenario-run", (e) => cb(e.payload)),
    );
  }

  /** The overlay; an overlay that cannot be read is no overlay (the bundled catalogue still shows). */
  async #overlay(): Promise<ScenarioOverlay> {
    let reply: { ok?: boolean; report?: ScenarioOverlay["report"]; recordings?: string[] };
    try {
      reply = (await this.#invoke("scenario_overlay", {})) as typeof reply;
    } catch {
      return NO_OVERLAY;
    }
    if (reply.ok !== true) return NO_OVERLAY;
    return { report: reply.report ?? null, recordings: reply.recordings ?? [] };
  }

  async catalogue(): Promise<ScenarioEntry[]> {
    const [bundled, overlay] = await Promise.all([this.#bundled.catalogue(), this.#overlay()]);
    return bundled.map((entry): ScenarioEntry => {
      const result = overlay.report?.results[entry.id];
      const recorded = overlay.recordings.includes(entry.id);
      return {
        ...entry,
        ...(result ? merged(result) : {}),
        ...(recorded ? { has_recording: true } : {}),
      };
    });
  }

  /** The overlay's recording of the scenario when a run wrote one, else the bundled one. */
  async recording(id: string): Promise<Recording | null> {
    try {
      const reply = (await this.#invoke("scenario_overlay_recording", { id })) as { ok?: boolean; recording?: unknown };
      if (reply.ok === true && reply.recording != null) return parseRecording(reply.recording);
    } catch {
      // no overlay recording: the bundled one below
    }
    return this.#bundled.recording(id);
  }

  async runAvailability(): Promise<RunAvailability> {
    let reply: { available?: boolean; reason?: string };
    try {
      reply = (await this.#invoke("scenario_run_available", {})) as typeof reply;
    } catch (e) {
      return { available: false, reason: failure(e).reason };
    }
    return reply.available === true
      ? { available: true }
      : { available: false, ...(reply.reason ? { reason: reply.reason } : {}) };
  }

  async run(id: string): Promise<RunReply> {
    try {
      return (await this.#invoke("scenario_run", { id })) as RunReply;
    } catch (e) {
      return failure(e);
    }
  }

  onRunEvent(listener: (e: RunEvent) => void): () => void {
    let stop: (() => void) | null = null;
    let closed = false;
    void this.#listen(listener).then((off) => {
      if (closed) off();
      else stop = off;
    });
    return () => {
      closed = true;
      stop?.();
      stop = null;
    };
  }

  /** The scenario read again: its entry (the overlay's result over the bundled one) and its recording. */
  async refresh(id: string): Promise<ScenarioRefresh | null> {
    const entry = (await this.catalogue()).find((e) => e.id === id);
    if (entry === undefined) return null;
    return { entry, recording: await this.recording(id) };
  }
}

/** The page's source: the Tauri one inside the application, the plain bundled one in a browser. */
export async function createScenarioSource(hasTauri: boolean): Promise<ScenarioSource> {
  if (!hasTauri) return new FetchScenarioSource();
  return TauriScenarioSource.create();
}

// The Scenarios screen (plan docs/plans/in-process/mal-ui-escenarios.md, phase 3): a search, the scenarios as blog
// entries, and a read-only viewer of a scenario's recorded run (the live page's visualiser, its replay controls, and the
// scenario's information beside it). A SCENARIO is one of the 31 ABM behaviour cases; the tab lists scenarios, never the
// tests of the application. The page is in English. Selectors are in mal-ui/docs/ui-contract.md (the Scenarios section).

import { parseRecording, Player, RecordingBackend, type Recording } from "./replay.ts";
import { mount, type App } from "./ui.ts";

/** Where a check comes from: the expectation of the scenario's spec, or a test of the ABM suite that exercises it. */
export type ScenarioCheckSource = "expectation" | "test";

/**
 * One CHECK of a scenario. The declared checks of the catalogue carry `asserts` (what the check expects); the checks of
 * a result carry `assertion`, `observed` and `expected` (what the run found), and `message` for a failure.
 */
export interface ScenarioCheck {
  source: ScenarioCheckSource;
  name: string;
  asserts?: string;
  assertion?: string;
  status?: string;
  observed?: unknown;
  expected?: unknown;
  message?: string | null;
  node_id?: string | null;
}

/** How many individuals of each kind a scenario starts with. */
export interface ScenarioSeeded { mosquitoes: number; people: number; aquatic: number }

/**
 * The status of a scenario. A scenario that reports paper values (its `targets`) is "reported": it is never passed or
 * failed, and its card shows the mismatches instead.
 */
export type ScenarioStatus = "passed" | "failed" | "not run" | "reported";

/** How the paper states a value: a point, a point with its standard error, an interval, or a range of observations. */
export type TargetStatedAs = "point" | "point_se" | "interval" | "range";

/** The paper's value of a target. `point` and `se` for point-like values; `low` and `high` for intervals and ranges. */
export interface TargetExpected {
  point: number | null;
  se: number | null;
  low: number | null;
  high: number | null;
  stated_as: TargetStatedAs;
}

/** Where a value of the paper is: the reference and the place in it (a table, a figure). */
export interface TargetSource { ref: string; locator: string }

/** A paper value the scenario reports against: declared in the catalogue, compared with the simulation after a run. */
export interface ScenarioTarget {
  id: string;
  quantity: string;
  unit: string;
  expected: TargetExpected;
  source: TargetSource;
  seeds: { first: number; count: number };
}

/** The simulated value of a target over its seeds: the mean, the spread, and the 95 % interval of the mean. */
export interface SimulatedMetrics {
  mean: number;
  sd: number | null;
  se: number | null;
  n: number;
  ci95: [number, number] | null;
  values: number[];
}

/** Where a simulated interval falls against the paper's interval. */
export type IntervalStatus = "inside" | "outside" | "overlap-only";

/** The distance of the simulation from the paper value. `relative_pct` and the interval fields are null when they do not apply. */
export interface MismatchValue {
  signed: number;
  relative_pct: number | null;
  interval_distance: number | null;
  interval_status: IntervalStatus | null;
  z: number | null;
}

/** One target of a run's result: the paper value, the simulated value and the mismatch between them. */
export interface TargetMismatch {
  target: string;
  quantity: string;
  unit: string;
  expected: TargetExpected;
  source: TargetSource;
  simulated: SimulatedMetrics;
  mismatch: MismatchValue;
}

/** One scenario of the catalogue: what its spec says about it, its declared checks, and its last result. */
export interface ScenarioEntry {
  id: string;
  title: string;
  description: string;
  setup: string;
  implies: string;
  expected: string;
  closes: string;
  today: string;
  /** false: the chain does not have the behaviour yet. The scenario is listed and greyed, and it cannot be opened or run. */
  implemented: boolean;
  executable_today: boolean;
  mode: string;
  seed: number;
  days: number;
  variant: string | null;
  variants: string[];
  seeded: ScenarioSeeded;
  paper_refs: string[];
  checks: ScenarioCheck[];
  status: ScenarioStatus;
  reason: string | null;
  /** The checks that failed in the last run (empty or absent when none did). */
  failures?: ScenarioCheck[];
  /** Every check of the last run with its own status (passed, failed, skipped, pending); absent before a run. */
  check_results?: ScenarioCheck[];
  /** The paper values the scenario reports against (empty or absent for an ordinary scenario). */
  targets?: ScenarioTarget[];
  /** The mismatches of the last run, one per target (absent before a run, and in a result written before they existed). */
  mismatches?: TargetMismatch[];
  duration_s?: number;
  has_recording?: boolean;
}

/** Whether the application can launch a scenario now, and why not when it cannot. */
export interface RunAvailability { available: boolean; reason?: string }

/** The reply of a launch: started, or refused with the reason. */
export type RunReply = { ok: true } | { ok: false; reason: string };

/** One event of a launch (the event `scenario-run`): its state, and the message of a failure. */
export interface RunEvent { id: string; state: "running" | "finished" | "failed"; message?: string }

/** A scenario read again after its run: the entry (its new result) and the recording the run wrote (null when none). */
export interface ScenarioRefresh { entry: ScenarioEntry; recording: Recording | null }

/**
 * Where the screen gets its scenarios: the catalogue, and the recording of one scenario (null when it has none).
 * The members after them are optional: a source that cannot launch a scenario (a browser page) has none of them, and
 * the screen then offers no run button.
 */
export interface ScenarioSource {
  catalogue(): Promise<ScenarioEntry[]>;
  recording(id: string): Promise<Recording | null>;
  runAvailability?(): Promise<RunAvailability>;
  run?(id: string): Promise<RunReply>;
  onRunEvent?(listener: (e: RunEvent) => void): () => void;
  refresh?(id: string): Promise<ScenarioRefresh | null>;
}

// ---------------------------------------------------------------------------------------------
// The search (pure)

/**
 * The scenarios the search lists. Case-insensitive. A query that equals an id (ignoring case) lists that scenario only;
 * otherwise every whitespace-separated word of the query must be part of the id, the title or the description.
 * An empty query lists every scenario.
 */
export function filterScenarios(entries: readonly ScenarioEntry[], query: string): ScenarioEntry[] {
  const q = query.trim().toLowerCase();
  if (q === "") return [...entries];
  const exact = entries.filter((e) => e.id.toLowerCase() === q);
  if (exact.length > 0) return exact;
  const words = q.split(/\s+/);
  return entries.filter((e) => {
    const haystack = `${e.id} ${e.title} ${e.description}`.toLowerCase();
    return words.every((w) => haystack.includes(w));
  });
}

// ---------------------------------------------------------------------------------------------
// The paper values (pure)

/** A number as the screen shows it: at most two decimals, no trailing zeros. A missing value is "n/a". */
export function fmtNum(v: number | null | undefined): string {
  return v === null || v === undefined ? "n/a" : String(Number(v.toFixed(2)));
}

/** A signed number, the sign in text: "+1.2" or "-3.6". */
export function fmtSigned(v: number): string {
  return `${v > 0 ? "+" : ""}${fmtNum(v)}`;
}

/** Whether the scenario reports paper values (it declares targets, or its status is "reported") rather than checks. */
export function isReportScenario(e: ScenarioEntry): boolean {
  return (e.targets?.length ?? 0) > 0 || e.status === "reported";
}

/** The status word of a scenario's badge: "reported" for a report scenario, else its status. */
export function badgeText(e: ScenarioEntry): string {
  return isReportScenario(e) ? "reported" : e.status;
}

/** The paper value as text: "61.8", "61.8, SE 10.5", "interval 40 to 80", "range 3 to 9". */
export function expectedText(x: TargetExpected): string {
  if (x.stated_as === "interval" || x.stated_as === "range") return `${x.stated_as} ${fmtNum(x.low)} to ${fmtNum(x.high)}`;
  if (x.stated_as === "point_se" && x.se !== null) return `${fmtNum(x.point)}, SE ${fmtNum(x.se)}`;
  return fmtNum(x.point);
}

/** The paper value of a card line: the point, or the interval or range when the paper gives no point ("interval 40 to 80"). */
export function expectedShort(x: TargetExpected): string {
  return x.point !== null ? fmtNum(x.point) : expectedText(x);
}

/** A target before its run: its declared expectation and the paper it comes from. Carries no verdict. */
export function expectationLine(t: ScenarioTarget): string {
  return `${t.quantity}: Expected ${expectedShort(t.expected)} (${t.source.ref})`;
}

/** The mismatch as text: the signed value, the relative one when there is one, and the interval verdict when there is one. */
export function verdictText(v: MismatchValue): string {
  const rel = v.relative_pct === null ? "" : ` (${fmtSigned(v.relative_pct)} %)`;
  const interval = v.interval_status === null ? "" : `, ${v.interval_status}`;
  return `${fmtSigned(v.signed)}${rel}${interval}`;
}

/** A target after its run: the expectation, the simulated mean, and the mismatch with its sign and its verdict in text. */
export function mismatchLine(m: TargetMismatch): string {
  return `${m.quantity}: expected ${expectedShort(m.expected)}, simulated ${fmtNum(m.simulated.mean)}, mismatch ${verdictText(m.mismatch)}`;
}

/**
 * The lines of a report scenario's card, one per target: the mismatch of the target when the last run has one, else its
 * expectation (before a run, or for a result written before the mismatches). A mismatch without a target is listed last.
 */
export function reportLines(e: ScenarioEntry): string[] {
  const targets = e.targets ?? [];
  const mismatches = e.mismatches ?? [];
  const lines = targets.map((t) => {
    const m = mismatches.find((x) => x.target === t.id);
    return m ? mismatchLine(m) : expectationLine(t);
  });
  for (const m of mismatches) {
    if (!targets.some((t) => t.id === m.target)) lines.push(mismatchLine(m));
  }
  return lines;
}

// ---------------------------------------------------------------------------------------------
// Sources

/** The scenarios held in memory (tests, and a page that is given its scenarios). */
export class StaticScenarioSource implements ScenarioSource {
  readonly #entries: ScenarioEntry[];
  readonly #recordings: Map<string, Recording>;

  constructor(entries: ScenarioEntry[], recordings: Recording[] = []) {
    this.#entries = entries;
    this.#recordings = new Map(recordings.map((r) => [r.id, r]));
  }

  async catalogue(): Promise<ScenarioEntry[]> {
    return [...this.#entries];
  }

  async recording(id: string): Promise<Recording | null> {
    return this.#recordings.get(id) ?? null;
  }
}

function isRecord(v: unknown): v is Record<string, unknown> {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}

/**
 * The scenarios of the built page: `scenarios/catalogue.json` (a list, or an object with a `scenarios` list) and
 * `scenarios/recordings/<id>.recording.json`, both relative to the page. A recording that does not exist is null.
 */
export class FetchScenarioSource implements ScenarioSource {
  async catalogue(): Promise<ScenarioEntry[]> {
    const res = await fetch("scenarios/catalogue.json");
    if (!res.ok) throw new Error(`scenarios/catalogue.json: HTTP ${res.status}`);
    const json: unknown = await res.json();
    const list = Array.isArray(json) ? json : isRecord(json) && Array.isArray(json["scenarios"]) ? json["scenarios"] : null;
    if (list === null) throw new Error("the catalogue must be a list of scenarios");
    for (const [i, e] of list.entries()) {
      if (!isRecord(e) || typeof e["id"] !== "string") throw new Error(`catalogue entry ${i} needs a string id`);
    }
    return list as ScenarioEntry[];
  }

  async recording(id: string): Promise<Recording | null> {
    const res = await fetch(`scenarios/recordings/${encodeURIComponent(id)}.recording.json`);
    if (res.status === 404) return null;
    if (!res.ok) throw new Error(`recording ${id}: HTTP ${res.status}`);
    return parseRecording(await res.json());
  }
}

// ---------------------------------------------------------------------------------------------
// The screen

export interface ScenarioScreenOptions {
  /** Milliseconds per step while the replay plays (default 400); 0 means manual steps only (tests). */
  intervalMs?: number;
}

export interface ScenarioScreen {
  /** Resolves when the catalogue and the last opening are on the page. */
  settled(): Promise<void>;
  /** The player of the open recording, or null when no recording is open. */
  player(): Player | null;
  destroy(): void;
}

type Attrs = Record<string, string>;

function el<K extends keyof HTMLElementTagNameMap>(doc: Document, tag: K, attrs: Attrs = {}, text?: string): HTMLElementTagNameMap[K] {
  const node = doc.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  if (text !== undefined) node.textContent = text;
  return node;
}

/** An alert carries role="alert" only while it is shown: this screen is always mounted (its tab hidden), and a hidden
 * role="alert" would be read as the page's alert by whoever looks for the first one (the driver, a screen reader). */
function setAlertShown(node: Element, shown: boolean): void {
  setHidden(node, !shown);
  if (shown) node.setAttribute("role", "alert");
  else node.removeAttribute("role");
}

/** Shows or hides an element with the `hidden` attribute. */
function setHidden(node: Element, hidden: boolean): void {
  if (hidden) node.setAttribute("hidden", "");
  else node.removeAttribute("hidden");
}

/** Enables or disables a control (the `disabled` attribute, as the live page's controls). */
function setDisabled(node: Element, disabled: boolean): void {
  if (disabled) node.setAttribute("disabled", "");
  else node.removeAttribute("disabled");
}

/** A check's value as text: JSON (`"text"`, `2`, `null`, `[1,2]`). */
function formatValue(v: unknown): string {
  return JSON.stringify(v) ?? String(v);
}

/** "1 failed check", "2 failed checks". */
function failedNote(n: number): string {
  return `${n} failed ${n === 1 ? "check" : "checks"}`;
}

interface OpenRun {
  backend: RecordingBackend;
  app: App;
  off: () => void;
}

/** Builds the screen inside `root`: the list (with its search) and the viewer of one scenario at a time. */
export function mountScenariosScreen(
  doc: Document,
  root: HTMLElement,
  source: ScenarioSource,
  options: ScenarioScreenOptions = {},
): ScenarioScreen {
  const intervalMs = options.intervalMs ?? 400;
  let entries: ScenarioEntry[] = [];
  let pending: Promise<void> = Promise.resolve();
  const track = (p: Promise<void>): void => {
    pending = pending.then(() => p, () => p);
  };
  /** Counts the openings: an opening that is overtaken (the list, or another scenario) does not show its page. */
  let openings = 0;
  let run: OpenRun | null = null;

  // --- the list: a search and the scenarios as blog entries ----------------------------------------
  const listPane = el(doc, "section", { "aria-label": "scenario list" });
  const search = el(doc, "input", { type: "search", "aria-label": "search scenarios", placeholder: "id, title or description" });
  const none = el(doc, "p", { role: "status", hidden: "" }, "No scenario matches");
  const loadError = el(doc, "p", { hidden: "" });
  const list = el(doc, "div", { class: "scenario-list" });
  listPane.append(search, none, loadError, list);

  // --- the viewer: the back button, the run button, the replay controls, the page, and the scenario's information ----
  const viewPane = el(doc, "section", { "aria-label": "scenario viewer", hidden: "" });
  const back = el(doc, "button", { type: "button", "aria-label": "back to list" }, "Back to list");
  const runButton = el(doc, "button", { type: "button", "aria-label": "run scenario", hidden: "" }, "Run scenario");
  const runStatus = el(doc, "p", { class: "run-status", "aria-label": "run status", "aria-live": "polite", hidden: "" }, "Running…");
  const runNote = el(doc, "p", { class: "run-note", "aria-label": "run unavailable", hidden: "" });
  const noRecording = el(doc, "p", { class: "empty", hidden: "" }, "This scenario has no recording yet");
  const runHint = el(doc, "p", { class: "empty", hidden: "" }, "Press Run scenario to run it");
  const playButton = el(doc, "button", { type: "button", "aria-label": "play" }, "Play");
  const pauseButton = el(doc, "button", { type: "button", "aria-label": "pause playback" }, "Pause");
  const backStep = el(doc, "button", { type: "button", "aria-label": "step back" }, "Step back");
  const forwardStep = el(doc, "button", { type: "button", "aria-label": "step forward" }, "Step forward");
  const stepIndicator = el(doc, "span", { class: "step-indicator", "aria-live": "polite" });
  const replay = el(doc, "div", { role: "group", "aria-label": "replay controls", class: "replay-controls", hidden: "" });
  replay.append(backStep, playButton, pauseButton, forwardStep, stepIndicator);
  const viewerRoot = el(doc, "div", { class: "viewer-app" });
  const viewerMain = el(doc, "div", { class: "viewer-main" });
  // the controls sit in one bar above the viewer: back to the list, run, and the replay's own controls
  const viewerBar = el(doc, "div", { class: "viewer-bar" });
  viewerBar.append(back, runButton, runStatus, replay);
  // the mismatches of the last run sit below the recording: the comparison with the paper, one section per target
  const mismatchSection = el(doc, "section", { "aria-label": "mismatch", hidden: "" });
  const mismatchList = el(doc, "ul", { class: "mismatch-list" });
  mismatchSection.append(el(doc, "h3", {}, "Mismatch with the paper"), mismatchList);
  viewerMain.append(viewerBar, runNote, noRecording, runHint, viewerRoot, mismatchSection);

  /** A labelled section of the information: its heading and its text. */
  const textSection = (heading: string, ariaLabel: string): { section: HTMLElement; body: HTMLElement } => {
    const section = el(doc, "section", { "aria-label": ariaLabel });
    const body = el(doc, "p", {});
    section.append(el(doc, "h3", {}, heading), body);
    return { section, body };
  };

  const info = el(doc, "aside", { "aria-label": "scenario info", class: "scenario-info" });
  const infoId = el(doc, "p", { class: "scenario-id" });
  const infoTitle = el(doc, "h2", {});
  const purpose = textSection("Purpose", "purpose");
  const setup = textSection("Setup", "setup");
  const implies = textSection("What a pass or a fail implies", "implies");
  const expected = textSection("Expected", "expected");
  const today = textSection("What the system does today", "today");
  const closes = textSection("Closes", "closes");

  const papersSection = el(doc, "section", { "aria-label": "paper references", hidden: "" });
  const papersList = el(doc, "ul", { class: "paper-refs" });
  papersSection.append(el(doc, "h3", {}, "Paper references"), papersList);

  const seededSection = el(doc, "section", { "aria-label": "seeded" });
  const seededFields = el(doc, "dl", { class: "seeded-fields" });
  const seededValues = new Map<string, HTMLElement>();
  for (const [key, label] of [
    ["mosquitoes", "Mosquitoes"], ["people", "People"], ["aquatic", "Aquatic"],
    ["mode", "Mode"], ["seed", "Seed"], ["days", "Days"],
  ] as const) {
    const value = el(doc, "dd", { "data-field": key });
    seededFields.append(el(doc, "dt", {}, label), value);
    seededValues.set(key, value);
  }
  const variantNote = el(doc, "p", { "data-variant": "", hidden: "" });
  seededSection.append(el(doc, "h3", {}, "Seeded"), seededFields, variantNote);

  const checksSection = el(doc, "section", { "aria-label": "checks" });
  const checksList = el(doc, "ul", { class: "checks" });
  checksSection.append(el(doc, "h3", {}, "Checks"), checksList);

  const resultSection = el(doc, "section", { "aria-label": "result" });
  const infoResult = el(doc, "p", { "aria-label": "scenario result" });
  const infoReason = el(doc, "p", { "aria-label": "scenario reason" });
  resultSection.append(el(doc, "h3", {}, "Result"), infoResult, infoReason);

  const failuresSection = el(doc, "section", { "aria-label": "failed checks", hidden: "" });
  const failuresList = el(doc, "ul", { class: "checks failed" });
  failuresSection.append(el(doc, "h3", {}, "Failed checks"), failuresList);

  info.append(
    infoId, infoTitle, purpose.section, setup.section, implies.section, expected.section, today.section, closes.section,
    papersSection, seededSection, checksSection, resultSection, failuresSection,
  );
  const viewerLayout = el(doc, "div", { class: "viewer-layout" });
  viewerLayout.append(viewerMain, info);
  viewPane.append(viewerLayout);

  // A failed launch or run: the message, above the list and the viewer (both panes show it).
  const runAlert = el(doc, "p", { "aria-label": "run failed", hidden: "" });

  root.replaceChildren(listPane, runAlert, viewPane);

  // --- the runs: the scenarios launched or running now, the launch availability ------------------------
  /** The scenarios a run is in progress for (launched by this screen, or announced by the source). */
  const running = new Set<string>();
  /** The scenario the viewer shows, or null when the list is shown. */
  let viewing: string | null = null;
  /** True while the viewer shows a scenario that has no recording (the run hint is then offered with the run button). */
  let viewingWithoutRecording = false;
  /** What the source says about launching; null until it has answered. */
  let availability: RunAvailability | null = null;

  const showRunAlert = (message: string): void => {
    runAlert.textContent = message;
    setAlertShown(runAlert, true);
  };
  const hideRunAlert = (): void => {
    runAlert.textContent = "";
    setAlertShown(runAlert, false);
  };

  // --- the list --------------------------------------------------------------------------------------
  /** An entry of a scenario that is not implemented: greyed, its title is not a control, and it says so. */
  const isUnimplemented = (entry: ScenarioEntry): boolean => entry.implemented === false;

  const entryNode = (entry: ScenarioEntry): HTMLElement => {
    const unimplemented = isUnimplemented(entry);
    const article = el(doc, "article", { "aria-label": "scenario", "data-id": entry.id });
    const heading = el(doc, "h3", {});
    if (unimplemented) {
      article.setAttribute("aria-disabled", "true");
      heading.textContent = entry.title;
    } else {
      const open = el(doc, "button", { type: "button", "data-open": "" }, entry.title);
      open.addEventListener("click", () => track(openScenario(entry)));
      heading.append(open);
    }
    const meta = el(doc, "p", { class: "scenario-meta" });
    const runningMark = el(doc, "span", { class: "running-mark", "data-running": "" }, "running");
    setHidden(runningMark, !running.has(entry.id));
    meta.append(el(doc, "span", { class: "scenario-id" }, entry.id));
    if (unimplemented) {
      meta.append(el(doc, "span", { class: "badge badge-unimplemented", "data-implemented": "false" }, "Not implemented"));
    }
    meta.append(
      el(doc, "span", { class: "badge", "data-status": entry.status }, badgeText(entry)),
      runningMark,
    );
    article.append(heading, el(doc, "p", { class: "scenario-description" }, entry.description), meta);
    if (isReportScenario(entry)) {
      // a report scenario shows its paper values (before a run) or its mismatches (after it), never a pass or a fail
      const lines = el(doc, "ul", { class: "target-lines" });
      lines.append(...reportLines(entry).map((text) => el(doc, "li", {}, text)));
      article.append(lines);
      return article;
    }
    const failed = entry.failures?.length ?? 0;
    if (entry.status === "failed" && failed > 0) {
      article.append(el(doc, "p", { class: "scenario-failures" }, failedNote(failed)));
    }
    return article;
  };

  const renderList = (): void => {
    const matches = filterScenarios(entries, search.value);
    list.replaceChildren(...matches.map(entryNode));
    setHidden(none, matches.length > 0);
  };
  search.addEventListener("input", renderList);

  // --- the viewer -----------------------------------------------------------------------------------
  /**
   * The run button and its notes, for the scenario the viewer shows. The button is shown whenever the source can run
   * scenarios; it is disabled when the application cannot run one (no development workspace, or not yet known) and
   * while any run is in progress (only one run at a time). The progress shows when the viewed scenario is the one running.
   */
  const renderRun = (): void => {
    const canRun = source.run !== undefined;
    const available = availability?.available === true;
    const anyRunning = running.size > 0;
    const viewedRunning = viewing !== null && running.has(viewing);
    setHidden(runButton, !canRun);
    setDisabled(runButton, !available || anyRunning);
    setHidden(runStatus, !viewedRunning);
    const unavailable = canRun && availability !== null && !availability.available;
    setHidden(runNote, !unavailable);
    runNote.textContent = unavailable
      ? `Running a scenario needs the development workspace${availability?.reason ? ` (${availability.reason})` : ""}`
      : "";
    setHidden(runHint, !(viewingWithoutRecording && canRun && available));
  };

  const renderReplay = (): void => {
    if (run === null) return;
    const p = run.backend.player;
    setDisabled(playButton, p.playing || !p.canPlay());
    setDisabled(pauseButton, !p.playing);
    setDisabled(backStep, !p.canStepBack());
    setDisabled(forwardStep, !p.canStepForward());
    stepIndicator.textContent = `step ${p.index + 1} of ${p.length}`;
  };

  /** The scenario's information in the sidebar: its description, spec, declared checks, result and failed checks. */
  /** The status word of one check: its own result in the last run, else "not run" (pending and unknown count as not run). */
  const checkStatus = (entry: ScenarioEntry, c: ScenarioCheck): "passed" | "failed" | "skipped" | "not run" => {
    const same = (r: ScenarioCheck): boolean => r.source === c.source && r.name === c.name;
    const found = entry.check_results?.find(same) ?? entry.failures?.find(same);
    const status = found?.status ?? (entry.failures?.some(same) ? "failed" : undefined);
    return status === "passed" || status === "failed" || status === "skipped" ? status : "not run";
  };

  const checkItem = (entry: ScenarioEntry, c: ScenarioCheck): HTMLElement => {
    const status = checkStatus(entry, c);
    const item = el(doc, "li", { "data-source": c.source, "data-status": status });
    item.append(el(doc, "span", { class: "source-badge", "data-source": c.source }, c.source), el(doc, "strong", { class: "check-name" }, c.name),
      el(doc, "span", { class: "check-status", "data-status": status }, status));
    if (c.asserts) item.append(el(doc, "p", { class: "check-asserts" }, c.asserts));
    return item;
  };

  const failureItem = (c: ScenarioCheck): HTMLElement => {
    const item = el(doc, "li", { "data-source": c.source });
    item.append(el(doc, "span", { class: "source-badge", "data-source": c.source }, c.source), el(doc, "strong", { class: "check-name" }, c.name));
    if (c.assertion) item.append(el(doc, "p", { class: "check-assertion" }, c.assertion));
    const values = el(doc, "dl", { class: "check-values" });
    if (c.observed !== undefined) {
      values.append(el(doc, "dt", {}, "observed"), el(doc, "dd", { "data-observed": "" }, formatValue(c.observed)));
    }
    if (c.expected !== undefined) {
      values.append(el(doc, "dt", {}, "expected"), el(doc, "dd", { "data-expected": "" }, formatValue(c.expected)));
    }
    if (values.children.length > 0) item.append(values);
    if (c.message) item.append(el(doc, "p", { class: "check-message" }, c.message));
    return item;
  };

  /** An SVG element of the page's document. */
  const svgNode = (tag: string, attrs: Attrs): SVGElement => {
    const node = doc.createElementNS("http://www.w3.org/2000/svg", tag) as SVGElement;
    for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
    return node;
  };

  /**
   * The mismatch on a diverging axis, centred on the paper's point (zero; the middle of its interval when it has no point).
   * The band is the paper's uncertainty (SE either side of zero, or its interval), the whisker the simulated 95 % interval
   * and the dot its mean. Colour is secondary: the band is dashed, the whisker has caps, the dot is filled.
   */
  const mismatchPlot = (m: TargetMismatch): SVGElement => {
    const x = m.expected;
    const hasInterval = x.stated_as === "interval" || x.stated_as === "range";
    const zero = x.point ?? (x.low !== null && x.high !== null ? (x.low + x.high) / 2 : 0);
    const band: [number, number] | null = hasInterval
      ? (x.low !== null && x.high !== null ? [x.low - zero, x.high - zero] : null)
      : (x.se !== null ? [-x.se, x.se] : null);
    const ci: [number, number] | null = m.simulated.ci95 ? [m.simulated.ci95[0] - zero, m.simulated.ci95[1] - zero] : null;
    const mean = m.simulated.mean - zero;
    const values = [0, mean, ...(band ?? []), ...(ci ?? [])];
    let lo = Math.min(...values);
    let hi = Math.max(...values);
    if (hi - lo < 1e-9) { lo -= 1; hi += 1; }
    const pad = (hi - lo) * 0.08;
    lo -= pad;
    hi += pad;
    const W = 240;
    const H = 56;
    const M = 10;
    const sx = (v: number): string => (M + ((v - lo) / (hi - lo)) * (W - 2 * M)).toFixed(1);
    const mid = H / 2;
    const svg = svgNode("svg", {
      class: "mismatch-plot", viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": mismatchLine(m), focusable: "false",
    });
    svg.append(svgNode("line", { class: "plot-zero", x1: sx(0), y1: "4", x2: sx(0), y2: String(H - 4) }));
    if (band !== null) {
      const [b0, b1] = band;
      svg.append(svgNode("rect", {
        class: "plot-expected", x: sx(b0), y: "14", width: String(Math.max(Number(sx(b1)) - Number(sx(b0)), 1).toFixed(1)),
        height: String(H - 28),
      }));
    }
    if (ci !== null) {
      const [c0, c1] = ci;
      svg.append(
        svgNode("line", { class: "plot-ci", x1: sx(c0), y1: String(mid), x2: sx(c1), y2: String(mid) }),
        svgNode("line", { class: "plot-ci", x1: sx(c0), y1: String(mid - 6), x2: sx(c0), y2: String(mid + 6) }),
        svgNode("line", { class: "plot-ci", x1: sx(c1), y1: String(mid - 6), x2: sx(c1), y2: String(mid + 6) }),
      );
    }
    svg.append(svgNode("circle", { class: "plot-mean", cx: sx(mean), cy: String(mid), r: "4" }));
    return svg;
  };

  /** One target of the run: its paper value and source, the simulated value with its interval and seeds, the mismatch, and the plot. */
  const mismatchItem = (m: TargetMismatch): HTMLElement => {
    const item = el(doc, "li", { "data-target": m.target });
    const unit = m.unit ? ` (${m.unit})` : "";
    item.append(el(doc, "p", { class: "target-quantity" }, `${m.quantity}${unit}`));
    const ci = m.simulated.ci95 === null
      ? "no 95 % CI"
      : `95 % CI ${fmtNum(m.simulated.ci95[0])} to ${fmtNum(m.simulated.ci95[1])}`;
    const seeds = `${m.simulated.n} ${m.simulated.n === 1 ? "seed" : "seeds"}`;
    const values = el(doc, "dl", { class: "target-values" });
    const rows: Array<[string, string, string]> = [
      ["expected", `${expectedText(m.expected)}, ${m.source.ref}, ${m.source.locator}`, "data-expected"],
      ["simulated", `${fmtNum(m.simulated.mean)}, ${ci}, ${seeds}`, "data-simulated"],
      ["mismatch", verdictText(m.mismatch), "data-mismatch"],
    ];
    for (const [label, text, attr] of rows) values.append(el(doc, "dt", {}, label), el(doc, "dd", { [attr]: "" }, text));
    item.append(values, mismatchPlot(m));
    return item;
  };

  const fillInfo = (entry: ScenarioEntry): void => {
    infoId.textContent = entry.id;
    infoTitle.textContent = entry.title;
    purpose.body.textContent = entry.description;
    setup.body.textContent = entry.setup;
    implies.body.textContent = entry.implies;
    expected.body.textContent = entry.expected;
    today.body.textContent = entry.today;
    closes.body.textContent = entry.closes;
    papersList.replaceChildren(...entry.paper_refs.map((ref) => el(doc, "li", {}, ref)));
    setHidden(papersSection, entry.paper_refs.length === 0);

    const seeded: Record<string, string> = {
      mosquitoes: String(entry.seeded.mosquitoes), people: String(entry.seeded.people),
      aquatic: String(entry.seeded.aquatic),
      mode: entry.mode, seed: String(entry.seed), days: String(entry.days),
    };
    for (const [key, text] of Object.entries(seeded)) seededValues.get(key)?.replaceChildren(text);
    setHidden(variantNote, entry.variant === null);
    variantNote.textContent = entry.variant === null ? "" : `Variant shown: ${entry.variant}`;

    checksList.replaceChildren(...entry.checks.map((c) => checkItem(entry, c)));

    infoResult.textContent = badgeText(entry);
    infoResult.setAttribute("data-status", entry.status);
    infoReason.textContent = entry.reason ?? "";
    setHidden(infoReason, !entry.reason);

    const failures = entry.failures ?? [];
    failuresList.replaceChildren(...failures.map(failureItem));
    setHidden(failuresSection, failures.length === 0);

    const mismatches = entry.mismatches ?? [];
    mismatchList.replaceChildren(...mismatches.map(mismatchItem));
    setHidden(mismatchSection, mismatches.length === 0);
  };

  /** Takes the open page and its backend down. */
  const closeRun = (): void => {
    if (run !== null) {
      run.off();
      run.app.destroy();
      void run.backend.close();
      run = null;
    }
    viewerRoot.replaceChildren();
  };

  /** Opens the viewer on a scenario, at its first step. `known` is the recording already read (after a run). */
  /** Asks the source again whether a run can start: the workspace may have been chosen on the Data screen since the last time. */
  async function checkAvailability(): Promise<void> {
    try {
      availability = (await source.runAvailability?.()) ?? null;
    } catch (e) {
      availability = { available: false, reason: (e as Error).message };
    }
    renderRun();
  }

  const openScenario = async (entry: ScenarioEntry, known?: { recording: Recording | null }): Promise<void> => {
    if (isUnimplemented(entry)) return;      // listed and greyed; nothing to open or run
    const opening = ++openings;
    if (source.runAvailability !== undefined && running.size === 0) track(checkAvailability());
    closeRun();
    viewing = entry.id;
    viewingWithoutRecording = false;
    fillInfo(entry);
    renderRun();
    setHidden(listPane, true);
    setHidden(viewPane, false);
    setHidden(noRecording, true);
    setHidden(replay, true);
    let recording: Recording | null;
    try {
      if (known) recording = known.recording;
      else recording = entry.has_recording === false ? null : await source.recording(entry.id);
    } catch (e) {
      if (opening !== openings) return;
      noRecording.textContent = `The recording could not be loaded: ${(e as Error).message}`;
      setHidden(noRecording, false);
      viewingWithoutRecording = true;   // an old or unreadable recording is replaced by running the scenario again
      renderRun();
      return;
    }
    if (opening !== openings) return;
    if (recording === null) {
      noRecording.textContent = "This scenario has no recording yet";
      setHidden(noRecording, false);
      viewingWithoutRecording = true;
      renderRun();
      return;
    }
    if (recording.frames.length === 0) {
      // a run that stopped before it recorded a frame (V22): the run's result is in the sidebar, there is nothing to play
      noRecording.textContent = "The run recorded no frames";
      setHidden(noRecording, false);
      renderRun();
      return;
    }
    const backend = new RecordingBackend(recording, { intervalMs });
    const app = mount(doc, viewerRoot, backend, { readOnly: true });
    const off = backend.player.onChange(renderReplay);
    run = { backend, app, off };
    setHidden(replay, false);
    renderReplay();
    await app.settled();
  };

  const showList = (): void => {
    openings++;
    closeRun();
    viewing = null;
    viewingWithoutRecording = false;
    renderRun();
    setHidden(viewPane, true);
    setHidden(listPane, false);
    renderList();
  };
  back.addEventListener("click", showList);

  playButton.addEventListener("click", () => run?.backend.play());
  pauseButton.addEventListener("click", () => run?.backend.pausePlayback());
  backStep.addEventListener("click", () => run?.backend.stepBack());
  forwardStep.addEventListener("click", () => run?.backend.stepForward());

  // --- the runs ----------------------------------------------------------------------------------------
  const refreshViews = (): void => {
    renderList();
    renderRun();
  };

  /** Reads the scenario again after its run: the list and, when the viewer shows it, the viewer at its first step. */
  const adoptResult = async (id: string): Promise<void> => {
    if (source.refresh === undefined) return;
    let next: ScenarioRefresh | null;
    try {
      next = await source.refresh(id);
    } catch (e) {
      showRunAlert(`The result could not be read: ${(e as Error).message}`);
      return;
    }
    if (next === null) {
      showRunAlert("The result could not be read");
      return;
    }
    const fresh = next;
    entries = entries.some((e) => e.id === id)
      ? entries.map((e) => (e.id === id ? fresh.entry : e))
      : [...entries, fresh.entry];
    if (viewing === id) await openScenario(fresh.entry, { recording: fresh.recording });
  };

  const onRunEvent = async (e: RunEvent): Promise<void> => {
    if (e.state === "running") {
      running.add(e.id);
      refreshViews();
      return;
    }
    if (e.state === "failed") {
      running.delete(e.id);
      showRunAlert(e.message ?? "The run failed");
      refreshViews();
      return;
    }
    // finished: the run's result replaces the bundled one; the mark goes once the new result is on the page
    try {
      await adoptResult(e.id);
    } finally {
      running.delete(e.id);
      refreshViews();
    }
  };

  runButton.addEventListener("click", () => {
    const id = viewing;
    if (id === null || source.run === undefined || availability?.available !== true || running.size > 0) return;
    running.add(id);
    hideRunAlert();
    refreshViews();
    track((async () => {
      let reply: RunReply;
      try {
        reply = (await source.run?.(id)) ?? { ok: false, reason: "the scenario could not be launched" };
      } catch (e) {
        reply = { ok: false, reason: (e as Error).message };
      }
      if (!reply.ok) {
        running.delete(id);
        showRunAlert(reply.reason);
        refreshViews();
      }
    })());
  });

  // --- the catalogue -----------------------------------------------------------------------------------
  track((async () => {
    try {
      entries = await source.catalogue();
      renderList();
    } catch (e) {
      loadError.textContent = `The scenarios could not be loaded: ${(e as Error).message}`;
      setAlertShown(loadError, true);
    }
  })());

  // --- the launch availability (only a source that can run scenarios is asked) ----------------------------
  if (source.runAvailability !== undefined) track(checkAvailability());

  const stopListening = source.onRunEvent?.((e) => track(onRunEvent(e)));

  return {
    settled: async () => {
      let p: Promise<void>;
      do {
        p = pending;
        await p;
        if (run !== null) await run.app.settled();
      } while (p !== pending);
    },
    player: () => run?.backend.player ?? null,
    destroy: () => {
      openings++;
      stopListening?.();
      closeRun();
      viewing = null;
      root.replaceChildren();
    },
  };
}

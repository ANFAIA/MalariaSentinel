// The Scenarios screen (plan docs/plans/in-process/mal-ui-escenarios.md, phase 3): a search, the scenarios as blog entries,
// and a read-only viewer of a scenario's recorded run (the live page's visualiser, its replay controls, and the test's
// information beside it). The page is in English. Selectors are in mal-ui/docs/ui-contract.md (the Scenarios section).

import { parseRecording, Player, RecordingBackend, type Recording } from "./replay.ts";
import { mount, type App } from "./ui.ts";

/** One step of a scenario's text: its keyword (Given, When, Then, And, But) and the rest of its line. */
export interface ScenarioStep { kind: string; text: string }

/** One scenario of the catalogue: what its test says about itself, and its last result. */
export interface ScenarioEntry {
  id: string;
  title: string;
  description: string;
  text: string;
  steps: ScenarioStep[];
  status: "passed" | "failed" | "not run";
  reason: string | null;
  level: string;
  has_recording?: boolean;
}

/** Where the screen gets its scenarios: the catalogue, and the recording of one scenario (null when it has none). */
export interface ScenarioSource {
  catalogue(): Promise<ScenarioEntry[]>;
  recording(id: string): Promise<Recording | null>;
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
 * `scenarios/recordings/<id>.json`, both relative to the page. A recording that does not exist is null.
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
    const res = await fetch(`scenarios/recordings/${encodeURIComponent(id)}.json`);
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
  const loadError = el(doc, "p", { role: "alert", hidden: "" });
  const list = el(doc, "div", { class: "scenario-list" });
  listPane.append(search, none, loadError, list);

  // --- the viewer: the back button, the replay controls, the page, and the test's information -------
  const viewPane = el(doc, "section", { "aria-label": "scenario viewer", hidden: "" });
  const back = el(doc, "button", { type: "button", "aria-label": "back to list" }, "Back to list");
  const noRecording = el(doc, "p", { class: "empty", hidden: "" }, "This scenario has no recording");
  const playButton = el(doc, "button", { type: "button", "aria-label": "play" }, "Play");
  const pauseButton = el(doc, "button", { type: "button", "aria-label": "pause playback" }, "Pause");
  const backStep = el(doc, "button", { type: "button", "aria-label": "step back" }, "Step back");
  const forwardStep = el(doc, "button", { type: "button", "aria-label": "step forward" }, "Step forward");
  const stepIndicator = el(doc, "span", { class: "step-indicator", "aria-live": "polite" });
  const replay = el(doc, "div", { role: "group", "aria-label": "replay controls", class: "replay-controls", hidden: "" });
  replay.append(backStep, playButton, pauseButton, forwardStep, stepIndicator);
  const viewerRoot = el(doc, "div", { class: "viewer-app" });
  const viewerMain = el(doc, "div", { class: "viewer-main" });
  viewerMain.append(back, noRecording, replay, viewerRoot);

  const info = el(doc, "aside", { "aria-label": "test info", class: "test-info" });
  const infoId = el(doc, "p", { class: "test-id" });
  const infoTitle = el(doc, "h2", {});
  const infoText = el(doc, "pre", { class: "test-text" });
  const infoSteps = el(doc, "ol", { "aria-label": "steps" });
  const infoResult = el(doc, "p", { "aria-label": "test result" });
  const infoReason = el(doc, "p", { "aria-label": "test reason" });
  info.append(infoId, infoTitle, infoText, infoSteps, infoResult, infoReason);
  const viewerLayout = el(doc, "div", { class: "viewer-layout" });
  viewerLayout.append(viewerMain, info);
  viewPane.append(viewerLayout);

  root.replaceChildren(listPane, viewPane);

  // --- the list --------------------------------------------------------------------------------------
  const entryNode = (entry: ScenarioEntry): HTMLElement => {
    const article = el(doc, "article", { "aria-label": "scenario", "data-id": entry.id });
    const heading = el(doc, "h3", {});
    const open = el(doc, "button", { type: "button", "data-open": "" }, entry.title);
    open.addEventListener("click", () => track(openScenario(entry)));
    heading.append(open);
    const meta = el(doc, "p", { class: "scenario-meta" });
    meta.append(el(doc, "span", { class: "scenario-id" }, entry.id), el(doc, "span", { class: "badge", "data-status": entry.status }, entry.status));
    article.append(heading, el(doc, "p", { class: "scenario-description" }, entry.description), meta);
    return article;
  };

  const renderList = (): void => {
    const matches = filterScenarios(entries, search.value);
    list.replaceChildren(...matches.map(entryNode));
    setHidden(none, matches.length > 0);
  };
  search.addEventListener("input", renderList);

  // --- the viewer -----------------------------------------------------------------------------------
  const renderReplay = (): void => {
    if (run === null) return;
    const p = run.backend.player;
    setDisabled(playButton, p.playing || !p.canPlay());
    setDisabled(pauseButton, !p.playing);
    setDisabled(backStep, !p.canStepBack());
    setDisabled(forwardStep, !p.canStepForward());
    stepIndicator.textContent = `step ${p.index + 1} of ${p.length}`;
  };

  const fillInfo = (entry: ScenarioEntry): void => {
    infoId.textContent = entry.id;
    infoTitle.textContent = entry.title;
    infoText.textContent = entry.text;
    infoSteps.replaceChildren(...entry.steps.map((s) => {
      const item = el(doc, "li", { "data-kind": s.kind });
      item.append(el(doc, "strong", {}, s.kind), doc.createTextNode(` ${s.text}`));
      return item;
    }));
    infoResult.textContent = entry.status;
    infoResult.setAttribute("data-status", entry.status);
    infoReason.textContent = entry.reason ?? "";
    setHidden(infoReason, !entry.reason);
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

  const openScenario = async (entry: ScenarioEntry): Promise<void> => {
    const opening = ++openings;
    closeRun();
    fillInfo(entry);
    setHidden(listPane, true);
    setHidden(viewPane, false);
    setHidden(noRecording, true);
    setHidden(replay, true);
    let recording: Recording | null;
    try {
      recording = entry.has_recording === false ? null : await source.recording(entry.id);
    } catch (e) {
      if (opening !== openings) return;
      noRecording.textContent = `The recording could not be loaded: ${(e as Error).message}`;
      setHidden(noRecording, false);
      return;
    }
    if (opening !== openings) return;
    if (recording === null) {
      noRecording.textContent = "This scenario has no recording";
      setHidden(noRecording, false);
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
    setHidden(viewPane, true);
    setHidden(listPane, false);
    renderList();
  };
  back.addEventListener("click", showList);

  playButton.addEventListener("click", () => run?.backend.play());
  pauseButton.addEventListener("click", () => run?.backend.pausePlayback());
  backStep.addEventListener("click", () => run?.backend.stepBack());
  forwardStep.addEventListener("click", () => run?.backend.stepForward());

  // --- the catalogue -----------------------------------------------------------------------------------
  track((async () => {
    try {
      entries = await source.catalogue();
      renderList();
    } catch (e) {
      loadError.textContent = `The scenarios could not be loaded: ${(e as Error).message}`;
      setHidden(loadError, false);
    }
  })());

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
      closeRun();
      root.replaceChildren();
    },
  };
}

// JSON-lines bridge to the Scenarios screen (src/scenarios-screen.ts), used by the Python ScreenDriver of the Scenarios
// harness (mal-ui/tests/live/real_scenarios.py). One request per line: {"op": "choose", "args": ["L56"]}.
// One reply per line: {"ok": true, "result": ...} or {"ok": false, "error": "..."}.
//
// The page is built in a linkedom document. Its catalogue and its recordings are the ones the "load" operation hands
// over (the Python side reads them from the test catalogue); a recording is synthetic: step n (1-based) is day n. The
// screen plays on manual ticks only (intervalMs 0): nothing here reads a clock. Requests are answered one at a time,
// in the order they arrive, so an operation that awaits the screen never overlaps the next one.
//
// Selectors are the screen's own (scenarios-screen.ts and ui.ts); nothing here depends on the zoom buttons of the viewer:
// the zoom is seen through its numeric fields, which stay in the page.
import { createInterface } from "node:readline";
import { parseHTML } from "linkedom";
import type { MapCell, SimUpdate, Summary } from "../src/backend.ts";
import type { Recording } from "../src/replay.ts";
import { mountScenariosScreen, StaticScenarioSource, type ScenarioEntry, type ScenarioScreen } from "../src/scenarios-screen.ts";

interface Page {
  doc: Document;
  screen: ScenarioScreen;
}

let catalogue: ScenarioEntry[] = [];
let recordings: Recording[] = [];
let page: Page | null = null;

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

function currentPage(): Page {
  if (page === null) throw new Error("load has not been called");
  return page;
}

/** A fresh page over the loaded catalogue: no search typed, the list shown, no recording open. */
function mountPage(): Page {
  page?.screen.destroy();
  const { document } = parseHTML('<!doctype html><html><body><main id="scenarios-app" hidden></main></body></html>');
  const doc = document as unknown as Document;
  const root = doc.getElementById("scenarios-app") as HTMLElement;
  const screen = mountScenariosScreen(doc, root, new StaticScenarioSource(catalogue, recordings), { intervalMs: 0 });
  page = { doc, screen };
  return page;
}

function q<T extends Element = HTMLElement>(doc: Document, selector: string): T {
  const found = doc.querySelector(selector);
  if (found === null) throw new Error(`no element ${selector}`);
  return found as unknown as T;
}

function hidden(e: Element | null): boolean {
  return e === null || e.hasAttribute("hidden");
}

const LIST = '[aria-label="scenario list"]';
const VIEWER = '[aria-label="scenario viewer"]';
const SIDEBAR = 'aside[aria-label="test info"]';

/** The entries of the list pane, in list order. */
function listedArticles(doc: Document): HTMLElement[] {
  return [...doc.querySelectorAll(`${LIST} [aria-label="scenario"]`)] as unknown as HTMLElement[];
}

function articleOf(doc: Document, id: string): HTMLElement {
  const article = listedArticles(doc).find((a) => a.getAttribute("data-id") === id);
  if (article === undefined) throw new Error(`${id} is not in the list`);
  return article;
}

function viewerOf(doc: Document): Element {
  return q(doc, VIEWER);
}

/** The loaded catalogue and recordings (the synthetic recording of each id in `frames` has that many steps), and a
 * fresh tab over them. */
function load(entries: ScenarioEntry[], frames: Record<string, number>): Promise<null> {
  catalogue = entries;
  recordings = Object.entries(frames).map(([id, total]) => ({
    id, version: 1, frames: Array.from({ length: total }, (_, i) => frame(i + 1, total)),
  }));
  page = mountPage();
  return settle();
}

async function settle(): Promise<null> {
  await currentPage().screen.settled();
  return null;
}

/** The sidebar's sections in order: the id, the title, the text, the steps, the result, and the reason when it is shown. */
const SIDEBAR_SECTIONS = ["id", "title", "text", "steps", "result", "reason"] as const;

async function handle(op: string, args: unknown[]): Promise<unknown> {
  switch (op) {
    case "load":
      return load(args[0] as ScenarioEntry[], args[1] as Record<string, number>);
    case "open_tab":
      page = mountPage();
      return settle();
    case "type_search": {
      const { doc } = currentPage();
      const search = q<HTMLInputElement>(doc, '[aria-label="search scenarios"]');
      search.value = args[0] as string;
      search.dispatchEvent(new (doc.defaultView as unknown as typeof globalThis).Event("input"));
      return null;
    }
    case "search_text":
      return q<HTMLInputElement>(currentPage().doc, '[aria-label="search scenarios"]').value;
    case "listed_ids":
      return listedArticles(currentPage().doc).map((a) => a.getAttribute("data-id"));
    case "notice": {
      const { doc } = currentPage();
      if (!hidden(doc.querySelector(`${LIST} p[role="status"]`))) return "no_match";
      const noRecording = doc.querySelector(`${VIEWER} p.empty`);
      if (!hidden(noRecording) && noRecording?.textContent === "This scenario has no recording") return "no_recording";
      return null;
    }
    case "entry_fields": {
      const article = articleOf(currentPage().doc, args[0] as string);
      return {
        id: article.querySelector(".scenario-id")?.textContent ?? null,
        title: article.querySelector("h3")?.textContent ?? null,
        description: article.querySelector(".scenario-description")?.textContent ?? null,
        status: article.querySelector(".badge")?.textContent ?? null,
      };
    }
    case "simulation_controls_in_list": {
      // a simulation control is any button of the list other than the entries' own open buttons (the data-open ones)
      const { doc } = currentPage();
      const buttons = [...doc.querySelectorAll(`${LIST} button, ${LIST} input`)] as unknown as HTMLElement[];
      return buttons
        .filter((b) => !b.hasAttribute("data-open") && b.getAttribute("aria-label") !== "search scenarios")
        .map((b) => b.getAttribute("aria-label") ?? b.textContent ?? "");
    }
    case "choose": {
      const article = articleOf(currentPage().doc, args[0] as string);
      article.querySelector<HTMLButtonElement>("[data-open]")?.click();
      return settle();
    }
    case "back_to_list":
      q(currentPage().doc, '[aria-label="back to list"]').click();
      return settle();
    case "viewer_parts": {
      const viewer = viewerOf(currentPage().doc);
      const parts: string[] = [];
      if (viewer.querySelector('[role="grid"][aria-label="map"]')) parts.push("map");
      if (viewer.querySelector('[aria-label="now summary"]')) parts.push("summary");
      if (viewer.querySelector('[aria-label$="series"]')) parts.push("series");
      // the zoom: its numeric fields (the zoom buttons are not used to tell the zoom apart)
      if (viewer.querySelector('[aria-label="zoom rows from"]')) parts.push("zoom");
      return parts;
    }
    case "viewer_read_only_report": {
      const viewer = viewerOf(currentPage().doc);
      const offered = (selectors: string[]): boolean => selectors.some((s) => viewer.querySelector(s) !== null);
      return {
        launch_form: offered(['[aria-label="launch form"]']),
        left_sidebar: offered(['[aria-label="toggle launch panel"]']),
        edit_tools: offered(['[aria-label="edit tools"]']),
        engine_controls: offered(['[aria-label="continue"]', '[aria-label="pause"]', '[aria-label="continue until"]']),
      };
    }
    case "viewer_step": {
      const { doc } = currentPage();
      const group = doc.querySelector('[role="group"][aria-label="replay controls"]');
      if (hidden(group)) return null;
      const match = /^step (\d+) of \d+$/.exec(q(doc, `${VIEWER} .step-indicator`).textContent ?? "");
      return match === null ? null : Number(match[1]);
    }
    case "sidebar_sections": {
      const aside = q(currentPage().doc, SIDEBAR);
      return [...aside.children]
        .map((child, i) => ({ name: SIDEBAR_SECTIONS[i], child }))
        .filter(({ name, child }) => name !== undefined && !child.hasAttribute("hidden"))
        .map(({ name }) => name);
    }
    case "sidebar_info": {
      const aside = q(currentPage().doc, SIDEBAR);
      const reason = aside.querySelector('[aria-label="test reason"]');
      const steps = [...aside.querySelectorAll("ol > li")].map((li) => {
        const kind = li.querySelector("strong")?.textContent ?? "";
        return [kind, (li.textContent ?? "").slice(kind.length + 1)];
      });
      return {
        id: aside.querySelector("p")?.textContent ?? null,
        title: aside.querySelector("h2")?.textContent ?? null,
        text: aside.querySelector("pre")?.textContent ?? null,
        steps,
        status: aside.querySelector('[aria-label="test result"]')?.textContent ?? null,
        reason: hidden(reason) ? null : (reason?.textContent ?? null),
      };
    }
    default:
      throw new Error(`unknown operation: ${op}`);
  }
}

// Requests are answered one at a time: each reply is written after the previous one.
let queue: Promise<void> = Promise.resolve();
const rl = createInterface({ input: process.stdin });
rl.on("line", (line) => {
  queue = queue.then(async () => {
    let reply: unknown;
    try {
      const req = JSON.parse(line) as { op: string; args: unknown[] };
      reply = { ok: true, result: await handle(req.op, req.args) };
    } catch (e) {
      reply = { ok: false, error: e instanceof Error ? e.message : String(e) };
    }
    process.stdout.write(JSON.stringify(reply) + "\n");
  });
});

// JSON-lines bridge to the Scenarios screen (src/scenarios-screen.ts), used by the Python ScreenDriver of the Scenarios
// harness (mal-ui/tests/live/real_scenarios.py). One request per line: {"op": "choose", "args": ["L56"]}.
// One reply per line: {"ok": true, "result": ...} or {"ok": false, "error": "..."}.
//
// The page is built in a linkedom document. Its catalogue and its recordings are the ones the "load" operation hands
// over (the Python side reads them from the test catalogue); a recording is synthetic: step n (1-based) is day n. The
// screen plays on manual ticks only (intervalMs 0): nothing here reads a clock. Requests are answered one at a time,
// in the order they arrive, so an operation that awaits the screen never overlaps the next one.
//
// Selectors are the screen's own (scenarios-screen.ts and ui.ts). The source is the one of a development workspace: the
// Run scenario control is offered, and a run answers refused (the bridge launches nothing; the runs are RunDriver's).
// The zoom is seen through the map's own hint text (the wheel and the drag it names); the page has no zoom buttons and no
// numeric zoom fields.
import { createInterface } from "node:readline";
import { parseHTML } from "linkedom";
import type { MapCell, SimUpdate, Summary } from "../src/backend.ts";
import type { Recording } from "../src/replay.ts";
import {
  mountScenariosScreen, StaticScenarioSource, type RunAvailability, type RunReply, type ScenarioEntry, type ScenarioScreen,
} from "../src/scenarios-screen.ts";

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

/** The catalogue and the recordings held in memory, with the launch of a development workspace: the Run scenario control
 * is offered (availability true), and a run is refused, since the bridge does not launch scenarios. */
class BridgeSource extends StaticScenarioSource {
  async runAvailability(): Promise<RunAvailability> {
    return { available: true };
  }

  async run(): Promise<RunReply> {
    return { ok: false, reason: "the bridge does not launch scenarios" };
  }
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
  const screen = mountScenariosScreen(doc, root, new BridgeSource(catalogue, recordings), { intervalMs: 0 });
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
const SIDEBAR = 'aside[aria-label="scenario info"]';
const NO_RECORDING = "This scenario has no recording yet";
const RUN_HINT = "Press Run scenario to run it";
const NO_FRAMES = "The run recorded no frames";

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
      // the viewer's "no recording yet" notice and its run hint, of a scenario that has never run, are the not-run notice
      const shownText = (text: string): boolean =>
        [...doc.querySelectorAll(`${VIEWER} p.empty`)].some((p) => !hidden(p) && p.textContent === text);
      const result = doc.querySelector(`${SIDEBAR} [aria-label="scenario result"]`)?.textContent;
      if (shownText(NO_RECORDING) && shownText(RUN_HINT) && result === "not run") return "not_run";
      // a recording with no frame: the run stopped before it recorded one
      if (shownText(NO_FRAMES)) return "no_frames";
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
      if (viewer.querySelector('[aria-label="zoom hint"]')) parts.push("zoom");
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
    case "viewer_zoom_inputs": {
      // the map's own hint names its inputs (ui.ts: the wheel zooms, the drag moves); the listeners are not visible in linkedom
      const hint = viewerOf(currentPage().doc).querySelector(".drag-hint")?.textContent ?? "";
      const inputs: string[] = [];
      if (/mouse wheel zooms/i.test(hint)) inputs.push("wheel");
      if (/drag moves the map/i.test(hint)) inputs.push("drag");
      return inputs;
    }
    case "viewer_step": {
      const { doc } = currentPage();
      const group = doc.querySelector('[role="group"][aria-label="replay controls"]');
      if (hidden(group)) return null;
      const match = /^step (\d+) of \d+$/.exec(q(doc, `${VIEWER} .step-indicator`).textContent ?? "");
      return match === null ? null : Number(match[1]);
    }
    case "sidebar_sections": {
      // the sidebar's shown children: the id and the title, then the sections by their aria-label (the page's own names)
      const aside = q(currentPage().doc, SIDEBAR);
      return [...aside.children]
        .filter((child) => !child.hasAttribute("hidden"))
        .map((child) => {
          if (child.matches(".scenario-id")) return "id";
          if (child.matches("h2")) return "title";
          return child.getAttribute("aria-label") ?? child.tagName.toLowerCase();
        });
    }
    case "sidebar_info": {
      // the text of each information section (its body paragraph); a section the page does not have reads null
      const aside = q(currentPage().doc, SIDEBAR);
      const section = (label: string): string | null =>
        aside.querySelector(`section[aria-label="${label}"] > p`)?.textContent ?? null;
      const reason = aside.querySelector('[aria-label="scenario reason"]');
      return {
        id: aside.querySelector(".scenario-id")?.textContent ?? null,
        title: aside.querySelector("h2")?.textContent ?? null,
        description: section("purpose"),
        setup: section("setup"),
        implies: section("implies"),
        expected: section("expected"),
        closes: section("closes"),
        today: section("today"),
        status: aside.querySelector('[aria-label="scenario result"]')?.textContent ?? null,
        reason: hidden(reason) ? null : (reason?.textContent ?? null),
      };
    }
    case "failed_checks": {
      // each failed check of the sidebar: the name, the assertion, and the observed and expected values (JSON on the page)
      const parse = (item: Element, attr: string): unknown => {
        const dd = item.querySelector(`dd[${attr}]`);
        return dd === null ? null : JSON.parse(dd.textContent ?? "null");
      };
      const items = [...q(currentPage().doc, '[aria-label="failed checks"]').querySelectorAll("li")];
      return items.map((item) => ({
        name: item.querySelector(".check-name")?.textContent ?? null,
        assertion: item.querySelector(".check-assertion")?.textContent ?? null,
        observed: parse(item, "data-observed"),
        expected: parse(item, "data-expected"),
      }));
    }
    case "run_state": {
      const doc = currentPage().doc;
      const button = doc.querySelector<HTMLButtonElement>(`${VIEWER} button[aria-label="run scenario"]`);
      const status = doc.querySelector(`${VIEWER} [aria-label="run status"]`);
      return {
        offered: button !== null && !hidden(button),
        disabled: button?.hasAttribute("disabled") ?? false,
        running: status !== null && !hidden(status),
        // the control sits in the viewer column, never in the right sidebar
        in_sidebar: doc.querySelector(`${SIDEBAR} button[aria-label="run scenario"]`) !== null,
      };
    }
    case "tab_text":
      return currentPage().doc.getElementById("scenarios-app")?.textContent ?? "";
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

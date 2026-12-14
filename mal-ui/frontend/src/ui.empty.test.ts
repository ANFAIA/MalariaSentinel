import { test } from "node:test";
import assert from "node:assert/strict";
import { parseHTML } from "linkedom";
import { MockBackend } from "./backend.ts";
import { mount, type App } from "./ui.ts";

// The empty states (N3): a line of text where there is nothing yet. Each is hidden when its content is there.

interface Page { doc: Document; app: App; q: (sel: string) => HTMLElement; all: (sel: string) => HTMLElement[] }

function page(): Page {
  const { document } = parseHTML('<!doctype html><html><body><main id="app"></main></body></html>');
  const doc = document as unknown as Document;
  const app = mount(doc, doc.getElementById("app") as HTMLElement, new MockBackend({ tickMs: 0, rows: 4, cols: 5 }));
  const q = (sel: string): HTMLElement => {
    const e = doc.querySelector(sel);
    assert.ok(e, `missing ${sel}`);
    return e as HTMLElement;
  };
  return { doc, app, q, all: (sel) => [...doc.querySelectorAll(sel)] as HTMLElement[] };
}

const label = (name: string): string => `[aria-label="${name}"]`;
const textOf = (p: Page, text: string): HTMLElement | undefined => p.all("p.empty").find((e) => e.textContent === text);

async function launch(p: Page): Promise<void> {
  p.q(label("launch form")).dispatchEvent(new (p.doc.defaultView as unknown as typeof globalThis).Event("submit", { cancelable: true }));
  await p.app.settled();
}

test("N3: before any simulation the map and the controls say what to do, and there are no changes yet", () => {
  const p = page();
  const map = textOf(p, "Launch a simulation to see the map");
  assert.ok(map, "the map line");
  assert.equal(map.hasAttribute("hidden"), false);
  const controls = textOf(p, "Launch a simulation to use Continue, Pause and the edit tools.");
  assert.ok(controls, "the controls line");
  assert.equal(controls.hasAttribute("hidden"), false);
  const changes = textOf(p, "No changes yet");
  assert.ok(changes, "the changes line");
  assert.equal(changes.hasAttribute("hidden"), false);
});

test("N3: after the launch the map and the controls lines are hidden; the changes line goes once there is a change", async () => {
  const p = page();
  await launch(p);
  assert.equal(textOf(p, "Launch a simulation to see the map")?.hasAttribute("hidden"), true);
  assert.equal(textOf(p, "Launch a simulation to use Continue, Pause and the edit tools.")?.hasAttribute("hidden"), true);
  assert.equal(textOf(p, "No changes yet")?.hasAttribute("hidden"), false);
  // one accepted change: a constant (the mock accepts the active species survival)
  p.q('[aria-label="edit tools"] [aria-label="set constant"]').click();
  (p.q(label("constant")) as HTMLInputElement).value = "species.active.male_daily_survival";
  (p.q(label("value")) as HTMLInputElement).value = "0.5";
  p.q(label("constant form")).dispatchEvent(new (p.doc.defaultView as unknown as typeof globalThis).Event("submit", { cancelable: true }));
  await p.app.settled();
  assert.equal(p.all('[aria-label="changes"] li').length, 1);
  assert.equal(textOf(p, "No changes yet")?.hasAttribute("hidden"), true);
});

test("N3: a cell with no pools says so, below its empty list of pools", async () => {
  const p = page();
  await launch(p);
  // the view of one cell shows its individuals (the mock cell holds no pools)
  (p.q(label("zoom rows from")) as HTMLInputElement).value = "1";
  (p.q(label("zoom rows to")) as HTMLInputElement).value = "1";
  (p.q(label("zoom columns from")) as HTMLInputElement).value = "2";
  (p.q(label("zoom columns to")) as HTMLInputElement).value = "2";
  p.q(label("zoom")).click();
  await p.app.settled();
  const section = p.q('section[aria-label="individuals"]');
  assert.equal(section.querySelector('ul[aria-label="pools"]')?.children.length, 0);
  assert.equal(section.querySelector("p.empty")?.textContent, "No pools in this cell");
});

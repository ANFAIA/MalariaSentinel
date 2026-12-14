import { test } from "node:test";
import assert from "node:assert/strict";
import { parseHTML } from "linkedom";
import { MockBackend, type Reply } from "./backend.ts";
import { mount, type App } from "./ui.ts";

// Where a refusal shows (U4): the one alert keeps its place in the toolbar, and the message of an edit form sits beside
// the control that caused it.

interface Page { doc: Document; app: App; backend: MockBackend; q: (sel: string) => HTMLElement; all: (sel: string) => HTMLElement[] }

function page(): Page {
  const { document } = parseHTML('<!doctype html><html><body><main id="app"></main></body></html>');
  const doc = document as unknown as Document;
  const backend = new MockBackend({ tickMs: 0, rows: 4, cols: 5 });
  const app = mount(doc, doc.getElementById("app") as HTMLElement, backend);
  const q = (sel: string): HTMLElement => {
    const e = doc.querySelector(sel);
    assert.ok(e, `missing ${sel}`);
    return e as HTMLElement;
  };
  return { doc, app, backend, q, all: (sel) => [...doc.querySelectorAll(sel)] as HTMLElement[] };
}

const label = (name: string): string => `[aria-label="${name}"]`;
const Ev = (p: Page): typeof globalThis.Event => (p.doc.defaultView as unknown as typeof globalThis).Event;

async function launch(p: Page): Promise<void> {
  p.q(label("launch form")).dispatchEvent(new (Ev(p))("submit", { cancelable: true }));
  await p.app.settled();
}

const hint = (p: Page, form: string, option: string): HTMLElement => p.q(`${form} span.field-error[data-option="${option}"]`);
const shown = (e: HTMLElement): boolean => !e.hasAttribute("hidden");

test("U4: the alert has its place in the toolbar before and after an error, so the controls do not move", async () => {
  const p = page();
  const slot = p.q(".toolbar > .alert-slot");
  assert.equal(slot.querySelector('[role="alert"]'), null);
  (p.q(label("month")) as HTMLInputElement).value = "13";
  p.q(label("launch form")).dispatchEvent(new (Ev(p))("submit", { cancelable: true }));
  await p.app.settled();
  assert.equal(p.q(".toolbar > .alert-slot"), slot, "the same slot");
  assert.ok(slot.querySelector('[role="alert"]'), "the alert is in it");
});

test("U4: a constant refused by the engine is shown beside the constant field, and its alert keeps its reason", async () => {
  const p = page();
  await launch(p);
  p.backend.setConstant = async (): Promise<Reply> => ({ ok: false, reason: "the value is not valid: a probability from 0 to 1" });
  (p.q(label("set constant")) as HTMLElement).click();
  (p.q(label("constant")) as HTMLInputElement).value = "species.active.male_daily_survival";
  (p.q(label("value")) as HTMLInputElement).value = "2";
  p.q('form[aria-label="constant form"]').dispatchEvent(new (Ev(p))("submit", { cancelable: true }));
  await p.app.settled();
  const alert = p.q('[role="alert"]');
  assert.equal(alert.getAttribute("data-reason"), "the value is not valid: a probability from 0 to 1");
  const beside = hint(p, 'form[aria-label="constant form"]', "constant");
  assert.equal(shown(beside), true);
  assert.equal(beside.textContent, "the value is not valid: a probability from 0 to 1");
  assert.equal(p.q(label("constant")).getAttribute("aria-invalid"), "true");
});

test("U4: an empty constant name is shown beside its field, and the next action clears it", async () => {
  const p = page();
  await launch(p);
  (p.q(label("set constant")) as HTMLElement).click();
  p.q('form[aria-label="constant form"]').dispatchEvent(new (Ev(p))("submit", { cancelable: true }));
  await p.app.settled();
  assert.equal(shown(hint(p, 'form[aria-label="constant form"]', "constant")), true);
  assert.equal(hint(p, 'form[aria-label="constant form"]', "constant").textContent, "a constant name is required");
  (p.q(label("continue")) as HTMLElement).click();
  await p.app.settled();
  assert.equal(shown(hint(p, 'form[aria-label="constant form"]', "constant")), false);
  assert.equal(p.q(label("constant")).hasAttribute("aria-invalid"), false);
});

test("U4: an addition without positions is shown beside the positions", async () => {
  const p = page();
  await launch(p);
  (p.all('[role="gridcell"]')[0] as HTMLElement).click();
  p.q('[aria-label="cell menu"] [data-action="add"]').click();
  await p.app.settled();
  (p.q(label("confirm add")) as HTMLElement).click();
  await p.app.settled();
  const beside = hint(p, 'form[aria-label="add form"]', "positions");
  assert.equal(shown(beside), true);
  assert.equal(beside.textContent, "a position is required");
  assert.equal(p.q('[role="alert"]').getAttribute("data-reason"), "a position is required");
});

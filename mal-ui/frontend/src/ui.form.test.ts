import { test } from "node:test";
import assert from "node:assert/strict";
import { parseHTML } from "linkedom";
import { MockBackend } from "./backend.ts";
import { mount, type App } from "./ui.ts";

// The launch form (U8): every field is checked at once; each refused field shows its message, and the focus goes to the
// first of them.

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
const setField = (p: Page, name: string, value: string): void => {
  (p.q(label(name)) as HTMLInputElement).value = value;
};
async function submit(p: Page): Promise<void> {
  p.q(label("launch form")).dispatchEvent(new (p.doc.defaultView as unknown as typeof globalThis).Event("submit", { cancelable: true }));
  await p.app.settled();
}
/** Records the focus the input is given (linkedom keeps no focus of its own). */
function spyFocus(e: HTMLElement): () => boolean {
  let focused = false;
  (e as unknown as { focus: () => void }).focus = () => { focused = true; };
  return () => focused;
}

test("U8: month 13 and days 0 are both refused at once: both fields are marked with their message", async () => {
  const p = page();
  setField(p, "month", "13");
  setField(p, "days", "0");
  await submit(p);
  assert.equal(p.all('[role="alert"]').length, 1, "one alert");
  assert.equal(p.q('[role="alert"]').getAttribute("data-option"), "month", "the alert shows the first");
  const month = p.q('.field-error[data-option="month"]');
  const days = p.q('.field-error[data-option="days"]');
  assert.equal(month.hasAttribute("hidden"), false);
  assert.equal(month.textContent, "month must be a whole number from 1 to 12");
  assert.equal(days.hasAttribute("hidden"), false);
  assert.equal(days.textContent, "days must be a whole number from 1 to 731");
  assert.equal(p.q(label("month")).getAttribute("aria-invalid"), "true");
  assert.equal(p.q(label("days")).getAttribute("aria-invalid"), "true");
  assert.equal(p.q('[role="status"]').getAttribute("data-state"), "none", "nothing launched");
});

test("U8: the focus goes to the first refused field", async () => {
  const p = page();
  setField(p, "month", "13");
  setField(p, "days", "0");
  const focusedMonth = spyFocus(p.q(label("month")));
  const focusedDays = spyFocus(p.q(label("days")));
  await submit(p);
  assert.equal(focusedMonth(), true);
  assert.equal(focusedDays(), false);
});

test("U8: a refused field in the advanced options opens them, and takes the focus", async () => {
  const p = page();
  setField(p, "beta hv", "2");
  const focused = spyFocus(p.q(label("beta hv")));
  await submit(p);
  assert.equal(p.q("details.advanced").hasAttribute("open"), true);
  assert.equal(focused(), true);
  assert.equal(p.q('.field-error[data-option="beta hv"]').hasAttribute("hidden"), false);
});

test("U8: a correction clears the marks at the next launch", async () => {
  const p = page();
  setField(p, "month", "13");
  setField(p, "days", "0");
  await submit(p);
  setField(p, "month", "2");
  setField(p, "days", "30");
  await submit(p);
  assert.equal(p.doc.querySelector('[role="alert"]'), null);
  assert.equal(p.q('.field-error[data-option="month"]').hasAttribute("hidden"), true);
  assert.equal(p.q(label("month")).hasAttribute("aria-invalid"), false);
  assert.equal(p.q('[role="status"]').getAttribute("data-state"), "idle");
});

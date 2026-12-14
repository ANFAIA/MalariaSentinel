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

/** Runs `body` with a window that is narrow (the 720 px query matches) or wide (it does not); restores matchMedia after. */
async function withNarrow(narrow: boolean, body: () => Promise<void>): Promise<void> {
  const g = globalThis as unknown as { matchMedia?: unknown };
  const saved = g.matchMedia;
  g.matchMedia = (query: string) => ({ matches: narrow && query === "(max-width: 720px)" });
  try {
    await body();
  } finally {
    if (saved === undefined) delete g.matchMedia;
    else g.matchMedia = saved;
  }
}

test("U7: the launch form is open before the launch and folds at it on a narrow window; its fields stay in the page with their labels", async () => {
  await withNarrow(true, async () => {
    const p = page();
    const fold = p.q("details.launch-fold");
    assert.equal(fold.hasAttribute("open"), true);
    assert.equal(p.q("details.launch-fold > summary").textContent, "Launch options");
    setField(p, "region", "accra-coastal-test");
    setField(p, "seed", "7");
    await submit(p);
    assert.equal(p.q('[role="status"]').getAttribute("data-state"), "idle");
    assert.equal(fold.hasAttribute("open"), false, "folded");
    assert.equal(p.q("details.launch-fold > summary").textContent, "Launch options: accra-coastal-test, 2024-1, 30 days");
    assert.equal((p.q(label("seed")) as HTMLInputElement).value, "7", "the fields keep their values");
    assert.ok(p.q(`form[aria-label="launch form"] ${label("region")}`));
    assert.ok(p.q(`form[aria-label="launch form"] button${label("launch")}`));
  });
});

test("U7: on a desktop window (the 720 px query does not match, or matchMedia is absent) the launch form stays open after the launch", async () => {
  for (const narrow of [false, null] as const) {
    const run = async (): Promise<void> => {
      const p = page();
      const fold = p.q("details.launch-fold");
      setField(p, "region", "accra-coastal-test");
      await submit(p);
      assert.equal(p.q('[role="status"]').getAttribute("data-state"), "idle");
      assert.equal(fold.hasAttribute("open"), true, "still open on a desktop window");
      assert.equal(p.q("details.launch-fold > summary").textContent, "Launch options: accra-coastal-test, 2024-1, 30 days");
      assert.equal((p.q(label("region")) as HTMLInputElement).value, "accra-coastal-test");
    };
    if (narrow === null) {
      const g = globalThis as unknown as { matchMedia?: unknown };
      const saved = g.matchMedia;
      delete g.matchMedia;
      try { await run(); } finally { if (saved !== undefined) g.matchMedia = saved; }
    } else {
      await withNarrow(narrow, run);
    }
  }
});

test("P5: the constant form has no native validation (noValidate), so an empty value gets the interface's own message", async () => {
  const p = page();
  await submit(p);
  await p.app.settled();
  p.q('[aria-label="edit tools"] [aria-label="set constant"]').click();
  await p.app.settled();
  const form = p.q('form[aria-label="constant form"]');
  assert.ok(form.hasAttribute("novalidate"), "the browser does not check the form");
  (p.q('[aria-label="constant"]') as HTMLInputElement).value = "species.active.male_daily_survival";
  form.dispatchEvent(new (p.doc.defaultView as unknown as typeof globalThis).Event("submit", { cancelable: true }));
  await p.app.settled();
  assert.equal(p.q('[role="alert"]').getAttribute("data-reason"), "a number is required");
});

test("set constant (U12): the constant form offers every constant the engine reports, as the panel below the map lists them", async () => {
  const p = page();
  await submit(p);
  await p.app.settled();
  const offered = p.all("datalist#constant-choices option").map((o) => o.getAttribute("value"));
  const panel = p.all('section[aria-label="constants panel"] li[data-path]').map((li) => li.getAttribute("data-path"));
  assert.ok(offered.length > 2, "more than the two constants the form offered before");
  assert.deepEqual(offered, panel);
});

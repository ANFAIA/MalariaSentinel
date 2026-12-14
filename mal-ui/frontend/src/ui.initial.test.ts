// The launch options given to the app at start (`--options`): the form is filled with them and nothing is launched;
// the page's new parts (the legend ramp, the SVG series) keep the contract's elements (contract section 4).
import { test } from "node:test";
import assert from "node:assert/strict";
import { parseHTML } from "linkedom";
import { MockBackend } from "./backend.ts";
import { mount, type App } from "./ui.ts";

function page(initialOptions?: Record<string, unknown>, tickMs = 0): { doc: Document; app: App; backend: MockBackend } {
  const { document } = parseHTML('<!doctype html><html><body><main id="app"></main></body></html>');
  const doc = document as unknown as Document;
  const backend = new MockBackend({ tickMs, rows: 4, cols: 5, ...(initialOptions === undefined ? {} : { initialOptions }) });
  const app = mount(doc, doc.getElementById("app") as HTMLElement, backend);
  return { doc, app, backend };
}

const field = (doc: Document, name: string): HTMLInputElement => {
  const e = doc.querySelector(`form[aria-label="launch form"] [aria-label="${name}"]`);
  assert.ok(e, `missing field ${name}`);
  return e as HTMLInputElement;
};

test("given options fill the form and say so; the form's other fields keep their defaults", async () => {
  const p = page({ region: "accra-coastal-test", days: 12, seed: 7, enable_transmission: true, seeding_mode: "uniform" });
  await p.app.settled();
  assert.equal(field(p.doc, "region").value, "accra-coastal-test");
  assert.equal(field(p.doc, "days").value, "12");
  assert.equal(field(p.doc, "seed").value, "7");
  assert.equal(field(p.doc, "transmission").checked, true);
  assert.equal(field(p.doc, "seeding mode").value, "uniform");
  assert.equal(field(p.doc, "year").value, "2024");
  const notice = p.doc.querySelector('p[data-source="command line"]') as HTMLElement;
  assert.ok(notice && !notice.hasAttribute("hidden"));
  assert.equal(p.doc.querySelector('[role="alert"]'), null);
  p.app.destroy();
});

test("the given options are not launched: the state stays 'none' until launch is pressed", async () => {
  const p = page({ region: "accra-coastal-test", days: 3 });
  await p.app.settled();
  const status = p.doc.querySelector('[role="status"]') as HTMLElement;
  assert.equal(status.getAttribute("data-state"), "none");
  p.app.destroy();
});

test("no given options leave the form on its defaults and show no notice", async () => {
  const p = page();
  await p.app.settled();
  assert.equal(field(p.doc, "region").value, "ghana");
  const notice = p.doc.querySelector('p[data-source="command line"]') as HTMLElement;
  assert.ok(notice.hasAttribute("hidden"));
  p.app.destroy();
});

test("a given option that is not a launch option is an error alert naming it, and the form is not changed", async () => {
  const p = page({ days: 3, daysz: 9 });
  await p.app.settled();
  const alert = p.doc.querySelector('[role="alert"]') as HTMLElement;
  assert.ok(alert);
  assert.equal(alert.getAttribute("data-option"), "daysz");
  assert.equal(alert.getAttribute("data-reason"), "is not a launch option");
  assert.equal(field(p.doc, "days").getAttribute("aria-invalid"), null);
  p.app.destroy();
});

test("a given value of the wrong kind is refused before anything is filled", async () => {
  const p = page({ region: "accra-coastal-test", enable_transmission: "yes" });
  await p.app.settled();
  const alert = p.doc.querySelector('[role="alert"]') as HTMLElement;
  assert.equal(alert.getAttribute("data-option"), "transmission");
  assert.equal(field(p.doc, "region").value, "ghana");
  p.app.destroy();
});

test("the form shows each field's default next to it", async () => {
  const p = page();
  await p.app.settled();
  assert.match(field(p.doc, "days").parentElement?.querySelector(".default")?.textContent ?? "", /default: 30/);
  p.app.destroy();
});

function submitForm(p: { doc: Document; app: App }): Promise<void> {
  const form = p.doc.querySelector('form[aria-label="launch form"]') as HTMLElement;
  form.dispatchEvent(new (p.doc.defaultView as unknown as typeof globalThis).Event("submit", { cancelable: true, bubbles: true }));
  return p.app.settled();
}

test("the map legend keeps its text and gains a ramp with its values beside it", async () => {
  const p = page(undefined, 0);
  await p.app.settled();
  await submitForm(p);
  const legend = p.doc.querySelector('[aria-label="map scale"]') as HTMLElement;
  assert.equal(legend.textContent, "adults per cell");
  const ramp = p.doc.querySelector(".ramp") as HTMLElement;
  assert.ok(ramp, "the ramp follows the legend");
  assert.match(ramp.getAttribute("style") ?? "", /linear-gradient/);
  p.app.destroy();
});

test("the series are SVG line charts (aria-hidden) and their daily values stay in the page, folded", async () => {
  const p = page(undefined, 0);
  await p.app.settled();
  await submitForm(p);
  (p.doc.querySelector('button[aria-label="continue"]') as HTMLElement).click();
  for (let i = 0; i < 400 && (p.doc.querySelector('[role="status"]')?.getAttribute("data-state") !== "finished"); i++) {
    await new Promise((r) => setTimeout(r, 5));
    await p.app.settled();
  }
  const population = p.doc.querySelector('[aria-label="population series"]') as HTMLElement;
  const svg = population.querySelector("svg") as SVGElement;
  assert.ok(svg, "a chart is drawn");
  assert.equal(svg.getAttribute("aria-hidden"), "true");
  assert.ok(population.querySelectorAll("polyline, circle").length >= 1);
  const days = population.querySelectorAll('li[data-day]');
  assert.ok(days.length > 0, "the daily list is still there, for the readers and the scenarios");
  const folded = population.querySelector("details.series-data") as HTMLElement;
  assert.ok(folded.contains(days[0] as Element));
  p.app.destroy();
});

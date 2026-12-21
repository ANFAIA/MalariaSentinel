// Tests of the constants panel (completeness plan, Grupo I): L48 (the filter) and the rules the panel shows
// (grouping, edit state, value parsing). The acceptance tests that drive the real window are in
// mal-ui/tests/live/test_04_completeness.py. Contract: mal-ui/docs/ui-contract.md section 4 (the additions).
import { test } from "node:test";
import assert from "node:assert/strict";
import { parseHTML } from "linkedom";
import { MockBackend, type ConstantEntry } from "./backend.ts";
import { editStateOf, filterConstants, groupOf, listed, mountConstantsPanel, parseValue, showValue, META } from "./constants-panel.ts";
import { CONSTANT_META } from "./constants-meta.ts";

const entry = (path: string, over: Partial<ConstantEntry> = {}): ConstantEntry => ({
  path, value: 0.5, type: "number", unused: false, python_only: false, construction_only: false, identity_only: false,
  initial_condition: false, edit_refusal: null, ...over,
});

const ALL: ConstantEntry[] = [
  entry("adults.daily_mort_basal", { value: 0.87 }),
  entry("species.coluzzii.male_daily_survival", { value: 0.773 }),
  entry("species.coluzzii.weights", { type: "list", value: [0.4, 0.1] }),
  entry("species.gambiae_ss.male_daily_survival", { edit_refusal: "only the active species is read; this species is not active" }),
  entry("species.active.male_daily_survival", { value: 0.773 }),
  entry("species.coluzzii", { type: "table", value: null }),
  entry("transmission.initial_vector_infected_frac", { initial_condition: true, value: 0 }),
  entry("contracts.env_nc", { type: "string", value: "3.0", edit_refusal: "a string constant" }),
  entry("geodesy.metres_per_deg_lat", { unused: true, edit_refusal: "no reader of it reaches the state or an output" }),
];

// L48: buscar por texto deja a la vista solo las constantes cuyo nombre lo contiene
test("L48: a text in the filter keeps the constants whose path contains it, in every group", () => {
  const shown = filterConstants(listed(ALL), "daily_survival").map((c) => c.path);
  assert.deepEqual(shown, ["species.coluzzii.male_daily_survival", "species.gambiae_ss.male_daily_survival"]);
});

test("L48: the filter ignores case and spaces at the ends, and an empty text keeps all", () => {
  assert.equal(filterConstants(listed(ALL), "  DAILY_SURVIVAL ").length, 2);
  assert.equal(filterConstants(listed(ALL), "").length, listed(ALL).length);
});

test("the constants are grouped by their section; a species row is its own group", () => {
  assert.equal(groupOf("adults.daily_mort_basal"), "adults");
  assert.equal(groupOf("species.coluzzii.male_daily_survival"), "species.coluzzii");
  assert.equal(groupOf("version"), "version");
});

test("the list leaves out the tables and the species.active aliases (listed under their own row)", () => {
  const paths = listed(ALL).map((c) => c.path);
  assert.ok(!paths.includes("species.coluzzii"));
  assert.ok(!paths.includes("species.active.male_daily_survival"));
  assert.ok(paths.includes("species.coluzzii.male_daily_survival"));
});

test("an edit is offered in idle and paused, and refused with the engine's reason otherwise", () => {
  const c = entry("adults.daily_mort_basal");
  assert.deepEqual(editStateOf(c, "idle", 0), { editable: true, reason: null });
  assert.deepEqual(editStateOf(c, "paused", 10), { editable: true, reason: null });
  assert.deepEqual(editStateOf(c, "running", 4), { editable: false, reason: "the simulation is running" });
  assert.deepEqual(editStateOf(c, "pausing", 4), { editable: false, reason: "the simulation is running" });
  assert.equal(editStateOf(c, "finished", 30).reason, "the simulation has finished");
  assert.equal(editStateOf(c, "failed", 3).reason, "the simulation has failed");
});

test("an engine refusal is the reason shown, and an initial condition is refused after day 0", () => {
  const unused = ALL.find((c) => c.path === "geodesy.metres_per_deg_lat")!;
  assert.equal(editStateOf(unused, "idle", 0).reason, "no reader of it reaches the state or an output");
  const init = ALL.find((c) => c.path === "transmission.initial_vector_infected_frac")!;
  assert.equal(editStateOf(init, "idle", 0).editable, true);
  assert.equal(editStateOf(init, "paused", 10).reason, "initial condition: only before the first day");
});

test("a typed value is parsed in the engine's type; a wrong one is refused in domain words", () => {
  assert.deepEqual(parseValue({ type: "number" }, " 0.65 "), { ok: true, value: 0.65 });
  assert.deepEqual(parseValue({ type: "integer" }, "12"), { ok: true, value: 12 });
  assert.equal(parseValue({ type: "integer" }, "1.5").ok, false);
  assert.equal(parseValue({ type: "number" }, "").ok, false);
  assert.deepEqual(parseValue({ type: "boolean" }, "true"), { ok: true, value: true });
  assert.deepEqual(parseValue({ type: "list" }, "[0.1, 0.2]"), { ok: true, value: [0.1, 0.2] });
  const bad = parseValue({ type: "list" }, "0.1, 0.2");
  assert.equal(bad.ok, false);
  assert.match(bad.ok ? "" : bad.reason, /a list of numbers is required/);
});

test("the values are shown as the panel writes them", () => {
  assert.equal(showValue(0.773), "0.773");
  assert.equal(showValue([0.02, 0.1]), "[0.02, 0.1]");
  assert.equal(showValue(true), "true");
  assert.equal(showValue(null), "—");
});

test("every constant of the configuration has its unit and description, and the stated ranges are the engine's", () => {
  // only the list of the habitat types has no comment in the configuration (its unit is none)
  const withoutUnit = Object.entries(CONSTANT_META).filter(([, m]) => m.unit === "").map(([p]) => p);
  assert.deepEqual(withoutUnit, ["habitat_types.types"]);
  assert.equal(META["species.coluzzii.male_daily_survival"]?.range, "0 a 1");
  assert.ok(Object.keys(META).length >= 400);
});

test("the panel lists the constants of the state, and a text in the filter hides the rows that do not match", async () => {
  const { document } = parseHTML('<!doctype html><html><body><main id="app"></main></body></html>');
  const doc = document as unknown as Document;
  const backend = new MockBackend({ tickMs: 0, rows: 4, cols: 5 });
  await backend.launch({ region: "accra-coastal-test", year: 2024, month: 1, seed: 1, days: 30 });
  const panel = mountConstantsPanel(doc, backend, { onError: () => undefined, onAnswered: () => undefined });
  doc.body.append(panel.element);
  for (let i = 0; i < 20 && doc.querySelectorAll("li[data-path]").length === 0; i++) {
    await new Promise((r) => setTimeout(r, 10));
  }
  const rows = [...doc.querySelectorAll<HTMLElement>("li[data-path]")];
  assert.ok(rows.length >= 3, `the panel lists the constants of the state (${rows.length})`);
  const filter = doc.querySelector<HTMLInputElement>('[aria-label="filter constants"]');
  assert.ok(filter);
  filter.value = "survival";
  filter.dispatchEvent(new (doc.defaultView as unknown as typeof globalThis).Event("input"));
  const shown = rows.filter((li) => !li.hidden).map((li) => li.getAttribute("data-path"));
  assert.deepEqual(shown, ["species.coluzzii.male_daily_survival"]);
  panel.destroy();
});

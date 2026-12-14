import { test } from "node:test";
import assert from "node:assert/strict";
import { DAYS_RANGE, FIELDS, defaults, notLiveFault, optionLabel, parseForm, type LaunchOptions } from "./options.ts";

// The flags of `malariasim abm` (mal-core/src/mal_core/cli.py, `abm`) with their defaults, as the command line has them:
// None becomes "" (the form's "not given"). `--print-engine-config` is the bridge's own mode, not a launch option.
const CLI_DEFAULTS: Record<string, string | number | boolean> = {
  year: 2024, month: 1, seed: 1, days: 30, n_rollouts: 1, snapshot_every: 1, cohort_log: "", timeout: "",
  output_dir: "runs/abm", data_root: "", scenario: "", bbox: "", gif: false, gif_every: 1, gif_fps: 6, gif_max_width: 1280,
  compile: false, clean: false, worktree: "", seeding_mode: "random-viable", seed_adults_per_patch: 30,
  seed_immatures_per_patch: 270, host_seeding_radius_km: 5, n_detections: 3, n_adults_per_detection: 50,
  n_larvae_per_detection: 30, detection_points: "", detection_radius_km: 5, enable_transmission: false, debug: false,
  transmission_snapshot_every: 0, human_seeding_mode: "random-viable", human_outbreak_day: 0, human_outbreak_foci: 3,
  human_outbreak_cases: 50, human_min_cell_pop: 50, human_foci_coords: "", human_cluster_radius_km: 0,
  human_outbreak_min_density: 0, human_cluster_max_core_pop: 0, initial_human_prevalence: "",
  initial_vector_infected_frac: "", beta_hv: "", beta_vh: "", human_incubation_days: "", human_infectious_days: "",
  immunity_duration_days: "", enable_immunity: false,
};
// The options that are not flags of `malariasim abm`: the region (`--aoi`, no default) and the engine's keys.
const EXTRA_KEYS = ["region", "threads", "population_limit"];
// The flags a live simulation cannot take (plan section 7): offered, refused at launch unless at their default.
const NOT_LIVE = ["n_rollouts", "gif", "cohort_log", "timeout", "output_dir", "gif_every", "gif_fps", "gif_max_width",
  "compile", "clean", "worktree", "debug"];

const raw = (o: LaunchOptions): Record<string, string | boolean> =>
  Object.fromEntries(Object.entries(o).map(([k, v]) => [k, typeof v === "boolean" ? v : String(v)]));

test("the form offers every flag of `malariasim abm`, once", () => {
  const keys = FIELDS.map((x) => x.key);
  assert.equal(new Set(keys).size, keys.length, "keys are unique");
  const labels = FIELDS.map((x) => x.label);
  assert.equal(new Set(labels).size, labels.length, "labels are unique");
  assert.deepEqual([...keys].sort(), [...Object.keys(CLI_DEFAULTS), ...EXTRA_KEYS].sort());
});

test("the defaults are those of `malariasim abm` (threads and population limit: the engine's own)", () => {
  const d = defaults();
  for (const [key, value] of Object.entries(CLI_DEFAULTS)) assert.equal(d[key], value, key);
  assert.equal(d["region"], "ghana");
  assert.equal(d["threads"], 1);
  assert.equal(d["population_limit"], 0);
});

test("the options not available live are marked, and only those", () => {
  const marked = FIELDS.filter((x) => x.notLive === true).map((x) => x.key).sort();
  assert.deepEqual(marked, [...NOT_LIVE].sort());
});

test("a form with the defaults parses to the defaults, the blank advanced options left out", () => {
  const parsed = parseForm(raw(defaults()));
  assert.ok("options" in parsed);
  const o = parsed.options;
  assert.equal(o["days"], 30);
  assert.equal(o["enable_immunity"], false);
  for (const key of ["timeout", "beta_hv", "initial_human_prevalence", "scenario"]) assert.equal(key in o, false, key);
});

test("validation: whole numbers, ranges and the days of the engine", () => {
  const base = raw(defaults());
  const fault = (over: Record<string, string | boolean>) => {
    const r = parseForm({ ...base, ...over });
    assert.ok("error" in r, JSON.stringify(over));
    return r.error;
  };
  assert.deepEqual(fault({ days: "0" }), { reason: "days must be at least 1", option: "days" });
  assert.deepEqual(fault({ days: "732" }), { reason: "days must be at most 731", option: "days" });
  assert.equal(fault({ days: "2.5" }).option, "days");
  assert.equal(fault({ human_incubation_days: "1.5" }).option, "human incubation days");
  assert.equal(fault({ region: "" }).option, "region");
  // as the command line: no range is invented for the options it does not check (the engine decides)
  const ok = parseForm({ ...base, days: String(DAYS_RANGE.max), initial_human_prevalence: "0.25", beta_hv: "1.5" });
  assert.ok("options" in ok);
  assert.equal(ok.options["initial_human_prevalence"], 0.25);
  assert.equal(ok.options["beta_hv"], 1.5);
});

test("an option not available live is refused unless it is at its default", () => {
  const d = defaults();
  assert.equal(notLiveFault(d), null);
  assert.equal(notLiveFault({ ...d, output_dir: "runs/abm" }), null);
  assert.equal(notLiveFault({ ...d, compile: true })?.option, "compile");
  assert.equal(notLiveFault({ ...d, output_dir: "elsewhere" })?.option, "output dir");
  assert.equal(notLiveFault({ ...d, gif_every: 3 })?.option, "gif every");
  assert.equal(notLiveFault({ ...d, timeout: 60 })?.option, "timeout");
  assert.equal(notLiveFault({ ...d, cohort_log: "" }), null);
  assert.equal(notLiveFault({ ...d, debug: true })?.reason, "debug is not available in the live simulation");
  assert.equal(notLiveFault({ ...d, n_rollouts: 3 })?.option, "rollouts");
});

test("option names: the form's label for a key, the key with spaces otherwise", () => {
  assert.equal(optionLabel("n_rollouts"), "rollouts");
  assert.equal(optionLabel("enable_transmission"), "transmission");
  assert.equal(optionLabel("human_outbreak_cases"), "human outbreak cases");
  assert.equal(optionLabel("gif_max_width"), "gif max width");
  assert.equal(optionLabel(undefined), undefined);
});

// --- the launch options given to the app at start (`--options`) -------------------------------------------

import { formValuesFor } from "./options.ts";

test("given options become the form's raw values: text and numbers as text, switches as booleans", () => {
  const got = formValuesFor({ region: "accra-coastal-test", days: 12, seed: 7.0, enable_transmission: true, bbox: "" });
  assert.deepEqual("values" in got ? got.values : null, {
    region: "accra-coastal-test", days: "12", seed: "7", enable_transmission: true, bbox: "",
  });
});

test("a null is not given: the form keeps its default", () => {
  const got = formValuesFor({ days: null, region: "ghana" });
  assert.deepEqual("values" in got ? got.values : null, { region: "ghana" });
});

test("a key that is not a launch option is refused, naming it", () => {
  assert.deepEqual(formValuesFor({ daysz: 3 }), { error: { reason: "is not a launch option", option: "daysz" } });
});

test("a value of the wrong kind is refused, naming its option", () => {
  assert.deepEqual(formValuesFor({ enable_transmission: "yes" }), {
    error: { reason: "transmission must be true or false", option: "transmission" },
  });
  const list = formValuesFor({ days: [1, 2] });
  assert.ok("error" in list && list.error.option === "days" && list.error.reason.includes("a list"));
});

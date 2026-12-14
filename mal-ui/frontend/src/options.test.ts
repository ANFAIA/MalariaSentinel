import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  DAYS_RANGE, FIELDS, defaults, notLiveFault, optionLabel, parseBbox, parseDetectionPoints, parseForm, phraseOf,
  validFoci, valueFault, type Field, type LaunchOptions,
} from "./options.ts";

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
  // the words of the command's rules (option-rules.json, the same message as `malariasim abm`)
  assert.deepEqual(fault({ days: "0" }), { reason: "days must be a whole number from 1 to 731", option: "days" });
  assert.deepEqual(fault({ days: "732" }), { reason: "days must be a whole number from 1 to 731", option: "days" });
  assert.equal(fault({ days: "2.5" }).option, "days");
  assert.equal(fault({ human_incubation_days: "1.5" }).option, "human incubation days");
  assert.equal(fault({ region: "" }).option, "region");
  // the command refuses these too (a probability above 1, a negative count): the form shows the same refusal
  assert.deepEqual(fault({ beta_hv: "1.5" }), { reason: "beta hv must be a number from 0 to 1", option: "beta hv" });
  assert.deepEqual(fault({ human_outbreak_cases: "-4" }),
    { reason: "human outbreak cases must be a number at least 0", option: "human outbreak cases" });
  const ok = parseForm({ ...base, days: String(DAYS_RANGE.max), initial_human_prevalence: "0.25", beta_hv: "0.5" });
  assert.ok("options" in ok);
  assert.equal(ok.options["initial_human_prevalence"], 0.25);
  assert.equal(ok.options["beta_hv"], 0.5);
});

test("the explicit seeding modes need their points, the bounding box and the points are read as the command reads them", () => {
  const base = raw(defaults());
  const fault = (over: Record<string, string | boolean>) => {
    const r = parseForm({ ...base, ...over });
    assert.ok("error" in r, JSON.stringify(over));
    return r.error;
  };
  assert.deepEqual(fault({ seeding_mode: "explicit" }),
    { reason: "detection points must have at least one point for the explicit seeding mode", option: "detection points" });
  assert.deepEqual(fault({ human_seeding_mode: "explicit" }),
    { reason: "human foci coords must have at least one focus for the explicit human seeding mode", option: "human foci coords" });
  assert.equal(fault({ detection_points: "banana" }).option, "detection points");
  assert.equal(fault({ bbox: "1,2,3" }).option, "bbox");
  assert.equal(fault({ human_foci_coords: "xx" }).option, "human foci coords");
  assert.equal(fault({ seeding_mode: "banana" }).reason, "seeding mode must be one of random-viable, uniform, explicit, host-weighted");
  assert.equal("options" in parseForm({ ...base, seeding_mode: "explicit", detection_points: "5.6,-0.2;5.7,-0.1" }), true);
});

test("the text grammars: a bounding box, the detection points and the foci as the command reads them", () => {
  assert.deepEqual(parseBbox("-0.45,5.5,0.1,6.0"), [-0.45, 5.5, 0.1, 6.0]);
  assert.equal(parseBbox("0,0,0,1"), null);
  assert.equal(parseBbox("1,2,3"), null);
  assert.equal(parseBbox("x,0,1,1"), null);
  assert.equal(parseBbox("1,,3,4"), null);
  assert.deepEqual(parseDetectionPoints("5.6,-0.2;5.7,-0.1"), [[5.6, -0.2], [5.7, -0.1]]);
  for (const bad of ["banana", "5.6", "5.6,-0.2;", "91,0", "0,181", "nan,0", "1,2,3", "inf,0"]) {
    assert.equal(parseDetectionPoints(bad), null, bad);
  }
  for (const ok of ["10,12:50;20,30", "3,4", "0,0:0.5"]) assert.equal(validFoci(ok), true, ok);
  for (const bad of ["xx", "-1,2", "1,2;", "1,2:x"]) assert.equal(validFoci(bad), false, bad);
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

// --- the value rules: the form mirrors the command (`malariasim abm --print-option-rules`) ---------------------

interface Rule { option: string; kind: string; min: number | null; max: number | null; choices: string[] | null; text: string }
// option-rules.json is the output of `malariasim abm --print-option-rules` (mal-core tests keep it equal to the command)
const RULES = JSON.parse(readFileSync(new URL("./option-rules.json", import.meta.url), "utf8")) as Record<string, Rule>;
const RULED = FIELDS.filter((x) => x.min !== undefined || x.max !== undefined || x.choices !== undefined
  || ["bbox", "detection_points", "human_foci_coords"].includes(x.key));

test("every rule of the command is a field of the form, and every bounded field has its rule", () => {
  const fieldKeys = new Set(FIELDS.map((x) => x.key));
  for (const key of Object.keys(RULES)) assert.ok(fieldKeys.has(key), `${key} has no field`);
  assert.deepEqual(RULED.map((x) => x.key).sort(), Object.keys(RULES).sort());
});

test("the form's bounds, choices, labels and words are the command's", () => {
  for (const fld of RULED) {
    const rule = RULES[fld.key];
    assert.ok(rule, fld.key);
    assert.equal(fld.label, rule.option, fld.key);
    assert.equal(fld.min ?? null, rule.min, `${fld.key} min`);
    assert.equal(fld.max ?? null, rule.max, `${fld.key} max`);
    assert.deepEqual(fld.choices ? [...fld.choices] : null, rule.choices, `${fld.key} choices`);
    assert.equal(phraseOf(fld), rule.text, `${fld.key} words`);
  }
});

/** A value the rule refuses, for a field: one below its minimum, one above its maximum, or a word that is not a choice. */
function refusedValue(fld: Field): string | number {
  if (fld.choices !== undefined) return "banana";
  if (fld.key === "bbox") return "1,2,3";
  if (fld.key === "detection_points") return "banana";
  if (fld.key === "human_foci_coords") return "xx";
  if (fld.min !== undefined) return fld.min - 1;
  return (fld.max ?? 0) + 1;
}

test("each rule refuses its bad value with the command's message, naming the option", () => {
  for (const fld of RULED) {
    const bad = refusedValue(fld);
    const fault = valueFault({ [fld.key]: bad });
    assert.deepEqual(fault, { reason: `${fld.label} must be ${RULES[fld.key]?.text}`, option: fld.label }, fld.key);
  }
});

test("a refusal of the options that need each other names the option that is missing", () => {
  assert.equal(valueFault({ seeding_mode: "explicit", detection_points: "" })?.option, "detection points");
  assert.equal(valueFault({ human_seeding_mode: "explicit" })?.option, "human foci coords");
  assert.equal(valueFault({ seeding_mode: "uniform" }), null);
});

test("the seeding modes are the command's, in its order", () => {
  const seeding = FIELDS.find((x) => x.key === "seeding_mode");
  assert.deepEqual(seeding?.choices, RULES["seeding_mode"]?.choices);
  assert.deepEqual(FIELDS.find((x) => x.key === "human_seeding_mode")?.choices, RULES["human_seeding_mode"]?.choices);
});

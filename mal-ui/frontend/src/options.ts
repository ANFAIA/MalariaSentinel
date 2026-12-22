// Launch options: the form fields (one per flag of `malariasim abm`, plus the engine's `threads` and `population_limit`),
// their defaults (the defaults of the command line), their help texts and the value rules the form mirrors.
// The rules are the command's (mal-core/src/mal_core/abm/option_rules.py): `malariasim abm --print-option-rules` prints
// them, and option-rules.json (that output, in this folder) is compared with these fields by options.test.ts.
// Contract section 5 lists the same fields as a table.

export type OptionValue = string | number | boolean;
export type LaunchOptions = Record<string, OptionValue>;

export type FieldKind = "text" | "int" | "float" | "bool";

export interface Field {
  /** Key in the launch options (contract section 5 / flag of `malariasim abm`, snake_case). */
  readonly key: string;
  /** aria-label of the input (contract section 4). */
  readonly label: string;
  readonly kind: FieldKind;
  /** The default of the flag of `malariasim abm`; "" on a text or number field means "not given" (the engine default). */
  readonly def: OptionValue;
  readonly help: string;
  readonly advanced: boolean;
  readonly min?: number;
  readonly max?: number;
  /** The values the option takes (datalist; the rule refuses any other value). */
  readonly choices?: readonly string[];
  readonly required?: boolean;
  /**
   * An option a live simulation cannot take (plan section 7). It is offered in the form; a value other than its
   * default is refused at launch, naming the option (contract section 3, L5).
   */
  readonly notLive?: true;
}

export const SEEDING_MODES = ["random-viable", "uniform", "explicit", "host-weighted"] as const;
export const HUMAN_SEEDING_MODES = ["random-viable", "explicit", "uniform-legacy", "none"] as const;
/** The days the engine takes (`malariasim abm`: 1 to 731). */
export const DAYS_RANGE = { min: 1, max: 731 } as const;

// the bounds of the rules, the numbers of option_rules.py
const INT32_MAX = 2147483647;
const COUNT_MAX = 1e9;
const POPULATION_MAX = 9e18;
const TINY = 1e-12; // a radius: greater than zero, as the engine takes it

const f = (
  key: string, label: string, kind: FieldKind, def: OptionValue, help: string, extra: Partial<Field> = {},
): Field => ({ key, label, kind, def, help, advanced: false, ...extra });
const adv = (
  key: string, label: string, kind: FieldKind, def: OptionValue, help: string, extra: Partial<Field> = {},
): Field => f(key, label, kind, def, help, { ...extra, advanced: true });
const off = (
  key: string, label: string, kind: FieldKind, def: OptionValue, help: string, extra: Partial<Field> = {},
): Field => adv(key, label, kind, def, `${help} Not available live: rejected at launch unless left at its default.`,
  { ...extra, notLive: true });

export const FIELDS: readonly Field[] = [
  // --- the basic fields ---------------------------------------------------------------------------------
  f("region", "region", "text", "ghana", "Area of interest (AOI) slug, e.g. ghana or accra-coastal-test.", { required: true }),
  f("year", "year", "int", 2024, "Simulation start year.", { min: 1900, max: 2100 }),
  f("month", "month", "int", 1, "Simulation start month (1 to 12).", { min: 1, max: 12 }),
  f("seed", "seed", "int", 1, "PRNG seed (0 to 2147483647); the same seed gives the same run.", { min: 0, max: INT32_MAX }),
  f("days", "days", "int", 30, "Simulation duration in days (1 to 731).", { min: DAYS_RANGE.min, max: DAYS_RANGE.max }),
  f("threads", "threads", "int", 1, "Engine threads (0 = automatic).", { min: 0, max: 4096 }),
  f("seeding_mode", "seeding mode", "text", "random-viable",
    "Initial mosquito seeding: uniform, random-viable, explicit or host-weighted.", { choices: SEEDING_MODES, required: true }),
  f("enable_transmission", "transmission", "bool", false, "Enable the spatial malaria transmission model (--enable-transmission)."),
  f("population_limit", "population limit", "int", 0, "Operational population limit; the engine breaks above it. 0 = no limit.",
    { min: 0, max: POPULATION_MAX }),
  f("n_rollouts", "rollouts", "int", 1, "Parallel rollouts (--n-rollouts). Only 1 is supported live; more is rejected at launch.",
    { min: 1, notLive: true }),
  f("gif", "gif", "bool", false, "Render a GIF of the run (--gif). Not available live; rejected at launch.", { notLive: true }),

  // --- the advanced fields: every other flag of `malariasim abm`, in the order of its help --------------
  adv("bbox", "bbox", "text", "", "Custom AOI bounding box 'lon_min,lat_min,lon_max,lat_max' (needed for regions outside the catalogue)."),
  adv("data_root", "data root", "text", "", "Root folder containing the AOI manifest (empty = default data folder)."),
  adv("scenario", "scenario", "text", "", "Scenario id (e.g. E01A): runs the manifest key scenario:<id>. Must be declared in the AOI manifest."),
  adv("snapshot_every", "snapshot every", "int", 1, "Snapshot interval in days (0 = final only).", { min: 0, max: COUNT_MAX }),
  off("cohort_log", "cohort log", "text", "", "Daily cohort JSON path (--cohort-log)."),
  off("timeout", "timeout", "int", "", "Subprocess timeout in seconds (--timeout)."),
  off("output_dir", "output dir", "text", "runs/abm", "Output directory for simulation results (--output-dir)."),
  off("gif_every", "gif every", "int", 1, "Emit one GIF frame every N simulated days (--gif-every).", { min: 1, max: 100000 }),
  off("gif_fps", "gif fps", "int", 6, "GIF playback rate in frames per second (--gif-fps).", { min: 1, max: 120 }),
  off("gif_max_width", "gif max width", "int", 1280, "GIF canvas width in pixels (--gif-max-width).", { min: 1, max: 8192 }),
  off("compile", "compile", "bool", false, "Compile the C++ ABM engine (--compile)."),
  off("clean", "clean", "bool", false, "Clean the build directory before compiling (--clean)."),
  off("worktree", "worktree", "text", "", "Path to a gawt worktree for an isolated compile and run (--worktree)."),
  off("debug", "debug", "bool", false, "Write the per-day debug Parquet files (--debug)."),
  adv("seed_adults_per_patch", "seed adults per patch", "int", 30, "Uniform mode: adult mosquitoes seeded per candidate patch.",
    { min: 0, max: COUNT_MAX }),
  adv("seed_immatures_per_patch", "seed immatures per patch", "int", 270,
    "Uniform mode: immatures (eggs, larvae and pupae) seeded per candidate patch.", { min: 0, max: COUNT_MAX }),
  adv("host_seeding_radius_km", "host seeding radius km", "float", 5,
    "Host-weighted mode: radius (km) around each patch to weight host abundance. Greater than 0.", { min: TINY }),
  adv("n_detections", "n detections", "int", 3, "Number of patches to seed (random-viable and host-weighted modes).",
    { min: 0, max: COUNT_MAX }),
  adv("n_adults_per_detection", "n adults per detection", "int", 50, "Adult mosquitoes per seeded patch.", { min: 0, max: COUNT_MAX }),
  adv("n_larvae_per_detection", "n larvae per detection", "int", 30, "Larvae per seeded patch.", { min: 0, max: COUNT_MAX }),
  adv("detection_points", "detection points", "text", "", "Explicit mode: 'lat,lon;lat,lon;...' (at least one point)."),
  adv("detection_radius_km", "detection radius km", "float", 5,
    "Explicit mode: max snap distance (km) from each point to the nearest habitat patch. Greater than 0.", { min: TINY }),
  adv("transmission_snapshot_every", "transmission snapshot every", "int", 0,
    "Transmission snapshot interval in days (0 = final only).", { min: 0 }),
  adv("human_seeding_mode", "human seeding mode", "text", "random-viable",
    "Human infection seeding: random-viable, explicit, uniform-legacy or none.", { choices: HUMAN_SEEDING_MODES }),
  adv("human_outbreak_day", "human outbreak day", "int", 0, "Day of the human outbreak (e.g. 60 for a two-month warm-up).", { min: 0 }),
  adv("human_outbreak_foci", "human outbreak foci", "int", 3, "Number of random outbreak foci.", { min: 0 }),
  adv("human_outbreak_cases", "human outbreak cases", "float", 50, "Infectious human cases seeded per focus.", { min: 0 }),
  adv("human_min_cell_pop", "human min cell pop", "float", 50, "Minimum cell population to qualify as a candidate focus.", { min: 0 }),
  adv("human_foci_coords", "human foci coords", "text", "",
    "Explicit foci coordinates 'r1,c1:N1;r2,c2:N2' (needed by the explicit human seeding mode)."),
  adv("human_cluster_radius_km", "human cluster radius km", "float", 0,
    "Concentrated outbreak: radius (km) of one spatial cluster of cases. 0 = independent foci.", { min: 0 }),
  adv("human_outbreak_min_density", "human outbreak min density", "float", 0,
    "Adaptive trigger: adult mosquitoes per cell the best cell must reach before the outbreak. 0 = the exact day.", { min: 0 }),
  adv("human_cluster_max_core_pop", "human cluster max core pop", "float", 0,
    "Cap on the population of a cluster core (denser cells are not cores). 0 = no cap.", { min: 0 }),
  adv("initial_human_prevalence", "initial human prevalence", "float", "",
    "Initial infectious fraction of the human population (uniform-legacy mode), 0 to 1. Empty = model_constants.yaml.",
    { min: 0, max: 1 }),
  adv("initial_vector_infected_frac", "initial vector infected frac", "float", "",
    "Initial infectious fraction of the female mosquitoes, 0 to 1. Empty = model_constants.yaml.", { min: 0, max: 1 }),
  adv("beta_hv", "beta hv", "float", "",
    "Human-to-vector transmission probability per bite, 0 to 1. Empty = model_constants.yaml.", { min: 0, max: 1 }),
  adv("beta_vh", "beta vh", "float", "",
    "Vector-to-human transmission probability per bite, 0 to 1. Empty = model_constants.yaml.", { min: 0, max: 1 }),
  adv("human_incubation_days", "human incubation days", "int", "",
    "Human intrinsic incubation period in days. Empty = model_constants.yaml.", { min: 1, max: 1e6 }),
  adv("human_infectious_days", "human infectious days", "int", "",
    "Human infectious duration in days. Empty = model_constants.yaml.", { min: 1, max: 1e6 }),
  adv("enable_immunity", "immunity", "bool", false, "Enable temporary human immunity waning (--enable-immunity)."),
  adv("immunity_duration_days", "immunity duration days", "int", "",
    "Duration of temporary human immunity in days. Empty = model_constants.yaml.", { min: 1, max: 1e6 }),
];

/** Option names as the user sees them (aria-label); used to normalise the option an error names. */
const LABEL_OF_KEY: Record<string, string> = Object.fromEntries(FIELDS.map((x) => [x.key, x.label]));

export function optionLabel(name: string | undefined): string | undefined {
  if (name === undefined) return undefined;
  return LABEL_OF_KEY[name] ?? name.replaceAll("_", " ");
}

export function defaults(): LaunchOptions {
  return Object.fromEntries(FIELDS.map((x) => [x.key, x.def]));
}

export interface FormError { readonly reason: string; readonly option: string }

// --- the value rules (the same refusals and words as option_rules.py) ----------------------------------------

/** The rule of a text option, in words (the form's and the command's). */
const TEXT_PHRASE: Readonly<Record<string, string>> = {
  bbox: "four numbers W,S,E,N with W < E and S < N",
  detection_points: "pairs lat,lon separated by ';' (latitude -90 to 90, longitude -180 to 180)",
  human_foci_coords: "cells row,col or row,col:cases separated by ';' (e.g. 10,12:50;20,30)",
};

/** A bound as the command writes it: `1000000000`, `0.5`, `1e-12`. */
const bound = (x: number): string => String(x);

/** What the value of a field must be, in words: the message of its refusal is `<label> must be <this>`. */
export function phraseOf(fld: Field): string {
  if (fld.kind === "int" || fld.kind === "float") {
    const base = fld.kind === "int" ? "a whole number" : "a number";
    if (fld.min !== undefined && fld.max !== undefined) return `${base} from ${bound(fld.min)} to ${bound(fld.max)}`;
    if (fld.min !== undefined) return `${base} at least ${bound(fld.min)}`;
    return `${base} at most ${bound(fld.max ?? 0)}`;
  }
  if (fld.choices !== undefined) return `one of ${fld.choices.join(", ")}`;
  return TEXT_PHRASE[fld.key] ?? "";
}

/** The fields that have a value rule (the ones the command also checks). */
function isRuled(fld: Field): boolean {
  return fld.min !== undefined || fld.max !== undefined || fld.choices !== undefined || fld.key in TEXT_PHRASE;
}

// a number written in a text option: the expression of option_rules.py, so both sides accept the same texts
const NUMBER_TEXT = /^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$/;
// one focus: `row,col` or `row,col:cases`
const FOCUS = /^\s*\d+\s*,\s*\d+\s*(?::\s*(?:\d+(?:\.\d*)?|\.\d+)\s*)?$/;

function numberText(text: string): number | null {
  const t = text.trim();
  if (!NUMBER_TEXT.test(t)) return null;
  const n = Number(t);
  return Number.isFinite(n) ? n : null;
}

/** `W,S,E,N` as four numbers with W < E and S < N, or null. */
export function parseBbox(value: string): number[] | null {
  const parts = value.split(",");
  if (parts.length !== 4) return null;
  const nums: number[] = [];
  for (const part of parts) {
    const n = numberText(part);
    if (n === null) return null;
    nums.push(n);
  }
  const [west = NaN, south = NaN, east = NaN, north = NaN] = nums;
  return west < east && south < north ? nums : null;
}

/** `lat,lon;lat,lon` as [lat, lon] pairs, or null when a point is malformed or out of the globe. */
export function parseDetectionPoints(value: string): number[][] | null {
  const points: number[][] = [];
  for (const token of value.split(";")) {
    const parts = token.split(",");
    if (parts.length !== 2) return null;
    const lat = numberText(parts[0] ?? "");
    const lon = numberText(parts[1] ?? "");
    if (lat === null || lon === null || lat < -90 || lat > 90 || lon < -180 || lon > 180) return null;
    points.push([lat, lon]);
  }
  return points;
}

/** `row,col` or `row,col:cases` separated by ';' (the engine's grammar). */
export function validFoci(value: string): boolean {
  return value.split(";").every((token) => FOCUS.test(token));
}

const isBlank = (v: OptionValue | undefined): boolean => v === undefined || (typeof v === "string" && v.trim() === "");

/** True when the value of a field breaks its rule. */
function breaks(fld: Field, v: OptionValue): boolean {
  if (fld.kind === "int" || fld.kind === "float") {
    if (typeof v !== "number" || !Number.isFinite(v)) return true;
    if (fld.kind === "int" && !Number.isInteger(v)) return true;
    return (fld.min !== undefined && v < fld.min) || (fld.max !== undefined && v > fld.max);
  }
  if (fld.choices !== undefined) return !fld.choices.includes(String(v));
  switch (fld.key) {
    case "bbox": return parseBbox(String(v)) === null;
    case "detection_points": return parseDetectionPoints(String(v)) === null;
    case "human_foci_coords": return !validFoci(String(v));
    default: return false;
  }
}

/**
 * Every value of the options that breaks a rule of the command, in the order of the fields. The messages are the
 * command's: the form shows them and the mock backend uses them too. A blank value is "not given" (the engine's default).
 */
export function valueFaults(o: Readonly<Record<string, OptionValue | undefined>>): FormError[] {
  const faults: FormError[] = [];
  for (const fld of FIELDS) {
    const v = o[fld.key];
    if (!isRuled(fld) || isBlank(v) || v === undefined) continue;
    if (breaks(fld, v)) faults.push({ reason: `${fld.label} must be ${phraseOf(fld)}`, option: fld.label });
  }
  if (o["seeding_mode"] === "explicit" && isBlank(o["detection_points"])) {
    faults.push({ reason: "detection points must have at least one point for the explicit seeding mode", option: "detection points" });
  }
  if (o["human_seeding_mode"] === "explicit" && isBlank(o["human_foci_coords"])) {
    faults.push({
      reason: "human foci coords must have at least one focus for the explicit human seeding mode",
      option: "human foci coords",
    });
  }
  return faults;
}

/** The first value of the options that breaks a rule of the command, or null (`valueFaults`). */
export function valueFault(o: Readonly<Record<string, OptionValue | undefined>>): FormError | null {
  return valueFaults(o)[0] ?? null;
}

/**
 * The first option that a live simulation cannot take and that is not at its default (`notLive` fields), or null.
 * The backend applies the same rule; the mock backend uses this function.
 */
export function notLiveFault(o: LaunchOptions): FormError | null {
  for (const fld of FIELDS) {
    if (fld.notLive !== true) continue;
    const v = o[fld.key];
    if (v === undefined || v === "" || v === fld.def) continue;
    return { reason: `${fld.label} is not available in the live simulation`, option: fld.label };
  }
  return null;
}

/**
 * The launch options given to the app at start (`--options`, contract section 3), as the form's raw values: a text or
 * number option becomes its text, a switch its boolean. A key that is not a form field, or a value of the wrong kind,
 * is the fault (named by its option). `null` and `undefined` mean "not given": the form keeps its default.
 */
export function formValuesFor(given: Readonly<Record<string, unknown>>): { values: Record<string, string | boolean> } | { error: FormError } {
  const values: Record<string, string | boolean> = {};
  for (const [key, v] of Object.entries(given)) {
    const fld = FIELDS.find((x) => x.key === key);
    if (fld === undefined) return { error: { reason: "is not a launch option", option: key } };
    if (v === null || v === undefined) continue;
    if (fld.kind === "bool") {
      if (typeof v !== "boolean") return { error: { reason: `${fld.label} must be true or false`, option: fld.label } };
      values[key] = v;
      continue;
    }
    if (typeof v !== "string" && typeof v !== "number") {
      return { error: { reason: `${fld.label} must be a value, not ${Array.isArray(v) ? "a list" : typeof v}`, option: fld.label } };
    }
    values[key] = String(v);
  }
  return { values };
}

/**
 * Every fault of the form at once (U8): the values the fields cannot take (a blank required field, a text that is not a
 * number), then the value rules of the command. `options` holds the values that parsed; `errors` is in field order.
 */
export function checkForm(raw: Readonly<Record<string, string | boolean>>): { options: LaunchOptions; errors: FormError[] } {
  const options: LaunchOptions = {};
  const errors: FormError[] = [];
  for (const fld of FIELDS) {
    const v = raw[fld.key];
    if (fld.kind === "bool") {
      options[fld.key] = v === true;
      continue;
    }
    const text = String(v ?? "").trim();
    if (text === "") {
      if (fld.required === true) errors.push({ reason: `${fld.label} is required`, option: fld.label });
      else if (!fld.advanced) errors.push({ reason: `${fld.label} needs a value`, option: fld.label });
      continue; // an untouched advanced option: the engine default applies
    }
    if (fld.kind === "text") {
      options[fld.key] = text;
      continue;
    }
    const n = Number(text);
    if (!Number.isFinite(n) || (fld.kind === "int" && !Number.isInteger(n))) {
      errors.push({ reason: `${fld.label} must be ${phraseOf(fld)}`, option: fld.label });
      continue;
    }
    options[fld.key] = n;
  }
  errors.push(...valueFaults(options));
  return { options, errors };
}

/**
 * Parse the raw text/checked values of the form into options; the first fault is returned (`checkForm` has them all).
 */
export function parseForm(raw: Readonly<Record<string, string | boolean>>): { options: LaunchOptions } | { error: FormError } {
  const { options, errors } = checkForm(raw);
  const first = errors[0];
  return first === undefined ? { options } : { error: first };
}

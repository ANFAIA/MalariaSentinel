// Launch options: the form fields (one per flag of `malariasim abm` that makes sense live),
// their defaults, help texts and the validation done in the form itself.

export type OptionValue = string | number | boolean;
export type LaunchOptions = Record<string, OptionValue>;

export type FieldKind = "text" | "int" | "float" | "bool";

export interface Field {
  /** Key in the launch options (contract section 5 / flag of `malariasim abm`, snake_case). */
  readonly key: string;
  /** aria-label of the input (contract section 4). */
  readonly label: string;
  readonly kind: FieldKind;
  readonly def: OptionValue;
  readonly help: string;
  readonly advanced: boolean;
  readonly min?: number;
  readonly max?: number;
  /** Suggested values (datalist); free text is still accepted so the backend can reject it. */
  readonly choices?: readonly string[];
  readonly required?: boolean;
}

export const SEEDING_MODES = ["uniform", "random-viable", "explicit", "host-weighted"] as const;
export const HUMAN_SEEDING_MODES = ["random-viable", "explicit", "uniform-legacy", "none"] as const;

const f = (
  key: string, label: string, kind: FieldKind, def: OptionValue, help: string, extra: Partial<Field> = {},
): Field => ({ key, label, kind, def, help, advanced: false, ...extra });
const adv = (
  key: string, label: string, kind: FieldKind, def: OptionValue, help: string, extra: Partial<Field> = {},
): Field => f(key, label, kind, def, help, { ...extra, advanced: true });

export const FIELDS: readonly Field[] = [
  f("region", "region", "text", "ghana", "Area of interest (AOI) slug, e.g. ghana or accra-coastal-test.", { required: true }),
  f("year", "year", "int", 2024, "Simulation start year.", { min: 1900, max: 2100 }),
  f("month", "month", "int", 1, "Simulation start month (1 to 12).", { min: 1, max: 12 }),
  f("seed", "seed", "int", 1, "PRNG seed; the same seed gives the same run."),
  f("days", "days", "int", 30, "Simulation duration in days (at least 1).", { min: 1 }),
  f("threads", "threads", "int", 1, "Engine threads (at least 1).", { min: 1 }),
  f("seeding_mode", "seeding mode", "text", "random-viable",
    "Initial mosquito seeding: uniform, random-viable, explicit or host-weighted.", { choices: SEEDING_MODES, required: true }),
  f("enable_transmission", "transmission", "bool", false, "Enable the spatial malaria transmission model."),
  f("population_limit", "population limit", "int", 0, "Operational population limit; the engine breaks above it. 0 = no limit.", { min: 0 }),
  f("n_rollouts", "rollouts", "int", 1, "Parallel rollouts. Only 1 is supported live; more is rejected at launch.", { min: 1 }),
  f("gif", "gif", "bool", false, "Render a GIF of the run. Not available live; rejected at launch."),

  adv("bbox", "bbox", "text", "", "Custom AOI bounding box 'lon_min,lat_min,lon_max,lat_max' (needed for regions outside the catalogue)."),
  adv("data_root", "data root", "text", "", "Root folder containing the AOI manifest (empty = default data folder)."),
  adv("seed_adults_per_patch", "seed adults per patch", "int", 30, "Uniform mode: adult mosquitoes seeded per candidate patch.", { min: 0 }),
  adv("seed_immatures_per_patch", "seed immatures per patch", "int", 270, "Uniform mode: immatures seeded per candidate patch.", { min: 0 }),
  adv("host_seeding_radius_km", "host seeding radius km", "float", 5, "Host-weighted mode: radius (km) around each patch to weight host abundance.", { min: 0 }),
  adv("n_detections", "n detections", "int", 3, "Number of patches to seed (random-viable and host-weighted modes).", { min: 0 }),
  adv("n_adults_per_detection", "n adults per detection", "int", 50, "Adult mosquitoes per seeded patch.", { min: 0 }),
  adv("n_larvae_per_detection", "n larvae per detection", "int", 30, "Larvae per seeded patch.", { min: 0 }),
  adv("detection_points", "detection points", "text", "", "Explicit mode: 'lat,lon;lat,lon;...'."),
  adv("detection_radius_km", "detection radius km", "float", 5, "Explicit mode: max snap distance (km) from each point to the nearest habitat patch.", { min: 0 }),
  adv("human_seeding_mode", "human seeding mode", "text", "random-viable",
    "Human infection seeding: random-viable, explicit, uniform-legacy or none.", { choices: HUMAN_SEEDING_MODES }),
  adv("human_outbreak_day", "human outbreak day", "int", 0, "Day of the human outbreak (e.g. 60 for a two-month warm-up).", { min: 0 }),
  adv("human_outbreak_foci", "human outbreak foci", "int", 3, "Number of random outbreak foci.", { min: 0 }),
  adv("human_outbreak_cases", "human outbreak cases", "float", 50, "Infectious human cases seeded per focus.", { min: 0 }),
  adv("enable_immunity", "immunity", "bool", false, "Enable temporary human immunity waning."),
];

/** Option names as the user sees them (aria-label); used to normalise the option an error names. */
const LABEL_OF_KEY: Record<string, string> = Object.fromEntries(FIELDS.map((x) => [x.key, x.label]));
LABEL_OF_KEY["n_rollouts"] = "rollouts";
LABEL_OF_KEY["enable_transmission"] = "transmission";

export function optionLabel(name: string | undefined): string | undefined {
  if (name === undefined) return undefined;
  return LABEL_OF_KEY[name] ?? name.replaceAll("_", " ");
}

export function defaults(): LaunchOptions {
  return Object.fromEntries(FIELDS.map((x) => [x.key, x.def]));
}

export interface FormError { readonly reason: string; readonly option: string }

/** Parse the raw text/checked values of the form into options; the first fault is returned. */
export function parseForm(raw: Readonly<Record<string, string | boolean>>): { options: LaunchOptions } | { error: FormError } {
  const options: LaunchOptions = {};
  for (const fld of FIELDS) {
    const v = raw[fld.key];
    if (fld.kind === "bool") {
      options[fld.key] = v === true;
      continue;
    }
    const text = String(v ?? "").trim();
    if (text === "") {
      if (fld.required === true) return { error: { reason: `${fld.label} is required`, option: fld.label } };
      if (fld.advanced) continue; // untouched advanced option: the engine default applies
      return { error: { reason: `${fld.label} needs a value`, option: fld.label } };
    }
    if (fld.kind === "text") {
      options[fld.key] = text;
      continue;
    }
    const n = Number(text);
    if (!Number.isFinite(n) || (fld.kind === "int" && !Number.isInteger(n))) {
      return { error: { reason: `${fld.label} must be ${fld.kind === "int" ? "a whole number" : "a number"}`, option: fld.label } };
    }
    if (fld.min !== undefined && n < fld.min) return { error: { reason: `${fld.label} must be at least ${fld.min}`, option: fld.label } };
    if (fld.max !== undefined && n > fld.max) return { error: { reason: `${fld.label} must be at most ${fld.max}`, option: fld.label } };
    options[fld.key] = n;
  }
  return { options };
}

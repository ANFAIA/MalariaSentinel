// The colours of the simulation, in ONE place. Nothing else in the page writes a hex value for a category, a series or a
// ramp: gif.ts, chart.ts, ui.ts take them from here, and style.css mirrors the ones it draws (palette.test.ts checks the
// mirror). The reasoning and the element-by-element table are in mal-ui/docs/palette.md.
//
// Okabe-Ito (2008) carries the categories that matter for reading: the people's states, the mosquitoes' states and sex,
// the series of the charts. Trubetskoy's palette is used only for the categories that the zoom view cannot give an
// Okabe-Ito colour (the view holds more categories than the seven chromatic Okabe-Ito colours that read on a dark map).

/** Okabe and Ito (2008), colour-blind safe. */
export const OKABE_ITO = {
  orange: "#E69F00",
  skyBlue: "#56B4E9",
  bluishGreen: "#009E73",
  yellow: "#F0E442",
  blue: "#0072B2",
  vermilion: "#D55E00",
  reddishPurple: "#CC79A7",
  black: "#000000",
} as const;

/**
 * Trubetskoy's 20-colour palette (sashamaps.net), the values as published in it. NOT verified against the source in
 * the session that wrote them: the author must check them. Only the three categories that Okabe-Ito cannot cover.
 */
export const TRUBETSKOY = {
  pink: "#fabed4",
  mint: "#aaffc3",
  apricot: "#ffd8b1",
} as const;

/** The neutrals of the scene: the dark canvas (it does not follow the page's theme) and the ink on it. Not categories. */
export const SCENE = {
  bg: "#0d0f13",
  panel: "#171a20",
  panelBorder: "#303642",
  text: "#e4e7ee",
  dim: "#949ba8",
  empty: "#1c2026",     // the land of a cell with no adults, or no pools
  cluster: "#c9d1dd",   // a cluster of individuals (a count is written on it)
  white: "#ffffff",     // halos, the inseminated ring, the immature dot
  cellLine: "rgba(72, 77, 87, 0.8)",
  frame: "rgba(160, 170, 185, 0.22)",
} as const;

/**
 * The categories of the individuals and of the pools (zoom view). Each has its own colour AND its own shape (gif.ts):
 * the people are told apart by their contour, the females by an inner mark, the pools by their fill and hatching.
 * Okabe-Ito carries the people, the females and the male; Trubetskoy (cyan, lime, apricot) only the overflow; the
 * infectious ring, the bite and the dry pool are neutrals, because the palette has no colour left for them.
 */
export const CATEGORY = {
  personS: OKABE_ITO.skyBlue,              // square, plain contour
  personE: OKABE_ITO.vermilion,            // square, thick black contour
  personI: OKABE_ITO.blue,                 // square, white outer contour (darkest of the four)
  personR: OKABE_ITO.reddishPurple,        // square, white inner contour (lighter than I by 15 L*)
  femaleHostSeeking: OKABE_ITO.orange,     // disc, plain, thick black contour
  femaleBloodFed: OKABE_ITO.yellow,        // disc with a black dot in the centre
  femaleGravid: OKABE_ITO.bluishGreen,     // disc with an inner double ring and a light halo
  male: OKABE_ITO.black,                   // triangle, with a white contour (black alone is invisible on the dark map)
  infectious: SCENE.white,                 // thick white ring with a black inner line
  wetPool: TRUBETSKOY.pink,                // circle, filled, white contour
  dryPool: SCENE.text,                     // circle, hollow, long dashes, light on the dark map
  swarm: TRUBETSKOY.mint,                  // solid diamond
  bite: "#b8c0cc",                         // cross, neutral grey
  flight: TRUBETSKOY.apricot,              // dashed line
} as const;

/** Pairs of categories that share a colour ON PURPOSE (none now: every category has its own colour). */
export const SAME_MEANING: readonly (readonly [string, string])[] = [];

/** The series of the panels and the charts: the key of a series is its name in the data (see seriesKey). */
export const SERIES_SCENE = {
  adults: OKABE_ITO.orange,
  eggs: OKABE_ITO.skyBlue,
  larvae: OKABE_ITO.bluishGreen,
  pupae: OKABE_ITO.reddishPurple,
  S: OKABE_ITO.skyBlue,
  E: OKABE_ITO.vermilion,
  I: OKABE_ITO.blue,
  R: OKABE_ITO.reddishPurple,
  bites: CATEGORY.bite,
  bitesHuman: OKABE_ITO.orange,        // bites on people: solid line
  bitesAnimal: OKABE_ITO.skyBlue,      // bites on animals: dashed line (SERIES_DASH), sky blue reads on the dark canvas
  infectious: OKABE_ITO.vermilion,
  rain: OKABE_ITO.blue,
  temp: OKABE_ITO.yellow,
} as const;

/** The series of the SVG charts of the page, per theme: the light theme needs 3:1 against white, so it takes the darker
 * Okabe-Ito colours (sky blue and yellow fail on white and go to blue and reddish purple). */
export const SERIES_LIGHT = {
  adults: OKABE_ITO.blue,
  eggs: OKABE_ITO.vermilion,
  larvae: OKABE_ITO.bluishGreen,
  pupae: OKABE_ITO.reddishPurple,
  S: OKABE_ITO.blue,
  E: OKABE_ITO.vermilion,
  I: OKABE_ITO.reddishPurple,
  R: OKABE_ITO.bluishGreen,
  bites: OKABE_ITO.reddishPurple,
  bitesHuman: OKABE_ITO.vermilion,     // bites on people (solid); vermilion, not orange: orange fails 3:1 on white
  bitesAnimal: OKABE_ITO.blue,         // bites on animals (dashed)
  infectious: OKABE_ITO.vermilion,
  rain: OKABE_ITO.blue,
  temp: OKABE_ITO.vermilion,
  moisture: OKABE_ITO.bluishGreen,
} as const;

export const SERIES_DARK = {
  adults: OKABE_ITO.orange,
  eggs: OKABE_ITO.skyBlue,
  larvae: OKABE_ITO.bluishGreen,
  pupae: OKABE_ITO.reddishPurple,
  S: OKABE_ITO.skyBlue,
  E: OKABE_ITO.vermilion,
  I: OKABE_ITO.reddishPurple,
  R: OKABE_ITO.bluishGreen,
  bites: OKABE_ITO.reddishPurple,
  bitesHuman: OKABE_ITO.orange,
  bitesAnimal: OKABE_ITO.skyBlue,
  infectious: OKABE_ITO.vermilion,
  rain: OKABE_ITO.skyBlue,
  temp: OKABE_ITO.orange,
  moisture: OKABE_ITO.bluishGreen,
} as const;

/** The dash of a series in an SVG chart: a second mark besides the colour (solid when absent). */
export const SERIES_DASH: Partial<Record<keyof typeof SERIES_LIGHT, string>> = {
  eggs: "2 3",
  E: "6 3",
  pupae: "6 3 2 3",
  moisture: "2 3",
  bitesAnimal: "6 3",
};

/** The name a chart line has in the page -> its key in SERIES_* (and the `.ser-<key>` class of the chart). */
const SERIES_KEYS: Record<string, keyof typeof SERIES_LIGHT> = {
  adults: "adults", eggs: "eggs", larvae: "larvae", pupae: "pupae",
  S: "S", E: "E", I: "I", R: "R", bites: "bites", "human bites": "bitesHuman", "animal bites": "bitesAnimal",
  "infectious vectors": "infectious",
  "rain mm": "rain", "temperature C": "temp", "moisture z": "moisture",
};

export function seriesKey(name: string): keyof typeof SERIES_LIGHT {
  const key = SERIES_KEYS[name];
  if (key === undefined) throw new Error(`no series colour for "${name}"`);
  return key;
}

/**
 * The sequential ramp of the density (adults per km2) and of the share of wet pools: light sky blue at 0, Okabe-Ito blue
 * at 1. Its luminance falls at every step, so it reads in grey and with the common colour-vision deficiencies. The
 * middle stop sits at 0.75 so that the last two decades (100k and 1M) differ by 15 L* or more (palette.test.ts).
 */
export const RAMP_STOPS = ["#e6f5fd", OKABE_ITO.skyBlue, OKABE_ITO.blue] as const;
export const RAMP_POS = [0, 0.75, 1] as const;

/** The colour at t in [0, 1] of the sequential ramp (piecewise linear in sRGB over RAMP_STOPS at RAMP_POS). */
export function rampColor(t: number): string {
  const x = Math.min(1, Math.max(0, t));
  let i = 0;
  while (i < RAMP_STOPS.length - 2 && x > RAMP_POS[i + 1]!) i++;
  const f = (x - RAMP_POS[i]!) / (RAMP_POS[i + 1]! - RAMP_POS[i]!);
  return mixHex(RAMP_STOPS[i]!, RAMP_STOPS[i + 1]!, f);
}

// ---------------------------------------------------------------------------------------------
// Colour arithmetic (pure: used by the page and by the tests)

export function rgbOf(hex: string): [number, number, number] {
  const h = hex.replace("#", "");
  return [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)];
}

export function hexOf(rgb: readonly number[]): string {
  return "#" + rgb.map((v) => Math.round(v).toString(16).padStart(2, "0")).join("");
}

/** Linear mix of two hex colours in sRGB (t = 0 gives a, t = 1 gives b). */
export function mixHex(a: string, b: string, t: number): string {
  const [ra, ga, ba] = rgbOf(a), [rb, gb, bb] = rgbOf(b);
  return hexOf([ra + (rb - ra) * t, ga + (gb - ga) * t, ba + (bb - ba) * t]);
}

/** A hex colour with an alpha, as a CSS rgba() string. */
export function alpha(hex: string, a: number): string {
  const [r, g, b] = rgbOf(hex);
  return `rgba(${r}, ${g}, ${b}, ${a})`;
}

/** WCAG relative luminance of a hex colour. */
export function luminance(hex: string): number {
  const lin = (c: number): number => {
    const s = c / 255;
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  };
  const [r, g, b] = rgbOf(hex);
  return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
}

/** WCAG contrast ratio between two hex colours (1 to 21). */
export function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x) as [number, number];
  return (hi + 0.05) / (lo + 0.05);
}

/** The drawing patterns of the symbols (the same numbers the preview tool reads): hatching of urban pools, dashes of dry ones. */
export const PATTERN = {
  hatchStep: 3.5,        // px between the diagonal stripes of an urban pool (the default, kept for the tests)
  hatchWetStep: 5,       // a wet urban pool: thick, solid stripes, 5 px apart, 2.2 px wide (readable in grey and small)
  hatchWetWidth: 2.2,
  hatchDryStep: 3,       // a dry urban pool: fine stripes on the hollow circle, 0.8 px wide
  hatchDryWidth: 0.8,
  dash: [3, 2],          // the dashes of the dashed symbols of the legend
  flightDash: [4, 2],    // the dashes of a flight
  inseminatedDash: [0.6, 1.8],  // the dots of an inseminated female's ring (fine, not dashes)
  dryDash: [6, 3],       // the long dashes of a dry pool
  animalBitesDash: [6, 3],  // the dashes of the line of the bites on animals (the second cue of that series)
  haloDash: [3, 3],      // the dashes of the halo of the individual in focus (longer than the dots of an inseminated ring)
} as const;

/** CIE L* (0 black, 100 white) of a hex colour: the lightness a reader perceives, used to check the ramps. */
export function lstar(hex: string): number {
  const y = luminance(hex);
  return y > 0.008856 ? 116 * Math.cbrt(y) - 16 : 903.3 * y;
}

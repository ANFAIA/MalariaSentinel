import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import {
  alpha, CATEGORY, contrast, lstar, OKABE_ITO, PATTERN, RAMP_STOPS, rampColor, SAME_MEANING, SCENE, SERIES_DARK,
  SERIES_LIGHT, SERIES_SCENE, seriesKey, TRUBETSKOY, luminance, mixHex,
} from "./palette.ts";
import { femaleGroup, personMark, poolMark, poolRadius } from "./gif.ts";

const read = (rel: string): string => readFileSync(fileURLToPath(new URL(rel, import.meta.url)), "utf8");
const CSS = read("../static/style.css");
const SRC = ["gif.ts", "chart.ts", "ui.ts"].map((f) => [f, read(`./${f}`)] as const);

/** The categories that the zoom view can show at the same time (each one has its own colour). */
const ZOOM_CATEGORIES = Object.keys(CATEGORY) as (keyof typeof CATEGORY)[];

test("the Okabe-Ito colours are the published eight, in their exact values", () => {
  assert.deepEqual(OKABE_ITO, {
    orange: "#E69F00", skyBlue: "#56B4E9", bluishGreen: "#009E73", yellow: "#F0E442",
    blue: "#0072B2", vermilion: "#D55E00", reddishPurple: "#CC79A7", black: "#000000",
  });
});

test("the categories take exactly the colours decided in docs/palette.md", () => {
  assert.equal(CATEGORY.personS, OKABE_ITO.skyBlue);
  assert.equal(CATEGORY.personE, OKABE_ITO.vermilion);
  assert.equal(CATEGORY.personI, OKABE_ITO.blue);
  assert.equal(CATEGORY.personR, OKABE_ITO.reddishPurple);
  assert.equal(CATEGORY.femaleHostSeeking, OKABE_ITO.orange);
  assert.equal(CATEGORY.femaleBloodFed, OKABE_ITO.yellow);
  assert.equal(CATEGORY.femaleGravid, OKABE_ITO.bluishGreen);
  assert.equal(CATEGORY.male, OKABE_ITO.black);
  assert.equal(CATEGORY.infectious, "#ffffff");
  assert.equal(CATEGORY.wetPool, TRUBETSKOY.pink);
  assert.equal(CATEGORY.dryPool, SCENE.text);
  assert.equal(CATEGORY.swarm, TRUBETSKOY.mint);
  assert.equal(CATEGORY.bite, "#b8c0cc");
  assert.equal(CATEGORY.flight, TRUBETSKOY.apricot);
});

test("the luminance separations of the review: the yellow-olive family, the blue family, I against R, the trio", () => {
  const L = (k: keyof typeof CATEGORY): number => lstar(CATEGORY[k]);
  const far = (a: number, b: number, min: number): boolean => Math.abs(a - b) >= min;
  // persona E, host-seeking female and swarm site: 15 L* apart from one another
  assert.ok(far(L("personE"), L("femaleHostSeeking"), 15), "E / host");
  assert.ok(far(L("swarm"), L("personE"), 15), "swarm / E");
  assert.ok(far(L("swarm"), L("femaleHostSeeking"), 15), "swarm / host");
  // persona S, wet pool and gravid female: 12 L* apart from one another
  assert.ok(far(L("personS"), L("femaleGravid"), 12), "S / gravid");
  assert.ok(far(L("wetPool"), L("personS"), 12), "wet / S");
  assert.ok(far(L("wetPool"), L("femaleGravid"), 12), "wet / gravid");
  // persona R is clearly lighter than I (15 L*, the darkest of the four people)
  assert.ok(L("personR") - L("personI") >= 15, "R - I");
  // host-seeking, blood-fed and persona I: 10 L* apart from one another (the tritanopia trio)
  assert.ok(far(L("femaleHostSeeking"), L("femaleBloodFed"), 10));
  assert.ok(far(L("femaleHostSeeking"), L("personI"), 10));
  assert.ok(far(L("femaleBloodFed"), L("personI"), 10));
});

test("no two categories share a colour: each one has its own (and its own shape, see gif.ts)", () => {
  const seen = new Map<string, string>();
  for (const name of ZOOM_CATEGORIES) {
    const colour = CATEGORY[name].toLowerCase();
    const other = seen.get(colour);
    if (other !== undefined) {
      assert.fail(`${name} and ${other} share ${colour}`);
    }
    seen.set(colour, name);
  }
  assert.deepEqual([...SAME_MEANING], []);
});

test("the zoom view uses Okabe-Ito for the people and the female mosquitoes, Trubetskoy for three, neutrals for three", () => {
  const okabe = new Set(Object.values(OKABE_ITO).map((c) => c.toLowerCase()));
  const trub = new Set(Object.values(TRUBETSKOY).map((c) => c.toLowerCase()));
  const fromTrubetskoy = ZOOM_CATEGORIES.filter((n) => trub.has(CATEGORY[n].toLowerCase()));
  assert.deepEqual(fromTrubetskoy.sort(), ["flight", "swarm", "wetPool"]);
  // the neutrals: the infectious ring, the bite and the dry pool (the palette has no colour left for them)
  const neutral = ["infectious", "bite", "dryPool"];
  for (const n of ZOOM_CATEGORIES.filter((c) => !fromTrubetskoy.includes(c) && !neutral.includes(c))) {
    assert.ok(okabe.has(CATEGORY[n].toLowerCase()), `${n} is not Okabe-Ito`);
  }
});

test("every category that is drawn on the dark map reads against it (3:1 for a graphic, the male by its white contour)", () => {
  for (const n of ZOOM_CATEGORIES) {
    if (n === "male") continue;
    assert.ok(contrast(CATEGORY[n], SCENE.bg) >= 3, `${n}: ${contrast(CATEGORY[n], SCENE.bg).toFixed(2)}`);
  }
  assert.ok(contrast(OKABE_ITO.black, SCENE.bg) < 1.5, "black is not a colour that reads on the map: its male has a white contour");
});

test("the text of the page reads on the panels of the map (4.5:1)", () => {
  assert.ok(contrast(SCENE.text, "#171a20") >= 4.5);
  assert.ok(contrast(SCENE.dim, "#171a20") >= 4.5);
});

test("the series of the charts read on their surface, in each theme (3:1 against white, and against the dark surface)", () => {
  for (const [key, colour] of Object.entries(SERIES_LIGHT)) {
    // the chart's surface is the theme's surface (style.css: .chart), white in the light theme
    assert.ok(contrast(colour, "#ffffff") >= 3, `light ${key}: ${contrast(colour, "#ffffff").toFixed(2)}`);
  }
  for (const [key, colour] of Object.entries(SERIES_DARK)) {
    assert.ok(contrast(colour, "#131a24") >= 3, `dark ${key}: ${contrast(colour, "#131a24").toFixed(2)}`);
  }
});

test("the series of one panel have distinct colours (population, SEIR, the weather)", () => {
  const groups = [["adults", "eggs", "larvae", "pupae"], ["S", "E", "I", "R"], ["rain", "temp"]] as const;
  for (const g of groups) {
    const colours = g.map((k) => SERIES_SCENE[k].toLowerCase());
    assert.equal(new Set(colours).size, g.length, g.join(", "));
  }
});

test("the series names of the page map to their keys (the names the charts use)", () => {
  assert.equal(seriesKey("S"), "S");
  assert.equal(seriesKey("infectious vectors"), "infectious");
  assert.equal(seriesKey("temperature C"), "temp");
  assert.throws(() => seriesKey("unknown"));
});

test("the density ramp is monotone in lightness: lighter for fewer adults, darker for more, at every step", () => {
  const stops = RAMP_STOPS.map(lstar);
  for (let i = 1; i < stops.length; i++) assert.ok(stops[i]! < stops[i - 1]!);
  const steps = Array.from({ length: 41 }, (_, i) => lstar(rampColor(i / 40)));
  for (let i = 1; i < steps.length; i++) assert.ok(steps[i]! < steps[i - 1]! + 1e-9, `step ${i}`);
});

test("the last two decades (100k and 1M) differ in lightness: at least 15 L* apart", () => {
  const d = lstar(rampColor(5 / 6)) - lstar(rampColor(1));
  assert.ok(d >= 15, `${d.toFixed(1)}`);
});

test("the ramp's dark end still reads against the land of an empty cell (3:1)", () => {
  assert.ok(contrast(rampColor(1), SCENE.empty) >= 3, `${contrast(rampColor(1), SCENE.empty).toFixed(2)}`);
});

test("the ramp and its mixes are hex colours, the light end is the first stop", () => {
  assert.equal(rampColor(0), RAMP_STOPS[0]);
  assert.equal(rampColor(0), "#e6f5fd");
  assert.equal(rampColor(1), OKABE_ITO.blue.toLowerCase());
  assert.match(mixHex("#000000", "#ffffff", 0.5), /^#[0-9a-f]{6}$/);
  assert.equal(alpha("#ffffff", 0.5), "rgba(255, 255, 255, 0.5)");
});

test("the luminance of the reference colours is exact (WCAG)", () => {
  assert.equal(luminance("#ffffff").toFixed(4), "1.0000");
  assert.equal(luminance("#000000"), 0);
  assert.ok(Math.abs(lstar("#808080") - 53.6) < 0.2);
});

test("the pattern of the symbols: the stripes and the dashes that the preview tool also reads", () => {
  assert.equal(PATTERN.hatchStep, 3.5);
  assert.deepEqual([...PATTERN.dash], [3, 2]);
});

test("a wet and a dry urban pool differ in their stripes, not only in colour (thick and solid vs fine on a hollow)", () => {
  assert.ok(PATTERN.hatchWetWidth >= 2 * PATTERN.hatchDryWidth, "width");
  assert.ok(PATTERN.hatchWetStep > PATTERN.hatchDryStep, "step");
  assert.ok(PATTERN.hatchWetStep >= 4, "a wet stripe is not texture at the size of a pool");
});

test("a pool is bigger than a female disc at the cell (its floor is 7 px; a female is 5.5 px) and never below 4.5 px across the cells", () => {
  const female = 4.2 * 1.3;
  assert.ok(poolRadius(0, "cell") >= female + 1.5, `${poolRadius(0, "cell")}`);
  assert.ok(poolRadius(0, "cells") >= 4.5);
});

test("the four states of a person and the three groups of a female are told apart by a mark, not only by the colour", () => {
  const marks = ["susceptible", "exposed", "infectious", "recovered"].map(personMark);
  assert.equal(new Set(marks).size, 4);
  const groups = ["host_seeking", "fed", "gravid"].map(femaleGroup);
  assert.deepEqual(groups, ["host", "blood", "gravid"]);
});

test("a pool is always a circle: only its habitat (urban = hatched) and its state (wet = filled) change its look", () => {
  assert.deepEqual(poolMark({ habitat: "urban", wet: true }), { hatched: true, filled: true });
  assert.deepEqual(poolMark({ habitat: "urban", wet: false }), { hatched: true, filled: false });
  assert.deepEqual(poolMark({ habitat: "open", wet: true }), { hatched: false, filled: true });
  assert.deepEqual(poolMark({ habitat: "wetland", wet: false }), { hatched: false, filled: false });
});

test("the drawing code has no colour literal of its own: every colour comes from palette.ts", () => {
  const literal = /#[0-9a-fA-F]{3,6}\b|rgba?\(/;
  for (const [file, text] of SRC) {
    const code = text.split("\n").filter((l) => !/^\s*(\/\/|\*|\/\*\*)/.test(l));
    const bad = code.filter((l) => literal.test(l));
    assert.deepEqual(bad, [], `${file} has colour literals outside palette.ts`);
  }
});

test("style.css mirrors the palette: the --pal tokens of the zoom view and the series of each theme", () => {
  const [light, dark] = CSS.split("@media (prefers-color-scheme: dark)");
  const tokens = (text: string | undefined, name: RegExp): Record<string, string> => {
    const out: Record<string, string> = {};
    for (const m of (text ?? "").matchAll(name)) out[m[1]!] = m[2]!.toLowerCase();
    return out;
  };
  const pal = tokens(light, /--pal-(\w+):\s*(#[0-9a-fA-F]{6})/g);
  const expectPal: Record<string, string> = {
    bg: SCENE.bg, text: SCENE.text, empty: SCENE.empty, outline: "#000000", white: "#ffffff",
    personS: CATEGORY.personS, personE: CATEGORY.personE, personI: CATEGORY.personI, personR: CATEGORY.personR,
    femaleHost: CATEGORY.femaleHostSeeking, femaleBlood: CATEGORY.femaleBloodFed, femaleGravid: CATEGORY.femaleGravid,
    male: CATEGORY.male, infectious: CATEGORY.infectious, wet: CATEGORY.wetPool, dry: CATEGORY.dryPool, swarm: CATEGORY.swarm, bite: CATEGORY.bite,
    flight: CATEGORY.flight, cluster: SCENE.cluster, ramp0: RAMP_STOPS[0], ramp1: RAMP_STOPS[1], ramp2: RAMP_STOPS[2],
  };
  for (const [k, v] of Object.entries(expectPal)) assert.equal(pal[k], v.toLowerCase(), `--pal-${k}`);
  assert.equal(Object.keys(pal).length, Object.keys(expectPal).length);

  const lightSer = tokens(light, /--ser-(\w+):\s*(#[0-9a-fA-F]{6})/g);
  const darkSer = tokens(dark, /--ser-(\w+):\s*(#[0-9a-fA-F]{6})/g);
  for (const [k, v] of Object.entries(SERIES_LIGHT)) assert.equal(lightSer[k], v.toLowerCase(), `light --ser-${k}`);
  for (const [k, v] of Object.entries(SERIES_DARK)) assert.equal(darkSer[k], v.toLowerCase(), `dark --ser-${k}`);
  assert.equal(Object.keys(lightSer).length, Object.keys(SERIES_LIGHT).length);
  assert.equal(Object.keys(darkSer).length, Object.keys(SERIES_DARK).length);
});

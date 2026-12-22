import { test } from "node:test";
import assert from "node:assert/strict";
import type { Summary, Transmission } from "./backend.ts";
import { bitesSeries, buildPanels, drawPanels, drawWater, type ViewBounds, waterColor } from "./gif.ts";
import { PATTERN, SERIES_DARK, SERIES_LIGHT } from "./palette.ts";

// The bites panel of the transmission view (gif.ts): the bites on people and on animals are two series (the animal
// one dashed: a second cue besides the colour), and a recording from before the split keeps the total as one bar.
// The water map (drawWater) colours a cell by its share of wet pools and draws nothing else in it.

interface Call { name: string; args: unknown[]; fillStyle: unknown }

/** A 2D context that records the calls the drawing makes (no canvas in Node). */
function recorder(): { ctx: CanvasRenderingContext2D; calls: Call[] } {
  const calls: Call[] = [];
  const state: Record<string, unknown> = {};
  const ctx = new Proxy({} as Record<string, unknown>, {
    get(_t, k: string) {
      if (k in state) return state[k];
      if (k === "measureText") return (text: string) => ({ width: String(text).length * 6 });
      return (...args: unknown[]) => { calls.push({ name: k, args, fillStyle: state["fillStyle"] }); return undefined; };
    },
    set(_t, k: string, v: unknown) { state[k] = v; return true; },
  }) as unknown as CanvasRenderingContext2D;
  return { ctx, calls };
}

const tx = (over: Partial<Transmission>): Transmission => ({
  human_s: 90, human_e: 5, human_i: 5, human_r: 0, vector_i: 3, bites: 0, ...over,
});

function day(day: number, t: Transmission | null): Summary {
  return {
    day, females: 10, males: 4, infectious: 1, eggs: 0, larvae: 0, pupae: 0, wet_pools: 1, pools: 2,
    pools_with_immatures: 0, people: 100, rain_mm: 1, temperature_c: 25, moisture_z: 0.5, transmission: t,
  };
}

test("the bites on people and on animals are two lines, the animal one dashed, on one axis from zero", () => {
  const series = bitesSeries([
    tx({ bites: 10, bites_human: 7, bites_animal: 3 }),
    tx({ bites: 5, bites_human: 5, bites_animal: 0 }),
  ]);
  assert.deepEqual(series.map((s) => s.name), ["human bites", "animal bites"]);
  const [human, animal] = series;
  assert.equal(human!.kind, "line");
  assert.equal(animal!.kind, "line");
  assert.deepEqual(human!.values, [7, 5]);
  assert.deepEqual(animal!.values, [3, 0]);
  assert.equal(human!.dash, undefined, "the bites on people are a solid line");
  assert.deepEqual([...animal!.dash!], [...PATTERN.animalBitesDash], "the bites on animals are dashed");
  assert.notEqual(human!.color, animal!.color, "two colours");
  // one axis: the largest of the two series is the top, and the same value is the same height in both lines
  assert.equal(human!.unit(7), 1);
  assert.equal(animal!.unit(3.5), 0.5);
});

test("the names of the two series are the labels of the key and of the hover tooltip", () => {
  const [human, animal] = bitesSeries([tx({ bites: 4, bites_human: 3, bites_animal: 1 })]);
  assert.equal(human!.fmt(3), "3");
  assert.equal(human!.name, "human bites");
  assert.equal(animal!.name, "animal bites");
});

test("a recording from before the split has the total only: one bar, as before", () => {
  const series = bitesSeries([tx({ bites: 10 }), tx({ bites: 4 })]);
  assert.equal(series.length, 1);
  assert.equal(series[0]!.name, "bites");
  assert.equal(series[0]!.kind, "bar");
  assert.deepEqual(series[0]!.values, [10, 4]);
  assert.equal(series[0]!.unit(10), 1);
});

test("a history where some days lack the split shows the total, not half of the split", () => {
  const series = bitesSeries([tx({ bites: 10, bites_human: 7, bites_animal: 3 }), tx({ bites: 4 })]);
  assert.deepEqual(series.map((s) => s.name), ["bites"]);
});

test("the bites panel draws the two lines dashed where the animal one is, and names both in its key", () => {
  const history = [day(1, tx({ bites: 4, bites_human: 3, bites_animal: 1 })), day(2, tx({ bites: 6, bites_human: 2, bites_animal: 4 }))];
  const { ctx, calls } = recorder();
  drawPanels(ctx, 900, 300, history, "transmission");
  const texts = calls.filter((c) => c.name === "fillText").map((c) => String(c.args[0]));
  assert.ok(texts.includes("human bites"), "the key names the bites on people");
  assert.ok(texts.includes("animal bites"), "the key names the bites on animals");
  const dashes = calls.filter((c) => c.name === "setLineDash").map((c) => c.args[0]);
  assert.ok(dashes.some((d) => JSON.stringify(d) === JSON.stringify([...PATTERN.animalBitesDash])), "one dashed line");
});

test("the panels of a transmission history carry the split in the bites panel", () => {
  const history = [day(1, tx({ bites: 4, bites_human: 3, bites_animal: 1 }))];
  const panels = buildPanels(history, "transmission", 900, 300);
  const bites = panels.find((p) => p.title === "Bites per day");
  assert.deepEqual(bites!.series.map((s) => s.name), ["human bites", "animal bites"]);
});

test("the colours of the bites series exist in both chart themes (the palette is the one place)", () => {
  for (const k of ["bitesHuman", "bitesAnimal"] as const) {
    assert.ok(SERIES_LIGHT[k], `light ${k}`);
    assert.ok(SERIES_DARK[k], `dark ${k}`);
  }
});

const BOUNDS: ViewBounds = { r0: 0, r1: 1, c0: 0, c1: 1 };

test("the water map colours each cell by its share of wet pools, and marks nothing else in it", () => {
  // every cell holds immatures: the old map drew a white dot on each of them
  const layers = {
    pools: [[0, 0, 4, 1, 2], [0, 1, 2, 2, 1], [1, 0, 0, 0, 0], [1, 1, 5, 0, 3]] as [number, number, number, number, number][],
    humans: null,
  };
  const { ctx, calls } = recorder();
  drawWater(ctx, { x: 0, y: 0, w: 80, h: 80 }, 40, BOUNDS, layers, 80, 80);
  assert.equal(calls.filter((c) => c.name === "arc").length, 0, "no dot is drawn in a cell");
  assert.equal(calls.filter((c) => c.name === "fill").length, 0, "no fill of a dot either");
  // the cells (40 px squares) are filled with the colour of their share; a cell with no pools is not filled
  const cellFills = calls.filter((c) => c.name === "fillRect" && c.args[2] === 40 && c.args[3] === 40)
    .map((c) => c.fillStyle);
  assert.deepEqual(cellFills, [waterColor(1 / 4), waterColor(1), waterColor(0)]);
});

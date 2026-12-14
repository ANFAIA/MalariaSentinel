import { test } from "node:test";
import assert from "node:assert/strict";
import { axisOf, cellColor, legendTicks, lineRuns, logPosition, rampColors } from "./chart.ts";

test("the map colour is the same scale as before: lightness falls as adults rise", () => {
  const lightness = (c: string): number => Number(/(\d+)%\)$/.exec(c)?.[1]);
  assert.equal(cellColor(0, 100), "hsl(50, 85%, 95%)");
  assert.ok(lightness(cellColor(1, 100)) > lightness(cellColor(100, 100)));
});

test("the log position is 0 at an empty value, 1 at the maximum, and monotone in between", () => {
  assert.equal(logPosition(0, 1000), 0);
  assert.equal(logPosition(5, 0), 0);
  assert.equal(logPosition(1000, 1000), 1);
  assert.ok(logPosition(10, 1000) < logPosition(100, 1000));
});

test("the legend has a tick at each power of ten up to the maximum, with its position", () => {
  const ticks = legendTicks(1000000);
  assert.deepEqual(ticks.map((t) => t.value), [1, 10, 100, 1000, 10000, 100000]);
  assert.ok(Math.abs((ticks[5]?.pos ?? 0) - logPosition(100000, 1000000)) < 1e-12);
  assert.deepEqual(legendTicks(0), []);
});

test("a tick that would sit on the max label at the right end is left out", () => {
  assert.deepEqual(legendTicks(1000).map((t) => t.value), [1, 10, 100]);
});

test("the legend ramp has as many shades as asked, the first the lightest and the last the darkest", () => {
  const ramp = rampColors(10000, 5);
  assert.equal(ramp.length, 5);
  const lightness = (c: string): number => Number(/(\d+)%\)$/.exec(c)?.[1]);
  assert.ok(lightness(ramp[0] ?? "") > lightness(ramp[4] ?? ""));
});

test("axis kinds: log and zero start at 0, range starts at the smallest value", () => {
  const values = [2, null, 4, 8];
  assert.equal(axisOf(values, "zero")(4), 0.5);
  assert.equal(axisOf(values, "range")(2), 0);
  assert.equal(axisOf(values, "range")(8), 1);
  assert.equal(axisOf(values, "log")(8), 1);
  assert.equal(axisOf([null, null], "range")(3), 0.5);
});

test("a line is one run of points per unbroken stretch: a null breaks it and x runs left to right", () => {
  const runs = lineRuns([0, 5, null, 10, 20], (v) => v / 20, 100, 100, 0);
  assert.equal(runs.length, 2);
  assert.equal(runs[0]?.length, 2);
  assert.equal(runs[1]?.length, 2);
  const xs = runs.flat().map((p) => p.x);
  assert.deepEqual(xs, [...xs].sort((a, b) => a - b));
  assert.equal(runs[0]?.[0]?.y, 100); // value 0 sits at the bottom
  assert.equal(runs[1]?.[1]?.y, 0);   // the largest value at the top
});

test("a single day is centred, and an all-null line draws nothing", () => {
  assert.equal(lineRuns([3], (v) => v, 100, 50)[0]?.[0]?.x, 50);
  assert.deepEqual(lineRuns([null, null], (v) => v, 100, 50), []);
});

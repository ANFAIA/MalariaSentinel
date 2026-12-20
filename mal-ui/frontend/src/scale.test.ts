import { test } from "node:test";
import assert from "node:assert/strict";
import {
  cellSizeText, clampWindow, lengthText, metresPerPx, METRIC_MIN_SIDE_M, metresToFrac, fracToMetres, niceLength, scaleBar,
  SWARM_RADIUS_M, swarmOffset, swarmSigma, wholeCell, windowFrame, windowMoveTo, windowPan, windowZoomAt, windowZoomIn,
  windowZoomOut,
} from "./scale.ts";
import { fitRect } from "./gif.ts";

// The scale of the zoom view (scale.ts): the words of a length, the bar, the metric window and the swarm's males.

test("lengths in words: metres below a kilometre, kilometres from it, no trailing zeros", () => {
  assert.equal(lengthText(0.5), "0.5 m");
  assert.equal(lengthText(10), "10 m");
  assert.equal(lengthText(250), "250 m");
  assert.equal(lengthText(1000), "1 km");
  assert.equal(lengthText(2500), "2.5 km");
  assert.equal(cellSizeText(1000, 1000), "1 km × 1 km");
});

test("the nice lengths are 1, 2 or 5 times a power of ten, never longer than the target", () => {
  assert.equal(niceLength(150), 100);
  assert.equal(niceLength(200), 200);
  assert.equal(niceLength(7), 5);
  assert.equal(niceLength(0.3), 0.2);
  assert.equal(niceLength(5), 5);
  for (let t = 0.001; t < 1e5; t *= 1.37) {
    const n = niceLength(t);
    assert.ok(n <= t * (1 + 1e-9), `${n} longer than ${t}`);
    assert.ok(n >= t / 2.5, `${n} much shorter than ${t}`);
    const mantissa = n / 10 ** Math.floor(Math.log10(n));
    assert.ok([1, 2, 5].some((k) => Math.abs(mantissa - k) < 1e-9), `${n} is not 1, 2 or 5 times a power of ten`);
  }
});

test("the scale bar is the true length of the view, and fits in the px asked", () => {
  // a cell of 1 km in 600 px: 1,67 m per px; 120 px is 200 m
  const bar = scaleBar(1000 / 600, 120);
  assert.ok(bar !== null);
  assert.equal(bar.metres, 200);
  assert.equal(bar.label, "200 m");
  assert.ok(Math.abs(bar.px - 120) < 1e-9);
  // the metric window at 10 m in 600 px: 0,0167 m per px, the bar is 2 m
  const near = scaleBar(10 / 600, 120);
  assert.equal(near?.label, "2 m");
  assert.ok(Math.abs((near?.px ?? 0) - 120) < 1e-9);
  // without a size there is no bar
  assert.equal(scaleBar(0), null);
  assert.equal(scaleBar(Number.NaN), null);
});

test("the bar's px always fit in the px asked, and are never much shorter", () => {
  for (let m = 0.0005; m < 500; m *= 1.21) {
    const bar = scaleBar(m, 120);
    assert.ok(bar !== null);
    assert.ok(bar.px <= 120 + 1e-9, `${bar.px}`);
    assert.ok(bar.px >= 120 / 2.5 - 1e-9, `${bar.px}`);
  }
});

test("metres per px of a view: the cell's side over its px", () => {
  assert.equal(metresPerPx(1000, 500), 2);
  assert.equal(metresPerPx(1000, 0), null);
});

test("the whole cell is the cell view: the same square as the fit of one cell, centred and never stretched", () => {
  const f = windowFrame(800, 600, 1000, wholeCell(1000));
  const fit = fitRect(800, 600, 1, 1);
  assert.equal(f.s, fit.s);
  assert.equal(f.x, fit.x);
  assert.equal(f.y, fit.y);
  assert.equal(f.w, f.h, "a cell is square on the page");
});

test("a metric window: a point of the cell lands at its metres from the window's left and top", () => {
  // a 500 m window at (250 m, 100 m) in a 500 px square: 1 px per m
  const w = { left: 250, top: 100, side: 500 };
  const f = windowFrame(500, 500, 1000, w);
  assert.equal(f.ppm, 1);
  assert.equal(f.s, 1000);
  // the point 300 m east and 150 m south of the cell's corner is at (300 - 250, 150 - 100) px of the window
  const [fx, fy] = metresToFrac(300, 150, 1000);
  assert.equal(f.x + fx * f.s, 50);
  assert.equal(f.y + fy * f.s, 50);
});

test("metres and fractions convert both ways", () => {
  const [e, s] = fracToMetres([0.25, 0.75], 1000);
  assert.equal(e, 250);
  assert.equal(s, 750);
  assert.deepEqual(metresToFrac(e, s, 1000), [0.25, 0.75]);
});

test("the metric window zooms in by halves around its centre, down to the minimum side, and out to the whole cell", () => {
  let w = wholeCell(1000);
  w = windowZoomIn(w, 1000);
  assert.deepEqual(w, { side: 500, left: 250, top: 250 });
  for (let k = 0; k < 20; k++) w = windowZoomIn(w, 1000);
  assert.equal(w.side, METRIC_MIN_SIDE_M);
  assert.ok(w.left >= 0 && w.left + w.side <= 1000);
  for (let k = 0; k < 20; k++) w = windowZoomOut(w, 1000);
  assert.deepEqual(w, wholeCell(1000));
});

test("the window stays inside the cell when it is panned or clamped", () => {
  let w = { side: 100, left: 0, top: 0 };
  w = windowPan(w, 1000, -1, -1);
  assert.deepEqual(w, { side: 100, left: 0, top: 0 });
  for (let k = 0; k < 50; k++) w = windowPan(w, 1000, 1, 1);
  assert.deepEqual(w, { side: 100, left: 900, top: 900 });
  assert.deepEqual(clampWindow({ side: 5000, left: 0, top: 0 }, 1000), wholeCell(1000));
  assert.equal(clampWindow({ side: 1, left: 0, top: 0 }, 1000).side, METRIC_MIN_SIDE_M);
});

test("the envelope: the sigma of the males puts 95 % of their cloud inside the swarm radius", () => {
  const sigma = swarmSigma(SWARM_RADIUS_M);
  // the share of a 2-D Gaussian within r of its centre: 1 - exp(-r^2 / (2 sigma^2))
  const share = 1 - Math.exp(-(SWARM_RADIUS_M ** 2) / (2 * sigma * sigma));
  assert.ok(Math.abs(share - 0.95) < 1e-9, `${share}`);
});

test("every male is inside the swarm radius, and the cloud's median is near the field value (0,20 m for ~1000 males)", () => {
  const radii: number[] = [];
  for (let male = 1; male <= 4000; male++) {
    const [x, y] = swarmOffset(male, 7, SWARM_RADIUS_M);
    const r = Math.hypot(x, y);
    assert.ok(r <= SWARM_RADIUS_M + 1e-12, `male ${male} at ${r} m`);
    radii.push(r);
  }
  radii.sort((a, b) => a - b);
  const median = radii[radii.length >> 1]!;
  // Feugere et al. 2021 measure 0,20 m for the 50 % of 1 000 males; the 2-D Gaussian gives 0,23 m here
  assert.ok(median > 0.15 && median < 0.30, `median ${median}`);
  const within02 = radii.filter((r) => r <= 0.2).length / radii.length;
  assert.ok(within02 > 0.3 && within02 < 0.5, `${within02}`);
});

test("the place of a male is deterministic: the same ids, the same place; other ids, other places", () => {
  assert.deepEqual(swarmOffset(42, 9), swarmOffset(42, 9));
  assert.notDeepEqual(swarmOffset(42, 9), swarmOffset(43, 9));
  assert.notDeepEqual(swarmOffset(42, 9), swarmOffset(42, 10));
  const seen = new Set<string>();
  for (let male = 1; male <= 300; male++) seen.add(swarmOffset(male, 3).join(","));
  assert.equal(seen.size, 300, "the males of one swarm do not share a place");
});

test("a swarm without radius puts its males on the site", () => {
  assert.deepEqual(swarmOffset(1, 1, 0), [0, 0]);
});

test("the wheel's zoom keeps the metre under the pointer where it is, in and out (halves and doubles)", () => {
  // a 500 m window at (250, 250): the pointer at a quarter of the square, which is the metre 375 m east and 375 m south
  const w = { side: 500, left: 250, top: 250 };
  const inside = windowZoomAt(w, 1000, 0.25, 0.25, true);
  assert.deepEqual(inside, { side: 250, left: 312.5, top: 312.5 });
  // the metre at the pointer (250 + 0,25 × 500 = 375 m) is at the same quarter of the new window: 312,5 + 0,25 × 250
  assert.equal(inside.left + 0.25 * inside.side, 375);
  // zoomed out again from the same quarter: the window is back where it was
  assert.deepEqual(windowZoomAt(inside, 1000, 0.25, 0.25, false), w);
});

test("the wheel's zoom at the edge of the cell stays inside it, and the minimum side is not passed", () => {
  const corner = windowZoomAt(wholeCell(1000), 1000, 0, 0, true);
  assert.deepEqual(corner, { side: 500, left: 0, top: 0 });
  let w = wholeCell(1000);
  for (let k = 0; k < 20; k++) w = windowZoomAt(w, 1000, 1, 1, true);
  assert.equal(w.side, METRIC_MIN_SIDE_M);
  assert.ok(w.left + w.side <= 1000 && w.top + w.side <= 1000);
  // a pointer outside the square counts as its edge
  assert.deepEqual(windowZoomAt(wholeCell(1000), 1000, -3, 9, false), wholeCell(1000));
});

test("a drag moves the window to the place given, kept inside the cell", () => {
  assert.deepEqual(windowMoveTo({ side: 500, left: 250, top: 250 }, 1000, 350, 250), { side: 500, left: 350, top: 250 });
  assert.deepEqual(windowMoveTo({ side: 500, left: 250, top: 250 }, 1000, -40, 900), { side: 500, left: 0, top: 500 });
});

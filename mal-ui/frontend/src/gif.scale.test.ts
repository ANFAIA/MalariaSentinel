import { test } from "node:test";
import assert from "node:assert/strict";
import type { Detail, DetailMosquito } from "./backend.ts";
import { hitDetail, poolRadius, type DetailView, type ViewBounds } from "./gif.ts";
import { swarmOffset, windowFrame } from "./scale.ts";

// The zoom view's hit-testing after a metric zoom (gif.ts): a click returns the element drawn there, with the same radii
// and the same places the drawing uses (the males of a swarm at their illustrative place).

const ONE: ViewBounds = { r0: 0, r1: 0, c0: 0, c1: 0 };

function mosquito(over: Partial<DetailMosquito> & { id: number; frac: [number, number] }): DetailMosquito {
  return {
    sex: "female", cell: [0, 0], age_days: 3, gonotrophic_state: "host_seeking", infection_state: "susceptible",
    destination_pool: null, swarm_site_id: null, inseminated: null, ...over,
  };
}

function detail(over: Partial<Detail>): Detail {
  return {
    rows: [0, 0], cols: [0, 0], mosquitoes: [], mosquitoes_total: 0, people: [], people_total: 0,
    pools: [], pools_total: 0, swarms: [], bites: [], bites_total: 0, ...over,
  };
}

const view = (over: Partial<DetailView> = {}): DetailView => ({ layers: new Set(["mosquitoes", "pools", "swarms", "people", "interactions"]), focus: null, ...over });

test("a pool is a circle of its real area above its mark: pi r^2 = area, in the px of the view", () => {
  // 100 m2 is r = 5,64 m; at 10 px per metre that is 56,4 px
  assert.ok(Math.abs(poolRadius(100, "cell", 10) - Math.sqrt(100 / Math.PI) * 10) < 1e-9);
  // 25 m2 at 1,67 m per px is 1,7 px: the mark of the level (7 px in one cell) is the floor
  assert.equal(poolRadius(25, "cell", 1 / 1.6667), 7);
  assert.equal(poolRadius(25, "cells", 0), 4.5);
});

test("after a metric zoom, a click on a pool returns the pool, and a click outside it returns nothing", () => {
  // a 400 m window in a 600 px square: 1,5 px per m; the pool (100 m2, r 5,64 m) at 500 m east and 500 m south
  const frame = windowFrame(600, 600, 1000, { left: 300, top: 300, side: 400 });
  const pool = detail({ pools: [{ id: 5, cell: [0, 0], frac: [0.5, 0.5], area_m2: 100, habitat: "open", wet: true,
    eggs: 0, larvae: 0, pupae: 0 }], pools_total: 1 });
  const at = (ev: [number, number]) => hitDetail(frame, frame.s, ONE, pool, "cell", view({ cellM: 1000 }), ev[0], ev[1]);
  // the pool's centre in px: 500 m - 300 m = 200 m of the window, at 1,5 px per m = 300 px
  const centre = [300, 300] as const;
  assert.equal(at([centre[0], centre[1]])?.key, "p:5");
  assert.equal(at([centre[0] + 0.9 * poolRadius(100, "cell", 1.5), centre[1]])?.key, "p:5", "inside its drawn radius");
  assert.equal(at([50, 50]), null);
});

test("a click on a male of a swarm picks the male where he is drawn, around the site, not on the site", () => {
  const cellM = 1000;
  const frame = windowFrame(600, 600, cellM, { left: 400, top: 400, side: 200 });   // 3 px per m
  const site = { id: 9, cell: [0, 0] as [number, number], frac: [0.5, 0.5] as [number, number], capacity: 40, occupancy: 3 };
  // the site: (500 m, 500 m) of the cell, at (300 px, 300 px) of the window
  const male = mosquito({ id: 77, sex: "male", frac: [0.5, 0.5], swarm_site_id: 9 });
  const d = detail({ mosquitoes: [male], swarms: [site] });
  const [east, north] = swarmOffset(77, 9, 0.5);
  const expectX = 300 + east * 3, expectY = 300 - north * 3;
  const v = view({ cellM, swarmRadiusM: 0.5 });
  assert.equal(hitDetail(frame, frame.s, ONE, d, "cell", v, expectX, expectY)?.key, "m:77");
  // a point far from the site and the male is not a hit on him
  assert.equal(hitDetail(frame, frame.s, ONE, d, "cell", v, 560, 560)?.key ?? null, null);
});

test("the cell view (the whole cell) keeps the same mapping as before: a fraction of the cell is the same point", () => {
  const frame = windowFrame(600, 400, 1000, { left: 0, top: 0, side: 1000 });   // the square of 400 px, centred
  const m = mosquito({ id: 3, frac: [0.25, 0.5] });
  const d = detail({ mosquitoes: [m] });
  // (0.25, 0.5) of a 400 px square centred in a 600 px box: x = 100 + 100, y = 200
  assert.equal(hitDetail(frame, frame.s, ONE, d, "cell", view(), 200, 200)?.key, "m:3");
});

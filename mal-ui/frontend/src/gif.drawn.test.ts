import { test } from "node:test";
import assert from "node:assert/strict";
import type { Detail, DetailMosquito } from "./backend.ts";
import { drawnGeometry, type DetailView, type ViewBounds } from "./gif.ts";

// The drawn geometry of the one cell in view (gif.ts, drawnGeometry): the metres from the cell's north-west corner are the
// places drawDetail draws, and a pool's drawn radius is the real one where the canvas draws it at its real size.

const ONE: ViewBounds = { r0: 5, r1: 5, c0: 5, c1: 5 };
const ALL = new Set(["mosquitoes", "pools", "swarms", "people", "interactions"] as const);

function mosquito(over: Partial<DetailMosquito> & { id: number; frac: [number, number] }): DetailMosquito {
  return {
    sex: "female", cell: [5, 5], age_days: 3, gonotrophic_state: "host_seeking", infection_state: "susceptible",
    destination_pool: null, swarm_site_id: null, inseminated: null, ...over,
  };
}

function detail(over: Partial<Detail>): Detail {
  return {
    rows: [5, 5], cols: [5, 5], mosquitoes: [], mosquitoes_total: 0, people: [], people_total: 0,
    pools: [], pools_total: 0, swarms: [], bites: [], bites_total: 0, ...over,
  };
}

const view = (over: Partial<DetailView> = {}): DetailView => ({ layers: ALL, focus: null, cellM: 1000, ...over });

// a rect of one cell of 1000 m in a 41 000 px side: 41 px per metre, as the preview of the scale
const RECT = { x: 0, y: 0, w: 41000, h: 41000, s: 41000 };

test("a pool at the centre of the cell is at 500 m, and its circle is its real area when drawn at its real size", () => {
  const d = detail({ pools: [{ id: 7, cell: [5, 5], frac: [0.5, 0.5], area_m2: 25, habitat: "rural", wet: true, eggs: 0, larvae: 0, pupae: 0 }] });
  const [item] = drawnGeometry(RECT, RECT.s, ONE, d, view(), "cell");
  assert.equal(item!.kind, "pool");
  assert.equal(item!.id, 7);
  assert.ok(Math.abs(item!.xM - 500) < 1e-9 && Math.abs(item!.yM - 500) < 1e-9);
  const area = Math.PI * item!.rM! * item!.rM!;
  assert.ok(Math.abs(area - 25) / 25 < 1e-9, `drawn area ${area}`);
  assert.equal(item!.areaM2, 25);
});

test("a pool drawn at its minimum mark is published with the radius it is drawn with, not its real one", () => {
  // at 0,6 px per metre a 25 m2 pool is 1,7 px: drawn at the mark (7 px), so its drawn radius is 7 px in metres
  const small = { x: 0, y: 0, w: 600, h: 600, s: 600 };
  const d = detail({ pools: [{ id: 1, cell: [5, 5], frac: [0.5, 0.5], area_m2: 25, habitat: "rural", wet: false, eggs: 0, larvae: 0, pupae: 0 }] });
  const [item] = drawnGeometry(small, small.s, ONE, d, view(), "cell");
  assert.ok(Math.abs(item!.rM! - 7 / 0.6) < 1e-9);
});

test("a swarm's males are inside the swarm's radius, and they are marked illustrative", () => {
  const d = detail({
    swarms: [{ id: 3, cell: [5, 5], frac: [0.25, 0.75], capacity: 40, occupancy: 2 }],
    mosquitoes: [
      mosquito({ id: 11, sex: "male", frac: [0.25, 0.75], swarm_site_id: 3 }),
      mosquito({ id: 12, sex: "male", frac: [0.25, 0.75], swarm_site_id: 3 }),
    ],
  });
  const items = drawnGeometry(RECT, RECT.s, ONE, d, view(), "cell");
  const site = items.find((i) => i.kind === "swarm")!;
  assert.equal(site.occupancy, 2);
  assert.equal(site.rM, 0.5, "the swarm's radius is drawn at 41 px per metre");
  const males = items.filter((i) => i.kind === "swarm-male");
  assert.equal(males.length, 2);
  for (const m of males) {
    assert.equal(m.illustrative, true);
    assert.equal(m.swarm, 3);
    const dist = Math.hypot(m.xM - site.xM, m.yM - site.yM);
    assert.ok(dist <= 0.5 + 1e-9, `male at ${dist} m of the site`);
  }
});

test("a layer that is off draws nothing of its kind", () => {
  const d = detail({ pools: [{ id: 1, cell: [5, 5], frac: [0.5, 0.5], area_m2: 25, habitat: "rural", wet: true, eggs: 0, larvae: 0, pupae: 0 }] });
  assert.equal(drawnGeometry(RECT, RECT.s, ONE, d, view({ layers: new Set(["mosquitoes"]) }), "cell").length, 0);
});

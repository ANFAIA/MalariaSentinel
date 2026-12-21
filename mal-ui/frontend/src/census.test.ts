import { test } from "node:test";
import assert from "node:assert/strict";
import type { MapData, SimUpdate, Summary } from "./backend.ts";
import { sampleSentence, viewIndividuals, type Census, type PoolTable } from "./census.ts";
import { compactRecording, parseRecording, RecordingBackend, type Recording } from "./replay.ts";

// The individuals of a recorded frame and how the replay answers a view with them. The tiny case is checked by hand:
// a 2 by 2 map of 1000 m cells. Row 0 spans y 1000..2000 (its north border is y = 2000), column 1 spans x 1000..2000, so a
// point at (x, y) = (1250, 1750) is at fx = 0.25 from the west and fy = (2000 - 1750) / 1000 = 0.25 from the north.

const MAP: MapData = { rows: 2, cols: 2, cell_m: 1000, cells: [] };

const CENSUS: Census = {
  per_cell: 2,
  cells: [{
    cell: [0, 1],
    m: [[7, 1, 3, "host_seeking", "susceptible", 1250, 1750, null, null, 0], [8, 0, 5, "resting", "infeccioso", 1500, 1500, null, 4, null]],
    m_total: 5,
    p: [[1, "exposed", 1750, 1250]], p_total: 1,
    l: [[100, 1, 5, 2, 1]],
    s: [[4, 1500, 1500, 40, 1]],
    b: [[7, 1, 1250, 1750, 1], [8, "animal", 1500, 1500, 0]], b_total: 2,
  }],
};

const POOLS: PoolTable = {
  per_cell: 2,
  cells: [{ cell: [0, 1], total: 3, items: [[100, "open", 1100, 1900, 25], [101, "urban", 1200, 1800, 10]] }],
};

test("one cell: its individuals as the live backend lists them (positions in metres), with the sample noted", () => {
  const { individuals, detail } = viewIndividuals(CENSUS, POOLS, MAP, { rows: [0, 0], cols: [1, 1] });
  assert.ok(individuals);
  assert.deepEqual(individuals.cell, [0, 1]);
  assert.deepEqual(individuals.mosquitoes[0], {
    id: 7, sex: "female", age: 3, gonotrophic_state: "host_seeking", infection_state: "susceptible", position: [1250, 1750], cell: [0, 1],
  });
  assert.equal(individuals.mosquitoes[1]?.sex, "male");
  assert.deepEqual(individuals.people, [{ id: 1, cell: [0, 1], state: "exposed" }]);
  assert.deepEqual(individuals.pools, [
    { id: 100, cell: [0, 1], habitat: "open", wet: true, eggs: 5, larvae: 2, pupae: 1 },
    { id: 101, cell: [0, 1], habitat: "urban", wet: false, eggs: 0, larvae: 0, pupae: 0 },
  ]);
  // 2 of 5 mosquitoes and 2 of 3 pools are kept: the page says so
  assert.equal(individuals.note, "Showing mosquitoes 2 of 5, pools 2 of 3: the recording keeps at most 2 of each kind per cell.");
  // the detail of the same cell: the fractions from the west and the north borders
  assert.ok(detail);
  assert.deepEqual(detail.mosquitoes[0]?.frac, [0.25, 0.25]);
  assert.equal(detail.mosquitoes[0]?.inseminated, false);
  assert.equal(detail.mosquitoes[1]?.inseminated, null);
  assert.equal(detail.mosquitoes[1]?.swarm_site_id, 4);
  assert.equal(detail.mosquitoes_total, 5);
  assert.equal(detail.mosquitoes_stride, 3, "5 mosquitoes in 2 kept: a stride of 3");
  assert.deepEqual(detail.people[0]?.frac, [0.75, 0.75]);
  assert.deepEqual(detail.pools[0]?.frac, [0.1, 0.1]);
  assert.equal(detail.pools[0]?.area_m2, 25);
  assert.equal(detail.pools_total, 3);
  assert.deepEqual(detail.swarms, [{ id: 4, cell: [0, 1], frac: [0.5, 0.5], capacity: 40, occupancy: 1 }]);
  assert.deepEqual(detail.bites.map((b) => [b.mosquito, b.person, b.exposed]), [[7, 1, true], [8, "animal", false]]);
});

test("two to 36 cells: the detail only, with the individuals of every cell in view", () => {
  const { individuals, detail } = viewIndividuals(CENSUS, POOLS, MAP, { rows: [0, 1], cols: [0, 1] });
  assert.equal(individuals, null);
  assert.ok(detail);
  assert.deepEqual([detail.rows, detail.cols], [[0, 1], [0, 1]]);
  assert.equal(detail.mosquitoes.length, 2);
  assert.equal(detail.pools_total, 3);
});

test("a view the detail does not cover (more than 36 cells) or no view: aggregates only", () => {
  const big: MapData = { rows: 7, cols: 7, cell_m: 1000, cells: [] };
  assert.deepEqual(viewIndividuals(CENSUS, POOLS, big, { rows: [0, 6], cols: [0, 6] }), { individuals: null, detail: null });
  assert.deepEqual(viewIndividuals(CENSUS, POOLS, MAP, null), { individuals: null, detail: null });
});

test("a cell with no recorded individual lists none and says nothing of a sample", () => {
  const { individuals } = viewIndividuals(CENSUS, POOLS, MAP, { rows: [1, 1], cols: [1, 1] });
  assert.deepEqual(individuals, { cell: [1, 1], mosquitoes: [], people: [], pools: [] });
});

test("a frame with no census says that the recording holds no individuals", () => {
  const { individuals, detail } = viewIndividuals(undefined, undefined, MAP, { rows: [0, 0], cols: [1, 1] });
  assert.equal(detail, null);
  assert.deepEqual(individuals?.mosquitoes, []);
  assert.match(individuals?.note ?? "", /holds no individuals.*run the scenario again/);
});

test("sampleSentence names each kind that is a sample, and nothing when all is shown", () => {
  assert.equal(sampleSentence([["mosquitoes", 3, 3], ["people", 1, 1]], 100), null);
  assert.equal(sampleSentence([["mosquitoes", 100, 1234], ["pools", 2, 2]], 100),
    "Showing mosquitoes 100 of 1,234: the recording keeps at most 100 of each kind per cell.");
});

// --- through the replay backend ---------------------------------------------------------------

function summary(day: number): Summary {
  return {
    day, females: 1, males: 1, infectious: 0, eggs: 0, larvae: 0, pupae: 0, wet_pools: 1, pools: 3, pools_with_immatures: 1,
    people: 1, rain_mm: null, temperature_c: 25, moisture_z: 0, transmission: null,
  };
}

function frame(i: number, total: number, census?: Census): SimUpdate & { census?: Census } {
  return {
    state: i === total - 1 ? "finished" : "running", day: i, days_total: total, summary: summary(i),
    history: Array.from({ length: i }, (_, k) => summary(k + 1)),
    map: { rows: 2, cols: 2, cell_m: 1000, cells: [0, 1, 2, 3].map((k) => ({ row: k >> 1, col: k & 1, adults: i })) },
    individuals: null, ...(census ? { census } : {}),
  };
}

function withCensus(): Recording {
  const second: Census = { per_cell: 2, cells: [{ cell: [0, 1], m: [[7, 1, 4, "fed", "susceptible", 1300, 1700, null, null, 1]], m_total: 1 }] };
  return { id: "R", version: 2, frames: [frame(0, 2, CENSUS), frame(1, 2, second)], pools: POOLS };
}

test("the replay answers a one-cell view with that cell's individuals of the current frame, and aggregates otherwise", async () => {
  const backend = new RecordingBackend(withCensus(), { intervalMs: 0 });
  const shown: SimUpdate[] = [];
  backend.onUpdate((u) => shown.push(u));
  assert.equal(shown.at(-1)?.individuals, null, "no view yet: the whole map, aggregates");
  await backend.setView([0, 0], [1, 1]);
  const one = shown.at(-1);
  assert.equal(one?.individuals?.mosquitoes.length, 2);
  assert.equal(one?.detail?.mosquitoes.length, 2);
  assert.ok(!("census" in (one ?? {})), "the census is not part of the update");
  backend.stepForward();
  const next = shown.at(-1);
  assert.equal(next?.day, 1);
  assert.deepEqual(next?.individuals?.mosquitoes.map((m) => m.id), [7]);
  assert.deepEqual(next?.individuals?.mosquitoes[0]?.position, [1300, 1700]);
  assert.equal(next?.individuals?.pools[0]?.wet, false, "the pool is not listed in this frame: dry and empty");
  await backend.setView([0, 1], [0, 1]);
  assert.equal(shown.at(-1)?.individuals, null, "four cells: the detail, not the cell's individuals");
  assert.ok(shown.at(-1)?.detail);
  await backend.close();
});

test("the census and the pool table survive the compact form and the parser", () => {
  const compact = JSON.parse(JSON.stringify(compactRecording(withCensus())));
  assert.equal(compact.frames[0].history_len, 0);
  const back = parseRecording(compact);
  assert.deepEqual(back.pools, POOLS);
  assert.deepEqual(back.frames[0]?.census, CENSUS);
});

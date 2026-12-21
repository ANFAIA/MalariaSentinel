// The individuals of a recorded frame, and how the replay answers a view with them. Pure: no DOM, no timers.
// Format written by mal-core/src/mal_core/abm/tests/scenarios/recording.py (build_census, build_pool_table); the shapes
// answered are the live backend's (backend.ts: Individuals for one cell, Detail for 1 to 36 cells; backend.rs read_view).

import type {
  Detail, DetailBite, DetailMosquito, DetailPerson, DetailPool, DetailSwarm, Individuals, MapData, MosquitoEntry,
  PersonEntry, PoolEntry,
} from "./backend.ts";

type Item = unknown[];

/** The individuals of one cell of one frame. Items are arrays (see recording.py); `*_total` counts what the cell holds. */
export interface CensusCell {
  cell: [number, number];
  /** mosquitoes: [id, female(1/0), age_days, gonotrophic_state, infection_state, x, y, destination_pool, swarm_site_id, inseminated] */
  m?: Item[]; m_total?: number;
  /** people: [id, state, x, y] */
  p?: Item[]; p_total?: number;
  /** pools of the pool table that are wet or hold immatures: [id, wet(1/0), eggs, larvae, pupae] */
  l?: Item[];
  /** swarm sites holding males: [id, x, y, capacity, occupancy] */
  s?: Item[];
  /** bites of the last day: [mosquito, person or "animal", x, y, exposed(1/0)] */
  b?: Item[]; b_total?: number;
}
export interface Census { per_cell: number; cells: CensusCell[] }

/** The pools of the run, once: per cell the kept sample `items` ([id, habitat, x, y, area_m2]) and the `total` the cell holds. */
export interface PoolTable { per_cell: number; cells: { cell: [number, number]; total: number; items: Item[] }[] }

/** Items per kind of a `Detail` (the live backend's limit, backend.rs DETAIL_LIMIT) and its largest view in cells. */
const DETAIL_LIMIT = 1000;
const DETAIL_MAX_CELLS = 36;

export interface ViewBox { rows: readonly [number, number]; cols: readonly [number, number] }

/** What a view of a frame shows: the individuals of its one cell, the detail of its 1 to 36 cells (null otherwise). */
export interface ViewIndividuals { individuals: Individuals | null; detail: Detail | null }

const num = (v: unknown): number => (typeof v === "number" ? v : Number(v));

function frac(map: MapData, cell: readonly [number, number], x: number, y: number): [number, number] {
  const res = map.cell_m ?? 1;
  const clamp = (v: number): number => Math.min(0.999999, Math.max(0, v));
  return [clamp((x - cell[1] * res) / res), clamp(((map.rows - cell[0]) * res - y) / res)];
}

/** A fixed-stride sample of at most `limit` items (the engine's way, backend.rs `stride_for`). */
function stride<T>(items: T[], total: number, limit: number): { kept: T[]; stride: number } {
  const k = Math.max(1, Math.ceil(items.length / limit));
  const kept = k === 1 ? items : items.filter((_, i) => i % k === 0);
  return { kept, stride: kept.length === 0 ? 1 : Math.max(1, Math.ceil(total / kept.length)) };
}

const NO_RECORD = "This recording holds no individuals: run the scenario again";

/** The sentence that says how many of each kind are shown when the recording keeps only a sample (null when it is whole). */
export function sampleSentence(shown: [string, number, number][], perCell: number): string | null {
  const parts = shown.filter(([, n, total]) => total > n).map(([name, n, total]) => `${name} ${n.toLocaleString("en-US")} of ${total.toLocaleString("en-US")}`);
  if (parts.length === 0) return null;
  return `Showing ${parts.join(", ")}: the recording keeps at most ${perCell.toLocaleString("en-US")} of each kind per cell.`;
}

/**
 * The individuals the replay answers for `view` on one frame. One cell: that cell's `Individuals` (and its `Detail`, as the
 * live backend sends both); 2 to 36 cells: the `Detail`; more or no view: nothing, the aggregates. A frame with no census (a
 * recording made with no individuals) answers the one cell with empty lists and a note that says so.
 */
export function viewIndividuals(
  census: Census | undefined, pools: PoolTable | undefined, map: MapData, view: ViewBox | null,
): ViewIndividuals {
  const none: ViewIndividuals = { individuals: null, detail: null };
  if (view === null) return none;
  const r0 = Math.max(view.rows[0], 0), r1 = Math.min(view.rows[1], map.rows - 1);
  const c0 = Math.max(view.cols[0], 0), c1 = Math.min(view.cols[1], map.cols - 1);
  const n = Math.max(0, r1 - r0 + 1) * Math.max(0, c1 - c0 + 1);
  if (n < 1 || n > DETAIL_MAX_CELLS) return none;
  if (census === undefined || map.cell_m === undefined) {
    return n === 1
      ? { individuals: { cell: [r0, c0], mosquitoes: [], people: [], pools: [], note: NO_RECORD }, detail: null }
      : none;
  }
  const inView = (cell: readonly [number, number]): boolean => cell[0] >= r0 && cell[0] <= r1 && cell[1] >= c0 && cell[1] <= c1;
  const held = census.cells.filter((c) => inView(c.cell));
  const poolCells = (pools?.cells ?? []).filter((c) => inView(c.cell));
  const state = new Map<number, Item>();
  for (const c of held) for (const l of c.l ?? []) state.set(num(l[0]), l);

  // detail: every kind with its fraction inside its cell
  const mosquitoes: DetailMosquito[] = [];
  const people: DetailPerson[] = [];
  const bites: DetailBite[] = [];
  const swarms: DetailSwarm[] = [];
  const detailPools: DetailPool[] = [];
  let mTotal = 0, pTotal = 0, bTotal = 0, lTotal = 0;
  for (const c of held) {
    mTotal += c.m_total ?? c.m?.length ?? 0;
    pTotal += c.p_total ?? c.p?.length ?? 0;
    bTotal += c.b_total ?? c.b?.length ?? 0;
    for (const m of c.m ?? []) {
      const x = num(m[5]), y = num(m[6]);
      const insem = m[9];
      mosquitoes.push({
        id: num(m[0]), sex: m[1] === 1 ? "female" : "male", cell: c.cell, frac: frac(map, c.cell, x, y), age_days: num(m[2]),
        gonotrophic_state: String(m[3]), infection_state: String(m[4]), destination_pool: m[7] === null ? null : num(m[7]),
        swarm_site_id: m[8] === null ? null : num(m[8]), inseminated: insem === null ? null : insem === 1,
      });
    }
    for (const p of c.p ?? []) people.push({ id: num(p[0]), cell: c.cell, frac: frac(map, c.cell, num(p[2]), num(p[3])), state: String(p[1]) });
    for (const b of c.b ?? []) {
      bites.push({ mosquito: num(b[0]), person: b[1] === "animal" ? "animal" : num(b[1]), cell: c.cell,
        frac: frac(map, c.cell, num(b[2]), num(b[3])), exposed: b[4] === 1 });
    }
    for (const s of c.s ?? []) {
      swarms.push({ id: num(s[0]), cell: c.cell, frac: frac(map, c.cell, num(s[1]), num(s[2])), capacity: num(s[3]), occupancy: num(s[4]) });
    }
  }
  for (const pc of poolCells) {
    lTotal += pc.total;
    for (const it of pc.items) {
      const st = state.get(num(it[0]));
      detailPools.push({
        id: num(it[0]), cell: pc.cell, frac: frac(map, pc.cell, num(it[2]), num(it[3])), area_m2: num(it[4]), habitat: String(it[1]),
        wet: st !== undefined && st[1] === 1, eggs: st === undefined ? 0 : num(st[2]), larvae: st === undefined ? 0 : num(st[3]),
        pupae: st === undefined ? 0 : num(st[4]),
      });
    }
  }
  const m = stride(mosquitoes, mTotal, DETAIL_LIMIT), p = stride(people, pTotal, DETAIL_LIMIT);
  const l = stride(detailPools, lTotal, DETAIL_LIMIT), b = stride(bites, bTotal, DETAIL_LIMIT);
  const detail: Detail = {
    rows: [r0, r1], cols: [c0, c1],
    mosquitoes: m.kept, mosquitoes_total: mTotal, mosquitoes_stride: m.stride,
    people: p.kept, people_total: pTotal, people_stride: p.stride,
    pools: l.kept, pools_total: lTotal, pools_stride: l.stride,
    swarms, bites: b.kept, bites_total: bTotal,
  };
  if (n !== 1) return { individuals: null, detail };

  // one cell: the individuals as the live backend lists them (position in metres, no fraction)
  const cell: [number, number] = [r0, c0];
  const mine = held[0];
  const entries: MosquitoEntry[] = (mine?.m ?? []).map((it) => ({
    id: num(it[0]), sex: it[1] === 1 ? "female" : "male", age: num(it[2]), gonotrophic_state: String(it[3]),
    infection_state: String(it[4]), position: [num(it[5]), num(it[6])], cell,
  }));
  const persons: PersonEntry[] = (mine?.p ?? []).map((it) => ({ id: num(it[0]), cell, state: String(it[1]) }));
  const poolEntries: PoolEntry[] = detailPools.map((d) => ({
    id: d.id, cell, habitat: d.habitat, wet: d.wet, eggs: d.eggs, larvae: d.larvae, pupae: d.pupae,
  }));
  const individuals: Individuals = { cell, mosquitoes: entries, people: persons, pools: poolEntries };
  const note = sampleSentence([
    ["mosquitoes", entries.length, mTotal], ["people", persons.length, pTotal], ["pools", poolEntries.length, lTotal],
  ], census.per_cell);
  if (note !== null) individuals.note = note;
  return { individuals, detail };
}

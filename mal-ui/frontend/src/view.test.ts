import { test } from "node:test";
import assert from "node:assert/strict";
import { View, rangePan, rangeZoom } from "./view.ts";

test("the zoom by halves: a range takes half its cells in (rounded up), and twice as many out, around the pivot", () => {
  // 4 rows, the range of all of them: in, the two rows that hold the pivot 1 (the round half up at the edge)
  assert.deepEqual(rangeZoom([0, 3], 4, 1, true), [1, 2]);
  // 5 columns, the range of all: in, 3 columns; the pivot 1 stays inside
  assert.deepEqual(rangeZoom([0, 4], 5, 1, true), [0, 2]);
  // out from one cell at 2: two cells, the pivot still in it
  assert.deepEqual(rangeZoom([2, 2], 10, 2, false), [2, 3]);
  // out never passes the grid; in never goes below one cell
  assert.deepEqual(rangeZoom([0, 2], 4, 0, false), [0, 3]);
  assert.deepEqual(rangeZoom([1, 1], 4, 1, true), [1, 1]);
});

test("the zoom by halves keeps the range inside the grid, whatever the pivot", () => {
  for (const pivot of [0, 1, 5, 9]) {
    const r = rangeZoom([0, 9], 10, pivot, true);
    assert.ok(r[0] >= 0 && r[1] <= 9, `${r}`);
    assert.equal(r[1] - r[0] + 1, 5);
  }
  assert.deepEqual(rangeZoom([0, 9], 10, 9, true), [5, 9]);
  assert.deepEqual(rangeZoom([0, 9], 10, 0, true), [0, 4]);
});

test("a pan moves the range by whole cells, kept inside the grid, and its length does not change", () => {
  assert.deepEqual(rangePan([2, 4], 10, 1), [3, 5]);
  assert.deepEqual(rangePan([2, 4], 10, -5), [0, 2]);
  assert.deepEqual(rangePan([8, 9], 10, 3), [8, 9]);
  assert.deepEqual(rangePan([0, 9], 10, 1), [0, 9]);
});

const key = (cells: ReadonlyArray<readonly [number, number]>): string[] => cells.map(([r, c]) => `${r},${c}`).sort();

test("L17: zooming on rows 2-4 and columns 5-7 holds exactly those 9 cells", () => {
  const v = new View(56, 61);
  v.zoomOn([2, 4], [5, 7]);
  const expected: string[] = [];
  for (let r = 2; r <= 4; r++) for (let c = 5; c <= 7; c++) expected.push(`${r},${c}`);
  assert.deepEqual(key(v.cellsHeld()), expected.sort());
});

test("L19: moving the view one column right holds rows 2-4, columns 6-8, and no cell of column 5", () => {
  const v = new View(56, 61);
  v.zoomOn([2, 4], [5, 7]);
  v.moveView(0, 1);
  const expected: string[] = [];
  for (let r = 2; r <= 4; r++) for (let c = 6; c <= 8; c++) expected.push(`${r},${c}`);
  assert.deepEqual(key(v.cellsHeld()), expected.sort());
  assert.ok(v.cellsHeld().every(([, c]) => c !== 5));
});

test("L20: zooming out holds all the cells of the grid", () => {
  const v = new View(56, 61);
  v.zoomOn([2, 4], [5, 7]);
  v.zoomOut();
  assert.equal(v.cellsHeld().length, 56 * 61);
});

test("L21: a zoom leaving the map is clipped to its 4 cells and does not throw", () => {
  const rows = 56;
  const cols = 61;
  const v = new View(rows, cols);
  assert.doesNotThrow(() => v.zoomOn([rows - 2, rows + 1], [cols - 2, cols + 1]));
  assert.deepEqual(key(v.cellsHeld()), [
    `${rows - 2},${cols - 2}`, `${rows - 2},${cols - 1}`, `${rows - 1},${cols - 2}`, `${rows - 1},${cols - 1}`,
  ].sort());
});

test("L27: a view of exactly one cell shows individuals, any other view shows aggregates", () => {
  const v = new View(56, 61);
  v.zoomOn([4, 4], [6, 6]);
  assert.equal(v.mode(), "individuals");
  v.zoomOn([3, 5], [5, 7]);
  assert.equal(v.mode(), "aggregates");
});

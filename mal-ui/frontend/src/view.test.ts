import { test } from "node:test";
import assert from "node:assert/strict";
import { View } from "./view.ts";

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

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

import { test } from "node:test";
import assert from "node:assert/strict";
import { adultsWord, cellLabel, describePosition, moveCell, placeBubble } from "./map-cells.ts";

const stage = { width: 400, height: 300 };
const size = { width: 160, height: 120 };
const cellAt = (left: number, top: number) => ({ left, top, width: 40, height: 40 });

test("U1: the bubble sits to the right of its cell, vertically centred on it, when it fits", () => {
  const p = placeBubble(cellAt(20, 130), stage, size);
  assert.equal(p.side, "right");
  assert.equal(p.left, 20 + 40 + 10);
  assert.equal(p.top, 150 - 60); // the cell's centre (150) less half the bubble
  assert.equal(p.tail, 60); // the pointer at the middle of the bubble
});

test("U1: a cell near the right edge turns the bubble to the left of it", () => {
  const p = placeBubble(cellAt(300, 0), stage, size);
  assert.equal(p.side, "left");
  assert.equal(p.left, 300 - 10 - 160);
});

test("U1: the bubble never leaves the stage: it is clamped at the top and the bottom", () => {
  const top = placeBubble(cellAt(20, 0), stage, size);
  assert.equal(top.top, 0);
  assert.equal(top.tail, 20, "the pointer still meets the bubble at the cell's middle");
  const bottom = placeBubble(cellAt(20, 260), stage, size);
  assert.equal(bottom.top, 300 - 120);
});

test("U1: when neither side fits, the bubble is clamped to the stage and the tail still points at the cell", () => {
  const narrow = { width: 200, height: 300 };
  const p = placeBubble(cellAt(55, 100), narrow, size);
  assert.ok(p.left >= 0 && p.left + size.width <= narrow.width);
  assert.ok(p.tail >= 12 && p.tail <= size.height - 12);
});

test("U1: the tail is kept off the corners", () => {
  const flat = { left: 20, top: 0, width: 40, height: 2 }; // its centre is 1 px from the top edge
  assert.equal(placeBubble(flat, stage, size).tail, 12);
  assert.equal(placeBubble({ ...flat, top: 280, height: 2 }, stage, size).tail, 101);
});

test("U5/U1: a position is named by its third of the cell, in words", () => {
  assert.equal(describePosition(0.49, 0.5), "center");
  assert.equal(describePosition(0.05, 0.05), "northwest");
  assert.equal(describePosition(0.95, 0.95), "southeast");
  assert.equal(describePosition(0.95, 0.05), "northeast");
  assert.equal(describePosition(0.5, 0.95), "south");
});

test("U1: the page reads the adults of a cell in English, singular for one", () => {
  assert.equal(adultsWord(686), "686 adults");
  assert.equal(adultsWord(1), "1 adult");
  assert.equal(adultsWord(0), "0 adults");
});

test("U2: a cell is named by its row, its column and its adults, singular for one", () => {
  assert.equal(cellLabel(3, 4, 686), "fila 3, columna 4, 686 adultos");
  assert.equal(cellLabel(0, 0, 1), "fila 0, columna 0, 1 adulto");
  assert.equal(cellLabel(0, 0, 0), "fila 0, columna 0, 0 adultos");
});

test("U2: the arrow keys move between the cells of a rectangular view, and stop at its edges", () => {
  const shape = [3, 3];
  assert.deepEqual(moveCell(shape, [0, 0], "ArrowRight"), [0, 1]);
  assert.deepEqual(moveCell(shape, [0, 2], "ArrowRight"), null);
  assert.deepEqual(moveCell(shape, [1, 2], "ArrowLeft"), [1, 1]);
  assert.deepEqual(moveCell(shape, [0, 0], "ArrowLeft"), null);
  assert.deepEqual(moveCell(shape, [0, 1], "ArrowDown"), [1, 1]);
  assert.deepEqual(moveCell(shape, [1, 1], "ArrowUp"), [0, 1]);
  assert.deepEqual(moveCell(shape, [0, 0], "ArrowUp"), null);
  assert.deepEqual(moveCell(shape, [1, 2], "ArrowDown"), null);
  assert.deepEqual(moveCell(shape, [1, 2], "Home"), [1, 0]);
  assert.deepEqual(moveCell(shape, [1, 0], "End"), [1, 2]);
  assert.equal(moveCell(shape, [1, 0], "a"), null);
});

test("U2: a shorter row lands on its last cell when moving down or up", () => {
  const shape = [3, 1];
  assert.deepEqual(moveCell(shape, [0, 2], "ArrowDown"), [1, 0]);
  assert.deepEqual(moveCell([1, 3], [1, 2], "ArrowUp"), [0, 0]);
});

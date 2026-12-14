// Pure helpers of the map's cells (no DOM): where the cell menu sits beside its cell, how a cell and a position are
// named for the reader, and where the arrow keys move the focus. ui.ts reads the boxes from the page and calls these.

export interface Box { readonly left: number; readonly top: number; readonly width: number; readonly height: number }
export interface Size { readonly width: number; readonly height: number }
export interface Placement { readonly side: "right" | "left"; readonly left: number; readonly top: number; readonly tail: number }

/** Distance of the pointer's tip from the bubble's top or bottom edge, so it never sits on a corner. */
const TAIL_MARGIN = 12;

const clamp = (x: number, lo: number, hi: number): number => Math.min(Math.max(x, lo), Math.max(lo, hi));

/**
 * Places a bubble of `size` beside `cell`, inside `stage` (all boxes in the same coordinates, the stage's top left being
 * the origin). It goes to the right of the cell; when it does not fit there it goes to the left. Vertically it is
 * centred on the cell and kept inside the stage. `tail` is the height, from the bubble's top, where its pointer meets
 * the bubble, so the pointer aims at the cell even when the bubble had to move.
 */
export function placeBubble(cell: Box, stage: Size, size: Size, gap = 10): Placement {
  const right = cell.left + cell.width + gap;
  const left = cell.left - gap - size.width;
  const fitsRight = right + size.width <= stage.width;
  const fitsLeft = left >= 0;
  // when neither side fits, the side with more room, then clamped to the stage (it may then cover part of the cell)
  const side: "right" | "left" = fitsRight ? "right" : fitsLeft ? "left" : (stage.width - right >= left + size.width ? "right" : "left");
  const x = clamp(side === "right" ? right : left, 0, stage.width - size.width);
  const centre = cell.top + cell.height / 2;
  const y = clamp(centre - size.height / 2, 0, stage.height - size.height);
  const tail = clamp(centre - y, TAIL_MARGIN, size.height - TAIL_MARGIN);
  return { side, left: x, top: y, tail };
}

const POSITION_NAMES = [
  ["northwest", "north", "northeast"],
  ["west", "center", "east"],
  ["southwest", "south", "southeast"],
] as const;

/** A position inside a cell (fractions from its north-west corner, `fy` from the north border) in words: its third. */
export function describePosition(fx: number, fy: number): string {
  const col = clamp(Math.floor(fx * 3), 0, 2);
  const row = clamp(Math.floor(fy * 3), 0, 2);
  return POSITION_NAMES[row]?.[col] ?? "center";
}

/**
 * The accessible name of a grid cell: its row and column (the numbers of the zoom fields) and its adults. The contract
 * fixes this name (ui-contract.md section 4, the gridcell `aria-label`), so its words stay as they are.
 */
export function cellLabel(row: number, col: number, adults: number): string {
  return `fila ${row}, columna ${col}, ${adultsText(adults)}`;
}

/** `1 adulto`, `686 adultos` (the accessible name of a cell, see `cellLabel`). */
export function adultsText(adults: number): string {
  return `${adults} ${adults === 1 ? "adulto" : "adultos"}`;
}

/** The count of adults as the page shows it to the reader: `1 adult`, `686 adults`. */
export function adultsWord(adults: number): string {
  return `${adults} ${adults === 1 ? "adult" : "adults"}`;
}

/**
 * The cell the arrow keys (or Home and End) move the focus to, from the cell at `at` (an index of row and an index of
 * column). `shape[r]` is the number of cells in row r. Null when the key does not move the focus from there.
 */
export function moveCell(shape: readonly number[], at: readonly [number, number], key: string): [number, number] | null {
  const [r, c] = at;
  const rowLength = shape[r] ?? 0;
  switch (key) {
    case "ArrowRight": return c + 1 < rowLength ? [r, c + 1] : null;
    case "ArrowLeft": return c > 0 ? [r, c - 1] : null;
    case "ArrowDown": return r + 1 < shape.length ? [r + 1, Math.min(c, (shape[r + 1] ?? 1) - 1)] : null;
    case "ArrowUp": return r > 0 ? [r - 1, Math.min(c, (shape[r - 1] ?? 1) - 1)] : null;
    case "Home": return rowLength > 0 ? [r, 0] : null;
    case "End": return rowLength > 0 ? [r, rowLength - 1] : null;
    default: return null;
  }
}

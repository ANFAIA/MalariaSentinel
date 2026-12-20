// Pure view logic of the zoom: which cells of the grid the view holds. No DOM.
// Ranges are INCLUSIVE and zero-based; a cell is [row, column].

export type Range = readonly [number, number];
export type Cell = readonly [number, number];

/** Clip an inclusive range to 0..size-1; a range wholly outside the map becomes empty (lo > hi). */
function clip(range: Range, size: number): Range {
  return [Math.max(range[0], 0), Math.min(range[1], size - 1)];
}

export type Mode = "individuals" | "aggregates";

export class View {
  readonly rows: number;
  readonly cols: number;
  #rowRange: Range;
  #colRange: Range;

  constructor(rows: number, cols: number) {
    this.rows = rows;
    this.cols = cols;
    this.#rowRange = [0, rows - 1];
    this.#colRange = [0, cols - 1];
  }

  zoomOn(rows: Range, cols: Range): void {
    this.#rowRange = clip(rows, this.rows);
    this.#colRange = clip(cols, this.cols);
  }

  moveView(dRow: number, dCol: number): void {
    this.#rowRange = clip([this.#rowRange[0] + dRow, this.#rowRange[1] + dRow], this.rows);
    this.#colRange = clip([this.#colRange[0] + dCol, this.#colRange[1] + dCol], this.cols);
  }

  zoomOut(): void {
    this.#rowRange = [0, this.rows - 1];
    this.#colRange = [0, this.cols - 1];
  }

  /** The bounds of the view: inclusive ranges, clipped to the grid (lo > hi when the view holds no cell). */
  bounds(): { rows: Range; cols: Range } {
    return { rows: this.#rowRange, cols: this.#colRange };
  }

  /** Assumption A7: individuals when the view holds exactly one cell, aggregates otherwise. */
  mode(): Mode {
    return this.cellsHeld().length === 1 ? "individuals" : "aggregates";
  }

  cellsHeld(): Cell[] {
    const cells: Cell[] = [];
    for (let r = this.#rowRange[0]; r <= this.#rowRange[1]; r++) {
      for (let c = this.#colRange[0]; c <= this.#colRange[1]; c++) cells.push([r, c]);
    }
    return cells;
  }
}

/**
 * One zoom step of a range of cells along one axis (`size` cells in all): in, the range takes half its cells (rounded up,
 * at least one); out, it takes twice as many (up to `size`). The range keeps the cell `pivot` where it was, as near as the
 * grid allows, and never leaves 0..size-1 (it is moved inside, not clipped).
 */
export function rangeZoom(range: Range, size: number, pivot: number, zoomIn: boolean): [number, number] {
  const len = range[1] - range[0] + 1;
  const nlen = zoomIn ? Math.max(1, Math.ceil(len / 2)) : Math.min(size, len * 2);
  const rel = len > 0 ? (pivot - range[0]) / len : 0;
  const lo = Math.min(Math.max(Math.round(pivot - rel * nlen), 0), size - nlen);
  return [lo, lo + nlen - 1];
}

/** A range of cells moved by `delta` cells along one axis, kept inside 0..size-1 (its length does not change). */
export function rangePan(range: Range, size: number, delta: number): [number, number] {
  const len = range[1] - range[0] + 1;
  const lo = Math.min(Math.max(range[0] + delta, 0), size - len);
  return [lo, lo + len - 1];
}

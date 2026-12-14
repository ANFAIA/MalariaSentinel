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

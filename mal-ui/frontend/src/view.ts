// Pure view logic of the zoom: which cells of the grid the view holds. No DOM.
// Ranges are INCLUSIVE and zero-based; a cell is [row, column].

export type Range = readonly [number, number];
export type Cell = readonly [number, number];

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
    this.#rowRange = rows;
    this.#colRange = cols;
  }

  moveView(dRow: number, dCol: number): void {
    this.#rowRange = [this.#rowRange[0] + dRow, this.#rowRange[1] + dRow];
    this.#colRange = [this.#colRange[0] + dCol, this.#colRange[1] + dCol];
  }

  zoomOut(): void {
    this.#rowRange = [0, this.rows - 1];
    this.#colRange = [0, this.cols - 1];
  }

  cellsHeld(): Cell[] {
    const cells: Cell[] = [];
    for (let r = this.#rowRange[0]; r <= this.#rowRange[1]; r++) {
      for (let c = this.#colRange[0]; c <= this.#colRange[1]; c++) cells.push([r, c]);
    }
    return cells;
  }
}

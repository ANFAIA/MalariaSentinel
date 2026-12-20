// The zoom gesture of the tests, shared by the unit tests of the page: the whole territory ("Show whole map"), then a
// range by the keyboard (Shift+Enter on one corner cell and on the opposite one), as a reader does. The numeric fields
// are retired (2026-12-20), so no test writes into them. Not a test file itself (the runner picks *.test.ts).

interface Pager {
  doc: Document;
  q: (sel: string) => HTMLElement;
}

/** A zoom to the inclusive range of cells (rows, cols), 0-based, by the keyboard on the map's cells. */
export function zoomRange(p: Pager, rows: [number | string, number | string], cols: [number | string, number | string]): void {
  p.q('[aria-label="show whole map"]').click();
  shiftEnter(p, Number(rows[0]), Number(cols[0]));
  shiftEnter(p, Number(rows[1]), Number(cols[1]));
}

/** The whole territory: the "Show whole map" button. */
export function zoomWhole(p: Pager): void {
  p.q('[aria-label="show whole map"]').click();
}

function shiftEnter(p: Pager, row: number, col: number): void {
  const cell = p.doc.querySelector(`[role="gridcell"][data-row="${row}"][data-col="${col}"]`) as HTMLElement | null;
  if (!cell) throw new Error(`no cell (${row}, ${col}) in the view`);
  const Ev = (p.doc.defaultView as unknown as typeof globalThis).Event;
  const ev = new Ev("keydown", { bubbles: true, cancelable: true });
  Object.defineProperty(ev, "key", { value: "Enter" });
  Object.defineProperty(ev, "shiftKey", { value: true });
  cell.dispatchEvent(ev);
}

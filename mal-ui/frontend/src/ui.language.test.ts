import { test } from "node:test";
import assert from "node:assert/strict";
import { parseHTML } from "linkedom";
import { MockBackend } from "./backend.ts";
import { mount, type App } from "./ui.ts";
import { zoomRange } from "./test-zoom.ts";

// The page is in English (the decision for the live app): no Spanish word may show as visible text. The check reads the
// text of the page after the actions that show the most text (launch, the cell menu, the addition, the zoom notes).
// Attributes are not read: the contract fixes some of them (the cell's accessible name) and they are not visible.

const SPANISH = /[áéíóúñ¿¡]|\b(hasta|celda|celdas|fila|filas|columna|columnas|posici[oó]n|posiciones|vista|elige|haz|a[ñn]adir|aquí|cerrar|individuos|charca|charcas|persona|personas|territorio|rango|primer|segundo|menor|igual|recorta|tamaño|ning[uú]n|colocar|clic|dentro|otra|ver)\b/i;

function page(): { doc: Document; app: App; q: (sel: string) => HTMLElement } {
  const { document } = parseHTML('<!doctype html><html><body><main id="app"></main></body></html>');
  const doc = document as unknown as Document;
  const app = mount(doc, doc.getElementById("app") as HTMLElement, new MockBackend({ tickMs: 0, rows: 4, cols: 5 }));
  const q = (sel: string): HTMLElement => {
    const e = doc.querySelector(sel);
    assert.ok(e, `missing ${sel}`);
    return e as HTMLElement;
  };
  return { doc, app, q };
}

const label = (name: string): string => `[aria-label="${name}"]`;

test("the visible text of the page is in English after the main actions", async () => {
  const p = page();
  const shown: string[] = [];
  // The constants panel shows the descriptions of model_constants.yaml, which are written in Spanish in the repository:
  // that text is data from the configuration, not interface text, so it is left out of the check.
  const snapshot = (): void => {
    const all = p.doc.body.textContent ?? "";
    const data = p.doc.querySelector('[aria-label="constants panel"]')?.textContent ?? "";
    shown.push(data ? all.replace(data, "") : all);
  };

  p.q(label("launch form")).dispatchEvent(new (p.doc.defaultView as unknown as typeof globalThis).Event("submit", { cancelable: true }));
  await p.app.settled();
  snapshot();

  // the cell menu of a cell in view
  p.q('[role="gridcell"][data-row="1"][data-col="2"]').click();
  snapshot();
  p.q('[aria-label="cell menu"] [data-action="close"]').click();

  // the addition: the hint, a position placed
  p.q('[aria-label="edit tools"] [aria-label="add"]').click();
  await p.app.settled();
  snapshot();
  p.q('[role="gridcell"][data-row="0"][data-col="3"]').click();
  await p.app.settled();
  snapshot();
  p.q('[aria-label="placement"]').click();
  snapshot();
  p.q('[aria-label="cancel add"]').click();

  // zoom: a range given backwards (its corners in either order), a range of two rows, a single cell
  const zoom = (rows: [string, string], cols: [string, string]): void => {
    zoomRange(p, [rows[0], rows[1]], [cols[0], cols[1]]);
  };
  zoom(["3", "1"], ["0", "4"]);
  snapshot();
  zoom(["2", "3"], ["0", "1"]);
  snapshot();
  zoom(["2", "2"], ["0", "0"]);
  snapshot();

  // the changes list, the options shown and the summary are text too
  snapshot();

  for (const text of shown) {
    const hit = SPANISH.exec(text);
    assert.equal(hit, null, `Spanish word in the visible text: "${hit?.[0]}" in "${text.slice(0, 200)}"`);
  }
  assert.ok(shown.some((t) => t.includes("until day")), "the English words of the page are read");
});

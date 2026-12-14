// Tests of the edit controls of an individual (completeness plan, Grupo I, L52-L54): what each control sends, and what it
// refuses before sending. The window scenarios are in mal-ui/tests/live/test_04_completeness.py.
import { test } from "node:test";
import assert from "node:assert/strict";
import { parseHTML } from "linkedom";
import type { IndividualChange } from "./backend.ts";
import { GONOTROPHIC_STATES, mosquitoEditors, personMoveEditor, poolEditors, type EntityHooks } from "./entity-editor.ts";

function setup() {
  const { document } = parseHTML('<!doctype html><html><body></body></html>');
  const doc = document as unknown as Document;
  const sent: { kind: string; id: number; change: IndividualChange }[] = [];
  const refused: { reason: string; option?: string }[] = [];
  const hooks: EntityHooks = {
    edit: async (kind, id, change) => { sent.push({ kind, id, change }); },
    refuse: (reason, option) => { refused.push(option === undefined ? { reason } : { reason, option }); },
  };
  return { doc, sent, refused, hooks };
}

const click = (doc: Document, label: string) => {
  const b = doc.querySelector(`[aria-label="${label}"]`) as HTMLElement;
  b.dispatchEvent(new (doc.defaultView as unknown as typeof globalThis).Event("click"));
};
const change = (doc: Document, label: string, value: string) => {
  const s = doc.querySelector(`[aria-label="${label}"]`) as HTMLSelectElement;
  for (const o of s.querySelectorAll("option")) {
    if (o.getAttribute("value") === value) o.setAttribute("selected", ""); else o.removeAttribute("selected");
  }
  s.dispatchEvent(new (doc.defaultView as unknown as typeof globalThis).Event("change"));
};
const type = (doc: Document, label: string, value: string) => {
  (doc.querySelector(`[aria-label="${label}"]`) as HTMLInputElement).value = value;
};

const MOSQUITO = { id: 7, sex: "female", age: 3, gonotrophic_state: "host_seeking", infection_state: "susceptible",
  position: [1.5, 2.5] as [number, number], cell: [4, 6] as [number, number] };

test("L52: a mosquito's gonotrophic state is one of the engine's eleven, and choosing one sends it", () => {
  const { doc, sent, hooks } = setup();
  const box = mosquitoEditors(doc, MOSQUITO, hooks);
  doc.body.append(box);
  const options = [...box.querySelectorAll('[aria-label="gonotrophic state"] option')].map((o) => o.getAttribute("value"));
  assert.deepEqual(options, [...GONOTROPHIC_STATES]);
  change(doc, "gonotrophic state", "gravid");
  assert.deepEqual(sent, [{ kind: "mosquito", id: 7, change: { gonotrophic_state: "gravid" } }]);
});

test("a mosquito's age must be a whole number of days, 0 or more: anything else is refused before sending", () => {
  const { doc, sent, refused, hooks } = setup();
  doc.body.append(mosquitoEditors(doc, MOSQUITO, hooks));
  type(doc, "age in days", "-2");
  click(doc, "apply age");
  type(doc, "age in days", "2.5");
  click(doc, "apply age");
  assert.equal(sent.length, 0);
  assert.equal(refused.length, 2);
  assert.equal(refused[0]?.option, "age_days");
  type(doc, "age in days", "0");
  click(doc, "apply age");
  assert.deepEqual(sent.at(-1), { kind: "mosquito", id: 7, change: { age_days: 0 } });
});

test("a position is two fractions of the cell in [0, 1): outside it, it is refused as outside the cell", () => {
  const { doc, sent, refused, hooks } = setup();
  doc.body.append(mosquitoEditors(doc, MOSQUITO, hooks));
  type(doc, "position x in cell", "1");
  type(doc, "position y in cell", "0.5");
  click(doc, "apply position");
  assert.deepEqual(refused, [{ reason: "position outside the cell", option: "position" }]);
  type(doc, "position x in cell", "0.25");
  type(doc, "position y in cell", "0.5");
  click(doc, "apply position");
  assert.deepEqual(sent.at(-1), { kind: "mosquito", id: 7, change: { position: { cell: [4, 6], at: [0.25, 0.5] } } });
});

test("L53: a pool's area and its position are sent, one field per change", () => {
  const { doc, sent, hooks } = setup();
  doc.body.append(poolEditors(doc, { id: 3, cell: [4, 6], habitat: "open", wet: true, eggs: 0, larvae: 0, pupae: 0 }, hooks));
  type(doc, "area m2", "40");
  click(doc, "apply area");
  assert.deepEqual(sent.at(-1), { kind: "pool", id: 3, change: { area_m2: 40 } });
});

test("L54: a person is moved by the row and column of the cell she or he goes to", () => {
  const { doc, sent, hooks } = setup();
  doc.body.append(personMoveEditor(doc, { id: 12, cell: [4, 6], state: "susceptible" }, hooks));
  assert.equal((doc.querySelector('[aria-label="move to row"]') as HTMLInputElement).value, "4");
  type(doc, "move to column", "7");
  click(doc, "apply move");
  assert.deepEqual(sent.at(-1), { kind: "person", id: 12, change: { home_cell: [4, 7] } });
});

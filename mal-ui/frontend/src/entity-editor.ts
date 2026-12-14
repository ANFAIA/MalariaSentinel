// Edit controls of one individual (completeness plan, L52-L54): a mosquito's gonotrophic state, infection state, age and
// position; a pool's area and position; a person's move to another cell. One field per action, as the engine takes it
// (`edit_individual`, contract section 3). The page passes `edit`, which sends the change and shows a refusal.

import type { IndividualChange, MosquitoEntry, PersonEntry, PoolEntry } from "./backend.ts";

export const GONOTROPHIC_STATES = [
  "teneral", "mate_seeking", "host_seeking", "host_approach", "probing", "fed", "resting", "egg_maturing", "gravid",
  "oviposition_seeking", "ovipositing",
] as const;
export const INFECTION_STATES = ["susceptible", "expuesto", "infeccioso"] as const;

/** Sends one change of one individual; resolves when the page has shown the outcome. */
export type EditFn = (kind: "mosquito" | "pool" | "person", id: number, change: IndividualChange) => Promise<void>;

/** What the controls need of the page: the edit, and the refusal of a value the page can see is wrong before sending it
 * (the same words the engine uses, so that the alert reads the same). */
export interface EntityHooks {
  edit: EditFn;
  refuse(reason: string, option?: string): void;
}

type Attrs = Record<string, string | number | boolean>;

function make<K extends keyof HTMLElementTagNameMap>(doc: Document, tag: K, attrs: Attrs = {}, text?: string): HTMLElementTagNameMap[K] {
  const e = doc.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v === true ? "" : String(v));
  if (text !== undefined) e.textContent = text;
  return e;
}

function select(doc: Document, label: string, options: readonly string[], value: string, onChange: (v: string) => void): HTMLElement {
  const s = make(doc, "select", { "aria-label": label });
  s.append(...options.map((o) => make(doc, "option", { value: o, ...(o === value ? { selected: true } : {}) }, o)));
  s.addEventListener("change", () => onChange(s.value));
  return s;
}

function number(doc: Document, label: string, attrs: Attrs = {}): HTMLInputElement {
  return make(doc, "input", { type: "number", step: "any", "aria-label": label, ...attrs }) as HTMLInputElement;
}

function button(doc: Document, label: string, text: string, onClick: () => void): HTMLElement {
  const b = make(doc, "button", { type: "button", "aria-label": label }, text);
  b.addEventListener("click", onClick);
  return b;
}

/** A position typed as fractions of the cell (x east, y from the north border), each in [0, 1). */
function fractions(x: HTMLInputElement, y: HTMLInputElement): [number, number] | null {
  const fx = Number(x.value), fy = Number(y.value);
  if (x.value.trim() === "" || y.value.trim() === "" || !(fx >= 0 && fx < 1 && fy >= 0 && fy < 1)) return null;
  return [fx, fy];
}

/** The controls of a mosquito: its states, its age and its position in its cell. */
export function mosquitoEditors(doc: Document, m: MosquitoEntry, hooks: EntityHooks): HTMLElement {
  const { edit } = hooks;
  const box = make(doc, "div", { "aria-label": "edit mosquito", "data-kind": "mosquito", "data-id": m.id });
  const send = (change: IndividualChange): void => void edit("mosquito", m.id, change);
  box.append(select(doc, "gonotrophic state", GONOTROPHIC_STATES, m.gonotrophic_state, (v) => send({ gonotrophic_state: v })));
  box.append(select(doc, "infection state", INFECTION_STATES, m.infection_state, (v) => send({ infection_state: v })));
  const age = number(doc, "age in days", { min: 0, step: 1, value: m.age });
  box.append(age, button(doc, "apply age", "apply age", () => {
    if (age.value.trim() === "" || !Number.isInteger(Number(age.value)) || Number(age.value) < 0) {
      hooks.refuse("the value is not valid: the age is a whole number of days, 0 or more", "age_days");
      return;
    }
    send({ age_days: Number(age.value) });
  }));
  const x = number(doc, "position x in cell", { min: 0, max: 0.999, step: "any", placeholder: "0 to 1" });
  const y = number(doc, "position y in cell", { min: 0, max: 0.999, step: "any", placeholder: "0 to 1" });
  box.append(x, y, button(doc, "apply position", "apply position", () => {
    const at = fractions(x, y);
    if (at === null) {
      hooks.refuse("position outside the cell", "position");
      return;
    }
    send({ position: { cell: m.cell, at } });
  }));
  return box;
}

/** The controls of a breeding pool: its area and its position in its cell. */
export function poolEditors(doc: Document, p: PoolEntry, hooks: EntityHooks): HTMLElement {
  const { edit } = hooks;
  const box = make(doc, "div", { "aria-label": "edit pool", "data-kind": "pool", "data-id": p.id });
  const area = number(doc, "area m2", { min: 0, step: "any", placeholder: "square metres" });
  box.append(area, button(doc, "apply area", "apply area", () => {
    void edit("pool", p.id, { area_m2: Number(area.value) });
  }));
  const x = number(doc, "position x in cell", { min: 0, max: 0.999, step: "any", placeholder: "0 to 1" });
  const y = number(doc, "position y in cell", { min: 0, max: 0.999, step: "any", placeholder: "0 to 1" });
  box.append(x, y, button(doc, "apply pool position", "apply position", () => {
    const at = fractions(x, y);
    if (at === null) {
      hooks.refuse("position outside the cell", "position");
      return;
    }
    void edit("pool", p.id, { position: { cell: p.cell, at } });
  }));
  return box;
}

/** The control of a person's move: the row and column of the cell she or he moves to (a new id, plan D15). */
export function personMoveEditor(doc: Document, p: PersonEntry, hooks: EntityHooks): HTMLElement {
  const { edit } = hooks;
  const box = make(doc, "div", { "aria-label": "edit person", "data-kind": "person", "data-id": p.id });
  const row = number(doc, "move to row", { min: 0, step: 1, value: p.cell[0] });
  const col = number(doc, "move to column", { min: 0, step: 1, value: p.cell[1] });
  box.append(row, col, button(doc, "apply move", "move", () => {
    void edit("person", p.id, { home_cell: [Number(row.value), Number(col.value)] });
  }));
  return box;
}

// Constants panel (completeness plan, L47-L51): every constant of the engine, grouped by its section of the YAML, with its
// value, type, unit, stated range and the reason it cannot be changed now. An edit is accepted in an idle or paused
// simulation (the engine refuses it while it runs). Contract: mal-ui/docs/ui-contract.md section 4 (the additions).
// The pure rules (grouping, filter, edit state, value parsing) are exported for the tests; the page is `mountConstantsPanel`.

import type { Backend, ConstantEntry, ConstantValue, SimState } from "./backend.ts";
import { CONSTANT_META } from "./constants-meta.ts";

export interface ConstantMeta { unit: string; description: string; range?: string }
/** The unit, description and stated range of each constant (generated from the YAML; see constants-meta.ts). */
export const META: Record<string, ConstantMeta> = CONSTANT_META;

/** The section a constant is listed under: its first segment, or `species.<row>` for a species row. */
export function groupOf(path: string): string {
  const parts = path.split(".");
  return parts[0] === "species" && parts.length > 2 ? `species.${parts[1]}` : (parts[0] ?? path);
}

/** The constants the panel lists: the values (not the tables), and each species row once (the `species.active.*`
 * names are aliases of the active row, listed under its own name). */
export function listed(all: readonly ConstantEntry[]): ConstantEntry[] {
  return all.filter((c) => c.type !== "table" && !c.path.startsWith("species.active."));
}

/** The constants whose path contains the text (case-insensitive); an empty text keeps them all. */
export function filterConstants(all: readonly ConstantEntry[], text: string): ConstantEntry[] {
  const q = text.trim().toLowerCase();
  return q === "" ? [...all] : all.filter((c) => c.path.toLowerCase().includes(q));
}

export interface EditState { editable: boolean; reason: string | null }

/** Whether a constant can be edited in this state. The reasons are the engine's, or the page's for a simulation that is
 * not stopped (the engine refuses those edits too). */
export function editStateOf(c: ConstantEntry, state: SimState, day: number): EditState {
  if (state === "running" || state === "pausing") return { editable: false, reason: "the simulation is running" };
  if (state === "none") return { editable: false, reason: "there is no simulation" };
  if (state === "failed") return { editable: false, reason: "the simulation has failed" };
  if (state === "finished") return { editable: false, reason: "the simulation has finished" };
  if (c.edit_refusal !== null) return { editable: false, reason: c.edit_refusal };
  if (c.initial_condition && day > 0) return { editable: false, reason: "initial condition: only before the first day" };
  return { editable: true, reason: null };
}

export type Parsed = { ok: true; value: ConstantValue } | { ok: false; reason: string };

/** The value typed for a constant, in the engine's types. The engine checks the rest (its refusals are shown as they are). */
export function parseValue(c: Pick<ConstantEntry, "type">, text: string): Parsed {
  const t = text.trim();
  switch (c.type) {
    case "number":
    case "integer": {
      if (t === "" || !Number.isFinite(Number(t))) return { ok: false, reason: "a number is required" };
      const n = Number(t);
      if (c.type === "integer" && !Number.isInteger(n)) return { ok: false, reason: "the value is not valid: a whole number is required" };
      return { ok: true, value: n };
    }
    case "boolean":
      if (t === "true" || t === "false") return { ok: true, value: t === "true" };
      return { ok: false, reason: "the value is not valid: true or false is required" };
    case "list": {
      let parsed: unknown;
      try { parsed = JSON.parse(t); } catch { parsed = undefined; }
      if (Array.isArray(parsed) && parsed.every((x) => typeof x === "number" && Number.isFinite(x))) {
        return { ok: true, value: parsed as number[] };
      }
      return { ok: false, reason: "the value is not valid: a list of numbers is required, for example [0.1, 0.2]" };
    }
    default:
      return { ok: false, reason: "this constant is a text: the state API does not edit it" };
  }
}

/** The value as the panel shows it. */
export function showValue(v: ConstantEntry["value"]): string {
  if (v === null) return "—";
  if (Array.isArray(v)) return `[${v.join(", ")}]`;
  if (typeof v === "object") return JSON.stringify(v);     // a table of values (the weights of a species)
  if (typeof v === "boolean") return v ? "true" : "false";
  return String(v);
}

/** The text an edit field starts with (the current value, in the form the parser takes back). */
export function editText(v: ConstantEntry["value"]): string {
  return Array.isArray(v) ? JSON.stringify(v) : showValue(v);
}

export interface ConstantsPanel { readonly element: HTMLElement; destroy(): void }

export interface PanelHooks {
  /** A value the page refuses before sending it (not a number, not a list...): shown in the page's alert. */
  onError(reason: string, option?: string): void;
  /** The engine's answer to an edit, accepted or refused: the page shows a refusal, then refreshes (the attempt is answered). */
  onAnswered(reply: { ok: true } | { ok: false; reason: string; option?: string }): void;
  /** The constants the engine reports, by path (the listed ones): the page offers them in its own constant form. */
  onConstants?(paths: readonly string[]): void;
}

const GROUP_NOTE = "Each group is a section of model_constants.yaml. Values are read when the simulation stops; an accepted edit applies from the next day, some only before day 0.";

/** The panel: a filter, the groups, and in each group one row per constant. */
export function mountConstantsPanel(doc: Document, backend: Backend, hooks: PanelHooks): ConstantsPanel {
  const make = <K extends keyof HTMLElementTagNameMap>(tag: K, attrs: Record<string, string | number | boolean> = {}, text?: string): HTMLElementTagNameMap[K] => {
    const e = doc.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (v === false) continue;
      e.setAttribute(k, v === true ? "" : String(v));
    }
    if (text !== undefined) e.textContent = text;
    return e;
  };
  const element = make("section", { class: "panel constants-panel", "aria-label": "constants panel" });
  const filter = make("input", { type: "search", "aria-label": "filter constants", placeholder: "filter by name" });
  const note = make("p", { "aria-label": "constants note" }, GROUP_NOTE);
  const groups = make("div", { "aria-label": "constants" });
  element.append(make("h3", {}, "Constants"), note, filter, groups);

  let all: ConstantEntry[] = [];
  let state: SimState = "none";
  let day = 0;
  let destroyed = false;

  const applyFilter = (): void => {
    const shown = new Set(filterConstants(listed(all), filter.value).map((c) => c.path));
    for (const li of groups.querySelectorAll<HTMLElement>("li[data-path]")) {
      li.hidden = !shown.has(li.getAttribute("data-path") ?? "");
    }
    for (const g of groups.querySelectorAll<HTMLElement>("section[data-group]")) {
      g.hidden = g.querySelectorAll("li[data-path]:not([hidden])").length === 0;
    }
  };
  filter.addEventListener("input", applyFilter);

  const row = (c: ConstantEntry): HTMLElement => {
    const meta = META[c.path];
    const edit = editStateOf(c, state, day);
    const li = make("li", {
      "data-path": c.path, "data-type": c.type, "data-editable": String(edit.editable),
    });
    li.append(make("span", { class: "name" }, c.path));
    li.append(make("span", { "data-value": showValue(c.value) }, showValue(c.value)));
    const unit = meta?.unit ?? "";
    li.append(make("span", { "data-unit": unit }, unit === "" ? "no unit" : unit));
    li.append(make("span", { "data-kind": c.type }, c.type));
    if (meta?.range) li.append(make("span", { "data-range": meta.range }, `range ${meta.range}`));
    if (meta?.description) li.append(make("span", { class: "description" }, meta.description));
    if (!edit.editable) {
      li.append(make("span", { "data-reason": edit.reason ?? "" }, edit.reason ?? ""));
      return li;
    }
    const input = make("input", { type: "text", "aria-label": "constant value", "data-path": c.path, value: editText(c.value) });
    const apply = make("button", { type: "button", "aria-label": "apply value", "data-path": c.path }, "apply");
    apply.addEventListener("click", () => {
      const parsed = parseValue(c, input.value);
      if (!parsed.ok) {
        hooks.onError(parsed.reason);
        return;
      }
      void (async () => {
        const reply = await backend.setConstant(c.path, parsed.value);
        if (destroyed) return;
        hooks.onAnswered(reply);
        await load();
      })();
    });
    li.append(input, apply);
    return li;
  };

  const render = (): void => {
    const byGroup = new Map<string, ConstantEntry[]>();
    for (const c of listed(all)) {
      const g = groupOf(c.path);
      byGroup.set(g, [...(byGroup.get(g) ?? []), c]);
    }
    const sections: HTMLElement[] = [];
    for (const [name, items] of byGroup) {
      const section = make("section", { "data-group": name });
      section.append(make("h4", {}, name));
      const ul = make("ul");
      ul.append(...items.map(row));
      section.append(ul);
      sections.push(section);
    }
    groups.replaceChildren(...sections);
    applyFilter();
  };

  /** Reads the constants when the simulation stands still (the engine refuses the read while it runs). */
  async function load(): Promise<void> {
    if (state === "running" || state === "pausing" || state === "none") {
      render();
      return;
    }
    const reply = await backend.readConstants();
    if (destroyed) return;
    if (reply.ok) {
      all = reply.constants;
      hooks.onConstants?.(listed(all).map((c) => c.path));
    }
    render();
  }

  const offUpdate = backend.onUpdate((u) => {
    const changed = u.state !== state || u.day !== day;
    state = u.state;
    day = u.day;
    if (changed) void load();
    else render();
  });

  void (async () => {
    const s = await backend.getState();
    if (destroyed) return;
    state = s.state;
    day = s.day;
    await load();
  })();

  return {
    element,
    destroy: () => {
      destroyed = true;
      offUpdate();
    },
  };
}

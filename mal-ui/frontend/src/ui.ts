// The DOM of the live-simulation page, exactly as mal-ui/docs/ui-contract.md section 4 (ARIA + data-*).
// No framework: `mount` builds the page once and updates it from the backend replies and `sim-update` events.

import type {
  Backend, Individuals, MapData, MosquitoEntry, SimState, SimUpdate, StateReply, Summary,
} from "./backend.ts";
import { FIELDS, optionLabel, parseForm, type Field, type LaunchOptions } from "./options.ts";
import { View } from "./view.ts";

export interface Offered { readonly continue: boolean; readonly pause: boolean; readonly until: boolean; readonly edit: boolean }

/** Which controls are offered in each state (section 4: not offered = `disabled` and no `data-offered`). */
export function offeredIn(state: SimState): Offered {
  switch (state) {
    case "idle":
    case "paused":
      return { continue: true, pause: state === "paused", until: true, edit: true };
    case "running":
      return { continue: false, pause: true, until: false, edit: false };
    case "finished":
      // Pausing a finished simulation is a harmless no-op (L13), so the control stays available.
      return { continue: false, pause: true, until: false, edit: false };
    default: // none, pausing, failed
      return { continue: false, pause: false, until: false, edit: false };
  }
}

/** The edit tools offered while the state can be edited (section 4 of the contract). */
export const EDIT_TOOLS = ["add", "edit", "remove", "set constant"] as const;

const METRICS = ["females", "males", "infectious", "eggs", "larvae", "pupae", "wet_pools", "pools", "pools_with_immatures"] as const;

type Attrs = Record<string, string | number | boolean | undefined>;

function el<K extends keyof HTMLElementTagNameMap>(doc: Document, tag: K, attrs: Attrs = {}, text?: string): HTMLElementTagNameMap[K] {
  const e = doc.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === undefined || v === false) continue;
    e.setAttribute(k, v === true ? "" : String(v));
  }
  if (text !== undefined) e.textContent = text;
  return e;
}

/** Log-scale colour of a cell: 0 adults = very light, the busiest cell = dark red. */
export function cellColor(adults: number, max: number): string {
  const t = max <= 0 || adults <= 0 ? 0 : Math.log1p(adults) / Math.log1p(max);
  const light = Math.round(95 - 60 * t);
  return `hsl(${Math.round(50 - 50 * t)}, 85%, ${light}%)`;
}

export interface App {
  /** Resolves when the pending asynchronous work of the last action has settled (for tests). */
  settled(): Promise<void>;
  destroy(): void;
}

export function mount(doc: Document, root: HTMLElement, backend: Backend): App {
  let current: StateReply = { state: "none", day: 0, days_total: 0, options: {} };
  let pending: Promise<void> = Promise.resolve();
  const track = (p: Promise<void>): void => {
    pending = pending.then(() => p, () => p);
  };

  // --- launch form -------------------------------------------------------------------------
  const form = el(doc, "form", { "aria-label": "launch form", novalidate: true });
  const inputs = new Map<string, HTMLInputElement>();
  const basic = el(doc, "div", { class: "fields" });
  const advancedBox = el(doc, "details", { class: "advanced" });
  advancedBox.append(el(doc, "summary", {}, "Advanced options"));
  const advancedFields = el(doc, "div", { class: "fields" });
  advancedBox.append(advancedFields);

  const addField = (parent: HTMLElement, fld: Field): void => {
    const id = `f-${fld.key}`;
    const wrap = el(doc, "div", { class: "field" });
    const input = el(doc, "input", {
      id, name: fld.key, "aria-label": fld.label, "aria-describedby": `${id}-help`, title: fld.help,
      type: fld.kind === "bool" ? "checkbox" : fld.kind === "text" ? "text" : "number",
      step: fld.kind === "float" ? "any" : fld.kind === "int" ? 1 : undefined,
      min: fld.min, max: fld.max,
      list: fld.choices !== undefined ? `${id}-choices` : undefined,
    });
    if (fld.kind === "bool") input.checked = fld.def === true;
    else input.value = String(fld.def);
    inputs.set(fld.key, input);
    const label = el(doc, "label", { for: id }, fld.label);
    wrap.append(label, input);
    if (fld.choices !== undefined) {
      const dl = el(doc, "datalist", { id: `${id}-choices` });
      for (const c of fld.choices) dl.append(el(doc, "option", { value: c }));
      wrap.append(dl);
    }
    wrap.append(el(doc, "small", { id: `${id}-help`, class: "help" }, fld.help));
    parent.append(wrap);
  };
  for (const fld of FIELDS) addField(fld.advanced ? advancedFields : basic, fld);
  const launchButton = el(doc, "button", { type: "submit", "aria-label": "launch" }, "Launch");
  form.append(basic, advancedBox, launchButton);

  // --- status, controls, summary, map -------------------------------------------------------
  const status = el(doc, "div", { role: "status", "aria-live": "polite" });
  const optionsShown = el(doc, "dl", { "aria-label": "options shown" });
  const continueBtn = el(doc, "button", { type: "button", "aria-label": "continue" }, "Continue");
  const pauseBtn = el(doc, "button", { type: "button", "aria-label": "pause" }, "Pause");
  const untilInput = el(doc, "input", { type: "number", "aria-label": "continue until day", min: 1, step: 1 });
  const untilBtn = el(doc, "button", { type: "button", "aria-label": "continue until" }, "Continue until");
  const controls = el(doc, "div", { class: "controls", "aria-label": "controls" });
  controls.append(continueBtn, pauseBtn, untilInput, untilBtn);
  const editTools = el(doc, "div", { "aria-label": "edit tools" });
  // F1: the four tools are only offered (presence and `data-offered`); they do nothing yet (editing is F5).
  const editButtons = EDIT_TOOLS.map((t) => el(doc, "button", { type: "button", "aria-label": t, class: "edit-tool" }, t));
  editTools.append(...editButtons);
  const alertSlot = el(doc, "div", { class: "alert-slot" });
  const summary = el(doc, "dl", { "aria-label": "now summary" });
  const grid = el(doc, "div", { role: "grid", "aria-label": "map" });
  const legend = el(doc, "div", { "aria-label": "map scale", "data-log": "true" }, "adults per cell");
  // Zoom: the cells of the view, inclusive and 0-based. The view is pure logic (view.ts); the backend gets its bounds.
  const zoomRowFrom = el(doc, "input", { type: "number", "aria-label": "zoom rows from", min: 0, step: 1 });
  const zoomRowTo = el(doc, "input", { type: "number", "aria-label": "zoom rows to", min: 0, step: 1 });
  const zoomColFrom = el(doc, "input", { type: "number", "aria-label": "zoom columns from", min: 0, step: 1 });
  const zoomColTo = el(doc, "input", { type: "number", "aria-label": "zoom columns to", min: 0, step: 1 });
  const zoomButton = el(doc, "button", { type: "button", "aria-label": "zoom" }, "Zoom");
  const zoomOutButton = el(doc, "button", { type: "button", "aria-label": "zoom out" }, "Zoom out");
  const zoomBox = el(doc, "div", { "aria-label": "zoom controls" });
  const labelled = (text: string, input: HTMLElement): HTMLElement => {
    const label = el(doc, "label", {}, `${text} `);
    label.append(input);
    return label;
  };
  zoomBox.append(labelled("rows from", zoomRowFrom), labelled("rows to", zoomRowTo),
    labelled("columns from", zoomColFrom), labelled("columns to", zoomColTo), zoomButton, zoomOutButton);
  // Individuals of the one cell in view (replaced by each update; empty when the view holds more than one cell).
  const individualsSlot = el(doc, "div", { class: "individuals-slot" });

  const left = el(doc, "section", { class: "left" });
  left.append(el(doc, "h2", {}, "Launch"), form);
  const right = el(doc, "section", { class: "right" });
  right.append(status, alertSlot, controls, editTools, el(doc, "h3", {}, "Options shown"), optionsShown,
    el(doc, "h3", {}, "Now"), summary, el(doc, "h3", {}, "Map"), zoomBox, grid, legend, individualsSlot);
  root.replaceChildren(left, right);

  // --- rendering ----------------------------------------------------------------------------
  let lastMap: MapData | null = null;
  let lastIndividuals: Individuals | null = null;
  let view: View | null = null;            // the view of the grid of the simulation (created with its first map)
  let pendingZoom: [[number, number], [number, number]] | null = null; // a zoom asked before any map existed
  let selected: { kind: "mosquito"; id: number } | null = null;        // the individual whose detail is open
  let viewSyncAfterLaunch = false;        // the launch sent the view again: the backend computes the individuals

  const setOffered = (e: HTMLElement, offered: boolean): void => {
    if (offered) {
      e.setAttribute("data-offered", "true");
      e.removeAttribute("disabled");
    } else {
      e.removeAttribute("data-offered");
      e.setAttribute("disabled", "");
    }
  };

  function renderStatus(): void {
    status.setAttribute("data-state", current.state);
    status.setAttribute("data-day", String(current.day));
    status.setAttribute("data-days-total", String(current.days_total));
    status.textContent = current.state === "none" ? "No simulation" : `${current.state}: day ${current.day} of ${current.days_total}`;
    const o = offeredIn(current.state);
    setOffered(continueBtn, o.continue);
    setOffered(pauseBtn, o.pause);
    setOffered(untilInput, o.until);
    setOffered(untilBtn, o.until);
    setOffered(editTools, o.edit);
    for (const b of editButtons) setOffered(b, o.edit);
    if (current.state === "failed" && current.failed_day !== undefined) {
      status.setAttribute("data-failed-day", String(current.failed_day));
    } else {
      status.removeAttribute("data-failed-day");
    }
    if (current.state === "failed" && current.reason !== undefined && alertSlot.firstChild === null) {
      showError(current.reason);
    }
  }

  function renderOptions(): void {
    const rows: HTMLElement[] = [];
    for (const [k, v] of Object.entries(current.options)) {
      rows.push(el(doc, "dd", { "data-option": k, "data-value": String(v) }, `${k}: ${String(v)}`));
    }
    optionsShown.replaceChildren(...rows);
  }

  function renderSummary(s: Summary | undefined): void {
    if (s === undefined) {
      summary.replaceChildren();
      return;
    }
    summary.replaceChildren(...METRICS.map((m) => el(doc, "dd", { "data-metric": m, "data-value": s[m] }, String(s[m]))));
  }

  const viewMode = (): "individuals" | "aggregates" => view?.mode() ?? "aggregates";

  /** The map as the backend sent it: only the cells in view (section 3 of the contract), in row order. */
  function renderMap(map: MapData | null, day: number): void {
    grid.setAttribute("data-day", String(day));
    if (map === null) {
      grid.removeAttribute("data-rows");
      grid.removeAttribute("data-cols");
      grid.removeAttribute("data-mode");
      grid.replaceChildren();
      return;
    }
    grid.setAttribute("data-rows", String(map.rows));
    grid.setAttribute("data-cols", String(map.cols));
    grid.setAttribute("data-mode", viewMode());
    const cells = [...map.cells].sort((a, b) => a.row - b.row || a.col - b.col);
    const columnsInView = Math.max(1, new Set(cells.map((c) => c.col)).size);
    grid.setAttribute("style", `--cols:${columnsInView}`);
    const max = cells.reduce((m, c) => Math.max(m, c.adults), 0);
    grid.replaceChildren(...cells.map(({ row, col, adults }) => {
      const cell = el(doc, "div", { role: "gridcell", "data-row": row, "data-col": col, "data-adults": adults });
      cell.setAttribute("style", `background:${cellColor(adults, max)}`);
      return cell;
    }));
  }

  /** The individuals of the one cell in view, with the open detail of a mosquito (contract section 4). */
  function renderIndividuals(): void {
    const held = view?.mode() === "individuals" ? view.cellsHeld()[0] : undefined;
    const data = lastIndividuals;
    if (held === undefined || data === null || data.cell[0] !== held[0] || data.cell[1] !== held[1]) {
      individualsSlot.replaceChildren();
      return;
    }
    const [row, col] = held;
    const section = el(doc, "section", { "aria-label": "individuals", "data-row": row, "data-col": col });
    section.append(el(doc, "h3", {}, `Individuals in cell (${row}, ${col})`));
    if (data.mosquitoes.length === 0) {
      section.append(el(doc, "p", { "data-no-mosquitoes": true }, "There are no mosquitoes in this cell."));
    }
    const mosquitoList = el(doc, "ul", { "aria-label": "mosquitoes" });
    for (const m of data.mosquitoes) mosquitoList.append(mosquitoItem(m));
    const personList = el(doc, "ul", { "aria-label": "people" });
    for (const p of data.people) {
      personList.append(el(doc, "li", { "data-kind": "person", "data-id": p.id }, `person ${p.id}`));
    }
    const poolList = el(doc, "ul", { "aria-label": "pools" });
    for (const p of data.pools) {
      poolList.append(el(doc, "li", {
        "data-kind": "pool", "data-id": p.id, "data-habitat": p.habitat, "data-wet": String(p.wet), "data-eggs": p.eggs,
        "data-larvae": p.larvae, "data-pupae": p.pupae,
      }, `pool ${p.id}: ${p.habitat}`));
    }
    section.append(el(doc, "h4", {}, "Mosquitoes"), mosquitoList, el(doc, "h4", {}, "People"), personList,
      el(doc, "h4", {}, "Pools"), poolList);
    const picked = selected === null ? undefined : data.mosquitoes.find((m) => m.id === selected?.id);
    if (picked !== undefined) section.append(mosquitoDetail(picked));
    individualsSlot.replaceChildren(section);
  }

  function mosquitoItem(m: MosquitoEntry): HTMLElement {
    const item = el(doc, "li", {
      "data-kind": "mosquito", "data-id": m.id, "data-sex": m.sex, "data-age": m.age,
      "data-gonotrophic-state": m.gonotrophic_state, "data-infection-state": m.infection_state,
    });
    const open = el(doc, "button", { type: "button", "aria-label": "open", "data-kind": "mosquito", "data-id": m.id },
      `mosquito ${m.id}: ${m.sex}, ${m.age} days`);
    open.addEventListener("click", () => {
      selected = { kind: "mosquito", id: m.id };
      renderIndividuals();
    });
    item.append(open);
    return item;
  }

  function mosquitoDetail(m: MosquitoEntry): HTMLElement {
    const fields: [string, string][] = [
      ["id", String(m.id)], ["sex", m.sex], ["age", String(m.age)], ["gonotrophic_state", m.gonotrophic_state],
      ["infection_state", m.infection_state], ["position", m.position.join(", ")], ["cell", m.cell.join(", ")],
    ];
    const list = el(doc, "dl");
    for (const [field, value] of fields) {
      list.append(el(doc, "dt", {}, field), el(doc, "dd", { "data-field": field, "data-value": value }, value));
    }
    const section = el(doc, "section", { "aria-label": "individual detail", "data-kind": "mosquito", "data-id": m.id });
    section.append(el(doc, "h4", {}, `Mosquito ${m.id}`), list);
    return section;
  }

  function ensureView(map: MapData): View {
    if (view === null || view.rows !== map.rows || view.cols !== map.cols) view = new View(map.rows, map.cols);
    return view;
  }

  /** Sends the bounds of the view to the backend: from then on the updates carry only those cells. */
  async function applyView(): Promise<void> {
    if (view === null) return;
    const { rows, cols } = view.bounds();
    const reply = await backend.setView(rows, cols);
    if (!reply.ok) showError(reply.reason, reply.option);
  }

  /** Redraws what the view decides at once (the mode and the individuals); the cells follow with the update. */
  function renderView(): void {
    grid.setAttribute("data-mode", viewMode());
    renderIndividuals();
  }

  function zoomTo(rows: [number, number], cols: [number, number]): void {
    if (view === null) {
      pendingZoom = [rows, cols];
      return;
    }
    clearError();
    view.zoomOn(rows, cols);
    renderView();
    track(applyView());
  }

  function showError(reason: string, option?: string): void {
    const label = optionLabel(option);
    const a = el(doc, "div", { role: "alert", "data-reason": reason, "data-option": label },
      label === undefined ? reason : `${label}: ${reason}`);
    alertSlot.replaceChildren(a);
    for (const [key, input] of inputs) {
      const fieldLabel = FIELDS.find((x) => x.key === key)?.label;
      if (label !== undefined && fieldLabel === label) input.setAttribute("aria-invalid", "true");
      else input.removeAttribute("aria-invalid");
    }
  }

  function clearError(): void {
    alertSlot.replaceChildren();
    for (const input of inputs.values()) input.removeAttribute("aria-invalid");
  }

  function renderAll(): void {
    renderStatus();
    renderOptions();
    renderSummary(current.summary);
    renderMap(lastMap, current.day);
    renderIndividuals();
  }

  const offUpdate = backend.onUpdate((u) => {
    current = { ...current, state: u.state, day: u.day, days_total: u.days_total, summary: u.summary };
    lastMap = u.map;
    lastIndividuals = u.individuals;
    if (u.map !== null) {
      ensureView(u.map);
      if (pendingZoom !== null) {
        view?.zoomOn(...pendingZoom);
        pendingZoom = null;
      }
    }
    renderStatus();
    renderSummary(u.summary);
    renderMap(u.map, u.day);
    renderIndividuals();
    if (viewSyncAfterLaunch && u.state === "idle") {
      viewSyncAfterLaunch = false;
      track(applyView()); // a new simulation starts with the whole territory on the backend: send the view again
    }
    if (u.state === "failed") track(refresh()); // the failed day and reason come with get_state
  });

  async function refresh(): Promise<void> {
    const s = await backend.getState();
    current = { ...s };
    renderAll();
  }

  // --- actions ------------------------------------------------------------------------------
  async function onLaunch(): Promise<void> {
    clearError();
    const raw: Record<string, string | boolean> = {};
    for (const [key, input] of inputs) raw[key] = input.type === "checkbox" ? input.checked : input.value;
    const parsed = parseForm(raw);
    if ("error" in parsed) {
      showError(parsed.error.reason, parsed.error.option);
      return;
    }
    viewSyncAfterLaunch = true;
    const reply = await backend.launch(parsed.options as LaunchOptions);
    if (!reply.ok) {
      viewSyncAfterLaunch = false;
      showError(reply.reason, reply.option);
      return;
    }
    await refresh();
  }

  async function command(run: () => ReturnType<Backend["pause"]>): Promise<void> {
    clearError();
    const reply = await run();
    if (!reply.ok) showError(reply.reason, reply.option);
    await refresh();
  }

  form.addEventListener("submit", (ev) => {
    ev.preventDefault();
    track(onLaunch());
  });
  zoomButton.addEventListener("click", () => {
    const values = [zoomRowFrom, zoomRowTo, zoomColFrom, zoomColTo].map((input) => {
      const text = input.value.trim();
      return text !== "" && Number.isInteger(Number(text)) && Number(text) >= 0 ? Number(text) : null;
    });
    if (values.includes(null)) {
      showError("zoom needs whole cell numbers from 0");
      return;
    }
    const [r0, r1, c0, c1] = values as [number, number, number, number];
    zoomTo([r0, r1], [c0, c1]);
  });
  zoomOutButton.addEventListener("click", () => {
    if (view === null) return;
    view.zoomOut();
    renderView();
    track(applyView());
  });
  continueBtn.addEventListener("click", () => track(command(() => backend.continueRun())));
  pauseBtn.addEventListener("click", () => track(command(() => backend.pause())));
  untilBtn.addEventListener("click", () => {
    const text = untilInput.value.trim();
    const n = Number(text);
    if (text === "" || !Number.isInteger(n)) {
      showError("a whole day number is required", "continue until day");
      return;
    }
    track(command(() => backend.continueRun(n)));
  });

  renderAll();
  track(refresh());

  return {
    settled: async () => {
      let p: Promise<void>;
      do {
        p = pending;
        await p;
      } while (p !== pending);
    },
    destroy: () => offUpdate(),
  };
}

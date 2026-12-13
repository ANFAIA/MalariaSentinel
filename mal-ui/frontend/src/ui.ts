// The DOM of the live-simulation page, exactly as mal-ui/docs/ui-contract.md section 4 (ARIA + data-*).
// No framework: `mount` builds the page once and updates it from the backend replies and `sim-update` events.

import type { Backend, Change, SimState, SimUpdate, StateReply, Summary } from "./backend.ts";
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

const METRICS = ["females", "males", "infectious", "eggs", "larvae", "pupae", "wet_pools", "pools", "pools_with_immatures", "people"] as const;

/** Engine paths of the constants the form offers (the alias `species.active.` is the active species). */
const CONSTANT_CHOICES = ["species.active.male_daily_survival", "transmission.initial_vector_infected_frac"];

/** The outside-the-cell reason: the UI refuses a click outside the cell before anything reaches the backend. */
const R_OUTSIDE = "position outside the cell";

/** Editing is possible in idle and paused only (A4). */
const isEditable = (state: SimState): boolean => state === "idle" || state === "paused";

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
  let current: StateReply = { state: "none", day: 0, days_total: 0, options: {}, history: [], changes: [] };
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
  const status = el(doc, "div", { role: "status", "aria-live": "polite", "data-edits": 0 });
  const optionsShown = el(doc, "dl", { "aria-label": "options shown" });
  const continueBtn = el(doc, "button", { type: "button", "aria-label": "continue" }, "Continue");
  const pauseBtn = el(doc, "button", { type: "button", "aria-label": "pause" }, "Pause");
  const untilInput = el(doc, "input", { type: "number", "aria-label": "continue until day", min: 1, step: 1 });
  const untilBtn = el(doc, "button", { type: "button", "aria-label": "continue until" }, "Continue until");
  const controls = el(doc, "div", { class: "controls", "aria-label": "controls" });
  controls.append(continueBtn, pauseBtn, untilInput, untilBtn);
  const editTools = el(doc, "div", { "aria-label": "edit tools" });
  // F5: "set constant" and "add" open their forms; "edit" and "remove" are offered but do nothing yet (L38-L40, L43).
  const editButtons = EDIT_TOOLS.map((t) => el(doc, "button", { type: "button", "aria-label": t, class: "edit-tool" }, t));
  editTools.append(...editButtons);
  const constantForm = el(doc, "form", { "aria-label": "constant form", hidden: true });
  const constantName = el(doc, "input", { type: "text", "aria-label": "constant", list: "constant-choices", required: true });
  const constantChoices = el(doc, "datalist", { id: "constant-choices" });
  constantChoices.append(...CONSTANT_CHOICES.map((c) => el(doc, "option", { value: c })));
  const constantValue = el(doc, "input", { type: "number", "aria-label": "value", step: "any" });
  constantForm.append(
    el(doc, "label", {}, "Constant "), constantName, constantChoices,
    el(doc, "label", {}, " Value "), constantValue,
    el(doc, "button", { type: "submit", "aria-label": "apply constant" }, "Apply constant"),
  );
  const addForm = el(doc, "form", { "aria-label": "add form", hidden: true });
  const kindSelect = el(doc, "select", { "aria-label": "kind" }, undefined);
  kindSelect.append(el(doc, "option", { value: "mosquito" }, "mosquito"));
  const sexSelect = el(doc, "select", { "aria-label": "sex" });
  sexSelect.append(el(doc, "option", { value: "female" }, "female"), el(doc, "option", { value: "male" }, "male"));
  const addHint = el(doc, "p", { class: "help" }, "Click a cell of the map, then click each position inside it.");
  const cancelAdd = el(doc, "button", { type: "button", "aria-label": "cancel add" }, "Cancel");
  const confirmAdd = el(doc, "button", { type: "button", "aria-label": "confirm add" }, "Add");
  addForm.append(el(doc, "label", {}, "Kind "), kindSelect, el(doc, "label", {}, " Sex "), sexSelect, addHint,
    cancelAdd, confirmAdd);
  // the placement frame is three cells wide and high; the cell itself is its centre (a click outside it is refused)
  const placement = el(doc, "div", { "aria-label": "placement", class: "placement", hidden: true });
  const placementCell = el(doc, "div", { "aria-label": "placement cell", class: "placement-cell" });
  placement.append(placementCell);
  const pendingList = el(doc, "ol", { "aria-label": "pending positions" });
  const changesList = el(doc, "ol", { "aria-label": "changes" });
  const alertSlot = el(doc, "div", { class: "alert-slot" });
  const summary = el(doc, "dl", { "aria-label": "now summary" });
  const grid = el(doc, "div", { role: "grid", "aria-label": "map" });
  const legend = el(doc, "div", { "aria-label": "map scale", "data-log": "true" }, "adults per cell");
  const seriesBox = el(doc, "div", { class: "series" });

  const left = el(doc, "section", { class: "left" });
  left.append(el(doc, "h2", {}, "Launch"), form);
  const right = el(doc, "section", { class: "right" });
  right.append(status, alertSlot, controls, editTools, constantForm, addForm, el(doc, "h3", {}, "Changes"), changesList,
    el(doc, "h3", {}, "Options shown"), optionsShown,
    el(doc, "h3", {}, "Now"), summary, el(doc, "h3", {}, "Map"), grid, placement, pendingList, legend, seriesBox);
  root.replaceChildren(left, right);

  // --- rendering ----------------------------------------------------------------------------
  let lastMap: SimUpdate["map"] | null = null;
  // edit mode (F5): which tool is open; in add mode the chosen cell and the positions clicked inside it
  let constantOpen = false;
  let addOpen = false;
  let addCell: [number, number] | null = null;
  let addPositions: [number, number][] = [];
  // the number of edits the backend has answered (`data-edits` on the status): a driver waits for it to go up
  let editCount = 0;
  const answered = (): void => {
    editCount += 1;
    status.setAttribute("data-edits", String(editCount));
  };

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
    if (!isEditable(current.state)) closeEditing();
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

  function closeEditing(): void {
    constantOpen = false;
    addOpen = false;
    addCell = null;
    addPositions = [];
  }

  /** The forms and the placement frame follow the edit state (they are hidden outside idle and paused). */
  function renderEditing(): void {
    const editing = isEditable(current.state);
    constantForm.hidden = !(editing && constantOpen);
    addForm.hidden = !(editing && addOpen);
    placement.hidden = !(editing && addOpen && addCell !== null);
    if (addCell !== null) {
      placement.setAttribute("data-row", String(addCell[0]));
      placement.setAttribute("data-col", String(addCell[1]));
    } else {
      placement.removeAttribute("data-row");
      placement.removeAttribute("data-col");
    }
    pendingList.replaceChildren(...addPositions.map(([fx, fy]) =>
      el(doc, "li", { "data-fx": fx.toFixed(4), "data-fy": fy.toFixed(4) }, `(${fx.toFixed(2)}, ${fy.toFixed(2)})`)));
    pendingList.hidden = !(editing && addOpen && addCell !== null);
  }

  function renderChanges(): void {
    const items = (current.changes ?? []).map((c: Change) => {
      const what = c.kind === "constant" ? `${c.target ?? ""} = ${c.value}` : `${c.value} ${c.kind} added`;
      return el(doc, "li", { "data-day": c.day, "data-kind": c.kind, "data-target": c.target, "data-value": c.value },
        `day ${c.day}: ${what}`);
    });
    changesList.replaceChildren(...items);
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

  function renderMap(map: SimUpdate["map"] | null, day: number): void {
    if (map === null) {
      grid.removeAttribute("data-rows");
      grid.removeAttribute("data-cols");
      grid.setAttribute("data-day", String(day));
      grid.replaceChildren();
      return;
    }
    grid.setAttribute("data-rows", String(map.rows));
    grid.setAttribute("data-cols", String(map.cols));
    grid.setAttribute("data-day", String(day));
    grid.setAttribute("style", `--cols:${map.cols}`);
    const byCell = new Map(map.cells.map((c) => [`${c.row},${c.col}`, c.adults]));
    const max = map.cells.reduce((m, c) => Math.max(m, c.adults), 0);
    // F1: the view is the whole territory; the view logic decides which cells are painted.
    // Add mode (F5, A6): the view is the one cell chosen for the addition, and nothing else.
    const held = addCell !== null ? [addCell] : new View(map.rows, map.cols).cellsHeld();
    grid.toggleAttribute("data-zoomed", addCell !== null);
    grid.replaceChildren(...held.map(([row, col]) => {
      const adults = byCell.get(`${row},${col}`) ?? 0;
      const cell = el(doc, "div", { role: "gridcell", "data-row": row, "data-col": col, "data-adults": adults });
      cell.setAttribute("style", `background:${cellColor(adults, max)}`);
      return cell;
    }));
  }

  /** Bar length on a log scale: 0 = empty bar, the largest value = full bar (the page's "data-log" encoding). */
  const logBar = (value: number, max: number): string => {
    const t = max <= 0 || value <= 0 ? 0 : Math.log1p(value) / Math.log1p(max);
    return `${Math.round(100 * t)}%`;
  };

  /** A series block: a heading, the notice "no days yet" when there is no completed day, or one item per day. */
  function seriesBlock(name: string, title: string, items: { day: number; attrs: Record<string, number>; text: string; bar?: number }[], extra: HTMLElement[] = []): HTMLElement {
    const block = el(doc, "div", { "aria-label": `${name} series` });
    block.append(el(doc, "h4", {}, title), ...extra);
    if (items.length === 0) {
      block.append(el(doc, "p", { "data-no-days": "true" }, "no days yet"));
      return block;
    }
    const max = items.reduce((m, i) => Math.max(m, i.bar ?? 0), 0);
    const list = el(doc, "ol", { class: "series-days" });
    list.append(...items.map((i) => {
      const li = el(doc, "li", { "data-day": i.day, ...i.attrs }, i.text);
      if (i.bar !== undefined) {
        const bar = el(doc, "span", { class: "bar" });
        bar.setAttribute("style", `width:${logBar(i.bar, max)}`);
        li.append(bar);
      }
      return li;
    }));
    block.append(list);
    return block;
  }

  /** The population, weather and (with transmission) SEIR, bites and infectious-vector series, one point per day. */
  function renderSeries(history: Summary[], now: Summary | undefined): void {
    const population = history.map((h) => ({
      day: h.day,
      attrs: { "data-adults": h.females + h.males, "data-eggs": h.eggs, "data-larvae": h.larvae, "data-pupae": h.pupae },
      text: `day ${h.day}: adults ${h.females + h.males}, eggs ${h.eggs}, larvae ${h.larvae}, pupae ${h.pupae}`,
      bar: h.females + h.males,
    }));
    const scale = el(doc, "div", { "aria-label": "population scale", "data-log": "true" }, "adults per day, bars on a log scale");
    const blocks: HTMLElement[] = [seriesBlock("population", "Population", population, [scale])];

    const weather = history.slice(-90).map((h) => {
      const attrs: Record<string, number> = {};
      if (h.rain_mm !== null) attrs["data-rain"] = h.rain_mm;
      if (h.temperature_c !== null) attrs["data-temperature"] = h.temperature_c;
      if (h.moisture_z !== null) attrs["data-moisture"] = h.moisture_z;
      const rain = h.rain_mm === null ? "n/a" : `${h.rain_mm} mm`;
      const temp = h.temperature_c === null ? "n/a" : `${h.temperature_c} C`;
      const moist = h.moisture_z === null ? "n/a" : String(h.moisture_z);
      return { day: h.day, attrs, text: `day ${h.day}: rain ${rain}, temperature ${temp}, moisture z ${moist}` };
    });
    blocks.push(seriesBlock("weather", "Weather, last 90 days", weather));

    if (now !== undefined && now.transmission !== null) {
      // only the days that carry transmission (the run was launched with it)
      const days = history.flatMap((h) => (h.transmission === null ? [] : [{ h, t: h.transmission }]));
      blocks.push(seriesBlock("SEIR", "SEIR (humans)", days.map(({ h, t }) => ({
        day: h.day, attrs: { "data-s": t.human_s, "data-e": t.human_e, "data-i": t.human_i, "data-r": t.human_r },
        text: `day ${h.day}: S ${t.human_s}, E ${t.human_e}, I ${t.human_i}, R ${t.human_r}`,
      }))));
      blocks.push(seriesBlock("bites per day", "Bites per day", days.map(({ h, t }) => ({
        day: h.day, attrs: { "data-bites": t.bites }, text: `day ${h.day}: bites ${t.bites}`, bar: t.bites,
      }))));
      blocks.push(seriesBlock("infectious vectors", "Infectious vectors (total)", days.map(({ h, t }) => ({
        day: h.day, attrs: { "data-infectious-vectors": t.vector_i }, text: `day ${h.day}: infectious vectors ${t.vector_i}`,
      }))));
    }
    seriesBox.replaceChildren(...blocks);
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
    renderSeries(current.history, current.summary);
    renderChanges();
    renderEditing();
  }

  const offUpdate = backend.onUpdate((u) => {
    current = { ...current, state: u.state, day: u.day, days_total: u.days_total, summary: u.summary, history: u.history };
    lastMap = u.map;
    renderStatus();
    renderSummary(u.summary);
    renderMap(u.map, u.day);
    renderSeries(u.history, u.summary);
    renderEditing();
    if (u.state === "failed") track(refresh()); // the failed day and reason come with get_state
  });

  async function refresh(): Promise<void> {
    const s = await backend.getState();
    current = { ...s, changes: s.changes ?? [] };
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
    const reply = await backend.launch(parsed.options as LaunchOptions);
    if (!reply.ok) {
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

  // --- edit tools (F5) ---------------------------------------------------------------------
  async function setConstantCommand(path: string, value: number): Promise<void> {
    clearError();
    const reply = await backend.setConstant(path, value);
    if (!reply.ok) showError(reply.reason, reply.option);
    answered();
    await refresh();
  }

  async function addCommand(cell: [number, number], positions: [number, number][]): Promise<void> {
    clearError();
    const sex = sexSelect.value === "male" ? "male" : "female";
    const reply = await backend.addMosquitoes(cell, positions, sex);
    // the attempt is used up either way: a refused one leaves the cell chosen, with its positions cleared
    addPositions = [];
    if (reply.ok) {
      closeEditing();
    } else {
      showError(reply.reason, reply.option);
    }
    answered();
    await refresh();
  }

  constantForm.addEventListener("submit", (ev) => {
    ev.preventDefault();
    clearError();
    const path = constantName.value.trim();
    if (path === "") {
      showError("a constant name is required");
      return;
    }
    if (constantValue.value.trim() === "" || !Number.isFinite(Number(constantValue.value))) {
      showError("a number is required");
      return;
    }
    track(setConstantCommand(path, Number(constantValue.value)));
  });
  editButtons.find((b) => b.getAttribute("aria-label") === "set constant")?.addEventListener("click", () => {
    constantOpen = true;
    renderEditing();
  });
  editButtons.find((b) => b.getAttribute("aria-label") === "add")?.addEventListener("click", () => {
    closeEditing();
    addOpen = true;
    renderEditing();
  });
  cancelAdd.addEventListener("click", () => {
    closeEditing();
    clearError();
    renderAll();
  });
  // add mode: a click on a cell of the whole map chooses the cell; the view then holds only that cell
  grid.addEventListener("click", (ev) => {
    if (!addOpen || addCell !== null) return;
    const target = (ev.target as Element | null)?.closest('[role="gridcell"]');
    if (!target) return;
    addCell = [Number(target.getAttribute("data-row")), Number(target.getAttribute("data-col"))];
    addPositions = [];
    renderAll();
  });
  // a click inside the cell adds a position (fractions of the cell, fy from its north border); outside it is refused
  placement.addEventListener("click", (ev) => {
    const r = placementCell.getBoundingClientRect();
    const fx = (ev.clientX - r.left) / r.width;
    const fy = (ev.clientY - r.top) / r.height;
    if (!(fx >= 0 && fx < 1 && fy >= 0 && fy < 1)) {
      showError(R_OUTSIDE);
      renderEditing();
      return;
    }
    clearError();
    addPositions.push([fx, fy]);
    renderEditing();
  });
  confirmAdd.addEventListener("click", () => {
    if (addCell === null) return;
    if (addPositions.length === 0) {
      showError("a position is required");
      return;
    }
    track(addCommand(addCell, [...addPositions]));
  });

  form.addEventListener("submit", (ev) => {
    ev.preventDefault();
    track(onLaunch());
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

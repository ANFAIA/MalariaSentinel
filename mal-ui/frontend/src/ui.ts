// The DOM of the live-simulation page, exactly as mal-ui/docs/ui-contract.md section 4 (ARIA + data-*).
// No framework: `mount` builds the page once and updates it from the backend replies and `sim-update` events.

import type {
  Backend, Change, Detail, Individuals, Layers, MapData, MosquitoEntry, PersonEntry, SimState, SimUpdate, StateReply, Summary, Transmission,
} from "./backend.ts";
import {
  ALL_LAYERS, boundsOf, countOf, decadeLabel, densityRamp, densityT, drawDensity, drawDetail, drawHumans,
  drawPanels, drawnGeometry, drawWater, fitRect, hitDetail, panelTip, sampleNote, type DetailView, type DrawnItem, type Layer, type Level, type Modality,
  shortCount, STATE_LETTER, type ViewBounds, zoomLevel, type Hit,
} from "./gif.ts";
import { checkForm, FIELDS, formValuesFor, optionLabel, type Field, type FormError, type LaunchOptions } from "./options.ts";
import { axisOf, cellColor, lineRuns, type AxisKind } from "./chart.ts";
import { alpha, SCENE, seriesKey, SERIES_DASH } from "./palette.ts";
import { View, rangePan, rangeZoom } from "./view.ts";
import { adultsWord, cellLabel, describePosition, moveCell, placeBubble } from "./map-cells.ts";
import { mountConstantsPanel } from "./constants-panel.ts";
import { mosquitoEditors, personMoveEditor, poolEditors, type EntityHooks } from "./entity-editor.ts";
import {
  cellSizeText, clampWindow, DEFAULT_CELL_M, lengthText, metresPerPx, METRIC_MIN_SIDE_M, scaleBar, SWARM_CAPTURE_M, SWARM_RADIUS_M,
  wholeCell, windowFrame, windowMoveTo, windowPan, windowZoomAt, type Window as MetricWindow,
} from "./scale.ts";

export { cellColor };

/** The height of the panels strip under the maps, in CSS px. */
const PANELS_HEIGHT = 210;

/** The wheel's movement that is one zoom step (a notch of a mouse is 100 px; a trackpad's small moves add up to it). */
const WHEEL_STEP_PX = 100;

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

/** The words the reader sees for each metric (the technical name stays in `data-metric`, the contract's). */
const METRIC_LABELS: Readonly<Record<(typeof METRICS)[number], string>> = {
  females: "Females", males: "Males", infectious: "Infectious", eggs: "Eggs", larvae: "Larvae", pupae: "Pupae",
  wet_pools: "Wet pools", pools: "Pools", pools_with_immatures: "Pools with immatures", people: "People",
};

/** The outside-the-cell reason: the UI refuses a click outside the cell before anything reaches the backend. */
const R_OUTSIDE = "position outside the cell";

/** The edit control a refusal of the engine is about (U4): the message is shown beside it. */
function editOptionOf(reason: string): string | undefined {
  if (reason.startsWith("the value is not valid") || reason === "a number is required") return "value";
  if (reason.startsWith("the constant cannot be changed")) return "constant";
  if (reason === "the kind is not valid") return "kind";
  if (reason === "the sex is not valid") return "sex";
  if (reason === "position outside the cell" || reason === "a position is required") return "positions";
  return undefined;
}

/** The states a person can be edited to (contract section 3 and 4). */
const PERSON_STATES = ["susceptible", "exposed", "infectious", "recovered"] as const;

/** Editing is possible in idle and paused only (A4). */
const isEditable = (state: SimState): boolean => state === "idle" || state === "paused";

type Attrs = Record<string, string | number | boolean | undefined>;

const SVG_NS = "http://www.w3.org/2000/svg";
/** A value for the page's text: one decimal, whole numbers without it. */
const round1 = (x: number): string => String(Math.round(x * 10) / 10);

function el<K extends keyof HTMLElementTagNameMap>(doc: Document, tag: K, attrs: Attrs = {}, text?: string): HTMLElementTagNameMap[K] {
  const e = doc.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === undefined || v === false) continue;
    e.setAttribute(k, v === true ? "" : String(v));
  }
  if (text !== undefined) e.textContent = text;
  return e;
}

export interface App {
  /** Resolves when the pending asynchronous work of the last action has settled (for tests). */
  settled(): Promise<void>;
  destroy(): void;
}

/** Options of the page. `readOnly` (the scenarios viewer): no launch form, no edit tools, no continue or pause, no edits
 * of an individual, and no launch; the map, the summary, the series and the zoom stay. */
export interface MountOptions {
  readOnly?: boolean;
}

export function mount(doc: Document, root: HTMLElement, backend: Backend, options: MountOptions = {}): App {
  const readOnly = options.readOnly === true;
  /** Editing is possible in idle and paused, and never in the read-only page. */
  const editable = (state: SimState): boolean => !readOnly && isEditable(state);
  let current: StateReply = { state: "none", day: 0, days_total: 0, options: {}, history: [], changes: [] };
  let pending: Promise<void> = Promise.resolve();
  const track = (p: Promise<void>): void => {
    pending = pending.then(() => p, () => p);
  };

  // --- launch form -------------------------------------------------------------------------
  const form = el(doc, "form", { "aria-label": "launch form", novalidate: true });
  const inputs = new Map<string, HTMLInputElement>();
  const fieldErrors = new Map<string, HTMLElement>();
  const basicFields = el(doc, "div", { class: "fields" });
  const basic = el(doc, "details", { class: "basic", open: true });
  basic.append(el(doc, "summary", {}, "Basic options"), basicFields);
  const advancedBox = el(doc, "details", { class: "advanced" });
  advancedBox.append(el(doc, "summary", {}, "Advanced options"));
  const advancedFields = el(doc, "div", { class: "fields" });
  advancedBox.append(advancedFields);

  const addField = (parent: HTMLElement, fld: Field): void => {
    const id = `f-${fld.key}`;
    const wrap = el(doc, "div", { class: "field" });
    const input = el(doc, "input", {
      id, name: fld.key, "aria-label": fld.label, "aria-describedby": `${id}-help ${id}-error`, title: fld.help,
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
    // the refusal of this field at launch (set by showError: aria-invalid on the input, this text is its description)
    const inline = el(doc, "span", { id: `${id}-error`, class: "field-error", "data-option": fld.label, hidden: true });
    fieldErrors.set(fld.key, inline);
    wrap.append(inline);
    wrap.append(el(doc, "span", { class: "default" }, `default: ${fld.def === "" ? "not given" : String(fld.def)}`));
    parent.append(wrap);
  };
  for (const fld of FIELDS) addField(fld.advanced ? advancedFields : basicFields, fld);
  const launchButton = el(doc, "button", { type: "submit", "aria-label": "launch", class: "primary" }, "Launch");
  form.append(basic, advancedBox, launchButton);
  // shown when the window was started with options (`--options`): the form is filled, nothing is launched
  const notice = el(doc, "p", { class: "notice", hidden: true, "data-source": "command line" },
    "The options given on the command line are filled in. Check them, then press launch.");

  // --- status, controls, summary, map -------------------------------------------------------
  const status = el(doc, "div", { role: "status", "aria-live": "polite", "data-edits": 0 });
  const optionsShown = el(doc, "dl", { "aria-label": "options shown" });
  const continueBtn = el(doc, "button", { type: "button", "aria-label": "continue" }, "Continue");
  const pauseBtn = el(doc, "button", { type: "button", "aria-label": "pause" }, "Pause");
  const untilInput = el(doc, "input", { type: "number", "aria-label": "continue until day", min: 1, step: 1 });
  const untilBtn = el(doc, "button", { type: "button", "aria-label": "continue until" }, "Continue until");
  const controls = el(doc, "div", { class: "controls", "aria-label": "controls" });
  // the day field has its words (U6): "until day"; its aria-label is the contract's, unchanged
  const untilLabel = el(doc, "label", { class: "until" }, "until day ");
  untilLabel.append(untilInput);
  controls.append(continueBtn, pauseBtn, untilLabel, untilBtn);
  const editTools = el(doc, "div", { "aria-label": "edit tools" });
  // F5: "set constant" and "add" open their forms. "edit" and "remove" are offered; the edits of an individual are on
  // each listed individual (its `remove` button, a person's `state` select), see `renderIndividuals`.
  const editButtons = EDIT_TOOLS.map((t) => el(doc, "button", { type: "button", "aria-label": t, class: "edit-tool" }, t));
  editTools.append(...editButtons);
  // P5: no native check (its Spanish bubble); the interface's messages are the ones shown ("a number is required")
  const constantForm = el(doc, "form", { "aria-label": "constant form", hidden: true, novalidate: true });
  const constantName = el(doc, "input", { type: "text", "aria-label": "constant", list: "constant-choices", required: true });
  // the choices are every constant the engine reports (read_constants, the same list as the panel below the map)
  const constantChoices = el(doc, "datalist", { id: "constant-choices" });
  const constantValue = el(doc, "input", { type: "number", "aria-label": "value", step: "any" });
  constantForm.append(
    el(doc, "label", {}, "Constant "), constantName, constantChoices,
    el(doc, "label", {}, " Value "), constantValue,
    el(doc, "button", { type: "submit", "aria-label": "apply constant" }, "Apply constant"),
  );
  const addForm = el(doc, "form", { "aria-label": "add form", hidden: true });
  const kindSelect = el(doc, "select", { "aria-label": "kind" }, undefined);
  kindSelect.append(el(doc, "option", { value: "mosquito" }, "mosquito"), el(doc, "option", { value: "pool" }, "pool"));
  const sexSelect = el(doc, "select", { "aria-label": "sex" });
  sexSelect.append(el(doc, "option", { value: "female" }, "female"), el(doc, "option", { value: "male" }, "male"));
  const addHint = el(doc, "p", { class: "help" }, "Choose a cell on the map: click it.");
  const cancelAdd = el(doc, "button", { type: "button", "aria-label": "cancel add" }, "Cancel");
  const confirmAdd = el(doc, "button", { type: "button", "aria-label": "confirm add" }, "Add");
  // the alert of the addition sits in the form itself (P3): "choose a cell first" is shown beside the controls
  const addAlertSlot = el(doc, "div", { class: "add-alert-slot" });
  // U11: the position can also be typed (fractions of the cell, as the editors of a listed individual take them)
  const addX = el(doc, "input", { type: "number", "aria-label": "add x in cell", min: 0, max: 0.999, step: "any", placeholder: "x (0–1)" });
  const addY = el(doc, "input", { type: "number", "aria-label": "add y in cell", min: 0, max: 0.999, step: "any", placeholder: "y (0–1)" });
  const addPosition = el(doc, "button", { type: "button", "aria-label": "add position" }, "Add position");
  const addPosRow = el(doc, "div", { class: "add-pos-row", hidden: true });
  addPosRow.append(el(doc, "label", {}, "Position x "), addX, el(doc, "label", {}, " y "), addY, addPosition);
  addForm.append(addAlertSlot, el(doc, "label", {}, "Kind "), kindSelect, el(doc, "label", {}, " Sex "), sexSelect, addHint,
    addPosRow, cancelAdd, confirmAdd);
  // the refusals of the edit forms beside the control that causes them (U4): the constant, the kind or sex, the positions
  const constantHint = el(doc, "span", { class: "field-error", "data-option": "constant", hidden: true });
  const kindHint = el(doc, "span", { class: "field-error", "data-option": "kind", hidden: true });
  const positionHint = el(doc, "span", { class: "field-error", "data-option": "positions", hidden: true });
  constantForm.append(constantHint);
  addForm.append(kindHint, positionHint);
  /** Which hint shows the refusal of which option (the labels it covers), and the controls it marks. */
  const sideErrors: { labels: readonly string[]; controls: readonly HTMLElement[]; hint: HTMLElement }[] = [
    { labels: ["constant", "value"], controls: [constantName, constantValue], hint: constantHint },
    { labels: ["kind", "sex"], controls: [kindSelect, sexSelect], hint: kindHint },
    { labels: ["positions"], controls: [], hint: positionHint },
  ];
  // the placement (U13): a transparent frame over the zoom stage; its cell is the cell of the addition, where the zoom
  // draws it. A click inside that cell adds a position, a click outside it is refused. It lives in the stage (below).
  const placement = el(doc, "div", { "aria-label": "placement", class: "placement", hidden: true });
  const placementCell = el(doc, "div", { "aria-label": "placement cell", class: "placement-cell" });
  placement.append(placementCell);
  const pendingList = el(doc, "ol", { "aria-label": "pending positions" });
  const changesList = el(doc, "ol", { "aria-label": "changes" });
  // the empty states (N3): text shown where there is nothing yet; each is hidden when its content is there
  const changesEmpty = el(doc, "p", { class: "empty" }, "No changes yet");
  const mapEmpty = el(doc, "p", { class: "empty" }, "Launch a simulation to see the map");
  const controlsHint = el(doc, "p", { class: "empty" }, "Launch a simulation to use Continue, Pause and the edit tools.");
  const alertSlot = el(doc, "div", { class: "alert-slot" });
  const summary = el(doc, "dl", { "aria-label": "now summary" });
  const grid = el(doc, "div", { role: "grid", "aria-label": "map" });
  // the map and the cell menu (U1) share a box: the menu is placed inside it, beside its cell
  // the GIF's maps (gif.ts): a canvas under the grid (the grid keeps the cells' ARIA and data-* and is transparent),
  // and the breeding-water (or human) map of the same extent beside it
  const mapCanvas = el(doc, "canvas", { class: "gif-canvas", "aria-hidden": "true" });
  const stage = el(doc, "div", { class: "map-stage" });
  stage.append(mapCanvas, grid, placement);
  const waterCanvas = el(doc, "canvas", { class: "gif-canvas", "aria-hidden": "true" });
  const waterStage = el(doc, "div", { class: "map-stage water-stage" });
  waterStage.append(waterCanvas);
  const mapsRow = el(doc, "div", { class: "maps-row" });
  mapsRow.append(stage, waterStage);
  const baseViewBtn = el(doc, "button", { type: "button", "aria-label": "base view", "aria-pressed": "true" }, "Base view");
  const transViewBtn = el(doc, "button", { type: "button", "aria-label": "transmission view", "aria-pressed": "false" }, "Transmission view");
  const viewToggle = el(doc, "div", { role: "group", "aria-label": "map view", class: "view-toggle" });
  viewToggle.append(baseViewBtn, transViewBtn);
  const panelsCanvas = el(doc, "canvas", { class: "gif-canvas gif-panels", "aria-hidden": "true" });
  const panelsBox = el(doc, "div", { class: "gif-panels-box" });
  const panelTipEl = el(doc, "div", { class: "panel-tip", "aria-hidden": "true", hidden: true });
  panelsBox.append(panelsCanvas, panelTipEl);
  const legend = el(doc, "div", { "aria-label": "map scale", "data-log": "true" }, "adults per cell");
  const seriesBox = el(doc, "div", { class: "series" });
  // Zoom: the cells of the view are inclusive ranges, 0-based (view.ts). The map zooms by the wheel, pans by drag, and its
  // keys work on the map; there are no numeric fields (enmienda de 2026-12-20: the "Precise zoom" block is retired).
  const wholeMapBtn = el(doc, "button", { type: "button", "aria-label": "show whole map", class: "whole-map" }, "Show whole map");
  const dragHint = el(doc, "p", { class: "drag-hint" },
    "Mouse wheel zooms in and out around the pointer; drag moves the map; click a cell for its menu. Double-click or Escape shows the whole map. Keys: + and - zoom, arrows move a zoomed cell (Shift+arrows move the cells). Shift+Enter on two cells zooms to the range between them.");
  // the scale (scale.ts): a bar of the view's true length, and the size of the cell in metres, under the maps (always
  // there with a map); the metric zoom of one cell is a window of it at its real size, with the controls below
  const scaleBarEl = el(doc, "div", { "aria-label": "scale bar", class: "scale-bar", hidden: true });
  const scaleLine = el(doc, "span", { class: "scale-line", "aria-hidden": "true" });
  const scaleText = el(doc, "span", { class: "scale-text" });
  scaleBarEl.append(scaleLine, scaleText);
  const cellSizeEl = el(doc, "p", { "aria-label": "cell size", class: "cell-size", hidden: true });
  // the metric zoom has no buttons: the wheel, the drag and the keys move it; its note says the window in words
  const metricNote = el(doc, "p", { "aria-label": "metric window", class: "metric-note", hidden: true });
  // under the map's controls: the note of the last zoom (a range clipped to the territory, an empty view)
  const zoomSlot = el(doc, "div", { class: "zoom-slot" });
  // Individuals of the one cell in view (replaced by each update; empty when the view holds more than one cell).
  const individualsSlot = el(doc, "div", { class: "individuals-slot" });
  // U9: a long cell is searched and narrowed here, not scrolled: the kind of individual shown, and a text that every
  // word of it must match (the id, sex, state...). The controls are kept across the updates: the page moves them along.
  const indivKind = el(doc, "select", { "aria-label": "individual kind" });
  indivKind.append(el(doc, "option", { value: "all", selected: true }, "all individuals"), el(doc, "option", { value: "mosquito" }, "mosquitoes"),
    el(doc, "option", { value: "person" }, "people"), el(doc, "option", { value: "pool" }, "pools"));
  const indivSearch = el(doc, "input", { type: "search", "aria-label": "find individual", placeholder: "id, sex, state…" });
  const indivTools = el(doc, "div", { class: "indiv-tools" });
  indivTools.append(el(doc, "label", {}, "Show "), indivKind, el(doc, "label", {}, " Find "), indivSearch);

  // the legend's ramp: a sibling of the scale (its text stays "adults per cell"), with the values on it
  const ramp = el(doc, "div", { class: "ramp", "aria-hidden": "true" });
  const legendRow = el(doc, "div", { class: "legend-row" });
  // the key of the wet-share map: its blue ramp from 0 % to 100 % wet, and the grey of a cell without pools
  const waterKey = el(doc, "div", { class: "water-key", "aria-hidden": "true" });
  waterKey.append(el(doc, "span", {}, "wet pools"), el(doc, "span", { class: "grad" }), el(doc, "span", {}, "0 → 100 %"),
    el(doc, "span", { class: "no-pools" }), el(doc, "span", {}, "no pools"));
  legendRow.append(legend, ramp, waterKey);

  const header = el(doc, "header", { class: "app-header" });
  header.append(el(doc, "h1", {}, "MalariaSentinel"), el(doc, "p", { class: "subtitle" }, "Live malaria simulation"));
  const left = el(doc, "section", { class: "panel control-panel" });
  // the form folds once a simulation is launched (U7): its fields stay in the page; the summary says what runs
  const foldSummary = el(doc, "summary", {}, "Launch options");
  const launchFold = el(doc, "details", { class: "launch-fold", open: true });
  launchFold.append(foldSummary, form);
  // the side panels fold: the toggle stays at the edge, the body slides away (its fields stay in the page)
  const leftToggle = el(doc, "button", { type: "button", "aria-label": "toggle launch panel", "aria-controls": "launch-body",
    "aria-expanded": "true", class: "panel-toggle" }, "‹");
  const leftBody = el(doc, "div", { id: "launch-body", class: "panel-body" });
  leftBody.append(el(doc, "h2", {}, "Launch"), notice, launchFold);
  left.append(leftToggle, leftBody);
  const centre = el(doc, "section", { class: "centre" });
  const bar = el(doc, "div", { class: "toolbar" });
  // read-only: the continue, pause and until controls and the edit tools are not part of the page (they stay built)
  if (readOnly) bar.append(status, alertSlot);
  else bar.append(status, alertSlot, controls, controlsHint, editTools);
  const mapPanel = el(doc, "div", { class: "panel map-panel" });
  // the zoom view's own controls: one checkbox per layer, and a compact legend of its symbols (shown with the detail)
  const zoomPanel = el(doc, "div", { class: "zoom-panel", hidden: true });
  const layerGroup = el(doc, "div", { role: "group", "aria-label": "zoom layers", class: "zoom-layers" });
  const layerNames: [Layer, string][] = [["mosquitoes", "mosquitoes"], ["pools", "pools"], ["swarms", "swarm sites"],
    ["people", "people"], ["interactions", "flights and bites"]];
  const layerBoxes = layerNames.map(([layer, text]) => {
    const box = el(doc, "input", { type: "checkbox", "aria-label": `show ${text}`, checked: true });
    box.addEventListener("change", () => {
      if (box.checked) zoomLayers.add(layer); else zoomLayers.delete(layer);
      paintMaps();
    });
    const label = el(doc, "label", { class: "layer-toggle" });
    label.append(box, doc.createTextNode(` ${text}`));
    layerGroup.append(label);
    return box;
  });
  const zoomLegend = el(doc, "div", { "aria-label": "zoom legend", class: "zoom-legend" });
  /** One symbol and its name: a swatch (CSS shape) and a label, kept together when the legend wraps. */
  const legendItem = (swatch: string, text: string): HTMLElement => {
    const item = el(doc, "span", { class: "legend-item" });
    item.append(el(doc, "span", { class: `sw sw-${swatch}`, "aria-hidden": "true" }), el(doc, "span", {}, text));
    return item;
  };
  // the legend names each symbol by its shape and its state, not by its colour (the colour is not a reliable key)
  zoomLegend.append(
    legendItem("female-host", "female: plain disc, thick edge (host seeking)"), legendItem("female-blood", "female: disc with a dot (blood-fed)"),
    legendItem("female-gravid", "female: double ring, light halo (gravid)"), legendItem("male", "male: triangle, white edge"),
    legendItem("infected", "infectious: thick white band"), legendItem("inseminated", "inseminated: dotted ring, centre dot"),
    legendItem("wet", "wet pool: filled, white edge"), legendItem("dry", "dry pool: hollow, long dashes"),
    legendItem("urban", "urban pool: thick stripes (wet), fine (dry)"), legendItem("immature", "immatures in a pool: white dot"),
    legendItem("count", "xN: a count of pools or individuals"), legendItem("swarm", "swarm site: solid diamond"),
    legendItem("person-S", "person S: plain square"), legendItem("person-E", "person E: thick black edge"),
    legendItem("person-I", "person I: white outer edge"), legendItem("person-R", "person R: double edge"),
    legendItem("bite", "bite: cross"), legendItem("flight", "flight: dashed line"), legendItem("focus", "focus: dashed white ring"));
    const zoomSample = el(doc, "p", { class: "zoom-sample", hidden: true });
  // the one note on the symbols' size (the legend says it once): the symbols are enlarged, the bar is the true scale
  const zoomHint = el(doc, "p", { class: "zoom-hint", "aria-label": "zoom hint" },
    "Symbols are enlarged where they are larger than their real size; the scale is the bar's. " +
    "A pool is a circle of its real area (π r² = area), drawn at least at its mark. A striped circle = urban (closed) container. " +
    "A swarm's males are spread inside its ring (illustrative: the engine keeps the site, not each male); the solid ring is the swarm's radius, the dashed one its capture zone. " +
    "Hover an individual for its data; click one to choose it in the list below (its controls are there, in idle or paused); shift+click keeps it highlighted (Esc clears).");
  // the elements the zoom draws, in metres of the cell (contract, "Geometria del dibujo"): read by the page's driver, hidden
  // from the eye and from the tab order (the canvas is the picture; this list says where its marks are)
  const drawnList = el(doc, "ol", { "aria-label": "drawn geometry", class: "visually-hidden" });
  zoomPanel.append(layerGroup, metricNote, zoomLegend, zoomSample, zoomHint, drawnList);
  // the tooltip of the individual under the pointer (aria-hidden: the same facts are in the lists below)
  const zoomTip = el(doc, "div", { class: "zoom-tip", "aria-hidden": "true", hidden: true });
  mapPanel.append(el(doc, "h3", {}, "Map"), viewToggle, wholeMapBtn, zoomSlot, mapEmpty, mapsRow, scaleBarEl, cellSizeEl,
    dragHint, panelsBox, legendRow,
    zoomPanel, pendingList, individualsSlot);
  centre.append(bar, constantForm, addForm, mapPanel);
  const right = el(doc, "section", { class: "panel side-panel" });
  const rightToggle = el(doc, "button", { type: "button", "aria-label": "toggle side panel", "aria-controls": "side-body",
    "aria-expanded": "true", class: "panel-toggle" }, "›");
  const rightBody = el(doc, "div", { id: "side-body", class: "panel-body" });
  rightBody.append(el(doc, "h2", {}, "Now"), summary, el(doc, "h2", {}, "Series"), seriesBox,
    el(doc, "h3", {}, "Changes"), changesList, changesEmpty, el(doc, "h3", {}, "Options shown"), optionsShown);
  right.append(rightToggle, rightBody);
  const layout = el(doc, "div", { class: "layout" });
  // read-only: no launch panel on the left (the launch form is not in the page; nothing can be launched)
  if (readOnly) layout.append(centre, right);
  else layout.append(left, centre, right);
  // read-only: the page sits in a tab of the application, which has its own header: it is not repeated
  if (readOnly) root.replaceChildren(layout);
  else root.replaceChildren(header, layout);
  // the folds: open by default, and folded only by the user, for this page only (no storage). The launch form is never
  // folded by the page itself: a launch needs its fields.
  const panelPref: { left?: boolean; right?: boolean } = {};
  function renderPanels(): void {
    const leftCollapsed = panelPref.left ?? false;
    const rightCollapsed = panelPref.right ?? false;
    for (const [sec, btn, collapsed, open, shut] of [
      [left, leftToggle, leftCollapsed, "‹", "›"], [right, rightToggle, rightCollapsed, "›", "‹"],
    ] as const) {
      sec.classList.toggle("collapsed", collapsed);
      btn.setAttribute("aria-expanded", String(!collapsed));
      btn.textContent = collapsed ? shut : open;
    }
    layout.classList.toggle("left-collapsed", leftCollapsed);
    layout.classList.toggle("right-collapsed", rightCollapsed);
  }
  const toggleSide = (side: "left" | "right"): void => {
    const sec = side === "left" ? left : right;
    panelPref[side] = !sec.classList.contains("collapsed");
    renderPanels();
  };
  leftToggle.addEventListener("click", () => toggleSide("left"));
  rightToggle.addEventListener("click", () => toggleSide("right"));
  renderPanels();
  // completeness (L47-L51): every constant of the engine, in its own panel below the map
  // the swarm radii the drawing uses are the engine's (read once, before any zoom; the defaults stay if it cannot read them)
  track(loadSwarmConstants());
  const constants = mountConstantsPanel(doc, backend, {
    onError: (reason, option) => showError(reason, option),
    onConstants: (paths) => constantChoices.replaceChildren(...paths.map((c) => el(doc, "option", { value: c }))),
    onAnswered: (reply) => {
      clearError();
      if (!reply.ok) showError(reply.reason, reply.option);
      answered();
      track(refresh());
    },
  });
  // its apply buttons are edits: the read-only page does not show the panel
  if (!readOnly) centre.append(constants.element);
  // the edit controls of a listed individual (L52-L54): in idle and paused only, as the other edit tools
  const entityHooks: EntityHooks = {
    edit: (kind, id, change) => individualCommand(() => backend.editIndividual(kind, id, change)),
    refuse: (reason, option) => showError(reason, option),
  };

  // --- rendering ----------------------------------------------------------------------------
  let lastMap: MapData | null = null;
  let lastIndividuals: Individuals | null = null;
  let lastDetail: Detail | null = null;
  let lastLayers: Layers | null = null;
  // the zoom view (individuals): the layers shown (checkboxes), the individual under the pointer and the selected one
  const zoomLayers = new Set<Layer>(ALL_LAYERS);
  let zoomHover: string | null = null;
  let zoomSelected: string | null = null;
  // the metric zoom (scale.ts): a window of the one cell in view, drawn at its real size; null is the cell view. The swarm
  // radii of the engine (read once; the defaults until then) and the side of the cell in view, in metres
  let metricWin: MetricWindow | null = null;
  let swarmM = { radiusM: SWARM_RADIUS_M, captureM: SWARM_CAPTURE_M };
  let viewCellM = DEFAULT_CELL_M;
  let zoomGeom: { rect: { x: number; y: number; w: number; h: number; s: number }; b: ViewBounds; level: Level;
    d: Detail } | null = null;
  // the density map's geometry (for the wheel and the drag), the day under the pointer on the panels, and a drag in progress:
  // a pan of the cells or of the metric window (`mode`), from the place it had when the press began
  let densityGeom: { rect: { x: number; y: number; w: number; h: number; s: number }; b: ViewBounds } | null = null;
  let panelHover: number | null = null;
  let drag: { mode: "cells" | "window"; x0: number; y0: number; moved: boolean; rows: readonly [number, number]; cols: readonly [number, number];
    win: MetricWindow | null; cellPx: number; ppm: number } | null = null;
  let wheelAcc = 0;                       // the wheel's movement not yet a step (a trackpad sends many small moves)
  let suppressClick = false;
  let keyAnchor: [number, number] | null = null;
  let modality: Modality = "base";   // the GIF's two views; the transmission one only with transmission enabled
  let view: View | null = null;            // the view of the grid of the simulation (created with its first map)
  let focusKey: [number, number] | null = null; // the cell of the tab order (U2), kept over the map's updates
  let lastState: SimState = "none";         // the state the page last showed (the form folds when it leaves "none")
  let pendingZoom: [[number, number], [number, number]] | null = null; // a zoom asked before any map existed
  // the individual chosen (U10: a click on it in the zoom, or its open button): its detail, its list entry highlighted
  let selected: { kind: "mosquito" | "person" | "pool"; id: number } | null = null;
  let viewSyncAfterLaunch = false;        // the launch sent the view again: the backend computes the individuals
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

  const setHidden = (e: Element | null, hidden: boolean): void => {
    if (e === null) return;
    if (hidden) e.setAttribute("hidden", "");
    else e.removeAttribute("hidden");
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

  /** The launch form's summary line: the run's region, start and days once it is launched. */
  function launchSummary(): string {
    if (current.state === "none") return "Launch options";
    const o = current.options;
    return `Launch options: ${String(o["region"] ?? "")}, ${String(o["year"] ?? "")}-${String(o["month"] ?? "")}, ${String(o["days"] ?? "")} days`;
  }

  /** A window 720 px wide or narrower (no matchMedia, as in the tests: not narrow). */
  function narrowWindow(): boolean {
    return globalThis.matchMedia?.("(max-width: 720px)").matches === true;
  }

  function renderStatus(): void {
    // on a narrow window the form folds at the launch (U7); the user opens it again to launch another run
    if (lastState === "none" && current.state !== "none" && narrowWindow()) launchFold.removeAttribute("open");
    lastState = current.state;
    foldSummary.textContent = launchSummary();
    status.setAttribute("data-state", current.state);
    status.setAttribute("data-day", String(current.day));
    status.setAttribute("data-days-total", String(current.days_total));
    status.textContent = current.state === "none" ? "No simulation" : `${current.state}: day ${current.day} of ${current.days_total}`;
    const o = offeredIn(current.state);
    setHidden(controlsHint, current.state !== "none");
    if (!editable(current.state)) closeEditing();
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

  /** The hint of the addition, by its state (U5): the cell to choose, then the positions to click inside it. */
  function addHintText(): string {
    if (addCell === null) return "Choose a cell on the map: click it.";
    const where = `Cell row ${addCell[0]}, column ${addCell[1]}.`;
    const n = addPositions.length;
    if (n === 0) return `${where} Click inside the cell to place each position.`;
    return `${where} ${n} ${n === 1 ? "position placed" : "positions placed"}. Click inside the cell to add another.`;
  }

  /** The forms and the placement frame follow the edit state (they are hidden outside idle and paused). */
  function renderEditing(): void {
    const editing = editable(current.state);
    constantForm.hidden = !(editing && constantOpen);
    addForm.hidden = !(editing && addOpen);
    if (addCell !== null) {
      placement.setAttribute("data-row", String(addCell[0]));
      placement.setAttribute("data-col", String(addCell[1]));
    } else {
      placement.removeAttribute("data-row");
      placement.removeAttribute("data-col");
    }
    addHint.textContent = addHintText();
    pendingList.replaceChildren(...addPositions.map(([fx, fy], i) =>
      el(doc, "li", { "data-fx": fx.toFixed(4), "data-fy": fy.toFixed(4) }, `position ${i + 1}, ${describePosition(fx, fy)}`)));
    pendingList.hidden = !(editing && addOpen && addCell !== null);
    setHidden(addPosRow, !(editing && addOpen && addCell !== null));
    // "add here" (U1) is offered while the state can be edited, as the edit tools are
    if (menu !== null) setHidden(menu.box.querySelector('[data-action="add"]'), !editing);
    // the frame and its marks are on the zoom stage: the stage is repainted with the frame's state
    paintMaps();
  }

  /** U13: the addition's cell is the one the view holds (the zoom of it is what the frame and the clicks are on). */
  function addHeld(): boolean {
    const b = lastMap === null ? null : boundsOf(lastMap.cells);
    return addCell !== null && b !== null && b.r0 === addCell[0] && b.r1 === addCell[0]
      && b.c0 === addCell[1] && b.c1 === addCell[1];
  }

  /** U13: the frame of the addition is shown on the zoom while the state allows it, a cell is chosen and the view holds it. */
  function addFrameShown(): boolean {
    return editable(current.state) && addOpen && addCell !== null && addHeld();
  }

  function renderChanges(): void {
    const items = (current.changes ?? []).map((c: Change) => {
      const what = c.kind === "constant" ? `${c.target ?? ""} = ${c.value}`
        : c.target === "remove" ? `${c.kind} ${c.value} removed`
        : c.target?.startsWith("state=") ? `${c.kind} ${c.value} set to ${c.target.slice("state=".length)}`
        : `${c.value} ${c.kind} added`;
      return el(doc, "li", { "data-day": c.day, "data-kind": c.kind, "data-target": c.target, "data-value": c.value },
        `day ${c.day}: ${what}`);
    });
    changesList.replaceChildren(...items);
    setHidden(changesEmpty, items.length > 0);
  }

  function renderOptions(): void {
    const rows: HTMLElement[] = [];
    for (const [k, v] of Object.entries(current.options)) {
      // the reader sees the field's label (its words), the attributes keep the option's name and value
      rows.push(el(doc, "dd", { "data-option": k, "data-value": String(v) }, `${optionLabel(k) ?? k}: ${String(v)}`));
    }
    optionsShown.replaceChildren(...rows);
  }

  function renderSummary(s: Summary | undefined): void {
    if (s === undefined) {
      summary.replaceChildren();
      return;
    }
    summary.replaceChildren(...METRICS.map((m) =>
      el(doc, "dd", { "data-metric": m, "data-label": METRIC_LABELS[m], "data-value": s[m] }, String(s[m]))));
  }

  const viewMode = (): "individuals" | "aggregates" => view?.mode() ?? "aggregates";

  /** The legend ramp: the colours of the log scale from 0 to `max`, with a tick at each power of ten up to it. */
  /** The legend ramp: the density colours on the fixed log scale, a tick per decade of adults per km2, and the
   * largest density in view (`max`, the same unit as the ticks). */
  function renderRamp(maxPerKm2: number): void {
    ramp.setAttribute("style", `background: linear-gradient(to right, ${densityRamp().join(", ")})`);
    const ticks = Array.from({ length: 7 }, (_, d) =>
      el(doc, "span", { class: "tick", style: `left:${(100 * densityT(10 ** d)).toFixed(2)}%` }, decadeLabel(d)));
    const top = maxPerKm2 > 0 ? `max ${shortCount(maxPerKm2)}` : "no adults yet";
    ramp.replaceChildren(...ticks, el(doc, "span", { class: "ramp-max" }, top));
  }

  /** The map as the backend sent it: the cells of the view (section 3 of the contract), in row order. A cell is a
   * transparent, focusable box over the canvas (positioned by paintMaps); while a cell is chosen to add to, the
   * grid shows that cell alone, coloured, in the flow of the page (the add form, F5). */
  function renderMap(map: MapData | null, day: number): void {
    grid.setAttribute("data-day", String(day));
    setHidden(mapEmpty, map !== null);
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
    const inView = [...map.cells].sort((a, b) => a.row - b.row || a.col - b.col);
    renderRamp(cellKm2(map) > 0 ? Math.max(0, ...inView.map((c) => c.adults)) / cellKm2(map) : 0);
    // Add mode (F5, A6): only the one cell chosen for the addition is in the grid (data-zoomed). The grid is the same
    // transparent box over the canvas in both modes (U13): the cells sit at their place in the view, not in the flow.
    const cells = addCell !== null ? inView.filter((c) => c.row === addCell?.[0] && c.col === addCell?.[1]) : inView;
    grid.toggleAttribute("data-zoomed", addCell !== null);
    const b = boundsOf(inView);
    const nc = b === null ? 1 : b.c1 - b.c0 + 1;
    const nr = b === null ? 1 : b.r1 - b.r0 + 1;
    // zoomed on individuals: the cells carry no hover title, so the tooltip of the individual under the pointer is not
    // covered by the native tooltip of its cell (aria-label and data-* stay)
    const individualsView = b !== null && zoomLevel(countOf(b)) !== "map";
    // one row per row of cells (role=row); the cells are reachable with the keyboard (roving tabindex, U2)
    const byRow = new Map<number, HTMLElement[]>();
    for (const { row, col, adults } of cells) {
      const cell = el(doc, "div", {
        role: "gridcell", "aria-label": cellLabel(row, col, adults), "data-row": row, "data-col": col, "data-adults": adults,
        // P4: the value of the cell on hover, without a click (the colours are the author's and do not change)
        ...(individualsView ? {} : { title: `row ${row}, column ${col}: ${adultsWord(adults)}` }),
      });
      if (b !== null) {
        // the grid is a box over the canvas: the cell sits at its place of the view, in percent of the grid
        cell.setAttribute("style", `left:${(100 * (col - b.c0)) / nc}%;top:${(100 * (row - b.r0)) / nr}%;` +
          `width:${100 / nc}%;height:${100 / nr}%`);
      }
      byRow.set(row, [...(byRow.get(row) ?? []), cell]);
    }
    grid.replaceChildren(...[...byRow.values()].map((rowCells) => {
      const rowEl = el(doc, "div", { role: "row" });
      rowEl.append(...rowCells);
      return rowEl;
    }));
    const all = gridCells();
    const kept = all.find((c) => focusKey !== null && isCell(c, focusKey[0], focusKey[1])) ?? all[0];
    if (kept !== undefined) markRoving(Number(kept.getAttribute("data-row")), Number(kept.getAttribute("data-col")));
    // the cell of an open menu may have left the view: the menu goes with it
    if (menu !== null && cellAt(menu.row, menu.col) === null) closeMenu(false);
  }

  /** The side of a cell in metres: the map's `cell_m` (the engine's resolution). 1 km only when the page has none. */
  function cellSideM(map: MapData): number {
    return map.cell_m !== undefined && map.cell_m > 0 ? map.cell_m : DEFAULT_CELL_M;
  }

  /** The area of one cell in km2 (the density of the GIF is per km2; the page gives the cell's side in metres). */
  function cellKm2(map: MapData): number {
    const m = cellSideM(map);
    return (m / 1000) * (m / 1000);
  }

  /** The zoom view's detail with the metres of the view: the cell's side and the engine's swarm radii (scale.ts). */
  function detailView(focus: string | null): DetailView {
    return { layers: zoomLayers, focus, cellM: viewCellM, swarmRadiusM: swarmM.radiusM, swarmCaptureM: swarmM.captureM };
  }

  /** The scale bar (true length of the view's px) and the cell's size in metres. `mPerPx` null: no size yet, no bar. */
  function paintScale(mPerPx: number | null, cellKnown: boolean): void {
    const bar = mPerPx === null ? null : scaleBar(mPerPx);
    setHidden(scaleBarEl, bar === null);
    if (bar !== null) {
      scaleLine.style.width = `${bar.px.toFixed(1)}px`;
      scaleText.textContent = bar.label;
      scaleBarEl.setAttribute("data-m", String(bar.metres));
      scaleBarEl.setAttribute("data-px", bar.px.toFixed(1));
    } else {
      scaleBarEl.removeAttribute("data-m");
      scaleBarEl.removeAttribute("data-px");
    }
    const size = cellSizeText(viewCellM, viewCellM);
    setHidden(cellSizeEl, lastMap === null);
    cellSizeEl.textContent = cellKnown
      ? `Cell size: ${size} (square)`
      : `Cell size: ${size} (the engine reported no size; 1 km assumed)`;
    cellSizeEl.setAttribute("data-width-m", String(viewCellM));
    cellSizeEl.setAttribute("data-height-m", String(viewCellM));
  }

  /** The metric zoom's note: the window in words (its side, and where it lies in the cell). With the one cell in view the
   * metric zoom is on: its window is the whole cell at first, and the note says so. */
  function paintMetric(level: Level): void {
    const inCell = level === "cell";
    setHidden(metricNote, !inCell);
    if (inCell) {
      const w = metricWin ?? wholeCell(viewCellM);
      metricNote.textContent = `Metric zoom: a window ${lengthText(w.side)} × ${lengthText(w.side)} of the cell, ` +
        `from its north-west corner ${lengthText(w.left)} east and ${lengthText(w.top)} south (minimum window ${lengthText(METRIC_MIN_SIDE_M)}).`;
      metricNote.setAttribute("data-side-m", String(w.side));
      metricNote.setAttribute("data-left-m", String(w.left));
      metricNote.setAttribute("data-top-m", String(w.top));
    }
  }

  /** The metric window's change: `next` replaces the window (null back to the cell view) and the page is painted again. */
  function metricSet(next: MetricWindow | null): void {
    metricWin = next;
    paintMaps();
  }

  /** The view holds exactly one cell (the cell view, where the metric zoom may be on). */
  function oneCellHeld(): boolean {
    if (view === null) return false;
    const { rows, cols } = view.bounds();
    return rows[0] === rows[1] && cols[0] === cols[1];
  }

  /**
   * One zoom step (the wheel, + and -) around a cell of the grid and a point of the visible square (`u`, `v`: its fraction
   * across and down, the whole cell or the metric window). The steps form one chain, by halves in and doubles out: the whole
   * territory, the ranges of cells, one cell, and the metric window of that cell down to METRIC_MIN_SIDE_M. In the metric
   * window the point under the pointer stays where it is. Outward from the whole cell leaves the cell, which add mode does
   * not allow (its view holds the cell of the addition).
   */
  function zoomStep(zoomIn: boolean, pivot: [number, number], u: number, v: number): void {
    if (view === null || lastMap === null) return;
    if (oneCellHeld()) {
      const w = metricWin ?? wholeCell(viewCellM);
      if (zoomIn || w.side < viewCellM) {
        const next = windowZoomAt(w, viewCellM, u, v, zoomIn);
        metricSet(next.side >= viewCellM ? null : next);   // the whole cell is the window with no zoom: null
        return;
      }
      if (addCell !== null) return;
    }
    const { rows, cols } = view.bounds();
    const nr = rangeZoom(rows, view.rows, pivot[0], zoomIn), nc = rangeZoom(cols, view.cols, pivot[1], zoomIn);
    if (sameRange(nr, rows) && sameRange(nc, cols)) return;
    zoomTo(nr, nc);
    zoomMessage(null);
  }

  /** The view's cells moved by whole cells (Shift+arrows): the cells of the view, not the window of one cell. */
  function panCells(dRow: number, dCol: number): void {
    if (view === null || oneCellHeld()) return;
    const { rows, cols } = view.bounds();
    const nr = rangePan(rows, view.rows, dRow), nc = rangePan(cols, view.cols, dCol);
    if (sameRange(nr, rows) && sameRange(nc, cols)) return;
    zoomTo(nr, nc);
    zoomMessage(null);
  }

  /** The cell a key zooms around: the cell of the grid with the focus, else the centre of the view. */
  function keyPivot(): [number, number] {
    const active = doc.activeElement as Element | null;
    if (active?.getAttribute?.("role") === "gridcell") {
      const r = Number(active.getAttribute("data-row")), c = Number(active.getAttribute("data-col"));
      if (Number.isFinite(r) && Number.isFinite(c)) return [r, c];
    }
    if (view === null) return [0, 0];
    const { rows, cols } = view.bounds();
    return [Math.floor((rows[0] + rows[1]) / 2), Math.floor((cols[0] + cols[1]) / 2)];
  }

  /**
   * The keys of the map, sent to the page when the focus is on the map or on the page itself (never in a field): + and -
   * zoom around the focused cell (or the centre of the view), 0 shows the whole cell of the metric zoom, the arrows move
   * the metric window, Shift+arrows move the cells of the view (a plain arrow moves the focus between the cells), and
   * Escape leaves the metric window for the whole cell.
   */
  function handleZoomKey(ev: KeyboardEvent): boolean {
    const target = ev.target as Node | null;
    if (view === null || lastMap === null || target === null) return false;
    const element = target as Element;
    if (typeof element.closest === "function" && element.closest("input, textarea, select") !== null) return false;
    // any place of the page but a field: the webview may send the arrows to the document element, not to the body
    switch (ev.key) {
      case "+": case "=": zoomStep(true, keyPivot(), 0.5, 0.5); break;
      case "-": case "_": zoomStep(false, keyPivot(), 0.5, 0.5); break;
      case "0":
        if (!oneCellHeld()) return false;
        metricSet(null);   // the whole cell
        break;
      case "Escape":
        // out of the metric window to the whole cell: here too, so that it works with the focus on the page (not on a control)
        if (metricWin === null) return false;
        metricSet(null);
        break;
      case "ArrowLeft": case "ArrowRight": case "ArrowUp": case "ArrowDown": {
        const dx = ev.key === "ArrowLeft" ? -1 : ev.key === "ArrowRight" ? 1 : 0;
        const dy = ev.key === "ArrowUp" ? -1 : ev.key === "ArrowDown" ? 1 : 0;
        if (metricWin !== null) metricSet(windowPan(metricWin, viewCellM, dx, dy));
        else if (ev.shiftKey) panCells(dy, dx);
        else return false;
        break;
      }
      default: return false;
    }
    return true;
  }

  function sameRange(a: readonly [number, number], b: readonly [number, number]): boolean {
    return a[0] === b[0] && a[1] === b[1];
  }

  /** The swarm radii of the engine (mating.swarm_radius_m, mating.swarm_capture_radius_m) for the drawing, read once. */
  async function loadSwarmConstants(): Promise<void> {
    const reply = await backend.readConstants();
    if (!reply.ok) return;
    const value = (path: string): number | null => {
      const v = reply.constants.find((c) => c.path === path)?.value;
      return typeof v === "number" && v > 0 ? v : null;
    };
    swarmM = {
      radiusM: value("mating.swarm_radius_m") ?? SWARM_RADIUS_M,
      captureM: value("mating.swarm_capture_radius_m") ?? SWARM_CAPTURE_M,
    };
    paintMaps();
  }

  /** Draws the maps, the individuals of a small view and the panels on their canvases (gif.ts). Called after every
   * change of the page that the maps depend on: an update, a view change, the view toggle, a resize. */
  function paintMaps(): void {
    const map = lastMap;
    const b: ViewBounds | null = map === null ? null : boundsOf(map.cells);
    setHidden(mapCanvas, map === null);
    setHidden(waterCanvas, map === null);
    setHidden(panelsBox, map === null);
    // the stage has the shape of the whole territory: a zoomed view is then letterboxed in it, not stretched
    const shape = map === null ? "" : `${map.cols} / ${map.rows}`;
    // zoomed (one to 36 cells): the individuals take the whole width of the block and the second map goes. The
    // addition (U13) keeps this same block: its cell is zoomed here, so the layout does not change with the mode.
    const focused = b !== null && zoomLevel(countOf(b)) !== "map";
    stage.style.aspectRatio = focused ? "16 / 11" : shape;
    waterStage.style.aspectRatio = shape;
    setHidden(waterStage, focused);
    mapsRow.toggleAttribute("data-focus", focused);
    setHidden(placement, !addFrameShown());
    if (map === null || b === null) {
      placement.toggleAttribute("data-drawn", false);
      paintScale(null, true);
      paintMetric("map");
      return;
    }
    const sW = stage.clientWidth, sH = stage.clientHeight;
    const nc = b.c1 - b.c0 + 1, nr = b.r1 - b.r0 + 1;
    viewCellM = cellSideM(map);
    // one cell: its frame is the window of the cell (the whole cell, or the metric window on it, drawn at its real size);
    // more cells: the fit of the view. The metric window is only for one cell: any other view leaves it.
    const oneCell = zoomLevel(countOf(b)) === "cell";
    if (!oneCell) metricWin = null;
    const rect = oneCell
      ? windowFrame(sW, sH, viewCellM, clampWindow(metricWin ?? wholeCell(viewCellM), viewCellM))
      : fitRect(sW, sH, nc, nr);
    densityGeom = { rect, b };
    paintScale(metresPerPx(viewCellM, rect.s), map.cell_m !== undefined);
    paintMetric(oneCell ? "cell" : "cells");
    grid.setAttribute("style", `left:${rect.x}px;top:${rect.y}px;width:${rect.w}px;height:${rect.h}px`);
    // the addition's cell (U13): the frame is that cell where the zoom draws it, and the positions clicked are marked on it
    const framed = addFrameShown();
    if (framed) {
      placementCell.setAttribute("style", `left:${rect.x}px;top:${rect.y}px;width:${rect.w}px;height:${rect.h}px`);
    } else {
      placementCell.removeAttribute("style");
    }
    const level = zoomLevel(countOf(b));
    const dpr = doc.defaultView?.devicePixelRatio || 1;
    const sizeCanvas = (c: HTMLCanvasElement, w: number, h: number): CanvasRenderingContext2D | null => {
      c.width = Math.max(1, Math.round(w * dpr));
      c.height = Math.max(1, Math.round(h * dpr));
      const ctx = c.getContext?.("2d") ?? null;
      ctx?.setTransform(dpr, 0, 0, dpr, 0, 0);
      return ctx;
    };
    const ctx = sizeCanvas(mapCanvas, sW, sH);
    if (ctx !== null) {
      drawDensity(ctx, rect, rect.s, b, map.cells, cellKm2(map), sW, sH);
      const d = lastDetail;
      const same = d !== null && d.rows[0] === b.r0 && d.rows[1] === b.r1 && d.cols[0] === b.c0 && d.cols[1] === b.c1;
      zoomGeom = same && d !== null && level !== "map" ? { rect, b, level, d } : null;
      const note = zoomGeom === null ? null : sampleNote(zoomGeom.d);
      zoomSample.textContent = note ?? "";
      zoomSample.hidden = note === null;
      if (zoomGeom !== null && d !== null) {
        drawDetail(ctx, rect, rect.s, b, d, modality, level, detailView(zoomSelected ?? zoomHover));
        renderDrawn(drawnGeometry(rect, rect.s, b, d, detailView(zoomSelected ?? zoomHover), level), rect.s / viewCellM);
      } else {
        renderDrawn([], rect.s / viewCellM);
      }
      if (framed) {
        // the positions clicked so far, as marks on the cell (a click inside the cell is the position of the mark)
        ctx.fillStyle = SCENE.white;
        for (const [fx, fy] of addPositions) ctx.fillRect(rect.x + fx * rect.w - 3, rect.y + fy * rect.h - 3, 6, 6);
      }
      drawCaption(ctx, "adults per km²", sW, sH);
    }
    // drawn: the zoom of that cell (its individuals are the page's detail of the view, not the canvas's)
    const detail = lastDetail;
    const drawn = detail !== null && detail.rows[0] === b.r0 && detail.rows[1] === b.r1
      && detail.cols[0] === b.c0 && detail.cols[1] === b.c1;
    placement.toggleAttribute("data-drawn", framed && drawn);
    const wctx = sizeCanvas(waterCanvas, sW, sH);
    if (wctx !== null) {
      if (modality === "transmission") drawHumans(wctx, rect, rect.s, b, lastLayers, sW, sH);
      else drawWater(wctx, rect, rect.s, b, lastLayers, sW, sH);
      drawCaption(wctx, modality === "transmission" ? "human infection (red), exposed (yellow)" : "share of wet pools", sW, sH);
    }
    setHidden(zoomPanel, zoomGeom === null);
    if (zoomGeom === null) zoomTip.hidden = true;
    paintPanels();
  }

  /** The drawn geometry as a list (contract, "Geometria del dibujo"): one li per element, at most DRAWN_LIST_MAX of the
   * mosquitoes and the people (the pools and the swarm sites are all listed). `ppm` is the px per metre of the view. */
  const DRAWN_LIST_MAX = 400;
  function renderDrawn(items: readonly DrawnItem[], ppm: number): void {
    const fmt = (v: number): string => v.toFixed(3);
    const listed: Element[] = [];
    let crowd = 0;
    for (const it of items) {
      if ((it.kind === "mosquito" || it.kind === "person") && crowd++ >= DRAWN_LIST_MAX) continue;
      const attrs: Record<string, string> = { "data-kind": it.kind, "data-id": String(it.id), "data-x-m": fmt(it.xM), "data-y-m": fmt(it.yM) };
      if (it.rM !== undefined) attrs["data-r-m"] = fmt(it.rM);
      if (it.captureM !== undefined) attrs["data-capture-m"] = fmt(it.captureM);
      if (it.areaM2 !== undefined) attrs["data-area-m2"] = String(it.areaM2);
      if (it.swarm !== undefined) attrs["data-swarm-id"] = String(it.swarm);
      if (it.illustrative) attrs["data-illustrative"] = "true";
      if (it.state !== undefined) attrs["data-state"] = it.state;
      if (it.occupancy !== undefined) attrs["data-occupancy"] = String(it.occupancy);
      listed.push(el(doc, "li", attrs));
    }
    drawnList.replaceChildren(...listed);
    drawnList.setAttribute("data-ppm", ppm.toFixed(3));
    drawnList.setAttribute("data-total", String(items.length));
    drawnList.toggleAttribute("data-truncated", crowd > DRAWN_LIST_MAX);
  }

  /** The panels strip (the series of the run, and the day under the pointer). */
  function paintPanels(): void {
    const pw = panelsBox.clientWidth || stage.clientWidth;
    const pctx = panelsCanvas.getContext?.("2d") ?? null;
    if (pctx === null) return;
    const dpr = doc.defaultView?.devicePixelRatio || 1;
    panelsCanvas.width = Math.max(1, Math.round(pw * dpr));
    panelsCanvas.height = Math.max(1, Math.round(PANELS_HEIGHT * dpr));
    pctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    drawPanels(pctx, pw, PANELS_HEIGHT, current.history, modality, panelHover);
  }

  /** A caption in the bottom-left corner of a map (the top-left corner is the first cell's coordinates): what its colours are. */
  function drawCaption(ctx: CanvasRenderingContext2D, text: string, w: number, h: number): void {
    ctx.save();
    ctx.font = "12px system-ui, sans-serif";
    const tw = ctx.measureText(text).width;
    ctx.fillStyle = alpha(SCENE.bg, 0.78);
    ctx.fillRect(6, h - 26, Math.min(w - 12, tw + 12), 20);
    ctx.fillStyle = SCENE.text;
    ctx.fillText(text, 12, h - 11);
    ctx.restore();
  }

  /** The view buttons: the transmission view only when the run has transmission (contract section 4: not offered =
   * disabled and no data-offered). */
  function renderModality(): void {
    const offered = current.options["enable_transmission"] === true || current.summary?.transmission != null;
    if (!offered && modality === "transmission") modality = "base";
    const shown = lastMap !== null;
    for (const [btn, mode, isOffered] of [[baseViewBtn, "base", shown], [transViewBtn, "transmission", shown && offered]] as const) {
      btn.disabled = !isOffered;
      btn.toggleAttribute("data-offered", isOffered);
      btn.setAttribute("aria-pressed", String(modality === mode));
    }
  }

  /** Bar length on a log scale: 0 = empty bar, the largest value = full bar (the page's "data-log" encoding). */
  const logBar = (value: number, max: number): string => {
    const t = max <= 0 || value <= 0 ? 0 : Math.log1p(value) / Math.log1p(max);
    return `${Math.round(100 * t)}%`;
  };

  /**
   * A series block: a heading, the notice "no days yet" when there is no completed day, or the chart and, folded
   * under "Daily values", one item per day (the list the scenarios read; its bars are on a log scale).
   */
  function seriesBlock(name: string, title: string, items: { day: number; attrs: Record<string, number>; text: string; bar?: number }[],
    chart: HTMLElement | null = null, extra: HTMLElement[] = []): HTMLElement {
    const block = el(doc, "div", { "aria-label": `${name} series`, class: "series-block" });
    block.append(el(doc, "h4", {}, title));
    if (items.length === 0) {
      block.append(el(doc, "p", { "data-no-days": "true" }, "no days yet"), ...extra);
      return block;
    }
    if (chart !== null) block.append(chart);
    block.append(...extra);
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
    const folded = el(doc, "details", { class: "series-data" });
    folded.append(el(doc, "summary", {}, "Daily values"), list);
    block.append(folded);
    return block;
  }

  /** One line of a chart: its name, its values (one per day, null = no value) and the mapping of the values to [0, 1]. */
  interface ChartLine { name: string; values: (number | null)[]; toUnit: (v: number) => number; max: number }

  /**
   * A simple SVG line chart (aria-hidden: the daily values are in the list next to it). Each line has its colour
   * (--s1..--s4 of the stylesheet) and a legend entry with its largest value; `caption` says the axis.
   */
  function lineChart(lines: ChartLine[], caption: string, axisMax?: number): HTMLElement {
    const W = 640;
    const H = 220;
    const svg = doc.createElementNS(SVG_NS, "svg") as unknown as SVGSVGElement;
    svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
    svg.setAttribute("aria-hidden", "true");
    svg.setAttribute("class", "chart");
    svg.setAttribute("focusable", "false");
    const base = doc.createElementNS(SVG_NS, "line");
    for (const [k, v] of Object.entries({ x1: 0, y1: H - 1, x2: W, y2: H - 1, class: "axis" })) base.setAttribute(k, String(v));
    svg.append(base);
    lines.forEach((line) => {
      for (const run of lineRuns(line.values, line.toUnit, W, H)) {
        if (run.length === 1) {
          const dot = doc.createElementNS(SVG_NS, "circle");
          dot.setAttribute("cx", String(run[0]?.x ?? 0));
          dot.setAttribute("cy", String(run[0]?.y ?? 0));
          dot.setAttribute("r", "3");
          dot.setAttribute("style", `fill:var(--ser-${seriesKey(line.name)})`);
          svg.append(dot);
          continue;
        }
        const poly = doc.createElementNS(SVG_NS, "polyline");
        poly.setAttribute("points", run.map((p) => `${p.x},${p.y}`).join(" "));
        poly.setAttribute("class", "line");
        const dash = SERIES_DASH[seriesKey(line.name)];   // a second mark besides the colour: dashes for some series
        poly.setAttribute("style", `stroke:var(--ser-${seriesKey(line.name)});` + (dash ? `stroke-dasharray:${dash}` : ""));
        svg.append(poly);
      }
    });
    // the axis marks of a shared axis (N4): zero at the foot, the largest value at the top of the scale
    if (axisMax !== undefined) {
      const mark = (text: string, y: number): void => {
        const t = doc.createElementNS(SVG_NS, "text");
        t.setAttribute("x", "6");
        t.setAttribute("y", String(y));
        t.setAttribute("class", "axis-mark");
        t.textContent = text;
        svg.append(t);
      };
      mark(`max ${round1(axisMax)}`, 20);
      mark("0", H - 6);
    }
    const key = el(doc, "ul", { class: "chart-key" });
    key.append(...lines.map((line) => keyItem(line)));
    const figure = el(doc, "figure", { class: "chart-figure" });
    figure.append(svg, key, el(doc, "figcaption", { class: "chart-caption" }, caption));
    return figure;
  }

  function keyItem(line: ChartLine): HTMLElement {
    const item = el(doc, "li", {});
    item.append(el(doc, "span", { class: "swatch", style: `background:var(--ser-${seriesKey(line.name)})` }),
      ` ${line.name}: max ${round1(line.max)}`);
    return item;
  }

  /** Per-line chart: each line on its own axis of the given kind. */
  const chartOf = (lines: { name: string; values: (number | null)[]; kind: AxisKind }[], caption: string): HTMLElement =>
    lineChart(lines.map((l) => ({
      name: l.name, values: l.values, toUnit: axisOf(l.values, l.kind),
      max: l.values.reduce<number>((m, v) => (v === null ? m : Math.max(m, v)), 0),
    })), caption);

  /** Lines on one shared axis from zero to the largest value of all of them (the bites on people and on animals). */
  const sharedZeroChart = (lines: { name: string; values: (number | null)[] }[], caption: string): HTMLElement => {
    const all = lines.flatMap((l) => l.values);
    const toUnit = axisOf(all, "zero");
    const max = all.reduce<number>((m, v) => (v === null ? m : Math.max(m, v)), 0);
    return lineChart(lines.map((l) => ({
      name: l.name, values: l.values, toUnit,
      max: l.values.reduce<number>((m, v) => (v === null ? m : Math.max(m, v)), 0),
    })), caption, max);
  };

  /**
   * Lines on one shared log axis, from 0 to the largest value of all of them (N4): the marks show that axis. Each
   * line's own largest value is still in its key.
   */
  const sharedLogChart = (lines: { name: string; values: (number | null)[] }[], caption: string): HTMLElement => {
    const all = lines.flatMap((l) => l.values);
    const toUnit = axisOf(all, "log");
    const max = all.reduce<number>((m, v) => (v === null ? m : Math.max(m, v)), 0);
    return lineChart(lines.map((l) => ({
      name: l.name, values: l.values, toUnit,
      max: l.values.reduce<number>((m, v) => (v === null ? m : Math.max(m, v)), 0),
    })), caption, max);
  };

  /** The population, weather and (with transmission) SEIR, bites and infectious-vector series, one point per day. */
  function renderSeries(history: Summary[], now: Summary | undefined): void {
    const population = history.map((h) => ({
      day: h.day,
      attrs: { "data-adults": h.females + h.males, "data-eggs": h.eggs, "data-larvae": h.larvae, "data-pupae": h.pupae },
      text: `day ${h.day}: adults ${h.females + h.males}, eggs ${h.eggs}, larvae ${h.larvae}, pupae ${h.pupae}`,
      bar: h.females + h.males,
    }));
    // adults and immatures in two charts (N4): their counts differ by orders of magnitude, so they do not share a band
    let popChart: HTMLElement | null = null;
    if (population.length > 0) {
      popChart = el(doc, "div", { class: "chart-pair" });
      popChart.append(
        sharedLogChart([{ name: "adults", values: history.map((h) => h.females + h.males) }],
          "Adults per day, log scale, from 0 to the largest day."),
        sharedLogChart([
          { name: "eggs", values: history.map((h) => h.eggs) },
          { name: "larvae", values: history.map((h) => h.larvae) },
          { name: "pupae", values: history.map((h) => h.pupae) },
        ], "Immatures per day (eggs, larvae, pupae), log scale on one axis from 0 to the largest count."),
      );
    }
    const scale = el(doc, "div", { "aria-label": "population scale", "data-log": "true", class: "scale-note" },
      "adults per day, log scale");
    const blocks: HTMLElement[] = [seriesBlock("population", "Population", population, popChart, [scale])];

    const weatherDays = history.slice(-90);
    const weather = weatherDays.map((h) => {
      const attrs: Record<string, number> = {};
      if (h.rain_mm !== null) attrs["data-rain"] = h.rain_mm;
      if (h.temperature_c !== null) attrs["data-temperature"] = h.temperature_c;
      if (h.moisture_z !== null) attrs["data-moisture"] = h.moisture_z;
      const rain = h.rain_mm === null ? "n/a" : `${h.rain_mm} mm`;
      const temp = h.temperature_c === null ? "n/a" : `${h.temperature_c} C`;
      const moist = h.moisture_z === null ? "n/a" : String(h.moisture_z);
      return { day: h.day, attrs, text: `day ${h.day}: rain ${rain}, temperature ${temp}, moisture z ${moist}` };
    });
    const weatherChart = weatherDays.length === 0 ? null : chartOf([
      { name: "rain mm", values: weatherDays.map((h) => h.rain_mm), kind: "zero" },
      { name: "temperature C", values: weatherDays.map((h) => h.temperature_c), kind: "range" },
      { name: "moisture z", values: weatherDays.map((h) => h.moisture_z), kind: "zero" },
    ], "Last 90 days. Rain and moisture from zero; temperature over its own range.");
    blocks.push(seriesBlock("weather", "Weather, last 90 days", weather, weatherChart));

    if (now !== undefined && now.transmission !== null) {
      // only the days that carry transmission (the run was launched with it)
      const days = history.flatMap((h) => (h.transmission === null ? [] : [{ h, t: h.transmission }]));
      const seirChart = days.length === 0 ? null : chartOf([
        { name: "S", values: days.map(({ t }) => t.human_s), kind: "zero" },
        { name: "E", values: days.map(({ t }) => t.human_e), kind: "zero" },
        { name: "I", values: days.map(({ t }) => t.human_i), kind: "zero" },
        { name: "R", values: days.map(({ t }) => t.human_r), kind: "zero" },
      ], "Humans by state; each line from zero to its own largest count.");
      blocks.push(seriesBlock("SEIR", "SEIR (humans)", days.map(({ h, t }) => ({
        day: h.day, attrs: { "data-s": t.human_s, "data-e": t.human_e, "data-i": t.human_i, "data-r": t.human_r },
        text: `day ${h.day}: S ${t.human_s}, E ${t.human_e}, I ${t.human_i}, R ${t.human_r}`,
      })), seirChart));
      // the bites split by host, when every day carries the split (a recording from before it has the total only)
      const split = days.every(({ t }) => t.bites_human !== undefined && t.bites_animal !== undefined);
      const biteChart = days.length === 0 ? null : split
        ? sharedZeroChart([
          { name: "human bites", values: days.map(({ t }) => t.bites_human ?? null) },
          { name: "animal bites", values: days.map(({ t }) => t.bites_animal ?? null) },
        ], "Bites per day on people and on animals, on one axis from zero to the largest day.")
        : chartOf([{ name: "bites", values: days.map(({ t }) => t.bites), kind: "zero" }],
          "Bites per day, from zero to the largest day.");
      const biteItem = ({ h, t }: { h: Summary; t: Transmission }): { day: number; attrs: Record<string, number>; text: string; bar: number } => {
        if (!split) return { day: h.day, attrs: { "data-bites": t.bites }, text: `day ${h.day}: bites ${t.bites}`, bar: t.bites };
        const people = t.bites_human ?? 0, animals = t.bites_animal ?? 0;
        return {
          day: h.day, attrs: { "data-bites": t.bites, "data-bites-human": people, "data-bites-animal": animals },
          text: `day ${h.day}: bites ${t.bites} (people ${people}, animals ${animals})`, bar: t.bites,
        };
      };
      blocks.push(seriesBlock("bites per day", "Bites per day", days.map(biteItem), biteChart));
      const vecChart = days.length === 0 ? null : chartOf([
        { name: "infectious vectors", values: days.map(({ t }) => t.vector_i), kind: "zero" },
      ], "Infectious female mosquitoes, from zero to the largest day.");
      blocks.push(seriesBlock("infectious vectors", "Infectious vectors (total)", days.map(({ h, t }) => ({
        day: h.day, attrs: { "data-infectious-vectors": t.vector_i }, text: `day ${h.day}: infectious vectors ${t.vector_i}`,
      })), vecChart));
    }
    seriesBox.replaceChildren(...blocks);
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
    // the controls of the filter keep the focus across the update (the page rebuilds the list on each update)
    const focused = doc.activeElement === indivSearch ? indivSearch : doc.activeElement === indivKind ? indivKind : null;
    const section = el(doc, "section", { "aria-label": "individuals", "data-row": row, "data-col": col });
    section.append(el(doc, "h3", {}, `Individuals in cell (${row}, ${col})`));
    // the replay may hold only a sample of the cell (or none): it says so, it never shows a smaller list in silence
    if (data.note !== undefined) section.append(el(doc, "p", { class: "sample-note", "aria-label": "sample note" }, data.note));
    section.append(indivTools);
    if (data.mosquitoes.length === 0 && !(data.note ?? "").startsWith("This recording holds no individuals")) {
      section.append(el(doc, "p", { "data-no-mosquitoes": true }, "There are no mosquitoes in this cell."));
    }
    const mosquitoList = el(doc, "ul", { "aria-label": "mosquitoes" });
    for (const m of data.mosquitoes) mosquitoList.append(mosquitoItem(m));
    const personList = el(doc, "ul", { "aria-label": "people" });
    for (const p of data.people) personList.append(personItem(p));
    const poolList = el(doc, "ul", { "aria-label": "pools" });
    for (const p of data.pools) {
      const item = el(doc, "li", {
        "data-kind": "pool", "data-id": p.id, "data-habitat": p.habitat, "data-wet": String(p.wet), "data-eggs": p.eggs,
        "data-larvae": p.larvae, "data-pupae": p.pupae, "data-search": `pool ${p.id} ${p.habitat} ${p.wet ? "wet" : "dry"}`,
      }, `pool ${p.id}: ${p.habitat}`);
      appendRemove(item, "pool", p.id);
      if (editable(current.state)) item.append(poolEditors(doc, p, entityHooks));
      poolList.append(item);
    }
    // U9: one collapsible group per kind, open at first: the lists are the same, the groups only fold and filter
    section.append(
      listGroup("Mosquitoes", "mosquito", mosquitoList, data.mosquitoes.length),
      listGroup("People", "person", personList, data.people.length),
      listGroup("Pools", "pool", poolList, data.pools.length),
    );
    if (data.pools.length === 0) section.append(el(doc, "p", { class: "empty" }, "No pools in this cell"));
    const picked = selected?.kind !== "mosquito" ? undefined : data.mosquitoes.find((m) => m.id === selected?.id);
    if (picked !== undefined) section.append(mosquitoDetail(picked));
    if (selected !== null) {
      for (const li of section.querySelectorAll<HTMLElement>("li[data-kind]")) {
        if (li.getAttribute("data-kind") === selected.kind && li.getAttribute("data-id") === String(selected.id)) {
          li.setAttribute("data-selected", "true");
        }
      }
    }
    individualsSlot.replaceChildren(section);
    applyIndividualFilter(section);
    focused?.focus();
  }

  /** A kind of individual in the cell: a collapsible group (open at first) with its count, as the filter narrows it. */
  function listGroup(title: string, kind: string, list: HTMLElement, total: number): HTMLElement {
    const count = el(doc, "span", { class: "count" }, String(total));
    const summary = el(doc, "summary", {}, `${title} `);
    summary.append(count);
    const group = el(doc, "details", { "data-group": kind, open: true });
    group.append(summary, list);
    return group;
  }

  /** Narrows the lists in `root` to the kind chosen and to the words typed: every word must be in the entry (its
   * `data-search`). The counts of the groups say how many are shown of how many. */
  function applyIndividualFilter(root: ParentNode): void {
    const words = indivSearch.value.trim().toLowerCase().split(/\s+/).filter((w) => w !== "");
    const kindChoice = indivKind.value || "all";
    for (const group of root.querySelectorAll<HTMLElement>("details[data-group]")) {
      const kind = group.getAttribute("data-group") ?? "";
      const items = [...group.querySelectorAll<HTMLElement>("li[data-kind]")];
      let shown = 0;
      for (const li of items) {
        const text = (li.getAttribute("data-search") ?? "").toLowerCase();
        const match = words.every((w) => text.includes(w));
        setHidden(li, !match);
        if (match) shown += 1;
      }
      setHidden(group, kindChoice !== "all" && kindChoice !== kind);
      const count = group.querySelector("span.count");
      if (count !== null) count.textContent = words.length === 0 ? String(items.length) : `${shown} of ${items.length}`;
    }
  }
  indivKind.addEventListener("change", () => applyIndividualFilter(individualsSlot));
  indivSearch.addEventListener("input", () => applyIndividualFilter(individualsSlot));

  function mosquitoItem(m: MosquitoEntry): HTMLElement {
    const item = el(doc, "li", {
      "data-kind": "mosquito", "data-id": m.id, "data-sex": m.sex, "data-age": m.age,
      "data-gonotrophic-state": m.gonotrophic_state, "data-infection-state": m.infection_state,
      "data-search": `mosquito ${m.id} ${m.sex} ${m.age} days ${m.gonotrophic_state.replace(/_/g, " ")} ${m.infection_state}`,
    });
    const open = el(doc, "button", { type: "button", "aria-label": "open", "data-kind": "mosquito", "data-id": m.id },
      `mosquito ${m.id}: ${m.sex}, ${m.age} days`);
    open.addEventListener("click", () => {
      clearError();
      selected = { kind: "mosquito", id: m.id };
      renderIndividuals();
    });
    item.append(open);
    appendRemove(item, "mosquito", m.id);
    return item;
  }

  /** A person: `state` select (changing it edits the person) and the remove button (L40: removed for good). */
  function personItem(p: PersonEntry): HTMLElement {
    // with the state select beside it the state is shown once, by the select (N7); without it, the text gives the state
    const item = el(doc, "li", { "data-kind": "person", "data-id": p.id, "data-state": p.state, "data-search": `person ${p.id} ${p.state}` },
      editable(current.state) ? `person ${p.id}` : `person ${p.id}: ${p.state}`);
    if (editable(current.state)) {
      const select = el(doc, "select", { "aria-label": "state", "data-kind": "person", "data-id": p.id });
      // the listed state is the selected option (an attribute: the page and the DOM tests agree on it)
      select.append(...PERSON_STATES.map((s) => el(doc, "option", { value: s, selected: s === p.state }, s)));
      select.addEventListener("change", () => {
        track(individualCommand(() => backend.editIndividual("person", p.id, { state: select.value })));
      });
      item.append(select);
    }
    appendRemove(item, "person", p.id);
    if (editable(current.state)) item.append(personMoveEditor(doc, p, entityHooks));
    return item;
  }

  /** The remove button of a listed individual, in idle and paused only (the edit tools' state, A4). */
  function appendRemove(item: HTMLElement, kind: string, id: number): void {
    if (!editable(current.state)) return;
    const button = el(doc, "button", { type: "button", "aria-label": "remove", "data-kind": kind, "data-id": id }, `remove ${kind} ${id}`);
    button.addEventListener("click", () => track(individualCommand(() => backend.removeIndividual(kind, id))));
    item.append(button);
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
    if (editable(current.state)) section.append(mosquitoEditors(doc, m, entityHooks));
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
    paintMaps();
  }

  // the view of the maps: the two buttons of the view toggle, and a repaint when the stage changes its size
  baseViewBtn.addEventListener("click", () => {
    modality = "base";
    renderModality();
    paintMaps();
  });
  transViewBtn.addEventListener("click", () => {
    modality = "transmission";
    renderModality();
    paintMaps();
  });
  if (typeof ResizeObserver !== "undefined") new ResizeObserver(() => paintMaps()).observe(stage);
  // the day under the pointer on the panels: a guide and the exact values of that day
  panelsCanvas.addEventListener("pointermove", (ev) => {
    const box = panelsBox.getBoundingClientRect();
    const tip = panelTip(ev.clientX - box.left);
    if (tip === null) { panelHover = null; panelTipEl.hidden = true; paintPanels(); return; }
    panelHover = tip.index;
    paintPanels();
    panelTipEl.replaceChildren(...tip.lines.map((l) => el(doc, "div", {}, l)));
    panelTipEl.hidden = false;
    panelTipEl.style.left = `${Math.min(ev.clientX - box.left + 12, box.width - 170)}px`;
    panelTipEl.style.top = "6px";
  });
  panelsCanvas.addEventListener("pointerleave", () => {
    panelHover = null;
    panelTipEl.hidden = true;
    paintPanels();
  });
  stage.append(zoomTip);
  wholeMapBtn.addEventListener("click", () => zoomWhole());
  // --- the map's pointer: the wheel zooms around the pointer (zoomStep), and a drag pans the cells or the metric window.
  // A press that does not move past the threshold is a click (the cell's, U1): nothing moves below it.
  const cellAtPoint = (px: number, py: number): [number, number] | null => {
    const g = densityGeom;
    if (g === null) return null;
    const c = g.b.c0 + Math.floor((px - g.rect.x) / g.rect.s);
    const r = g.b.r0 + Math.floor((py - g.rect.y) / g.rect.s);
    return [Math.min(g.b.r1, Math.max(g.b.r0, r)), Math.min(g.b.c1, Math.max(g.b.c0, c))];
  };
  const stagePoint = (ev: { clientX: number; clientY: number }): [number, number] => {
    const box = stage.getBoundingClientRect();
    return [ev.clientX - box.left, ev.clientY - box.top];
  };
  /** The visible square of the one-cell frame (windowFrame): the stage's shorter side, centred. */
  const squareOf = (): { x0: number; y0: number; box: number } => {
    const sW = stage.clientWidth, sH = stage.clientHeight;
    const box = Math.min(sW, sH);
    return { x0: (sW - box) / 2, y0: (sH - box) / 2, box };
  };
  /** The cell under a point of the stage, and the point's place across and down the visible square (the whole cell, or
   * the metric window), for the wheel. Without a square (no layout), the middle of it. */
  const pointInView = (px: number, py: number): { cell: [number, number]; u: number; v: number } => {
    const cell = cellAtPoint(px, py) ?? keyPivot();
    const sq = squareOf();
    const u = sq.box > 0 ? (px - sq.x0) / sq.box : 0.5;
    const v = sq.box > 0 ? (py - sq.y0) / sq.box : 0.5;
    return { cell, u, v };
  };
  stage.addEventListener("pointerdown", (ev) => {
    if (ev.button !== 0 || ev.shiftKey || view === null || lastMap === null || densityGeom === null) return;
    suppressClick = false;   // a click after an earlier drag is this press's, not the drag's
    // what a drag does: moves the metric window of the one cell, or the cells of a range (not in add mode, which holds one
    // cell); a whole cell has nothing to move
    const { rows, cols } = view.bounds();
    const mode: "cells" | "window" | null = metricWin !== null ? "window"
      : oneCellHeld() ? null
      : addCell === null ? "cells" : null;
    if (mode === null) return;
    const [px, py] = stagePoint(ev);
    const sq = squareOf();
    drag = { mode, x0: px, y0: py, moved: false, rows, cols, win: metricWin, cellPx: densityGeom.rect.s,
      ppm: metricWin !== null && sq.box > 0 ? sq.box / metricWin.side : 0 };
  });
  stage.addEventListener("pointermove", (ev) => {
    if (drag === null) return;
    const [px, py] = stagePoint(ev);
    if (!drag.moved && Math.hypot(px - drag.x0, py - drag.y0) < 6) return;
    if (!drag.moved) {
      drag.moved = true;
      stage.setPointerCapture?.(ev.pointerId);
      zoomTip.hidden = true;
    }
    const dx = px - drag.x0, dy = py - drag.y0;
    if (drag.mode === "window") {
      const w = drag.win;
      if (w !== null && drag.ppm > 0) metricSet(windowMoveTo(w, viewCellM, w.left - dx / drag.ppm, w.top - dy / drag.ppm));
      return;
    }
    if (view === null || drag.cellPx <= 0) return;
    // the cells follow the pointer by whole cells: the view moves the other way, from the view the press began with
    const nr = rangePan(drag.rows, view.rows, -Math.round(dy / drag.cellPx));
    const nc = rangePan(drag.cols, view.cols, -Math.round(dx / drag.cellPx));
    const { rows, cols } = view.bounds();
    if (sameRange(nr, rows) && sameRange(nc, cols)) return;
    zoomTo(nr, nc);
  });
  /** The click that ends a drag is not a click on the map: it is taken here once (on the stage, or on the grid's cells, whichever
   * of the two sees it first), so that no cell menu opens and no individual is chosen. */
  const dragClick = (ev: Event): boolean => {
    if (!suppressClick) return false;
    suppressClick = false;
    ev.stopPropagation();
    ev.preventDefault();
    return true;
  };
  const endDrag = (): void => {
    if (drag === null) return;
    const moved = drag.moved;
    drag = null;
    if (moved) suppressClick = true;   // the click that ends a drag is not a cell's click (the next press clears it)
  };
  stage.addEventListener("pointerup", endDrag);
  stage.addEventListener("pointercancel", () => { drag = null; });
  stage.addEventListener("click", (ev) => { dragClick(ev); }, { capture: true });
  stage.addEventListener("dblclick", () => zoomWhole());
  // the wheel zooms around the pointer, one step per notch (a trackpad's small moves add up to a step)
  stage.addEventListener("wheel", (ev) => {
    if (view === null || lastMap === null || ev.deltaY === 0) return;
    ev.preventDefault();
    const dy = ev.deltaMode === 1 ? ev.deltaY * 16 : ev.deltaMode === 2 ? ev.deltaY * 400 : ev.deltaY;
    wheelAcc += dy;
    if (Math.abs(wheelAcc) < WHEEL_STEP_PX) return;
    const zoomIn = wheelAcc < 0;
    wheelAcc = 0;
    const [px, py] = stagePoint(ev);
    const at = pointInView(px, py);
    zoomStep(zoomIn, at.cell, at.u, at.v);
  }, { passive: false });
  // the keys of the map: on the document, so that they reach it when the focus is on the page and not in the map
  doc.addEventListener("keydown", (ev) => {
    if (handleZoomKey(ev)) {
      ev.preventDefault();
      ev.stopPropagation();
    }
  }, true);
  // the individual under the pointer: a tooltip, and a click selects it (its interactions are then drawn strong)
  const hitAt = (ev: PointerEvent): Hit | null => {
    const g = zoomGeom;
    if (g === null) return null;
    const box = stage.getBoundingClientRect();
    return hitDetail(g.rect, g.rect.s, g.b, g.d, g.level, detailView(null), ev.clientX - box.left, ev.clientY - box.top);
  };
  stage.addEventListener("pointermove", (ev) => {
    const hit = hitAt(ev);
    const next = hit?.key ?? null;
    if (next !== zoomHover) { zoomHover = next; paintMaps(); }
    if (hit === null || hit.lines.length === 0) { zoomTip.hidden = true; return; }
    const box = stage.getBoundingClientRect();
    zoomTip.replaceChildren(...hit.lines.map((l) => el(doc, "div", {}, l)));
    zoomTip.hidden = false;
    const left = Math.min(ev.clientX - box.left + 12, box.width - 230);
    zoomTip.style.left = `${Math.max(4, left)}px`;
    zoomTip.style.top = `${Math.max(4, ev.clientY - box.top + 12)}px`;
  });
  stage.addEventListener("pointerleave", () => {
    zoomHover = null;
    zoomTip.hidden = true;
    paintMaps();
  });
  // shift+click keeps an individual selected (captured before the cell, so the cell menu does not open for it); a plain
  // click is the cell's, as in the contract (U1)
  stage.addEventListener("click", (ev) => {
    if (!ev.shiftKey) return;
    const hit = hitAt(ev as PointerEvent);
    if (hit === null || hit.key === null) return;
    ev.stopPropagation();
    ev.preventDefault();
    zoomSelected = hit.key === zoomSelected ? null : hit.key;
    paintMaps();
  }, { capture: true });
  // U10: a plain click on an individual drawn in the zoom chooses it (its detail, its list entry, its edit controls); a
  // click on an empty spot is still the cell's (U1), and so is any click in add mode (the cell is chosen there)
  stage.addEventListener("click", (ev) => {
    if (ev.shiftKey || ev.defaultPrevented || addOpen) return;
    const hit = hitAt(ev as PointerEvent);
    if (hit === null || hit.key === null) return;
    const [tag, rawId] = hit.key.split(":");
    const kind = tag === "m" ? "mosquito" : tag === "h" ? "person" : tag === "p" ? "pool" : null;
    if (kind === null) return;
    ev.stopPropagation();
    ev.preventDefault();
    closeMenu(false);
    selectIndividual(kind, Number(rawId));
  }, { capture: true });
  /** Chooses one individual of the cell in view (U10): the list shows it (the filter is cleared so it is listed), a
   * mosquito's detail opens, and the zoom draws it strong. The same choice is the open button's, by its own list. */
  function selectIndividual(kind: "mosquito" | "person" | "pool", id: number): void {
    clearError();
    indivSearch.value = "";
    for (const o of indivKind.querySelectorAll<HTMLOptionElement>("option")) o.selected = o.getAttribute("value") === "all";
    selected = { kind, id };
    zoomSelected = `${kind === "mosquito" ? "m" : kind === "person" ? "h" : "p"}:${id}`;
    renderIndividuals();
    paintMaps();
    individualsSlot.querySelector<HTMLElement>(`li[data-kind="${kind}"][data-id="${id}"]`)?.scrollIntoView?.({ block: "nearest" });
  }
  root.addEventListener("keydown", (ev) => {
    const target = ev.target as HTMLElement | null;
    // Shift+Enter on two cells: the range between them is the new view (the cells keep their menu on a plain Enter)
    if (ev.key === "Enter" && ev.shiftKey && target?.getAttribute("role") === "gridcell") {
      ev.preventDefault();
      ev.stopPropagation();
      const cell: [number, number] = [Number(target.getAttribute("data-row")), Number(target.getAttribute("data-col"))];
      if (keyAnchor === null) {
        keyAnchor = cell;
        zoomMessage(`range starts at row ${cell[0]}, column ${cell[1]}: Shift+Enter on the other corner`);
      } else {
        const a = keyAnchor;
        keyAnchor = null;
        const [r0, r1] = [Math.min(a[0], cell[0]), Math.max(a[0], cell[0])];
        const [c0, c1] = [Math.min(a[1], cell[1]), Math.max(a[1], cell[1])];
        zoomTo([r0, r1], [c0, c1]);
        zoomMessage(zoomNote([r0, r1], [c0, c1]));
      }
      return;
    }
    if (ev.key !== "Escape") return;
    if (metricWin !== null) { metricSet(null); return; }   // Escape leaves the metric zoom first, back to the cell
    if (keyAnchor !== null) { keyAnchor = null; zoomMessage(null); return; }
    if (zoomSelected !== null) {
      zoomSelected = null;
      if (selected !== null) { selected = null; renderIndividuals(); }
      paintMaps();
      return;
    }
    if (menu === null) zoomWhole();
  }, { capture: true });

  function zoomTo(rows: [number, number], cols: [number, number]): void {
    if (view === null) {
      pendingZoom = [rows, cols];
      return;
    }
    closeMenu(false);
    clearError();
    metricWin = null;   // a new zoom is a new view: the metric window of the old one does not carry over
    view.zoomOn(rows, cols);
    renderView();
    track(applyView());
  }

  /**
   * The launch fields that are refused, each with its message beside it (the inline text of its field, aria-invalid on
   * it). `marks` maps a field's label to its message; a field not in it is unmarked.
   */
  function markFields(marks: ReadonlyMap<string, string>): void {
    for (const [key, input] of inputs) {
      const reason = marks.get(FIELDS.find((x) => x.key === key)?.label ?? "");
      if (reason !== undefined) input.setAttribute("aria-invalid", "true");
      else input.removeAttribute("aria-invalid");
      const inline = fieldErrors.get(key);
      if (inline !== undefined) {
        inline.textContent = reason ?? "";
        setHidden(inline, reason === undefined);
      }
    }
  }

  /**
   * The refusals of the launch form (U8): one alert (the first, in the order of the fields), every refused field marked
   * with its own message, and the focus on the first of them (its advanced group opened, so it can be reached).
   */
  function showFormErrors(errors: readonly FormError[]): void {
    const position = (e: FormError): number => FIELDS.findIndex((f) => f.label === e.option);
    const sorted = [...errors].sort((a, b) => position(a) - position(b));
    const first = sorted[0];
    if (first === undefined) return;
    showError(first.reason, first.option);
    const marks = new Map<string, string>();
    for (const e of sorted) if (!marks.has(e.option)) marks.set(e.option, e.reason);
    markFields(marks);
    const field = FIELDS.find((f) => f.label === first.option);
    if (field?.advanced === true) advancedBox.setAttribute("open", "");
    if (field !== undefined) inputs.get(field.key)?.focus();
  }

  /**
   * Shows a refusal: the one alert (role=alert, with its reason and option), the field of the option marked and
   * the message beside it. `beside` names the control to mark when it is not the option's own (edit forms, U4).
   */
  function showError(reason: string, option?: string, beside: string | undefined = option): void {
    const label = optionLabel(option);
    const besideLabel = optionLabel(beside);
    // a reason that names its option already ("days must be ...") is shown as it is
    const text = label === undefined || reason.startsWith(`${label} `) ? reason : `${label}: ${reason}`;
    const a = el(doc, "div", { role: "alert", "data-reason": reason, "data-option": label }, text);
    alertSlot.replaceChildren(a);
    addAlertSlot.replaceChildren(); // one alert at a time
    markFields(new Map<string, string>(label === undefined ? [] : [[label, reason]]));
    for (const group of sideErrors) {
      const matched = besideLabel !== undefined && group.labels.includes(besideLabel);
      group.hint.textContent = matched ? reason : "";
      setHidden(group.hint, !matched);
      for (const c of group.controls) {
        if (matched) c.setAttribute("aria-invalid", "true");
        else c.removeAttribute("aria-invalid");
      }
    }
  }

  /** The note of the last zoom under the map's controls; null clears it. */
  function zoomMessage(text: string | null): void {
    zoomSlot.replaceChildren();
    if (text === null) return;
    zoomSlot.append(el(doc, "p", { class: "zoom-note" }, text));
  }

  /**
   * What a zoom does to the territory, in words, or null when it shows as asked. A range that starts beyond the map
   * holds no cell ("vista vacía"); one that ends beyond it is clipped to the map.
   */
  function zoomNote(rows: [number, number], cols: [number, number]): string | null {
    if (view === null) return null;
    const outRows = rows[0] > view.rows - 1;
    const outCols = cols[0] > view.cols - 1;
    if (outRows || outCols) {
      const parts = [
        ...(outRows ? [`rows ${rows[0]} to ${rows[1]}`] : []),
        ...(outCols ? [`columns ${cols[0]} to ${cols[1]}`] : []),
      ];
      return `empty view: ${parts.join(" and ")} outside the territory (${view.rows} rows, ${view.cols} columns)`;
    }
    const clipped = [
      ...(rows[1] > view.rows - 1 ? [`rows ${rows[0]} to ${view.rows - 1}`] : []),
      ...(cols[1] > view.cols - 1 ? [`columns ${cols[0]} to ${view.cols - 1}`] : []),
    ];
    return clipped.length === 0 ? null : `the range is clipped to the size of the territory: ${clipped.join(" and ")}`;
  }

  function clearError(): void {
    alertSlot.replaceChildren();
    addAlertSlot.replaceChildren();
    for (const group of sideErrors) {
      group.hint.textContent = "";
      setHidden(group.hint, true);
      for (const c of group.controls) c.removeAttribute("aria-invalid");
    }
    for (const input of inputs.values()) input.removeAttribute("aria-invalid");
    for (const inline of fieldErrors.values()) {
      inline.textContent = "";
      inline.setAttribute("hidden", "");
    }
  }

  function renderAll(): void {
    renderStatus();
    renderOptions();
    renderSummary(current.summary);
    renderMap(lastMap, current.day);
    renderSeries(current.history, current.summary);
    renderChanges();
    renderEditing();
    renderIndividuals();
    renderModality();
    paintMaps();
    renderPanels();
  }

  // subscribed at the end of the setup (below): a backend may call the listener at once, the page must be built by then
  let updatesApplied = 0; // how many `sim-update` the page has applied: a reading of the state is checked against it
  const applyUpdate = (u: SimUpdate): void => {
    updatesApplied += 1;
    current = { ...current, state: u.state, day: u.day, days_total: u.days_total, summary: u.summary, history: u.history };
    lastMap = u.map;
    lastIndividuals = u.individuals;
    lastDetail = u.detail ?? null;
    lastLayers = u.layers ?? null;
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
    renderSeries(u.history, u.summary);
    renderEditing();
    renderIndividuals();
    renderModality();
    paintMaps();
    if (viewSyncAfterLaunch && u.state === "idle") {
      viewSyncAfterLaunch = false;
      track(applyView()); // a new simulation starts with the whole territory on the backend: send the view again
    }
    if (u.state === "failed") track(refresh()); // the failed day and reason come with get_state
  };

  /** Reads the state and shows it. A reading is a photograph taken when the backend answered it, and a `sim-update`
   * that arrives while the photograph is on its way is newer than it: putting the photograph over the update would
   * leave the page on an old state for good (a pause shown as "pausing" after the engine published "paused", with
   * nothing published again). So a reading that an update overtook is asked again; if updates keep overtaking it,
   * the update's own fields (state, day, summary, history) stay and only the rest of the reading is taken. */
  async function refresh(): Promise<void> {
    for (let attempt = 0; ; attempt++) {
      const seen = updatesApplied;
      const s = await backend.getState();
      if (seen === updatesApplied) {
        current = { ...s, changes: s.changes ?? [] };
        break;
      }
      if (attempt >= 2) {
        current = {
          ...s, changes: s.changes ?? [],
          state: current.state, day: current.day, days_total: current.days_total, summary: current.summary, history: current.history,
        };
        break;
      }
    }
    renderAll();
  }

  // --- actions ------------------------------------------------------------------------------
  async function onLaunch(): Promise<void> {
    if (readOnly) return;
    clearError();
    const raw: Record<string, string | boolean> = {};
    for (const [key, input] of inputs) raw[key] = input.type === "checkbox" ? input.checked : input.value;
    const checked = checkForm(raw);
    if (checked.errors.length > 0) {
      showFormErrors(checked.errors);
      return;
    }
    viewSyncAfterLaunch = true;
    const reply = await backend.launch(checked.options as LaunchOptions);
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

  // --- edit tools (F5) ---------------------------------------------------------------------
  async function setConstantCommand(path: string, value: number): Promise<void> {
    clearError();
    const reply = await backend.setConstant(path, value);
    if (!reply.ok) showError(reply.reason, reply.option, reply.option ?? editOptionOf(reply.reason));
    answered();
    await refresh();
  }

  /** One edit of an individual (remove, state): a refusal is shown, and the attempt is answered either way. */
  async function individualCommand(run: () => Promise<{ ok: boolean; reason?: string; option?: string }>): Promise<void> {
    clearError();
    const reply = await run();
    if (!reply.ok) showError(reply.reason ?? "the engine refused the change", reply.option);
    answered();
    await refresh();
  }

  async function addCommand(kind: string, cell: [number, number], positions: [number, number][]): Promise<void> {
    clearError();
    const sex = sexSelect.value === "male" ? "male" : "female";
    const reply = kind === "pool"
      ? await backend.addPools(cell, positions)
      : await backend.addMosquitoes(cell, positions, sex);
    // the attempt is used up either way: a refused one leaves the cell chosen, with its positions cleared
    addPositions = [];
    if (reply.ok) {
      closeEditing();
    } else {
      showError(reply.reason, reply.option, reply.option ?? editOptionOf(reply.reason));
    }
    answered();
    await refresh();
  }

  constantForm.addEventListener("submit", (ev) => {
    ev.preventDefault();
    clearError();
    const path = constantName.value.trim();
    if (path === "") {
      showError("a constant name is required", undefined, "constant");
      return;
    }
    if (constantValue.value.trim() === "" || !Number.isFinite(Number(constantValue.value))) {
      showError("a number is required", undefined, "value");
      return;
    }
    track(setConstantCommand(path, Number(constantValue.value)));
  });
  editButtons.find((b) => b.getAttribute("aria-label") === "set constant")?.addEventListener("click", () => {
    clearError();
    constantOpen = true;
    renderEditing();
  });
  editButtons.find((b) => b.getAttribute("aria-label") === "add")?.addEventListener("click", () => {
    clearError();
    closeEditing();
    addOpen = true;
    renderEditing();
  });
  cancelAdd.addEventListener("click", () => {
    closeEditing();
    clearError();
    renderAll();
  });
  // --- cells: keyboard and focus (U2). One cell is in the tab order (roving tabindex); the arrows move between cells.
  const gridCells = (): HTMLElement[] => [...grid.querySelectorAll('[role="gridcell"]')] as HTMLElement[];
  const isCell = (c: Element, row: number, col: number): boolean =>
    Number(c.getAttribute("data-row")) === row && Number(c.getAttribute("data-col")) === col;
  /** The cell at (row, col) is the one in the tab order: its tabindex is 0, the others' -1. */
  function markRoving(row: number, col: number): void {
    focusKey = [row, col];
    for (const c of gridCells()) c.setAttribute("tabindex", isCell(c, row, col) ? "0" : "-1");
  }
  grid.addEventListener("focusin", (ev) => {
    const target = (ev.target as Element | null)?.closest('[role="gridcell"]');
    if (target) markRoving(Number(target.getAttribute("data-row")), Number(target.getAttribute("data-col")));
  });
  /** A cell is chosen (click, Enter or Space): in add mode it is the cell of the addition; in view mode its menu opens. */
  function activateCell(target: HTMLElement): void {
    clearError();
    if (!addOpen) {
      openMenu(target);
      return;
    }
    const row = Number(target.getAttribute("data-row")), col = Number(target.getAttribute("data-col"));
    if (addCell !== null && addCell[0] === row && addCell[1] === col) return;
    chooseAddCell(row, col);
    renderAll();
    cellAt(row, col)?.focus();
  }
  /** U13: the cell of the addition is chosen and the view goes to it (unless it holds it already): the zoom of that cell,
   * with its individuals, is the canvas the positions are placed on. The view is the map's zoom, as in "zoom to this cell". */
  function chooseAddCell(row: number, col: number): void {
    addCell = [row, col];
    addPositions = [];
    const only = view?.cellsHeld();
    const held = only?.length === 1 ? only[0] : undefined;
    if (held === undefined || held[0] !== row || held[1] !== col) zoomTo([row, row], [col, col]);
  }
  grid.addEventListener("click", (ev) => {
    if (dragClick(ev)) return;   // the click that ends a drag is not the cell's (the stage took it first in a browser)
    const target = (ev.target as Element | null)?.closest('[role="gridcell"]') as HTMLElement | null | undefined;
    if (!target) return;
    markRoving(Number(target.getAttribute("data-row")), Number(target.getAttribute("data-col")));
    activateCell(target);
  });
  const NAV_KEYS = ["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Home", "End"];
  grid.addEventListener("keydown", (ev) => {
    const target = (ev.target as Element | null)?.closest('[role="gridcell"]') as HTMLElement | null | undefined;
    if (!target) return;
    if (ev.key === "Enter" || ev.key === " ") {
      ev.preventDefault();
      activateCell(target);
      return;
    }
    if (!NAV_KEYS.includes(ev.key)) return;
    ev.preventDefault();
    const rows = [...grid.querySelectorAll('[role="row"]')] as HTMLElement[];
    const cellsOf = rows.map((r) => [...r.querySelectorAll('[role="gridcell"]')] as HTMLElement[]);
    const row = Number(target.getAttribute("data-row"));
    const col = Number(target.getAttribute("data-col"));
    const ri = cellsOf.findIndex((cs) => cs.some((c) => isCell(c, row, col)));
    const ci = (cellsOf[ri] ?? []).findIndex((c) => isCell(c, row, col));
    if (ri < 0 || ci < 0) return;
    const next = moveCell(cellsOf.map((cs) => cs.length), [ri, ci], ev.key);
    const to = next === null ? undefined : cellsOf[next[0]]?.[next[1]];
    if (to === undefined) return;
    markRoving(Number(to.getAttribute("data-row")), Number(to.getAttribute("data-col")));
    to.focus();
  });

  // --- the cell menu (U1): a comic bubble beside a cell, in view mode; a bottom sheet on a narrow screen ---------
  let menu: { row: number; col: number; box: HTMLElement } | null = null;
  const cellAt = (row: number, col: number): HTMLElement | null =>
    grid.querySelector(`[role="gridcell"][data-row="${row}"][data-col="${col}"]`) as HTMLElement | null;
  /** An element's box in page pixels; zeros where the page does not lay out (no DOM geometry in the tests). */
  const boxOf = (e: Element): { left: number; top: number; width: number; height: number } => {
    const r = typeof e.getBoundingClientRect === "function" ? e.getBoundingClientRect() : undefined;
    return { left: r?.left ?? 0, top: r?.top ?? 0, width: r?.width ?? 0, height: r?.height ?? 0 };
  };

  function openMenu(cell: HTMLElement): void {
    const row = Number(cell.getAttribute("data-row"));
    const col = Number(cell.getAttribute("data-col"));
    const adults = Number(cell.getAttribute("data-adults"));
    closeMenu(false);
    const box = el(doc, "div", { role: "dialog", "aria-label": "cell menu", class: "cell-menu", "data-row": row, "data-col": col });
    box.append(el(doc, "p", { class: "cell-menu-title" }, `row ${row}, column ${col}: ${adultsWord(adults)}`));
    for (const [action, text] of [
      ["zoom", "Zoom to this cell"], ["individuals", "Show individuals"], ["add", "Add here"], ["close", "Close"],
    ] as const) {
      const button = el(doc, "button", { type: "button", "data-action": action }, text);
      button.addEventListener("click", () => menuAction(action));
      box.append(button);
    }
    stage.append(box);
    menu = { row, col, box };
    setHidden(box.querySelector('[data-action="add"]'), !editable(current.state));
    // beside the cell, inside the map: the stage's and the cell's boxes in the same coordinates
    const stageBox = boxOf(stage);
    const cellBox = boxOf(cell);
    const p = placeBubble(
      { left: cellBox.left - stageBox.left, top: cellBox.top - stageBox.top, width: cellBox.width, height: cellBox.height },
      { width: stageBox.width, height: stageBox.height },
      { width: box.offsetWidth || 200, height: box.offsetHeight || 170 },
    );
    box.setAttribute("data-side", p.side);
    box.setAttribute("style", `left:${p.left}px;top:${p.top}px;--tail:${p.tail}px`);
    (box.querySelector('[data-action="zoom"]') as HTMLElement | null)?.focus();
  }

  function closeMenu(returnFocus: boolean): void {
    if (menu === null) return;
    const { row, col, box } = menu;
    menu = null;
    box.remove();
    if (returnFocus) cellAt(row, col)?.focus();
  }

  function menuAction(action: string): void {
    clearError();
    if (menu === null) return;
    const { row, col } = menu;
    if (action === "close") {
      closeMenu(true);
      return;
    }
    closeMenu(false);
    if (action === "add") {
      if (!editable(current.state)) return;
      closeEditing();
      addOpen = true;
      chooseAddCell(row, col);
      renderAll();
      kindSelect.focus();
      return;
    }
    // "zoom" and "individuals" are the same shortcut to the zoom of one cell
    zoomTo([row, row], [col, col]);
    wholeMapBtn.focus();
  }

  // Escape closes the menu and gives the focus back to its cell
  stage.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape" && menu !== null) {
      ev.preventDefault();
      clearError();
      closeMenu(true);
    }
  });
  // a click inside the cell adds a position (fractions of the cell, fy from its north border); outside it is refused
  placement.addEventListener("click", (ev) => {
    clearError();
    const r = placementCell.getBoundingClientRect();
    const fx = (ev.clientX - r.left) / r.width;
    const fy = (ev.clientY - r.top) / r.height;
    if (!(fx >= 0 && fx < 1 && fy >= 0 && fy < 1)) {
      showError(R_OUTSIDE, undefined, "positions");
      renderEditing();
      return;
    }
    addPositions.push([fx, fy]);
    renderEditing();
  });
  // U11: a typed position, the same as a click inside the cell (a fraction in [0, 1) each, y from the north border)
  addPosition.addEventListener("click", () => {
    clearError();
    if (addCell === null) return;
    const fx = Number(addX.value), fy = Number(addY.value);
    if (addX.value.trim() === "" || addY.value.trim() === "" || !(fx >= 0 && fx < 1 && fy >= 0 && fy < 1)) {
      showError(R_OUTSIDE, undefined, "positions");
      return;
    }
    addPositions.push([fx, fy]);
    addX.value = "";
    addY.value = "";
    renderEditing();
  });
  confirmAdd.addEventListener("click", () => {
    clearError();
    if (addCell === null) {
      // P3: no cell yet; say so beside the form and send the focus to the map, where the cell is chosen
      addAlertSlot.replaceChildren(el(doc, "div", { role: "alert", "data-reason": "choose a cell first", "data-option": "cell" },
        "cell: choose a cell first"));
      gridCells().find((c) => c.getAttribute("tabindex") === "0")?.focus();
      return;
    }
    if (addPositions.length === 0) {
      showError("a position is required", undefined, "positions");
      return;
    }
    track(addCommand(kindSelect.value, addCell, [...addPositions]));
  });
  // a pool has no sex: the sex field is for the mosquitoes only
  kindSelect.addEventListener("change", () => {
    clearError();
    sexSelect.hidden = kindSelect.value === "pool";
  });

  form.addEventListener("submit", (ev) => {
    ev.preventDefault();
    track(onLaunch());
  });
  /** The whole territory: the view with every cell (the Escape key, double-click, "Show whole map"). */
  function zoomWhole(): void {
    clearError();
    if (view === null) return;
    zoomMessage(null);
    closeMenu(false);
    view.zoomOut();
    renderView();
    track(applyView());
  }
  continueBtn.addEventListener("click", () => track(command(() => backend.continueRun())));
  pauseBtn.addEventListener("click", () => track(command(() => backend.pause())));
  untilBtn.addEventListener("click", () => {
    clearError();
    const text = untilInput.value.trim();
    const n = Number(text);
    if (text === "" || !Number.isInteger(n)) {
      showError("a whole day number is required", "continue until day");
      return;
    }
    track(command(() => backend.continueRun(n)));
  });

  // the launch options given to the app (`--options`): the form takes them; nothing is launched
  async function loadInitialOptions(): Promise<void> {
    const reply = await backend.initialOptions();
    if (!reply.ok) {
      showError(reply.reason);
      return;
    }
    if (reply.options === null) return;
    const parsed = formValuesFor(reply.options);
    if ("error" in parsed) {
      showError(parsed.error.reason, parsed.error.option);
      return;
    }
    let count = 0;
    for (const [key, value] of Object.entries(parsed.values)) {
      const input = inputs.get(key);
      if (input === undefined) continue;
      if (input.type === "checkbox") input.checked = value === true;
      else input.value = String(value);
      count += 1;
    }
    notice.hidden = false;
    notice.setAttribute("data-count", String(count));
  }

  const offUpdate = backend.onUpdate(applyUpdate);
  renderAll();
  track(refresh());
  track(loadInitialOptions());

  return {
    settled: async () => {
      let p: Promise<void>;
      do {
        p = pending;
        await p;
      } while (p !== pending);
    },
    destroy: () => {
      offUpdate();
      constants.destroy();
    },
  };
}

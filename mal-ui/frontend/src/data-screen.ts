// The Data screen (plan mal-ui-datos, phase 3): the workspace (asked for when there is none), the region, the three
// actions (prepare, download, ingest), stop, the advanced options of both commands, the status and the live log.
// The page is in English. Selectors are in mal-ui/docs/ui-contract.md (section 6).

import type {
  DataBackend,
  DataLine,
  DataOptions,
  DataReply,
  DataResult,
  DataState,
  DataUpdate,
  WorkspaceInfo,
} from "./data-backend.ts";

/** One form field: its option key (the JSON key the backend reads), its accessible name, and how it is shown. */
export interface DataField {
  key: string;
  label: string;
  placeholder?: string;
  initial?: string;
  choices?: readonly string[];
}

/** The options of `prepare`, `download` and `ingest`. `region` is the only one a plain "Prepare data" needs. */
export const DATA_FIELDS: readonly DataField[] = [
  { key: "region", label: "region", initial: "accra-coastal-test" },
  { key: "datasets", label: "datasets", placeholder: "empty = all registered" },
  { key: "outputs", label: "outputs", placeholder: "empty = all" },
  { key: "years", label: "years", placeholder: "e.g. 2024,2025" },
  { key: "months", label: "months", placeholder: "e.g. 1,2,3" },
  { key: "data_root", label: "data root", placeholder: "empty = the data folder of the workspace or of the application" },
  { key: "ingest_year", label: "ingest year", placeholder: "empty = every downloaded year" },
  { key: "ingest_month", label: "ingest month", placeholder: "ignored by the command" },
  { key: "ingest_scope", label: "ingest scope", choices: ["", "env", "hosts", "all"] },
  { key: "data_dir", label: "data dir", placeholder: "empty = <data root>/<region>" },
];

/** The region a new visit starts with: the test region of the plan. */
const DEFAULT_REGION = "accra-coastal-test";

/** The options the backend receives: the fields that are not blank, trimmed. The years field is sent even blank: an
 * emptied years field is refused, not left to the command (DA18). */
export function optionsFrom(values: Readonly<Record<string, string>>): DataOptions {
  const out: DataOptions = {};
  for (const [key, value] of Object.entries(values)) {
    const v = value.trim();
    if (v !== "" || key === "years") out[key] = v;
  }
  return out;
}

/** The words the status shows for a state (the page is in English). */
export function statusWords(s: Pick<DataState, "status" | "step" | "failed_step" | "reason"> & { result?: DataResult | null }): string {
  switch (s.status) {
    case "idle":
      return "Idle";
    case "running":
      return s.step ? `Running ${s.step}` : "Starting";
    case "finished":
      return "Finished";
    case "stopped":
      return "Stopped";
    case "failed":
      return `Failed in ${s.failed_step ?? "a step"}${s.reason ? `: ${s.reason}` : ""}`;
  }
}

type Attrs = Record<string, string>;

/** Enables or disables a button. */
function setDisabled(node: Element, disabled: boolean): void {
  if (disabled) node.setAttribute("disabled", "");
  else node.removeAttribute("disabled");
}

/** An alert carries role="alert" only while it is shown: a hidden alert must not be read as the page's alert. */
function setAlertShown(node: Element, shown: boolean): void {
  setHidden(node, !shown);
  if (shown) node.setAttribute("role", "alert");
  else node.removeAttribute("role");
}

/** Shows or hides an element with the `hidden` attribute (works on every DOM, the tests' included). */
function setHidden(node: Element, hidden: boolean): void {
  if (hidden) node.setAttribute("hidden", "");
  else node.removeAttribute("hidden");
}

function el<K extends keyof HTMLElementTagNameMap>(doc: Document, tag: K, attrs: Attrs = {}, text?: string): HTMLElementTagNameMap[K] {
  const node = doc.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  if (text !== undefined) node.textContent = text;
  return node;
}

export interface DataScreen {
  /** Resolves when the first reading of the workspace and of the state is on the page. */
  readonly ready: Promise<void>;
}

/** Builds the screen inside `root` and keeps it up to date with the backend's updates. */
export function mountDataScreen(doc: Document, root: HTMLElement, backend: DataBackend): DataScreen {
  const values: Record<string, string> = {};
  const inputs = new Map<string, HTMLInputElement>();

  // workspace
  const wsSection = el(doc, "section", { "aria-label": "workspace" });
  const wsText = el(doc, "p", { "aria-label": "workspace folder" });
  const wsForm = el(doc, "form", { "aria-label": "workspace form" });
  const wsInput = el(doc, "input", { type: "text", "aria-label": "workspace path", placeholder: "folder of the repository" });
  const wsButton = el(doc, "button", { type: "button", "aria-label": "set workspace" }, "Use this folder");
  wsForm.append(wsInput, wsButton);
  const wsAlert = el(doc, "p", { role: "alert", "aria-label": "workspace alert", hidden: "" });
  setAlertShown(wsAlert, false);
  wsSection.append(wsText, wsForm, wsAlert);

  // region and actions
  const form = el(doc, "form", { "aria-label": "data options" });
  const regionInput = el(doc, "input", { type: "text", "aria-label": "region", value: DEFAULT_REGION });
  const regionLabel = el(doc, "label");
  regionLabel.append(doc.createTextNode("region "), regionInput);
  inputs.set("region", regionInput);
  form.append(regionLabel);

  const actions = el(doc, "div", { role: "group", "aria-label": "data actions" });
  const prepare = el(doc, "button", { type: "button", "aria-label": "prepare data" }, "Prepare data");
  const download = el(doc, "button", { type: "button", "aria-label": "download data" }, "Download");
  const ingest = el(doc, "button", { type: "button", "aria-label": "ingest data" }, "Ingest");
  const stop = el(doc, "button", { type: "button", "aria-label": "stop data job" }, "Stop");
  actions.append(prepare, download, ingest, stop);
  form.append(actions);

  // advanced options: every parameter of `malariasim download` and `malariasim ingest`
  const advanced = el(doc, "details", { "aria-label": "advanced options" });
  advanced.append(el(doc, "summary", {}, "Advanced options"));
  for (const f of DATA_FIELDS.slice(1)) {
    const label = el(doc, "label");
    label.append(doc.createTextNode(`${f.label} `));
    // a text field; the choices are suggestions only, so any value can be typed and the backend names what is wrong
    const attrs: Attrs = { type: "text", "aria-label": f.label, placeholder: f.placeholder ?? "" };
    if (f.choices) attrs.list = `${f.key}-choices`;
    const input = el(doc, "input", attrs);
    label.append(input);
    if (f.choices) {
      const list = el(doc, "datalist", { id: `${f.key}-choices` });
      for (const c of f.choices) {
        if (c !== "") list.append(el(doc, "option", { value: c }));
      }
      label.append(list);
    }
    inputs.set(f.key, input);
    advanced.append(label);
  }
  form.append(advanced);

  // alert, status, the download's result and log
  const alert = el(doc, "p", { "aria-label": "data alert", hidden: "" });
  const status = el(doc, "p", { role: "status", "aria-label": "data job", "data-state": "idle" }, "Idle");
  const result = el(doc, "section", { "aria-label": "data result", hidden: "" });
  const resultCounts = el(doc, "p", { "aria-label": "data counts" });
  const failedList = el(doc, "ol", { "aria-label": "data failed" });
  const resumedList = el(doc, "ol", { "aria-label": "data resumed" });
  result.append(resultCounts, failedList, resumedList);
  const log = el(doc, "ol", { "aria-label": "data log" });

  root.append(wsSection, form, alert, status, result, log);

  const readValues = (): Record<string, string> => {
    for (const [key, input] of inputs) values[key] = String(input.value ?? "");
    return values;
  };

  const showAlert = (r: Extract<DataReply, { ok: false }>): void => {
    setAlertShown(alert, true);
    alert.setAttribute("data-reason", r.reason);
    if (r.option) alert.setAttribute("data-option", r.option);
    else alert.removeAttribute("data-option");
    alert.textContent = r.option ? `${r.option}: ${r.reason}` : r.reason;
  };
  const hideAlert = (): void => {
    setAlertShown(alert, false);
    alert.removeAttribute("data-reason");
    alert.removeAttribute("data-option");
    alert.textContent = "";
  };

  const renderWorkspace = (info: WorkspaceInfo): void => {
    wsText.textContent = "";
    if (info.workspace) {
      wsText.textContent = `Workspace: ${info.workspace}`;
      wsText.setAttribute("data-state", "ok");
      setHidden(wsForm, true);
      setAlertShown(wsAlert, false);
    } else if (info.embedded) {
      // the application's own Python: no folder is asked for; the data are kept in the data folder of the application
      wsText.textContent = `Python of the application; data folder: ${info.data_root ?? "the application's data folder"}`;
      wsText.setAttribute("data-state", "embedded");
      setHidden(wsForm, true);
      setAlertShown(wsAlert, false);
    } else {
      wsText.textContent = "A workspace is needed: the folder of the repository, with its .venv.";
      wsText.setAttribute("data-state", "missing");
      setHidden(wsForm, false);
      if (info.candidate && !wsInput.value) wsInput.value = info.candidate;
      setAlertShown(wsAlert, Boolean(info.error));
      wsAlert.textContent = info.error ?? "";
      if (info.error) wsAlert.setAttribute("data-reason", info.error);
    }
    if (info.source) wsText.setAttribute("data-source", info.source);
  };

  /** What the download did: the items it did not obtain with their cause, and the items it found present (resumed). */
  const renderResult = (r: DataResult | null): void => {
    failedList.textContent = "";
    resumedList.textContent = "";
    if (!r) {
      resultCounts.textContent = "";
      result.removeAttribute("data-state");
      setHidden(result, true);
      return;
    }
    setHidden(result, false);
    result.setAttribute("data-state", r.status);
    const c = r.counts;
    resultCounts.textContent =
      `Downloaded ${c.downloaded ?? 0}, already present ${c.present ?? 0}, failed ${c.failed ?? 0}`;
    for (const item of r.items.filter((i) => i.status === "failed")) {
      const li = el(doc, "li", { "data-item": item.item, "data-reason": item.reason ?? "", "data-status": item.status },
        item.reason ? `${item.item}: ${item.reason}` : item.item);
      failedList.append(li);
    }
    for (const item of r.items.filter((i) => i.status === "present")) {
      resumedList.append(el(doc, "li", { "data-item": item.item }, item.item));
    }
  };

  const renderState = (s: Pick<DataState, "status" | "step" | "failed_step" | "reason"> & { result?: DataResult | null }): void => {
    const words = statusWords(s);
    status.textContent = words;
    status.setAttribute("data-state", s.status);
    renderResult(s.result ?? null);
    // a failed ingest leaves the download in place: only running the ingest again is offered (DA9)
    const onlyIngest = s.status === "failed" && s.failed_step === "ingest";
    for (const button of [prepare, download]) setDisabled(button, onlyIngest);
    if (s.step) status.setAttribute("data-step", s.step);
    else status.removeAttribute("data-step");
    if (s.failed_step) status.setAttribute("data-failed-step", s.failed_step);
    else status.removeAttribute("data-failed-step");
  };

  const appendLine = (line: DataLine): void => {
    const li = el(doc, "li", { "data-step": line.step, "data-stream": line.stream }, line.text);
    log.append(li);
  };

  const renderLog = (lines: readonly DataLine[]): void => {
    log.textContent = "";
    for (const line of lines) appendLine(line);
  };

  const refreshState = async (): Promise<void> => {
    const s = await backend.state();
    renderState(s);
    renderLog(s.log);
  };

  const refreshWorkspace = async (): Promise<void> => renderWorkspace(await backend.workspace());

  const run = async (call: () => Promise<DataReply>): Promise<void> => {
    const reply = await call();
    if (reply.ok) hideAlert();
    else showAlert(reply);
    await refreshState();
  };

  prepare.addEventListener("click", () => void run(() => backend.prepare(optionsFrom(readValues()))));
  download.addEventListener("click", () => void run(() => backend.download(optionsFrom(readValues()))));
  ingest.addEventListener("click", () => void run(() => backend.ingest(optionsFrom(readValues()))));
  stop.addEventListener("click", () => void run(() => backend.stop()));
  wsButton.addEventListener("click", async () => {
    const reply = await backend.setWorkspace(wsInput.value);
    if (reply.ok) {
      wsInput.value = "";
      await refreshWorkspace();
      hideAlert();
    } else {
      showAlert(reply);
    }
  });
  form.addEventListener("submit", (ev) => ev.preventDefault());

  // The years field is prefilled with the region's default (DA1, DA2). Once the user types in it, the value is theirs:
  // a region change does not overwrite it, and an emptied field is refused when the data are prepared (DA18).
  const yearsField = inputs.get("years")!;
  let yearsTouched = false;
  yearsField.addEventListener("input", () => {
    yearsTouched = true;
  });
  const prefillYears = async (region: string): Promise<void> => {
    if (yearsTouched) return;
    const reply = await backend.yearsDefault(region);
    if (yearsTouched || !reply.ok) return;
    yearsField.value = reply.years;
    yearsField.setAttribute("data-source", reply.source);
  };
  regionInput.addEventListener("change", () => void prefillYears(regionInput.value.trim()));

  const onUpdate = (u: DataUpdate): void => {
    if (u.kind === "line") appendLine(u);
    else renderState(u);
  };

  const ready = (async () => {
    await backend.onUpdate(onUpdate);
    await refreshWorkspace();
    await refreshState();
    await prefillYears(regionInput.value.trim());
  })();

  return { ready };
}

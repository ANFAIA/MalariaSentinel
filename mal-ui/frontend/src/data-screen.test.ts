import { test } from "node:test";
import assert from "node:assert/strict";
import { parseHTML } from "linkedom";
import { MockDataBackend, type DataOptions, type DataReply } from "./data-backend.ts";
import { mountDataScreen, optionsFrom, statusWords } from "./data-screen.ts";

// The Data screen (plan mal-ui-datos, phase 3): the form sends what the user filled, the replies show as they are, the
// log follows the output. The scripted backend stands for the application; the Rust side has its own tests.

const settle = (ms = 20) => new Promise((resolve) => setTimeout(resolve, ms));

function page(config?: ConstructorParameters<typeof MockDataBackend>[0]) {
  const { document } = parseHTML('<!doctype html><html><body><main id="data-app"></main></body></html>');
  const doc = document as unknown as Document;
  const backend = new MockDataBackend({ tickMs: 0, ...config });
  const root = doc.getElementById("data-app") as HTMLElement;
  const screen = mountDataScreen(doc, root, backend);
  const q = (sel: string): HTMLElement => {
    const e = doc.querySelector(sel);
    assert.ok(e, `missing ${sel}`);
    return e as HTMLElement;
  };
  const field = (label: string): HTMLInputElement => q(`[aria-label="${label}"]`) as HTMLInputElement;
  const click = async (label: string) => {
    (q(`[aria-label="${label}"]`) as HTMLButtonElement).dispatchEvent(new doc.defaultView!.Event("click"));
    await settle();
  };
  return { doc, backend, screen, q, field, click };
}

test("the options sent are the fields that are not blank, trimmed; a blank years field is sent so it is refused", () => {
  assert.deepEqual(optionsFrom({ region: " ghana ", years: "", months: "  ", ingest_scope: "env" }), {
    region: "ghana",
    years: "",
    ingest_scope: "env",
  });
});

test("the status words say what the job is doing, and why it failed", () => {
  assert.equal(statusWords({ status: "idle", step: null, failed_step: null, reason: null }), "Idle");
  assert.equal(statusWords({ status: "running", step: "ingest", failed_step: null, reason: null }), "Running ingest");
  assert.equal(statusWords({ status: "stopped", step: null, failed_step: null, reason: "stopped by the user" }), "Stopped");
  assert.equal(
    statusWords({ status: "failed", step: null, failed_step: "ingest", reason: "the ingest step ended with code 3" }),
    "Failed in ingest: the ingest step ended with code 3",
  );
});

test("without a workspace the screen asks for one and offers the candidate", async () => {
  const { q, field, screen } = page({ workspace: null, candidate: "/repo" });
  await screen.ready;
  assert.equal(q('[aria-label="workspace folder"]').getAttribute("data-state"), "missing");
  assert.equal(field("workspace path").value, "/repo");
  assert.ok(q('[aria-label="workspace alert"]').textContent?.includes("workspace is needed"));
});

test("with the application's own Python the screen asks for no folder and shows where the data go", async () => {
  const { q, screen } = page({ workspace: null, embedded: true, dataRoot: "/home/user/data" });
  await screen.ready;
  assert.equal(q('[aria-label="workspace folder"]').getAttribute("data-state"), "embedded");
  assert.equal(q('[aria-label="workspace form"]').hasAttribute("hidden"), true);
  assert.ok(q('[aria-label="workspace folder"]').textContent?.includes("/home/user/data"));
});

test("a workspace that is given and accepted replaces the request", async () => {
  const { q, field, click, screen } = page({ workspace: null });
  await screen.ready;
  field("workspace path").value = "/repo";
  await click("set workspace");
  assert.equal(q('[aria-label="workspace folder"]').getAttribute("data-state"), "ok");
  assert.equal(q('[aria-label="workspace form"]').hasAttribute("hidden"), true);
});

test("prepare sends the region and the prefilled years when no advanced option was touched", async () => {
  const { backend, click, screen } = page();
  await screen.ready;
  await click("prepare data");
  const call = backend.calls.find((c) => c.op === "prepare");
  assert.deepEqual(call?.options, { region: "accra-coastal-test", years: "2025" });
});

test("the years field is prefilled with the region's registered years when its manifest has them", async () => {
  const { field, screen } = page({ yearsDefault: { years: "2024", source: "manifest" } });
  await screen.ready;
  assert.equal(field("years").value, "2024");
  assert.equal(field("years").getAttribute("data-source"), "manifest");
});

test("a region change refills the years field while the user has not typed in it", async () => {
  const { backend, field, screen } = page({ yearsDefault: { years: "2024", source: "manifest" } });
  await screen.ready;
  field("region").value = "ghana";
  field("region").dispatchEvent(new (field("region").ownerDocument.defaultView!.Event)("change"));
  await settle();
  assert.ok(backend.calls.some((c) => c.op === "yearsDefault"));
  assert.equal(field("years").value, "2024");
});

test("a years field the user typed in is kept when the region changes", async () => {
  const { field, screen } = page({ yearsDefault: { years: "2024", source: "manifest" } });
  await screen.ready;
  field("years").value = "2023";
  field("years").dispatchEvent(new (field("years").ownerDocument.defaultView!.Event)("input"));
  field("region").value = "ghana";
  field("region").dispatchEvent(new (field("region").ownerDocument.defaultView!.Event)("change"));
  await settle();
  assert.equal(field("years").value, "2023");
});

test("an emptied years field starts no job and the alert names years (DA18)", async () => {
  const { backend, field, click, q, screen } = page({ lines: ["never"] });
  await screen.ready;
  field("years").value = "";
  field("years").dispatchEvent(new (field("years").ownerDocument.defaultView!.Event)("input"));
  await click("prepare data");
  assert.equal(backend.calls.filter((c) => c.op === "prepare" || c.op === "download").length, 1, "the request is refused");
  assert.equal(q('[aria-label="data job"]').getAttribute("data-state"), "idle");
  const alert = q('[aria-label="data alert"]');
  assert.equal(alert.getAttribute("data-option"), "years");
  assert.ok(alert.textContent?.startsWith("years:"), alert.textContent ?? "");
});

test("a time series request without years is refused by the backend, a static one is not (the rule of data_jobs.rs)", async () => {
  const backend = new MockDataBackend({ tickMs: 0 });
  const cases: DataOptions[] = [{ region: "accra-coastal-test" }, { region: "accra-coastal-test", datasets: "chirps" }];
  for (const options of cases) {
    const reply = await backend.prepare(options);
    assert.equal(reply.ok, false, JSON.stringify(options));
    assert.equal((reply as { option?: string }).option, "years");
  }
  assert.equal((await backend.state()).status, "idle", "a refused request starts no job");
  const reply = await backend.download({ region: "accra-coastal-test", datasets: "worldpop", outputs: "population" });
  assert.equal(reply.ok, true);
});

test("every advanced option reaches the backend under its own key", async () => {
  const { backend, field, click, screen } = page();
  await screen.ready;
  field("datasets").value = "era5";
  field("years").value = "2024,2025";
  field("ingest year").value = "2024";
  field("data root").value = "/data";
  await click("download data");
  const call = backend.calls.find((c) => c.op === "download");
  assert.equal(call?.options?.datasets, "era5");
  assert.equal(call?.options?.years, "2024,2025");
  assert.equal(call?.options?.data_root, "/data");
  assert.equal(call?.options?.region, "accra-coastal-test");
  assert.equal(call?.options?.ingest_year, "2024");
});

test("a refusal names the option in the alert and does not start a job", async () => {
  const { backend, field, click, q, screen } = page({ lines: ["never"] });
  await screen.ready;
  // the scripted backend refuses only a blank region: the refusal comes back as the reply of the call
  field("region").value = "";
  await click("download data");
  const alert = q('[aria-label="data alert"]');
  assert.equal(alert.hasAttribute("hidden"), false);
  assert.equal(alert.getAttribute("data-option"), "region");
  assert.equal(q('[aria-label="data job"]').getAttribute("data-state"), "idle");
  assert.equal(backend.calls.filter((c) => c.op === "download").length, 1);
});

test("the log follows the output in order and the job ends as finished", async () => {
  const { click, q, screen } = page({ lines: ["one", "two"] });
  await screen.ready;
  await click("download data");
  await settle(30);
  const lines = [...q('[aria-label="data log"]').querySelectorAll("li")].map((li) => li.textContent);
  assert.deepEqual(lines, ["one", "two"]);
  assert.equal(q('[aria-label="data job"]').getAttribute("data-state"), "finished");
});

test("stop ends a running job as stopped", async () => {
  const { click, q, screen } = page({ lines: ["one", "two", "three"], tickMs: 1000 });
  await screen.ready;
  await click("prepare data");
  await click("stop data job");
  assert.equal(q('[aria-label="data job"]').getAttribute("data-state"), "stopped");
});

test("a second job while one runs is refused, and the first keeps running", async () => {
  const { click, q, screen, backend } = page({ lines: ["one"], tickMs: 1000 });
  await screen.ready;
  await click("prepare data");
  await click("ingest data");
  assert.equal(q('[aria-label="data alert"]').getAttribute("data-reason"), "a data job is already active");
  assert.equal(q('[aria-label="data job"]').getAttribute("data-state"), "running");
  const reply: DataReply = await backend.stop();
  assert.equal(reply.ok, true);
});

test("after a failed ingest only the ingest is offered: the download and the preparation are disabled", async () => {
  const { click, q, screen } = page({ lines: ["one"], failStep: "ingest" });
  await screen.ready;
  await click("prepare data");
  await settle(30);
  assert.equal(q('[aria-label="data job"]').getAttribute("data-state"), "failed");
  assert.equal(q('[aria-label="prepare data"]').hasAttribute("disabled"), true);
  assert.equal(q('[aria-label="download data"]').hasAttribute("disabled"), true);
  assert.equal(q('[aria-label="ingest data"]').hasAttribute("disabled"), false);
});

// --- the download's result (plan mal-ui-datos, DA17): an item the download does not obtain fails the job in the download ---

test("a download that does not obtain an item fails the job there, naming the item and its cause, and the ingest does not run", async () => {
  const { click, q, screen } = page({
    lines: ["one"],
    fail: { item: "lc_class_fractions_100m", reason: "credenciales de Earth Engine ausentes" },
    present: ["chirps.rainfall_daily"],
  });
  await screen.ready;
  await click("prepare data");
  await settle(30);
  const job = q('[aria-label="data job"]');
  assert.equal(job.getAttribute("data-state"), "failed");
  assert.ok(
    job.textContent?.includes("Failed in download: lc_class_fractions_100m: credenciales de Earth Engine ausentes"),
    job.textContent ?? "",
  );
  const failed = [...q('[aria-label="data failed"]').querySelectorAll("li")];
  assert.equal(failed.length, 1);
  assert.equal(failed[0]?.getAttribute("data-item"), "lc_class_fractions_100m");
  assert.equal(failed[0]?.getAttribute("data-reason"), "credenciales de Earth Engine ausentes");
  assert.equal(failed[0]?.getAttribute("data-status"), "failed");
  const resumed = [...q('[aria-label="data resumed"]').querySelectorAll("li")].map((li) => li.getAttribute("data-item"));
  assert.deepEqual(resumed, ["chirps.rainfall_daily"], "what was found present is shown as resumed");
  assert.equal(q('[aria-label="data result"]').getAttribute("data-state"), "failed");
  assert.equal(q('[aria-label="data log"]').querySelectorAll('li[data-step="ingest"]').length, 0, "the ingest did not run");
});

test("a finished job with nothing failed shows no failed list", async () => {
  const { click, q, screen } = page({ lines: ["one"], present: ["chirps.rainfall_daily"] });
  await screen.ready;
  await click("download data");
  await settle(30);
  assert.equal(q('[aria-label="data job"]').getAttribute("data-state"), "finished");
  assert.equal(q('[aria-label="data failed"]').querySelectorAll("li").length, 0);
});

test("the words of a failed download name the item and its cause", () => {
  assert.equal(
    statusWords({
      status: "failed",
      step: null,
      failed_step: "download",
      reason: "lc_class_fractions_100m: credenciales de Earth Engine ausentes",
      result: null,
    }),
    "Failed in download: lc_class_fractions_100m: credenciales de Earth Engine ausentes",
  );
});

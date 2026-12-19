import { test } from "node:test";
import assert from "node:assert/strict";
import { parseHTML } from "linkedom";
import { MockDataBackend, type DataReply } from "./data-backend.ts";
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

test("the options sent are the fields that are not blank, trimmed", () => {
  assert.deepEqual(optionsFrom({ region: " ghana ", years: "", months: "  ", ingest_scope: "env" }), {
    region: "ghana",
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

test("prepare sends the region alone when no advanced option was touched", async () => {
  const { backend, click, screen } = page();
  await screen.ready;
  await click("prepare data");
  const call = backend.calls.find((c) => c.op === "prepare");
  assert.deepEqual(call?.options, { region: "accra-coastal-test" });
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

// --- the download's result (plan mal-ui-datos, AC): an omission is not a failure, and what was resumed is shown ---

test("a job whose download omitted an item ends as finished with omissions, naming it and its cause", async () => {
  const { click, q, screen } = page({
    lines: ["one"],
    omit: { item: "lc_class_fractions_100m", reason: "auth missing: Earth Engine credentials" },
    present: ["chirps.rainfall_daily"],
  });
  await screen.ready;
  await click("download data");
  await settle(30);
  const job = q('[aria-label="data job"]');
  assert.equal(job.getAttribute("data-state"), "finished_with_omissions");
  assert.ok(job.textContent?.includes("lc_class_fractions_100m (auth missing: Earth Engine credentials)"), job.textContent ?? "");
  const omitted = [...q('[aria-label="data omitted"]').querySelectorAll("li")];
  assert.equal(omitted.length, 1);
  assert.equal(omitted[0]?.getAttribute("data-item"), "lc_class_fractions_100m");
  assert.equal(omitted[0]?.getAttribute("data-reason"), "auth missing: Earth Engine credentials");
  const resumed = [...q('[aria-label="data resumed"]').querySelectorAll("li")].map((li) => li.getAttribute("data-item"));
  assert.deepEqual(resumed, ["chirps.rainfall_daily"], "what was found present is shown as resumed");
  assert.equal(q('[aria-label="data result"]').hasAttribute("hidden"), false);
});

test("a finished job with nothing omitted shows no omitted list", async () => {
  const { click, q, screen } = page({ lines: ["one"], present: ["chirps.rainfall_daily"] });
  await screen.ready;
  await click("download data");
  await settle(30);
  assert.equal(q('[aria-label="data job"]').getAttribute("data-state"), "finished");
  assert.equal(q('[aria-label="data omitted"]').querySelectorAll("li").length, 0);
});

test("the words of a job with omissions name each omitted item; without items they still say so", () => {
  const result = {
    status: "omitted" as const,
    counts: { omitted: 2 },
    items: [
      { item: "a.x", status: "omitted" as const, reason: "auth missing" },
      { item: "b.y", status: "downloaded" as const, reason: null },
      { item: "c.z", status: "omitted" as const, reason: null },
    ],
  };
  assert.equal(
    statusWords({ status: "finished_with_omissions", step: null, failed_step: null, reason: null, result }),
    "Finished with omissions: a.x (auth missing); c.z",
  );
  assert.equal(
    statusWords({ status: "finished_with_omissions", step: null, failed_step: null, reason: null, result: null }),
    "Finished with omissions: some items were not downloaded",
  );
});

import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { parseHTML } from "linkedom";
import { parseRecording, Player } from "./replay.ts";
import { mountScenariosScreen, StaticScenarioSource, type ScenarioEntry } from "./scenarios-screen.ts";

// The recordings the repository carries (mal-ui/scenarios/recordings, made by tools/record_scenarios.py) load, replay and
// show in the Scenarios screen. Not a V scenario: it checks the real files, not the viewer's behaviour. With no
// recordings in the folder the tests are skipped.

const folder = fileURLToPath(new URL("../../scenarios", import.meta.url));
const recordingsDir = `${folder}/recordings`;
const files = existsSync(recordingsDir) ? readdirSync(recordingsDir).filter((f) => f.endsWith(".json")).sort() : [];
const skip = files.length === 0 ? "mal-ui/scenarios/recordings has no recordings" : false;

test("every real recording parses: ids match, days inside the run, the map is whole in each frame", { skip }, () => {
  for (const file of files) {
    const rec = parseRecording(JSON.parse(readFileSync(`${recordingsDir}/${file}`, "utf8")));
    assert.equal(`${rec.id}.json`, file, `${file}: the id of the recording is its file name`);
    assert.ok(rec.frames.length >= 1, `${file}: at least one frame`);
    // the days may go back inside one recording: a scenario can launch more than one simulation
    for (const f of rec.frames) {
      assert.ok(f.day >= 0 && f.day <= f.days_total, `${file}: the day is inside the run`);
      assert.ok(f.map !== null && f.map.cells.length === f.map.rows * f.map.cols, `${file}: the map is whole (D2)`);
    }
    const final = rec.frames[rec.frames.length - 1]!;
    assert.ok(Array.isArray(final.history), `${file}: the last frame carries the history`);
  }
});

test("the Scenarios screen opens a real recording and steps through it to the last frame", { skip }, async () => {
  const catalogue = JSON.parse(readFileSync(`${folder}/catalogue.json`, "utf8")) as ScenarioEntry[];
  const id = files[0]!.replace(/\.json$/, "");
  const entry = catalogue.find((e) => e.id === id);
  assert.ok(entry, `${id} is in the catalogue`);
  assert.equal(entry.has_recording, true, `${id}: the catalogue says it has a recording`);
  const rec = parseRecording(JSON.parse(readFileSync(`${recordingsDir}/${files[0]}`, "utf8")));

  const { document } = parseHTML('<!doctype html><html><body><main id="scenarios-app" hidden></main></body></html>');
  const doc = document as unknown as Document;
  const root = doc.getElementById("scenarios-app") as HTMLElement;
  const screen = mountScenariosScreen(doc, root, new StaticScenarioSource(catalogue, [rec]), { intervalMs: 0 });
  await screen.settled();
  assert.equal(doc.querySelectorAll('[aria-label="scenario"]').length, catalogue.length, "the list shows every scenario");
  doc.querySelector<HTMLButtonElement>(`[aria-label="scenario"][data-id="${id}"] [data-open]`)?.click();
  await screen.settled();
  const player = screen.player() as Player;
  assert.ok(player, "a recording is open");
  assert.equal(player.length, rec.frames.length);
  const cellsAt = (): number => doc.querySelectorAll('[role="gridcell"]').length;
  assert.ok(cellsAt() > 0, "the map shows cells at the first frame");
  player.seek(player.length - 1);
  await screen.settled();
  assert.ok(cellsAt() > 0, "the map shows cells at the last frame");
  screen.destroy();
});

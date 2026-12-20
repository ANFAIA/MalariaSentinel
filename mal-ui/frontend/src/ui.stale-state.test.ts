import { test } from "node:test";
import assert from "node:assert/strict";
import { parseHTML } from "linkedom";
import { MockBackend, type StateReply } from "./backend.ts";
import { mount } from "./ui.ts";

// A reading of the state (get_state) is a photograph taken when the backend answered it; a `sim-update` that reaches
// the page after the question was asked is newer than that photograph even if the photograph arrives later. The page
// must never put an old photograph over a newer update: it would stay on "pausing" (or "running") for good, since
// nothing is published again once the simulation is paused. Found in the last pass: L7 stuck on "pausing" day 3
// while the engine had published "paused" day 4.

/** A backend whose next `getState` answers late: the photograph is taken now, delivered when `release` is called. */
class LateStateBackend extends MockBackend {
  hold = false;
  #gate: Promise<void> = Promise.resolve();
  release: () => void = () => undefined;
  override async getState(): Promise<StateReply> {
    const photo = await super.getState();
    if (!this.hold) return photo;
    this.hold = false;
    this.#gate = new Promise<void>((r) => { this.release = r; });
    await this.#gate;
    return photo;
  }
}

const label = (name: string): string => `[aria-label="${name}"]`;

test("a late reading of the state does not undo a newer update (stuck on pausing)", async () => {
  const { document } = parseHTML('<!doctype html><html><body><main id="app"></main></body></html>');
  const doc = document as unknown as Document;
  const backend = new LateStateBackend({ tickMs: 5, rows: 4, cols: 5 });
  const app = mount(doc, doc.getElementById("app") as HTMLElement, backend);
  const q = (sel: string): HTMLElement => doc.querySelector(sel) as HTMLElement;
  const state = (): string | null => q('[role="status"]').getAttribute("data-state");
  const until = async (cond: () => boolean): Promise<void> => {
    for (let i = 0; i < 600 && !cond(); i++) await new Promise((r) => setTimeout(r, 5));
    assert.ok(cond(), `condition not reached; state=${state()}`);
  };

  q(label("launch form")).dispatchEvent(new (doc.defaultView as unknown as typeof globalThis).Event("submit", { cancelable: true }));
  await app.settled();
  assert.equal(state(), "idle");

  // continue: its reading of the state is taken while the simulation runs ("running"), and arrives late
  backend.hold = true;
  q(label("continue")).click();
  await until(() => state() === "running");
  // meanwhile the pause is taken at the next day boundary: updates say "pausing" and then "paused"
  await backend.pause();
  await until(() => state() === "paused");
  const day = q('[role="status"]').getAttribute("data-day");
  // the late reading arrives now (it says "running" at an earlier day)
  backend.release();
  await app.settled();
  assert.equal(state(), "paused", "the late reading put an old state over the newer update");
  assert.equal(q('[role="status"]').getAttribute("data-day"), day);
});

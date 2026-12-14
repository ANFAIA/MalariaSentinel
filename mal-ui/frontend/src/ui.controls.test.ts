import { test } from "node:test";
import assert from "node:assert/strict";
import { parseHTML } from "linkedom";
import { MockBackend } from "./backend.ts";
import { mount } from "./ui.ts";

test("U6: the day field of 'continue until' has its visible words, and keeps its aria-label", () => {
  const { document } = parseHTML('<!doctype html><html><body><main id="app"></main></body></html>');
  const doc = document as unknown as Document;
  mount(doc, doc.getElementById("app") as HTMLElement, new MockBackend({ tickMs: 0 }));
  const input = doc.querySelector('[aria-label="continue until day"]');
  assert.ok(input, "the field");
  assert.equal(input.getAttribute("type"), "number");
  const label = input.closest("label");
  assert.ok(label, "inside a label");
  assert.equal(label.textContent?.trim(), "hasta el día");
  assert.equal(label.closest('[aria-label="controls"]') !== null, true);
});

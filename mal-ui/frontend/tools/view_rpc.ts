// JSON-lines bridge to the pure view logic, used by the Python ViewDriver of the ATDD harness.
// One request per line: {"op": "zoom_on", "args": [[2, 4], [5, 7]]}.
// One reply per line:   {"ok": true, "result": ...}  or  {"ok": false, "error": "..."}.
import { createInterface } from "node:readline";
import { View } from "../src/view.ts";

let view: View | null = null;

function current(): View {
  if (view === null) throw new Error("set_grid has not been called");
  return view;
}

type Range = [number, number];

function handle(op: string, args: unknown[]): unknown {
  switch (op) {
    case "set_grid":
      view = new View(args[0] as number, args[1] as number);
      return null;
    case "zoom_on":
      current().zoomOn(args[0] as Range, args[1] as Range);
      return null;
    case "move_view":
      current().moveView(args[0] as number, args[1] as number);
      return null;
    case "zoom_out":
      current().zoomOut();
      return null;
    case "mode":
      return current().mode();
    case "cells_held":
      return current().cellsHeld();
    default:
      throw new Error(`unknown operation: ${op}`);
  }
}

const rl = createInterface({ input: process.stdin });
rl.on("line", (line) => {
  let reply: unknown;
  try {
    const req = JSON.parse(line) as { op: string; args: unknown[] };
    reply = { ok: true, result: handle(req.op, req.args) };
  } catch (e) {
    reply = { ok: false, error: e instanceof Error ? e.message : String(e) };
  }
  process.stdout.write(JSON.stringify(reply) + "\n");
});

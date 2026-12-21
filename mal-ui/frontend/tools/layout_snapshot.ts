// Layout check of the Scenarios viewer in a real browser (no dependency: the installed Chrome over the DevTools protocol).
// Serves dist/ (npm run build) with one recording under scenarios/recordings/, opens the Scenarios tab, opens the scenario
// and, for each width, saves a PNG and prints the measures the layout must keep (no horizontal page scroll, no second
// application header). Exit code 1 when a width fails.
//
// Usage: node tools/layout_snapshot.ts <recording.json> <out-dir> [width ...]   (default widths 1280 and 390)
// Environment: CHROME (path of the binary; default: Google Chrome of macOS, else google-chrome on the PATH).
import { spawn } from "node:child_process";
import { cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { extname, join } from "node:path";
import { fileURLToPath } from "node:url";

const [recordingPath, outDir, ...widthArgs] = process.argv.slice(2);
if (!recordingPath || !outDir) throw new Error("usage: layout_snapshot.ts <recording.json> <out-dir> [width ...]");
const widths = widthArgs.length > 0 ? widthArgs.map(Number) : [1280, 390];
const dist = fileURLToPath(new URL("../dist", import.meta.url));
if (!existsSync(join(dist, "main.js"))) throw new Error("dist/ is missing: run npm run build first");
const chrome = process.env["CHROME"] ?? (existsSync("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
  ? "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" : "google-chrome");

interface Rec { id: string; frames: { census?: { cells: { cell: [number, number]; m?: unknown[] }[] } }[] }
const recording = JSON.parse(readFileSync(recordingPath, "utf8")) as Rec;
/** The cell of the last frame's census that holds the most mosquitoes (null when the recording holds no individuals). */
function firstCensusCell(r: Rec): [number, number] | null {
  const cells = r.frames[r.frames.length - 1]?.census?.cells ?? [];
  let best: [number, number] | null = null;
  let most = -1;
  for (const c of cells) if ((c.m?.length ?? 0) > most) { most = c.m?.length ?? 0; best = c.cell; }
  return best;
}
const site = mkdtempSync(join(tmpdir(), "mal-layout-"));
cpSync(dist, site, { recursive: true });
mkdirSync(join(site, "scenarios", "recordings"), { recursive: true });
writeFileSync(join(site, "scenarios", "recordings", `${recording.id}.recording.json`), readFileSync(recordingPath));
const entry = {
  id: recording.id, title: `Scenario ${recording.id}`, description: "A scenario used by the layout check.", setup: "setup",
  implies: "implies", expected: "expected", closes: "closes", today: "today", executable_today: true, mode: "gate", seed: 1,
  days: 10, variant: null, variants: [], seeded: { mosquitoes: 2, people: 1, livestock: 0, aquatic: 0 }, paper_refs: [],
  status: "not run", reason: null,
  checks: [{ source: "test", name: "test_a_rather_long_test_name_that_must_wrap_inside_the_sidebar_and_not_be_cut_off", asserts: "an assertion" }],
};
writeFileSync(join(site, "scenarios", "catalogue.json"), JSON.stringify({ version: 1, source: "layout", scenarios: [entry] }));

const types: Record<string, string> = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json" };
const server = createServer((req, res) => {
  const rel = decodeURIComponent((req.url ?? "/").split("?")[0] ?? "/");
  const path = join(site, rel.endsWith("/") ? `${rel}index.html` : rel);
  if (!path.startsWith(site) || !existsSync(path)) { res.writeHead(404).end(); return; }
  res.writeHead(200, { "content-type": types[extname(path)] ?? "application/octet-stream" }).end(readFileSync(path));
});
await new Promise<void>((ok) => server.listen(0, "127.0.0.1", ok));
const port = (server.address() as { port: number }).port;

const profile = mkdtempSync(join(tmpdir(), "mal-chrome-"));
const proc = spawn(chrome, ["--headless=new", "--remote-debugging-port=0", `--user-data-dir=${profile}`, "--no-first-run", "about:blank"],
  { stdio: ["ignore", "ignore", "pipe"] });
const wsUrl = await new Promise<string>((ok, bad) => {
  let buf = "";
  proc.stderr.on("data", (d: Buffer) => {
    buf += d.toString();
    const m = /DevTools listening on (ws:\/\/\S+)/.exec(buf);
    if (m?.[1]) ok(m[1]);
  });
  proc.on("exit", () => bad(new Error(`chrome exited: ${buf}`)));
});
const base = new URL(wsUrl);
const targets = await (await fetch(`http://${base.host}/json/list`)).json() as { type: string; webSocketDebuggerUrl: string }[];
const page = targets.find((t) => t.type === "page");
if (!page) throw new Error("no page target");
const ws = new WebSocket(page.webSocketDebuggerUrl);
await new Promise((ok) => ws.addEventListener("open", ok, { once: true }));
let id = 0;
const pending = new Map<number, (v: any) => void>();
ws.addEventListener("message", (ev) => {
  const m = JSON.parse(String(ev.data));
  if (m.id !== undefined) pending.get(m.id)?.(m);
});
const send = (method: string, params: object = {}): Promise<any> => new Promise((ok) => {
  const n = ++id;
  pending.set(n, ok);
  ws.send(JSON.stringify({ id: n, method, params }));
});
const evaluate = async (expression: string): Promise<any> => {
  const r = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
  if (r.result?.exceptionDetails) throw new Error(JSON.stringify(r.result.exceptionDetails));
  return r.result?.result?.value;
};
const sleep = (ms: number): Promise<void> => new Promise((ok) => setTimeout(ok, ms));

mkdirSync(outDir, { recursive: true });
const MEASURE = `(() => {
  const de = document.documentElement;
  const box = (sel) => { const e = document.querySelector(sel); if (!e) return null; const r = e.getBoundingClientRect();
    return { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height) }; };
  return { scrollWidth: de.scrollWidth, clientWidth: de.clientWidth,
    appHeaders: document.querySelectorAll('#scenarios-app .app-header').length,
    viewer: box('#scenarios-app .viewer-main'), info: box('#scenarios-app aside[aria-label="scenario info"]'),
    stage: box('#scenarios-app .map-stage'), bar: box('#scenarios-app .viewer-bar') };
})()`;
let failed = false;
await send("Page.enable");
for (const width of widths) {
  await send("Emulation.setDeviceMetricsOverride", { width, height: 800, deviceScaleFactor: 1, mobile: width < 600 });
  await send("Page.navigate", { url: `http://127.0.0.1:${port}/` });
  await sleep(800);
  await evaluate(`document.querySelector('[data-screen="scenarios"]').click()`);
  await sleep(300);
  await evaluate(`document.querySelector('#scenarios-app [data-open]').click()`);
  await sleep(1200);
  const m = await evaluate(MEASURE);
  const shot = await send("Page.captureScreenshot", { format: "png" });
  writeFileSync(join(outDir, `scenarios-${width}.png`), Buffer.from(shot.result.data, "base64"));
  const ok = m.scrollWidth <= m.clientWidth && m.appHeaders === 0;
  failed ||= !ok;
  console.log(`${width}px ${ok ? "ok" : "FAIL"} ${JSON.stringify(m)}`);
  // the zoom on one cell that holds individuals (a recording of format 2): the list and the sample note must be there
  const cell = firstCensusCell(recording);
  if (cell !== null) {
    await evaluate(`(() => {
      document.querySelector('#scenarios-app [aria-label="show whole map"]').click();
      const key = () => { const e = new KeyboardEvent('keydown', { key: 'Enter', shiftKey: true, bubbles: true, cancelable: true });
        document.querySelector('#scenarios-app [role="gridcell"][data-row="${cell[0]}"][data-col="${cell[1]}"]').dispatchEvent(e); };
      key(); key(); })()`);
    await sleep(800);
    const z = await evaluate(`(() => { const s = document.querySelector('#scenarios-app section[aria-label="individuals"]');
      const n = document.querySelector('#scenarios-app [aria-label="sample note"]');
      return { individuals: s ? s.querySelectorAll('li[data-kind]').length : 0, note: n ? n.textContent : null,
        scrollWidth: document.documentElement.scrollWidth, clientWidth: document.documentElement.clientWidth }; })()`);
    const shotZ = await send("Page.captureScreenshot", { format: "png" });
    writeFileSync(join(outDir, `scenarios-${width}-zoom.png`), Buffer.from(shotZ.result.data, "base64"));
    const zok = z.individuals > 0 && z.scrollWidth <= z.clientWidth;
    failed ||= !zok;
    console.log(`${width}px zoom on cell ${cell} ${zok ? "ok" : "FAIL"} ${JSON.stringify(z)}`);
  }
}
ws.close();
proc.kill();
server.close();
process.exit(failed ? 1 : 0);

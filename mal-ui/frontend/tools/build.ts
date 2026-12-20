// Reproducible build: bundles src/main.ts into dist/main.js and copies the static page.
import { build } from "esbuild";
import { existsSync } from "node:fs";
import { cp, mkdir, rm } from "node:fs/promises";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("..", import.meta.url));
const dist = `${root}dist`;
// mal-ui/scenarios: the Scenarios tab's catalogue, report and recordings (versioned in the repo). Skipped when absent.
const scenarios = fileURLToPath(new URL("../../scenarios", import.meta.url));
await rm(dist, { recursive: true, force: true });
await mkdir(dist, { recursive: true });
await build({
  entryPoints: [`${root}src/main.ts`],
  outfile: `${dist}/main.js`,
  bundle: true,
  format: "esm",
  target: "es2022",
  platform: "browser",
  minify: false,
  sourcemap: false,
  logLevel: "info",
});
await cp(`${root}static`, dist, { recursive: true });
if (existsSync(scenarios)) await cp(scenarios, `${dist}/scenarios`, { recursive: true });

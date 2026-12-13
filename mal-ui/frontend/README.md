# mal-ui frontend

Strict TypeScript, no framework. Contract: `../docs/ui-contract.md` (section 3 IPC, section 4 DOM).

| File | Role |
|---|---|
| `src/view.ts` | Pure zoom/view logic (which cells the view holds). |
| `src/options.ts` | Launch form fields, defaults, help texts and in-form validation. |
| `src/backend.ts` | `Backend` interface, `TauriBackend` (`invoke` + `listen("sim-update")`) and `MockBackend` (in memory, same rules as the contract). |
| `src/ui.ts` | The DOM of section 4 (`mount`), controls offered by state. |
| `src/main.ts` | Entry point: mock when `?mock=1` or when there is no Tauri. |
| `static/` | `index.html` and `style.css`, copied to `dist/`. |

## Commands

```bash
npm ci               # install the pinned dependencies (package-lock.json)
npm test             # node:test, linkedom as the DOM (no browser)
npm run typecheck    # tsc --noEmit
npm run build        # esbuild -> dist/ (main.js, index.html, style.css); Tauri serves dist as frontendDist
```

## See the page without the engine

```bash
npm run build && npx --yes serve dist    # or any static server, then open  /?mock=1
```

`?mock=1` (also the default outside Tauri) uses the simulated backend; `&tick=<ms>` sets the milliseconds per simulated
day (default 200). Known regions of the mock: `ghana`, `accra-coastal-test`, `synth-10x10` (others need a `bbox`).

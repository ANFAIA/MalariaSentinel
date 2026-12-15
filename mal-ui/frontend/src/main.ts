import { createBackend } from "./backend.ts";
import { createDataBackend } from "./data-backend.ts";
import { mountDataScreen } from "./data-screen.ts";
import { mount } from "./ui.ts";

const hasTauri = "__TAURI_INTERNALS__" in window;
const backend = await createBackend(window.location.search, hasTauri);
const root = document.getElementById("app");
if (root === null) throw new Error("#app is missing from index.html");
mount(document, root, backend);

// The Data screen (mal-ui-datos) sits beside the simulation: its own backend, its own page, switched from the bar.
const dataRoot = document.getElementById("data-app");
if (dataRoot === null) throw new Error("#data-app is missing from index.html");
mountDataScreen(document, dataRoot, await createDataBackend(hasTauri));

const screens = {
  simulation: { page: root, button: document.querySelector<HTMLElement>('[data-screen="simulation"]') },
  data: { page: dataRoot, button: document.querySelector<HTMLElement>('[data-screen="data"]') },
} as const;
for (const [name, screen] of Object.entries(screens)) {
  screen.button?.addEventListener("click", () => {
    for (const [other, s] of Object.entries(screens)) {
      const active = other === name;
      if (active) s.page.removeAttribute("hidden");
      else s.page.setAttribute("hidden", "");
      s.button?.setAttribute("aria-pressed", String(active));
    }
  });
}

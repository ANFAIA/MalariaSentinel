import { createBackend } from "./backend.ts";
import { mount } from "./ui.ts";

const hasTauri = "__TAURI_INTERNALS__" in window;
const backend = await createBackend(window.location.search, hasTauri);
const root = document.getElementById("app");
if (root === null) throw new Error("#app is missing from index.html");
mount(document, root, backend);

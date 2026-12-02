import { mount } from "svelte";
import "./styles/tokens.css";
import "./styles/app.css";
import "./lib/touch";
import App from "./App.svelte";
import { startCopy } from "./lib/offline/link.svelte";
import { guardUnsent } from "./lib/outbox";

document.getElementById("unstarted")?.remove();
guardUnsent(window);
// The app has its copy of the library at hand before the first question.
await startCopy();
mount(App, { target: document.getElementById("app")! });

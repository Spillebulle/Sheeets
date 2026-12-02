import { mount } from "svelte";
import "./styles/tokens.css";
import "./styles/app.css";
import "./lib/touch";
import App from "./App.svelte";
import { guardUnsent } from "./lib/outbox";

document.getElementById("unstarted")?.remove();
guardUnsent(window);
mount(App, { target: document.getElementById("app")! });

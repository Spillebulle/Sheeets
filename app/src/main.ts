import { mount } from "svelte";
import "./styles/tokens.css";
import "./styles/app.css";
import App from "./App.svelte";

document.getElementById("unstarted")?.remove();
mount(App, { target: document.getElementById("app")! });

import { mount } from "svelte";
import "./styles/tokens.css";
import "./styles/app.css";
import "./lib/touch";
import App from "./App.svelte";
import { startCopy } from "./lib/offline/link.svelte";
import { guardUnsent } from "./lib/outbox";
import { askEarly } from "./lib/early";
import { startSender } from "./lib/piece/sender.svelte";

document.getElementById("unstarted")?.remove();
guardUnsent(window);
// The app has its copy of the library at hand before the first question.
// Not mounted before it: in the app every request goes through the copy once
// it is up (`way.fetch`), and one sent past it would miss what was said here
// with no network, the unsent pieces and edits among it.
await startCopy();
// The library's questions go out now, beside the app's first one (`lib/early.ts`).
askEarly();
// Edits kept on the device for a piece not open are sent without opening it.
startSender();
mount(App, { target: document.getElementById("app")! });

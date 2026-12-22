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
// The font asked for now, not when the first text is laid out: with the
// library's questions sent early its rows were in the page at 888 ms on the
// owner's tablet, and painted only at 1,250 ms, after the 658 KB font asked
// for at 825 ms had come and been read (2026-12-11).
document.fonts?.load?.('1em "Archivo"').catch(() => {});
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
// Sound packs chosen in Settings: a download that was going on carried on, new or changed sounds fetched
// (`soundpacks.svelte.ts`); well after the start, and nothing of it loaded where nothing was chosen.
if (/"(packs":\["|all":true)/.test(localStorage.getItem("sheeets.soundpacks") ?? "")) {
  setTimeout(() => { void import("./lib/soundpacks.svelte").then((m) => m.startPacks()).catch(() => {}); }, 20_000);
}

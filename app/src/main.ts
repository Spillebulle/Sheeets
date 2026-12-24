import { mount } from "svelte";
import "./styles/tokens.css";
import "./styles/app.css";
import "./lib/touch";
import App from "./App.svelte";
import { startCopy } from "./lib/offline/link.svelte";
import { followLocal, localBack } from "./lib/offline/localkeep";
import { theSafe } from "./lib/offline/safe";
import { guardUnsent } from "./lib/outbox";
import { firstScreen, otherScreens } from "./lib/screens.svelte";
import { route } from "./lib/client.svelte";
import { askEarly, firstOf, readCopy } from "./lib/early";
import { showPresses } from "./lib/pressed";
import { noStrayCaret } from "./lib/caret";
import { startSender } from "./lib/piece/sender.svelte";

document.getElementById("unstarted")?.remove();
// The font asked for now, not when the first text is laid out: with the
// library's questions sent early its rows were in the page at 888 ms on the
// owner's tablet, and painted only at 1,250 ms, after the 658 KB font asked
// for at 825 ms had come and been read (2026-12-11).
document.fonts?.load?.('1em "Archivo"').catch(() => {});
// In the app: who is signed in and the edits not sent are in files of its own too, and come back from them.
const safe = theSafe();
if (safe) {
  if (await localBack(safe)) { location.reload(); await new Promise(() => {}); }
  followLocal(safe);
}
guardUnsent(window);
showPresses();
noStrayCaret();
// The app has its copy of the library at hand before the first question.
// Not mounted before it: in the app every request goes through the copy once
// it is up (`way.fetch`), and one sent past it would miss what was said here
// with no network, the unsent pieces and edits among it.
const screen = firstScreen(route.parts[0]);
await startCopy(firstOf());
// The library's questions go out now, beside the app's first one (`lib/early.ts`).
askEarly();
// Edits kept on the device for a piece not open are sent without opening it.
startSender();
await Promise.all([readCopy(), screen]);
mount(App, { target: document.getElementById("app")! });
requestAnimationFrame(() => setTimeout(otherScreens, 0));
// Sound packs chosen in Settings: a download that was going on carried on, new or changed sounds fetched
// (`soundpacks.svelte.ts`); well after the start, and nothing of it loaded where nothing was chosen.
if (/"(packs":\["|all":true)/.test(localStorage.getItem("sheeets.soundpacks") ?? "")) {
  setTimeout(() => { void import("./lib/soundpacks.svelte").then((m) => m.startPacks()).catch(() => {}); }, 20_000);
}

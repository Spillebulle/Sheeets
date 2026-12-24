// The device's copy of the library opened while the app's code is still being read (`src/lib/offline/shelf.ts` takes it
// over): opening it cold is what the first screen waited for.  Only in the app, and only where it is there already.
(function () {
  if (!("__TAURI_INTERNALS__" in window)) return;
  try {
    var opening = indexedDB.open("sheeets", 1);
    opening.onupgradeneeded = function (e) {
      if (e.dataLoss && e.dataLoss !== "none") window.__lost = e.dataLoss + ": " + (e.dataLossMessage || "");
      opening.transaction.abort();
    };
    window.__shelf = opening;
    // And what was said here that the server does not know, from the app's own files (`src/lib/offline/guard.ts`).
    var said = window.__TAURI_INTERNALS__.invoke("safe_heads", { space: "said" });
    said.catch(function () {});
    window.__safe = { said: said };
  } catch (e) { /* opened later, as it was */ }
})();

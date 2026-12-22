// The device's copy of the library opened while the app's code is still being read (`src/lib/offline/shelf.ts` takes it
// over): opening it cold is what the first screen waited for.  Only in the app, and only where it is there already.
(function () {
  if (!("__TAURI_INTERNALS__" in window)) return;
  try {
    var opening = indexedDB.open("sheeets", 1);
    opening.onupgradeneeded = function () { opening.transaction.abort(); };
    window.__shelf = opening;
  } catch (e) { /* opened later, as it was */ }
})();

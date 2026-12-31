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
    // What came of it, never the request itself: while the above is being undone a request already says that it is done and
    // hands out a connection, which is refused everything (80 of 240 starts after a loss, 2027-01-01).
    window.__shelf = new Promise(function (resolve) {
      opening.onsuccess = function () { resolve(opening.result); };
      opening.onerror = function () { resolve(null); };
    });
    // And what was said here that the server does not know, from the app's own files (`src/lib/offline/guard.ts`), and
    // who is signed in and the edits not sent (`localkeep.ts`).
    window.__safe = {};
    ["said", "dear"].forEach(function (space) {
      var heads = window.__TAURI_INTERNALS__.invoke("safe_heads", { space: space });
      heads.catch(function () {});
      window.__safe[space] = heads;
    });
  } catch (e) { /* opened later, as it was */ }
})();

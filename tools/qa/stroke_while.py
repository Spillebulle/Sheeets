"""app's save-places-walk.mjs with only what is asked of its case "other" looked at closer: a stroke made while another device's pages are on their way.

    python tools/qa/stroke_while.py <save-places-walk.mjs> <the same, to write>

Prints, for each stroke that never reaches the server, what the pen did and what the device held.
"""
import sys
s = open(sys.argv[1], encoding="utf8").read()
def put(a, b):
    global s
    assert s.count(a) == 1, a
    s = s.replace(a, b)
put('const p = await context.newPage();', '''await context.addInitScript(() => { window.__pen = []; for (const k of ["pointerdown", "pointerup", "pointercancel", "lostpointercapture", "gotpointercapture"]) addEventListener(k, (e) => window.__pen.push([k.slice(7) || k, e.pointerType, e.pointerId, Math.round(performance.now()), (e.target.closest?.(".spot,.pages,.viewer,.tools")?.className ?? e.target.tagName).toString().slice(0, 30)]), true); });
  const p = await context.newPage();''')
put('const old = await without(), d = await write(); await wrote(', '''const t0 = await p.evaluate(() => performance.now()), old = await without(), d = await write(), look = () => p.evaluate(() => [Math.round(performance.now()), document.querySelectorAll(".spot.seen svg.marks path").length, document.querySelectorAll(".spot.seen .page svg path.live, .spot.seen svg.live path, .spot.seen .live").length, document.querySelector('[aria-label^="Undo"]')?.disabled ?? null, Object.keys(localStorage).filter((k) => /unsent|queue|pending|annot/.test(k)).join()]);
      const seen = [await look()]; for (let k = 0; k < 5; k++) { await wait(900); seen.push(await look()); } const sent = (await stored()).filter((m) => !before.some((o) => o.id === m.id)).length; if (!sent) bad++; console.log(`STROKE ${sent ? "kept" : "LOST"} piece=${piece} began=${Math.round(t0)} ${old ? "old" : "new"} page; pen ${JSON.stringify(await p.evaluate(() => window.__pen.slice(-8)))} look ${JSON.stringify(seen)}`);
      await wrote(''')
open(sys.argv[2], "w", encoding="utf8", newline="").write(s)

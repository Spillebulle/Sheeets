<script lang="ts">
  // One screen for a piece, or for a set list, with three modes: Play, Edit
  // and Check (the one-screen plan).  It holds the piece (`Entries`), the one
  // set of pages (`PageStack`), the stand (`Stand`), which stays mounted in
  // every mode so that Play comes back where it was, and Edit (`EditSurface`,
  // on the desk's page), kept once it is opened.  Changing mode replaces the
  // address and mounts nothing of the page: no fetch, no redraw.  The desk's
  // page is drawn and laid out, hidden, while Play shows the stand, so that
  // Edit only shows it.
  //
  // Until Task 14 the 0.6.2 doubts screen opens over it for Check, under
  // this screen's bar.
  import { tick, untrack } from "svelte";
  import { api, go, replaceRoute } from "../lib/client.svelte";
  import { offer, until } from "../lib/measure.svelte";
  import { relative } from "../lib/time";
  import { loadBookmark, saveBookmark } from "../lib/viewer";
  import { Editing } from "../lib/piece/editing.svelte";
  import type { EditSession } from "../lib/piece/editsession.svelte";
  import { Entries } from "../lib/piece/entries.svelte";
  import { centreOf, deskPage, deskZoomOf, scrollFor, storedOf, type PlayPlace } from "../lib/piece/handover";
  import { modeKey, modesFor, settledMode } from "../lib/piece/modes";
  import { addressOf, type Mode, type PieceRoute } from "../lib/piece/route";
  import Ask from "../components/edit/Ask.svelte";
  import EditSurface from "../components/piece/EditSurface.svelte";
  import type { Side } from "../components/piece/EditPanels.svelte";
  import MoreMenu from "../components/piece/MoreMenu.svelte";
  import PageStack from "../components/piece/PageStack.svelte";
  import PieceBar from "../components/piece/PieceBar.svelte";
  import Stand from "../components/piece/Stand.svelte";
  import Review from "./Review.svelte";

  let { route }: { route: PieceRoute } = $props();

  // The screen is keyed by the piece or the set list (App.svelte): what is
  // opened is fixed for its life, the mode is not.
  const opened = untrack(() => route);
  const entries = new Entries(api, opened.kind === "piece"
    ? { pieceId: opened.pieceId, versionId: opened.version || undefined }
    : { setlistId: opened.setlistId, entry: opened.entry });
  // One edit session for each piece edited and one autosave for each piece (`editing.svelte.ts`).
  const editing = new Editing(api, entries, opened.kind === "piece" ? opened.pieceId : "");

  let stand: ReturnType<typeof Stand> | undefined = $state();
  let stack: ReturnType<typeof PageStack> | undefined = $state();
  let surface: ReturnType<typeof EditSurface> | undefined = $state();
  let deskZoom = $state(1);
  let said = $state("");
  let side = $state<Side | null>(null);
  let inset = $state<{ top: number; bottom: number } | null>(null);
  /** The page of the reading the desk shows, or will when Edit is entered. */
  let deskAt = $state(1);
  let session = $state.raw<EditSession | null>(null);

  const at = $derived(stand?.place().entry ?? 0);
  const entry = $derived(entries.list[at] ?? null);
  // A piece's own row is asked for when the screen is made, so that Edit and
  // Check opened from a link mount at once, not after Play's open (Task 9 fix round 1).
  const piece = $derived(entry?.piece ?? (opened.kind === "piece" ? entries.row : null));
  const modes = $derived<Mode[]>(piece ? modesFor(piece) : ["play"]);
  // The mode shown: the one asked for, or Play where the piece does not offer
  // it.  A piece's mode is taken as asked until its row says otherwise; a set
  // list's entry is Play until it is here.
  const mode = $derived<Mode>(piece ? settledMode(route.mode, piece) : opened.kind === "piece" ? route.mode : "play");
  const pieceId = $derived(piece?.id ?? (opened.kind === "piece" ? opened.pieceId : ""));
  const autosave = $derived(entry ? editing.saves.get(entry.pieceId) ?? null : null);
  $effect(() => () => { editing.close(); entries.close(); });
  const doubt = $derived(route.kind === "piece" ? route.doubt : "");

  const addressFor = (to: Mode): string => (route.kind === "piece"
    ? addressOf({ ...route, mode: to, doubt: to === route.mode ? route.doubt : "", version: to === "play" ? route.version : "" })
    : addressOf({ ...route, entry: at, mode: to }));

  // A mode asked for that the piece does not offer: the address says Play.
  // (A set list's `play/s1` stays as it is: only a change of mode is replaced.)
  $effect(() => {
    if (piece && mode !== route.mode) untrack(() => replaceRoute(addressFor(mode)));
  });

  /** The bar last seen on the reading, as the drawing numbers its bars. */
  function bookmarkBar(): number | null {
    const stored = pieceId ? loadBookmark(pieceId)?.bar ?? null : null, d = entry?.drawing;
    if (stored === null || !d) return null;
    const origins = [...d.shown.values()][0]?.origins ?? [], k = origins.indexOf(stored);
    return k < 0 ? stored : k;
  }
  // The desk's page follows Play's, so that entering Edit only shows it.
  // Making it ready lays a whole Verovio page out in the document, the cost
  // Play turns pictures to avoid, so it is done only once Play has stood
  // still (STILL_MS with no turn or zoom), when the browser is idle, and
  // never with a finger or the mouse down: not 400 ms after every turn, where
  // it fell on the next one (review, Task 12 fix round 1; figures in NOTES.md).
  // Edit entered sooner than that draws its page in the change instead.  On
  // the original, it is the page of the bar last seen.
  const STILL_MS = 1000;
  const place = $derived<PlayPlace | null>(stand?.place() ?? null);
  let down = 0;
  $effect(() => {
    const press = () => { down++; }, lift = () => { down = Math.max(0, down - 1); };
    const all = (e: PointerEvent) => { if (!e.buttons) down = 0; };
    addEventListener("pointerdown", press, true);
    addEventListener("pointerup", lift, true);
    addEventListener("pointercancel", lift, true);
    addEventListener("pointerover", all, true);
    return () => {
      removeEventListener("pointerdown", press, true); removeEventListener("pointerup", lift, true);
      removeEventListener("pointercancel", lift, true); removeEventListener("pointerover", all, true);
    };
  });
  $effect(() => {
    const p = place, d = entry?.drawing;
    if (!p || !d || (mode !== "play" && session)) return;
    void d.starts; void d.pages;
    let timer: ReturnType<typeof setTimeout> | undefined, idle = 0;
    const ready = () => untrack(() => {
      const to = Math.min(Math.max(1, deskPage(p, d.starts, bookmarkBar())), Math.max(1, d.pages));
      // as large as Play's, already: a page laid out again at another width at the change was most of it
      const zoom = mode === "play" ? deskZoomOf(p.surface === "score" ? p.zoom : { z: 1, x: 0, y: 0 }) : deskZoom;
      if (to === deskAt && zoom === deskZoom) return;
      deskAt = to; deskZoom = zoom;
      performance.mark?.("sheeets-desk-made-ready");
    });
    const whenIdle = () => {
      if (down) { timer = setTimeout(whenIdle, 250); return; }
      if (typeof requestIdleCallback !== "function") { ready(); return; }
      idle = requestIdleCallback(() => { idle = 0; if (down) timer = setTimeout(whenIdle, 250); else ready(); }, { timeout: 2000 });
    };
    timer = setTimeout(whenIdle, STILL_MS);
    return () => { clearTimeout(timer); if (idle) cancelIdleCallback(idle); };
  });
  // Edit's session, and Edit itself mounted, resting: at once when Edit is
  // wanted, otherwise once Play has shown its page and the device is idle, so
  // that entering Edit later only shows it.  Another piece of a set list has
  // its own.
  $effect(() => {
    const e = entry;
    untrack(() => { if (e && session && session !== editing.session(e.pieceId)) session = editing.session(e.pieceId); });
  });
  $effect(() => {
    const e = entry;
    if (!e?.drawing || !e.version || session || !modes.includes("edit")) return;
    if (mode === "edit") { untrack(() => { session = editing.sessionOf(e); }); return; }
    let idle = 0;
    const later = setTimeout(() => {
      const make = () => untrack(() => { if (!session && entry === e) session = editing.sessionOf(e); });
      idle = typeof requestIdleCallback === "function" ? requestIdleCallback(make, { timeout: 3000 }) : (make(), 0);
    }, 1500);
    return () => { clearTimeout(later); if (idle) cancelIdleCallback(idle); };
  });

  // Changing mode hands the place on.  Into Edit: the stand let go, the desk
  // on the page Play showed, as large, with the same music in the middle.
  // Out of Edit: the queue left to run, and Play on the bar Edit left where
  // its page is not on the stand already.  Every change sends what is unsent.
  let was: Mode = "play";
  $effect(() => {
    const now = mode;
    untrack(() => {
      if (now === was) return;
      if (was === "play") stand?.leave();
      if (now === "edit") toDesk();
      if (was === "edit") fromDesk(now);
      if (now === "play" && was === "check") entries.caughtUp(at).catch(() => {});
      if (pieceId) void editing.flush(pieceId);
      was = now;
    });
  });

  // A doubt or bar a link names opens Edit there, every time one is asked
  // for: Check's "Correct this bar" after Edit was entered before too (F14;
  // review, Task 12 fix round 1).  Once for each link: leaving Edit forgets it.
  let doubtOpened = "";
  $effect(() => {
    const d = doubt, s = surface, inEdit = mode === "edit";
    if (!inEdit) { doubtOpened = ""; return; }
    if (!s || !d || d === doubtOpened) return;
    untrack(() => { doubtOpened = d; void s.toDoubt(d); });
  });

  function toDesk() {
    const p = stand?.place(), d = entry?.drawing, box = stack?.scrollBox(), rect = stack?.standRect();
    if (!p) return;
    if (d) deskAt = Math.min(Math.max(1, deskPage(p, d.starts, bookmarkBar())), Math.max(1, d.pages || 1));
    const middle = p.surface === "score" && box && rect ? centreOf(p.zoom, { width: box.clientWidth, height: box.clientHeight }, rect) : { fx: 0, fy: 0 };
    deskZoom = deskZoomOf(p.surface === "score" ? p.zoom : { z: 1, x: 0, y: 0 });
    if (entry?.drawing && entry.version && !session) session = editing.sessionOf(entry);
    // The page drawn and laid out for this is the one shown, in this frame:
    // Edit's own page from last time would be drawn again first.
    if (session && d) {
      session.view = d.view;
      const ready = d.isFresh(deskAt) ? d.now(deskAt) : null;
      if (ready) session.seen(ready);
    }
    tick().then(() => {
      const scroller = stack?.scrollBox(), page = stack?.pageEl();
      if (!scroller || !page) return;
      const to = scrollFor(middle, { width: scroller.clientWidth, height: scroller.clientHeight }, { width: page.offsetWidth, height: page.offsetHeight });
      scroller.scrollLeft = to.left; scroller.scrollTop = to.top;
    });
  }

  function fromDesk(now: Mode) {
    const left = surface?.leave() ?? { measure: null };
    const shownPreview = session?.preview ?? null;
    if (shownPreview) deskAt = shownPreview.page;
    const p = stand?.place();
    if (now !== "play" || left.measure === null || !shownPreview || !p || !entry) return;
    const stored = storedOf(shownPreview.origins, left.measure);
    if (p.surface === "score") {
      const page = entry.drawing?.pageOf(left.measure) ?? shownPreview.page;
      if (page !== p.page && !(p.two && page === p.page + 1)) stand?.goToBar(at, stored);
    } else {
      if (pieceId) { const b = loadBookmark(pieceId); if (b) saveBookmark(pieceId, { ...b, bar: stored }); }
      if ((shownPreview.scan_pages[left.measure] ?? p.page) !== p.page) stand?.goToBar(at, stored);
    }
  }

  function onmode(to: Mode) {
    if (to === mode || !modes.includes(to)) return;
    replaceRoute(addressFor(to));
  }
  function onback() {
    stand?.leave();
    void editing.flushAll();
    go(entries.setlistId ? `setlists/${entries.setlistId}` : "library");
  }
  function onkeydown(e: KeyboardEvent) {
    const to = modeKey(e, mode === "edit");
    if (!to) return;
    e.preventDefault();
    onmode(to);
  }

  /** The stand's pages, given the mode's extras for each leaf. */
  const perPage = (leaf: number) => stand!.perPage(leaf);
  const layout = $derived(stand?.layout());
  // The desk's page: Edit's own while it edits, the drawing's otherwise.
  const desk = $derived(entry?.drawing && stand ? {
    page: mode === "edit" && session?.preview ? session.preview.page : deskAt, drawing: entry.drawing,
    preview: mode === "edit" ? session?.preview ?? null : null,
    extras: { ...stand.deskSize(), edit: mode === "edit" && surface ? surface.editing() : null },
  } : null);
  const line = $derived(autosave?.line ?? "Saved");

  // The measuring run's mode change: Play and Edit are this screen's.
  const deskShown = () => !!document.querySelector(".piece[data-piece-mode='edit'] .spot.desk-row .page:not([data-drawn='0'])");
  const standShown = () => !!document.querySelector(".piece[data-piece-mode='play'] .spot.seen .page:not([data-drawn='0']), .piece[data-piece-mode='play'] .spot.seen .paper canvas");
  $effect(() => offer({
    mode: async (to) => { onmode(to); await until(to === "edit" ? deskShown : to === "play" ? standShown : () => true, "The mode change"); },
    noop: async () => {},
  }));
</script>

<svelte:window {onkeydown} />

{#snippet more(close: () => void)}
  {#if piece}
    <MoreMenu {piece} version={entry?.version ?? null} onclose={close} onsaid={(text) => (said = text)} onerror={(why) => (said = why)}
      ondeleted={() => go(entries.setlistId ? `setlists/${entries.setlistId}` : "library")} />
  {/if}
{/snippet}

{#snippet bar(play: { tools: import("svelte").Snippet; sub: string } | null)}
  <PieceBar title={entry?.title ?? piece?.title ?? ""} sub={play ? (line === "Saved" ? play.sub : `${play.sub} · ${line}`) : said} {mode} {modes} {onmode} {onback}
    tools={play?.tools} more={piece ? more : undefined} overlay={!!play} />
{/snippet}
{#snippet editBar(edit: { tools: import("svelte").Snippet; sub: string })}
  <PieceBar title={entry?.title ?? piece?.title ?? ""} sub={edit.sub || said} {mode} {modes} {onmode} {onback} tools={edit.tools} more={piece ? more : undefined} />
{/snippet}

<div class="piece" data-piece-mode={mode} data-entry={at} data-version={entry?.versionId ?? ""} data-unsent={autosave?.changes ? "1" : "0"} data-save-line={autosave?.line ?? "Saved"}
  data-drawings={entries.list.filter((e) => e.drawing).length}
  data-shown-page={place?.page ?? ""} data-zoom={Math.round((place?.zoom.z ?? 1) * 100)}>
  <Stand bind:this={stand} {entries} {stack} active={mode === "play"} opens={mode !== "check"} {bar}>
    {#if layout}
      <PageStack bind:this={stack} drawing={layout.drawing} arrangement={mode === "edit" ? "desk" : "stand"} leaves={layout.leaves} list={layout.list} screen={layout.screen}
        half={layout.half} fold={layout.fold} zoom={layout.zoom} bind:deskZoom {perPage} {desk} {inset} />
    {/if}
  </Stand>

  {#if session && autosave && piece && entry?.drawing}
    <EditSurface bind:this={surface} {session} {autosave} {piece} prefs={entries.prefsAll} active={mode === "edit"} bind:side drawing={entry.drawing}
      sheet={() => stack?.deskSheetOf() ?? null} page={deskAt} {doubt} hasCheck={modes.includes("check")} bind:zoom={deskZoom} bind:inset head={editBar} {onmode}
      onsave={() => void editing.flush(pieceId)} />
  {:else if mode === "edit"}
    <div class="over">{@render editBar({ tools: noTools, sub: "" })}<p class="gate">Opening…</p></div>
  {/if}

  {#if mode === "check" && pieceId}
    <div class="over">
      {@render bar(null)}
      <div class="old"><Review {pieceId} /></div>
    </div>
  {/if}
  {#if said && mode === "play"}<button class="said" onclick={() => (said = "")}>{said}</button>{/if}
  {#if editing.asking}
    {@const q = editing.asking}
    <div class="asking">
      <Ask question={{ title: "Another device saved this piece", fields: [], done: "Put mine on top",
        hint: `${q.changes} ${q.changes === 1 ? "change" : "changes"} made here ${relative(q.at / 1000)} are not in its version, and some of the same bars were changed there.`,
        more: [["Drop mine and keep the other device's", { which: "discard" }]], go: (v) => q.answer(v.which === "discard" ? "discard" : "on-top") }} onclose={q.dismiss} />
    </div>
  {/if}
</div>

{#snippet noTools()}{/snippet}

<style>
  .piece { position: fixed; inset: 0; z-index: 40; background: var(--backdrop); }
  /* The 0.6.2 doubts screen fills the room under the bar: a transformed box
     is what its fixed position is measured from.  Its own way to the other
     screens is this bar's now. */
  .over { position: absolute; inset: 0; z-index: 30; display: flex; flex-direction: column; background: var(--backdrop); }
  .old { position: relative; flex: 1; min-height: 0; transform: translateZ(0); }
  .old :global(.modes) { display: none; }
  .gate { flex: 1; margin: 0; display: grid; place-content: center; color: var(--text-muted); }
  .said { position: absolute; left: 50%; transform: translateX(-50%); bottom: 14px; z-index: 9; max-width: calc(100% - 24px); padding: 10px 16px;
    border-radius: 999px; border: 1px solid var(--line-popover); background: var(--popover); color: var(--text); font: var(--text-control) var(--font-ui); cursor: pointer; }
  .asking { position: absolute; left: 0; right: 0; bottom: 0; z-index: 60; }
  /* What Play puts over its pages is Play's alone. */
  .piece :global(.viewer.resting > .pill) { display: none; }

  /* (the 0.6.2 screen under the bar keeps its own) */
  .piece :global(.vbtn:not(.old .vbtn)) { flex: none; min-width: 48px; height: 48px; padding: 0 10px; border: 1px solid transparent; border-radius: var(--r-tool);
    background: transparent; color: var(--text); display: inline-flex; align-items: center; justify-content: center; gap: 8px;
    font: 600 var(--text-body) var(--font-ui); cursor: pointer; text-decoration: none; }
  .piece :global(.vbtn:not(.old .vbtn):hover) { background: var(--control-hover); }
  .piece :global(.vbtn.on:not(.old .vbtn)) { background: var(--control-active); color: var(--text-strong); border-color: var(--accent-dim); }
  .piece :global(.vbtn.solid:not(.old .vbtn)) { background: var(--accent); color: var(--accent-ink); padding: 0 18px; }
  .piece :global(.vbtn.text:not(.old .vbtn)) { padding: 0 14px; border-color: var(--line); font-weight: 500; }
  .piece :global(.vbtn.danger:not(.old .vbtn)) { color: var(--critical); }
  .piece :global(.vbtn.small:not(.old .vbtn)) { min-width: 44px; height: 44px; }
  .piece :global(.vbtn:not(.old .vbtn):disabled) { opacity: .35; cursor: not-allowed; }
</style>

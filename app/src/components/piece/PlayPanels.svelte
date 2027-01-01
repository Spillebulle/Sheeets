<script lang="ts" module>
  export type Panel = null | "view" | "goto" | "list" | "layers" | "stamps" | "unplaced" | "history";
</script>

<script lang="ts">
  // Play's panels: how the page is shown (the viewer's settings, at the level
  // chosen), going to a page or a bar, the set list, the layers, the history
  // of the markings, and the markings with no bar.  Moved from the 0.6.2
  // viewer, bodies kept; and the screen kept awake, which the settings say.
  import { following } from "../../lib/after.svelte";
  import { Eraser, Eye, EyeOff, Hand, Highlighter, Layers, Palette, PenLine, Scaling, Spline, Stamp as StampIcon, TextCursorInput, Trash2, Type, X } from "@lucide/svelte";
  import { api, shell } from "../../lib/client.svelte";
  import { setFull } from "../../lib/fullscreen";
  import { ordered, position, type Action, type ActionKind, type Hint } from "../../lib/history";
  import { place, type Marking, type Placed } from "../../lib/marks";
  import { levelOf, withLevel, withValues, type Key, type Overrides, type Prefs, type Scope } from "../../lib/prefs";
  import { savePrefs } from "../../lib/prefstore";
  import { spanDef, stampDef } from "../../lib/stamps";
  import { LAYERS, leafOf, type Leaf, type Settings } from "../../lib/viewer";
  import type { Entries, Entry } from "../../lib/piece/entries.svelte";
  import { paperOf } from "../../lib/piece/papers";
  import { barNamed, barsNamed, type Places } from "../../lib/piece/places.svelte";
  import ViewerPrefs from "../viewer/ViewerPrefs.svelte";
  import Toggle from "../Toggle.svelte";

  let { panel = $bindable(), trying = $bindable(), settings = $bindable(), told = $bindable(), entries, entry, leaf, all, shown, picked, unplaced,
    places, awakeWanted, low, pagesOf, itemsOf, remap, syncSoon, syncAll, onjump, onrelayer, onstop, ondeselect, onact }: {
    panel: Panel; trying: number | null; settings: Settings; told: string;
    entries: Entries; entry: Entry | null; leaf: Leaf | null; all: Leaf[]; shown: number[];
    picked: { p: Placed; leaf: number } | null; unplaced: Marking[]; places: Places;
    /** Whether the settings in force ask for the screen to stay on. */
    awakeWanted: boolean;
    /** Something is being drawn: the panel stands over the tray. */
    low: boolean;
    pagesOf: (e: Entry) => number; itemsOf: (l: Leaf) => Placed[];
    remap: (change: () => void | Promise<void>) => Promise<void>;
    syncSoon: (key: string) => void; syncAll: () => void;
    onjump: (leaf: number) => void; onrelayer: (layer: string) => void; onstop: () => void; ondeselect: () => void;
    onact: (entry: number, added: Marking[], removed: Marking[], hint?: Hint, page?: number | null) => void;
  } = $props();

  const setlistId = $derived(entries.setlistId);
  let level = $state<"common" | "setlist" | "piece">("common");
  let gotoPage = $state(""), gotoBar = $state("");
  let onlyThisPage = $state(false);
  let historyList: HTMLElement | undefined = $state();
  const pagesShown = $derived(shown.map((i) => all[i]).filter((l) => l.kind === "page").map((l) => (l as { page: number }).page));

  // ---------------------------------------------------------------- settings

  // The level the settings panel is setting: common, this set list, this piece.
  const scopeNow = $derived<Scope | null>(level === "common" ? { level: "common" }
    : level === "setlist" ? (setlistId ? { level: "setlist", id: setlistId } : null)
    : entry ? { level: "piece", id: entry.pieceId } : null);

  /** Set one setting at the level chosen (or, with `undefined`, inherit it
   *  again).  It is in force at once and sent behind; the player stays on
   *  the same music while what is turned through changes. */
  const setPref = (key: Key, value: Prefs[Key] | undefined) => setPrefs({ [key]: value } as Overrides);
  // What has been pressed and is still being laid out: a second press adds to
  // it, and the panel shows it at once.
  let coming: typeof entries.prefsAll | null = $state.raw(null);
  function setPrefs(values: Overrides) {
    const scope = scopeNow;
    if (!scope) return;
    const before = coming ?? entries.prefsAll;
    const set = withValues(levelOf(before, scope), values, scope.level);
    const next = withLevel(before, scope, set);
    coming = next;
    onstop();
    remap(() => {
      // A drawing whose print this changes is drawn in the new one, from what
      // this device kept of it first.
      if (coming !== next) return;                 // one pressed since has this in it
      entries.prefsAll = next;
      entries.reprint(entries.sheet, next);
      coming = null;
    }).catch((e) => { coming = null; entries.notice = (e as Error).message; });
    entries.prefsToSend(before, scope, values, set).then((to) => savePrefs(api, to.all, scope, to.set)).then((done) => {
      entries.notice = done.sent ? "" : "Kept on this device. It is sent when the server can be reached.";
    }, (e) => { coming = null; entries.prefsAll = before; entries.notice = (e as Error).message; });
  }

  // The screen stays on while a piece is open, where the browser allows it.
  let awake = $state<"on" | "off" | "unsupported">("off");
  $effect(() => {
    let lock: { release(): Promise<void> } | null = null, over = false;
    const wake = (navigator as Navigator & { wakeLock?: { request(kind: string): Promise<{ release(): Promise<void> }> } }).wakeLock;
    const wanted = awakeWanted;
    const hold = async () => {
      if (!wanted) { awake = "off"; return; }
      if (!wake) { awake = "unsupported"; return; }
      try { lock = await wake.request("screen"); awake = "on"; if (over) lock.release(); }
      catch { awake = "off"; }
    };
    const back = () => {
      if (document.visibilityState !== "visible") return;
      hold();
      syncAll();
      entries.refreshUnread();
    };
    const online = () => { syncAll(); entries.refreshUnread(); };
    hold();
    document.addEventListener("visibilitychange", back);
    addEventListener("online", online);
    return () => {
      over = true;
      lock?.release().catch(() => {});
      document.removeEventListener("visibilitychange", back);
      removeEventListener("online", online);
    };
  });

  // ------------------------------------------------------------- going to

  function goTo() {
    if (!leaf || !entry) return;
    if (gotoBar.trim() && entry.surface === "score" && entry.drawing) {
      const from = leaf.kind === "page" ? entry.drawing.starts[leaf.page - 1] ?? 0 : 0;
      const paper = leaf.kind === "page" ? paperOf(entry.drawing, leaf.page) : 0, k = barNamed(entry, gotoBar, from, paper);
      if (k === null) { entries.notice = `There is no bar numbered ${gotoBar.trim()} in this piece.`; return; }
      onjump(leafOf(all, leaf.entry, entry.drawing.pageOf(k, paper)));
    } else if (gotoPage.trim()) {
      const page = Number.parseInt(gotoPage, 10);
      if (!(page >= 1 && page <= pagesOf(entry))) { entries.notice = `This piece has pages 1 to ${pagesOf(entry)}.`; return; }
      onjump(leafOf(all, leaf.entry, page));
    } else return;
    entries.notice = ""; gotoBar = ""; gotoPage = ""; panel = null;
  }

  /** The pages with a bar of the number asked for, where there are several such bars: one button each. */
  const sameNumber = $derived.by(() => {
    const drawing = panel === "goto" && entry?.surface === "score" ? entry.drawing : null;
    const paper = leaf?.kind === "page" ? paperOf(drawing, leaf.page) : 0, found = drawing ? barsNamed(entry!, gotoBar, paper) : [];
    return found.length > 1 ? [...new Set(found.map((k) => drawing!.pageOf(k, paper)))] : [];
  });

  // ---------------------------------------------------------------- markings

  function toggleLayer(id: string) {
    if (!leaf || !entry) return;
    const hidden = entry.hidden.includes(id) ? entry.hidden.filter((h) => h !== id) : [...entry.hidden, id];
    entries.patch(leaf.entry, { hidden });
    if (hidden.includes(settings.layer)) entries.notice = "The layer you draw on is hidden: new markings will not show until it is shown again.";
    else entries.notice = "";
  }

  function clearPage() {
    const targets = shown.map((i) => all[i]).filter((l) => l.kind === "page");
    const gone = targets.flatMap((l) => itemsOf(l).map((p) => p.m));
    if (!gone.length || !leaf) return;
    if (!confirm(`Remove the ${gone.length} marking${gone.length === 1 ? "" : "s"} shown on ${targets.length > 1 ? "these pages" : "this page"}? Undo brings them back.`)) return;
    ondeselect();
    onact(leaf.entry, [], gone, "clear");
  }

  function dropUnplaced(which: Marking[]) {
    if (!leaf || !which.length) return;
    if (!confirm(`Remove ${which.length === 1 ? "this marking" : `these ${which.length} markings`}? ${which.length === 1 ? "It belongs" : "They belong"} to a bar this version no longer has.`)) return;
    onact(leaf.entry, [], which, "unplaced");
  }

  // The history: undo, redo, and going straight to a row.
  const rows = $derived.by(() => { void entry?.rev; return entry ? ordered(entry.marks.actions) : []; });
  const standing = $derived.by(() => { void entry?.rev; return entry ? position(entry.marks.actions) : -1; });
  /** The pages a row's markings are on as the piece is printed now; the
   *  page it was made on where none of them can be placed any more. */
  function pagesOfRow(a: Action): number[] {
    const view = entry ? places.viewOf(entry) : null;
    const found = new Set<number>();
    if (entry && view) {
      for (const id of [...a.added, ...a.removed]) {
        const m = entry.marks.live.get(id) ?? entry.marks.gone.get(id);
        const p = m ? place(m, view) : null;
        if (p) found.add(p.page);
      }
    }
    if (!found.size && a.page !== null && a.surface === entry?.surface) found.add(a.page);
    return [...found].sort((x, y) => x - y);
  }
  const listed = $derived(rows.map((a, i) => ({ a, i, pages: pagesOfRow(a) }))
    .filter((r) => r.a.surface === entry?.surface && (!onlyThisPage || r.pages.some((p) => pagesShown.includes(p)))));
  function say(done: { action: Action; missed: number } | null, verb: string) {
    if (!done) return;
    const pages = pagesOfRow(done.action);
    told = `${verb}: ${done.action.label}${pages.length && !pages.some((p) => pagesShown.includes(p)) ? ` (page ${pages[0]})` : ""}`
      + (done.missed ? ". Part of it had already been changed by something done later." : "");
  }
  export function undo() { if (entry) { ondeselect(); say(entry.marks.undo(), "Undone"); syncSoon(entry.key); } }
  export function redo() { if (entry) { ondeselect(); say(entry.marks.redo(), "Done again"); syncSoon(entry.key); } }
  export function canUndo(): boolean { void entry?.rev; return entry?.marks.canUndo ?? false; }
  export function canRedo(): boolean { void entry?.rev; return entry?.marks.canRedo ?? false; }
  function jumpTo(index: number) {
    if (!entry) return;
    ondeselect();
    const took = entry.marks.jump(index);
    told = took ? `${took} row${took === 1 ? "" : "s"} of the history ${took === 1 ? "was" : "were"} gone through.` : "";
    syncSoon(entry.key);
  }
  function olderHistory() {
    const e = entry;
    if (!e) return;
    e.marks.older((before) => api.get(`/api/pieces/${e.pieceId}/history?before=${before}`)).catch((err) => { entries.notice = (err as Error).message; });
  }
  const filled = following(() => panel === "view");
  // The newest row is at the bottom, and that is where the list opens.
  $effect(() => { if (panel === "history" && historyList) { void rows.length; historyList.scrollTop = historyList.scrollHeight; } });
  const ICONS: Record<ActionKind, typeof PenLine> = {
    pen: PenLine, highlight: Highlighter, stamp: StampIcon, line: Spline, text: Type, erase: Eraser, clear: Trash2, move: Hand,
    size: Scaling, colour: Palette, layer: Layers, edit: TextCursorInput, remove: Trash2,
  };
</script>

{#if panel && panel !== "stamps"}
  <aside class="sheet" class:low>
    <div class="sheethead">
      <h3>{panel === "view" ? "Viewer settings" : panel === "goto" ? "Go to" : panel === "list" ? entries.setlist?.name : panel === "layers" ? "Layers" : panel === "history" ? "History" : "Markings with no bar"}</h3>
      <button class="vbtn small" onclick={() => (panel = null)} aria-label="Close this panel"><X size={20} strokeWidth={1.75} /></button>
    </div>
    {#if panel === "view"}
      <div class="seg levels" role="group" aria-label="Which settings">
        <button class:on={level === "common"} aria-pressed={level === "common"} onclick={() => (level = "common")}>Common</button>
        {#if setlistId}<button class:on={level === "setlist"} aria-pressed={level === "setlist"} onclick={() => (level = "setlist")}>This set list</button>{/if}
        <button class:on={level === "piece"} aria-pressed={level === "piece"} disabled={!entry} onclick={() => (level = "piece")}>This piece</button>
      </div>
      <p class="hint">{level === "common" ? "For every piece, on every device, unless a set list or a piece has its own."
        : level === "setlist" ? `Only while ${entries.setlist?.name ?? "this set list"} is played. A piece's own settings still win.`
        : `Only for ${entry?.title || "this piece"}, wherever it is played.`}</p>
      <!-- (the panel in the first frame, its rows from the next on, a few at a time) -->
      {#if scopeNow && filled.now}
        <ViewerPrefs all={coming ?? entries.prefsAll} scope={scopeNow} context={{ setlist: setlistId || null, piece: entry?.pieceId ?? null }}
          onset={setPref} onsetmany={setPrefs} onpreview={(key, value) => { if (key === "part") trying = value as number | null; }} />
      {/if}
      {#if filled.now}
      <div class="device">
        <div class="eyebrow">This device only</div>
        <div class="devrow">
          <div class="what"><span class="title" id="dev-full">Open pieces in full screen</span>
            <small>{shell && /Android/.test(navigator.userAgent) ? "Hides the status bar and the navigation bar while a piece is open. Swipe in from the edge to see them for a moment." : "Changes the piece that is open, too."}</small></div>
          <Toggle on={settings.full} labelledby="dev-full" onchange={(on) => { settings.full = on; setFull(on); }} />
        </div>
        <div class="devrow">
          <div class="what"><span class="title" id="dev-finger">A finger may draw</span>
            <small>Until a pen touches the screen. After that, only the pen draws and a finger turns the page.</small></div>
          <Toggle on={settings.finger} labelledby="dev-finger" onchange={(on) => { settings.finger = on; }} />
        </div>
      </div>
      <p class="hint">{!awakeWanted ? "The screen is not kept on (see Keep the screen on)." : awake === "on" ? "The screen is kept awake while this is open." : awake === "unsupported" ? "This browser cannot keep the screen awake: set the device's screen timeout yourself." : "The screen is not being kept awake just now."}</p>
      {/if}
    {:else if panel === "goto"}
      <form class="goto" onsubmit={(e) => { e.preventDefault(); goTo(); }}>
        <label class="stack">Page (1 to {entry ? pagesOf(entry) : 0})<input class="field tall" inputmode="numeric" bind:value={gotoPage} /></label>
        {#if entry?.surface === "score"}
          <label class="stack">Bar number<input class="field tall" inputmode="numeric" bind:value={gotoBar} /></label>
        {/if}
        <button class="vbtn solid" type="submit">Go</button>
      </form>
      {#if sameNumber.length > 1}
        <p class="hint">The numbers begin again in this piece. Bar {gotoBar.trim()} is on these pages:</p>
        <div class="row2 places" data-places>
          {#each sameNumber as page (page)}
            <button class="vbtn text" onclick={() => { onjump(leafOf(all, leaf?.entry ?? 0, page)); gotoBar = ""; panel = null; }}>Page {page}</button>
          {/each}
        </div>
      {/if}
      <div class="row2">
        <button class="vbtn text" onclick={() => { onjump(leafOf(all, leaf?.entry ?? 0, 1)); panel = null; }}>First page</button>
        <button class="vbtn text" onclick={() => { onjump(leafOf(all, leaf?.entry ?? 0, entry ? pagesOf(entry) : 1)); panel = null; }}>Last page</button>
      </div>
    {:else if panel === "list"}
      <ol class="jump">
        {#each entries.list as e, i (e.key)}
          <li><button class:on={leaf?.entry === i} onclick={() => { onjump(leafOf(all, i, 1)); panel = null; }}>
            <span class="n">{i + 1}</span><span class="t">{e.title || "No longer in the library"}{#if e.note}<small>{e.note}</small>{/if}</span>
            <span class="p">{pagesOf(e) ? `${pagesOf(e)} p.` : "no pages"}</span></button></li>
        {/each}
      </ol>
    {:else if panel === "layers"}
      {#each LAYERS as layer (layer.id)}
        <div class="layer">
          <button class="vbtn small" onclick={() => toggleLayer(layer.id)} aria-pressed={!entry?.hidden.includes(layer.id)}
            title={entry?.hidden.includes(layer.id) ? "Show this layer" : "Hide this layer"} aria-label={`${entry?.hidden.includes(layer.id) ? "Show" : "Hide"} ${layer.label}`}>
            {#if entry?.hidden.includes(layer.id)}<EyeOff size={20} strokeWidth={1.75} />{:else}<Eye size={20} strokeWidth={1.75} />{/if}</button>
          <label class="check grow"><input type="radio" name="layer" value={layer.id} bind:group={settings.layer} /><span>{layer.label}<small>{settings.layer === layer.id ? "New markings go here" : ""}</small></span></label>
          {#if picked && picked.p.m.layer !== layer.id}
            <button class="vbtn text small" onclick={() => onrelayer(layer.id)} title="Put the marking that is picked on this layer">Move it here</button>
          {/if}
        </div>
      {/each}
      <button class="vbtn text danger" onclick={clearPage}><Trash2 size={18} strokeWidth={1.75} />Clear {shown.length > 1 ? "these pages" : "this page"}</button>
      {#if unplaced.length}
        <button class="vbtn text" onclick={() => (panel = "unplaced")}>{unplaced.length} marking{unplaced.length === 1 ? "" : "s"} with no bar in this version</button>
      {/if}
    {:else if panel === "history"}
      <div class="seg levels" role="group" aria-label="Which rows">
        <button class:on={!onlyThisPage} aria-pressed={!onlyThisPage} onclick={() => (onlyThisPage = false)}>The whole piece</button>
        <button class:on={onlyThisPage} aria-pressed={onlyThisPage} onclick={() => (onlyThisPage = true)}>{pagesShown.length > 1 ? "These pages" : "This page"}</button>
      </div>
      <p class="hint">Everything done to this piece's markings, on any device, the newest last. Tap a row to go back to the markings as they were just after it. The rows below it turn grey and can be done again, until something new is done.</p>
      <ol class="past" bind:this={historyList}>
        {#if entry?.marks.more}
          <li><button class="vbtn text" onclick={olderHistory}>Show older rows</button></li>
        {/if}
        <li><button class="was" class:now={standing === -1} data-row="-1" onclick={() => jumpTo(-1)}>
          <span class="ic"></span><span class="t">{entry?.marks.more ? "Before these rows" : "Before any markings"}</span></button></li>
        {#each listed as { a, i, pages } (a.id)}
          {@const Icon = ICONS[a.kind] ?? PenLine}
          <li><button class="was" class:grey={a.state === "undone"} class:now={i === standing} data-row={i} data-state={a.state} onclick={() => jumpTo(i)}>
            <span class="ic"><Icon size={18} strokeWidth={1.75} /></span>
            <span class="t">{a.label}{#if !a.mine}<small>on another device</small>{/if}</span>
            <span class="p">{pages.length ? `p. ${pages[0]}` : ""}</span></button></li>
        {/each}
      </ol>
      {#if !rows.length}<p class="hint">Nothing has been done to this piece's markings yet.</p>{/if}
    {:else if panel === "unplaced"}
      <p class="hint">These were drawn on a bar that this version of the piece no longer has. They are kept, and are shown again on the version they were drawn on (Library, Make current).</p>
      <ul class="lost">
        {#each unplaced as m (m.id)}
          <li><span>{m.kind === "ink" ? (m.tool === "highlighter" ? "A highlight" : "A pen stroke") : m.kind === "text" ? `Text: ${m.text}` : (stampDef(m.stamp)?.label ?? spanDef(m.stamp)?.label ?? "A stamp")}
            {#if m.anchor.surface === "score"}<small>was on bar {m.anchor.measure + 1}</small>{/if}</span>
            <button class="vbtn small" onclick={() => dropUnplaced([m])} aria-label="Remove this marking"><Trash2 size={18} strokeWidth={1.75} /></button></li>
        {/each}
      </ul>
    {/if}
    {#if entries.notice}<p class="error">{entries.notice}</p>{/if}
  </aside>
{/if}

<style>
  /* Sized by the app's one rule for segmented controls (styles/app.css). */
  .levels { align-self: stretch; display: flex; flex: none; }
  .levels button { flex: 1; }
  .sheet { position: absolute; top: 68px; right: 8px; z-index: 12; width: min(380px, calc(100% - 16px)); max-height: calc(100% - 84px);
    overflow-y: auto; background: var(--popover); border: 1px solid var(--line-popover); border-radius: var(--r-modal);
    box-shadow: var(--shadow-float); padding: var(--s3); display: flex; flex-direction: column; gap: var(--s3); }
  /* On the sheet's popover fill `control` is barely a step up (house style
     2.2); and the settings' sticky tabs are drawn on the sheet's own fill. */
  .sheet { --selected-fill: var(--popover-selected); --prefs-fill: var(--popover); --stick-top: calc(-1 * var(--s3)); }
  .sheet.low { top: auto; bottom: 132px; max-height: calc(100% - 148px); }
  .sheethead { display: flex; align-items: center; gap: var(--s2); }
  .sheethead h3 { flex: 1; margin: 0; font-size: var(--text-heading); color: var(--text-strong); }
  .hint { color: var(--text-dim); font-size: var(--text-small); margin: 0; }
  .device { display: flex; flex-direction: column; border-top: 1px solid var(--line-soft); padding-top: var(--s3); }
  .devrow { display: flex; align-items: center; gap: var(--s3); padding: var(--s2) 0; min-height: var(--h-nav); }
  .devrow + .devrow { border-top: 1px solid var(--line-soft); }
  .devrow .what { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
  .devrow .title { color: var(--text-strong); font-size: var(--text-control); }
  .devrow small { color: var(--text-dim); font-size: var(--text-small); }
  .check { display: flex; align-items: flex-start; gap: 12px; min-height: 44px; color: var(--text); font-size: var(--text-body); cursor: pointer; }
  .check input { width: 22px; height: 22px; margin: 2px 0 0; accent-color: var(--accent); flex: none; }
  .check small { display: block; color: var(--text-dim); font-size: var(--text-small); }
  .check.grow { flex: 1; align-items: center; }
  .goto { display: flex; gap: var(--s2); align-items: flex-end; }
  .goto .stack { flex: 1; min-width: 0; }
  .field.tall { height: 48px; font-size: 18px; }
  .row2 { display: flex; gap: var(--s2); }
  .row2 .vbtn { flex: 1; }
  .places { flex-wrap: wrap; }
  .jump { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 4px; }
  .jump button { width: 100%; min-height: 52px; display: flex; align-items: center; gap: 12px; padding: 6px 10px; border: 1px solid transparent;
    border-radius: var(--r-tool); background: transparent; color: var(--text); font: var(--text-body) var(--font-ui); text-align: left; cursor: pointer; }
  .jump button.on { background: var(--popover-selected); color: var(--text-strong); }
  .jump .n { width: 24px; color: var(--text-dim); font-variant-numeric: tabular-nums; flex: none; }
  .jump .t { flex: 1; min-width: 0; }
  .jump small { display: block; color: var(--text-dim); font-size: var(--text-small); }
  .jump .p { color: var(--text-dim); font-size: var(--text-small); flex: none; }
  .layer { display: flex; align-items: center; gap: var(--s2); }
  .past { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 2px; overflow-y: auto; max-height: 46vh; }
  .was { width: 100%; min-height: 48px; display: flex; align-items: center; gap: 10px; padding: 4px 10px; border: 1px solid transparent;
    border-radius: var(--r-tool); background: transparent; color: var(--text); font: var(--text-body) var(--font-ui); text-align: left; cursor: pointer; }
  :global(:where(html:not(.tablet))) .was:hover { background: var(--control-hover); }
  .was.now { background: var(--popover-selected); color: var(--text-strong); }
  .was.grey { color: var(--text-dim); }
  .was.grey .t { text-decoration: line-through; text-decoration-color: var(--line); }
  .was .ic { width: 22px; flex: none; display: grid; place-items: center; }
  .was .t { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .was small { display: block; color: var(--text-dim); font-size: var(--text-small); }
  .was .p { color: var(--text-dim); font-size: var(--text-small); flex: none; font-variant-numeric: tabular-nums; }
  .lost { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; }
  .lost li { display: flex; align-items: center; gap: var(--s2); border-top: 1px solid var(--line-soft); min-height: 48px; }
  .lost span { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; }
  .lost small { display: block; color: var(--text-dim); font-size: var(--text-small); }
  @media (max-width: 700px) { .sheet { top: 124px; } }
</style>

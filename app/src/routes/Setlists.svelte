<script lang="ts">
  // Set lists: every list, and one list being put in order.
  import { untrack } from "svelte";
  import { ArrowDown, ArrowLeft, ArrowUp, BookOpen, CopyPlus, GripVertical, Plus, Search, Settings2, Trash2, X } from "@lucide/svelte";
  import { api, go } from "../lib/client.svelte";
  import { deviceFirst } from "../lib/first";
  import { likelyNext } from "../lib/offline/link.svelte";
  import { PATIENCE } from "../lib/offline/local";
  import { byline } from "../lib/details";
  import { arrange, listed } from "../lib/library";
  import { byName, dropIndex, entryFor, merged, moved, summary, type Entry, type Setlist } from "../lib/setlists";
  import { dropList, holdList, inTurn, keepList, leftOf, putList, sentList, withLeft } from "../lib/listkeep";
  import { full, relative } from "../lib/time";
  import type { Piece } from "../lib/types";

  let { setlistId = "" }: { setlistId?: string } = $props();

  let lists = $state<Setlist[]>([]);
  let list = $state<Setlist | null>(null);
  let pieces = $state<Piece[]>([]);
  let loaded = $state(false);
  let error = $state("");
  let fresh = $state("");
  let adding = $state(false);
  let query = $state("");
  let saved = $state<"" | "saving" | "saved">("");
  let rows: HTMLOListElement | undefined = $state();
  let dragging = $state<{ from: number; to: number } | null>(null);
  let timer: ReturnType<typeof setTimeout> | undefined;

  const found = $derived(arrange(listed(pieces), query, "title"));
  const ordered = $derived(byName(lists));
  // each entry's piece, for the same details the library shows under a title
  const byId = $derived(new Map(pieces.map((p) => [p.id, p])));

  // A set list shown before the server has said what it is now: what it was
  // then, and the server's (null where it is that, or could not be asked).  A
  // change is sent as the whole list, so it waits for the answer and goes on
  // top of it (`merged`).
  type Check = { was: Setlist; now: Promise<Setlist | null>; settled: boolean };
  let check: Check | null = null, edited = false;
  let loading = 0, touched = 0;

  // Shown as the device has it (the row pressed holds the whole list), the
  // server's answer behind it (`first.ts`).
  async function load(id: string) {
    const mine = ++loading, here = () => mine === loading;
    error = ""; loaded = false; adding = false; check = null; edited = false;
    list = untrack(() => lists).find((l) => l.id === id) ?? null;
    try {
      if (id) {
        const path = `/api/setlists/${id}`;
        if (list) behind(list, api.get<Setlist>(path, "now"), here);
        else {
          const got = await deviceFirst<Setlist>(api, path);
          if (!here()) return;
          list = got.value;
          if (got.kept) behind(got.value, got.later, here);
        }
        left(id);
        loaded = true;
        const all = await deviceFirst<Piece[]>(api, "/api/pieces");
        if (!here()) return;
        pieces = all.value;
        all.later.then((now) => { if (now && here()) pieces = now; }, () => {});
      } else {
        const got = await deviceFirst<Setlist[]>(api, "/api/setlists");
        if (!here()) return;
        lists = withLeft(got.value);
        const at = touched;
        got.later.then(async (now) => {
          if (!now || !here()) return;
          // (one made, copied or deleted here since it was asked)
          const all = at === touched ? now : await api.get<Setlist[]>("/api/setlists");
          if (here()) lists = withLeft(all);
        }).catch(() => {});
      }
    } catch (e) { if (here()) error = (e as Error).message; }
    if (here()) loaded = true;
  }
  function behind(shown: Setlist, asked: Promise<Setlist | null>, here: () => boolean) {
    const was = leftOf(shown.id)?.was ?? $state.snapshot(shown) as Setlist;
    const now = asked.catch((e) => {
      if ((e as { status?: number }).status === 404 && here()) {
        list = null; dirty = false; clearTimeout(timer); dropList(shown.id);
        error = "This set list has been deleted on another device.";
      }
      return null;
    });
    const one: Check = { was, now, settled: false };
    check = one;
    void now.then((theirs) => {
      one.settled = true;
      if (!theirs || !here() || !list) return;
      list = edited ? merged(was, $state.snapshot(list) as Setlist, theirs) : theirs;
    });
  }
  // What was done to it and not sent, by an app that was killed or with the
  // server away: shown, and sent as a change made now.
  function left(id: string) {
    const l = leftOf(id);
    if (!l || !list) return;
    list = merged(l.was, l.mine, $state.snapshot(list) as Setlist);
    change = l.n;
    soon();
  }
  $effect(() => {
    const id = setlistId, letGo = id ? holdList(id) : () => {};
    untrack(() => { void load(id); });
    return () => { clearTimeout(timer); void (dirty ? save() : inTurn(async () => {})).then(letGo); };
  });

  // The set list on the screen, or those listed, are what is played next: got ready while they are looked at.
  const likely = $derived((list ? [list] : lists).flatMap((l) => l.items.filter((i) => !i.missing).map((i) => i.piece_id)).join());
  $effect(() => (likely ? likelyNext(likely.split(",")) : undefined));

  async function create() {
    const name = fresh.trim();
    if (!name) return;
    error = "";
    try {
      const made = await api.post<Setlist>("/api/setlists", { name });
      fresh = "";
      go(`setlists/${made.id}`);
    } catch (e) { error = (e as Error).message; }
  }

  async function duplicate(which: Setlist) {
    error = "";
    try { const made = await api.post<Setlist>(`/api/setlists/${which.id}/duplicate`); touched++; lists = [made, ...lists]; }
    catch (e) { error = (e as Error).message; }
  }

  async function remove(which: Setlist) {
    if (!confirm(`Delete the set list “${which.name}”? The pieces in it stay in the library.`)) return;
    error = "";
    try {
      await api.del(`/api/setlists/${which.id}`);
      if (list) { dirty = false; clearTimeout(timer); }
      dropList(which.id);
      touched++;
      if (list) go("setlists"); lists = lists.filter((l) => l.id !== which.id);
    } catch (e) { error = (e as Error).message; }
  }

  // Every change is on the device as it is made (`listkeep.ts`), and sent as
  // the whole list a moment after.
  let dirty = false, change = "";
  function changed(next: Partial<Setlist>) {
    if (!list) return;
    const was = $state.snapshot(list) as Setlist;
    list = { ...list, ...next };
    change = keepList(was, $state.snapshot(list) as Setlist);
    soon();
  }
  function soon() {
    dirty = edited = true; saved = "saving";
    clearTimeout(timer);
    timer = setTimeout(save, 600);
  }
  async function save() {
    if (!list || !dirty) return;
    let sending = $state.snapshot(list) as Setlist;
    const c = check, n = change;
    dirty = false;
    if (c && !c.settled) {
      // Not over what another device did to it: its answer first, or as long
      // as a screen waits for one.  (Left meanwhile, it is sent all the same.)
      const theirs = await Promise.race([c.now, new Promise<null>((r) => setTimeout(() => r(null), PATIENCE))]);
      if (theirs) sending = merged(c.was, sending, theirs);
    }
    try {
      await inTurn(() => putList(api, sending));
      if (sentList(sending.id, n, sending) && !dirty) saved = "saved";
      error = "";
    } catch (e) {
      // (deleted on another device: there is nothing to send it to)
      if ((e as { status?: number }).status === 404) dropList(sending.id);
      dirty = true; saved = ""; error = `Not saved: ${(e as Error).message}`; }
  }

  function add(piece: Piece) { if (list) changed({ items: [...list.items, entryFor(piece)] }); }
  function take(i: number) { if (list) changed({ items: list.items.filter((_, k) => k !== i) }); }
  function shift(i: number, to: number) { if (list) changed({ items: moved(list.items, i, to) }); }
  function note(i: number, text: string) {
    if (list) changed({ items: list.items.map((item, k): Entry => (k === i ? { ...item, note: text } : item)) });
  }

  // Dragging a row by its grip: the row goes where a line shows.
  function grip(e: PointerEvent, from: number) {
    if (!rows) return;
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
    dragging = { from, to: from };
    e.preventDefault();
  }
  function gripMove(e: PointerEvent) {
    if (!dragging || !rows) return;
    const boxes = [...rows.children].map((el) => { const r = el.getBoundingClientRect(); return { top: r.top, height: r.height }; });
    dragging = { from: dragging.from, to: dropIndex(boxes, e.clientY) };
  }
  function gripUp() {
    if (!dragging) return;
    const { from, to } = dragging;
    dragging = null;
    // `to` counts the rows as they stand; taking the row out first moves
    // everything after it up one.
    const target = to > from ? to - 1 : to;
    if (target !== from) shift(from, target);
  }
</script>

{#if !setlistId}
  <div class="top">
    <div class="grow">
      <h1>Set lists</h1>
      <p class="lede">Pieces in the order they are played. Playing a list turns from the last page of one piece into the next.</p>
    </div>
  </div>
  <form class="new" onsubmit={(e) => { e.preventDefault(); create(); }}>
    <input class="field" placeholder="Name of a new set list" bind:value={fresh} aria-label="Name of a new set list" maxlength="200" />
    <button class="btn primary" type="submit" disabled={!fresh.trim()}><Plus size={16} strokeWidth={1.5} />New set list</button>
  </form>
  {#if error}<p class="error">{error}</p>{/if}
  {#if lists.length}
    <div class="card list">
      {#each ordered as l (l.id)}
        <div class="row">
          <a class="grow open" href={`#/setlists/${l.id}`}>
            <div class="title">{l.name}</div>
            <div class="meta">{summary(l)} · <span title={full(l.updated)}>changed {relative(l.updated)}</span></div>
          </a>
          <div class="acts">
            <a class="btn primary" class:disabled={!l.items.length} href={l.items.length ? `#/play/${l.id}` : undefined} aria-disabled={!l.items.length}><BookOpen size={16} strokeWidth={1.5} />Play</a>
            <button class="btn ghost icon" onclick={() => duplicate(l)} title="Make another of this set list." aria-label={`Make another of ${l.name}`}><CopyPlus size={16} strokeWidth={1.5} /></button>
            <button class="btn ghost icon" onclick={() => remove(l)} title="Delete this set list" aria-label={`Delete ${l.name}`}><Trash2 size={16} strokeWidth={1.5} /></button>
          </div>
        </div>
      {/each}
    </div>
  {:else if loaded && !error}
    <p class="empty">No set lists yet. Name one above, then add pieces from the library to it.</p>
  {/if}
{:else if list}
  <div class="top">
    <a class="btn ghost icon" href="#/setlists" title="All set lists" aria-label="All set lists"><ArrowLeft size={18} strokeWidth={1.5} /></a>
    <input class="field name" value={list.name} aria-label="Name of this set list" maxlength="200"
      oninput={(e) => changed({ name: (e.currentTarget as HTMLInputElement).value })} />
    <span class="state" role="status">{saved === "saving" ? "Saving…" : saved === "saved" ? "Saved" : ""}</span>
    <div class="acts">
      <a class="btn primary" class:disabled={!list.items.length} href={list.items.length ? `#/play/${list.id}` : undefined}><BookOpen size={16} strokeWidth={1.5} />Play</a>
      <a class="btn outline" href={`#/settings/setlist/${list.id}`} title="How the viewer behaves while this set list is played"><Settings2 size={16} strokeWidth={1.5} />Viewer settings</a>
      <button class="btn ghost icon" onclick={() => remove(list!)} title="Delete this set list" aria-label="Delete this set list"><Trash2 size={16} strokeWidth={1.5} /></button>
    </div>
  </div>
  {#if error}<p class="error">{error}</p>{/if}

  {#if list.items.length}
    <ol class="card entries" bind:this={rows} class:dragging={!!dragging}>
      {#each list.items as item, i (item.id)}
        {@const who = item.missing ? "" : byline(byId.get(item.piece_id) ?? {})}
        <li class="entry" class:lifted={dragging?.from === i} class:before={dragging && dragging.to === i && dragging.to !== dragging.from && dragging.to !== dragging.from + 1}
          class:after={dragging && dragging.to === list.items.length && i === list.items.length - 1 && dragging.from !== i}>
          <button class="grip" onpointerdown={(e) => grip(e, i)} onpointermove={gripMove} onpointerup={gripUp} onpointercancel={gripUp}
            title="Drag to reorder" aria-label={`Drag ${item.title ?? "this entry"} to reorder`}><GripVertical size={20} strokeWidth={1.5} /></button>
          <span class="n figure">{i + 1}</span>
          <div class="grow">
            <div class="title" class:gone={item.missing}>{item.missing ? "A piece that is no longer in the library" : item.title}</div>
            {#if who}<div class="who">{who}</div>{/if}
            <input class="field note" placeholder="A note for the stand: sticks, tacet, segue…" value={item.note} maxlength="2000"
              aria-label={`Note for ${item.title ?? "this entry"}`} oninput={(e) => note(i, (e.currentTarget as HTMLInputElement).value)} />
          </div>
          <div class="acts">
            <button class="btn ghost icon" disabled={i === 0} onclick={() => shift(i, i - 1)} title="Earlier" aria-label={`Move ${item.title ?? "this entry"} earlier`}><ArrowUp size={18} strokeWidth={1.5} /></button>
            <button class="btn ghost icon" disabled={i === list.items.length - 1} onclick={() => shift(i, i + 1)} title="Later" aria-label={`Move ${item.title ?? "this entry"} later`}><ArrowDown size={18} strokeWidth={1.5} /></button>
            {#if !item.missing}<a class="btn ghost icon" href={`#/play/${list.id}/${i}`} title="Play from here" aria-label={`Play from ${item.title}`}><BookOpen size={18} strokeWidth={1.5} /></a>{/if}
            <button class="btn ghost icon" onclick={() => take(i)} title="Take it out of this list" aria-label={`Take ${item.title ?? "this entry"} out of the list`}><X size={18} strokeWidth={1.5} /></button>
          </div>
        </li>
      {/each}
    </ol>
  {:else}
    <p class="empty">This set list is empty. Add pieces from the library below.</p>
  {/if}

  <div class="addbar">
    <button class="btn outline" onclick={() => (adding = !adding)} aria-expanded={adding}><Plus size={16} strokeWidth={1.5} />Add pieces from the library</button>
  </div>
  {#if adding}
    <div class="card picker">
      <label class="search"><Search size={16} strokeWidth={1.5} /><input class="field" type="search" placeholder="Search the library" bind:value={query} aria-label="Search the library" /></label>
      <div class="found">
        {#each found as piece (piece.id)}
          {@const times = list.items.filter((item) => item.piece_id === piece.id).length}
          {@const who = byline(piece)}
          <button class="pick" onclick={() => add(piece)}>
            <Plus size={16} strokeWidth={1.5} /><span class="grow"><span class="title">{piece.title}</span>{#if who}<span class="who">{who}</span>{/if}</span>
            {#if times}<span class="badge">in the list{times > 1 ? ` ${times} times` : ""}</span>{/if}
          </button>
        {:else}
          <p class="empty">{listed(pieces).length ? "No piece matches that search." : "The library is empty."}</p>
        {/each}
      </div>
    </div>
  {/if}
{:else if loaded}
  <p class="error">{error || "There is no such set list."}</p>
  <p><a href="#/setlists">All set lists</a></p>
{/if}

<style>
  .top { display: flex; align-items: center; gap: var(--s3); flex-wrap: wrap; max-width: 1100px; }
  .grow { flex: 1; min-width: 0; }
  .new { display: flex; gap: var(--s2); margin-top: var(--s4); max-width: 640px; }
  .new .field, .name { height: 44px; }
  .new .btn, .top .btn { height: 44px; }
  .name { flex: 1; min-width: 180px; font-size: var(--text-page); font-weight: 600; }
  .state { color: var(--text-dim); font-size: var(--text-small); min-width: 56px; }
  .list, .entries, .picker { margin-top: var(--s3); max-width: 1100px; }
  .row, .entry { display: flex; align-items: center; gap: var(--s2); padding: 10px var(--s3); border-bottom: 1px solid var(--line-soft); }
  .row:last-child, .entry:last-child { border-bottom: 0; }
  .open { text-decoration: none; color: inherit; min-height: 44px; display: flex; flex-direction: column; justify-content: center; }
  .title { color: var(--text-strong); font-size: var(--text-body); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .title.gone { color: var(--caution); }
  .who { color: var(--text-muted); font-size: var(--text-control); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .pick .grow { display: flex; flex-direction: column; padding: 4px 0; }
  .pick .title { font-size: var(--text-body); color: var(--text); }
  .meta { color: var(--text-dim); font-size: var(--text-small); }
  .acts { display: flex; align-items: center; gap: 4px; flex: none; }
  .acts .btn { height: 44px; }
  .icon { padding: 0 12px; }
  .btn.disabled { opacity: .45; pointer-events: none; }
  .entries { list-style: none; padding: 0; overflow: hidden; }
  .entries.dragging { user-select: none; }
  .entry { position: relative; padding-left: 4px; }
  .entry.lifted { background: var(--control-active); }
  .entry.before::before, .entry.after::after { content: ""; position: absolute; left: 0; right: 0; height: 3px; background: var(--accent); }
  .entry.before::before { top: -2px; }
  .entry.after::after { bottom: -1px; }
  .grip { width: 44px; height: 48px; border: 0; background: transparent; color: var(--text-dim); cursor: grab; touch-action: none; display: grid; place-items: center; flex: none; }
  .n { width: 22px; text-align: right; color: var(--text-dim); flex: none; font-size: var(--text-small); }
  .note { margin-top: 4px; height: 36px; }
  .addbar { margin-top: var(--s3); }
  .addbar .btn { height: 44px; }
  .picker { padding: var(--s3); }
  .search { position: relative; display: flex; align-items: center; color: var(--placeholder); }
  .search :global(svg) { position: absolute; left: 10px; pointer-events: none; }
  .search .field { padding-left: 34px; height: 44px; }
  .found { margin-top: var(--s2); max-height: 50vh; overflow-y: auto; display: flex; flex-direction: column; }
  .pick { display: flex; align-items: center; gap: 10px; min-height: 48px; padding: 4px 8px; border: 0; border-bottom: 1px solid var(--line-soft);
    background: transparent; color: var(--text); font: var(--text-body) var(--font-ui); text-align: left; cursor: pointer; }
  :global(:where(html:not(.tablet))) .pick:hover { background: var(--control-hover); }
  .empty { color: var(--text-dim); margin: var(--s3) 0; }
  @media (max-width: 700px) {
    .entry { flex-wrap: wrap; }
    .entry .acts { width: 100%; justify-content: flex-end; }
  }
</style>

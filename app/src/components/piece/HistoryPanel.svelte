<script lang="ts">
  // Everything done to a piece, newest first (`server/events.py`): from More
  // in every mode, and from Check's sidebar.  A page of rows at a time,
  // narrowed by kind on the server, and nothing drawn: opening it asks for
  // one page and shows it.  The edits made here and not sent yet are a line
  // above the rows, never one of them (the server has not seen them).  A row
  // that made a version opens that version (`onversion`); the current
  // version's rows open nothing, and its newest says it is the current one.
  import { X } from "@lucide/svelte";
  import { clampSide, floatLimits, loadSide, saveSide } from "../../lib/sidesize";
  import ResizeHandle from "../ResizeHandle.svelte";
  // Sized by dragging its left edge; kept on this device.  Set once, on release.
  let wide = $state(loadSide("history"));
  function setWide(px: number | null) { wide = px === null ? null : clampSide(px, floatLimits(root).min, floatLimits(root).max); saveSide("history", wide); }
  import { untrack } from "svelte";
  import { api } from "../../lib/client.svelte";
  import { currentRow, eventsPath, FILTERS, merged, opens, unsentLine, type EventKind, type EventsPage, type PieceEvent } from "../../lib/events";
  import { full, relative } from "../../lib/time";

  let { pieceId, unsent, current = null, onversion, onclose }: {
    pieceId: string;
    /** The version this screen shows as the piece's current one. */
    current?: string | null;
    /** Changes made here and not sent yet. */
    unsent: number;
    /** A row that made a version, tapped: that version opened. */
    onversion: (id: string) => void;
    onclose: () => void;
  } = $props();

  let kind = $state<EventKind | "all">("all");
  let rows = $state.raw<PieceEvent[]>([]);
  let next = $state<string | null>(null);
  let loading = $state(false);
  let error = $state("");
  let root: HTMLElement | undefined = $state();
  let asked = 0;                              // an answer to an earlier question is nobody's

  async function load(more: boolean) {
    const mine = ++asked, from = more ? next : null;
    loading = true; error = "";
    try {
      const got = await api.get<EventsPage>(eventsPath(pieceId, kind, from), true);
      if (mine !== asked) return;
      rows = more ? merged(rows, got.events) : got.events;
      next = got.next;
    } catch (e) {
      if (mine === asked) error = (e as Error).message;
    } finally {
      if (mine === asked) loading = false;
    }
  }
  function narrow(to: EventKind | "all") {
    if (to === kind) return;
    kind = to; rows = []; next = null;
    void load(false);
  }
  $effect(() => { untrack(() => { void load(false); root?.focus(); }); });

  const line = $derived(unsentLine(unsent));
  const now = $derived(currentRow(rows, current));
  // Keys stay in the panel: Escape closes it, not the piece, and the pedal's keys scroll it, not the stand.
  function onkeydown(e: KeyboardEvent) {
    if (e.key === "Escape") { e.preventDefault(); onclose(); }
    e.stopPropagation();
  }
</script>

<div class="history" data-history role="dialog" aria-label="History" tabindex="-1" bind:this={root} {onkeydown} style:--panel-w={wide === null ? null : `${wide}px`}>
  <ResizeHandle edge="left" label="History panel" measure={() => root?.getBoundingClientRect().width ?? 0} limits={() => floatLimits(root)} onset={setWide} />
  <div class="top"><b>History</b>
    <button class="btn ghost shut" onclick={onclose} title="Close." aria-label="Close the history"><X size={18} strokeWidth={1.5} /></button></div>
  <div class="chips" role="group" aria-label="Which rows">
    {#each FILTERS as f (f.id)}
      <button class="chip" class:on={kind === f.id} aria-pressed={kind === f.id} onclick={() => narrow(f.id)} data-filter={f.id}>{f.label}</button>
    {/each}
  </div>
  {#if line}<p class="unsent" data-unsent-line title="Sent by itself when there is a connection.">{line}</p>{/if}
  <ol class="scroll">
    {#each rows as e (e.id)}
      {@const said = e.kind === "edit" && Array.isArray(e.detail.said) ? e.detail.said : []}
      <li class="row" data-event={e.id} data-kind={e.kind}>
        {#if opens(e, current)}
          <button class="link" onclick={() => onversion(e.version_id!)} data-version={e.version_id} title="Open the version this made.">
            <span class="when"><span title={full(e.at)}>{relative(e.at)}</span>{#if e.device}<span>{` · ${e.device}`}</span>{/if}</span>
            <span class="what">{e.line}</span>
          </button>
        {:else}
          <div class="link plain" data-current={e.id === now ? "" : undefined}>
            <span class="when"><span title={full(e.at)}>{relative(e.at)}</span>{#if e.device}<span>{` · ${e.device}`}</span>{/if}</span>
            <span class="what">{e.line}</span>
            {#if e.id === now}<span class="current">The current version</span>{/if}
          </div>
        {/if}
        {#if said.length}
          <details class="said">
            <summary>What changed</summary>
            <ul>{#each said as s, k (k)}<li>{s}</li>{/each}</ul>
          </details>
        {/if}
      </li>
    {:else}
      {#if !loading && !error}<li class="empty">Nothing yet.</li>{/if}
    {/each}
    {#if error}
      <li class="empty bad" role="alert">{error} <button class="btn ghost again" onclick={() => load(rows.length > 0)}>Try again</button></li>
    {:else if loading}
      <li class="empty">Opening…</li>
    {:else if next}
      <li class="more"><button class="btn outline" onclick={() => load(true)} data-older-rows>Show older</button></li>
    {/if}
  </ol>
</div>

<style>
  .history { position: absolute; z-index: 50; top: 70px; right: 8px; width: min(var(--panel-w, 440px), calc(100% - 16px)); max-height: calc(100% - 80px); display: flex; flex-direction: column;
    background: var(--popover); border: 1px solid var(--line-popover); border-radius: var(--r-modal); box-shadow: var(--shadow-float); outline: none; }
  .top { display: flex; align-items: center; gap: var(--s2); padding: var(--s3) var(--s3) var(--s2); color: var(--text-strong); }
  .shut { height: 36px; padding: 0 8px; margin-left: auto; }
  .chips { display: flex; flex-wrap: wrap; gap: 6px; padding: 0 var(--s3) var(--s2); border-bottom: 1px solid var(--line-soft); }
  .chip { min-height: 36px; padding: 0 12px; border: 1px solid var(--line); border-radius: 999px; background: transparent; color: var(--text-muted);
    font: var(--text-control) var(--font-ui); cursor: pointer; }
  :global(:where(html:not(.tablet))) .chip:hover { background: var(--control-hover); }
  /* Selected is the neutral control fill (house style). */
  .chip.on { background: var(--popover-selected); border-color: transparent; color: var(--text-strong); }
  .unsent { margin: 0; padding: var(--s2) var(--s3); border-bottom: 1px solid var(--line-soft); color: var(--caution); font-size: var(--text-small); }
  .scroll { overflow: auto; flex: 1; min-height: 0; margin: 0; padding: 0; list-style: none; }
  .row { border-bottom: 1px solid var(--line-soft); }
  .link { width: 100%; text-align: left; background: transparent; border: 0; padding: 8px var(--s3); display: flex; flex-direction: column; gap: 2px;
    font: var(--text-control) var(--font-ui); color: var(--text); }
  button.link { cursor: pointer; }
  :global(:where(html:not(.tablet))) button.link:hover { background: var(--control-hover); }
  .when { color: var(--text-dim); font-size: var(--text-small); }
  .what { color: var(--text-strong); overflow-wrap: anywhere; }
  .current { align-self: flex-start; margin-top: 2px; padding: 1px 8px; border-radius: 999px; background: var(--popover-selected); color: var(--text-muted); font-size: var(--text-small); }
  .said { padding: 0 var(--s3) 8px; color: var(--text-muted); font-size: var(--text-small); }
  .said summary { cursor: pointer; padding: 6px 0; }
  .said ul { margin: 0; padding-left: 18px; }
  .empty { color: var(--text-dim); padding: var(--s2) var(--s3); font-size: var(--text-small); }
  .empty.bad { color: var(--critical); }
  .again { height: 32px; padding: 0 8px; }
  .more { padding: var(--s2) var(--s3) var(--s3); }
  .more .btn { width: 100%; justify-content: center; }
</style>

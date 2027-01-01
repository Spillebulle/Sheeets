<script lang="ts">
  // "Only some of its instruments": the body and foot of the Split dialog where
  // one new piece is made of what one player plays of a staff.  The rows are by
  // name; a name with several places opens to show each of them, and any of
  // them can be looked at on the original, at the first bar it stands in.
  import { onMount, tick } from "svelte";
  import { BookOpen, ChevronDown, FileSearch } from "@lucide/svelte";
  import ScanCrop from "./ScanCrop.svelte";
  import type { Api } from "../lib/api";
  import { onScan, type ScanBoxes } from "../lib/feedback";
  import { newId } from "../lib/marks";
  import * as some from "../lib/some";
  import type { Group, Made, Row, Rows } from "../lib/some";

  let { api, pieceId, part = null, onback = null, onbusy, onclose }: {
    api: Pick<Api, "get" | "post"> & Partial<Pick<Api, "blobUrl">>; pieceId: string;
    /** One of several printed parts, or null: the piece is one part. */
    part?: string | null;
    /** To the list of parts; null where there is none. */
    onback?: (() => void) | null;
    onbusy: (making: boolean) => void;
    onclose: (open: string | null) => void;
  } = $props();

  let of = $state.raw<Rows | null>(null), choice = $state.raw(some.NOTHING), error = $state("");
  let making = $state(false), made = $state.raw<Made | null>(null), id = newId();
  let unfolded = $state.raw(new Set<string>()), list = $state<HTMLElement>();
  const all = $derived(of ? some.groups(of.rows) : []);
  const kit = $derived(some.kitOf(all));
  const states = $derived(some.statesOf(of?.rows ?? [], choice));
  const others = $derived(of ? some.others(of.rows, choice) : []);
  const why = $derived(of ? some.whyNot(of.rows, choice) : "");

  onMount(() => { some.rowsOf(api, pieceId, part).then((got) => (of = got), (e) => (error = (e as Error).message)); });

  // The original at a row's first bar: where the bars are is asked once, and a page's picture when it is looked at.
  let boxes: Promise<ScanBoxes> | null = null;
  let looking = $state(""), look = $state.raw<{ url: string; box: [number, number, number, number]; bar: string } | null>(null), nowhere = $state("");
  async function show(row: Row) {
    if (looking === row.key) { looking = ""; return; }
    looking = row.key; look = null; nowhere = "";
    try {
      const at = onScan(await (boxes ??= api.get<ScanBoxes>(`/api/versions/${of!.version}/bars`)), of!.part, row.bars[0][0]);
      const url = at && api.blobUrl ? await api.blobUrl(`/api/pieces/${pieceId}/scan/${at.page}.png?width=1600`) : "";
      if (looking !== row.key) return;
      if (at && url) {
        look = { url, box: at.box, bar: row.from };
        await tick();
        list?.querySelector("[data-seen]")?.scrollIntoView?.({ block: "nearest" });
      }
      else nowhere = `It is not known where bar ${row.from} is on the original.`;
    } catch { boxes = null; if (looking === row.key) nowhere = "The original could not be fetched."; }
  }
  const fold = (g: Group) => { const next = new Set(unfolded), key = g.rows[0].key; if (!next.delete(key)) next.add(key); unfolded = next; };
  const pick = (next: some.Choice) => { choice = next; id = newId(); };
  async function go() {
    making = true; error = ""; onbusy(true);
    try { made = await some.make(api, pieceId, of!, choice, id); } catch (e) { error = (e as Error).message; }
    finally { making = false; onbusy(false); }
  }
</script>

{#snippet box(rows: Row[], label: string)}
  {@const now = some.ticked(rows, choice)}
  <input type="checkbox" checked={now === "all"} indeterminate={now === "some"} disabled={making} aria-label={label} onchange={() => pick(some.tick(rows, choice))} />
{/snippet}

{#snippet state(rows: Row[])}
  {@const said = new Set(rows.map((r) => states.get(r.key)))}
  {#if said.size === 1 && (said.has("open") || rows.every((r) => choice.out.has(r.key)))}
    <!-- (a guess: pressed, or still to be decided) -->
    {#if said.has("open")}<span class="tag open">Not decided</span>{/if}
    <button type="button" class="btn outline out" class:on={said.has("out")} aria-pressed={said.has("out")} disabled={making}
      onclick={() => pick(some.leaveOut(rows, choice))}>{said.has("out") ? "Left out" : "Leave out"}</button>
  {:else if said.size === 1 && said.has("out")}<span class="tag">Left out</span>
  {:else if said.has("open")}<span class="tag open">Some not decided</span>{/if}
{/snippet}

{#snippet eye(row: Row)}
  <button type="button" class="btn ghost eye" aria-pressed={looking === row.key} onclick={() => show(row)} title={`Look at bar ${row.from} on the original`} aria-label={`Look at bar ${row.from} on the original`}><FileSearch size={18} strokeWidth={1.5} /></button>
{/snippet}

{#snippet seen(row: Row)}
  {#if looking === row.key}
    <div class="seen" data-seen>
      {#if look}<ScanCrop url={look.url} box={look.box} low label={`Bar ${look.bar} on the original`} /><small>Bar {look.bar} on the original{row.where ? `: ${row.where}` : ""}</small>
      {:else}<small>{nowhere || "Fetching the original…"}</small>{/if}
    </div>
  {/if}
{/snippet}

{#snippet group(g: Group)}
  {@const many = g.rows.length > 1}{@const shown = many && unfolded.has(g.rows[0].key)}{@const missed = some.missedOf(g.rows)}
  <div class="row" class:kit={g.kit && kit.length > 0} class:off={g.rows.every((r) => states.get(r.key) === "out")} data-row={g.name}>
    <label>{@render box(g.rows, g.name)}
      <span><span class="name">{g.name}{g.sure || !g.known ? "" : "?"}</span>
        <small>{some.lineOf(g.rows)}{many ? ` · ${g.rows.length} places` : some.placeOf(g.rows[0]) ? ` · ${some.placeOf(g.rows[0])}` : ""}</small>
        {#if missed}<small class="warn">{missed}</small>{/if}</span></label>
    {@render state(g.rows)}
    {#if many}<button type="button" class="btn ghost eye" class:turned={shown} aria-expanded={shown} onclick={() => fold(g)} title={shown ? "Close" : "Show each place"} aria-label={`${shown ? "Close" : "Show"} the places of ${g.name}`}><ChevronDown size={18} strokeWidth={1.5} /></button>
    {:else}{@render eye(g.rows[0])}{/if}
  </div>
  {#if !many}{@render seen(g.rows[0])}{/if}
  {#if shown}
    {#each g.rows as row (row.key)}
      <div class="row under" class:off={states.get(row.key) === "out"}>
        <label>{@render box([row], `${g.name}, ${row.where}, from bar ${row.from}`)}
          <span><span class="name">{row.where ? row.where[0].toUpperCase() + row.where.slice(1) : g.name}</span><small>{some.lineOf([row])}{row.under ? ` · under “${row.under}”` : ""}</small></span></label>
        {@render state([row])}{@render eye(row)}
      </div>
      {@render seen(row)}
    {/each}
  {/if}
{/snippet}

<div class="bd" data-some>
  {#if made}
    <div class="made" data-made><p class="name">“{made.name}” is made.</p>{#each some.madeSaid(made) as line (line)}<p>{line}</p>{/each}</div>
  {:else if of && of.rows.length < 2}
    <p class="fact" data-one>{of.rows.length ? `Only one instrument was found on this staff: ${of.rows[0].name}.` : "No notes were found to choose from."} There is nothing to divide.</p>
  {:else if of}
    <div class="list" data-some-rows bind:this={list}>
      {#if kit.length}
        <div class="row"><label>{@render box(kit, "Whole drum kit")}<span><span class="name">Whole drum kit</span><small>{some.lineOf(kit)}</small></span></label>{@render state(kit)}</div>
        {#each all.filter((g) => g.kit) as g (g.rows[0].key)}{@render group(g)}{/each}
      {/if}
      {#each all.filter((g) => !kit.length || !g.kit) as g (g.rows[0].key)}{@render group(g)}{/each}
    </div>
  {:else if !error}<p class="fact">Looking at what is on the staff…</p>{/if}
  {#if error}<p class="fact warn" role="alert">{error}</p>{/if}
</div>
<div class="ft"><div class="foot">
  {#if made}
    <button type="button" class="btn outline" onclick={() => onclose(null)}>Done</button>
    <button type="button" class="btn primary" onclick={() => onclose(made!.piece)} data-some-open><BookOpen size={16} strokeWidth={1.5} />Open it</button>
  {:else}
    {#if of && of.rows.length > 1}
      <p class="sum" aria-live="polite" data-sum>{making ? "Making the piece…" : some.summary(of.rows, choice)}</p>
      {#if others.length && !making}<button type="button" class="btn outline others" onclick={() => pick(some.leaveOut(others, choice))} data-others>Leave out the others</button>{/if}
    {/if}
    {#if onback}<button type="button" class="btn outline" disabled={making} onclick={onback}>Back</button>
    {:else}<button type="button" class="btn outline" disabled={making} onclick={() => onclose(null)}>Cancel</button>{/if}
    {#if !of || of.rows.length > 1}<button type="button" class="btn primary" disabled={!of || making || !!why} title={why || null} onclick={go} data-some-make>Make 1 piece</button>{/if}
  {/if}
</div></div>

<style>
  .bd { display: flex; flex-direction: column; min-height: 0; padding: 0 var(--s5) var(--s4); }
  .list { overflow: auto; min-height: 0; border-top: 1px solid var(--line-soft); }
  .row { display: flex; align-items: center; gap: var(--s2); min-height: 52px; padding: 4px 0; border-bottom: 1px solid var(--line-soft); }
  .row.kit, .row.under { padding-left: 32px; }
  .row.kit + .row.under, .row.kit ~ .row.under { padding-left: 48px; }
  .row label { flex: 1; display: flex; align-items: center; gap: 12px; min-width: 0; cursor: pointer; color: var(--text); font-size: var(--text-body); }
  .row.off .name { color: var(--text-dim); }
  input { margin: 0; width: 20px; height: 20px; flex: none; accent-color: var(--accent); }
  label > span { min-width: 0; }
  .name { display: block; overflow-wrap: anywhere; }
  small { display: block; color: var(--text-dim); font-size: var(--text-small); }
  small.warn, .fact.warn { color: var(--caution); }
  .row .btn { flex: none; }
  /* On a phone what becomes of a row, and its button, stand under its words. */
  .list, .ft { container-type: inline-size; }
  @container (max-width: 400px) {
    .row:has(.out) { flex-wrap: wrap; row-gap: 2px; }
    .row:has(.out) label { flex: 1 0 calc(100% - 56px); max-width: calc(100% - 44px); }
    .row:has(.out) .eye { order: 1; }
    .row:has(.out) :is(.tag, .out) { order: 2; }
    .row:has(.out) .tag { margin-left: 32px; }
    .row > .out:nth-child(2) { margin-left: 32px; }
    .row.kit, .row.under { padding-left: 16px; }
    .row.kit ~ .row.under { padding-left: 32px; }
  }
  .eye { padding: 0 8px; color: var(--text-dim); }
  .eye[aria-pressed="true"] { background: var(--control); color: var(--text-strong); }
  .eye :global(svg) { transition: none; }
  .eye.turned :global(svg) { transform: rotate(180deg); }
  .out.on { background: var(--control); color: var(--text-strong); }
  .tag { flex: none; color: var(--text-dim); font-size: var(--text-small); white-space: nowrap; }
  .tag.open { color: var(--caution); }
  .seen { padding: var(--s2) 0 var(--s3); border-bottom: 1px solid var(--line-soft); }
  .seen small { margin-top: 4px; text-align: center; }
  .made p { margin: 0 0 var(--s2); font-size: var(--text-body); color: var(--text-muted); }
  .made .name { color: var(--text-strong); }
  .fact { margin: var(--s2) 0 0; font-size: var(--text-small); color: var(--text-dim); }
  .ft { padding: var(--s3) var(--s5); border-top: 1px solid var(--line); }
  .foot { display: flex; align-items: center; justify-content: flex-end; flex-wrap: wrap; gap: var(--s2); }
  @container (max-width: 360px) { .foot .others { flex: 1 0 100%; justify-content: center; } }
  .sum { flex: 1 0 100%; margin: 0; font-size: var(--text-small); color: var(--text-muted); }
</style>

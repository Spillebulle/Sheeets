<script lang="ts">
  // An empty piece to write in: who plays it, the time and the key.  All of
  // it can be changed later in the editor.
  import { ArrowDown, ArrowUp, Plus, Search, X } from "@lucide/svelte";
  import { api, go } from "../lib/client.svelte";
  import { keyName } from "../lib/editor";
  import { loadPrefs, savePrefs } from "../lib/prefstore";
  import { INSTRUMENTS, type Instrument } from "../lib/tools";

  let title = $state(""), subtitle = $state(""), composer = $state(""), tempo = $state("");
  let chosen = $state<(Instrument & { key: number })[]>([]);
  let beats = $state(4), beatType = $state(4), key = $state(0), bars = $state("32"), pickup = $state("");
  let joined = $state(true);
  let find = $state("");
  let busy = $state(false), error = $state("");
  let next = 0;

  const shown = $derived.by(() => {
    const word = find.trim().toLowerCase();
    return INSTRUMENTS.map((f) => ({ ...f, list: f.list.filter((i) => !word || `${i.name} ${f.family}`.toLowerCase().includes(word)) })).filter((f) => f.list.length);
  });
  /** A second one of a kind is numbered, and so is the first then. */
  function add(one: Instrument) {
    const same = chosen.filter((c) => c.name.replace(/ \d+$/, "") === one.name);
    if (same.length === 1 && same[0].name === one.name) { same[0].name = `${one.name} 1`; same[0].short = `${one.short} 1`; }
    const n = same.length ? ` ${same.length + 1}` : "";
    chosen.push({ ...one, key: next++, name: one.name + n, short: one.short + n });
  }
  function move(k: number, by: 1 | -1) { const [one] = chosen.splice(k, 1); chosen.splice(k + by, 0, one); }

  async function make(event: SubmitEvent) {
    event.preventDefault();
    const count = Number(bars);
    if (!chosen.length) { error = "Choose who plays it first."; return; }
    if (!Number.isInteger(count) || count < 1 || count > 2000) { error = "The piece begins with 1 to 2000 bars."; return; }
    busy = true; error = "";
    try {
      const made = await api.post<{ piece: string }>("/api/pieces/new", {
        title: title.trim(), subtitle: subtitle.trim(), composer: composer.trim(), tempo: tempo.trim(), time: [beats, beatType], key, bars: count,
        ...(pickup ? { pickup } : {}), instruments: chosen.map(({ key: _, ...one }) => one),
      });
      if (joined) await loadPrefs(api).then((all) => savePrefs(api, all, { level: "piece", id: made.piece }, { rests: "joined" })).catch(() => {});
      go(`edit/${made.piece}`);
    } catch (e) { error = (e as Error).message; busy = false; }
  }
</script>

<h1>New piece</h1>
<p class="lede">An empty piece to write in. Everything here can be changed later.</p>

<form onsubmit={make}>
  <section>
    <label class="stack">Title<input class="field tall" bind:value={title} placeholder="Untitled" maxlength="200" name="title" /></label>
    <div class="pair">
      <label class="stack">Subtitle<input class="field tall" bind:value={subtitle} maxlength="200" /></label>
      <label class="stack">Composer<input class="field tall" bind:value={composer} maxlength="200" name="composer" /></label>
    </div>
  </section>

  <section>
    <h2>Who plays it</h2>
    {#if chosen.length}
      <ol class="chosen">
        {#each chosen as one, k (one.key)}
          <li>
            <input class="field tall" bind:value={one.name} aria-label={`Name of instrument ${k + 1}`} maxlength="100" />
            <button type="button" class="tool" disabled={k === 0} onclick={() => move(k, -1)} aria-label="Up" title="Up"><ArrowUp size={18} strokeWidth={1.5} /></button>
            <button type="button" class="tool" disabled={k === chosen.length - 1} onclick={() => move(k, 1)} aria-label="Down" title="Down"><ArrowDown size={18} strokeWidth={1.5} /></button>
            <button type="button" class="tool" onclick={() => chosen.splice(k, 1)} aria-label={`Take ${one.name} out`} title="Take it out"><X size={18} strokeWidth={1.5} /></button>
          </li>
        {/each}
      </ol>
    {/if}
    <label class="search"><Search size={16} strokeWidth={1.5} /><input class="field tall" type="search" bind:value={find} placeholder="Find an instrument" aria-label="Find an instrument" /></label>
    <div class="families">
      {#each shown as family (family.family)}
        <div class="eyebrow">{family.family}</div>
        <div class="list">
          {#each family.list as one (one.name)}
            <button type="button" class="btn outline" data-instrument={one.name} onclick={() => add(one)}><Plus size={14} strokeWidth={1.5} />{one.name}</button>
          {/each}
        </div>
      {:else}
        <p class="hint">No instrument is called that. Choose another with the same staff, and write over its name.</p>
      {/each}
    </div>
  </section>

  <section>
    <h2>How it begins</h2>
    <div class="row">
      <label class="stack">Beats<select class="field tall" bind:value={beats}>{#each Array.from({ length: 24 }, (_, k) => k + 1) as n}<option value={n}>{n}</option>{/each}</select></label>
      <label class="stack">Beat value<select class="field tall" bind:value={beatType}>{#each [2, 4, 8, 16] as n}<option value={n}>{n}</option>{/each}</select></label>
      <label class="stack wide">Key signature<select class="field tall" bind:value={key}>{#each Array.from({ length: 15 }, (_, k) => k - 7) as n}<option value={n}>{keyName(n)}</option>{/each}</select></label>
      <label class="stack">Bars<input class="field tall" inputmode="numeric" bind:value={bars} /></label>
    </div>
    <div class="row">
      <label class="stack wide">Tempo<input class="field tall" bind:value={tempo} placeholder="Allegro 1/4 = 120" /></label>
      <label class="stack wide">Pickup bar<select class="field tall" bind:value={pickup}><option value="">None</option><option value="1/2">One eighth note</option><option value="1">One quarter note</option><option value="3/2">Three eighth notes</option><option value="2">Two quarter notes</option><option value="3">Three quarter notes</option></select></label>
    </div>
    <label class="check"><input type="checkbox" bind:checked={joined} /><span>Make multi-bar rests by themselves<small>Empty bars in a row are printed as one rest with their number over it. While you write, they are shown one by one.</small></span></label>
  </section>

  {#if error}<p class="error" role="alert">{error}</p>{/if}
  <div class="done">
    <button class="btn primary big" type="submit" disabled={busy || !chosen.length}>{busy ? "Making it…" : "Start writing"}</button>
    <a class="btn ghost big" href="#/library">Cancel</a>
  </div>
</form>

<style>
  form { max-width: 760px; display: flex; flex-direction: column; gap: var(--s5); margin-top: var(--s4); }
  section { display: flex; flex-direction: column; gap: var(--s3); }
  h2 { margin: 0; font-size: var(--text-heading); color: var(--text-strong); }
  .pair { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: var(--s3); }
  .row { display: flex; flex-wrap: wrap; gap: var(--s3); }
  .row label { flex: 1 1 100px; }
  .row label.wide { flex: 2 1 220px; }
  .tall { height: 44px; font-size: 16px; }
  .chosen { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 6px; }
  .chosen li { display: flex; gap: 6px; }
  .tool { flex: none; width: 44px; height: 44px; border-radius: var(--r-ctl); border: 1px solid var(--line); background: transparent; color: var(--text); display: grid; place-items: center; cursor: pointer; }
  .tool:hover:not(:disabled) { background: var(--control-hover); }
  .tool:disabled { opacity: .35; }
  .search { position: relative; display: flex; align-items: center; color: var(--text-dim); }
  .search :global(svg) { position: absolute; left: 12px; pointer-events: none; }
  .search input { padding-left: 36px; }
  .families { display: flex; flex-direction: column; gap: var(--s2); }
  .list { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: var(--s2); }
  .list .btn { height: 40px; gap: 5px; padding: 0 12px 0 9px; }
  .check { display: flex; align-items: flex-start; gap: 12px; color: var(--text); font-size: var(--text-body); cursor: pointer; }
  .check input { width: 22px; height: 22px; margin: 2px 0 0; accent-color: var(--accent); flex: none; }
  .check small { display: block; color: var(--text-dim); font-size: var(--text-small); }
  .hint { margin: 0; color: var(--text-dim); font-size: var(--text-small); }
  .done { display: flex; gap: var(--s2); }
  .big { height: 46px; padding: 0 20px; font-size: var(--text-body); }
</style>

<script lang="ts">
  // Who plays the piece: instruments put in, taken out, moved and renamed,
  // each an edit like any other; and a score's parts written out as pieces.
  import { ArrowDown, ArrowUp, BookOpen, Plus, Search, Split, X } from "@lucide/svelte";
  import { api, go } from "../lib/client.svelte";
  import { link } from "../lib/offline/link.svelte";
  import * as split from "../lib/split";
  import { abbreviation, another, found, type Instrument } from "../lib/tools";
  import type { Op } from "../lib/editor";
  import { loadPrefs, savePrefs } from "../lib/prefstore";

  let { pieceId, title = "", apart = false, parts, names, shorts, unsaved, saved, onact }: {
    pieceId: string; title?: string;
    /** Printed one after another, each on paper of its own: split, not written out of a score. */
    apart?: boolean;
    parts: string[]; names: string[]; shorts: string[]; unsaved: boolean;
    saved: string;                        // the version stored: the parts are asked for again when it changes
    onact: (ops: Op[]) => void;
  } = $props();

  type Part = { part: string; name: string; notes: boolean; piece: string | null };
  type Made = { part: string; name: string; piece: string; done: "new" | "changed" | "same" };
  let drafts = $state<string[]>([]), brief = $state<string[]>([]);
  let adding = $state(false), find = $state("");
  let written = $state.raw<Part[]>([]), wanted = $state.raw(new Set<string>());
  let made = $state.raw<Made[]>([]);
  let busy = $state(false), error = $state("");

  $effect(() => { drafts = [...names]; });
  $effect(() => { brief = [...shorts]; });
  $effect(() => {
    void saved;
    if (parts.length < 2 || apart) { written = []; return; }
    api.get<Part[]>(`/api/pieces/${pieceId}/parts`).then((got) => { written = got; wanted = new Set(got.filter((p) => p.notes).map((p) => p.part)); }, () => {});
  });
  const families = $derived(found(find));

  function rename(k: number) {
    const name = drafts[k].trim(), short = (brief[k] ?? "").trim();
    if (!name) { drafts[k] = names[k]; return; }
    if (name === names[k] && short === (shorts[k] ?? "")) return;
    // a name that is changed by itself takes its short form along
    const own = short === (shorts[k] ?? "") && name !== names[k] && short === abbreviation(names[k]) ? abbreviation(name) : short;
    onact([{ op: "part", part: parts[k], name, short: own }]);
  }
  function add(one: Instrument) {
    const { name, short, first } = another(one, names);
    // an instrument that was alone has no short name; beside another it needs one
    const lone = names.length === 1 && !shorts[0] && first === null ? abbreviation(names[0]) : "";
    onact([...(lone ? [{ op: "part", part: parts[0], name: names[0], short: lone }] : []), ...(first === null ? [] : [{ op: "part", part: parts[first], name: `${one.name} 1`, short: `${one.short} 1` }]),
      { op: "part", add: { ...one, name, short }, after: parts[parts.length - 1] }]);
    adding = false; find = "";
  }
  function pick(part: string) {
    const next = new Set(wanted);
    if (!next.delete(part)) next.add(part);
    wanted = next;
  }
  async function write() {
    busy = true; error = "";
    try {
      made = await api.post<Made[]>(`/api/pieces/${pieceId}/parts`, { parts: written.filter((p) => wanted.has(p.part)).map((p) => p.part) });
      // A player's rests are counted, not turned over bar by bar.
      const fresh = made.filter((m) => m.done === "new");
      if (fresh.length) {
        let all = await loadPrefs(api).catch(() => null);
        for (const m of fresh) if (all) all = await savePrefs(api, all, { level: "piece", id: m.piece }, { rests: "joined" }).then((kept) => kept.all, () => all);
      }
      written = written.map((p) => ({ ...p, piece: made.find((m) => m.part === p.part)?.piece ?? p.piece }));
    } catch (e) { error = (e as Error).message; }
    finally { busy = false; }
  }
  const SAID = { new: "a new piece", changed: "brought up to date", same: "as it was" };
</script>

<div class="eyebrow group">Instruments</div>
<ol data-instruments>
  {#each parts as part, k (part)}
    <li>
      <input class="field name" bind:value={drafts[k]} aria-label={`Name of instrument ${k + 1}`} maxlength="100"
        onblur={() => rename(k)} onkeydown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); }} />
      <input class="field short" bind:value={brief[k]} aria-label={`Short name of instrument ${k + 1}`} title="The short name, before every line but the first" maxlength="40" placeholder="Short"
        onblur={() => rename(k)} onkeydown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); }} />
      {#if parts.length > 1}
        <button class="tool" disabled={k === 0} onclick={() => onact([{ op: "part", part, to: k - 1 }])} aria-label={`${names[k]} up`} title="Up"><ArrowUp size={17} strokeWidth={1.5} /></button>
        <button class="tool" disabled={k === parts.length - 1} onclick={() => onact([{ op: "part", part, to: k + 1 }])} aria-label={`${names[k]} down`} title="Down"><ArrowDown size={17} strokeWidth={1.5} /></button>
        <button class="tool" onclick={() => onact([{ op: "part", part, remove: true }])} aria-label={`Take ${names[k] || "this instrument"} out`} title="Take it out, with its music"><X size={17} strokeWidth={1.5} /></button>
      {/if}
    </li>
  {/each}
</ol>
{#if adding}
  <label class="search"><Search size={16} strokeWidth={1.5} /><input class="field" type="search" bind:value={find} placeholder="Find an instrument" aria-label="Find an instrument" /></label>
  <div class="families">
    {#each families as family (family.family)}
      <div class="eyebrow">{family.family}</div>
      <div class="list">
        {#each family.list as one (one.name)}<button class="btn outline" data-instrument={one.name} onclick={() => add(one)}>{one.name}</button>{/each}
      </div>
    {:else}<p class="fact">No instrument is called that. Choose one with the same staff, and write over its name.</p>{/each}
  </div>
  <button class="btn ghost" onclick={() => (adding = false)}>Cancel</button>
{:else}
  <button class="btn outline" onclick={() => (adding = true)} data-add-instrument><Plus size={16} strokeWidth={1.5} />Add an instrument</button>
{/if}

{#if apart}
  {@const not = split.whyNot({}, link.online, unsaved)}
  <div class="eyebrow group">Separate pieces</div>
  <p class="fact">{split.HOW}</p>
  <button class="btn outline" disabled={!!not} title={not || null} onclick={async () => { const made = await split.askSplit(api, { id: pieceId, title }); if (made) go(`piece/${made}/edit`); }} data-split><Split size={16} strokeWidth={1.5} />Split into separate pieces</button>
{:else if parts.length > 1}
  <div class="eyebrow group">A part for each player</div>
  <p class="fact">Each part is a piece of its own, with the tempo marks, rehearsal letters and repeats of the score. Write them out again after a change: they stay in their set lists and keep their markings.</p>
  {#if unsaved}
    <p class="fact warn">The last changes are still being saved: the parts are made of what is saved.</p>
  {:else}
    <div class="parts" data-parts>
      {#each written as p (p.part)}
        {@const now = made.find((m) => m.part === p.part)}
        <div class="part">
          <label><input type="checkbox" checked={wanted.has(p.part)} onchange={() => pick(p.part)} /><span>{p.name || p.part}
            <small>{now ? SAID[now.done] : p.piece ? "written out before" : p.notes ? "" : "has nothing to play"}</small></span></label>
          {#if p.piece}<button class="btn ghost" onclick={() => go(`piece/${p.piece}/play`)}><BookOpen size={16} strokeWidth={1.5} />Open</button>{/if}
        </div>
      {/each}
    </div>
    <button class="btn outline" disabled={busy || !wanted.size} onclick={write} data-write-parts>{busy ? "Writing…" : `Write out ${wanted.size} part${wanted.size === 1 ? "" : "s"}`}</button>
  {/if}
  {#if error}<p class="fact warn" role="alert">{error}</p>{/if}
{/if}

<style>
  .group { margin: var(--s4) 0 var(--s2); }
  ol { list-style: none; margin: 0 0 var(--s2); padding: 0; display: flex; flex-direction: column; gap: 6px; }
  li { display: flex; gap: 4px; }
  .name { flex: 1; min-width: 0; height: 40px; }
  .short { flex: 0 0 76px; width: 76px; height: 40px; }
  .tool { flex: none; width: 36px; height: 40px; border-radius: var(--r-ctl); border: 1px solid var(--line); background: transparent; color: var(--text); display: grid; place-items: center; cursor: pointer; }
  :global(:where(html:not(.tablet))) .tool:hover:not(:disabled) { background: var(--control-hover); }
  .tool:disabled { opacity: .35; }
  .search { position: relative; display: flex; align-items: center; color: var(--text-dim); margin-bottom: var(--s2); }
  .search :global(svg) { position: absolute; left: 12px; pointer-events: none; }
  .search input { padding-left: 36px; height: 40px; }
  .families { display: flex; flex-direction: column; gap: var(--s2); max-height: 320px; overflow: auto; }
  .list { display: flex; flex-wrap: wrap; gap: 6px; }
  .list .btn { height: 38px; }
  .fact { margin: 4px 0 var(--s2); font-size: var(--text-small); color: var(--text-dim); }
  .fact.warn { color: var(--caution); }
  .part { display: flex; align-items: center; min-height: 44px; border-bottom: 1px solid var(--line-soft); }
  .part label { flex: 1; display: flex; align-items: center; gap: 10px; cursor: pointer; color: var(--text); min-width: 0; }
  .part input { width: 20px; height: 20px; accent-color: var(--accent); flex: none; }
  .part small { color: var(--text-dim); font-size: var(--text-small); margin-left: 6px; }
  .parts { margin-bottom: var(--s3); }
</style>

<script lang="ts">
  // One percussion instrument out of all there are: what it is likely to be
  // first, then the whole list, found by any name for it in five languages.
  // The loudspeaker lets it be heard before it is chosen.
  import { Check, Search, Volume2 } from "@lucide/svelte";
  import { onDestroy, tick } from "svelte";
  import { also, percussion, PERCUSSION, search, taste, type Percussion } from "../lib/percussion";
  import { Player } from "../lib/player";

  let { likely = [], value = null, busy = false, label = "Find an instrument", onpick }: {
    likely?: string[]; value?: string | null; busy?: boolean; label?: string; onpick: (one: Percussion) => void;
  } = $props();

  let text = $state(""), at = $state(0), sounding = $state("");
  let list: HTMLDivElement | undefined = $state();
  const first = $derived(likely.map(percussion).filter((one): one is Percussion => !!one));
  // What is shown, in groups: with nothing typed, the likely ones and then every family.
  const groups = $derived.by((): { name: string; list: Percussion[] }[] => {
    if (text.trim()) return [{ name: "", list: search(text) }];
    const out: { name: string; list: Percussion[] }[] = first.length ? [{ name: "It may be", list: first }] : [];
    for (const one of PERCUSSION) {
      const group = out.find((g) => g.name === one.family) ?? out[out.push({ name: one.family, list: [] }) - 1];
      group.list.push(one);
    }
    return out;
  });
  const flat = $derived(groups.flatMap((g) => g.list));

  const player = new Player({ bar: (bar) => { if (bar === null) sounding = ""; } });
  onDestroy(() => player.close());
  async function hear(event: Event, one: Percussion) {
    event.stopPropagation();
    if (sounding === one.key) { player.stop(); return; }
    player.wake();
    player.stop();
    const made = taste(one);
    sounding = one.key;
    await player.prepare(made).catch(() => {});
    if (sounding === one.key) player.play(made, 0);
  }

  function keyed(event: KeyboardEvent) {
    event.stopPropagation();                     // the page's own keys are not for here
    const by = { ArrowDown: 1, ArrowUp: -1 }[event.key];
    if (by) {
      event.preventDefault();
      at = Math.max(0, Math.min(flat.length - 1, at + by));
      tick().then(() => list?.querySelector(".at")?.scrollIntoView({ block: "nearest" }));
    } else if (event.key === "Enter") {
      event.preventDefault();
      if (flat[at] && !busy && (text.trim() || at)) onpick(flat[at]);
    } else if (event.key === "Escape" && text) { event.preventDefault(); text = ""; at = 0; }
  }
</script>

<div class="picker" data-picker>
  <label class="search"><Search size={17} strokeWidth={1.5} />
    <input class="field" type="search" bind:value={text} placeholder={label} aria-label={label} autocomplete="off" spellcheck="false" oninput={() => (at = 0)} onkeydown={keyed} /></label>
  <div class="list" bind:this={list} role="listbox" aria-label="Instruments">
    {#each groups as group (group.name)}
      {#if group.name}<div class="eyebrow">{group.name}</div>{/if}
      {#each group.list as one (one.key)}
        {@const k = flat.indexOf(one)}
        {@const other = also(one, text)}
        <div class="row" class:at={k === at && !!(text.trim() || at)} class:on={value === one.key}>
          <button type="button" class="name" role="option" aria-selected={value === one.key} disabled={busy} data-pick={one.key} onclick={() => onpick(one)}>
            <span>{one.name}</span><small>{other ?? one.short}</small>{#if value === one.key}<Check size={16} strokeWidth={2} />{/if}</button>
          <button type="button" class="hear" class:on={sounding === one.key} onclick={(e) => hear(e, one)} title={`Hear it: ${one.name}`} aria-label={`Hear it: ${one.name}`}><Volume2 size={17} strokeWidth={1.5} /></button>
        </div>
      {/each}
    {/each}
    {#if text.trim() && !flat.length}<p>Nothing on the list is called that.</p>{/if}
  </div>
</div>

<style>
  .picker { display: flex; flex-direction: column; min-width: 0; border: 1px solid var(--line); border-radius: var(--r-card); background: var(--window); overflow: hidden; }
  .search { display: flex; align-items: center; gap: var(--s2); padding: 0 var(--s3); color: var(--text-dim); border-bottom: 1px solid var(--line-soft); }
  .search .field { flex: 1; min-width: 0; height: 44px; border: 0; background: transparent; font-size: 16px; padding: 0; box-shadow: none; outline: none; }
  .picker:focus-within { border-color: var(--accent-dim); }
  .list { max-height: min(300px, 38vh); overflow: auto; overscroll-behavior: contain; padding: 4px; }
  .eyebrow { padding: 10px 8px 4px; }
  .row { display: flex; align-items: stretch; border-radius: var(--r-ctl); }
  .row.at { background: var(--control-hover); }
  :global(:where(html:not(.tablet))) .row:hover { background: var(--control-hover); }
  .row.on { background: var(--accent-tint); }
  .name { flex: 1; min-width: 0; min-height: 40px; display: flex; align-items: center; gap: var(--s2); padding: 4px 8px; text-align: left; background: none; border: 0; color: var(--text-strong);
    font: var(--text-control) var(--font-ui); cursor: pointer; }
  .name small { margin-left: auto; color: var(--text-dim); font-size: var(--text-small); text-align: right; }
  .name:disabled { opacity: .6; cursor: progress; }
  .hear { flex: none; width: 44px; display: grid; place-items: center; background: none; border: 0; border-radius: var(--r-ctl); color: var(--text-dim); cursor: pointer; }
  :global(:where(html:not(.tablet))) .hear:hover { color: var(--text-strong); }
  .hear.on { color: var(--accent); }
  p { margin: 0; padding: var(--s3); color: var(--text-muted); font-size: var(--text-small); }
  :global(html.tablet) .name { min-height: 46px; }
</style>

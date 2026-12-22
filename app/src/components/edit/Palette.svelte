<script lang="ts">
  // The editor's tools: a row of tabs and the buttons of the one that is open.
  // What they are is `lib/tools.ts`; what they do is the editor's.
  import { untrack } from "svelte";
  import { ChevronDown, ChevronUp } from "@lucide/svelte";
  import { TABS, WRITING, type Command, type Tool } from "../../lib/tools";
  import { following } from "../../lib/after.svelte";
  import StampArt from "../viewer/StampArt.svelte";

  let { write, full, on, can, run, coming, hint, drums = null, follow = null, groups = Infinity }: {
    write: boolean; full: boolean;
    /** How many of the tab's groups are made yet, made ahead behind Play a few at a time. */
    groups?: number;
    /** The drums of a drum kit, top to bottom: one chosen is what a tap on a
     *  drum staff writes. */
    drums?: { at: number; name: string }[] | null;
    /** The tab for what was just selected: opened when that changes. */
    follow?: string | null;
    /** The tools that are pressed: what the selected notes are or have. */
    on: Set<string>;
    can: { notes: boolean; writing: boolean; bar: boolean; range: boolean; kept: boolean };
    run: (cmd: Command) => void;
    /** A finger landed on a tool: what it will do can be laid ready. */
    coming?: (cmd: Command) => void;
    hint: string;
  } = $props();

  const kept = (() => { try { return sessionStorage.getItem("sheeets.palette"); } catch { return null; } })();
  let tab = $state(TABS.some((t) => t.id === kept) ? kept! : "notes");
  let open = $state(true);
  /** The tab whose tools are shown: a frame behind the tab itself, which is
   *  marked at once (its forty buttons are 100 ms at x6 on the PC). */
  const shown = following(() => tab);
  const now = $derived(TABS.find((t) => t.id === shown.now)!);
  function pick(id: string) {
    open = !(open && tab === id);
    tab = id;
    try { sessionStorage.setItem("sheeets.palette", id); } catch { /* this visit only */ }
  }
  // A note selected opens Notes, a dynamic Dynamics, and so on; only when
  // the kind of thing selected changes, so that accents put on one note after
  // another stay in Marks.
  $effect(() => {
    const to = follow;
    if (to && TABS.some((t) => t.id === to)) untrack(() => { tab = to; open = true; });
  });
  const off = (tool: Tool) => tool.needs !== null && !can[tool.needs];
  function size(tool: Tool): { width: number; height: number } {
    const [, , w, h] = tool.art!.box;
    const k = Math.min(27 / h, (tool.wide ? 44 : 32) / w, 38);
    return { width: w * k, height: h * k };
  }
</script>

{#snippet button(tool: Tool)}
  <button class="tool" class:on={on.has(tool.id)} class:word={!!tool.word} data-tool={tool.id} disabled={off(tool)} title={tool.title} aria-label={tool.title}
    aria-pressed={on.has(tool.id)} onpointerdown={() => coming?.(tool.cmd)} onclick={() => run(tool.cmd)}>
    {#if tool.art}
      {@const s = size(tool)}
      <svg viewBox={tool.art.box.join(" ")} width={s.width} height={s.height} aria-hidden="true"><StampArt def={tool.art} /></svg>
    {:else if tool.icon}
      {@const Icon = tool.icon}
      <Icon size={22} strokeWidth={1.75} aria-hidden="true" />
    {:else}{tool.word}{/if}
  </button>
{/snippet}

<div class="palette" role="toolbar" aria-label="Edit the music">
  {#if drums?.length || (write && !(open && tab === "notes"))}
    <div class="writing" data-writing-strip>
      {#if write && !(open && tab === "notes")}<div class="group" role="group" aria-label="Length">{#each WRITING as tool (tool.id)}{@render button(tool)}{/each}</div>{/if}
      {#if drums?.length}
        <div class="group drums" role="group" aria-label="The drum a tap writes">
          {#if write}<button class="tool word" class:on={on.has("drum-any")} aria-pressed={on.has("drum-any")} data-drum="any" onclick={() => run({ do: "drum", at: null })} title="Write the drum at the height tapped">By height</button>{/if}
          {#each drums as drum (drum.at)}
            <button class="tool word" class:on={on.has(`drum-${drum.at}`)} aria-pressed={on.has(`drum-${drum.at}`)} data-drum={drum.at} onclick={() => run({ do: "drum", at: drum.at })}
              title={write ? `${drum.name}: tap the beat it goes on` : can.notes ? `Make the selected notes the ${drum.name.toLowerCase()}` : `${drum.name}: then tap the beat it goes on`}>{drum.name}</button>
          {/each}
        </div>
      {/if}
    </div>
  {/if}
  <div class="tabs">
    <div class="names" role="tablist" aria-label="Tools">
      {#each TABS as t (t.id)}
        <button role="tab" class="tab" class:on={open && tab === t.id} aria-selected={open && tab === t.id} data-tab={t.id} onclick={() => pick(t.id)}>{t.label}</button>
      {/each}
    </div>
    <span class="hint">{hint}</span>
    <button class="fold" onclick={() => (open = !open)} title={open ? "Put the tools away" : "Show the tools"} aria-label={open ? "Put the tools away" : "Show the tools"}>
      {#if open}<ChevronDown size={20} strokeWidth={1.75} />{:else}<ChevronUp size={20} strokeWidth={1.75} />{/if}</button>
  </div>
  {#if open}
    <div class="tools" data-tools={shown.now}>
      {#each now.groups.slice(0, groups) as group (group.label)}
        <div class="group" role="group" aria-label={group.label}>
          {#each group.tools as tool (tool.id)}{@render button(tool)}{/each}
        </div>
      {/each}
      {#if shown.now === "notes"}
        <label class="keep" title="On: a note written or made longer takes the place of what is there, and a note taken out leaves a rest. Off: notes go in between the others and a bar may come to hold too much or too little, as when putting a misread bar right.">
          <input type="checkbox" checked={full} onchange={() => run({ do: "full" })} />Keep bars full</label>
      {/if}
    </div>
  {/if}
</div>

<style>
  .palette { flex: none; background: var(--chrome); border-top: 1px solid var(--line); padding-bottom: var(--safe-bottom); z-index: 11; }
  /* one row, which scrolls sideways where it does not fit: the music keeps its room */
  .writing { display: flex; align-items: center; gap: 14px; padding: 6px 10px; border-bottom: 1px solid var(--line-soft); overflow-x: auto; scrollbar-width: thin; }
  .writing .group { flex: none; flex-wrap: nowrap; }
  .drums .tool.word { padding: 0 10px; font-size: var(--text-small); white-space: nowrap; }
  .tabs { display: flex; align-items: center; gap: var(--s2); padding: 6px max(8px, var(--safe-right)) 6px max(8px, var(--safe-left)); }
  .names { display: flex; gap: 2px; overflow-x: auto; scrollbar-width: none; min-width: 0; }
  .tab { flex: none; height: 42px; padding: 0 12px; border: 0; border-bottom: 2px solid transparent; background: transparent; color: var(--text-muted); font: 500 var(--text-control) var(--font-ui); cursor: pointer; }
  :global(:where(html:not(.tablet))) .tab:hover { color: var(--text); }
  .tab.on { color: var(--text-strong); border-bottom-color: var(--accent); }
  .hint { flex: 1; min-width: 0; text-align: right; color: var(--text-dim); font-size: var(--text-small); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .fold { flex: none; width: 42px; height: 42px; display: grid; place-items: center; border: 0; background: transparent; color: var(--text-muted); cursor: pointer; border-radius: var(--r-ctl); }
  :global(:where(html:not(.tablet))) .fold:hover { background: var(--control-hover); }
  .tools { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 14px; padding: 6px 10px 10px; border-top: 1px solid var(--line-soft); max-height: 40vh; overflow-y: auto; }
  .group { display: flex; flex-wrap: wrap; gap: 3px; }
  .tool { min-width: 42px; height: 42px; padding: 0 5px; border-radius: var(--r-ctl); border: 1px solid transparent; background: transparent; color: var(--text);
    font: var(--text-control) var(--font-ui); display: inline-grid; place-items: center; cursor: pointer; }
  .tool svg { overflow: visible; display: block; }
  .tool.word { padding: 0 11px; border-color: var(--line); }
  :global(:where(html:not(.tablet))) .tool:hover:not(:disabled) { background: var(--control-hover); }
  /* (a hair short of opaque, as `.seg button.on`) */
  .tool.on { background: color-mix(in srgb, var(--control-active) 99.5%, transparent); color: var(--text-strong); }
  .tool:disabled { opacity: .32; cursor: not-allowed; }
  .keep { display: inline-flex; align-items: center; gap: 8px; min-height: 42px; color: var(--text-muted); font-size: var(--text-control); cursor: pointer; }
  .keep input { width: 20px; height: 20px; accent-color: var(--accent); }
  @media (max-width: 1100px) { .hint { display: none; } .names { flex: 1; } }
  @media (max-width: 720px) { .tab { padding: 0 9px; } }
</style>

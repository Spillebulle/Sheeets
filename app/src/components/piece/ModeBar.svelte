<script lang="ts">
  // The three modes of a piece, changed in place: Play, Edit, Check.  Check
  // is offered only for a piece read from an original (`modes.modesFor`).
  // The words go under 700 px, where the icons stand alone.
  import { BookOpen, FileMusic, ListChecks } from "@lucide/svelte";
  import { MODE_NAMES, modeKeyName } from "../../lib/piece/modes";
  import type { Mode } from "../../lib/piece/route";

  let { mode, modes, onmode }: { mode: Mode; modes: Mode[]; onmode: (to: Mode) => void } = $props();
  const ICONS = { play: BookOpen, edit: FileMusic, check: ListChecks } as const;
  const SAID: Record<Mode, string> = {
    play: "Play: turn the pages and draw on them",
    edit: "Edit: write and change the notes of the reading",
    check: "Check: the reading beside the original, and its doubts",
  };
</script>

<div class="modes" role="group" aria-label="Mode">
  {#each modes as m (m)}
    {@const Icon = ICONS[m]}
    <button class:on={mode === m} aria-pressed={mode === m} onclick={() => { if (mode !== m) onmode(m); }} title={`${SAID[m]} (${modeKeyName(m, mode)}).`}
      aria-label={MODE_NAMES[m]} data-piece-mode-button={m}><Icon size={18} strokeWidth={1.75} /><span>{MODE_NAMES[m]}</span></button>
  {/each}
</div>

<style>
  .modes { flex: none; display: inline-flex; border: 1px solid var(--line); border-radius: var(--r-ctl); padding: 2px; gap: 2px; }
  button { display: inline-flex; align-items: center; gap: 6px; height: 40px; padding: 0 12px; border: 0; border-radius: calc(var(--r-ctl) - 2px);
    background: transparent; color: var(--text-muted); font: var(--text-control) var(--font-ui); white-space: nowrap; cursor: pointer; }
  :global(:where(html:not(.tablet))) button:hover { background: var(--control-hover); }
  button.on { background: color-mix(in srgb, var(--control) 99.5%, transparent); color: var(--text-strong); }
  @media (max-width: 700px) { button span { display: none; } button { padding: 0 10px; } }
</style>

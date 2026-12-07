<script lang="ts" generics="T extends string">
  // Tabs as a segmented control (house style 7.4: five or fewer short tabs),
  // one line, never scrolled sideways.  A tab whose page holds something set
  // at the level shown carries the small accent dot that marks a row set
  // there.  The arrow keys, Home and End move between them.
  let { tabs, value, onpick, label, marked = [], markSays = "Something here is set at this level.", id, class: extra = "" }: {
    tabs: { id: T; name: string; keys?: string }[];
    value: T;
    onpick: (id: T) => void;
    label: string;
    marked?: readonly T[];
    /** What the dot means, for a tooltip and a screen reader. */
    markSays?: string;
    /** Names the tabs and their panel: `<id>-tab-<tab>` and `<id>-panel`. */
    id: string;
    class?: string;
  } = $props();

  let box: HTMLDivElement | undefined = $state();
  function key(e: KeyboardEvent, at: number) {
    const to = e.key === "ArrowRight" || e.key === "ArrowDown" ? (at + 1) % tabs.length
      : e.key === "ArrowLeft" || e.key === "ArrowUp" ? (at - 1 + tabs.length) % tabs.length
      : e.key === "Home" ? 0 : e.key === "End" ? tabs.length - 1 : -1;
    if (to < 0) return;
    e.preventDefault();
    onpick(tabs[to].id);
    box?.querySelectorAll<HTMLButtonElement>("[role=tab]")[to]?.focus();
  }
</script>

<div class="seg tabs {extra}" role="tablist" aria-label={label} bind:this={box}>
  {#each tabs as tab, i (tab.id)}
    {@const on = value === tab.id}
    {@const set = marked.includes(tab.id)}
    <button type="button" role="tab" id="{id}-tab-{tab.id}" aria-selected={on} aria-controls="{id}-panel" tabindex={on ? 0 : -1}
      class:on data-tab={tab.id} data-tab-keys={tab.keys} data-marked={set} title={set ? markSays : undefined}
      onclick={() => onpick(tab.id)} onkeydown={(e) => key(e, i)}>{tab.name}{#if set}<span class="dot" aria-hidden="true"></span><span class="unseen">. {markSays}</span>{/if}</button>
  {/each}
</div>

<style>
  .tabs { display: flex; flex-wrap: wrap; width: 100%; }
  .tabs button { flex: 1 1 auto; }
  .dot { background: var(--accent); }
  .unseen { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
</style>

<script lang="ts">
  import { __version__ } from "../lib/version";
  import { destinations, section } from "../lib/nav";
  import { route } from "../lib/client.svelte";
</script>

<nav class="sidebar" aria-label="Sections">
  <div class="rows">
    {#each destinations as d (d.id)}
      <a class="navrow" class:on={section(route.parts[0]) === d.id} href={`#/${d.id}`}>
        <d.icon size={18} strokeWidth={1.5} />{d.label}
      </a>
    {/each}
  </div>
  <div class="foot">v{__version__} · GPL-3.0</div>
</nav>

<style>
  .sidebar {
    width: var(--w-sidebar); flex: none; background: var(--dock);
    border-right: 1px solid var(--line); display: flex; flex-direction: column;
    padding: var(--s3);
  }
  .rows { display: flex; flex-direction: column; gap: 2px; flex: 1; }
  .navrow {
    position: relative; display: flex; align-items: center; gap: 10px;
    height: var(--h-nav); padding: 0 14px; border-radius: var(--r-ctl);
    color: var(--text-muted); font-size: var(--text-body); text-decoration: none;
  }
  .navrow:hover { background: var(--control-hover); color: var(--text); }
  .navrow.on { background: var(--control); color: var(--text-strong); }
  .navrow.on::before {
    content: ""; position: absolute; left: 0; top: 9px; bottom: 9px; width: 3px;
    border-radius: 0 2px 2px 0; background: var(--accent);
  }
  .foot { font-size: var(--text-tiny); color: var(--text-dim); padding: 0 6px; }
  @media (max-width: 1023px) { .sidebar { display: none; } }
</style>

<script lang="ts">
  import { destinations, section } from "../lib/nav";
  import { route } from "../lib/client.svelte";
</script>

<nav class="bottombar" aria-label="Sections">
  {#each destinations as d (d.id)}
    <a class="item" class:on={section(route.parts[0]) === d.id} href={`#/${d.id}`}>
      <span class="pill"><d.icon size={20} strokeWidth={1.5} /></span>{d.label}
    </a>
  {/each}
</nav>

<style>
  .bottombar {
    display: none; height: var(--h-bottomnav); flex: none; background: var(--chrome);
    border-top: 1px solid var(--line); justify-content: space-around; align-items: center;
    padding-bottom: env(safe-area-inset-bottom);
  }
  .item {
    display: flex; flex-direction: column; align-items: center; gap: 2px;
    font-size: var(--text-tiny); color: var(--text-muted); text-decoration: none;
  }
  .pill { width: 40px; height: 28px; border-radius: 6px; display: grid; place-items: center; }
  .item.on { color: var(--accent); }
  .item.on .pill { background: var(--control-active); }
  @media (max-width: 1023px) { .bottombar { display: flex; } }
</style>

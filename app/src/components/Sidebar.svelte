<script lang="ts">
  import { __version__ } from "../lib/version";
  import { destinations, section } from "../lib/nav";
  import { route } from "../lib/client.svelte";
  import { external } from "../lib/external";
  import { clampSide, loadSide, saveSide } from "../lib/sidesize";
  import ResizeHandle from "./ResizeHandle.svelte";

  // Sized by dragging its right edge, kept on this device.  At most 40 % of the window.
  const MIN = 200;
  let nav: HTMLElement | undefined = $state();
  let wide = $state(loadSide("nav"));
  const limits = () => ({ min: MIN, max: Math.min(400, Math.round(innerWidth * 0.4)) });
  function set(px: number | null) { wide = px === null ? null : clampSide(px, MIN, limits().max); saveSide("nav", wide); }
</script>

<nav class="sidebar" aria-label="Sections" bind:this={nav} style:width={wide === null ? null : `min(${wide}px, 40vw)`}>
  <ResizeHandle edge="right" label="main sidebar" measure={() => nav?.getBoundingClientRect().width ?? 0} {limits} onset={set} />
  <div class="rows">
    {#each destinations as d (d.id)}
      <a class="navrow" class:on={section(route.parts[0]) === d.id} href={`#/${d.id}`}>
        <d.icon size={18} strokeWidth={1.5} />{d.label}
      </a>
    {/each}
  </div>
  <div class="foot">
    <span>v{__version__} · GPL-3.0</span>
    <a href="https://github.com/Spillebulle/Sheeets" target="_blank" rel="noreferrer noopener" use:external
      title="Source on GitHub." aria-label="Source on GitHub.">
      <!-- A brand mark; Lucide carries none. -->
      <svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor" aria-hidden="true"><path d="M12 2a10 10 0 0 0-3.16 19.49c.5.09.68-.22.68-.48l-.01-1.7c-2.78.6-3.37-1.34-3.37-1.34-.45-1.16-1.11-1.47-1.11-1.47-.91-.62.07-.61.07-.61 1 .07 1.53 1.03 1.53 1.03.89 1.53 2.34 1.09 2.91.83.09-.65.35-1.09.63-1.34-2.22-.25-4.56-1.11-4.56-4.94 0-1.09.39-1.98 1.03-2.68-.1-.25-.45-1.27.1-2.65 0 0 .84-.27 2.75 1.02a9.5 9.5 0 0 1 5 0c1.91-1.29 2.75-1.02 2.75-1.02.55 1.38.2 2.4.1 2.65.64.7 1.03 1.59 1.03 2.68 0 3.84-2.34 4.69-4.57 4.94.36.31.68.92.68 1.85l-.01 2.75c0 .27.18.58.69.48A10 10 0 0 0 12 2Z" /></svg>
    </a>
  </div>
</nav>

<style>
  .sidebar {
    position: relative; width: var(--w-sidebar); flex: none; background: var(--dock);
    border-right: 1px solid var(--line); display: flex; flex-direction: column;
    padding: var(--s3);
  }
  .rows { display: flex; flex-direction: column; gap: 2px; flex: 1; }
  .navrow {
    position: relative; display: flex; align-items: center; gap: 10px;
    height: var(--h-nav); padding: 0 14px; border-radius: var(--r-ctl);
    color: var(--text-muted); font-size: var(--text-body); text-decoration: none;
  }
  :global(:where(html:not(.tablet))) .navrow:hover { background: var(--control-hover); color: var(--text); }
  .navrow.on { background: var(--control); color: var(--text-strong); }
  .navrow.on::before {
    content: ""; position: absolute; left: 0; top: 9px; bottom: 9px; width: 3px;
    border-radius: 0 2px 2px 0; background: var(--accent);
  }
  .foot {
    font-size: var(--text-tiny); color: var(--text-dim); padding: 0 6px;
    display: flex; align-items: center; justify-content: space-between; gap: var(--s2);
  }
  .foot a {
    display: inline-flex; align-items: center; justify-content: center; width: 24px; height: 24px;
    border-radius: var(--r-ctl); color: var(--text-dim);
  }
  :global(:where(html:not(.tablet))) .foot a:hover { background: var(--control-hover); color: var(--text); }
  @media (max-width: 1023px) { .sidebar { display: none; } }
</style>

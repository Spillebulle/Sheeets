<script lang="ts">
  // The frame of proofreading and of the doubts: the whole screen, like the
  // viewer and the editor, with the way to each of them in the bar.
  import { onMount, type Snippet } from "svelte";
  import { ArrowLeft, MoreHorizontal } from "@lucide/svelte";
  import { go } from "../../lib/client.svelte";
  import { setFull } from "../../lib/fullscreen";
  import { tablet } from "../../lib/touch";
  import { loadSettings } from "../../lib/viewer";
  import Modes from "./Modes.svelte";

  let { pieceId, title, now, sub, tools, menu, error = "", note = "", ondismiss, children }: {
    pieceId: string; title: string; now: "review" | "proof"; sub?: Snippet; tools?: Snippet; menu?: Snippet;
    error?: string; note?: string; ondismiss?: () => void; children: Snippet;
  } = $props();

  let open = $state(false);
  onMount(() => { if (tablet && loadSettings().full) setFull(true); return () => setFull(false); });
</script>

<svelte:window onkeydown={(e) => { if (e.key === "Escape") open = false; }} />

<div class="desk" data-desk={now}>
  <header>
    <button class="vbtn" onclick={() => go(`piece/${pieceId}/play`)} title="Back to the page as it is played" aria-label="Back to the page as it is played"><ArrowLeft size={22} strokeWidth={1.75} /></button>
    <div class="names">
      <h1>{title}</h1>
      <div class="sub">{@render sub?.()}</div>
    </div>
    <Modes {pieceId} {now} scanned />
    {@render tools?.()}
    {#if menu}
      <button class="vbtn" class:on={open} onclick={() => (open = !open)} title="Files, reading it again, deleting it" aria-label="More" aria-expanded={open} data-more><MoreHorizontal size={22} strokeWidth={1.75} /></button>
      {#if open}
        <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
        <div class="menu" onclick={() => (open = false)}>{@render menu()}</div>
      {/if}
    {/if}
  </header>
  <div class="middle">{@render children()}</div>
  {#if error}<p class="pill bad" role="alert">{error}</p>{:else if note}<button class="pill" onclick={ondismiss}>{note}</button>{/if}
</div>

<style>
  .desk { position: fixed; inset: 0; z-index: 30; display: flex; flex-direction: column; background: var(--backdrop); }
  header { position: relative; flex: none; z-index: 14; display: flex; align-items: center; gap: 6px; background: var(--chrome); border-bottom: 1px solid var(--line); min-height: 58px;
    padding: calc(5px + var(--hole, 0px)) max(8px, env(safe-area-inset-right)) 5px max(8px, env(safe-area-inset-left)); }
  .names { flex: 1; min-width: 0; padding: 0 6px; }
  h1 { margin: 0; color: var(--text-strong); font-size: var(--text-page); font-weight: 600; line-height: 1.25; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .sub { color: var(--text-dim); font-size: var(--text-small); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .desk :global(.vbtn) { flex: none; min-width: 46px; height: 46px; padding: 0 10px; border: 1px solid transparent; border-radius: var(--r-tool); background: transparent; color: var(--text);
    display: inline-flex; align-items: center; justify-content: center; gap: 8px; font: 600 var(--text-body) var(--font-ui); cursor: pointer; }
  .desk :global(.vbtn:hover:not(:disabled)) { background: var(--control-hover); }
  .desk :global(.vbtn.on) { background: var(--control-active); color: var(--text-strong); border-color: var(--accent-dim); }
  .menu { position: absolute; top: calc(100% + 6px); right: 8px; z-index: 20; display: flex; flex-direction: column; min-width: 230px; padding: 6px;
    background: var(--popover); border: 1px solid var(--line-popover); border-radius: var(--r-modal); box-shadow: var(--shadow-float); }
  .menu :global(button) { display: flex; align-items: center; gap: 10px; min-height: 46px; padding: 0 12px; border: 0; border-radius: var(--r-ctl); background: transparent;
    color: var(--text); font: var(--text-body) var(--font-ui); cursor: pointer; text-align: left; }
  .menu :global(button:hover:not(:disabled)) { background: var(--control-hover); }
  .menu :global(button:disabled) { opacity: .4; cursor: not-allowed; }
  .menu :global(button.bad) { color: var(--critical); }
  .middle { flex: 1; min-height: 0; display: flex; position: relative; }
  .pill { position: absolute; left: 14px; bottom: 14px; z-index: 20; margin: 0; max-width: min(560px, calc(100% - 28px)); padding: 9px 16px; border-radius: 999px;
    border: 1px solid var(--line-popover); background: var(--popover); color: var(--text); font: var(--text-control) var(--font-ui); box-shadow: var(--shadow-float); cursor: pointer; text-align: left; }
  .pill.bad { color: var(--critical); border-color: var(--critical); cursor: default; }
  /* An upright phone: the ways to the other tools go under the title. */
  @media (max-width: 700px) {
    header { flex-wrap: wrap; }
    header :global(.modes) { order: 9; width: 100%; } header :global(.modes a) { flex: 1; }
  }
</style>

<script lang="ts">
  // Everything said about the piece in Check, and sending it to the
  // developers: the remarks, the bars corrected since the reading, and the
  // whole piece marked proofread or the marks taken back.  Proofread's "Said
  // and sent", moved; opened from More.
  import { X } from "@lucide/svelte";
  import { clampSide, floatLimits, loadSide, saveSide } from "../../lib/sidesize";
  import ResizeHandle from "../ResizeHandle.svelte";
  // Sized by dragging its left edge; kept on this device.  Set once, on release.
  let panel: HTMLElement | undefined = $state();
  let wide = $state(loadSide("said"));
  function setWide(px: number | null) { wide = px === null ? null : clampSide(px, floatLimits(panel).min, floatLimits(panel).max); saveSide("said", wide); }
  import { changeLine, progress, remarkLine } from "../../lib/feedback";
  import type { Checking } from "../../lib/piece/checking.svelte";
  import SendFeedback from "../SendFeedback.svelte";

  let { checking, onpick, onpage, onclose }: {
    checking: Checking;
    /** A remark or a correction on a bar: that bar selected. */
    onpick: (part: string, measure: number) => void;
    /** A remark on a page of the original only: that page shown. */
    onpage: (page: number) => void;
    onclose: () => void;
  } = $props();

  const feedback = $derived(checking.feedback);
  const shown = $derived(feedback ? progress(feedback) : null);
  const whole = $derived(!!shown && shown.total > 0 && shown.right === shown.total);
</script>

<section class="said" data-said aria-label="Said and sent" bind:this={panel} style:--panel-w={wide === null ? null : `${wide}px`}>
  <ResizeHandle edge="left" label="Said and sent panel" measure={() => panel?.getBoundingClientRect().width ?? 0} limits={() => floatLimits(panel)} onset={setWide} />
  <div class="top"><b>Said and sent</b>{#if shown}<span class="dim" data-progress class:good={whole}>{shown.label}</span>{/if}
    <button class="btn ghost shut" onclick={onclose} title="Close." aria-label="Close the list"><X size={18} strokeWidth={1.5} /></button></div>
  {#if feedback}
    <div class="scroll">
      <div class="block">
        <div class="legend">
          <span><i class="sw good"></i>proofread</span><span><i class="sw critical"></i>wrong</span>
          <span><i class="sw grey"></i>unclear</span><span><i class="sw doubt"></i>a doubt to answer</span>
          <span><i class="sw none"></i>not looked at</span><span><i class="sw noted"></i>has a remark</span>
        </div>
        {#if whole}
          <button class="btn outline wide" onclick={() => checking.all("not")}>Take back the marks on the whole piece</button>
        {:else}
          <button class="btn outline wide" onclick={() => checking.all("proofread")}
            title="Every bar is what the original prints, except the bars you marked wrong or unclear.">I have read the whole piece: mark it proofread</button>
        {/if}
        <p class="hint">Only bars you mark, correct or answer count as checked. A bar nobody looked at is never counted as right.</p>
      </div>

      <div class="eyebrow under">Remarks <span class="figure">{feedback.remarks.length}</span></div>
      {#each feedback.remarks as r (r.id)}
        {@const line = remarkLine(r)}
        <div class="row">
          <button class="link" onclick={() => { if (r.part !== null && r.measure !== null) onpick(r.part, r.measure); else if (r.page) onpage(r.page); }}>
            <span class="title">{line.where}</span><span class="what">{line.what}</span>
          </button>
          <button class="btn ghost" title="Take this back." aria-label="Take this back" onclick={() => checking.withdraw(r)}><X size={16} strokeWidth={1.5} /></button>
        </div>
      {:else}
        <p class="empty">None yet.</p>
      {/each}

      {#if feedback.changes.length}
        <div class="eyebrow under">Corrected since the reading <span class="figure">{feedback.changes.length}</span></div>
        {#each feedback.changes as c}
          <div class="row">
            <button class="link" onclick={() => { if (c.new !== null) onpick(c.part, c.new); }}>
              <span class="title">{changeLine(c)}</span>
              {#if c.was || c.now}<span class="what mono">{c.was || "-"} → {c.now || "-"}</span>{/if}
            </button>
          </div>
        {/each}
      {/if}

      <div class="eyebrow under">Send to the developers</div>
      <SendFeedback {feedback} ready={() => checking.idle()} onchange={() => { checking.refresh().catch((e) => { checking.error = (e as Error).message; }); }} />
    </div>
  {:else}
    <p class="empty">Opening…</p>
  {/if}
</section>

<style>
  .said { position: absolute; z-index: 30; top: 70px; right: 8px; width: min(var(--panel-w, 440px), calc(100% - 16px)); max-height: calc(100% - 80px); display: flex; flex-direction: column;
    background: var(--popover); border: 1px solid var(--line-popover); border-radius: var(--r-modal); box-shadow: var(--shadow-float); }
  .top { display: flex; align-items: center; gap: var(--s2); padding: var(--s3) var(--s3) var(--s2); color: var(--text-strong); }
  .top .dim { flex: 1; color: var(--text-dim); font-size: var(--text-small); }
  .top .good { color: var(--good); }
  .shut { height: 36px; padding: 0 8px; margin-left: auto; }
  .scroll { overflow: auto; flex: 1; min-height: 0; }
  .block { padding: var(--s3); display: flex; flex-direction: column; gap: var(--s2); border-bottom: 1px solid var(--line-soft); }
  .legend { display: flex; flex-wrap: wrap; gap: var(--s3); font-size: var(--text-small); color: var(--text-muted); }
  .sw { display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin-right: 5px; border: 1px solid var(--line); }
  .sw.good { background: var(--good-bg); border-color: var(--good); }
  .sw.critical { background: var(--critical-bg); border-color: var(--critical); }
  .sw.grey { background: var(--control); border-color: var(--text-dim); }
  .sw.doubt { border: 1px dashed var(--caution); }
  .sw.noted { border: 1px dashed var(--text-muted); }
  .wide { width: 100%; justify-content: center; min-height: 40px; height: auto; white-space: normal; padding: 6px 12px; }
  .hint { margin: 0; color: var(--text-muted); font-size: var(--text-small); }
  .under { padding: var(--s3) var(--s3) 4px; display: flex; gap: var(--s2); align-items: baseline; }
  .row { display: flex; align-items: center; border-bottom: 1px solid var(--line-soft); }
  .row .btn { height: 36px; padding: 0 10px; }
  .link { flex: 1; min-width: 0; text-align: left; background: transparent; border: 0; cursor: pointer; padding: 8px var(--s3); display: flex; flex-direction: column; gap: 2px;
    font: var(--text-control) var(--font-ui); color: var(--text); }
  :global(:where(html:not(.tablet))) .link:hover { background: var(--control-hover); }
  .title { color: var(--text-strong); }
  .what { color: var(--text-muted); font-size: var(--text-small); overflow-wrap: anywhere; }
  .mono { font-family: var(--font-figure); font-size: var(--text-tiny); }
  .empty { color: var(--text-dim); padding: var(--s2) var(--s3); margin: 0; font-size: var(--text-small); }
</style>

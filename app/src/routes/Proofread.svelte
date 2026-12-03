<script lang="ts">
  // Proofreading a reading against its scan: tap a bar and say it is right,
  // wrong or lacking something; mark a stretch as proofread; pin what the
  // reading dropped onto the scan; and, by choice, send it to the developers.
  // Review asks about the bars the reading doubted.  This page is for the
  // rest of them, which is where a wrong bar that nothing doubted is found.
  //
  // The page is the viewer's (`components/desk/Reading.svelte`), and a bar
  // that is wrong can be put right in the editor, which shows the same page.
  import { tick, untrack } from "svelte";
  import { FileMusic, ListChecks, X } from "@lucide/svelte";
  import { api } from "../lib/client.svelte";
  import {
    MISSING, changeLine, columnState, onScan, partOfStaff, progress, remarkLine, withMark, withRemark, withoutRemark,
    type PieceFeedback, type Remark, type ScanBoxes,
  } from "../lib/feedback";
  import { Outbox, isNamed, newId, realId } from "../lib/outbox";
  import { Scans } from "../lib/pages";
  import { relative } from "../lib/time";
  import type { Piece, Version } from "../lib/types";
  import Desk from "../components/desk/Desk.svelte";
  import Reading, { type Span, type Tone } from "../components/desk/Reading.svelte";
  import ScanPane from "../components/desk/ScanPane.svelte";
  import BarFeedback from "../components/BarFeedback.svelte";
  import SendFeedback from "../components/SendFeedback.svelte";

  let { pieceId }: { pieceId: string } = $props();

  let pieces = $state<Piece[]>([]);
  let piece = $state<Piece | null>(null);
  let version = $state<Version | null>(null);
  let feedback = $state<PieceFeedback | null>(null);
  let error = $state("");
  let list = $state(false);             // everything said, over the music
  let scanPage = $state(1);
  let scanUrl = $state("");
  let scans: Scans | null = null;
  let scanPane: ReturnType<typeof ScanPane> | undefined = $state();
  let boxes = $state.raw<ScanBoxes>({});
  let picked = $state<{ part: string; measure: number; upTo: number } | null>(null);
  let pin = $state<{ x: number; y: number } | null>(null);
  let pinText = $state("");

  const shown = $derived(feedback ? progress(feedback) : null);
  const scanCount = $derived(piece?.scan_pages ?? 0);
  const pins = $derived((feedback?.remarks ?? []).filter((r) => r.page === scanPage && r.x !== null));
  const whole = $derived(!!shown && shown.total > 0 && shown.right === shown.total);

  async function load(id: string) {
    error = ""; picked = null; pin = null;
    try {
      piece = await api.get<Piece>(`/api/pieces/${id}`);
      if (!piece.current_version_id) { error = "This piece has not been read yet."; return; }
      version = await api.get<Version>(`/api/versions/${piece.current_version_id}`);
      scans?.close();
      scans = new Scans(api, id, scanCount);
      const [found] = await Promise.all([api.get<PieceFeedback>(`/api/pieces/${id}/feedback`), showScan(1)]);
      feedback = base = found;
      boxes = await api.get<ScanBoxes>(`/api/versions/${version.id}/bars`).catch(() => ({}));
    } catch (e) { error = (e as Error).message; }
  }

  // The bar chosen, where it is on the scan.
  const there = $derived(picked ? onScan(boxes, picked.part, picked.measure, picked.upTo) : null);
  const mark = $derived(there && there.page === scanPage ? there.box : null);
  $effect(() => {
    const at = there;
    if (at) untrack(async () => { if (at.page !== scanPage) await showScan(at.page); await tick(); scanPane?.showMark(); });
  });

  $effect(() => {
    if (pieceId) load(pieceId);
    else api.get<Piece[]>("/api/pieces").then((all) => { pieces = all.filter((p) => p.current_version_id); })
      .catch((e) => { error = (e as Error).message; });
    return () => scans?.close();
  });

  // What the server is known to have, for putting back what it would not take.
  let base: PieceFeedback | null = null;

  async function refresh() {
    if (!piece) return;
    const id = piece.id;
    const found = await api.get<PieceFeedback>(`/api/pieces/${id}/feedback`);
    if (piece?.id !== id || outbox.waiting) return;     // more was said meanwhile
    feedback = base = found;
  }

  const outbox = new Outbox((failed) => {
    if (failed) error = failed;
    refresh().catch((e) => {
      error ||= (e as Error).message;
      if (failed && base) feedback = base;
    });
  });

  // The screen first, the server behind it (`lib/outbox.ts`).
  function tell(next: PieceFeedback, send: () => Promise<unknown>) {
    error = "";
    feedback = next;
    outbox.send(send);
  }

  async function showScan(page: number) {
    if (!scans) return;
    scanPage = page; pin = null;
    try {
      const url = await scans.page(page);
      if (scanPage === page) scanUrl = url;
    } catch (e) { error = (e as Error).message; }
  }

  /** What is said about the bars drawn as one, as a colour. */
  function look(bars: Span): { tone: Tone; noted: boolean } {
    if (!feedback) return { tone: null, noted: false };
    const states = new Set<string>();
    for (let bar = bars.first; bar <= bars.last; bar++) states.add(columnState(feedback, bar));
    const tone: Tone = states.has("wrong") ? "critical" : states.has("unclear") ? "unclear" : states.has("open") ? null : "good";
    return { tone, noted: noted.some((bar) => bars.first <= bar && bar <= bars.last) };
  }
  const noted = $derived((feedback?.remarks ?? []).filter((r) => r.version_id === feedback!.version_id && r.measure !== null).map((r) => r.measure as number));

  function tap(bars: Span, staff: number) {
    const part = feedback ? partOfStaff(feedback.bars, staff) : null;
    if (part === null) return;
    pin = null;
    picked = { part, measure: bars.first, upTo: bars.last };
  }

  function pick(part: string | null, measure: number | null) {
    if (part === null || measure === null) return;
    picked = { part, measure, upTo: measure };
    list = false;
  }

  function place(at: { x: number; y: number }) { pin = at; pinText = ""; }
  const numberOf = (part: string, measure: number) => feedback?.bars.find((b) => b.part === part)?.numbers[measure] ?? "";
  const pickedNumber = $derived(!picked ? "" : picked.upTo > picked.measure
    ? `${numberOf(picked.part, picked.measure)} to ${numberOf(picked.part, picked.upTo)}` : numberOf(picked.part, picked.measure));
  // The editor is opened at this bar of this instrument, and comes back here.
  const fixAt = $derived(picked ? `b${picked.measure}.${Math.max(0, feedback?.bars.findIndex((b) => b.part === picked!.part) ?? 0)}` : "");

  function say(kind: Remark["kind"], what = "") {
    if (!pin || !version || !feedback) return;
    const at = version.id, id = newId(), body = { kind, what, text: pinText, page: scanPage, x: pin.x, y: pin.y };
    tell(withRemark(feedback, { id, ...body }), async () =>
      isNamed(id, (await api.post<{ id: string }>(`/api/versions/${at}/remarks`, body)).id));
    pin = null; pinText = "";
  }

  function all(state: "proofread" | "not") {
    if (!version || !feedback) return;
    const at = version.id;
    tell(withMark(feedback, null, null, null, state), () => api.post(`/api/versions/${at}/proofread`, { state }));
  }

  function take(remark: Remark) {
    if (feedback) tell(withoutRemark(feedback, remark.id), () => api.del(`/api/remarks/${realId(remark.id)}`));
  }
</script>

{#if !pieceId}
  <h1>Proofread</h1>
  <p class="lede">Choose a piece to read through against its scan.</p>
  {#if error}<p class="error">{error}</p>{/if}
  <div class="card list">
    {#each pieces as p (p.id)}
      <a class="choose" href={`#/proof/${p.id}`}><span class="title">{p.title}</span><span class="dim">{relative(p.created)}</span></a>
    {:else}
      <p class="empty">Nothing has been read yet. Upload a scan first.</p>
    {/each}
  </div>
{:else}
  <Desk {pieceId} title={piece?.title ?? ""} now="proof" {error}>
    {#snippet sub()}{#if shown}<span data-progress class:good={whole}>{shown.label}</span>{/if}{/snippet}
    {#snippet tools()}
      <button class="vbtn" class:on={list} onclick={() => (list = !list)} title="Everything said, the whole piece, and sending it to the developers" aria-label="Said and sent" data-list><ListChecks size={22} strokeWidth={1.75} /></button>
    {/snippet}
    {#if version && feedback}
      <div class="panes" class:scanned={scanCount > 0}>
        {#if scanCount}
          <ScanPane bind:this={scanPane} url={scanUrl} page={scanPage} count={scanCount} onpage={showScan} onplace={place}>
            {#snippet over()}
              {#each pins as r (r.id)}
                <span class="pin" style={`left:${(r.x ?? 0) * 100}%;top:${(r.y ?? 0) * 100}%`} title={remarkLine(r).what}></span>
              {/each}
              {#if mark}<div class="mark" data-mark style:left={`${mark[0] * 100}%`} style:top={`${mark[1] * 100}%`}
                style:width={`${(mark[2] - mark[0]) * 100}%`} style:height={`${(mark[3] - mark[1]) * 100}%`}></div>{/if}
              {#if pin}<span class="pin new" style={`left:${pin.x * 100}%;top:${pin.y * 100}%`}></span>{/if}
            {/snippet}
          </ScanPane>
        {/if}
        <Reading {pieceId} versionId={version.id} {look} chosen={picked?.measure ?? null} ontap={tap} onerror={(said) => (error = said)} />
        <section class="ask" class:idle={!pin && !picked} data-ask>
          {#if pin}
            <div class="form">
              <div class="top"><b>What is printed here that the reading lacks?</b>
                <button class="btn ghost" onclick={() => (pin = null)} title="Close" aria-label="Close"><X size={18} strokeWidth={1.5} /></button></div>
              <div class="chips">
                {#each MISSING as thing (thing.what)}
                  <button class="btn" onclick={() => say("missing", thing.what)}>{thing.label}</button>
                {/each}
              </div>
              <form class="note" onsubmit={(e) => { e.preventDefault(); if (pinText.trim()) say("note"); }}>
                <input class="field" placeholder="Or a note about this place" bind:value={pinText} aria-label="A note about this place" />
                <button class="btn" disabled={!pinText.trim()}>Add note</button>
              </form>
            </div>
          {:else if picked}
            <div class="top pad"><b class="which">Bar{picked.upTo > picked.measure ? "s" : ""} {pickedNumber}</b>
              <a class="btn primary fix" href={`#/edit/${pieceId}/${fixAt}`} data-fix title="Write what the page prints. The editor shows this same page, and comes back here.">
                <FileMusic size={18} strokeWidth={1.5} />Correct it</a>
              <button class="btn ghost" onclick={() => (picked = null)} title="Close" aria-label="Close"><X size={18} strokeWidth={1.5} /></button></div>
            <BarFeedback versionId={version.id} part={picked.part} measure={picked.measure} upTo={picked.upTo} number={numberOf(picked.part, picked.measure)}
              {feedback} onsay={tell} heading={false} />
          {:else}
            <p class="hint pad">Tap a bar in the reading to say it is right, or to correct it. Tap the scan to mark something the reading lacks.</p>
          {/if}
        </section>
      </div>

      {#if list}
        <section class="said">
          <div class="top pad"><b>Said and sent</b>
            <button class="btn ghost" onclick={() => (list = false)} title="Close" aria-label="Close the list"><X size={18} strokeWidth={1.5} /></button></div>
          <div class="scroll">
            <div class="block">
              <div class="legend">
                <span><i class="sw good"></i>proofread</span><span><i class="sw critical"></i>wrong</span>
                <span><i class="sw grey"></i>unclear</span><span><i class="sw none"></i>not looked at</span>
                <span><i class="sw noted"></i>has a remark</span>
              </div>
              {#if whole}
                <button class="btn outline wide" onclick={() => all("not")}>Take back the marks on the whole piece</button>
              {:else}
                <button class="btn outline wide" onclick={() => all("proofread")}
                  title="Every bar is what the page prints, except the bars you marked wrong or unclear.">
                  I have read the whole piece: mark it proofread</button>
              {/if}
              <p class="hint">Only bars you mark, correct or answer count as checked. A bar nobody looked at is never counted as right.</p>
            </div>

            <div class="eyebrow under">Remarks <span class="figure">{feedback.remarks.length}</span></div>
            {#each feedback.remarks as r (r.id)}
              {@const line = remarkLine(r)}
              <div class="row">
                <button class="link" onclick={() => (r.measure !== null ? pick(r.part, r.measure) : r.page ? (list = false, showScan(r.page)) : null)}>
                  <span class="title">{line.where}</span><span class="what">{line.what}</span>
                </button>
                <button class="btn ghost" title="Take this back" aria-label="Take this back" onclick={() => take(r)}><X size={16} strokeWidth={1.5} /></button>
              </div>
            {:else}
              <p class="empty">None yet.</p>
            {/each}

            {#if feedback.changes.length}
              <div class="eyebrow under">Corrected since the reading <span class="figure">{feedback.changes.length}</span></div>
              {#each feedback.changes as c}
                <div class="row">
                  <button class="link" onclick={() => pick(c.part, c.new)}>
                    <span class="title">{changeLine(c)}</span>
                    {#if c.was || c.now}<span class="what mono">{c.was || "-"} → {c.now || "-"}</span>{/if}
                  </button>
                </div>
              {/each}
            {/if}

            <div class="eyebrow under">Send to the developers</div>
            <SendFeedback {feedback} ready={() => outbox.idle()} onchange={() => refresh().catch((e) => { error = (e as Error).message; })} />
          </div>
        </section>
      {/if}
    {/if}
  </Desk>
{/if}

<style>
  .list { max-width: 720px; margin-top: var(--s4); overflow: hidden; }
  .choose { display: flex; justify-content: space-between; padding: 12px var(--s3); border-bottom: 1px solid var(--line-soft); color: var(--text); }
  .choose:hover { background: var(--control-hover); text-decoration: none; }
  .title { color: var(--text-strong); }
  .dim { color: var(--text-dim); font-size: var(--text-small); }
  .good { color: var(--good); }
  .empty { color: var(--text-dim); padding: var(--s2) var(--s3); margin: 0; font-size: var(--text-small); }
  .hint { margin: 0; color: var(--text-muted); font-size: var(--text-small); }
  .pad { padding: var(--s3); }
  .top { display: flex; align-items: center; justify-content: space-between; gap: var(--s2); color: var(--text-strong); font-size: var(--text-body); }
  .top.pad { padding-bottom: 0; }
  .top .btn { height: 36px; padding: 0 8px; flex: none; }

  .panes { flex: 1; min-width: 0; min-height: 0; display: flex; }
  .panes :global([data-scan]) { flex: 0 0 38%; border-right: 1px solid var(--line); }
  .ask { flex: 0 0 340px; overflow: auto; background: var(--chrome); border-left: 1px solid var(--line); }
  .which { flex: 1; }
  .top .fix { height: 42px; padding: 0 var(--s3); gap: 6px; }
  .form { padding: var(--s3); display: flex; flex-direction: column; gap: var(--s2); }
  .chips { display: flex; flex-wrap: wrap; gap: 6px; }
  .chips .btn, .note .btn, .note .field { min-height: 40px; height: auto; }
  .note { display: flex; gap: var(--s2); }
  .pin {
    position: absolute; width: 18px; height: 18px; margin: -9px 0 0 -9px; border-radius: 50%;
    border: 2px solid var(--caution); background: color-mix(in oklab, var(--caution) 30%, transparent); pointer-events: none;
  }
  .pin.new { border-color: var(--accent); background: color-mix(in oklab, var(--accent) 30%, transparent); }

  .mark { position: absolute; pointer-events: none; border-radius: 3px; border: 2px solid var(--accent); background: color-mix(in oklab, var(--accent) 14%, transparent); }

  .said { position: absolute; z-index: 13; top: 8px; right: 8px; width: min(440px, calc(100% - 16px)); max-height: calc(100% - 16px); display: flex; flex-direction: column;
    background: var(--popover); border: 1px solid var(--line-popover); border-radius: var(--r-modal); box-shadow: var(--shadow-float); }
  .scroll { overflow: auto; flex: 1; min-height: 0; }
  .block { padding: var(--s3); display: flex; flex-direction: column; gap: var(--s2); border-bottom: 1px solid var(--line-soft); }
  .legend { display: flex; flex-wrap: wrap; gap: var(--s3); font-size: var(--text-small); color: var(--text-muted); }
  .sw { display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin-right: 5px; border: 1px solid var(--line); }
  .sw.good { background: var(--good-bg); border-color: var(--good); }
  .sw.critical { background: var(--critical-bg); border-color: var(--critical); }
  .sw.grey { background: var(--control); border-color: var(--text-dim); }
  .sw.noted { border: 1px dashed var(--text-muted); }
  .wide { width: 100%; justify-content: center; min-height: 40px; height: auto; white-space: normal; padding: 6px 12px; }
  .under { padding: var(--s3) var(--s3) 4px; display: flex; gap: var(--s2); align-items: baseline; }
  .row { display: flex; align-items: center; border-bottom: 1px solid var(--line-soft); }
  .row .btn { height: 36px; padding: 0 10px; }
  .link { flex: 1; min-width: 0; text-align: left; background: transparent; border: 0; cursor: pointer; padding: 8px var(--s3); display: flex; flex-direction: column; gap: 2px; font: var(--text-control) var(--font-ui); color: var(--text); }
  .link:hover { background: var(--control-hover); }
  .what { color: var(--text-muted); font-size: var(--text-small); overflow-wrap: anywhere; }
  .mono { font-family: var(--font-figure); font-size: var(--text-tiny); }

  /* A tablet lying down: what is asked about a bar stands over the scan's side
     of the screen only while a bar is chosen. */
  @media (max-width: 1279px), (max-height: 820px) {
    .ask { flex-basis: 300px; }
    .ask.idle { display: none; }
  }
  /* Upright the scan is above the reading, both as wide as the screen, and
     the answers come up from below. */
  @media (orientation: portrait) {
    .panes { flex-direction: column; }
    .panes :global([data-scan]) { flex: 0 0 33%; border-right: 0; border-bottom: 1px solid var(--line); }
    .ask, .ask.idle { display: block; flex: 0 0 auto; max-height: 38%; border-left: 0; border-top: 1px solid var(--line); }
  }
</style>

<script lang="ts">
  import { Download, RotateCw, Trash2 } from "@lucide/svelte";
  import { api, go } from "../lib/client.svelte";
  import { reviewOrder, summary, target, type Doubt } from "../lib/doubts";
  import { relative } from "../lib/time";
  import type { Piece, Version } from "../lib/types";
  import DoubtRow from "../components/DoubtRow.svelte";
  import { canRescan, deleteQuestion, removePiece, rescan } from "../lib/pieces";
  import { describe as describeJob, type Job } from "../lib/progress";

  let { pieceId }: { pieceId: string } = $props();

  let pieces = $state<Piece[]>([]);
  let piece = $state<Piece | null>(null);
  let version = $state<Version | null>(null);
  let error = $state("");
  let selected = $state<number | null>(null);
  let scanPage = $state(1);
  let scanUrl = $state("");
  let scorePage = $state(1);
  let scorePages = $state(0);
  let scoreSvg = $state("");
  let note = $state("");
  let view: "scan" | "reading" | "doubts" = $state("doubts");
  let scoreBox: HTMLDivElement | undefined = $state();
  const svgCache = new Map<number, string>();
  let stopFollowing: (() => void) | null = null;
  const reading = $derived(piece?.job && !canRescan(piece) ? describeJob(piece.job).label : "");

  const shown = $derived(version ? summary(version) : null);
  const scanCount = $derived(piece?.scan_pages ?? 0);

  async function loadList() {
    try {
      pieces = (await api.get<Piece[]>("/api/pieces")).filter((p) => p.current_version_id);
    } catch (e) { error = (e as Error).message; }
  }

  async function loadPiece(id: string) {
    error = ""; version = null; selected = null; svgCache.clear();
    try {
      piece = await api.get<Piece>(`/api/pieces/${id}`);
      if (piece.job && !canRescan(piece) && !stopFollowing) followJob(piece.job);
      if (!piece.current_version_id) { error = "This piece has not been read yet."; return; }
      version = await api.get<Version>(`/api/versions/${piece.current_version_id}`);
      await showScan(1);
      await showScore(1);
    } catch (e) { error = (e as Error).message; }
  }

  $effect(() => {
    if (pieceId) loadPiece(pieceId); else loadList();
    return () => { stopFollowing?.(); stopFollowing = null; };
  });

  // While the piece is read again the reading on screen stays; the new one
  // replaces it when it arrives.
  function followJob(job: Job) {
    stopFollowing?.();
    stopFollowing = api.follow<Job>(`/api/jobs/${job.id}/events`, (_name, data) => {
      if (piece) piece = { ...piece, job: data };
      if (data.state === "done") { stopFollowing = null; loadPiece(pieceId); }
      else if (data.state === "failed") { stopFollowing = null; error = describeJob(data).label; }
    });
  }

  async function again() {
    if (!piece) return;
    error = "";
    try {
      const job = await rescan(api, piece.id);
      piece = { ...piece, job };
      followJob(job);
    } catch (e) { error = (e as Error).message; }
  }

  async function remove() {
    if (!piece || !confirm(deleteQuestion(piece))) return;
    try {
      await removePiece(api, piece.id);
      stopFollowing?.(); stopFollowing = null;
      go("review");
    } catch (e) { error = (e as Error).message; }
  }

  async function showScan(page: number) {
    if (!piece) return;
    try {
      const url = await api.blobUrl(`/api/pieces/${piece.id}/scan/${page}.png?width=1600`);
      if (scanUrl) URL.revokeObjectURL(scanUrl);
      scanUrl = url;
      scanPage = page;
    } catch (e) { note = (e as Error).message; }
  }

  async function svgOf(page: number): Promise<string> {
    if (!version) return "";
    const cached = svgCache.get(page);
    if (cached) return cached;
    const response = await api.request("GET", `/api/versions/${version.id}/score/${page}.svg`);
    scorePages = Number(response.headers.get("X-Pages") ?? "0");
    const svg = await response.text();
    svgCache.set(page, svg);
    return svg;
  }

  async function showScore(page: number, measure: string | null = null) {
    try {
      scoreSvg = await svgOf(page);
      scorePage = page;
      requestAnimationFrame(() => outline(measure));
    } catch (e) { note = (e as Error).message; }
  }

  /** Draw the accent outline round the measure a doubt names. */
  function outline(measure: string | null) {
    if (!scoreBox) return;
    scoreBox.querySelectorAll("rect.picked").forEach((r) => r.remove());
    if (!measure) return;
    const group = scoreBox.querySelector<SVGGElement>(`g.measure[data-n="${CSS.escape(measure)}"]`);
    if (!group?.parentNode) return;
    const box = group.getBBox();
    const pad = Math.max(box.height, box.width) * 0.08;
    const rect = document.createElementNS("http://www.w3.org/2000/svg", "rect");
    rect.setAttribute("class", "picked");
    // Verovio's own styles colour every stroke in the page black, so the
    // accent is set on the element itself.
    const accent = getComputedStyle(document.documentElement).getPropertyValue("--accent").trim();
    rect.style.setProperty("stroke", accent, "important");
    rect.style.setProperty("fill", accent, "important");
    rect.style.setProperty("fill-opacity", "0.14", "important");
    rect.setAttribute("x", String(box.x - pad));
    rect.setAttribute("y", String(box.y - pad));
    rect.setAttribute("width", String(box.width + 2 * pad));
    rect.setAttribute("height", String(box.height + 2 * pad));
    group.parentNode.appendChild(rect);
    group.scrollIntoView?.({ block: "center", behavior: "auto" });
  }

  async function pick(doubt: Doubt) {
    selected = doubt.index;
    note = "";
    const aim = target(doubt);
    if (aim.scanPage && aim.scanPage !== scanPage) await showScan(aim.scanPage);
    if (!aim.measureNumber) {
      note = "This doubt is about the whole page or piece, not one bar.";
      outline(null);
      return;
    }
    for (let page = 1; page <= Math.max(scorePages, 1); page++) {
      const svg = await svgOf(page);
      if (svg.includes(`data-n="${aim.measureNumber}"`)) {
        await showScore(page, aim.measureNumber);
        return;
      }
    }
    note = `Bar ${aim.measureNumber} is not drawn in the reading.`;
  }

  async function answer(doubt: Doubt, state: Doubt["state"]) {
    if (!version) return;
    try {
      await api.put(`/api/versions/${version.id}/doubts/${doubt.index}`, { state });
      version = { ...version, doubts: version.doubts.map((d) => (d.index === doubt.index ? { ...d, state } : d)) };
    } catch (e) { error = (e as Error).message; }
  }

  // What the doubt offers (the other engine's bar, the printed rhythm, a bar
  // put in or taken out, the bar before again) goes in as a new version; the
  // reading as it was is kept.  The new one is shown at once, at the same
  // doubt: the server keeps every doubt on its bar when bars move.
  async function take(doubt: Doubt) {
    if (!version || !piece) return;
    error = "";
    try {
      const made = await api.post<{ version: string; said: string }>(
        `/api/versions/${version.id}/doubts/${doubt.index}/take`);
      svgCache.clear();
      piece = { ...piece, current_version_id: made.version };
      version = await api.get<Version>(`/api/versions/${made.version}`);
      scorePage = 1;
      await pick(version.doubts[doubt.index]);
      note = `${made.said[0].toUpperCase()}${made.said.slice(1)}.`;
    } catch (e) { error = (e as Error).message; }
  }

  async function download(name: string) {
    if (!version) return;
    const url = await api.blobUrl(`/api/versions/${version.id}/files/${name}`);
    const link = document.createElement("a");
    link.href = url;
    link.download = `${piece?.title ?? "score"}${name.slice(name.indexOf("."))}`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
</script>

{#if !pieceId}
  <h1>Review</h1>
  <p class="lede">Choose a piece to check against its scan.</p>
  {#if error}<p class="error">{error}</p>{/if}
  <div class="card list">
    {#each pieces as p (p.id)}
      <a class="pick" href={`#/review/${p.id}`}>
        <span class="title">{p.title}</span><span class="dim">{relative(p.created)}</span>
      </a>
    {:else}
      <p class="empty">Nothing has been read yet. Upload a scan first.</p>
    {/each}
  </div>
{:else}
  <div class="head">
    <div class="grow">
      <h1>{piece?.title ?? ""}</h1>
      {#if version && shown}
        <p class="lede">
          <span class="badge" class:caution={shown.tone === "caution"} class:good={shown.tone === "good"}>{shown.badge}</span>
          <span class="dim">{shown.engines}</span>
          {#if reading}<span class="badge">Reading again · {reading}</span>{/if}
        </p>
      {/if}
    </div>
    {#if version}
      <div class="actions">
        <a class="btn outline" href={`#/edit/${pieceId}`} title="Correct this reading: change notes and bars and save a new version">Edit</a>
        <a class="btn outline" href={`#/proof/${piece?.id ?? ""}`}
          title="Mark bars as proofread, say what is wrong or missing, and send it to the developers">Proofread</a>
        <button class="btn outline" onclick={() => download("score.musicxml")}><Download size={16} strokeWidth={1.5} />MusicXML</button>
        <button class="btn outline" onclick={() => download("doubts.json")}>Doubts</button>
        <button class="btn outline" disabled={!version.has_preview} onclick={() => download("preview.pdf")}
          title={version.has_preview ? "The engraved preview" : "No preview was made for this reading."}>Preview PDF</button>
        <button class="btn outline" disabled={!piece || !canRescan(piece)} onclick={again}
          title="Read the scan again with the engines as they are now; this reading is kept as an earlier version">
          <RotateCw size={16} strokeWidth={1.5} />Read again</button>
        <button class="btn danger" onclick={remove} title="Delete this piece, its scan and every reading of it">
          <Trash2 size={16} strokeWidth={1.5} />Delete</button>
      </div>
    {/if}
  </div>
  {#if error}<p class="error">{error}</p>{/if}

  <div class="seg narrow" role="group" aria-label="Show">
    <button class:on={view === "scan"} onclick={() => (view = "scan")}>Scan</button>
    <button class:on={view === "reading"} onclick={() => (view = "reading")}>Reading</button>
    <button class:on={view === "doubts"} onclick={() => (view = "doubts")}>Doubts</button>
  </div>

  {#if version}
    <div class="panes" data-view={view}>
      <section class="pane scan">
        <div class="pane-head">
          <span class="eyebrow">Scan</span>
          <span class="pager">
            <button class="btn ghost" disabled={scanPage <= 1} onclick={() => showScan(scanPage - 1)} title="Previous page">‹</button>
            <span class="figure">page {scanPage} of {scanCount}</span>
            <button class="btn ghost" disabled={scanPage >= scanCount} onclick={() => showScan(scanPage + 1)} title="Next page">›</button>
          </span>
        </div>
        <div class="paper">{#if scanUrl}<img src={scanUrl} alt={`Scan, page ${scanPage}`} />{/if}</div>
      </section>
      <section class="pane reading">
        <div class="pane-head">
          <span class="eyebrow">Reading</span>
          <span class="pager">
            <button class="btn ghost" disabled={scorePage <= 1} onclick={() => showScore(scorePage - 1)} title="Previous page">‹</button>
            <span class="figure">page {scorePage} of {scorePages}</span>
            <button class="btn ghost" disabled={scorePage >= scorePages} onclick={() => showScore(scorePage + 1)} title="Next page">›</button>
          </span>
        </div>
        <div class="paper score" bind:this={scoreBox}>{@html scoreSvg}</div>
      </section>
      <section class="pane doubts">
        <div class="pane-head"><span class="eyebrow">Doubts</span><span class="figure">{version.doubts.length}</span></div>
        {#if version.warnings.length}
          <div class="warnings">
            <div class="warn-title">Warnings from the reading</div>
            {#each version.warnings as warning}<p>{warning}</p>{/each}
          </div>
        {/if}
        {#if note}<p class="note">{note}</p>{/if}
        <div class="rows">
          {#each reviewOrder(version.doubts) as doubt (doubt.index)}
            <DoubtRow {doubt} selected={selected === doubt.index} onselect={() => pick(doubt)}
              onstate={(state) => answer(doubt, state)} ontake={() => take(doubt)} />
          {:else}
            <p class="empty">No doubts. Still put the reading beside the scan before trusting it.</p>
          {/each}
        </div>
      </section>
    </div>
  {/if}
{/if}

<style>
  .list { max-width: 720px; margin-top: var(--s4); overflow: hidden; }
  .pick { display: flex; justify-content: space-between; padding: 12px var(--s3); border-bottom: 1px solid var(--line-soft); color: var(--text); }
  .pick:hover { background: var(--control-hover); text-decoration: none; }
  .title { color: var(--text-strong); }
  .dim { color: var(--text-dim); font-size: var(--text-small); }
  .empty { color: var(--text-dim); padding: var(--s3); margin: 0; }
  .head { display: flex; align-items: flex-start; gap: var(--s3); flex-wrap: wrap; }
  .grow { flex: 1; min-width: 0; }
  .lede { display: flex; gap: var(--s2); align-items: center; flex-wrap: wrap; }
  .actions { display: flex; gap: var(--s2); flex-wrap: wrap; }
  .narrow { display: none; margin-top: var(--s3); }
  .panes {
    margin-top: var(--s4); display: grid; gap: var(--s3);
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) 360px;
    height: calc(100vh - var(--h-menubar) - 160px); min-height: 420px;
  }
  .pane { display: flex; flex-direction: column; min-height: 0; background: var(--chrome); border: 1px solid var(--line); border-radius: var(--r-card); overflow: hidden; }
  .pane-head { height: var(--h-panelhead); flex: none; display: flex; align-items: center; justify-content: space-between; padding: 0 var(--s3); border-bottom: 1px solid var(--line); }
  .pager { display: flex; align-items: center; gap: 4px; color: var(--text-muted); }
  .pager .btn { height: 26px; padding: 0 8px; }
  /* The scan and the music are content, not chrome: paper-white in both themes. */
  .paper { flex: 1; overflow: auto; background: #ffffff; }
  .paper img { display: block; width: 100%; height: auto; }
  .score :global(svg) { display: block; width: 100%; height: auto; }
  .score :global(rect.picked) { stroke-width: 2.5px; vector-effect: non-scaling-stroke; }
  .rows { overflow: auto; flex: 1; }
  .warnings { padding: 8px var(--s3); border-bottom: 1px solid var(--line-soft); background: var(--caution-bg); }
  .warn-title { color: var(--caution); font-size: var(--text-small); font-weight: 600; }
  .warnings p { margin: 4px 0 0; font-size: var(--text-small); color: var(--text); overflow-wrap: anywhere; }
  .note { margin: 0; padding: 8px var(--s3); font-size: var(--text-small); color: var(--text-muted); border-bottom: 1px solid var(--line-soft); }
  @media (max-width: 1023px) {
    .narrow { display: inline-flex; }
    .panes { grid-template-columns: minmax(0, 1fr); height: calc(100vh - var(--h-menubar) - var(--h-bottomnav) - 200px); }
    .panes[data-view="scan"] .reading, .panes[data-view="scan"] .doubts,
    .panes[data-view="reading"] .scan, .panes[data-view="reading"] .doubts,
    .panes[data-view="doubts"] .scan, .panes[data-view="doubts"] .reading { display: none; }
  }
</style>

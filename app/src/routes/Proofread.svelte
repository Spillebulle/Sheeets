<script lang="ts">
  // Proofreading a reading against its scan: tap a bar and say it is right,
  // wrong or lacking something; mark a stretch as proofread; pin what the
  // reading dropped onto the scan; and, by choice, send it to the developers.
  // Review asks about the bars the reading doubted.  This page is for the
  // rest of them, which is where a wrong bar that nothing doubted is found.
  import { api } from "../lib/client.svelte";
  import {
    MISSING, changeLine, columnState, measureIndex, partOfStaff, progress, remarkLine, withMark, withRemark, withoutRemark,
    type PieceFeedback, type Remark,
  } from "../lib/feedback";
  import { Outbox, isNamed, newId, realId } from "../lib/outbox";
  import { Scans } from "../lib/pages";
  import { relative } from "../lib/time";
  import type { Piece, Version } from "../lib/types";
  import BarFeedback from "../components/BarFeedback.svelte";
  import SendFeedback from "../components/SendFeedback.svelte";

  let { pieceId }: { pieceId: string } = $props();

  let pieces = $state<Piece[]>([]);
  let piece = $state<Piece | null>(null);
  let version = $state<Version | null>(null);
  let feedback = $state<PieceFeedback | null>(null);
  let error = $state("");
  let view: "reading" | "said" = $state("reading");
  let scanPage = $state(1);
  let scanUrl = $state("");
  let scorePage = $state(1);
  let scoreSvg = $state("");
  let scoreBox: HTMLDivElement | undefined = $state();
  let scans: Scans | null = null;
  let svgs: string[] = [];
  let before: number[] = [];     // measures drawn on the pages before each page
  let scorePages = $state(0);
  let picked = $state<{ part: string; measure: number } | null>(null);
  let pin = $state<{ x: number; y: number } | null>(null);
  let pinText = $state("");

  const shown = $derived(feedback ? progress(feedback) : null);
  const scanCount = $derived(piece?.scan_pages ?? 0);
  const numbers = $derived(feedback?.bars[0]?.numbers ?? []);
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
      const from = version.id;
      const drawn = async (page: number) => {
        const response = await api.request("GET", `/api/versions/${from}/score/${page}.svg`, undefined, true);
        return { svg: await response.text(), pages: Number(response.headers.get("X-Pages") ?? "1") };
      };
      svgs = []; before = [];
      const [found, first] = await Promise.all([api.get<PieceFeedback>(`/api/pieces/${id}/feedback`), drawn(1), showScan(1)]);
      feedback = found; base = found;
      svgs = [first.svg]; before = [0];
      scorePages = first.pages;
      showScore(1);
      // The other pages behind the first, all at once.  A bar's place in the
      // file is counted from the measures drawn before it.
      const rest = await Promise.all(Array.from({ length: first.pages - 1 }, (_, k) => drawn(k + 2)));
      if (version?.id !== from) return;
      svgs = [first.svg, ...rest.map((r) => r.svg)];
      before = []; let bars = 0;
      for (const svg of svgs) { before.push(bars); bars += (svg.match(/class="measure"/g) ?? []).length; }
    } catch (e) { error = (e as Error).message; }
  }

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
    requestAnimationFrame(tint);
  }

  const outbox = new Outbox((failed) => {
    if (failed) error = failed;
    refresh().catch((e) => {
      error ||= (e as Error).message;
      if (failed && base) { feedback = base; requestAnimationFrame(tint); }
    });
  });

  // The screen first, the server behind it (`lib/outbox.ts`).
  function tell(next: PieceFeedback, send: () => Promise<unknown>) {
    error = "";
    feedback = next;
    requestAnimationFrame(tint);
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

  function showScore(page: number) {
    scoreSvg = svgs[page - 1] ?? "";
    scorePage = page;
    requestAnimationFrame(tint);
  }

  /** Which bar of the file each measure drawn on this page is. */
  function drawn(): { group: SVGGElement; index: number }[] {
    if (!scoreBox) return [];
    const out: { group: SVGGElement; index: number }[] = [];
    scoreBox.querySelectorAll<SVGGElement>("g.measure").forEach((group, at) => {
      const index = measureIndex(numbers, group.getAttribute("data-n"), (before[scorePage - 1] ?? 0) + at);
      if (index !== null) out.push({ group, index });
    });
    return out;
  }

  // A bar is where it was drawn for as long as its page is on the screen.
  const boxes = new WeakMap<SVGGElement, DOMRect>();
  function boxOf(group: SVGGElement): DOMRect {
    let box = boxes.get(group);
    if (!box) { box = group.getBBox(); if (box.width) boxes.set(group, box); }
    return box;
  }

  /**
   * Lay a tinted, tappable box over every bar: green where it is vouched
   * for, red where it is called wrong, amber where the page is unclear, and
   * outlined where it is the bar chosen.  The box is what takes the tap, so
   * the white of a bar is as good a target as its notes.
   */
  function tint() {
    if (!scoreBox || !feedback) return;
    scoreBox.querySelectorAll("rect.said").forEach((r) => r.remove());
    const style = getComputedStyle(document.documentElement);
    const colour = { right: style.getPropertyValue("--good").trim(), wrong: style.getPropertyValue("--critical").trim(),
      unclear: "#6b7280", open: "transparent" };   // grey on the white page: left out, not wrong
    const accent = style.getPropertyValue("--accent").trim();
    // Every bar is measured before anything is put in: a box added between two
    // makes the browser lay the whole page out again for the second.
    const bars = drawn().filter(({ group }) => group.parentNode).map((d) => ({ ...d, box: boxOf(d.group) }));
    const noted = new Set(feedback.remarks.filter((r) => r.version_id === feedback!.version_id && r.measure !== null)
      .map((r) => r.measure));
    for (const { group, index, box } of bars) {
      const state = columnState(feedback, index);
      const rect = document.createElementNS("http://www.w3.org/2000/svg", "rect");
      rect.setAttribute("class", "said");
      rect.setAttribute("data-index", String(index));
      rect.setAttribute("x", String(box.x)); rect.setAttribute("y", String(box.y - box.height * 0.25));
      rect.setAttribute("width", String(box.width)); rect.setAttribute("height", String(box.height * 1.5));
      // Verovio's own styles colour every stroke in the page black, so the
      // colours are set on the element itself.
      const chosen = picked?.measure === index;
      rect.style.setProperty("fill", state === "open" ? (chosen ? accent : "#000") : colour[state], "important");
      rect.style.setProperty("fill-opacity", state === "open" ? (chosen ? "0.12" : "0") : "0.24", "important");
      rect.style.setProperty("stroke", chosen ? accent : noted.has(index) ? "#4b5563" : "transparent", "important");
      rect.style.setProperty("stroke-dasharray", chosen ? "none" : "6 4", "important");
      rect.style.setProperty("pointer-events", "all");
      rect.style.setProperty("cursor", "pointer");
      group.parentNode!.appendChild(rect);
    }
  }

  function tap(event: MouseEvent) {
    const rect = (event.target as Element).closest?.("rect.said");
    if (!rect || !feedback || !scoreBox) return;
    const index = Number(rect.getAttribute("data-index"));
    // Which staff of the bar was nearest the tap decides the part.
    const group = drawn().find((d) => d.index === index)?.group;
    let nearest = 0, best = Infinity;
    group?.querySelectorAll("g.staff").forEach((staff, at) => {
      const box = staff.getBoundingClientRect();
      const away = Math.abs(event.clientY - (box.top + box.height / 2));
      if (away < best) { best = away; nearest = at; }
    });
    const part = partOfStaff(feedback.bars, nearest);
    if (part === null) return;
    picked = { part, measure: index };
    tint();
  }

  function pick(part: string | null, measure: number | null) {
    if (part === null || measure === null) return;
    picked = { part, measure };
    view = "reading";
    // Show the page the bar is drawn on.
    for (let page = 1; page <= scorePages; page++) {
      const last = page < scorePages ? before[page] : Infinity;
      if (measure >= before[page - 1] && measure < last) { showScore(page); return; }
    }
    tint();
  }

  function place(event: MouseEvent) {
    const box = (event.currentTarget as HTMLElement).getBoundingClientRect();
    pin = { x: (event.clientX - box.left) / box.width, y: (event.clientY - box.top) / box.height };
    pinText = "";
  }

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
  <div class="head">
    <div class="grow">
      <h1>{piece?.title ?? ""}</h1>
      <p class="lede">
        {#if shown}<span class="badge" class:good={whole} class:caution={shown.wrong > 0}>{shown.label}</span>{/if}
        <span class="dim">Tap a bar in the reading. Tap the scan to mark something the reading lacks.</span>
      </p>
    </div>
    <a class="btn outline" href={`#/review/${pieceId}`}>Back to the doubts</a>
  </div>
  {#if error}<p class="error">{error}</p>{/if}

  <div class="seg narrow" role="group" aria-label="Show">
    <button class:on={view === "reading"} onclick={() => (view = "reading")}>Scan and reading</button>
    <button class:on={view === "said"} onclick={() => (view = "said")}>Said and sent</button>
  </div>

  {#if version && feedback}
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
        <div class="paper">
          {#if scanUrl}
            <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
            <div class="sheet" onclick={place}>
              <img src={scanUrl} alt={`Scan, page ${scanPage}`} />
              {#each pins as r (r.id)}
                <span class="pin" style={`left:${(r.x ?? 0) * 100}%;top:${(r.y ?? 0) * 100}%`} title={remarkLine(r).what}></span>
              {/each}
              {#if pin}<span class="pin new" style={`left:${pin.x * 100}%;top:${pin.y * 100}%`}></span>{/if}
            </div>
          {/if}
        </div>
        {#if pin}
          <div class="sheet-form">
            <div class="hint">What is printed here that the reading lacks?</div>
            <div class="chips">
              {#each MISSING as thing (thing.what)}
                <button class="btn" onclick={() => say("missing", thing.what)}>{thing.label}</button>
              {/each}
            </div>
            <form class="note" onsubmit={(e) => { e.preventDefault(); if (pinText.trim()) say("note"); }}>
              <input class="field" placeholder="Or a note about this place" bind:value={pinText} aria-label="A note about this place" />
              <button class="btn" disabled={!pinText.trim()}>Add note</button>
              <button class="btn ghost" type="button" onclick={() => (pin = null)}>Cancel</button>
            </form>
          </div>
        {/if}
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
        <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
        <div class="paper score" bind:this={scoreBox} onclick={tap}>{@html scoreSvg}</div>
        {#if picked}
          <div class="bar-sheet">
            <BarFeedback versionId={version.id} part={picked.part} measure={picked.measure}
              number={feedback.bars.find((b) => b.part === picked?.part)?.numbers[picked.measure] ?? ""}
              {feedback} onsay={tell} />
          </div>
        {/if}
      </section>

      <section class="pane said">
        <div class="pane-head"><span class="eyebrow">Said and sent</span></div>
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

          <div class="eyebrow sub">Remarks <span class="figure">{feedback.remarks.length}</span></div>
          {#each feedback.remarks as r (r.id)}
            {@const line = remarkLine(r)}
            <div class="row">
              <button class="link" onclick={() => (r.measure !== null ? pick(r.part, r.measure) : r.page ? (view = "reading", showScan(r.page)) : null)}>
                <span class="title">{line.where}</span><span class="what">{line.what}</span>
              </button>
              <button class="btn ghost" title="Take this back" onclick={() => take(r)}>✕</button>
            </div>
          {:else}
            <p class="empty">None yet.</p>
          {/each}

          {#if feedback.changes.length}
            <div class="eyebrow sub">Corrected since the reading <span class="figure">{feedback.changes.length}</span></div>
            {#each feedback.changes as c}
              <div class="row">
                <button class="link" onclick={() => pick(c.part, c.new)}>
                  <span class="title">{changeLine(c)}</span>
                  {#if c.was || c.now}<span class="what mono">{c.was || "-"} → {c.now || "-"}</span>{/if}
                </button>
              </div>
            {/each}
          {/if}

          <div class="eyebrow sub">Send to the developers</div>
          <SendFeedback {feedback} ready={() => outbox.idle()} onchange={() => refresh().catch((e) => { error = (e as Error).message; })} />
        </div>
      </section>
    </div>
  {/if}
{/if}

<style>
  .list { max-width: 720px; margin-top: var(--s4); overflow: hidden; }
  .choose { display: flex; justify-content: space-between; padding: 12px var(--s3); border-bottom: 1px solid var(--line-soft); color: var(--text); }
  .choose:hover { background: var(--control-hover); text-decoration: none; }
  .title { color: var(--text-strong); }
  .dim { color: var(--text-dim); font-size: var(--text-small); }
  .empty { color: var(--text-dim); padding: var(--s2) var(--s3); margin: 0; font-size: var(--text-small); }
  .head { display: flex; align-items: flex-start; gap: var(--s3); flex-wrap: wrap; }
  .grow { flex: 1; min-width: 0; }
  .lede { display: flex; gap: var(--s2); align-items: center; flex-wrap: wrap; }
  .narrow { display: none; margin-top: var(--s3); }
  .panes {
    margin-top: var(--s4); display: grid; gap: var(--s3);
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) 340px;
    height: calc(100vh - var(--h-menubar) - 160px); min-height: 420px;
  }
  .pane { display: flex; flex-direction: column; min-height: 0; background: var(--chrome); border: 1px solid var(--line); border-radius: var(--r-card); overflow: hidden; }
  .pane-head { height: var(--h-panelhead); flex: none; display: flex; align-items: center; justify-content: space-between; padding: 0 var(--s3); border-bottom: 1px solid var(--line); }
  .pager { display: flex; align-items: center; gap: 4px; color: var(--text-muted); }
  .pager .btn { height: 26px; padding: 0 8px; }
  /* The scan and the music are content, not chrome: paper-white in both themes. */
  .paper { flex: 1; overflow: auto; background: #ffffff; min-height: 0; }
  .sheet { position: relative; cursor: crosshair; }
  .sheet img { display: block; width: 100%; height: auto; }
  .pin {
    position: absolute; width: 18px; height: 18px; margin: -9px 0 0 -9px; border-radius: 50%;
    border: 2px solid var(--caution); background: color-mix(in oklab, var(--caution) 30%, transparent); pointer-events: none;
  }
  .pin.new { border-color: var(--accent); background: color-mix(in oklab, var(--accent) 30%, transparent); }
  .score :global(svg) { display: block; width: 100%; height: auto; }
  .score :global(rect.said) { stroke-width: 2.5px; vector-effect: non-scaling-stroke; }
  .bar-sheet, .sheet-form { flex: none; border-top: 1px solid var(--line); max-height: 55%; overflow: auto; }
  .sheet-form { padding: var(--s3); display: flex; flex-direction: column; gap: var(--s2); }
  .chips { display: flex; flex-wrap: wrap; gap: 6px; }
  .chips .btn, .note .btn, .note .field { min-height: 36px; height: auto; }
  .note { display: flex; gap: var(--s2); }
  .hint { margin: 0; color: var(--text-muted); font-size: var(--text-small); }
  .scroll { overflow: auto; flex: 1; }
  .block { padding: var(--s3); display: flex; flex-direction: column; gap: var(--s2); border-bottom: 1px solid var(--line-soft); }
  .legend { display: flex; flex-wrap: wrap; gap: var(--s3); font-size: var(--text-small); color: var(--text-muted); }
  .sw { display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin-right: 5px; border: 1px solid var(--line); }
  .sw.good { background: var(--good-bg); border-color: var(--good); }
  .sw.critical { background: var(--critical-bg); border-color: var(--critical); }
  .sw.grey { background: var(--control); border-color: var(--text-dim); }
  .sw.noted { border: 1px dashed var(--text-muted); }
  .wide { width: 100%; justify-content: center; min-height: 36px; height: auto; white-space: normal; padding: 6px 12px; }
  .sub { padding: var(--s3) var(--s3) 4px; display: flex; gap: var(--s2); align-items: baseline; }
  .row { display: flex; align-items: center; border-bottom: 1px solid var(--line-soft); }
  .row .btn { height: 28px; padding: 0 8px; }
  .link { flex: 1; min-width: 0; text-align: left; background: transparent; border: 0; cursor: pointer; padding: 8px var(--s3); display: flex; flex-direction: column; gap: 2px; font: var(--text-control) var(--font-ui); color: var(--text); }
  .link:hover { background: var(--control-hover); }
  .what { color: var(--text-muted); font-size: var(--text-small); overflow-wrap: anywhere; }
  .mono { font-family: var(--font-figure); font-size: var(--text-tiny); }
  /* Up to a tablet held upright (the Tab M11 is 1200 wide) the scan sits
     above the reading, both the full width: three columns there drew the
     music too small to read a notehead, and one pane at a time would take
     the scan away from the reading it is held against. */
  @media (max-width: 1279px) {
    .narrow { display: inline-flex; }
    .panes { grid-template-columns: minmax(0, 1fr); grid-template-rows: minmax(0, 2fr) minmax(0, 3fr); height: calc(100vh - var(--h-menubar) - var(--h-bottomnav) - 150px); }
    .panes[data-view="said"] { grid-template-rows: minmax(0, 1fr); }
    .panes[data-view="reading"] .said,
    .panes[data-view="said"] .scan, .panes[data-view="said"] .reading { display: none; }
  }
</style>

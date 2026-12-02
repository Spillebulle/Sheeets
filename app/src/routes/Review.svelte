<script lang="ts">
  import { Download, Pencil, RotateCw, Trash2, Undo2 } from "@lucide/svelte";
  import { api, go } from "../lib/client.svelte";
  import { tick } from "svelte";
  import { OFFERS, reviewOrder, summary, target, type Doubt } from "../lib/doubts";
  import {
    canUndo, doneLine, headings, keyMeaning, neighbour, nextToAnswer, request, sameBar, staysPut, toAnswer,
    type Choice, type Done, type Look,
  } from "../lib/choices";
  import Compare from "../components/Compare.svelte";
  import { relative } from "../lib/time";
  import type { Piece, Version } from "../lib/types";
  import DoubtRow from "../components/DoubtRow.svelte";
  import { Outbox } from "../lib/outbox";
  import { Scans } from "../lib/pages";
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
  const svgCache = new Map<number, Promise<string>>();
  let scans: Scans | null = null;
  let stopFollowing: (() => void) | null = null;
  // What each doubt offers to choose between, as the server drew it, by the
  // doubt.  Taking an offer makes a new version; what is kept of the other
  // bars is theirs in that one too.
  const looks = new Map<number, Promise<Look>>();
  let look = $state<Look | null>(null);
  let busy = $state(false);
  let larger = $state(false);
  let done = $state<Done[]>([]);          // the choices made here, the last one last
  let rowsBox: HTMLDivElement | undefined = $state();
  let scanBox: HTMLDivElement | undefined = $state();

  const order = $derived(version ? reviewOrder(version.doubts) : []);
  const heads = $derived(headings(order));
  const current = $derived(version?.doubts.find((d) => d.index === selected) ?? null);
  const left = $derived(order.filter(toAnswer).length);
  const last = $derived(done.at(-1));
  // Where the selected bar is on the scan page now shown, for the outline.
  const mark = $derived(look?.scan?.box && look.scan.page === scanPage && look.index === selected ? look.scan.box : null);
  const reading = $derived(piece?.job && !canRescan(piece) ? describeJob(piece.job).label : "");

  const shown = $derived(version ? summary(version) : null);
  const scanCount = $derived(piece?.scan_pages ?? 0);

  async function loadList() {
    try {
      pieces = (await api.get<Piece[]>("/api/pieces")).filter((p) => p.current_version_id);
    } catch (e) { error = (e as Error).message; }
  }

  async function loadPiece(id: string) {
    error = ""; version = null; selected = null; look = null; done = []; svgCache.clear(); looks.clear(); scanUrl = ""; scoreSvg = "";
    try {
      piece = await api.get<Piece>(`/api/pieces/${id}`);
      if (piece.job && !canRescan(piece) && !stopFollowing) followJob(piece.job);
      if (!piece.current_version_id) { error = "This piece has not been read yet."; return; }
      version = await api.get<Version>(`/api/versions/${piece.current_version_id}`);
      scans?.close();
      scans = new Scans(api, id, scanCount);
      // Open on the first doubt there is to answer, ready to choose.
      const first = reviewOrder(version.doubts).find(toAnswer);
      if (first && selected === null) await pick(first);
      await Promise.all([scanUrl ? null : showScan(scanPage), scoreSvg ? null : showScore(1)]);
    } catch (e) { error = (e as Error).message; }
  }

  $effect(() => {
    if (pieceId) loadPiece(pieceId); else loadList();
    return () => { stopFollowing?.(); stopFollowing = null; scans?.close(); };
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

  let wantedScan = 1;
  async function showScan(page: number) {
    if (!scans) return;
    wantedScan = page;
    try {
      const url = await scans.page(page);
      if (wantedScan !== page) return;
      scanUrl = url;
      scanPage = page;
    } catch (e) { note = (e as Error).message; }
  }

  /** A page of the reading; the first one asked for brings the others along,
   *  since the page a bar is on is found by looking. */
  function svgOf(page: number): Promise<string> {
    if (!version) return Promise.resolve("");
    const from = version.id;
    let found = svgCache.get(page);
    if (!found) {
      const alone = svgCache.size === 0;
      found = (async () => {
        const response = await api.request("GET", `/api/versions/${from}/score/${page}.svg`, undefined, true);
        const count = Number(response.headers.get("X-Pages") ?? "0");
        if (version?.id === from) {
          scorePages = count;
          if (alone) for (let near = 1; near <= count; near++) if (near !== page) svgOf(near).catch(() => {});
        }
        return response.text();
      })();
      svgCache.set(page, found);
      found.catch(() => { if (svgCache.get(page) === found) svgCache.delete(page); });
    }
    return found;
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

  function lookOf(doubt: Doubt): Promise<Look> {
    let found = looks.get(doubt.index);
    if (!found) {
      // A bar just changed is drawn from the version that is being made.
      found = (taking.some((t) => sameBar(t, doubt)) ? outbox.idle() : Promise.resolve())
        .then(() => api.get<Look>(`/api/versions/${version?.id}/doubts/${doubt.index}/choices`));
      looks.set(doubt.index, found);
      found.catch(() => looks.delete(doubt.index));
    }
    return found;
  }

  async function pick(doubt: Doubt) {
    selected = doubt.index;
    note = "";
    look = null;
    const aim = target(doubt);
    // The choices and the place on the scan are asked for at once, and the
    // doubts likely to come next are asked for ahead, so a tap is not a wait.
    const asked = lookOf(doubt).catch(() => ({ index: doubt.index, choices: [], scan: null }) as Look);
    const ahead = order.slice(order.findIndex((d) => d.index === doubt.index) + 1).filter(toAnswer).slice(0, 3);
    asked.then(async () => { for (const next of ahead) await lookOf(next).catch(() => {}); });
    tick().then(() => showRow(doubt.index));
    if (aim.scanPage && (aim.scanPage !== scanPage || !scanUrl)) showScan(aim.scanPage);
    asked.then(async (found) => {
      if (selected !== doubt.index) return;
      look = found;
      if (found.scan && found.scan.page !== scanPage) await showScan(found.scan.page);
      await tick();
      scanBox?.querySelector(".mark")?.scrollIntoView?.({ block: "center", inline: "nearest" });
    });
    if (!aim.measureNumber) {
      outline(null);
      return;
    }
    for (let page = 1; page <= Math.max(scorePages, 1); page++) {
      const svg = await svgOf(page);
      if (svg.includes(`data-n="${aim.measureNumber}"`)) {
        if (selected === doubt.index) await showScore(page, aim.measureNumber);
        return;
      }
    }
    note = `Bar ${aim.measureNumber} is not drawn in the reading.`;
  }

  /** Bring a doubt's row to the top of the list, without moving the page. */
  function showRow(index: number) {
    const row = rowsBox?.querySelector<HTMLElement>(`[data-doubt="${index}"]`);
    if (!row || !rowsBox) return;
    rowsBox.scrollTop += row.getBoundingClientRect().top - rowsBox.getBoundingClientRect().top - 4;
  }

  function whereOf(doubt: Doubt): string {
    return doubt.number ? `Bar ${doubt.number}` : doubt.page ? `Page ${doubt.page}` : "The whole piece";
  }

  /** Once a doubt is answered, on to the next one there is to answer. */
  async function advance(from: number) {
    const next = nextToAnswer(order, from);
    if (next) await pick(next);
    else note = "Every doubt has an answer. Still put the reading beside the scan before trusting it.";
  }

  // Everything answered or taken goes to the server behind the screen, in the
  // order it was pressed (`lib/outbox.ts`).  An answer is given to whatever
  // version is current when its turn comes: a take before it has made another.
  const outbox = new Outbox(async (failed) => {
    if (failed) error = failed;
    const changed = taking.length > 0;
    taking = [];
    if (!piece || !version || !(changed || failed)) return;
    const asked = version.id;
    try {
      const found = await api.get<Version>(`/api/versions/${asked}`);
      if (version?.id !== asked || outbox.waiting) return;
      version = found;
      if (failed) { looks.clear(); done = []; }     // what was refused is still to answer
    } catch (e) { error ||= (e as Error).message; return; }
    if (changed) {
      // The reading as it now is; the old picture stays until the new one is here.
      svgCache.clear();
      const measure = current ? target(current).measureNumber : null;
      await showScore(scorePage, measure);
    }
  });
  let taking: Doubt[] = [];            // taken here and not yet in the version shown

  function answer(doubt: Doubt, state: Doubt["state"]) {
    if (!version || busy) return;
    error = "";
    outbox.send(() => api.put(`/api/versions/${version!.id}/doubts/${doubt.index}`, { state }));
    done = [...done, { kind: "answer", version: version.id, doubt: doubt.index, before: doubt.state, after: state, where: whereOf(doubt) }];
    version = { ...version, doubts: version.doubts.map((d) => (d.index === doubt.index ? { ...d, state } : d)) };
    // An answer taken back leaves the doubt open, here, to answer again.
    if (state !== "open") advance(doubt.index);
  }

  // What the doubt offers (the other engine's bar, the printed rhythm, a bar
  // put in or taken out, the bar before again) goes in as a new version; the
  // reading as it was is kept, which is what Undo goes back to.  The server
  // keeps every doubt on its bar when bars move.
  async function take(index: number) {
    if (!version || !piece || busy) return;
    const doubt = version.doubts.find((d) => d.index === index);
    if (!doubt) return;
    error = "";
    const what = OFFERS[doubt.take ?? "second-engine-bar"]?.done ?? "the suggestion was put in the file";
    const from = version.id, mine: Done = { kind: "take", version: from, parent: from, doubt: index, where: whereOf(doubt), what };
    const at = done.length;
    const inPlace = staysPut(doubt.take);
    let refused = false;
    const make = async () => {
      const parent = version!.id;
      const made = await api.post<{ version: string; said: string }>(`/api/versions/${parent}/doubts/${index}/take`)
        .catch((e) => { refused = true; throw e; });
      piece = { ...piece!, current_version_id: made.version };
      version = { ...version!, id: made.version };
      // What was chosen after this one is on the version this one made.
      done = done.map((d, k) => (k === at ? { ...mine, version: made.version, parent }
        : k > at && d.version === parent ? { ...d, version: made.version } : d));
    };
    taking = [...taking, doubt];
    done = [...done, mine];
    // The choices of every other doubt on this bar are of the bar as it was.
    for (const d of version.doubts) if (d.index !== index && sameBar(d, doubt)) looks.delete(d.index);
    outbox.send(make);
    if (inPlace) {
      version = { ...version, doubts: version.doubts.map((d) => (d.index === index ? { ...d, state: "taken" } : d)) };
      advance(index);
      return;
    }
    // The bars after this one move: nothing more is shown until they have.
    busy = true; looks.clear();
    await outbox.idle();
    try { if (!refused) version = await api.get<Version>(`/api/versions/${version!.id}`); }
    catch (e) { error = (e as Error).message; }
    busy = false;
    if (!refused) await advance(index);
  }

  /** A card was tapped: the file's bar is "right", another is taken or, where
   *  it cannot be, marks the bar as still to fix. */
  async function choose(choice: Choice) {
    if (!current) return;
    const asked = request(choice, current);
    if (asked.kind === "take") await take(asked.doubt);
    else await answer(current, asked.state);
  }

  /** Take the last choice back.  An answer returns to what it was; a take
   *  returns to the version it was made from, where the doubt is open again. */
  async function undo() {
    if (busy) return;
    busy = true;
    await outbox.idle();
    busy = false;
    const top = done.at(-1);
    if (!top || !version || !piece) return;
    if (!canUndo(top, version.id)) { note = "The last choice was made on another version, so it cannot be undone from here."; done = []; return; }
    error = ""; busy = true;
    try {
      if (top.kind === "answer") {
        await api.put(`/api/versions/${version.id}/doubts/${top.doubt}`, { state: top.before });
        version = { ...version, doubts: version.doubts.map((d) => (d.index === top.doubt ? { ...d, state: top.before } : d)) };
      } else {
        await api.put(`/api/pieces/${piece.id}`, { current_version_id: top.parent });
        svgCache.clear(); looks.clear();
        piece = { ...piece, current_version_id: top.parent };
        version = await api.get<Version>(`/api/versions/${top.parent}`);
        showScore(scorePage);
      }
      done = done.slice(0, -1);
      busy = false;
      const back = version.doubts.find((d) => d.index === top.doubt);
      if (back) await pick(back);
      note = `Undone: ${top.where} is as it was.`;
    } catch (e) { error = (e as Error).message; }
    busy = false;
  }

  function move(by: 1 | -1) {
    const to = neighbour(order, selected, by);
    if (to && to.index !== selected) pick(to);
  }

  // The keys: 1 to 9 choose a card, 0 or N neither, U unclear, the arrows
  // move, Z undoes, Enter opens the larger view.  Never while typing, and
  // never with Ctrl, Alt or the command key held (those are the browser's).
  function onkey(event: KeyboardEvent) {
    if (event.ctrlKey || event.altKey || event.metaKey || !version) return;
    const target = event.target as HTMLElement | null;
    if (target?.closest("input, textarea, select, [contenteditable]")) return;
    if ((event.key === "Enter" || event.key === " ") && target?.closest("button, a, summary")) return;
    const cards = current && current.state !== "taken" ? look?.choices ?? [] : [];
    const meant = keyMeaning(event.key, cards.length);
    if (!meant) return;
    if (meant.do === "close") { if (larger) { larger = false; event.preventDefault(); } return; }
    event.preventDefault();
    if (meant.do === "move") return move(meant.by);
    if (meant.do === "undo") { undo(); return; }
    if (!current || busy) return;
    if (meant.do === "larger") { larger = true; return; }
    // Until the choices have arrived there is nothing to have looked at.
    if (!look || look.index !== current.index || current.state === "taken") return;
    if (meant.do === "choose") choose(cards[meant.card]);
    else answer(current, current.state === meant.do ? "open" : meant.do);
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

<svelte:window onkeydown={onkey} />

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
        <div class="paper" bind:this={scanBox}>
          {#if scanUrl}
            <div class="sheet">
              <img src={scanUrl} alt={`Scan, page ${scanPage}`} />
              {#if mark}
                <div class="mark" style:left={`${mark[0] * 100}%`} style:top={`${mark[1] * 100}%`}
                  style:width={`${(mark[2] - mark[0]) * 100}%`} style:height={`${(mark[3] - mark[1]) * 100}%`}></div>
              {/if}
            </div>
          {/if}
        </div>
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
        <div class="pane-head"><span class="eyebrow">Doubts</span>
          <span class="figure" title="Doubts still to answer, of all that are listed">{left} to answer · {version.doubts.length}</span></div>
        {#if version.warnings.length}
          <details class="warnings">
            <summary class="warn-title">{version.warnings.length} {version.warnings.length === 1 ? "warning" : "warnings"} from the reading</summary>
            {#each version.warnings as warning}<p>{warning}</p>{/each}
          </details>
        {/if}
        {#if last}
          <div class="last">
            <span class="said">{doneLine(last)}</span>
            {#if last.kind === "answer" && (last.after === "wrong" || last.after === "suggestion")}
              <a class="btn outline" href={`#/edit/${pieceId}/${last.doubt}`} title="Open the editor at this bar and write what the page prints">
                <Pencil size={16} strokeWidth={1.5} />Fix in the editor</a>
            {/if}
            <button class="btn outline undo" onclick={undo} disabled={busy} title="Take the last choice back (Z)">
              <Undo2 size={16} strokeWidth={1.5} />Undo</button>
          </div>
        {/if}
        {#if note}<p class="note">{note}</p>{/if}
        <div class="rows" bind:this={rowsBox}>
          {#each order as doubt (doubt.index)}
            {@const head = heads.get(doubt.index)}
            {#if head}
              <div class="heading"><div class="heading-title">{head.title}</div><p>{head.text}</p></div>
            {/if}
            <DoubtRow {doubt} selected={selected === doubt.index} look={selected === doubt.index ? look : null}
              {scanUrl} {pieceId} {busy} onselect={() => { if (selected !== doubt.index) pick(doubt); }}
              onstate={(state) => answer(doubt, state)} onchoose={choose} onlarger={() => (larger = true)} />
          {:else}
            <p class="empty">No doubts. Still put the reading beside the scan before trusting it.</p>
          {/each}
        </div>
      </section>
    </div>
    {#if larger && current}
      <Compare doubt={current} {look} {scanUrl} {pieceId} {busy} {left} onchoose={choose}
        onstate={(state) => answer(current, state)} onmove={move} onclose={() => (larger = false)} />
    {/if}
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
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) clamp(360px, 30vw, 460px);
    height: calc(100vh - var(--h-menubar) - 160px); min-height: 420px;
  }
  .pane { display: flex; flex-direction: column; min-height: 0; background: var(--chrome); border: 1px solid var(--line); border-radius: var(--r-card); overflow: hidden; }
  .pane-head { height: var(--h-panelhead); flex: none; display: flex; align-items: center; justify-content: space-between; padding: 0 var(--s3); border-bottom: 1px solid var(--line); }
  .pager { display: flex; align-items: center; gap: 4px; color: var(--text-muted); }
  .pager .btn { height: 26px; padding: 0 8px; }
  /* The scan and the music are content, not chrome: paper-white in both themes. */
  .paper { flex: 1; overflow: auto; background: #ffffff; }
  .sheet { position: relative; }
  .paper img { display: block; width: 100%; height: auto; }
  /* The bar the selected doubt is about, outlined on the scan as it is in the reading. */
  .mark {
    position: absolute; pointer-events: none; border-radius: 3px;
    border: 2px solid var(--accent); background: color-mix(in oklab, var(--accent) 14%, transparent);
  }
  .score :global(svg) { display: block; width: 100%; height: auto; }
  .score :global(rect.picked) { stroke-width: 2.5px; vector-effect: non-scaling-stroke; }
  .rows { overflow: auto; flex: 1; }
  .warnings { flex: none; max-height: 40%; overflow: auto; padding: 8px var(--s3); border-bottom: 1px solid var(--line-soft); background: var(--caution-bg); }
  .warn-title { color: var(--caution); font-size: var(--text-small); font-weight: 600; cursor: pointer; }
  .warnings p { margin: 4px 0 0; font-size: var(--text-small); color: var(--text); overflow-wrap: anywhere; }
  .note { margin: 0; padding: 8px var(--s3); font-size: var(--text-small); color: var(--text-muted); border-bottom: 1px solid var(--line-soft); }
  .last { flex: none; display: flex; align-items: center; gap: var(--s2); flex-wrap: wrap; padding: 6px var(--s3); border-bottom: 1px solid var(--line-soft); background: var(--window); }
  .last .said { flex: 1; min-width: 140px; font-size: var(--text-small); color: var(--text); }
  .last .btn { height: 30px; gap: 6px; }
  .heading { padding: var(--s3) var(--s3) var(--s2); border-bottom: 1px solid var(--line-soft); background: var(--window); }
  .heading-title { font-size: var(--text-control); font-weight: 600; color: var(--text-strong); }
  .heading p { margin: 4px 0 0; font-size: var(--text-small); color: var(--text-muted); }
  @media (pointer: coarse) { .last .btn { height: 40px; } }
  /* An upright tablet: the scan and the reading side by side above, the
     doubts across the full width below, so the versions of a bar lie side by side. */
  @media (min-width: 1024px) and (orientation: portrait) {
    .panes {
      grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
      grid-template-rows: minmax(0, 2fr) minmax(0, 3fr);
    }
    .panes .doubts { grid-column: 1 / -1; }
  }
  @media (max-width: 1023px) {
    .narrow { display: inline-flex; }
    /* Tall enough that, with the head of the page scrolled away, a doubt's
       bar and the versions of it are on the screen together. */
    .panes { grid-template-columns: minmax(0, 1fr); height: calc(100dvh - var(--h-menubar) - var(--h-bottomnav) - 76px); }
    .panes[data-view="scan"] .reading, .panes[data-view="scan"] .doubts,
    .panes[data-view="reading"] .scan, .panes[data-view="reading"] .doubts,
    .panes[data-view="doubts"] .scan, .panes[data-view="doubts"] .reading { display: none; }
  }
</style>

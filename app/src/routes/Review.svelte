<script lang="ts">
  // The doubts of a reading, beside the page as it is played from
  // (`components/desk/Reading.svelte`) and its scan: each with the versions of
  // the bar there are to choose between, or the editor to write what is printed.
  import { Download, FileMusic, RotateCw, ScanSearch, Trash2, Undo2 } from "@lucide/svelte";
  import { api, before, go } from "../lib/client.svelte";
  import { tick } from "svelte";
  import { barOf, OFFERS, reviewOrder, summary, target, type Doubt } from "../lib/doubts";
  import {
    canUndo, doneLine, headings, keyMeaning, marksOn, neighbour, placesOf, nextToAnswer, request, sameBar, staysPut, toAnswer,
    type Choice, type Done, type Look,
  } from "../lib/choices";
  import { warningsSaid } from "../lib/about";
  import { percussion } from "../lib/percussion";
  import Compare from "../components/Compare.svelte";
  import { relative } from "../lib/time";
  import type { Piece, Version } from "../lib/types";
  import Desk from "../components/desk/Desk.svelte";
  import Reading, { type Span, type Tone } from "../components/desk/Reading.svelte";
  import ScanPane from "../components/desk/ScanPane.svelte";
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
  let drawn = $state("");                 // the version on the screen: the one before a choice, until it is here
  let note = $state("");
  let beside: "scan" | "reading" = $state("reading");      // where there is room for one of them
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
  let scanPane: ReturnType<typeof ScanPane> | undefined = $state();

  const order = $derived(version ? reviewOrder(version.doubts) : []);
  const heads = $derived(headings(order));
  const current = $derived(version?.doubts.find((d) => d.index === selected) ?? null);
  const left = $derived(order.filter(toAnswer).length);
  const warnings = $derived(warningsSaid(version?.warnings ?? []));
  const parts = $derived(new Set((version?.doubts ?? []).map((d) => d.part).filter(Boolean)).size);
  const last = $derived(done.at(-1));
  // Where what the selected doubt is about stands on the scan page now shown.
  const marks = $derived(look?.index === selected ? marksOn(look, scanPage) : []);
  // Its own pictures of the page are cut out of this one: none from another page.
  const placeUrl = $derived((placesOf(look)[0]?.page ?? scanPage) === scanPage ? scanUrl : "");
  const reading = $derived(piece?.job && !canRescan(piece) ? describeJob(piece.job).label : "");

  const shown = $derived(version ? summary(version) : null);
  const scanCount = $derived(piece?.scan_pages ?? 0);

  async function loadList() {
    try {
      pieces = (await api.get<Piece[]>("/api/pieces")).filter((p) => p.current_version_id);
    } catch (e) { error = (e as Error).message; }
  }

  const LEFT = (id: string) => `sheeets.doubt.${id}`;
  async function loadPiece(id: string) {
    error = ""; version = null; selected = null; look = null; done = []; looks.clear(); scanUrl = "";
    try {
      piece = await api.get<Piece>(`/api/pieces/${id}`);
      if (piece.job && !canRescan(piece) && !stopFollowing) followJob(piece.job);
      if (!piece.current_version_id) { error = "This piece has not been read yet."; return; }
      version = await api.get<Version>(`/api/versions/${piece.current_version_id}`);
      scans?.close();
      scans = new Scans(api, id, scanCount);
      drawn = version.id;
      // Open on the first doubt there is to answer, ready to choose; back from
      // the editor, on the one after the bar that was put right there.
      const inOrder = reviewOrder(version.doubts), was = Number(sessionStorage.getItem(LEFT(id)) ?? NaN);
      sessionStorage.removeItem(LEFT(id));
      const first = (before().startsWith("edit/") && inOrder.some((d) => d.index === was) ? nextToAnswer(inOrder, was) : null) ?? inOrder.find(toAnswer);
      if (first && selected === null) await pick(first);
      if (!scanUrl) await showScan(scanPage);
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

  async function again(thorough = false) {
    if (!piece) return;
    error = "";
    try {
      const job = await rescan(api, piece.id, thorough);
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

  // The bars with a doubt still to answer, and the ones called wrong.
  const open = $derived(order.filter((d) => toAnswer(d) && typeof d.measure === "number").map((d) => d.measure as number));
  const bad = $derived((version?.doubts ?? []).filter((d) => d.state === "wrong" || d.state === "suggestion").map((d) => d.measure).filter((m): m is number => m !== null));
  function toneOf(bars: Span): { tone: Tone } {
    const here = (m: number) => bars.first <= m && m <= bars.last;
    return { tone: bad.some(here) ? "critical" : open.some(here) ? "doubt" : null };
  }
  /** A tap on a bar of the reading: its doubt, the next one if it has several. */
  function tapped(bars: Span) {
    const mine = order.filter((d) => d.measure !== null && bars.first <= d.measure && d.measure <= bars.last);
    const at = mine.findIndex((d) => d.index === selected);
    const next = mine[(at + 1) % mine.length] ?? null;
    if (next) pick(next);
    else note = `Nothing was doubted in bar ${version?.doubts.length ? bars.first + 1 : ""}. Proofread is for saying something about it, Edit for changing it.`.replace("bar .", "this bar.");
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
      const page = placesOf(found)[0]?.page ?? found.scan?.page;
      if (page && page !== scanPage) await showScan(page);
      await tick();
      scanPane?.showMark();
    });
    if (doubt.measure === null && !aim.measureNumber && aim.scanPage) beside = "scan";
  }

  /** Bring a doubt's row to the top of the list, without moving the page. */
  function showRow(index: number) {
    const row = rowsBox?.querySelector<HTMLElement>(`[data-doubt="${index}"]`);
    if (!row || !rowsBox) return;
    rowsBox.scrollTop += row.getBoundingClientRect().top - rowsBox.getBoundingClientRect().top - 4;
  }

  function leaveAt(doubt: number) { try { sessionStorage.setItem(LEFT(pieceId), String(doubt)); } catch { /* opens on the first */ } }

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
    drawn = version.id;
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
  async function take(index: number, instrument?: string) {
    if (!version || !piece || busy) return;
    const doubt = version.doubts.find((d) => d.index === index);
    if (!doubt) return;
    error = "";
    const what = instrument ? `${percussion(instrument)?.name.toLowerCase() ?? "the instrument"} from here on` : OFFERS[doubt.take ?? "second-engine-bar"]?.done ?? "the suggestion was put in the file";
    const from = version.id, mine: Done = { kind: "take", version: from, parent: from, doubt: index, where: whereOf(doubt), what };
    const at = done.length;
    const inPlace = staysPut(doubt.take);
    let refused = false;
    const make = async () => {
      const parent = version!.id;
      const made = await api.post<{ version: string; said: string }>(`/api/versions/${parent}/doubts/${index}/take`, instrument ? { instrument } : undefined)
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
    try { if (!refused) { version = await api.get<Version>(`/api/versions/${version!.id}`); drawn = version.id; } }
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
        looks.clear();
        piece = { ...piece, current_version_id: top.parent };
        version = await api.get<Version>(`/api/versions/${top.parent}`);
        drawn = version.id;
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
  <Desk {pieceId} title={piece?.title ?? ""} now="review" {error}>
    {#snippet sub()}
      {#if reading}Reading again · {reading}{:else if version && shown}<span class:caution={shown.tone === "caution"} class:good={shown.tone === "good"}>{shown.badge}</span> · {shown.engines}{/if}
    {/snippet}
    {#snippet menu()}
      <button onclick={() => download("score.musicxml")}><Download size={18} strokeWidth={1.5} />Download MusicXML</button>
      <button disabled={!version?.has_preview} onclick={() => download("preview.pdf")}
        title={version?.has_preview ? "The engraved preview" : "No preview was made for this reading."}><Download size={18} strokeWidth={1.5} />Download the preview PDF</button>
      <button onclick={() => download("doubts.json")}><Download size={18} strokeWidth={1.5} />Download the doubts</button>
      <button disabled={!piece || !canRescan(piece)} onclick={() => again()}
        title="Read the scan again with the engines as they are now; this reading is kept as an earlier version"><RotateCw size={18} strokeWidth={1.5} />Read the scan again</button>
      <button disabled={!piece || !canRescan(piece)} onclick={() => again(true)}
        title="Let a second engine read the scan as well. It takes about three times as long and lists more bars to check, many of them right. Most useful for scans of piano music."><ScanSearch size={18} strokeWidth={1.5} />Check more thoroughly</button>
      <button class="bad" onclick={remove} title="Delete this piece, its scan and every reading of it"><Trash2 size={18} strokeWidth={1.5} />Delete the piece</button>
    {/snippet}
    {#if version}
      <div class="panes" data-beside={beside}>
        {#if scanCount}
          <ScanPane bind:this={scanPane} url={scanUrl} page={scanPage} count={scanCount} onpage={showScan}>
            {#snippet over()}
              {#each marks as mark, i (i)}
                <div class="mark" data-mark style:left={`${mark[0] * 100}%`} style:top={`${mark[1] * 100}%`}
                  style:width={`${(mark[2] - mark[0]) * 100}%`} style:height={`${(mark[3] - mark[1]) * 100}%`}></div>
              {/each}
            {/snippet}
          </ScanPane>
        {/if}
        <Reading {pieceId} versionId={drawn || version.id} look={toneOf} chosen={current ? barOf(current) : null} ontap={tapped} onerror={(said) => (error = said)} />
        <section class="doubts">
          <div class="pane-head">
            {#if scanCount}
              <span class="seg swap" role="group" aria-label="Shown beside the doubts">
                <button class:on={beside === "reading"} onclick={() => (beside = "reading")}>Reading</button>
                <button class:on={beside === "scan"} onclick={() => (beside = "scan")}>Scan</button>
              </span>
            {/if}
            <span class="figure" title="Doubts still to answer, of all that are listed">{left} to answer · {version.doubts.length}</span></div>
          {#if last}
            <div class="last">
              <span class="said">{doneLine(last)}</span>
              <button class="btn outline undo" onclick={undo} disabled={busy} title="Take the last choice back (Z)">
                <Undo2 size={16} strokeWidth={1.5} />Undo</button>
              {#if last.kind === "answer" && (last.after === "wrong" || last.after === "suggestion")}
                <a class="btn primary" href={`#/edit/${pieceId}/${last.doubt}`} onclick={() => leaveAt(last.doubt)} title="Write what the page prints. The editor shows this same page, and comes back here.">
                  <FileMusic size={16} strokeWidth={1.5} />Correct it</a>
              {/if}
            </div>
          {/if}
          {#if note}<p class="note">{note}</p>{/if}
          <div class="rows" bind:this={rowsBox}>
            {#if warnings.length}
              <details class="warnings">
                <summary class="warn-title">{warnings.length} {warnings.length === 1 ? "warning" : "warnings"} from the reading</summary>
                {#each warnings as warning}<p>{warning}</p>{/each}
              </details>
            {/if}
            {#each order as doubt (doubt.index)}
              {@const head = heads.get(doubt.index)}
              {#if head}
                <div class="heading"><div class="heading-title">{head.title}</div><p>{head.text}</p></div>
              {/if}
              <DoubtRow {doubt} {parts} selected={selected === doubt.index} look={selected === doubt.index ? look : null}
                scanUrl={placeUrl} {pieceId} {busy} onselect={() => { if (selected !== doubt.index) pick(doubt); }}
                onstate={(state) => answer(doubt, state)} oninstrument={(key) => take(doubt.index, key)} onchoose={choose} onlarger={() => (larger = true)} onfix={() => leaveAt(doubt.index)} />
            {:else}
              <p class="empty">No doubts. Still put the reading beside the scan before trusting it.</p>
            {/each}
          </div>
        </section>
      </div>
      {#if larger && current}
        <Compare doubt={current} {look} scanUrl={placeUrl} {pieceId} {busy} {left} onchoose={choose}
          onstate={(state) => answer(current, state)} oninstrument={(key) => take(current.index, key)} onmove={move} onclose={() => (larger = false)} onfix={() => leaveAt(current.index)} />
      {/if}
    {/if}
  </Desk>
{/if}

<style>
  .list { max-width: 720px; margin-top: var(--s4); overflow: hidden; }
  .pick { display: flex; justify-content: space-between; padding: 12px var(--s3); border-bottom: 1px solid var(--line-soft); color: var(--text); }
  .pick:hover { background: var(--control-hover); text-decoration: none; }
  .title { color: var(--text-strong); }
  .dim { color: var(--text-dim); font-size: var(--text-small); }
  .empty { color: var(--text-dim); padding: var(--s3); margin: 0; }
  .caution { color: var(--caution); }
  .good { color: var(--good); }

  .panes { flex: 1; min-width: 0; min-height: 0; display: flex; }
  .panes :global([data-scan]) { flex: 0 0 31%; border-right: 1px solid var(--line); }
  .doubts { flex: 0 0 clamp(340px, 29vw, 460px); min-height: 0; display: flex; flex-direction: column; background: var(--chrome); border-left: 1px solid var(--line); }
  .pane-head { min-height: 44px; flex: none; display: flex; align-items: center; justify-content: space-between; gap: var(--s2); padding: 4px var(--s3); border-bottom: 1px solid var(--line); color: var(--text-muted); }
  .swap { display: none; }
  .swap button { height: 34px; padding: 0 14px; }
  /* The bar the selected doubt is about, outlined on the scan as it is in the reading. */
  .mark {
    position: absolute; pointer-events: none; border-radius: 3px;
    border: 2px solid var(--accent); background: color-mix(in oklab, var(--accent) 14%, transparent);
  }
  .rows { overflow: auto; flex: 1; min-height: 0; }
  .warnings { padding: 8px var(--s3); border-bottom: 1px solid var(--line-soft); background: var(--caution-bg); }
  .warn-title { color: var(--caution); font-size: var(--text-small); font-weight: 600; cursor: pointer; }
  .warnings p { margin: 4px 0 0; font-size: var(--text-small); color: var(--text); overflow-wrap: anywhere; }
  .note { margin: 0; padding: 8px var(--s3); font-size: var(--text-small); color: var(--text-muted); border-bottom: 1px solid var(--line-soft); }
  .last { flex: none; display: flex; align-items: center; gap: var(--s2); flex-wrap: wrap; padding: 6px var(--s3); border-bottom: 1px solid var(--line-soft); background: var(--window); }
  .last .said { flex: 1; min-width: 140px; font-size: var(--text-small); color: var(--text); }
  .last .btn { height: 36px; gap: 6px; }
  .heading { padding: var(--s3) var(--s3) var(--s2); border-bottom: 1px solid var(--line-soft); background: var(--window); }
  .heading-title { font-size: var(--text-control); font-weight: 600; color: var(--text-strong); }
  .heading p { margin: 4px 0 0; font-size: var(--text-small); color: var(--text-muted); }
  :global(html.tablet) .last .btn { height: 44px; }

  /* Room for one page beside the doubts: the reading or the scan.  Every
     doubt has its own bar of the scan in the list anyway. */
  @media (max-width: 1279px), (max-height: 820px), (orientation: portrait) {
    .swap { display: inline-flex; }
    .panes[data-beside="scan"] :global([data-scan]) { flex: 1 1 0; }
    .panes[data-beside="reading"] :global([data-scan]), .panes[data-beside="scan"] :global([data-reading]) { display: none; }
  }
  @media (orientation: portrait) {
    .panes { flex-direction: column; }
    .doubts { flex: 0 0 52%; border-left: 0; border-top: 1px solid var(--line); }
  }
</style>

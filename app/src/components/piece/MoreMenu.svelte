<script lang="ts">
  // What the piece screen keeps under More, in every mode: the files of the
  // reading, reading the original again, deleting the piece, and its history;
  // in Check, everything said about the piece and sending it.
  import { untrack } from "svelte";
  import { CopyPlus, Download, History, ClipboardList, ListFilter, RotateCw, ScanSearch, Split, Trash2 } from "@lucide/svelte";
  import { playPaper, printPiece } from "../../lib/printpdf";
  import { loadPrefs } from "../../lib/prefstore";
  import type { AllPrefs } from "../../lib/prefs";
  import { api, go, route } from "../../lib/client.svelte";
  import { HOW, duplicatePiece, whyNot } from "../../lib/duplicate";
  import * as split from "../../lib/split";
  import { HOW as SOME, mayChoose } from "../../lib/some";
  import { partSaid, type Sheet } from "../../lib/piece/papers";
  import { link } from "../../lib/offline/link.svelte";
  import { canRescan, deleteQuestion, removePiece, rescan } from "../../lib/pieces";
  import type { Piece, Version } from "../../lib/types";
  import type { Job } from "../../lib/progress";

  let { piece, version, surface = "score", place, setlist = null, sheets, paper: own = 0, unsaved = false, onhistory, onlist, onsaid, onjob, onerror, onclose, ondeleted, open = true }: {
    piece: Piece; version: Version | null;
    /** What Play shows of the piece, and the place it has for a page: what a PDF is printed as. */
    surface?: "score" | "scan"; place?: { width: number; height: number }; setlist?: string | null;
    /** The printed parts of the piece, where it has several, and the one on the screen. */
    sheets?: Sheet[]; paper?: number;
    /** Changes are still on their way: what is made of the piece is made of what is saved. */
    unsaved?: boolean;
    /** Check's "Said and sent": what was said about the piece, and sending it to the developers. */
    onlist?: () => void;
    /** The piece's history; not offered where nothing opens it yet (Task 18). */
    onhistory?: () => void;
    /** Something was set going, said in a line. */
    onsaid?: (line: string) => void;
    /** A reading of the original set going: the screen follows it and shows the new reading when it is done. */
    onjob?: (job: Job) => void;
    onerror: (why: string) => void;
    onclose: () => void;
    /** Seen: the menu is made before it is opened, and asks for the settings again when it is. */
    open?: boolean;
    ondeleted: () => void;
  } = $props();

  async function download(name: string) {
    if (!version) return;
    try {
      const url = await api.blobUrl(`/api/versions/${version.id}/files/${name}`);
      const link = document.createElement("a");
      link.href = url;
      link.download = `${piece.title || "score"}${name.slice(name.indexOf("."))}`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e) { onerror((e as Error).message); }
  }
  let prefs = $state<AllPrefs | null>(null);
  $effect(() => { if (open || !untrack(() => prefs)) loadPrefs(api).then((all) => (prefs = all), () => {}); });
  const paper = $derived(playPaper(prefs, piece.id, setlist));
  /** The piece as a PDF, as Play shows it (`printpdf.ts`). */
  async function print(onPaper: boolean) {
    // (the version shown, or the current one while the version is still being asked for)
    const reading = version?.id ?? piece.current_version_id;
    const on = surface === "scan" || !reading ? "scan" : "score";
    onsaid?.("Making a PDF…");
    try {
      const url = URL.createObjectURL(await printPiece(api, piece, reading,
        { surface: on, paper: onPaper ? "play" : "white", place, setlist, prefs: prefs ?? undefined }));
      const link = document.createElement("a");
      link.href = url;
      link.download = `${piece.title || "score"}.pdf`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      onsaid?.("");
    } catch (e) { onerror((e as Error).message); }
  }
  async function again(thorough: boolean) {
    try {
      const job = await rescan(api, piece.id, thorough);
      // (followed, it is said in the bar as "Reading again · ..." until the new reading is shown)
      if (onjob) onjob(job);
      else onsaid?.(thorough ? "The original is being read again, more thoroughly. The reading shown stays until the new one is ready."
        : "The original is being read again. The reading shown stays until the new one is ready.");
    } catch (e) { onerror((e as Error).message); }
  }
  // The copy is opened in the same mode, as a new piece is when it is made.
  async function duplicate() {
    try {
      const made = await duplicatePiece(api, piece);
      if (made) go(`piece/${made.id}/${route.parts[2] ?? "play"}`);
    } catch (e) { onerror((e as Error).message); }
  }
  // Every printed part as a piece, or the one on the screen: asked first, as it may make many.
  async function apart(only: string | null, some = false) {
    const made = await split.askSplit(api, piece, only, some);
    if (made) go(`piece/${made}/${route.parts[2] ?? "play"}`);
  }
  const notApart = $derived(split.whyNot(piece, link.online, unsaved));
  const shown = $derived(sheets?.[own]);
  async function remove() {
    if (!confirm(deleteQuestion(piece))) return;
    try { await removePiece(api, piece.id); ondeleted(); } catch (e) { onerror((e as Error).message); }
  }
  const scanned = $derived((piece.scan_pages ?? 0) > 0);
  const notNow = $derived(whyNot(piece, link.online));
</script>

<!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
<div class="menu" onclick={onclose} data-more-menu>
  {#if onlist}<button onclick={onlist} data-list title="Everything said about the piece, the whole piece marked proofread, and sending it to the developers"><ClipboardList size={18} strokeWidth={1.5} />Said and sent</button>{/if}
  <button disabled={!version && !piece.current_version_id && !(piece.scan_pages ?? 0)} onclick={() => print(false)} data-save-pdf
    title="The pages as Play shows them, with the markings, on white paper"><Download size={18} strokeWidth={1.5} />Save as PDF, as in Play</button>
  {#if paper !== "white"}
    <button disabled={!version && !piece.current_version_id && !(piece.scan_pages ?? 0)} onclick={() => print(true)} data-save-pdf-paper
      title="The pages as Play shows them, with the markings, on the paper Play is set to"><Download size={18} strokeWidth={1.5} />Save as PDF on {paper} paper</button>
  {/if}
  <button disabled={!version} onclick={() => download("score.musicxml")}><Download size={18} strokeWidth={1.5} />Download the reading (MusicXML)</button>
  {#if scanned}
    <button disabled={!version?.has_preview} onclick={() => download("preview.pdf")}
      title={version?.has_preview ? "The reading as it was first laid out" : "No preview was made for this reading."}><Download size={18} strokeWidth={1.5} />Download the preview PDF</button>
    <button disabled={!version} onclick={() => download("doubts.json")}><Download size={18} strokeWidth={1.5} />Download the doubts</button>
    <button disabled={!canRescan(piece)} onclick={() => again(false)}
      title="Read the original again with the engines as they are now. This reading is kept as an earlier version."><RotateCw size={18} strokeWidth={1.5} />Read the original again</button>
    <button disabled={!canRescan(piece)} onclick={() => again(true)}
      title="Let a second engine read the original as well. It takes about three times as long and lists more bars to check, many of them right."><ScanSearch size={18} strokeWidth={1.5} />Read the original again, more thoroughly</button>
  {/if}
  <button disabled={!!notNow} onclick={duplicate} title={notNow || HOW} data-duplicate><CopyPlus size={18} strokeWidth={1.5} />Duplicate</button>
  {#if sheets}
    <button disabled={!!notApart} onclick={() => apart(null)} title={notApart || split.HOW} data-split><Split size={18} strokeWidth={1.5} />Split into {sheets.length} separate pieces</button>
    {#if shown}<button disabled={!!notApart} onclick={() => apart(shown.parts[0])} title={notApart || split.HOW} data-split-one><Split size={18} strokeWidth={1.5} />Make {partSaid({ sheets: sheets.map((s) => ({ ...s, parts: s.parts.slice(0, 1) })) }, shown.parts[0])} a piece of its own</button>{/if}
  {:else if piece.current_version_id && mayChoose(piece)}
    <button disabled={!!notApart} onclick={() => apart(null, true)} title={notApart || SOME} data-some-of><ListFilter size={18} strokeWidth={1.5} />Only some of its instruments…</button>
  {/if}
  {#if onhistory}<button onclick={onhistory}><History size={18} strokeWidth={1.5} />History</button>{/if}
  <button class="bad" onclick={remove} title="Delete this piece, its original and every reading of it"><Trash2 size={18} strokeWidth={1.5} />Delete the piece</button>
</div>

<style>
  .menu { position: absolute; top: calc(100% + 6px); right: 8px; z-index: 20; display: flex; flex-direction: column; min-width: 260px; padding: 6px;
    background: var(--popover); border: 1px solid var(--line-popover); border-radius: var(--r-modal); box-shadow: var(--shadow-float); }
  button { display: flex; align-items: center; gap: 10px; min-height: 46px; padding: 0 12px; border: 0; border-radius: var(--r-ctl); background: transparent;
    color: var(--text); font: var(--text-body) var(--font-ui); cursor: pointer; text-align: left; }
  :global(:where(html:not(.tablet))) button:hover:not(:disabled) { background: var(--control-hover); }
  button:disabled { opacity: .4; cursor: not-allowed; }
  button.bad { color: var(--critical); }
</style>

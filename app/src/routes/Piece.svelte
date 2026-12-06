<script lang="ts">
  // One screen for a piece, or for a set list, with three modes: Play, Edit
  // and Check (the one-screen plan).  It holds the piece (`Entries`), the one
  // set of pages (`PageStack`), and the stand (`Stand`), which stays mounted
  // in every mode so that Play comes back where it was.  Changing mode
  // replaces the address and mounts nothing of the page: no fetch, no redraw.
  //
  // Until Tasks 12 and 14 the 0.6.2 editor and doubts screen open over it for
  // Edit and Check, under this screen's bar.
  import { untrack } from "svelte";
  import { api, go, replaceRoute } from "../lib/client.svelte";
  import { offer, until } from "../lib/measure.svelte";
  import { Entries } from "../lib/piece/entries.svelte";
  import { modeKey, modesFor, settledMode } from "../lib/piece/modes";
  import { addressOf, type Mode, type PieceRoute } from "../lib/piece/route";
  import MoreMenu from "../components/piece/MoreMenu.svelte";
  import PageStack from "../components/piece/PageStack.svelte";
  import PieceBar from "../components/piece/PieceBar.svelte";
  import Stand from "../components/piece/Stand.svelte";
  import Editor from "./Editor.svelte";
  import Review from "./Review.svelte";

  let { route }: { route: PieceRoute } = $props();

  // The screen is keyed by the piece or the set list (App.svelte): what is
  // opened is fixed for its life, the mode is not.
  const opened = untrack(() => route);
  const entries = new Entries(api, opened.kind === "piece"
    ? { pieceId: opened.pieceId, versionId: opened.version || undefined }
    : { setlistId: opened.setlistId, entry: opened.entry });

  let stand: ReturnType<typeof Stand> | undefined = $state();
  let stack: ReturnType<typeof PageStack> | undefined = $state();
  let deskZoom = $state(1);
  let said = $state("");

  const at = $derived(stand?.place().entry ?? 0);
  const entry = $derived(entries.list[at] ?? null);
  // A piece's own row is asked for when the screen is made, so that Edit and
  // Check opened from a link mount at once, not after Play's open (Task 9 fix round 1).
  const piece = $derived(entry?.piece ?? (opened.kind === "piece" ? entries.row : null));
  const modes = $derived<Mode[]>(piece ? modesFor(piece) : ["play"]);
  // The mode shown: the one asked for, or Play where the piece does not offer
  // it.  A piece's mode is taken as asked until its row says otherwise; a set
  // list's entry is Play until it is here.
  const mode = $derived<Mode>(piece ? settledMode(route.mode, piece) : opened.kind === "piece" ? route.mode : "play");
  const pieceId = $derived(piece?.id ?? (opened.kind === "piece" ? opened.pieceId : ""));
  $effect(() => () => entries.close());
  const doubt = $derived(route.kind === "piece" ? route.doubt : "");

  const addressFor = (to: Mode): string => (route.kind === "piece"
    ? addressOf({ ...route, mode: to, doubt: to === route.mode ? route.doubt : "", version: to === "play" ? route.version : "" })
    : addressOf({ ...route, entry: at, mode: to }));

  // A mode asked for that the piece does not offer: the address says Play.
  // (A set list's `play/s1` stays as it is: only a change of mode is replaced.)
  $effect(() => {
    if (piece && mode !== route.mode) untrack(() => replaceRoute(addressFor(mode)));
  });

  // Leaving Play hands the stand's place on; coming back, the drawing follows
  // what the other screen left (a version made, edits kept unsaved).
  let was: Mode = "play";
  $effect(() => {
    const now = mode;
    untrack(() => {
      if (now === was) return;
      if (was === "play") { stand?.leave(); deskZoom = 1; }       // the desk opens at Play's width (carried from Task 8)
      if (now === "play") entries.caughtUp(at).catch(() => {});
      was = now;
    });
  });

  function onmode(to: Mode) {
    if (to === mode || !modes.includes(to)) return;
    replaceRoute(addressFor(to));
  }
  function onback() {
    stand?.leave();
    go(entries.setlistId ? `setlists/${entries.setlistId}` : "library");
  }
  function onkeydown(e: KeyboardEvent) {
    const to = modeKey(e);
    if (!to) return;
    e.preventDefault();
    onmode(to);
  }

  /** The stand's pages, given the mode's extras for each leaf. */
  const perPage = (leaf: number) => stand!.perPage(leaf);
  const layout = $derived(stand?.layout());
  const place = $derived(stand?.place());
  const unsent = $derived((entry?.drawing?.state ?? "").includes("+"));

  // The measuring run's mode change: Play and Edit are this screen's.
  const editorShown = () => Number(document.querySelector<HTMLElement>(".editor .paper[data-drawn]")?.dataset.drawn ?? 0) > 0;
  const standShown = () => !!document.querySelector(".piece[data-piece-mode='play'] .spot.seen .page:not([data-drawn='0']), .piece[data-piece-mode='play'] .spot.seen .paper canvas");
  $effect(() => offer({
    mode: async (to) => { onmode(to); await until(to === "edit" ? editorShown : to === "play" ? standShown : () => true, "The mode change"); },
    noop: async () => {},
  }));
</script>

<svelte:window {onkeydown} />

{#snippet more(close: () => void)}
  {#if piece}
    <MoreMenu {piece} version={entry?.version ?? null} onclose={close} onsaid={(line) => (said = line)} onerror={(why) => (said = why)}
      ondeleted={() => go(entries.setlistId ? `setlists/${entries.setlistId}` : "library")} />
  {/if}
{/snippet}

{#snippet bar(play: { tools: import("svelte").Snippet; sub: string } | null)}
  <PieceBar title={entry?.title ?? piece?.title ?? ""} sub={play?.sub ?? said} {mode} {modes} {onmode} {onback} tools={play?.tools} more={piece ? more : undefined} overlay={!!play} />
{/snippet}

<div class="piece" data-piece-mode={mode} data-entry={at} data-version={entry?.versionId ?? ""} data-unsent={unsent}
  data-drawings={entries.list.filter((e) => e.drawing).length}
  data-shown-page={place?.page ?? ""} data-zoom={Math.round((place?.zoom.z ?? 1) * 100)}>
  <Stand bind:this={stand} {entries} {stack} active={mode === "play"} {bar}>
    {#if layout}
      <PageStack bind:this={stack} drawing={layout.drawing} arrangement="stand" leaves={layout.leaves} list={layout.list} screen={layout.screen}
        half={layout.half} fold={layout.fold} zoom={layout.zoom} bind:deskZoom {perPage} />
    {/if}
  </Stand>

  {#if mode !== "play" && pieceId}
    <div class="over">
      {@render bar(null)}
      <div class="old">
        {#if mode === "edit"}<Editor {pieceId} {doubt} onleave={() => onmode("play")} />
        {:else}<Review {pieceId} />{/if}
      </div>
    </div>
  {/if}
  {#if said && mode === "play"}<button class="said" onclick={() => (said = "")}>{said}</button>{/if}
</div>

<style>
  .piece { position: fixed; inset: 0; z-index: 40; background: var(--backdrop); }
  /* The 0.6.2 screens fill the room under the bar: a transformed box is what
     their fixed position is measured from.  Their own way to the other
     screens is this bar's now. */
  .over { position: absolute; inset: 0; z-index: 30; display: flex; flex-direction: column; background: var(--backdrop); }
  .old { position: relative; flex: 1; min-height: 0; transform: translateZ(0); }
  .old :global(.modes) { display: none; }
  .said { position: absolute; left: 50%; transform: translateX(-50%); bottom: 14px; z-index: 9; max-width: calc(100% - 24px); padding: 10px 16px;
    border-radius: 999px; border: 1px solid var(--line-popover); background: var(--popover); color: var(--text); font: var(--text-control) var(--font-ui); cursor: pointer; }

  /* (the 0.6.2 screens under the bar keep their own) */
  .piece :global(.vbtn:not(.old .vbtn)) { flex: none; min-width: 48px; height: 48px; padding: 0 10px; border: 1px solid transparent; border-radius: var(--r-tool);
    background: transparent; color: var(--text); display: inline-flex; align-items: center; justify-content: center; gap: 8px;
    font: 600 var(--text-body) var(--font-ui); cursor: pointer; text-decoration: none; }
  .piece :global(.vbtn:not(.old .vbtn):hover) { background: var(--control-hover); }
  .piece :global(.vbtn.on:not(.old .vbtn)) { background: var(--control-active); color: var(--text-strong); border-color: var(--accent-dim); }
  .piece :global(.vbtn.solid:not(.old .vbtn)) { background: var(--accent); color: var(--accent-ink); padding: 0 18px; }
  .piece :global(.vbtn.text:not(.old .vbtn)) { padding: 0 14px; border-color: var(--line); font-weight: 500; }
  .piece :global(.vbtn.danger:not(.old .vbtn)) { color: var(--critical); }
  .piece :global(.vbtn.small:not(.old .vbtn)) { min-width: 44px; height: 44px; }
  .piece :global(.vbtn:not(.old .vbtn):disabled) { opacity: .35; cursor: not-allowed; }
</style>

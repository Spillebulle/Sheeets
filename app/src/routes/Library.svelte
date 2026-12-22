<script module lang="ts">
  import { early } from "../lib/rowpics";
  import type { Piece as Listed } from "../lib/types";
  // The last list this session had: shown at once when the library opens
  // again, while a fresh one is fetched (whose token it was, so another
  // sign-in never sees it).
  let last: { token: string | null; pieces: Listed[] } | null = null;

  // Pictures of the rows under the list (`lib/rowpics.ts`), those of the last start asked for before there is a list.
  const PICTURED = typeof matchMedia === "function" && matchMedia("(pointer: coarse)").matches && switched();
  /** (off only to measure what they cost: `localStorage["sheeets.rowpictures"] = "off"`) */
  function switched(): boolean { try { return localStorage.getItem("sheeets.rowpictures") !== "off"; } catch { return true; } }
  if (PICTURED) early();
</script>

<script lang="ts">
  import { flushSync, tick, untrack } from "svelte";
  import { SvelteSet } from "svelte/reactivity";
  import { BookOpen, ChevronDown, ChevronRight, CopyPlus, Download, FileInput, FileMusic, FilePlus2, History, Info, ListChecks, Search, Settings2, TextCursor, Trash2 } from "@lucide/svelte";
  import Dropdown from "../components/Dropdown.svelte";
  import PieceDetails from "../components/PieceDetails.svelte";
  import { byline, offeredTitle } from "../lib/details";
  import { bare, byName, entryFor, type Setlist } from "../lib/setlists";
  import { api, session, way } from "../lib/client.svelte";
  import { link } from "../lib/offline/link.svelte";
  import { canRescan, deleteQuestion, removePiece, rescan } from "../lib/pieces";
  import { HOW, duplicatePiece, whyNot } from "../lib/duplicate";
  import { accepts, arrange, doubtsLine, fileName, latestOf, latestPath, listed, loadOrder, loadPlace, saveOrder, savePlace, source, type Formats, type Order, type VersionPage, type VersionRow } from "../lib/library";
  import { describe } from "../lib/progress";
  import { takeCopy, takeEarly } from "../lib/early";
  import { deviceFirst } from "../lib/first";
  import { full, relative } from "../lib/time";
  import { playPaper, printPiece } from "../lib/printpdf";
  import { loadPrefs } from "../lib/prefstore";
  import type { AllPrefs } from "../lib/prefs";
  import { afterFrame, following } from "../lib/after.svelte";
  import { InSight } from "../lib/insight.svelte";
  import { Pace } from "../lib/pace";
  import { RowPictures, type Face } from "../lib/rowpics";
  import { sheetOver, type Sheet } from "../lib/sheet";
  import type { Piece } from "../lib/types";

  if (!last || last.token !== session.token) { const all = takeCopy<Piece[]>("/api/pieces"); if (all) last = { token: session.token, pieces: listed(all) }; }
  const kept = last && last.token === session.token ? last.pieces : null;
  let pieces = $state<Piece[]>(kept ?? []);
  let loaded = $state(kept !== null);
  // The search, the scroll and the unfolded row as they were left (`library.loadPlace`):
  // back from a piece opened from a search, the same list is there.
  const place = loadPlace();
  let query = $state(place.query);
  let order: Order = $state(loadOrder());
  let error = $state("");
  let note = $state("");
  let open = $state<string | null>(place.open);
  // The same, asked by a row of itself alone: `open === piece.id` in 171 rows
  // was worked out again in every one of them at each press (2026-12-22).
  const opened = new SvelteSet<string>(place.open ? [place.open] : []);
  function unfold(id: string | null) {
    if (open !== null && open !== id) opened.delete(open);
    if (id !== null) opened.add(id);
    open = id;
  }
  // An unfolded row's current version and how many there are: never the
  // whole list, which is the piece's History (a piece had 238 versions).
  let latest = $state<Record<string, { current: VersionRow | null; total: number }>>({});
  let renaming = $state<string | null>(null);
  let title = $state("");
  let formats = $state<Formats | null>(null);
  let busy = $state(false);
  let picker: HTMLInputElement | undefined = $state();
  let importInto: string | null = null;     // a piece's id: the file is a version of it
  let setlists = $state<Setlist[]>([]);
  let details = $state<Piece | null>(null);     // the piece whose details are open

  // The order pressed is marked at once and the list follows a frame later:
  // the rows that come into sight are 200 ms at x6 on the PC, whatever is done.
  const ordered = following(() => order);
  const shown = $derived(arrange(pieces, query, ordered.now));
  /** The row unfolded, as its arrow says at once; what is in it comes a frame later. */
  const unfolded = following(() => open);
  // Every row has its place from the start, as tall as such a row usually is,
  // and its title in it; the rest of a row (nine icons) is made once it is near
  // (`InSight`), a screenful at once and those around it a few a frame.  All
  // 171 at once held the owner's tablet 1.1-1.4 s before the library showed
  // (2026-12-09); a row a frame from the top took 2.4 s, and until then the
  // list ended at the last row made.  Rows never come near are never made:
  // made in quiet time, all of them had to be taken down again as a piece was
  // opened (75 ms at x6 on the PC, 2026-12-22) and moved as the list was sorted.
  const FIRST = Math.max(6, Math.ceil(((typeof innerHeight === "number" ? innerHeight : 1280) - 180) / 74));
  // None is made while a flick goes past it, where its picture is seen instead: making and painting them held
  // the page and the graphics for all of the flick.  And none before the pictures are there, which are sooner drawn.
  const pace = new Pace();
  const rows = new InSight<string>({ ahead: 2, budget: 12, quiet: () => ((pictures && !pictures.ready) || (pace.fast() && beneath?.dataset.whole !== undefined) ? Infinity : pace.moving() ? -Infinity : -1) });
  $effect.pre(() => { rows.make(shown.slice(0, FIRST).map((p) => p.id)); });
  // Under the list lie small pictures of its rows (`lib/rowpics.ts`): a flick
  // outruns what the browser paints, and rows are then seen that are not there yet.
  let beneath: HTMLElement | undefined = $state(), pictures: RowPictures | null = null;
  $effect(() => {
    if (!list || !beneath) return;
    const mine = pictures = new RowPictures(list, beneath, () => untrack(() => shown.map(faceOf)));
    const again = () => mine.refresh();
    // (a row folded open, the tablet turned, the theme changed, the letters' font come)
    const sizes = typeof ResizeObserver === "function" ? new ResizeObserver(again) : null, theme = new MutationObserver(again), dark = matchMedia("(prefers-color-scheme: light)");
    sizes?.observe(list);
    theme.observe(document.documentElement, { attributes: true });
    dark.addEventListener("change", again);
    void document.fonts?.ready.then(() => { if (pictures === mine) again(); });
    mine.begin();
    return () => { sizes?.disconnect(); theme.disconnect(); dark.removeEventListener("change", again); mine.stop(); pictures = null; };
  });
  $effect(() => { void shown; pictures?.refresh(true); });

  /** The buttons a piece's row has, in their order. */
  function actsOf(piece: Piece): string[] {
    const acts: string[] = [];
    if ((piece.current_version_id || piece.uploads.length) && !piece.unsent) acts.push("open");
    if (piece.current_version_id) { if (piece.uploads.length) acts.push("check"); acts.push("edit"); }
    else if (piece.uploads.length && canRescan(piece) && !piece.unsent) acts.push("read");
    return [...acts, "details", "rename", "duplicate", "settings", "delete"];
  }
  /** What a piece's row says of how far it is, where that is not simply read. */
  function tagOf(piece: Piece): { text: string; kind?: string; title?: string } | null {
    const state = piece.job?.state;
    if (state === "queued" || state === "running") return { text: describe(piece.job!).label, kind: "caution" };
    if (state === "failed" && !piece.current_version_id) return { text: "Could not be read", kind: "critical" };
    if (piece.unsent) return { text: "On this device only, not sent yet", kind: "caution" };
    if (piece.job?.mode === "front" && !piece.current_version_id) return { text: "Titles read", title: "Its title, names and movements were read from the original; its music can be read when you like." };
    return !state && !piece.current_version_id ? { text: "Original only" } : null;
  }
  const OTHER_TITLE = "Another title printed";
  function faceOf(piece: Piece): Face {
    const from = source(piece), tags = [tagOf(piece)?.text, offeredTitle(piece) ? OTHER_TITLE : ""].filter(Boolean);
    return { id: piece.id, title: piece.title, sub: piece.subtitle ?? "", who: byline(piece) || "",
      line: relative(piece.created) + (from ? ` · ${from}` : ""), tag: tags.join("   "), acts: actsOf(piece) };
  }
  /** What was asked as the app started (`lib/early.ts`), the first time; else asked now. */
  function ask<T>(path: string): Promise<T> {
    const early = takeEarly<T>(path);
    return early ? early.then((answer) => answer ?? api.get<T>(path)) : api.get<T>(path);
  }

  /** What the device has of the library, shown while the server is asked. */
  async function here() {
    const read = async <T,>(path: string) => { const r = await way.kept(path).catch(() => null); return r ? await r.json() as T : null; };
    const [all, kinds, lists] = await Promise.all([loaded ? null : read<Piece[]>("/api/pieces"),
      formats ? null : read<Formats>("/api/formats"), setlists.length ? null : read<Setlist[]>("/api/setlists")]);
    // (the server was quicker)
    if (all && !loaded) { pieces = listed(all); last = { token: session.token, pieces }; loaded = true; }
    if (kinds) formats ??= kinds;
    if (lists && !setlists.length) setlists = lists;
  }

  // Goes up when the list is changed by hand: an answer asked for before it is
  // not shown over it, but asked for again.
  let touched = 0;
  // The three asked together: one after another they took 540 ms on the tablet.
  async function load() {
    try {
      // (untracked: read here, it made the effect that calls this load the list again when they came)
      const kinds = untrack(() => formats) ? null : ask<Formats>("/api/formats");
      const lists = ask<Setlist[]>("/api/setlists");
      kinds?.catch(() => {}); lists.catch(() => {});
      for (let was = -1; was !== touched;) {
        const again = was >= 0;
        was = touched;
        const all = listed(await (again ? api.get<Piece[]>("/api/pieces") : ask<Piece[]>("/api/pieces")));
        if (was === touched) pieces = all;
      }
      last = { token: session.token, pieces };
      loaded = true;
      if (kinds) formats ??= await kinds;
      setlists = await lists;
    } catch (e) { error = (e as Error).message; }
  }
  $effect(() => { void link.sent; untrack(() => { void here(); }); load(); });

  // Kept as it changes (a few bytes; the screen may go before any teardown could read the scroll).
  let list: HTMLElement | undefined = $state();
  let scrolled = place.scroll, top = place.top;
  $effect(() => savePlace({ query, open, scroll: untrack(() => scrolled), top: untrack(() => top) }));
  $effect(() => {
    const scroller = list?.closest("main");
    if (!scroller) return;
    const keep = () => { scrolled = scroller.scrollTop; top = topOf(scroller); savePlace({ query: untrack(() => query), open: untrack(() => open), scroll: scrolled, top }); };
    // (once it rests, or as a press begins that may leave the screen: asked at every step it was 9 to 29 ms of a flick's frames)
    let wait: ReturnType<typeof setTimeout> | undefined;
    const now = () => { if (wait !== undefined) { clearTimeout(wait); wait = undefined; keep(); } };
    const moved = () => { pace.at(scroller.scrollTop); clearTimeout(wait); wait = setTimeout(now, 120); };
    scroller.addEventListener("scroll", moved, { passive: true });
    for (const press of ["pointerdown", "keydown"]) addEventListener(press, now, { capture: true, passive: true });
    const off = rows.scroller(scroller);
    return () => { clearTimeout(wait); scroller.removeEventListener("scroll", moved); for (const press of ["pointerdown", "keydown"]) removeEventListener(press, now, { capture: true }); off(); };
  });
  /** The row at the top of what is seen, and how far down its top is: a row
   *  not made yet has a height guessed for it, so the scroll alone is not the place. */
  function topOf(scroller: HTMLElement): { id: string; by: number } | null {
    const all = list?.children;
    if (!all?.length) return null;
    const edge = scroller.getBoundingClientRect().top;
    let lo = 0, hi = all.length - 1;
    while (lo < hi) { const mid = (lo + hi) >> 1; if (all[mid].getBoundingClientRect().bottom > edge) hi = mid; else lo = mid + 1; }
    const el = all[lo] as HTMLElement;
    return { id: el.dataset.piece ?? "", by: Math.round(el.getBoundingClientRect().top - edge) };
  }
  // Put back once, when the list is first there: the rows at the place made
  // (not those before it), then scrolled to it.
  let placed = place.scroll === 0;
  $effect(() => {
    if (placed || !list || !shown.length) return;
    placed = true;
    untrack(() => {
      const scroller = list!.closest("main");
      if (!scroller) return;
      const k = place.top ? shown.findIndex((p) => p.id === place.top!.id) : -1;
      if (k >= 0) rows.make(shown.slice(k, k + FIRST).map((p) => p.id));
      flushSync();
      scroller.scrollTop = place.scroll;
      const at = k >= 0 ? list!.children[k] : null;
      if (at) scroller.scrollTop += at.getBoundingClientRect().top - scroller.getBoundingClientRect().top - place.top!.by;
    });
  });
  // An unfolded row kept from before has its current version asked again.
  if (place.open) void loadVersions(place.open);

  async function toggle(piece: Piece) {
    const id = open === piece.id ? null : piece.id;
    under(`fold ${piece.id}`, [() => unfold(id)]);
    if (id) await loadVersions(id);
  }

  async function loadVersions(id: string) {
    const show = (got: VersionPage | VersionRow[]) => { latest = { ...latest, [id]: latestOf(got) }; };
    try {
      const got = await deviceFirst<VersionPage | VersionRow[]>(api, latestPath(id));
      show(got.value);
      got.later.then((now) => { if (now) show(now); }, () => {});
    }
    catch (e) { error = (e as Error).message; }
  }

  // What a press on an order or on a row's arrow would show, laid over the
  // list while the finger is down and shown as it lifts (`lib/sheet.ts`); the
  // list itself follows under it.  `for` says which press it was made for.
  let sheet: { for: string; on: Sheet; off: () => void; up: boolean } | null = null;
  function noSheet() { const was = sheet; sheet = null; if (was) { was.off(); was.on.drop(); } }
  $effect(() => noSheet);
  function rowOf(p: Piece): HTMLElement | null {
    if (!rows.has(p.id)) { rows.make([p.id]); flushSync(); }
    return list?.querySelector<HTMLElement>(`:scope > [data-piece="${p.id}"]`) ?? null;
  }
  /** Copies of these rows, those not made yet all made with the first. */
  const copiesOf = (all: Piece[]) => all.map((p) => () => {
    if (!rows.has(p.id)) { rows.make(all.map((one) => one.id)); flushSync(); }
    return rowOf(p)?.cloneNode(true) ?? null;
  });
  function lay(what: string, on: Sheet) {
    noSheet();
    let wait: ReturnType<typeof setTimeout> | undefined;
    const lifted = () => { off(); wait = setTimeout(noSheet, 300); };
    const off = () => { removeEventListener("pointerup", lifted); removeEventListener("pointercancel", noSheet); };
    addEventListener("pointerup", lifted);
    addEventListener("pointercancel", noSheet);
    sheet = { for: what, on, off: () => { off(); clearTimeout(wait); }, up: false };
  }
  /** The sheet made for this press shown, and `steps` done under it a frame each; else `steps` at once. */
  function under(what: string, steps: (() => void)[]) {
    const over = sheet?.for === what && !sheet.up ? sheet : null;
    if (!over?.on.show()) { noSheet(); for (const step of steps) step(); return; }
    over.off();
    over.up = true;
    // (this frame shows the sheet and does nothing else; the steps mark the press, then `following` changes the
    // list, and the sheet goes once the list has been drawn)
    const then = (left: (() => void)[]) => { over.off = afterFrame(() => { left[0]?.(); if (left.length) then(left.slice(1)); else if (sheet === over) noSheet(); }); };
    then([...steps, () => {}, () => {}]);
  }
  function sortAhead(next: Order) {
    if (next === order || !list || open !== null) { noSheet(); return; }
    lay(`order ${next}`, sheetOver(list, copiesOf(arrange(pieces, query, next).slice(0, FIRST))));
  }
  function sortBy(next: Order) { saveOrder(next); under(`order ${next}`, [() => { order = next; }]); }

  // The same for a row unfolded or folded: from that row down.
  let peek = $state.raw<Piece | null>(null), peeked: HTMLElement | undefined = $state();
  let asked = 0;
  async function foldAhead(piece: Piece) {
    noSheet();
    const mine = ++asked, closes = open === piece.id;
    if (!list || (open !== null && !closes) || renaming) return;
    let down = true;
    const up = () => { down = false; };
    addEventListener("pointerup", up, { once: true });
    addEventListener("pointercancel", up, { once: true });
    if (!closes && !latest[piece.id]) await loadVersions(piece.id);
    if (!down || mine !== asked || (open === piece.id) !== closes || !list || (!closes && !latest[piece.id])) return;
    const at = shown.findIndex((p) => p.id === piece.id), from = rowOf(piece);
    if (at < 0 || !from) return;
    const first = () => {
      const row = from.cloneNode(true) as HTMLElement;
      row.classList.toggle("open", !closes);
      row.querySelector(".fold")?.setAttribute("aria-expanded", String(!closes));
      if (closes) { row.querySelector(":scope > .versions")?.remove(); return row; }
      peek = piece;
      flushSync();
      const below = peeked?.querySelector(".versions")?.cloneNode(true);
      peek = null;
      if (!below) return null;
      row.append(below);
      return row;
    };
    lay(`fold ${piece.id}`, sheetOver(list, [first, ...copiesOf(shown.slice(at + 1, at + FIRST))], { from }));
  }

  function startRename(piece: Piece) { renaming = piece.id; title = piece.title; }

  async function rename(piece: Piece, to: string = title) {
    const wanted = to.trim();
    renaming = null;
    if (!wanted || wanted === piece.title) return;
    error = "";
    try {
      const told = await api.put<Partial<Piece>>(`/api/pieces/${piece.id}`, { title: wanted });
      touched++; pieces = pieces.map((p) => (p.id === piece.id ? { ...p, ...told } : p));
      if (open === piece.id) await loadVersions(piece.id);
    } catch (e) { error = (e as Error).message; }
  }

  /** The title stays as it is, and what the original prints is not offered again. */
  async function keepTitle(piece: Piece) {
    error = "";
    try {
      const told = await api.put<Partial<Piece>>(`/api/pieces/${piece.id}`, { keep_title: true });
      touched++; pieces = pieces.map((p) => (p.id === piece.id ? { ...p, ...told } : p));
    } catch (e) { error = (e as Error).message; }
  }

  async function saved(piece: Piece) {
    details = null;
    touched++; pieces = pieces.map((p) => (p.id === piece.id ? piece : p));
    if (open === piece.id) await loadVersions(piece.id);
  }

  async function remove(piece: Piece) {
    if (!confirm(deleteQuestion(piece))) return;
    error = "";
    try {
      await removePiece(api, piece.id);
      touched++; pieces = pieces.filter((p) => p.id !== piece.id);
    } catch (e) { error = (e as Error).message; }
  }

  /** The copy is shown open, scrolled to, like a row opened by hand. */
  async function copyOf(piece: Piece) {
    error = ""; note = "";
    try {
      const made = await duplicatePiece(api, piece);
      if (!made) return;
      touched++; pieces = [made, ...pieces.filter((p) => p.id !== made.id)];
      note = `${made.title} was made. It is open below, and in no set list.`;
      unfold(made.id);
      rows.make([made.id]);
      await tick();
      document.querySelector(`[data-piece="${made.id}"]`)?.scrollIntoView({ block: "nearest" });
      await loadVersions(made.id);
    } catch (e) { error = (e as Error).message; }
  }

  async function readIt(piece: Piece) {
    error = ""; note = "";
    try {
      const job = await rescan(api, piece.id);
      touched++; pieces = pieces.map((p) => (p.id === piece.id ? { ...p, job } : p));
      note = `${piece.title} is in line to be read. Upload shows how far it is.`;
    } catch (e) { error = (e as Error).message; }
  }

  // How Play shows each piece, for a PDF printed as it is played (`printpdf.ts`).
  let playPrefs = $state<AllPrefs | null>(null);
  loadPrefs(api).then((all) => (playPrefs = all), () => {});

  function formatsOf(piece: Piece) {
    const paper = playPaper(playPrefs, piece.id);
    return (formats?.export ?? []).filter((f) => f.name !== "musicxml").flatMap((f) => [
      { value: f.name, disabled: !f.available, title: f.note, label: `${f.label}${f.lossy ? " (loses detail)" : ""}${f.available ? "" : " · not installed"}` },
      ...(f.name === "pdf" && f.available && paper !== "white" ? [{ value: "pdf-paper", title: "The pages as Play shows them, on the paper Play is set to", label: `PDF on ${paper} paper, as in Play` }] : [])]);
  }
  async function download(piece: Piece, row: VersionRow, name: string) {
    const format = formats?.export.find((f) => f.name === (name === "pdf-paper" ? "pdf" : name));
    if (!format) return;
    error = ""; busy = true;
    try {
      // A PDF is the pages as Play shows them, with the markings: on white
      // paper, or on Play's own where that is asked for.
      const url = format.name === "pdf"
        ? URL.createObjectURL(await printPiece(api, piece, row.id, { surface: "score", paper: name === "pdf-paper" ? "play" : "white",
          prefs: playPrefs ?? undefined }))
        : await api.blobUrl(`/api/versions/${row.id}/export/${name}`);
      const link = document.createElement("a");
      link.href = url;
      link.download = fileName(piece.title, format.extension ?? "");
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e) { error = (e as Error).message; }
    finally { busy = false; }
  }

  async function addTo(piece: Piece, id: string) {
    error = ""; note = "";
    try {
      let target = setlists.find((l) => l.id === id);
      if (id === "new") {
        const name = prompt("Name of the new set list")?.trim();
        if (!name) return;
        target = await api.post<Setlist>("/api/setlists", { name });
      }
      if (!target) return;
      // The list as the server has it now: another device may have changed it.
      const now = await api.get<Setlist>(`/api/setlists/${target.id}`);
      await api.put(`/api/setlists/${now.id}`, { items: bare([...now.items, entryFor(piece)]) });
      setlists = await api.get<Setlist[]>("/api/setlists");
      note = `${piece.title} was added to the end of ${now.name}.`;
    } catch (e) { error = (e as Error).message; }
  }

  function choose(into: string | null) { importInto = into; picker?.click(); }

  async function send(files: FileList | null) {
    const file = files?.[0];
    if (!file) return;
    error = ""; note = ""; busy = true;
    const form = new FormData();
    form.append("file", file, file.name);
    try {
      if (importInto) {
        await api.post(`/api/pieces/${importInto}/versions/import`, form);
        note = `${file.name} is now the current version of this piece. The version before is kept.`;
        await load();
        await loadVersions(importInto);
      } else {
        await api.post("/api/pieces/import", form);
        note = `${file.name} was imported as a new piece. It has no original and no doubts: nothing checked it.`;
        await load();
      }
    } catch (e) { error = (e as Error).message; }
    finally { busy = false; if (picker) picker.value = ""; }
  }
</script>

<div class="top">
  <div class="grow">
    <h1>Library</h1>
    <p class="lede">Every piece on this server. Open one to check it against its original, or to correct it.</p>
  </div>
  <div class="actions">
    <a class="btn primary" href="#/upload">Upload an original</a>
    <a class="btn outline" href="#/new" title="An empty piece, to write in"><FilePlus2 size={16} strokeWidth={1.5} />New piece</a>
    <button class="btn outline" disabled={busy} onclick={() => choose(null)}
      title="Add a MusicXML file as a piece. An original to be read, a PDF or a picture, goes through Upload."><FileInput size={16} strokeWidth={1.5} />Import a notation file</button>
  </div>
</div>
<input bind:this={picker} type="file" hidden accept={accepts(formats)} onchange={(e) => send((e.currentTarget as HTMLInputElement).files)} />

<div class="find">
  <label class="search"><Search size={16} strokeWidth={1.5} /><input class="field" type="search" placeholder="Search by title, composer, part or instrument" bind:value={query} aria-label="Search the library" /></label>
  <div class="seg" role="group" aria-label="Order">
    <button class:on={order === "title"} onpointerdown={() => sortAhead("title")} onclick={() => sortBy("title")}>By title</button>
    <button class:on={order === "recent"} onpointerdown={() => sortAhead("recent")} onclick={() => sortBy("recent")}>Newest first</button>
    <button class:on={order === "composer"} onpointerdown={() => sortAhead("composer")} onclick={() => sortBy("composer")}>By composer</button>
    <button class:on={order === "instrument"} onpointerdown={() => sortAhead("instrument")} onclick={() => sortBy("instrument")}>By instrument</button>
  </div>
</div>
{#if error}<p class="error">{error}</p>{/if}
{#if note}<p class="note" role="status">{note}</p>{/if}

{#snippet below(piece: Piece)}
  {@const known = latest[piece.id]}
  {@const printed = offeredTitle(piece)}
  <div class="versions">
    {#if printed}
      <div class="version" data-offer>
        <span class="meta grow offer">The original prints <q>{printed}</q></span>
        <button class="btn outline" onclick={() => rename(piece, printed)} title="Call this piece what its original prints.">Use as title</button>
        <button class="btn outline" onclick={() => keepTitle(piece)} title={`Keep “${piece.title}” as the title. This is not suggested again.`}>Keep current title</button>
      </div>
    {/if}
    {#if known?.current}
      {@const row = known.current}
      <div class="version" data-latest>
        <div class="grow">
          <div class="what">{row.what}<span class="badge good">Current</span></div>
          <div class="meta"><span title={full(row.created)}>{relative(row.created)}</span> · {doubtsLine(row)}</div>
        </div>
        <button class="btn outline" disabled={busy} onclick={() => download(piece, row, "musicxml")}><Download size={16} strokeWidth={1.5} />MusicXML</button>
        <Dropdown class="other" disabled={busy} label="Download in another format" placeholder="Other format…" onpick={(name: string) => download(piece, row, name)} options={formatsOf(piece)} />
      </div>
      {#if known.total > 1}
        <div class="version foot" data-older>
          <span class="meta grow">{known.total - 1} older version{known.total === 2 ? " is" : "s are"} kept in the piece's history. To export one, duplicate the piece and make that version current in the copy.</span>
          <a class="btn outline" href={`#/piece/${piece.id}/play/history`} title="Every change to this piece, newest first. A version opened from it can be made current."><History size={16} strokeWidth={1.5} />History</a>
        </div>
      {/if}
    {:else}
      <p class="empty">{!piece.current_version_id ? "This piece has not been read yet." : known ? "" : "…"}</p>
    {/if}
    <div class="version foot">
      <span class="meta grow">Play it with other pieces, in order.</span>
      <Dropdown class="other" label={`Add ${piece.title} to a set list`} placeholder="Add to a set list…" onpick={(id: string) => addTo(piece, id)}
        options={[...byName(setlists).map((l) => ({ value: l.id, label: l.name })), { value: "new", label: "New set list…" }]} />
    </div>
    <div class="version foot">
      <span class="meta grow">Corrected this piece in another program? Bring it back as a new version of its reading.</span>
      <button class="btn outline" disabled={busy} onclick={() => choose(piece.id)}><FileInput size={16} strokeWidth={1.5} />Import corrected file</button>
    </div>
  </div>
{/snippet}
<div hidden bind:this={peeked}>{#if peek}{@render below(peek)}{/if}</div>

{#if shown.length}
  <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions (a press on what the sheet still hides is dropped) -->
  <div class="room" class:pictured={PICTURED} onclickcapture={(e) => { if (sheet?.up) { e.preventDefault(); e.stopPropagation(); } }}>
    {#if PICTURED}<div class="pictures" bind:this={beneath} aria-hidden="true"></div>{/if}<div class="card list" bind:this={list}>
    {#each shown as piece (piece.id)}
      {@const made = rows.has(piece.id)}
      <div class="piece" class:open={opened.has(piece.id) && unfolded.now === piece.id} data-piece={piece.id} class:unmade={!made} {@attach rows.place(piece.id)}>
        {#if made}
        {@const tag = tagOf(piece)}
        {@const acts = actsOf(piece)}
        <div class="row">
          <button data-act="fold" class="btn ghost fold" onpointerdown={() => foldAhead(piece)} onclick={() => toggle(piece)} aria-expanded={opened.has(piece.id)}
            aria-label={`Downloads of ${piece.title}`} title="Download, set lists and import">
            <ChevronRight size={18} strokeWidth={1.5} /><ChevronDown size={18} strokeWidth={1.5} />
          </button>
          <div class="grow">
            {#if renaming === piece.id}
              <!-- svelte-ignore a11y_autofocus -->
              <input class="field" bind:value={title} autofocus aria-label="Title"
                onkeydown={(e) => { if (e.key === "Enter") rename(piece); if (e.key === "Escape") renaming = null; }}
                onblur={() => rename(piece)} />
            {:else}
              <div class="title">{piece.title}{#if piece.subtitle}<span class="sub">{" · "}{piece.subtitle}</span>{/if}</div>
            {/if}
            <!-- (there where a piece has none too: every row is as tall as any other) -->
            <div class="who">{byline(piece)}</div>
            <div class="meta">
              <span title={full(piece.created)}>{relative(piece.created)}</span>{#if source(piece)}{" · "}{source(piece)}{/if}
              {#if tag}<span class={["badge", tag.kind]} title={tag.title}>{tag.text}</span>{/if}
              {#if offeredTitle(piece)}<span class="badge" title={`The original prints “${offeredTitle(piece)}”. Unfold the row to take it or leave it.`}>{OTHER_TITLE}</span>{/if}
            </div>
          </div>
          <div class="acts">
            {#if acts.includes("open")}
              <a data-act="open" class="btn primary" href={`#/piece/${piece.id}/play`} title="Open on the stand: play from it and draw on it"><BookOpen size={16} strokeWidth={1.5} />Open</a>
            {/if}
            {#if acts.includes("check")}
              <a data-act="check" class="btn outline" href={`#/piece/${piece.id}/check`} title="The reading beside the original, and its doubts"><ListChecks size={16} strokeWidth={1.5} />Check</a>
            {/if}
            {#if acts.includes("edit")}
              <a data-act="edit" class="btn outline" href={`#/piece/${piece.id}/edit`} title="Write and change the notes of the reading"><FileMusic size={16} strokeWidth={1.5} />Edit</a>
            {/if}
            {#if acts.includes("read")}
              <button data-act="read" class="btn outline" onclick={() => readIt(piece)} title="Read the original into notation you can correct.">Read the music</button>
            {/if}
            <button data-act="details" class="btn ghost icon" onclick={() => (details = piece)} title="Details: composer, arranger, instrument" aria-label={`Details of ${piece.title}`}><Info size={16} strokeWidth={1.5} /></button>
            <button data-act="rename" class="btn ghost icon" onclick={() => startRename(piece)} title="Rename" aria-label={`Rename ${piece.title}`}><TextCursor size={16} strokeWidth={1.5} /></button>
            <button data-act="duplicate" class="btn ghost icon" disabled={!!whyNot(piece, link.online)} onclick={() => copyOf(piece)} title={whyNot(piece, link.online) || HOW} aria-label={`Duplicate ${piece.title}`} data-duplicate><CopyPlus size={16} strokeWidth={1.5} /></button>
            <a data-act="settings" class="btn ghost icon" href={`#/settings/piece/${piece.id}`} title="How the viewer behaves for this piece" aria-label={`Viewer settings for ${piece.title}`}><Settings2 size={16} strokeWidth={1.5} /></a>
            <button data-act="delete" class="btn ghost icon" onclick={() => remove(piece)} title="Delete this piece" aria-label={`Delete ${piece.title}`}><Trash2 size={16} strokeWidth={1.5} /></button>
          </div>
        </div>
        {#if opened.has(piece.id) && unfolded.now === piece.id}
          {@render below(piece)}
        {/if}
        {:else}<div class="title bare">{piece.title}</div>{/if}
      </div>
    {/each}
  </div></div>
{:else if loaded}
  <p class="empty">{pieces.length ? "No piece matches that search." : "The library is empty. Upload an original, import a notation file, or begin a new piece."}</p>
{/if}
{#if details}
  <PieceDetails piece={details} onclose={() => (details = null)} onsaved={saved} />
{/if}

<style>
  .top { display: flex; align-items: flex-start; gap: var(--s3); flex-wrap: wrap; max-width: 1100px; }
  /* wide enough to be read: on a phone the buttons go under it */
  .grow { flex: 1 1 260px; min-width: 0; }
  .actions { display: flex; gap: var(--s2); flex-wrap: wrap; }
  /* (a layer of its own: a button marked is then all that is painted, not the rows on the screen with it) */
  .find { will-change: transform; display: flex; gap: var(--s3); align-items: center; flex-wrap: wrap; margin-top: var(--s4); max-width: 1100px; }
  .search { position: relative; flex: 1; min-width: 220px; display: flex; align-items: center; color: var(--placeholder); }
  .search :global(svg) { position: absolute; left: 10px; pointer-events: none; }
  .search .field { padding-left: 34px; }
  .note { margin: var(--s2) 0 0; font-size: var(--text-control); color: var(--text-muted); }
  .list { margin-top: var(--s3); max-width: 1100px; overflow: hidden; }
  /* A row out of sight is neither styled, laid out nor painted, and keeps the
     height it had: sorting 150 rows did all of it for all of them in the frame
     that answers the press, 222 ms on the tablet (2026-12-21). */
  .piece { border-bottom: 1px solid var(--line-soft); box-sizing: border-box; }
  /* Every row folded is as tall as any other, whatever it says: a title, who wrote it, a line about it, each on one line
     and its place kept where there is nothing to say.  So nothing under a row moves when it is made, and where a row
     is, is known without asking (the owner's, 2026-12-23).  Even px: the tablet has one and a half dots to a px. */
  .list { --lines: calc((var(--text-body) + var(--text-control) + var(--text-small)) * var(--lh)); --act: var(--h-button); --row: round(up, calc(var(--lines) + 21px), 2px); }
  :global(html.tablet) .list { --act: var(--h-nav); }
  .piece:not(.open) { height: var(--row); content-visibility: auto; }
  /* The pictures (`lib/rowpics.ts`) lie exactly under the list, on its ground: the list has none, each row's
     contents their own.  The filter changes nothing that is seen and has the browser keep all of them: without
     it, those more than 4000 px away were not there in the flick they are for.  (Not clipped to its corners: a clip
     round pictures is one as tall as the list.  The first and the last have theirs.) */
  .pictures { position: absolute; inset: 0 auto 0 0; width: 100%; max-width: 1100px; border: 1px solid transparent; border-radius: var(--r-card); background: var(--chrome); filter: drop-shadow(0 0 0 transparent); pointer-events: none; }
  .pictured .list:not(:global(.ahead)) { position: relative; background: transparent; }
  .pictured .piece:not(.open) > .row { background: var(--chrome); }
  .pictures:global([data-whole]) + .list .bare { color: transparent; }
  .bare { padding: calc((var(--row) - 1px - var(--lines) - var(--under, 0px)) / 2) var(--s3) 0 calc(42px + var(--s2)); line-height: var(--lh); }   /* (where the row's own title will be, and its picture's is) */
  .room { position: relative; }                /* (what a sheet of rows is laid over, `lib/sheet.ts`) */
  .list:global(.ahead) .piece { content-visibility: visible; }
  .piece:last-child { border-bottom: 0; }
  .piece.open { background: var(--dock); }
  .row { display: flex; align-items: center; gap: var(--s2); box-sizing: border-box; height: calc(var(--row) - 1px); padding: 0 var(--s3) 0 6px; }
  .fold, .icon { padding: 0 8px; }
  /* (both arrows are there and one is seen: a drawing put in or turned has the browser work out all its layers again) */
  .fold :global(svg + svg) { position: absolute; }
  .fold[aria-expanded="true"] :global(svg:first-child), .fold[aria-expanded="false"] :global(svg + svg) { visibility: hidden; }
  .title { color: var(--text-strong); font-size: var(--text-body); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .sub { color: var(--text-muted); }
  .who { color: var(--text-muted); font-size: var(--text-control); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .offer q { color: var(--text); }
  .meta { color: var(--text-dim); font-size: var(--text-small); display: flex; gap: 6px; align-items: center; flex-wrap: wrap; }
  .row .title, .row .who, .row .meta { height: calc(1em * var(--lh)); line-height: var(--lh); }
  .row .meta { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .row .badge { margin-left: 4px; padding-block: 0; line-height: 1.3; }
  /* (into the room above the title) */
  .row .field { height: 30px; margin-top: calc(var(--text-body) * var(--lh) - 30px); }
  .acts { display: flex; align-items: center; gap: 4px; flex: none; }
  .versions { padding: 0 var(--s3) var(--s2) 44px; }
  .version { display: flex; align-items: center; gap: var(--s2); padding: 8px 0; border-top: 1px solid var(--line-soft); flex-wrap: wrap; }
  .what { color: var(--text); font-size: var(--text-control); display: flex; gap: 6px; align-items: center; flex-wrap: wrap; }
  .version > :global(.other) { width: 190px; }
  .empty { color: var(--text-dim); margin: var(--s3) 0; }
  @media (max-width: 700px) {
    .row { flex-wrap: wrap; align-content: center; gap: 4px var(--s2); }
    .acts { width: 100%; justify-content: flex-end; }
    .versions { padding-left: var(--s3); }
    .list { --under: calc(var(--act) + 4px); --row: round(up, calc(var(--lines) + var(--under) + 21px), 2px); }
  }
  /* On a phone the row's buttons do not fit one line: the named ones on the
     first, the icons together on the second, rather than off the left edge. */
  @media (max-width: 560px) {
    .acts { flex-wrap: wrap; min-height: calc(var(--under) - 4px); align-content: end; }   /* (two lines where there are no named ones too) */
    .acts::before { content: ""; order: 1; flex-basis: 100%; height: 0; }
    .acts .icon { order: 2; }
    .list { --under: calc(2 * var(--act) + 12px); --row: round(up, calc(var(--lines) + var(--under) + 17px), 2px); }
  }
</style>

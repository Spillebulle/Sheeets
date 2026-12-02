<script lang="ts">
  import BarFeedback from "../components/BarFeedback.svelte";
  import { Scans } from "../lib/pages";
  import { tick, untrack } from "svelte";
  import { ArrowDown, ArrowLeft, ArrowUp, BookOpen, Copy, MousePointer2, Pencil, Plus, Redo2, Save, Trash2, Undo2, X, ZoomIn, ZoomOut } from "@lucide/svelte";
  import { api, go } from "../lib/client.svelte";
  import { tablet } from "../lib/touch";
  import { ApiError } from "../lib/api";
  import { relative } from "../lib/time";
  import type { Piece, Version } from "../lib/types";
  import type { Doubt } from "../lib/doubts";
  import EditorDoubts from "../components/EditorDoubts.svelte";
  import EditorPiece from "../components/EditorPiece.svelte";
  import EditorTexts from "../components/EditorTexts.svelte";
  import {
    CLEFS, HEADS, LENGTHS, between, chordEnd, draftIndex, dropFrom, emptyHistory, findEvent, flagLine,
    flat, keyAction, keyName, lengthLine, loadDraft, nearest, neighbour, noteOps, parseId, pitchOf,
    placeAt, positionAt, push, redo, saveDraft, shared, undo,
    type Action, type Bar, type Ev, type History, type Op, type Preview,
  } from "../lib/editor";

  // `doubt`: the number of a doubt to open at (from Review, on a bar called
  // wrong), so that the editor starts on the bar there is to fix.
  let { pieceId, doubt = "" }: { pieceId: string; doubt?: string } = $props();

  let piece = $state<Piece | null>(null);
  let version = $state<Version | null>(null);
  let preview = $state<Preview | null>(null);
  let history = $state<History>(emptyHistory());
  let selection = $state<string[]>([]);
  let anchor = $state<string | null>(null);      // where a range selection starts
  let barAt = $state<{ p: number; measure: number } | null>(null);
  let write = $state(false);
  let palette = $state({ type: "quarter", dots: 0, rest: false });
  let error = $state("");
  let note = $state("");
  let busy = $state(false);
  let saving = $state(false);
  let side: "scan" | "bar" | "piece" | "doubts" | "changes" = $state("scan");
  // On a tablet the music has the screen and what stands beside it on a
  // computer is opened when it is wanted: the scan over the music, so that a
  // whole line of each is seen, and the rest in a window on top of it.
  let opened = $state(false);
  let wide = $state(innerWidth);
  const SIDES = { scan: "Scan", bar: "Bar", piece: "Piece", doubts: "Doubts", changes: "Changes" } as const;
  function show(which: keyof typeof SIDES) {
    opened = !(opened && side === which);
    side = which;
  }
  let scanPage = $state(1);
  let scanUrl = $state("");
  let scanZoom = $state(1);
  let scoreZoom = $state(1);
  let scoreBox: HTMLDivElement | undefined = $state();
  let time = $state({ beats: 4, beat_type: 4 });
  let clef = $state("percussion");
  let keySig = $state(0);

  const scanCount = $derived(piece?.scan_pages ?? 0);
  const ops = $derived(flat(history));
  const bars = $derived(preview?.bars ?? []);
  const picked = $derived(selection.map((id) => findEvent(bars, id)?.ev).filter((e): e is Ev => !!e));
  const bar = $derived(barAt ? bars.find((b) => b.p === barAt!.p && b.measure === barAt!.measure) ?? null : null);
  const line = $derived(bar ? lengthLine(bar) : null);
  const flags = $derived(preview?.flags ?? []);

  async function load(id: string) {
    error = ""; note = ""; preview = null; selection = []; barAt = null;
    try {
      piece = await api.get<Piece>(`/api/pieces/${id}`);
      if (!piece.current_version_id) { error = "This piece has not been read yet."; return; }
      version = await api.get<Version>(`/api/versions/${piece.current_version_id}`);
      history = loadDraft(localStorage, version.id);
      if (history.done.length) note = `${history.done.length} unsaved ${history.done.length === 1 ? "change was" : "changes were"} kept on this device and put back.`;
      scans?.close();
      scans = new Scans(api, id, scanCount);
      await Promise.all([refresh({ page: 1 }), scanCount ? showScan(1) : null]);
      const named = /^\d+$/.test(doubt) ? version.doubts.find((d) => d.index === Number(doubt)) : undefined;
      if (named) {
        pickDoubt(named);
        opened = scanCount > 0;                    // came here to compare this bar with the page
        if (named.page && named.page !== scanPage) await showScan(named.page);
      }
    } catch (e) { error = (e as Error).message; }
  }

  let scans: Scans | null = null;
  $effect(() => { if (pieceId) load(pieceId); return () => scans?.close(); });

  /** Ask the server for the version with the edits so far, drawn. */
  async function refresh(where: { page?: number; focus?: { part: number; measure: number } } = {}, follow = false) {
    if (!version) return;
    busy = true;
    try {
      const body = { ops: flat(history), ...(where.page || where.focus ? where : { page: preview?.page ?? 1 }) };
      const got = await api.post<Preview>(`/api/versions/${version.id}/edit/preview`,
        follow ? { ops: body.ops } : body);
      preview = got;
      if (follow && got.select.length) {
        selection = got.select; anchor = got.select[0];
        const at = parseId(got.select[0]);
        if (at) barAt = { p: at.p, measure: at.measure };
      } else {
        selection = selection.filter((id) => findEvent(got.bars, id));
      }
      saveDraft(localStorage, version.id, history);
    } catch (e) {
      const refused = e instanceof ApiError && e.status === 409 ? (e.detail as { op?: number } | undefined) : undefined;
      if (refused && typeof refused.op === "number") {
        // The server would not do it: the list goes on without that step.
        history = dropFrom(history, refused.op);
        note = (e as Error).message;
        saveDraft(localStorage, version.id, history);
        if (preview === null) await refresh({ page: 1 });
      } else error = (e as Error).message;
    } finally { busy = false; }
  }

  async function act(step: Op[]) {
    if (!step.length || busy) return;
    note = "";
    const before = history;
    history = push(history, step);
    await refresh({}, true);
    if (history === before) return;
  }

  async function stepBack() { if (history.done.length) { history = undo(history); note = ""; await refresh(barAt ? { focus: { part: barAt.p, measure: Math.min(barAt.measure, (preview?.measures ?? 1) - 1) } } : {}); } }
  async function stepAgain() { if (history.undone.length) { history = redo(history); note = ""; await refresh({}, true); } }

  async function save() {
    if (!version || !piece || !ops.length || saving) return;
    saving = true; error = "";
    try {
      const made = await api.post<{ version: string; flags: unknown[]; bars: number }>(
        `/api/versions/${version.id}/edits`, { ops });
      saveDraft(localStorage, version.id, emptyHistory());
      const keep = preview?.page ?? 1;
      history = emptyHistory();
      version = await api.get<Version>(`/api/versions/${made.version}`);
      piece = { ...piece, current_version_id: made.version };
      await refresh({ page: keep });
      note = `Saved as a new version. The one before is kept.${made.flags.length ? ` ${made.flags.length} edited ${made.flags.length === 1 ? "bar does" : "bars do"} not add up and ${made.flags.length === 1 ? "is" : "are"} listed as doubts.` : ""}`;
    } catch (e) { error = (e as Error).message; }
    finally { saving = false; }
  }

  async function showScan(page: number) {
    if (!piece || page < 1 || page > scanCount) return;
    try {
      scanPage = page;
      const url = await scans?.page(page);
      if (url && scanPage === page) scanUrl = url;
    } catch (e) { note = (e as Error).message; }
  }

  // The scan follows the bar being worked on.
  $effect(() => {
    const page = barAt && preview ? preview.scan_pages[barAt.measure] : null;
    // Only when the bar changes: turning the scan's pages by hand must stick.
    if (page && page !== untrack(() => scanPage)) showScan(page);
  });

  // ------------------------------------------------------------ the page

  /** Mark what is selected, the bar being worked on and the bars that do not add up. */
  function decorate() {
    if (!scoreBox) return;
    scoreBox.querySelectorAll(".sel").forEach((n) => n.classList.remove("sel"));
    scoreBox.querySelectorAll("rect.mark").forEach((r) => r.remove());
    for (const id of selection) scoreBox.querySelector(`#${CSS.escape(id)}`)?.classList.add("sel");
    const styles = getComputedStyle(document.documentElement);
    const box = (measure: number, colour: string, fill: string, cls: string) => {
      const group = scoreBox!.querySelector<SVGGElement>(`#${CSS.escape(`m-0-${measure}`)}`);
      if (!group?.parentNode) return;
      const b = group.getBBox();
      const rect = document.createElementNS("http://www.w3.org/2000/svg", "rect");
      rect.setAttribute("class", `mark ${cls}`);
      rect.style.setProperty("stroke", colour, "important");
      rect.style.setProperty("fill", colour, "important");
      rect.style.setProperty("fill-opacity", fill, "important");
      rect.setAttribute("x", String(b.x - 40)); rect.setAttribute("y", String(b.y - 60));
      rect.setAttribute("width", String(b.width + 80)); rect.setAttribute("height", String(b.height + 120));
      rect.setAttribute("rx", "40");
      group.parentNode.insertBefore(rect, group);
    };
    for (const flag of new Map(flags.map((f) => [f.measure, f])).values()) {
      box(flag.measure, styles.getPropertyValue("--caution").trim(), "0.12", "short");
    }
    if (barAt) box(barAt.measure, styles.getPropertyValue("--accent").trim(), "0.07", "picked");
  }

  $effect(() => { void preview?.svg; void selection; void barAt; tick().then(decorate); });

  function centre(el: Element): { x: number; y: number } {
    const r = (el.querySelector(".notehead") ?? el).getBoundingClientRect();
    return { x: r.left + r.width / 2, y: r.top + r.height / 2 };
  }

  /** The staff under a point: which bar of which part, and the height as a staff position. */
  function staffAt(x: number, y: number): { bar: Bar; staff: number; position: number } | null {
    if (!scoreBox || !preview) return null;
    let space = 0;
    const found: { el: Element; ys: number[]; left: number; right: number; measure: number; index: number }[] = [];
    for (const group of scoreBox.querySelectorAll<SVGGElement>("g.measure")) {
      const at = /^m-\d+-(\d+)$/.exec(group.id);
      if (!at) continue;
      [...group.children].filter((c) => c.classList.contains("staff")).forEach((el, index) => {
        const rects = [...el.children].filter((c) => c.tagName === "path").map((c) => c.getBoundingClientRect());
        if (!rects.length) return;
        const ys = rects.map((r) => r.top + r.height / 2);
        if (ys.length > 1 && !space) space = (ys[ys.length - 1] - ys[0]) / (ys.length - 1);
        found.push({ el, ys, left: rects[0].left, right: rects[0].right, measure: Number(at[1]), index });
      });
    }
    if (!space) {
      const head = scoreBox.querySelector(".notehead")?.getBoundingClientRect();
      space = head ? head.height : 10;
    }
    let best: (typeof found)[number] | null = null, gap = Infinity;
    for (const s of found) {
      if (x < s.left || x > s.right) continue;
      const top = s.ys[0], bottom = s.ys[s.ys.length - 1];
      const d = y < top ? top - y : y > bottom ? y - bottom : 0;
      if (d < gap) { gap = d; best = s; }
    }
    if (!best || gap > 5 * space) return null;
    // The staves of a drawn measure are the parts' staves, top to bottom.
    let left = best.index;
    for (const b of bars.filter((b) => b.measure === best!.measure).sort((a, c) => a.p - c.p)) {
      if (left < b.staves) {
        const staff = left + 1;
        return { bar: b, staff, position: positionAt(y, best.ys, b.tops[String(staff)] ?? 38, space) };
      }
      left -= b.staves;
    }
    return null;
  }

  function nearestEvent(x: number, y: number, within: number): string | null {
    let best: string | null = null, gap = within;
    for (const b of bars) for (const ev of b.events) {
      const el = scoreBox?.querySelector(`#${CSS.escape(ev.id)}`);
      if (!el) continue;
      const c = centre(el);
      const d = Math.hypot(c.x - x, c.y - y);
      if (d < gap) { gap = d; best = ev.id; }
    }
    return best;
  }

  function select(ids: string[], from: string | null = ids[0] ?? null) {
    selection = ids; anchor = from;
    const at = ids.length ? parseId(ids[ids.length - 1]) : null;
    if (at) barAt = { p: at.p, measure: at.measure };
  }

  function tapped(event: MouseEvent) {
    if (!preview || busy) return;
    const target = (event.target as Element).closest?.("g.note, g.rest, g.mRest");
    const direct = target && parseId(target.id) ? target.id : null;
    const x = event.clientX, y = event.clientY;
    const where = staffAt(x, y);
    // Writing: a tap on a note still selects it; anywhere else on a staff,
    // a rest included, writes there.
    if (write && where && !(direct && target!.classList.contains("note"))) { place(where, x); return; }
    const id = direct ?? nearestEvent(x, y, 22);
    if (id) {
      if (event.shiftKey && anchor) select(between(bars, anchor, id), anchor);
      else if (event.ctrlKey || event.metaKey) select(selection.includes(id) ? selection.filter((s) => s !== id) : [...selection, id], id);
      else select([id]);
      const ev = findEvent(bars, id)?.ev;
      if (ev?.type) palette = { ...palette, type: ev.type, dots: ev.dots };
      return;
    }
    // A tap on words or on a rehearsal mark: its bar, with its texts beside it.
    const of = /^m-\d+-(\d+)$/.exec((event.target as Element).closest?.("g.dir, g.tempo, g.reh")?.closest("g.measure")?.id ?? "");
    if (of) {
      selection = []; anchor = null; side = "bar"; opened = true;
      barAt = { p: where?.bar.measure === Number(of[1]) ? where.bar.p : 0, measure: Number(of[1]) };
      return;
    }
    if (where) { selection = []; anchor = null; barAt = { p: where.bar.p, measure: where.bar.measure }; }
  }

  /** Write mode: a tap on the staff writes a note where it falls. */
  function place(where: { bar: Bar; staff: number; position: number }, x: number) {
    const { bar: b, staff, position } = where;
    const pitch = pitchOf(position);
    const voiceOf = picked.find((e) => findEvent([b], e.id))?.voice
      ?? b.events.find((e) => e.staff === staff)?.voice ?? "1";
    const heads = b.events.filter((e) => e.staff === staff && e.voice === voiceOf && !e.chord && !e.grace)
      .map((e) => {
        const el = scoreBox?.querySelector(`#${CSS.escape(e.id)}`);
        const r = el ? (el.querySelector(".notehead") ?? el).getBoundingClientRect() : null;
        return r ? { i: e.i, x: r.left + r.width / 2, w: r.width } : null;
      }).filter((h): h is { i: number; x: number; w: number } => !!h);
    const reach = Math.max(9, (heads[0]?.w ?? 12) * 0.75);
    const spot = placeAt(x, heads, reach);
    barAt = { p: b.p, measure: b.measure };
    if ("on" in spot) {
      const ev = b.events[spot.on];
      if (ev.whole_bar) {
        act([{ op: "insert", part: b.part, measure: b.measure, after: ev.i, type: palette.type, dots: palette.dots, rest: palette.rest, ...pitch }]);
      } else if (ev.rest) {
        if (!palette.rest) act([{ op: "note", part: b.part, measure: b.measure, notes: [ev.i], ...pitch }]);
      } else if (!palette.rest) {
        const end = chordEnd(b, ev.i);
        const same = b.events.slice(ev.i, end + 1).find((e) => e.position === position);
        if (same) select([same.id]);
        else act([{ op: "insert", part: b.part, measure: b.measure, after: ev.i, chord: true, ...pitch }]);
      }
      return;
    }
    act([{ op: "insert", part: b.part, measure: b.measure, after: spot.after < 0 ? -1 : chordEnd(b, spot.after),
      type: palette.type, dots: palette.dots, rest: palette.rest, voice: voiceOf, ...pitch }]);
  }

  // ---------------------------------------------------------- the palette

  const on = (op: string, fields: Record<string, unknown> = {}) => act(noteOps(bars, selection, op, fields));

  function setLength(type: string) {
    palette = { ...palette, type };
    if (selection.length) on("duration", { type });
  }
  function toggleDot() {
    const dots = ((shared(picked, "dots") ?? palette.dots) + 1) % 3;
    palette = { ...palette, dots };
    if (selection.length) on("duration", { dots });
  }
  function toRest() {
    if (selection.length && picked.some((e) => !e.rest)) on("rest");
    else palette = { ...palette, rest: !palette.rest };
  }
  function remove() { if (selection.length) on("delete"); }
  function tie() { if (selection.length) on("tie", { on: !picked.every((e) => e.tie_start) }); }
  function fermata() { if (selection.length) on("fermata", { on: !picked.every((e) => e.fermata) }); }
  function roll() { if (selection.length) on("tremolo", { strokes: (((shared(picked, "tremolo") ?? 0) as number) + 1) % 4 }); }
  function head(name: string) { if (selection.length) on("head", { head: shared(picked, "head") === name && name !== "normal" ? "normal" : name }); }

  function letter(step: string, chord: boolean) {
    const last = picked[picked.length - 1];
    if (!last && !bar) return;
    const b = last ? findEvent(bars, last.id)!.bar : bar!;
    const near = last?.position ?? (b.tops["1"] ?? 38) - 4;
    const pitch = nearest(step, near);
    if (chord && last && !last.rest) {
      act([{ op: "insert", part: b.part, measure: b.measure, after: last.i, chord: true, ...pitch }]);
    } else if (write) {
      act([{ op: "insert", part: b.part, measure: b.measure, after: last ? chordEnd(b, last.i) : b.events.length - 1,
        type: palette.type, dots: palette.dots, ...pitch }]);
    } else if (selection.length) on("pitch", pitch);
  }

  function barOp(op: string, fields: Record<string, unknown> = {}) {
    if (!bar) return;
    act([{ op, measure: bar.measure, ...fields }]);
  }

  /** A text edit; a text that was moved is followed to its bar. */
  async function textAct(step: Op[], to?: number) {
    const before = history;
    await act(step);
    if (to !== undefined && barAt && history !== before) { barAt = { ...barAt, measure: to }; selection = []; anchor = null; }
  }

  function goBar(by: 1 | -1) {
    if (!preview) return;
    const measure = Math.min(Math.max((barAt?.measure ?? 0) + by, 0), preview.measures - 1);
    jump(barAt?.p ?? 0, measure);
  }

  async function jump(p: number, measure: number) {
    selection = []; anchor = null;
    barAt = { p, measure };
    if (!bars.some((b) => b.measure === measure)) await refresh({ focus: { part: p, measure } });
    await tick();
    scoreBox?.querySelector(`#${CSS.escape(`m-0-${measure}`)}`)?.scrollIntoView?.({ block: "center" });
  }

  function pickDoubt(doubt: Doubt) {
    if (!preview) return;
    const at = draftIndex(preview.origins, doubt.measure);
    if (at === null) {
      note = doubt.measure === null ? "This doubt is about the whole page or piece, not one bar."
        : "The bar this doubt was about has been taken out in these edits.";
      if (doubt.page) showScan(doubt.page);
      return;
    }
    note = "";
    const p = Math.max(0, preview.parts.indexOf(doubt.part ?? ""));
    if (side !== "scan") opened = false;         // the bar is under the list it was picked from
    jump(p, at);
  }

  function run(action: Action) {
    switch (action.do) {
      case "undo": stepBack(); break;
      case "redo": stepAgain(); break;
      case "save": save(); break;
      case "escape": if (selection.length) { selection = []; anchor = null; } else write = false; break;
      case "write": write = !write; break;
      case "select": {
        const from = selection[selection.length - 1] ?? bar?.events[0]?.id;
        if (!from) break;
        const to = selection.length ? neighbour(bars, from, action.by) : from;
        if (action.extend && anchor) select(between(bars, anchor, to), anchor); else select([to]);
        break;
      }
      case "bar": goBar(action.by); break;
      case "move": if (selection.length) on("move", { steps: action.steps }); break;
      case "length": setLength(action.type); break;
      case "dot": toggleDot(); break;
      case "rest": toRest(); break;
      case "delete": remove(); break;
      case "tie": tie(); break;
      case "head": head(action.head); break;
      case "roll": roll(); break;
      case "accidental": if (selection.length) on("accidental", { alter: action.alter }); break;
      case "tuplet": if (selection.length) on("tuplet", { actual: action.actual }); break;
      case "letter": letter(action.step, action.chord); break;
    }
  }

  function keyed(event: KeyboardEvent) {
    const el = event.target as HTMLElement;
    if (el.closest("input, select, textarea") || !preview) return;
    const action = keyAction(event);
    if (!action) return;
    event.preventDefault();
    run(action);
  }

  $effect(() => {
    if (bar?.time) time = { beats: bar.time[0], beat_type: bar.time[1] };
    if (bar) { clef = bar.clefs["1"]?.[0] ?? "G"; keySig = bar.keys["1"] ?? 0; }
  });

  const pressed = $derived({
    type: shared(picked, "type") ?? (selection.length ? null : palette.type),
    dots: (shared(picked, "dots") ?? (selection.length ? 0 : palette.dots)) as number,
    rest: selection.length ? picked.every((e) => e.rest) : palette.rest,
    head: (shared(picked, "head") ?? "") as string,
    tie: picked.length > 0 && picked.every((e) => e.tie_start),
    roll: (shared(picked, "tremolo") ?? 0) as number,
    fermata: picked.length > 0 && picked.every((e) => e.fermata),
    tuplet: (shared(picked, "tuplet") as [number, number] | null | undefined)?.[0] ?? 0,
  });
  const none = $derived(!selection.length);
</script>

<svelte:window bind:innerWidth={wide} onkeydown={keyed} />

<div class="editor" class:compact={tablet || wide < 1100}>
  <div class="head">
    <a class="btn ghost back" href="#/library" title="Back to the library"><ArrowLeft size={18} strokeWidth={1.5} /></a>
    <div class="grow">
      <h1>{piece?.title ?? ""}</h1>
      {#if version}
        <p class="lede">
          <span class="dim">Editing the version made {relative(version.created)}</span>
          {#if ops.length}<span class="badge caution">{history.done.length} unsaved {history.done.length === 1 ? "change" : "changes"}</span>{/if}
          {#if flags.length}<span class="badge caution" title={flags.map(flagLine).join("\n")}>{flags.length} {flags.length === 1 ? "bar does" : "bars do"} not add up</span>{/if}
        </p>
      {/if}
    </div>
    <div class="actions">
      <a class="btn outline" href={`#/view/${pieceId}`} title="Open this piece in the viewer, to play from. Unsaved changes stay here."><BookOpen size={16} strokeWidth={1.5} /><span class="word">Open</span></a>
      <button class="btn outline" disabled={!history.done.length || busy} onclick={stepBack} title="Undo (Ctrl+Z)"><Undo2 size={16} strokeWidth={1.5} /><span class="word">Undo</span></button>
      <button class="btn outline" disabled={!history.undone.length || busy} onclick={stepAgain} title="Redo (Ctrl+Y)"><Redo2 size={16} strokeWidth={1.5} /><span class="word">Redo</span></button>
      <button class="btn primary" disabled={!ops.length || saving || busy} onclick={save}
        title="Save these changes as a new version; the version before is kept (Ctrl+S)"><Save size={16} strokeWidth={1.5} />{saving ? "Saving…" : "Save as new version"}</button>
    </div>
  </div>
  {#if error}<p class="error">{error}</p>{/if}
  {#if note}<p class="note" role="status">{note}</p>{/if}

  {#snippet sides(open: boolean, press: (which: keyof typeof SIDES) => void)}
    {#each Object.entries(SIDES) as [which, name] (which)}
      <button class:on={open && side === which} aria-pressed={open && side === which} data-side-button={which} onclick={() => press(which as keyof typeof SIDES)}
        title={which === "piece" ? "Title, composer, instrument, and where the movements start" : undefined}>{name}
        {#if which === "doubts"}<span class="figure">{version?.doubts.length}</span>{:else if which === "changes"}<span class="figure">{preview?.said.length}</span>{/if}</button>
    {/each}
  {/snippet}

  {#if version && preview}
    <div class="panes" class:opened data-side={side}>
      <section class="pane side">
        <div class="pane-head">
          <div class="seg beside" role="group" aria-label="Beside the reading">{@render sides(true, (which) => (side = which))}</div>
          <span class="eyebrow popped">{SIDES[side]}</span>
          {#if side === "scan" && scanCount}
            <span class="pager">
              <button class="btn ghost" onclick={() => (scanZoom = Math.max(1, scanZoom - 0.5))} title="Smaller" aria-label="Scan smaller"><ZoomOut size={16} strokeWidth={1.5} /></button>
              <button class="btn ghost" onclick={() => (scanZoom = Math.min(4, scanZoom + 0.5))} title="Larger" aria-label="Scan larger"><ZoomIn size={16} strokeWidth={1.5} /></button>
              <button class="btn ghost" disabled={scanPage <= 1} onclick={() => showScan(scanPage - 1)} title="Previous page">‹</button>
              <span class="figure">{scanPage} of {scanCount}</span>
              <button class="btn ghost" disabled={scanPage >= scanCount} onclick={() => showScan(scanPage + 1)} title="Next page">›</button>
            </span>
          {/if}
          <button class="btn ghost popped shut" onclick={() => (opened = false)} title="Close" aria-label={`Close ${SIDES[side]}`}><X size={18} strokeWidth={1.5} /></button>
        </div>
        {#if side === "scan"}
          <div class="paper">
            {#if scanUrl}<img src={scanUrl} alt={`Scan, page ${scanPage}`} style:width={`${scanZoom * 100}%`} />
            {:else}<p class="empty onpaper">This piece has no scan: it was imported from a notation file.</p>{/if}
          </div>
        {:else if side === "bar"}
          <div class="rows pad">
            {#if bar && line}
              <div class="bar-title">Bar {bar.number ?? bar.measure + 1}<span class="dim"> · {bar.part}</span>{#if bar.edited}<span class="badge">Edited</span>{/if}{#if bar.was === null}<span class="badge">New</span>{/if}</div>
              <p class="fact" class:warn={line.warn}>{line.text}</p>
              {#if bar.voices.length > 1}
                <p class="fact dim">{#each bar.voices as v, k}{k ? " · " : ""}voice {v.voice}: {v.length} quarter notes{/each}</p>
              {/if}
              {#if line.warn}<p class="fact dim">It is kept as it is. Nothing is filled in or trimmed for you.</p>{/if}
              <BarFeedback versionId={version.id} part={bar.part} measure={bar.was} number={String(bar.number ?? "")} heading={false} />

              <EditorTexts {bar} measures={preview.measures} note={picked.length === 1 && findEvent([bar], selection[0]) ? picked[0].i : null}
                onact={textAct} />

              <div class="eyebrow group">Bars</div>
              <div class="tools">
                <button class="btn outline" onclick={() => barOp("insert-bar", { where: "before" })}><Plus size={16} strokeWidth={1.5} />Empty bar before</button>
                <button class="btn outline" onclick={() => barOp("insert-bar", { where: "after" })}><Plus size={16} strokeWidth={1.5} />Empty bar after</button>
                <button class="btn outline" onclick={() => barOp("duplicate-bar")}><Copy size={16} strokeWidth={1.5} />Write this bar again</button>
                <button class="btn danger" onclick={() => barOp("delete-bar")}><Trash2 size={16} strokeWidth={1.5} />Take this bar out</button>
              </div>
              <p class="fact dim">A bar goes into, or comes out of, every part at this place. The bars after it are renumbered.</p>

              <div class="eyebrow group">From this bar on</div>
              <div class="setting">
                <span class="name">Time signature</span>
                <select class="field" bind:value={time.beats} aria-label="Beats">{#each Array.from({ length: 16 }, (_, k) => k + 1) as n}<option value={n}>{n}</option>{/each}</select>
                <span>/</span>
                <select class="field" bind:value={time.beat_type} aria-label="Beat value">{#each [2, 4, 8, 16] as n}<option value={n}>{n}</option>{/each}</select>
                <button class="btn outline" onclick={() => barOp("time", { beats: time.beats, beat_type: time.beat_type })}>Write</button>
              </div>
              <div class="setting">
                <span class="name">Clef</span>
                <select class="field wide" bind:value={clef} aria-label="Clef">{#each CLEFS as c}<option value={c.sign}>{c.label}</option>{/each}</select>
                <button class="btn outline" onclick={() => act([{ op: "clef", part: bar!.part, measure: bar!.measure, sign: clef }])}
                  title="The notes stay on the lines they are printed on, as the page shows them">Write</button>
              </div>
              <div class="setting">
                <span class="name">Key signature</span>
                <select class="field wide" bind:value={keySig} aria-label="Key signature">{#each Array.from({ length: 15 }, (_, k) => k - 7) as n}<option value={n}>{keyName(n)}</option>{/each}</select>
                <button class="btn outline" onclick={() => barOp("key", { fifths: keySig })}
                  title="Notes with no accidental of their own follow the new signature">Write</button>
              </div>
              <p class="fact dim">Writing a time signature changes no note: bars that no longer fit are marked, not altered.</p>
            {:else}
              <p class="empty">Tap a bar in the reading to see it here.</p>
            {/if}
          </div>
        {:else if side === "piece"}
          <EditorPiece front={preview.front ?? null} read={version.front_matter} numbers={preview.numbers}
            bar={bar ? { measure: bar.measure, number: bar.number ?? null } : null}
            onact={(step) => act(step)} onjump={(measure) => jump(barAt?.p ?? 0, measure)} />
        {:else if side === "doubts"}
          <EditorDoubts doubts={version.doubts} origins={preview.origins} onpick={pickDoubt} />
        {:else}
          <div class="rows pad">
            {#each preview.said as said, k}
              <p class="change"><span class="figure">{k + 1}</span>{said[0].toUpperCase()}{said.slice(1)}.</p>
            {:else}
              <p class="empty">Nothing has been changed yet. Every change is listed here and can be undone until you save.</p>
            {/each}
          </div>
        {/if}
      </section>

      <section class="pane reading">
        <div class="pane-head">
          <span class="where">
            {#if bar && line}<span class="eyebrow">Bar {bar.number ?? bar.measure + 1}</span><span class="fact inline" class:warn={line.warn}>{line.text}</span>
            {:else}<span class="eyebrow">Reading</span>{/if}
          </span>
          <div class="seg tabs" role="group" aria-label="Open beside the music">{@render sides(opened, show)}</div>
          <span class="pager">
            <button class="btn ghost" onclick={() => (scoreZoom = Math.max(1, scoreZoom - 0.5))} title="Smaller" aria-label="Reading smaller"><ZoomOut size={16} strokeWidth={1.5} /></button>
            <button class="btn ghost" onclick={() => (scoreZoom = Math.min(4, scoreZoom + 0.5))} title="Larger" aria-label="Reading larger"><ZoomIn size={16} strokeWidth={1.5} /></button>
            <button class="btn ghost" disabled={preview.page <= 1 || busy} onclick={() => refresh({ page: preview!.page - 1 })} title="Previous page">‹</button>
            <span class="figure">{preview.page} of {preview.pages}</span>
            <button class="btn ghost" disabled={preview.page >= preview.pages || busy} onclick={() => refresh({ page: preview!.page + 1 })} title="Next page">›</button>
          </span>
        </div>
        <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
        <div class="paper score" class:writing={write} bind:this={scoreBox} onclick={tapped}>
          <div class="sheet" style:width={`${scoreZoom * 100}%`}>{@html preview.svg}</div>
        </div>

        <div class="palette" role="toolbar" aria-label="Edit the selected notes">
          <div class="set">
            <button class="tool" class:on={!write} onclick={() => (write = false)} title="Select: tap a note or a bar"><MousePointer2 size={18} strokeWidth={1.5} /></button>
            <button class="tool" class:on={write} onclick={() => (write = true)} title="Write: tap the staff to put a note there (N)"><Pencil size={18} strokeWidth={1.5} /></button>
          </div>
          <div class="set" role="group" aria-label="Length">
            {#each LENGTHS.slice(0, 6) as l}
              <button class="tool text" class:on={pressed.type === l.type} onclick={() => setLength(l.type)} title={`${l.name} (${l.key})`}>{l.label}</button>
            {/each}
            <button class="tool text" class:on={pressed.dots > 0} onclick={toggleDot} title="Dot: none, one, two (.)">{pressed.dots > 1 ? "••" : "•"}</button>
          </div>
          <div class="set">
            <button class="tool text" class:on={pressed.rest} onclick={toRest} title={none ? "Write rests (0)" : "Make it a rest (0)"}>Rest</button>
            <button class="tool" disabled={none} onclick={() => on("move", { steps: 1 })} title="Up a step (↑)" aria-label="Up a step"><ArrowUp size={18} strokeWidth={1.5} /></button>
            <button class="tool" disabled={none} onclick={() => on("move", { steps: -1 })} title="Down a step (↓)" aria-label="Down a step"><ArrowDown size={18} strokeWidth={1.5} /></button>
          </div>
          <div class="set">
            <button class="tool text" class:on={pressed.head === "x"} disabled={none} onclick={() => head("x")} title="Cross notehead (X)">×</button>
            <select class="field pick" disabled={none} value={pressed.head} onchange={(e) => head((e.currentTarget as HTMLSelectElement).value)} aria-label="Notehead" title="Notehead">
              <option value="" disabled>Head…</option>
              {#each HEADS as h}<option value={h.head}>{h.label}</option>{/each}
            </select>
          </div>
          <div class="set">
            <button class="tool text" class:on={pressed.tie} disabled={none} onclick={tie} title="Tie to the same note after it (T)">Tie</button>
            <button class="tool text" class:on={pressed.fermata} disabled={none} onclick={fermata} title="Fermata over the note or rest, or none">Fermata</button>
            <select class="field pick" disabled={none} value={String(pressed.tuplet)} onchange={(e) => on("tuplet", { actual: Number((e.currentTarget as HTMLSelectElement).value) })} aria-label="Tuplet" title="Tuplet: select its notes first (Alt+3)">
              <option value="0">No tuplet</option>
              <option value="3">Triplet 3:2</option><option value="2">Duplet 2:3</option>
              <option value="5">Quintuplet 5:4</option><option value="6">Sextuplet 6:4</option>
              <option value="7">Septuplet 7:4</option>
            </select>
            <select class="field pick" disabled={none} value={String(pressed.roll)} onchange={(e) => on("tremolo", { strokes: Number((e.currentTarget as HTMLSelectElement).value) })} aria-label="Roll" title="Roll: strokes across the stem (R)">
              <option value="0">No roll</option><option value="1">Roll, 1 stroke</option>
              <option value="2">Roll, 2 strokes</option><option value="3">Roll, 3 strokes</option>
            </select>
          </div>
          <div class="set">
            <button class="tool text" disabled={none} onclick={() => on("accidental", { alter: -1 })} title="Flat (-)">♭</button>
            <button class="tool text" disabled={none} onclick={() => on("accidental", { alter: 0 })} title="Natural (=)">♮</button>
            <button class="tool text" disabled={none} onclick={() => on("accidental", { alter: 1 })} title="Sharp (+)">♯</button>
          </div>
          <div class="set">
            <button class="tool danger" disabled={none} onclick={remove} title="Take the selected notes out (Delete)" aria-label="Delete"><Trash2 size={18} strokeWidth={1.5} /></button>
          </div>
        </div>
        <p class="hint">
          {#if write}Write: tap the staff to put a {palette.rest ? "rest" : "note"} of the chosen length there. Tap on a note's stem line to add to its chord.
          {:else if none}Tap a note to change it, or a bar to work on the bar. Shift and tap selects a run of notes.
          {:else}{selection.length} selected{#if picked.length === 1} · {picked[0].rest ? "rest" : picked[0].spelled.replace(/^x:/, "line ")}{/if}{/if}
        </p>
      </section>
    </div>
  {/if}
</div>

<style>
  .editor { display: flex; flex-direction: column; height: 100%; min-height: 0; }
  .head { display: flex; align-items: flex-start; gap: var(--s3); flex-wrap: wrap; }
  .back { padding: 0 8px; }
  .grow { flex: 1; min-width: 0; }
  .lede { display: flex; gap: var(--s2); align-items: center; flex-wrap: wrap; }
  .dim { color: var(--text-dim); font-size: var(--text-small); }
  .actions { display: flex; gap: var(--s2); flex-wrap: wrap; }
  .note { margin: var(--s2) 0 0; font-size: var(--text-small); color: var(--text-muted); }
  .tabs, .popped { display: none; }
  .panes {
    margin-top: var(--s3); flex: 1; min-height: 360px; display: grid; gap: var(--s3);
    grid-template-columns: minmax(0, 5fr) minmax(0, 6fr);
  }
  .pane { display: flex; flex-direction: column; min-height: 0; min-width: 0; background: var(--chrome); border: 1px solid var(--line); border-radius: var(--r-card); overflow: hidden; }
  .pane-head { min-height: var(--h-panelhead); flex: none; display: flex; align-items: center; justify-content: space-between; gap: var(--s2); padding: 4px var(--s3); border-bottom: 1px solid var(--line); flex-wrap: wrap; }
  .pager { display: flex; align-items: center; gap: 2px; color: var(--text-muted); }
  .pager .btn { height: 30px; padding: 0 8px; }
  .where { display: flex; align-items: baseline; gap: var(--s2); min-width: 0; }
  /* The scan and the music are content, not chrome: paper-white in both themes. */
  .paper { flex: 1; overflow: auto; background: #ffffff; min-height: 0; }
  .paper img { display: block; height: auto; max-width: none; }
  .onpaper { color: #555; }
  .score { cursor: default; touch-action: pan-x pan-y; }
  .score.writing { cursor: crosshair; }
  .sheet :global(svg) { display: block; width: 100%; height: auto; }
  .sheet :global(g.sel) { color: var(--accent); fill: var(--accent); }
  .sheet :global(rect.mark) { stroke-width: 2px; vector-effect: non-scaling-stroke; pointer-events: none; }
  .sheet :global(rect.short) { stroke-dasharray: 5 4; }
  .rows { overflow: auto; flex: 1; }
  .pad { padding: var(--s3); }
  .empty { color: var(--text-dim); padding: var(--s3); margin: 0; }
  .bar-title { color: var(--text-strong); font-size: var(--text-body); font-weight: 600; display: flex; gap: 6px; align-items: center; }
  .fact { margin: 4px 0 0; font-size: var(--text-small); color: var(--text-muted); }
  .fact.inline { margin: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .fact.warn { color: var(--caution); }
  .group { margin-top: var(--s4); margin-bottom: var(--s2); }
  .tools { display: flex; flex-wrap: wrap; gap: var(--s2); }
  .setting { display: flex; align-items: center; gap: var(--s2); margin-top: var(--s2); }
  .setting .name { flex: 0 0 112px; font-size: var(--text-control); color: var(--text-muted); }
  .setting .field { width: 72px; }
  .setting .field.wide { width: auto; flex: 1; min-width: 0; }
  .change { margin: 0; padding: 6px 0; border-bottom: 1px solid var(--line-soft); font-size: var(--text-small); display: flex; gap: var(--s2); }
  .change .figure { color: var(--text-dim); flex: 0 0 22px; }
  .palette {
    flex: none; display: flex; flex-wrap: wrap; gap: 6px var(--s3); padding: var(--s2) var(--s3);
    border-top: 1px solid var(--line); background: var(--dock);
  }
  .set { display: flex; flex-wrap: wrap; gap: 4px; align-items: center; }
  .tool {
    min-width: 40px; height: 40px; padding: 0 8px; border-radius: var(--r-ctl);
    border: 1px solid var(--line); background: transparent; color: var(--text);
    font: var(--text-control) var(--font-ui); display: inline-grid; place-items: center; cursor: pointer;
  }
  .tool.text { font-variant-numeric: tabular-nums; }
  .tool:hover:not(:disabled) { background: var(--control-hover); }
  .tool.on { background: var(--control-active); border-color: var(--accent); color: var(--text-strong); }
  .tool.danger { color: var(--critical); }
  .tool:disabled { opacity: .4; cursor: not-allowed; }
  .pick { height: 40px; width: auto; max-width: 150px; }
  .hint { flex: none; margin: 0; padding: 4px var(--s3) 8px; font-size: var(--text-small); color: var(--text-dim); background: var(--dock); }
  /* A tablet, or a window too narrow for two columns: the music has it all. */
  .compact .panes { position: relative; margin-top: var(--s2); grid-template-columns: minmax(0, 1fr); }
  .compact .panes.opened[data-side="scan"] { grid-template-rows: minmax(0, 2fr) minmax(0, 3fr); }
  .compact .panes:not(.opened) .side { display: none; }
  .compact .panes.opened:not([data-side="scan"]) .side { position: absolute; z-index: 3; top: 56px; right: 8px; width: min(440px, calc(100% - 16px));
      max-height: calc(100% - 72px); background: var(--popover); border-color: var(--line-popover); box-shadow: var(--shadow-float); }
  .compact .tabs, .compact .popped { display: inline-flex; }
  .compact .tabs button { height: 36px; }
  .compact .beside { display: none; }
  .compact .shut { margin-left: auto; padding: 0 10px; height: 36px; }
  .compact .pager .btn { height: 40px; min-width: 40px; justify-content: center; }
  .compact .pane-head { padding: 4px var(--s2); }
  .compact .head { align-items: center; gap: var(--s2); flex-wrap: nowrap; }
  .compact .head h1 { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: var(--text-heading); }
  .compact .head .dim, .compact .hint { display: none; }
  .compact .actions { flex-wrap: nowrap; }
  .compact .palette { gap: 6px; }
  .compact .palette select { max-width: 108px; }
  @media (max-width: 799px) {
    .word { display: none; }
    .where { display: none; }
  }
</style>

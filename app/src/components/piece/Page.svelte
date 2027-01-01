<script lang="ts" module>
  // Glyph names made unique across the document, not per page: two pages
  // with the same names made every head on one page be drawn again when the
  // other left (Task 9: a turn's frame was mostly that).
  let made = 0;
  /** A bar has been drawn ahead once since the app was started (below). */
  const rehearsed = { done: false };
  // Verovio's own rules, written once below instead of in each drawing: a
  // <style> coming or going with a page restyled the whole document.
  const OWN_STYLE = /<style[^>]*>(?:(?!@font-face)[\s\S])*?<\/style>/;
</script>

<script lang="ts">
  // One page of the reading, in every mode: the one live drawing (`Drawing`)
  // at the size it is shown on the paper chosen, and over it what the mode
  // puts there.  Play: markings, doubtful bars and the bar heard.  Edit: the
  // selection with a handle at each end, the place the next note goes, the
  // bars that do not add up, and notes about to be written.  Check: a colour
  // on the bars something is said about.  Made of the 0.6.2 editor's page and
  // the viewer's page overlays.
  //
  // The kept-picture rule (the one-screen plan): the page is never laid out
  // again mid-gesture.  Its width is set from outside once a zoom settles;
  // where everything is on it is then worked out by scaling, not measured.
  //
  // The last few drawings are kept laid out and hidden (`content-visibility`)
  // while the page is edited, so that undo and redo show a page drawn before
  // at once instead of reading and laying it out again: on a tablet that was
  // half a second (2026-12-05).  A page that is not edited keeps one.
  //
  // `presentation: "picture"` draws the same drawing once into a canvas at the
  // page's size: how Play's stand shows its pages (Task 12, from the owner's
  // tablet: a turn of laid-out pages 49 ms median, of pictures 27).  Nothing
  // on a picture can be pressed; where its staves are is measured once from
  // the drawing laid out aside and taken out again (`staffBoxes`).
  import { untrack } from "svelte";
  import { FileMusic } from "@lucide/svelte";
  import { holds } from "../../lib/hold";
  import { foretold, ghostsOf, halfStep, heldBy, measured, scaled, signAt, type Drawn, type Ghost, type Held } from "../../lib/drawn";
  import type { Bar, Op, Preview } from "../../lib/editor";
  import { anchorAt, type PageIndex, type Placed, type Rect as PageRect } from "../../lib/marks";
  import { canvasSize, type Live, type Picked } from "../../lib/pages";
  import { afterFrame } from "../../lib/after.svelte";
  import { paperOf } from "../../lib/piece/papers";
  import { aspectOf, boxesOf, spannedOf, svgBoxes, type Span, type Tone } from "../../lib/piece/stack";
  import { boxesOf as rangeBoxes, cmp, headUnder, joined, rowsOf, spanChosen, spotSpan, staffAt, xOf, type Frac, type Range, type Rect } from "../../lib/select";
  import type { Paper } from "../../lib/viewer";
  import { anyPicture, dropPicture, emptyCanvas, keepBitmap, keepPicture, keptPicture, putPicture } from "../../lib/piece/pictures";
  import { flatPicture } from "../../lib/piece/flatpic";
  import { nameOf } from "../../lib/piece/nearby";
  import { density } from "../../lib/density.svelte";
  import { drawingId, patchOf } from "../../lib/piece/patch";
  import { putIn, type Turn } from "../../lib/piece/putin";
  import { asOutlines, outlinesIn } from "../../lib/piece/glyphs";
  import { cut, standing, stripOf } from "../../lib/piece/strips";
  import { drawBar, prepare } from "../../lib/piece/instant";
  import { foresee } from "../../lib/piece/foresee";
  import type { Ahead } from "../../lib/piece/editsession.svelte";
  import { inParts } from "../../lib/piece/inparts";
  import { AFTER_PRESS, inSlices, pictureMaking, whenQuiet, type Slices } from "../../lib/quiet";
  import MarkArt from "../viewer/MarkArt.svelte";
  import MarkCanvas from "../viewer/MarkCanvas.svelte";

  export type Tap = {
    x: number; y: number; shift: boolean; ctrl: boolean; note: string | null; onHead: boolean; sign: Held | null;
    where: ReturnType<typeof staffAt>; drawn: Drawn;
  };
  /** A note about to be written, shown where it will go, and what is said
   *  of the place: its name and where in the bar. */
  export type Aimed = Ghost & { label: string };
  /** What Edit gives the page: `Sheet`'s props from `selection` to `onturn`. */
  export type SheetEditProps = {
    selection: string[]; range: Range | null; sign: Held | null;
    caret: { row: number; measure: number; at: Frac } | null;
    short: number[]; doubts: number[]; heard?: number | null; writing: boolean;
    ontap: (tap: Tap) => void; onrange: (range: Range, done: boolean) => void;
    /** Where a note would be written at a point, while writing. */
    aim?: (x: number, y: number, drawn: Drawn) => Aimed | null;
    /** A selected note pulled up or down by `steps`: how far it then goes
     *  (to the next drum, on a drum staff), and what that place is called. */
    /** A finger put down where a note may be written: it can be laid ready (`lay`). */
    onwriting?: (tap: Tap) => void;
    pitched?: (id: string, steps: number) => { steps: number; label: string } | null;
    onpitch?: (id: string, steps: number) => void;
    /** A finger swept sideways over a page that cannot move sideways. */
    onturn?: (by: 1 | -1) => void;
  };
  export type PageMarks = { items: Placed[]; hide: Set<string> | null; ghost: Placed[]; live: Live | null; picked: Picked | null; };
  /** Check's colours on the bars, by the page's own (drawn) bars: what is said
   *  of a span of them, and the bar chosen (up to `chosenTo` where several
   *  are selected together).  Laid over a flat picture too. */
  export type PageTones = { look: (b: Span, page: number) => { tone: Tone; noted?: boolean; corrected?: boolean }; chosen: number | null; chosenTo?: number | null;
    /** Of several printed parts, which of them the chosen bars are in. */
    paper?: number };

  let { preview, width, paper, presentation, edit, marks, tones, doubts, heard, onpresented, onputting, ontapbar, ahead = false, soon = false, waiting = false, known = null }: {
    preview: Preview; width: number; paper: Paper; presentation: "dom" | "picture";
    /** Laid out ahead of being used (the desk's page under Play): where its
     *  bars and notes are is measured in idle time, not when Edit is entered. */
    ahead?: boolean;
    /** And it may be wanted in a moment (Play's bar, with Edit on it, is
     *  shown): put in now, a few systems a frame, not once all is quiet. */
    soon?: boolean;
    /** Beside the stand, waiting to be turned to. */
    waiting?: boolean;
    /** What the device calls the drawing given (`KeptStore.idOf`), where it is the one kept: its pictures are held under it. */
    known?: string | null;
    edit: SheetEditProps | null; marks: PageMarks | null; tones: PageTones | null;
    doubts: PageRect[]; heard: PageRect | null;
    onpresented: () => void;
    /** It goes on now: what is written on it is to be known (`Stand.puttingOf`). */
    onputting?: () => void; ontapbar?: (bars: Span, staff: number, extend?: boolean, page?: number) => void;
  } = $props();

  let root: HTMLDivElement | undefined = $state();
  let stack: HTMLDivElement | undefined = $state();
  // Notes an edit writes, drawn over the page until it is drawn again.
  let ghosts = $state.raw<Ghost[]>([]);
  let aimed = $state.raw<Aimed | null>(null);
  const w = $derived(Math.max(0, Math.floor(width)));
  /** The names a drawing's picture may be held under. */
  const called = (text: string): string[] => (known && text === preview.svg ? [nameOf(known, text), text] : [text]);
  // The writing cursor's class is changed only by the editing props, never by
  // their going: the desk's page loses them each time Edit rests, and a cursor
  // is inherited, so the class flipping restyled every element of the drawing
  // on every change of mode (5,552, about 45 ms of each change at x4).  A
  // resting desk is under the stand and is never pointed at.
  let writingLook = $state(false);
  $effect.pre(() => { if (edit) writingLook = edit.writing; });
  const aspect = $derived(aspectOf(preview.svg) ?? 1.414);
  const h = $derived(Math.round(w * aspect));
  const bars = $derived(preview.bars);
  const rows = $derived(rowsOf(preview.bars));
  const through = $derived(preview.through);
  const night = $derived(paper === "night");
  /** Something on the page needs to know where the bars and notes are. */
  const needsPlaces = $derived(!!edit || !!tones || !!ontapbar);

  // ------------------------------------------------------------- drawings

  type Layer = { svg: string;
    /** The page of the part it is a drawing of. */
    page: number;
    /** What it is a drawing of, as it was when it was put on. */
    of: Preview;
    kind: "dom" | "picture"; el: HTMLElement; geo: Drawn | null; at: number; painted: number;
    /** The screen density its picture was painted at. */
    dense?: number;
    /** The width and density of a picture being made for it, while one is. */
    making?: string;
    /** What its glyphs are called in the document (its drawing's name made unique). */
    name?: string;
    /** Its staves in page widths, once asked for (`staffBoxes`). */
    boxes?: { boxes: PageIndex["boxes"]; unit: number };
    /** Its bars' groups by number, found once (`barEl`). */
    bars?: Map<number, Element>;
    /** Its systems still being put in, a few at a time behind Play (`inParts`). */
    building?: Slices | null;
    /** The drawings it was before and, gone back, after this one: each with the way there (`putIn`'s turn), nearest last. */
    back?: Turned[]; on?: Turned[];
    /** How many of the last of `back` are lines drawn ahead of their page (`overLines`). */
    lined?: number;
    /** It is wanted on the screen: put in a few systems a frame, not behind Play in quiet moments. */
    hurried?: boolean;
    /** The page's picture, over it until the last system is in. */
    cover?: HTMLCanvasElement | null;
    /** The paint last begun: one begun earlier that finishes later draws nothing. */
    ticket: number };
  type Turned = { svg: string; geo: Drawn | null; at: number; turn: Turn };
  let layers: Layer[] = [];
  let current: Layer | null = null;
  /** Counts the bars drawn ahead (`drawnAhead`), for what marks notes on the page. */
  let redrawn = $state(0);
  let shown = $state(0);                     // counts the drawings shown, for what reads the one shown
  let base = $state.raw<{ geo: Drawn; at: number } | null>(null);
  /** Where everything is on the page shown, at the size it is shown. */
  const drawn = $derived(base && w ? scaled(base.geo, w / base.at) : null);
  /** What was done to the drawing shown ahead of its being drawn again. */
  let undos: { ops: Op[]; undo: () => void }[] = [];
  /** Drawings put on the page so far, counting a patch (which keeps `current`
   *  the same object): what a foretelling takes back is its own only until
   *  the next (Task 21 review). */
  let presents = 0;
  /** The page has left the screen: nothing finishing late may draw or call out. */
  let gone = false;
  $effect(() => () => {
    gone = true;
    due?.(); due = null;
    dropped?.();
    copying?.();
    clearTimeout(hold);
    cancelAnimationFrame(going);
    going = 0;
    press = null; slide = null;
    // (a canvas taken out keeps its 9 MB until the garbage is next collected, which an idle app does not do)
    for (const l of layers) { if (l.kind === "picture") emptyCanvas(l.el as HTMLCanvasElement); if (l.cover) emptyCanvas(l.cover); }
  });

  // The drawing as a value of its own: a prop is read through the object the
  // drawing holds it in, and every change to that object would wake it.
  const svg = $derived(preview.svg);
  $effect(() => {
    const text = svg, kind = presentation;
    if (!stack || !root) return;
    untrack(() => {
      due?.();
      due = null;
      // The desk's page under Play and Check is put in once nothing is pressed:
      // it follows every turn, and taking the old page out and the first of the
      // new one in was 60-100 ms at x6 in the frame that answered the turn.
      if (kind === "dom" && ahead && !soon && !edit && !needsPlaces && current?.kind === "dom" && current.svg !== text) {
        due = whenQuiet(() => { due = null; present(svg, presentation); }, 300, AFTER_PRESS);
        return;
      }
      present(text, kind);
    });
  });
  /** A drawing waiting for a quiet moment to be put in: calls it off. */
  let due: (() => void) | null = null;
  /** Layers no longer shown, taken out once nothing is pressed (2,500 elements: 34 ms at x6). */
  let dropped: (() => void) | null = null;
  let old: HTMLElement[] = [];
  function letGo(layer: Layer) {
    layer.building?.stop();
    if (layer.cover) { layer.cover.remove(); emptyCanvas(layer.cover); }
    if (layer.kind === "picture") { layer.ticket++; layer.el.remove(); emptyCanvas(layer.el as HTMLCanvasElement); return; }
    layer.el.classList.add("off");
    old.push(layer.el);
    dropped?.();
    dropped = whenQuiet(() => { dropped = null; for (const el of old) el.remove(); old = []; }, 300, AFTER_PRESS);
  }

  function present(text: string, kind: "dom" | "picture") {
    presents += 1;
    altered();
    for (const one of undos.reverse()) one.undo();
    undos = [];
    landed();
    behind = new Set();
    let layer = layers.find((l) => l.svg === text && l.kind === kind);
    // The drawing shown put right in place where only some of its bars differ
    // (`patch.ts`): parsing and styling a whole page was most of a write.
    // (only the same page: the desk's page after a turn is another page, and
    // finding that out by comparing the two took 24-60 ms of the tablet, 2026-12-21)
    const page = preview.page;
    if (!layer && kind === "dom" && current?.kind === "dom" && current.page === page && (turnedTo(current, text) || overLines(current, text))) layer = current;
    if (!layer) {
      let el: HTMLElement, name: string | undefined, parts: ReturnType<typeof inParts> = null, whole = "";
      if (kind === "picture") el = document.createElement("canvas");
      else {
        el = document.createElement("div");
        // Each drawing names its glyphs after itself, and two pages of a
        // version have the same name: made unique, or a head would be drawn
        // from a glyph in a page that is hidden.
        const id = /<svg[^>]*\sid="([^"]+)"/.exec(text)?.[1];
        const plain = text.replace(OWN_STYLE, "");
        const called = id ? plain.replaceAll(id, (name = `${id}-${++made}`)) : plain;
        // (its signs as outlines where they stand: a `<use>` each was most of every frame, `glyphs.ts`)
        const outlines = outlinesIn(called), named = asOutlines(called, (one) => outlines.get(one));
        // Put in a system at a time (`inParts`): resting under Play in slices
        // that give way to a turn; wanted on the screen (Edit opened, its page
        // turned) a few a frame, behind the page's picture where there is one.
        // In one go it was a frame of 280 ms at x6, 900 with Edit opening.
        // (the page being edited, drawn again whole: at once, or what was
        // written would go and come back)
        parts = ahead && !edit && !needsPlaces || current?.kind !== "dom" || current.page !== page ? inParts(named) : null;
        el.innerHTML = parts ? parts.first : named;
        if (parts) whole = named;
        cut(el);                               // (each line of music painted by itself: `strips.ts`)
      }
      el.className = "ink";
      stack!.append(el);
      layer = { svg: text, page, of: preview, kind, el, geo: null, at: 0, painted: 0, ticket: 0, name };
      if (parts) { build(layer, parts.rest, parts.measures, whole); if (!(ahead && !soon && !edit && !needsPlaces)) hurry(layer); }
      if (kind === "dom") performance.mark?.(parts ? "page laid out in parts" : "page laid out whole");
    }
    layer.of = preview;
    const before = current;
    layers = [...layers.filter((l) => l !== layer), layer];
    // the page being edited keeps four for undo; any other page, the one shown
    const keep = edit ? 4 : 1;
    while (layers.length > keep) { letGo(layers.shift()!); }
    // (the page as laid out just before stays where it is and is only not seen: put away, its 4,000 elements were
    // styled anew to be laid over again for the undo that shows it, 33 ms on the owner's tablet, 2026-12-22)
    const last = layers[layers.length - 2], next = edit && last?.kind === "dom" && last.page === page && !last.building && (last === before || last.el.classList.contains("kept")) ? last : null;
    for (const l of layers) { l.el.classList.toggle("off", l !== layer); l.el.classList.toggle("kept", l === next); l.cover?.classList.toggle("off", l !== layer); }
    current = layer;
    ghosts = [];
    // (nothing on a picture is where a laid-out drawing measured it: carried from Task 8)
    if (kind === "picture") { base = null; paint(layer); return; }
    // A drawing new to the page is measured after the frame it is first shown
    // in, not before it: measured here, the page's style and layout were
    // forced in the task that put it in, ahead of its own frame (Task 21).
    // Until then what is laid over it stands where it stood on the drawing
    // before, and anything that reads where things are measures first
    // (`fresh`): a press in between is never placed by the drawing before.
    // (the first drawing the page shows has nothing before it to stand in: measured now, as it was)
    besideSoon();
    if (layer.geo) base = { geo: layer.geo, at: layer.at };
    else if (!needsPlaces) base = null;
    else if (layer.building) base = null;      // (another page: measured when it is whole, `build`)
    else if (base) later(layer);
    else placesNow();
    onputting?.();
    inked();
    shown += 1;
    onpresented();
  }
  /** The systems before a layer's last put in before it, one a step, behind
   *  Play (`inSlices`).  Checked when done: a page with another count of bars
   *  than its drawing is put in again whole. */
  function build(layer: Layer, rest: string[], measures: number, text: string) {
    const began = performance.now();
    const steps = (function* () {
      const last = layer.el.querySelector("g.system"), holder = document.createElement("div");
      for (const piece of rest) {
        if (!last) break;
        holder.innerHTML = `<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink">${piece}</svg>`;
        const nodes = [...holder.firstElementChild!.childNodes], at = standing(last);
        at.before(...(at === last ? nodes : [stripOf(last, nodes)]));
        yield;
      }
      layer.building = null;
      if (!last || layer.el.querySelectorAll('g[class="measure"]').length !== measures) {
        console.warn("The desk's page was put in again whole: its parts did not make the drawing.");
        layer.el.innerHTML = text;
        cut(layer.el);
      }
      if (layer.cover) { layer.cover.remove(); emptyCanvas(layer.cover); }
      layer.cover = null;
      layer.el.classList.remove("under");
      performance.measure?.("page built in parts", { start: began, detail: rest.length + 1 });
      if (gone || current !== layer) return;
      shown += 1;                              // (what reads the page's elements reads them again)
      if (needsPlaces) later(layer);
    })();
    layer.building = inSlices(steps, { quiet: () => (layer.hurried ? -1 : AFTER_PRESS) });
  }
  /** A layer still being put in is wanted on the screen: a few systems a frame
   *  from now on, with the page's picture shown for it meanwhile. */
  function hurry(layer: Layer | null) {
    if (!layer?.building || layer.hurried) return;
    layer.hurried = true;
    const picture = called(layer.svg).map(anyPicture).find((p) => p);
    if (!picture || !stack) return;
    const canvas = document.createElement("canvas");
    void putPicture(canvas, picture, () => layer.cover === canvas);
    canvas.className = "ink";
    stack.append(canvas);
    layer.cover = canvas;
    layer.el.classList.add("under");
  }
  /** A layer whole now, if it is still being put in. */
  function wholeNow(layer: Layer | null) { layer?.building?.finish(); }
  // Shown (the desk in Edit): the drawing that waited for a quiet moment is put
  // in, and one still being put in is hurried.
  $effect.pre(() => {
    if (ahead && !soon && !edit && !needsPlaces) return;
    void shown;
    untrack(() => {
      if (due) { due(); due = null; present(svg, presentation); }
      hurry(current);
    });
  });

  /** The drawing one the layer was before (an undo) or, gone back, was after
   *  (a redo): the same bars put back, with no page read, compared or measured. */
  function turnedTo(layer: Layer, text: string, said = true): boolean {
    for (const [from, to] of [["back", "on"], ["on", "back"]] as const) {
      const path = layer[from] ?? [], k = path.map((t) => t.svg).lastIndexOf(text);
      if (k < 0) continue;
      const began = performance.now();
      altered();
      while (path.length > k) {
        const one = path.pop()!;
        one.turn();
        (layer[to] ??= []).push({ svg: layer.svg, geo: layer.geo, at: layer.at, turn: one.turn });
        layer.svg = one.svg; layer.geo = one.geo; layer.at = one.at;
        layer.lined = from === "back" ? Math.max(0, (layer.lined ?? 0) - 1) : 0;
      }
      layer.boxes = undefined;
      if (said) performance.measure?.("page turned back", { start: began });
      return true;
    }
    return false;
  }

  /** The page put over the lines drawn ahead of it (`lined`): made from the
   *  page as it was before them, so that one step back is that page.  Made
   *  from the line, what an undo shows was two steps back, or, with the page
   *  laid out whole, nowhere: 150 ms on the owner's tablet (2026-12-22). */
  function overLines(layer: Layer, text: string): boolean {
    const under = !preview.lined && layer.lined ? layer.back?.[layer.back.length - layer.lined] : undefined;
    if (!under) return patched(layer, text);
    const line = layer.svg;
    turnedTo(layer, under.svg, false);
    if (patched(layer, text)) return true;
    if (!turnedTo(layer, line, false) || !patched(layer, text)) { turnedTo(layer, under.svg, false); return false; }
    return true;
  }

  /** The drawing a laid-out layer holds made into `text` in place, where
   *  only some of its bars differ (those bars put in), or where the lines
   *  were broken again only from some system on (those systems put in whole
   *  and the bars changed in the others; systems drawn alike but lower or
   *  higher moved as a whole), and any glyph it lacks.  False, and nothing
   *  touched, where that cannot be done for certain. */
  function patched(layer: Layer, text: string): boolean {
    wholeNow(layer);
    const began = performance.now();
    const was = drawingId(layer.svg), name = layer.name;
    const p = was && name ? patchOf(layer.svg, text) : null;
    const turn = p && was && name ? putIn(layer.el, p, was, name) : false;
    if (!p || !turn) return false;
    layer.back = [...(layer.back ?? []), { svg: layer.svg, geo: layer.geo, at: layer.at, turn }].slice(-12);
    layer.on = [];
    layer.lined = preview.lined ? (layer.lined ?? 0) + 1 : 0;
    layer.svg = text;
    layer.geo = null;
    layer.at = 0;
    layer.boxes = undefined;
    // (a patch by bars: how many bars; by systems: the systems put in, those taken out, those moved, and the bars)
    const runs = p.systems ?? [];
    performance.measure?.("page patched", { start: began, detail: p.systems
      ? { systems: runs.reduce((n, r) => n + r.count, 0), out: runs.reduce((n, r) => n + r.to - r.from, 0), moved: (p.moved ?? []).filter((m) => m.by).length, bars: p.bars.length }
      : p.bars.length });
    return true;
  }

  /** Measured after the frame that first shows it, if nothing measured it first. */
  function later(layer: Layer) {
    requestAnimationFrame(() => setTimeout(() => { if (!gone && current === layer && !layer.geo) placesNow(); }, 0));
  }
  /** The drawing shown measured, if it is not yet: before anything reads where things are on it. */
  function fresh() {
    landed();
    if (current?.kind === "dom" && !current.geo && needsPlaces) placesNow();
  }

  /** Where the bars and notes are on a drawing, as it stands: mid-pinch the
   *  page is drawn scaled, so what is measured is scaled back. */
  function measure(layer: Layer) {
    if (layer.geo || layer.kind !== "dom" || !root || !w) return;
    wholeNow(layer);
    const began = performance.now();
    // (Never measure a page the browser does not render: under
    // `content-visibility: hidden` it gives every head a box of nothing at
    // 0,0, and a tap in Edit after a save picked no note, mode-switch.mjs,
    // 2026-12-08.  The desk's page is rendered under Play: see PageStack.)
    const k = root.getBoundingClientRect().width / w || 1;
    layer.geo = scaled(measured(layer.el, bars, through), 1 / k);
    layer.at = w;
    // (`desk`: the desk's page, which mode-switch.mjs wants measured ahead of the first entry into Edit)
    performance.measure?.("page measured", { start: began, detail: { desk: ahead } });
  }

  // A mode that needs the places came after the page was shown (Play into
  // Edit): measured after that frame is painted, so the change itself is not
  // kept waiting for it.
  $effect(() => {
    if (!needsPlaces || base) return;
    let later: ReturnType<typeof setTimeout> | undefined;
    const frame = requestAnimationFrame(() => { later = setTimeout(() => { if (!current?.building) untrack(placesNow); }, 0); });
    return () => { cancelAnimationFrame(frame); clearTimeout(later); };
  });
  // Laid out ahead (the desk's page under Play): measured in idle time too,
  // so that entering Edit finds it measured.  Measured at the first entry,
  // it was most of what made that entry slower than the next (about 40 ms of
  // script at x6 on the PC, `measured`; Task 21).  (While it rested
  // unrendered under `content-visibility: hidden`, measuring it also laid it
  // out; that rule is gone, 2026-12-09: see PageStack.)
  //   The first time, the layout is from nothing, 135-143 ms on the tablet:
  // not before the reader has left the stand alone for 3 s, counted from
  // their last key, touch or wheel (after the desk's own last drawing, it fell
  // on a later turn: the desk does not take a new drawing at every turn).
  // After that it is about 13 ms, done once a new drawing's frame is over.
  let laidOnce = false;
  $effect(() => {
    void shown;
    // (one still being put in: again when it is whole.  Measuring it finished it in one task, 250 ms at x6)
    if (!ahead || needsPlaces || base || !current || current.kind !== "dom" || current.building) return;
    const layer = current;
    const work = () => { if (!gone && current === layer && !layer.geo) { measure(layer); laidOnce = true; } };
    if (typeof requestIdleCallback !== "function") { const t = setTimeout(work, 500); return () => clearTimeout(t); }
    if (laidOnce || soon) {
      let t: ReturnType<typeof setTimeout> | undefined;
      const frame = requestAnimationFrame(() => { t = setTimeout(work, 120); });
      return () => { cancelAnimationFrame(frame); clearTimeout(t); };
    }
    let id = 0, t: ReturnType<typeof setTimeout> | undefined;
    const go = () => { id = requestIdleCallback(work, { timeout: 3000 }); };
    const wait = () => { clearTimeout(t); if (id) { cancelIdleCallback(id); id = 0; } t = setTimeout(go, 3000); };
    const touched = { capture: true, passive: true } as const;
    for (const kind of ["keydown", "pointerdown", "wheel"]) addEventListener(kind, wait, touched);
    wait();
    return () => {
      for (const kind of ["keydown", "pointerdown", "wheel"]) removeEventListener(kind, wait, touched);
      clearTimeout(t); if (id) cancelIdleCallback(id);
    };
  });
  function placesNow() {
    if (!current || current.kind !== "dom") return;
    measure(current);
    if (current.geo && base?.geo !== current.geo) base = { geo: current.geo, at: current.at };
  }

  /** The drawing as one flat picture, at the page's size in device pixels.
   *  Drawn again only when the width is set anew (a zoom settled) or the
   *  screen's density changes (the window moved to a screen of another
   *  scaling: the width in CSS px stays, and the old picture was stretched). */
  const inked = () => root?.removeAttribute("data-bare");
  function paint(layer: Layer) {
    const target = w, dense = density.now, canvas = layer.el as HTMLCanvasElement, page = preview.page;
    if (!target || (layer.painted === target && layer.dense === dense)) { if (layer.painted) { shown += 1; onpresented(); } return; }
    const size = canvasSize(target, Math.round(target * aspect), dense);
    const had = called(layer.svg).map((name) => keptPicture(name, size.width, size.height)).find((p) => p);
    if (had) {
      ++layer.ticket;
      layer.making = undefined;
      const began = performance.now();
      const mine = layer.ticket;
      onputting?.();
      void putPicture(canvas, had, () => !gone && mine === layer.ticket).then(inked);
      performance.measure?.("picture kept", { start: began });
      layer.painted = target;
      layer.dense = dense;
      shown += 1;
      onpresented();
      return;
    }
    const ticket = ++layer.ticket;
    layer.making = `${target}@${dense}`;
    // (work behind Play waits for it: `quiet.ts`)
    const madeNow = pictureMaking();
    const began = performance.now();
    const stale = () => gone || current !== layer || ticket !== layer.ticket || target !== w || dense !== density.now;
    // Drawn in the worker (`flatpic.ts`): the main thread only puts the bitmap
    // on the canvas.  Made the old way below where the worker cannot draw it.
    const aside = flatPicture(layer.svg, size.width, size.height);
    if (!aside) theOldWay();
    else aside.then((bitmap) => {
      if (!bitmap) { theOldWay(); return; }
      if (ticket === layer.ticket) layer.making = undefined;
      // (kept even when no longer wanted here: the same page at this size may be asked for again)
      if (gone) dropPicture(bitmap); else keepBitmap(called(layer.svg)[0], size.width, size.height, bitmap);
      madeNow();
      if (stale()) return;
      const drawing = performance.now();
      onputting?.();
      void putPicture(canvas, bitmap, () => !gone && ticket === layer.ticket).then(inked);
      performance.measure?.("picture painted", { start: drawing });
      performance.measure?.("picture made", { start: began, detail: { page, width: target, aside: true } });
      layer.painted = target;
      layer.dense = dense;
      shown += 1;
      onpresented();
    });
    function theOldWay() {
    const sized = layer.svg.replace(/<svg\b([^>]*)>/, (_, attrs: string) =>
      `<svg${attrs.replace(/\s(width|height)="[^"]*"/g, "")} width="${size.width}" height="${size.height}">`);
    const url = URL.createObjectURL(new Blob([sized], { type: "image/svg+xml" }));
    const image = new Image();
    image.decoding = "async";
    image.src = url;
    image.decode().then(async () => {
      if (gone) return;
      const made = document.createElement("canvas");
      made.width = size.width; made.height = size.height;
      made.getContext("2d")?.drawImage(image, 0, 0, size.width, size.height);
      const bitmap = await keepPicture(layer.svg, size.width, size.height, made);
      // (two zooms settled quickly: the first size's picture can come back last)
      if (ticket === layer.ticket) layer.making = undefined;
      if (stale()) return;
      const drawing = performance.now();
      onputting?.();
      if (bitmap) void putPicture(canvas, bitmap, () => !gone && ticket === layer.ticket).then(inked);
      else { inked(); canvas.width = size.width; canvas.height = size.height; canvas.getContext("2d")?.drawImage(made, 0, 0); }
      emptyCanvas(made);
      performance.measure?.("picture painted", { start: drawing });
      // (which page and width: a trace names the page each picture was for)
      performance.measure?.("picture made", { start: began, detail: { page, width: target } });
      layer.painted = target;
      layer.dense = dense;
      shown += 1;
      onpresented();
    }, (error) => {
      if (ticket === layer.ticket) layer.making = undefined;
      if (!gone) console.warn("The page could not be drawn as a picture:", error);
    }).finally(() => { madeNow(); URL.revokeObjectURL(url); });
    }
  }
  // Painted again for a new width or density, and painted at all once there
  // is a width: a picture put on the page while its width was still 0 (the
  // stand not yet measured) was never painted, and the page stayed blank
  // (2026-12-07, an intermittent blank page on opening; NOTES.md).  One being
  // made for this width and density already is not begun again.
  $effect(() => {
    const now = w, dense = density.now;
    untrack(() => {
      const layer = current;
      if (layer?.kind !== "picture" || !now || (layer.painted === now && layer.dense === dense) || layer.making === `${now}@${dense}`) return;
      paint(layer);
    });
  });

  $effect(() => {
    void shown; void redrawn;
    const ids = edit?.selection ?? [], el = current?.kind === "dom" ? current.el : null;
    if (!el) return;
    // (still being put in: marked once it is whole, which `shown` says)
    if (current?.building) return;
    const now = ids.map((id) => el.querySelector(`#${CSS.escape(id)}`)).filter((n) => !!n);
    for (const n of el.querySelectorAll(".sel")) if (!now.includes(n)) n.classList.remove("sel");
    for (const n of now) n.classList.add("sel");
    marked = now;
  });

  // ------------------------------------------------------------- overlays

  const boxes = $derived(drawn && edit?.range ? rangeBoxes(drawn, bars, edit.range) : []);
  const caretAt = $derived.by((): Rect | null => {
    const caret = edit?.caret;
    if (!drawn || !caret) return null;
    const s = drawn.staves.find((one) => one.row === caret.row && one.measure === caret.measure);
    if (!s) return null;
    const x = xOf(drawn, bars, s, caret.at);
    return { x, y: s.ys[0] - 1.5 * drawn.space, w: 0, h: s.ys[s.ys.length - 1] - s.ys[0] + 3 * drawn.space };
  });
  function barBoxes(list: number[]): Rect[] {
    if (!drawn) return [];
    const out: Rect[] = [];
    for (const measure of new Set(list)) {
      const all = drawn.staves.filter((s) => s.measure <= measure && measure < s.upTo);
      if (!all.length) continue;
      const top = Math.min(...all.map((s) => s.ys[0])) - 1.2 * drawn.space, bottom = Math.max(...all.map((s) => s.ys[s.ys.length - 1])) + 1.2 * drawn.space;
      out.push({ x: all[0].left, y: top, w: all[0].right - all[0].left, h: bottom - top });
    }
    return out;
  }
  const shortBoxes = $derived(edit ? barBoxes(edit.short) : []);
  const doubtBoxes = $derived(edit ? barBoxes(edit.doubts) : []);
  const heardBoxes = $derived(edit && edit.heard != null ? barBoxes([edit.heard]) : []);
  const signBox = $derived.by(() => {
    const sign = edit?.sign;
    if (!drawn || !sign) return null;
    return drawn.signs.find((s) => s.measure === sign.measure && same(heldBy(drawn!.signs, s, bars), sign))?.rect ?? null;
  });
  function same(a: Held | null, b: Held): boolean {
    return !!a && a.what === b.what && a.p === b.p && (a.what === "sign" ? a.sign.i : a.said.i) === (b.what === "sign" ? b.sign.i : b.said.i);
  }
  const rests = $derived(new Set(bars.flatMap((b) => b.events.filter((e) => e.rest).map((e) => e.id))));

  /** The page's bars as the server's index has them, at the size shown: off
   *  the page laid out, or on a flat picture worked out from the drawing's
   *  text (`svgBoxes`), with nothing laid out for it. */
  const pictureBoxes = $derived(presentation === "picture" && (tones || ontapbar) ? svgBoxes(svg, preview.page) : null);
  const index = $derived(drawn && w ? { pages: preview.pages, width: w, height: h, unit: (drawn.space * 4) / w,
    boxes: boxesOf(drawn, preview.page, w), numbers: [] as string[] }
    : pictureBoxes && w ? { pages: preview.pages, width: w, height: h, unit: pictureBoxes.unit, boxes: pictureBoxes.boxes, numbers: [] as string[] } : null);
  // (kept for the boxes, worked out ahead for Check's pages: `spannedOf`)
  const spanned = $derived(index && (tones || ontapbar) ? spannedOf(index.boxes, through, index.unit) : null);
  const spans = $derived(spanned?.spans ?? []);
  const toned = $derived(tones && index && spanned ? spans.map((span, k) => {
    const r = spanned.rects[k];
    if (!r) return null;
    return { span, ...tones.look(span, preview.page), on: (tones.paper ?? 0) === paperOf(preview, preview.page) && spanChosen(span.first, span.last, tones.chosen, tones.chosenTo),
      x: r.x0, y: r.y0 - index.unit * 0.45, w: r.x1 - r.x0, h: r.y1 - r.y0 + index.unit * 0.9 };
  }).filter((t) => t !== null) : []);

  const K = 1000;
  /** The markings as a picture: on a page shown as a picture, drawn on
   *  or not (`lib/markcanvas.ts`); laid out sharp, as SVG. */
  const markPicture = $derived(!!marks && presentation === "picture" && marks.items.length > 0);
  const handle = $derived(w > 0 ? (11 / w) * K : 10);

  /** The bar (its span, and the staff) under a point of the screen. */
  function barUnder(x: number, y: number): { span: Span; staff: number } | null {
    if (!index || !root) return null;
    const r = root.getBoundingClientRect();
    const at = anchorAt({ surface: "score", version: "", index, maps: {} }, preview.page, (x - r.left) / r.width, (y - r.top) / r.width);
    if (at?.surface !== "score") return null;
    return { span: spans.find((s) => s.first <= at.measure && at.measure <= s.last) ?? { first: at.measure, last: at.measure }, staff: at.staff };
  }
  function tapBar(e: MouseEvent) {
    if (edit || !ontapbar) return;
    const b = barUnder(e.clientX, e.clientY);
    if (b) ontapbar(b.span, b.staff, e.shiftKey, preview.page);
  }
  // A bar held reaches the selection up to it (`lib/hold.ts`), as Shift and a click does.
  $effect(() => {
    if (edit || !ontapbar || !root) return;
    const tap = ontapbar;
    return holds(root, (x, y) => { const b = barUnder(x, y); if (b) tap(b.span, b.staff, true, preview.page); });
  });

  // ------------------------------------------------------------- pointers
  //
  // The box the page scrolls in (`PageStack`) hands its pointers here, so a
  // drag may begin beside the page and overshoot it, as in the editor.

  type Press = { id: number; x: number; y: number; kind: string; from: Range | null; moved: boolean; ranging: boolean; handle: boolean; shift: boolean; ctrl: boolean;
    /** Held still while writing: the note follows the finger up and down, and is written where it is let go. */
    aiming?: boolean;
    /** A selected note held: pulled up or down to another place. */
    pull?: { id: string; el: SVGGElement | null; y0: number; x0: number; yh: number; steps: number; half: number } };
  let press: Press | null = null;
  let hold: ReturnType<typeof setTimeout> | undefined;
  let slide: { x: number; y: number } | null = null;

  const scroller = (): HTMLElement | null => root?.closest<HTMLElement>("[data-scroll-box]") ?? null;
  const capture = (id: number) => { try { (scroller() ?? root)?.setPointerCapture(id); } catch { /* the pointer is gone */ } };
  const inPage = (e: { clientX: number; clientY: number }) => { const r = root!.getBoundingClientRect(); return { x: e.clientX - r.left, y: e.clientY - r.top }; };
  const reach = (kind: string) => (kind === "mouse" ? 6 : 18);
  /** How far round a head a tap still takes it: a finger is wider than a mouse. */
  const around = (kind: string) => (kind === "mouse" ? Math.max(3, (drawn?.space ?? 10) * 0.3) : Math.max(14, (drawn?.space ?? 10) * 1.2));

  function spanAt(x: number, y: number): Range | null {
    if (!drawn) return null;
    const where = staffAt(drawn, bars, rows, x, y, 40) ?? nearestStaff(x, y);
    return where ? spotSpan(drawn, bars, rows, where.box, x) : null;
  }
  /** Beside the staves: the one that is nearest, so a drag may overshoot. */
  function nearestStaff(x: number, y: number) {
    if (!drawn) return null;
    let best = null as null | (typeof drawn.staves)[number], gap = Infinity;
    for (const s of drawn.staves) {
      const dx = Math.max(s.left - x, 0, x - s.right), dy = Math.max(s.ys[0] - y, 0, y - s.ys[s.ys.length - 1]);
      const d = dx + 3 * dy;
      if (d < gap) { gap = d; best = s; }
    }
    return best ? { box: best } : null;
  }

  /** Half a staff space in the drawing's own units, for a head being pulled. */
  function unitHalf(el: Element | null): number {
    const own = el && halfStep(el);
    if (own) return own;
    const inner = current?.el.querySelector("svg svg")?.getAttribute("viewBox")?.split(/[ ,]+/).map(Number);
    return ((drawn?.space ?? 10) / 2) * (inner?.[2] && w ? inner[2] / w : 1);
  }

  export function down(e: PointerEvent) {
    if (!edit || !root) return;
    fresh();
    if (!drawn) placesNow();
    if (!drawn || (e.pointerType === "mouse" && e.button !== 0)) return;
    if (press) { clearTimeout(hold); if (e.pointerId !== press.id) press = null; return; }
    const { selection, range, writing, aim, pitched, onrange } = edit;
    const { x, y } = inPage(e);
    const end = (e.target as Element).closest<SVGElement>("[data-end]")?.dataset.end;
    press = { id: e.pointerId, x: e.clientX, y: e.clientY, kind: e.pointerType, from: end ? null : spanAt(x, y), moved: false, ranging: false, handle: !!end, shift: e.shiftKey, ctrl: e.ctrlKey || e.metaKey };
    const held = end ? null : headUnder(drawn, x, y, around(e.pointerType), (id) => !selection.includes(id));
    if (held && pitched && !e.shiftKey && !e.ctrlKey && !rests.has(held)) {
      // A selected note: up or down it goes with the pointer.
      const r = drawn.heads.get(held)!, el = current?.el.querySelector<SVGGElement>(`#${CSS.escape(held)}`) ?? null;
      press.pull = { id: held, el, y0: y, x0: r.x + r.w / 2, yh: r.y + r.h / 2, steps: 0, half: unitHalf(el) };
      capture(e.pointerId);
      return;
    }
    if (writing && aim) aimed = aim(x, y, drawn);
    if (writing && e.pointerType === "touch") {
      // Held still, the finger moves the note up and down; moved at once, it scrolls.
      if (!e.shiftKey && !e.ctrlKey && edit.onwriting && !headUnder(drawn, x, y, 0, (id) => rests.has(id))) edit.onwriting({ x, y, shift: false, ctrl: false, note: null, onHead: false, sign: null, where: staffAt(drawn, bars, rows, x, y), drawn });
      hold = setTimeout(() => { if (press && !press.moved) { press.aiming = true; unlay(); capture(press.id); navigator.vibrate?.(12); } }, 380);
      return;
    }
    if (end && range) {
      // The other end stays where it is.
      press.from = end === "start" ? { ...range, measure: range.last, at: lastPlace(range), top: range.bottom } : { ...range, last: range.measure, end: firstEnd(range), bottom: range.top };
      press.ranging = true;
      capture(e.pointerId);
      e.preventDefault();
    } else if (e.pointerType === "touch") hold = setTimeout(() => { if (press && !press.moved && press.from) { press.ranging = true; capture(press.id); navigator.vibrate?.(12); onrange(press.from, false); } }, 380);
  }
  /** The last note's own beginning, and the first one's own end. */
  function lastPlace(r: Range): Frac {
    const row = rows[r.bottom], bar = bars.find((b) => b.p === row.p && b.measure === r.last);
    const all = (bar?.events ?? []).filter((e) => e.staff === row.staff && !e.grace).map((e) => spotOf(e.onset)).filter((at) => !r.end || cmp(at, r.end) < 0).sort(cmp);
    const at = all[all.length - 1] ?? [0, 1];
    return r.measure === r.last && cmp(at, r.at) < 0 ? r.at : at;
  }
  function firstEnd(r: Range): Frac | null {
    const row = rows[r.top], bar = bars.find((b) => b.p === row.p && b.measure === r.measure);
    const next = (bar?.events ?? []).filter((e) => e.staff === row.staff && !e.grace).map((e) => spotOf(e.onset)).filter((at) => cmp(at, r.at) > 0).sort(cmp)[0];
    return next ?? null;
  }
  const spotOf = (text: string): Frac => { const [n, d = "1"] = text.split("/"); return [Number(n), Number(d)]; };

  export function move(e: PointerEvent) {
    if (!edit || !root) return;
    const { writing, aim, pitched } = edit;
    if (!press) {
      if (writing && aim && e.pointerType !== "touch") { fresh(); if (drawn) { const { x, y } = inPage(e); aimed = aim(x, y, drawn); } }
      return;
    }
    if (e.pointerId !== press.id) return;
    const far = Math.hypot(e.clientX - press.x, e.clientY - press.y);
    if (press.pull && drawn) {
      // The head follows the pointer from place to place, every move, in the
      // drawing's own units, and stands where it will be written.
      const pull = press.pull, half = drawn.space / 2, { y } = inPage(e);
      if (far > 3) press.moved = true;
      const raw = Math.round((pull.y0 - y) / half), got = raw ? pitched!(pull.id, raw) : { steps: 0, label: "" };
      if (!got) return;
      if (got.steps !== pull.steps) {
        pull.steps = got.steps;
        if (got.steps) pull.el?.setAttribute("transform", `translate(0 ${-got.steps * pull.half})`); else pull.el?.removeAttribute("transform");
      }
      aimed = got.steps ? { x: pull.x0, y: pull.yh - got.steps * half, filled: true, rest: false, head: "none", space: drawn.space, label: got.label } : null;
      return;
    }
    if (press.aiming && drawn && aim) {
      const r = root.getBoundingClientRect();
      aimed = aim(press.x - r.left, e.clientY - r.top, drawn);
      return;
    }
    if (writing && press.kind === "touch" && far > 9) { aimed = null; clearTimeout(hold); }
    if (!press.moved && far > (press.kind === "mouse" ? 5 : 9)) {
      press.moved = true;
      clearTimeout(hold);
      if (press.kind !== "touch" && press.from) { press.ranging = true; capture(e.pointerId); }
    }
    if (press.ranging) { slide = { x: e.clientX, y: e.clientY }; reachTo(false); follow(); }
  }
  function reachTo(done: boolean) {
    if (!edit || !press?.from || !slide) return;
    const { x, y } = inPage({ clientX: slide.x, clientY: slide.y });
    const to = spanAt(x, y);
    edit.onrange(to ? joined(press.from, to) : press.from, done);
  }
  // Near the top or the bottom of the box the page goes along under the drag.
  let going = 0;
  function follow() {
    if (going) return;
    const step = () => {
      going = 0;
      const box = scroller();
      if (gone) return;
      if (!press?.ranging || !slide || !box) return;
      const r = box.getBoundingClientRect(), edge = 46;
      const by = slide.y < r.top + edge ? slide.y - r.top - edge : slide.y > r.bottom - edge ? slide.y - r.bottom + edge : 0;
      const sideways = box.scrollWidth > box.clientWidth + 2;
      const across = sideways ? (slide.x < r.left + edge ? slide.x - r.left - edge : slide.x > r.right - edge ? slide.x - r.right + edge : 0) : 0;
      if (!by && !across) return;
      box.scrollTop += by / 4; box.scrollLeft += across / 4;
      reachTo(false);
      going = requestAnimationFrame(step);
    };
    going = requestAnimationFrame(step);
  }
  export function up(e: PointerEvent) {
    if (!edit || !press || e.pointerId !== press.id) return;
    const { writing, ontap, onrange, onpitch } = edit;
    clearTimeout(hold);
    const was = press;
    if (was.pull) {
      press = null; aimed = null;
      const { el, steps, id } = was.pull;
      if (steps) {
        // (stands moved until the page is drawn again)
        if (el) undos.push({ ops: [], undo: () => el.removeAttribute("transform") });
        onpitch?.(id, steps);
        return;
      }
      el?.removeAttribute("transform");
      if (was.moved) return;
    }
    if (was.aiming && drawn) {
      // Written where the finger was let go: at the time it was put down on.
      press = null; aimed = null;
      const r = root!.getBoundingClientRect(), x = was.x - r.left, y = e.clientY - r.top;
      ontap({ x, y, shift: false, ctrl: false, note: null, onHead: false, sign: null, where: staffAt(drawn, bars, rows, x, y), drawn });
      return;
    }
    // (the shadow of the note goes a frame after the note is there, where it stood: a shadow gone is work for the press's frame)
    if (writing) { if (!was.moved) afterFrame(() => { if (!press) aimed = null; }); else aimed = null; }
    const pulled = was.ranging && !!slide;
    if (pulled) reachTo(true); else if (was.ranging && !was.handle && was.from) onrange(was.from, true);
    press = null; slide = null;
    if (pulled || was.moved || (was.ranging && !was.handle) || !drawn) return;
    const { x, y } = inPage(e);
    // On a head, hollow or not, the head is meant; near one, it is meant
    // unless a sign is nearer still; a whole-bar rest is meant where it is drawn.
    // (looked for when it is asked for: a note written has no use for it, and
    // it was 5 ms of the owner's tablet, 2026-12-22)
    const at = drawn;
    let looked: { note: string | null; sign: Tap["sign"] } | null = null;
    const look = () => looked ??= (() => {
      const on = headUnder(at, x, y, was.kind === "mouse" ? 1 : 3);
      const under = on ? null : drawnAt(e.clientX, e.clientY);
      const target = under?.closest("g.rest, g.mRest") ?? null;
      // A syllable is its note's: its words are changed at the note.
      const sung = target ? null : under?.closest("g.verse")?.closest("g.note, g.chord");
      const lyric = sung ? [sung, ...sung.querySelectorAll("g.note")].find((n) => at.heads.has(n.id))?.id ?? null : null;
      const direct = on ?? (target && at.heads.has(target.id) ? target.id : null) ?? lyric;
      const near = reach(was.kind);
      const found = direct ? null : signAt(at, x, y, near / 2);
      return { note: direct ?? (found ? null : headUnder(at, x, y, around(was.kind))), sign: found ? heldBy(at.signs, found, bars) : null };
    })();
    // While writing only a tap on a note's own head takes it; beside it, a
    // note is written (a drum a space above a drum is a chord).
    const onHead = !!headUnder(at, x, y, 0, (id) => rests.has(id));
    ontap({ x, y, shift: was.shift, ctrl: was.ctrl, get note() { return look().note; }, onHead, get sign() { return look().sign; }, where: staffAt(at, bars, rows, x, y), drawn: at });
  }
  /** What of the music is drawn at a point of the window: looked for only when
   *  asked, under the pane that keeps the browser from doing it (the style). */
  function drawnAt(x: number, y: number): Element | null {
    if (current?.kind !== "dom" || !document.elementsFromPoint) return null;
    return document.elementsFromPoint(x, y).find((el) => el instanceof SVGElement && el.localName !== "svg" && current!.el.contains(el)) ?? null;
  }
  export function cancel(e: PointerEvent) {
    if (!press || e.pointerId !== press.id) return;
    clearTimeout(hold);
    // (a browser that takes the finger back for itself mid-pull: the note goes back)
    press.pull?.el?.removeAttribute("transform");
    aimed = null;
    if (press.ranging && slide) reachTo(true);
    press = null; slide = null;
  }
  export function leave() { if (!press) aimed = null; }

  /** A press that selects, aims or pulls: the box must not scroll or turn under it. */
  export function busy(): boolean { return !!press && (press.ranging || !!press.aiming || !!press.pull); }
  /** As `busy`, and a pen on the glass, which never scrolls. */
  export function holding(): boolean { return !!press && (busy() || press.kind === "pen"); }
  /** Two fingers came down: whatever one was doing is let go. */
  export function drop() { clearTimeout(hold); press?.pull?.el?.removeAttribute("transform"); press = null; aimed = null; }

  /** Where the bars and notes are on the page shown, measured now if they
   *  were not yet; null for a page drawn as a flat picture. */
  export function geometry(): Drawn | null {
    fresh();
    if (!drawn) placesNow();
    return drawn;
  }

  /** The staves of the page shown as the server's page index has them (page,
   *  bar as drawn, staff, left, right, top, bottom, in page widths) and a
   *  staff's height: what Play places markings, doubts and the bar heard by.
   *  Only the staff lines are measured, once a drawing.  A page drawn as a
   *  flat picture has them read off its drawing's text (`svgBoxes`, as the
   *  server's page index and Check read them): laid out aside, as it was, it
   *  was a whole page's layout, 126-144 ms on the tablet a quarter of a second
   *  after every turn ("staff boxes aside", 2026-12-08).  Compared on ten
   *  pages of the stress part: the same boxes, within 0.0006 page widths, a
   *  one-line staff given the five lines' height round its line, which places
   *  a marking where the line alone did (`marks.band`). */
  /** What the drawing on the screen is of: the page before, for as long as the new one is not put on. */
  export function onScreen(): Preview | null { return current ? (current.svg === preview.svg ? preview : current.of) : null; }

  // `of`: the drawing they are asked of.  The one on the screen may still be the one before (an edit just made):
  // taken for the new one's, every bar after one put in stood a bar off.
  export function staffBoxes(of?: string): { boxes: PageIndex["boxes"]; unit: number } | null {
    const layer = current;
    if (!layer || !root || !stack || !w || (of !== undefined && layer.svg !== of)) return null;
    if (layer.kind === "dom") wholeNow(layer);
    if (!layer.boxes && layer.kind === "picture") {
      const began = performance.now(), read = svgBoxes(layer.svg, preview.page);
      performance.measure?.("staff boxes read", { start: began });
      if (read?.boxes.length) layer.boxes = read;
    }
    if (!layer.boxes) {
      let geo = layer.kind === "dom" ? layer.geo : null, at = layer.at;
      if (!geo) {
        const k = root.getBoundingClientRect().width / w || 1;
        // A picture's drawing is laid out aside, unseen, measured and taken out.
        const began = performance.now(), el = layer.kind === "dom" ? layer.el : aside(layer.svg);
        const its = layer.svg === preview.svg ? preview : layer.of;
        try { geo = scaled(measured(el, its.bars, its.through, "staves"), 1 / k); }
        finally { if (el !== layer.el) { el.remove(); performance.measure?.("staff boxes aside", { start: began }); } }
        at = w;
      }
      if (!geo.staves.length) return null;
      layer.boxes = { boxes: boxesOf(geo, preview.page, at), unit: (geo.space * 4) / at };
    }
    return layer.boxes;
  }

  /** A drawing laid out where it is not seen, to be measured. */
  function aside(text: string): HTMLElement {
    const el = document.createElement("div");
    el.className = "ink aside";
    el.innerHTML = text.replace(OWN_STYLE, "");
    stack!.append(el);
    return el;
  }

  // Edit gone: the drawings kept for undo go too, all but the one shown,
  // once the change of mode is on the screen (carried from Task 8).
  $effect(() => {
    if (edit) return;
    const later = setTimeout(() => untrack(() => {
      for (const l of layers) if (l !== current) l.el.remove();
      layers = layers.filter((l) => l === current);
    }), 1500);
    return () => clearTimeout(later);
  });

  /** A bar's group on a page laid out: looked for once, as one search of the page was 0.5 ms of a press. */
  function barEl(layer: Layer, measure: number): Element | null {
    const had = layer.bars?.get(measure);
    if (had && layer.el.contains(had)) return had;
    layer.bars = new Map([...layer.el.querySelectorAll("g.measure")].map((el) => [Number(/^m-0-(\d+)$/.exec(el.id)?.[1] ?? NaN), el]));
    return layer.bars.get(measure) ?? null;
  }
  // The bars the next press will most likely change read off the page after
  // the frame that shows what is selected, or where the next note goes.
  $effect(() => {
    void shown; void redrawn;
    const ids = edit?.selection, caret = edit?.caret, list = bars;
    if (!ids || presentation !== "dom") return;
    const want = new Set(ids.slice(0, 40).map((id) => /^n-(\d+-\d+)-/.exec(id)?.[1]));
    if (caret && rows[caret.row]) want.add(`${rows[caret.row].p}-${caret.measure}`);
    const soon = list.filter((b) => want.has(`${b.p}-${b.measure}`)).slice(0, 4);
    if (!soon.length) return;
    return afterFrame(() => untrack(() => {
      const layer = current;
      if (gone || layer?.kind !== "dom" || layer.building || behind.size) return;
      for (const b of soon) { const el = barEl(layer, b.measure), row = rows.findIndex((r) => r.p === b.p); if (el && row >= 0) prepare(el, b, row); }
    }));
  });

  // The first press after the app is started was 25-85 ms on the owner's
  // tablet where the next were 6: its code had never been run.  It is run
  // once in a quiet moment of Edit: a note's bar drawn a step higher and put
  // back in the same task, so that nothing of it is ever on the screen.
  $effect(() => {
    void shown;
    if (rehearsed.done || !edit || presentation !== "dom") return;
    return whenQuiet(() => untrack(() => {
      const layer = current;
      if (rehearsed.done || layer?.kind !== "dom" || layer.building || !layer.name || undos.length || behind.size) return;
      for (const b of bars) {
        const note = b.events.find((e) => !e.rest && !e.grace), row = rows.findIndex((r) => r.p === b.p), el = note && barEl(layer, b.measure);
        const now = el && row >= 0 ? foresee(b, { op: "move", part: b.part, measure: b.measure, notes: [note!.i], steps: 1 }) : null;
        if (!now) continue;
        rehearsed.done = true;
        for (let k = 0; k < 3; k++) {
          const drawn = drawBar(el!, b, now, row, layer.name, { others: bars.filter((o) => o.measure === b.measure && o !== b) });
          drawn?.undo(); drawn?.again(); drawn?.undo();
        }
        return;
      }
    }), 600, 600);
  });

  // A press's own frame has room for the drawing of its bar and for little
  // else (22 ms on the owner's tablet in battery saver, 2026-12-22): what is
  // only worked out from it (the places, the overlays, the marks gone over)
  // waits in `pending` until `landed`, or until something asks where things are.
  let pending: (() => void)[] = [];
  /** The press drawn by `sketch`, `takeBack`, `turnTo` or `mark` is on the screen: what follows from it. */
  export function landed(): void { for (const one of pending.splice(0)) one(); }
  /** The bars a press makes drawn into the page at once, with these notes in
   *  the selection's colour; false, and nothing touched, where one cannot be. */
  export function sketch(ops: Op[], ahead: Ahead[], chosen: string[]): boolean {
    if (shownLaid(ops, ahead, chosen)) return true;
    if (!drawnAhead(ops, ahead)) return false;
    mark(chosen);
    return true;
  }
  /** What is in the selection's colour now. */
  let marked: Element[] = [];
  /** These notes in the selection's colour, ahead of the selection itself. */
  export function mark(chosen: string[]): boolean {
    const el = current?.kind === "dom" && !current.building ? current.el : null;
    if (!el) return false;
    for (const n of marked) n.classList.remove("sel");
    marked = chosen.map((id) => {
      const [, , m] = id.split("-");                 // (looked for in its bar, not in the whole page)
      return barEl(current!, Number(m))?.querySelector(`[id="${id}"]`);
    }).filter((n) => !!n);
    for (const n of marked) n.classList.add("sel");
    return true;
  }
  /** The page of an undo or a redo put back, where the page shown was made from it or it from this one. */
  export function turnTo(p: Preview): boolean {
    const layer = current;
    if (layer?.kind !== "dom" || layer.building || layer.page !== p.page || layer.svg !== svg || undos.length || ghosts.length) return false;
    const began = performance.now(), said = () => performance.measure?.("page shown from its copy", { start: began });
    const copy = copies.find((c) => c.svg === p.svg && c.whole);
    if (near?.layer.svg === p.svg && near.whole) {
      // (the page as laid out before or after this one: `present` then makes it the one shown)
      const back = play(near.moves);
      near = null;
      pending.push(back);
      said();
      return true;
    }
    if (!copy) return turnedTo(layer, p.svg);
    // Its lines of music are on the page already, unseen: shown for those
    // there are, which is all the press's frame does.  The lines themselves
    // change places after it (`landed`), and the copies go a frame later.
    copies = copies.filter((c) => c !== copy);
    const back = play(copy.moves);
    copy.moves = [];
    pending.push(() => {
      back();
      for (const one of copy.out) one.style.willChange = "";
      if (!gone) turnedTo(layer, p.svg);
      afterFrame(() => copy.el.remove());
    });
    said();
    return true;
  }

  // What an undo or a redo shows is a line of music or more: 500 drawn things
  // each, 20-35 ms of a frame to put back into the page on the owner's tablet
  // in battery saver.  So a copy of the lines the next one would show is laid
  // over the page beforehand, in a quiet moment and unseen (`opacity: 0`),
  // where all it takes to be seen is that one number.
  // The number itself stands ready as an animation at its beginning: only
  // started, the compositor shows it with no style, paint or layers worked out
  // on this thread (5 to 14 ms of an undo's frame, 2026-12-22), as a turn's is
  // (`PageStack.prepareTurns`).
  type Copy = { svg: string; el: HTMLElement; out: SVGElement[]; whole: boolean; moves: Seen[] };
  type Seen = { el: HTMLElement | SVGElement; to: 0 | 1; move: Animation | null };
  const STEP_MS = 1000;
  /** `el` to be shown or not at once, made ready. */
  function seen(el: HTMLElement | SVGElement, to: 0 | 1): Seen {
    if (typeof el.animate !== "function") return { el, to, move: null };
    const move = el.animate([{ opacity: 1 - to, offset: 0 }, { opacity: to, offset: 0.0001 }, { opacity: to, offset: 1 }], { duration: STEP_MS, fill: "both" });
    move.pause();
    return { el, to, move };
  }
  /** Shown now; what is returned lets go of it, for what then stands on the page to say. */
  function play(moves: Seen[]): () => void {
    for (const { el, to, move } of moves) if (move) { move.currentTime = STEP_MS / 2; move.play(); } else el.style.opacity = String(to);
    return () => { for (const { el, move } of moves) if (move) move.cancel(); else el.style.opacity = ""; };
  }
  let copies: Copy[] = [];
  /** The page laid out before this one or, gone back, after it, where a press had the whole page laid out: on the page too, unseen. */
  let near: { layer: Layer; whole: boolean; moves: Seen[] } | null = null;
  let copying: (() => void) | null = null;
  function noCopies(which: (c: Copy) => boolean) {
    copying?.(); copying = null;
    for (const c of copies.filter(which)) { for (const m of c.moves) m.move?.cancel(); c.el.remove(); for (const one of c.out) one.style.willChange = ""; }
    copies = copies.filter((c) => !which(c));
  }
  function besideSoon() {
    noCopies(() => true);
    if (near) for (const m of near.moves) m.move?.cancel();
    near = null;
    // (the one shown is no longer beside any other)
    for (const l of layers) { l.el.classList.remove("near"); l.el.style.willChange = ""; }
    if (!edit || current?.kind !== "dom") return;
    const steps = (function* () {
      const layer = current!;
      for (const list of [layer.back, layer.on]) {
        const one = list?.[list.length - 1];
        if (!one || layer.building || undos.length) continue;
        const { out, copies: made } = one.turn.beside();
        if (!made.length) continue;
        const el = document.createElement("div");
        el.className = "ink copy";
        el.setAttribute("aria-hidden", "true");
        const copy: Copy = { svg: one.svg, el, out: out as SVGElement[], whole: false, moves: [] };
        copies.push(copy);
        stack!.append(el);
        for (const make of made) {
          const line = make();
          for (const n of [line, ...line.querySelectorAll("[id]")]) n.removeAttribute("id");
          for (const n of line.querySelectorAll(".sel, .waiting, .fading")) n.classList.remove("sel", "waiting", "fading");
          el.append(line);
          yield;
        }
        for (const n of copy.out) n.style.willChange = "opacity";
        copy.moves = [seen(el, 1), ...copy.out.map((n) => seen(n, 0))];
        copy.whole = true;
        yield;
      }
      const other = layers[layers.length - 2];
      if (!other || other.kind !== "dom" || other.building || other.page !== layer.page || other.el.children.length < 2) return;
      if (!other.el.classList.contains("kept")) return;
      near = { layer: other, whole: false, moves: [] };
      other.el.classList.add("near");           // (painted, unseen)
      yield;
      layer.el.style.willChange = "opacity";
      near.moves = [seen(other.el, 1), seen(layer.el, 0)];
      near.whole = true;
    })();
    copying = inSlices(steps, { quiet: 300, budget: 1 }).stop;
  }

  /** Show at once what these edits will do; what is returned takes it back. */
  export function foretell(ops: Op[]): () => void {
    for (const op of ops) if (typeof op.measure === "number") behind.add(op.measure); else behind.add(-1);
    fresh();
    altered();
    const layer = current, at = presents;
    if (!layer || layer.kind !== "dom" || !root) return () => {};
    wholeNow(layer);
    const p = (op: Op) => rows.find((r) => r.part === op.part)?.p ?? 0;
    const undo = foretold(layer.el, ops, (op: Op, note) => `n-${p(op)}-${op.measure}-${note}`);
    if (!drawn) { undos.push({ ops, undo }); return () => { if (presents === at) undo(); }; }
    const seen = ghostsOf(drawn, bars, rows, ops), had = ghosts;
    ghosts = [...ghosts, ...seen.ghosts];
    const faded = seen.over.map((id) => layer.el.querySelector<SVGGElement>(`#${CSS.escape(id)}`)).filter((el) => !!el);
    for (const el of faded) el.classList.add("fading");
    const back = () => { undo(); for (const el of faded) el.classList.remove("fading"); };
    undos.push({ ops, undo: back });
    return () => { if (presents !== at) return; back(); ghosts = had; };
  }

  /** What the last press drew ahead taken off again, where it is still on the
   *  page as it was put there: false where it is not (the page was drawn
   *  since, or another press came after).  With no press named, all of it. */
  export function takeBack(ops?: Op[]): boolean {
    if (!ops) { for (const one of undos.reverse()) one.undo(); undos = []; ghosts = []; behind = new Set(); landed(); return true; }
    if (undos[undos.length - 1]?.ops !== ops || behind.size) return false;
    undos.pop()!.undo();
    return true;
  }
  /** Bars whose notes a press changed without their being drawn here: what is
   *  on the page of them is not what the editor has, until the page is drawn. */
  let behind = new Set<number>();
  /** The bars a press makes, drawn into the page at once (`instant.ts`).  All
   *  of them or none: false, and nothing touched, where one cannot be. */
  function drawnAhead(ops: Op[], list: Ahead[]): boolean {
    const layer = current;
    if (!layer || layer.kind !== "dom" || !layer.name || behind.has(-1)) return false;
    wholeNow(layer);
    noCopies((c) => !c.whole);                 // (one still being made would have this press in it)
    const began = performance.now();
    // (a note pulled by hand was only moved: it is drawn properly now)
    if (undos.length && !undos[undos.length - 1].ops.length) undos.pop()!.undo();
    const ready = readied.find((r) => r.list === list && r.layer === layer)?.done;
    if (ready) for (const d of ready) d.again();
    const done = ready ?? barsDrawn(layer, list);
    if (!done) return false;
    altered();
    let geo: Drawn | null = null, held: typeof base = null, laid = false;
    undos.push({ ops, undo: () => {
      for (const d of [...done].reverse()) d.undo();
      altered();
      pending.push(() => { if (laid) { layer.geo = geo; base = held; } redrawn += 1; if (!copies.length && !undos.length) besideSoon(); });
    } });
    // Where they stand now, from the drawing's own numbers: measuring would lay the page out in the press.
    pending.push(() => {
      geo = layer.geo; held = base; laid = true;
      if (base) base = { geo: placed(base.geo, done), at: base.at };
      if (layer.geo) layer.geo = base?.geo ?? null;
      redrawn += 1;
    });
    performance.measure?.("bar drawn ahead", { start: began, detail: ready ? "beforehand" : "now" });
    return true;
  }
  /** These bars drawn into the page as it stands: all of them, or null and nothing touched. */
  function barsDrawn(layer: Layer, list: Ahead[]): Placed2[] | null {
    const done: Placed2[] = [];
    for (const { was, now, others, around } of list) {
      const el = behind.has(was.measure) ? null : barEl(layer, was.measure);
      // (a tie into the first bar of the page after: that bar is drawn there)
      if (!el && done.length && !behind.has(was.measure) && done[done.length - 1].was.measure === was.measure - 1 && done[done.length - 1].was.part === was.part) continue;
      const row = rows.findIndex((r) => r.p === was.p), beside = (by: -1 | 1) => { const next = el && barEl(layer, was.measure + by); return next?.parentElement === el?.parentElement ? next : null; };
      const got = el && row >= 0 ? drawBar(el, was, now, row, layer.name!, { previous: beside(-1), others, around: [beside(-1) && around[0], beside(1) && around[1]], after: around[1] && { bar: around[1], el: barEl(layer, was.measure + 1), below: !beside(1) } }) : null;
      if (!got) { for (const d of done.reverse()) d.undo(); return null; }
      done.push({ ...got, el: el!, row, was });
    }
    return done;
  }

  // The presses that are likely next, drawn beforehand: each worked out, drawn
  // into the page and taken back in one task of a quiet moment, so that the
  // press only puts the same elements in again.  Drawing a full bar was 11 of
  // the 17 ms of an accidental on the owner's tablet (2026-12-22).  Good for
  // the page as it stood: anything done to it since (`altered`) forgets them.
  let readied: { list: Ahead[]; layer: Layer; done: Placed2[] }[] = [];
  function altered() { readied = []; unlay(); }

  // A finger on a tool, or where a note goes, is down for 60 to 150 ms before
  // it lifts, and on the owner's tablet the frame after the lift comes 17 ms
  // later: a press by finger has 4 ms of a frame's 22 left, and a bar drawn
  // into the page took 8 to 10 (2026-12-22).  So the lines of music the press
  // would leave are drawn as the finger lands, as copies over the page and
  // unseen, and the lift only shows them, which is no work on this thread
  // (`Copy`).  The page itself is drawn in the frame after (`landed`).
  type Laid = { list: Ahead[]; chosen: string; layer: Layer; el: HTMLElement; out: SVGElement[]; moves: Seen[]; whole: boolean };
  let laid: Laid | null = null;
  function unlay() { const was = laid; laid = null; if (was) lift(was); }
  function lift(l: Laid) {
    for (const m of l.moves) m.move?.cancel();
    l.el.remove();
    for (const one of l.out) if (!copies.some((c) => c.out.includes(one))) one.style.willChange = "";
  }
  /** What a press being made will leave (`sketch` with the same), laid ready; what is returned takes it away. */
  export function lay(list: Ahead[], chosen: string[]): () => void {
    unlay();
    const layer = current;
    if (layer?.kind !== "dom" || layer.building || !layer.name || behind.size || pending.length || undos.at(-1)?.ops.length === 0) return () => {};
    const had = readied.find((r) => r.list === list && r.layer === layer)?.done;
    if (had) for (const d of had) d.again();
    const done = had ?? barsDrawn(layer, list);
    if (!done) return () => {};
    const out = [...new Set(done.map((d) => standing(d.el.closest("g.system") ?? d.el)))].filter((el): el is SVGElement => el.classList.contains("strip"));
    const lines = out.map((one) => one.cloneNode(true) as SVGElement);
    for (const d of [...done].reverse()) d.undo();
    if (!had) readied.push({ list, layer, done });
    // (a page not cut into its lines)
    if (!lines.length || done.some((d) => !out.includes(standing(d.el.closest("g.system") ?? d.el) as SVGElement))) return () => {};
    const el = document.createElement("div");
    el.className = "ink copy";
    el.setAttribute("aria-hidden", "true");
    for (const line of lines) {
      for (const n of line.querySelectorAll(".sel")) n.classList.remove("sel");
      for (const id of chosen) line.querySelector(`[id="${id}"]`)?.classList.add("sel");
      line.style.willChange = "";
      for (const n of [line, ...line.querySelectorAll("[id]")]) n.removeAttribute("id");
      el.append(line);
    }
    stack!.append(el);
    for (const n of out) n.style.willChange = "opacity";
    const mine: Laid = laid = { list, chosen: chosen.join(), layer, el, out, moves: [seen(el, 1), ...out.map((n) => seen(n, 0))], whole: false };
    // (from this frame on: nothing can come between a frame's beginning and its being painted)
    requestAnimationFrame(() => { mine.whole = true; });
    return () => { if (laid === mine) unlay(); };
  }
  /** The press laid ready shown, and the page drawn once it is on the screen. */
  function shownLaid(ops: Op[], ahead: Ahead[], chosen: string[]): boolean {
    const l = laid;
    if (!l?.whole || l.list !== ahead || l.layer !== current || l.chosen !== chosen.join() || pending.length) return false;
    laid = null;
    const back = play(l.moves);
    pending.push(() => {
      back();
      if (!gone && l.layer === current) {
        // (it was drawn a moment ago; were it not to be now, the bar is another than the editor's until the page is drawn)
        if (drawnAhead(ops, ahead)) { mark(chosen); landed(); } else for (const a of ahead) behind.add(a.was.measure);
      }
      afterFrame(() => lift(l));
    });
    performance.measure?.("press shown as laid", { start: performance.now() });
    return true;
  }
  /** `next`: what each of those presses makes, the likeliest first, worked
   *  out when its turn comes (null: not certain, left to the desk).  What is
   *  returned stops it. */
  export function beforehand(next: (() => Ahead[] | null)[]): () => void {
    altered();
    let first = true;
    const steps = (function* () {
      for (const make of next) {
        const layer = current;
        if (gone || layer?.kind !== "dom" || layer.building || !layer.name || behind.size || pending.length || undos.at(-1)?.ops.length === 0) return;
        const list = make(), done = list && barsDrawn(layer, list);
        if (done) { for (const d of [...done].reverse()) d.undo(); readied.push({ list: list!, layer, done }); }
        first = false;
        yield;
      }
    })();
    // (the likeliest soon: a key pressed again and again comes every quarter of a second)
    return inSlices(steps, { quiet: () => (first ? 90 : 220), budget: 1 }).stop;
  }
  type Placed2 = { undo: () => void; again: () => void; boxes: Map<string, Rect>; el: Element; row: number; was: Bar };
  /** The places of a drawing with some bars' notes moved: units to pixels by the staff they stand on. */
  function placed(geo: Drawn, done: Placed2[]): Drawn {
    const heads = new Map(geo.heads);
    for (const { boxes, el, row, was } of done) {
      const staff = [...el.children].filter((c) => c.classList.contains("staff"))[row], line = /^M\s*([-\d.]+)[ ,]+([-\d.]+)\s*L\s*([-\d.]+)/.exec(staff?.querySelector("path")?.getAttribute("d") ?? "");
      const box = geo.staves.find((s) => s.row === row && s.measure === was.measure);
      if (!line || !box) continue;
      const [x0, y0, x1] = line.slice(1).map(Number), k = (box.right - box.left) / (x1 - x0);
      for (const [id, r] of boxes) heads.set(id, { x: box.left + (r.x - x0) * k, y: box.ys[0] + (r.y - y0) * k, w: r.w * k, h: r.h * k });
    }
    return { ...geo, heads };
  }

  /** Bring a bar into sight in the box the page scrolls in, with room over and under it. */
  export function show(measure: number) {
    const box = scroller(), d = geometry();
    if (!box || !root || !d) return;
    const all = d.staves.filter((s) => s.measure <= measure && measure < s.upTo);
    if (!all.length) return;
    const r = root.getBoundingClientRect(), b = box.getBoundingClientRect(), pad = 5 * d.space;
    const top = r.top - b.top + Math.min(...all.map((s) => s.ys[0])) - pad, bottom = r.top - b.top + Math.max(...all.map((s) => s.ys[s.ys.length - 1])) + pad;
    if (top < 0) box.scrollTop += top;
    else if (bottom > box.clientHeight) box.scrollTop += Math.min(top, bottom - box.clientHeight);
    const left = r.left - b.left + all[0].left, right = r.left - b.left + all[0].right;
    if (left < 0) box.scrollLeft += left - 20; else if (right > box.clientWidth) box.scrollLeft += right - box.clientWidth + 20;
  }
</script>

{#snippet note(g: Ghost)}
  {#if g.rest}<rect x={-g.space * 0.45} y={-g.space * 0.9} width={g.space * 0.9} height={g.space * 1.8} rx={g.space * 0.3} />
  {:else if g.head === "x" || g.head === "cross"}<path d={`M${-g.space * 0.5} ${-g.space * 0.5}L${g.space * 0.5} ${g.space * 0.5}M${-g.space * 0.5} ${g.space * 0.5}L${g.space * 0.5} ${-g.space * 0.5}`} class="stroke" />
  {:else}<ellipse rx={g.space * 0.62} ry={g.space * 0.45} transform="rotate(-20)" class:hollow={!g.filled} style:stroke-width={g.space * 0.18} />{/if}
  {#if g.stem && !g.rest}{@const sx = g.stem > 0 ? g.space * 0.56 : -g.space * 0.56}<line class="stem" x1={sx} x2={sx} y1={0} y2={-g.stem * g.space * 3.4} style:stroke-width={Math.max(1.2, g.space * 0.13)} />{/if}
{/snippet}

<!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
<div class="page paper {paper}" class:writing={writingLook} class:taps={!edit && !!ontapbar} bind:this={root} data-bare
  style:width={`${w}px`} style:height={`${h}px`} data-page={preview.page} data-drawn={shown} data-ink={svg.length} onclick={tapBar}>
  <div class="stack" bind:this={stack}></div>

  {#if markPicture && marks}<MarkCanvas items={marks.items} {night} {paper} {K} {aspect} {waiting} hide={marks.hide} width={w} height={h} />{/if}
  {#if marks || doubts.length || heard}
    <svg class="marks" viewBox={`0 0 ${K} ${K * aspect}`} preserveAspectRatio="none" aria-hidden="true">
      {#each doubts as r}
        <rect class="doubt-mark" x={r.x0 * K} y={r.y0 * K - 6} width={(r.x1 - r.x0) * K} height={(r.y1 - r.y0) * K + 12} rx="3" />
      {/each}
      {#if heard}<rect class="heard-mark" data-heard x={heard.x0 * K} y={heard.y0 * K - 4} width={(heard.x1 - heard.x0) * K} height={(heard.y1 - heard.y0) * K + 8} rx="4" />{/if}
      {#if marks}
        {#if !markPicture}<MarkArt items={marks.items} {night} {paper} hide={marks.hide} {K} />{/if}
        {#if marks.ghost.length}<MarkArt items={marks.ghost} {night} {paper} {K} faint />{/if}
        {#if marks.live}
          {@const live = marks.live}
          <path class:highlighter={live.highlighter} class:night d={live.d} fill={live.fill ? live.colour : "none"}
            stroke={live.fill ? "none" : live.colour} stroke-width={live.width} stroke-linecap="round" stroke-linejoin="round" />
        {/if}
        {#if marks.picked}
          {@const picked = marks.picked}
          <rect class="picked" x={picked.rect.x0 * K} y={picked.rect.y0 * K} width={(picked.rect.x1 - picked.rect.x0) * K}
            height={(picked.rect.y1 - picked.rect.y0) * K} rx="2" />
          {#each picked.handles as hd}
            <circle class="handle-mark" data-handle={hd.kind} cx={hd.x * K} cy={hd.y * K} r={handle} />
          {/each}
        {/if}
      {/if}
    </svg>
  {/if}

  <!-- (always there, empty but for Check: Check entered puts nothing new on the page) -->
  <svg class="tones" viewBox={`0 0 1 ${aspect}`} preserveAspectRatio="none" aria-hidden="true">
    {#each toned as m (m.span.first)}
      <rect class={`bar ${m.tone ?? ""}`} class:noted={m.noted} class:on={m.on} class:corrected={m.corrected} data-bar={m.span.first} data-upto={m.span.last} data-tone={m.tone ?? ""}
        x={m.x} y={m.y} width={m.w} height={m.h} rx="0.004" />
    {/each}
  </svg>
  <!-- A bar you corrected: green as a right one, with Edit's sign in its corner (the owner, 2026-12-10:
       "corrected bars by the user green with a little pen icon or something"; the pen draws on the page). -->
  {#each toned as m (m.span.first)}
    {#if m.corrected}<span class="fixed-mark" data-corrected={m.span.first} style:left={`${(m.x + m.w) * 100}%`} style:top={`${(m.y / aspect) * 100}%`}
      title="You corrected this bar."><FileMusic size={11} strokeWidth={2.25} /></span>{/if}
  {/each}

  <!-- (always there on a page laid out: Edit entered puts nothing new on the page) -->
  {#if edit || presentation === "dom"}
    <svg class="over" viewBox={`0 0 ${w} ${h}`} width={w} height={h} aria-hidden="true">
      {#each doubtBoxes as r}<rect class="doubt" x={r.x} y={r.y} width={r.w} height={r.h} rx="4" />{/each}
      {#each shortBoxes as r}<rect class="short" x={r.x} y={r.y} width={r.w} height={r.h} rx="4" />{/each}
      {#each heardBoxes as r}<rect class="heard" data-heard={edit?.heard} x={r.x} y={r.y} width={r.w} height={r.h} rx="4" />{/each}
      {#each boxes as r}<rect class="range" x={r.x} y={r.y} width={Math.max(r.w, 4)} height={r.h} rx="4" />{/each}
      {#if signBox}<rect class="range" x={signBox.x - 5} y={signBox.y - 5} width={signBox.w + 10} height={signBox.h + 10} rx="4" />{/if}
      {#each ghosts as g}
        <g class="ghost" transform={`translate(${g.x} ${g.y})`} data-ghost>{@render note(g)}</g>
      {/each}
      {#if aimed}
        {@const a = aimed}
        <g class="aim" transform={`translate(${a.x} ${a.y})`} data-aim>
          {#if a.head !== "none"}<g class="aim-head">{@render note(a)}</g>{/if}
          {#if a.label}
            {@const wide = a.label.length * 7.4 + 18}
            <g class="aim-label" transform={`translate(0 ${-Math.max(2.6 * a.space, 26)})`}><rect x={-wide / 2} y={-13} width={wide} height={24} rx={12} /><text y={4} text-anchor="middle">{a.label}</text></g>
          {/if}
        </g>
      {/if}
      {#if caretAt}<line class="caret" x1={caretAt.x} x2={caretAt.x} y1={caretAt.y} y2={caretAt.y + caretAt.h} />{/if}
      {#if boxes.length}
        {@const first = boxes[0]}{@const last = boxes[boxes.length - 1]}
        <g class="handle" data-end="start" transform={`translate(${first.x} ${first.y})`}><circle r="22" class="hit" /><circle r="7" /><line y2={first.h} /></g>
        <g class="handle" data-end="end" transform={`translate(${last.x + last.w} ${last.y + last.h})`}><circle r="22" class="hit" /><circle r="7" /><line y2={-last.h} /></g>
      {/if}
    </svg>
  {/if}
</div>

<style>
  .paper { position: relative; background: #FFFFFF; box-shadow: 0 1px 8px rgba(0, 0, 0, .35); overflow: hidden; }
  .paper.warm { background: #F4ECD8; }
  .paper.night { background: #0E0F12; box-shadow: 0 0 0 1px rgba(255, 255, 255, .08); }
  .paper.writing { cursor: crosshair; }
  .paper.taps { cursor: pointer; }
  .stack { position: absolute; inset: 0; }
  /* A clear pane over the music, for the browser to find when it asks what lies there.  Chromium asks it of itself, of the
     middle of the screen, about once a second in a frame that changed something (it looks for advertisements laid over
     a page), and went through every sign of the page for it: 2 to 9 ms on the owner's tablet, 0.8 with the pane (2026-12-22). */
  .stack::after { content: ""; position: absolute; inset: 0; }
  .night :global(.ink) { filter: invert(1) hue-rotate(180deg); }
  .warm :global(canvas.ink) { mix-blend-mode: multiply; }
  .night :global(canvas.ink) { mix-blend-mode: screen; }
  .stack :global(.ink) { position: absolute; inset: 0; color: #000; }
  .stack :global(canvas.ink) { width: 100%; height: 100%; display: block; }
  .stack :global(.ink.off:not(.kept)) { content-visibility: hidden; visibility: hidden; pointer-events: none; }
  /* (nothing here that what is in it takes over from it: each such thing changed styled its every element) */
  .stack :global(.ink.kept) { opacity: 0; }
  .stack :global(.ink.under) { opacity: 0; }
  .stack :global(.ink.copy), .stack :global(.ink.near) { opacity: 0; will-change: opacity; }
  .stack :global(.ink.aside) { visibility: hidden; pointer-events: none; }
  .stack :global(.ink svg) { display: block; width: 100%; height: 100%; }
  /* (a line of music in a drawing of its own over the page: each is painted by itself) */
  .stack :global(.ink > svg.strip) { position: absolute; inset: 0; pointer-events: none; }
  .stack :global(.ink > svg.strip > svg) { pointer-events: auto; }
  /* Verovio's rules, taken out of each drawing (above) */
  .stack :global(.ink g.ending), .stack :global(.ink g.fing), .stack :global(.ink g.reh), .stack :global(.ink g.tempo) { font-weight: bold; }
  .stack :global(.ink g.dir), .stack :global(.ink g.dynam), .stack :global(.ink g.mNum) { font-style: italic; }
  .stack :global(.ink g.label) { font-weight: normal; }
  .stack :global(.ink :is(ellipse, path, polygon, polyline, rect)) { stroke: currentColor; }
  .stack :global(.ink g.cursor) { fill: dodgerblue; color: dodgerblue; }
  .stack :global(.ink g.cursor.chord) { fill: limegreen; color: limegreen; }
  .stack :global(.ink g.placeholder) { visibility: hidden; }
  .stack :global(.ink g.sel) { color: var(--accent); fill: var(--accent); }
  .stack :global(.ink g.waiting) { color: var(--accent); fill: var(--accent); fill-opacity: .55; stroke-opacity: .55; }
  /* (not `opacity`: a layer's business in Chromium, one more and all the page's are worked out again in the press's frame) */
  .stack :global(.ink g.fading) { fill-opacity: .25; stroke-opacity: .25; }

  /* Play: markings, doubtful bars and the bar heard, in page fractions */
  .marks, .tones { position: absolute; inset: 0; width: 100%; height: 100%; display: block; overflow: hidden; pointer-events: none; }
  .doubt-mark { fill: oklch(0.693 0.096 38 / .16); stroke: oklch(0.6 0.12 38); stroke-width: 1.5; stroke-dasharray: 5 4; vector-effect: non-scaling-stroke; }
  .heard-mark { fill: var(--accent); opacity: .2; }
  .night .heard-mark { opacity: .38; }
  .picked { fill: none; stroke: var(--accent); stroke-width: 1.5; stroke-dasharray: 5 4; vector-effect: non-scaling-stroke; }
  .handle-mark { fill: #FFFFFF; stroke: var(--accent); stroke-width: 2.5; vector-effect: non-scaling-stroke; }
  .highlighter { opacity: 0.4; mix-blend-mode: multiply; }
  .highlighter.night { mix-blend-mode: screen; opacity: 0.45; }

  /* Check: a colour on the bars something is said about */
  .bar { fill: transparent; stroke: none; vector-effect: non-scaling-stroke; }
  .bar.good { fill: var(--good); fill-opacity: .2; }
  .bar.critical { fill: var(--critical); fill-opacity: .24; }
  .bar.unclear { fill: #6b7280; fill-opacity: .26; }
  .bar.doubt { fill: oklch(0.693 0.096 38 / .12); stroke: oklch(0.6 0.12 38); stroke-width: 1px; stroke-dasharray: 5 4; }
  .bar.noted { stroke: #4b5563; stroke-width: 1.5px; stroke-dasharray: 6 4; }
  .bar.on { stroke: var(--accent); stroke-width: 2.5px; stroke-dasharray: none; }
  .bar.on:not(.good, .critical, .unclear) { fill: var(--accent); fill-opacity: .13; }
  /* Corrected: a right bar's green, a solid edge of it, and the sign in its top right corner. */
  .bar.good.corrected:not(.on) { stroke: var(--good); stroke-width: 1.5px; stroke-dasharray: none; }
  .fixed-mark { position: absolute; z-index: 1; translate: -70% -30%; width: 18px; height: 18px; border-radius: 50%; display: grid; place-items: center;
    background: var(--good); color: var(--good-bg); box-shadow: 0 0 0 1.5px #ffffff; pointer-events: none; }

  /* Edit: the selection, the place the next note goes, notes about to be written */
  .over { position: absolute; inset: 0; overflow: visible; pointer-events: none; }
  .range { fill: var(--accent); fill-opacity: .13; stroke: var(--accent); stroke-opacity: .55; stroke-width: 1; }
  .heard { fill: var(--accent); fill-opacity: .2; }
  .short { fill: var(--caution); fill-opacity: .1; stroke: var(--caution); stroke-dasharray: 5 4; }
  .doubt { fill: oklch(0.693 0.096 38 / .12); stroke: oklch(0.6 0.12 38); stroke-dasharray: 5 4; }
  .ghost { fill: var(--accent); stroke: var(--accent); }
  .aim { fill: var(--accent); stroke: var(--accent); }
  .aim-head { opacity: .5; }
  .hollow { fill: none; }
  .stroke { fill: none; stroke-width: 2.5; stroke-linecap: round; }
  .stem { stroke-linecap: round; }
  .aim-label rect { fill: var(--accent); stroke: none; }
  .aim-label text { fill: var(--accent-ink); stroke: none; font: 600 13px/1 var(--font-ui); }
  .caret { stroke: var(--accent); stroke-width: 2.5; stroke-linecap: round; }
  .handle { pointer-events: all; cursor: ew-resize; touch-action: none; }
  .handle circle { fill: #FFFFFF; stroke: var(--accent); stroke-width: 2.5; }
  .handle .hit { fill: transparent; stroke: none; }
  .handle line { stroke: var(--accent); stroke-width: 2; pointer-events: none; }
</style>

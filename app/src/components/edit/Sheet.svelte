<script lang="ts">
  // The page being edited, as the viewer shows it: the same drawing, at the
  // same size on the same paper, in a box that scrolls.  Over it stand the
  // selection with a handle at each end, the place where the next note is
  // written, and the bars that do not add up.
  //
  // A tap says where it fell.  A drag selects: at once with a mouse or a pen,
  // with a finger after it has been held still for a moment (a finger that
  // moves at once scrolls), and by the handles with any of them.  A finger
  // swept sideways turns the page where the page cannot be moved sideways.
  //
  // The last few drawings are kept, laid out and hidden (`content-visibility`),
  // so that undo and redo show a page drawn before at once instead of reading
  // and laying it out again: on a tablet that was half a second (2026-12-05).
  import { untrack } from "svelte";
  import { foretold, ghostsOf, halfStep, heldBy, measured, scaled, signAt, type Drawn, type Ghost, type Held } from "../../lib/drawn";
  import type { Bar, Op } from "../../lib/editor";
  import { boxesOf, cmp, headUnder, joined, spotSpan, staffAt, xOf, type Frac, type Range, type Rect, type Row } from "../../lib/select";
  import { pinches, swipeTurns } from "../../lib/touch";
  import type { Paper } from "../../lib/viewer";

  export type Tap = {
    x: number; y: number; shift: boolean; ctrl: boolean; note: string | null; onHead: boolean; sign: Held | null;
    where: ReturnType<typeof staffAt>; drawn: Drawn;
  };
  /** A note about to be written, shown where it will go, and what is said
   *  of the place: its name and where in the bar. */
  export type Aimed = Ghost & { label: string };

  let { svg, bars, rows, through, width, aspect, paper, zoom = $bindable(1), selection, range, sign, caret, short, doubts, heard = null, writing, ontap, onrange, aim, pitched, onpitch, onturn }: {
    svg: string; bars: Bar[]; rows: Row[]; through: number; width: number; aspect: number; paper: Paper; zoom?: number;
    selection: string[]; range: Range | null; sign: Held | null;
    caret: { row: number; measure: number; at: Frac } | null;
    short: number[]; doubts: number[]; heard?: number | null; writing: boolean;
    ontap: (tap: Tap) => void; onrange: (range: Range, done: boolean) => void;
    /** Where a note would be written at a point, while writing. */
    aim?: (x: number, y: number, drawn: Drawn) => Aimed | null;
    /** A selected note pulled up or down by `steps`: how far it then goes
     *  (to the next drum, on a drum staff), and what that place is called. */
    pitched?: (id: string, steps: number) => { steps: number; label: string } | null;
    onpitch?: (id: string, steps: number) => void;
    /** A finger swept sideways over a page that cannot move sideways. */
    onturn?: (by: 1 | -1) => void;
  } = $props();

  let box: HTMLDivElement | undefined = $state();
  let page: HTMLDivElement | undefined = $state();
  let stack: HTMLDivElement | undefined = $state();
  let boxW = $state(0);
  // Notes an edit writes, drawn over the page until it is drawn again.
  let ghosts = $state.raw<Ghost[]>([]);
  let aimed = $state.raw<Aimed | null>(null);
  const w = $derived(Math.floor(width * zoom));
  const h = $derived(Math.round(w * aspect));
  /** The page is no wider than the box: a sideways sweep turns it. */
  const fits = $derived(boxW > 0 && w <= boxW + 1);

  // ------------------------------------------------------------- drawings

  type Layer = { svg: string; el: HTMLDivElement; geo: Drawn | null; at: number };
  const KEEP = 4;
  let layers: Layer[] = [];
  let current: Layer | null = null;
  let made = 0;
  let shown = $state(0);                     // counts the drawings shown, for what reads the one shown
  let base = $state.raw<{ geo: Drawn; at: number } | null>(null);
  /** Where everything is on the page shown, at the size it is shown. */
  const drawn = $derived(base ? scaled(base.geo, w / base.at) : null);
  /** What was done to the drawing shown ahead of its being drawn again. */
  let marks: (() => void)[] = [];

  // The drawing as a value of its own: a prop is read through the object the
  // editor holds it in, so every change to that object (the bars of a press,
  // told before the page) woke what read it.
  const drawing = $derived(svg);
  $effect(() => {
    const now = drawing;
    if (!stack || !page) return;
    untrack(() => present(now));
  });

  function present(text: string) {
    for (const undo of marks) undo();
    marks = [];
    let layer = layers.find((l) => l.svg === text);
    if (!layer) {
      const el = document.createElement("div");
      el.className = "ink";
      // Each drawing names its glyphs after itself, and two pages of a
      // version have the same name: made unique, or a head would be drawn
      // from a glyph in a page that is hidden.
      const root = /<svg[^>]*\sid="([^"]+)"/.exec(text)?.[1];
      el.innerHTML = root ? text.replaceAll(root, `${root}-${++made}`) : text;
      stack!.append(el);
      layer = { svg: text, el, geo: null, at: 0 };
    }
    layers = [...layers.filter((l) => l !== layer), layer];
    while (layers.length > KEEP) layers.shift()!.el.remove();
    for (const l of layers) l.el.classList.toggle("off", l !== layer);
    current = layer;
    if (!layer.geo) {
      const began = performance.now();
      // (measured as it stands: mid-pinch the page is drawn scaled)
      const k = page!.getBoundingClientRect().width / w || 1;
      layer.geo = scaled(measured(layer.el, bars, through), 1 / k);
      layer.at = w;
      performance.measure?.("sheet measured", { start: began });
    }
    base = { geo: layer.geo, at: layer.at };
    ghosts = [];
    shown += 1;
  }

  $effect(() => {
    void shown;
    const ids = selection, el = current?.el;
    if (!el) return;
    el.querySelectorAll(".sel").forEach((n) => n.classList.remove("sel"));
    for (const id of ids) el.querySelector(`#${CSS.escape(id)}`)?.classList.add("sel");
  });

  const boxes = $derived(drawn && range ? boxesOf(drawn, bars, range) : []);
  const caretAt = $derived.by((): Rect | null => {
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
  const shortBoxes = $derived(barBoxes(short));
  const doubtBoxes = $derived(barBoxes(doubts));
  const heardBoxes = $derived(heard === null ? [] : barBoxes([heard]));
  const signBox = $derived(drawn && sign ? drawn.signs.find((s) => s.measure === sign.measure && same(heldBy(drawn!.signs, s, bars), sign))?.rect ?? null : null);
  function same(a: Held | null, b: Held): boolean {
    return !!a && a.what === b.what && a.p === b.p && (a.what === "sign" ? a.sign.i : a.said.i) === (b.what === "sign" ? b.sign.i : b.said.i);
  }
  const rests = $derived(new Set(bars.flatMap((b) => b.events.filter((e) => e.rest).map((e) => e.id))));

  // ------------------------------------------------------------- pointers

  type Press = { id: number; x: number; y: number; kind: string; from: Range | null; moved: boolean; ranging: boolean; handle: boolean; shift: boolean; ctrl: boolean;
    /** Held still while writing: the note follows the finger up and down, and is written where it is let go. */
    aiming?: boolean;
    /** A selected note held: pulled up or down to another place. */
    pull?: { id: string; el: SVGGElement | null; y0: number; x0: number; yh: number; steps: number; half: number } };
  let press: Press | null = null;
  let hold: ReturnType<typeof setTimeout> | undefined;
  let slide: { x: number; y: number } | null = null;

  const inPage = (e: { clientX: number; clientY: number }) => { const r = page!.getBoundingClientRect(); return { x: e.clientX - r.left, y: e.clientY - r.top }; };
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

  function down(e: PointerEvent) {
    if (!drawn || (e.pointerType === "mouse" && e.button !== 0)) return;
    if (press) { clearTimeout(hold); if (e.pointerId !== press.id) press = null; return; }
    const { x, y } = inPage(e);
    const handle = (e.target as Element).closest<SVGElement>("[data-end]")?.dataset.end;
    press = { id: e.pointerId, x: e.clientX, y: e.clientY, kind: e.pointerType, from: handle ? null : spanAt(x, y), moved: false, ranging: false, handle: !!handle, shift: e.shiftKey, ctrl: e.ctrlKey || e.metaKey };
    const held = handle ? null : headUnder(drawn, x, y, around(e.pointerType), (id) => !selection.includes(id));
    if (held && pitched && !e.shiftKey && !e.ctrlKey && !rests.has(held)) {
      // A selected note: up or down it goes with the pointer.
      const r = drawn.heads.get(held)!, el = current?.el.querySelector<SVGGElement>(`#${CSS.escape(held)}`) ?? null;
      press.pull = { id: held, el, y0: y, x0: r.x + r.w / 2, yh: r.y + r.h / 2, steps: 0, half: unitHalf(el) };
      box!.setPointerCapture(e.pointerId);
      return;
    }
    if (writing && aim) aimed = aim(x, y, drawn);
    if (writing && e.pointerType === "touch") {
      // Held still, the finger moves the note up and down; moved at once, it scrolls.
      hold = setTimeout(() => { if (press && !press.moved) { press.aiming = true; box?.setPointerCapture(press.id); navigator.vibrate?.(12); } }, 380);
      return;
    }
    if (handle && range) {
      // The other end stays where it is.
      press.from = handle === "start" ? { ...range, measure: range.last, at: lastPlace(range), top: range.bottom } : { ...range, last: range.measure, end: firstEnd(range), bottom: range.top };
      press.ranging = true;
      box!.setPointerCapture(e.pointerId);
      e.preventDefault();
    } else if (e.pointerType === "touch") hold = setTimeout(() => { if (press && !press.moved && press.from) { press.ranging = true; box?.setPointerCapture(press.id); navigator.vibrate?.(12); onrange(press.from, false); } }, 380);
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

  function move(e: PointerEvent) {
    if (!press) {
      if (writing && aim && drawn && e.pointerType !== "touch") { const { x, y } = inPage(e); aimed = aim(x, y, drawn); }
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
      const r = page!.getBoundingClientRect();
      aimed = aim(press.x - r.left, e.clientY - r.top, drawn);
      return;
    }
    if (writing && press.kind === "touch" && far > 9) { aimed = null; clearTimeout(hold); }
    if (!press.moved && far > (press.kind === "mouse" ? 5 : 9)) {
      press.moved = true;
      clearTimeout(hold);
      if (press.kind !== "touch" && press.from) { press.ranging = true; box!.setPointerCapture(e.pointerId); }
    }
    if (press.ranging) { slide = { x: e.clientX, y: e.clientY }; reachTo(false); follow(); }
  }
  function reachTo(done: boolean) {
    if (!press?.from || !slide) return;
    const { x, y } = inPage({ clientX: slide.x, clientY: slide.y });
    const to = spanAt(x, y);
    onrange(to ? joined(press.from, to) : press.from, done);
  }
  // Near the top or the bottom of the box the page goes along under the drag.
  let going = 0;
  function follow() {
    if (going) return;
    const step = () => {
      going = 0;
      if (!press?.ranging || !slide || !box) return;
      const r = box.getBoundingClientRect(), edge = 46;
      const by = slide.y < r.top + edge ? slide.y - r.top - edge : slide.y > r.bottom - edge ? slide.y - r.bottom + edge : 0;
      const across = zoom > 1 ? (slide.x < r.left + edge ? slide.x - r.left - edge : slide.x > r.right - edge ? slide.x - r.right + edge : 0) : 0;
      if (!by && !across) return;
      box.scrollTop += by / 4; box.scrollLeft += across / 4;
      reachTo(false);
      going = requestAnimationFrame(step);
    };
    going = requestAnimationFrame(step);
  }
  function up(e: PointerEvent) {
    if (!press || e.pointerId !== press.id) return;
    clearTimeout(hold);
    const was = press;
    if (was.pull) {
      press = null; aimed = null;
      const { el, steps, id } = was.pull;
      if (steps) {
        // (stands moved until the page is drawn again)
        if (el) marks.push(() => el.removeAttribute("transform"));
        onpitch?.(id, steps);
        return;
      }
      el?.removeAttribute("transform");
      if (was.moved) return;
    }
    if (was.aiming && drawn) {
      // Written where the finger was let go: at the time it was put down on.
      press = null; aimed = null;
      const r = page!.getBoundingClientRect(), x = was.x - r.left, y = e.clientY - r.top;
      ontap({ x, y, shift: false, ctrl: false, note: null, onHead: false, sign: null, where: staffAt(drawn, bars, rows, x, y), drawn });
      return;
    }
    if (writing) aimed = null;
    const pulled = was.ranging && !!slide;
    if (pulled) reachTo(true); else if (was.ranging && !was.handle && was.from) onrange(was.from, true);
    press = null; slide = null;
    if (pulled || was.moved || (was.ranging && !was.handle) || !drawn) return;
    const { x, y } = inPage(e);
    // On a head, hollow or not, the head is meant; near one, it is meant
    // unless a sign is nearer still; a whole-bar rest is meant where it is drawn.
    const on = headUnder(drawn, x, y, was.kind === "mouse" ? 1 : 3);
    const target = on ? null : (e.target as Element).closest?.("g.rest, g.mRest");
    const direct = on ?? (target && drawn.heads.has(target.id) ? target.id : null);
    const near = reach(was.kind);
    const found = direct ? null : signAt(drawn, x, y, near / 2);
    const note = direct ?? (found ? null : headUnder(drawn, x, y, around(was.kind)));
    // While writing only a tap on a note's own head takes it; beside it, a
    // note is written (a drum a space above a drum is a chord).
    const onHead = !!headUnder(drawn, x, y, 0, (id) => rests.has(id));
    ontap({ x, y, shift: was.shift, ctrl: was.ctrl, note, onHead, sign: found ? heldBy(drawn.signs, found, bars) : null, where: staffAt(drawn, bars, rows, x, y), drawn });
  }
  function cancel(e: PointerEvent) {
    if (!press || e.pointerId !== press.id) return;
    clearTimeout(hold);
    // (a browser that takes the finger back for itself mid-pull: the note goes back)
    press.pull?.el?.removeAttribute("transform");
    aimed = null;
    if (press.ranging && slide) reachTo(true);
    press = null; slide = null;
  }

  // Touch: a pen and a held finger select and do not scroll; two fingers make
  // the page larger round the place between them; a sweep sideways over a
  // page that fits turns it.
  $effect(() => {
    const el = box;
    if (!el) return;
    const busy = () => !!press && (press.ranging || !!press.aiming || !!press.pull);
    const still = (e: TouchEvent) => { if (press && (busy() || press.kind === "pen")) e.preventDefault(); };
    const off = pinches(el, () => page, { get: () => zoom, set: (to) => (zoom = to) }, () => { clearTimeout(hold); if (press?.pull) press.pull.el?.removeAttribute("transform"); press = null; aimed = null; });
    const offSwipe = swipeTurns(el, { busy, fits: () => el.scrollWidth <= el.clientWidth + 2, turn: (by) => onturn?.(by) });
    el.addEventListener("touchstart", still, { passive: false });
    el.addEventListener("touchmove", still, { passive: false });
    return () => { off(); offSwipe(); el.removeEventListener("touchstart", still); el.removeEventListener("touchmove", still); };
  });

  /** Show at once what these edits will do; what is returned takes it back. */
  export function foretell(ops: Op[]): () => void {
    const layer = current;
    if (!layer || !page) return () => {};
    const p = (op: Op) => rows.find((r) => r.part === op.part)?.p ?? 0;
    const undo = foretold(layer.el, ops, (op: Op, note) => `n-${p(op)}-${op.measure}-${note}`);
    if (!drawn) { marks.push(undo); return () => { if (current === layer) undo(); }; }
    const seen = ghostsOf(drawn, bars, rows, ops), had = ghosts;
    ghosts = [...ghosts, ...seen.ghosts];
    const faded = seen.over.map((id) => layer.el.querySelector<SVGGElement>(`#${CSS.escape(id)}`)).filter((el) => !!el);
    for (const el of faded) el.style.opacity = "0.25";
    const back = () => { undo(); for (const el of faded) el.style.opacity = ""; };
    marks.push(back);
    return () => { if (current !== layer) return; back(); ghosts = had; };
  }

  /** Bring a bar into sight, with room over and under it. */
  export function show(measure: number) {
    if (!box || !page || !drawn) return;
    const all = drawn.staves.filter((s) => s.measure <= measure && measure < s.upTo);
    if (!all.length) return;
    const r = page.getBoundingClientRect(), b = box.getBoundingClientRect(), pad = 5 * drawn.space;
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

<!-- svelte-ignore a11y_no_static_element_interactions -->
<div class="box" class:writing class:fits bind:this={box} bind:clientWidth={boxW} onpointerdown={down} onpointermove={move} onpointerup={up} onpointercancel={cancel} onpointerleave={() => { if (!press) aimed = null; }} oncontextmenu={(e) => e.preventDefault()}>
  <div class="paper {paper}" bind:this={page} style:width={`${w}px`} style:height={`${h}px`} data-page data-drawn={shown}>
    <div class="stack" bind:this={stack}></div>
    <svg class="over" viewBox={`0 0 ${w} ${h}`} width={w} height={h} aria-hidden="true">
      {#each doubtBoxes as r}<rect class="doubt" x={r.x} y={r.y} width={r.w} height={r.h} rx="4" />{/each}
      {#each shortBoxes as r}<rect class="short" x={r.x} y={r.y} width={r.w} height={r.h} rx="4" />{/each}
      {#each heardBoxes as r}<rect class="heard" data-heard={heard} x={r.x} y={r.y} width={r.w} height={r.h} rx="4" />{/each}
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
  </div>
</div>

<style>
  .box { position: absolute; inset: 0; overflow: auto; touch-action: pan-x pan-y; user-select: none; -webkit-user-select: none; display: grid;
    justify-content: safe center; align-content: start; overscroll-behavior: contain; }
  /* nothing to move sideways: a sideways sweep is the page's to turn */
  .box.fits { touch-action: pan-y; }
  .box.writing { cursor: crosshair; }
  .paper { position: relative; background: #FFFFFF; box-shadow: 0 1px 8px rgba(0, 0, 0, .35); overflow: hidden; margin-bottom: var(--s5); }
  .paper.warm { background: #F4ECD8; }
  .paper.night { background: #0E0F12; box-shadow: 0 0 0 1px rgba(255, 255, 255, .08); }
  .stack { position: absolute; inset: 0; }
  .night :global(.ink) { filter: invert(1) hue-rotate(180deg); }
  .stack :global(.ink) { position: absolute; inset: 0; color: #000; }
  .stack :global(.ink.off) { content-visibility: hidden; visibility: hidden; pointer-events: none; }
  .stack :global(.ink svg) { display: block; width: 100%; height: 100%; }
  .stack :global(.ink g.sel) { color: var(--accent); fill: var(--accent); }
  .stack :global(.ink g.waiting) { color: var(--accent); fill: var(--accent); opacity: .55; }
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

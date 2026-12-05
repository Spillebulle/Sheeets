<script lang="ts">
  // The page being edited, as the viewer shows it: the same drawing, at the
  // same size on the same paper, in a box that scrolls.  Over it stand the
  // selection with a handle at each end, the place where the next note is
  // written, and the bars that do not add up.
  //
  // A tap says where it fell.  A drag selects: at once with a mouse or a pen,
  // with a finger after it has been held still for a moment (a finger that
  // moves at once scrolls), and by the handles with any of them.
  import { untrack } from "svelte";
  import { foretold, ghostsOf, heldBy, measured, signAt, type Drawn, type Ghost, type Held } from "../../lib/drawn";
  import type { Bar, Op } from "../../lib/editor";
  import { boxesOf, cmp, joined, spotSpan, staffAt, xOf, type Frac, type Range, type Rect, type Row } from "../../lib/select";
  import { pinches } from "../../lib/touch";
  import type { Paper } from "../../lib/viewer";

  export type Tap = {
    x: number; y: number; shift: boolean; ctrl: boolean; note: string | null; onHead: boolean; sign: Held | null;
    where: ReturnType<typeof staffAt>; drawn: Drawn;
  };
  /** A note about to be written, shown where it will go, and what is said
   *  of the place: its name and where in the bar. */
  export type Aimed = Ghost & { label: string };

  let { svg, bars, rows, through, width, aspect, paper, zoom = $bindable(1), selection, range, sign, caret, short, doubts, heard = null, writing, ontap, onrange, aim, pitched, onpitch }: {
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
  } = $props();

  let box: HTMLDivElement | undefined = $state();
  let page: HTMLDivElement | undefined = $state();
  let drawn = $state.raw<Drawn | null>(null);
  // Notes an edit writes, drawn over the page until it is drawn again.
  let ghosts = $state.raw<Ghost[]>([]);
  let aimed = $state.raw<Aimed | null>(null);
  const w = $derived(Math.floor(width * zoom));
  const h = $derived(Math.round(w * aspect));

  // The drawing as a value of its own: a prop is read through the object the
  // editor holds it in, so every change to that object (the bars of a press,
  // told before the page) woke what read it.
  const drawing = $derived(svg);
  $effect(() => {
    void drawing; void w;
    if (!page) return;
    // Measured when the drawing changes, not when the bars do: the bars of a
    // press come before its page (`Editor.quickly`), and until then the page
    // is the one these places were measured on.
    const now = page;
    drawn = untrack(() => measured(now, bars, through));
    ghosts = [];
  });

  $effect(() => {
    void drawing;
    const ids = selection;
    if (!page) return;
    page.querySelectorAll(".sel").forEach((n) => n.classList.remove("sel"));
    for (const id of ids) page.querySelector(`#${CSS.escape(id)}`)?.classList.add("sel");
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

  // ------------------------------------------------------------- pointers

  type Press = { id: number; x: number; y: number; kind: string; from: Range | null; moved: boolean; ranging: boolean; handle: boolean; shift: boolean; ctrl: boolean;
    /** Held still while writing: the note follows the finger up and down, and is written where it is let go. */
    aiming?: boolean;
    /** A selected note held: pulled up or down to another place. */
    pull?: { id: string; el: SVGGElement; y0: number; x0: number; steps: number } };
  let press: Press | null = null;
  let hold: ReturnType<typeof setTimeout> | undefined;
  let slide: { x: number; y: number } | null = null;

  const inPage = (e: { clientX: number; clientY: number }) => { const r = page!.getBoundingClientRect(); return { x: e.clientX - r.left, y: e.clientY - r.top }; };
  const reach = (kind: string) => (kind === "mouse" ? 6 : 18);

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

  function down(e: PointerEvent) {
    if (!drawn || (e.pointerType === "mouse" && e.button !== 0)) return;
    if (press) { clearTimeout(hold); if (e.pointerId !== press.id) press = null; return; }
    const { x, y } = inPage(e);
    const handle = (e.target as Element).closest<SVGElement>("[data-end]")?.dataset.end;
    press = { id: e.pointerId, x: e.clientX, y: e.clientY, kind: e.pointerType, from: handle ? null : spanAt(x, y), moved: false, ranging: false, handle: !!handle, shift: e.shiftKey, ctrl: e.ctrlKey || e.metaKey };
    const head = handle ? null : (e.target as Element).closest?.<SVGGElement>("g.note");
    if (head && selection.includes(head.id) && drawn.heads.has(head.id) && pitched && !e.shiftKey && !e.ctrlKey) {
      // A selected note: up or down it goes with the pointer.
      const r = drawn.heads.get(head.id)!;
      press.pull = { id: head.id, el: head, y0: y, x0: r.x + r.w / 2, steps: 0 };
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
      const pull = press.pull, half = drawn.space / 2, { y } = inPage(e);
      if (far > 3) press.moved = true;
      const raw = Math.round((pull.y0 - y) / half), got = raw ? pitched!(pull.id, raw) : { steps: 0, label: "" };
      if (!got) return;
      pull.steps = got.steps;
      if (got.steps) pull.el.setAttribute("transform", `translate(0 ${-got.steps * half})`); else pull.el.removeAttribute("transform");
      const r = drawn.heads.get(pull.id)!;
      aimed = got.steps ? { x: pull.x0, y: r.y + r.h / 2 - got.steps * half, filled: true, rest: false, head: "none", space: drawn.space, label: got.label } : null;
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
      if (was.pull.steps) { onpitch?.(was.pull.id, was.pull.steps); return; }   // (stands moved until the page is drawn again)
      was.pull.el.removeAttribute("transform");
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
    const target = (e.target as Element).closest?.("g.note, g.rest, g.mRest");
    const direct = target && drawn.heads.has(target.id) ? target.id : null;
    const near = reach(was.kind);
    const found = direct && was.kind === "mouse" ? null : signAt(drawn, x, y, direct ? 1 : near / 2);
    ontap({ x, y, shift: was.shift, ctrl: was.ctrl, note: direct ?? (found ? null : nearestNote(x, y, near + 4)), onHead: !!direct && target!.classList.contains("note"),
      sign: found ? heldBy(drawn.signs, found, bars) : null, where: staffAt(drawn, bars, rows, x, y), drawn });
  }
  function cancel(e: PointerEvent) {
    if (!press || e.pointerId !== press.id) return;
    clearTimeout(hold);
    press.pull?.el.removeAttribute("transform");
    aimed = null;
    if (press.ranging && slide) reachTo(true);
    press = null; slide = null;
  }
  function nearestNote(x: number, y: number, gap: number): string | null {
    let best: string | null = null;
    for (const [id, r] of drawn!.heads) {
      const d = Math.hypot(r.x + r.w / 2 - x, r.y + r.h / 2 - y);
      if (d < gap) { gap = d; best = id; }
    }
    return best;
  }

  // Touch: a pen and a held finger select and do not scroll; two fingers make
  // the page larger round the place between them.
  $effect(() => {
    const el = box;
    if (!el) return;
    const still = (e: TouchEvent) => { if (press && (press.ranging || press.aiming || press.pull || press.kind === "pen")) e.preventDefault(); };
    const off = pinches(el, () => page, { get: () => zoom, set: (to) => (zoom = to) }, () => { clearTimeout(hold); press = null; });
    el.addEventListener("touchstart", still, { passive: false });
    el.addEventListener("touchmove", still, { passive: false });
    return () => { off(); el.removeEventListener("touchstart", still); el.removeEventListener("touchmove", still); };
  });

  /** Bring a bar into sight, with room over and under it. */
  /** Show at once what these edits will do; what is returned takes it back. */
  export function foretell(ops: Op[]): () => void {
    if (!page) return () => {};
    const p = (op: Op) => rows.find((r) => r.part === op.part)?.p ?? 0;
    const undo = foretold(page, ops, (op: Op, note) => `n-${p(op)}-${op.measure}-${note}`);
    if (!drawn) return undo;
    const seen = ghostsOf(drawn, bars, rows, ops), had = ghosts;
    ghosts = [...ghosts, ...seen.ghosts];
    const faded = seen.over.map((id) => page!.querySelector<SVGGElement>(`#${CSS.escape(id)}`)).filter((el) => !!el);
    for (const el of faded) el.style.opacity = "0.25";
    return () => { undo(); ghosts = had; for (const el of faded) el.style.opacity = ""; };
  }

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

<!-- svelte-ignore a11y_no_static_element_interactions -->
<div class="box" class:writing bind:this={box} onpointerdown={down} onpointermove={move} onpointerup={up} onpointercancel={cancel} onpointerleave={() => { if (!press) aimed = null; }} oncontextmenu={(e) => e.preventDefault()}>
  <div class="paper {paper}" bind:this={page} style:width={`${w}px`} style:height={`${h}px`} data-page>
    <div class="ink">{@html drawing}</div>
    <svg class="over" viewBox={`0 0 ${w} ${h}`} width={w} height={h} aria-hidden="true">
      {#each doubtBoxes as r}<rect class="doubt" x={r.x} y={r.y} width={r.w} height={r.h} rx="4" />{/each}
      {#each shortBoxes as r}<rect class="short" x={r.x} y={r.y} width={r.w} height={r.h} rx="4" />{/each}
      {#each heardBoxes as r}<rect class="heard" data-heard={heard} x={r.x} y={r.y} width={r.w} height={r.h} rx="4" />{/each}
      {#each boxes as r}<rect class="range" x={r.x} y={r.y} width={Math.max(r.w, 4)} height={r.h} rx="4" />{/each}
      {#if signBox}<rect class="range" x={signBox.x - 5} y={signBox.y - 5} width={signBox.w + 10} height={signBox.h + 10} rx="4" />{/if}
      {#each ghosts as g}
        <g class="ghost" transform={`translate(${g.x} ${g.y})`} data-ghost>
          {#if g.rest}<rect x={-g.space * 0.45} y={-g.space * 0.9} width={g.space * 0.9} height={g.space * 1.8} rx={g.space * 0.3} />
          {:else if g.head === "x" || g.head === "cross"}<path d={`M${-g.space * 0.5} ${-g.space * 0.5}L${g.space * 0.5} ${g.space * 0.5}M${-g.space * 0.5} ${g.space * 0.5}L${g.space * 0.5} ${-g.space * 0.5}`} class="stroke" />
          {:else}<ellipse rx={g.space * 0.62} ry={g.space * 0.45} transform="rotate(-20)" class:hollow={!g.filled} style:stroke-width={g.space * 0.18} />{/if}
        </g>
      {/each}
      {#if aimed}
        {@const a = aimed}
        <g class="aim" transform={`translate(${a.x} ${a.y})`} data-aim>
          {#if a.head === "none"}{:else if a.rest}<rect x={-a.space * 0.45} y={-a.space * 0.9} width={a.space * 0.9} height={a.space * 1.8} rx={a.space * 0.3} />
          {:else if a.head === "x" || a.head === "cross"}<path d={`M${-a.space * 0.5} ${-a.space * 0.5}L${a.space * 0.5} ${a.space * 0.5}M${-a.space * 0.5} ${a.space * 0.5}L${a.space * 0.5} ${-a.space * 0.5}`} class="stroke" />
          {:else}<ellipse rx={a.space * 0.62} ry={a.space * 0.45} transform="rotate(-20)" class:hollow={!a.filled} style:stroke-width={a.space * 0.18} />{/if}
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
  .box.writing { cursor: crosshair; }
  .paper { position: relative; background: #FFFFFF; box-shadow: 0 1px 8px rgba(0, 0, 0, .35); overflow: hidden; margin-bottom: var(--s5); }
  .paper.warm { background: #F4ECD8; }
  .paper.night { background: #0E0F12; box-shadow: 0 0 0 1px rgba(255, 255, 255, .08); }
  .night .ink { filter: invert(1) hue-rotate(180deg); }
  .ink { position: absolute; inset: 0; color: #000; }
  .ink :global(svg) { display: block; width: 100%; height: 100%; }
  .ink :global(g.sel) { color: var(--accent); fill: var(--accent); }
  .over { position: absolute; inset: 0; overflow: visible; pointer-events: none; }
  .range { fill: var(--accent); fill-opacity: .13; stroke: var(--accent); stroke-opacity: .55; stroke-width: 1; }
  .heard { fill: var(--accent); fill-opacity: .2; }
  .short { fill: var(--caution); fill-opacity: .1; stroke: var(--caution); stroke-dasharray: 5 4; }
  .doubt { fill: oklch(0.693 0.096 38 / .12); stroke: oklch(0.6 0.12 38); stroke-dasharray: 5 4; }
  .ghost { fill: var(--accent); stroke: var(--accent); }
  .aim { fill: var(--accent); stroke: var(--accent); }
  .aim > :not(.aim-label) { opacity: .5; }
  .aim .hollow { fill: none; }
  .aim .stroke { fill: none; stroke-width: 2.5; stroke-linecap: round; }
  .aim-label rect { fill: var(--accent); stroke: none; }
  .aim-label text { fill: var(--accent-ink); stroke: none; font: 600 13px/1 var(--font-ui); }
  .ghost .hollow { fill: none; }
  .ghost .stroke { fill: none; stroke-width: 2.5; stroke-linecap: round; }
  .ink :global(g.waiting) { color: var(--accent); fill: var(--accent); opacity: .55; }
  .caret { stroke: var(--accent); stroke-width: 2.5; stroke-linecap: round; }
  .handle { pointer-events: all; cursor: ew-resize; touch-action: none; }
  .handle circle { fill: #FFFFFF; stroke: var(--accent); stroke-width: 2.5; }
  .handle .hit { fill: transparent; stroke: none; }
  .handle line { stroke: var(--accent); stroke-width: 2; pointer-events: none; }
</style>

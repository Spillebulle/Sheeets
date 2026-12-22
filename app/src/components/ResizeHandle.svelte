<script lang="ts">
  // The edge of a sidebar, dragged to make it larger or smaller (house style:
  // "A sidebar the person can size", and Umber's side panels).  It sits on the
  // panel's inner edge, so a press on it is never a press on the music beside
  // the panel, and it takes the finger (`touch-action: none`) on that strip
  // only: the page's swipe and pinch are not touched.
  //
  // Speed: the panel's size is what lays the music out again, so while the
  // pointer moves only this handle moves (a transform, drawn as a line by the
  // compositor) and the panel is set once, on release: the way a pinch is
  // (`lib/touch.ts` `pinches`).  A key press is one step and sets at once.
  import { clampSide, draggedSide, keyedSide, type Edge } from "../lib/sidesize";

  let { edge, label, measure, limits, onset }: {
    edge: Edge;
    /** What is being sized, for the screen reader: "Check sidebar". */
    label: string;
    /** The panel's size now, in px along the axis the edge moves on. */
    measure: () => number;
    /** The smallest and the largest it may be, now (a window can have changed). */
    limits: () => { min: number; max: number };
    /** The size to set, or null for the default (a double press). */
    onset: (px: number | null) => void;
  } = $props();

  let handle: HTMLDivElement | undefined = $state();
  let now = $state<number | undefined>(undefined);
  let low = $state(0), high = $state(0);
  const vertical = $derived(edge !== "top");

  function refresh() {
    const l = limits();
    now = Math.round(measure()); low = l.min; high = Math.max(l.min, l.max);
  }
  // (after the frame that lays the panel out, not in it: read before, the whole
  // screen was laid out for these three numbers, 60 ms at x6 on the PC)
  $effect(() => {
    let t: ReturnType<typeof setTimeout> | undefined;
    const f = requestAnimationFrame(() => { t = setTimeout(refresh, 0); });
    return () => { cancelAnimationFrame(f); clearTimeout(t); };
  });

  let drag: { id: number; x: number; y: number; from: number; size: number; min: number; max: number } | null = null;

  function down(e: PointerEvent) {
    if (!handle || (e.pointerType === "mouse" && e.button !== 0)) return;
    const { min, max } = limits(), from = Math.round(measure());
    drag = { id: e.pointerId, x: e.clientX, y: e.clientY, from, size: from, min, max };
    handle.setPointerCapture(e.pointerId);
    if (e.pointerType === "mouse") handle.focus({ preventScroll: true });   // (so that Escape cancels; a finger has no Escape)
    handle.classList.add("dragging");
    // (the cursor and the selection are a mouse's: on a touch screen the class on the whole
    // document restyled every element of the music in the frame the finger landed)
    if (e.pointerType === "mouse") document.documentElement.classList.add(vertical ? "sizing" : "sizing-v");
    e.preventDefault();
  }
  function move(e: PointerEvent) {
    if (!drag || e.pointerId !== drag.id || !handle) return;
    const by = edge === "top" ? e.clientY - drag.y : e.clientX - drag.x;
    drag.size = draggedSide(drag.from, by, edge, drag.min, drag.max);
    // The edge goes the way the panel's edge goes: right for a right edge, left or up for the others.
    const grown = drag.size - drag.from, by2 = edge === "right" ? grown : -grown;
    handle.style.transform = vertical ? `translate3d(${by2}px,0,0)` : `translate3d(0,${by2}px,0)`;
  }
  function end(e: PointerEvent, keep: boolean) {
    if (!drag || e.pointerId !== drag.id || !handle) return;
    const at = drag;
    drag = null;
    handle.style.transform = "";
    handle.classList.remove("dragging");
    document.documentElement.classList.remove("sizing", "sizing-v");
    if (keep && at.size !== at.from) { onset(at.size); requestAnimationFrame(refresh); }
  }
  function key(e: KeyboardEvent) {
    if (e.key === "Escape" && drag) { drag = null; if (handle) { handle.style.transform = ""; handle.classList.remove("dragging"); } document.documentElement.classList.remove("sizing", "sizing-v"); return; }
    const step = keyedSide(e.key, edge, e.shiftKey);
    if (step === null) return;
    e.preventDefault();
    const { min, max } = limits(), at = Math.round(measure());
    const to = clampSide(Number.isFinite(step) ? at + step : step < 0 ? min : max, min, max);
    if (to !== at) { onset(to); requestAnimationFrame(refresh); }
  }
  function reset() { onset(null); requestAnimationFrame(refresh); }
</script>

<!-- A separator that can be moved, as the pattern for a window splitter has it. -->
<!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions -->
<div class="grip {edge}" bind:this={handle} role="separator" tabindex="0" aria-label={`Size of the ${label}`}
  aria-orientation={vertical ? "vertical" : "horizontal"} aria-valuenow={now} aria-valuemin={low} aria-valuemax={high}
  title="Drag to resize. Double-click for the usual size." data-resize={label}
  onpointerdown={down} onpointermove={move} onpointerup={(e) => end(e, true)} onpointercancel={(e) => end(e, false)}
  onlostpointercapture={(e) => end(e, false)} onkeydown={key} onfocus={refresh} onpointerenter={refresh} ondblclick={reset}></div>

<style>
  .grip { position: absolute; z-index: 6; touch-action: none; outline: none; }
  .grip.left { left: 0; top: 0; bottom: 0; width: 8px; cursor: ew-resize; }
  .grip.right { right: 0; top: 0; bottom: 0; width: 8px; cursor: ew-resize; }
  .grip.top { left: 0; right: 0; top: 0; height: 8px; cursor: ns-resize; }
  /* A finger is wider than a pointer: the strip is 22 px on the tablet, inside the panel. */
  :global(html.tablet) .grip.left, :global(html.tablet) .grip.right { width: 22px; }
  :global(html.tablet) .grip.top { height: 22px; }
  /* The line drawn on the edge (the house's accent), while it is pointed at, focused or moved. */
  .grip::after { content: ""; position: absolute; background: var(--accent); opacity: 0; }
  .grip.left::after { left: 0; top: 0; bottom: 0; width: 2px; }
  .grip.right::after { right: 0; top: 0; bottom: 0; width: 2px; }
  .grip.top::after { left: 0; right: 0; top: 0; height: 2px; }
  :global(:where(html:not(.tablet))) .grip:hover::after { opacity: 1; }
  /* The line is the focus mark: no ring round the whole strip (tokens.css draws one on every :focus-visible). */
  .grip:focus-visible { box-shadow: none; border-radius: 0; outline: none; }
  .grip:focus-visible::after, .grip:global(.dragging)::after { opacity: 1; }
  .grip:global(.dragging) { will-change: transform; }
  /* While one is dragged the cursor stays the resize cursor wherever the pointer is, and nothing is selected. */
  :global(html.sizing), :global(html.sizing-v) { user-select: none; }
  :global(html.sizing) { cursor: ew-resize; }
  :global(html.sizing-v) { cursor: ns-resize; }
</style>

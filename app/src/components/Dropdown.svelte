<script lang="ts" module>
  /** One choice.  `group`: the eyebrow it stands under; those of a group come together. */
  export type Choice<T> = { value: T; label: string; disabled?: boolean; title?: string; group?: string };
  /** More choices than this and the list has a field to find one in (house style 7.7). */
  export const FIND_OVER = 10;
</script>

<script lang="ts" generics="T">
  // The one dropdown of the app (house style 7.7), in place of the browser's
  // own list, which takes nothing of the app's look and is another thing on
  // every system (the owner, 2026-12-22: "the dropdown itself is not styled").
  //
  // The list lies in the browser's top layer, so nothing it stands in can cut
  // it off, on a sheet over the whole window: a press beside it closes it and
  // reaches nothing behind (in Edit it would write a note).  It is made when it
  // is opened and gone when it closes.
  import { Check, ChevronDown, Search } from "@lucide/svelte";
  import { tick, untrack, type Snippet } from "svelte";
  import { on } from "svelte/events";
  import type { HTMLButtonAttributes } from "svelte/elements";

  let { value = $bindable(), options, onpick, placeholder = "", label, labelledby, disabled = false, class: named = "", sign, ...rest }: {
    /** The choice shown as the one there is.  Left out: a list of things to do, which always shows `placeholder`. */
    value?: T; options: readonly Choice<T>[]; onpick?: (value: T) => void;
    placeholder?: string; label?: string; labelledby?: string; disabled?: boolean; class?: string;
    /** Drawn before a choice's words, in the list and in the box. */
    sign?: Snippet<[Choice<T>]>;
  } & Omit<HTMLButtonAttributes, "value" | "disabled" | "class" | "onclick" | "onkeydown"> = $props();

  const uid = $props.id();
  let open = $state(false), text = $state(""), at = $state(-1);
  let box: HTMLButtonElement | undefined = $state(), panel: HTMLDivElement | undefined = $state();
  let list: HTMLDivElement | undefined = $state(), find: HTMLInputElement | undefined = $state();
  let place = $state<{ left: number; right: number | null; top: number; bottom: number; up: boolean; width: number; grow: number; high: number }>({ left: 0, right: null, top: 0, bottom: 0, up: false, width: 0, grow: 0, high: 280 });

  const now = $derived(options.find((o) => o.value === value));
  const finds = $derived(options.length > FIND_OVER);
  const plain = (s: string) => s.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
  const shown = $derived.by(() => {
    const words = plain(text).split(/\s+/).filter(Boolean);
    return words.length ? options.filter((o) => { const all = plain(`${o.label} ${o.group ?? ""}`); return words.every((w) => all.includes(w)); }) : options;
  });

  type Watcher = { onclose: (() => void) | null; destroy(): void };
  let watcher: Watcher | null = null;

  /** 4 px under the box and as wide, or over it where there is more room; a narrow box's list is as wide as its words need, up to 240. */
  function settle() {
    if (!box) return;
    const r = box.getBoundingClientRect(), seen = window.visualViewport, edge = 8, gap = 4;
    const high = seen?.height ?? innerHeight, wide = document.documentElement.clientWidth || innerWidth;
    const touch = document.documentElement.classList.contains("tablet"), rows = touch ? 38 : 30;
    const wants = Math.min(touch ? 390 : 280, options.length * (rows + 1) + 12) + (finds ? 44 : 0);
    const under = high - r.bottom - gap - edge, over = r.top - gap - edge, up = under < wants && over > under;
    const grow = Math.max(r.width, Math.min(240, wide - 2 * edge)), past = r.left + grow > wide - edge;
    place = { up, width: r.width, grow, high: Math.max(120, Math.min(touch ? 390 : 280, (up ? over : under) - (finds ? 44 : 0) - 2)),
      left: Math.max(edge, r.left), right: past ? Math.max(edge, wide - r.right) : null, top: r.bottom + gap, bottom: innerHeight - r.top + gap };
  }

  async function show(from?: 1 | -1) {
    if (open || disabled) return;
    text = "";
    settle();
    open = true;
    at = options.findIndex((o) => o.value === value);
    // (opened by a press with nothing chosen yet, no row looks chosen)
    if (at < 0 && from) { const can = options.flatMap((o, k) => (o.disabled ? [] : [k])); at = (from === -1 ? can.at(-1) : can[0]) ?? -1; }
    const Made = (globalThis as { CloseWatcher?: new () => Watcher }).CloseWatcher;
    try { if (Made) { watcher = new Made(); watcher.onclose = () => { watcher = null; close(); }; } } catch { watcher = null; }      // the device's Back
    await tick();
    if (!open) return;
    panel?.showPopover?.();
    // (on a touch screen the field is not given the focus: the keyboard would come up over the list)
    (find && !document.documentElement.classList.contains("tablet") ? find : list)?.focus({ preventScroll: true });
    toAt("center");
  }
  function close() {
    if (!open) return;
    open = false;
    if (watcher) { watcher.onclose = null; watcher.destroy(); watcher = null; }
    box?.focus({ preventScroll: true });
  }
  function pick(one: Choice<T> | undefined) {
    if (!one || one.disabled) return;
    const same = value !== undefined && one.value === value;
    close();
    if (same) return;
    if (value !== undefined) value = one.value;
    onpick?.(one.value);
  }
  function toAt(block: ScrollLogicalPosition = "nearest") { list?.querySelector(".at")?.scrollIntoView?.({ block }); }
  /** The next that can be chosen, from here on in that direction. */
  function go(from: number, by: 1 | -1) {
    for (let k = from; k >= 0 && k < shown.length; k += by) if (!shown[k].disabled) { at = k; void tick().then(() => toAt()); return; }
  }

  let typed = "", typing: ReturnType<typeof setTimeout> | undefined;
  /** Letters typed where there is no field: to the first choice that begins so. */
  function jump(letter: string) {
    clearTimeout(typing);
    typing = setTimeout(() => { typed = ""; }, 700);
    typed += plain(letter);
    const k = shown.findIndex((o) => !o.disabled && plain(o.label).startsWith(typed));
    if (k >= 0) { at = k; void tick().then(() => toAt()); }
  }
  // The screen's own keys (a page turned, a note written) are not for here.
  // These are listened for on the elements themselves: Svelte hears `onclick`
  // and `onkeydown` at the root of the app, after a dialog round this one has
  // answered the same key, and too late to keep a press from what is behind.
  const boxed = (el: HTMLElement) => on(el, "keydown", boxKey);
  const sheeted = (el: HTMLElement) => {
    const off = [on(el, "keydown", listKey), on(el, "click", (e) => {
      e.stopPropagation();
      if (e.target !== find) e.preventDefault();          // (in a <label>, which would press the box again)
      const one = (e.target as Element).closest("[role=option]");
      if (e.target === el) close();
      else if (one) pick(shown[Number(one.getAttribute("data-k"))]);
    })];
    return () => off.forEach((stop) => stop());
  };
  function boxKey(e: KeyboardEvent) {
    if (e.ctrlKey || e.metaKey || e.altKey || e.key === "Tab" || e.key === "Escape") return;
    e.stopPropagation();
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); void show(e.key === "ArrowUp" ? -1 : 1); }
    else if (e.key.length === 1 && e.key !== " ") { e.preventDefault(); void show().then(() => { if (finds && find) { text = e.key; at = 0; find.focus(); } else jump(e.key); }); }
  }
  function listKey(e: KeyboardEvent) {
    e.stopPropagation();
    const inField = e.target === find;
    if (e.key === "Escape" || e.key === "Tab") { e.preventDefault(); close(); }
    else if (e.key === "ArrowDown") { e.preventDefault(); go(at + 1, 1); }
    else if (e.key === "ArrowUp") { e.preventDefault(); go(at - 1, -1); }
    else if (e.key === "PageDown") { e.preventDefault(); go(Math.min(shown.length - 1, at + 8), -1); }
    else if (e.key === "PageUp") { e.preventDefault(); go(Math.max(0, at - 8), 1); }
    else if (e.key === "Home" && !inField) { e.preventDefault(); go(0, 1); }
    else if (e.key === "End" && !inField) { e.preventDefault(); go(shown.length - 1, -1); }
    else if (e.key === "Enter" || (e.key === " " && !inField)) { e.preventDefault(); pick(shown[at]); }
    else if (!inField && e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) {
      e.preventDefault();
      if (find) { text += e.key; found(); find.focus(); } else jump(e.key);
    }
  }
  function found() { at = shown.findIndex((o) => !o.disabled); if (list) list.scrollTop = 0; }

  $effect(() => { if (disabled) untrack(close); });
  // The window or the room over the keyboard another size: the list follows its box.
  $effect(() => {
    if (!open) return;
    const again = () => settle(), seen = window.visualViewport;
    window.addEventListener("resize", again);
    seen?.addEventListener("resize", again);
    return () => { window.removeEventListener("resize", again); seen?.removeEventListener("resize", again); };
  });
  $effect(() => () => { clearTimeout(typing); if (watcher) { watcher.onclose = null; watcher.destroy(); } });
</script>

<button {...rest} bind:this={box} type="button" class="field dropdown {named}" class:open {disabled} role="combobox" aria-haspopup="listbox" aria-expanded={open}
  aria-controls={open ? `${uid}-list` : undefined} aria-label={label} aria-labelledby={labelledby}
  onclick={() => (open ? close() : show())} {@attach boxed}>
  {#if now && sign}<span class="sign">{@render sign(now)}</span>{/if}
  <span class="words" class:none={!now && value !== undefined}>{now?.label ?? placeholder}</span>
  <ChevronDown size={14} strokeWidth={1.75} />
</button>
{#if open}
  <div class="dropdown-sheet" bind:this={panel} popover={typeof HTMLElement.prototype.showPopover === "function" ? "manual" : undefined} {@attach sheeted}>
    <div class="panel" style:left={place.right === null ? `${place.left}px` : null} style:right={place.right !== null ? `${place.right}px` : null}
      style:top={place.up ? null : `${place.top}px`} style:bottom={place.up ? `${place.bottom}px` : null} style:min-width={`${place.width}px`} style:max-width={`${place.grow}px`}>
      {#if finds}
        <div class="find"><Search size={14} strokeWidth={1.75} />
          <input bind:this={find} bind:value={text} oninput={found} placeholder="Find" aria-label="Find in the list" autocomplete="off" spellcheck="false" enterkeyhint="done" /></div>
      {/if}
      <div class="list" bind:this={list} id="{uid}-list" role="listbox" tabindex="-1" aria-label={label ?? "Choices"} aria-activedescendant={at >= 0 ? `${uid}-${at}` : undefined} style:max-height={`${place.high}px`}>
        {#each shown as one, k}
          {#if one.group && one.group !== shown[k - 1]?.group}<div class="eyebrow" role="presentation">{one.group}</div>{/if}
          <button type="button" tabindex="-1" id="{uid}-{k}" role="option" aria-selected={value !== undefined && one.value === value} class:on={value !== undefined && one.value === value} class:at={k === at}
            disabled={one.disabled} title={one.title} data-choice={String(one.value)} data-k={k}>
            {#if sign}<span class="sign">{@render sign(one)}</span>{/if}<span class="words">{one.label}</span>
            {#if value !== undefined && one.value === value}<Check size={14} strokeWidth={2} />{/if}
          </button>
        {:else}<p>Nothing here is called that.</p>{/each}
      </div>
    </div>
  </div>
{/if}

<style>
  /* No fill (house style 7.7): the filled box is one to type in.  At `:where`, so that a place may size it. */
  .dropdown { display: inline-flex; align-items: center; gap: var(--s2); background: transparent; text-align: left; cursor: pointer; min-width: 0; }
  .dropdown > .words { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .dropdown .none { color: var(--text-muted); }
  .dropdown > :global(svg) { flex: none; color: var(--text-dim); }
  .dropdown.open { border-color: var(--line-dashed); }
  .dropdown.open > :global(svg) { transform: rotate(180deg); }
  :global(:where(html:not(.tablet))) .dropdown:hover:not(:disabled) { border-color: var(--line-dashed); }
  .dropdown:disabled { opacity: .45; cursor: not-allowed; }

  .dropdown-sheet { position: fixed; inset: 0; z-index: 100; width: auto; height: auto; max-width: none; max-height: none; margin: 0; padding: 0; border: 0; background: transparent;
    overflow: hidden; overscroll-behavior: contain; color: var(--text); font: var(--text-control) / var(--lh) var(--font-ui); letter-spacing: normal; text-transform: none; }
  .panel { position: absolute; width: max-content; background: var(--popover); border: 1px solid var(--line-popover); border-radius: var(--r-card); box-shadow: var(--shadow-menu); overflow: hidden; }
  .find { display: flex; align-items: center; gap: var(--s2); height: 38px; margin: 5px 5px 0; padding: 0 10px; background: var(--field); border: 1px solid var(--line); border-radius: var(--r-ctl); color: var(--text-dim); }
  .find input { flex: 1; min-width: 0; width: 0; height: 100%; padding: 0; border: 0; outline: none; box-shadow: none; background: transparent; color: var(--text-strong); font: var(--text-control) var(--font-ui); }
  .find input::placeholder { color: var(--placeholder); }
  .find:focus-within { box-shadow: 0 0 0 2px var(--accent-ring); }
  .list { display: flex; flex-direction: column; gap: 1px; padding: 5px; overflow-y: auto; overscroll-behavior: contain; outline: none; box-shadow: none; }
  .list > :global(*) { flex: none; }
  .list button { display: flex; align-items: center; gap: var(--s2); min-height: 30px; padding: 6px 10px; border: 0; border-radius: var(--r-ctl); background: transparent; color: var(--text);
    font: var(--text-control) / 1.3 var(--font-ui); text-align: left; cursor: pointer; }
  :global(html.tablet) .list button { min-height: var(--h-nav); }
  .list button .words { flex: 1; min-width: 0; overflow-wrap: anywhere; }
  .list button :global(svg) { flex: none; }
  .list button.at { background: var(--control-hover); color: var(--text-strong); }
  :global(:where(html:not(.tablet))) .list button:hover:not(:disabled) { background: var(--control-hover); color: var(--text-strong); }
  .list button.on, .list button.on:hover:not(:disabled) { background: var(--popover-selected); color: var(--text-strong); }
  .list button.on.at { box-shadow: inset 0 0 0 1px var(--line-dashed); }
  .list button:disabled { opacity: .45; cursor: not-allowed; }
  .eyebrow { padding: 10px 10px 4px; }
  .sign { flex: none; display: inline-flex; align-items: center; justify-content: center; }
  p { margin: 0; padding: 6px 10px; color: var(--text-muted); font-size: var(--text-control); }
</style>

<script lang="ts" module>
  // A question over the palette: some boxes and a button.  Every tool that
  // needs a word or a number asks it here.
  export type Field = { name: string; label: string; value: string; like?: string; kind?: "text" | "number" | "instrument"; fills?: string; options?: [value: string, label: string, glyph?: string][]; short?: boolean };
  export type Question = { title: string; fields: Field[]; done: string; hint?: string; more?: [label: string, values: Record<string, string>][]; go: (values: Record<string, string>) => void };
</script>

<script lang="ts">
  import { X } from "@lucide/svelte";
  import { tick, untrack } from "svelte";
  import InstrumentPicker from "../InstrumentPicker.svelte";
  import { GLYPHS } from "../../lib/glyphs";

  let { question, onclose }: { question: Question; onclose: () => void } = $props();
  let values = $state<Record<string, string>>({});
  let filled = "";                         // what choosing an instrument wrote in the field beside it
  let form: HTMLFormElement | undefined = $state();
  $effect(() => {
    const now = question;
    untrack(() => { values = Object.fromEntries(now.fields.map((f) => [f.name, f.value])); });
    filled = ""; tick().then(() => { const first = form?.querySelector<HTMLInputElement>("input"); first?.focus(); first?.select(); });
  });
  // A choice that is a sign (a clef) shows the sign beside its name, drawn
  // from Bravura as the music is.  Only a select the browser lets hold
  // drawings (Chromium 135 on); elsewhere the names alone.
  const DRAWN = typeof CSS !== "undefined" && !!CSS.supports?.("appearance", "base-select");
  const sign = (code: string) => {
    // One scale for all (a fiftieth of a pixel to the unit), so a treble clef is
    // as tall as it is beside a bass clef and the 8 on an octave clef can be read.
    const g = GLYPHS[code], pad = 20, k = 0.02;
    return { g, box: `${g.x - pad} ${-(g.y + g.h) - pad} ${g.w + 2 * pad} ${g.h + 2 * pad}`, w: (g.w + 2 * pad) * k, h: (g.h + 2 * pad) * k };
  };
</script>

{#snippet drawn(code: string)}
  {@const s = sign(code)}
  <span class="sign" aria-hidden="true"><svg viewBox={s.box} width={s.w} height={s.h}><path d={s.g.d} transform="scale(1 -1)" fill="currentColor" /></svg></span>
{/snippet}

<!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
<form class="ask" bind:this={form} onsubmit={(e) => { e.preventDefault(); question.go({ ...values }); }}
  onkeydown={(e) => { if (e.key === "Escape") { e.stopPropagation(); onclose(); } }}>
  <span class="title">{question.title}</span>
  {#each question.fields as f (f.name)}
    {#if f.kind === "instrument"}
      <div class="whole"><InstrumentPicker label={f.label} value={values[f.name] || null} onpick={(one) => {
        values[f.name] = values[f.name] === one.key ? "" : one.key;
        if (f.fills && (!values[f.fills].trim() || values[f.fills] === filled)) { filled = values[f.name] ? `To ${one.short}` : ""; values[f.fills] = filled; }
      }} /></div>
    {:else}
    <label class:short={f.short}><span>{f.label}</span>
      {#if f.options && DRAWN && f.options.some((o) => o[2])}
        <select class="field drawn" bind:value={values[f.name]} data-ask={f.name}>
          <button type="button"><selectedcontent></selectedcontent></button>
          {#each f.options as [value, label, glyph]}<option {value}>{#if glyph}{@render drawn(glyph)}{/if}<span>{label}</span></option>{/each}
        </select>
      {:else if f.options}
        <select class="field" bind:value={values[f.name]} data-ask={f.name}>{#each f.options as [value, label]}<option {value}>{label}</option>{/each}</select>
      {:else}
        <input class="field" bind:value={values[f.name]} inputmode={f.kind === "number" ? "numeric" : "text"} placeholder={f.like ?? ""} data-ask={f.name} autocomplete="off" />
      {/if}</label>
    {/if}
  {/each}
  <button class="btn primary" type="submit">{question.done}</button>
  {#each question.more ?? [] as [label, set]}<button class="btn outline" type="button" onclick={() => question.go({ ...values, ...set })}>{label}</button>{/each}
  <button class="btn ghost" type="button" onclick={onclose} aria-label="Close" title="Close (Escape)"><X size={18} strokeWidth={1.75} /></button>
  {#if question.hint}<p>{question.hint}</p>{/if}
</form>

<style>
  .ask { flex: none; display: flex; flex-wrap: wrap; align-items: flex-end; gap: var(--s2) var(--s3); padding: 10px 12px; background: var(--popover); border-top: 1px solid var(--line-popover); z-index: 12; }
  .title { align-self: center; font-weight: 600; color: var(--text-strong); font-size: var(--text-body); }
  label { display: flex; flex-direction: column; gap: 3px; font-size: var(--text-small); color: var(--text-dim); flex: 1 1 180px; max-width: 420px; }
  .whole { flex: 1 0 100%; max-width: 640px; }
  .whole :global(.list) { max-height: min(220px, 30vh); }
  label.short { flex: 0 1 110px; }
  .field { height: 42px; width: 100%; font-size: 16px; }
  .btn { height: 42px; }
  /* The select that holds drawings: the field as it was, its list a popover (house style 2.2). */
  select.drawn, select.drawn::picker(select) { appearance: base-select; }
  select.drawn { display: flex; align-items: center; padding: 0 10px; }
  select.drawn button { display: flex; align-items: center; flex: 1; min-width: 0; height: 100%; }
  select.drawn selectedcontent { display: flex; align-items: center; }
  select.drawn button .sign { height: 100%; }
  select.drawn button .sign svg { height: 30px; width: auto; }
  select.drawn::picker-icon { color: var(--text-dim); }
  select.drawn::picker(select) { background: var(--popover); border: 1px solid var(--line-popover); border-radius: var(--r-ctl);
    box-shadow: var(--shadow-menu); padding: 4px; margin-block: 4px; }
  select.drawn option { display: flex; align-items: center; min-height: 44px; padding: 0 12px 0 4px; border-radius: calc(var(--r-ctl) - 1px);
    color: var(--text-strong); cursor: pointer; }
  :global(:where(html:not(.tablet))) select.drawn option:hover { background: var(--control-hover); }
  select.drawn option:checked { background: var(--popover-selected); }
  select.drawn option::checkmark { display: none; }
  .sign { flex: none; width: 32px; display: inline-flex; align-items: center; justify-content: center; margin-right: 8px; }
  p { flex-basis: 100%; margin: 0; color: var(--text-dim); font-size: var(--text-small); }
</style>

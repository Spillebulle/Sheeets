<script lang="ts" module>
  // A question over the palette: some boxes and a button.  Every tool that
  // needs a word or a number asks it here.
  export type Field = { name: string; label: string; value: string; like?: string; kind?: "text" | "number" | "instrument"; fills?: string; options?: [value: string, label: string][]; short?: boolean };
  export type Question = { title: string; fields: Field[]; done: string; hint?: string; more?: [label: string, values: Record<string, string>][]; go: (values: Record<string, string>) => void };
</script>

<script lang="ts">
  import { X } from "@lucide/svelte";
  import { tick, untrack } from "svelte";
  import InstrumentPicker from "../InstrumentPicker.svelte";

  let { question, onclose }: { question: Question; onclose: () => void } = $props();
  let values = $state<Record<string, string>>({});
  let filled = "";                         // what choosing an instrument wrote in the field beside it
  let form: HTMLFormElement | undefined = $state();
  $effect(() => {
    const now = question;
    untrack(() => { values = Object.fromEntries(now.fields.map((f) => [f.name, f.value])); });
    filled = ""; tick().then(() => { const first = form?.querySelector<HTMLInputElement>("input"); first?.focus(); first?.select(); });
  });
</script>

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
      {#if f.options}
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
  p { flex-basis: 100%; margin: 0; color: var(--text-dim); font-size: var(--text-small); }
</style>

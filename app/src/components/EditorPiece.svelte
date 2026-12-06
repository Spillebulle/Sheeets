<script lang="ts">
  // The editor's "Piece" list: what the file says of itself (title, names,
  // instrument, copyright line) and where its movements start.  Every change
  // is an edit like a changed note: listed, undone, saved as a new version.
  import type { Snippet } from "svelte";
  import { ArrowRight, Plus, Trash2 } from "@lucide/svelte";
  import { FILE_FIELDS, frontOp, howRead, movementName, startsAt, type Front, type FrontMatter } from "../lib/details";
  import type { Op } from "../lib/editor";

  let { front, read, bar, numbers, onact, onjump, children }: {
    front: Front | null;
    read: FrontMatter | null | undefined;
    bar: { measure: number; number: string | number | null } | null;
    numbers: (string | null)[];
    onact: (ops: Op[]) => void;
    onjump: (measure: number) => void;
    children?: Snippet;                   // the instruments, under the piece's own lines
  } = $props();

  let draft = $state<Record<string, string>>({});
  let heading = $state("");

  // The boxes follow the file until someone types in one.
  $effect(() => {
    const now = front?.fields ?? {};
    draft = Object.fromEntries(FILE_FIELDS.map(({ role }) => [role, now[role] ?? ""]));
  });

  const movements = $derived(front?.movements ?? []);
  const here = $derived(bar ? startsAt(movements, bar.measure) : null);
  const barName = (measure: number) => numbers[measure] ?? String(measure + 1);

  function write(role: string, text: string = draft[role] ?? "") {
    const op = frontOp(front, role, text);
    if (op) onact([op]);
  }

  function start() {
    if (!bar) return;
    onact([{ op: "movement", measure: bar.measure, title: heading.trim() }]);
    heading = "";
  }
</script>

<div class="rows pad">
  <div class="eyebrow">This piece</div>
  {#each FILE_FIELDS as f (f.role)}
    {@const seen = read?.fields?.[f.role]}
    {@const offered = seen && (seen.name ?? seen.text) !== (front?.fields[f.role] ?? "") ? (seen.name ?? seen.text) : null}
    <div class="setting">
      <label class="name" for={`front-${f.role}`}>{f.label}</label>
      <input id={`front-${f.role}`} class="field wide" bind:value={draft[f.role]}
        onkeydown={(e) => { if (e.key === "Enter") write(f.role); }} />
      <button class="btn outline" disabled={(draft[f.role] ?? "").trim() === (front?.fields[f.role] ?? "")}
        onclick={() => write(f.role)}>Write</button>
    </div>
    {#if seen && offered}
      <p class="fact dim offer">The original: <q>{seen.text}</q> ({howRead(seen)}{seen.why ? `; ${seen.why}` : ""})
        <button class="btn ghost use" onclick={() => write(f.role, offered)}>Use</button></p>
    {/if}
  {/each}
  {#if read?.others?.length}
    <p class="fact dim">Also at the head of the original, not placed: {#each read.others as o, k}{k ? "; " : ""}<q>{o.text}</q>{/each}.</p>
  {/if}
  <p class="fact dim">Kept as written. Nothing here changes a note.</p>

  {@render children?.()}

  <div class="eyebrow group">Movements</div>
  {#each movements as m, k (m.measure)}
    <div class="movement">
      <button class="btn ghost go" onclick={() => onjump(m.measure)} title="Show this bar">
        <span class="figure">bar {barName(m.measure)}</span> {movementName(m, k)}</button>
      {#if bar && bar.measure !== m.measure && !here}
        <button class="btn ghost" onclick={() => onact([{ op: "movement", measure: m.measure, to: bar!.measure }])}
          title={`This movement starts at bar ${barName(bar.measure)} instead`}><ArrowRight size={16} strokeWidth={1.5} />Start at bar {barName(bar.measure)}</button>
      {/if}
      <button class="btn ghost" onclick={() => onact([{ op: "movement", measure: m.measure, remove: true }])}
        title="No movement starts here. The bars and their notes stay." aria-label={`Take away the start of ${movementName(m, k)}`}><Trash2 size={16} strokeWidth={1.5} /></button>
    </div>
  {:else}
    <p class="fact dim">No movement is marked: the reading is one piece from its first bar to its last.</p>
  {/each}
  {#if bar}
    <div class="setting">
      <label class="name" for="movement-heading">{here ? "Heading" : `At bar ${bar.number ?? bar.measure + 1}`}</label>
      <input id="movement-heading" class="field wide" bind:value={heading} placeholder={here ? here.title || "No heading" : "II. Andante"}
        onkeydown={(e) => { if (e.key === "Enter") start(); }} />
      <button class="btn outline" onclick={start} disabled={!!here && heading.trim() === here.title}>
        {#if here}Rename{:else}<Plus size={16} strokeWidth={1.5} />Start a movement{/if}</button>
    </div>
    <p class="fact dim">A movement starts at a bar and runs to the next start. The heading is optional and is written as you type it.</p>
  {:else}
    <p class="fact dim">Tap a bar in the reading to start a movement there.</p>
  {/if}
</div>

<style>
  .rows { overflow: auto; flex: 1; }
  .pad { padding: var(--s3); }
  .group { margin-top: var(--s4); }
  .fact { margin: 4px 0 0; font-size: var(--text-small); color: var(--text-muted); }
  .dim { color: var(--text-dim); }
  .setting { display: flex; align-items: center; gap: var(--s2); margin-top: var(--s2); }
  .setting .name { flex: 0 0 112px; font-size: var(--text-control); color: var(--text-muted); }
  .setting .field.wide { width: auto; flex: 1; min-width: 0; }
  .offer { margin-left: 120px; display: flex; gap: 6px; align-items: center; flex-wrap: wrap; }
  .offer q, .fact q { color: var(--text); }
  .use { min-height: 0; padding: 0 6px; color: var(--accent); font-size: var(--text-small); }
  .movement { display: flex; align-items: center; gap: 4px; margin-top: 4px; flex-wrap: wrap; }
  .go { flex: 1; justify-content: flex-start; text-align: left; color: var(--text); min-width: 0; }
  .figure { color: var(--text-dim); margin-right: 6px; }
  @media (max-width: 520px) {
    .setting { flex-wrap: wrap; }
    .offer { margin-left: 0; }
  }
</style>

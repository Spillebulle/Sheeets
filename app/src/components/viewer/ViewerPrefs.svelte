<script lang="ts">
  // The viewer's settings at one level: common, one set list, or one piece.
  // Every row shows the value in force at this level and says where it comes
  // from; a value set here can be given back to the level above with one tap.
  import { RotateCcw } from "@lucide/svelte";
  import { CHOICES, LEVEL_NAMES, rowAt, type AllPrefs, type Key, type Level, type Prefs, type Scope } from "../../lib/prefs";

  let { all, scope, context = {}, onset, onpreview, compact = false }: {
    all: AllPrefs; scope: Scope; context?: { setlist?: string | null; piece?: string | null };
    onset: (key: Key, value: Prefs[Key] | undefined) => void;
    onpreview?: (key: Key, value: Prefs[Key] | null) => void; compact?: boolean;
  } = $props();

  type Row = { key: Key; label: string; hint?: string; options?: [string, string][]; when?: (at: (key: Key) => unknown) => boolean };
  const groups: { name: string; rows: Row[] }[] = [
    { name: "Turning the page", rows: [
      { key: "turnBy", label: "A page is turned by", options: [["both", "Tap or drag"], ["tap", "Tap"], ["drag", "Drag"]],
        hint: "A pedal and the keys always turn." },
      { key: "zones", label: "A tap turns", options: [["edges", "At the sides"], ["right", "Right half"], ["bottom", "At the bottom"]],
        hint: "Sides: the right 30% goes on, the left 30% back. Right half: the whole right half goes on, the left edge back. Bottom: the bottom third goes on, the left side above it back. Anywhere else shows the bar.",
        when: (at) => at("turnBy") !== "drag" },
      { key: "step", label: "A turn moves", options: [["page", "A screenful"], ["part", "Part of a page"], ["one", "One page of two"]],
        hint: "Part of a page: the top of the next page is laid over this one first, so the bottom can still be read. One page of two: side by side, the right page moves to the left." },
      { key: "part", label: "How much of the next page", hint: "The dashed line on the page shows where it cuts.", when: (at) => at("step") === "part" },
      { key: "snap", label: "Cut between two lines of music", options: [["true", "Yes"], ["false", "Exactly there"]],
        hint: "On the engraving the cut moves a little, up to an eighth of the page, to miss the staves. On a scan nothing knows where the staves are and the cut is exactly where it was set.",
        when: (at) => at("step") === "part" },
      { key: "animation", label: "A turn is shown", options: [["none", "At once"], ["slide", "Sliding"], ["fade", "Fading"]],
        hint: "At once is the fastest. Sliding follows a finger that drags the page. Either animation takes about a sixth of a second before the new page stands still." },
    ] },
    { name: "The page", rows: [
      { key: "paper", label: "Paper", options: [["white", "White"], ["warm", "Warm"], ["night", "Night"]] },
      { key: "surround", label: "Around the page", options: [["theme", "As the app"], ["black", "Black"], ["paper", "As the paper"], ["custom", "A colour"]] },
      { key: "surroundColour", label: "That colour", when: (at) => at("surround") === "custom" },
      { key: "margin", label: "Margin round the page", options: [["none", "None"], ["small", "Small"], ["large", "Large"]] },
    ] },
    { name: "What is shown", rows: [
      { key: "surface", label: "A piece opens on", options: [["last", "As last time"], ["score", "The engraving"], ["scan", "The scan"]],
        hint: "As last time is what this device showed it as. A piece with only one of the two opens on what it has." },
      { key: "two", label: "Lying down", options: [["true", "Two pages"], ["false", "One page"]], hint: "Two pages side by side when the screen is wider than it is tall." },
      { key: "fit", label: "Fit", options: [["page", "Whole page"], ["width", "Page width"]] },
      { key: "profile", label: "Print", options: [["page", "Normal"], ["large", "Large"], ["wide", "Wide"]],
        hint: "The engraving only. Large is the same sheet with bigger notes; Wide is laid out a screenful at a time for a screen lying down." },
      { key: "doubts", label: "Mark doubtful bars", options: [["true", "Yes"], ["false", "No"]], hint: "Bars with a doubt still open, on the engraving." },
    ] },
    { name: "Printed round the music", rows: [
      { key: "showTitle", label: "Title", options: [["true", "Shown"], ["false", "Hidden"]],
        hint: "On the engraving only, as all of these. A scan shows what was scanned." },
      { key: "showSubtitle", label: "Subtitle", options: [["true", "Shown"], ["false", "Hidden"]] },
      { key: "showComposer", label: "Composer", options: [["true", "Shown"], ["false", "Hidden"]] },
      { key: "showArranger", label: "Arranger", options: [["true", "Shown"], ["false", "Hidden"]] },
      { key: "showPart", label: "Instrument or part name", options: [["true", "Shown"], ["false", "Hidden"]], hint: "The name at the top left of the first page. The name beside the first staff stays." },
      { key: "showMovement", label: "Movement titles", options: [["true", "Shown"], ["false", "Hidden"]] },
      { key: "movements", label: "A movement starts", options: [["source", "As in the piece"], ["page", "On a new page"], ["run", "On the same page"]],
        hint: "As in the piece: on a new page where the piece itself turns the page there. A piece that does not say where its movements are is printed the same whichever is chosen." },
    ] },
    { name: "Set lists", rows: [
      { key: "card", label: "A card before each piece", options: [["true", "Yes"], ["false", "No"]],
        hint: "The card shows the next piece's title and its note, and costs one turn. A piece with nothing to show always gets one." },
    ] },
    { name: "Pedal and screen", rows: [
      { key: "keys", label: "Keys that turn", options: [["all", "All of them"], ["pages", "Page Up / Down"], ["sideways", "← →"], ["updown", "↑ ↓"], ["space", "Space / Backspace"]],
        hint: "A pedal is a keyboard with two keys. All of them: either arrow pair, Page Up and Down, Space, Enter and Backspace." },
      { key: "keysSwap", label: "The two keys", options: [["false", "As they are"], ["true", "Swapped"]], hint: "Swapped: the key that goes on goes back, for a pedal that stands the other way round." },
      { key: "awake", label: "Keep the screen on", options: [["true", "Yes"], ["false", "No"]] },
    ] },
  ];

  const at = (key: Key) => rowAt(all, scope, key, context);
  const valueAt = (key: Key) => at(key).value;
  const isBool = (key: Key) => (CHOICES[key] as unknown) === "bool";
  function pick(key: Key, raw: string) {
    onset(key, (isBool(key) ? raw === "true" : raw) as Prefs[Key]);
  }
  const fromText = (level: Level) => (level === "built-in" || level === "common" ? "From common" : `From ${LEVEL_NAMES[level]}`);
  const backText = (level: Level) => (scope.level === "common" ? "Built-in again" : level === "setlist" ? "Use the set list's again" : "Use common again");
  const hereText = $derived(scope.level === "common" ? "Changed" : scope.level === "setlist" ? "Set for this set list" : "Set for this piece");
</script>

<div class="prefs" class:compact data-scope={scope.level}>
  {#each groups as group (group.name)}
    {@const rows = group.rows.filter((r) => !r.when || r.when(valueAt))}
    {#if rows.length}
      <div class="eyebrow">{group.name}</div>
      {#each rows as row (row.key)}
        {@const now = at(row.key)}
        <div class="row" data-setting={row.key} data-here={now.here} data-value={String(now.value)}>
          <div class="what">
            <div class="title">{row.label}</div>
            {#if row.hint}<div class="hint">{row.hint}</div>{/if}
          </div>
          <div class="ctl">
            {#if row.key === "part"}
              <input type="range" min="30" max="70" step="5" value={now.value as number} aria-label={row.label}
                oninput={(e) => onpreview?.(row.key, Number(e.currentTarget.value))}
                onchange={(e) => { onpreview?.(row.key, null); onset(row.key, Number(e.currentTarget.value)); }} />
              <output class="figure">{now.value}%</output>
            {:else if row.key === "surroundColour"}
              <input type="color" value={now.value as string} aria-label={row.label} onchange={(e) => onset(row.key, e.currentTarget.value)} />
              <output class="figure">{now.value}</output>
            {:else if row.options}
              <div class="seg" role="group" aria-label={row.label}>
                {#each row.options as [value, name] (value)}
                  <button class:on={String(now.value) === value} aria-pressed={String(now.value) === value} onclick={() => pick(row.key, value)}>{name}</button>
                {/each}
              </div>
            {/if}
          </div>
          <div class="src">
            {#if now.here}
              <span class="here">{hereText}</span>
              <button class="back" onclick={() => onset(row.key, undefined)}><RotateCcw size={15} strokeWidth={1.75} />{backText(now.otherwise)}</button>
            {:else if scope.level !== "common"}
              <span>{fromText(now.otherwise)}</span>
            {/if}
            {#if now.shadowed}
              <span class="shadow">{now.shadowed === "piece" ? "This piece has its own" : "This set list has its own"}, so this does not show here.</span>
            {/if}
          </div>
        </div>
      {/each}
    {/if}
  {/each}
</div>

<style>
  .prefs { display: flex; flex-direction: column; }
  .eyebrow { margin-top: var(--s4); }
  .eyebrow:first-child { margin-top: 0; }
  .row { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 6px var(--s4); align-items: center;
    padding: var(--s3) 0; border-bottom: 1px solid var(--line-soft); }
  .compact .row { grid-template-columns: minmax(0, 1fr); }
  .what { min-width: 0; }
  .title { color: var(--text-strong); font-size: var(--text-control); }
  .hint { font-size: var(--text-small); color: var(--text-dim); margin-top: 2px; }
  .ctl { display: flex; align-items: center; gap: var(--s2); min-width: 0; justify-self: end; max-width: 100%; }
  .compact .ctl { justify-self: start; }
  .seg { flex-wrap: wrap; max-width: 100%; }
  .seg button { min-height: 44px; padding: 0 14px; font-size: var(--text-control); }
  input[type="range"] { width: min(220px, 50vw); height: 44px; accent-color: var(--accent); }
  input[type="color"] { width: 56px; height: 44px; padding: 2px; border: 1px solid var(--line); border-radius: var(--r-ctl); background: var(--field); cursor: pointer; }
  .figure { font-family: var(--font-figure); font-size: var(--text-small); color: var(--text-muted); min-width: 4ch; }
  .src { grid-column: 1 / -1; display: flex; align-items: center; gap: var(--s2) var(--s3); flex-wrap: wrap; font-size: var(--text-small); color: var(--text-dim); min-height: 0; }
  .src:empty { display: none; }
  .here { color: var(--accent-text, var(--text)); font-weight: 600; }
  .shadow { color: var(--caution); }
  .back { display: inline-flex; align-items: center; gap: 6px; min-height: 44px; padding: 0 12px; border: 1px solid var(--line); border-radius: var(--r-ctl);
    background: transparent; color: var(--text); font: 500 var(--text-small) var(--font-ui); cursor: pointer; }
  .back:hover { background: var(--control-hover); }
  @media (max-width: 700px) {
    .row { grid-template-columns: minmax(0, 1fr); }
    .ctl { justify-self: start; }
  }
</style>

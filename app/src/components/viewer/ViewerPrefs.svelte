<script lang="ts">
  // The viewer's settings at one level: common, one set list, or one piece.
  // Every row shows the value in force at this level and says where it comes
  // from; a value set here can be given back to the level above with one tap.
  import { RotateCcw } from "@lucide/svelte";
  import {
    allWords, CHOICES, HEAD_KINDS, HEAD_PRESETS, headKeys, headPlaced, headRows, KEYS, LEVEL_NAMES, ownSheet, presetValues, rowAt,
    type AllPrefs, type HeadKind, type Key, type Level, type Overrides, type Prefs, type Scope,
  } from "../../lib/prefs";

  let { all, scope, context = {}, onset, onsetmany, onpreview, compact = false }: {
    all: AllPrefs; scope: Scope; context?: { setlist?: string | null; piece?: string | null };
    onset: (key: Key, value: Prefs[Key] | undefined) => void;
    onsetmany?: (values: Overrides) => void;
    onpreview?: (key: Key, value: Prefs[Key] | null) => void; compact?: boolean;
  } = $props();

  const own = ownSheet();
  const ratio = (s: { width: number; height: number }) => `${Math.round((160 * s.width) / s.height) / 10}:16`;

  // The head of the first page: one text is adjusted at a time, and a small
  // picture of the head shows where everything stands at this level.
  const HEAD_NAMES: Record<HeadKind, string> = { title: "Title", subtitle: "Subtitle", composer: "Composer", arranger: "Arranger", part: "Instrument", movement: "Movement" };
  let headKind = $state<HeadKind>("title");
  const places: [string, string][] = [["printed", "As printed"], ["left", "Left"], ["centre", "Middle"], ["right", "Right"]];
  const lines: [string, string][] = [["printed", "As printed"], ["1", "Top line"], ["2", "Second line"]];
  const sizes: [string, string][] = [["small", "Small"], ["normal", "Normal"], ["large", "Large"]];
  const headRowsOf = (kind: HeadKind): Row[] => {
    const k = headKeys(kind), mine = () => headKind === kind;
    return [
      { key: k.at, label: `${HEAD_NAMES[kind]}: across the page`, options: places, when: mine },
      { key: k.row, label: `${HEAD_NAMES[kind]}: line`, options: lines, when: mine,
        hint: "Two texts at the same place on a line go under each other." },
      { key: k.size, label: `${HEAD_NAMES[kind]}: size`, options: sizes, when: mine },
    ];
  };

  type Row = { key: Key; label: string; hint?: string; list?: boolean; options?: [string, string][]; when?: (at: (key: Key) => unknown) => boolean };
  const groups: { name: string; head?: boolean; words?: boolean; rows: Row[] }[] = [
    { name: "Turning the page", rows: [
      { key: "turnBy", label: "A page is turned by", options: [["both", "Tap or drag"], ["tap", "Tap"], ["drag", "Drag"]],
        hint: "A pedal and the keys always turn." },
      { key: "zones", label: "A tap turns", options: [["edges", "At the sides"], ["right", "Right half"], ["bottom", "At the bottom"]],
        hint: "Sides: the right 30% goes on, the left 30% back. Right half: the whole right half goes on, the left edge back. Bottom: the bottom third goes on, the left side above it back. Anywhere else shows the bar.",
        when: (at) => at("turnBy") !== "drag" },
      { key: "step", label: "A turn moves", options: [["page", "A screenful"], ["part", "Part of a page"], ["one", "One page of two"]],
        hint: "Part of a page: the top of the next page is laid over this one first, so the bottom can still be read. One page of two: side by side, the right page moves to the left." },
      { key: "part", label: "How much of the next page", hint: "The dashed line shows where it cuts.", when: (at) => at("step") === "part" },
      { key: "snap", label: "Cut between two lines of music", options: [["true", "Yes"], ["false", "Exactly there"]],
        hint: "On the reading the cut moves a little, up to an eighth of a page, to miss the staves. On the original nothing knows where the staves are and the cut is exactly where it was set.",
        when: (at) => at("step") === "part" },
      { key: "animation", label: "A turn is shown", options: [["none", "At once"], ["slide", "Sliding"], ["fade", "Fading"]],
        hint: "At once is the fastest. Sliding follows a finger that drags. Either animation takes about a sixth of a second before the new page stands still." },
    ] },
    { name: "Paper and margins", rows: [
      { key: "paper", label: "Paper", options: [["white", "White"], ["warm", "Warm"], ["night", "Night"]] },
      { key: "surround", label: "Around the paper", options: [["theme", "As the app"], ["black", "Black"], ["paper", "As the paper"], ["custom", "A colour"]] },
      { key: "surroundColour", label: "That colour", when: (at) => at("surround") === "custom" },
      { key: "margin", label: "Margin", options: [["none", "None"], ["small", "Small"], ["large", "Large"]] },
    ] },
    { name: "What is shown", rows: [
      { key: "surface", label: "A piece opens on", options: [["last", "As last time"], ["score", "The reading"], ["scan", "The original"]],
        hint: "As last time is what this device showed it as. A piece with only one of the two opens on what it has." },
      { key: "two", label: "Lying down", options: [["true", "Two pages"], ["false", "One page"]], hint: "Two pages side by side when the screen is wider than it is tall." },
      { key: "fit", label: "Fit", options: [["page", "Whole page"], ["width", "Page width"]] },
      { key: "profile", label: "Paper shape", list: true,
        options: [["10x16", "10:16"], ["9x16", "9:16"], ["3x4", "3:4"], ["page", "A4"], ["letter", "Letter"], ["wide", "16:10, lying down"], ["screen", own ? `Each device's own screen (here ${ratio(own)})` : "Each device's own screen (A4 on a computer)"], ["window", "Dynamic"]],
        hint: "The reading only. A shape gives the same pages on every device, whichever way it is held. Each device's own screen differs from one device to the next. Dynamic lays the pages out again for the space there is, also when the device is turned." },
      { key: "print", label: "Print size", options: [["normal", "Normal"], ["large", "Large"]], hint: "The reading only. Large is 1.4 times the size, with fewer bars on a page." },
      { key: "doubts", label: "Mark doubtful bars", options: [["true", "Yes"], ["false", "No"]], hint: "Bars with a doubt still open, on the reading." },
    ] },
    { name: "Printed round the music", rows: [
      { key: "showTitle", label: "Title", options: [["true", "Shown"], ["false", "Hidden"]],
        hint: "On the reading only, as all of these. The original shows what it prints." },
      { key: "showSubtitle", label: "Subtitle", options: [["true", "Shown"], ["false", "Hidden"]] },
      { key: "showComposer", label: "Composer", options: [["true", "Shown"], ["false", "Hidden"]] },
      { key: "showArranger", label: "Arranger", options: [["true", "Shown"], ["false", "Hidden"]] },
      { key: "showPart", label: "Instrument or part name", options: [["true", "Shown"], ["false", "Hidden"]], hint: "The name at the top left of the first page. The name beside the first staff stays." },
      { key: "instruments", label: "Several instruments", options: [["lines", "One on each line"], ["comma", "On one line"]],
        hint: "Where the part's name lists more than one, with commas between.", when: (at) => at("showPart") === true },
      { key: "showMovement", label: "Movement titles", options: [["true", "Shown"], ["false", "Hidden"]] },
      { key: "rests", label: "Empty bars in a row", options: [["source", "As in the piece"], ["joined", "One multi-bar rest"]],
        hint: "One multi-bar rest: two or more empty bars after one another are printed as one sign with their number over it. A rehearsal mark, a repeat or another time signature begins a new one." },
      { key: "restStyle", label: "Multi-bar rests", options: [["bar", "A bar with the number"], ["signs", "Rest signs"]],
        hint: "A bar with the number: a thick line with how many bars over it, however long the rest. Rest signs: a rest of two, three or four bars is drawn with the small blocks between the staff lines, and a longer one as the bar." },
      { key: "movements", label: "A movement starts", options: [["source", "As in the piece"], ["page", "On a new page"], ["run", "On the same page"]],
        hint: "As in the piece: on a new page where the piece itself turns the page there. A piece that does not say where its movements are is printed the same whichever is chosen." },
    ] },
    { name: "Words beside the music", words: true, rows: [
      { key: "showTempo", label: "Tempos", options: [["true", "Shown"], ["false", "Hidden"]],
        hint: "Tempo words, metronome marks, rit. and accel. On the reading only, as all of these." },
      { key: "showExpression", label: "How to play", options: [["true", "Shown"], ["false", "Hidden"]],
        hint: "Every other word over or under the staff. D.C., D.S., Fine and Coda are always shown, and so are rehearsal letters and dynamics." },
      { key: "showInstrument", label: "Changes of instrument", options: [["true", "Shown"], ["false", "Hidden"]] },
      { key: "texts", label: "They stand", options: [["printed", "As in the piece"], ["above", "Above the staff"], ["below", "Below the staff"]],
        hint: "How to play and changes of instrument. A tempo always stands above.",
        when: (at) => at("showExpression") === true || at("showInstrument") === true },
    ] },
    { name: "Where the headings are put", head: true, rows: HEAD_KINDS.flatMap(headRowsOf) },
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
  // The head as this level has it: every setting's value in force here.
  const shownHere = $derived(Object.fromEntries(KEYS.map((key) => [key, rowAt(all, scope, key, context).value])) as unknown as Prefs);
  const preview = $derived(headRows(shownHere));
  const placed = $derived(headPlaced(shownHere));
  const preset = (name: keyof typeof HEAD_PRESETS) => many(presetValues(name));
  function many(values: Overrides) {
    if (onsetmany) onsetmany(values);
    else for (const [key, value] of Object.entries(values)) onset(key as Key, value as Prefs[Key]);
  }
  const hereText = $derived(scope.level === "common" ? "Changed" : scope.level === "setlist" ? "Set for this set list" : "Set for this piece");
</script>

<div class="prefs" class:compact data-scope={scope.level}>
  {#each groups as group (group.name)}
    {@const rows = group.rows.filter((r) => !r.when || r.when(valueAt))}
    {#if rows.length}
      <div class="eyebrow">{group.name}</div>
      {#if group.head}
        <div class="headbox">
          <div class="head" data-head-preview data-lines={preview.length} data-placed={placed} aria-label="The head of the first page as it is set here">
            {#each preview as row, n (n)}
              <div class="hline">
                {#each ["left", "centre", "right"] as const as side (side)}
                  <div class="hcell {side}">
                    {#each row.filter((i) => i.at === side) as item (item.kind)}
                      <button class="htext" class:on={headKind === item.kind} data-kind={item.kind} data-at={item.at} data-line={n + 1}
                        style:font-size="{(11 * item.lines).toFixed(1)}px" onclick={() => (headKind = item.kind)}>{HEAD_NAMES[item.kind]}</button>
                    {/each}
                  </div>
                {/each}
              </div>
            {/each}
            {#if !preview.length}<div class="hnone">Every heading is hidden.</div>{/if}
            <div class="hstaff" aria-hidden="true"></div>
          </div>
          <p class="hint">{placed ? "The first page of the reading is drawn like this." : "Nothing is placed: the first page is drawn as the piece has it, which is usually like this."} Tap a text to adjust it.</p>
          <div class="presets">
            {#each Object.entries(HEAD_PRESETS) as [id, one] (id)}
              <button class="back" data-preset={id} title={one.hint} onclick={() => preset(id as keyof typeof HEAD_PRESETS)}>{one.name}</button>
            {/each}
          </div>
          <div class="seg kinds" role="group" aria-label="The text to adjust">
            {#each HEAD_KINDS as kind (kind)}
              <button class:on={headKind === kind} aria-pressed={headKind === kind} data-head-kind={kind} onclick={() => (headKind = kind)}>{HEAD_NAMES[kind]}</button>
            {/each}
          </div>
        </div>
      {/if}
      {#if group.words}
        <div class="presets">
          <button class="back" data-words="all" onclick={() => many(allWords(true))}>Show all</button>
          <button class="back" data-words="none" onclick={() => many(allWords(false))}>Hide all</button>
        </div>
      {/if}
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
            {:else if row.options && row.list}
              <select class="field list" value={String(now.value)} aria-label={row.label} onchange={(e) => pick(row.key, e.currentTarget.value)}>
                {#each row.options as [value, name] (value)}<option {value}>{name}</option>{/each}
              </select>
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
  .list { min-height: 44px; max-width: 100%; }
  .seg { flex-wrap: wrap; max-width: 100%; }
  .seg button { min-height: 44px; padding: 0 14px; font-size: var(--text-control); }
  input[type="range"] { width: min(220px, 50vw); height: 44px; accent-color: var(--accent); }
  input[type="color"] { width: 56px; height: 44px; padding: 2px; border: 1px solid var(--line); border-radius: var(--r-ctl); background: var(--field); cursor: pointer; }
  .figure { font-family: var(--font-figure); font-size: var(--text-small); color: var(--text-muted); min-width: 4ch; }
  .src { grid-column: 1 / -1; display: flex; align-items: center; gap: var(--s2) var(--s3); flex-wrap: wrap; font-size: var(--text-small); color: var(--text-dim); min-height: 0; }
  .src:empty { display: none; }
  .headbox { display: flex; flex-direction: column; gap: var(--s2); padding: var(--s2) 0; }
  .head { background: #fff; color: #111; border: 1px solid var(--line); border-radius: var(--r-ctl); padding: 10px 12px 0; max-width: 520px;
    font-family: Georgia, "Times New Roman", serif; }
  .hline { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 4px; align-items: start; }
  .hcell { display: flex; flex-direction: column; min-width: 0; }
  .hcell.left { align-items: flex-start; } .hcell.centre { align-items: center; } .hcell.right { align-items: flex-end; }
  .htext { background: transparent; border: 0; padding: 1px 3px; margin: 0; color: inherit; font-family: inherit; line-height: 1.2; cursor: pointer;
    border-radius: 3px; white-space: nowrap; }
  .htext.on { outline: 2px solid var(--accent); }
  .hnone { font: var(--text-small) var(--font-ui); color: #666; }
  .hstaff { height: 22px; margin: 10px 0 8px; background: repeating-linear-gradient(to bottom, #333 0 1px, transparent 1px 5px); background-size: 100% 21px; background-repeat: no-repeat; }
  .presets { display: flex; gap: var(--s2); flex-wrap: wrap; }
  .eyebrow + .presets { margin-top: var(--s2); }
  .kinds button { padding: 0 10px; }
  .here { color: var(--accent-text, var(--text)); font-weight: 600; }
  .shadow { color: var(--caution); }
  .back { display: inline-flex; align-items: center; gap: 6px; min-height: 44px; padding: 0 12px; border: 1px solid var(--line); border-radius: var(--r-ctl);
    background: transparent; color: var(--text); font: 500 var(--text-small) var(--font-ui); cursor: pointer; }
  :global(:where(html:not(.tablet))) .back:hover { background: var(--control-hover); }
  @media (max-width: 700px) {
    .row { grid-template-columns: minmax(0, 1fr); }
    .ctl { justify-self: start; }
  }
</style>

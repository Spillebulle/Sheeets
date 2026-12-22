<script lang="ts">
  // The viewer's settings at one level: common, one set list, or one piece.
  // Every row shows the value in force at this level and says in words where
  // it comes from: set here, or from common or the set list.  A value set at a
  // set list or a piece has an inherit button that names where the value will
  // come from instead.  At common there is nothing above to inherit from, and
  // a value stays as it was chosen.
  //
  // The groups sit in four tabs (`lib/tabs.ts`), one shown at a time; the
  // tab is remembered on the device, and a tab holding something set at this
  // level carries the same dot as a row set here.  The level's own line and
  // the tabs stay at the top while the rows scroll.
  import { flushSync, untrack } from "svelte";
  import { inSlices } from "../../lib/quiet";
  import { following } from "../../lib/after.svelte";
  import Tabs from "../Tabs.svelte";
  import Dropdown from "../Dropdown.svelte";
  import Slider from "../Slider.svelte";
  import Toggle from "../Toggle.svelte";
  import { GROUP_KEYS, loadTab, PREF_TAB_IDS, PREF_TAB_KEY, PREF_TABS, saveTab, TAB_KEYS, tabsSetHere, type PrefTab } from "../../lib/tabs";
  import {
    allWords, BUILT_IN, CHOICES, HEAD_KINDS, HEAD_PRESETS, headKeys, headPlaced, headRows, inheritAll, KEYS, levelOf, levelRows, ownSheet, ownWords,
    presetValues, printWords, shadowOf, sourceOf, type AllPrefs, type Context, type HeadKind, type Key, type Overrides, type Prefs, type Scope,
  } from "../../lib/prefs";

  let { all, scope, context = {}, onset, onsetmany, onpreview }: {
    all: AllPrefs; scope: Scope; context?: Context;
    onset: (key: Key, value: Prefs[Key] | undefined) => void;
    onsetmany?: (values: Overrides) => void;
    onpreview?: (key: Key, value: Prefs[Key] | null) => void;
  } = $props();

  const own = ownSheet();
  const ratio = (s: { width: number; height: number }) => `${Math.round((160 * s.width) / s.height) / 10}:16`;

  // A row is a toggle where the setting is yes or no, a segmented control
  // where its few values fit side by side, a list where they do not.
  type Row = { key: Key; label: string; hint?: string; list?: boolean; options?: [string, string][]; when?: (at: (key: Key) => unknown) => boolean };
  type Group = { name: string; note?: string; head?: boolean; words?: boolean; rows: Row[] };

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
      { key: k.show, label: `${HEAD_NAMES[kind]}: shown`, when: mine,
        hint: kind === "part" ? "The name at the top left of the first page. The name beside the first staff stays." : undefined },
      ...(kind === "part" ? [{ key: "instruments" as Key, label: "Several instruments", options: [["lines", "One on each line"], ["comma", "On one line"]] as [string, string][],
        hint: "Where the part's name lists more than one, with commas between.", when: (at: (key: Key) => unknown) => mine() && at("showPart") === true }] : []),
      { key: k.at, label: `${HEAD_NAMES[kind]}: across the page`, options: places, when: mine },
      { key: k.row, label: `${HEAD_NAMES[kind]}: line`, options: lines, when: mine,
        hint: "Two texts at the same place on a line go under each other." },
      { key: k.size, label: `${HEAD_NAMES[kind]}: size`, options: sizes, when: mine },
    ];
  };

  // The most used first: how pages are laid out and turned, then their
  // colours, then what is printed on the reading, then the rest.
  const groups: Group[] = [
    { name: "Layout", rows: [
      { key: "surface", label: "A piece opens on", options: [["last", "As last time"], ["score", "The reading"], ["scan", "The original"]],
        hint: "As last time is what this device showed it as. A piece with only one of the two opens on what it has." },
      { key: "two", label: "Two pages when lying down", hint: "Side by side, when the screen is wider than it is tall." },
      { key: "fit", label: "Fit", options: [["page", "Whole page"], ["width", "Page width"]] },
      { key: "profile", label: "Paper shape", list: true,
        options: [["10x16", "10:16"], ["9x16", "9:16"], ["3x4", "3:4"], ["page", "A4"], ["letter", "Letter"], ["wide", "16:10, lying down"], ["screen", own ? `Each device's own screen (here ${ratio(own)})` : "Each device's own screen (A4 on a computer)"], ["window", "Dynamic"]],
        hint: "The reading only. A shape gives the same pages on every device, whichever way it is held. Dynamic lays the pages out again for the space there is." },
      { key: "print", label: "Print size", hint: "The reading only. Larger print puts fewer bars on a page. The pages are drawn again once, when you let go." },
      { key: "margin", label: "Margin", options: [["none", "None"], ["small", "Small"], ["large", "Large"]] },
    ] },
    { name: "Turning the page", rows: [
      { key: "turnBy", label: "A page is turned by", options: [["both", "Tap or drag"], ["tap", "Tap"], ["drag", "Drag"]],
        hint: "A pedal and the keys always turn." },
      { key: "zones", label: "A tap turns", options: [["edges", "At the sides"], ["right", "Right half"], ["bottom", "At the bottom"]],
        hint: "Sides: the right 30% goes on, the left 30% back. Right half: the right half goes on, the left edge back. Bottom: the bottom third goes on, the left side above it back. Anywhere else shows the bar.",
        when: (at) => at("turnBy") !== "drag" },
      { key: "step", label: "A turn moves", options: [["page", "A screenful"], ["part", "Part of a page"], ["one", "One page of two"]],
        hint: "Part of a page: the top of the next page is laid over this one first, so the bottom can still be read. One page of two: side by side, the right page moves to the left." },
      { key: "part", label: "How much of the next page", hint: "The dashed line shows where it cuts.", when: (at) => at("step") === "part" },
      { key: "snap", label: "Cut between two lines of music",
        hint: "On the reading the cut moves up to an eighth of a page to miss the staves. Off, and on the original, it is exactly where it was set.",
        when: (at) => at("step") === "part" },
      { key: "animation", label: "A turn is shown", options: [["none", "At once"], ["slide", "Sliding"], ["fade", "Fading"]],
        hint: "At once is the fastest. Sliding follows a finger that drags. Either animation takes about a sixth of a second." },
    ] },
    { name: "Pedal and keys", rows: [
      { key: "keys", label: "Keys that turn", list: true,
        options: [["all", "All of them"], ["pages", "Page Up and Page Down"], ["sideways", "Left and right arrows"], ["updown", "Up and down arrows"], ["space", "Space and Backspace"]],
        hint: "A pedal is a keyboard with two keys. All of them: either pair of arrows, Page Up and Down, Space, Enter and Backspace." },
      { key: "keysSwap", label: "Swap the two keys", hint: "The key that goes on goes back, for a pedal that stands the other way round." },
    ] },
    { name: "Paper and colours", rows: [
      { key: "paper", label: "Paper", options: [["white", "White"], ["warm", "Warm"], ["night", "Night"]] },
      { key: "surround", label: "Around the paper", options: [["theme", "As the app"], ["black", "Black"], ["paper", "As the paper"], ["custom", "A colour"]] },
      { key: "surroundColour", label: "That colour", when: (at) => at("surround") === "custom" },
    ] },
    { name: "Headings", head: true, note: "On the reading only. The original shows what it prints.", rows: HEAD_KINDS.flatMap(headRowsOf) },
    { name: "Words beside the music", words: true, note: "On the reading only. D.C., D.S., Fine, Coda, rehearsal letters and dynamics are always shown.", rows: [
      { key: "showTempo", label: "Tempos", hint: "Tempo words, metronome marks, rit. and accel." },
      { key: "showExpression", label: "How to play", hint: "Every other word over or under the staff." },
      { key: "showInstrument", label: "Changes of instrument" },
      { key: "texts", label: "They stand", options: [["printed", "As in the piece"], ["above", "Above the staff"], ["below", "Below the staff"]],
        hint: "How to play and changes of instrument. A tempo always stands above.",
        when: (at) => at("showExpression") === true || at("showInstrument") === true },
    ] },
    { name: "Rests and movements", note: "On the reading only.", rows: [
      { key: "rests", label: "Empty bars in a row", options: [["source", "As in the piece"], ["joined", "One multi-bar rest"]],
        hint: "One multi-bar rest: empty bars after one another are one sign with their number over it. A rehearsal mark, a repeat or another time signature begins a new one." },
      { key: "restStyle", label: "Multi-bar rests", options: [["bar", "A bar with the number"], ["signs", "Rest signs"]],
        hint: "Rest signs: a rest of two, three or four bars is drawn with the small blocks between the staff lines, and a longer one as the bar." },
      { key: "movements", label: "A movement starts", options: [["source", "As in the piece"], ["page", "On a new page"], ["run", "On the same page"]],
        hint: "As in the piece: on a new page where the piece itself turns the page there." },
    ] },
    { name: "On the stand", rows: [
      { key: "doubts", label: "Mark doubtful bars", hint: "Bars with a doubt still open, on the reading." },
      { key: "card", label: "A card before each piece in a set list",
        hint: "It shows the next piece's title and its note, and costs one turn. A piece with nothing to show always gets one." },
      { key: "awake", label: "Keep the screen on" },
    ] },
  ];

  // Every row's value and source, worked out once each time a setting changes.
  const rows = $derived(levelRows(all, scope, context));
  const valueAt = (key: Key) => rows[key].value;
  const isBool = (key: Key) => (CHOICES[key] as unknown) === "bool";
  // The built-in value of a row, in the words the row's own control uses: it
  // is marked in the control, and named beside the row where it is not the
  // value (the rows with nothing to mark it in: a toggle, a colour).
  function builtInWord(row: Row): string {
    const built = BUILT_IN[row.key];
    if (row.key === "print") return printWords(built as number);
    if (row.key === "part") return `${built}%`;
    if (typeof built === "boolean") return built ? "on" : "off";
    return row.options?.find(([value]) => value === String(built))?.[1] ?? String(built);
  }
  function pick(key: Key, raw: string) {
    onset(key, (isBool(key) ? raw === "true" : raw) as Prefs[Key]);
  }
  function many(values: Overrides) {
    if (onsetmany) onsetmany(values);
    else for (const [key, value] of Object.entries(values)) onset(key as Key, value as Prefs[Key]);
  }

  // The level as a whole: how much it sets, and inheriting all of it.
  const level = $derived(ownWords(scope.level, rows));
  function inheritEverything() {
    const say = `${level.inherit}? The ${level.count} settings set here are taken away.`;
    if (level.count > 1 && !confirm(say)) return;
    many(inheritAll(levelOf(all, scope)));
  }

  // The head as this level has it: every setting's value in force here.
  const shownHere = $derived(Object.fromEntries(KEYS.map((key) => [key, rows[key].value])) as unknown as Prefs);
  const preview = $derived(headRows(shownHere));
  const placed = $derived(headPlaced(shownHere));
  const setHere = (kind: HeadKind) => Object.values(headKeys(kind)).some((key) => rows[key].here) || (kind === "part" && rows.instruments.here);
  const preset = (name: keyof typeof HEAD_PRESETS) => many(presetValues(name));

  // The tab shown, and the tabs that hold something set at this level.
  let tab = $state<PrefTab>(loadTab(PREF_TAB_KEY, PREF_TAB_IDS, "layout"));
  function pickTab(id: PrefTab) { tab = id; saveTab(PREF_TAB_KEY, id); }
  const tabs = PREF_TABS.map((t) => ({ id: t.id, name: t.name, keys: TAB_KEYS[t.id].join(" ") }));
  const marked = $derived(tabsSetHere(rows));
  /** The groups shown: a frame behind their tab, which is marked at once. */
  const page = following(() => tab);
  const inTab = $derived(groups.filter((g) => PREF_TABS.find((t) => t.id === page.now)!.groups.includes(g.name)));
  // The rows go in a few at a time, those at the top first: a tab's all at once
  // held a press for 130 ms at x6 on the PC (2026-12-22).  Their place in the
  // tab, counted through its groups; as many as `made` are there.
  const FIRST = 3;
  let made = $state(FIRST);
  $effect.pre(() => {
    void page.now;                          // (a value chosen makes nothing again)
    const total = untrack(() => inTab.reduce((n, g) => n + g.rows.length, 0));
    made = FIRST;
    const steps = (function* () { for (let n = FIRST; n < total; n++) { yield; made = n + 1; flushSync(); } })();
    const run = untrack(() => inSlices(steps, { quiet: -1, budget: 12 }));
    return () => run.stop();
  });
  const whole = $derived(made >= inTab.reduce((n, g) => n + g.rows.length, 0));
  const before = $derived.by(() => { let n = 0; return new Map(inTab.map((g) => { const at = n; n += g.rows.length; return [g.name, at]; })); });
  const markSays = $derived(scope.level === "common" ? "Something in this tab is chosen here."
    : `Something in this tab is set for ${scope.level === "piece" ? "this piece" : "this set list"}.`);
  // Each group's rows are the settings `lib/tabs.ts` puts in it.
  if (import.meta.env.DEV) for (const g of groups) console.assert(g.rows.every((r) => GROUP_KEYS[g.name]?.includes(r.key)), `the group ${g.name} differs from lib/tabs.ts`);
</script>

<div class="prefs" data-whole={whole ? "1" : "0"} data-scope={scope.level} data-tab={tab}>
  <div class="top">
    {#if scope.level !== "common"}
      <div class="level" data-own={level.count}>
        <span>{level.says}</span>
        {#if level.inherit}<button class="small" data-inherit-all onclick={inheritEverything}>{level.inherit}</button>{/if}
      </div>
    {/if}
    <Tabs id="prefs" label="Groups of settings" {tabs} value={tab} onpick={pickTab} {marked} {markSays} />
  </div>
  <div class="panel" role="tabpanel" id="prefs-panel" aria-labelledby="prefs-tab-{tab}">
  <p class="note legend" data-legend><span class="ring" aria-hidden="true"></span> marks the built-in value.</p>
  {#each inTab as group (group.name)}
    {@const shown = group.rows.filter((r) => !r.when || r.when(valueAt)).slice(0, Math.max(0, made - before.get(group.name)!))}
    {#if shown.length}
      <section class="group" data-group={group.name}>
        <div class="eyebrow">{group.name}</div>
        {#if group.note}<p class="note">{group.note}</p>{/if}
        {#if group.head}
          <div class="headbox">
            <div class="head" data-head-preview data-lines={preview.length} data-placed={placed} aria-label="The head of the first page as it is set here">
              {#each preview as line, n (n)}
                <div class="hline">
                  {#each ["left", "centre", "right"] as const as side (side)}
                    <div class="hcell {side}">
                      {#each line.filter((i) => i.at === side) as item (item.kind)}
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
            <p class="note">{placed ? "The first page of the reading is drawn like this." : "Nothing is placed: the first page is drawn as the piece has it, usually like this."} Tap a text, or choose one below, to change it.</p>
            <div class="presets">
              <span class="note">Start from</span>
              {#each Object.entries(HEAD_PRESETS) as [id, one] (id)}
                <button class="small" data-preset={id} title={one.hint} onclick={() => preset(id as keyof typeof HEAD_PRESETS)}>{one.name}</button>
              {/each}
            </div>
            <div class="seg kinds" role="group" aria-label="The text to change">
              {#each HEAD_KINDS as kind (kind)}
                <button class:on={headKind === kind} aria-pressed={headKind === kind} data-head-kind={kind} onclick={() => (headKind = kind)}
                  title={setHere(kind) ? "Something of it is set at this level." : undefined}>{HEAD_NAMES[kind]}{#if setHere(kind)}<span class="dot set" aria-hidden="true"></span>{/if}</button>
              {/each}
            </div>
          </div>
        {/if}
        {#if group.words}
          <div class="presets">
            <button class="small" data-words="all" onclick={() => many(allWords(true))}>Show all</button>
            <button class="small" data-words="none" onclick={() => many(allWords(false))}>Hide all</button>
          </div>
        {/if}
        {#each shown as row (row.key)}
          {@const now = rows[row.key]}
          {@const source = sourceOf(scope.level, now)}
          {@const shadow = shadowOf(now.shadowed)}
          {@const toggle = isBool(row.key) && !row.options}
          <div class="row" class:toggle class:bare={!shadow && !row.hint} data-setting={row.key} data-here={now.here} data-value={String(now.value)}>
            <div class="what">
              <span class="title" id="pref-{row.key}">{row.label}</span>
              <span class="src" class:here={source.here} data-source={source.says}>{#if source.here}<span class="dot" aria-hidden="true"></span>{/if}{source.says}</span>
              {#if scope.level === "common" && source.here}
                <!-- As small as the tag beside it: a value chosen at common goes back to the built-in one. -->
                <button class="src revert" data-revert onclick={() => onset(row.key, undefined)}
                  title="Back to the built-in value: {builtInWord(row)}." aria-label="{row.label}: back to the built-in value, {builtInWord(row)}">Reset</button>
              {/if}
              {#if (toggle || row.key === "surroundColour") && now.value !== BUILT_IN[row.key]}
                <span class="was" data-built-in>Built-in: {builtInWord(row)}</span>
              {/if}
              {#if source.inherit}
                <button class="small inherit" data-inherit onclick={() => onset(row.key, undefined)}
                  title="Take this away from {scope.level === 'piece' ? 'this piece' : 'this set list'}, so it follows {source.inherit.replace('Inherit from ', '')} again.">{source.inherit}</button>
              {/if}
            </div>
            <div class="ctl">
              {#if toggle}
                <Toggle on={now.value === true} labelledby="pref-{row.key}" onchange={(on) => onset(row.key, on)} />
              {:else if row.key === "part"}
                <Slider min={30} max={70} step={5} value={now.value as number} mark={BUILT_IN.part} markWord="{BUILT_IN.part}%" format={(v) => `${v}%`} labelledby="pref-{row.key}"
                  onmove={(v) => onpreview?.(row.key, v)}
                  onchange={(v) => { onpreview?.(row.key, null); onset(row.key, v); }} />
              {:else if row.key === "print"}
                <!-- The pages are drawn when the knob is let go, not as it moves (the Slider says when). -->
                <Slider min={CHOICES.print[0]} max={CHOICES.print[1]} step={5} value={now.value as number} mark={BUILT_IN.print}
                  markWord="Built-in {printWords(BUILT_IN.print)}" format={printWords} labelledby="pref-{row.key}"
                  onchange={(v) => onset(row.key, v)} />
              {:else if row.key === "surroundColour"}
                <input type="color" value={now.value as string} aria-labelledby="pref-{row.key}" onchange={(e) => onset(row.key, e.currentTarget.value)} />
                <output class="figure">{now.value}</output>
              {:else if row.options && row.list}
                <Dropdown class="choices" value={String(now.value)} labelledby="pref-{row.key}" onpick={(v) => pick(row.key, v)}
                  options={row.options.map(([value, name]) => ({ value, label: `${name}${value === String(BUILT_IN[row.key]) ? " (built-in)" : ""}` }))} />
              {:else if row.options}
                <div class="seg" role="group" aria-labelledby="pref-{row.key}">
                  {#each row.options as [value, name] (value)}
                    {@const builtIn = value === String(BUILT_IN[row.key])}
                    <button class:on={String(now.value) === value} class:builtin={builtIn} aria-pressed={String(now.value) === value} onclick={() => pick(row.key, value)}
                      title={builtIn ? "Built-in" : undefined}>{name}{#if builtIn}<span class="ring" aria-hidden="true"></span><span class="sr">, built-in</span>{/if}</button>
                  {/each}
                </div>
              {/if}
            </div>
            {#if shadow || row.hint}
              <div class="notes">
                {#if shadow}<div class="shadow">{shadow}</div>{/if}
                {#if row.hint}<div class="hint">{row.hint}</div>{/if}
              </div>
            {/if}
          </div>
        {/each}
      </section>
    {/if}
  {/each}
  </div>
</div>

<style>
  /* Laid out by its own width, not the window's: the same rows are a page in
     Settings and a sheet about 380 px wide over the music in Play. */
  .prefs { display: flex; flex-direction: column; container-type: inline-size; }
  /* The level's line and the tabs, kept in sight while the rows scroll, on
     the fill of whatever holds them (the sheet sets --prefs-fill), and over
     its padding (--stick-top), so no row shows above them. */
  .top { position: sticky; top: var(--stick-top, 0); z-index: 2; display: flex; flex-direction: column; gap: var(--s2); padding: var(--s2) 0 var(--s3);
    background: var(--prefs-fill, var(--window)); }
  .panel { display: flex; flex-direction: column; gap: var(--s4); }
  .group { display: flex; flex-direction: column; }
  .group + .group { border-top: 1px solid var(--line-soft); padding-top: var(--s3); }
  .eyebrow { margin-bottom: var(--s1); }
  .note { margin: 0 0 var(--s1); font-size: var(--text-small); color: var(--text-dim); }

  .level { display: flex; align-items: center; flex-wrap: wrap; gap: var(--s2) var(--s3); color: var(--text-muted); font-size: var(--text-control); }

  /* One setting.  Narrow: the name and where its value comes from on one
     line, the control under it (a toggle beside it), the notes last.  Wide:
     the control at the right of the name. */
  .row { display: grid; grid-template-columns: minmax(0, 1fr) auto; grid-template-areas: "what what" "ctl ctl" "notes notes";
    gap: var(--s1) var(--s3); align-items: center; padding: var(--s2) 0; border-bottom: 1px solid var(--line-soft); min-height: var(--h-nav); }
  .row:last-child { border-bottom: 0; }
  .row.toggle { grid-template-areas: "what ctl" "notes notes"; }
  .row.toggle.bare { grid-template-areas: "what ctl"; }
  @container (min-width: 560px) {
    .row, .row.toggle { grid-template-areas: "what ctl" "notes ctl"; }
    .row.bare { grid-template-areas: "what ctl"; }
  }
  .what { grid-area: what; display: flex; align-items: center; flex-wrap: wrap; gap: var(--s1) var(--s2); min-width: 0; }
  .ctl { grid-area: ctl; display: flex; align-items: center; gap: var(--s2); min-width: 0; max-width: 100%; justify-self: stretch; }
  .row.toggle .ctl { justify-self: end; }
  @container (min-width: 560px) { .ctl { justify-self: end; } }
  .notes { grid-area: notes; display: flex; flex-direction: column; gap: 2px; min-width: 0; }
  .title { color: var(--text-strong); font-size: var(--text-control); }
  .hint { font-size: var(--text-small); color: var(--text-dim); }
  .shadow { font-size: var(--text-small); color: var(--caution); }

  /* Where the value comes from, always in words.  Set at this level: a filled
     tag with a small accent mark.  Inherited or built in: plain dim words. */
  .src { display: inline-flex; align-items: center; gap: var(--s1); font-size: var(--text-small); color: var(--text-dim); white-space: nowrap; }
  .src.here { padding: 0 var(--s2); border: 1px solid var(--line); border-radius: var(--r-tight); background: var(--selected-fill, var(--control)); color: var(--text-strong); }
  .dot { background: var(--accent); }
  /* Reset: the same tag in size (padding, border, type) as Chosen, with nothing
     filled, so it is read as a button.  On a touch screen its hit area reaches
     a finger's height without the tag growing. */
  .revert { position: relative; background: transparent; color: var(--text-muted); border: 1px solid var(--line); border-radius: var(--r-tight); padding: 0 var(--s2);
    font: inherit; font-size: var(--text-small); cursor: pointer; }
  .revert::after { content: ""; position: absolute; inset: calc(-1 * var(--s1)) calc(-1 * var(--s1)); }
  :global(html.tablet) .revert::after { inset: -10px calc(-1 * var(--s2)); }
  :global(:where(html:not(.tablet))) .revert:hover { background: var(--control-hover); color: var(--text-strong); }
  .was { font-size: var(--text-small); color: var(--text-dim); white-space: nowrap; }
  /* The built-in value: a small ring in its segment, kept out of the accent (which says "set here"). */
  .ring { display: inline-block; flex: none; width: 5px; height: 5px; margin-left: var(--s1); border: 1px solid currentColor; border-radius: 50%; vertical-align: middle; opacity: .7; }
  .legend { display: flex; align-items: center; margin: 0; }
  .legend .ring { margin: 0 var(--s1) 0 0; }
  .sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
  .seg button { position: relative; }

  /* The controls: sized by the app's one rule (styles/app.css); here only how
     the segments share the width, full width when narrow. */
  .ctl .seg { display: flex; flex-wrap: wrap; flex: 1 1 auto; max-width: 100%; }
  .ctl .seg button { flex: 1 1 auto; }
  @container (min-width: 560px) { .ctl .seg { flex: 0 1 auto; } .ctl .seg button { flex: 0 1 auto; } }
  .ctl > :global(.choices) { height: auto; min-height: var(--h-field); max-width: 100%; }
  @container (min-width: 560px) { .ctl > :global(.choices) { width: auto; min-width: 200px; } }
  input[type="color"] { width: calc(1.5 * var(--h-button)); height: var(--h-button); padding: 2px; border: 1px solid var(--line); border-radius: var(--r-ctl); background: var(--field); cursor: pointer; }
  .figure { font-family: var(--font-figure); font-size: var(--text-small); color: var(--text-muted); min-width: 4ch; }

  /* The small buttons: inherit, a preset, show or hide all. */
  .small { display: inline-flex; align-items: center; min-height: var(--h-button); padding: 0 var(--s3); border: 1px solid var(--line); border-radius: var(--r-ctl);
    background: transparent; color: var(--text); font: 500 var(--text-small) var(--font-ui); cursor: pointer; white-space: nowrap; }
  :global(:where(html:not(.tablet))) .small:hover { background: var(--control-hover); }

  .headbox { display: flex; flex-direction: column; gap: var(--s2); padding: var(--s1) 0 var(--s2); }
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
  .presets { display: flex; align-items: center; gap: var(--s2); flex-wrap: wrap; }
  .presets .note { margin: 0; }
  .group > .presets { margin-bottom: var(--s1); }
  .kinds { display: flex; flex-wrap: wrap; }
  .kinds button { flex: 1 1 auto; }

  /* A finger needs taller targets than a pointer (house style 6.5). */
  :global(html.tablet) .row { min-height: var(--h-nav); }
  :global(html.tablet) .small, :global(html.tablet) .ctl > :global(.choices) { min-height: var(--h-nav); }
  :global(html.tablet) input[type="color"] { height: var(--h-nav); }
</style>

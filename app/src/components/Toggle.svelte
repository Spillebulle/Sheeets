<script lang="ts">
  // A setting that is yes or no (house style 7.8): one toggle for every
  // settings list in the app, so that none is drawn at a size of its own.
  // The pill is --w-toggle by --h-toggle; the button round it is as tall as
  // the controls beside it, and as a nav row on a touch screen.
  let { on, onchange, label, labelledby, disabled = false, title }: {
    on: boolean;
    onchange: (on: boolean) => void;
    /** Its name, where no text on the screen names it (`labelledby`). */
    label?: string;
    labelledby?: string;
    disabled?: boolean;
    title?: string;
  } = $props();
</script>

<button class="toggle" type="button" role="switch" aria-checked={on} aria-label={label} aria-labelledby={labelledby} {disabled} {title}
  onclick={() => onchange(!on)}><span class="pill"></span></button>

<style>
  .toggle { flex: none; min-height: var(--h-button); padding: 0 var(--s1); border: 0; background: transparent; display: inline-flex; align-items: center; cursor: pointer; }
  .toggle:disabled { opacity: .45; cursor: not-allowed; }
  :global(html.tablet) .toggle { min-height: var(--h-nav); }
  .pill { position: relative; width: var(--w-toggle); height: var(--h-toggle); border-radius: calc(var(--h-toggle) / 2); background: var(--rail);
    transition: background var(--t-hover) var(--ease); }
  .pill::after { content: ""; position: absolute; top: 2px; left: 2px; width: calc(var(--h-toggle) - 4px); height: calc(var(--h-toggle) - 4px); border-radius: 50%;
    background: var(--knob); box-shadow: var(--shadow-knob); transition: left var(--t-hover) var(--ease); }
  /* Held down: the pill itself, not the room round it (app.css has the look). */
  .toggle:global(.pressed) { box-shadow: none; }
  .toggle:global(.pressed) .pill { box-shadow: 0 0 0 4px color-mix(in srgb, var(--text) 18%, transparent); }
  .toggle[aria-checked="true"] .pill { background: var(--accent); }
  .toggle[aria-checked="true"] .pill::after { left: calc(var(--w-toggle) - var(--h-toggle) + 2px); }
</style>

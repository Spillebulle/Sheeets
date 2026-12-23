<script lang="ts">
  // What is being downloaded before it can sound, as far as it is: the
  // owner, 2026-12-23, "I never want to hear the wrong sound, it should then
  // show "Downloading..." with a progress bar instead".
  let { got, total, label = "Downloading…", compact = false }: { got: number; total: number; label?: string; compact?: boolean } = $props();
  const mb = (n: number) => (n / 1e6).toFixed(n < 1e7 ? 1 : 0);
  const share = $derived(total > 0 ? Math.min(1, got / total) : 0);
</script>

<div class="downloading" class:compact data-downloading aria-live="polite">
  <span class="what">{label}</span>
  <div class="track" role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(share * 100)}><span style:width={`${share * 100}%`}></span></div>
  <span class="figure">{mb(got)} of {mb(total)} MB</span>
</div>

<style>
  .downloading { display: flex; align-items: center; gap: var(--s2); font-size: var(--text-small); color: var(--text-muted); min-width: 0; }
  .what { color: var(--text); white-space: nowrap; }
  .track { flex: 1 1 160px; max-width: 240px; min-width: 80px; }
  .compact .track { flex-basis: 110px; }
  .figure { font-variant-numeric: tabular-nums; white-space: nowrap; }
</style>

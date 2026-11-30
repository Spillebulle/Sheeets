<script lang="ts">
  import { api } from "../lib/client.svelte";
  import { applyTheme, loadTheme, type Theme } from "../lib/theme";
  import { full, relative } from "../lib/time";

  type Device = {
    id: string; label: string; kind: string; created: number;
    last_seen: number | null; this: boolean;
  };

  const themes: { id: Theme; label: string }[] = [
    { id: "system", label: "System" }, { id: "dark", label: "Dark" }, { id: "light", label: "Light" },
  ];

  let theme: Theme = $state(loadTheme());
  let devices: Device[] = $state([]);
  let error = $state("");

  function choose(next: Theme) {
    theme = next;
    applyTheme(next);
  }

  async function load() {
    try {
      devices = await api.get<Device[]>("/api/devices");
    } catch (e) {
      error = (e as Error).message;
    }
  }
  $effect(() => { load(); });

  async function revoke(device: Device) {
    error = "";
    try {
      await api.del(`/api/devices/${device.id}`);
      await load();
    } catch (e) {
      error = (e as Error).message;
    }
  }
</script>

<h1>Settings</h1>
<p class="lede">Saved as you change them.</p>

<section>
  <div class="eyebrow">Appearance</div>
  <div class="setting">
    <div>
      <div class="title">Theme</div>
      <div class="hint">System follows the setting on this device.</div>
    </div>
    <div class="seg" role="group" aria-label="Theme">
      {#each themes as option (option.id)}
        <button class:on={theme === option.id} onclick={() => choose(option.id)}>{option.label}</button>
      {/each}
    </div>
  </div>
</section>

<section>
  <div class="eyebrow">Signed-in devices</div>
  {#if error}<p class="error">{error}</p>{/if}
  <div class="list card">
    {#each devices as device (device.id)}
      <div class="row">
        <div class="grow">
          <div class="title">
            {device.label}
            {#if device.this}<span class="badge">This device</span>{/if}
            {#if device.kind === "worker"}<span class="badge">Worker</span>{/if}
          </div>
          <div class="hint" title={full(device.last_seen)}>Last seen {relative(device.last_seen)}</div>
        </div>
        <button class="btn outline" onclick={() => revoke(device)}
          title={device.this ? "Signs this device out." : "Signs that device out. It must sign in again."}>
          Sign out
        </button>
      </div>
    {/each}
  </div>
</section>

<style>
  section { margin-top: var(--s5); max-width: 720px; display: flex; flex-direction: column; gap: var(--s2); }
  .setting {
    display: flex; align-items: center; justify-content: space-between; gap: var(--s4);
    padding: var(--s3) 0; border-bottom: 1px solid var(--line-soft);
  }
  .title { color: var(--text-strong); font-size: var(--text-control); display: flex; gap: 6px; align-items: center; }
  .hint { font-size: var(--text-small); color: var(--text-dim); }
  .list { overflow: hidden; }
  .row {
    display: flex; align-items: center; gap: var(--s3); min-height: var(--h-row);
    padding: 10px var(--s3); border-bottom: 1px solid var(--line-soft);
  }
  .row:last-child { border-bottom: 0; }
  .grow { flex: 1; min-width: 0; }
</style>

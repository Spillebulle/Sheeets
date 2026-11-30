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

  // A token for the developers' tools: it reads the pieces whose feedback was
  // sent and nothing else.  Shown once, here, and never again.
  let readerLabel = $state("");
  let readerToken = $state("");

  async function makeReader() {
    error = "";
    try {
      const made = await api.post<{ token: string }>("/api/feedback/tokens", { label: readerLabel.trim() || "Developer" });
      readerToken = made.token;
      readerLabel = "";
      await load();
    } catch (e) {
      error = (e as Error).message;
    }
  }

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
            {#if device.kind === "feedback"}<span class="badge">Feedback only</span>{/if}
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

<section>
  <div class="eyebrow">Developer access</div>
  <p class="hint">
    A feedback token lets the developers' tools download the pieces you chose to send from Proofread, and nothing else.
    It cannot read your library. It is listed above and can be signed out like any device.
  </p>
  <div class="maker">
    <input class="field" placeholder="A name for it, such as Claude on the desktop" bind:value={readerLabel} aria-label="A name for the token" />
    <button class="btn outline" onclick={makeReader}>Make a feedback token</button>
  </div>
  {#if readerToken}
    <p class="hint">Copy it now. It is not shown again.</p>
    <code class="token">{readerToken}</code>
  {/if}
</section>

<style>
  .maker { display: flex; gap: var(--s2); }
  .maker .field { flex: 1; }
  .token { display: block; padding: var(--s2) var(--s3); background: var(--field); border: 1px solid var(--line); border-radius: var(--r-ctl); font-family: var(--font-figure); font-size: var(--text-small); color: var(--text-strong); overflow-wrap: anywhere; user-select: all; }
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

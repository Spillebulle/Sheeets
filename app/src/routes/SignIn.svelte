<script lang="ts">
  import { api, leaveServer, server, session, shell, signIn } from "../lib/client.svelte";
  import { deviceLabel } from "../lib/device";

  let name = $state("");
  let password = $state("");
  let label = $state(deviceLabel());
  let error = $state("");
  let busy = $state(false);

  async function submit(event: SubmitEvent) {
    event.preventDefault();
    busy = true;
    error = "";
    try {
      const { token } = await api.post<{ token: string }>("/api/sessions", { name, password, label });
      signIn(token);
    } catch (e) {
      error = (e as Error).message;
    } finally {
      busy = false;
    }
  }
</script>

<main class="gate">
  <form class="card panel" onsubmit={submit}>
    <div class="head"><span class="mark"></span><h1>Sign in</h1></div>
    {#if session.notice}<p class="notice">{session.notice}</p>{/if}
    <label class="stack">Name<input class="field" bind:value={name} autocomplete="username" required /></label>
    <label class="stack">Password
      <input class="field" type="password" bind:value={password} autocomplete="current-password" required />
    </label>
    <label class="stack">This device<input class="field" bind:value={label} /></label>
    {#if error}<p class="error">{error}</p>{/if}
    <button class="btn primary" disabled={busy}>Sign in</button>
    {#if shell}
      <p class="where"><span>{server.base}</span>
        <button type="button" class="btn ghost" onclick={leaveServer}>Change server</button></p>
    {/if}
  </form>
</main>

<style>
  .gate { min-height: 100%; display: grid; place-items: center; padding: var(--s4); }
  .panel { width: min(400px, 100%); padding: var(--s5); display: flex; flex-direction: column; gap: var(--s3); }
  .head { display: flex; align-items: center; gap: 10px; }
  .mark { width: var(--mark); height: var(--mark); border-radius: 3px; background: var(--accent); }
  .notice { margin: 0; color: var(--caution); font-size: var(--text-control); }
  .btn { align-self: flex-start; }
  .where { margin: 0; display: flex; align-items: center; justify-content: space-between; gap: var(--s2); font-size: var(--text-small); color: var(--text-dim); border-top: 1px solid var(--line-soft); padding-top: var(--s3); }
  .where span { overflow-wrap: anywhere; min-width: 0; }
  .where .btn { flex: none; }
</style>

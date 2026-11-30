<script lang="ts">
  import { api, signIn } from "../lib/client.svelte";
  import { deviceLabel } from "../lib/device";

  let { ondone }: { ondone: () => void } = $props();
  let name = $state("");
  let password = $state("");
  let code = $state("");
  let error = $state("");
  let busy = $state(false);

  async function submit(event: SubmitEvent) {
    event.preventDefault();
    busy = true;
    error = "";
    try {
      const { token } = await api.post<{ token: string }>("/api/setup",
        { name, password, code, label: deviceLabel() });
      signIn(token);
      ondone();
    } catch (e) {
      error = (e as Error).message;
    } finally {
      busy = false;
    }
  }
</script>

<main class="gate">
  <form class="card panel" onsubmit={submit}>
    <div class="head"><span class="mark"></span><h1>Set up Sheeets</h1></div>
    <p class="lede">Create the account for this server. You sign in with it on every device.</p>
    <label class="stack">Setup code
      <input class="field" bind:value={code} autocomplete="off" spellcheck="false" required />
    </label>
    <p class="hint">The server prints it in its log when it starts without an account.</p>
    <label class="stack">Name<input class="field" bind:value={name} autocomplete="username" required /></label>
    <label class="stack">Password
      <input class="field" type="password" bind:value={password} autocomplete="new-password"
        minlength="10" required />
    </label>
    <p class="hint">At least 10 characters. This server can be reached from the internet, so choose one you do not use elsewhere.</p>
    {#if error}<p class="error">{error}</p>{/if}
    <button class="btn primary" disabled={busy}>Create account</button>
  </form>
</main>

<style>
  .gate { min-height: 100%; display: grid; place-items: center; padding: var(--s4); }
  .panel { width: min(400px, 100%); padding: var(--s5); display: flex; flex-direction: column; gap: var(--s3); }
  .head { display: flex; align-items: center; gap: 10px; }
  .mark { width: var(--mark); height: var(--mark); border-radius: 3px; background: var(--accent); }
  .hint { margin: 0; font-size: var(--text-small); color: var(--text-dim); }
  .btn { align-self: flex-start; }
</style>

<script lang="ts">
  import { onMount } from "svelte";
  import { api, leaveServer, route, server, session, shell } from "./lib/client.svelte";
  import { applyTheme, loadTheme, paintBars } from "./lib/theme";
  import { watch } from "./lib/updater.svelte";
  import TopBar from "./components/TopBar.svelte";
  import Sidebar from "./components/Sidebar.svelte";
  import BottomBar from "./components/BottomBar.svelte";
  import UpdateNotice from "./components/UpdateNotice.svelte";
  import Server from "./routes/Server.svelte";
  import Setup from "./routes/Setup.svelte";
  import SignIn from "./routes/SignIn.svelte";
  import Upload from "./routes/Upload.svelte";
  import Review from "./routes/Review.svelte";
  import Library from "./routes/Library.svelte";
  import Editor from "./routes/Editor.svelte";
  import Settings from "./routes/Settings.svelte";
  import Proofread from "./routes/Proofread.svelte";
  import Viewer from "./routes/Viewer.svelte";
  import Setlists from "./routes/Setlists.svelte";

  applyTheme(loadTheme());
  onMount(watch);
  onMount(() => {
    const dark = matchMedia("(prefers-color-scheme: dark)");
    paintBars();
    dark.addEventListener("change", paintBars);
    return () => dark.removeEventListener("change", paintBars);
  });

  let setupNeeded: boolean | null = $state(null);
  let unreachable = $state("");

  // In the app nothing is asked until there is a server to ask, and it is
  // asked again when the address changes.
  const waiting = $derived(shell && !server.base);
  let tries = $state(0);

  $effect(() => {
    void tries;
    if (waiting) return;
    setupNeeded = null;
    unreachable = "";
    const asked = server.base;
    api.get<{ needed: boolean }>("/api/setup")
      .then((r) => { if (asked === server.base) setupNeeded = r.needed; })
      .catch((e) => { if (asked === server.base) unreachable = e.message; });
  });
</script>

<!-- Before there is a library too: an app too old for its server is the one
     that needs it most. -->
{#if waiting || unreachable || setupNeeded || (setupNeeded === false && !session.token)}
  <div class="over"><UpdateNotice /></div>
{/if}

{#if waiting}
  <Server />
{:else if unreachable}
  <main class="gate">
    <div class="stuck">
      <p class="error">{unreachable}</p>
      {#if shell}
        <p class="hint">{server.base}</p>
        <div class="actions">
          <button class="btn primary" onclick={() => (tries += 1)}>Try again</button>
          <button class="btn outline" onclick={leaveServer}>Change server</button>
        </div>
      {/if}
    </div>
  </main>
{:else if setupNeeded === null}
  <main class="gate"></main>
{:else if setupNeeded}
  <Setup ondone={() => (setupNeeded = false)} />
{:else if !session.token}
  <SignIn />
{:else if route.parts[0] === "view" && route.parts[1]}
  {#key route.parts[1]}<Viewer pieceId={route.parts[1]} />{/key}
{:else if route.parts[0] === "play" && route.parts[1]}
  {#key route.parts.join("/")}<Viewer setlistId={route.parts[1]} start={Number(route.parts[2] ?? 0) || 0} />{/key}
{:else}
  <div class="shell">
    {#if route.parts[0] !== "edit"}<TopBar />{/if}
    {#if route.parts[0] !== "edit" && route.parts[0] !== "proof" && route.parts[0] !== "settings"}<UpdateNotice />{/if}
    <div class="body">
      {#if route.parts[0] !== "edit"}<Sidebar />{/if}
      <main class="content" class:editing={route.parts[0] === "edit"}>
        {#if route.parts[0] === "review"}
          <Review pieceId={route.parts[1] ?? ""} />
        {:else if route.parts[0] === "edit"}
          <Editor pieceId={route.parts[1] ?? ""} doubt={route.parts[2] ?? ""} />
        {:else if route.parts[0] === "proof"}
          <Proofread pieceId={route.parts[1] ?? ""} />
        {:else if route.parts[0] === "setlists"}
          <Setlists setlistId={route.parts[1] ?? ""} />
        {:else if route.parts[0] === "settings"}
          <Settings kind={route.parts[1] ?? ""} id={route.parts[2] ?? ""} />
        {:else if route.parts[0] === "upload"}
          <Upload />
        {:else}
          <Library />
        {/if}
      </main>
    </div>
    {#if route.parts[0] !== "edit"}<BottomBar />{/if}
  </div>
{/if}

<style>
  .gate { min-height: 100%; display: grid; place-items: center; padding: var(--s5); }
  .stuck { display: flex; flex-direction: column; align-items: center; gap: var(--s3); text-align: center; }
  .hint { margin: 0; font-size: var(--text-small); color: var(--text-dim); overflow-wrap: anywhere; }
  .actions { display: flex; gap: var(--s2); }
  .over { position: fixed; inset: 0 0 auto 0; z-index: 5; padding-top: env(safe-area-inset-top); }
  .shell { height: 100%; display: flex; flex-direction: column; }
  .body { flex: 1; display: flex; min-height: 0; }
  .content { flex: 1; overflow: auto; padding: var(--s5); min-width: 0; }
  @media (max-width: 1023px) { .content { padding: var(--s4); } }
  /* The editor has its own way back, and wants the room. */
  .content.editing { padding: var(--s3) var(--s4); }
  :global(html.tablet) .content.editing { padding: var(--s2); }
  @media (max-width: 1099px) { .content.editing { padding: var(--s2); } }
</style>

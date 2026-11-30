<script lang="ts">
  import { api, route, session } from "./lib/client.svelte";
  import { applyTheme, loadTheme } from "./lib/theme";
  import TopBar from "./components/TopBar.svelte";
  import Sidebar from "./components/Sidebar.svelte";
  import BottomBar from "./components/BottomBar.svelte";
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

  let setupNeeded: boolean | null = $state(null);
  let unreachable = $state("");

  $effect(() => {
    api.get<{ needed: boolean }>("/api/setup")
      .then((r) => { setupNeeded = r.needed; })
      .catch((e) => { unreachable = e.message; });
  });
</script>

{#if unreachable}
  <main class="gate"><p class="error">{unreachable}</p></main>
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
    <TopBar />
    <div class="body">
      {#if route.parts[0] !== "edit"}<Sidebar />{/if}
      <main class="content">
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
    <BottomBar />
  </div>
{/if}

<style>
  .gate { min-height: 100%; display: grid; place-items: center; padding: var(--s5); }
  .shell { height: 100%; display: flex; flex-direction: column; }
  .body { flex: 1; display: flex; min-height: 0; }
  .content { flex: 1; overflow: auto; padding: var(--s5); min-width: 0; }
  @media (max-width: 1023px) { .content { padding: var(--s4); } }
</style>

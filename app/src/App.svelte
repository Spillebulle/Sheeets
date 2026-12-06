<script lang="ts">
  import { onMount } from "svelte";
  import { api, leaveServer, replaceRoute, route, server, session, shell } from "./lib/client.svelte";
  import { pieceRoute, redirectOf } from "./lib/piece/route";
  import { applyTheme, loadTheme, paintBars } from "./lib/theme";
  import { watch } from "./lib/updater.svelte";
  import TopBar from "./components/TopBar.svelte";
  import Sidebar from "./components/Sidebar.svelte";
  import BottomBar from "./components/BottomBar.svelte";
  import UpdateNotice from "./components/UpdateNotice.svelte";
  import Server from "./routes/Server.svelte";
  import Setup from "./routes/Setup.svelte";
  import SignIn from "./routes/SignIn.svelte";
  import NewPiece from "./routes/NewPiece.svelte";
  import Upload from "./routes/Upload.svelte";
  import Review from "./routes/Review.svelte";
  import Library from "./routes/Library.svelte";
  import Settings from "./routes/Settings.svelte";
  import Proofread from "./routes/Proofread.svelte";
  import Piece from "./routes/Piece.svelte";
  import Setlists from "./routes/Setlists.svelte";

  // An old address leads to where the thing now lives, without a history entry.
  const moved = $derived.by(() => {
    const to = redirectOf(route.parts);
    // Task 14 takes these into Check; until then they open the 0.6.2 screens.
    if (to && (route.parts[0] === "review" || route.parts[0] === "proof") && route.parts[1]) return null;
    return to;
  });
  $effect.pre(() => { if (moved) replaceRoute(moved); });
  const piece = $derived(moved ? null : pieceRoute(route.parts));
  // One screen per piece and per set list: changing mode keeps it.
  const pieceKey = $derived(!piece ? "" : piece.kind === "piece" ? `piece:${piece.pieceId}` : `play:${piece.setlistId}`);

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
{:else if moved}
  <main class="gate"></main>
{:else if piece}
  {#key pieceKey}<Piece route={piece} />{/key}
{:else if route.parts[0] === "review" && route.parts[1]}
  {#key route.parts[1]}<Review pieceId={route.parts[1]} />{/key}
{:else if route.parts[0] === "proof" && route.parts[1]}
  {#key route.parts[1]}<Proofread pieceId={route.parts[1]} />{/key}
{:else}
  <div class="shell">
    <TopBar />
    {#if route.parts[0] !== "proof" && route.parts[0] !== "settings"}<UpdateNotice />{/if}
    <div class="body">
      <Sidebar />
      <main class="content">
        {#if route.parts[0] === "review"}
          <Review pieceId="" />
        {:else if route.parts[0] === "proof"}
          <Proofread pieceId="" />
        {:else if route.parts[0] === "setlists"}
          <Setlists setlistId={route.parts[1] ?? ""} />
        {:else if route.parts[0] === "settings"}
          <Settings kind={route.parts[1] ?? ""} id={route.parts[2] ?? ""} />
        {:else if route.parts[0] === "new"}
          <NewPiece />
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
  .stuck { display: flex; flex-direction: column; align-items: center; gap: var(--s3); text-align: center; }
  .hint { margin: 0; font-size: var(--text-small); color: var(--text-dim); overflow-wrap: anywhere; }
  .actions { display: flex; gap: var(--s2); }
  .over { position: fixed; inset: 0 0 auto 0; z-index: 5; padding-top: env(safe-area-inset-top); }
  .shell { height: 100%; display: flex; flex-direction: column; }
  .body { flex: 1; display: flex; min-height: 0; }
  .content { flex: 1; overflow: auto; padding: var(--s5); min-width: 0; }
  @media (max-width: 1023px) { .content { padding: var(--s4); } }
</style>

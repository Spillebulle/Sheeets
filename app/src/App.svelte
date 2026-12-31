<script lang="ts">
  import { onMount, untrack } from "svelte";
  import { api, leaveServer, replaceRoute, route, server, session, shell } from "./lib/client.svelte";
  import { takeCopy } from "./lib/early";
  import { copyAgain, link } from "./lib/offline/link.svelte";
  import { deviceFirst } from "./lib/first";
  import { pieceRoute, redirectOf } from "./lib/piece/route";
  import { screen, screenFailed } from "./lib/screens.svelte";
  import { applyTheme, loadTheme, paintBars } from "./lib/theme";
  import { watch } from "./lib/updater.svelte";
  import TopBar from "./components/TopBar.svelte";
  import Sidebar from "./components/Sidebar.svelte";
  import BottomBar from "./components/BottomBar.svelte";
  import UpdateNotice from "./components/UpdateNotice.svelte";
  import Server from "./routes/Server.svelte";
  import Setup from "./routes/Setup.svelte";
  import SignIn from "./routes/SignIn.svelte";
  import Library from "./routes/Library.svelte";

  // An old address leads to where the thing now lives, without a history entry.
  const moved = $derived(redirectOf(route.parts));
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

  // (the copy's answer at the start: the first thing drawn is then the screen itself)
  let known = takeCopy<{ needed: boolean }>("/api/setup")?.needed === false;
  let setupNeeded: boolean | null = $state(known ? false : null);
  let unreachable = $state("");

  // In the app nothing is asked until there is a server to ask, and it is
  // asked again when the address changes.
  const waiting = $derived(shell && !server.base);
  let tries = $state(0);

  $effect(() => {
    void tries;
    if (waiting) return;
    if (!known) setupNeeded = null;
    known = false;
    unreachable = "";
    const asked = server.base, had = untrack(() => link.here);
    // (an account that was there is there: the first screen does not wait to hear it again)
    deviceFirst<{ needed: boolean }>(api, "/api/setup")
      .then(async (r) => {
        const now = r.value.needed ? await r.later.catch(() => null) ?? r.value : r.value;
        if (asked !== server.base) return;
        setupNeeded = now.needed;
        r.later.then((n) => { if (n && asked === server.base) setupNeeded = n.needed; }, () => {});
      })
      .catch((e) => {
        if (asked !== server.base) return;
        // (asked past the copy, which has come since)
        if (!had && link.here) tries += 1; else unreachable = e.message;
      });
  });
  // The copy on the device came after the screen had given up on the server.
  $effect(() => { if (link.here) untrack(() => { if (unreachable) tries += 1; }); });

  let trying = $state(false);
  async function again() {
    trying = true;
    await copyAgain();
    trying = false;
    tries += 1;
  }
</script>

{#snippet coming()}
  {#if screenFailed()}
    <main class="gate">
      <div class="stuck">
        <p class="error">This screen could not be loaded.</p>
        <button class="btn primary" onclick={() => location.reload()}>Load the app again</button>
      </div>
    </main>
  {/if}
{/snippet}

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
        {#if link.amiss}<p class="hint">The copy of the library on this device could not be opened either.</p>{/if}
        <div class="actions">
          <button class="btn primary" disabled={trying} onclick={again}>Try again</button>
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
  {@const Piece = screen("piece")}
  {#if Piece}{#key pieceKey}<Piece route={piece} />{/key}{:else}{@render coming()}{/if}
{:else}
  <div class="shell">
    <TopBar />
    {#if route.parts[0] !== "settings"}<UpdateNotice />{/if}
    <div class="body">
      <Sidebar />
      <main class="content">
        {#if route.parts[0] === "review"}
          {@const Review = screen("review")}
          {#if Review}<Review />{:else}{@render coming()}{/if}
        {:else if route.parts[0] === "setlists"}
          {@const Setlists = screen("setlists")}
          {#if Setlists}<Setlists setlistId={route.parts[1] ?? ""} />{:else}{@render coming()}{/if}
        {:else if route.parts[0] === "settings"}
          {@const Settings = screen("settings")}
          {#if Settings}<Settings kind={route.parts[1] ?? ""} id={route.parts[2] ?? ""} />{:else}{@render coming()}{/if}
        {:else if route.parts[0] === "new"}
          {@const NewPiece = screen("new")}
          {#if NewPiece}<NewPiece />{:else}{@render coming()}{/if}
        {:else if route.parts[0] === "upload"}
          {@const Upload = screen("upload")}
          {#if Upload}<Upload />{:else}{@render coming()}{/if}
        {:else if route.parts[0] === "instruments"}
          <!-- loaded when first opened: nothing of it at the app's start -->
          {#await import("./routes/Instruments.svelte") then screen}<screen.default />{/await}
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
  .over { position: fixed; inset: 0 0 auto 0; z-index: 5; padding-top: var(--safe-top); }
  .shell { height: 100%; display: flex; flex-direction: column; }
  .body { flex: 1; display: flex; min-height: 0; }
  /* --stick-top: where a sticky head inside sticks, over the padding, so
     nothing scrolls past above it (the viewer settings' tabs). */
  .content { flex: 1; overflow: auto; padding: var(--s5); min-width: 0; --stick-top: calc(-1 * var(--s5)); }
  @media (max-width: 1023px) { .content { padding: var(--s4); --stick-top: calc(-1 * var(--s4)); } }
</style>

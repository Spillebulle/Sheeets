<script lang="ts">
  import { ArrowLeft } from "@lucide/svelte";
  import { api, leaveServer, server, shell, signOut, way } from "../lib/client.svelte";
  import { bytes, leaving, link, lookNow, refusalsSeen, setKeeping } from "../lib/offline/link.svelte";
  import { external } from "../lib/external";
  import UpdateNotice from "../components/UpdateNotice.svelte";
  import Measure from "../components/settings/Measure.svelte";
  import { check, setLook, update } from "../lib/updater.svelte";
  import sounds from "../lib/sounds.json";
  import { __version__ } from "../lib/version";
  import PrefsEditor from "../components/viewer/PrefsEditor.svelte";
  import { applyTheme, loadTheme, type Theme } from "../lib/theme";
  import { full, relative } from "../lib/time";
  import { loadSettings, saveSettings } from "../lib/viewer";

  type Device = {
    id: string; label: string; kind: string; created: number;
    last_seen: number | null; this: boolean;
  };

  // `#/settings/piece/<id>` and `#/settings/setlist/<id>`: the viewer's
  // settings for one piece or one set list, as a page of their own.
  let { kind = "", id = "" }: { kind?: string; id?: string } = $props();
  const one = $derived((kind === "piece" || kind === "setlist") && id ? { level: kind, id } as const : null);
  let name = $state("");
  $effect(() => {
    name = "";
    if (!one) return;
    api.get<{ title?: string; name?: string }>(one.level === "piece" ? `/api/pieces/${one.id}` : `/api/setlists/${one.id}`)
      .then((found) => { name = found.title ?? found.name ?? ""; }, (e) => { error = (e as Error).message; });
  });

  const themes: { id: Theme; label: string }[] = [
    { id: "system", label: "System" }, { id: "dark", label: "Dark" }, { id: "light", label: "Light" },
  ];

  let theme: Theme = $state(loadTheme());
  let devices: Device[] = $state([]);
  let whole = $state(loadSettings().full);
  function setWhole(on: boolean) {
    whole = on;
    saveSettings({ ...loadSettings(), full: on });
  }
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

  // The app only.  This device's token is the old server's: it is signed out
  // there if the server can be reached, and forgotten here either way.
  async function changeServer() {
    if (!leaving()) return;
    const mine = devices.find((d) => d.this);
    if (mine) await api.del(`/api/devices/${mine.id}`).catch(() => {});
    leaveServer();
  }

  async function revoke(device: Device) {
    error = "";
    if (device.this && !leaving()) return;
    try {
      await api.del(`/api/devices/${device.id}`);
      if (device.this) { signOut(); await way.forget(); return; }
      await load();
    } catch (e) {
      error = (e as Error).message;
    }
  }
</script>

{#if one}
  <a class="btn ghost back" href={one.level === "piece" ? "#/library" : `#/setlists/${one.id}`}><ArrowLeft size={16} strokeWidth={1.5} />{one.level === "piece" ? "Library" : "The set list"}</a>
  <h1>Viewer settings for {name || (one.level === "piece" ? "this piece" : "this set list")}</h1>
  <p class="lede">{one.level === "piece"
    ? "What is set here is for this piece only, wherever it is played, and wins over a set list's settings and the common ones. Everything else follows them."
    : "What is set here is in force while this set list is played, and wins over the common settings. A piece's own settings still win over these."}
    Each row says whether it is set here or where its value comes from, and its Inherit button takes it away again.
    Saved as you change them. <a href="#/settings">The common settings</a></p>
  {#if error}<p class="error">{error}</p>{/if}
  <section class="wide">{#key `${one.level}/${one.id}`}<PrefsEditor scope={one} />{/key}</section>
{:else}
<h1>Settings</h1>
<p class="lede">Saved as you change them.</p>

<section>
  <div class="eyebrow">About</div>
  <div class="setting">
    <div class="grow">
      <div class="title">Sheeets {__version__}</div>
      <div class="hint">{shell
        ? update.error && !update.release ? update.error
          : update.checking ? "Looking for a newer version."
          : update.release ? "There is a newer version."
          : update.checked ? "This is the newest version." : "Not looked for a newer version yet."
        : "There is an app for Windows, Linux and Android. It connects to this server."}</div>
    </div>
    {#if shell}<button class="btn outline" disabled={update.checking || update.stage !== "offered"} onclick={() => check(true)}>Look now</button>{/if}
    <a class="btn outline" href="https://github.com/Spillebulle/Sheeets/releases/latest" target="_blank"
      rel="noreferrer noopener" use:external>{shell ? "Releases" : "Get the app"}</a>
    <a class="btn ghost" href="https://github.com/Spillebulle/Sheeets" target="_blank"
      rel="noreferrer noopener" use:external title="The project's page on GitHub">GitHub</a>
  </div>
  <details class="setting sounds">
    <summary><span class="title">The sounds it plays with</span><span class="hint">Recordings of real instruments, given away by those who made them.</span></summary>
    <ul>
      {#each sounds.sources as one (one.name)}
        <li><a href={one.at} target="_blank" rel="noreferrer noopener" use:external>{one.name}</a> <span class="hint">{one.by}. {one.terms}.</span></li>
      {/each}
    </ul>
  </details>
  {#if shell}
    <UpdateNotice kept />
    <div class="setting">
      <div class="grow">
        <div class="title">Look for a new version when the app starts</div>
        <div class="hint">It asks GitHub, where the app is published, and says nothing about you or your music.</div>
      </div>
      <div class="seg" role="group" aria-label="Look for a new version when the app starts">
        <button class:on={update.look} aria-pressed={update.look} onclick={() => setLook(true)}>Yes</button>
        <button class:on={!update.look} aria-pressed={!update.look} onclick={() => setLook(false)}>No</button>
      </div>
    </div>
  {/if}
</section>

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
  <div class="eyebrow">On this device</div>
  <div class="setting">
    <div class="grow">
      <div class="title">Open pieces in full screen</div>
      <div class="hint">{shell && /Android/.test(navigator.userAgent)
        ? "Hides the status bar and the navigation bar while a piece is open. Swipe in from the edge to see them for a moment."
        : "The button in the viewer's top bar changes it for the piece that is open."}</div>
    </div>
    <div class="seg" role="group" aria-label="Open pieces in full screen">
      <button class:on={whole} aria-pressed={whole} onclick={() => setWhole(true)}>Yes</button>
      <button class:on={!whole} aria-pressed={!whole} onclick={() => setWhole(false)}>No</button>
    </div>
  </div>
</section>

{#if link.here}
<section>
  <div class="eyebrow">Without a network</div>
  <div class="setting">
    <div class="grow">
      <div class="title">Keep the whole library on this device</div>
      <div class="hint">{#if !link.on}Off. Pieces open only while the server can be reached.
        {:else if link.busy}Fetching{link.total ? `: ${link.done} of ${link.total} pieces here, ${bytes(link.size)}` : ""}.
        {:else if link.checked}{link.pieces} {link.pieces === 1 ? "piece" : "pieces"}, {bytes(link.size)}. Everything was here <span title={full(link.checked / 1000)}>{relative(link.checked / 1000)}</span>.
        {:else}Not everything is here yet.{/if}</div>
      {#if link.trouble}<div class="hint">{link.trouble}</div>{/if}
    </div>
    <div class="seg" role="group" aria-label="Keep the whole library on this device">
      <button class:on={link.on} aria-pressed={link.on} onclick={() => setKeeping(true)}>Yes</button>
      <button class:on={!link.on} aria-pressed={!link.on} onclick={() => setKeeping(false)}>No</button>
    </div>
    <button class="btn outline" disabled={!link.on || link.busy || !link.online} onclick={lookNow}>Fetch now</button>
  </div>
  <p class="hint">With no network you can play, write on a page, change set lists, rename pieces, answer doubts, proofread and add uploads.
    All of it is sent when the server can be reached again{link.waiting ? `: ${link.waiting} ${link.waiting === 1 ? "change is" : "changes are"} waiting now` : ""}.
    The editor, taking a suggested bar and reading an original need the server.</p>
  {#if link.refused.length}
    <div class="card refused">
      <div class="title">The server did not accept {link.refused.length === 1 ? "one change" : `${link.refused.length} changes`} made here</div>
      {#each link.refused as r}<div class="hint">{r.what}: {r.why}</div>{/each}
      <button class="btn outline" onclick={refusalsSeen}>Remove this notice</button>
    </div>
  {/if}
</section>
{/if}

{#if shell}
<section>
  <div class="eyebrow">Server</div>
  <div class="setting">
    <div class="grow">
      <div class="title address">{server.base}</div>
      <div class="hint">Where this app finds your music. Changing it signs this device out.</div>
    </div>
    <button class="btn outline" onclick={changeServer}>Change server</button>
  </div>
</section>
{/if}

<section class="wide" id="viewer">
  <h2>Viewer</h2>
  <p class="hint">How a piece on the stand behaves, on every device signed in here. A set list or a piece can have its own
    (from the set list's page, a piece's row in the Library, or the settings inside the viewer), and what they do not set follows these.
    Each row says Chosen where it was set here, and Built-in where it never was.</p>
  <PrefsEditor scope={{ level: "common" }} />
</section>

<section id="performance">
  <div class="eyebrow">Performance</div>
  <Measure />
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

{/if}

<style>
  .address { overflow-wrap: anywhere; font-family: var(--font-figure); font-size: var(--text-small); }
  .refused { padding: var(--s3); display: flex; flex-direction: column; gap: 6px; align-items: flex-start; }
  .maker { display: flex; gap: var(--s2); }
  .maker .field { flex: 1; }
  .token { display: block; padding: var(--s2) var(--s3); background: var(--field); border: 1px solid var(--line); border-radius: var(--r-ctl); font-family: var(--font-figure); font-size: var(--text-small); color: var(--text-strong); overflow-wrap: anywhere; user-select: all; }
  section { margin-top: var(--s5); max-width: 720px; display: flex; flex-direction: column; gap: var(--s2); }
  section.wide { max-width: 820px; }
  h2 { margin: 0; font-size: var(--text-heading); color: var(--text-strong); }
  .back { align-self: flex-start; margin-bottom: var(--s2); min-height: 44px; }
  .setting {
    display: flex; align-items: center; justify-content: space-between; gap: var(--s4);
    padding: var(--s3) 0; border-bottom: 1px solid var(--line-soft);
  }
  .sounds { display: block; }
  .sounds summary { cursor: pointer; min-height: 40px; display: flex; flex-direction: column; justify-content: center; }
  .sounds ul { margin: var(--s2) 0 0; padding: 0; list-style: none; display: flex; flex-direction: column; gap: var(--s2); }
  .sounds a { color: var(--text-strong); }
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

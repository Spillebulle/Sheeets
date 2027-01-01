<script lang="ts">
  import Mark from "./Mark.svelte";
  import { LogOut } from "@lucide/svelte";
  import { api, signOut, way } from "../lib/client.svelte";
  import { leaving, link } from "../lib/offline/link.svelte";
  import { cardTrouble, type Trouble } from "../lib/readers";

  async function out() {
    if (!leaving()) return;
    signOut();
    await way.forget().catch(() => {});
  }

  let status = $state("");
  let trouble = $state<Trouble | null>(null);
  $effect(() => {
    const read = () => api.get<{ queued: number; running: number; version: string; card?: string | null }>("/api/health")
      .then((h) => {
        const busy = h.running ? `${h.running} reading` : "";
        const waiting = h.queued ? `${h.queued} queued` : "";
        status = [busy, waiting].filter(Boolean).join(" · ") || "Idle";
        trouble = cardTrouble(h.card);
      })
      .catch(() => { trouble = null; status = link.here ? "" : "Server not reachable"; });
    read();
    // (not while the app is out of view: asked when it is back)
    const seen = () => { if (document.visibilityState !== "hidden") read(); };
    const timer = setInterval(seen, 15000);
    document.addEventListener("visibilitychange", seen);
    return () => { clearInterval(timer); document.removeEventListener("visibilitychange", seen); };
  });
</script>

<header class="topbar" class:tight={!!trouble || link.footing === "nothing"}>
  <Mark />
  <span class="name">Sheeets</span>
  <span class="spacer"></span>
  {#if link.footing === "nothing"}<span class="badge caution" role="status" aria-label={`Nothing kept here. ${link.amiss}`} title={link.amiss}>Nothing kept here</span>{/if}
  {#if link.here && !link.online}
    <span class="badge caution" role="status" aria-label={`Offline${link.waiting ? ` · ${link.waiting} to send` : ""}`} title="The copy on this device is shown. What you change is sent when the server can be reached.">Offline{link.waiting ? ` · ${link.waiting} to send` : ""}</span>
  {:else if link.waiting}
    <span class="status">Sending {link.waiting}</span>
  {:else}
    {#if trouble}<span class="badge caution" role="status" aria-label={`${trouble.badge}. ${trouble.text}`} title={trouble.text}>{trouble.badge}</span>{/if}
    <span class="status">{status}</span>
  {/if}
  <button class="btn ghost" title="Sign out of this device" onclick={out}>
    <LogOut size={18} strokeWidth={1.5} /><span class="label">Sign out</span>
  </button>
</header>

<style>
  .topbar {
    height: var(--h-menubar); flex: none; background: var(--chrome);
    border-bottom: 1px solid var(--line); display: flex; align-items: center;
    padding: 0 var(--pad-strip); gap: 10px;
  }
  .name { font-size: 15px; font-weight: 700; color: var(--text-strong); }
  .spacer { flex: 1; }
  .badge { flex: none; white-space: nowrap; }
  .status { font-size: var(--text-control); color: var(--text-dim); min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  @media (max-width: 600px) { .label { display: none; } .tight .name { display: none; } .tight .spacer { margin-left: -10px; } }
</style>

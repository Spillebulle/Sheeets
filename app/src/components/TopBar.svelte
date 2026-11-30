<script lang="ts">
  import { LogOut } from "@lucide/svelte";
  import { api, signOut } from "../lib/client.svelte";

  let status = $state("");
  $effect(() => {
    const read = () => api.get<{ queued: number; running: number; version: string }>("/api/health")
      .then((h) => {
        const busy = h.running ? `${h.running} reading` : "";
        const waiting = h.queued ? `${h.queued} queued` : "";
        status = [busy, waiting].filter(Boolean).join(" · ") || "Idle";
      })
      .catch(() => { status = "Server not reachable"; });
    read();
    const timer = setInterval(read, 15000);
    return () => clearInterval(timer);
  });
</script>

<header class="topbar">
  <span class="mark" aria-hidden="true"></span>
  <span class="name">Sheeets</span>
  <span class="spacer"></span>
  <span class="status">{status}</span>
  <button class="btn ghost" title="Sign out of this device" onclick={() => signOut()}>
    <LogOut size={18} strokeWidth={1.5} /><span class="label">Sign out</span>
  </button>
</header>

<style>
  .topbar {
    height: var(--h-menubar); flex: none; background: var(--chrome);
    border-bottom: 1px solid var(--line); display: flex; align-items: center;
    padding: 0 var(--pad-strip); gap: 10px;
  }
  .mark { width: var(--mark); height: var(--mark); border-radius: 3px; background: var(--accent); }
  .name { font-size: 15px; font-weight: 700; color: var(--text-strong); }
  .spacer { flex: 1; }
  .status { font-size: var(--text-control); color: var(--text-dim); }
  @media (max-width: 600px) { .label { display: none; } }
</style>

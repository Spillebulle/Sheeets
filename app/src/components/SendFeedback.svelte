<script lang="ts">
  // The one way a piece's feedback leaves the library: this button, pressed
  // for this piece.  It says what goes, and that what is made afterwards
  // does not go until it is pressed again.
  import { Send } from "@lucide/svelte";
  import { api } from "../lib/client.svelte";
  import { sendState, type PieceFeedback } from "../lib/feedback";
  import { full, relative } from "../lib/time";

  // `ready`: when everything said on the screen has reached the server, which
  // is what is sent on.
  let { feedback, onchange, ready = async () => {} }: { feedback: PieceFeedback; onchange: () => void; ready?: () => Promise<void> } = $props();

  let note = $state("");
  let busy = $state(false);
  let error = $state("");
  const where = $derived(sendState(feedback));
  const last = $derived(feedback.sent[feedback.sent.length - 1] ?? null);

  async function send() {
    busy = true; error = "";
    try {
      await ready();
      await api.post(`/api/pieces/${feedback.piece_id}/feedback/send`, { note });
      note = "";
      onchange();
    } catch (e) { error = (e as Error).message; }
    finally { busy = false; }
  }

  async function withdraw() {
    if (!confirm("Withdraw this piece from the developers? Copies they already pulled are not recalled.")) return;
    busy = true; error = "";
    try {
      for (const sent of feedback.sent) await api.del(`/api/feedback/sent/${sent.id}`);
      onchange();
    } catch (e) { error = (e as Error).message; }
    finally { busy = false; }
  }
</script>

<div class="send">
  <p class="state">
    <span class="dot" class:good={where.tone === "good"} class:caution={where.tone === "caution"}></span>
    <span>{where.label}{#if last}{" "}<span class="dim" title={full(last.sent)}>Last sent {relative(last.sent)}.</span>{/if}</span>
  </p>
  <p class="hint">
    Sending gives the developers this piece's original, every reading and correction of it, your answers,
    remarks and proofread marks, as they are now. It is used to measure and improve the reading.
    Nothing else in your library is sent, and nothing you do later is sent until you send again.
  </p>
  <input class="field" placeholder="Anything they should know (optional)" bind:value={note} aria-label="A note to the developers" />
  <div class="buttons">
    <button class="btn primary" disabled={busy} onclick={send}><Send size={16} strokeWidth={1.5} />{where.action}</button>
    {#if feedback.sent.length}
      <button class="btn ghost" disabled={busy} onclick={withdraw}>Withdraw</button>
    {/if}
  </div>
  {#if error}<p class="error">{error}</p>{/if}
</div>

<style>
  .send { display: flex; flex-direction: column; gap: var(--s2); padding: var(--s3); }
  .state { margin: 0; display: flex; gap: var(--s2); align-items: baseline; color: var(--text-strong); font-size: var(--text-control); }
  .dot { position: relative; top: -1px; }
  .dim { color: var(--text-dim); }
  .hint { margin: 0; color: var(--text-muted); font-size: var(--text-small); }
  .field { height: 36px; }
  .buttons { display: flex; gap: var(--s2); }
  .buttons .btn { min-height: 36px; height: auto; }
</style>

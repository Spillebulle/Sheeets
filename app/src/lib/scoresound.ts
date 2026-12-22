// Score playback with the owner's own sounds: a part's instrument changed to a
// variant or a brought-in instrument (`variants.ts`, `sampler/`), the piece
// sent over MIDI (`midiout.ts`).  Loaded by the stand's listening only when
// something is chosen, so none of it is in what the app loads at start.
import { sharedContext } from "./audio";
import { KITS } from "./catalogue";
import { midi } from "./midi";
import * as otherwise from "./otherwise";
import { loadOut, ScoreOut } from "./midiout";
import type { PartChange, Player, Sound } from "./player";
import type { Having } from "./samples";
import { keptInstruments, makeReady } from "./sampler/bring";
import { Sampler } from "./sampler/play";
import { changeOf, forScore, loadKept, saveKept } from "./variants";

/** Set a player up for a piece as the owner chose: returns the port it is sent to, or why it is not. */
export async function prepareFor(player: Player, got: Sound, changing: boolean, sending: boolean, from = 0, told?: (h: Having) => void): Promise<{ sentTo: string; missing: string; unhad: string[] }> {
  let lost = 0, unhad: string[] = [];
  player.otherwise = otherwise;
  if (changing) {
    const k = loadKept(), parts = new Map<number, PartChange>(), others = new Set<string>();
    got.parts.forEach((p, n) => {
      const f = forScore(k, p.sound);
      if (!f) return;
      parts.set(n, changeOf(f.variant, f.base === p.sound ? null : f.base));
      if (f.base.startsWith("imp:")) others.add(f.base);
    });
    if (others.size) {
      // a library brought in on another device: its record is fetched first, its recordings as they are decoded
      let have = await keptInstruments();
      if ([...others].some((w) => !have.has(w))) {
        try { await (await import("./sampler/sync")).catchUp(); have = await keptInstruments(true); } catch { /* offline: played as written */ }
      }
      const c = sharedContext(), sampler = new Sampler(c);
      for (const what of others) if (have.has(what)) await makeReady(sampler, c, what);
      player.useOthers(sampler);
      lost = [...others].filter((w) => !have.has(w)).length;
      for (const [n, ch] of parts) if (ch.base?.startsWith("imp:") && !have.has(ch.base)) parts.delete(n);
    }
    // the app's own recordings the changed parts are played with: as `otherwise.fill` plays them (another
    // instrument, other half tones, another touch, layers left out), only the parts of them their notes choose
    player.change(parts);
    if (parts.size) unhad = await player.prepare(got, true, from, told);
  }
  const gone = lost ? `${lost === 1 ? "A library" : `${lost} libraries`} chosen for a part could not be found: played as written.` : "";
  if (!sending) return { sentTo: "", missing: gone, unhad };
  const o = loadOut();
  if ((await midi.start()) !== "ready") return { sentTo: "", missing: gone || "MIDI devices could not be reached: playing here instead.", unhad };
  const port = midi.outputNamed(o.port);
  if (!port) return { sentTo: "", missing: gone || `${o.port} is not plugged in: playing here instead.`, unhad };
  player.out = { to: new ScoreOut((d, at) => midi.send(port.id, d, at), got.parts, { programs: o.programs }), offset: o.offset, here: o.alsoHere };
  return { sentTo: port.name, missing: gone, unhad };
}

/** What a part's sound may be played with instead, and what each is set to now. */
export async function offers(): Promise<{ offered: { value: string; name: string }[]; choices: Record<string, string> }> {
  const k = loadKept(), brought = await keptInstruments();
  const offered = [...k.list.map((v) => ({ value: `v:${v.id}`, name: v.name })),
    ...Object.entries(KITS).map(([key, kit]) => ({ value: `i:${key}`, name: kit.name })),
    ...[...brought.entries()].map(([key, { set, inst }]) => ({ value: `i:${key}`, name: `${inst.name} (${set.name})` }))];
  return { offered, choices: k.score };
}

/** A part's sound to be played with something else from now on ("" as written). */
export function give(sound: string, to: string): Record<string, string> {
  const k = loadKept();
  if (to) k.score[sound] = to; else delete k.score[sound];
  saveKept(k);
  // the account's other devices play it so too
  import("./sampler/sync").then((s) => { s.changedVariants(); return s.pushVariants(k); }).catch(() => { /* sent from the Instruments tab later */ });
  return k.score;
}

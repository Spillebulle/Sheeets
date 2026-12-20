// Bringing a sample library in, and having one ready to play: read what the
// person chose (`files.ts`), make each definition into instruments, keep the
// instruments and the recordings they use on this device (`store.ts`); later
// decode those recordings for the instrument played (`play.ts`).
import { instrumentsIn, licenceOf, parseAny, type SetFiles } from "./files";
import { fileOf, keepSet, listSets, type KeptInstrument, type KeptSet } from "./store";
import { importedKey, importedOf, pcmBuffer, rateOf, type Ready, type Sampler } from "./play";
import type { Embedded, Format, Zone } from "./zones";

/** What a chosen folder or file holds, before anything is kept. */
export type Look = {
  files: SetFiles;
  definitions: string[];
  licence: { path: string; text: string } | null;
  bytes: number;
  /** Plain recordings (WAV, AIFF, FLAC), for a set with no instrument file. */
  audio: string[];
  /** Kontakt's own files, which are not read: Kontakt plays them, over MIDI out. */
  kontakt: string[];
};

export async function look(files: SetFiles): Promise<Look> {
  let bytes = 0;
  for (const b of files.values()) bytes += b.size;
  // the files a person would call instruments: not those another includes
  const { AUDIO, KONTAKT } = await import("./raw"), paths = [...files.keys()];
  return { files, definitions: await instrumentsIn(files), licence: await licenceOf(files), bytes,
    audio: paths.filter((p) => AUDIO.test(p)).sort((a, b) => a.localeCompare(b, undefined, { numeric: true })), kontakt: paths.filter((p) => KONTAKT.test(p)) };
}

/** A name for a set: the folder (or zip) it came in, else its first definition. */
export function setName(files: SetFiles, fallback: string): string {
  const tops = new Set([...files.keys()].map((p) => p.split("/")[0]));
  const one = tops.size === 1 ? [...tops][0] : "";
  return (one && !/\.\w+$/.test(one) ? one : fallback).replace(/\.(zip|sfz|sf2|sf3|dspreset)$/i, "").replace(/[_-]+/g, " ").trim() || "Sample library";
}

/** Read the chosen definitions and keep what they use. `said` is told how far it is. */
export async function bringIn(lk: Look, chosen: string[], name: string, said: (what: string) => void = () => {}): Promise<KeptSet> {
  const instruments: KeptInstrument[] = [], warnings: string[] = [], keep = new Map<string, Blob>(), formats = new Set<Format>();
  let says: string | null = null;
  for (const [k, path] of chosen.entries()) {
    said(`Reading ${path} (${k + 1} of ${chosen.length})`);
    const parsed = await parseAny(lk.files, path);
    formats.add(parsed.format);
    warnings.push(...parsed.warnings.map((w) => `${path}: ${w}`));
    says ??= parsed.says ?? null;
    for (const inst of parsed.instruments) {
      if (!inst.zones.length) continue;
      instruments.push({ ...inst, source: path });
      for (const z of inst.zones) {
        if (z.sample.startsWith("#")) keep.set(path, lk.files.get(path)!);
        else { const b = lk.files.get(z.sample); if (b) keep.set(z.sample, b); }
      }
    }
  }
  if (!instruments.length) throw new Error("No instrument in what was chosen has any recording that could be found.");
  let bytes = 0;
  for (const b of keep.values()) bytes += b.size;
  const id = typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID() : `s${Date.now().toString(36)}`;
  const set: KeptSet = {
    id, name: name.trim() || "Sample library", format: formats.size === 1 ? [...formats][0] : "mixed", created: Date.now(), bytes,
    licence: lk.licence, says, instruments, warnings: warnings.slice(0, 200),
  };
  said(`Keeping ${instruments.length} instruments on this device`);
  await keepSet(set, keep);
  return set;
}

/** Plain recordings as one instrument, laid out as the person left the rows. */
export async function bringRaw(lk: Look, rows: import("./raw").Row[], name: string, pitched: boolean): Promise<KeptSet> {
  const { zonesOf } = await import("./raw");
  const zones = zonesOf(rows, pitched);
  if (!zones.length) throw new Error("No recording has a key: give each one a note first.");
  const keep = new Map<string, Blob>();
  for (const z of zones) keep.set(z.sample, lk.files.get(z.sample)!);
  let bytes = 0;
  for (const b of keep.values()) bytes += b.size;
  const id = typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID() : `s${Date.now().toString(36)}`;
  const set: KeptSet = { id, name: name.trim() || "Recordings", format: "samples", created: Date.now(), bytes, licence: lk.licence, says: null,
    instruments: [{ name: name.trim() || "Recordings", pitched, zones, source: "" }], warnings: [] };
  await keepSet(set, keep);
  return set;
}

// ------------------------------------------------------------- made ready

/** A recording, from this device, else from the server (and then kept here). */
async function recording(set: string, path: string): Promise<Blob | null> {
  const here = await fileOf(set, path);
  if (here) return here;
  try { return await (await import("./sync")).fetchFile(set, path); } catch { return null; }
}

const soundfonts = new Map<string, Promise<Embedded[]>>();

async function embeddedOf(set: string, source: string): Promise<Embedded[]> {
  const key = `${set}\n${source}`;
  let got = soundfonts.get(key);
  if (!got) {
    got = (async () => {
      const blob = await recording(set, source);
      if (!blob) { soundfonts.delete(key); return []; }
      const { parseSf2 } = await import("./sf2");
      return parseSf2(new Uint8Array(await blob.arrayBuffer()), source).embedded ?? [];
    })();
    soundfonts.set(key, got);
  }
  return got;
}

async function decoded(bytes: ArrayBuffer, rate: number): Promise<AudioBuffer> {
  return new OfflineAudioContext(1, 1, rate).decodeAudioData(bytes);
}

/** The instruments kept, by key: listed once, then from memory. */
let listing: Promise<Map<string, { set: KeptSet; inst: KeptInstrument }>> | null = null;
export function keptInstruments(again = false): Promise<Map<string, { set: KeptSet; inst: KeptInstrument }>> {
  if (again || !listing) listing = listSets().then((sets) => {
    const out = new Map<string, { set: KeptSet; inst: KeptInstrument }>();
    for (const set of sets) set.instruments.forEach((inst, n) => out.set(importedKey(set.id, n), { set, inst }));
    return out;
  }).catch(() => new Map());
  return listing;
}

/** Decode the recordings an instrument uses and hand it to the sampler.
 *  Returns how many recordings could not be had. */
export async function makeReady(sampler: Sampler, c: BaseAudioContext, what: string, said: (done: number, of: number) => void = () => {}): Promise<number> {
  if (sampler.has(what)) return 0;
  const at = importedOf(what), kept = at && (await keptInstruments()).get(what);
  if (!at || !kept) return 1;
  const { inst } = kept, buffers = new Map<string, AudioBuffer>(), paths = [...new Set(inst.zones.map((z) => z.sample))];
  let lost = 0, done = 0;
  // looped zones that give no loop points mean the file's own (a WAV's smpl chunk)
  const unlooped = new Set(inst.zones.filter((z) => z.loop !== "none" && z.loop !== "one_shot" && !z.loopStart && !z.loopEnd && !z.sample.startsWith("#")).map((z) => z.sample));
  const loops = new Map<string, [number, number] | null>();
  const { wavLoop } = unlooped.size ? await import("./sfz") : { wavLoop: () => null };
  const embedded = paths.some((p) => p.startsWith("#")) ? await embeddedOf(at.set, inst.source) : [];
  // a few at a time: decoding is the slow part, and each holds its file's bytes
  const queue = [...paths];
  await Promise.all(Array.from({ length: 4 }, async () => {
    for (let p = queue.shift(); p !== undefined; p = queue.shift()) {
      try {
        if (p.startsWith("#")) {
          const e = embedded[Number(p.slice(1))];
          if (!e) { lost++; continue; }
          buffers.set(p, e.pcm ? pcmBuffer(c, e) : await decoded(e.encoded!.slice().buffer, e.rate));
        } else {
          const blob = await recording(at.set, p);
          if (!blob) { lost++; continue; }
          const bytes = await blob.arrayBuffer();
          if (unlooped.has(p)) loops.set(p, wavLoop(bytes));
          // the browser's decoder reads no AIFF: its PCM is read here
          if (/\.aiff?$/i.test(p)) buffers.set(p, (await import("./raw")).aiffBuffer(c, bytes));
          else buffers.set(p, await decoded(bytes, rateOf(new Uint8Array(bytes, 0, Math.min(bytes.byteLength, 4096))) ?? c.sampleRate));
        }
      } catch { lost++; }
      said(++done, paths.length);
    }
  }));
  const zones: Zone[] = loops.size ? inst.zones.map((z) => { const l = loops.get(z.sample); return l && unlooped.has(z.sample) ? { ...z, loopStart: l[0], loopEnd: l[1] } : z; }) : inst.zones;
  const ready: Ready = { inst: { ...inst, zones }, buffers };
  sampler.set(what, ready);
  return lost;
}

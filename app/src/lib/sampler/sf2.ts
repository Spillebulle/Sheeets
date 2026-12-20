// SoundFont 2 (and SF3, MuseScore's form of it with each sample compressed as
// Ogg Vorbis): one binary file holding its samples and presets.  A small
// reader of our own, after the SoundFont 2.04 specification: the RIFF
// chunks, the samples left where they lie in the file (a view, not a copy),
// and each preset made into an instrument of zones.  Generators read: key and
// velocity ranges, root key and tuning, sample and loop offsets, loop mode,
// attenuation, pan, the volume envelope and exclusive classes.  Modulators
// and the filter, LFOs and the modulation envelope are not used.
import { zone, type Embedded, type ImportedInstrument, type Parsed, type Zone } from "./zones";

type Chunk = { id: string; at: number; size: number };
type Gens = Map<number, number>;          // generator -> amount (ranges packed lo | hi << 8)

const G = {
  startOffset: 0, endOffset: 1, loopStartOffset: 2, loopEndOffset: 3, startCoarse: 4, pan: 17, endCoarse: 12,
  attack: 34, hold: 35, decay: 36, sustain: 37, release: 38, instrument: 41, keyRange: 43, velRange: 44,
  loopStartCoarse: 45, keynum: 46, velocity: 47, attenuation: 48, loopEndCoarse: 50, coarseTune: 51, fineTune: 52,
  sampleID: 53, sampleModes: 54, scaleTuning: 56, exclusiveClass: 57, rootKey: 58,
} as const;
const RANGES = new Set<number>([G.keyRange, G.velRange]);
/** Generators that only an instrument zone may give, the preset's being ignored. */
const INSTRUMENT_ONLY = new Set<number>([G.startOffset, G.endOffset, G.loopStartOffset, G.loopEndOffset, G.startCoarse, G.endCoarse,
  G.loopStartCoarse, G.loopEndCoarse, G.keynum, G.velocity, G.sampleModes, G.exclusiveClass, G.rootKey]);

function chunks(v: DataView, from: number, to: number): Chunk[] {
  const out: Chunk[] = [];
  for (let p = from; p + 8 <= to;) {
    const id = String.fromCharCode(v.getUint8(p), v.getUint8(p + 1), v.getUint8(p + 2), v.getUint8(p + 3)), size = v.getUint32(p + 4, true);
    out.push({ id, at: p + 8, size: Math.min(size, to - p - 8) });
    p += 8 + size + (size & 1);
  }
  return out;
}

const text = (b: Uint8Array, at: number, length: number) => {
  let end = at;
  while (end < at + length && b[end]) end++;
  return new TextDecoder("latin1").decode(b.subarray(at, end)).trim();
};

/** Seconds from timecents; the specification's floor of -12000 is 1 ms. */
const seconds = (tc: number) => 2 ** (Math.max(-12000, tc) / 1200);

/** A soundfont's presets as instruments; `path` only names it in warnings. */
export function parseSf2(bytes: Uint8Array, path = "the soundfont"): Parsed {
  const v = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  if (bytes.length < 12 || text(bytes, 0, 4) !== "RIFF" || text(bytes, 8, 4) !== "sfbk") throw new Error(`${path} is not a SoundFont.`);
  const lists = new Map<string, Chunk[]>();
  for (const c of chunks(v, 12, Math.min(bytes.length, 8 + v.getUint32(4, true)))) {
    if (c.id === "LIST") lists.set(text(bytes, c.at, 4), chunks(v, c.at + 4, c.at + c.size));
  }
  const find = (list: string, id: string) => lists.get(list)?.find((c) => c.id === id);
  const warnings: string[] = [];

  // What it says of itself.
  const info = [["INAM", ""], ["ICOP", "Copyright: "], ["ICMT", ""]].map(([id, label]) => { const c = find("INFO", id); return c ? label + text(bytes, c.at, c.size) : ""; }).filter(Boolean);

  const smpl = find("sdta", "smpl");
  if (!smpl) throw new Error(`${path} holds no samples.`);
  const need = (id: string, each: number) => {
    const c = find("pdta", id);
    if (!c || c.size % each) throw new Error(`${path} is damaged (its ${id} list).`);
    return { at: c.at, n: c.size / each };
  };
  const phdr = need("phdr", 38), pbag = need("pbag", 4), pgen = need("pgen", 4), inst = need("inst", 22), ibag = need("ibag", 4), igen = need("igen", 4), shdr = need("shdr", 46);

  // The samples, each as a view of the file's own bytes.
  let compressed = false;
  const embedded: Embedded[] = [], heads: { start: number; end: number; loopStart: number; loopEnd: number; root: number; correction: number; packed: boolean; rom: boolean }[] = [];
  for (let k = 0; k < shdr.n - 1; k++) {
    const p = shdr.at + 46 * k, start = v.getUint32(p + 20, true), end = v.getUint32(p + 24, true), type = v.getUint16(p + 44, true);
    const rate = v.getUint32(p + 36, true), packed = !!(type & 0x10), rom = !!(type & 0x8000);
    heads.push({ start, end, loopStart: v.getUint32(p + 28, true), loopEnd: v.getUint32(p + 32, true), root: v.getUint8(p + 40), correction: v.getInt8(p + 41), packed, rom });
    const one: Embedded = { name: text(bytes, p, 20), rate };
    if (packed) {
      compressed = true;
      one.encoded = bytes.subarray(smpl.at + Math.min(start, smpl.size), smpl.at + Math.min(end, smpl.size));
    } else if (!rom) {
      const from = smpl.at + 2 * Math.min(start, smpl.size / 2), frames = Math.max(0, Math.min(end, smpl.size / 2) - Math.min(start, smpl.size / 2));
      const offset = bytes.byteOffset + from;
      one.pcm = offset % 2 === 0 ? new Int16Array(bytes.buffer, offset, frames) : new Int16Array(bytes.slice(from, from + 2 * frames).buffer);
    }
    embedded.push(one);
  }

  // Generators of each zone of a level (instruments or presets).
  const zonesOf = (bagAt: number, bagFrom: number, bagTo: number, genAt: number, genN: number, last: number): Gens[] => {
    const out: Gens[] = [];
    for (let b = bagFrom; b < bagTo; b++) {
      const g0 = v.getUint16(bagAt + 4 * b, true), g1 = Math.min(v.getUint16(bagAt + 4 * b + 4, true), genN);
      const gens: Gens = new Map();
      for (let g = g0; g < g1; g++) {
        const p = genAt + 4 * g, op = v.getUint16(p, true);
        gens.set(op, RANGES.has(op) ? v.getUint8(p + 2) | (v.getUint8(p + 3) << 8) : v.getInt16(p + 2, true));
        if (op === last) break;                 // nothing counts after the instrument or sample
      }
      out.push(gens);
    }
    return out;
  };
  /** A level's zones with its global zone (the first, if it names no instrument or sample) laid under the others. */
  const withGlobal = (all: Gens[], last: number): Gens[] => {
    const global = all.length && !all[0].has(last) ? all[0] : null;
    return all.filter((z) => z.has(last)).map((z) => (global ? new Map([...global, ...z]) : z));
  };

  const instruments: Gens[][] = [];
  for (let k = 0; k < inst.n - 1; k++) {
    const p = inst.at + 22 * k;
    instruments.push(withGlobal(zonesOf(ibag.at, v.getUint16(p + 20, true), v.getUint16(p + 42, true), igen.at, igen.n, G.sampleID), G.sampleID));
  }

  const range = (a: number | undefined): [number, number] => (a === undefined ? [0, 127] : [a & 0xff, a >> 8]);
  const presets: ImportedInstrument[] = [];
  let scaled = 0;
  for (let k = 0; k < phdr.n - 1; k++) {
    const p = phdr.at + 38 * k, name = text(bytes, p, 20), program = v.getUint16(p + 20, true), bank = v.getUint16(p + 22, true);
    const pz = withGlobal(zonesOf(pbag.at, v.getUint16(p + 24, true), v.getUint16(p + 62, true), pgen.at, pgen.n, G.instrument), G.instrument);
    const zones: Zone[] = [];
    for (const pres of pz) {
      const each = instruments[pres.get(G.instrument)!];
      if (!each) continue;
      const [pk0, pk1] = range(pres.get(G.keyRange)), [pv0, pv1] = range(pres.get(G.velRange));
      for (const ins of each) {
        const s = ins.get(G.sampleID)!, head = heads[s];
        if (!head || head.rom) continue;
        const [ik0, ik1] = range(ins.get(G.keyRange)), [iv0, iv1] = range(ins.get(G.velRange));
        const lokey = Math.max(pk0, ik0), hikey = Math.min(pk1, ik1), lovel = Math.max(pv0, iv0), hivel = Math.min(pv1, iv1);
        if (lokey > hikey || lovel > hivel) continue;
        // Instrument values, with the preset's added to them (the specification's rule for every generator but ranges).
        const at = (op: number, otherwise: number) => (ins.get(op) ?? otherwise) + (INSTRUMENT_ONLY.has(op) ? 0 : pres.get(op) ?? 0);
        const env = (op: number) => (ins.get(op) ?? -12000) + (pres.get(op) ?? 0);
        const fixedKey = ins.get(G.keynum);
        const rootOver = ins.get(G.rootKey) ?? -1, root = rootOver >= 0 ? rootOver : head.root <= 127 ? head.root : 60;
        const scale = at(G.scaleTuning, 100);
        if (scale !== 0 && scale !== 100) scaled++;
        const modes = (ins.get(G.sampleModes) ?? 0) & 3;
        const fine = at(G.startOffset, 0) + 32768 * at(G.startCoarse, 0);
        const endOff = at(G.endOffset, 0) + 32768 * at(G.endCoarse, 0);
        const ls = at(G.loopStartOffset, 0) + 32768 * at(G.loopStartCoarse, 0), le = at(G.loopEndOffset, 0) + 32768 * at(G.loopEndCoarse, 0);
        // SF3's loop points are already from the sample's start, in frames once decoded.
        const base = head.packed ? 0 : head.start;
        const length = head.packed ? null : head.end - head.start;
        const pan = at(G.pan, 0);
        const exclusive = ins.get(G.exclusiveClass) ?? 0;
        zones.push(zone({
          sample: `#${s}`,
          lokey: fixedKey !== undefined && fixedKey >= 0 ? fixedKey : lokey, hikey: fixedKey !== undefined && fixedKey >= 0 ? fixedKey : hikey, lovel, hivel,
          key: scale === 0 ? null : root,
          tune: 100 * at(G.coarseTune, 0) + at(G.fineTune, 0) + head.correction,
          // Attenuation in centibels; synthesisers commonly apply 0.4 of it (FluidSynth does), so this sounds as they do.
          volume: (-0.4 * at(G.attenuation, 0)) / 10,
          pan: Math.max(-1, Math.min(1, pan / 500)),
          offset: Math.max(0, fine), end: length === null ? null : Math.max(1, length + endOff),
          loop: modes === 1 ? "continuous" : modes === 3 ? "sustain" : "none",
          loopStart: Math.max(0, head.loopStart - base + ls), loopEnd: Math.max(0, head.loopEnd - base + le - 1),
          env: { attack: seconds(env(G.attack)), hold: seconds(env(G.hold)), decay: seconds(env(G.decay)),
            sustain: Math.max(0, Math.min(1, 10 ** (-Math.max(0, (ins.get(G.sustain) ?? 0) + (pres.get(G.sustain) ?? 0)) / 200))),
            release: seconds(env(G.release)) },
          group: exclusive, offBy: exclusive,
          rate: embedded[s].rate || null,
        }));
      }
    }
    if (zones.length) presets.push({ name, pitched: bank !== 128, zones, program: [bank, program] });
  }
  presets.sort((a, b) => a.program![0] - b.program![0] || a.program![1] - b.program![1]);
  if (scaled) warnings.push(`${scaled} zones are tuned to other than half tones a key (scaleTuning); they are played a half tone a key.`);
  if ((find("pdta", "pmod")?.size ?? 0) > 10 || (find("pdta", "imod")?.size ?? 0) > 10) warnings.push("Its modulators, filter and vibrato are not used.");
  return { format: compressed ? "sf3" : "sf2", instruments: presets, embedded, says: info.join("\n") || undefined, warnings };
}

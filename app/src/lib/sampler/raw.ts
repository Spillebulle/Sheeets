// A folder of plain recordings with no instrument file (WAV, AIFF, FLAC):
// how many bought libraries ship.  Each file is laid on a key and a loudness
// layer by its name ("Marimba_C4_ff_rr2.wav", "vib-60-v3.aif"), shown to
// the person to put right, then made into zones like any other set.  And a
// Kontakt library, which is locked to Kontakt, is recognised and not read.
import { noteOf, zone, type Zone } from "./zones";

export const AUDIO = /\.(wav|wave|aif|aiff|flac|ogg)$/i;
/** Kontakt's own files: instruments, monoliths, its compressed samples. Encrypted or closed. */
export const KONTAKT = /\.(nki|nkx|nkm|nkc|nkr|ncw|nks|nicnt)$/i;

/** One recording as laid out: its key (null: none found), its loudness layer
 *  (1 the softest), which take of a round robin (1 the first). */
export type Row = { path: string; note: number | null; layer: number; take: number };

// loudness words, softest first
const WORDS = ["pppp", "ppp", "pp", "p", "mp", "mf", "f", "ff", "fff", "ffff"];
const SOFTNESS: Record<string, number> = { soft: 2, quiet: 2, low: 2, light: 2, med: 5, medium: 5, mid: 5, normal: 5, hard: 8, loud: 8, high: 8, accent: 9 };

/** What a file's name says of its key, loudness and take.  `level` is a rank
 *  to sort layers by (a word's place, or a number), null where it says none. */
export function readName(path: string): { note: number | null; level: number | null; take: number } {
  const name = path.split("/").pop()!.replace(AUDIO, "");
  const tokens = name.split(/[\s_\-.()[\],]+/).filter(Boolean);
  let note: number | null = null, number: number | null = null, level: number | null = null, take = 1;
  for (const raw of tokens) {
    const t = raw.toLowerCase();
    let m: RegExpExecArray | null;
    if ((m = /^(?:rr|seq|take|alt|var)(\d+)$/.exec(t))) { take = Number(m[1]); continue; }
    if ((m = /^(?:v|vel|velocity|l|layer|dyn)(\d+)$/.exec(t))) { level = Number(m[1]); continue; }
    if (WORDS.includes(t) && raw !== "F" && raw !== "P") { level = 100 + WORDS.indexOf(t); continue; }
    if (t in SOFTNESS) { level ??= 100 + SOFTNESS[t]; continue; }
    // a note name: C4, c#3, Db2, F#-1, "Cs4" (s for sharp)
    if ((m = /^([a-g])(#|b|s|sharp|flat)?(-?\d)$/.exec(t))) {
      const accidental = m[2] === "s" || m[2] === "sharp" ? "#" : m[2] === "flat" ? "b" : m[2] ?? "";
      note ??= noteOf(`${m[1]}${accidental}${m[3]}`);
      continue;
    }
    if (/^\d{1,3}$/.test(t) && Number(t) <= 127) number ??= Number(t);
  }
  // a bare number is a MIDI note only where no note name was found, and only in the keyboard's range
  if (note === null && number !== null && number >= 12) note = number;
  return { note, level, take };
}

/** Every recording laid out from its name: layers numbered from the softest. */
export function layOut(paths: readonly string[]): Row[] {
  const read = paths.map((p) => ({ path: p, ...readName(p) }));
  const levels = [...new Set(read.map((r) => r.level).filter((l): l is number => l !== null))].sort((a, b) => a - b);
  const layerOf = (l: number | null) => (l === null ? 1 : levels.indexOf(l) + 1);
  // no keys at all: struck sounds, one a pad, from C2 up
  if (read.every((r) => r.note === null)) return read.map((r, k) => ({ path: r.path, note: 36 + k, layer: layerOf(r.level), take: r.take }));
  return read.map((r) => ({ path: r.path, note: r.note, layer: layerOf(r.level), take: r.take }));
}

/** Zones from the rows: each key's recording reaches halfway to the next
 *  recorded key (`pitched`), or plays only its own key (pads); layers share
 *  out the velocities evenly; takes of one key and layer are a round robin. */
export function zonesOf(rows: readonly Row[], pitched: boolean): Zone[] {
  const used = rows.filter((r) => r.note !== null) as (Row & { note: number })[];
  const layers = [...new Set(used.map((r) => r.layer))].sort((a, b) => a - b);
  const out: Zone[] = [];
  for (const [k, layer] of layers.entries()) {
    const lovel = Math.round((k * 127) / layers.length) + 1, hivel = Math.round(((k + 1) * 127) / layers.length);
    const here = used.filter((r) => r.layer === layer);
    const keys = [...new Set(here.map((r) => r.note))].sort((a, b) => a - b);
    for (const [j, key] of keys.entries()) {
      const lokey = !pitched ? key : j === 0 ? 0 : Math.floor((keys[j - 1] + key) / 2) + 1;
      const hikey = !pitched ? key : j === keys.length - 1 ? 127 : Math.floor((key + keys[j + 1]) / 2);
      const takes = here.filter((r) => r.note === key).sort((a, b) => a.take - b.take);
      takes.forEach((r, t) => out.push(zone({
        sample: r.path, lokey, hikey, lovel, hivel, key: pitched ? key : null,
        seq: takes.length > 1 ? [takes.length, t + 1] : null, env: { attack: 0, hold: 0, decay: 0, sustain: 1, release: 0.3 },
      })));
    }
  }
  return out;
}

/** A guess at whether the recordings are of one pitched instrument: several keys, in a run. */
export const looksPitched = (rows: readonly Row[]): boolean => {
  const keys = [...new Set(rows.map((r) => r.note).filter((n): n is number => n !== null))];
  return keys.length >= 3 && rows.some((r) => readName(r.path).note !== null);
};

// ------------------------------------------------------------- AIFF

/** An AIFF file's PCM (8, 16, 24 or 32 bits, big-endian) as an AudioBuffer at
 *  its own rate: the browser's decoder does not read AIFF. */
export function aiffBuffer(c: BaseAudioContext, bytes: ArrayBuffer): AudioBuffer {
  const v = new DataView(bytes), tag = (at: number) => String.fromCharCode(v.getUint8(at), v.getUint8(at + 1), v.getUint8(at + 2), v.getUint8(at + 3));
  if (tag(0) !== "FORM" || (tag(8) !== "AIFF" && tag(8) !== "AIFC")) throw new Error("Not an AIFF file.");
  let channels = 0, frames = 0, bits = 0, rate = 0, data = -1;
  for (let p = 12; p + 8 <= v.byteLength;) {
    const id = tag(p), size = v.getUint32(p + 4);
    if (id === "COMM") {
      channels = v.getUint16(p + 8); frames = v.getUint32(p + 10); bits = v.getUint16(p + 14);
      // the rate is an 80-bit extended float
      const exp = v.getUint16(p + 16) & 0x7fff, hi = v.getUint32(p + 18);
      rate = Math.round(hi * 2 ** (exp - 16383 - 31));
      if (tag(8) === "AIFC" && size >= 22 && !["NONE", "twos"].includes(tag(p + 26))) throw new Error("This AIFF is compressed in a way not read here.");
    } else if (id === "SSND") data = p + 16 + v.getUint32(p + 8);
    p += 8 + size + (size & 1);
  }
  if (!channels || !rate || data < 0) throw new Error("This AIFF file is damaged.");
  const step = bits / 8, out = c.createBuffer(channels, Math.max(1, frames), rate);
  for (let ch = 0; ch < channels; ch++) {
    const d = out.getChannelData(ch);
    for (let k = 0; k < frames; k++) {
      const at = data + (k * channels + ch) * step;
      if (at + step > v.byteLength) break;
      d[k] = bits === 16 ? v.getInt16(at) / 32768 : bits === 24 ? ((v.getInt8(at) << 16) | (v.getUint8(at + 1) << 8) | v.getUint8(at + 2)) / 8388608
        : bits === 32 ? v.getInt32(at) / 2147483648 : v.getInt8(at) / 128;
    }
  }
  return out;
}

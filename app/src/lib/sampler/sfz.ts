// SFZ: a plain-text description of a sample instrument (sfzformat.com).
// Headers open sections (<control>, <global>, <master>, <group>, <region>),
// and each region is a sample laid over keys and velocities; what a region
// leaves unsaid it takes from its group, master and global, in that order.
// What is read here is the common part that free libraries use (VCSL, VSCO 2,
// Karoryfer): keys, velocities, tuning, loudness, loops, round robin, the
// amplitude envelope, release triggers and choke groups.  Anything else is
// named in one warning per opcode with how many regions use it, never
// silently dropped.
import { folderOf, resolve, type SetFiles } from "./files";
import { noteOf, zone, type ImportedInstrument, type Parsed, type Zone } from "./zones";

type Opcodes = Record<string, string>;

/** Opcodes read into a zone (other spellings folded in by `ALIASES`). */
const KNOWN = new Set(["sample", "lokey", "hikey", "key", "lovel", "hivel", "pitch_keycenter", "pitch_keytrack", "tune", "transpose", "volume",
  "amplitude", "pan", "offset", "end", "loop_mode", "loop_start", "loop_end", "seq_length", "seq_position", "lorand", "hirand", "trigger",
  "ampeg_attack", "ampeg_hold", "ampeg_decay", "ampeg_sustain", "ampeg_release", "group", "off_by",
  "xfin_lovel", "xfin_hivel", "xfout_lovel", "xfout_hivel", "amp_veltrack", "rt_decay", "sw_last", "sw_lokey", "sw_hikey", "sw_default"]);
const ALIASES: Record<string, string> = { loopmode: "loop_mode", loopstart: "loop_start", loopend: "loop_end", pitch: "tune", polyphony_group: "group" };
/** Opcodes about the player's own screen or names: nothing to warn of. */
const QUIET = /^(hint_|label_cc|set_cc|set_hdcc|sw_label|region_label|group_label|master_label|global_label|note_name|key_label|image|#|ampeg_dynamic$|off_mode$)/;

const num = (v: string | undefined, otherwise: number) => { const n = v === undefined ? NaN : Number.parseFloat(v); return Number.isFinite(n) ? n : otherwise; };

/** Text with `//` and block comments taken out, line ends kept. */
function uncommented(text: string): string {
  return text.replace(/\/\*[\s\S]*?\*\//g, (m) => m.replace(/[^\n]/g, " ")).replace(/(^|[^:])\/\/.*$/gm, "$1");
}

/** A path from a folder, or failing that from a folder above it: a library's
 *  spare copies of its programs in a folder of their own name their includes
 *  and samples from where the originals stand. */
function upward(files: SetFiles, dir: string, relative: string): string | null {
  for (let from = dir; ; from = folderOf(from)) {
    const found = resolve(files, from, relative);
    if (found !== null || !from) return found;
  }
}

/** `#include` followed and `#define` put in, line by line in order. */
async function expanded(text: string, dir: string, files: SetFiles, read: (path: string) => Promise<string | null>, defines: Map<string, string>,
  warnings: string[], depth = 0): Promise<string> {
  const out: string[] = [];
  for (const raw of uncommented(text).split(/\r?\n|\r/)) {
    const define = /^\s*#define\s+(\$\w+)\s+(.*?)\s*$/.exec(raw);
    if (define) { defines.set(define[1], define[2]); continue; }
    const line = defines.size && raw.includes("$") ? raw.replace(/\$\w+/g, (name) => defines.get(name) ?? name) : raw;
    const include = /^\s*#include\s+"([^"]+)"/.exec(line);
    if (include) {
      // From the main file's folder, as players read them.
      const found = upward(files, dir, include[1]);
      const got = depth < 8 && found ? await read(found) : null;
      if (got === null) warnings.push(`The file it includes, ${include[1]}, is not in the set.`);
      else out.push(await expanded(got, dir, files, read, defines, warnings, depth + 1));
      continue;
    }
    out.push(line);
  }
  return out.join("\n");
}

type Token = { header: string } | { opcode: string; value: string };

/** Headers and opcodes in order.  A value runs to the next opcode, header or
 *  line end, so a sample's name may hold spaces ("sample=Piano C4 soft.wav"). */
export function tokens(text: string): Token[] {
  const out: Token[] = [];
  for (const line of text.split("\n")) {
    const re = /<\s*(\w+)\s*>|(?:^|(?<=\s|>))([A-Za-z0-9_$]+)=/g;
    const found: { at: number; end: number; header?: string; opcode?: string }[] = [];
    for (let m; (m = re.exec(line));) found.push({ at: m.index, end: m.index + m[0].length, header: m[1], opcode: m[2] });
    found.forEach((f, k) => {
      if (f.header) out.push({ header: f.header.toLowerCase() });
      else out.push({ opcode: f.opcode!.toLowerCase(), value: line.slice(f.end, k + 1 < found.length ? found[k + 1].at : line.length).trim() });
    });
  }
  return out;
}

/** The loop a WAV file carries in its `smpl` chunk: [start, end] in frames
 *  (end inclusive), or null.  SFZ's loop_mode with no loop points uses it. */
export function wavLoop(bytes: ArrayBuffer): [number, number] | null {
  const v = new DataView(bytes);
  if (v.byteLength < 12 || v.getUint32(0, false) !== 0x52494646 || v.getUint32(8, false) !== 0x57415645) return null;
  for (let p = 12; p + 8 <= v.byteLength;) {
    const id = v.getUint32(p, false), size = v.getUint32(p + 4, true);
    if (id === 0x736d706c && p + 8 + 36 + 24 <= v.byteLength && v.getUint32(p + 8 + 28, true) > 0) {
      const loop = p + 8 + 36;
      return [v.getUint32(loop + 8, true), v.getUint32(loop + 12, true)];
    }
    p += 8 + size + (size & 1);
  }
  return null;
}

/** One SFZ file as an instrument.  `path` is the file's own path in the set,
 *  for the folder its samples are named from; `read` gets an included file's
 *  text (by default from `files`). */
export async function parseSfz(text: string, path: string, files: SetFiles,
  read: (path: string) => Promise<string | null> = async (p) => (await files.get(p)?.text()) ?? null): Promise<Parsed> {
  const warnings: string[] = [], dir = folderOf(path);
  const all = tokens(await expanded(text, dir, files, read, new Map(), warnings));
  const control: Opcodes = {}, global: Opcodes = {}, master: Opcodes = {}, group: Opcodes = {};
  let region: Opcodes | null = null, at: Opcodes = control, section = "control";
  const regions: { ops: Opcodes; defaultPath: string; noteOffset: number; octaveOffset: number }[] = [];
  const close = () => {
    if (region) regions.push({ ops: { ...global, ...master, ...group, ...region }, defaultPath: control.default_path ?? "",
      noteOffset: num(control.note_offset, 0), octaveOffset: num(control.octave_offset, 0) });
    region = null;
  };
  const clear = (o: Opcodes) => { for (const k of Object.keys(o)) delete o[k]; };
  const ignored = new Set<string>();
  for (const t of all) {
    if ("header" in t) {
      close();
      section = t.header;
      if (section === "control") at = control;
      else if (section === "global") { clear(global); clear(master); clear(group); at = global; }
      else if (section === "master") { clear(master); clear(group); at = master; }
      else if (section === "group") { clear(group); at = group; }
      else if (section === "region") { region = {}; at = region; }
      else { ignored.add(section); at = {}; }       // <curve>, <effect>, <midi>: not used
      continue;
    }
    at[ALIASES[t.opcode] ?? t.opcode] = t.value;
  }
  close();
  for (const h of ignored) warnings.push(`Its <${h}> sections are not used.`);

  // Keyswitches (sw_last): a key outside the playing range chooses the way of
  // playing.  Here one way is played, the default (sw_default) or the lowest.
  const switched = regions.filter((r) => r.ops.sw_last !== undefined);
  let way: number | null = null;
  if (switched.length) {
    const noteAt = (r: (typeof regions)[number], v: string) => (noteOf(v, r.octaveOffset) ?? NaN) + r.noteOffset;
    const ways = [...new Set(switched.map((r) => noteAt(r, r.ops.sw_last)))].filter((n) => !Number.isNaN(n)).sort((a, b) => a - b);
    const chosen = switched.find((r) => r.ops.sw_default !== undefined);
    way = control.sw_default !== undefined ? noteAt(switched[0], control.sw_default) : chosen ? noteAt(chosen, chosen.ops.sw_default) : ways[0];
    if (!ways.includes(way)) way = ways[0];
    if (ways.length > 1) warnings.push(`It has ${ways.length} ways of playing chosen by keys (keyswitches); only one is played here, the one on ${way}.`);
  }

  const unknown = new Map<string, number>(), missing = new Set<string>(), zones: Zone[] = [];
  let generated = 0, silent = 0;
  for (const { ops, defaultPath, noteOffset, octaveOffset } of regions) {
    if (way !== null && ops.sw_last !== undefined && (noteOf(ops.sw_last, octaveOffset) ?? NaN) + noteOffset !== way) continue;
    // Each opcode not used is counted once a region (tune_curvecc1 and tune_curvecc2 are one "tune_curveccN").
    for (const g of new Set(Object.keys(ops).filter((k) => !KNOWN.has(k) && !QUIET.test(k)).map((k) => k.replace(/\d+/g, "N")))) unknown.set(g, (unknown.get(g) ?? 0) + 1);
    const sample = ops.sample;
    if (!sample) { silent++; continue; }
    if (sample.startsWith("*")) { generated++; continue; }
    const found = upward(files, dir, `${defaultPath}${sample}`);
    if (!found) { missing.add(`${defaultPath}${sample}`.replace(/\\/g, "/")); continue; }
    const note = (v: string | undefined, otherwise: number) => {
      if (v === undefined) return otherwise;
      const n = noteOf(v, octaveOffset);
      return n === null ? otherwise : n + noteOffset;
    };
    const key = note(ops.key, NaN);
    const lokey = note(ops.lokey, Number.isNaN(key) ? 0 : key), hikey = note(ops.hikey, Number.isNaN(key) ? 127 : key);
    let center = ops.pitch_keycenter && ops.pitch_keycenter.toLowerCase() !== "sample" ? note(ops.pitch_keycenter, 60) : Number.isNaN(key) ? 60 : key;
    center -= num(ops.transpose, 0);
    const track = num(ops.pitch_keytrack, 100);
    if (track !== 0 && track !== 100) unknown.set(`pitch_keytrack=${track}`, (unknown.get(`pitch_keytrack=${track}`) ?? 0) + 1);
    const end = ops.end === undefined ? null : num(ops.end, 0);
    if (end !== null && end <= 0) { silent++; continue; }     // end=-1 or 0: the region is not to sound
    const mode = (ops.loop_mode ?? "no_loop").toLowerCase();
    const seqLength = Math.round(num(ops.seq_length, 1));
    // Velocity crossfades: the zone sounds over both fades and is silent outside them.
    const fadeIn: [number, number] | undefined = ops.xfin_lovel !== undefined || ops.xfin_hivel !== undefined ? [num(ops.xfin_lovel, 0), num(ops.xfin_hivel, 0)] : undefined;
    const fadeOut: [number, number] | undefined = ops.xfout_lovel !== undefined || ops.xfout_hivel !== undefined ? [num(ops.xfout_lovel, 127), num(ops.xfout_hivel, 127)] : undefined;
    zones.push(zone({
      sample: found, lokey, hikey, lovel: Math.round(num(ops.lovel, fadeIn?.[0] ?? 0)), hivel: Math.round(num(ops.hivel, fadeOut?.[1] ?? 127)), fadeIn, fadeOut,
      key: track === 0 ? null : center,
      tune: num(ops.tune, 0),
      volume: num(ops.volume, 0) + (ops.amplitude !== undefined ? 20 * Math.log10(Math.max(1e-4, num(ops.amplitude, 100) / 100)) : 0),
      pan: Math.max(-1, Math.min(1, num(ops.pan, 0) / 100)),
      offset: Math.max(0, Math.round(num(ops.offset, 0))), end: end === null ? null : Math.round(end) + 1,
      loop: mode === "loop_continuous" ? "continuous" : mode === "loop_sustain" ? "sustain" : mode === "one_shot" ? "one_shot" : "none",
      loopStart: Math.round(num(ops.loop_start, 0)), loopEnd: Math.round(num(ops.loop_end, 0)),
      seq: seqLength > 1 ? [seqLength, Math.max(1, Math.min(seqLength, Math.round(num(ops.seq_position, 1))))] : null,
      rand: ops.lorand !== undefined || ops.hirand !== undefined ? [num(ops.lorand, 0), num(ops.hirand, 1)] : null,
      release: /^release/.test((ops.trigger ?? "").toLowerCase()),
      env: { attack: num(ops.ampeg_attack, 0), hold: num(ops.ampeg_hold, 0), decay: num(ops.ampeg_decay, 0),
        sustain: Math.max(0, Math.min(1, num(ops.ampeg_sustain, 100) / 100)), release: Math.max(0.001, num(ops.ampeg_release, 0.001)) },
      group: Math.round(num(ops.group, 0)), offBy: Math.round(num(ops.off_by, 0)),
      ...(ops.amp_veltrack !== undefined ? { velTrack: Math.max(0, Math.min(1, num(ops.amp_veltrack, 100) / 100)) } : {}),
      ...(ops.rt_decay !== undefined ? { releaseDecay: Math.max(0, num(ops.rt_decay, 0)) } : {}),
    }));
  }
  for (const [name, count] of [...unknown].sort((a, b) => b[1] - a[1])) warnings.push(`${count} ${count === 1 ? "region uses" : "regions use"} ${name}, which is not used here.`);
  if (generated) warnings.push(`${generated} ${generated === 1 ? "region is a tone" : "regions are tones"} the player makes itself (*sine and the like), not used.`);
  if (missing.size) warnings.push(`${missing.size} ${missing.size === 1 ? "sample is" : "samples are"} not in the set: ${[...missing].slice(0, 3).join(", ")}${missing.size > 3 ? ", …" : ""}.`);
  if (silent) warnings.push(`${silent} ${silent === 1 ? "region has" : "regions have"} nothing to sound.`);
  const name = path.split("/").pop()!.replace(/\.sfz$/i, "");
  const instrument: ImportedInstrument = { name, pitched: isPitched(zones, name), zones };
  return { format: "sfz", instruments: zones.length ? [instrument] : [], warnings };
}

/** Whether a set of zones is played by pitch.  Not where no zone follows the
 *  key (pitch_keytrack=0).  Yes where at least half the zones that follow the
 *  key span more than one key: samples stretched over ranges are a pitched
 *  instrument (a kit maps most drums one to a key, a few over ranges).
 *  Where every zone sits on one key, both a chromatically sampled instrument
 *  and a drum kit (a kick on 36, a snare on 38) look alike: then a name that
 *  says kit, drums, percussion or a drum's name, or fewer than 13 keys, or
 *  gaps between a quarter of the keys, is a kit.  A guess: the person can
 *  say otherwise. */
export function isPitched(zones: readonly Zone[], name = ""): boolean {
  const tracked = zones.filter((z) => z.key !== null);
  if (!tracked.length) return false;
  const spanning = tracked.filter((z) => z.hikey > z.lokey).length;
  if (spanning >= tracked.length / 2) return true;
  if (/\b(kit|drums?|percussion|perc|cymbals?|hi ?hats?|snares?|toms?|kicks?|noises|cajon|congas?|bongos?)\b/i.test(name.replace(/[_-]/g, " "))) return false;
  const keys = [...new Set(tracked.map((z) => z.lokey))].sort((a, b) => a - b);
  if (keys.length < 13) return false;
  const steps = keys.slice(1).filter((k, i) => k - keys[i] === 1).length;
  return steps >= 0.75 * (keys.length - 1);
}

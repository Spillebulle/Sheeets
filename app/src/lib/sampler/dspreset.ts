// Decent Sampler's `.dspreset`: XML, <DecentSampler><groups><group><sample>.
// After its developers' guide (decentsampler-developers-guide.readthedocs.io,
// "The <groups> element", read 2026-12-20): most attributes are inherited
// from <groups> to <group> to <sample>, the innermost winning; volumes are
// multiplied, not inherited; tunings and transposes are added; `globalPan`
// and `groupPan` are added to the pan.  Volumes are linear (0 to 1) or
// decibels ("-3dB"), tuning in half tones, envelope times in seconds.
import { folderOf, resolve, type SetFiles } from "./files";
import { isPitched } from "./sfz";
import { noteOf, zone, type Parsed, type Zone } from "./zones";

type Attrs = Record<string, string>;

const attrs = (e: Element | null): Attrs => {
  const out: Attrs = {};
  if (e) for (const a of Array.from(e.attributes)) out[a.name] = a.value;
  return out;
};
const num = (v: string | undefined, otherwise: number) => { const n = v === undefined ? NaN : Number.parseFloat(v); return Number.isFinite(n) ? n : otherwise; };
const yes = (v: string | undefined) => v !== undefined && v.trim().toLowerCase() === "true";

/** A volume as decibels, from "0.5" (linear) or "-6dB". */
export function decibels(v: string | undefined): number {
  if (v === undefined || !v.trim()) return 0;
  const t = v.trim();
  if (/db$/i.test(t)) return num(t.slice(0, -2), 0);
  const linear = num(t, 1);
  return linear <= 0 ? -96 : 20 * Math.log10(linear);
}

/** A note as Decent Sampler writes it: a number, or a name where C3 is 60
 *  (the JUCE habit it follows; its guide gives no table). */
const noteAt = (v: string | undefined, otherwise: number) => (v === undefined ? otherwise : noteOf(v, /^\s*-?\d+\s*$/.test(v) ? 0 : 1) ?? otherwise);

/** One .dspreset as an instrument.  `path` is its path in the set, for the
 *  folder its samples are named from. */
export function parseDspreset(xml: string, path: string, files: SetFiles): Parsed {
  const doc = new DOMParser().parseFromString(xml, "application/xml");
  if (doc.getElementsByTagName("parsererror").length || doc.documentElement.nodeName !== "DecentSampler") throw new Error(`${path} is not a Decent Sampler preset.`);
  const warnings: string[] = [], dir = folderOf(path), zones: Zone[] = [], missing = new Set<string>();
  const tags = new Map<string, number>(), tagOf = (list: string | undefined) => {
    const first = list?.split(",").map((t) => t.trim()).find(Boolean);
    if (!first) return 0;
    if (!tags.has(first)) tags.set(first, tags.size + 1);
    return tags.get(first)!;
  };
  let skipped = 0, sliced = 0;
  for (const groupsEl of Array.from(doc.documentElement.children).filter((e) => e.nodeName === "groups")) {
    const outer = attrs(groupsEl);
    for (const groupEl of Array.from(groupsEl.children).filter((e) => e.nodeName === "group")) {
      const middle = attrs(groupEl);
      if (middle.enabled !== undefined && !yes(middle.enabled)) continue;
      for (const sampleEl of Array.from(groupEl.children).filter((e) => e.nodeName === "sample")) {
        const inner = attrs(sampleEl), a: Attrs = { ...outer, ...middle, ...inner };
        // The ampEnv spellings win over the short ones.
        const env = (short: string, long: string) => a[long] ?? a[short];
        if (!a.path) { skipped++; continue; }
        const found = resolve(files, dir, a.path);
        if (!found) { missing.add(a.path); continue; }
        if (a.sampleMode && a.sampleMode !== "normal") sliced++;
        const trigger = (a.trigger ?? "attack").toLowerCase();
        if (trigger === "continuous") { skipped++; continue; }
        const root = noteAt(a.rootNote, 60), transpose = num(outer.globalTranspose, 0) + num(middle.transpose, 0) + num(inner.transpose, 0);
        const seqMode = (a.seqMode ?? "always").toLowerCase(), seqLength = Math.round(num(a.seqLength, 0)), seqPosition = Math.round(num(a.seqPosition, 1));
        const loop = yes(a.loopEnabled);
        zones.push(zone({
          sample: found,
          lokey: noteAt(a.loNote, 0), hikey: noteAt(a.hiNote, 127), lovel: Math.round(num(a.loVel, 0)), hivel: Math.round(num(a.hiVel, 127)),
          key: num(a.pitchKeyTrack, 1) === 0 ? null : root - transpose,
          tune: 100 * (num(outer.globalTuning, 0) + num(middle.groupTuning, 0) + num(inner.tuning, 0)),
          volume: decibels(outer.globalVolume ?? outer.volume) + decibels(middle.groupVolume ?? middle.volume) + decibels(inner.volume),
          pan: Math.max(-1, Math.min(1, (num(a.pan, 0) + num(outer.globalPan, 0) + num(middle.groupPan, 0)) / 100)),
          offset: Math.max(0, Math.round(num(a.start, 0))), end: a.end === undefined ? null : Math.round(num(a.end, 0)) + 1,
          loop: (a.ampEnvEnabled !== undefined && !yes(a.ampEnvEnabled)) ? "one_shot" : loop ? (a.loopDuringRelease === undefined || yes(a.loopDuringRelease) ? "continuous" : "sustain") : "none",
          // 0 and 0: the file's own loop markers, as Decent Sampler does.
          loopStart: Math.round(num(a.loopStart, 0)), loopEnd: Math.round(num(a.loopEnd, 0)),
          seq: seqMode !== "always" && seqLength > 1 ? [seqLength, Math.max(1, Math.min(seqLength, seqPosition))] : null,
          rand: null,
          release: trigger === "release",
          env: { attack: num(env("attack", "ampEnvAttack"), 0), hold: num(a.ampEnvHold, 0), decay: num(env("decay", "ampEnvDecay"), 0),
            sustain: Math.max(0, Math.min(1, num(env("sustain", "ampEnvSustain"), 1))), release: Math.max(0.001, num(env("release", "ampEnvRelease"), 0.1)) },
          group: tagOf(a.tags), offBy: tagOf(a.silencedByTags),
        }));
        // Round robin whose length is to be counted ("0, auto-detect"): fixed below.
        if (seqMode !== "always" && seqLength <= 1) zones[zones.length - 1].seq = [0, Math.max(1, seqPosition)];
      }
    }
  }
  // A length to count: the most positions any zone of the same keys has.
  for (const z of zones) if (z.seq && z.seq[0] === 0) {
    const most = Math.max(...zones.filter((o) => o.seq && o.lokey === z.lokey && o.hikey === z.hikey && o.lovel === z.lovel).map((o) => o.seq![1]));
    z.seq = most > 1 ? [most, z.seq[1]] : null;
  }
  if (missing.size) warnings.push(`${missing.size} ${missing.size === 1 ? "sample is" : "samples are"} not in the set: ${[...missing].slice(0, 3).join(", ")}${missing.size > 3 ? ", …" : ""}.`);
  if (skipped) warnings.push(`${skipped} samples have no file or are played by controllers only, not used.`);
  if (sliced) warnings.push(`${sliced} samples are sliced or stretched, played here as plain samples.`);
  if (doc.getElementsByTagName("effects").length) warnings.push("Its effects are not used.");
  if (!zones.length && !missing.size) {
    const tones = Array.from(doc.getElementsByTagName("*")).some((e) => /oscillator/i.test(e.nodeName));
    warnings.push(tones ? "It plays tones the player makes itself (oscillators), not recordings." : "It holds no recordings to play.");
  }
  const name = path.split("/").pop()!.replace(/\.dspreset$/i, "");
  return { format: "dspreset", instruments: zones.length ? [{ name, pitched: isPitched(zones, name), zones }] : [], warnings };
}

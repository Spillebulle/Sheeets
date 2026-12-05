// What Verovio drew, as places: the staves of every bar, the notes, and the
// signs round them.  The only module that reads the drawing.
import type { Bar, Said, Sign } from "./editor";
import type { Geo, Rect, StaffBox } from "./select";

export type DrawnSign = { cls: string; measure: number; text: string; rect: Rect };
export type Drawn = Geo & { signs: DrawnSign[] };

const SIGNS = ["dynam", "hairpin", "octave", "pedal", "harm", "repeatMark", "dir", "tempo", "reh"];

/** Where everything is, from the top left corner of the page.  `through` is
 *  the first bar that is not on it. */
export function measured(page: HTMLElement, bars: Bar[], through: number): Drawn {
  const corner = page.getBoundingClientRect();
  const of = (el: Element): Rect => { const r = el.getBoundingClientRect(); return { x: r.left - corner.left, y: r.top - corner.top, w: r.width, h: r.height }; };
  const staves: StaffBox[] = [], signs: DrawnSign[] = [];
  const heads = new Map<string, Rect>();
  const groups = [...page.querySelectorAll<SVGGElement>("g.measure")]
    .map((el) => ({ el, measure: Number(/^m-\d+-(\d+)$/.exec(el.id)?.[1] ?? NaN) })).filter((g) => !Number.isNaN(g.measure));
  let space = 0;
  groups.forEach(({ el, measure }, k) => {
    const upTo = Math.max(measure + 1, groups[k + 1]?.measure ?? through);
    let row = 0;
    for (const child of el.children) {
      if (child.classList.contains("staff")) {
        const lines = [...child.children].filter((c) => c.tagName === "path").map(of);
        if (lines.length) {
          const ys = lines.map((r) => r.y + r.h / 2);
          if (ys.length > 1 && !space) space = (ys[ys.length - 1] - ys[0]) / (ys.length - 1);
          const left = lines[0].x;
          // The music begins after the clef and what stands beside it.
          const inner = Math.max(left, ...[...child.querySelectorAll(".clef, .keySig, .meterSig")].map(of).filter((r) => r.w && r.x < left + lines[0].w / 2).map((r) => r.x + r.w));
          staves.push({ row, measure, upTo, ys, left, inner, right: left + lines[0].w });
        }
        row += 1;
        continue;
      }
      const cls = SIGNS.find((name) => child.classList.contains(name));
      if (cls) {
        const r = of(child);
        if (r.w || r.h) signs.push({ cls, measure, text: (child.textContent ?? "").replace(/\s+/g, " ").trim(), rect: r });
      }
    }
  });
  for (const bar of bars) for (const ev of bar.events) {
    const el = page.querySelector(`#${CSS.escape(ev.id)}`);
    if (el) heads.set(ev.id, of(el.querySelector(".notehead") ?? el));
  }
  if (!space) space = [...heads.values()].find((r) => r.h)?.h ?? 10;
  return { space, staves, heads, signs };
}

/** What an edit will do to the drawing, done to it at once: notes moved up or
 *  down stand where they will stand, what is taken away fades.  The page drawn
 *  again takes its place a moment later.  Returns the way back, for an edit
 *  that could not be made. */
export function foretold(page: HTMLElement, ops: { op: string; notes?: number[]; note?: number; steps?: unknown }[], idOf: (op: never, note: number) => string): () => void {
  const back: (() => void)[] = [];
  for (const op of ops) {
    const moves = op.op === "move" && typeof op.steps === "number";
    if (!moves && op.op !== "delete" && op.op !== "rest") continue;
    for (const n of op.notes ?? (op.note !== undefined ? [op.note] : [])) {
      const el = page.querySelector<SVGGElement>(`[id="${idOf(op as never, n)}"]`);
      if (!el) continue;
      if (!moves) { el.style.opacity = "0.25"; back.push(() => { el.style.opacity = ""; }); continue; }
      const ys = [...(el.closest("g.staff")?.children ?? [])].map((c) => /^M\s*[-\d.]+[ ,]+([-\d.]+)\s*L/.exec(c.getAttribute("d") ?? "")?.[1]).filter(Boolean).map(Number);
      if (ys.length < 2) continue;
      const half = (Math.max(...ys) - Math.min(...ys)) / (ys.length - 1) / 2;
      el.setAttribute("transform", `translate(0 ${-(op.steps as number) * half})`);
      back.push(() => el.removeAttribute("transform"));
    }
  }
  return () => back.forEach((undo) => undo());
}

export type Held = { p: number; part: string; measure: number } & ({ what: "sign"; sign: Sign } | { what: "text"; said: Said });

const CLASS: Record<string, (held: Held) => boolean> = {
  dynam: (h) => h.what === "sign" && h.sign.kind === "dynamic",
  hairpin: (h) => h.what === "sign" && (h.sign.kind === "crescendo" || h.sign.kind === "diminuendo"),
  octave: (h) => h.what === "sign" && /^(8|15|22)v|^(8|15|22)m|octave/.test(h.sign.kind),
  pedal: (h) => h.what === "sign" && h.sign.kind === "pedal",
  harm: (h) => h.what === "sign" && h.sign.kind === "chord",
  repeatMark: (h) => h.what === "sign" && ["segno", "coda", "words"].includes(h.sign.kind),
  dir: (h) => h.what === "text" ? h.said.kind === "expression" || h.said.kind === "instrument" : h.sign.kind === "words" || h.sign.kind === "other",
  tempo: (h) => h.what === "text" && h.said.kind === "tempo",
  reh: (h) => h.what === "text" && h.said.kind === "rehearsal",
};
const words = (h: Held) => (h.what === "text" ? h.said.text : h.sign.text);
const plain = (text: string) => text.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, "");

/**
 * Which sign of the file a drawn one is.  The drawing has no names for them:
 * the ones of a bar are drawn in the order the file has them, so it is the
 * one that says the same, and among several the one at the same place in line.
 */
export function heldBy(drawn: DrawnSign[], one: DrawnSign, bars: Bar[]): Held | null {
  const of = (bar: Bar) => ({ p: bar.p, part: bar.part, measure: bar.measure });
  const all: Held[] = bars.filter((b) => b.measure === one.measure).sort((a, b) => a.p - b.p).flatMap((bar) => [
    ...bar.texts.map((said): Held => ({ ...of(bar), what: "text", said })), ...bar.signs.map((sign): Held => ({ ...of(bar), what: "sign", sign }))]);
  const mine = all.filter(CLASS[one.cls] ?? (() => false));
  const beside = drawn.filter((d) => d.measure === one.measure && d.cls === one.cls);
  const same = one.text ? mine.filter((h) => plain(words(h)) === plain(one.text)) : [];
  if (same.length) return same[Math.min(beside.filter((d) => plain(d.text) === plain(one.text)).indexOf(one), same.length - 1)];
  return mine[Math.min(beside.indexOf(one), mine.length - 1)] ?? null;
}

/** The sign at a point, or within a finger's width of it. */
export function signAt(drawn: Drawn, x: number, y: number, reach: number): DrawnSign | null {
  let best: DrawnSign | null = null, gap = reach;
  for (const s of drawn.signs) {
    const dx = Math.max(s.rect.x - x, 0, x - s.rect.x - s.rect.w), dy = Math.max(s.rect.y - y, 0, y - s.rect.y - s.rect.h);
    const d = Math.hypot(dx, dy);
    // Of two that are both under the finger the smaller is meant: a dynamic
    // stands inside the box of its hairpin.
    if (d < gap || (best && d === gap && s.rect.w * s.rect.h < best.rect.w * best.rect.h)) { gap = d; best = s; }
  }
  return best;
}

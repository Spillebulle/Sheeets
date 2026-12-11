// Everything written over or under one bar, as a list to choose from: its
// texts, its signs, and the end of a dashed line a text in a bar before it
// began ("poco accel. - - -").  What Edit lists under the music when a bar is
// selected, and what W steps through (the owner, 2026-12-11: "all text above
// should be listed so I can edit or remove it").
import type { Held } from "./drawn";
import type { Bar, Said, Sign } from "./editor";

export type Beside = { held: Held; label: string; title: string; key: string };

const SIGN_NAMES: Record<string, string> = {
  crescendo: "Crescendo", diminuendo: "Diminuendo", "8va": "8va line", "8vb": "8vb line", "15ma": "15ma line", "15mb": "15mb line",
  pedal: "Pedal line", "octave-shift": "Octave line", wedge: "Hairpin", segno: "Segno", coda: "Coda", other: "Sign",
};
const KIND_NAMES: Record<string, string> = { tempo: "Tempo", expression: "How to play", instrument: "Change of instrument", rehearsal: "Rehearsal mark" };

export function signName(sign: Pick<Sign, "kind" | "text">): string {
  if (sign.kind === "chord") return `Chord ${sign.text}`;
  return SIGN_NAMES[sign.kind] ?? sign.text;
}

/** The items of a bar.  `known` finds the bar a line began in, for its text
 *  as it stands; `name` says a bar's printed number. */
export function besideBar(bar: Bar, known: (p: number, measure: number) => Bar | undefined, name: (measure: number) => string): Beside[] {
  const at = { p: bar.p, part: bar.part };
  const lines = bar.dashed ?? [];
  const out: Beside[] = bar.texts.map((said) => {
    const line = lines.find((d) => d.from === bar.measure && d.i === said.i);
    const lasts = !line ? "" : line.to === null ? " (line to the end)" : line.to === bar.measure ? " (with a line)" : ` (line to bar ${name(line.to)})`;
    return { held: { ...at, measure: bar.measure, what: "text", said }, label: `${said.text}${lasts}`,
      title: `${KIND_NAMES[said.kind] ?? "Text"}: select it to change it or take it out`, key: `t${said.i}` };
  });
  for (const line of lines) {
    if (line.from >= bar.measure) continue;
    const there = known(bar.p, line.from)?.texts[line.i];
    const said: Said = there ?? { i: line.i, kind: "tempo", text: line.text, placement: "above", note: null, staff: 1 };
    out.push({ held: { ...at, measure: line.from, what: "text", said }, label: `${line.text} (line from bar ${name(line.from)})`,
      title: `The line after a text in bar ${name(line.from)}: select the text to change it, end its line elsewhere or take both out`, key: `l${line.from}.${line.i}` });
  }
  for (const sign of bar.signs) {
    out.push({ held: { ...at, measure: bar.measure, what: "sign", sign }, label: signName(sign),
      title: `${sign.kind === "dynamic" ? "Dynamic" : signName(sign)}: select it to take it out or put it on the other side`, key: `s${sign.i}` });
  }
  return out;
}

/** Whether a held text or sign is the one an item names. */
export function isHeld(item: Beside, held: Held | null): boolean {
  if (!held || held.p !== item.held.p || held.measure !== item.held.measure || held.what !== item.held.what) return false;
  return held.what === "text" ? item.held.what === "text" && held.said.i === item.held.said.i
    : item.held.what === "sign" && held.sign.i === item.held.sign.i;
}

/** The item `by` on from the one held, round the end; the first (or last) where none is held. */
export function stepped(items: Beside[], held: Held | null, by: 1 | -1): Beside | null {
  if (!items.length) return null;
  const now = items.findIndex((item) => isHeld(item, held));
  if (now < 0) return by > 0 ? items[0] : items[items.length - 1];
  return items[(now + by + items.length) % items.length];
}

// Pages drawn by the engraver the app draws with (Verovio 6.4.1's
// WebAssembly, with the options the desk draws a page with: `render.options`
// and `viewer.LINES`), for the patch tests: real drawings, not written by
// hand.  A made-up part of one staff, bars of four quarters (or eight
// eighths where a bar was "written into"), named as the desk names them
// (`m-0-12`, `n-0-12-3`).
//
// How a write re-breaks the lines (`viewer.Print.page`): the lines before
// the line of the first bar written into keep the breaks of the page shown,
// and from there on the engraver breaks them itself.  Here: the page shown
// has its lines start at `lines` (Verovio's "line" breaks), and a page after
// a write keeps those up to `until` and is broken "smart" after.

import createVerovioModule from "verovio/wasm";
import { VerovioToolkit } from "verovio/esm";

const STEPS = "CDEFGAB";

export type Written = {
  /** Bars written into, with eight eighths instead of four quarters. */
  eighths?: number[];
  /** Bars whose first note is a step higher. */
  higher?: number[];
  /** Bars whose first note is an octave and more lower, under the staff. */
  lower?: number[];
};

export function musicxml(bars: number, lines: number[], written: Written = {}): string {
  let out = `<?xml version="1.0"?><score-partwise version="4.0"><part-list><score-part id="P1"><part-name>Flute</part-name></score-part></part-list><part id="P1">`;
  for (let m = 0; m < bars; m++) {
    out += `<measure number="${m + 1}" id="m-0-${m}">`;
    if (m === 0) out += `<attributes><divisions>2</divisions><key><fifths>0</fifths></key><time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes>`;
    if (m > 0 && lines.includes(m)) out += `<print new-system="yes"/>`;
    const eighths = written.eighths?.includes(m), notes = eighths ? 8 : 4;
    for (let k = 0; k < notes; k++) {
      const step = (m + k + (k === 0 && written.higher?.includes(m) ? 1 : 0)) % 7;
      out += `<note id="n-0-${m}-${k}"><pitch><step>${STEPS[step]}</step><octave>${k === 0 && written.lower?.includes(m) ? 3 : 5}</octave></pitch><duration>${8 / notes}</duration><type>${eighths ? "eighth" : "quarter"}</type></note>`;
    }
    out += `</measure>`;
  }
  return out + `</part></score-partwise>`;
}

const OPTIONS: Record<string, unknown> = {
  pageWidth: 2100, pageHeight: 2970, adjustPageHeight: false, breaks: "smart",
  svgAdditionalAttribute: ["measure@n"], footer: "none", header: "none", multiRestStyle: "block",
  breaksSmartSb: 0.6, shrinkToFit: true,
};

export type Engraver = {
  /** Page 1 of a made-up part as the page shown draws it: its lines begin at `lines`. */
  shown(bars: number, lines: number[], written?: Written): string;
  /** Page 1 after a write: the lines up to `until` kept, the engraver's own after. */
  written(bars: number, lines: number[], until: number, written: Written): string;
};

let seed = 0;
/** A page in the shape of the device's screen, as the desk draws it there
 *  (`viewer.FILLED`, `s2100x3350`): its lines spread over its height. */
export const SCREEN = { pageHeight: 3350, justifyVertically: true };

export async function engraver(page: Record<string, unknown> = {}): Promise<Engraver> {
  const module = await createVerovioModule();
  module.cwrap("enableLog", null, ["number"])(1);              // errors only, as the desk's worker
  const made = new VerovioToolkit(module);
  const draw = (music: string, options: Record<string, unknown>) => {
    options = { ...page, ...options };
    made.resetOptions();
    // (a seed of its own for every drawing, as every drawing of the desk is named afresh)
    made.setOptions({ ...OPTIONS, ...options, xmlIdSeed: ++seed } as Parameters<VerovioToolkit["setOptions"]>[0]);
    made.loadData(music);
    return made.renderToSVG(1);
  };
  return {
    shown: (bars, lines, written) => draw(musicxml(bars, lines, written), { breaks: "line" }),
    written: (bars, lines, until, written) =>
      draw(musicxml(bars, lines.filter((b) => b <= until), written), {}),
  };
}

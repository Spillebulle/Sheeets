// The small screen of a Komplete Kontrol M32 (and of the A-series beside it):
// 128 x 32 pixels, one bit each, written by the host as two output reports.
//
// The format is the A-series one, from kontrol-rs (github.com/UncleAndy/kontrol-rs,
// `doc/kontrol_usb_re.cpp`, `src/screen.rs`), and the M32's own HID report
// descriptor agrees with it: report 0xE0 carries four 16-bit numbers and 256
// bytes, i.e. `e0  x(2) page(2) width(2) pages(2)  <256 bytes>`, here always
// x 0, width 128, two pages (sixteen rows) at page 0 or page 2. Inside a page,
// byte N is column N and its bit 0 is the top row of those eight.
//
// Nothing here talks to a device: a frame goes in, report bytes come out.
import { ICON_ROWS, ICON_SIZE } from "./icons.gen";

export const WIDTH = 128;
export const HEIGHT = 32;
export const PAGE_BYTES = WIDTH;
export const FRAME_BYTES = (HEIGHT / 8) * PAGE_BYTES;
export const SCREEN_REPORT = 0xe0;

/** A frame: 512 bytes, page by page, a set bit a lit pixel. */
export type Frame = Uint8Array;

export const blank = (): Frame => new Uint8Array(FRAME_BYTES);

/** The two reports (without their report id) that put `frame` on the screen.
 *  `inverted`: the A49 lights a pixel whose bit is clear (measured by
 *  kontrol-rs); whether the M32 does too is set by `M32_SCREEN_INVERTED`. */
export function screenReports(frame: Frame, inverted: boolean): Uint8Array[] {
  const out: Uint8Array[] = [];
  for (const page of [0, 2]) {
    const r = new Uint8Array(8 + 2 * PAGE_BYTES);
    r.set([0x00, 0x00, page, 0x00, WIDTH, 0x00, 0x02, 0x00]);
    for (let k = 0; k < 2 * PAGE_BYTES; k++) {
      const b = frame[page * PAGE_BYTES + k];
      r[8 + k] = inverted ? ~b & 0xff : b;
    }
    out.push(r);
  }
  return out;
}

export function setPixel(frame: Frame, x: number, y: number, on = true) {
  if (x < 0 || x >= WIDTH || y < 0 || y >= HEIGHT) return;
  const at = (y >> 3) * PAGE_BYTES + x, bit = 1 << (y & 7);
  frame[at] = on ? frame[at] | bit : frame[at] & ~bit;
}

export const pixel = (frame: Frame, x: number, y: number): boolean =>
  x >= 0 && x < WIDTH && y >= 0 && y < HEIGHT && (frame[(y >> 3) * PAGE_BYTES + x] & (1 << (y & 7))) !== 0;

// A 5 x 7 font (the classic one of small displays, as in Adafruit GFX's
// glcdfont), printable ASCII from 0x20; each glyph five columns, bit 0 the top.
const ASCII = [
  "0000000000", "00005f0000", "0007000700", "147f147f14", "242a7f2a12", "2313086462", "3649562050", "0008070300",
  "001c224100", "0041221c00", "2a1c7f1c2a", "08083e0808", "0080703000", "0808080808", "0000606000", "2010080402",
  "3e5149453e", "00427f4000", "7249494946", "2141494d33", "1814127f10", "2745454539", "3c4a494931", "4121110907",
  "3649494936", "464949291e", "0000140000", "0040340000", "0008142241", "1414141414", "0041221408", "0201590906",
  "3e415d594e", "7c1211127c", "7f49494936", "3e41414122", "7f4141413e", "7f49494941", "7f09090901", "3e41415173",
  "7f0808087f", "00417f4100", "2040413f01", "7f08142241", "7f40404040", "7f021c027f", "7f0408107f", "3e4141413e",
  "7f09090906", "3e4151215e", "7f09192946", "2649494932", "03017f0103", "3f4040403f", "1f2040201f", "3f4038403f",
  "6314081463", "0304780403", "6159494d43", "007f414141", "0204081020", "004141417f", "0402010204", "4040404040",
  "0003070800", "2054547840", "7f28444438", "3844444428", "384444287f", "3854545418", "00087e0902", "18a4a49c78",
  "7f08040478", "00447d4000", "2040403d00", "7f10284400", "00417f4000", "7c04780478", "7c08040478", "3844444438",
  "fc18242418", "18242418fc", "7c08040408", "4854545424", "04043f4424", "3c4040207c", "1c2040201c", "3c4030403c",
  "4428102844", "4c9090907c", "4464544c44", "0008364100", "0000770000", "0041360800", "0201020402",
];
// Norwegian letters, which an instrument's name may carry; anything else
// outside ASCII falls back to its letter without the accent, then to "?".
const EXTRA: Record<string, string> = {
  "æ": "2454785458", "ø": "5864544c34", "å": "2055567940", "Æ": "7e097f4949", "Ø": "3e615d433e", "Å": "702c2b2c70",
};
const glyph = (c: string): number[] => {
  let hex = EXTRA[c];
  if (!hex) {
    let code = c.charCodeAt(0);
    if (code < 0x20 || code > 0x7e) {
      const plain = c.normalize("NFD")[0];
      code = plain && plain.charCodeAt(0) >= 0x20 && plain.charCodeAt(0) <= 0x7e ? plain.charCodeAt(0) : 0x3f;
    }
    hex = ASCII[code - 0x20];
  }
  return [0, 2, 4, 6, 8].map((k) => parseInt(hex.slice(k, k + 2), 16));
};

/** Characters on one line in the small font (6 px each, with the gap). */
export const LINE_CHARS = Math.floor(WIDTH / 6);

/** Draw `text` with its top-left at (x, y); `scale` 2 doubles every pixel.
 *  Returns the x after the last character. */
export function text(frame: Frame, x: number, y: number, s: string, scale = 1): number {
  for (const c of Array.from(s)) {
    if (x >= WIDTH) break;
    const cols = glyph(c);
    for (let col = 0; col < 5; col++)
      for (let row = 0; row < 8; row++)
        if (cols[col] & (1 << row))
          for (let dx = 0; dx < scale; dx++) for (let dy = 0; dy < scale; dy++) setPixel(frame, x + col * scale + dx, y + row * scale + dy);
    x += 6 * scale;
  }
  return x;
}

export const textWidth = (s: string, scale = 1) => Array.from(s).length * 6 * scale - scale;

/** Fit a string into `chars` characters, with an ellipsis-like "." when cut. */
export function fit(s: string, chars: number): string {
  const a = Array.from(s.trim());
  return a.length <= chars ? a.join("") : a.slice(0, Math.max(0, chars - 1)).join("") + ".";
}

/** Bold, for the first line, in the keyboard's own manner (a heavy line
 *  over a plain one): the small font's rows doubled and its columns widened
 *  to 2-1-2-1-2, 8 px by 14 (16 with a descender), 9 px a character. */
export function boldText(frame: Frame, x: number, y: number, s: string): number {
  const widths = [2, 1, 2, 1, 2];
  for (const c of Array.from(s)) {
    if (x >= WIDTH) break;
    const cols = glyph(c);
    let cx = x;
    for (let col = 0; col < 5; col++) {
      for (let row = 0; row < 8; row++)
        if (cols[col] & (1 << row))
          for (let dx = 0; dx < widths[col]; dx++) for (let dy = 0; dy < 2; dy++) setPixel(frame, cx + dx, y + 2 * row + dy);
      cx += widths[col];
    }
    x += 9;
  }
  return x;
}

/** The pictures beside the first line: the app's own Lucide icons, drawn
 *  once at 15 px, one bit a pixel, by `tools/m32-icons.mjs`. The screen is a
 *  plain bitmap; the keyboard has no icon set a host can call on. */
export type Icon = keyof typeof ICON_ROWS;
export const ICONS = Object.keys(ICON_ROWS) as Icon[];

export function icon(frame: Frame, x: number, y: number, name: Icon) {
  ICON_ROWS[name].forEach((row, dy) => { for (let dx = 0; dx < ICON_SIZE; dx++) if (row & (1 << dx)) setPixel(frame, x + dx, y + dy); });
}

/** What Sheeets puts on the screen, in the keyboard's own layout: a small
 *  picture and a bold first line (the instrument), a plain second line
 *  (what the knobs do, or what is playing). */
export type Screen = { title: string; line?: string; icon?: Icon;
  /** Characters of the title scrolled off to the left (a long name, scrolling). */
  from?: number };

export const TITLE_CHARS = Math.floor((WIDTH - ICON_SIZE - 3) / 9);

/** How many characters of the title fit beside its icon. */
export const titleRoom = (s: Screen): number => Math.floor((WIDTH - (s.icon ? ICON_SIZE + 3 : 0)) / 9);
/** How far a title has to scroll to show its end (0: it fits). */
export const titleOver = (s: Screen): number => Math.max(0, Array.from(s.title.trim()).length - titleRoom(s));

export function page(s: Screen): Frame {
  const f = blank();
  let x = 0;
  if (s.icon) { icon(f, 0, 0, s.icon); x = ICON_SIZE + 3; }
  const title = Array.from(s.title.trim()).slice(Math.max(0, s.from ?? 0)).join("");
  boldText(f, x, 0, s.from ? title.slice(0, titleRoom(s)) : fit(title, titleRoom(s)));
  if (s.line?.trim()) text(f, 0, 22, fit(s.line, LINE_CHARS));
  return f;
}

/** The frame as text (`#` lit), for tests and for looking at without hardware. */
export function ascii(frame: Frame): string {
  const rows: string[] = [];
  for (let y = 0; y < HEIGHT; y++) {
    let r = "";
    for (let x = 0; x < WIDTH; x++) r += pixel(frame, x, y) ? "#" : ".";
    rows.push(r);
  }
  return rows.join("\n");
}

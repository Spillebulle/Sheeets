import { describe, expect, it } from "vitest";

/**
 * Two names, everywhere (root CLAUDE.md, "Two names: the original and the
 * reading"). What the owner uploaded is the original; what Sheeets read from
 * it is the reading. This guard reads every string the app can show and fails
 * on an old name for either. Internal names (`scan`, `scanPath`, `file`, CSS
 * classes, data keys) are not shown and are not read: a string is taken only
 * when it holds a space or starts with a capital, and in markup only the text
 * and the title, aria-label, placeholder and label attributes.
 * `tests/test_naming.py` is the same guard over the server's doubt texts.
 */
const OLD = /\b(scans?|scanned|the page|the PDF|the (uploaded )?file|whole file|its file|(the )?transcription|the result)\b/gi;

const ALLOWED: { pattern: RegExp; why: string }[] = [
  { pattern: /\bpage turns?\b/gi, why: "a page of music is turned; it is not the original" },
  { pattern: /\bthe page (shown|you are on|on the stand|before|after)\b/gi, why: "the page of music on the screen" },
  { pattern: /\b(draw|drawn|drawing|write|writing|marked|marking|markings) on the page\b/gi, why: "drawing on a page of music, the Play tool" },
  { pattern: /\b(turns?|turning) the page\b/gi, why: "turning a page of music, on the stand or in a set list" },
  { pattern: /\bacross the page\b/gi, why: "where a heading stands across a page of music" },
  { pattern: /\bthe downloaded file\b/gi, why: "a file the app downloads, not the reading" },
];

/** Same length, newlines kept, so offsets still give lines. */
const blank = (s: string) => s.replace(/[^\n]/g, " ");

function lineAt(source: string, at: number): number {
  let n = 1;
  for (let i = 0; i < at && i < source.length; i++) if (source[i] === "\n") n++;
  return n;
}

type Found = { at: number; text: string };

/** The end of a quoted string starting at `i` (the quote), past the closing quote. */
function endOfQuote(src: string, i: number): number {
  const q = src[i];
  let j = i + 1;
  while (j < src.length && src[j] !== q) {
    if (src[j] === "\\") j++;
    else if (src[j] === "\n" && q !== "`") break;
    j++;
  }
  return j + 1;
}

/**
 * String and template literals in code, comments skipped, a template's holes
 * as "{}" and the strings inside the holes read as well.
 */
function literals(src: string, offset: number, out: Found[]): void {
  let i = 0;
  let prev = "";
  while (i < src.length) {
    const c = src[i];
    const d = src[i + 1];
    if (c === "/" && d === "/") {
      while (i < src.length && src[i] !== "\n") i++;
      continue;
    }
    if (c === "/" && d === "*") {
      const e = src.indexOf("*/", i + 2);
      i = e < 0 ? src.length : e + 2;
      continue;
    }
    if (c === "/" && (prev === "" || /[(,=:[!&|?{};+\-*%<>~^]/.test(prev) || /\b(return|typeof|in|of)$/.test(src.slice(Math.max(0, i - 7), i).trimEnd()))) {
      // A regular expression literal: skip it whole, its quotes are not strings.
      let j = i + 1;
      let cls = false;
      while (j < src.length && src[j] !== "\n") {
        if (src[j] === "\\") j++;
        else if (src[j] === "[") cls = true;
        else if (src[j] === "]") cls = false;
        else if (src[j] === "/" && !cls) break;
        j++;
      }
      i = j + 1;
      while (i < src.length && /[a-z]/i.test(src[i])) i++;
      prev = "x";
      continue;
    }
    if (c === '"' || c === "'") {
      const e = endOfQuote(src, i);
      out.push({ at: offset + i + 1, text: src.slice(i + 1, e - 1) });
      i = e;
      prev = "x";
      continue;
    }
    if (c === "`") {
      let j = i + 1;
      let text = "";
      while (j < src.length && src[j] !== "`") {
        if (src[j] === "\\") {
          text += src[j + 1] ?? "";
          j += 2;
          continue;
        }
        if (src[j] === "$" && src[j + 1] === "{") {
          const e = endOfBraces(src, j + 1);
          literals(src.slice(j + 2, e - 1), offset + j + 2, out);
          text += "{}";
          j = e;
          continue;
        }
        text += src[j];
        j++;
      }
      out.push({ at: offset + i + 1, text });
      i = j + 1;
      prev = "x";
      continue;
    }
    if (!/\s/.test(c)) prev = c;
    i++;
  }
}

/** Past the `}` matching the `{` at `i`, strings and templates inside skipped. */
function endOfBraces(src: string, i: number): number {
  let depth = 0;
  let j = i;
  while (j < src.length) {
    const c = src[j];
    if (c === '"' || c === "'" || c === "`") {
      if (c === "`") {
        let k = j + 1;
        while (k < src.length && src[k] !== "`") {
          if (src[k] === "\\") k += 2;
          else if (src[k] === "$" && src[k + 1] === "{") k = endOfBraces(src, k + 1);
          else k++;
        }
        j = k + 1;
      } else j = endOfQuote(src, j);
      continue;
    }
    if (c === "{") depth++;
    else if (c === "}") {
      depth--;
      if (depth === 0) return j + 1;
    }
    j++;
  }
  return src.length;
}

const SHOWN_ATTRS = new Set(["title", "aria-label", "placeholder", "label"]);

/** The markup of a Svelte file: text, the shown attributes, and strings in expressions. */
function markup(src: string, out: Found[]): void {
  let i = 0;
  let run = "";
  let runAt = -1;
  const flush = () => {
    if (runAt >= 0) out.push({ at: runAt, text: run });
    run = "";
    runAt = -1;
  };
  while (i < src.length) {
    const c = src[i];
    if (c === "{") {
      const e = endOfBraces(src, i);
      const inner = src.slice(i + 1, e - 1);
      literals(inner.replace(/^[#:/@]\w*/, (m) => " ".repeat(m.length)), i + 1, out);
      if (/^[#:/@]/.test(inner)) flush();
      else {
        if (runAt < 0) runAt = i;
        run += "{}";
      }
      i = e;
      continue;
    }
    if (c === "<" && /[a-zA-Z/!]/.test(src[i + 1] ?? "")) {
      flush();
      i = tag(src, i, out);
      continue;
    }
    if (runAt < 0 && !/\s/.test(c)) runAt = i;
    if (runAt >= 0) run += c;
    i++;
  }
  flush();
}

/** One tag from its `<`: the shown attributes' text and every expression's strings. */
function tag(src: string, i: number, out: Found[]): number {
  let j = i + 1;
  while (j < src.length && src[j] !== ">") {
    if (src[j] === "{") {
      const e = endOfBraces(src, j);
      literals(src.slice(j + 1, e - 1), j + 1, out);
      j = e;
      continue;
    }
    const name = /^[^\s=>/{"']+/.exec(src.slice(j))?.[0];
    if (!name) {
      j++;
      continue;
    }
    j += name.length;
    if (src[j] !== "=") continue;
    j++;
    const q = src[j];
    if (q !== '"' && q !== "'") continue;
    let k = j + 1;
    let text = "";
    while (k < src.length && src[k] !== q) {
      if (src[k] === "{") {
        const e = endOfBraces(src, k);
        literals(src.slice(k + 1, e - 1), k + 1, out);
        text += "{}";
        k = e;
        continue;
      }
      text += src[k];
      k++;
    }
    if (SHOWN_ATTRS.has(name.toLowerCase())) out.push({ at: j + 1, text });
    j = k + 1;
  }
  return j + 1;
}

function shownStrings(source: string, file: string): { line: number; text: string }[] {
  const found: Found[] = [];
  if (file.endsWith(".svelte")) {
    let s = source.replace(/<style[\s\S]*?<\/style>/g, blank).replace(/<!--[\s\S]*?-->/g, blank);
    s = s.replace(/(<script[^>]*>)([\s\S]*?)(<\/script>)/g, (whole, open: string, body: string, close: string, at: number) => {
      literals(body, at + open.length, found);
      return blank(whole);
    });
    markup(s, found);
  } else literals(source, 0, found);
  return found
    .map(({ at, text }) => ({ line: lineAt(source, at), text: text.replace(/\s+/g, " ").trim() }))
    .filter(({ text }) => text && text !== "{}" && (/ /.test(text) || /^[A-Z]/.test(text)))
    .sort((a, b) => a.line - b.line);
}

function oldWords(text: string): string[] {
  let rest = text;
  for (const { pattern } of ALLOWED) rest = rest.replace(pattern, (m) => "_".repeat(m.length));
  return [...rest.matchAll(OLD)].map((m) => m[0]);
}

const sources = import.meta.glob("../**/*.{svelte,ts}", { query: "?raw", import: "default", eager: true }) as Record<string, string>;

describe("two names: the original and the reading", () => {
  it("the guard sees an old word in a tooltip and leaves an internal name alone", () => {
    expect(shownStrings(`<button title="Show the scan"></button><script>const k = "scan";</script>`, "X.svelte").map((s) => s.text)).toEqual(["Show the scan"]);
  });
  it("a page of music is not the original", () => expect(oldWords("Turn the page shown")).toEqual([]));
  it("the guard reads markup text with its holes, and a template's holes", () => {
    expect(shownStrings(`<p>The file has {n} bars</p>`, "X.svelte").map((s) => s.text)).toEqual(["The file has {} bars"]);
    expect(shownStrings("const t = `the scan of ${n === 1 ? \"one page\" : \"pages\"}`;", "x.ts").map((s) => s.text)).toEqual(["one page", "the scan of {}"]);
  });
  it("a comment and a style are not shown", () => {
    expect(shownStrings(`<!-- the scan --><style>.x::after { content: "the scan"; }</style><script>// "the scan"\n/* 'the file' */</script>`, "X.svelte")).toEqual([]);
  });
  it("no shown string in the app uses an old name for the original or the reading", () => {
    const found = Object.entries(sources)
      .filter(([f]) => !/\.test\.ts$/.test(f))
      .flatMap(([f, t]) => shownStrings(t, f).filter((s) => oldWords(s.text).length).map((s) => `${f}:${s.line} ${s.text}`));
    if (found.length) console.log("NAMING\n" + found.join("\n"));
    expect(found).toEqual([]);
  });
});

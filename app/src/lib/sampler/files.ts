// The files of a sample library as the person chose them: a folder (each file
// with its path inside it) or a zip, made into one map of path to contents.
// Paths use forward slashes and keep their case; finding a file by a path an
// instrument names is done without case, as Windows-made libraries expect.
// The zip reader is our own (stored and deflated entries, the browser's own
// `DecompressionStream` inflating): no dependency for something this small.
import type { Parsed } from "./zones";

/** Every file of a set, by its path within it ("Library/Samples/c4.wav"). */
export type SetFiles = Map<string, Blob>;

/** The kinds of file that say how to play a set. */
export const DEFINITIONS = /\.(sfz|sf2|sf3|dspreset)$/i;

const slashed = (p: string) => p.replace(/\\/g, "/").replace(/^\/+/, "");

/** A folder the person chose (`<input webkitdirectory>`) or files dropped:
 *  each by `webkitRelativePath` where there is one, else its own name. */
export function fromFileList(files: Iterable<File>): SetFiles {
  const out: SetFiles = new Map();
  for (const f of files) out.set(slashed((f as File & { webkitRelativePath?: string }).webkitRelativePath || f.name), f);
  return out;
}

// ------------------------------------------------------------------- zip

const u16 = (v: DataView, at: number) => v.getUint16(at, true);
const u32 = (v: DataView, at: number) => v.getUint32(at, true);

async function inflate(data: Blob): Promise<Blob> {
  const stream = data.stream().pipeThrough(new DecompressionStream("deflate-raw"));
  return new Response(stream).blob();
}

/** The files of a zip.  Only its directory is read at once; each file's bytes
 *  are a slice of the zip, inflated as it is listed.  Zip64 (over 4 GB or
 *  65,535 files) and encrypted files are refused with a reason. */
export async function fromZip(zip: Blob): Promise<SetFiles> {
  // The end record is in the last 64 KB + 22 bytes (its comment at most 64 KB).
  const tailFrom = Math.max(0, zip.size - 65557);
  const tail = new DataView(await zip.slice(tailFrom).arrayBuffer());
  let end = -1;
  for (let k = tail.byteLength - 22; k >= 0; k--) if (u32(tail, k) === 0x06054b50) { end = k; break; }
  if (end < 0) throw new Error("This is not a zip file, or it is cut short.");
  const count = u16(tail, end + 10), size = u32(tail, end + 12), at = u32(tail, end + 16);
  if (count === 0xffff || size === 0xffffffff || at === 0xffffffff) throw new Error("This zip is too big to be read here (zip64). Unpack it and choose the folder instead.");
  const dir = new DataView(await zip.slice(at, at + size).arrayBuffer());
  const out: SetFiles = new Map(), utf8 = new TextDecoder(), latin = new TextDecoder("latin1");
  let p = 0;
  for (let n = 0; n < count; n++) {
    if (u32(dir, p) !== 0x02014b50) throw new Error("The zip's list of files is damaged.");
    const flags = u16(dir, p + 8), method = u16(dir, p + 10), packed = u32(dir, p + 20);
    const nameLength = u16(dir, p + 28), extra = u16(dir, p + 30), comment = u16(dir, p + 32), local = u32(dir, p + 42);
    const nameBytes = new Uint8Array(dir.buffer, dir.byteOffset + p + 46, nameLength);
    const name = slashed((flags & 0x800 ? utf8 : latin).decode(nameBytes));
    p += 46 + nameLength + extra + comment;
    if (name.endsWith("/") || name.startsWith("__MACOSX/")) continue;
    if (flags & 1) throw new Error(`${name} in the zip is locked with a password.`);
    if (packed === 0xffffffff || local === 0xffffffff) throw new Error("This zip is too big to be read here (zip64). Unpack it and choose the folder instead.");
    const head = new DataView(await zip.slice(local, local + 30).arrayBuffer());
    if (u32(head, 0) !== 0x04034b50) throw new Error(`${name} in the zip is damaged.`);
    const from = local + 30 + u16(head, 26) + u16(head, 28), data = zip.slice(from, from + packed);
    if (method === 0) out.set(name, data);
    else if (method === 8) out.set(name, await inflate(data));
    else throw new Error(`${name} in the zip is packed in a way not read here (method ${method}).`);
  }
  return out;
}

// ------------------------------------------------------------ finding things

/** The files that say how to play the set, in path order. */
export function definitions(files: SetFiles): string[] {
  return [...files.keys()].filter((p) => DEFINITIONS.test(p)).sort((a, b) => a.localeCompare(b));
}

/** The definitions a person would choose: an SFZ file another one includes
 *  (`#include "mappings/kick.sfz"`), or one that has no region and includes
 *  nothing (a list of curves), is a piece of an instrument, not one.  A kit
 *  of 347 .sfz files holds 8 instruments. */
export async function instrumentsIn(files: SetFiles): Promise<string[]> {
  const all = definitions(files), sfz = all.filter((p) => /\.sfz$/i.test(p));
  const texts = new Map(await Promise.all(sfz.map(async (p) => [p, await files.get(p)!.text()] as const)));
  const included = new Set<string>();
  for (const text of texts.values()) for (const m of text.matchAll(/#include\s+"([^"]+)"/g)) included.add(slashed(m[1]).replace(/^(\.\/)+/, "").toLowerCase());
  const isPiece = (p: string) => {
    const low = p.toLowerCase();
    for (const target of included) if (low === target || low.endsWith(`/${target}`)) return true;
    const text = texts.get(p)!;
    return !/<region>/i.test(text) && !/#include/.test(text);
  };
  return all.filter((p) => !texts.has(p) || !isPiece(p));
}

/** The folder a path is in ("" at the top). */
export const folderOf = (path: string) => { const k = slashed(path).lastIndexOf("/"); return k < 0 ? "" : slashed(path).slice(0, k); };

/** A path as written in a definition, from the folder it was written in: `\`
 *  read as `/`, `.` and `..` followed, and the file found whatever its case.
 *  Returns the set's own key, or null where there is no such file. */
export function resolve(files: SetFiles, fromDir: string, relative: string): string | null {
  const parts: string[] = [];
  for (const piece of `${slashed(fromDir)}/${slashed(relative.trim())}`.split("/")) {
    if (!piece || piece === ".") continue;
    if (piece === "..") parts.pop(); else parts.push(piece);
  }
  const wanted = parts.join("/");
  if (files.has(wanted)) return wanted;
  return lowerIndex(files).get(wanted.toLowerCase()) ?? null;
}

// Every path by its lower case, made once a set (a kit of 8,000 regions in a
// set of 5,000 files looked each one up by scanning: 9 s).
const lowered = new WeakMap<SetFiles, { size: number; index: Map<string, string> }>();
function lowerIndex(files: SetFiles): Map<string, string> {
  const had = lowered.get(files);
  if (had && had.size === files.size) return had.index;
  const index = new Map<string, string>();
  for (const key of files.keys()) if (!index.has(key.toLowerCase())) index.set(key.toLowerCase(), key);
  lowered.set(files, { size: files.size, index });
  return index;
}

const LICENCE = /(^|\/)(licen[cs]e|copying)[^/]*$/i, README = /(^|\/)read[ _-]?me[^/]*$/i, TEXT = /\.(txt|md|rtf|htm|html)$|\/[^./]+$|^[^./]+$/i;

/** What the set says of its licence: the first file called licence (or
 *  license, copying), else a readme, nearest the top; its text, at most 4 KB. */
export async function licenceOf(files: SetFiles): Promise<{ path: string; text: string } | null> {
  const depth = (p: string) => p.split("/").length;
  const pick = (re: RegExp) => [...files.keys()].filter((p) => re.test(p) && TEXT.test(p)).sort((a, b) => depth(a) - depth(b) || a.localeCompare(b))[0];
  const path = pick(LICENCE) ?? pick(README);
  if (!path) return null;
  const text = await files.get(path)!.slice(0, 4096).text();
  return { path, text: text.replace(/\r\n?/g, "\n").trim() };
}

/** Read one definition, whatever its kind. */
export async function parseAny(files: SetFiles, path: string): Promise<Parsed> {
  const blob = files.get(path);
  if (!blob) throw new Error(`There is no ${path} in the set.`);
  const ext = path.toLowerCase().split(".").pop();
  if (ext === "sfz") {
    const { parseSfz } = await import("./sfz");
    return parseSfz(await blob.text(), path, files);
  }
  if (ext === "dspreset") {
    const { parseDspreset } = await import("./dspreset");
    return parseDspreset(await blob.text(), path, files);
  }
  if (ext === "sf2" || ext === "sf3") {
    const { parseSf2 } = await import("./sf2");
    return parseSf2(new Uint8Array(await blob.arrayBuffer()), path);
  }
  throw new Error(`${path} is not a kind of file read here.`);
}

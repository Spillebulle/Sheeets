// What was chosen on the Upload page, before any of it is sent: which files
// are one piece, and what it costs to have them all read.
import { newId } from "./marks";

export type Staged = {
  id: string;             // the piece's own id, so that a send repeated is still one piece
  title: string;          // "" is the file's name
  files: File[];
  state: "waiting" | "sending" | "failed";
  error: string;
};

/** More pieces than this to be read at once, and it is said what that takes. */
export const MANY = 3;

const isPdf = (f: File) => f.type === "application/pdf" || /\.pdf$/i.test(f.name);
const isImage = (f: File) => /^image\/(png|jpeg|tiff)$/.test(f.type) || /\.(png|jpe?g|tiff?)$/i.test(f.name);

export const nameOf = (f: File) => f.name.replace(/\.[^.]+$/, "");

const one = (files: File[]): Staged => ({ id: newId(), title: "", files, state: "waiting", error: "" });

/** A PDF is a piece. Images are the pages of one piece, in the order of their
 *  names ("2" before "10"), until it is said that each is a piece. */
export function stage(files: File[]): { staged: Staged[]; refused: string[] } {
  const images = files.filter((f) => !isPdf(f) && isImage(f))
    .sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }));
  const staged = files.filter(isPdf).map((f) => one([f]));
  if (images.length) staged.push(one(images));
  return { staged, refused: files.filter((f) => !isPdf(f) && !isImage(f)).map((f) => f.name) };
}

/** The images of one piece made a piece each. */
export function apart(list: Staged[], id: string): Staged[] {
  return list.flatMap((s) => (s.id === id ? s.files.map((f) => one([f])) : [s]));
}

/** What is done with what comes in: the music read, only the words round it
 *  (title, names, instrument, movements: seconds a page), or nothing. */
export type ReadChoice = "full" | "front" | "keep";
export const READ_CHOICES: { id: ReadChoice; label: string; hint: string }[] = [
  { id: "full", label: "Read the music", hint: "The server turns the pages into notation you can correct, with a list of doubts." },
  { id: "front", label: "Read the titles only", hint: "Only the title, subtitle, composer, instrument and movements are read, in seconds. You can have the music read later." },
  { id: "keep", label: "Keep the original only", hint: "Nothing is read. You can have it read later." },
];
/** What the server's `read` field says for each choice. */
export const READ_FIELD: Record<ReadChoice, string> = { full: "1", front: "front", keep: "0" };
const STORED = "sheeets.upload.read";

/** The choice made last time on this device (an older one stored "1" or "0"). */
export function rememberedChoice(): ReadChoice {
  try {
    const kept = localStorage.getItem(STORED);
    return kept === "0" || kept === "keep" ? "keep" : kept === "front" ? "front" : "full";
  } catch { return "full"; }
}
export function rememberChoice(choice: ReadChoice): void {
  try { localStorage.setItem(STORED, choice); } catch { /* asked again next time */ }
}

/** What is said before many pieces are sent to be read, or null. */
export function warning(count: number, read: ReadChoice | boolean): string | null {
  if ((read !== true && read !== "full") || count <= MANY) return null;
  return `Reading ${count} pieces takes a while: several minutes each, longer for many pages, and the server reads one or two at a time. `
    + "You can use Sheeets or close it meanwhile, and a piece can be played from its original before it has been read.";
}

export function formFor(item: Staged, read: ReadChoice): FormData {
  const form = new FormData();
  form.append("id", item.id);
  form.append("read", READ_FIELD[read]);
  if (item.title.trim()) form.append("title", item.title.trim());
  for (const file of item.files) form.append("files", file, file.name);
  return form;
}

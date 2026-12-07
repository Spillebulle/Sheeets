// A library brought in from another app (`src/sheeets/server/importer.py`):
// which apps, what an import says while it runs, and its summary in words.
// Pure functions.

export type ImportApp = { id: string; name: string; ready: boolean; accept: string; how: string };

/** The apps a library can come from.  MobileSheets is read now; the others
 *  say what to do instead until they are. */
export const APPS: ImportApp[] = [
  { id: "mobilesheets", name: "MobileSheets", ready: true, accept: ".msb",
    how: "In MobileSheets, open Settings, then Backup and Restore, then Backup Library. Copy the .msb file it makes to this device and choose it here." },
  { id: "forscore", name: "forScore", ready: false, accept: "",
    how: "Not yet. In forScore, share your scores as PDFs with their annotations and upload them above." },
  { id: "other", name: "Another app", ready: false, accept: "",
    how: "Not yet. Most apps can share their scores as PDFs, with your markings drawn in: upload those above." },
];

export type NotBrought = { what: string; why: string; count: number };
export type ImportSummary = {
  songs?: number; pieces?: number; already?: number; jobs?: number;
  setlists?: number; setlists_already?: number; entries?: number; entries_left_out?: number;
  annotations?: number; placed?: number; markings?: number; kinds?: Record<string, number>;
  not_brought?: NotBrought[]; skipped?: { title: string; why: string }[]; warnings?: string[];
};
export type Import = {
  id: string; app: string; app_name: string; filename: string; read: string;
  state: "receiving" | "queued" | "running" | "done" | "failed";
  stage: string; done: number | null; total: number | null; error: string;
  created: number; finished: number | null; summary: ImportSummary;
};

const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

/** How an import is shown while it runs: a bar fills only with a known count. */
export function importProgress(i: Import): { label: string; fraction: number | null } {
  if (i.state === "done") return { label: "Done", fraction: 1 };
  if (i.state === "failed") return { label: `Failed: ${i.error || "no reason was given"}`, fraction: null };
  if (i.total && i.done !== null) return { label: `${i.stage} · ${i.done} of ${i.total}`, fraction: i.done / i.total };
  return { label: i.stage || "Waiting to start", fraction: null };
}

/** How much of the file has gone up, in words. */
export function sending(sent: number, total: number): string {
  const mb = (n: number) => (n / 2 ** 20).toFixed(n >= 100 * 2 ** 20 ? 0 : 1);
  return `Sending the backup · ${mb(sent)} of ${mb(total)} MB`;
}

const KIND_WORDS: Record<string, [string, string]> = {
  pen: ["pen drawing", "pen drawings"], highlighter: ["highlight", "highlights"], stamp: ["stamp", "stamps"],
  shape: ["shape", "shapes"], text: ["text note", "text notes"],
};

/** What an import brought in and what it did not, as sentences. */
export function summaryLines(s: ImportSummary): { brought: string[]; left: string[] } {
  const brought: string[] = [];
  const left: string[] = [];
  const songs = s.songs ?? 0, pieces = s.pieces ?? 0, already = s.already ?? 0;
  brought.push(`${plural(pieces, "piece")} made from ${plural(songs, "song")}`
    + (already ? `; ${plural(already, "song")} brought in before ${already === 1 ? "was" : "were"} left as ${already === 1 ? "it was" : "they were"}` : "") + ".");
  if (s.setlists || s.setlists_already) {
    brought.push(`${plural(s.setlists ?? 0, "set list")} with ${plural(s.entries ?? 0, "entry", "entries")}, in their order`
      + (s.setlists_already ? `; ${plural(s.setlists_already, "set list")} brought in before left as ${s.setlists_already === 1 ? "it was" : "they were"}` : "") + ".");
  }
  const kinds = Object.entries(s.kinds ?? {}).filter(([, n]) => n > 0)
    .map(([k, n]) => `${n} ${(KIND_WORDS[k] ?? [k, k])[n === 1 ? 0 : 1]}`);
  if (s.annotations) {
    brought.push(`${s.placed ?? 0} of ${plural(s.annotations, "annotation")} placed on the originals`
      + (kinds.length ? ` (${kinds.join(", ")})` : "") + `, as ${plural(s.markings ?? 0, "marking")}.`);
  }
  if (s.jobs) brought.push(`${plural(s.jobs, "piece")} waiting to be read.`);
  for (const skipped of s.skipped ?? []) left.push(`${skipped.title || "A song with no title"}: not brought in, because ${skipped.why}.`);
  if (s.entries_left_out) left.push(`${plural(s.entries_left_out, "set list entry", "set list entries")} left out: ${s.entries_left_out === 1 ? "its song was" : "their songs were"} not brought in.`);
  for (const n of s.not_brought ?? []) left.push(`${plural(n.count, n.what)}: ${n.why}.`);
  for (const w of s.warnings ?? []) left.push(`${w}.`.replace(/\.\.$/, "."));
  return { brought, left };
}

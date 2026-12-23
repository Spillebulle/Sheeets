// The app's own sounds for the tools that play them in a browser: since
// 2026-12-22 they are not in `public/` but on the server, fetched by sha256
// (`src/lib/soundfiles.ts`).  This answers `/api/sounds/builtin/<sha>` from
// the folder `tools/make_sounds.py` made them in (`SHEEETS_SOUND_FILES`, else
// `~/sheeets-sounds`), by the index's names: `parts/<name>.<n>.flac`, `<name>.flac`, or for an index
// from before (sums of ten letters) the Opus file `<name>.ogg` of 0.8.
import { createHash } from "node:crypto";
import { existsSync, readFileSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";

export const soundFolder = () => process.env.SHEEETS_SOUND_FILES || join(homedir(), "sheeets-sounds");

/** Route a page's or context's requests for the built-in sounds to the files.
 *  Returns each file's sha256 against the sum the index names it by, where
 *  the two differ (an older index: `mix-check.ts` checks by it). */
export async function serveSounds(on, index = join(process.cwd(), "src/lib/sounds.json"), folder = soundFolder()) {
  const files = new Map(), sums = {};
  for (const [name, is] of Object.entries(JSON.parse(readFileSync(index, "utf8")).sounds)) {
    // a device fetches a sound's parts (`parts/<name>.<n>.flac`, 2026-12-23), an older index its whole file
    (is.parts ?? []).forEach(([sha], n) => { const part = join(folder, "parts", `${name}.${n}.flac`); if (existsSync(part)) files.set(sha, part); });
    const file = [`${name}.flac`, `${name}.ogg`].map((f) => join(folder, f)).find(existsSync);
    if (!file) continue;
    files.set(is.sum, file);
    if (is.sum.length !== 64) sums[createHash("sha256").update(readFileSync(file)).digest("hex")] = is.sum;
  }
  let missing = 0;
  await on.route("**/api/sounds/builtin/*", (r) => {
    const sha = new URL(r.request().url()).pathname.split("/").pop(), file = files.get(sha);
    if (!file) {
      if (!missing++) console.error(`a sound asked for is not in ${folder}: made by tools/make_sounds.py --out?`);
      return r.fulfill({ status: 404, contentType: "application/json", body: '{"detail":"It is not on the server yet."}' });
    }
    return r.fulfill({ status: 200, contentType: file.endsWith(".flac") ? "audio/flac" : "audio/ogg", body: readFileSync(file) });
  });
  return sums;
}

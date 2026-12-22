// The app's own sounds for the tools that play them in a browser: since
// 2026-12-22 they are not in `public/` but on the server, fetched by sha256
// (`src/lib/soundfiles.ts`).  This answers `/api/sounds/builtin/<sha>` from
// the folder `tools/make_sounds.py` made them in (`SHEEETS_SOUND_FILES`, else
// `~/sheeets-sounds`), by the index's names.
import { existsSync, readFileSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";

export const soundFolder = () => process.env.SHEEETS_SOUND_FILES || join(homedir(), "sheeets-sounds");

/** Route a page's or context's requests for the built-in sounds to the files. */
export async function serveSounds(on, index = join(process.cwd(), "src/lib/sounds.json"), folder = soundFolder()) {
  const bySha = new Map(Object.entries(JSON.parse(readFileSync(index, "utf8")).sounds).map(([name, is]) => [is.sum, name]));
  let missing = 0;
  await on.route("**/api/sounds/builtin/*", (r) => {
    const sha = new URL(r.request().url()).pathname.split("/").pop(), name = bySha.get(sha), file = name && join(folder, `${name}.flac`);
    if (!file || !existsSync(file)) {
      if (!missing++) console.error(`no ${name ?? sha}.flac in ${folder}: made by tools/make_sounds.py --out?`);
      return r.fulfill({ status: 404, contentType: "application/json", body: '{"detail":"not here"}' });
    }
    return r.fulfill({ status: 200, contentType: "audio/flac", body: readFileSync(file) });
  });
}

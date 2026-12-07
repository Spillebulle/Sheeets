import { mkdirSync, readdirSync, renameSync, rmSync, statSync } from "node:fs";
import { join } from "node:path";
import { defineConfig, type Plugin } from "vite";
import { svelte } from "@sveltejs/vite-plugin-svelte";

const OUT = "../src/sheeets/server/web";

// The build's source maps, kept beside the checkout and never served or
// shipped: the measuring run names the script a long frame spent its time in
// by file and position in the minified build (`lib/trace.ts`), and
// `tools/loaf-names.mjs` turns those back into source files, lines and names
// with these.  A file's name carries its content's hash, so the maps of
// every build can stay side by side in `app/maps/` (ignored by git).
function mapsAside(): Plugin {
  return {
    name: "sheeets-maps-aside",
    apply: "build",
    closeBundle() {
      const assets = join(OUT, "assets"), kept = "maps";
      mkdirSync(kept, { recursive: true });
      for (const name of readdirSync(assets)) {
        if (!name.endsWith(".map")) continue;
        // (the device's editor runs in a worker, whose frames are not the page's: 17 MB not kept)
        if (name.startsWith("desk.worker")) rmSync(join(assets, name));
        else renameSync(join(assets, name), join(kept, name));
      }
      // A month of builds is kept, about 3 MB each.
      const month = Date.now() - 30 * 86400e3;
      for (const name of readdirSync(kept)) if (statSync(join(kept, name)).mtimeMs < month) rmSync(join(kept, name));
    },
  };
}

// The build lands inside the Python package, which serves it at `/`.
export default defineConfig({
  plugins: [svelte(), mapsAside()],
  base: "./",
  build: { outDir: OUT, emptyOutDir: true, sourcemap: "hidden" },
  server: { proxy: { "/api": "http://localhost:8765" } },
  // Under the tests Svelte's own browser half, so a component can be mounted
  // in the test's document (`components/piece/PageStack.svelte.test.ts`).
  resolve: process.env.VITEST ? { conditions: ["browser"] } : undefined,
  // A test file runs without a document unless it asks for one in its first
  // line (`// @vitest-environment jsdom`; twelve files do).  Making jsdom 67
  // times was 83% of a 45 s run; without it the run is about 10 s, every file
  // still in its own worker (NOTES.md, "The developer's loop").
  test: { environment: "node", include: ["src/**/*.test.ts"] },
});

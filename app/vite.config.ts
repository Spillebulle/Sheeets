import { createHash } from "node:crypto";
import { mkdirSync, readdirSync, readFileSync, renameSync, rmSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { defineConfig, type Plugin } from "vite";
import { svelte } from "@sveltejs/vite-plugin-svelte";
import { lightIconSource } from "./src/lib/iconsource.ts";

const OUT = "../src/sheeets/server/web";

// The code that draws a page's picture, as a name: pictures kept on a device by any other are let go
// (`lib/piece/picshelf.ts`).  Worked out from the files, so that no number has to be remembered.
const DRAWER = ["flat.ts", "flat.worker.ts"].reduce((h, f) => h.update(readFileSync(new URL(`./src/lib/piece/${f}`, import.meta.url), "utf8").replace(/\r/g, "")), createHash("sha256")).digest("hex").slice(0, 12);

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

// Lucide's icons made cheaply: its own `Icon.svelte` was 76% of the time the
// tablet took to make the library's first rows (2026-12-11).  Each icon file
// in `@lucide/svelte/dist/icons/` is rewritten to carry its svg in its own
// markup (`src/lib/iconsource.ts`), and its `../Icon.svelte`, used for props
// that markup cannot say, is pointed at our `src/lib/LucideIcon.svelte`, which
// uses Lucide's own where it must.  In the build, under the tests and in the
// development server's prebundling of Lucide alike (`optimizeDeps`, which
// runs plugins of its own; `order: "pre"` to come before Svelte's compiling).
const LIGHT_ICON = fileURLToPath(new URL("./src/lib/LucideIcon.svelte", import.meta.url));
const ICON_FILE = /[\\/]@lucide[\\/]svelte[\\/]dist[\\/]icons[\\/][^\\/]+$/;
const lightIconHooks = {
  name: "sheeets-light-icons",
  resolveId: {
    order: "pre" as const,
    handler(source: string, importer: string | undefined) {
      if (source === "../Icon.svelte" && importer && ICON_FILE.test(importer.split("?")[0])) return LIGHT_ICON;
      return null;
    },
  },
  transform: {
    order: "pre" as const,
    handler(code: string, id: string) {
      const file = id.split("?")[0];
      if (!file.endsWith(".svelte") || !ICON_FILE.test(file)) return null;
      return lightIconSource(code);
    },
  },
};
function lightIcons(): Plugin {
  return {
    ...lightIconHooks,
    enforce: "pre",
    config: () => ({ optimizeDeps: { rolldownOptions: { plugins: [lightIconHooks] } } }),
  };
}

// The build lands inside the Python package, which serves it at `/`.
export default defineConfig({
  plugins: [lightIcons(), svelte(), mapsAside()],
  base: "./",
  define: { __DRAWER__: JSON.stringify(DRAWER) },
  // The icons that several screens share in one file: they were a dozen of 1 kB,
  // each a request of its own before the first screen.
  build: { outDir: OUT, emptyOutDir: true, sourcemap: "hidden",
    rolldownOptions: { output: { codeSplitting: { groups: [{ name: "icons", test: ICON_FILE, minShareCount: 2 }] } } } },
  server: { proxy: { "/api": "http://localhost:8765" } },
  // Under the tests Svelte's own browser half, so a component can be mounted
  // in the test's document (`components/piece/PageStack.svelte.test.ts`).
  resolve: process.env.VITEST ? { conditions: ["browser"] } : undefined,
  // A test file runs without a document unless it asks for one in its first
  // line (`// @vitest-environment jsdom`; twelve files do).  Making jsdom 67
  // times was 83% of a 45 s run; without it the run is about 10 s, every file
  // still in its own worker (NOTES.md, "The developer's loop").
  // (some take 3 s alone, and more than the usual 5 where the PC is busy)
  test: { environment: "node", testTimeout: 20_000, include: ["src/**/*.test.ts"] },
});

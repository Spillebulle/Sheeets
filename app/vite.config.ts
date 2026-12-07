import { defineConfig } from "vite";
import { svelte } from "@sveltejs/vite-plugin-svelte";

// The build lands inside the Python package, which serves it at `/`.
export default defineConfig({
  plugins: [svelte()],
  base: "./",
  build: { outDir: "../src/sheeets/server/web", emptyOutDir: true },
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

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
  test: { environment: "jsdom", include: ["src/**/*.test.ts"] },
});

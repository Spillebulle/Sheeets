import { defineConfig } from "vite";
import { svelte } from "@sveltejs/vite-plugin-svelte";

// The build lands inside the Python package, which serves it at `/`.
export default defineConfig({
  plugins: [svelte()],
  base: "./",
  build: { outDir: "../src/sheeets/server/web", emptyOutDir: true },
  server: { proxy: { "/api": "http://localhost:8765" } },
  test: { environment: "jsdom", include: ["src/**/*.test.ts"] },
});

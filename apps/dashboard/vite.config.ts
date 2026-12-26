import { fileURLToPath } from "node:url";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

/** `vite build` makes the dashboard that Oculyx serves. `vite build --mode demo` makes the public demo: the same
 * pages, with a recording in place of the server. */
export default defineConfig(({ mode }) => {
  const demo = mode === "demo";
  return {
    plugins: [react(), tailwindcss()],
    base: demo ? "./" : "/",
    resolve: {
      alias: demo
        ? [{ find: "./backend", replacement: fileURLToPath(new URL("src/demo/backend.ts", import.meta.url)) }]
        : [],
    },
    build: {
      outDir: demo ? "dist" : "../../packages/oculyx-api/src/oculyx/api/static",
      emptyOutDir: true,
    },
    server: { proxy: { "/api": "http://127.0.0.1:8780" } },
  };
});

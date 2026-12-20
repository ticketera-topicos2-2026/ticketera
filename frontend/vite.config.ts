/// <reference types="vitest/config" />
import { fileURLToPath, URL } from "node:url";

import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  // Tailwind CSS 4 through its Vite plugin: the GoPass tokens live in src/styles.css (IA-16, D-38).
  plugins: [react(), tailwindcss()],
  resolve: {
    // The "@/" alias of shadcn/ui (IA-16), also declared in tsconfig.json.
    alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) },
  },
  server: {
    // Listens on every interface inside the container; Compose publishes it only on 127.0.0.1 (DS-10). The default
    // allowedHosts accepts localhost and IP addresses.
    host: "0.0.0.0",
    port: 5173,
    strictPort: true,
    // Fallback when file events do not reach the container (DS-17): VITE_USE_POLLING=true in .env.
    watch: { usePolling: process.env.VITE_USE_POLLING === "true" },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
  },
});

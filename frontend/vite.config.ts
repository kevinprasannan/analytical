import { defineConfig, type UserConfig } from "vite";
import type { InlineConfig } from "vitest/node";
import react from "@vitejs/plugin-react";
import { fileURLToPath, URL } from "node:url";
import { shareMiddleware } from "./vite.share";

// Server-side share gate + read-only guard (see vite.share.ts / vite.guard.ts): this PC and its
// LAN are untouched; anything else (tunnel, Tailscale peer, internet) must log in with
// SHARE_PASSWORD and is then read-only. No SHARE_PASSWORD => remote access is refused.
// VITE_WRITE_ALLOW = extra comma-separated addresses that keep write access.
const share = shareMiddleware({
  password: process.env.SHARE_PASSWORD,
  allowWrite: (process.env.VITE_WRITE_ALLOW ?? "").split(",").map((x) => x.trim()).filter(Boolean),
});

// Vitest 2 types its config against its own bundled Vite 5, so the `test` block is typed on its
// own and handed to Vite 6's `defineConfig` as extra config (Vitest reads it at runtime).
const test: InlineConfig = {
  environment: "jsdom",
  globals: true,
  setupFiles: ["./vitest.setup.ts"],
  css: false,
};

export default defineConfig({
  plugins: [
    react(),
    {
      name: "analytical-share-gate",
      // no return => runs BEFORE vite's own middlewares, i.e. before the /api proxy
      configureServer(server) {
        server.middlewares.use(share);
      },
      configurePreviewServer(server) {
        server.middlewares.use(share);
      },
    },
  ],
  resolve: {
    alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) },
  },
  server: {
    port: 5173,
    host: true, // bind on the LAN interface too, not just localhost
    allowedHosts: [".ts.net"], // MagicDNS names (Vite >= 6.0.9 checks the Host header)
    proxy: {
      "/api": {
        target: process.env.VITE_API_TARGET ?? "http://localhost:8000",
        changeOrigin: true,
      },
    },
  },
  // `vite preview` serves the built, static app only — unlike the dev server it has no /@fs file
  // route (Vite 6.0.3's dev server could be tricked into reading files outside the project — fixed
  // by the 6.4.6 upgrade, 2026-12-06; still share only the preview).
  // The shared instance runs this; the proxy is inherited from `server.proxy`.
  preview: { host: true, port: 5173, strictPort: true, allowedHosts: true },
  test,
} as UserConfig);

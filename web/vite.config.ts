// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
/// <reference types="vitest/config" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { availableParallelism } from "node:os";

// In development the API runs separately (uvicorn on :8000); the dev server forwards /api to it.
// The build's id: in the bundle (__WEB_BUILD__) and in dist/build.json, which the server never lets a browser cache. A
// page still running an older bundle after an update sees a different id there and offers to reload (Layout.tsx).
const BUILD = process.env.PRAYOGA_WEB_BUILD || new Date().toISOString();
// The tests' workers: half the machine's cores, at least 2 (VITEST_MAX_WORKERS overrides). vitest's default - one per
// core - on a busy Windows machine made a full run 2.5 x slower than usual and short tests (AboutText, RelaxTools)
// time out while 87 files competed with everything else (22 Dec 2026).
const WORKERS = process.env.VITEST_MAX_WORKERS || Math.max(2, Math.floor(availableParallelism() / 2));

export default defineConfig({
  plugins: [react(), {
    name: "prayoga-build-id",
    generateBundle() { this.emitFile({ type: "asset", fileName: "build.json", source: JSON.stringify({ build: BUILD }) }); },
  }],
  define: { __WEB_BUILD__: JSON.stringify(BUILD) },
  server: {
    port: 5173,
    fs: { allow: [".."] },            // the manual's pages: ../docs/guide (src/pages/Manual.tsx)
    proxy: {
      "/api": { target: process.env.PRAYOGA_API ?? "http://localhost:8000", changeOrigin: true },
    },
  },
  build: {
    outDir: "dist",
    sourcemap: true,
    chunkSizeWarningLimit: 5000, // plotly is large; it is loaded only when a plot is shown
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test-setup.ts"],
    include: ["src/**/*.test.{ts,tsx}"],
    css: false,
    globals: true,
    // a loaded machine (a Docker job, a large copy) slows the mocked requests the page tests wait on: a test may take
    // up to 20 s (the default 5 s failed in full Windows runs); findBy / waitFor wait 10 s (src/test-setup.ts)
    testTimeout: 20_000,
    hookTimeout: 20_000, // set-up and clean-up of a test file under the same load (vitest's default is 10 s)
    maxWorkers: WORKERS,
  },
});

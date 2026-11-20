// SPDX-License-Identifier: AGPL-3.0-or-later
// Used by Vitest. Ladle has its own config in `.ladle/` (it bundles Vite 6).
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test-setup.ts"],
    include: ["src/**/*.test.{ts,tsx}"],
  },
});

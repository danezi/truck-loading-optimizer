import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// Vite and Vitest share one configuration so tests see the same transforms as the app.
export default defineConfig({
  plugins: [react()],
  test: {
    include: ["src/**/*.test.{ts,tsx}"],
    environment: "node",
    coverage: {
      provider: "v8",
      include: ["src/**/*.{ts,tsx}"],
      // main.tsx only mounts React into the page; it is covered by the Playwright smoke test.
      exclude: ["src/**/*.test.{ts,tsx}", "src/main.tsx"],
      reporter: ["text", "lcov"],
      // CLAUDE.md section 7: at least 70 % outside the core Python packages.
      thresholds: { lines: 70, functions: 70, branches: 70, statements: 70 },
    },
  },
});

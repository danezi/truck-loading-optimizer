import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// Vite and Vitest share one configuration so tests see the same transforms as the app.
export default defineConfig({
  plugins: [react()],
  test: {
    include: ["src/**/*.test.{ts,tsx}"],
    environment: "node",
  },
});

import path from "node:path";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  resolve: { alias: { "@": path.resolve(__dirname) } },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./tests/setup.ts"],
    include: ["tests/**/*.test.{ts,tsx}"],
    css: false,
    // jsdom + MSW + GSAP count-ups are CPU-bound; capping workers and giving each test room keeps a busy machine from timing them out.
    maxWorkers: 4,
    testTimeout: 15_000,
    hookTimeout: 15_000,
    env: { NEXT_PUBLIC_USE_MOCKS: "true", NEXT_PUBLIC_AMPLIFY_BACKEND_URL: "", NEXT_PUBLIC_AMPLIFY_BACKEND_PUBLISHABLE_KEY: "" },
  },
});

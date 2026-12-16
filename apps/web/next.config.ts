import { existsSync } from "node:fs";
import path from "node:path";
import type { NextConfig } from "next";

// Keys live in the repo-root .env (shared with the API). Load it for local runs; real env vars
// (CI, hosting, an explicit empty value) always win because loadEnvFile never overrides.
const rootEnv = path.resolve(process.cwd(), "../../.env");
if (existsSync(rootEnv)) process.loadEnvFile(rootEnv);

// Amplify injects AMPLIFY_BACKEND_URL / AMPLIFY_BACKEND_PUBLISHABLE_KEY at build time. Both are client-safe,
// so they are exposed under NEXT_PUBLIC_*; an explicit NEXT_PUBLIC_* value wins (local runs, CI).
const config: NextConfig = {
  env: {
    NEXT_PUBLIC_AMPLIFY_BACKEND_URL: process.env.NEXT_PUBLIC_AMPLIFY_BACKEND_URL || process.env.AMPLIFY_BACKEND_URL || "",
    NEXT_PUBLIC_AMPLIFY_BACKEND_PUBLISHABLE_KEY: process.env.NEXT_PUBLIC_AMPLIFY_BACKEND_PUBLISHABLE_KEY || process.env.AMPLIFY_BACKEND_PUBLISHABLE_KEY || "",
  },
  reactStrictMode: true,
  transpilePackages: ["@heckle/ui"],
  // Keep the dev "N" bubble off the sidebar's Settings item.
  devIndicators: { position: "bottom-right" },
};

export default config;

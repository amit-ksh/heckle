import { existsSync } from "node:fs";
import path from "node:path";
import type { NextConfig } from "next";

// Keys live in the repo-root .env (shared with the API). Load it for local runs; real env vars
// (CI, hosting, an explicit empty value) always win because loadEnvFile never overrides.
const rootEnv = path.resolve(process.cwd(), "../../.env");
if (existsSync(rootEnv)) process.loadEnvFile(rootEnv);

const config: NextConfig = {
  reactStrictMode: true,
  transpilePackages: ["@heckle/ui"],
  // Keep the dev "N" bubble off the sidebar's Settings item.
  devIndicators: { position: "bottom-right" },
};

export default config;

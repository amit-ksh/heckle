// Generates lib/api/schema.d.ts from contracts/openapi.json (see prepare-spec.mjs for the request-body rule).
import { execFileSync } from "node:child_process";
import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { prepareSpec } from "./prepare-spec.mjs";

const tmp = join(mkdtempSync(join(tmpdir(), "heckle-api-")), "openapi.json");
writeFileSync(tmp, JSON.stringify(prepareSpec("../../contracts/openapi.json")));
execFileSync("pnpm", ["exec", "openapi-typescript", tmp, "-o", "lib/api/schema.d.ts"], { stdio: "inherit", shell: true });

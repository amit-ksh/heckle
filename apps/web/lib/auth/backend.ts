import { createClient } from "@aws-amplifygen3/backend-client-js";
import { AMPLIFY_KEY, AMPLIFY_URL } from "./config";

type Backend = ReturnType<typeof createClient>;
let backend: Backend | null = null;

/**
 * The one browser client for the Amplify Gen 3 backend, created lazily on first use.
 * `sessionStore: "cookie"` keeps the session in a first-party `__Host-…session` cookie,
 * so middleware can see that a session exists.
 */
export function getBackend(): Backend {
  if (!backend) {
    if (!AMPLIFY_URL || !AMPLIFY_KEY) throw new Error("Amplify backend is not configured.");
    backend = createClient(AMPLIFY_URL, AMPLIFY_KEY, { auth: { sessionStore: "cookie" } });
  }
  return backend;
}

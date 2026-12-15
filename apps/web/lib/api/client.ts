import createClient, { type Middleware } from "openapi-fetch";
import { WORKSPACE_HEADER, getSelectedWorkspace } from "@/lib/auth/workspace-selection";
import type { components, paths } from "./schema";

export type Schemas = components["schemas"];

export const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

type TokenGetter = () => Promise<string | null | undefined>;
let getToken: TokenGetter = async () => null;

/** The auth provider registers how to fetch the current Amplify session token (a 15-minute JWT the SDK refreshes). */
export function setTokenGetter(fn: TokenGetter): void {
  getToken = fn;
}

/** The contract's error envelope: `{error:{code,message,details}}`. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: Record<string, unknown>;

  constructor(status: number, code: string, message: string, details: Record<string, unknown> = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

/** Turns any error payload (contract-shaped or not) into an ApiError. */
export function normaliseError(status: number, body: unknown): ApiError {
  const err = (body as { error?: { code?: unknown; message?: unknown; details?: unknown } } | null)?.error;
  if (err && typeof err.code === "string" && typeof err.message === "string") {
    const details = err.details && typeof err.details === "object" ? (err.details as Record<string, unknown>) : {};
    return new ApiError(status, err.code, err.message, details);
  }
  return new ApiError(status, status >= 500 ? "internal_error" : "request_failed", `Request failed (${status})`);
}

const auth: Middleware = {
  async onRequest({ request }) {
    const token = await getToken();
    if (token) request.headers.set("Authorization", `Bearer ${token}`);
    // No header means the caller's personal workspace; the contract doesn't declare this header.
    const workspace = getSelectedWorkspace();
    if (workspace) request.headers.set(WORKSPACE_HEADER, workspace);
    return request;
  },
};

export const api = createClient<paths>({ baseUrl: API_URL, fetch: (req) => globalThis.fetch(req) });
api.use(auth);

type Result<T> = { data?: T; error?: unknown; response: Response };

/** Resolves with the data, or throws a contract-shaped ApiError. */
export async function unwrap<T>(call: Promise<Result<T>>): Promise<T> {
  let res: Result<T>;
  try {
    res = await call;
  } catch (e) {
    throw new ApiError(0, "network_error", e instanceof Error ? e.message : "Network error");
  }
  if (res.error !== undefined || !res.response.ok) throw normaliseError(res.response.status, res.error);
  return res.data as T;
}

/** Auth and workspace headers for requests made outside the generated client (the SSE stream). */
export function authHeaders(): Promise<Record<string, string>> {
  return getToken().then((t): Record<string, string> => {
    const workspace = getSelectedWorkspace();
    return { ...(t ? { Authorization: `Bearer ${t}` } : {}), ...(workspace ? { [WORKSPACE_HEADER]: workspace } : {}) };
  });
}

import { http, HttpResponse } from "msw";

/** Placeholder handlers. Real endpoints get a handler here until the backend ships them. */
export const handlers = [http.get("*/health", () => HttpResponse.json({ status: "ok" }))];

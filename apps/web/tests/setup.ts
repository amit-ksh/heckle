import "@testing-library/jest-dom/vitest";
import { cleanup, configure } from "@testing-library/react";
import { afterAll, afterEach, beforeAll } from "vitest";
import { resetMockState } from "@/lib/mocks/handlers";
import { server } from "@/lib/mocks/server";

// findBy and waitFor give up after 1 s by default. jsdom, MSW and GSAP are CPU-bound, so on a busy machine (parallel workers) a mocked
// round trip can legitimately take longer. A higher ceiling does not slow passing tests: they resolve as soon as the element appears.
configure({ asyncUtilTimeout: 5000 });

beforeAll(() => server.listen({ onUnhandledRequest: "error" }));
afterEach(() => {
  server.resetHandlers();
  resetMockState();
  cleanup();
});
afterAll(() => server.close());

if (!window.matchMedia) {
  Object.defineProperty(window, "matchMedia", {
    writable: true,
    configurable: true,
    value: (query: string) => ({
      matches: false,
      media: query,
      onchange: null,
      addEventListener: () => {},
      removeEventListener: () => {},
      addListener: () => {},
      removeListener: () => {},
      dispatchEvent: () => false,
    }),
  });
}

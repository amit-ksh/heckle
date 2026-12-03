import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";
import { mockMatchMedia } from "./helpers";

afterEach(() => cleanup());

mockMatchMedia(false);

// jsdom has no SVG geometry
if (!("getTotalLength" in SVGElement.prototype)) {
  Object.defineProperty(SVGElement.prototype, "getTotalLength", { value: () => 20, configurable: true });
}

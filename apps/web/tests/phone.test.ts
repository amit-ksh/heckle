import { describe, expect, it } from "vitest";
import { toE164 } from "@/lib/phone";

describe("toE164", () => {
  it("accepts formatted E.164", () => {
    expect(toE164("+1 (415) 555-0142")).toBe("+14155550142");
  });
  it("rejects short or unprefixed numbers", () => {
    expect(toE164("123")).toBeNull();
    expect(toE164("4155550142")).toBeNull();
    expect(toE164("+0123456789")).toBeNull();
  });
});

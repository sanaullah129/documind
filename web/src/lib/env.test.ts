import { describe, expect, it } from "vitest";

import { parseEnv } from "@/lib/env";

describe("parseEnv", () => {
  it("accepts a valid URL", () => {
    expect(parseEnv({ NEXT_PUBLIC_API_URL: "http://localhost:8000" })).toEqual({
      NEXT_PUBLIC_API_URL: "http://localhost:8000",
    });
  });

  it("rejects an invalid URL", () => {
    expect(() => parseEnv({ NEXT_PUBLIC_API_URL: "not-a-url" })).toThrow();
  });

  it("rejects a missing value", () => {
    expect(() => parseEnv({})).toThrow();
  });
});

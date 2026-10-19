import { describe, expect, it } from "vitest";

import { errorMessage, formatBytes, formatDate } from "@/lib/format";

describe("format", () => {
  it("formats byte sizes", () => {
    expect(formatBytes(512)).toBe("512 B");
    expect(formatBytes(2048)).toBe("2.0 KB");
    expect(formatBytes(5 * 1024 * 1024)).toBe("5.0 MB");
  });

  it("formats dates", () => {
    expect(formatDate("2026-01-05T10:30:00Z")).toMatch(/2026/);
  });

  it("extracts error messages", () => {
    expect(errorMessage(new Error("bad"))).toBe("bad");
    expect(errorMessage("nope")).toBe("Something went wrong");
  });
});

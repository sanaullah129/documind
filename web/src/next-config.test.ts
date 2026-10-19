import { describe, expect, it } from "vitest";

import nextConfig, { securityHeaders } from "../next.config";

describe("next config", () => {
  it("sends security headers on every route", async () => {
    const rules = await nextConfig.headers?.();
    expect(rules).toEqual([{ source: "/:path*", headers: securityHeaders }]);
    const names = securityHeaders.map((h) => h.key);
    expect(names).toEqual(
      expect.arrayContaining(["X-Content-Type-Options", "X-Frame-Options", "Referrer-Policy"]),
    );
  });
});

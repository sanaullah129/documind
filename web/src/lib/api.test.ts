import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError, getHealth } from "@/lib/api";

const payload = { status: "ok", app: "DocuMind API", env: "test", azure_configured: false };

function mockFetch(res: Partial<Response> & { json?: () => Promise<unknown> }) {
  const fn = vi.fn().mockResolvedValue(res);
  vi.stubGlobal("fetch", fn);
  return fn;
}

describe("getHealth", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("returns parsed health data", async () => {
    const fetchMock = mockFetch({ ok: true, json: async () => payload });
    await expect(getHealth("http://api.test")).resolves.toEqual(payload);
    expect(fetchMock).toHaveBeenCalledWith("http://api.test/api/v1/health", { cache: "no-store" });
  });

  it("throws ApiError on non-2xx", async () => {
    mockFetch({ ok: false, status: 503 });
    await expect(getHealth("http://api.test")).rejects.toMatchObject({
      name: "ApiError",
      status: 503,
    });
    await expect(getHealth("http://api.test")).rejects.toBeInstanceOf(ApiError);
  });

  it("rejects malformed payloads", async () => {
    mockFetch({ ok: true, json: async () => ({ status: "ok" }) });
    await expect(getHealth("http://api.test")).rejects.toThrow();
  });
});

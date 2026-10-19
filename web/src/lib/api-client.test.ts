import { describe, expect, it, vi } from "vitest";
import { z } from "zod";

import { ApiError, createApiClient } from "@/lib/api";
import { jsonResponse } from "@/test/utils";

const schema = z.object({ ok: z.boolean() });

function setup(opts: { token?: string | null; refresh?: () => Promise<string | null> } = {}) {
  const fetchMock = vi.fn();
  vi.stubGlobal("fetch", fetchMock);
  const refresh = vi.fn(opts.refresh ?? (async () => null));
  const token = opts.token === undefined ? "t1" : opts.token;
  const client = createApiClient({ baseUrl: "http://api.test", getToken: () => token, refresh });
  return { client, fetchMock, refresh };
}

const authHeader = (call: unknown[]) =>
  new Headers((call[1] as RequestInit).headers).get("Authorization");

describe("createApiClient", () => {
  it("sends the bearer token with credentials and parses the response", async () => {
    const { client, fetchMock } = setup();
    fetchMock.mockResolvedValue(jsonResponse({ ok: true }));
    await expect(client.request("/x", schema)).resolves.toEqual({ ok: true });
    expect(fetchMock.mock.calls[0][0]).toBe("http://api.test/x");
    expect(authHeader(fetchMock.mock.calls[0])).toBe("Bearer t1");
    expect((fetchMock.mock.calls[0][1] as RequestInit).credentials).toBe("include");
  });

  it("serialises json bodies", async () => {
    const { client, fetchMock } = setup({ token: null });
    fetchMock.mockResolvedValue(jsonResponse({ ok: true }));
    await client.request("/x", schema, { method: "POST", json: { a: 1 } });
    const init = fetchMock.mock.calls[0][1] as RequestInit;
    expect(init.body).toBe('{"a":1}');
    expect(new Headers(init.headers).get("Content-Type")).toBe("application/json");
    expect(authHeader(fetchMock.mock.calls[0])).toBeNull();
  });

  it("passes form data through untouched", async () => {
    const { client, fetchMock } = setup();
    fetchMock.mockResolvedValue(jsonResponse({ ok: true }));
    const form = new FormData();
    await client.request("/x", schema, { method: "POST", body: form });
    const init = fetchMock.mock.calls[0][1] as RequestInit;
    expect(init.body).toBe(form);
    expect(new Headers(init.headers).has("Content-Type")).toBe(false);
  });

  it("raises ApiError with the server's code and message", async () => {
    const { client, fetchMock } = setup();
    fetchMock.mockResolvedValue(
      jsonResponse({ error: { code: "email_taken", message: "Email is already registered" } }, 409),
    );
    const err = await client.request("/x", schema).catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err).toMatchObject({ status: 409, code: "email_taken" });
    expect((err as Error).message).toBe("Email is already registered");
  });

  it("falls back to a generic message for non-JSON errors", async () => {
    const { client, fetchMock } = setup();
    fetchMock.mockResolvedValue(new Response("boom", { status: 500 }));
    await expect(client.send("/x")).rejects.toMatchObject({
      status: 500,
      message: "Request failed with status 500",
    });
  });

  it("refreshes once on 401 and retries with the new token", async () => {
    const { client, fetchMock, refresh } = setup({ refresh: async () => "t2" });
    fetchMock
      .mockResolvedValueOnce(jsonResponse({ error: { code: "unauthorized", message: "no" } }, 401))
      .mockResolvedValueOnce(jsonResponse({ ok: true }));
    await expect(client.request("/x", schema)).resolves.toEqual({ ok: true });
    expect(refresh).toHaveBeenCalledTimes(1);
    expect(authHeader(fetchMock.mock.calls[1])).toBe("Bearer t2");
  });

  it("surfaces the 401 when refreshing fails", async () => {
    const { client, fetchMock, refresh } = setup({ refresh: async () => null });
    fetchMock.mockResolvedValue(
      jsonResponse({ error: { code: "unauthorized", message: "no" } }, 401),
    );
    await expect(client.send("/x")).rejects.toMatchObject({ status: 401 });
    expect(refresh).toHaveBeenCalledTimes(1);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("does not try to refresh when there was no token (e.g. a wrong password)", async () => {
    const { client, fetchMock, refresh } = setup({ token: null });
    fetchMock.mockResolvedValue(
      jsonResponse({ error: { code: "invalid_credentials", message: "Invalid" } }, 401),
    );
    await expect(client.send("/login")).rejects.toMatchObject({ code: "invalid_credentials" });
    expect(refresh).not.toHaveBeenCalled();
  });

  it("returns the raw response from open() for streaming", async () => {
    const { client, fetchMock } = setup();
    fetchMock.mockResolvedValue(new Response("hello"));
    const res = await client.open("/stream");
    expect(await res.text()).toBe("hello");
  });
});

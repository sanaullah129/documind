import { describe, expect, it, vi } from "vitest";

import { Session } from "@/lib/session";

describe("Session", () => {
  it("shares one refresh between concurrent callers", async () => {
    const request = vi.fn().mockResolvedValue("t1");
    const session = new Session(request, vi.fn());
    const [a, b] = await Promise.all([session.refresh(), session.refresh()]);
    expect([a, b]).toEqual(["t1", "t1"]);
    expect(request).toHaveBeenCalledTimes(1);
    expect(session.token).toBe("t1");
  });

  it("allows a new refresh once the previous one finished", async () => {
    const request = vi.fn().mockResolvedValueOnce("t1").mockResolvedValueOnce("t2");
    const session = new Session(request, vi.fn());
    await session.refresh();
    await session.refresh();
    expect(session.token).toBe("t2");
  });

  it("clears the token and reports null when refreshing fails", async () => {
    const onExpired = vi.fn();
    const session = new Session(() => Promise.reject(new Error("nope")), onExpired);
    session.setToken("old");
    await expect(session.refreshOrExpire()).resolves.toBeNull();
    expect(session.token).toBeNull();
    expect(onExpired).toHaveBeenCalledTimes(1);
  });

  it("does not signal expiry on success", async () => {
    const onExpired = vi.fn();
    const session = new Session(async () => "t9", onExpired);
    await expect(session.refreshOrExpire()).resolves.toBe("t9");
    expect(onExpired).not.toHaveBeenCalled();
  });
});

import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { StrictMode } from "react";
import { describe, expect, it, vi } from "vitest";

import { AuthProvider, useAuth } from "@/lib/auth-context";
import { jsonResponse } from "@/test/utils";

const user = { id: "u1", email: "alice@example.com", created_at: "2026-01-01T00:00:00Z" };
const token = { access_token: "tok", token_type: "bearer", expires_in: 900 };
const unauthorized = () =>
  jsonResponse({ error: { code: "invalid_refresh_token", message: "no" } }, 401);

type Handler = (init: RequestInit) => Response | Promise<Response>;

function stubApi(routes: Record<string, Handler>) {
  const fetchMock = vi.fn(async (url: string, init: RequestInit) => {
    const path = new URL(url).pathname;
    const handler = routes[path];
    if (!handler) throw new Error(`Unexpected request to ${path}`);
    return handler(init);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function Probe() {
  const { state, login, register, logout } = useAuth();
  return (
    <div>
      <p data-testid="status">
        {state.status === "authenticated" ? `in:${state.user.email}` : state.status}
      </p>
      <button onClick={() => void login("a@b.co", "password1").catch(() => {})}>login</button>
      <button onClick={() => void register("a@b.co", "password1")}>register</button>
      <button onClick={() => void logout()}>logout</button>
    </div>
  );
}

const status = () => screen.getByTestId("status");

describe("AuthProvider", () => {
  it("restores the session from the refresh cookie", async () => {
    stubApi({
      "/api/v1/auth/refresh": () => jsonResponse(token),
      "/api/v1/auth/me": () => jsonResponse(user),
    });
    render(
      <AuthProvider>
        <Probe />
      </AuthProvider>,
    );
    expect(status()).toHaveTextContent("loading");
    await waitFor(() => expect(status()).toHaveTextContent("in:alice@example.com"));
  });

  it("is anonymous when there is no valid refresh cookie", async () => {
    stubApi({ "/api/v1/auth/refresh": unauthorized });
    render(
      <AuthProvider>
        <Probe />
      </AuthProvider>,
    );
    await waitFor(() => expect(status()).toHaveTextContent("anonymous"));
  });

  it("is anonymous when loading the profile fails", async () => {
    stubApi({
      "/api/v1/auth/refresh": () => jsonResponse(token),
      "/api/v1/auth/me": () => new Response("boom", { status: 500 }),
    });
    render(
      <AuthProvider>
        <Probe />
      </AuthProvider>,
    );
    await waitFor(() => expect(status()).toHaveTextContent("anonymous"));
  });

  it("refreshes only once under React StrictMode (tokens are single use)", async () => {
    const fetchMock = stubApi({
      "/api/v1/auth/refresh": () => jsonResponse(token),
      "/api/v1/auth/me": () => jsonResponse(user),
    });
    render(
      <StrictMode>
        <AuthProvider>
          <Probe />
        </AuthProvider>
      </StrictMode>,
    );
    await waitFor(() => expect(status()).toHaveTextContent("in:"));
    const refreshes = fetchMock.mock.calls.filter(([u]) => u.endsWith("/auth/refresh"));
    expect(refreshes).toHaveLength(1);
  });

  it("logs in, sends the bearer token to the profile call, and logs out", async () => {
    let meAuth: string | null = null;
    const fetchMock = stubApi({
      "/api/v1/auth/refresh": unauthorized,
      "/api/v1/auth/login": () => jsonResponse(token),
      "/api/v1/auth/me": (init) => {
        meAuth = new Headers(init.headers).get("Authorization");
        return jsonResponse(user);
      },
      "/api/v1/auth/logout": () => new Response(null, { status: 204 }),
    });
    const u = userEvent.setup();
    render(
      <AuthProvider>
        <Probe />
      </AuthProvider>,
    );
    await waitFor(() => expect(status()).toHaveTextContent("anonymous"));

    await u.click(screen.getByText("login"));
    await waitFor(() => expect(status()).toHaveTextContent("in:alice@example.com"));
    expect(meAuth).toBe("Bearer tok");

    await u.click(screen.getByText("logout"));
    await waitFor(() => expect(status()).toHaveTextContent("anonymous"));
    expect(fetchMock.mock.calls.some(([url]) => url.endsWith("/auth/logout"))).toBe(true);
  });

  it("stays anonymous when login is rejected", async () => {
    stubApi({
      "/api/v1/auth/refresh": unauthorized,
      "/api/v1/auth/login": () =>
        jsonResponse({ error: { code: "invalid_credentials", message: "Invalid" } }, 401),
    });
    const u = userEvent.setup();
    render(
      <AuthProvider>
        <Probe />
      </AuthProvider>,
    );
    await waitFor(() => expect(status()).toHaveTextContent("anonymous"));
    await u.click(screen.getByText("login"));
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(2));
    expect(status()).toHaveTextContent("anonymous");
  });

  it("registers and then logs in", async () => {
    const fetchMock = stubApi({
      "/api/v1/auth/refresh": unauthorized,
      "/api/v1/auth/register": () => jsonResponse(user, 201),
      "/api/v1/auth/login": () => jsonResponse(token),
      "/api/v1/auth/me": () => jsonResponse(user),
    });
    const u = userEvent.setup();
    render(
      <AuthProvider>
        <Probe />
      </AuthProvider>,
    );
    await waitFor(() => expect(status()).toHaveTextContent("anonymous"));
    await u.click(screen.getByText("register"));
    await waitFor(() => expect(status()).toHaveTextContent("in:alice@example.com"));
    const paths = fetchMock.mock.calls.map(([url]) => new URL(url).pathname);
    expect(paths.indexOf("/api/v1/auth/register")).toBeLessThan(
      paths.indexOf("/api/v1/auth/login"),
    );
  });

  it("drops to anonymous when an authenticated call cannot be renewed", async () => {
    let refreshes = 0;
    stubApi({
      "/api/v1/auth/refresh": () => (refreshes++ === 0 ? jsonResponse(token) : unauthorized()),
      "/api/v1/auth/me": () => jsonResponse(user),
      "/api/v1/documents": () =>
        jsonResponse({ error: { code: "unauthorized", message: "x" } }, 401),
    });

    function Caller() {
      const { client } = useAuth();
      return (
        <button onClick={() => void client.send("/api/v1/documents").catch(() => {})}>call</button>
      );
    }
    const u = userEvent.setup();
    render(
      <AuthProvider>
        <Probe />
        <Caller />
      </AuthProvider>,
    );
    await waitFor(() => expect(status()).toHaveTextContent("in:"));
    await u.click(screen.getByText("call"));
    await waitFor(() => expect(status()).toHaveTextContent("anonymous"));
  });

  it("useAuth throws outside the provider", () => {
    const spy = vi.spyOn(console, "error").mockImplementation(() => {});
    expect(() => render(<Probe />)).toThrow("inside <AuthProvider>");
    spy.mockRestore();
  });
});

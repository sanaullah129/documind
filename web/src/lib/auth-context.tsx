"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import { createApiClient, type ApiClient } from "@/lib/api";
import { env } from "@/lib/env";
import { tokenSchema, userSchema, type User } from "@/lib/schemas";
import { Session } from "@/lib/session";

export type AuthState =
  { status: "loading" } | { status: "anonymous" } | { status: "authenticated"; user: User };

export type AuthContextValue = {
  state: AuthState;
  client: ApiClient;
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
};

export const AuthContext = createContext<AuthContextValue | null>(null);

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside <AuthProvider>");
  return ctx;
}

const AUTH = "/api/v1/auth";

// The access token lives only in memory; the refresh token is an httpOnly cookie.
function createServices(onExpired: () => void) {
  const anonymous = createApiClient({
    baseUrl: env.NEXT_PUBLIC_API_URL,
    getToken: () => null,
    refresh: async () => null,
  });
  const session = new Session(
    async () =>
      (await anonymous.request(`${AUTH}/refresh`, tokenSchema, { method: "POST" })).access_token,
    onExpired,
  );
  const client = createApiClient({
    baseUrl: env.NEXT_PUBLIC_API_URL,
    getToken: () => session.token,
    refresh: () => session.refreshOrExpire(),
  });
  return { anonymous, session, client };
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AuthState>({ status: "loading" });
  const [{ anonymous, session, client }] = useState(() =>
    createServices(() => setState({ status: "anonymous" })),
  );

  useEffect(() => {
    let cancelled = false;
    (async () => {
      const token = await session.refresh();
      if (cancelled) return;
      if (!token) return setState({ status: "anonymous" });
      try {
        const user = await client.request(`${AUTH}/me`, userSchema);
        if (!cancelled) setState({ status: "authenticated", user });
      } catch {
        if (!cancelled) setState({ status: "anonymous" });
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [session, client]);

  const login = useCallback(
    async (email: string, password: string) => {
      const token = await anonymous.request(`${AUTH}/login`, tokenSchema, {
        method: "POST",
        json: { email, password },
      });
      session.setToken(token.access_token);
      const user = await client.request(`${AUTH}/me`, userSchema);
      setState({ status: "authenticated", user });
    },
    [anonymous, session, client],
  );

  const register = useCallback(
    async (email: string, password: string) => {
      await anonymous.request(`${AUTH}/register`, userSchema, {
        method: "POST",
        json: { email, password },
      });
      await login(email, password);
    },
    [anonymous, login],
  );

  const logout = useCallback(async () => {
    try {
      await client.send(`${AUTH}/logout`, { method: "POST" });
    } finally {
      session.setToken(null);
      setState({ status: "anonymous" });
    }
  }, [client, session]);

  const value = useMemo(
    () => ({ state, client, login, register, logout }),
    [state, client, login, register, logout],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

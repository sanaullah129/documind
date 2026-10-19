import { render } from "@testing-library/react";
import type { ReactElement } from "react";
import { vi } from "vitest";

import type { ApiClient } from "@/lib/api";
import { AuthContext, type AuthContextValue, type AuthState } from "@/lib/auth-context";

export function mockClient(): ApiClient {
  return { request: vi.fn(), send: vi.fn(), open: vi.fn() };
}

export const testUser = {
  id: "u1",
  email: "alice@example.com",
  created_at: "2026-01-01T00:00:00Z",
};

export function renderWithAuth(
  ui: ReactElement,
  overrides: Partial<AuthContextValue> & { state?: AuthState } = {},
) {
  const value: AuthContextValue = {
    state: { status: "authenticated", user: testUser },
    client: mockClient(),
    login: vi.fn().mockResolvedValue(undefined),
    register: vi.fn().mockResolvedValue(undefined),
    logout: vi.fn().mockResolvedValue(undefined),
    ...overrides,
  };
  const utils = render(<AuthContext.Provider value={value}>{ui}</AuthContext.Provider>);
  return { ...utils, auth: value };
}

export function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

export function sseBody(chunks: string[]): ReadableStream<Uint8Array> {
  const encoder = new TextEncoder();
  return new ReadableStream({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(encoder.encode(chunk));
      controller.close();
    },
  });
}

export function frame(event: string, data: unknown): string {
  return `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`;
}

export const doc = (over: Partial<import("@/lib/schemas").DocumentItem> = {}) => ({
  id: "d1",
  filename: "report.pdf",
  size_bytes: 2048,
  status: "ready" as const,
  error: null,
  page_count: 3,
  chunk_count: 12,
  created_at: "2026-01-01T10:00:00Z",
  updated_at: "2026-01-01T10:00:00Z",
  ...over,
});

export const conversation = (over: Partial<import("@/lib/schemas").Conversation> = {}) => ({
  id: "c1",
  title: "Revenue questions",
  document_ids: [],
  created_at: "2026-01-01T10:00:00Z",
  updated_at: "2026-01-01T10:00:00Z",
  ...over,
});

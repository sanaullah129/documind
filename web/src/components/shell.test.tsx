import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AppShell } from "@/components/app-shell";
import { AuthGuard } from "@/components/auth-guard";
import { renderWithAuth } from "@/test/utils";

const nav = vi.hoisted(() => ({ replace: vi.fn(), pathname: "/documents" }));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: nav.replace }),
  usePathname: () => nav.pathname,
}));
vi.mock("@/components/api-status", () => ({ ApiStatus: () => <p>api-status</p> }));

beforeEach(() => {
  nav.replace.mockClear();
  nav.pathname = "/documents";
});

describe("AuthGuard", () => {
  it("shows a loading state while the session is being restored", () => {
    renderWithAuth(<AuthGuard>secret</AuthGuard>, { state: { status: "loading" } });
    expect(screen.getByRole("status")).toHaveTextContent("Loading");
    expect(screen.queryByText("secret")).not.toBeInTheDocument();
    expect(nav.replace).not.toHaveBeenCalled();
  });

  it("sends anonymous visitors to the login page", async () => {
    renderWithAuth(<AuthGuard>secret</AuthGuard>, { state: { status: "anonymous" } });
    await waitFor(() => expect(nav.replace).toHaveBeenCalledWith("/login"));
    expect(screen.queryByText("secret")).not.toBeInTheDocument();
  });

  it("renders children for signed-in users", () => {
    renderWithAuth(<AuthGuard>secret</AuthGuard>);
    expect(screen.getByText("secret")).toBeInTheDocument();
  });
});

describe("AppShell", () => {
  it("shows navigation, the user and the API status", () => {
    renderWithAuth(<AppShell>page body</AppShell>);
    expect(screen.getByText("page body")).toBeInTheDocument();
    expect(screen.getByText("alice@example.com")).toBeInTheDocument();
    expect(screen.getByText("api-status")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Documents" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: "Chat" })).not.toHaveAttribute("aria-current");
  });

  it("marks the active route", () => {
    nav.pathname = "/chat";
    renderWithAuth(<AppShell>x</AppShell>);
    expect(screen.getByRole("link", { name: "Chat" })).toHaveAttribute("aria-current", "page");
  });

  it("logs out and returns to the login page", async () => {
    const { auth } = renderWithAuth(<AppShell>x</AppShell>);
    await userEvent.click(screen.getByRole("button", { name: "Log out" }));
    expect(auth.logout).toHaveBeenCalled();
    await waitFor(() => expect(nav.replace).toHaveBeenCalledWith("/login"));
  });

  it("omits the email when not authenticated", () => {
    renderWithAuth(<AppShell>x</AppShell>, { state: { status: "anonymous" } });
    expect(screen.queryByText("alice@example.com")).not.toBeInTheDocument();
  });
});

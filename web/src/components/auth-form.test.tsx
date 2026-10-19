import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AuthForm } from "@/components/auth-form";
import { ApiError } from "@/lib/api";
import { renderWithAuth } from "@/test/utils";

const router = vi.hoisted(() => ({ replace: vi.fn(), push: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => router }));

beforeEach(() => router.replace.mockClear());

const anonymous = { state: { status: "anonymous" } as const };

describe("AuthForm (login)", () => {
  it("submits credentials and navigates to the documents page", async () => {
    const { auth } = renderWithAuth(<AuthForm mode="login" />, anonymous);
    const u = userEvent.setup();
    await u.type(screen.getByLabelText("Email"), "alice@example.com");
    await u.type(screen.getByLabelText("Password"), "hunter2");
    await u.click(screen.getByRole("button", { name: "Log in" }));

    expect(auth.login).toHaveBeenCalledWith("alice@example.com", "hunter2");
    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/documents"));
  });

  it("shows the server error and re-enables the form", async () => {
    const login = vi.fn().mockRejectedValue(new ApiError("Invalid email or password", 401));
    renderWithAuth(<AuthForm mode="login" />, { ...anonymous, login });
    const u = userEvent.setup();
    await u.type(screen.getByLabelText("Email"), "a@b.co");
    await u.type(screen.getByLabelText("Password"), "x");
    await u.click(screen.getByRole("button", { name: "Log in" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Invalid email or password");
    expect(screen.getByRole("button", { name: "Log in" })).toBeEnabled();
    expect(router.replace).not.toHaveBeenCalled();
  });

  it("links to registration", () => {
    renderWithAuth(<AuthForm mode="login" />, anonymous);
    expect(screen.getByRole("link", { name: "Sign up" })).toHaveAttribute("href", "/register");
  });

  it("redirects an already signed-in user", async () => {
    renderWithAuth(<AuthForm mode="login" />);
    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/documents"));
  });
});

describe("AuthForm (register)", () => {
  it("rejects short passwords before calling the API", async () => {
    const { auth } = renderWithAuth(<AuthForm mode="register" />, anonymous);
    const u = userEvent.setup();
    await u.type(screen.getByLabelText("Email"), "a@b.co");
    await u.type(screen.getByLabelText("Password"), "short");
    await u.click(screen.getByRole("button", { name: "Sign up" }));

    expect(screen.getByRole("alert")).toHaveTextContent("at least 8 characters");
    expect(auth.register).not.toHaveBeenCalled();
  });

  it("registers with a valid password", async () => {
    const { auth } = renderWithAuth(<AuthForm mode="register" />, anonymous);
    const u = userEvent.setup();
    await u.type(screen.getByLabelText("Email"), "a@b.co");
    await u.type(screen.getByLabelText("Password"), "long-enough-pw");
    await u.click(screen.getByRole("button", { name: "Sign up" }));

    expect(auth.register).toHaveBeenCalledWith("a@b.co", "long-enough-pw");
    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/documents"));
  });

  it("links back to login", () => {
    renderWithAuth(<AuthForm mode="register" />, anonymous);
    expect(screen.getByRole("link", { name: "Log in" })).toHaveAttribute("href", "/login");
  });
});

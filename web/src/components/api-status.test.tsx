import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { ApiStatus } from "@/components/api-status";
import * as api from "@/lib/api";

describe("ApiStatus", () => {
  it("shows loading first", () => {
    vi.spyOn(api, "getHealth").mockReturnValue(new Promise(() => {}));
    render(<ApiStatus />);
    expect(screen.getByRole("status")).toHaveTextContent("Checking API");
  });

  it("shows health on success", async () => {
    vi.spyOn(api, "getHealth").mockResolvedValue({
      status: "ok",
      app: "DocuMind API",
      env: "local",
      azure_configured: true,
    });
    render(<ApiStatus />);
    expect(await screen.findByText(/API ok \(local\)/)).toHaveTextContent(
      "Azure OpenAI configured",
    );
  });

  it("shows not configured when Azure is missing", async () => {
    vi.spyOn(api, "getHealth").mockResolvedValue({
      status: "ok",
      app: "DocuMind API",
      env: "local",
      azure_configured: false,
    });
    render(<ApiStatus />);
    expect(await screen.findByText(/not configured/)).toBeInTheDocument();
  });

  it("shows an error when the API fails", async () => {
    vi.spyOn(api, "getHealth").mockRejectedValue(new Error("boom"));
    render(<ApiStatus />);
    expect(await screen.findByRole("alert")).toHaveTextContent("API unreachable: boom");
  });

  it("handles non-Error rejections", async () => {
    vi.spyOn(api, "getHealth").mockRejectedValue("x");
    render(<ApiStatus />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Unknown error");
  });
});

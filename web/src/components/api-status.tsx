"use client";

import { useEffect, useState } from "react";

import { getHealth, type Health } from "@/lib/api";

type State =
  { kind: "loading" } | { kind: "ok"; health: Health } | { kind: "error"; message: string };

export function ApiStatus() {
  const [state, setState] = useState<State>({ kind: "loading" });

  useEffect(() => {
    let cancelled = false;
    getHealth()
      .then((health) => !cancelled && setState({ kind: "ok", health }))
      .catch((e: unknown) => {
        if (cancelled) return;
        setState({ kind: "error", message: e instanceof Error ? e.message : "Unknown error" });
      });
    return () => {
      cancelled = true;
    };
  }, []);

  if (state.kind === "loading") return <p role="status">Checking API...</p>;
  if (state.kind === "error") return <p role="alert">API unreachable: {state.message}</p>;
  return (
    <p role="status">
      API {state.health.status} ({state.health.env}) &middot; Azure OpenAI{" "}
      {state.health.azure_configured ? "configured" : "not configured"}
    </p>
  );
}

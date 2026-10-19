"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import type { ReactNode } from "react";

import { ApiStatus } from "@/components/api-status";
import { useAuth } from "@/lib/auth-context";

const NAV = [
  { href: "/documents", label: "Documents" },
  { href: "/chat", label: "Chat" },
];

export function AppShell({ children }: { children: ReactNode }) {
  const { state, logout } = useAuth();
  const pathname = usePathname();
  const router = useRouter();

  async function onLogout() {
    await logout();
    router.replace("/login");
  }

  return (
    <div className="flex min-h-screen flex-col">
      <header className="flex items-center gap-6 border-b border-zinc-200 px-6 py-3 dark:border-zinc-800">
        <span className="font-semibold">DocuMind</span>
        <nav aria-label="Main" className="flex gap-4 text-sm">
          {NAV.map((item) => (
            <Link
              key={item.href}
              href={item.href}
              aria-current={pathname === item.href ? "page" : undefined}
              className={pathname === item.href ? "font-semibold underline" : "text-zinc-500"}
            >
              {item.label}
            </Link>
          ))}
        </nav>
        <div className="ml-auto flex items-center gap-4 text-sm">
          {state.status === "authenticated" && <span>{state.user.email}</span>}
          <button type="button" onClick={onLogout} className="underline">
            Log out
          </button>
        </div>
      </header>
      <main className="flex flex-1 flex-col">{children}</main>
      <footer className="border-t border-zinc-200 px-6 py-2 text-xs text-zinc-500 dark:border-zinc-800">
        <ApiStatus />
      </footer>
    </div>
  );
}

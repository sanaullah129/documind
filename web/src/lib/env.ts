import { z } from "zod";

const schema = z.object({
  NEXT_PUBLIC_API_URL: z.url(),
});

export function parseEnv(raw: Record<string, string | undefined>) {
  return schema.parse(raw);
}

// Next inlines NEXT_PUBLIC_* only on static property access.
export const env = parseEnv({
  NEXT_PUBLIC_API_URL: process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000",
});

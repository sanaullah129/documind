import { z } from "zod";

import { env } from "@/lib/env";
import { errorBodySchema } from "@/lib/schemas";

const healthSchema = z.object({
  status: z.string(),
  app: z.string(),
  env: z.string(),
  azure_configured: z.boolean(),
});

export type Health = z.infer<typeof healthSchema>;

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code?: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export async function getHealth(baseUrl: string = env.NEXT_PUBLIC_API_URL): Promise<Health> {
  const res = await fetch(`${baseUrl}/api/v1/health`, { cache: "no-store" });
  if (!res.ok) {
    throw new ApiError(`Health check failed with status ${res.status}`, res.status);
  }
  return healthSchema.parse(await res.json());
}

export type RequestOptions = Omit<RequestInit, "body"> & { json?: unknown; body?: BodyInit };

export type ApiClient = {
  request<T>(path: string, schema: z.ZodType<T>, init?: RequestOptions): Promise<T>;
  send(path: string, init?: RequestOptions): Promise<void>;
  open(path: string, init?: RequestOptions): Promise<Response>;
};

type ClientDeps = {
  baseUrl: string;
  getToken: () => string | null;
  refresh: () => Promise<string | null>;
};

async function toApiError(res: Response): Promise<ApiError> {
  try {
    const parsed = errorBodySchema.safeParse(await res.json());
    if (parsed.success) {
      return new ApiError(parsed.data.error.message, res.status, parsed.data.error.code);
    }
  } catch {
    // Not JSON: fall through to the generic message.
  }
  return new ApiError(`Request failed with status ${res.status}`, res.status);
}

export function createApiClient({ baseUrl, getToken, refresh }: ClientDeps): ApiClient {
  const attempt = (path: string, init: RequestOptions, token: string | null) => {
    const { json, body, headers: initHeaders, ...rest } = init;
    const headers = new Headers(initHeaders);
    if (token) headers.set("Authorization", `Bearer ${token}`);
    if (json !== undefined) headers.set("Content-Type", "application/json");
    return fetch(`${baseUrl}${path}`, {
      ...rest,
      headers,
      body: json !== undefined ? JSON.stringify(json) : body,
      credentials: "include",
    });
  };

  async function open(path: string, init: RequestOptions = {}): Promise<Response> {
    const token = getToken();
    let res = await attempt(path, init, token);
    // An expired access token is renewed once via the refresh cookie, then the call is retried.
    if (res.status === 401 && token !== null) {
      const fresh = await refresh();
      if (fresh) res = await attempt(path, init, fresh);
    }
    if (!res.ok) throw await toApiError(res);
    return res;
  }

  return {
    open,
    async request(path, schema, init) {
      return schema.parse(await (await open(path, init)).json());
    },
    async send(path, init) {
      await open(path, init);
    },
  };
}

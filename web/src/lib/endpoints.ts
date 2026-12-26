import { type ApiClient } from "@/lib/api";
import {
  citationsEventSchema,
  conversationDetailSchema,
  conversationSchema,
  doneEventSchema,
  documentSchema,
  errorEventSchema,
  stepEventSchema,
  tokenEventSchema,
  type Citation,
  type Usage,
} from "@/lib/schemas";
import { parseSse } from "@/lib/sse";
import { z } from "zod";

const API = "/api/v1";

export const listDocuments = (c: ApiClient) =>
  c.request(`${API}/documents`, z.array(documentSchema));

export function uploadDocument(c: ApiClient, file: File) {
  const form = new FormData();
  form.append("file", file);
  return c.request(`${API}/documents`, documentSchema, { method: "POST", body: form });
}

export const retryDocument = (c: ApiClient, id: string) =>
  c.request(`${API}/documents/${id}/retry`, documentSchema, { method: "POST" });

export const deleteDocument = (c: ApiClient, id: string) =>
  c.send(`${API}/documents/${id}`, { method: "DELETE" });

export const listConversations = (c: ApiClient) =>
  c.request(`${API}/conversations`, z.array(conversationSchema));

export const createConversation = (c: ApiClient, documentIds: string[]) =>
  c.request(`${API}/conversations`, conversationSchema, {
    method: "POST",
    json: { document_ids: documentIds },
  });

export const getConversation = (c: ApiClient, id: string) =>
  c.request(`${API}/conversations/${id}`, conversationDetailSchema);

export const deleteConversation = (c: ApiClient, id: string) =>
  c.send(`${API}/conversations/${id}`, { method: "DELETE" });

export type ChatEvent =
  | { type: "token"; text: string }
  | { type: "citations"; citations: Citation[] }
  | { type: "step"; name: string }
  | {
      type: "done";
      messageId: string;
      usage: Usage | null;
      grounded: boolean | null;
      followups: string[];
    }
  | { type: "error"; code: string; message: string };

export async function* streamAnswer(
  c: ApiClient,
  conversationId: string,
  content: string,
  signal?: AbortSignal,
): AsyncGenerator<ChatEvent> {
  const res = await c.open(`${API}/conversations/${conversationId}/messages`, {
    method: "POST",
    json: { content },
    signal,
  });
  if (!res.body) throw new Error("The server returned an empty response");

  for await (const { event, data } of parseSse(res.body)) {
    if (event === "token") {
      yield { type: "token", text: tokenEventSchema.parse(data).text };
    } else if (event === "step") {
      yield { type: "step", name: stepEventSchema.parse(data).name };
    } else if (event === "citations") {
      yield { type: "citations", citations: citationsEventSchema.parse(data).citations };
    } else if (event === "done") {
      const done = doneEventSchema.parse(data);
      const { message_id: messageId, usage, grounded, followups } = done;
      yield { type: "done", messageId, usage, grounded, followups };
    } else if (event === "error") {
      yield { type: "error", ...errorEventSchema.parse(data) };
    }
  }
}

import { describe, expect, it, vi } from "vitest";

import type { ApiClient } from "@/lib/api";
import {
  createConversation,
  deleteConversation,
  deleteDocument,
  getConversation,
  listConversations,
  listDocuments,
  retryDocument,
  streamAnswer,
  uploadDocument,
  type ChatEvent,
} from "@/lib/endpoints";
import { conversation, doc, frame, mockClient, sseBody } from "@/test/utils";

async function collect(gen: AsyncGenerator<ChatEvent>) {
  const out: ChatEvent[] = [];
  for await (const e of gen) out.push(e);
  return out;
}

function streamingClient(body: ReadableStream<Uint8Array> | null): ApiClient {
  const client = mockClient();
  vi.mocked(client.open).mockResolvedValue({ body } as Response);
  return client;
}

describe("REST helpers", () => {
  it("lists documents and conversations", async () => {
    const client = mockClient();
    vi.mocked(client.request).mockResolvedValue([]);
    await listDocuments(client);
    await listConversations(client);
    expect(vi.mocked(client.request).mock.calls.map((c) => c[0])).toEqual([
      "/api/v1/documents",
      "/api/v1/conversations",
    ]);
  });

  it("uploads a file as multipart form data", async () => {
    const client = mockClient();
    vi.mocked(client.request).mockResolvedValue(doc());
    const file = new File(["%PDF-"], "a.pdf", { type: "application/pdf" });
    await uploadDocument(client, file);
    const [path, , init] = vi.mocked(client.request).mock.calls[0];
    expect(path).toBe("/api/v1/documents");
    expect(init?.method).toBe("POST");
    expect((init?.body as FormData).get("file")).toBeInstanceOf(File);
  });

  it("hits the expected paths for retry, delete and conversations", async () => {
    const client = mockClient();
    vi.mocked(client.request).mockResolvedValue(conversation());
    await retryDocument(client, "d1");
    await createConversation(client, ["d1"]);
    await getConversation(client, "c1");
    await deleteDocument(client, "d1");
    await deleteConversation(client, "c1");

    const requests = vi.mocked(client.request).mock.calls;
    expect(requests[0][0]).toBe("/api/v1/documents/d1/retry");
    expect(requests[1][2]).toMatchObject({ json: { document_ids: ["d1"] } });
    expect(requests[2][0]).toBe("/api/v1/conversations/c1");
    expect(vi.mocked(client.send).mock.calls.map((c) => c[0])).toEqual([
      "/api/v1/documents/d1",
      "/api/v1/conversations/c1",
    ]);
  });
});

describe("streamAnswer", () => {
  it("maps server events to typed chat events and ignores unknown ones", async () => {
    const body = sseBody([
      frame("token", { text: "Hello" }),
      frame("mystery", { x: 1 }),
      frame("step", { name: "verify" }),
      frame("citations", {
        citations: [{ index: 1, document_id: "d1", filename: "a.pdf", page: 2, snippet: "s" }],
      }),
      frame("done", {
        message_id: "m1",
        usage: { input_tokens: 1, output_tokens: 2, total_tokens: 3 },
      }),
    ]);
    const events = await collect(streamAnswer(streamingClient(body), "c1", "hi"));
    expect(events.map((e) => e.type)).toEqual(["token", "step", "citations", "done"]);
    expect(events[3]).toMatchObject({
      messageId: "m1",
      usage: { total_tokens: 3 },
      grounded: null,
      followups: [],
    });
  });

  it("maps error frames", async () => {
    const body = sseBody([frame("error", { code: "rate_limited", message: "Busy" })]);
    const events = await collect(streamAnswer(streamingClient(body), "c1", "hi"));
    expect(events).toEqual([{ type: "error", code: "rate_limited", message: "Busy" }]);
  });

  it("posts the question with the abort signal", async () => {
    const client = streamingClient(sseBody([]));
    const controller = new AbortController();
    await collect(streamAnswer(client, "c1", "What?", controller.signal));
    expect(client.open).toHaveBeenCalledWith("/api/v1/conversations/c1/messages", {
      method: "POST",
      json: { content: "What?" },
      signal: controller.signal,
    });
  });

  it("fails when the response has no body", async () => {
    await expect(collect(streamAnswer(streamingClient(null), "c1", "hi"))).rejects.toThrow(
      "empty response",
    );
  });

  it("rejects payloads that do not match the schema", async () => {
    const body = sseBody([frame("token", { nope: true })]);
    await expect(collect(streamAnswer(streamingClient(body), "c1", "hi"))).rejects.toThrow();
  });
});

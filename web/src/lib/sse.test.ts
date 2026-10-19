import { describe, expect, it } from "vitest";

import { parseSse, type SseEvent } from "@/lib/sse";
import { sseBody } from "@/test/utils";

async function collect(chunks: string[]): Promise<SseEvent[]> {
  const out: SseEvent[] = [];
  for await (const e of parseSse(sseBody(chunks))) out.push(e);
  return out;
}

describe("parseSse", () => {
  it("parses consecutive frames", async () => {
    const events = await collect([
      'event: token\ndata: {"text":"Hi"}\n\nevent: done\ndata: {}\n\n',
    ]);
    expect(events).toEqual([
      { event: "token", data: { text: "Hi" } },
      { event: "done", data: {} },
    ]);
  });

  it("handles frames split across chunks and multi-byte characters", async () => {
    const full = 'event: token\ndata: {"text":"héllo"}\n\n';
    const bytes = new TextEncoder().encode(full);
    const stream = new ReadableStream<Uint8Array>({
      start(c) {
        c.enqueue(bytes.slice(0, 30)); // cuts the two-byte "é" in half
        c.enqueue(bytes.slice(30));
        c.close();
      },
    });
    const out: SseEvent[] = [];
    for await (const e of parseSse(stream)) out.push(e);
    expect(out).toEqual([{ event: "token", data: { text: "héllo" } }]);
  });

  it("accepts CRLF, comments and the default event name", async () => {
    const events = await collect([': keep-alive\r\ndata: {"a":1}\r\n\r\n']);
    expect(events).toEqual([{ event: "message", data: { a: 1 } }]);
  });

  it("joins multiple data lines", async () => {
    const events = await collect(["event: x\ndata: [1,\ndata: 2]\n\n"]);
    expect(events[0].data).toEqual([1, 2]);
  });

  it("emits a trailing frame without a blank line", async () => {
    const events = await collect(['event: done\ndata: {"ok":true}']);
    expect(events).toEqual([{ event: "done", data: { ok: true } }]);
  });

  it("skips frames without data", async () => {
    expect(await collect(["event: ping\n\n"])).toEqual([]);
  });

  it("throws on malformed JSON", async () => {
    await expect(collect(["event: token\ndata: {oops\n\n"])).rejects.toThrow("malformed");
  });
});

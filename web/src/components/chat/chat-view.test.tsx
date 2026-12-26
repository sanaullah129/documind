import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ChatView } from "@/components/chat/chat-view";
import * as endpoints from "@/lib/endpoints";
import type { ChatEvent } from "@/lib/endpoints";
import { conversation, doc, renderWithAuth } from "@/test/utils";

vi.mock("@/lib/endpoints");
const mocked = vi.mocked(endpoints);

const citation = {
  index: 1,
  document_id: "d1",
  filename: "report.pdf",
  page: 2,
  snippet: "Q3 up.",
};
const done: ChatEvent = {
  type: "done",
  messageId: "m1",
  usage: null,
  grounded: null,
  followups: [],
};

function script(events: ChatEvent[]) {
  mocked.streamAnswer.mockImplementation(async function* () {
    for (const e of events) yield e;
  });
}

async function ask(text: string) {
  const u = userEvent.setup();
  await u.type(screen.getByLabelText("Your question"), text);
  await u.click(screen.getByRole("button", { name: "Send" }));
}

async function renderChat() {
  const utils = renderWithAuth(<ChatView />);
  await screen.findByRole("button", { name: "New chat" });
  await waitFor(() => expect(mocked.listDocuments).toHaveBeenCalled());
  return utils;
}

beforeEach(() => {
  vi.resetAllMocks();
  mocked.listConversations.mockResolvedValue([]);
  mocked.listDocuments.mockResolvedValue([
    doc(),
    doc({ id: "d2", filename: "pending.pdf", status: "pending" }),
  ]);
  mocked.createConversation.mockResolvedValue(
    conversation({ id: "c-new", title: "New conversation" }),
  );
});

describe("ChatView: new conversation", () => {
  it("offers only ready documents as a search scope", async () => {
    await renderChat();
    const scope = await screen.findByRole("group", { name: /Search in/ });
    expect(within(scope).getByLabelText("report.pdf")).toBeInTheDocument();
    expect(within(scope).queryByLabelText("pending.pdf")).not.toBeInTheDocument();
    expect(screen.getByText("Ask a question about your documents.")).toBeInTheDocument();
  });

  it("creates a conversation scoped to the selected documents and streams the answer", async () => {
    script([
      { type: "token", text: "Revenue " },
      { type: "token", text: "grew [1]." },
      { type: "citations", citations: [citation] },
      done,
    ]);
    const { auth } = await renderChat();
    await userEvent.click(await screen.findByLabelText("report.pdf"));
    await ask("How was revenue?");

    expect(mocked.createConversation).toHaveBeenCalledWith(auth.client, ["d1"]);
    expect(mocked.streamAnswer).toHaveBeenCalledWith(
      auth.client,
      "c-new",
      "How was revenue?",
      expect.any(AbortSignal),
    );
    expect(await screen.findByText(/Revenue grew/)).toBeInTheDocument();
    expect(screen.getByText("How was revenue?")).toBeInTheDocument();
    expect(screen.getByTitle("report.pdf, page 2")).toBeInTheDocument();
    expect(screen.getByLabelText("Your question")).toHaveValue("");
    // The scope picker disappears once the conversation exists.
    expect(screen.queryByRole("group", { name: /Search in/ })).not.toBeInTheDocument();
    await waitFor(() => expect(mocked.listConversations).toHaveBeenCalledTimes(2));
  });

  it("lets a selected document be unticked again", async () => {
    script([done]);
    const { auth } = await renderChat();
    const box = await screen.findByLabelText("report.pdf");
    await userEvent.click(box);
    await userEvent.click(box);
    await ask("hi");
    expect(mocked.createConversation).toHaveBeenCalledWith(auth.client, []);
  });

  it("does not send blank questions", async () => {
    await renderChat();
    const send = screen.getByRole("button", { name: "Send" });
    expect(send).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Your question"), "   ");
    expect(send).toBeDisabled();
  });

  it("shows a spinner label while the answer is streaming and blocks double sends", async () => {
    let release!: () => void;
    mocked.streamAnswer.mockImplementation(async function* () {
      yield { type: "token", text: "Hel" } as ChatEvent;
      await new Promise<void>((r) => (release = r));
      yield done;
    });
    await renderChat();
    await ask("question");

    expect(await screen.findByRole("button", { name: "Answering..." })).toBeDisabled();
    release();
    expect(await screen.findByRole("button", { name: "Send" })).toBeInTheDocument();
    expect(mocked.streamAnswer).toHaveBeenCalledTimes(1);
  });
});

describe("ChatView: workflow feedback", () => {
  it("shows the running step while the answer is pending", async () => {
    let release!: () => void;
    mocked.streamAnswer.mockImplementation(async function* () {
      yield { type: "step", name: "retrieve" } as ChatEvent;
      await new Promise<void>((r) => (release = r));
      yield done;
    });
    await renderChat();
    await ask("question");

    expect(await screen.findByRole("status")).toHaveTextContent("Searching your documents...");
    release();
    await waitFor(() => expect(screen.queryByRole("status")).not.toBeInTheDocument());
  });

  it.each([
    [true, "Checked against sources"],
    [false, /may not be supported/],
  ])("shows the grounding verdict %s", async (grounded, text) => {
    script([{ type: "token", text: "Answer" }, { ...done, grounded } as ChatEvent]);
    await renderChat();
    await ask("question");
    expect(await screen.findByText(text)).toBeInTheDocument();
  });

  it("asks a suggested follow-up in the same conversation", async () => {
    script([
      { type: "token", text: "Answer" },
      { ...done, followups: ["What about Q4?"] } as ChatEvent,
    ]);
    await renderChat();
    await ask("question");
    await userEvent.click(await screen.findByRole("button", { name: "What about Q4?" }));

    await waitFor(() => expect(mocked.streamAnswer).toHaveBeenCalledTimes(2));
    expect(mocked.streamAnswer.mock.calls[1].slice(1, 3)).toEqual(["c-new", "What about Q4?"]);
    expect(mocked.createConversation).toHaveBeenCalledTimes(1);
  });
});

describe("ChatView: errors", () => {
  it("shows an error event and removes the empty answer", async () => {
    script([{ type: "error", code: "rate_limited", message: "The AI service is busy." }]);
    await renderChat();
    await ask("question");

    expect(await screen.findByRole("alert")).toHaveTextContent("The AI service is busy.");
    const log = screen.getByRole("list", { name: "Messages" });
    expect(within(log).getByText("question")).toBeInTheDocument();
    expect(within(log).queryByText("Thinking...")).not.toBeInTheDocument();
  });

  it("keeps partial text when the stream fails midway", async () => {
    mocked.streamAnswer.mockImplementation(async function* () {
      yield { type: "token", text: "Partial answer" } as ChatEvent;
      throw new Error("connection lost");
    });
    await renderChat();
    await ask("question");

    expect(await screen.findByRole("alert")).toHaveTextContent("connection lost");
    expect(screen.getByText("Partial answer")).toBeInTheDocument();
    expect(screen.queryByText("Thinking...")).not.toBeInTheDocument();
  });

  it("reports a failure to create the conversation", async () => {
    mocked.createConversation.mockRejectedValue(new Error("Document not found"));
    await renderChat();
    await ask("question");
    expect(await screen.findByRole("alert")).toHaveTextContent("Document not found");
    expect(mocked.streamAnswer).not.toHaveBeenCalled();
  });

  it("reports failures to load conversations and documents", async () => {
    mocked.listConversations.mockRejectedValue(new Error("conversations down"));
    mocked.listDocuments.mockRejectedValue(new Error("documents down"));
    renderWithAuth(<ChatView />);
    await waitFor(() => expect(screen.getByRole("alert")).toBeInTheDocument());
    expect(screen.getByRole("alert").textContent).toMatch(/down/);
  });

  it("does not show an error when the user abandons a streaming answer", async () => {
    mocked.streamAnswer.mockImplementation(async function* (_c, _id, _q, signal) {
      yield { type: "token", text: "Hel" } as ChatEvent;
      await new Promise((_, reject) =>
        signal?.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError"))),
      );
    });
    await renderChat();
    await ask("question");
    await screen.findByText("Hel");

    await userEvent.click(screen.getByRole("button", { name: "New chat" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Send" })).toBeInTheDocument());
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});

describe("ChatView: existing conversations", () => {
  const existing = conversation({ id: "c1", title: "Q3 review", document_ids: ["d1"] });
  const detail = {
    ...existing,
    messages: [
      {
        id: "m1",
        role: "user" as const,
        content: "Earlier question",
        citations: [],
        usage: null,
        grounded: null,
        followups: [],
        created_at: "x",
      },
      {
        id: "m2",
        role: "assistant" as const,
        content: "Earlier answer [1]",
        citations: [citation],
        usage: null,
        grounded: null,
        followups: [],
        created_at: "x",
      },
    ],
  };

  beforeEach(() => {
    mocked.listConversations.mockResolvedValue([existing]);
    mocked.getConversation.mockResolvedValue(detail);
  });

  it("loads the history of a selected conversation and shows its document scope", async () => {
    await renderChat();
    await userEvent.click(await screen.findByRole("button", { name: "Q3 review" }));

    expect(await screen.findByText("Earlier question")).toBeInTheDocument();
    expect(screen.getByText(/Earlier answer/)).toBeInTheDocument();
    expect(screen.getByText("Searching in: report.pdf")).toBeInTheDocument();
    expect(screen.queryByRole("group", { name: /Search in/ })).not.toBeInTheDocument();
  });

  it("continues the selected conversation instead of creating a new one", async () => {
    script([{ type: "token", text: "Follow-up answer" }, done]);
    const { auth } = await renderChat();
    await userEvent.click(await screen.findByRole("button", { name: "Q3 review" }));
    await screen.findByText("Earlier question");
    await ask("And Q4?");

    expect(mocked.createConversation).not.toHaveBeenCalled();
    expect(mocked.streamAnswer).toHaveBeenCalledWith(
      auth.client,
      "c1",
      "And Q4?",
      expect.any(AbortSignal),
    );
    expect(await screen.findByText("Follow-up answer")).toBeInTheDocument();
    expect(screen.getByText("Earlier question")).toBeInTheDocument();
  });

  it("starts fresh with New chat", async () => {
    await renderChat();
    await userEvent.click(await screen.findByRole("button", { name: "Q3 review" }));
    await screen.findByText("Earlier question");
    await userEvent.click(screen.getByRole("button", { name: "New chat" }));

    expect(screen.queryByText("Earlier question")).not.toBeInTheDocument();
    expect(screen.getByText("Ask a question about your documents.")).toBeInTheDocument();
  });

  it("reports a failure to load a conversation", async () => {
    mocked.getConversation.mockRejectedValue(new Error("Conversation not found"));
    await renderChat();
    await userEvent.click(await screen.findByRole("button", { name: "Q3 review" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Conversation not found");
  });

  it("deletes the active conversation after confirmation and resets the view", async () => {
    mocked.deleteConversation.mockResolvedValue(undefined);
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const { auth } = await renderChat();
    await userEvent.click(await screen.findByRole("button", { name: "Q3 review" }));
    await screen.findByText("Earlier question");

    mocked.listConversations.mockResolvedValue([]);
    await userEvent.click(screen.getByRole("button", { name: "Delete conversation Q3 review" }));

    expect(mocked.deleteConversation).toHaveBeenCalledWith(auth.client, "c1");
    await waitFor(() => expect(screen.queryByText("Earlier question")).not.toBeInTheDocument());
    expect(screen.queryByRole("button", { name: "Q3 review" })).not.toBeInTheDocument();
  });

  it("keeps everything when deletion is cancelled", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(false);
    await renderChat();
    await userEvent.click(
      await screen.findByRole("button", { name: "Delete conversation Q3 review" }),
    );
    expect(mocked.deleteConversation).not.toHaveBeenCalled();
  });

  it("reports delete failures", async () => {
    mocked.deleteConversation.mockRejectedValue(new Error("Conversation not found"));
    vi.spyOn(window, "confirm").mockReturnValue(true);
    await renderChat();
    await userEvent.click(
      await screen.findByRole("button", { name: "Delete conversation Q3 review" }),
    );
    expect(await screen.findByRole("alert")).toHaveTextContent("Conversation not found");
  });

  it("deleting another conversation leaves the open one alone", async () => {
    const other = conversation({ id: "c2", title: "Other" });
    mocked.listConversations.mockResolvedValue([existing, other]);
    mocked.deleteConversation.mockResolvedValue(undefined);
    vi.spyOn(window, "confirm").mockReturnValue(true);
    await renderChat();
    await userEvent.click(await screen.findByRole("button", { name: "Q3 review" }));
    await screen.findByText("Earlier question");

    await userEvent.click(screen.getByRole("button", { name: "Delete conversation Other" }));
    await waitFor(() => expect(mocked.deleteConversation).toHaveBeenCalled());
    expect(screen.getByText("Earlier question")).toBeInTheDocument();
  });
});

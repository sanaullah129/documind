import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { ConversationSidebar } from "@/components/chat/conversation-sidebar";
import { MessageBubble, type ChatMessage } from "@/components/chat/message-bubble";
import { conversation } from "@/test/utils";

const citation = {
  index: 1,
  document_id: "d1",
  filename: "a.pdf",
  page: 4,
  snippet: "Revenue rose.",
};
const base: ChatMessage = { id: "m1", role: "assistant", content: "", citations: [] };

describe("MessageBubble", () => {
  it("renders user text verbatim, without interpreting markers", () => {
    render(
      <ul>
        <MessageBubble message={{ ...base, role: "user", content: "what is [1] <b>x</b>?" }} />
      </ul>,
    );
    expect(screen.getByText("what is [1] <b>x</b>?")).toBeInTheDocument();
    expect(document.querySelector("b")).toBeNull();
  });

  it("turns known [n] markers into citation badges with a title", () => {
    render(
      <ul>
        <MessageBubble
          message={{ ...base, content: "Revenue grew [1] and fell [7].", citations: [citation] }}
        />
      </ul>,
    );
    const badge = screen.getByTitle("a.pdf, page 4");
    expect(badge).toHaveTextContent("1");
    expect(screen.getByText(/fell \[7\]\./)).toBeInTheDocument();
  });

  it("lists sources with expandable snippets", async () => {
    render(
      <ul>
        <MessageBubble message={{ ...base, content: "Answer [1]", citations: [citation] }} />
      </ul>,
    );
    const sources = screen.getByRole("list", { name: "Sources" });
    expect(within(sources).getByText("[1] a.pdf, page 4")).toBeInTheDocument();
    expect(within(sources).getByText("Revenue rose.")).toBeInTheDocument();
  });

  it("shows a placeholder while the answer has not started", () => {
    render(
      <ul>
        <MessageBubble message={{ ...base, pending: true }} />
      </ul>,
    );
    expect(screen.getByText("Thinking...")).toBeInTheDocument();
  });

  it("does not show the placeholder once text arrives", () => {
    render(
      <ul>
        <MessageBubble message={{ ...base, content: "Hi", pending: true }} />
      </ul>,
    );
    expect(screen.queryByText("Thinking...")).not.toBeInTheDocument();
  });

  it("does not render raw HTML from the model", () => {
    render(
      <ul>
        <MessageBubble message={{ ...base, content: '<img src=x onerror="alert(1)">' }} />
      </ul>,
    );
    expect(document.querySelector("img")).toBeNull();
  });
});

describe("ConversationSidebar", () => {
  const items = [conversation(), conversation({ id: "c2", title: "Budget" })];

  it("lists conversations and marks the active one", () => {
    render(
      <ConversationSidebar
        conversations={items}
        activeId="c2"
        onSelect={vi.fn()}
        onNew={vi.fn()}
        onDelete={vi.fn()}
      />,
    );
    expect(screen.getByRole("button", { name: "Budget" })).toHaveAttribute("aria-current", "true");
    expect(screen.getByRole("button", { name: "Revenue questions" })).not.toHaveAttribute(
      "aria-current",
    );
  });

  it("reports selection, creation and deletion", async () => {
    const handlers = { onSelect: vi.fn(), onNew: vi.fn(), onDelete: vi.fn() };
    render(<ConversationSidebar conversations={items} activeId={null} {...handlers} />);
    const u = userEvent.setup();

    await u.click(screen.getByRole("button", { name: "Budget" }));
    await u.click(screen.getByRole("button", { name: "New chat" }));
    await u.click(screen.getByRole("button", { name: "Delete conversation Budget" }));

    expect(handlers.onSelect).toHaveBeenCalledWith("c2");
    expect(handlers.onNew).toHaveBeenCalled();
    expect(handlers.onDelete).toHaveBeenCalledWith(items[1]);
  });
});

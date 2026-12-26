"use client";

import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";

import { ConversationSidebar } from "@/components/chat/conversation-sidebar";
import { MessageBubble, type ChatMessage } from "@/components/chat/message-bubble";
import { useAuth } from "@/lib/auth-context";
import {
  createConversation,
  deleteConversation,
  getConversation,
  listConversations,
  listDocuments,
  streamAnswer,
} from "@/lib/endpoints";
import { errorMessage } from "@/lib/format";
import type { Conversation, DocumentItem } from "@/lib/schemas";

const MAX_QUESTION = 4000;

export function ChatView() {
  const { client } = useAuth();
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [readyDocs, setReadyDocs] = useState<DocumentItem[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [selectedDocs, setSelectedDocs] = useState<string[]>([]);
  const [input, setInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const counter = useRef(0);

  const refreshConversations = useCallback(async () => {
    try {
      setConversations(await listConversations(client));
    } catch (e) {
      setError(errorMessage(e));
    }
  }, [client]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- initial fetch on mount
    void refreshConversations();
    listDocuments(client)
      .then((docs) => setReadyDocs(docs.filter((d) => d.status === "ready")))
      .catch((e: unknown) => setError(errorMessage(e)));
    const controller = abortRef;
    return () => controller.current?.abort();
  }, [client, refreshConversations]);

  async function selectConversation(id: string) {
    setError(null);
    try {
      const detail = await getConversation(client, id);
      setActiveId(id);
      setMessages(detail.messages.map((m) => ({ ...m })));
    } catch (e) {
      setError(errorMessage(e));
    }
  }

  function startNewChat() {
    abortRef.current?.abort();
    setActiveId(null);
    setMessages([]);
    setError(null);
  }

  async function onDeleteConversation(conversation: Conversation) {
    if (!window.confirm(`Delete "${conversation.title}"?`)) return;
    try {
      await deleteConversation(client, conversation.id);
      if (conversation.id === activeId) startNewChat();
      await refreshConversations();
    } catch (e) {
      setError(errorMessage(e));
    }
  }

  function toggleDoc(id: string) {
    setSelectedDocs((prev) => (prev.includes(id) ? prev.filter((d) => d !== id) : [...prev, id]));
  }

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    const question = input.trim();
    if (!question || streaming) return;
    setInput("");
    void ask(question);
  }

  async function ask(question: string) {
    setError(null);
    setStreaming(true);
    const controller = new AbortController();
    abortRef.current = controller;
    const assistantId = `local-${counter.current++}`;
    // Drop an empty placeholder; keep partial text but stop showing it as pending.
    const settle = () =>
      setMessages((prev) =>
        prev
          .filter((m) => m.id !== assistantId || m.content !== "")
          .map((m) => (m.id === assistantId ? { ...m, pending: false } : m)),
      );

    try {
      let conversationId = activeId;
      if (!conversationId) {
        const created = await createConversation(client, selectedDocs);
        conversationId = created.id;
        setActiveId(created.id);
      }
      setMessages((prev) => [
        ...prev,
        { id: `${assistantId}-q`, role: "user", content: question, citations: [] },
        { id: assistantId, role: "assistant", content: "", citations: [], pending: true },
      ]);
      const update = (patch: (m: ChatMessage) => ChatMessage) =>
        setMessages((prev) => prev.map((m) => (m.id === assistantId ? patch(m) : m)));

      for await (const event of streamAnswer(client, conversationId, question, controller.signal)) {
        if (event.type === "token") update((m) => ({ ...m, content: m.content + event.text }));
        else if (event.type === "citations") update((m) => ({ ...m, citations: event.citations }));
        else if (event.type === "step") update((m) => ({ ...m, step: event.name }));
        else if (event.type === "done") {
          const { grounded, followups } = event;
          update((m) => ({ ...m, grounded, followups, pending: false }));
        } else {
          setError(event.message);
          settle();
        }
      }
    } catch (err) {
      if (!controller.signal.aborted) setError(errorMessage(err));
      settle();
    } finally {
      setStreaming(false);
      void refreshConversations();
    }
  }

  const active = conversations.find((c) => c.id === activeId);
  const scopedNames = active
    ? readyDocs.filter((d) => active.document_ids.includes(d.id)).map((d) => d.filename)
    : [];

  return (
    <div className="flex flex-1">
      <ConversationSidebar
        conversations={conversations}
        activeId={activeId}
        onSelect={(id) => void selectConversation(id)}
        onNew={startNewChat}
        onDelete={(c) => void onDeleteConversation(c)}
      />
      <section className="flex min-w-0 flex-1 flex-col">
        {!activeId && readyDocs.length > 0 && (
          <fieldset className="border-b border-zinc-200 p-3 text-sm dark:border-zinc-800">
            <legend className="px-1 text-xs text-zinc-500">
              Search in (leave empty for all documents)
            </legend>
            <div className="flex flex-wrap gap-3">
              {readyDocs.map((d) => (
                <label key={d.id} className="flex items-center gap-1">
                  <input
                    type="checkbox"
                    checked={selectedDocs.includes(d.id)}
                    onChange={() => toggleDoc(d.id)}
                  />
                  {d.filename}
                </label>
              ))}
            </div>
          </fieldset>
        )}
        {scopedNames.length > 0 && (
          <p className="border-b border-zinc-200 px-3 py-2 text-xs text-zinc-500 dark:border-zinc-800">
            Searching in: {scopedNames.join(", ")}
          </p>
        )}

        <ul
          aria-label="Messages"
          aria-live="polite"
          className="flex flex-1 flex-col gap-3 overflow-y-auto p-4"
        >
          {messages.length === 0 && (
            <li className="text-sm text-zinc-500">Ask a question about your documents.</li>
          )}
          {messages.map((m, i) => (
            <MessageBubble
              key={m.id}
              message={m}
              onAsk={!streaming && i === messages.length - 1 ? (q) => void ask(q) : undefined}
            />
          ))}
        </ul>

        {error && (
          <p role="alert" className="px-4 pb-2 text-sm text-red-600">
            {error}
          </p>
        )}
        <form
          onSubmit={onSubmit}
          className="flex gap-2 border-t border-zinc-200 p-3 dark:border-zinc-800"
        >
          <input
            aria-label="Your question"
            value={input}
            maxLength={MAX_QUESTION}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Ask about your documents..."
            className="flex-1 rounded border border-zinc-300 bg-transparent px-3 py-2 text-sm dark:border-zinc-700"
          />
          <button
            type="submit"
            disabled={streaming || input.trim() === ""}
            className="bg-foreground text-background rounded px-4 py-2 text-sm disabled:opacity-50"
          >
            {streaming ? "Answering..." : "Send"}
          </button>
        </form>
      </section>
    </div>
  );
}

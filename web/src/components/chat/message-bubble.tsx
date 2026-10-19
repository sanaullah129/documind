import { Fragment } from "react";

import type { Citation } from "@/lib/schemas";

export type ChatMessage = {
  id: string;
  role: "user" | "assistant";
  content: string;
  citations: Citation[];
  pending?: boolean;
};

function withCitationMarkers(text: string, citations: Citation[]) {
  return text.split(/(\[\d+\])/).map((part, i) => {
    const match = /^\[(\d+)\]$/.exec(part);
    const citation = match ? citations.find((c) => c.index === Number(match[1])) : undefined;
    if (!citation) return <Fragment key={i}>{part}</Fragment>;
    return (
      <sup
        key={i}
        title={`${citation.filename}, page ${citation.page}`}
        className="mx-0.5 rounded bg-zinc-200 px-1 text-xs dark:bg-zinc-700"
      >
        {citation.index}
      </sup>
    );
  });
}

export function MessageBubble({ message }: { message: ChatMessage }) {
  const isUser = message.role === "user";
  return (
    <li className={`flex ${isUser ? "justify-end" : "justify-start"}`}>
      <div
        className={`max-w-[80%] rounded-lg px-4 py-2 text-sm ${
          isUser ? "bg-foreground text-background" : "bg-zinc-100 dark:bg-zinc-800"
        }`}
      >
        <p className="whitespace-pre-wrap">
          {isUser ? message.content : withCitationMarkers(message.content, message.citations)}
          {message.pending && !message.content && (
            <span className="text-zinc-500">Thinking...</span>
          )}
        </p>
        {message.citations.length > 0 && (
          <ol
            aria-label="Sources"
            className="mt-2 flex flex-col gap-1 border-t border-zinc-300 pt-2"
          >
            {message.citations.map((c) => (
              <li key={c.index} className="text-xs">
                <details>
                  <summary className="cursor-pointer">
                    [{c.index}] {c.filename}, page {c.page}
                  </summary>
                  <blockquote className="mt-1 border-l-2 border-zinc-400 pl-2 text-zinc-600 dark:text-zinc-400">
                    {c.snippet}
                  </blockquote>
                </details>
              </li>
            ))}
          </ol>
        )}
      </div>
    </li>
  );
}

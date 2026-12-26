import { Fragment } from "react";

import type { Citation } from "@/lib/schemas";

export type ChatMessage = {
  id: string;
  role: "user" | "assistant";
  content: string;
  citations: Citation[];
  pending?: boolean;
  step?: string;
  grounded?: boolean | null;
  followups?: string[];
};

const STEP_LABELS: Record<string, string> = {
  condense: "Reading the conversation...",
  retrieve: "Searching your documents...",
  grade: "Checking relevance...",
  rewrite: "Trying a different search...",
  generate: "Writing the answer...",
  verify: "Checking the answer against sources...",
  suggest: "Suggesting follow-ups...",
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

type Props = {
  message: ChatMessage;
  /** Given only where follow-up questions should be offered. */
  onAsk?: (question: string) => void;
};

export function MessageBubble({ message, onAsk }: Props) {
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
        </p>
        {message.pending && (message.step || !message.content) && (
          <p role="status" className="mt-1 text-xs text-zinc-500">
            {STEP_LABELS[message.step ?? ""] ?? "Thinking..."}
          </p>
        )}
        {message.grounded === false && (
          <p className="mt-2 text-xs text-amber-700 dark:text-amber-400">
            Parts of this answer may not be supported by your documents. Check the sources.
          </p>
        )}
        {message.grounded === true && (
          <p className="mt-2 text-xs text-zinc-500">Checked against sources</p>
        )}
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
        {onAsk && message.followups && message.followups.length > 0 && (
          <ul aria-label="Follow-up questions" className="mt-2 flex flex-wrap gap-2">
            {message.followups.map((question) => (
              <li key={question}>
                <button
                  type="button"
                  onClick={() => onAsk(question)}
                  className="rounded border border-zinc-300 px-2 py-1 text-left text-xs dark:border-zinc-600"
                >
                  {question}
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </li>
  );
}

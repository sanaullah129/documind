import type { Conversation } from "@/lib/schemas";

type Props = {
  conversations: Conversation[];
  activeId: string | null;
  onSelect: (id: string) => void;
  onNew: () => void;
  onDelete: (conversation: Conversation) => void;
};

export function ConversationSidebar({ conversations, activeId, onSelect, onNew, onDelete }: Props) {
  return (
    <aside
      aria-label="Conversations"
      className="flex w-64 shrink-0 flex-col gap-2 border-r border-zinc-200 p-3 dark:border-zinc-800"
    >
      <button
        type="button"
        onClick={onNew}
        className="bg-foreground text-background rounded px-3 py-2 text-sm"
      >
        New chat
      </button>
      <ul className="flex flex-col gap-1 overflow-y-auto">
        {conversations.map((c) => (
          <li key={c.id} className="flex items-center gap-1">
            <button
              type="button"
              onClick={() => onSelect(c.id)}
              aria-current={c.id === activeId ? "true" : undefined}
              className={`min-w-0 flex-1 truncate rounded px-2 py-1 text-left text-sm ${
                c.id === activeId ? "bg-zinc-200 dark:bg-zinc-800" : ""
              }`}
            >
              {c.title}
            </button>
            <button
              type="button"
              aria-label={`Delete conversation ${c.title}`}
              onClick={() => onDelete(c)}
              className="px-1 text-xs text-red-600"
            >
              &times;
            </button>
          </li>
        ))}
      </ul>
    </aside>
  );
}

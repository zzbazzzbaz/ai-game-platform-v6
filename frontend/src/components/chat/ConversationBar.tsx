import { MessageSquarePlus, Trash2 } from 'lucide-react';
import type { ConversationSummary } from '@/types';

interface ConversationBarProps {
  conversations: ConversationSummary[];
  activeId: string;
  onSelect: (id: string) => void;
  onCreate: () => void;
  onDelete: (id: string) => void;
}

export function ConversationBar({
  conversations,
  activeId,
  onSelect,
  onCreate,
  onDelete,
}: ConversationBarProps) {
  return (
    <div className="flex h-10 items-center justify-between gap-2 border-b border-zinc-800/80 bg-zinc-900/50 px-3">
      <div className="flex min-w-0 flex-1 items-center gap-1.5">
        <select
          value={activeId}
          onChange={(e) => onSelect(e.target.value)}
          className="max-w-[240px] flex-1 truncate rounded-md border border-zinc-800 bg-zinc-950 px-2.5 py-1 text-xs text-zinc-200 focus:border-indigo-500 focus:outline-none"
        >
          {conversations.map((c) => (
            <option key={c.id} value={c.id}>
              {c.title}
            </option>
          ))}
        </select>

        {conversations.length > 1 && (
          <button
            type="button"
            onClick={() => onDelete(activeId)}
            title="删除当前会话"
            className="rounded-md p-1.5 text-zinc-500 hover:bg-zinc-800 hover:text-red-400"
          >
            <Trash2 className="h-3.5 w-3.5" />
          </button>
        )}
      </div>

      <button
        type="button"
        onClick={onCreate}
        className="inline-flex shrink-0 items-center gap-1 rounded-md border border-zinc-800 bg-zinc-900 px-2.5 py-1 text-xs text-zinc-300 hover:border-zinc-700 hover:bg-zinc-800"
      >
        <MessageSquarePlus className="h-3.5 w-3.5 text-indigo-400" />
        <span>新建会话</span>
      </button>
    </div>
  );
}

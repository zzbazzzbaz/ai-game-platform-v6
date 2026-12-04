import { Check, ChevronDown, MessageSquare, MessageSquarePlus, Trash2 } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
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
  const [open, setOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement | null>(null);
  const activeConv = conversations.find((c) => c.id === activeId);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (e: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    window.addEventListener('mousedown', onPointerDown);
    return () => window.removeEventListener('mousedown', onPointerDown);
  }, [open]);

  return (
    <div className="flex h-11 shrink-0 items-center justify-between gap-2 border-b border-white/[0.06] bg-[#101017]/80 px-3">
      <div ref={menuRef} className="relative min-w-0 flex-1">
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          className="flex w-full max-w-[260px] items-center justify-between gap-2 rounded-lg border border-white/[0.07] bg-white/[0.03] px-2.5 py-1.5 text-xs text-zinc-200 transition hover:border-white/[0.14] hover:bg-white/[0.06]"
        >
          <span className="flex min-w-0 items-center gap-1.5">
            <MessageSquare className="h-3.5 w-3.5 shrink-0 text-indigo-400" />
            <span className="truncate font-medium">{activeConv?.title || '当前对话'}</span>
          </span>
          <ChevronDown
            className={`h-3.5 w-3.5 shrink-0 text-zinc-400 transition ${open ? 'rotate-180' : ''}`}
          />
        </button>

        {open && (
          <div className="absolute top-10 left-0 z-30 w-64 overflow-hidden rounded-xl border border-white/[0.1] bg-[#14141d]/95 p-1.5 shadow-2xl backdrop-blur-xl">
            <div className="px-2 py-1 text-[10px] font-medium text-zinc-500">对话记录</div>
            <div className="max-h-60 space-y-0.5 overflow-y-auto">
              {conversations.map((c) => {
                const isActive = c.id === activeId;
                return (
                  <div
                    key={c.id}
                    className={`group flex items-center justify-between gap-1 rounded-lg px-2 py-1.5 text-xs transition ${
                      isActive
                        ? 'bg-indigo-500/15 text-white'
                        : 'text-zinc-300 hover:bg-white/[0.05]'
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => {
                        onSelect(c.id);
                        setOpen(false);
                      }}
                      className="flex min-w-0 flex-1 items-center gap-1.5 text-left"
                    >
                      {isActive ? (
                        <Check className="h-3.5 w-3.5 shrink-0 text-indigo-400" />
                      ) : (
                        <span className="w-3.5 shrink-0" />
                      )}
                      <span className="truncate">{c.title}</span>
                    </button>

                    {conversations.length > 1 && (
                      <button
                        type="button"
                        title="删除对话"
                        onClick={(e) => {
                          e.stopPropagation();
                          onDelete(c.id);
                          setOpen(false);
                        }}
                        className="rounded p-1 text-zinc-500 opacity-0 transition group-hover:opacity-100 hover:bg-red-500/15 hover:text-red-400"
                      >
                        <Trash2 className="h-3 w-3" />
                      </button>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </div>

      <button
        type="button"
        onClick={onCreate}
        className="inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-white/[0.08] bg-white/[0.03] px-2.5 py-1.5 text-xs font-medium text-zinc-300 transition hover:border-indigo-400/35 hover:bg-indigo-500/10 hover:text-white"
      >
        <MessageSquarePlus className="h-3.5 w-3.5 text-indigo-400" />
        <span>新对话</span>
      </button>
    </div>
  );
}

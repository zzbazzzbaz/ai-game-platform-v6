import { useChat } from '@ai-sdk/react';
import { DefaultChatTransport, type UIMessage } from 'ai';
import { ArrowUp, Square } from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { conversationsApi } from '@/api/conversations';
import { MessageList } from './MessageList';

interface ChatPanelProps {
  conversationId: string;
  initialMessages: UIMessage[];
  initialPrompt?: string | null;
  onInitialPromptConsumed?: () => void;
  onTurnComplete: () => void;
}

async function fetchWithErrorDetail(input: RequestInfo | URL, init?: RequestInit): Promise<Response> {
  const response = await fetch(input, init);
  if (response.ok) return response;
  const data = (await response
    .clone()
    .json()
    .catch(() => null)) as { detail?: unknown } | null;
  const detail = typeof data?.detail === 'string' ? data.detail : `请求失败 (${response.status})`;
  throw new Error(detail);
}

export function ChatPanel({
  conversationId,
  initialMessages,
  initialPrompt,
  onInitialPromptConsumed,
  onTurnComplete,
}: ChatPanelProps) {
  const [input, setInput] = useState('');
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  useEffect(() => {
    if (initialPrompt) {
      setInput(initialPrompt);
      onInitialPromptConsumed?.();
      requestAnimationFrame(() => {
        textareaRef.current?.focus();
      });
    }
  }, [initialPrompt, onInitialPromptConsumed]);

  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${Math.min(el.scrollHeight, 152)}px`;
  }, [input]);

  const transport = useMemo(
    () =>
      new DefaultChatTransport({
        api: '/api/chat',
        credentials: 'same-origin',
        fetch: fetchWithErrorDetail,
      }),
    [],
  );

  const { messages, sendMessage, status, stop, error } = useChat({
    id: conversationId,
    messages: initialMessages,
    transport,
    experimental_throttle: 50,
    onFinish: () => {
      onTurnComplete();
    },
  });

  const isRunning = status === 'submitted' || status === 'streaming';

  const handleSendText = async (rawText: string) => {
    const text = rawText.trim();
    if (!text || isRunning) return;
    setInput('');
    await sendMessage({ text });
  };

  const handleStop = async () => {
    await conversationsApi.cancelRun(conversationId).catch(() => {});
    stop();
  };

  return (
    <div className="flex flex-1 flex-col overflow-hidden">
      <MessageList
        messages={messages}
        isStreaming={isRunning}
        onQuickPrompt={(prompt) => void handleSendText(prompt)}
      />

      {error && (
        <div className="mx-4 mb-2 rounded-xl border border-red-500/25 bg-red-500/10 px-3.5 py-2 text-xs text-red-300">
          {error.message}
        </div>
      )}

      <div className="border-t border-white/[0.06] bg-[#0e0e14]/90 p-3">
        <div className="rounded-2xl border border-white/[0.09] bg-black/50 p-2 transition focus-within:border-indigo-400/60 focus-within:shadow-[0_0_0_3px_rgba(99,102,241,0.12)]">
          <textarea
            ref={textareaRef}
            rows={2}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault();
                void handleSendText(input);
              }
            }}
            placeholder="描述你想制作或调整的游戏内容…"
            className="max-h-[152px] w-full resize-none bg-transparent px-2 py-1 text-sm leading-relaxed text-zinc-100 placeholder-zinc-500 focus:outline-none"
          />

          <div className="mt-1 flex items-center justify-between px-1">
            <span className="text-[11px] text-zinc-600">Enter 发送 · Shift+Enter 换行</span>

            {isRunning ? (
              <button
                type="button"
                onClick={() => void handleStop()}
                className="inline-flex h-8 items-center gap-1.5 rounded-xl bg-red-500/90 px-3 text-xs font-medium text-white transition hover:bg-red-500"
              >
                <Square className="h-3 w-3 fill-current" />
                <span>停止生成</span>
              </button>
            ) : (
              <button
                type="button"
                disabled={!input.trim()}
                onClick={() => void handleSendText(input)}
                className="inline-flex h-8 items-center gap-1 rounded-xl bg-gradient-to-r from-indigo-500 to-violet-500 px-3 text-xs font-medium text-white shadow-sm transition hover:from-indigo-400 hover:to-violet-400 disabled:cursor-not-allowed disabled:opacity-35"
              >
                <span>发送</span>
                <ArrowUp className="h-3.5 w-3.5" />
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

import { useChat } from '@ai-sdk/react';
import { DefaultChatTransport, type UIMessage } from 'ai';
import { Send, Square } from 'lucide-react';
import { useMemo, useState } from 'react';
import { conversationsApi } from '@/api/conversations';
import { MessageList } from './MessageList';

interface ChatPanelProps {
  conversationId: string;
  initialMessages: UIMessage[];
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

export function ChatPanel({ conversationId, initialMessages, onTurnComplete }: ChatPanelProps) {
  const [input, setInput] = useState('');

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
    experimental_throttle: 80,
    onFinish: () => {
      onTurnComplete();
    },
  });

  const isRunning = status === 'submitted' || status === 'streaming';

  const handleSend = async () => {
    const text = input.trim();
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
      <MessageList messages={messages} isStreaming={isRunning} />

      {error && (
        <div className="mx-4 mb-2 rounded-lg border border-red-900/50 bg-red-950/50 px-3 py-2 text-xs text-red-300">
          {error.message}
        </div>
      )}

      <div className="border-t border-zinc-800/80 bg-zinc-900/60 p-3">
        <div className="flex items-end gap-2 rounded-xl border border-zinc-800 bg-zinc-950 p-2 focus-within:border-indigo-500/70">
          <textarea
            rows={2}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault();
                void handleSend();
              }
            }}
            placeholder="描述你想制作或修改的游戏内容… (Enter 发送，Shift+Enter 换行)"
            className="max-h-36 flex-1 resize-none bg-transparent px-2 py-1 text-sm text-zinc-100 placeholder-zinc-500 focus:outline-none"
          />

          {isRunning ? (
            <button
              type="button"
              onClick={() => void handleStop()}
              className="inline-flex h-8 items-center gap-1 rounded-lg bg-red-600 px-3 text-xs font-medium text-white hover:bg-red-500"
            >
              <Square className="h-3.5 w-3.5 fill-current" />
              <span>停止</span>
            </button>
          ) : (
            <button
              type="button"
              disabled={!input.trim()}
              onClick={() => void handleSend()}
              className="inline-flex h-8 items-center gap-1 rounded-lg bg-indigo-600 px-3 text-xs font-medium text-white transition hover:bg-indigo-500 disabled:cursor-not-allowed disabled:opacity-40"
            >
              <Send className="h-3.5 w-3.5" />
              <span>发送</span>
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

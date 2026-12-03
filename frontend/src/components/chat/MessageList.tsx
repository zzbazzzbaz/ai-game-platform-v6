import type { UIMessage } from 'ai';
import { Bot, CheckCircle2, Loader2, Terminal, User as UserIcon } from 'lucide-react';
import { useEffect, useRef } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';

interface MessageListProps {
  messages: UIMessage[];
  isStreaming: boolean;
}

function renderToolPart(part: Record<string, unknown>, idx: number) {
  const rawType = String(part.type || '');
  const toolName =
    typeof part.toolName === 'string'
      ? part.toolName
      : rawType.startsWith('tool-')
        ? rawType.slice(5)
        : 'tool';
  const state = String(part.state || '');
  const done = state === 'output-available' || state === 'result';

  let summary = '';
  const input = part.input as Record<string, unknown> | undefined;
  if (input) {
    if (typeof input.path === 'string') summary = input.path;
    else if (typeof input.command === 'string') summary = input.command.slice(0, 60);
    else if (typeof input.pattern === 'string') summary = input.pattern;
  }

  return (
    <div
      key={idx}
      className="my-1.5 flex items-center gap-2 rounded-lg border border-zinc-800/80 bg-zinc-950/80 px-2.5 py-1.5 text-xs text-zinc-400"
    >
      {done ? (
        <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-400" />
      ) : (
        <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-indigo-400" />
      )}
      <Terminal className="h-3 w-3 shrink-0 text-zinc-500" />
      <span className="font-mono text-zinc-300">{toolName}</span>
      {summary && <span className="truncate font-mono text-zinc-500">{summary}</span>}
    </div>
  );
}

export function MessageList({ messages, isStreaming }: MessageListProps) {
  const bottomRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, isStreaming]);

  if (messages.length === 0) {
    return (
      <div className="flex flex-1 flex-col items-center justify-center p-6 text-center text-zinc-500">
        <Bot className="mb-3 h-10 w-10 text-indigo-400/70" />
        <p className="text-sm font-medium text-zinc-300">开始创作你的网页游戏</p>
        <p className="mt-1 max-w-xs text-xs text-zinc-500">
          直接描述玩法（如“做一个赛博朋克风格的太空射击游戏，带全球积分排行榜”），AI 将自动编码、配数据库并实时同步到右侧预览。
        </p>
      </div>
    );
  }

  return (
    <div className="flex-1 space-y-4 overflow-y-auto p-4">
      {messages.map((msg) => {
        const isUser = msg.role === 'user';
        return (
          <div
            key={msg.id}
            className={`flex gap-2.5 ${isUser ? 'flex-row-reverse' : 'flex-row'}`}
          >
            <div
              className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-lg ${
                isUser ? 'bg-indigo-600 text-white' : 'bg-zinc-800 text-indigo-300'
              }`}
            >
              {isUser ? <UserIcon className="h-4 w-4" /> : <Bot className="h-4 w-4" />}
            </div>

            <div
              className={`max-w-[85%] rounded-xl px-3.5 py-2.5 text-sm leading-relaxed ${
                isUser
                  ? 'bg-indigo-600 text-white'
                  : 'border border-zinc-800/80 bg-zinc-900 text-zinc-200'
              }`}
            >
              {msg.parts.map((part, idx) => {
                if (part.type === 'text') {
                  if (!part.text) return null;
                  return isUser ? (
                    <p key={idx} className="whitespace-pre-wrap">
                      {part.text}
                    </p>
                  ) : (
                    <div
                      key={idx}
                      className="prose prose-invert prose-sm max-w-none prose-p:my-1.5 prose-pre:bg-zinc-950 prose-code:text-indigo-300"
                    >
                      <ReactMarkdown remarkPlugins={[remarkGfm]}>{part.text}</ReactMarkdown>
                    </div>
                  );
                }
                if (part.type.startsWith('tool-') || part.type === 'dynamic-tool') {
                  return renderToolPart(part as unknown as Record<string, unknown>, idx);
                }
                return null;
              })}
            </div>
          </div>
        );
      })}
      <div ref={bottomRef} />
    </div>
  );
}

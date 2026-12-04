import type { UIMessage } from 'ai';
import {
  ArrowDown,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Loader2,
  Sparkles,
  User as UserIcon,
  Wand2,
} from 'lucide-react';
import { memo, useCallback, useEffect, useRef, useState } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';

interface MessageListProps {
  messages: UIMessage[];
  isStreaming: boolean;
  onQuickPrompt?: (prompt: string) => void;
}

interface ToolStepInfo {
  label: string;
  detail: string;
  done: boolean;
}

type RenderSegment =
  | { kind: 'text'; text: string; key: string }
  | { kind: 'tools'; steps: ToolStepInfo[]; key: string };

const QUICK_PROMPTS = [
  {
    title: '霓虹太空射击',
    desc: '炫酷弹幕、武器升级与全球高分榜',
    prompt: '做一个赛博霓虹风格的太空弹幕射击游戏，支持多种武器升级、Boss 战和全球高分排行榜。',
  },
  {
    title: '花园防线塔防',
    desc: '收集阳光、种植植物抵御多波进攻',
    prompt: '做一个卡通风格的草坪塔防游戏，可以收集阳光种植不同功能的植物抵御多波敌人进攻。',
  },
  {
    title: '双人联机五子棋',
    desc: '创建房间、实时对战与胜率统计',
    prompt: '做一个精致木质棋盘风格的双人在线联机五子棋，支持创建房间、观战、悔棋与胜率统计。',
  },
];

function extractFileName(path: string): string {
  const clean = path.replace(/^\/+/, '');
  const parts = clean.split('/');
  return parts.length > 2 ? parts.slice(-2).join('/') : clean;
}

function parseToolStep(part: Record<string, unknown>): ToolStepInfo {
  const rawType = String(part.type || '');
  const toolName =
    typeof part.toolName === 'string'
      ? part.toolName
      : rawType.startsWith('tool-')
        ? rawType.slice(5)
        : 'tool';
  const state = String(part.state || '');
  const done = state === 'output-available' || state === 'result';
  const input = (part.input ?? {}) as Record<string, unknown>;
  const nameLower = toolName.toLowerCase();

  let label = '执行创作步骤';
  let detail = '';

  if (typeof input.path === 'string') {
    detail = extractFileName(input.path);
  } else if (typeof input.file_path === 'string') {
    detail = extractFileName(input.file_path);
  } else if (typeof input.pattern === 'string') {
    detail = input.pattern;
  }

  if (nameLower.includes('write') || nameLower.includes('edit') || nameLower.includes('create') || nameLower.includes('patch')) {
    label = '编写游戏代码';
  } else if (nameLower.includes('read')) {
    label = '查看项目文件';
  } else if (nameLower.includes('list') || nameLower.includes('glob') || nameLower.includes('search') || nameLower.includes('grep')) {
    label = '浏览项目结构';
  } else if (nameLower.includes('database') || nameLower.includes('db') || nameLower.includes('sql')) {
    label = '配置云端数据';
  } else if (nameLower.includes('deploy')) {
    label = '准备发布游戏';
  } else if (nameLower.includes('command') || nameLower.includes('bash') || nameLower.includes('shell') || nameLower.includes('exec')) {
    const cmd = typeof input.command === 'string' ? input.command : '';
    if (/npm\s+run\s+build|vite\s+build|tsc/i.test(cmd)) {
      label = '构建并校验游戏';
    } else if (/npm\s+install|pnpm\s+add|yarn\s+add/i.test(cmd)) {
      label = '安装游戏依赖';
    } else if (/restart|start|dev|server/i.test(cmd)) {
      label = '启动预览服务';
    } else {
      label = '运行环境检查';
    }
    detail = '';
  }

  return { label, detail, done };
}

function groupMessageParts(parts: UIMessage['parts']): RenderSegment[] {
  const segments: RenderSegment[] = [];
  for (let i = 0; i < parts.length; i += 1) {
    const part = parts[i];
    if (part.type === 'text') {
      if (!part.text) continue;
      const last = segments[segments.length - 1];
      if (last && last.kind === 'text') {
        last.text += part.text;
      } else {
        segments.push({ kind: 'text', text: part.text, key: `text-${i}` });
      }
    } else if (part.type.startsWith('tool-') || part.type === 'dynamic-tool') {
      const step = parseToolStep(part as unknown as Record<string, unknown>);
      const last = segments[segments.length - 1];
      if (last && last.kind === 'tools') {
        last.steps.push(step);
      } else {
        segments.push({ kind: 'tools', steps: [step], key: `tools-${i}` });
      }
    }
  }
  return segments;
}

function ToolProgressCard({ steps }: { steps: ToolStepInfo[] }) {
  const [expanded, setExpanded] = useState(false);
  const doneCount = steps.filter((s) => s.done).length;
  const activeStep = [...steps].reverse().find((s) => !s.done);
  const allDone = !activeStep;

  return (
    <div className="my-2 overflow-hidden rounded-xl border border-white/[0.07] bg-black/35">
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-xs transition hover:bg-white/[0.03]"
      >
        <div className="flex min-w-0 items-center gap-2">
          {allDone ? (
            <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-400" />
          ) : (
            <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-indigo-400" />
          )}
          <span className="truncate font-medium text-zinc-200">
            {allDone
              ? `已完成 ${steps.length} 项创作步骤`
              : `正在${activeStep.label}${activeStep.detail ? ` · ${activeStep.detail}` : '…'}`}
          </span>
          {!allDone && (
            <span className="shrink-0 rounded-full bg-indigo-500/15 px-1.5 py-0.5 text-[10px] font-medium text-indigo-300">
              {doneCount}/{steps.length}
            </span>
          )}
        </div>

        <span className="inline-flex shrink-0 items-center gap-0.5 text-[11px] text-zinc-500">
          <span>{expanded ? '收起' : '详情'}</span>
          {expanded ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
        </span>
      </button>

      {expanded && (
        <div className="space-y-1 border-t border-white/[0.06] bg-black/25 px-3 py-2">
          {steps.map((step, i) => (
            <div key={i} className="flex items-center gap-2 text-[11px] text-zinc-400">
              {step.done ? (
                <CheckCircle2 className="h-3 w-3 shrink-0 text-emerald-400/80" />
              ) : (
                <Loader2 className="h-3 w-3 shrink-0 animate-spin text-indigo-400" />
              )}
              <span className="shrink-0 text-zinc-300">{step.label}</span>
              {step.detail && (
                <span className="truncate font-mono text-[10px] text-zinc-500">{step.detail}</span>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

interface MessageBubbleProps {
  message: UIMessage;
  isLiveStreaming: boolean;
}

const MessageBubble = memo(function MessageBubble({ message, isLiveStreaming }: MessageBubbleProps) {
  const isUser = message.role === 'user';
  const segments = groupMessageParts(message.parts);

  if (segments.length === 0) return null;

  const lastTextIndex = segments.reduce(
    (acc, seg, idx) => (seg.kind === 'text' ? idx : acc),
    -1,
  );

  if (isUser) {
    return (
      <div className="flex flex-row-reverse items-start gap-2.5">
        <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-indigo-400/30 bg-indigo-500/20 text-indigo-200">
          <UserIcon className="h-3.5 w-3.5" />
        </div>
        <div className="max-w-[82%] rounded-2xl rounded-tr-md bg-gradient-to-br from-indigo-500 to-violet-600 px-3.5 py-2.5 text-sm leading-relaxed text-white shadow-[0_8px_24px_-12px_rgba(99,102,241,0.65)]">
          {segments.map((seg) =>
            seg.kind === 'text' ? (
              <p key={seg.key} className="whitespace-pre-wrap break-words">
                {seg.text}
              </p>
            ) : null,
          )}
        </div>
      </div>
    );
  }

  return (
    <div className="flex items-start gap-2.5">
      <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-white/[0.08] bg-white/[0.05] text-indigo-300">
        <Sparkles className="h-3.5 w-3.5" />
      </div>
      <div className="min-w-0 flex-1 rounded-2xl rounded-tl-md border border-white/[0.07] bg-[#14141c]/90 px-3.5 py-2.5">
        {segments.map((seg, idx) => {
          if (seg.kind === 'tools') {
            return <ToolProgressCard key={seg.key} steps={seg.steps} />;
          }
          const showCaret = isLiveStreaming && idx === lastTextIndex;
          return (
            <div key={seg.key} className="chat-markdown">
              <ReactMarkdown remarkPlugins={[remarkGfm]}>{seg.text}</ReactMarkdown>
              {showCaret && <span className="streaming-caret" aria-hidden="true" />}
            </div>
          );
        })}
      </div>
    </div>
  );
});

export function MessageList({ messages, isStreaming, onQuickPrompt }: MessageListProps) {
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const stickToBottomRef = useRef(true);
  const [showJumpToBottom, setShowJumpToBottom] = useState(false);

  const handleScroll = useCallback(() => {
    const el = scrollRef.current;
    if (!el) return;
    const distanceToBottom = el.scrollHeight - el.scrollTop - el.clientHeight;
    const isNearBottom = distanceToBottom <= 80;
    stickToBottomRef.current = isNearBottom;
    setShowJumpToBottom(!isNearBottom);
  }, []);

  const scrollToBottom = useCallback((smooth = false) => {
    const el = scrollRef.current;
    if (!el) return;
    stickToBottomRef.current = true;
    setShowJumpToBottom(false);
    if (smooth) {
      el.scrollTo({ top: el.scrollHeight, behavior: 'smooth' });
    } else {
      el.scrollTop = el.scrollHeight;
    }
  }, []);

  useEffect(() => {
    if (!stickToBottomRef.current) return;
    const el = scrollRef.current;
    if (!el) return;
    // 流式阶段直接同步贴底，彻底消除 smooth 动画反复打断带来的抖动
    el.scrollTop = el.scrollHeight;
  }, [messages, isStreaming]);

  if (messages.length === 0) {
    return (
      <div className="flex flex-1 flex-col items-center justify-center overflow-y-auto px-5 py-8 text-center">
        <div className="mb-4 flex h-12 w-12 items-center justify-center rounded-2xl border border-indigo-400/25 bg-gradient-to-br from-indigo-500/20 to-violet-500/15 text-indigo-300 shadow-[0_0_32px_-8px_rgba(99,102,241,0.5)]">
          <Wand2 className="h-5.5 w-5.5" />
        </div>
        <p className="text-sm font-semibold text-zinc-100">描述你的游戏想法</p>
        <p className="mt-1.5 max-w-[280px] text-xs leading-relaxed text-zinc-400">
          告诉我玩法、画风或想要的关卡与排行榜，右侧将实时呈现可试玩的游戏画面。
        </p>

        {onQuickPrompt && (
          <div className="mt-6 w-full max-w-[340px] space-y-2 text-left">
            <div className="text-[11px] font-medium text-zinc-500">试试这样开场</div>
            {QUICK_PROMPTS.map((item) => (
              <button
                key={item.title}
                type="button"
                onClick={() => onQuickPrompt(item.prompt)}
                className="group flex w-full flex-col rounded-xl border border-white/[0.07] bg-white/[0.025] px-3.5 py-2.5 text-left transition hover:border-indigo-400/35 hover:bg-indigo-500/[0.08]"
              >
                <span className="text-xs font-medium text-zinc-200 group-hover:text-white">
                  {item.title}
                </span>
                <span className="mt-0.5 text-[11px] text-zinc-500 group-hover:text-zinc-400">
                  {item.desc}
                </span>
              </button>
            ))}
          </div>
        )}
      </div>
    );
  }

  const lastMsg = messages[messages.length - 1];
  const waitingFirstToken =
    isStreaming &&
    (!lastMsg ||
      lastMsg.role === 'user' ||
      groupMessageParts(lastMsg.parts).length === 0);

  return (
    <div className="relative flex flex-1 flex-col overflow-hidden">
      <div
        ref={scrollRef}
        onScroll={handleScroll}
        className="flex-1 space-y-4 overflow-y-auto px-4 py-4"
      >
        {messages.map((msg, idx) => {
          const isLast = idx === messages.length - 1;
          return (
            <MessageBubble
              key={msg.id}
              message={msg}
              isLiveStreaming={isStreaming && isLast && msg.role === 'assistant'}
            />
          );
        })}

        {waitingFirstToken && (
          <div className="flex items-start gap-2.5">
            <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-white/[0.08] bg-white/[0.05] text-indigo-300">
              <Sparkles className="h-3.5 w-3.5 animate-pulse" />
            </div>
            <div className="inline-flex items-center gap-2 rounded-2xl rounded-tl-md border border-white/[0.07] bg-[#14141c]/90 px-3.5 py-2.5 text-xs text-zinc-400">
              <Loader2 className="h-3.5 w-3.5 animate-spin text-indigo-400" />
              <span>AI 正在构思游戏方案…</span>
            </div>
          </div>
        )}
      </div>

      {showJumpToBottom && (
        <button
          type="button"
          onClick={() => scrollToBottom(true)}
          className="absolute right-4 bottom-3 inline-flex items-center gap-1 rounded-full border border-white/[0.12] bg-[#16161f]/95 px-3 py-1.5 text-xs font-medium text-zinc-200 shadow-lg backdrop-blur-md transition hover:border-indigo-400/50 hover:text-white"
        >
          <ArrowDown className="h-3.5 w-3.5 text-indigo-400" />
          <span>回到底部</span>
        </button>
      )}
    </div>
  );
}

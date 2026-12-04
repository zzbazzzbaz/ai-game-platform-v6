import {
  AlertTriangle,
  ExternalLink,
  Loader2,
  Maximize2,
  Minimize2,
  Monitor,
  Play,
  RefreshCw,
  Smartphone,
  Sparkles,
} from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import type { SandboxUiStatus } from '@/hooks/useSandboxHeartbeat';

interface PreviewPanelProps {
  status: SandboxUiStatus;
  previewUrl: string | null;
  reloadNonce: number;
  error: string | null;
  isResizing?: boolean;
  onWake: () => void;
  onReload: () => void;
}

type ViewportMode = 'desktop' | 'mobile';

export function PreviewPanel({
  status,
  previewUrl,
  reloadNonce,
  error,
  isResizing = false,
  onWake,
  onReload,
}: PreviewPanelProps) {
  const [viewport, setViewport] = useState<ViewportMode>('desktop');
  const [isFullscreen, setIsFullscreen] = useState(false);
  const stageRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const onFullscreenChange = () => {
      setIsFullscreen(Boolean(document.fullscreenElement));
    };
    document.addEventListener('fullscreenchange', onFullscreenChange);
    return () => document.removeEventListener('fullscreenchange', onFullscreenChange);
  }, []);

  const toggleFullscreen = async () => {
    if (!stageRef.current) return;
    if (document.fullscreenElement) {
      await document.exitFullscreen().catch(() => {});
    } else {
      await stageRef.current.requestFullscreen().catch(() => {});
    }
  };

  return (
    <div ref={stageRef} className="relative flex min-w-0 flex-1 flex-col bg-[#08080c]">
      {/* 预览控制栏 */}
      <div className="flex h-11 shrink-0 items-center justify-between gap-2 border-b border-white/[0.06] bg-[#101017]/80 px-3.5 text-xs">
        <div className="flex min-w-0 items-center gap-2">
          <span
            className={`h-2 w-2 shrink-0 rounded-full ${
              status === 'running'
                ? 'bg-emerald-400 shadow-[0_0_10px_rgba(52,211,153,0.75)]'
                : status === 'waking'
                  ? 'animate-pulse bg-amber-400'
                  : status === 'sleeping'
                    ? 'bg-zinc-500'
                    : 'bg-red-500'
            }`}
          />
          <span className="truncate font-medium text-zinc-300">
            {status === 'running'
              ? '实时预览'
              : status === 'waking'
                ? '正在准备游戏画面…'
                : status === 'sleeping'
                  ? '预览已休眠'
                  : '预览暂时不可用'}
          </span>
        </div>

        <div className="flex items-center gap-1.5">
          {status === 'running' && previewUrl && (
            <>
              <div className="mr-1 flex items-center rounded-lg border border-white/[0.07] bg-black/35 p-0.5">
                <button
                  type="button"
                  title="桌面视口"
                  onClick={() => setViewport('desktop')}
                  className={`rounded-md p-1 transition ${
                    viewport === 'desktop'
                      ? 'bg-white/[0.1] text-white'
                      : 'text-zinc-500 hover:text-zinc-300'
                  }`}
                >
                  <Monitor className="h-3.5 w-3.5" />
                </button>
                <button
                  type="button"
                  title="手机视口"
                  onClick={() => setViewport('mobile')}
                  className={`rounded-md p-1 transition ${
                    viewport === 'mobile'
                      ? 'bg-white/[0.1] text-white'
                      : 'text-zinc-500 hover:text-zinc-300'
                  }`}
                >
                  <Smartphone className="h-3.5 w-3.5" />
                </button>
              </div>

              <button
                type="button"
                onClick={onReload}
                title="重新加载画面"
                className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-zinc-400 transition hover:bg-white/[0.06] hover:text-zinc-100"
              >
                <RefreshCw className="h-3.5 w-3.5" />
                <span className="hidden sm:inline">刷新</span>
              </button>

              <button
                type="button"
                onClick={() => void toggleFullscreen()}
                title={isFullscreen ? '退出全屏' : '全屏试玩'}
                className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-zinc-400 transition hover:bg-white/[0.06] hover:text-zinc-100"
              >
                {isFullscreen ? (
                  <Minimize2 className="h-3.5 w-3.5" />
                ) : (
                  <Maximize2 className="h-3.5 w-3.5" />
                )}
                <span className="hidden sm:inline">{isFullscreen ? '退出' : '全屏'}</span>
              </button>

              <a
                href={previewUrl}
                target="_blank"
                rel="noreferrer"
                title="在新标签页打开"
                className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-zinc-400 transition hover:bg-white/[0.06] hover:text-zinc-100"
              >
                <ExternalLink className="h-3.5 w-3.5" />
                <span className="hidden md:inline">新窗口</span>
              </a>
            </>
          )}
        </div>
      </div>

      {/* 游戏画布舞台 */}
      <div className="relative flex flex-1 items-center justify-center overflow-hidden bg-[#060609]">
        {status === 'running' && previewUrl ? (
          viewport === 'desktop' ? (
            <iframe
              key={`${previewUrl}-${reloadNonce}`}
              src={previewUrl}
              title="游戏实时预览"
              className="h-full w-full border-0 bg-black"
              allow="autoplay; fullscreen; gamepad"
            />
          ) : (
            <div className="flex h-full w-full items-center justify-center bg-[radial-gradient(circle_at_center,rgba(99,102,241,0.08),transparent_65%)] p-6">
              <div className="relative h-full max-h-[820px] w-[390px] max-w-full overflow-hidden rounded-[34px] border-[6px] border-zinc-800 bg-black shadow-[0_24px_80px_-20px_rgba(0,0,0,0.9)]">
                <iframe
                  key={`${previewUrl}-${reloadNonce}`}
                  src={previewUrl}
                  title="移动端预览"
                  className="h-full w-full border-0 bg-black"
                  allow="autoplay; fullscreen; gamepad"
                />
              </div>
            </div>
          )
        ) : status === 'waking' ? (
          <div className="flex flex-col items-center justify-center gap-4 px-6 text-center">
            <div className="relative flex h-14 w-14 items-center justify-center rounded-2xl border border-indigo-400/25 bg-indigo-500/10 text-indigo-300 shadow-[0_0_40px_-8px_rgba(99,102,241,0.5)]">
              <Loader2 className="h-6 w-6 animate-spin" />
            </div>
            <div>
              <p className="text-sm font-medium text-zinc-200">正在启动游戏预览环境</p>
              <p className="mt-1 text-xs text-zinc-500">正在恢复项目进度并准备实时试玩画面…</p>
            </div>
          </div>
        ) : status === 'sleeping' ? (
          <div className="flex max-w-sm flex-col items-center justify-center rounded-2xl border border-white/[0.08] bg-[#111118]/90 p-7 text-center shadow-2xl">
            <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-2xl border border-white/[0.08] bg-white/[0.04] text-indigo-300">
              <Sparkles className="h-5 w-5" />
            </div>
            <p className="text-sm font-semibold text-zinc-100">预览已自动休眠</p>
            <p className="mt-1.5 text-xs leading-relaxed text-zinc-400">
              长时间未操作时，系统已自动保存你的最新进度并暂停预览环境以节省资源。
            </p>
            <button
              type="button"
              onClick={onWake}
              className="mt-5 inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-indigo-500 to-violet-500 px-5 py-2.5 text-xs font-medium text-white shadow-[0_8px_24px_-6px_rgba(99,102,241,0.55)] transition hover:from-indigo-400 hover:to-violet-400"
            >
              <Play className="h-3.5 w-3.5 fill-current" />
              <span>继续试玩</span>
            </button>
          </div>
        ) : (
          <div className="flex max-w-sm flex-col items-center justify-center rounded-2xl border border-red-500/20 bg-[#141016]/90 p-7 text-center">
            <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-2xl bg-red-500/15 text-red-400">
              <AlertTriangle className="h-5.5 w-5.5" />
            </div>
            <p className="text-sm font-semibold text-zinc-100">预览启动遇到一点问题</p>
            <p className="mt-1.5 text-xs leading-relaxed text-red-300/90">
              {error || '预览环境暂时不可用，请稍后重试'}
            </p>
            <button
              type="button"
              onClick={onWake}
              className="mt-5 rounded-xl border border-white/[0.1] bg-white/[0.06] px-4 py-2 text-xs font-medium text-zinc-100 transition hover:bg-white/[0.12]"
            >
              重新启动预览
            </button>
          </div>
        )}

        {/* 拖拽分栏时屏蔽 iframe 吞鼠标事件 */}
        {isResizing && <div className="absolute inset-0 z-20 cursor-col-resize bg-transparent" />}
      </div>
    </div>
  );
}

import { ExternalLink, Loader2, Play, RefreshCw, AlertTriangle } from 'lucide-react';
import type { SandboxUiStatus } from '@/hooks/useSandboxHeartbeat';

interface PreviewPanelProps {
  status: SandboxUiStatus;
  previewUrl: string | null;
  reloadNonce: number;
  error: string | null;
  onWake: () => void;
  onReload: () => void;
}

export function PreviewPanel({
  status,
  previewUrl,
  reloadNonce,
  error,
  onWake,
  onReload,
}: PreviewPanelProps) {
  return (
    <div className="relative flex flex-1 flex-col bg-zinc-950">
      {/* 预览副栏：状态灯 + 手动刷新 + 新标签页打开 */}
      <div className="flex h-10 items-center justify-between border-b border-zinc-800/80 bg-zinc-900/50 px-3 text-xs">
        <div className="flex items-center gap-2">
          <span
            className={`h-2 w-2 rounded-full ${
              status === 'running'
                ? 'bg-emerald-400 shadow-[0_0_8px_#34d399]'
                : status === 'waking'
                  ? 'animate-pulse bg-amber-400'
                  : status === 'sleeping'
                    ? 'bg-zinc-500'
                    : 'bg-red-500'
            }`}
          />
          <span className="text-zinc-400">
            {status === 'running'
              ? 'Lite 沙盒运行中（5 分钟自动续签 · SSE 热同步）'
              : status === 'waking'
                ? '正在启动北京区沙盒并同步工作区…'
                : status === 'sleeping'
                  ? '沙盒已休眠并备份至阿里云 OSS'
                  : '沙盒连接异常'}
          </span>
        </div>

        <div className="flex items-center gap-1.5">
          {status === 'running' && previewUrl && (
            <>
              <button
                type="button"
                onClick={onReload}
                title="刷新预览画面"
                className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-zinc-400 hover:bg-zinc-800 hover:text-zinc-200"
              >
                <RefreshCw className="h-3.5 w-3.5" />
                <span>刷新</span>
              </button>
              <a
                href={previewUrl}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-zinc-400 hover:bg-zinc-800 hover:text-zinc-200"
              >
                <ExternalLink className="h-3.5 w-3.5" />
                <span>独立窗口</span>
              </a>
            </>
          )}
        </div>
      </div>

      {/* 预览主体 */}
      <div className="relative flex-1 bg-black">
        {status === 'running' && previewUrl ? (
          <iframe
            key={`${previewUrl}-${reloadNonce}`}
            src={previewUrl}
            title="Game Preview"
            className="h-full w-full border-0"
            allow="autoplay; fullscreen; gamepad"
          />
        ) : status === 'waking' ? (
          <div className="flex h-full flex-col items-center justify-center gap-3 text-zinc-400">
            <Loader2 className="h-8 w-8 animate-spin text-indigo-400" />
            <p className="text-sm">正在从阿里云北京 OSS 恢复工作区并编译游戏…</p>
          </div>
        ) : status === 'sleeping' ? (
          <div className="flex h-full flex-col items-center justify-center gap-4 text-center">
            <p className="max-w-sm text-sm text-zinc-400">
              沙盒空闲满 5 分钟，工作区已自动安全备份至阿里云 OSS 并释放实例。
            </p>
            <button
              type="button"
              onClick={onWake}
              className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500"
            >
              <Play className="h-4 w-4" />
              <span>一键唤醒沙盒预览</span>
            </button>
          </div>
        ) : (
          <div className="flex h-full flex-col items-center justify-center gap-3 px-6 text-center">
            <AlertTriangle className="h-8 w-8 text-red-400" />
            <p className="text-sm text-red-300">{error || '沙盒暂时不可用'}</p>
            <button
              type="button"
              onClick={onWake}
              className="rounded-lg border border-zinc-700 bg-zinc-800 px-4 py-1.5 text-xs text-zinc-200 hover:bg-zinc-700"
            >
              重试唤醒
            </button>
          </div>
        )}
      </div>
    </div>
  );
}

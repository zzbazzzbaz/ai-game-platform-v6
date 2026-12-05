import {
  Check,
  CheckCircle2,
  Copy,
  ExternalLink,
  Globe,
  History,
  Loader2,
  Rocket,
  X,
  XCircle,
} from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import type { Deployment } from '@/types';

interface DeployDrawerProps {
  publicUrl: string | null;
  deployments: Deployment[];
  isDeploying: boolean;
  submitting: boolean;
  activatingId: string | null;
  error: string | null;
  onTrigger: () => void;
  onActivate: (deploymentId: string) => void;
}

export function DeployDrawer({
  publicUrl,
  deployments,
  isDeploying,
  submitting,
  activatingId,
  error,
  onTrigger,
  onActivate,
}: DeployDrawerProps) {
  const [open, setOpen] = useState(false);
  const [copied, setCopied] = useState(false);
  const containerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    window.addEventListener('mousedown', onPointerDown);
    return () => window.removeEventListener('mousedown', onPointerDown);
  }, [open]);

  const handleCopyUrl = async () => {
    if (!publicUrl) return;
    await navigator.clipboard.writeText(publicUrl);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  };

  const busy = isDeploying || submitting;

  return (
    <div ref={containerRef} className="relative flex items-center gap-2">
      {publicUrl && (
        <a
          href={publicUrl}
          target="_blank"
          rel="noreferrer"
          className="inline-flex items-center gap-1.5 rounded-xl border border-emerald-400/25 bg-emerald-500/10 px-3 py-1.5 text-xs font-medium text-emerald-300 transition hover:border-emerald-400/45 hover:bg-emerald-500/20"
        >
          <Globe className="h-3.5 w-3.5" />
          <span className="hidden sm:inline">线上试玩</span>
          <ExternalLink className="h-3 w-3 opacity-75" />
        </a>
      )}

      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-indigo-500 to-violet-500 px-3.5 py-1.5 text-xs font-medium text-white shadow-[0_6px_20px_-6px_rgba(99,102,241,0.6)] transition hover:from-indigo-400 hover:to-violet-400"
      >
        {busy ? (
          <>
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
            <span>发布中 v{deployments[0]?.seq ?? ''}…</span>
          </>
        ) : (
          <>
            <Rocket className="h-3.5 w-3.5" />
            <span>发布游戏</span>
          </>
        )}
      </button>

      {open && (
        <div className="absolute top-11 right-0 z-40 w-[360px] max-w-[calc(100vw-2rem)] rounded-2xl border border-white/[0.1] bg-[#13131c]/95 p-4 shadow-[0_24px_80px_-20px_rgba(0,0,0,0.9)] backdrop-blur-xl">
          <div className="mb-3 flex items-center justify-between">
            <div className="flex items-center gap-2 text-sm font-semibold text-white">
              <Rocket className="h-4 w-4 text-indigo-400" />
              <span>发布与分享</span>
            </div>
            <button
              type="button"
              onClick={() => setOpen(false)}
              className="rounded-lg p-1 text-zinc-400 hover:bg-white/[0.06] hover:text-zinc-200"
            >
              <X className="h-4 w-4" />
            </button>
          </div>

          <p className="mb-3.5 text-xs leading-relaxed text-zinc-400">
            将当前作品发布为公开网页链接，任何人都可以在浏览器中直接打开游玩。
          </p>

          {publicUrl && (
            <div className="mb-3.5 rounded-xl border border-emerald-400/20 bg-emerald-500/[0.07] p-2.5">
              <div className="mb-1.5 flex items-center justify-between text-[11px] font-medium text-emerald-300">
                <span>当前线上访问地址</span>
                <a
                  href={publicUrl}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 hover:underline"
                >
                  <span>打开</span>
                  <ExternalLink className="h-3 w-3" />
                </a>
              </div>
              <div className="flex items-center gap-1.5">
                <span className="flex-1 truncate rounded-lg bg-black/40 px-2 py-1 font-mono text-[11px] text-zinc-300">
                  {publicUrl}
                </span>
                <button
                  type="button"
                  onClick={() => void handleCopyUrl()}
                  className="inline-flex shrink-0 items-center gap-1 rounded-lg bg-white/[0.08] px-2.5 py-1 text-[11px] font-medium text-zinc-100 transition hover:bg-white/[0.14]"
                >
                  {copied ? (
                    <>
                      <Check className="h-3 w-3 text-emerald-400" />
                      <span>已复制</span>
                    </>
                  ) : (
                    <>
                      <Copy className="h-3 w-3" />
                      <span>复制</span>
                    </>
                  )}
                </button>
              </div>
            </div>
          )}

          <button
            type="button"
            disabled={busy}
            onClick={onTrigger}
            className="mb-3.5 flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-indigo-500 to-violet-500 py-2.5 text-xs font-medium text-white shadow-sm transition hover:from-indigo-400 hover:to-violet-400 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {busy ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" />
                <span>正在打包并发布游戏，请稍候…</span>
              </>
            ) : (
              <>
                <Rocket className="h-4 w-4" />
                <span>{publicUrl ? '发布更新版本' : '立即发布游戏'}</span>
              </>
            )}
          </button>

          {error && (
            <div className="mb-3 rounded-xl border border-red-500/25 bg-red-500/10 p-2.5 text-xs text-red-300">
              {error}
            </div>
          )}

          <div>
            <div className="mb-2 flex items-center gap-1.5 text-[11px] font-medium text-zinc-500">
              <History className="h-3 w-3" />
              <span>发布记录</span>
            </div>

            <div className="max-h-56 space-y-2 overflow-y-auto">
              {deployments.length === 0 ? (
                <div className="rounded-xl border border-dashed border-white/[0.07] py-6 text-center text-xs text-zinc-500">
                  还没有发布过版本
                </div>
              ) : (
                deployments.map((dep) => (
                  <div
                    key={dep.id}
                    className="rounded-xl border border-white/[0.07] bg-black/35 p-2.5 text-xs"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-1.5">
                        <span className="font-medium text-zinc-200">版本 v{dep.seq}</span>
                        {dep.is_active && (
                          <span className="rounded-md border border-emerald-400/25 bg-emerald-500/15 px-1.5 py-0.5 text-[10px] font-medium text-emerald-300">
                            当前线上
                          </span>
                        )}
                      </div>
                      {dep.status === 'deployed' ? (
                        <span className="inline-flex items-center gap-1 text-emerald-400">
                          <CheckCircle2 className="h-3.5 w-3.5" /> 已上线
                        </span>
                      ) : dep.status === 'deploying' ? (
                        <span className="inline-flex items-center gap-1 text-amber-400">
                          <Loader2 className="h-3.5 w-3.5 animate-spin" /> 发布中
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 text-red-400">
                          <XCircle className="h-3.5 w-3.5" /> 发布失败
                        </span>
                      )}
                    </div>
                    <div className="mt-1 flex items-center justify-between gap-2 text-[11px] text-zinc-500">
                      <span>{new Date(dep.created_at).toLocaleString('zh-CN')}</span>
                      {dep.status === 'deployed' && !dep.is_active && (
                        <button
                          type="button"
                          disabled={busy || Boolean(activatingId)}
                          onClick={() => onActivate(dep.id)}
                          className="inline-flex items-center gap-1 rounded-md border border-indigo-400/25 bg-indigo-500/10 px-2 py-0.5 text-[10px] font-medium text-indigo-300 transition hover:bg-indigo-500/20 disabled:cursor-not-allowed disabled:opacity-50"
                        >
                          {activatingId === dep.id && <Loader2 className="h-2.5 w-2.5 animate-spin" />}
                          <span>设为当前版本</span>
                        </button>
                      )}
                    </div>
                    {dep.error_message && (
                      <div className="mt-1.5 rounded-lg bg-red-500/10 p-2 text-[11px] text-red-300">
                        {dep.error_message}
                      </div>
                    )}
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

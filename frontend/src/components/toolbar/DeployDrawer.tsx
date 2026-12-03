import { CheckCircle2, CloudUpload, ExternalLink, History, Loader2, X, XCircle } from 'lucide-react';
import { useState } from 'react';
import type { Deployment } from '@/types';

interface DeployDrawerProps {
  publicUrl: string | null;
  deployments: Deployment[];
  isDeploying: boolean;
  submitting: boolean;
  error: string | null;
  onTrigger: () => void;
}

export function DeployDrawer({
  publicUrl,
  deployments,
  isDeploying,
  submitting,
  error,
  onTrigger,
}: DeployDrawerProps) {
  const [open, setOpen] = useState(false);

  return (
    <div className="relative flex items-center gap-2">
      {publicUrl && (
        <a
          href={publicUrl}
          target="_blank"
          rel="noreferrer"
          className="inline-flex items-center gap-1 rounded-lg border border-indigo-500/30 bg-indigo-500/10 px-2.5 py-1.5 text-xs font-medium text-indigo-300 transition hover:bg-indigo-500/20"
        >
          <ExternalLink className="h-3.5 w-3.5" />
          <span>线上版</span>
        </a>
      )}

      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-indigo-500"
      >
        {isDeploying || submitting ? (
          <>
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
            <span>部署中 v{deployments[0]?.seq ?? ''}…</span>
          </>
        ) : (
          <>
            <CloudUpload className="h-3.5 w-3.5" />
            <span>部署 CloudBase</span>
          </>
        )}
      </button>

      {open && (
        <div className="absolute top-10 right-0 z-40 w-96 rounded-xl border border-zinc-800 bg-zinc-900 p-4 shadow-2xl">
          <div className="mb-3 flex items-center justify-between">
            <div className="flex items-center gap-1.5 text-sm font-semibold text-zinc-100">
              <History className="h-4 w-4 text-indigo-400" />
              <span>CloudBase 云托管部署</span>
            </div>
            <button
              type="button"
              onClick={() => setOpen(false)}
              className="rounded-md p-1 text-zinc-400 hover:bg-zinc-800 hover:text-zinc-200"
            >
              <X className="h-4 w-4" />
            </button>
          </div>

          <button
            type="button"
            disabled={isDeploying || submitting}
            onClick={onTrigger}
            className="mb-3 flex w-full items-center justify-center gap-2 rounded-lg bg-indigo-600 py-2 text-xs font-semibold text-white transition hover:bg-indigo-500 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {isDeploying || submitting ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" />
                <span>正在构建镜像并发布到腾讯云 CloudRun…</span>
              </>
            ) : (
              <>
                <CloudUpload className="h-4 w-4" />
                <span>立即发布新版本</span>
              </>
            )}
          </button>

          {error && (
            <div className="mb-3 rounded-lg border border-red-900/50 bg-red-950/40 p-2.5 text-xs text-red-300">
              {error}
            </div>
          )}

          <div className="max-h-64 space-y-2 overflow-y-auto">
            {deployments.length === 0 ? (
              <div className="py-6 text-center text-xs text-zinc-500">暂无部署历史记录</div>
            ) : (
              deployments.map((dep) => (
                <div
                  key={dep.id}
                  className="rounded-lg border border-zinc-800/80 bg-zinc-950/70 p-2.5 text-xs"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-zinc-200">版本 v{dep.seq}</span>
                    {dep.status === 'deployed' ? (
                      <span className="inline-flex items-center gap-1 text-emerald-400">
                        <CheckCircle2 className="h-3.5 w-3.5" /> 已上线
                      </span>
                    ) : dep.status === 'deploying' ? (
                      <span className="inline-flex items-center gap-1 text-amber-400">
                        <Loader2 className="h-3.5 w-3.5 animate-spin" /> 部署中
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1 text-red-400">
                        <XCircle className="h-3.5 w-3.5" /> 失败
                      </span>
                    )}
                  </div>
                  <div className="mt-1 text-[11px] text-zinc-500">
                    {new Date(dep.created_at).toLocaleString()}
                  </div>
                  {dep.url && (
                    <a
                      href={dep.url}
                      target="_blank"
                      rel="noreferrer"
                      className="mt-1.5 inline-flex items-center gap-1 text-indigo-400 hover:underline"
                    >
                      <ExternalLink className="h-3 w-3" />
                      <span className="truncate">{dep.url}</span>
                    </a>
                  )}
                  {dep.error_message && (
                    <div className="mt-1.5 rounded bg-red-950/50 p-1.5 text-[11px] text-red-300">
                      {dep.error_message}
                    </div>
                  )}
                </div>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  );
}

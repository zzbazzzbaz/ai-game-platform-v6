import { Check, Copy, Database, Loader2, X } from 'lucide-react';
import { useState } from 'react';
import { gamesApi } from '@/api/games';

interface DatabaseModalProps {
  gameId: string;
  initialDbUrl: string | null;
  onUpdated: (url: string) => void;
}

export function DatabaseModal({ gameId, initialDbUrl, onUpdated }: DatabaseModalProps) {
  const [open, setOpen] = useState(false);
  const [dbUrl, setDbUrl] = useState<string | null>(initialDbUrl);
  const [loading, setLoading] = useState(false);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleOpen = async () => {
    setOpen(true);
    if (!dbUrl) {
      setLoading(true);
      setError(null);
      try {
        const res = await gamesApi.ensureDatabase(gameId);
        setDbUrl(res.db_url);
        onUpdated(res.db_url);
      } catch (err) {
        setError(err instanceof Error ? err.message : '获取数据库失败');
      } finally {
        setLoading(false);
      }
    }
  };

  const handleCopy = async () => {
    if (!dbUrl) return;
    await navigator.clipboard.writeText(dbUrl);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  };

  return (
    <>
      <button
        type="button"
        onClick={() => void handleOpen()}
        className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-800 bg-zinc-900 px-3 py-1.5 text-xs font-medium text-zinc-200 transition hover:border-zinc-700 hover:bg-zinc-800"
      >
        <Database className="h-3.5 w-3.5 text-emerald-400" />
        <span>{dbUrl ? '数据库已就绪' : '获取数据库 URL'}</span>
      </button>

      {open && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-xs">
          <div className="w-full max-w-lg rounded-xl border border-zinc-800 bg-zinc-900 p-5 shadow-2xl">
            <div className="mb-3 flex items-center justify-between">
              <div className="flex items-center gap-2 text-sm font-semibold text-zinc-100">
                <Database className="h-4 w-4 text-emerald-400" />
                <span>游戏专属 PostgreSQL 数据库（香港）</span>
              </div>
              <button
                type="button"
                onClick={() => setOpen(false)}
                className="rounded-lg p-1 text-zinc-400 hover:bg-zinc-800 hover:text-zinc-200"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <p className="mb-3 text-xs text-zinc-400">
              已为当前游戏隔离分配独立库与账号，并自动写入沙盒工作区 <code className="text-zinc-200">.env</code> 的{' '}
              <code className="text-zinc-200">DATABASE_URL</code>。部署到 CloudBase 时也会自动注入。
            </p>

            {loading ? (
              <div className="flex items-center gap-2 rounded-lg border border-zinc-800 bg-zinc-950 p-4 text-xs text-zinc-400">
                <Loader2 className="h-4 w-4 animate-spin text-emerald-400" />
                <span>正在开通并获取专属数据库连接串…</span>
              </div>
            ) : error ? (
              <div className="rounded-lg border border-red-900/50 bg-red-950/40 p-3 text-xs text-red-300">
                {error}
              </div>
            ) : (
              <div className="flex items-center gap-2 rounded-lg border border-zinc-800 bg-zinc-950 p-2.5">
                <code className="flex-1 overflow-x-auto text-xs text-emerald-300 select-all">
                  {dbUrl}
                </code>
                <button
                  type="button"
                  onClick={() => void handleCopy()}
                  className="inline-flex shrink-0 items-center gap-1 rounded-md bg-zinc-800 px-2.5 py-1.5 text-xs text-zinc-200 hover:bg-zinc-700"
                >
                  {copied ? (
                    <>
                      <Check className="h-3.5 w-3.5 text-emerald-400" />
                      <span>已复制</span>
                    </>
                  ) : (
                    <>
                      <Copy className="h-3.5 w-3.5" />
                      <span>复制</span>
                    </>
                  )}
                </button>
              </div>
            )}
          </div>
        </div>
      )}
    </>
  );
}

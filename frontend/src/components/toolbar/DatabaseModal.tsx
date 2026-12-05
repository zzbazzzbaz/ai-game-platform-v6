import { Check, Copy, Database, Loader2, SlidersHorizontal, X } from 'lucide-react';
import { useState } from 'react';
import { createPortal } from 'react-dom';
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
        setError(err instanceof Error ? err.message : '获取云端数据配置失败');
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
        title="云端数据设置"
        onClick={() => void handleOpen()}
        className="inline-flex items-center gap-1.5 rounded-xl border border-white/[0.08] bg-white/[0.03] px-2.5 py-1.5 text-xs text-zinc-400 transition hover:border-white/[0.15] hover:bg-white/[0.07] hover:text-zinc-100"
      >
        <SlidersHorizontal className="h-3.5 w-3.5" />
        <span className="hidden md:inline">云端数据</span>
        {dbUrl && <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />}
      </button>

      {open &&
        createPortal(
          <div
            className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm"
            onClick={() => setOpen(false)}
          >
            <div
              className="w-full max-w-lg rounded-2xl border border-white/[0.1] bg-[#13131c] p-5 shadow-2xl"
              onClick={(e) => e.stopPropagation()}
            >
              <div className="mb-3 flex items-center justify-between">
                <div className="flex items-center gap-2 text-sm font-semibold text-white">
                  <Database className="h-4 w-4 text-emerald-400" />
                  <span>游戏云端数据</span>
                </div>
                <button
                  type="button"
                  onClick={() => setOpen(false)}
                  className="rounded-lg p-1 text-zinc-400 hover:bg-white/[0.06] hover:text-zinc-200"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>

              <p className="mb-4 text-xs leading-relaxed text-zinc-400">
                当前作品已配备独立云端数据库，用于存储排行榜、玩家存档和联机数据。通常无需手动配置，AI 会在你需要时自动接入。
              </p>

              {loading ? (
                <div className="flex items-center gap-2 rounded-xl border border-white/[0.08] bg-black/40 p-4 text-xs text-zinc-400">
                  <Loader2 className="h-4 w-4 animate-spin text-emerald-400" />
                  <span>正在初始化作品专属云端数据…</span>
                </div>
              ) : error ? (
                <div className="rounded-xl border border-red-500/25 bg-red-500/10 p-3 text-xs text-red-300">
                  {error}
                </div>
              ) : (
                <div>
                  <div className="mb-1.5 text-[11px] font-medium text-zinc-500">
                    高级 · 数据库连接地址
                  </div>
                  <div className="flex items-center gap-2 rounded-xl border border-white/[0.08] bg-black/45 p-2.5">
                    <code className="flex-1 overflow-x-auto text-xs text-emerald-300 select-all">
                      {dbUrl}
                    </code>
                    <button
                      type="button"
                      onClick={() => void handleCopy()}
                      className="inline-flex shrink-0 items-center gap-1 rounded-lg bg-white/[0.08] px-2.5 py-1.5 text-xs text-zinc-200 transition hover:bg-white/[0.14]"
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
                </div>
              )}
            </div>
          </div>,
          document.body,
        )}
    </>
  );
}

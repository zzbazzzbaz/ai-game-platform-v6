import {
  ArrowRight,
  Clock,
  ExternalLink,
  Gamepad2,
  Globe,
  Loader2,
  LogOut,
  Plus,
  Sparkles,
  Trash2,
  X,
} from 'lucide-react';
import { type FormEvent, useEffect, useState } from 'react';
import { gamesApi } from '@/api/games';
import type { Game, User } from '@/types';

interface GamesPageProps {
  user: User;
  onSelectGame: (game: Game, initialPrompt?: string) => void;
  onLogout: () => void;
}

interface InspirationTemplate {
  name: string;
  tag: string;
  prompt: string;
  accent: string;
}

const TEMPLATES: InspirationTemplate[] = [
  {
    name: '星际霓虹弹幕',
    tag: '街机射击',
    prompt: '做一个赛博霓虹风格的太空弹幕射击游戏，支持多种武器升级、Boss 战和全球高分排行榜。',
    accent: 'from-indigo-500/20 to-cyan-500/20 border-indigo-400/20 hover:border-indigo-400/45',
  },
  {
    name: '花园防线塔防',
    tag: '策略塔防',
    prompt: '做一个卡通风格的草坪塔防游戏，可以收集阳光种植不同功能的植物抵御多波敌人进攻。',
    accent: 'from-emerald-500/20 to-teal-500/20 border-emerald-400/20 hover:border-emerald-400/45',
  },
  {
    name: '霓虹贪吃蛇大作战',
    tag: '休闲竞技',
    prompt: '做一个流光霓虹风格的贪吃蛇游戏，带加速冲刺、连击道具、粒子特效和积分排行榜。',
    accent: 'from-fuchsia-500/20 to-violet-500/20 border-fuchsia-400/20 hover:border-fuchsia-400/45',
  },
  {
    name: '双人联机五子棋',
    tag: '实时联机',
    prompt: '做一个精致木质棋盘风格的双人在线联机五子棋，支持创建房间、观战、悔棋与胜率统计。',
    accent: 'from-amber-500/20 to-orange-500/20 border-amber-400/20 hover:border-amber-400/45',
  },
];

const COVER_GRADIENTS = [
  'from-indigo-600/35 via-violet-600/20 to-transparent',
  'from-emerald-600/35 via-teal-600/20 to-transparent',
  'from-fuchsia-600/35 via-pink-600/20 to-transparent',
  'from-sky-600/35 via-cyan-600/20 to-transparent',
  'from-amber-600/35 via-orange-600/20 to-transparent',
  'from-rose-600/35 via-purple-600/20 to-transparent',
];

function getCoverGradient(seed: string): string {
  let hash = 0;
  for (let i = 0; i < seed.length; i += 1) {
    hash = (hash * 31 + seed.charCodeAt(i)) >>> 0;
  }
  return COVER_GRADIENTS[hash % COVER_GRADIENTS.length];
}

function formatRelativeTime(iso: string): string {
  const date = new Date(iso);
  const diffSec = Math.floor((Date.now() - date.getTime()) / 1000);
  if (diffSec < 60) return '刚刚';
  const diffMin = Math.floor(diffSec / 60);
  if (diffMin < 60) return `${diffMin} 分钟前`;
  const diffHour = Math.floor(diffMin / 60);
  if (diffHour < 24) return `${diffHour} 小时前`;
  const diffDay = Math.floor(diffHour / 24);
  if (diffDay < 7) return `${diffDay} 天前`;
  return date.toLocaleDateString('zh-CN', { month: 'numeric', day: 'numeric' });
}

export function GamesPage({ user, onSelectGame, onLogout }: GamesPageProps) {
  const [games, setGames] = useState<Game[]>([]);
  const [loading, setLoading] = useState(true);
  const [newName, setNewName] = useState('');
  const [creating, setCreating] = useState(false);
  const [creatingTemplate, setCreatingTemplate] = useState<string | null>(null);
  const [pendingDelete, setPendingDelete] = useState<Game | null>(null);
  const [deleting, setDeleting] = useState(false);

  const loadGames = async () => {
    setLoading(true);
    try {
      const list = await gamesApi.list();
      setGames(list);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadGames();
  }, []);

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault();
    const name = newName.trim();
    if (!name || creating) return;
    setCreating(true);
    try {
      const game = await gamesApi.create(name);
      setNewName('');
      onSelectGame(game);
    } finally {
      setCreating(false);
    }
  };

  const handleUseTemplate = async (tpl: InspirationTemplate) => {
    if (creating || creatingTemplate) return;
    setCreatingTemplate(tpl.name);
    try {
      const game = await gamesApi.create(tpl.name);
      onSelectGame(game, tpl.prompt);
    } finally {
      setCreatingTemplate(null);
    }
  };

  const handleConfirmDelete = async () => {
    if (!pendingDelete || deleting) return;
    setDeleting(true);
    try {
      await gamesApi.remove(pendingDelete.id);
      setGames((prev) => prev.filter((g) => g.id !== pendingDelete.id));
      setPendingDelete(null);
    } finally {
      setDeleting(false);
    }
  };

  return (
    <div className="studio-ambient min-h-screen">
      <header className="sticky top-0 z-20 border-b border-white/[0.06] bg-[#09090d]/80 backdrop-blur-xl">
        <div className="mx-auto flex h-15 max-w-6xl items-center justify-between px-6">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-indigo-400/25 bg-indigo-500/15 text-indigo-300">
              <Gamepad2 className="h-4.5 w-4.5" />
            </div>
            <span className="text-sm font-semibold tracking-tight text-white">AI 游戏创作平台</span>
          </div>

          <div className="flex items-center gap-3">
            <div className="flex items-center gap-2 rounded-full border border-white/[0.07] bg-white/[0.03] px-3 py-1 text-xs text-zinc-300">
              <span className="flex h-5 w-5 items-center justify-center rounded-full bg-indigo-500/25 text-[11px] font-semibold text-indigo-200 uppercase">
                {user.username.slice(0, 1)}
              </span>
              <span>{user.username}</span>
            </div>
            <button
              type="button"
              onClick={onLogout}
              className="inline-flex items-center gap-1.5 rounded-lg border border-white/[0.07] bg-white/[0.03] px-2.5 py-1.5 text-xs text-zinc-400 transition hover:border-white/[0.14] hover:bg-white/[0.06] hover:text-zinc-100"
            >
              <LogOut className="h-3.5 w-3.5" />
              <span>退出</span>
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-6 py-10">
        {/* Hero 创作区 */}
        <section className="relative mb-12 overflow-hidden rounded-3xl border border-white/[0.08] bg-[#111117]/80 p-6 shadow-[0_24px_80px_-32px_rgba(0,0,0,0.85)] sm:p-8">
          <div className="pointer-events-none absolute -top-24 right-10 h-56 w-56 rounded-full bg-indigo-500/15 blur-[90px]" />

          <div className="relative">
            <div className="mb-2 inline-flex items-center gap-1.5 rounded-full border border-indigo-400/20 bg-indigo-500/10 px-2.5 py-0.5 text-[11px] font-medium text-indigo-300">
              <Sparkles className="h-3 w-3" />
              <span>AI 游戏创作工坊</span>
            </div>
            <h1 className="text-2xl font-semibold tracking-tight text-white sm:text-3xl">
              今天想创作什么游戏？
            </h1>
            <p className="mt-1.5 text-sm text-zinc-400">
              给你的新作品起个名字，或直接选择一个灵感模板开始构建。
            </p>

            <form
              onSubmit={(e) => void handleCreate(e)}
              className="mt-6 flex flex-col gap-3 sm:flex-row"
            >
              <input
                type="text"
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                placeholder="输入新游戏名称，例如：星际战机大冒险、像素地牢探险…"
                className="flex-1 rounded-2xl border border-white/[0.09] bg-black/45 px-4 py-3 text-sm text-zinc-100 placeholder-zinc-500 transition focus:border-indigo-400/70 focus:bg-black/65 focus:outline-none"
              />
              <button
                type="submit"
                disabled={!newName.trim() || creating}
                className="inline-flex shrink-0 items-center justify-center gap-2 rounded-2xl bg-gradient-to-r from-indigo-500 to-violet-500 px-6 py-3 text-sm font-medium text-white shadow-[0_8px_24px_-6px_rgba(99,102,241,0.55)] transition hover:from-indigo-400 hover:to-violet-400 disabled:cursor-not-allowed disabled:opacity-40"
              >
                {creating ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <Plus className="h-4 w-4" />
                )}
                <span>开始创作</span>
              </button>
            </form>

            <div className="mt-5">
              <div className="mb-2.5 text-xs font-medium text-zinc-500">灵感模板 · 点击快速开始</div>
              <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
                {TEMPLATES.map((tpl) => {
                  const isBusy = creatingTemplate === tpl.name;
                  return (
                    <button
                      key={tpl.name}
                      type="button"
                      disabled={creating || Boolean(creatingTemplate)}
                      onClick={() => void handleUseTemplate(tpl)}
                      className={`group flex flex-col items-start rounded-xl border bg-gradient-to-br p-3 text-left transition ${tpl.accent} disabled:opacity-50`}
                    >
                      <div className="flex w-full items-center justify-between gap-2">
                        <span className="text-xs font-semibold text-zinc-100">{tpl.name}</span>
                        {isBusy ? (
                          <Loader2 className="h-3.5 w-3.5 animate-spin text-zinc-300" />
                        ) : (
                          <ArrowRight className="h-3.5 w-3.5 text-zinc-400 transition group-hover:translate-x-0.5 group-hover:text-white" />
                        )}
                      </div>
                      <span className="mt-1 text-[11px] text-zinc-400">{tpl.tag}</span>
                    </button>
                  );
                })}
              </div>
            </div>
          </div>
        </section>

        {/* 我的作品 */}
        <section>
          <div className="mb-5 flex items-center justify-between">
            <div className="flex items-center gap-2.5">
              <h2 className="text-base font-semibold text-zinc-100">我的作品</h2>
              {!loading && (
                <span className="rounded-full bg-white/[0.06] px-2 py-0.5 text-xs text-zinc-400">
                  {games.length}
                </span>
              )}
            </div>
          </div>

          {loading ? (
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {[0, 1, 2].map((i) => (
                <div
                  key={i}
                  className="h-48 animate-pulse rounded-2xl border border-white/[0.06] bg-white/[0.03]"
                />
              ))}
            </div>
          ) : games.length === 0 ? (
            <div className="flex flex-col items-center justify-center rounded-3xl border border-dashed border-white/[0.1] bg-white/[0.015] py-20 text-center">
              <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-2xl bg-white/[0.04] text-zinc-500">
                <Gamepad2 className="h-6 w-6" />
              </div>
              <p className="text-sm font-medium text-zinc-300">还没有创作过游戏</p>
              <p className="mt-1 text-xs text-zinc-500">
                在上方输入游戏名称，或选择一个灵感模板立即开始
              </p>
            </div>
          ) : (
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {games.map((g) => {
                const gradient = getCoverGradient(g.name);
                return (
                  <div
                    key={g.id}
                    onClick={() => onSelectGame(g)}
                    className="group relative flex cursor-pointer flex-col overflow-hidden rounded-2xl border border-white/[0.07] bg-[#111117]/90 transition duration-200 hover:-translate-y-0.5 hover:border-indigo-400/40 hover:shadow-[0_16px_40px_-20px_rgba(99,102,241,0.45)]"
                  >
                    {/* 顶部专属渐变压纹封面 */}
                    <div
                      className={`relative flex h-24 items-start justify-between bg-gradient-to-br p-4 ${gradient}`}
                    >
                      <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-white/[0.12] bg-black/35 text-white/90 backdrop-blur-md">
                        <Gamepad2 className="h-5 w-5" />
                      </div>

                      <div className="flex items-center gap-1.5">
                        {g.public_url ? (
                          <span className="inline-flex items-center gap-1 rounded-full border border-emerald-400/25 bg-emerald-500/15 px-2.5 py-0.5 text-[11px] font-medium text-emerald-300 backdrop-blur-md">
                            <Globe className="h-3 w-3" />
                            已发布
                          </span>
                        ) : g.sandbox_id ? (
                          <span className="inline-flex items-center gap-1.5 rounded-full border border-indigo-400/25 bg-indigo-500/15 px-2.5 py-0.5 text-[11px] font-medium text-indigo-200 backdrop-blur-md">
                            <span className="h-1.5 w-1.5 rounded-full bg-indigo-400" />
                            在线预览中
                          </span>
                        ) : (
                          <span className="rounded-full border border-white/[0.08] bg-black/35 px-2.5 py-0.5 text-[11px] text-zinc-400 backdrop-blur-md">
                            {g.has_snapshot ? '已保存' : '新建项目'}
                          </span>
                        )}
                      </div>
                    </div>

                    {/* 卡片主体 */}
                    <div className="flex flex-1 flex-col justify-between p-4 pt-3.5">
                      <div className="flex items-start justify-between gap-2">
                        <h3 className="line-clamp-1 text-base font-semibold text-zinc-100 transition group-hover:text-white">
                          {g.name}
                        </h3>
                        <button
                          type="button"
                          title="删除作品"
                          onClick={(e) => {
                            e.stopPropagation();
                            setPendingDelete(g);
                          }}
                          className="rounded-lg p-1.5 text-zinc-500 opacity-0 transition group-hover:opacity-100 hover:bg-red-500/10 hover:text-red-400"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>

                      <div className="mt-4 flex items-center justify-between border-t border-white/[0.06] pt-3 text-xs text-zinc-500">
                        <span className="inline-flex items-center gap-1">
                          <Clock className="h-3 w-3" />
                          {formatRelativeTime(g.updated_at)}
                        </span>

                        <div className="flex items-center gap-2">
                          {g.public_url && (
                            <a
                              href={g.public_url}
                              target="_blank"
                              rel="noreferrer"
                              onClick={(e) => e.stopPropagation()}
                              className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs font-medium text-indigo-300 transition hover:bg-indigo-500/15"
                            >
                              <span>线上试玩</span>
                              <ExternalLink className="h-3 w-3" />
                            </a>
                          )}
                          <span className="inline-flex items-center gap-1 font-medium text-zinc-300 transition group-hover:text-indigo-300">
                            <span>进入工坊</span>
                            <ArrowRight className="h-3.5 w-3.5 transition group-hover:translate-x-0.5" />
                          </span>
                        </div>
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </section>
      </main>

      {/* 自定义删除确认弹窗 */}
      {pendingDelete && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm"
          onClick={() => !deleting && setPendingDelete(null)}
        >
          <div
            className="w-full max-w-sm rounded-2xl border border-white/[0.1] bg-[#13131a] p-5 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="mb-3 flex items-center justify-between">
              <h3 className="text-sm font-semibold text-white">删除游戏作品</h3>
              <button
                type="button"
                disabled={deleting}
                onClick={() => setPendingDelete(null)}
                className="rounded-lg p-1 text-zinc-400 hover:bg-white/[0.06] hover:text-zinc-200"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <p className="text-xs leading-relaxed text-zinc-400">
              确定要删除「<span className="font-medium text-zinc-200">{pendingDelete.name}</span>
              」吗？该作品的对话记录与已保存进度将被一并移除，无法恢复。
            </p>
            <div className="mt-5 flex justify-end gap-2">
              <button
                type="button"
                disabled={deleting}
                onClick={() => setPendingDelete(null)}
                className="rounded-xl border border-white/[0.08] bg-white/[0.04] px-3.5 py-2 text-xs font-medium text-zinc-300 transition hover:bg-white/[0.08]"
              >
                取消
              </button>
              <button
                type="button"
                disabled={deleting}
                onClick={() => void handleConfirmDelete()}
                className="inline-flex items-center gap-1.5 rounded-xl bg-red-600 px-3.5 py-2 text-xs font-medium text-white transition hover:bg-red-500 disabled:opacity-50"
              >
                {deleting && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                <span>确认删除</span>
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

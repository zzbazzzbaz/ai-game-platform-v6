import {
  Database,
  ExternalLink,
  Gamepad2,
  Loader2,
  LogOut,
  Plus,
  Trash2,
} from 'lucide-react';
import { type FormEvent, useEffect, useState } from 'react';
import { gamesApi } from '@/api/games';
import type { Game, User } from '@/types';

interface GamesPageProps {
  user: User;
  onSelectGame: (game: Game) => void;
  onLogout: () => void;
}

export function GamesPage({ user, onSelectGame, onLogout }: GamesPageProps) {
  const [games, setGames] = useState<Game[]>([]);
  const [loading, setLoading] = useState(true);
  const [newName, setNewName] = useState('');
  const [creating, setCreating] = useState(false);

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

  const handleDelete = async (gameId: string, name: string) => {
    if (!window.confirm(`确定删除游戏「${name}」及其云端工作区快照吗？`)) return;
    await gamesApi.remove(gameId);
    setGames((prev) => prev.filter((g) => g.id !== gameId));
  };

  return (
    <div className="min-h-screen bg-zinc-950">
      <header className="border-b border-zinc-800 bg-zinc-900/60">
        <div className="mx-auto flex h-14 max-w-6xl items-center justify-between px-6">
          <div className="flex items-center gap-2.5">
            <Gamepad2 className="h-5 w-5 text-indigo-400" />
            <span className="font-semibold text-zinc-100">AI 游戏创作平台 V6</span>
          </div>
          <div className="flex items-center gap-3 text-xs text-zinc-400">
            <span>当前用户：{user.username}</span>
            <button
              type="button"
              onClick={onLogout}
              className="inline-flex items-center gap-1 rounded-lg border border-zinc-800 bg-zinc-900 px-2.5 py-1.5 text-zinc-300 hover:bg-zinc-800"
            >
              <LogOut className="h-3.5 w-3.5" />
              <span>退出</span>
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-6 py-8">
        <form
          onSubmit={(e) => void handleCreate(e)}
          className="mb-8 flex flex-wrap items-center gap-3 rounded-2xl border border-zinc-800 bg-zinc-900/70 p-4"
        >
          <input
            type="text"
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
            placeholder="输入新游戏项目名称，例如：霓虹贪吃蛇大作战"
            className="min-w-[260px] flex-1 rounded-xl border border-zinc-800 bg-zinc-950 px-4 py-2.5 text-sm text-zinc-100 placeholder-zinc-500 focus:border-indigo-500 focus:outline-none"
          />
          <button
            type="submit"
            disabled={!newName.trim() || creating}
            className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-5 py-2.5 text-sm font-semibold text-white transition hover:bg-indigo-500 disabled:opacity-40"
          >
            {creating ? <Loader2 className="h-4 w-4 animate-spin" /> : <Plus className="h-4 w-4" />}
            <span>创建游戏项目</span>
          </button>
        </form>

        {loading ? (
          <div className="flex items-center justify-center py-20 text-zinc-500">
            <Loader2 className="h-6 w-6 animate-spin" />
          </div>
        ) : games.length === 0 ? (
          <div className="rounded-2xl border border-dashed border-zinc-800 py-20 text-center text-sm text-zinc-500">
            还没有游戏项目，在上方输入名字创建你的第一个 AI 游戏吧！
          </div>
        ) : (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {games.map((g) => (
              <div
                key={g.id}
                onClick={() => onSelectGame(g)}
                className="group flex cursor-pointer flex-col justify-between rounded-2xl border border-zinc-800 bg-zinc-900/60 p-5 transition hover:border-indigo-500/60 hover:bg-zinc-900"
              >
                <div>
                  <div className="flex items-start justify-between gap-2">
                    <h3 className="font-semibold text-zinc-100 group-hover:text-indigo-300">
                      {g.name}
                    </h3>
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        void handleDelete(g.id, g.name);
                      }}
                      className="rounded-lg p-1.5 text-zinc-500 opacity-0 transition group-hover:opacity-100 hover:bg-zinc-800 hover:text-red-400"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </div>

                  <div className="mt-3 flex flex-wrap gap-2 text-[11px]">
                    <span
                      className={`rounded-full px-2 py-0.5 ${
                        g.sandbox_id
                          ? 'bg-emerald-500/15 text-emerald-300'
                          : 'bg-zinc-800 text-zinc-400'
                      }`}
                    >
                      {g.sandbox_id ? '沙盒活跃' : g.has_snapshot ? '已归档 OSS' : '待初始化'}
                    </span>
                    {g.db_url && (
                      <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/10 px-2 py-0.5 text-emerald-300">
                        <Database className="h-3 w-3" /> PG 已开通
                      </span>
                    )}
                    {g.public_url && (
                      <a
                        href={g.public_url}
                        target="_blank"
                        rel="noreferrer"
                        onClick={(e) => e.stopPropagation()}
                        className="inline-flex items-center gap-1 rounded-full bg-indigo-500/15 px-2 py-0.5 text-indigo-300 hover:underline"
                      >
                        <ExternalLink className="h-3 w-3" /> 已部署
                      </a>
                    )}
                  </div>
                </div>

                <div className="mt-5 text-xs text-zinc-500">
                  更新于 {new Date(g.updated_at).toLocaleString()}
                </div>
              </div>
            ))}
          </div>
        )}
      </main>
    </div>
  );
}

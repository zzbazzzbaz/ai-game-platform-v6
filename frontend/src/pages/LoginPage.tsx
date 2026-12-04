import { Gamepad2, Globe, Loader2, Sparkles, Zap } from 'lucide-react';
import { type FormEvent, useState } from 'react';

interface LoginPageProps {
  onLogin: (username: string, password: string) => Promise<unknown>;
  onRegister: (username: string, password: string) => Promise<unknown>;
}

const HIGHLIGHTS = [
  { icon: Sparkles, label: '对话即创作' },
  { icon: Zap, label: '实时画面试玩' },
  { icon: Globe, label: '一键发布分享' },
];

export function LoginPage({ onLogin, onRegister }: LoginPageProps) {
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!username.trim() || !password) return;
    setSubmitting(true);
    setError(null);
    try {
      if (mode === 'login') {
        await onLogin(username.trim(), password);
      } else {
        await onRegister(username.trim(), password);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : '操作失败，请稍后重试');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="studio-grid relative flex min-h-screen flex-col items-center justify-center overflow-hidden bg-[#09090d] px-4 py-12">
      <div className="pointer-events-none absolute top-[-120px] left-1/2 h-[320px] w-[560px] -translate-x-1/2 rounded-full bg-indigo-500/15 blur-[110px]" />

      <div className="relative z-10 w-full max-w-[400px]">
        <div className="mb-8 flex flex-col items-center text-center">
          <div className="mb-4 flex h-14 w-14 items-center justify-center rounded-2xl border border-indigo-400/25 bg-gradient-to-br from-indigo-500/25 via-violet-500/20 to-fuchsia-500/15 text-indigo-300 shadow-[0_0_40px_-8px_rgba(99,102,241,0.55)]">
            <Gamepad2 className="h-7 w-7" />
          </div>
          <h1 className="text-2xl font-semibold tracking-tight text-white">AI 游戏创作平台</h1>
          <p className="mt-2 max-w-xs text-sm text-zinc-400">
            用一句话描述想法，实时试玩、打磨细节并一键发布你的网页游戏
          </p>
        </div>

        <div className="rounded-2xl border border-white/[0.08] bg-[#111117]/85 p-6 shadow-[0_24px_80px_-24px_rgba(0,0,0,0.85)] backdrop-blur-xl">
          <div className="mb-6 grid grid-cols-2 rounded-xl border border-white/[0.06] bg-black/40 p-1 text-xs font-medium">
            <button
              type="button"
              onClick={() => {
                setMode('login');
                setError(null);
              }}
              className={`rounded-lg py-2 transition ${
                mode === 'login'
                  ? 'bg-zinc-800/90 text-white shadow-sm'
                  : 'text-zinc-400 hover:text-zinc-200'
              }`}
            >
              登录账号
            </button>
            <button
              type="button"
              onClick={() => {
                setMode('register');
                setError(null);
              }}
              className={`rounded-lg py-2 transition ${
                mode === 'register'
                  ? 'bg-zinc-800/90 text-white shadow-sm'
                  : 'text-zinc-400 hover:text-zinc-200'
              }`}
            >
              创建账号
            </button>
          </div>

          <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4">
            <div>
              <label className="mb-1.5 block text-xs font-medium text-zinc-400">用户名</label>
              <input
                type="text"
                required
                minLength={2}
                autoComplete="username"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder="请输入用户名"
                className="w-full rounded-xl border border-white/[0.08] bg-black/45 px-3.5 py-2.5 text-sm text-zinc-100 placeholder-zinc-500 transition focus:border-indigo-400/70 focus:bg-black/60 focus:outline-none"
              />
            </div>

            <div>
              <label className="mb-1.5 block text-xs font-medium text-zinc-400">密码</label>
              <input
                type="password"
                required
                minLength={4}
                autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="至少 4 位字符"
                className="w-full rounded-xl border border-white/[0.08] bg-black/45 px-3.5 py-2.5 text-sm text-zinc-100 placeholder-zinc-500 transition focus:border-indigo-400/70 focus:bg-black/60 focus:outline-none"
              />
            </div>

            {error && (
              <div className="rounded-xl border border-red-500/25 bg-red-500/10 px-3.5 py-2.5 text-xs text-red-300">
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={submitting}
              className="mt-1 flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-indigo-500 to-violet-500 py-2.5 text-sm font-medium text-white shadow-[0_8px_24px_-6px_rgba(99,102,241,0.55)] transition hover:from-indigo-400 hover:to-violet-400 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {submitting && <Loader2 className="h-4 w-4 animate-spin" />}
              <span>{mode === 'login' ? '进入创作工坊' : '注册并开始创作'}</span>
            </button>
          </form>
        </div>

        <div className="mt-6 flex items-center justify-center gap-5 text-xs text-zinc-500">
          {HIGHLIGHTS.map(({ icon: Icon, label }) => (
            <div key={label} className="flex items-center gap-1.5">
              <Icon className="h-3.5 w-3.5 text-indigo-400/80" />
              <span>{label}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

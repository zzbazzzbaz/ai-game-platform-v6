import { useCallback, useEffect, useState } from 'react';
import { gamesApi } from '@/api/games';

export type SandboxUiStatus = 'waking' | 'running' | 'sleeping' | 'error';

export function useSandboxHeartbeat(gameId: string) {
  const [status, setStatus] = useState<SandboxUiStatus>('waking');
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [expiresAt, setExpiresAt] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [reloadNonce, setReloadNonce] = useState(0);

  const wakeSandbox = useCallback(async () => {
    setStatus('waking');
    setError(null);
    try {
      const res = await gamesApi.openSandbox(gameId);
      setPreviewUrl(res.preview_url);
      setExpiresAt(res.expires_at);
      setStatus('running');
      setReloadNonce((n) => n + 1);
    } catch (err) {
      setStatus('error');
      setError(err instanceof Error ? err.message : '唤醒沙盒失败');
    }
  }, [gameId]);

  useEffect(() => {
    void wakeSandbox();
  }, [wakeSandbox]);

  // 前端存活心跳：每 60 秒续签沙盒 5 分钟存活期
  useEffect(() => {
    if (status !== 'running') return;
    const timer = setInterval(async () => {
      if (document.visibilityState === 'hidden') return;
      try {
        const res = await gamesApi.heartbeat(gameId);
        if (!res.active) {
          setStatus('sleeping');
          setPreviewUrl(null);
          setExpiresAt(null);
        } else {
          setExpiresAt(res.expires_at);
        }
      } catch {
        // 单次网络抖动不立刻置为离线
      }
    }, 60_000);

    return () => clearInterval(timer);
  }, [gameId, status]);

  const reloadPreview = useCallback(() => {
    setReloadNonce((n) => n + 1);
  }, []);

  return {
    status,
    previewUrl,
    expiresAt,
    error,
    reloadNonce,
    wakeSandbox,
    reloadPreview,
  };
}

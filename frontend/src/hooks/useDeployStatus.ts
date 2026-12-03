import { useCallback, useEffect, useState } from 'react';
import { deploymentsApi } from '@/api/deployments';
import type { Deployment } from '@/types';

export function useDeployStatus(gameId: string, onDeployed?: (url: string) => void) {
  const [deployments, setDeployments] = useState<Deployment[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      const list = await deploymentsApi.list(gameId);
      setDeployments(list);
      const latest = list[0];
      if (latest?.status === 'deployed' && latest.url) {
        onDeployed?.(latest.url);
      }
    } catch {
      // ignore transient poll error
    }
  }, [gameId, onDeployed]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const isDeploying = deployments[0]?.status === 'deploying';

  useEffect(() => {
    if (!isDeploying) return;
    const timer = setInterval(() => {
      void refresh();
    }, 5_000);
    return () => clearInterval(timer);
  }, [isDeploying, refresh]);

  const triggerDeploy = useCallback(async () => {
    setSubmitting(true);
    setError(null);
    try {
      const dep = await deploymentsApi.trigger(gameId);
      setDeployments((prev) => [dep, ...prev.filter((d) => d.id !== dep.id)]);
    } catch (err) {
      setError(err instanceof Error ? err.message : '发起部署失败');
    } finally {
      setSubmitting(false);
    }
  }, [gameId]);

  return {
    deployments,
    isDeploying,
    submitting,
    error,
    refresh,
    triggerDeploy,
  };
}

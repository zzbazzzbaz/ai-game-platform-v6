import { useCallback, useEffect, useState } from 'react';
import { deploymentsApi } from '@/api/deployments';
import type { Deployment } from '@/types';

export function useDeployStatus(gameId: string, onDeployed?: (url: string) => void) {
  const [deployments, setDeployments] = useState<Deployment[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [activatingId, setActivatingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      const list = await deploymentsApi.list(gameId);
      setDeployments(list);
      const active = list.find((d) => d.is_active) ?? list[0];
      if (active?.status === 'deployed' && active.url) {
        onDeployed?.(active.url);
      }
    } catch {
      return;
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

  const activateVersion = useCallback(
    async (deploymentId: string) => {
      setActivatingId(deploymentId);
      setError(null);
      try {
        const updated = await deploymentsApi.activate(gameId, deploymentId);
        setDeployments((prev) =>
          prev.map((d) => ({ ...d, is_active: d.id === updated.id })),
        );
        if (updated.url) {
          onDeployed?.(updated.url);
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : '切换版本失败');
      } finally {
        setActivatingId(null);
      }
    },
    [gameId, onDeployed],
  );

  return {
    deployments,
    isDeploying,
    submitting,
    activatingId,
    error,
    refresh,
    triggerDeploy,
    activateVersion,
  };
}

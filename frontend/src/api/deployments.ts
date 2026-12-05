import type { Deployment } from '@/types';
import { requestJson } from './client';

export const deploymentsApi = {
  list: (gameId: string) => requestJson<Deployment[]>(`/api/games/${gameId}/deployments`),
  trigger: (gameId: string) =>
    requestJson<Deployment>(`/api/games/${gameId}/deployments`, { method: 'POST' }),
  activate: (gameId: string, deploymentId: string) =>
    requestJson<Deployment>(`/api/games/${gameId}/deployments/${deploymentId}/activate`, {
      method: 'POST',
    }),
};

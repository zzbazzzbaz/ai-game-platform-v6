import type { Deployment } from '@/types';
import { requestJson } from './client';

export const deploymentsApi = {
  list: (gameId: string) => requestJson<Deployment[]>(`/api/games/${gameId}/deployments`),
  trigger: (gameId: string) =>
    requestJson<Deployment>(`/api/games/${gameId}/deployments`, { method: 'POST' }),
};

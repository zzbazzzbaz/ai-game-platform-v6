import type { Game, SandboxHeartbeatResult, SandboxOpenResult } from '@/types';
import { requestJson } from './client';

export const gamesApi = {
  list: () => requestJson<Game[]>('/api/games'),
  get: (gameId: string) => requestJson<Game>(`/api/games/${gameId}`),
  create: (name: string) =>
    requestJson<Game>('/api/games', {
      method: 'POST',
      body: JSON.stringify({ name }),
    }),
  remove: (gameId: string) =>
    requestJson<{ ok: boolean }>(`/api/games/${gameId}`, { method: 'DELETE' }),
  openSandbox: (gameId: string) =>
    requestJson<SandboxOpenResult>(`/api/games/${gameId}/open`, { method: 'POST' }),
  heartbeat: (gameId: string) =>
    requestJson<SandboxHeartbeatResult>(`/api/games/${gameId}/heartbeat`, { method: 'POST' }),
  ensureDatabase: (gameId: string) =>
    requestJson<{ game_id: string; db_url: string }>(`/api/games/${gameId}/database`, {
      method: 'POST',
    }),
};

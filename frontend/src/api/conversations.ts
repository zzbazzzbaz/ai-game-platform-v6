import type { ConversationDetail, ConversationSummary } from '@/types';
import { requestJson } from './client';

export const conversationsApi = {
  listByGame: (gameId: string) =>
    requestJson<ConversationSummary[]>(`/api/games/${gameId}/conversations`),
  create: (gameId: string, title = '新会话') =>
    requestJson<ConversationSummary>(`/api/games/${gameId}/conversations`, {
      method: 'POST',
      body: JSON.stringify({ title }),
    }),
  detail: (conversationId: string) =>
    requestJson<ConversationDetail>(`/api/conversations/${conversationId}`),
  remove: (conversationId: string) =>
    requestJson<{ ok: boolean }>(`/api/conversations/${conversationId}`, { method: 'DELETE' }),
  cancelRun: (conversationId: string) =>
    requestJson<{ cancelled: boolean }>(`/api/conversations/${conversationId}/cancel`, {
      method: 'POST',
    }),
};

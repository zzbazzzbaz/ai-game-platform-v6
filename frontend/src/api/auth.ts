import type { User } from '@/types';
import { requestJson } from './client';

export const authApi = {
  me: () => requestJson<User>('/api/auth/me'),
  login: (username: string, password: string) =>
    requestJson<User>('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    }),
  register: (username: string, password: string) =>
    requestJson<User>('/api/auth/register', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    }),
  logout: () => requestJson<{ ok: boolean }>('/api/auth/logout', { method: 'POST' }),
};

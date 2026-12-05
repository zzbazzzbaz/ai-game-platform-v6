import type { UIMessage } from 'ai';

export interface User {
  id: string;
  username: string;
  created_at: string;
}

export interface Game {
  id: string;
  name: string;
  sandbox_id: string | null;
  sandbox_expires_at: string | null;
  has_snapshot: boolean;
  db_url: string | null;
  public_url: string | null;
  default_conversation_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface SandboxOpenResult {
  sandbox_id: string;
  preview_url: string;
  expires_at: string;
}

export interface SandboxHeartbeatResult {
  active: boolean;
  sandbox_id: string | null;
  expires_at: string | null;
}

export interface ConversationSummary {
  id: string;
  game_id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface ConversationDetail {
  id: string;
  game_id: string;
  title: string;
  messages: UIMessage[];
  is_running: boolean;
  created_at: string;
  updated_at: string;
}

export interface Deployment {
  id: string;
  game_id: string;
  seq: number;
  status: 'deploying' | 'deployed' | 'failed' | string;
  url: string | null;
  fc_version?: string | null;
  is_active?: boolean;
  error_message: string | null;
  created_at: string;
  finished_at: string | null;
}

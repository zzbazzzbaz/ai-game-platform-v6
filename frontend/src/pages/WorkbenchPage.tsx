import { ArrowLeft, Loader2 } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { conversationsApi } from '@/api/conversations';
import { gamesApi } from '@/api/games';
import { ChatPanel } from '@/components/chat/ChatPanel';
import { ConversationBar } from '@/components/chat/ConversationBar';
import { PreviewPanel } from '@/components/preview/PreviewPanel';
import { DatabaseModal } from '@/components/toolbar/DatabaseModal';
import { DeployDrawer } from '@/components/toolbar/DeployDrawer';
import { useDeployStatus } from '@/hooks/useDeployStatus';
import { useSandboxHeartbeat } from '@/hooks/useSandboxHeartbeat';
import type { ConversationDetail, ConversationSummary, Game } from '@/types';

interface WorkbenchPageProps {
  initialGame: Game;
  onBack: () => void;
}

export function WorkbenchPage({ initialGame, onBack }: WorkbenchPageProps) {
  const [game, setGame] = useState<Game>(initialGame);
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [activeConv, setActiveConv] = useState<ConversationDetail | null>(null);
  const [loadingConv, setLoadingConv] = useState(true);

  const sandbox = useSandboxHeartbeat(game.id);

  const handleDeployed = useCallback((url: string) => {
    setGame((prev) => (prev.public_url === url ? prev : { ...prev, public_url: url }));
  }, []);

  const deploy = useDeployStatus(game.id, handleDeployed);

  const loadConversationDetail = useCallback(async (convId: string) => {
    setLoadingConv(true);
    try {
      const detail = await conversationsApi.detail(convId);
      setActiveConv(detail);
    } finally {
      setLoadingConv(false);
    }
  }, []);

  const refreshConversations = useCallback(
    async (selectId?: string) => {
      const list = await conversationsApi.listByGame(game.id);
      setConversations(list);
      const targetId = selectId || activeConv?.id || list[0]?.id;
      if (targetId && (!activeConv || activeConv.id !== targetId)) {
        await loadConversationDetail(targetId);
      } else if (!targetId) {
        setLoadingConv(false);
      }
    },
    [game.id, activeConv, loadConversationDetail],
  );

  useEffect(() => {
    void (async () => {
      const list = await conversationsApi.listByGame(game.id);
      setConversations(list);
      const firstId = initialGame.default_conversation_id || list[0]?.id;
      if (firstId) {
        await loadConversationDetail(firstId);
      } else {
        setLoadingConv(false);
      }
    })();
  }, [game.id, initialGame.default_conversation_id, loadConversationDetail]);

  const handleCreateConversation = async () => {
    const created = await conversationsApi.create(game.id, '新会话');
    setConversations((prev) => [created, ...prev]);
    await loadConversationDetail(created.id);
  };

  const handleDeleteConversation = async (convId: string) => {
    await conversationsApi.remove(convId);
    const remaining = conversations.filter((c) => c.id !== convId);
    setConversations(remaining);
    if (remaining[0]) {
      await loadConversationDetail(remaining[0].id);
    }
  };

  const handleTurnComplete = useCallback(() => {
    // 对话完成后：同步最新游戏信息（如 Agent 自动开通了数据库或触发了部署）、会话标题以及沙盒状态
    void gamesApi.get(game.id).then(setGame).catch(() => {});
    void conversationsApi.listByGame(game.id).then(setConversations).catch(() => {});
    void deploy.refresh();
    if (sandbox.status !== 'running') {
      void sandbox.wakeSandbox();
    } else {
      sandbox.reloadPreview();
    }
  }, [game.id, deploy, sandbox]);

  return (
    <div className="flex h-screen flex-col overflow-hidden bg-zinc-950">
      {/* 顶栏 */}
      <header className="flex h-13 shrink-0 items-center justify-between border-b border-zinc-800 bg-zinc-900 px-4">
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={onBack}
            className="inline-flex items-center gap-1 rounded-lg px-2 py-1.5 text-xs text-zinc-400 hover:bg-zinc-800 hover:text-zinc-100"
          >
            <ArrowLeft className="h-4 w-4" />
            <span>返回项目</span>
          </button>
          <div className="h-4 w-px bg-zinc-800" />
          <h2 className="max-w-xs truncate text-sm font-semibold text-zinc-100">{game.name}</h2>
        </div>

        <div className="flex items-center gap-2.5">
          <DatabaseModal
            gameId={game.id}
            initialDbUrl={game.db_url}
            onUpdated={(url) => setGame((prev) => ({ ...prev, db_url: url }))}
          />
          <DeployDrawer
            publicUrl={game.public_url}
            deployments={deploy.deployments}
            isDeploying={deploy.isDeploying}
            submitting={deploy.submitting}
            error={deploy.error}
            onTrigger={() => void deploy.triggerDeploy()}
          />
        </div>
      </header>

      {/* 主工作区：左侧对话流 + 右侧实时游戏运行预览（无代码查看器） */}
      <div className="flex flex-1 overflow-hidden">
        <section className="flex w-[420px] shrink-0 flex-col border-r border-zinc-800 bg-zinc-900/30">
          {activeConv && (
            <ConversationBar
              conversations={conversations}
              activeId={activeConv.id}
              onSelect={(id) => void loadConversationDetail(id)}
              onCreate={() => void handleCreateConversation()}
              onDelete={(id) => void handleDeleteConversation(id)}
            />
          )}

          {loadingConv || !activeConv ? (
            <div className="flex flex-1 items-center justify-center text-zinc-500">
              <Loader2 className="h-5 w-5 animate-spin" />
            </div>
          ) : (
            <ChatPanel
              key={activeConv.id}
              conversationId={activeConv.id}
              initialMessages={activeConv.messages}
              onTurnComplete={handleTurnComplete}
            />
          )}
        </section>

        <PreviewPanel
          status={sandbox.status}
          previewUrl={sandbox.previewUrl}
          reloadNonce={sandbox.reloadNonce}
          error={sandbox.error}
          onWake={() => void sandbox.wakeSandbox()}
          onReload={sandbox.reloadPreview}
        />
      </div>
    </div>
  );
}

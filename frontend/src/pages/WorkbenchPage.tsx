import { ArrowLeft, Loader2, Square } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { conversationsApi } from '@/api/conversations';
import { gamesApi } from '@/api/games';
import { ChatPanel } from '@/components/chat/ChatPanel';
import { ConversationBar } from '@/components/chat/ConversationBar';
import { MessageList } from '@/components/chat/MessageList';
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

function updateUrlConv(gameId: string, convId: string) {
  const params = new URLSearchParams(window.location.search);
  params.set('game', gameId);
  params.set('conv', convId);
  window.history.replaceState({}, '', `?${params.toString()}`);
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

  const loadConversationDetail = useCallback(
    async (convId: string, showSpinner = true) => {
      if (showSpinner) setLoadingConv(true);
      try {
        const detail = await conversationsApi.detail(convId);
        setActiveConv(detail);
        updateUrlConv(game.id, detail.id);
      } finally {
        if (showSpinner) setLoadingConv(false);
      }
    },
    [game.id],
  );

  useEffect(() => {
    void (async () => {
      const list = await conversationsApi.listByGame(game.id);
      setConversations(list);
      const urlConv = new URLSearchParams(window.location.search).get('conv');
      const validUrlConv = urlConv && list.some((c) => c.id === urlConv) ? urlConv : null;
      const firstId = validUrlConv || initialGame.default_conversation_id || list[0]?.id;
      if (firstId) {
        await loadConversationDetail(firstId);
      } else {
        setLoadingConv(false);
      }
    })();
  }, [game.id, initialGame.default_conversation_id, loadConversationDetail]);

  const handleTurnComplete = useCallback(() => {
    void gamesApi.get(game.id).then(setGame).catch(() => {});
    void conversationsApi.listByGame(game.id).then(setConversations).catch(() => {});
    void deploy.refresh();
    if (sandbox.status !== 'running') {
      void sandbox.wakeSandbox();
    } else {
      sandbox.reloadPreview();
    }
  }, [game.id, deploy, sandbox]);

  // 若刷新页面时后台仍有正在进行的 Agent 生成任务，每 2 秒实时拉取增量进度，结束后无缝恢复
  useEffect(() => {
    if (!activeConv?.is_running) return;
    const convId = activeConv.id;
    const timer = setInterval(async () => {
      try {
        const latest = await conversationsApi.detail(convId);
        setActiveConv(latest);
        if (!latest.is_running) {
          handleTurnComplete();
        }
      } catch {
        // ignore transient poll error
      }
    }, 2_000);
    return () => clearInterval(timer);
  }, [activeConv?.id, activeConv?.is_running, handleTurnComplete]);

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

  const handleCancelBackgroundRun = async () => {
    if (!activeConv) return;
    await conversationsApi.cancelRun(activeConv.id).catch(() => {});
  };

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

      {/* 主工作区：左侧对话流 + 右侧实时游戏运行预览 */}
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
          ) : activeConv.is_running ? (
            <div className="flex flex-1 flex-col overflow-hidden">
              <MessageList messages={activeConv.messages} isStreaming={true} />
              <div className="flex items-center justify-between border-t border-zinc-800/80 bg-zinc-900/80 px-4 py-3 text-xs text-indigo-300">
                <div className="flex items-center gap-2">
                  <Loader2 className="h-4 w-4 animate-spin" />
                  <span>AI 正在后台继续生成并构建游戏…</span>
                </div>
                <button
                  type="button"
                  onClick={() => void handleCancelBackgroundRun()}
                  className="inline-flex items-center gap-1 rounded-lg bg-red-600 px-2.5 py-1.5 font-medium text-white hover:bg-red-500"
                >
                  <Square className="h-3 w-3 fill-current" />
                  <span>停止</span>
                </button>
              </div>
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

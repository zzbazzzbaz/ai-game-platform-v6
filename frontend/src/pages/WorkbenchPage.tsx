import { ArrowLeft, Gamepad2, Loader2, Square } from 'lucide-react';
import { type MouseEvent as ReactMouseEvent, useCallback, useEffect, useState } from 'react';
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
  initialPrompt?: string | null;
  onInitialPromptConsumed?: () => void;
  onBack: () => void;
}

const MIN_CHAT_WIDTH = 340;
const MAX_CHAT_WIDTH = 620;
const DEFAULT_CHAT_WIDTH = 430;

function updateUrlConv(gameId: string, convId: string) {
  const params = new URLSearchParams(window.location.search);
  params.set('game', gameId);
  params.set('conv', convId);
  window.history.replaceState({}, '', `?${params.toString()}`);
}

export function WorkbenchPage({
  initialGame,
  initialPrompt,
  onInitialPromptConsumed,
  onBack,
}: WorkbenchPageProps) {
  const [game, setGame] = useState<Game>(initialGame);
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [activeConv, setActiveConv] = useState<ConversationDetail | null>(null);
  const [loadingConv, setLoadingConv] = useState(true);
  const [chatWidth, setChatWidth] = useState(DEFAULT_CHAT_WIDTH);
  const [isResizing, setIsResizing] = useState(false);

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
        // transient poll error
      }
    }, 2_000);
    return () => clearInterval(timer);
  }, [activeConv?.id, activeConv?.is_running, handleTurnComplete]);

  const startResize = (e: ReactMouseEvent<HTMLDivElement>) => {
    e.preventDefault();
    setIsResizing(true);
    const startX = e.clientX;
    const startWidth = chatWidth;

    const onMouseMove = (moveEvent: MouseEvent) => {
      const next = Math.min(
        MAX_CHAT_WIDTH,
        Math.max(MIN_CHAT_WIDTH, startWidth + (moveEvent.clientX - startX)),
      );
      setChatWidth(next);
    };

    const onMouseUp = () => {
      setIsResizing(false);
      window.removeEventListener('mousemove', onMouseMove);
      window.removeEventListener('mouseup', onMouseUp);
    };

    window.addEventListener('mousemove', onMouseMove);
    window.addEventListener('mouseup', onMouseUp);
  };

  const handleCreateConversation = async () => {
    const created = await conversationsApi.create(game.id, '新对话');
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
    <div className="flex h-screen flex-col overflow-hidden bg-[#09090d]">
      <header className="relative z-30 flex h-13 shrink-0 items-center justify-between border-b border-white/[0.06] bg-[#101017]/95 px-4 backdrop-blur-xl">
        <div className="flex min-w-0 items-center gap-3">
          <button
            type="button"
            onClick={onBack}
            className="inline-flex shrink-0 items-center gap-1.5 rounded-xl border border-white/[0.07] bg-white/[0.03] px-2.5 py-1.5 text-xs font-medium text-zinc-300 transition hover:border-white/[0.14] hover:bg-white/[0.07] hover:text-white"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            <span>我的作品</span>
          </button>

          <div className="h-4 w-px bg-white/[0.08]" />

          <div className="flex min-w-0 items-center gap-2">
            <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-indigo-400/20 bg-indigo-500/15 text-indigo-300">
              <Gamepad2 className="h-3.5 w-3.5" />
            </div>
            <h2 className="truncate text-sm font-semibold text-white">{game.name}</h2>
          </div>
        </div>

        <div className="flex shrink-0 items-center gap-2">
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
            activatingId={deploy.activatingId}
            error={deploy.error}
            onTrigger={() => void deploy.triggerDeploy()}
            onActivate={(depId) => void deploy.activateVersion(depId)}
          />
        </div>
      </header>

      <div className="flex flex-1 overflow-hidden">
        <section
          style={{ width: `${chatWidth}px` }}
          className="flex shrink-0 flex-col bg-[#0c0c12]"
        >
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
              <Loader2 className="h-5 w-5 animate-spin text-indigo-400" />
            </div>
          ) : activeConv.is_running ? (
            <div className="flex flex-1 flex-col overflow-hidden">
              <MessageList messages={activeConv.messages} isStreaming={true} />
              <div className="flex items-center justify-between border-t border-white/[0.06] bg-[#12121a] px-4 py-3 text-xs text-indigo-200">
                <div className="flex items-center gap-2">
                  <Loader2 className="h-4 w-4 animate-spin text-indigo-400" />
                  <span>AI 正在继续打磨并构建游戏…</span>
                </div>
                <button
                  type="button"
                  onClick={() => void handleCancelBackgroundRun()}
                  className="inline-flex items-center gap-1 rounded-xl bg-red-500/90 px-3 py-1.5 font-medium text-white transition hover:bg-red-500"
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
              initialPrompt={initialPrompt}
              onInitialPromptConsumed={onInitialPromptConsumed}
              onTurnComplete={handleTurnComplete}
            />
          )}
        </section>

        {/* 可拖拽分栏手柄 */}
        <div
          role="separator"
          aria-orientation="vertical"
          onMouseDown={startResize}
          className={`group relative w-1 shrink-0 cursor-col-resize bg-white/[0.06] transition hover:bg-indigo-400/60 ${
            isResizing ? 'bg-indigo-400/70' : ''
          }`}
        >
          <div className="absolute inset-y-0 -left-1 -right-1" />
        </div>

        <PreviewPanel
          status={sandbox.status}
          previewUrl={sandbox.previewUrl}
          reloadNonce={sandbox.reloadNonce}
          error={sandbox.error}
          isResizing={isResizing}
          onWake={() => void sandbox.wakeSandbox()}
          onReload={sandbox.reloadPreview}
        />
      </div>
    </div>
  );
}

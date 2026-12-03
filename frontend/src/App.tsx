import { Loader2 } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { gamesApi } from './api/games';
import { useAuth } from './hooks/useAuth';
import { GamesPage } from './pages/GamesPage';
import { LoginPage } from './pages/LoginPage';
import { WorkbenchPage } from './pages/WorkbenchPage';
import type { Game } from './types';

function readGameIdFromUrl(): string | null {
  return new URLSearchParams(window.location.search).get('game');
}

export function App() {
  const { user, loading, login, register, logout } = useAuth();
  const [selectedGame, setSelectedGame] = useState<Game | null>(null);
  const [restoringRoute, setRestoringRoute] = useState<boolean>(() => Boolean(readGameIdFromUrl()));

  const syncGameFromUrl = useCallback(async () => {
    const gid = readGameIdFromUrl();
    if (!gid) {
      setSelectedGame(null);
      setRestoringRoute(false);
      return;
    }
    setRestoringRoute(true);
    try {
      const g = await gamesApi.get(gid);
      setSelectedGame(g);
    } catch {
      window.history.replaceState({}, '', window.location.pathname);
      setSelectedGame(null);
    } finally {
      setRestoringRoute(false);
    }
  }, []);

  useEffect(() => {
    if (!loading && user) {
      void syncGameFromUrl();
    } else if (!loading && !user) {
      setRestoringRoute(false);
    }
  }, [loading, user, syncGameFromUrl]);

  useEffect(() => {
    const onPopState = () => {
      if (user) void syncGameFromUrl();
    };
    window.addEventListener('popstate', onPopState);
    return () => window.removeEventListener('popstate', onPopState);
  }, [user, syncGameFromUrl]);

  const handleSelectGame = useCallback((game: Game) => {
    const params = new URLSearchParams();
    params.set('game', game.id);
    if (game.default_conversation_id) {
      params.set('conv', game.default_conversation_id);
    }
    window.history.pushState({}, '', `?${params.toString()}`);
    setSelectedGame(game);
  }, []);

  const handleBackToLobby = useCallback(() => {
    window.history.pushState({}, '', window.location.pathname);
    setSelectedGame(null);
  }, []);

  if (loading || restoringRoute) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-zinc-950 text-zinc-500">
        <Loader2 className="h-6 w-6 animate-spin" />
      </div>
    );
  }

  if (!user) {
    return <LoginPage onLogin={login} onRegister={register} />;
  }

  if (selectedGame) {
    return <WorkbenchPage initialGame={selectedGame} onBack={handleBackToLobby} />;
  }

  return (
    <GamesPage
      user={user}
      onSelectGame={handleSelectGame}
      onLogout={() => {
        window.history.replaceState({}, '', window.location.pathname);
        setSelectedGame(null);
        void logout();
      }}
    />
  );
}

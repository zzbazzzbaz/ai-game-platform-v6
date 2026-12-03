import { Loader2 } from 'lucide-react';
import { useState } from 'react';
import { useAuth } from './hooks/useAuth';
import { GamesPage } from './pages/GamesPage';
import { LoginPage } from './pages/LoginPage';
import { WorkbenchPage } from './pages/WorkbenchPage';
import type { Game } from './types';

export function App() {
  const { user, loading, login, register, logout } = useAuth();
  const [selectedGame, setSelectedGame] = useState<Game | null>(null);

  if (loading) {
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
    return <WorkbenchPage initialGame={selectedGame} onBack={() => setSelectedGame(null)} />;
  }

  return (
    <GamesPage
      user={user}
      onSelectGame={setSelectedGame}
      onLogout={() => {
        setSelectedGame(null);
        void logout();
      }}
    />
  );
}

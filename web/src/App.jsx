import { lazy, useEffect, useMemo, useRef, useState } from 'react';
import { AnimatePresence, MotionConfig, motion } from 'motion/react';
import { BookOpen, WifiOff } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { apiCall } from './api/client';
import { useAuth } from './hooks/useAuth';
import { useGameSession } from './hooks/useGameSession';
import { useOnlineStatus } from './hooks/useOnlineStatus';
import AuthView from './views/AuthView';
import DashboardView from './views/DashboardView';
import GameView from './views/GameView';
import ScenarioBackdrop from './components/Common/ScenarioBackdrop';
import ThemeParticlesOverlay from './components/Common/ThemeParticlesOverlay';
import { EASE_OUT, LazyMount, MotionButton } from './components/Common/MotionPrimitives';
import { useScenarioTheme, useTheme } from './theme/ThemeProvider';
import { useUiPreferences } from './theme/UiPreferencesProvider';
import { resolveWeatherParticleKind } from './utils/calendarFormat';
import {
  clearOfflineChroniclesForUser,
  setShareModeOfflineDisabled,
} from './utils/offlineChronicleStore';

const OfflineChronicleModal = lazy(() => import('./components/Modals/OfflineChronicleModal'));

const PARTICLE_THEME_VARIANTS = {
  christmas: 'snow',
  sakura: 'sakura',
  sakura_night: 'sakura_night',
  midas: 'midas',
  royal_purple: 'royal_purple',
  halloween: 'halloween',
  cny: 'cny',
};

const Splash = ({ label }) => (
  <div className="flex h-full items-center justify-center p-4">
    <div className="hk-acrylic-pill px-6 py-4 flex items-center gap-3.5 hk-enter">
      <div className="h-6 w-6 rounded-full border-2 border-fantasy-accent/30 border-t-fantasy-accent animate-spin shrink-0" />
      <span className="hk-display text-sm text-gray-100">{label}</span>
    </div>
  </div>
);

function App() {
  const { t } = useTranslation();
  const isOnline = useOnlineStatus();
  const [isShareMode, setIsShareMode] = useState(false);
  const [authConfigLoaded, setAuthConfigLoaded] = useState(false);
  const [offlineReaderOpen, setOfflineReaderOpen] = useState(false);
  const {
    user,
    character,
    characters,
    characterLoaded,
    loading: authLoading,
    loginGuest,
    loginAccount,
    registerAccount,
    upgradeGuest,
    updateProfile,
    changePassword,
    deleteAccount,
    logout,
    createCharacter,
    switchCharacter,
    deleteCharacter,
    refreshCharacter,
    refreshCharacters,
    allocateStatPoint,
    respecAttributes,
  } = useAuth();

  const {
    session,
    setSession,
    replaceLoadedSession,
    pausedOnDashboard,
    loading: sessionLoading,
    processingTurn,
    pendingAction,
    cancellingTurn,
    lastSyncTimestamp,
    wsStatus,
    startSession,
    submitAction,
    cancelTurn,
    exitToDashboard,
    resumeSession,
    resumeSessionSlot,
    endSession,
    endSessionById,
    retryGeneration,
    rerollImage,
    rerollingImage,
    actionError,
    clearActionError,
    refreshSession,
  } = useGameSession(user, character);

  const isMountedRef = useRef(true);

  useEffect(() => {
    isMountedRef.current = true;
    return () => {
      isMountedRef.current = false;
    };
  }, []);

  useEffect(() => {
    const ctrl = new AbortController();
    apiCall('/api/auth/config', { signal: ctrl.signal })
      .then((cfg) => {
        if (!ctrl.signal.aborted && isMountedRef.current) {
          const shareActive = Boolean(cfg?.is_share_mode);
          setIsShareMode(shareActive);
          setShareModeOfflineDisabled(shareActive);
          setAuthConfigLoaded(true);
        }
      })
      .catch(() => {});
    return () => ctrl.abort();
  }, []);

  useEffect(() => {
    if (isShareMode && user?.user_id) {
      clearOfflineChroniclesForUser(user.user_id).catch(() => {});
    }
  }, [isShareMode, user?.user_id]);

  const authActions = useMemo(
    () => ({
      upgradeGuest,
      updateProfile,
      changePassword,
      deleteAccount,
      logout,
    }),
    [upgradeGuest, updateProfile, changePassword, deleteAccount, logout]
  );

  // Auto theme follows whichever scenario is in focus (active or paused session).
  useScenarioTheme(session);
  const { activeTheme } = useTheme();
  const { illustratedBackdrops, weatherAmbientParticles, reducedEffects } = useUiPreferences();

  const inGame = Boolean(user && !authLoading && session && !pausedOnDashboard && !sessionLoading);
  const hasActiveInGameWeatherParticles =
    Boolean(inGame && session && illustratedBackdrops && weatherAmbientParticles) &&
    resolveWeatherParticleKind(session, { weatherAmbientParticles }) !== 'none';

  let viewKey = 'game';
  let view = null;
  if (authLoading) {
    viewKey = 'splash';
    view = <Splash label="Loading..." />;
  } else if (!user) {
    viewKey = 'auth';
    view = (
      <AuthView
        loginAccount={loginAccount}
        registerAccount={registerAccount}
        loginGuest={loginGuest}
      />
    );
  } else if (sessionLoading && !session && !pausedOnDashboard) {
    viewKey = 'splash';
    view = <Splash label="Summoning Reality..." />;
  } else if (!session || pausedOnDashboard) {
    viewKey = 'dashboard';
    view = (
      <DashboardView
        user={user}
        character={character}
        characters={characters}
        characterLoaded={characterLoaded}
        logout={logout}
        authActions={authActions}
        createCharacter={createCharacter}
        switchCharacter={switchCharacter}
        deleteCharacter={deleteCharacter}
        startSession={startSession}
        activeSession={session}
        onResumeSession={resumeSession}
        onResumeSlot={resumeSessionSlot}
        onEndSession={endSession}
        onEndSlot={endSessionById}
        refreshCharacter={refreshCharacter}
        actionError={actionError}
        clearActionError={clearActionError}
        isShareMode={isShareMode}
        isOnline={isOnline}
        onOpenOfflineReader={() => setOfflineReaderOpen(true)}
        onSessionLoaded={(s) => {
          replaceLoadedSession(s);
          resumeSession();
        }}
        onSessionUpdated={(nextSess) => {
          if (nextSess) setSession(nextSess);
        }}
      />
    );
  } else if (sessionLoading) {
    viewKey = 'splash';
    view = <Splash label="Summoning Reality..." />;
  } else {
    viewKey = 'game';
    view = (
      <GameView
        user={user}
        authActions={authActions}
        character={character}
        refreshCharacter={refreshCharacter}
        refreshCharacters={refreshCharacters}
        allocateStatPoint={allocateStatPoint}
        respecAttributes={respecAttributes}
        session={session}
        setSession={setSession}
        replaceLoadedSession={replaceLoadedSession}
        refreshSession={refreshSession}
        lastSyncTimestamp={lastSyncTimestamp}
        wsStatus={wsStatus}
        processingTurn={processingTurn}
        pendingAction={pendingAction}
        cancellingTurn={cancellingTurn}
        submitAction={submitAction}
        cancelTurn={cancelTurn}
        exitToDashboard={exitToDashboard}
        endSession={endSession}
        retryGeneration={retryGeneration}
        rerollImage={rerollImage}
        rerollingImage={rerollingImage}
        actionError={actionError}
        clearActionError={clearActionError}
        leaveSession={logout}
        isShareMode={isShareMode}
        offlineCacheDisabled={isShareMode || !authConfigLoaded}
        isOnline={isOnline}
        onOpenOfflineReader={() => setOfflineReaderOpen(true)}
      />
    );
  }

  return (
    <MotionConfig reducedMotion={reducedEffects ? 'always' : 'user'}>
    <div className="relative h-full w-full overflow-hidden">
      <ScenarioBackdrop
        session={inGame ? session : null}
        isMenu={!inGame}
        activeTheme={activeTheme}
      />
      {!isOnline && user && (
        <div
          data-testid="offline-status-banner"
          role="status"
          className="fixed top-2 left-1/2 -translate-x-1/2 z-[65] max-w-[calc(100dvw-1.5rem)] hk-acrylic-pill px-3.5 py-1.5 border border-amber-500/50 bg-amber-950/85 text-amber-100 text-xs flex items-center gap-2.5 shadow-xl"
        >
          <WifiOff size={14} className="text-amber-300 shrink-0" />
          <span className="truncate font-medium">
            {t('offline.banner_text', 'Offline — Server unreachable')}
          </span>
          <MotionButton
            onClick={() => setOfflineReaderOpen(true)}
            className="px-2.5 py-0.5 rounded-full bg-amber-500/25 hover:bg-amber-500/40 border border-amber-400/50 text-amber-100 text-[11px] font-bold flex items-center gap-1 shrink-0"
          >
            <BookOpen size={11} />
            <span>{t('offline.open_reader', 'Offline Reader')}</span>
          </MotionButton>
        </div>
      )}
      <AnimatePresence mode="wait">
        <motion.div
          key={viewKey}
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.22, ease: EASE_OUT }}
          className="relative h-full w-full min-w-0"
        >
          {view}
        </motion.div>
      </AnimatePresence>
      {user && (
        <LazyMount open={offlineReaderOpen}>
          <OfflineChronicleModal
            isOpen={offlineReaderOpen}
            onClose={() => setOfflineReaderOpen(false)}
            userId={user?.user_id}
            isShareMode={isShareMode}
            isOnline={isOnline}
          />
        </LazyMount>
      )}
      {!reducedEffects && PARTICLE_THEME_VARIANTS[activeTheme] && !hasActiveInGameWeatherParticles && (
        <ThemeParticlesOverlay variant={PARTICLE_THEME_VARIANTS[activeTheme]} />
      )}
    </div>
    </MotionConfig>
  );
}

export default App;

import { lazy, useState, useEffect, useCallback, useRef } from 'react';
import {
  BookOpen,
  Bookmark,
  ChevronRight,
  Compass,
  Globe,
  LogOut,
  Play,
  Plus,
  Sliders,
  Sparkles,
  Users,
  X,
} from 'lucide-react';
import { apiCall } from '../api/client';
import { useTranslation } from 'react-i18next';
import LanguageSwitcher from '../components/Common/LanguageSwitcher';
import ThemeSwitcher from '../components/Common/ThemeSwitcher';
import BackdropSwitcher from '../components/Common/BackdropSwitcher';
import AcrylicModeSwitcher from '../components/Common/AcrylicModeSwitcher';
import HikayatLogoIcon from '../components/Common/HikayatLogoIcon';
import GuestNudgeBanner from '../components/Common/GuestNudgeBanner';
import ConfirmDialog from '../components/Common/ConfirmDialog';
import { AcrylicPanel, LazyMount, MotionButton } from '../components/Common/MotionPrimitives';
import {
  AdventuresSubModal,
  CharactersSubModal,
  MultiplayerSubModal,
} from '../components/Modals/MainMenuSubModals';
import { useSettings } from '../hooks/useSettings';
import { isValidSessionId } from '../utils/session';
import { ROSTER_LIMITS } from '../constants/inputBounds';

const SettingsModal = lazy(() => import('../components/Modals/SettingsModal'));
const CharacterCreatorModal = lazy(() => import('../components/Modals/CharacterCreatorModal'));
const EmbarkationModal = lazy(() => import('../components/Modals/EmbarkationModal'));

const formatJoinError = (err, t) => {
  if (!err) return null;
  const status = Number(err?.status || 0);
  const rawMsg = String(err?.message || '').trim();
  if (status === 400 || /already full/i.test(rawMsg)) {
    return t('coop.join_error_full', 'This adventure session is already full.');
  }
  if (status === 404) {
    return t('coop.join_error_invalid', 'This invite link or code is invalid or no longer active.');
  }
  if (status === 403) {
    return rawMsg || t('coop.join_error_forbidden', 'Cannot join this adventure session.');
  }
  return rawMsg || t('coop.join_error_generic', 'Could not join adventure.');
};

const DashboardView = ({
  user,
  character,
  characters,
  characterLoaded = true,
  logout,
  authActions = null,
  createCharacter,
  switchCharacter,
  deleteCharacter,
  startSession,
  joinSession,
  activeSession,
  onResumeSession,
  onResumeSlot,
  onEndSession,
  onEndSlot,
  refreshCharacter,
  actionError,
  clearActionError,
  pendingJoinCode = null,
  clearPendingJoin = null,
  joiningPendingInvite = false,
  joinError = null,
  clearJoinError = null,
  sessionNotice = null,
  clearSessionNotice = null,
  onOpenOfflineReader = null,
  onSessionLoaded,
  onSessionUpdated = null,
}) => {
  const { t, i18n } = useTranslation();
  const activeUiLang = (i18n.resolvedLanguage || i18n.language || 'en').slice(0, 2);
  const [creatorOpen, setCreatorOpen] = useState(false);
  const [embarkOpen, setEmbarkOpen] = useState(false);
  const [settingsModalOpen, setSettingsModalOpen] = useState(false);
  const [settingsInitialTab, setSettingsInitialTab] = useState('preferences');
  const [activeSubModal, setActiveSubModal] = useState(null); // null | 'adventures' | 'characters' | 'multiplayer'
  const autoOpenedCreatorForCodeRef = useRef(null);

  const openSettings = (tab = 'preferences') => {
    setSettingsInitialTab(tab);
    setSettingsModalOpen(true);
  };

  const [scenarios, setScenarios] = useState([]);
  const [availableTags, setAvailableTags] = useState([]);

  const [saves, setSaves] = useState([]);
  const [loadingSaves, setLoadingSaves] = useState(false);
  const [selectedSlot, setSelectedSlot] = useState(1);
  const [characterSessions, setCharacterSessions] = useState([]);
  const [loadingSessions, setLoadingSessions] = useState(false);

  const [lobbies, setLobbies] = useState([]);
  const [loadingLobbies, setLoadingLobbies] = useState(false);
  const [joinCode, setJoinCode] = useState('');
  const [confirmState, setConfirmState] = useState(null); // { mode: 'delete_save' | 'end_session', target }
  const [confirmBusy, setConfirmBusy] = useState(false);
  const [dashboardError, setDashboardError] = useState(null);
  const lobbiesAbortRef = useRef(null);
  const savesAbortRef = useRef(null);
  const sessionsAbortRef = useRef(null);

  const settings = useSettings(user?.user_id);

  const fetchLobbies = useCallback((externalSignal = null) => {
    if (lobbiesAbortRef.current) {
      lobbiesAbortRef.current.abort();
    }
    const ctrl = new AbortController();
    lobbiesAbortRef.current = ctrl;
    if (externalSignal) {
      if (externalSignal.aborted) ctrl.abort();
      else externalSignal.addEventListener('abort', () => ctrl.abort(), { once: true });
    }
    setLoadingLobbies(true);
    apiCall('/api/adventure/lobbies', { signal: ctrl.signal })
      .then((data) => {
        if (!ctrl.signal.aborted) {
          setLobbies(data.lobbies || []);
        }
      })
      .catch((err) => {
        if (err?.isUserAbort || err?.name === 'AbortError' || ctrl.signal.aborted) return;
        setDashboardError(err?.message || 'Failed to load multiplayer lobbies.');
      })
      .finally(() => {
        if (lobbiesAbortRef.current === ctrl) {
          lobbiesAbortRef.current = null;
          setLoadingLobbies(false);
        }
      });
  }, []);

  const fetchSaves = useCallback((externalSignal = null) => {
    if (savesAbortRef.current) {
      savesAbortRef.current.abort();
      savesAbortRef.current = null;
    }
    if (!user?.user_id || !character?.id) {
      setSaves([]);
      setLoadingSaves(false);
      return;
    }
    const ctrl = new AbortController();
    savesAbortRef.current = ctrl;
    if (externalSignal) {
      if (externalSignal.aborted) ctrl.abort();
      else externalSignal.addEventListener('abort', () => ctrl.abort(), { once: true });
    }
    setLoadingSaves(true);
    apiCall(`/api/saves/${user.user_id}`, { signal: ctrl.signal })
      .then((data) => {
        if (!ctrl.signal.aborted) {
          setSaves(data.saves || []);
        }
      })
      .catch((err) => {
        if (err?.isUserAbort || err?.name === 'AbortError' || ctrl.signal.aborted) return;
        setDashboardError(err?.message || 'Failed to load saved checkpoints.');
      })
      .finally(() => {
        if (savesAbortRef.current === ctrl) {
          savesAbortRef.current = null;
          setLoadingSaves(false);
        }
      });
  }, [user?.user_id, character?.id]);

  const fetchCharacterSessions = useCallback((externalSignal = null) => {
    if (sessionsAbortRef.current) {
      sessionsAbortRef.current.abort();
      sessionsAbortRef.current = null;
    }
    if (!character?.id) {
      setCharacterSessions([]);
      setLoadingSessions(false);
      return;
    }
    const ctrl = new AbortController();
    sessionsAbortRef.current = ctrl;
    if (externalSignal) {
      if (externalSignal.aborted) ctrl.abort();
      else externalSignal.addEventListener('abort', () => ctrl.abort(), { once: true });
    }
    setLoadingSessions(true);
    apiCall(`/api/adventure/character-sessions/${character.id}`, { signal: ctrl.signal })
      .then((data) => {
        if (!ctrl.signal.aborted) {
          setCharacterSessions(data.sessions || []);
        }
      })
      .catch((err) => {
        if (err?.isUserAbort || err?.name === 'AbortError' || ctrl.signal.aborted) return;
        console.error('Failed to fetch character sessions:', err);
        setDashboardError(err?.message || 'Failed to load character sessions.');
      })
      .finally(() => {
        if (sessionsAbortRef.current === ctrl) {
          sessionsAbortRef.current = null;
          setLoadingSessions(false);
        }
      });
  }, [character?.id]);

  useEffect(() => {
    const ctrl = new AbortController();
    apiCall(`/api/scenarios?lang=${encodeURIComponent(activeUiLang)}`, { signal: ctrl.signal })
      .then((data) => {
        if (ctrl.signal.aborted) return;
        const list =
          data.scenario_list ||
          (Array.isArray(data.scenarios) ? data.scenarios : []);
        if (list.length > 0) setScenarios(list);
      })
      .catch((err) => {
        if (err?.isUserAbort || err?.name === 'AbortError' || ctrl.signal.aborted) return;
        setDashboardError(err?.message || 'Failed to load scenarios catalog.');
      });

    apiCall(`/api/genres?lang=${encodeURIComponent(activeUiLang)}`, { signal: ctrl.signal })
      .then((data) => {
        if (ctrl.signal.aborted) return;
        const list =
          data.genre_list ||
          data.tag_list ||
          (Array.isArray(data.genres)
            ? data.genres
            : Object.entries(data.genres || {}).map(([key, val]) => ({
                key,
                ...val,
              })));
        if (list.length > 0) setAvailableTags(list);
      })
      .catch((err) => {
        if (err?.isUserAbort || err?.name === 'AbortError' || ctrl.signal.aborted) return;
        setDashboardError(err?.message || 'Failed to load genres catalog.');
      });

    fetchLobbies(ctrl.signal);
    return () => {
      ctrl.abort();
    };
  }, [fetchLobbies, activeUiLang]);

  useEffect(() => {
    const ctrl = new AbortController();
    fetchSaves(ctrl.signal);
    fetchCharacterSessions(ctrl.signal);
    return () => {
      ctrl.abort();
    };
  }, [fetchSaves, fetchCharacterSessions, character?.id]);

  useEffect(() => {
    if (
      pendingJoinCode &&
      characterLoaded &&
      !character &&
      autoOpenedCreatorForCodeRef.current !== pendingJoinCode
    ) {
      autoOpenedCreatorForCodeRef.current = pendingJoinCode;
      setCreatorOpen(true);
    }
  }, [pendingJoinCode, characterLoaded, character]);

  const handleEmbark = async (config) => {
    const rawScen = config?.scenario;
    const safeScen =
      rawScen &&
      !['none', 'null', 'undefined'].includes(
        String(rawScen).trim().toLowerCase()
      )
        ? rawScen
        : 'fantasy';
    try {
      await startSession(safeScen, config.mode, {
        ...config,
        scenario: safeScen,
        tags: config.tags,
        capacity: config.mode === 'solo' ? 1 : 4,
        is_public: config.mode !== 'solo' ? Boolean(config.is_public) : false,
        slot: config.slot || selectedSlot || 1,
        character_id: character?.id,
      });
      if (refreshCharacter) {
        await refreshCharacter();
      }
    } catch (err) {
      console.error('Failed to embark from dashboard:', err);
    }
  };

  const handleJoinSession = async (code) => {
    setDashboardError(null);
    if (clearJoinError) clearJoinError();
    try {
      await joinSession(code);
    } catch (err) {
      setDashboardError(formatJoinError(err, t));
    }
  };

  const handleLoadSave = async (slotName) => {
    try {
      const res = await apiCall('/api/saves/load', {
        method: 'POST',
        body: JSON.stringify({ user_id: user.user_id, slot_name: slotName }),
      });
      if (res.session || res.loaded) {
        if (onSessionLoaded) onSessionLoaded(res.session || res.loaded);
      }
    } catch (e) {
      console.error('Failed to load save', e);
      setDashboardError(e?.message || 'Failed to load checkpoint.');
    }
  };

  const handleDeleteSave = (slotName, e) => {
    if (e?.stopPropagation) e.stopPropagation();
    setConfirmState({ mode: 'delete_save', target: slotName });
  };

  const handleDeleteCharacter = (charOrId) => {
    const target =
      typeof charOrId === 'object' && charOrId !== null
        ? charOrId
        : (characters || []).find((ch) => String(ch.id) === String(charOrId)) || {
            id: charOrId,
            name: '',
          };
    setConfirmState({ mode: 'delete_character', target });
  };

  const handleResume = (sess) => {
    if (onResumeSlot) {
      onResumeSlot(sess);
    } else if (onResumeSession) {
      onResumeSession();
    }
  };

  const handleEnd = (sessId, e) => {
    if (e?.stopPropagation) e.stopPropagation();
    setConfirmState({ mode: 'end_session', target: sessId });
  };

  const handleConfirmDialog = async () => {
    if (!confirmState || confirmBusy) return;
    setConfirmBusy(true);
    try {
      if (confirmState.mode === 'delete_save') {
        await apiCall(
          `/api/saves/${user.user_id}/${encodeURIComponent(confirmState.target)}`,
          { method: 'DELETE' }
        );
        fetchSaves();
      } else if (confirmState.mode === 'delete_character') {
        await deleteCharacter(confirmState.target?.id ?? confirmState.target);
        fetchCharacterSessions();
      } else if (confirmState.mode === 'end_session') {
        if (onEndSlot) {
          await onEndSlot(confirmState.target);
        } else if (onEndSession) {
          await onEndSession();
        }
        fetchCharacterSessions();
      }
      setConfirmState(null);
      setDashboardError(null);
    } catch (err) {
      console.error('Failed to perform confirmed action:', err);
      setDashboardError(err?.message || 'Failed to complete requested action.');
    } finally {
      setConfirmBusy(false);
    }
  };

  const slots = Array.from({ length: ROSTER_LIMITS.MAX_ACTIVE_SESSION_SLOTS }, (_, idx) => {
    const slotNum = idx + 1;
    let found = (characterSessions || []).find(
      (s) => Number(s.slot) === slotNum
    );
    if (
      !found &&
      activeSession &&
      isValidSessionId(activeSession.id) &&
      (!activeSession.character_id ||
        !character?.id ||
        String(activeSession.character_id) === String(character.id)) &&
      (Number(activeSession.slot) === slotNum ||
        (slotNum === 1 &&
          !(Number(activeSession.slot) >= 1 && Number(activeSession.slot) <= ROSTER_LIMITS.MAX_ACTIVE_SESSION_SLOTS) &&
          !characterSessions.some((s) => s.id === activeSession.id)))
    ) {
      found = activeSession;
    }
    if (found) {
      return { type: 'active', data: found, slotNum };
    }
    return { type: 'empty', slotNum };
  });

  const unassigned = (characterSessions || []).filter(
    (s) => !s.slot || s.slot < 1 || s.slot > ROSTER_LIMITS.MAX_ACTIVE_SESSION_SLOTS
  );
  if (unassigned.length > 0) {
    let uIdx = 0;
    for (let i = 0; i < slots.length && uIdx < unassigned.length; i++) {
      if (slots[i].type === 'empty') {
        slots[i] = { type: 'active', data: unassigned[uIdx], slotNum: i + 1 };
        uIdx++;
      }
    }
  }

  const activeSlots = slots.filter((s) => s.type === 'active');
  const emptySlots = slots.filter((s) => s.type === 'empty');
  const primaryResumeSlot =
    activeSlots.find((s) => activeSession && s.data?.id === activeSession.id)
      ?.data ||
    activeSlots[0]?.data ||
    null;
  const firstEmptySlotNum = emptySlots[0]?.slotNum || null;

  const statPreview = character
    ? [
        { label: 'STR', val: character.str_ ?? character.str ?? 1 },
        { label: 'PER', val: character.per_ ?? character.per ?? 1 },
        { label: 'END', val: character.end_ ?? character.end ?? 1 },
        { label: 'CHA', val: character.cha ?? 1 },
        { label: 'INT', val: character.int_ ?? character.int ?? 1 },
        { label: 'AGI', val: character.agi ?? 1 },
        { label: 'LUK', val: character.luk ?? 1 },
      ]
    : [];

  const selectCharacter = async (c) => {
    await switchCharacter(c.id);
  };

  const handleStartNewAdventure = () => {
    if (!character) {
      setCreatorOpen(true);
      return;
    }
    if (firstEmptySlotNum) {
      setSelectedSlot(firstEmptySlotNum);
      setEmbarkOpen(true);
      return;
    }
    setActiveSubModal('adventures');
  };

  const primaryResumeLabel =
    primaryResumeSlot?.scene_title ||
    primaryResumeSlot?.scenario_display_name ||
    primaryResumeSlot?.scenario ||
    '';

  const displayedError = actionError || dashboardError || formatJoinError(joinError, t);
  const displayedNotice = sessionNotice
    ? sessionNotice.type === 'kicked'
      ? sessionNotice.message ||
        t('coop.kicked_notice', 'You were removed from the co-op session by the host.')
      : sessionNotice.message || t('coop.left_notice', 'You left the co-op adventure.')
    : null;

  return (
    <div className="h-full w-full overflow-y-auto overflow-x-clip custom-scrollbar text-gray-100 font-sans relative flex flex-col items-center px-4 py-16">
      {/* Top-right floating acrylic utility pill */}
      <div className="fixed top-3 right-3 z-20 hk-acrylic-pill px-2 py-1 flex items-center gap-0.5 max-w-[calc(100dvw-1.5rem)]">
        <span className="hidden sm:inline-flex hk-chip mr-1 max-w-[140px] truncate">
          {user?.display_name ||
            user?.username ||
            t('dashboard.guest', 'Guest')}
        </span>
        <ThemeSwitcher compact />
        <BackdropSwitcher isMenu />
        <AcrylicModeSwitcher />
        <LanguageSwitcher settingsHook={settings} />
      </div>

      {/* Centered Title + Vertical Main Menu Stack */}
      <main className="my-auto w-full max-w-[26rem] flex flex-col items-center min-w-0">
        {displayedError && (
          <div
            role="alert"
            className="w-full mb-3 hk-acrylic-pill border-red-500/50 bg-red-950/75 px-3.5 py-2.5 flex items-center justify-between gap-2 text-xs text-red-200"
          >
            <div className="flex items-center gap-2 min-w-0">
              <span className="text-red-400 font-bold shrink-0">
                {t('common.error', 'Error')}:
              </span>
              <span className="break-words min-w-0">{displayedError}</span>
            </div>
            {(clearActionError || dashboardError || clearJoinError) && (
              <MotionButton
                onClick={() => {
                  setDashboardError(null);
                  if (clearActionError) clearActionError();
                  if (clearJoinError) clearJoinError();
                }}
                aria-label={t('common.close', 'Close')}
                className="hk-icon-btn h-7 min-w-7 text-gray-300 hover:text-white shrink-0"
              >
                <X size={14} />
              </MotionButton>
            )}
          </div>
        )}

        {displayedNotice && (
          <div
            role="status"
            className="w-full mb-3 hk-acrylic-pill border-amber-500/45 bg-amber-950/60 px-3.5 py-2.5 flex items-center justify-between gap-2 text-xs text-amber-100"
          >
            <span className="break-words min-w-0">{displayedNotice}</span>
            {clearSessionNotice && (
              <MotionButton
                onClick={clearSessionNotice}
                aria-label={t('common.close', 'Close')}
                className="hk-icon-btn h-7 min-w-7 text-amber-200 hover:text-white shrink-0"
              >
                <X size={14} />
              </MotionButton>
            )}
          </div>
        )}

        {pendingJoinCode && joiningPendingInvite && (
          <div
            role="status"
            className="w-full mb-3 hk-acrylic-pill border-fantasy-accent/45 bg-fantasy-accent/15 px-3.5 py-2.5 flex items-center gap-2 text-xs text-fantasy-accent"
          >
            <Globe size={14} className="shrink-0 animate-pulse" />
            <span className="break-words min-w-0">
              {t('coop.pending_join_joining', {
                code: pendingJoinCode,
                defaultValue: `Joining co-op adventure (${pendingJoinCode})...`,
              })}
            </span>
          </div>
        )}

        {pendingJoinCode && !joiningPendingInvite && characterLoaded && !character && (
          <div
            role="status"
            className="w-full mb-3 hk-acrylic-pill border-fantasy-accent/45 bg-fantasy-accent/15 px-3.5 py-2.5 flex items-center justify-between gap-2 text-xs text-gray-100"
          >
            <div className="min-w-0 flex-1">
              <span className="break-words text-fantasy-accent font-medium">
                {t('coop.pending_join_banner', {
                  code: pendingJoinCode,
                  defaultValue: `Co-op invite (${pendingJoinCode}) ready — create a character to join automatically.`,
                })}
              </span>
            </div>
            <div className="flex items-center gap-1 shrink-0">
              <MotionButton
                onClick={() => setCreatorOpen(true)}
                className="px-2.5 py-1 rounded-lg bg-fantasy-accent text-black font-bold text-[11px] hover:bg-amber-400 transition-colors"
              >
                {t('coop.pending_join_create_cta', 'Create Character')}
              </MotionButton>
              {clearPendingJoin && (
                <MotionButton
                  onClick={clearPendingJoin}
                  aria-label={t('common.close', 'Close')}
                  className="hk-icon-btn h-7 min-w-7 text-gray-300 hover:text-white"
                >
                  <X size={14} />
                </MotionButton>
              )}
            </div>
          </div>
        )}

        <GuestNudgeBanner
          user={user}
          onOpenAccountSettings={() => openSettings('account')}
          className="w-full mb-3"
        />

        {/* 1. Floating Acrylic Title Card */}
        <AcrylicPanel
          variant="panel"
          origin="top"
          className="w-full px-6 py-5 text-center"
        >
          <div className="grid place-items-center w-12 h-12 rounded-full bg-fantasy-accent/15 text-fantasy-accent border border-fantasy-accent/35 mx-auto mb-3">
            <HikayatLogoIcon size={24} />
          </div>
          <h1 className="hk-display text-3xl sm:text-4xl font-bold text-gray-50 truncate">
            {t('nav.title', 'Hikayat')}
          </h1>
          <p className="text-xs sm:text-sm text-gray-300 mt-1 text-balance">
            {t('dashboard.chronicles_console', 'Living Chronicles · Interactive RPG')}
          </p>

          <div className="hk-divider my-3.5" />

          {character ? (
            <MotionButton
              onClick={() => setActiveSubModal('characters')}
              className="hk-flat-row w-full justify-between text-left"
              title={t('dashboard.characters', 'Your Characters')}
            >
              <div className="flex items-center gap-2.5 min-w-0 flex-1">
                <span className="grid place-items-center w-8 h-8 rounded-full bg-fantasy-accent text-black text-xs font-bold shrink-0">
                  {(character.name || '?').charAt(0).toUpperCase()}
                </span>
                <div className="min-w-0 flex-1">
                  <div className="text-sm font-semibold text-gray-100 truncate">
                    {character.name}
                  </div>
                  <div className="text-[11px] text-gray-400 truncate">
                    {t('dashboard.level_short', 'Lv')} {character.level} ·{' '}
                    {character.char_class}
                  </div>
                </div>
              </div>
              <ChevronRight size={15} className="text-gray-400 shrink-0" />
            </MotionButton>
          ) : (
            <MotionButton
              onClick={() => setCreatorOpen(true)}
              className="hk-flat-row w-full justify-between text-left text-fantasy-accent"
            >
              <div className="flex items-center gap-2.5 min-w-0 flex-1">
                <span className="grid place-items-center w-8 h-8 rounded-full bg-fantasy-accent/15 text-fantasy-accent shrink-0">
                  <Sparkles size={15} />
                </span>
                <div className="min-w-0 flex-1">
                  <div className="text-sm font-semibold truncate">
                    {t('dashboard.no_active_character', 'No character selected')}
                  </div>
                  <div className="text-[11px] text-gray-400 truncate">
                    {t('dashboard.create_character', 'New Character')}
                  </div>
                </div>
              </div>
              <Plus size={15} className="shrink-0" />
            </MotionButton>
          )}
        </AcrylicPanel>

        {/* 2. Floating Acrylic Vertical Menu Card */}
        <AcrylicPanel
          variant="panel"
          origin="bottom"
          className="w-full mt-4 p-2.5 sm:p-3 space-y-0.5"
        >
          {character && primaryResumeSlot && (
            <MotionButton
              onClick={() => handleResume(primaryResumeSlot)}
              className="hk-flat-row w-full justify-between text-left bg-fantasy-accent/15 hover:bg-fantasy-accent/25 text-fantasy-accent"
            >
              <div className="flex items-center gap-3 min-w-0 flex-1">
                <span className="grid place-items-center w-8 h-8 rounded-lg bg-fantasy-accent text-black shrink-0">
                  <Play size={14} className="fill-current" />
                </span>
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-1.5 text-sm font-semibold">
                    <span className="truncate">
                      {t('dashboard.continue_adventure', 'Resume Adventure')}
                    </span>
                    <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse shrink-0" />
                  </div>
                  {primaryResumeLabel && (
                    <div className="text-[11px] text-gray-300 truncate">
                      {primaryResumeLabel}
                    </div>
                  )}
                </div>
              </div>
              <ChevronRight size={16} className="shrink-0 opacity-80" />
            </MotionButton>
          )}

          <MotionButton
            onClick={handleStartNewAdventure}
            className="hk-flat-row w-full justify-between text-left text-gray-100"
          >
            <div className="flex items-center gap-3 min-w-0 flex-1">
              <Compass size={17} className="text-fantasy-accent shrink-0" />
              <span className="text-sm font-medium truncate">
                {t('dashboard.new_adventure', 'New Adventure')}
              </span>
            </div>
            <Plus size={15} className="text-gray-400 shrink-0" />
          </MotionButton>

          <MotionButton
            onClick={() => setActiveSubModal('adventures')}
            className="hk-flat-row w-full justify-between text-left text-gray-100"
          >
            <div className="flex items-center gap-3 min-w-0 flex-1">
              <Bookmark size={17} className="text-fantasy-accent shrink-0" />
              <span className="text-sm font-medium truncate">
                {t('dashboard.adventures_and_saves', 'Adventures & Saves')}
              </span>
            </div>
            <div className="flex items-center gap-1.5 shrink-0">
              <span className="hk-chip tabular-nums">
                {activeSlots.length}/{ROSTER_LIMITS.MAX_ACTIVE_SESSION_SLOTS}
              </span>
              {saves.length > 0 && (
                <span className="hk-chip hk-chip-accent tabular-nums">
                  {saves.length}
                </span>
              )}
            </div>
          </MotionButton>

          <MotionButton
            onClick={() => setActiveSubModal('characters')}
            className="hk-flat-row w-full justify-between text-left text-gray-100"
          >
            <div className="flex items-center gap-3 min-w-0 flex-1">
              <Users size={17} className="text-fantasy-accent shrink-0" />
              <span className="text-sm font-medium truncate">
                {t('dashboard.characters', 'Your Characters')}
              </span>
            </div>
            <span className="hk-chip tabular-nums shrink-0">
              {characters.length}/{ROSTER_LIMITS.MAX_CHARACTERS_PER_USER}
            </span>
          </MotionButton>

          <MotionButton
            onClick={() => setActiveSubModal('multiplayer')}
            className="hk-flat-row w-full justify-between text-left text-gray-100"
          >
            <div className="flex items-center gap-3 min-w-0 flex-1">
              <Globe size={17} className="text-fantasy-accent shrink-0" />
              <span className="text-sm font-medium truncate">
                {t('dashboard.multiplayer', 'Multiplayer')}
              </span>
            </div>
            {lobbies.length > 0 && (
              <span className="hk-chip hk-chip-accent tabular-nums shrink-0">
                {lobbies.length}
              </span>
            )}
          </MotionButton>

          <div className="hk-divider my-1.5" />

          {onOpenOfflineReader && (
            <MotionButton
              onClick={onOpenOfflineReader}
              className="hk-flat-row w-full justify-between text-left text-gray-200"
            >
              <div className="flex items-center gap-3 min-w-0 flex-1">
                <BookOpen size={17} className="text-fantasy-accent shrink-0" />
                <span className="text-sm font-medium truncate">
                  {t('offline.reader_title', 'Offline Chronicle Reader')}
                </span>
              </div>
              <ChevronRight size={15} className="text-gray-400 shrink-0" />
            </MotionButton>
          )}

          <MotionButton
            onClick={() => openSettings('preferences')}
            className="hk-flat-row w-full justify-between text-left text-gray-200"
          >
            <div className="flex items-center gap-3 min-w-0 flex-1">
              <Sliders size={17} className="text-gray-400 shrink-0" />
              <span className="text-sm font-medium truncate">
                {t('nav.settings', 'Settings')}
              </span>
            </div>
          </MotionButton>

          <MotionButton
            onClick={logout}
            className="hk-flat-row w-full justify-between text-left text-red-400 hover:bg-red-500/10"
          >
            <div className="flex items-center gap-3 min-w-0 flex-1">
              <LogOut size={17} className="shrink-0" />
              <span className="text-sm font-medium truncate">
                {t('dashboard.logout', 'Log Out')}
              </span>
            </div>
          </MotionButton>
        </AcrylicPanel>
      </main>

      {/* Main Menu Sub-Modals */}
      <AdventuresSubModal
        isOpen={activeSubModal === 'adventures'}
        onClose={() => setActiveSubModal(null)}
        character={character}
        activeSlots={activeSlots}
        emptySlots={emptySlots}
        saves={saves}
        loadingSaves={loadingSaves}
        loadingSessions={loadingSessions}
        onResume={handleResume}
        onEnd={handleEnd}
        onStartSlot={(slotNum) => {
          setSelectedSlot(slotNum);
          setEmbarkOpen(true);
        }}
        onLoadSave={handleLoadSave}
        onDeleteSave={handleDeleteSave}
      />

      <CharactersSubModal
        isOpen={activeSubModal === 'characters'}
        onClose={() => setActiveSubModal(null)}
        character={character}
        characters={characters}
        statPreview={statPreview}
        onSelectCharacter={selectCharacter}
        onDeleteCharacter={handleDeleteCharacter}
        onResumeSession={onResumeSession}
        onOpenCreator={() => setCreatorOpen(true)}
      />

      <MultiplayerSubModal
        isOpen={activeSubModal === 'multiplayer'}
        onClose={() => setActiveSubModal(null)}
        lobbies={lobbies}
        loadingLobbies={loadingLobbies}
        joinCode={joinCode}
        setJoinCode={setJoinCode}
        onRefreshLobbies={fetchLobbies}
        onJoinSession={handleJoinSession}
      />

      <LazyMount open={creatorOpen}>
        <CharacterCreatorModal
          isOpen={creatorOpen}
          onClose={() => setCreatorOpen(false)}
          onCreateCharacter={createCharacter}
          seasonLength={settings?.settings?.season_length || 21}
        />
      </LazyMount>

      <LazyMount open={embarkOpen}>
        <EmbarkationModal
          isOpen={embarkOpen}
          onClose={() => setEmbarkOpen(false)}
          character={character}
          scenarios={scenarios}
          availableTags={availableTags}
          targetSlot={selectedSlot}
          onEmbark={handleEmbark}
        />
      </LazyMount>

      <LazyMount open={settingsModalOpen}>
        <SettingsModal
          isOpen={settingsModalOpen}
          onClose={() => setSettingsModalOpen(false)}
          settingsHook={settings}
          user={user}
          session={activeSession}
          character={character}
          initialTab={settingsInitialTab}
          authActions={authActions}
          onRefreshCharacter={refreshCharacter}
          onSessionUpdated={(nextSess) => {
            if (typeof onSessionUpdated === 'function') {
              onSessionUpdated(nextSess);
            }
            fetchCharacterSessions();
          }}
        />
      </LazyMount>

      <ConfirmDialog
        isOpen={Boolean(confirmState)}
        onClose={() => setConfirmState(null)}
        onConfirm={handleConfirmDialog}
        busy={confirmBusy}
        tone="danger"
        title={
          confirmState?.mode === 'delete_save'
            ? t('dashboard.confirm_delete_save_title', 'Delete Checkpoint?')
            : confirmState?.mode === 'delete_character'
              ? t('dashboard.confirm_delete_char_title', 'Delete Character?')
              : t('dashboard.confirm_end_session_title', 'End Adventure Session?')
        }
        message={
          confirmState?.mode === 'delete_save'
            ? t('dashboard.confirm_delete_save_msg', {
                slot: confirmState?.target || '',
                defaultValue: `Delete checkpoint "${confirmState?.target || ''}"?`,
              })
            : confirmState?.mode === 'delete_character'
              ? t('dashboard.confirm_delete_char_msg', {
                  name: confirmState?.target?.name || '',
                  defaultValue: `Permanently delete "${confirmState?.target?.name || ''}" and all associated adventure progress?`,
                })
              : t('dashboard.confirm_end_session', 'End this adventure session?')
        }
        confirmLabel={
          confirmState?.mode === 'delete_save' || confirmState?.mode === 'delete_character'
            ? t('saves.delete', 'Delete')
            : t('dashboard.end', 'End')
        }
      />
    </div>
  );
};

export default DashboardView;

import { lazy, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import {
  ArrowLeft,
  Bookmark,
  BookOpen,
  BookUser,
  ChevronDown,
  FlagOff,
  Flame,
  Focus,
  GraduationCap,
  History,
  LogOut,
  Package,
  ScrollText,
  Search,
  Sliders,
  User,
  Users,
  Volume2,
  VolumeX,
  X,
  Zap,
} from 'lucide-react';
import { AnimatePresence, motion, useReducedMotion } from 'motion/react';
import { useTranslation } from 'react-i18next';
import NpcProfileSideCard from '../components/Sidebar/contacts/NpcProfileSideCard';
import {
  LatestOutcomeCard,
  PresentNpcsCard,
  SceneStatusCard,
} from '../components/Sidebar/WorldOutcomeSidebar';
import CombatEncounterRailCard from '../components/Sidebar/outcome/CombatEncounterRailCard';
import StoryFeed from '../components/StoryFeed/StoryFeed';
import { getOutcomeTierTheme } from '../components/StoryFeed/HistoryCard';
import ActionPanel from '../components/ActionPanel/ActionPanel';
import DebugSandboxPanel from '../components/Sidebar/debug/DebugSandboxPanel';
import TacticalActionDock from '../components/Sidebar/TacticalActionDock';
import PhoneNotificationToast, {
  detectNewPhoneNotifications,
} from '../components/Phone/PhoneNotificationToast';
import LanguageSwitcher from '../components/Common/LanguageSwitcher';
import ThemeSwitcher from '../components/Common/ThemeSwitcher';
import BackdropSwitcher from '../components/Common/BackdropSwitcher';
import AcrylicModeSwitcher from '../components/Common/AcrylicModeSwitcher';
import GuestNudgeBanner from '../components/Common/GuestNudgeBanner';
import {
  AcrylicPanel,
  CollapsibleSection,
  EASE_OUT,
  LazyMount,
  MotionButton,
  SPRING_PANEL,
} from '../components/Common/MotionPrimitives';
import { useGameHotkeys } from '../hooks/useGameHotkeys';
import { useMediaQuery } from '../hooks/useMediaQuery';
import { useInventory } from '../hooks/useInventory';
import { useCodex } from '../hooks/useCodex';
import { usePhone } from '../hooks/usePhone';
import { useSettings } from '../hooks/useSettings';
import { useTabTurnNotification } from '../hooks/useTabTurnNotification';
import { useUiPreferences } from '../theme/UiPreferencesProvider';
import { useStreamingSelector } from '../context/StreamingContext';
import { useGameViewUiState } from '../hooks/useGameViewUiState';
import { useGameTurnActions } from '../hooks/useGameTurnActions';
import { buildProseEntityIndex } from '../utils/proseEntityLinker';
import { resolveLocalizedDeviceName } from '../utils/phoneDevice';
import { playSfx, unlockAudio } from '../utils/audioEngine';
import {
  getSpeechState,
  isSpeechSupported,
  speakQueueFrom,
  speakTurn,
  stopSpeech,
  subscribeSpeechState,
} from '../utils/speechNarrator';
import { extractTurnOutcomes } from '../utils/turnOutcomes';
import { saveOfflineChronicle } from '../utils/offlineChronicleStore';
import { sendBackgroundNotification } from '../utils/webNotifications';
import { isAnomalousScenarioKey, isValidSessionId } from '../utils/session';
import { resolveSceneNpcProfile } from '../utils/npcProfile';
import {
  computeSeasonArrivalToastUpdate,
  formatSeasonLabel,
  getFestivalBadgeMeta,
  getSeasonMeta,
  resolveLocalizedFestivalSummary,
  resolveLocalizedFestivalTitle,
} from '../utils/calendarFormat';
import GameTopLeftControls from './GameTopLeftControls';
import GameLeftDrawerContent from './GameLeftDrawerContent';
import GameHeaderBar, { HeaderHamburgerMenu } from './GameHeaderBar';
import GameViewModals from './GameViewModals';

const DockedPhoneModal = lazy(() => import('../components/Phone/PhoneModal'));

export { computeSeasonArrivalToastUpdate };

const GameView = ({
  user,
  authActions = null,
  character,
  refreshCharacter,
  refreshCharacters = null,
  allocateStatPoint,
  respecAttributes = null,
  session,
  setSession,
  replaceLoadedSession = null,
  refreshSession,
  lastSyncTimestamp,
  wsStatus = 'idle',
  processingTurn,
  pendingAction,
  isStreaming: isStreamingProp = undefined,
  isThinking: isThinkingProp = undefined,
  cancellingTurn = false,
  streamingNarrative: streamingNarrativeProp = undefined,
  streamingState: streamingStateProp = undefined,
  submitAction,
  cancelTurn = null,
  exitToDashboard,
  endSession,
  retryGeneration,
  rerollImage,
  rerollingImage,
  actionError,
  clearActionError,
  leaveSession,
  isShareMode = false,
  offlineCacheDisabled = false,
  onOpenOfflineReader = null,
}) => {
  const { t, i18n } = useTranslation();
  const storeIsStreaming = useStreamingSelector((s) => s.isStreaming);
  const isStreaming =
    isStreamingProp !== undefined ? Boolean(isStreamingProp) : storeIsStreaming;
  const reducedMotion = useReducedMotion();
  const isDesktop = useMediaQuery('(min-width: 1280px)');
  const isUltrawide = useMediaQuery('(min-width: 1536px)');
  const isTabletLandscape = useMediaQuery(
    '(min-width: 768px) and (min-height: 500px) and (orientation: landscape)'
  );
  const {
    hud,
    clockFormat,
    readingMode,
    setReadingMode,
    acrylicMode,
    cycleAcrylicMode,
    hudLayoutStyle,
    rollRevealAnimation,
    proseEntityLinks,
    hotkeysEnabled,
    phonePrefs,
    setPhonePref,
    sfxEnabled,
    toggleSfxEnabled,
    ttsVoiceUri,
    ttsRate,
    ttsPitch,
    ttsAutoRead,
    notificationsEnabled,
    notificationPreviews,
    toggleLeftPanel,
    setHudField,
    toggleHudField,
  } = useUiPreferences();

  const [phoneToasts, setPhoneToasts] = useState([]);
  const [seasonArrivalToast, setSeasonArrivalToast] = useState(null);
  const [combatPreviewPriority, setCombatPreviewPriority] = useState(null);
  const seasonToastSeenRef = useRef(new Set());
  const lastSeasonToastMetaRef = useRef({ sid: null, turn: -1, day: -1 });
  const seasonToastTimerRef = useRef(null);
  const [speechState, setSpeechState] = useState(() => getSpeechState());
  const actionPanelRef = useRef(null);

  const activeSessionIdRef = useRef(session?.id ?? null);
  activeSessionIdRef.current = session?.id ?? null;
  const handleSessionComfortPatch = useCallback(
    (patch) => {
      if (!patch || !setSession) return;
      const nextComfort = patch.weather_comfort;
      const nextConditions = patch.active_conditions;
      const nextClothing = patch.player_clothing_status;
      if (!nextComfort && !nextConditions && !nextClothing) return;
      const expectedSid = activeSessionIdRef.current;
      setSession((prev) => {
        if (!prev || (expectedSid != null && prev.id !== expectedSid)) return prev;
        return {
          ...prev,
          ...(nextComfort ? { weather_comfort: nextComfort } : {}),
          ...(nextConditions ? { active_conditions: nextConditions } : {}),
          ...(nextClothing ? { player_clothing_status: nextClothing } : {}),
        };
      });
    },
    [setSession]
  );

  const handleRespecAttributes = useCallback(
    async (sessionId = session?.id ?? null, characterId = character?.id ?? null) => {
      if (!respecAttributes) return null;
      const res = await respecAttributes(sessionId, characterId);
      if (res?.session_time && setSession) {
        const expectedSid = activeSessionIdRef.current;
        setSession((prev) => {
          if (!prev || (expectedSid != null && prev.id !== expectedSid)) return prev;
          return {
            ...prev,
            current_day: res.session_time.current_day ?? prev.current_day,
            current_minute: res.session_time.current_minute ?? prev.current_minute,
            consecutive_days_awake: res.session_time.consecutive_days_awake ?? prev.consecutive_days_awake,
            formatted_time: res.session_time.formatted_time ?? prev.formatted_time,
          };
        });
      }
      return res;
    },
    [respecAttributes, session?.id, character?.id, setSession]
  );

  const inventory = useInventory(user, session?.id ?? null, {
    onSessionPatch: handleSessionComfortPatch,
  });
  const codex = useCodex(session?.id, user, session, refreshSession);
  const phone = usePhone(session?.id, user);
  const settings = useSettings(user?.user_id);

  const inCombat = Boolean(
    session?.is_in_combat ||
      session?.in_combat ||
      session?.combat_state?.in_combat ||
      (session?.nearby_enemies || []).some((e) => e && (e.hp ?? 1) > 0) ||
      (session?.monsters || []).some((m) => m && (m.hp ?? 1) > 0)
  );

  useEffect(() => {
    if (!inCombat) {
      setCombatPreviewPriority(null);
    }
  }, [inCombat, session?.id]);

  const inSandboxRoom = Boolean(session?.in_combat_sim || session?.in_desire_room);
  const prevInSandboxRoomRef = useRef(inSandboxRoom);
  const isDesireActiveForDock = Boolean(
    session?.in_desire_room && session?.desire_room_state?.phase === 'active'
  );
  const prevDesireActiveRef = useRef(isDesireActiveForDock);
  useEffect(() => {
    const enteredSandbox = inSandboxRoom && !prevInSandboxRoomRef.current;
    const activatedDesire = isDesireActiveForDock && !prevDesireActiveRef.current;
    if (enteredSandbox || activatedDesire) {
      setHudField('debugDockCollapsed', false);
    }
    prevInSandboxRoomRef.current = inSandboxRoom;
    prevDesireActiveRef.current = isDesireActiveForDock;
  }, [inSandboxRoom, isDesireActiveForDock, setHudField]);

  const ui = useGameViewUiState({
    session,
    hud,
    setHudField,
    phone,
    phonePrefs,
    isDesktop,
    isUltrawide,
    inCombat,
    codex,
  });

  const prevSessionIdForRefreshRef = useRef(session?.id ?? null);
  const sidebarRefreshRef = useRef({
    refreshCharacter,
    refreshInventory: inventory.refreshInventory,
    refreshCodex: codex.refreshCodex,
    refreshPhone: phone.refreshPhone,
  });
  sidebarRefreshRef.current = {
    refreshCharacter,
    refreshInventory: inventory.refreshInventory,
    refreshCodex: codex.refreshCodex,
    refreshPhone: phone.refreshPhone,
  };

  useEffect(() => {
    const nextId = session?.id ?? null;
    if (prevSessionIdForRefreshRef.current === nextId) return;
    prevSessionIdForRefreshRef.current = nextId;
    if (isValidSessionId(nextId)) {
      sidebarRefreshRef.current.refreshCharacter();
      sidebarRefreshRef.current.refreshInventory();
    }
  }, [session?.id]);

  const prevSyncTimestampRef = useRef(lastSyncTimestamp);
  const phoneOpenForSyncRef = useRef(ui.phoneModalOpen);
  phoneOpenForSyncRef.current = ui.phoneModalOpen;
  const activeChatNpcForSyncRef = useRef(phone.activeChatNpc);
  activeChatNpcForSyncRef.current = phone.activeChatNpc;
  const loadChatMessagesForSyncRef = useRef(phone.loadChatMessages);
  loadChatMessagesForSyncRef.current = phone.loadChatMessages;

  useEffect(() => {
    if (lastSyncTimestamp <= 0 || prevSyncTimestampRef.current === lastSyncTimestamp) {
      return;
    }
    prevSyncTimestampRef.current = lastSyncTimestamp;
    sidebarRefreshRef.current.refreshCharacter();
    sidebarRefreshRef.current.refreshInventory();
    sidebarRefreshRef.current.refreshCodex();
    sidebarRefreshRef.current.refreshPhone();
    if (phoneOpenForSyncRef.current && activeChatNpcForSyncRef.current) {
      loadChatMessagesForSyncRef.current?.(activeChatNpcForSyncRef.current);
    }
  }, [lastSyncTimestamp]);

  const turnActions = useGameTurnActions({
    session,
    setSession,
    replaceLoadedSession,
    user,
    t,
    processingTurn,
    isStreaming,
    isPhoneBlocking: ui.isPhoneBlocking,
    submitAction,
    retryGeneration,
    endSession,
    sidebarRefreshRef,
  });
  const { handleAction } = turnActions;

  const chronicleTapestry =
    codex?.campaignSpine?.chronicle_tapestry || session?.chronicle_tapestry || null;

  const speechSupported = isSpeechSupported();
  const narrationLang =
    session?.narration_language ||
    settings.settings?.narration_language ||
    i18n.language ||
    'en';

  useEffect(() => subscribeSpeechState(setSpeechState), []);
  useEffect(() => () => { stopSpeech(); }, []);
  useEffect(() => { stopSpeech(); }, [session?.id]);

  const handleToggleReadAloudTurn = useCallback(
    (entry, turnKey) => {
      if (!speechSupported || !entry) return;
      unlockAudio();
      if (speechState.speakingTurnId === turnKey) {
        stopSpeech();
        return;
      }
      speakTurn(entry, {
        turnId: turnKey,
        lang: narrationLang,
        voiceUri: ttsVoiceUri,
        rate: ttsRate,
        pitch: ttsPitch,
      });
    },
    [speechSupported, speechState.speakingTurnId, narrationLang, ttsVoiceUri, ttsRate, ttsPitch]
  );

  const handlePlayAllTurns = useCallback(
    (rowsOrEntries, startIndex = 0, prefix = 'feed') => {
      if (!speechSupported || !Array.isArray(rowsOrEntries) || rowsOrEntries.length === 0) return;
      unlockAudio();
      speakQueueFrom(rowsOrEntries, startIndex, {
        getTurnId: (_entry, rawIdx) => `${prefix}-${session?.id ?? 's'}:${rawIdx}`,
        lang: narrationLang,
        voiceUri: ttsVoiceUri,
        rate: ttsRate,
        pitch: ttsPitch,
      });
    },
    [speechSupported, session?.id, narrationLang, ttsVoiceUri, ttsRate, ttsPitch]
  );

  const handleStopSpeech = useCallback(() => {
    stopSpeech();
  }, []);

  const tabNotificationCopy = useMemo(
    () => ({
      appTitle: t('nav.title', 'Hikayat'),
      turnReadyGeneric: t('notifications.turn_ready_generic', 'Your scene is ready'),
    }),
    [t]
  );

  useTabTurnNotification({
    session,
    userId: user?.user_id,
    processingTurn,
    isStreaming,
    lastSyncTimestamp,
    readyTitle: t('tab_notify.turn_ready', '✦ Turn Ready — Hikayat'),
    notificationsEnabled,
    notificationPreviews,
    notificationCopy: tabNotificationCopy,
  });

  const resolvedSceneNpcProfile = useMemo(
    () =>
      ui.inspectedSceneNpc
        ? resolveSceneNpcProfile(ui.inspectedSceneNpc, session, codex)
        : null,
    [ui.inspectedSceneNpc, session, codex]
  );

  const handleCharacterImported = useCallback(async () => {
    await refreshCharacters?.();
    await refreshCharacter?.();
  }, [refreshCharacters, refreshCharacter]);

  const activeQuestList = codex.quests || [];
  const hasAcademicMainQuest = Boolean(
    activeQuestList.find(
      (q) =>
        (q?.quest_type || '').toLowerCase() === 'academic main quest' &&
        q?.status === 'Active'
    )
  );
  const activeSideQuestCount = activeQuestList.filter((q) => {
    if (!q || q.status !== 'Active') return false;
    const qType = (q.quest_type || '').toLowerCase();
    const isStory =
      Boolean(q.is_story_quest) ||
      qType === 'story' ||
      qType === 'story quest' ||
      Boolean(
        codex.activeStoryQuest &&
          q.quest_id === codex.activeStoryQuest.quest_id
      );
    const isAcademicMain = qType === 'academic main quest';
    return !isStory && !isAcademicMain;
  }).length;
  const activeQuestCount =
    (codex.activeStoryQuest ? 1 : 0) +
    (hasAcademicMainQuest ? 1 : 0) +
    activeSideQuestCount;
  const personalContactsCount = (codex.contacts || []).filter(
    (c) => !c.is_dispatch_channel
  ).length;
  const contactsCount = personalContactsCount || null;
  const knownCharacterCount = (() => {
    const list = (codex.contacts || []).filter(
      (c) => !c.is_dispatch_channel && c.is_discovered !== false
    );
    const seen = new Set(
      list.map((c) => (c.name || '').toLowerCase().trim()).filter(Boolean)
    );
    let count = list.length;
    for (const p of codex.lorebook?.entities || []) {
      if (p?.entity_type !== 'person') continue;
      const pName = (p.name || '').toLowerCase().trim();
      const hasMet =
        p.is_discovered !== false &&
        Boolean(
          p.is_discovered ||
            p.relationship_score ||
            p.affinity ||
            p.last_in_person_ts
        );
      if (pName && !seen.has(pName) && hasMet) {
        seen.add(pName);
        count += 1;
      }
    }
    return count;
  })();
  const knownWorldCount =
    (codex.lorebook?.entities || []).filter((e) => e.is_discovered !== false)
      .length || null;
  const companionsCount = session?.party_npcs?.length || 0;

  const isAnomalous = isAnomalousScenarioKey(session?.scenario);
  const hasAcademics = Boolean(session?.academics_hud?.is_active);
  useEffect(() => {
    if (!isAnomalous && ui.activeUtilityTab === 'contracts') {
      ui.setActiveUtilityTab('hero');
    }
    if (!hasAcademics && ui.activeUtilityTab === 'academics') {
      ui.setActiveUtilityTab('hero');
    }
  }, [isAnomalous, hasAcademics, ui]);

  const contractsAlert = Boolean(
    session?.contracts_hud?.has_breach || session?.contracts_hud?.tithe_due_soon
  );
  const contractsUsed = Number(session?.contracts_hud?.slot_used || 0);
  const contractsCap = Number(session?.contracts_hud?.slot_capacity || 2);
  const contractsBadge = contractsAlert ? '!' : null;

  const utilityTabs = [
    {
      id: 'hero',
      label: t('nav.hero'),
      icon: User,
      badge: character?.pending_stat_points ? '!' : null,
    },
    {
      id: 'party',
      label: t('party.companions', 'Companions'),
      icon: Users,
      badge: companionsCount || null,
      headerBadge: `${companionsCount} / 2 ${t('party.companions', 'Companions')}`,
    },
    {
      id: 'inventory',
      label: t('nav.inventory'),
      icon: Package,
      badge: (inventory.items || []).filter((it) => !it?.equipped).length || null,
    },
    {
      id: 'quests',
      label: t('nav.quests'),
      icon: BookOpen,
      badge: activeQuestCount || null,
      headerBadge: `${activeQuestCount} ${t('quests.active', 'Active')}`,
    },
    {
      id: 'contacts',
      label: t('nav.contacts', 'Contacts'),
      icon: BookUser,
      badge: contactsCount,
      headerBadge: t('contacts.count', {
        count: personalContactsCount,
        defaultValue: `${personalContactsCount} Saved`,
      }),
    },
    {
      id: 'codex',
      label: t('nav.codex'),
      icon: BookOpen,
      badge: knownWorldCount,
      headerBadge: t('codex.npcs_count', {
        count: knownCharacterCount,
        defaultValue: `${knownCharacterCount} NPCs`,
      }),
    },
    ...(isAnomalous
      ? [
          {
            id: 'contracts',
            label: t('contracts.nav_label', 'Contracts'),
            icon: Flame,
            badge: contractsBadge,
            headerBadge: `${contractsUsed}/${contractsCap} ${t('contracts.slots_short', 'Slots')}`,
            alert: contractsAlert,
          },
        ]
      : []),
    ...(hasAcademics
      ? [
          {
            id: 'academics',
            label: t('nav.academics', 'Academics'),
            icon: GraduationCap,
            badge: session?.academics_hud?.is_exam_day
              ? '!'
              : session?.academics_hud?.player_letter || null,
            alert: Boolean(session?.academics_hud?.is_exam_day),
          },
        ]
      : []),
  ];

  const npcCount = Array.isArray(session?.current_npcs)
    ? session.current_npcs.length
    : 0;
  const isSmartphoneAvailable = Boolean(
    session?.smartphone_available ?? phone.phoneData?.is_supported ?? phone.phoneData?.supported ?? false
  );
  const cleanDeviceName = resolveLocalizedDeviceName(t, phone.branding, session);
  const unreadDmTotal = Object.values(phone.unreadDmCounts || {}).reduce(
    (sum, n) => sum + (Number(n) || 0),
    0
  );
  const unreadGossipTotal = Number(phone.unreadGossipCount || 0);
  const phoneAcks = phone.notificationAcks || {};
  const unackedApptCount =
    (phone.appointments?.length || 0) > 0 &&
    phoneAcks.rendezvous !== `appt:${phone.appointments.map((a) => a?.commitment_id || a?.id || '').join(',')}`
      ? phone.appointments.length
      : 0;
  const unackedTitheCount =
    (session?.contracts_hud?.has_breach || session?.contracts_hud?.tithe_due_soon) &&
    phoneAcks.tithe !== `tithe:${session?.contracts_hud?.has_breach ? 'breach' : 'soon'}:${session?.current_day ?? 1}`
      ? 1
      : 0;
  const phoneAlertCount = unreadDmTotal + unreadGossipTotal + unackedApptCount + unackedTitheCount;
  const hasPhoneAlerts = phoneAlertCount > 0;
  const hasUtilityAlert = Boolean(
    character?.pending_stat_points ||
      (isAnomalous &&
        (session?.contracts_hud?.has_breach ||
          session?.contracts_hud?.tithe_due_soon))
  );

  const onTogglePhoneDockWithPref = useCallback(() => {
    const nextDocked = ui.handleTogglePhoneDock();
    setPhonePref('docked', nextDocked);
    if (nextDocked) {
      if (hud.zenFocus) setHudField('zenFocus', false);
      ui.setRightRailTab('phone');
      ui.setPhoneModalOpen(true);
    }
  }, [ui, setPhonePref, hud.zenFocus, setHudField]);

  const handleOpenPhoneFresh = useCallback(
    () => ui.handleOpenPhoneFresh(isSmartphoneAvailable),
    [ui, isSmartphoneAvailable]
  );

  const toastTimersRef = useRef(new Map());
  useEffect(() => {
    const timers = toastTimersRef.current;
    return () => {
      for (const id of timers.values()) clearTimeout(id);
      timers.clear();
      if (seasonToastTimerRef.current) clearTimeout(seasonToastTimerRef.current);
    };
  }, []);

  const toastSid = session?.id ?? session?.session_id ?? null;
  const toastTurn = session?.turn_count ?? 0;
  const toastDay = session?.current_day ?? session?.day ?? 1;
  const toastCalArrival = session?.calendar?.arrival_toast;
  const toastSessArrival = session?.season_arrival_toast;
  const toastCalSeason = session?.calendar?.season;
  const toastCalYear = session?.calendar?.year;
  const toastCalDayOfSeason = session?.calendar?.day_of_season;
  const toastCalIsStasis = session?.calendar?.is_temporal_stasis;
  const toastRealmHud = session?.realm_hud;
  const toastActiveRealmId = session?.active_realm_id;
  const toastCalActiveFestivals = session?.calendar?.active_festivals;

  useEffect(() => {
    const res = computeSeasonArrivalToastUpdate(
      seasonToastSeenRef.current,
      lastSeasonToastMetaRef.current,
      {
        id: toastSid,
        turn_count: toastTurn,
        current_day: toastDay,
        active_realm_id: toastActiveRealmId,
        realm_hud: toastRealmHud,
        calendar: {
          season: toastCalSeason,
          year: toastCalYear,
          day_of_season: toastCalDayOfSeason,
          is_temporal_stasis: toastCalIsStasis,
          arrival_toast: toastCalArrival,
          active_festivals: toastCalActiveFestivals,
        },
        season_arrival_toast: toastSessArrival,
      }
    );
    lastSeasonToastMetaRef.current = res.nextMeta;
    if (res.clearToast) {
      setSeasonArrivalToast(null);
      return;
    }
    if (!res.toast) return;
    setSeasonArrivalToast(res.toast);
    if (seasonToastTimerRef.current) clearTimeout(seasonToastTimerRef.current);
    seasonToastTimerRef.current = setTimeout(() => {
      setSeasonArrivalToast((cur) => (cur?.id === res.toast.id ? null : cur));
    }, 7000);
  }, [
    toastSid,
    toastTurn,
    toastDay,
    toastCalArrival,
    toastSessArrival,
    toastCalSeason,
    toastCalYear,
    toastCalDayOfSeason,
    toastCalIsStasis,
    toastRealmHud,
    toastActiveRealmId,
    toastCalActiveFestivals,
  ]);

  const rawHandleCheckpointLoaded = turnActions.handleCheckpointLoaded;
  const handleCheckpointLoadedWithToastReset = useCallback(
    (loadedSess) => {
      seasonToastSeenRef.current.clear();
      lastSeasonToastMetaRef.current = {
        sid: loadedSess?.id ?? loadedSess?.session_id ?? null,
        turn: Number(loadedSess?.turn_count ?? -1),
        day: Number(loadedSess?.current_day ?? loadedSess?.day ?? -1),
      };
      setSeasonArrivalToast(null);
      rawHandleCheckpointLoaded?.(loadedSess);
    },
    [rawHandleCheckpointLoaded]
  );

  const dismissPhoneToast = useCallback((toastId) => {
    setPhoneToasts((prev) => prev.filter((item) => item.id !== toastId));
    const timer = toastTimersRef.current.get(toastId);
    if (timer) {
      clearTimeout(timer);
      toastTimersRef.current.delete(toastId);
    }
  }, []);

  const phoneNotifyRef = useRef({
    sessionId: null,
    initialized: false,
    dmIds: new Set(),
    gossipIds: new Set(),
  });
  const wasSendingPhoneChatRef = useRef(false);
  useEffect(() => {
    if (phone.sendingChat) {
      wasSendingPhoneChatRef.current = true;
    }
  }, [phone.sendingChat]);

  useEffect(() => {
    const sid = session?.id ?? null;
    if (phoneNotifyRef.current.sessionId !== sid) {
      for (const timerId of toastTimersRef.current.values()) clearTimeout(timerId);
      toastTimersRef.current.clear();
      phoneNotifyRef.current = {
        sessionId: sid,
        initialized: false,
        dmIds: new Set(),
        gossipIds: new Set(),
      };
      setPhoneToasts([]);
    }
    if (!sid || !phone.phoneData) return;

    const isPhoneVisiblyOpen = Boolean(
      ui.phoneModalOpen && (!ui.isPhoneDockedMode || isUltrawide || ui.rightRailTab === 'phone')
    );
    const suppressDmForActive =
      Boolean(phone.activeChatNpc) &&
      (wasSendingPhoneChatRef.current ||
        (isPhoneVisiblyOpen && ui.phoneActiveApp === 'dms'));
    const { nextState, notifications } = detectNewPhoneNotifications({
      prevState: phoneNotifyRef.current,
      nextDms: phone.recentIncomingDms || [],
      nextGossip: phone.gossipFeed || [],
      activeChatNpc: phone.activeChatNpc,
      isViewingDms: Boolean(isPhoneVisiblyOpen && ui.phoneActiveApp === 'dms'),
      suppressDmForActiveNpc: suppressDmForActive,
    });
    if (!phone.sendingChat) {
      wasSendingPhoneChatRef.current = false;
    }
    phoneNotifyRef.current = { ...nextState, sessionId: sid };

    if (notifications.length > 0) {
      setPhoneToasts((prev) => [...prev.slice(-4), ...notifications]);
      for (const notif of notifications) {
        const timer = setTimeout(() => {
          toastTimersRef.current.delete(notif.id);
          setPhoneToasts((prev) => prev.filter((item) => item.id !== notif.id));
        }, 8000);
        toastTimersRef.current.set(notif.id, timer);

        playSfx('phoneDm', { eventId: `phone:${sid}:${notif.id}` });
        if (notif.kind === 'dm') {
          sendBackgroundNotification({
            enabled: notificationsEnabled,
            previewsEnabled: notificationPreviews,
            title: cleanDeviceName || t('nav.phone', 'Phone'),
            genericBody: t('notifications.new_dm_generic', 'New message in your chronicle'),
            previewBody: notif.snippet
              ? `${notif.npcName}: ${notif.snippet}`
              : notif.npcName,
            tag: `hikayat-dm-${sid}-${notif.npcId || 'npc'}`,
          });
        }
      }
    }
  }, [
    session?.id,
    phone.phoneData,
    phone.recentIncomingDms,
    phone.gossipFeed,
    phone.activeChatNpc,
    phone.sendingChat,
    ui.phoneModalOpen,
    ui.isPhoneDockedMode,
    isUltrawide,
    ui.rightRailTab,
    ui.phoneActiveApp,
    notificationsEnabled,
    notificationPreviews,
    cleanDeviceName,
    t,
  ]);

  const buildLatestEntrySig = (histList) => {
    if (!Array.isArray(histList) || histList.length === 0) return '';
    const last = histList[histList.length - 1];
    if (!last || typeof last !== 'object') {
      return `${histList.length}:${String(last || '').slice(0, 64)}`;
    }
    const outcomeVal =
      typeof last.outcome === 'string'
        ? last.outcome
        : last.outcome?.narrative || '';
    return [
      histList.length,
      last.turn_index ?? '',
      last.roll ?? '',
      String(last.label || '').slice(0, 32),
      String(last.outcome_narrative || outcomeVal || '').slice(0, 64),
      String(last.next_narrative || last.narrative || '').slice(0, 64),
    ].join(':');
  };

  const turnEventsRef = useRef({
    sessionId: session?.id ?? null,
    histLen: Array.isArray(session?.history) ? session.history.length : 0,
    lastEntrySig: buildLatestEntrySig(session?.history),
    wasBusy: Boolean(processingTurn || isStreaming),
  });
  useEffect(() => {
    const sid = session?.id ?? null;
    const histList = Array.isArray(session?.history) ? session.history : [];
    const histLen = histList.length;
    const isNowBusy = Boolean(processingTurn || isStreaming);
    const currentEntrySig = buildLatestEntrySig(histList);

    if (turnEventsRef.current.sessionId !== sid) {
      turnEventsRef.current = {
        sessionId: sid,
        histLen,
        lastEntrySig: currentEntrySig,
        wasBusy: isNowBusy,
      };
      return;
    }

    const prev = turnEventsRef.current;
    const resolvedNewTurn =
      !isNowBusy &&
      histLen > 0 &&
      currentEntrySig !== prev.lastEntrySig;

    if (resolvedNewTurn) {
      const latestEntry = histList[histLen - 1];
      if (latestEntry && typeof latestEntry === 'object' && latestEntry.type !== 'scene') {
        const outcomeObj =
          typeof latestEntry.outcome === 'object' && latestEntry.outcome
            ? latestEntry.outcome
            : {};
        const rawCheck =
          latestEntry.check || outcomeObj.check || outcomeObj.skill_check || {};
        const checkTier =
          latestEntry.tier ||
          latestEntry.check_tier ||
          outcomeObj.check_tier ||
          rawCheck.check_tier ||
          rawCheck.tier ||
          null;
        const tierLabel =
          latestEntry.tier_label ||
          outcomeObj.tier_label ||
          rawCheck.tier_label ||
          checkTier ||
          null;
        const checkStat =
          latestEntry.stat || outcomeObj.stat || rawCheck.stat || null;
        const theme = getOutcomeTierTheme(checkTier, tierLabel, checkStat);
        const turnSig = `${sid}:${histLen}:${lastSyncTimestamp || 0}:${latestEntry.roll ?? ''}:${String(latestEntry.label || '').slice(0, 24)}`;

        if (theme.key === 'crit_success') {
          playSfx('checkCritSuccess', { eventId: `check:${turnSig}` });
        } else if (theme.key === 'crit_fail') {
          playSfx('checkCritFail', { eventId: `check:${turnSig}` });
        } else if (theme.key === 'fail') {
          playSfx('checkFail', { eventId: `check:${turnSig}` });
        } else if (theme.key === 'partial_success') {
          playSfx('checkPyrrhicSuccess', { eventId: `check:${turnSig}` });
        } else if (theme.key === 'success') {
          playSfx('checkSuccess', { eventId: `check:${turnSig}` });
        }

        const outSummary = extractTurnOutcomes(latestEntry, histLen);
        const hasNewClue = Boolean(
          outSummary?.questUpdates?.some((q) => (q.new_clues || []).length > 0)
        );
        if (hasNewClue) {
          playSfx('clueFound', { eventId: `clue:${turnSig}` });
        }

        if (ttsAutoRead && speechSupported) {
          speakTurn(latestEntry, {
            turnId: `feed-${sid}:${histLen - 1}`,
            lang: narrationLang,
            voiceUri: ttsVoiceUri,
            rate: ttsRate,
            pitch: ttsPitch,
          });
        }
      }
    }

    turnEventsRef.current = {
      sessionId: sid,
      histLen,
      lastEntrySig: !isNowBusy ? currentEntrySig : prev.lastEntrySig,
      wasBusy: isNowBusy,
    };
  }, [
    session?.id,
    session?.history,
    processingTurn,
    isStreaming,
    lastSyncTimestamp,
    ttsAutoRead,
    speechSupported,
    narrationLang,
    ttsVoiceUri,
    ttsRate,
    ttsPitch,
  ]);

  useEffect(() => {
    if (
      !user?.user_id ||
      !session ||
      isShareMode ||
      offlineCacheDisabled ||
      processingTurn ||
      isStreaming
    ) {
      return;
    }
    saveOfflineChronicle(user.user_id, session, { character, isShareMode }).catch(() => {});
  }, [user?.user_id, session, character, isShareMode, offlineCacheDisabled, processingTurn, isStreaming]);

  const isAnyModalOpen = Boolean(
    ui.isAnyUiModalOpen ||
      turnActions.endSessionConfirmOpen ||
      turnActions.retryConfirmOpen
  );
  const hasDebugRevealInfo = Boolean(
    settings.settings?.debug_reveal_all_info ||
      (codex.contacts || []).some((c) => c?.debug_revealed) ||
      (codex.lorebook?.entities || []).some((e) => e?.debug_revealed)
  );

  const proseEntityIndex = useMemo(
    () =>
      buildProseEntityIndex({
        session,
        codex: {
          contacts: codex.contacts,
          lorebook: codex.lorebook,
          clues: codex.clues,
          factions: codex.factions,
        },
        inventory: { items: inventory.items },
        debugRevealAll: hasDebugRevealInfo,
      }),
    [
      session,
      codex.contacts,
      codex.lorebook,
      codex.clues,
      codex.factions,
      inventory.items,
      hasDebugRevealInfo,
    ]
  );

  const isGameOver = Boolean(session?.status === 'finished' || session?.is_game_over);

  useGameHotkeys({
    enabled: Boolean(session) && hotkeysEnabled,
    isModalOpen: isAnyModalOpen,
    hasOverlayDrawerOpen: hud.leftPanel !== null || ui.mobileSheet !== null,
    isActionBusy: Boolean(turnActions.turnBusy || ui.isPhoneBlocking || isGameOver),
    isRetryBusy: Boolean(
      processingTurn || isStreaming || ui.isPhoneBlocking || turnActions.retryingBusy || !retryGeneration
    ),
    onToggleCommandPalette: () => {
      if (
        turnActions.endSessionConfirmOpen ||
        turnActions.retryConfirmOpen
      ) {
        return;
      }
      ui.setCommandPaletteOpen((prev) => !prev);
    },
    onTriggerChoiceIndex: (idx) => actionPanelRef.current?.triggerVisibleChoice?.(idx),
    onFocusCustomAction: () => actionPanelRef.current?.focusCustomAction?.(),
    onRequestRetry: turnActions.handleRequestRetry,
    onToggleWorldMap: ui.handleToggleWorldMapDrawer,
    onOpenExamine: () => {
      if (session?.id) ui.setExamineModalOpen(true);
    },
    onOpenPhone: handleOpenPhoneFresh,
    onToggleInventory: () => ui.openUtilityTabFromShortcut('inventory', { toggleIfActive: true }),
    onToggleCodex: () => ui.openUtilityTabFromShortcut('codex', { toggleIfActive: true }),
    onToggleHistory: () => ui.openHistoryAtTurn(),
    onOpenCalendar: () => ui.setCalendarModalOpen(true),
    onOpenWeather: () => ui.setWeatherModalOpen(true),
    onToggleZenFocus: ui.handleToggleZenFocus,
    onToggleHotkeysHelp: () => ui.openSettings('shortcuts'),
  });

  const menuItems = [
    {
      id: 'saves',
      label: t('nav.saves'),
      icon: Bookmark,
      onClick: () => ui.setSavesModalOpen(true),
    },
    {
      id: 'command_palette',
      label: `${t('palette.menu_label', 'Command Palette')} (Ctrl+K)`,
      icon: Search,
      onClick: () => ui.setCommandPaletteOpen(true),
    },
    {
      id: 'zen_focus',
      label: hud.zenFocus
        ? t('zen.exit_menu', 'Exit Focus Mode (F)')
        : t('zen.enter_menu', 'Focus Reading Mode (F)'),
      icon: Focus,
      active: Boolean(hud.zenFocus),
      onClick: ui.handleToggleZenFocus,
      hidden: !isDesktop,
    },
    {
      id: 'audio_toggle',
      testId: 'audio-mute-toggle',
      label: sfxEnabled
        ? t('audio.menu_sfx_on', 'Sound Effects: ON')
        : t('audio.menu_sfx_off', 'Sound Effects: OFF'),
      title: sfxEnabled
        ? t('audio.mute_btn', 'Mute Sound Effects')
        : t('audio.unmute_btn', 'Unmute Sound Effects'),
      icon: sfxEnabled ? Volume2 : VolumeX,
      active: Boolean(sfxEnabled),
      checked: Boolean(sfxEnabled),
      keepOpen: true,
      onClick: toggleSfxEnabled,
    },
    {
      id: 'settings',
      label: t('nav.settings'),
      icon: Sliders,
      onClick: () => ui.openSettings('gameplay'),
    },
    { id: 'div', divider: true },
    {
      id: 'exit',
      label: t('nav.exit_dashboard'),
      icon: ArrowLeft,
      onClick: exitToDashboard,
      hidden: !exitToDashboard,
    },
    {
      id: 'end',
      label: t('nav.end_adventure'),
      icon: FlagOff,
      onClick: () => turnActions.setEndSessionConfirmOpen(true),
      tone: 'warn',
      hidden: !endSession,
    },
    {
      id: 'logout',
      label: t('dashboard.logout'),
      icon: LogOut,
      onClick: leaveSession,
      tone: 'danger',
    },
  ];

  const menuHeaderSlot = (
    <div className="flex flex-wrap items-center justify-between gap-1">
      <div className="flex items-center gap-0.5 shrink-0">
        <ThemeSwitcher compact />
        <BackdropSwitcher session={session} isMenu={false} />
        <AcrylicModeSwitcher />
      </div>
      <LanguageSwitcher settingsHook={settings} />
    </div>
  );

  const dockProps = {
    session,
    inCombat,
    processing: processingTurn,
    isStealthActive: turnActions.isStealthActive,
    selectedCombatTarget: turnActions.selectedCombatTarget,
    onToggleStealth: turnActions.handleToggleStealth,
    onAction: turnActions.handleAction,
    inventory: inventory?.items || [],
    presentNpcs: session?.current_npcs || [],
    currentUserId: user?.user_id,
  };

  const closeSheetThen = (fn) => () => {
    ui.setMobileSheet(null);
    fn();
  };

  const leftDrawerProps = {
    leftPanel: hud.leftPanel,
    utilityTabs,
    activeUtilityTab: ui.activeUtilityTab,
    setActiveUtilityTab: ui.setActiveUtilityTab,
    setHudField,
    worldMapTargetLocation: ui.worldMapTargetLocation,
    setWorldMapTargetLocation: ui.setWorldMapTargetLocation,
    setWorldMapExpandedOpen: ui.setWorldMapExpandedOpen,
    setContractsModalOpen: ui.setContractsModalOpen,
    setMerchantModalOpen: ui.setMerchantModalOpen,
    onOpenBountyBoard: ui.openBountyBoard,
    session,
    user,
    character,
    inventory,
    codex,
    inCombat,
    isStreaming,
    processingTurn: turnActions.turnBusy,
    allocateStatPoint,
    respecAttributes: handleRespecAttributes,
    refreshCharacter,
    handleAction: turnActions.handleAction,
    handleFastTravel: turnActions.handleFastTravel,
    handleCastSpell: turnActions.handleCastSpell,
    handleSessionLoaded: turnActions.handleSessionLoaded,
    handleMessageContact: ui.handleMessageContact,
    openWorldMap: ui.openWorldMap,
    targetContactName: ui.targetContactName,
    setTargetContactName: ui.setTargetContactName,
    targetContactPulse: ui.targetContactPulse,
    setTargetContactPulse: ui.setTargetContactPulse,
    handleConsumeTargetContact: ui.handleConsumeTargetContact,
    targetItemId: ui.targetItemId,
    targetItemPulse: ui.targetItemPulse,
    onConsumeTargetItem: ui.handleConsumeTargetItem,
    targetSpellName: ui.targetSpellName,
    targetSpellPulse: ui.targetSpellPulse,
    onConsumeTargetSpell: ui.handleConsumeTargetSpell,
    targetQuestSubTab: ui.targetQuestSubTab,
    targetQuestSubTabPulse: ui.targetQuestSubTabPulse,
    onConsumeTargetQuestSubTab: ui.handleConsumeTargetQuestSubTab,
    targetLoreName: ui.targetLoreName,
    targetLorePulse: ui.targetLorePulse,
    onConsumeTargetLore: ui.handleConsumeTargetLore,
  };

  const topLeftControlsProps = {
    session,
    leftPanel: hud.leftPanel,
    clockFormat,
    wsStatus,
    processingTurn: turnActions.turnBusy,
    inCombat,
    hasUtilityAlert,
    isSmartphoneAvailable,
    onOpenPhone: handleOpenPhoneFresh,
    phoneModalOpen: ui.phoneModalOpen,
    hasPhoneAlerts,
    phoneAlertCount,
    cleanDeviceName,
    onToggleUtility: () => toggleLeftPanel('utility'),
    onToggleWorldMap: ui.handleToggleWorldMapDrawer,
    onOpenTimeSkip: () => {
      if (!turnActions.turnBusy && !inCombat) ui.setTimeSkipModalOpen(true);
    },
    onOpenCalendar: () => ui.setCalendarModalOpen(true),
    onOpenWeather: () => ui.setWeatherModalOpen(true),
  };

  const desktopHamburgerMenu = (
    <HeaderHamburgerMenu
      menuItems={menuItems}
      menuHeaderSlot={menuHeaderSlot}
      align="start"
    />
  );

  const renderDockedPhoneContent = () => (
    <LazyMount open={true}>
      <DockedPhoneModal
        isOpen={true}
        onClose={() => ui.setPhoneModalOpen(false)}
        phoneHook={phone}
        codexHook={codex}
        session={session}
        user={user}
        inCombat={inCombat}
        docked={true}
        turnBusy={turnActions.turnBusy}
        onToggleDock={onTogglePhoneDockWithPref}
        controlledActiveApp={ui.phoneActiveApp}
        onActiveAppChange={ui.setPhoneActiveApp}
        preserveActiveAppOnOpen={true}
        imageGenMode={settings.settings?.image_gen_enabled}
        initialChatNpc={ui.phoneInitialNpc}
        onClearInitialChatNpc={() => ui.setPhoneInitialNpc(null)}
        onRefreshInventory={inventory.refreshInventory}
        onRefreshCodex={codex.refreshCodex}
        onRefreshCharacter={refreshCharacter}
        onSessionPatch={handleSessionComfortPatch}
        inventoryItems={inventory.items}
        onEquipItem={inventory.equipItem}
        onToggleQuickBeltPin={inventory.toggleQuickBeltPin}
      />
    </LazyMount>
  );

  const renderNarrationCard = ({
    compactDesktop = false,
    wideFocus = false,
    tabletLandscape = false,
  } = {}) => (
    <AcrylicPanel
      variant="reading"
      origin="center"
      data-testid="narration-reading-panel"
      className={
        compactDesktop
          ? `w-full ${wideFocus ? 'max-w-[50rem]' : 'max-w-[46rem]'} min-h-[12rem] max-h-full flex flex-col overflow-hidden pointer-events-auto`
          : tabletLandscape
            ? 'flex-1 min-h-0 w-full max-w-[min(40rem,68vw)] mx-auto flex flex-col overflow-hidden'
            : 'flex-1 min-h-0 flex flex-col overflow-hidden'
      }
    >
      <StoryFeed
        history={session.history}
        currentScene={session}
        isStreaming={isStreamingProp}
        isThinking={isThinkingProp}
        cancellingTurn={cancellingTurn}
        streamingNarrative={streamingNarrativeProp}
        streamingState={streamingStateProp}
        processing={processingTurn}
        pendingAction={pendingAction}
        onCancelTurn={cancelTurn}
        selectedCombatTarget={turnActions.selectedCombatTarget}
        onSelectCombatTarget={turnActions.setSelectedCombatTarget}
        showEnemyHp={(settings.settings?.show_enemy_hp ?? 1) === 1}
        showEnemyIntent={(settings.settings?.show_enemy_intent ?? 1) === 1}
        showPercentages={(settings.settings?.show_percentages ?? 1) === 1}
        combatPreviewPriority={combatPreviewPriority}
        showCompactCombatStrip={!compactDesktop || wideFocus}
        compactCombatMode={!compactDesktop || wideFocus}
        rollRevealAnimation={rollRevealAnimation}
        entityIndex={proseEntityIndex}
        proseEntityLinks={proseEntityLinks}
        onEntityJump={ui.entityJumpHandlers}
        readingMode={readingMode}
        onOpenHistory={() => ui.openHistoryAtTurn()}
        onRerollImage={rerollImage}
        rerollingImage={rerollingImage}
        speakingTurnId={speechState.speakingTurnId}
        speechSupported={speechSupported}
        onToggleReadAloudTurn={handleToggleReadAloudTurn}
        onPlayAllFromStory={(entries, startIdx) => handlePlayAllTurns(entries, startIdx, 'feed')}
        onStopSpeech={handleStopSpeech}
      />
    </AcrylicPanel>
  );

  const renderActionPanel = () => (
    <ActionPanel
      ref={actionPanelRef}
      choices={session.choices || []}
      session={session}
      character={character}
      currentUserId={user?.user_id}
      selectedCombatTarget={turnActions.selectedCombatTarget}
      onSelectCombatTarget={turnActions.setSelectedCombatTarget}
      onAction={turnActions.handleAction}
      onRetry={turnActions.handleRetryGeneration}
      onOpenMerchant={() => ui.setMerchantModalOpen(true)}
      bountyBoardAvailable={Boolean(session?.has_bounty_board ?? codex?.hasBountyBoard)}
      bountyBoardLabel={
        session?.notice_board_label || codex?.noticeBoardLabel || t('quests.notice_board', 'Notice Board')
      }
      bountyBoardEmoji={session?.notice_board_emoji || codex?.noticeBoardEmoji || '📋'}
      bountyBoardLockedReason={
        codex?.bountyBoardLockedReason || session?.bounty_board_locked_reason || null
      }
      onOpenBountyBoard={ui.openBountyBoard}
      onClosePhone={() => ui.setPhoneModalOpen(false)}
      phoneOpen={ui.phoneModalOpen}
      phoneDocked={ui.isPhoneDockedMode}
      phoneSendingChat={Boolean(phone.sendingChat)}
      showPercentages={(settings.settings?.show_percentages ?? 1) === 1}
      showEnemyHp={(settings.settings?.show_enemy_hp ?? 1) === 1}
      showEnemyIntent={(settings.settings?.show_enemy_intent ?? 1) === 1}
      processing={processingTurn}
      pendingAction={pendingAction}
      isStreaming={isStreaming}
      actionError={actionError || turnActions.stealthError}
      clearActionError={() => {
        turnActions.setStealthError(null);
        if (clearActionError) clearActionError();
      }}
      onReloadSession={(loadedSess) => {
        if (loadedSess) {
          handleCheckpointLoadedWithToastReset(loadedSess);
        } else if (refreshSession) {
          refreshSession();
        }
        if (refreshCharacter) refreshCharacter();
      }}
      onSessionUpdate={setSession}
      onExitToDashboard={exitToDashboard}
      collapsed={hud.actionBarCollapsed}
      onToggleCollapse={() => toggleHudField('actionBarCollapsed')}
      prefillActionText={ui.prefillActionText}
      prefillActionPulse={ui.prefillActionPulse}
      onConsumePrefillAction={ui.handleConsumePrefillAction}
      onPreviewPriority={setCombatPreviewPriority}
      previewClearValue={isDesktop && !ui.isZenDesktop ? null : 0}
      showInlineTargetPills={!(isDesktop && !ui.isZenDesktop && inCombat)}
      showInlineEnemyCard={!(isDesktop && !ui.isZenDesktop && inCombat)}
      inventoryItems={inventory?.items || []}
      pinnedQuickBeltKeys={inventory?.pinnedQuickBeltKeys || []}
    />
  );

  return (
    <div
      style={{
        height: 'var(--app-height, 100dvh)',
        maxHeight: 'var(--app-height, 100dvh)',
      }}
      className="w-full min-w-0 bg-transparent overflow-hidden font-sans"
    >
      {isDesktop ? (
        <div
          data-hud-style={hudLayoutStyle}
          className="h-full w-full p-3 flex gap-3 min-w-0 overflow-hidden relative"
        >
          {ui.isZenDesktop && (
            <MotionButton
              data-testid="zen-exit-pill"
              onClick={ui.handleToggleZenFocus}
              aria-label={t('zen.exit_pill', 'Exit Focus Mode (F)')}
              title={t('zen.exit_pill', 'Exit Focus Mode (F)')}
              className="fixed top-3 right-3 z-30 hk-acrylic-pill h-9 px-3.5 inline-flex items-center gap-1.5 text-xs font-semibold text-gray-100 hover:text-fantasy-accent shadow-lg pointer-events-auto"
            >
              <Focus size={14} className="text-fantasy-accent shrink-0" />
              <span>{t('zen.exit_pill', 'Exit Focus Mode (F)')}</span>
            </MotionButton>
          )}
          <main className="flex-1 min-w-0 flex flex-col gap-2.5 h-full min-h-0">
            <div className="relative flex-1 min-h-0 flex min-w-0 pointer-events-none">
              {!ui.isZenDesktop && (
                <div className="pointer-events-none absolute inset-y-0 left-0 z-20 flex flex-col gap-2.5 min-h-0 max-w-full">
                  <div
                    className={
                      hudLayoutStyle === 'style_2'
                        ? 'shrink-0 pointer-events-auto w-fit max-w-[max(var(--hk-right-rail-w),calc(50vw_-_23rem_-_1.75rem))]'
                        : 'shrink-0 pointer-events-auto w-fit'
                    }
                  >
                    <GameTopLeftControls
                      {...topLeftControlsProps}
                      group={hudLayoutStyle === 'style_2' ? 'all' : 'nav'}
                      leadingSlot={desktopHamburgerMenu}
                      testId="hud-top-left-controls"
                    />
                  </div>

                  <AnimatePresence>
                    {hud.leftPanel !== null && (
                      <AcrylicPanel
                        key={`left-rail-${hud.leftPanel}`}
                        variant="panel"
                        origin="left"
                        className={
                          hud.leftPanel === 'map'
                            ? 'pointer-events-auto flex-1 min-h-0 flex overflow-hidden w-[min(56vw,clamp(36rem,39vw,47rem))]'
                            : 'pointer-events-auto flex-initial min-h-0 max-h-full flex overflow-hidden w-[min(46vw,clamp(26.5rem,30vw,37rem))]'
                        }
                      >
                        <GameLeftDrawerContent {...leftDrawerProps} />
                      </AcrylicPanel>
                    )}
                  </AnimatePresence>
                </div>
              )}

              <section
                aria-label={t('nav.reading_scene', 'Current Scene')}
                className={`flex-1 min-w-0 min-h-0 flex flex-col items-center justify-start ${
                  ui.isZenDesktop || (isUltrawide && ui.isPhoneDockedMode)
                    ? ''
                    : 'pl-[calc(min(var(--hk-right-rail-w),20rem)+0.75rem)]'
                }`}
              >
                {!ui.isZenDesktop && hudLayoutStyle === 'style_3' && (
                  <div
                    data-testid="hud-center-telemetry"
                    className="w-full max-w-[46rem] mb-2.5 flex justify-center pointer-events-auto shrink-0"
                  >
                    <GameTopLeftControls
                      {...topLeftControlsProps}
                      group="telemetry"
                      className="justify-center"
                    />
                  </div>
                )}
                <GuestNudgeBanner
                  user={user}
                  onOpenAccountSettings={() => ui.openSettings('account')}
                  compact
                  className={`w-full ${ui.isZenDesktop ? 'max-w-[50rem]' : 'max-w-[46rem]'} mb-2 pointer-events-auto shrink-0`}
                />
                <div className="flex-1 min-h-0 w-full flex flex-col items-center justify-start">
                  {renderNarrationCard({ compactDesktop: true, wideFocus: ui.isZenDesktop })}
                </div>
              </section>

              <AnimatePresence>
                {ui.inspectedSceneNpc && resolvedSceneNpcProfile && (
                  <AcrylicPanel
                    key="npc-profile-side-card"
                    variant="panel"
                    origin="right"
                    role="complementary"
                    aria-label={t('scene.npc_profile_panel', {
                      name: resolvedSceneNpcProfile.npc?.name || ui.inspectedSceneNpc,
                      defaultValue: `${resolvedSceneNpcProfile.npc?.name || ui.inspectedSceneNpc} Profile`,
                    })}
                    className={`pointer-events-auto absolute right-0 z-20 w-[clamp(21rem,24vw,26rem)] max-w-[calc(100%-1rem)] flex flex-col overflow-hidden ${
                      hudLayoutStyle === 'style_1'
                        ? 'top-[3.125rem] max-h-[calc(100%-3.125rem)]'
                        : 'top-0 max-h-full'
                    }`}
                  >
                    <NpcProfileSideCard
                      profile={resolvedSceneNpcProfile}
                      session={session}
                      codexHook={codex}
                      onClose={() => ui.setInspectedSceneNpc(null)}
                      onOpenInRoster={ui.handleOpenNpcInRoster}
                      onInspectLinkedNpc={(linkedName) => ui.setInspectedSceneNpc(linkedName)}
                    />
                  </AcrylicPanel>
                )}
              </AnimatePresence>
            </div>

            <div
              className={`shrink-0 flex items-end gap-3 min-w-0 ${
                ui.isZenDesktop ? 'justify-center' : ''
              }`}
            >
              {!ui.isZenDesktop && (
                <div className="w-[min(34vw,23rem)] 2xl:w-[min(34vw,24.5rem)] shrink-0 flex flex-col gap-2">
                  {!isShareMode && Boolean(user?.user_id) && inSandboxRoom && (
                    <DebugSandboxPanel
                      anchoredUp
                      user={user}
                      session={session}
                      processingTurn={turnActions.turnBusy}
                      collapsed={hud.debugDockCollapsed}
                      onToggleCollapse={() => toggleHudField('debugDockCollapsed')}
                      onAction={turnActions.handleAction}
                      onSessionUpdated={setSession}
                      onRefreshCharacter={refreshCharacter}
                      onRefreshCodex={codex.refreshCodex}
                      onRefreshSettings={settings.fetchSettings}
                    />
                  )}
                  <AcrylicPanel
                    variant="panel"
                    origin="bottom"
                    className="w-full shrink-0 overflow-hidden"
                  >
                    <div
                      className={`px-3 py-2 flex items-center justify-between gap-2 ${
                        !hud.actionsDockCollapsed ? 'border-b border-fantasy-border/25' : ''
                      }`}
                    >
                      <div className="flex items-center gap-1.5 min-w-0">
                        <Zap size={13} className="text-fantasy-accent shrink-0" />
                        <span className="text-xs font-semibold uppercase tracking-wider text-gray-200 truncate">
                          {t('nav.actions_dock', 'Special Actions')}
                        </span>
                        {hud.actionsDockCollapsed && turnActions.isStealthActive && (
                          <span className="hk-chip hk-chip-accent text-[11px] shrink-0">🥷</span>
                        )}
                      </div>
                      <MotionButton
                        onClick={() => toggleHudField('actionsDockCollapsed')}
                        className="hk-icon-btn h-7 min-w-7 text-gray-400 hover:text-gray-100 shrink-0"
                        aria-expanded={!hud.actionsDockCollapsed}
                        aria-label={
                          hud.actionsDockCollapsed
                            ? t('nav.expand', 'Expand')
                            : t('nav.collapse', 'Collapse')
                        }
                        title={
                          hud.actionsDockCollapsed
                            ? t('nav.expand', 'Expand')
                            : t('nav.collapse', 'Collapse')
                        }
                      >
                        <ChevronDown
                          size={14}
                          className={`transition-transform duration-200 ${
                            hud.actionsDockCollapsed ? '' : 'rotate-180'
                          }`}
                        />
                      </MotionButton>
                    </div>
                    <CollapsibleSection isOpen={!hud.actionsDockCollapsed}>
                      <div className="p-2">
                        <TacticalActionDock
                          {...dockProps}
                          onOpenExamine={() => ui.setExamineModalOpen(true)}
                          onOpenQuickBelt={() => {
                            ui.setUseItemInitialTarget(null);
                            ui.setQuickBeltModalOpen(true);
                          }}
                          onOpenGiveGift={() => {
                            ui.setGiveGiftInitialTarget(null);
                            ui.setGiveGiftModalOpen(true);
                          }}
                        />
                      </div>
                    </CollapsibleSection>
                  </AcrylicPanel>
                </div>
              )}

              <div className={ui.isZenDesktop ? 'w-full max-w-[50rem]' : 'flex-1 min-w-0'}>
                {renderActionPanel()}
              </div>
            </div>
          </main>

          {!ui.isZenDesktop && isUltrawide && ui.isPhoneDockedMode && (
            <aside
              data-testid="docked-phone-rail"
              aria-label={cleanDeviceName}
              className="w-[25.5rem] shrink-0 h-full min-h-0 flex flex-col pointer-events-auto"
            >
              {renderDockedPhoneContent()}
            </aside>
          )}

          {!ui.isZenDesktop && (
            <div
              data-testid="desktop-right-rail"
              className="w-[var(--hk-right-rail-w)] flex flex-col gap-2.5 shrink-0 min-h-0 h-full pointer-events-none"
            >
              <GameHeaderBar
                variant="desktop"
                hudLayoutStyle={hudLayoutStyle}
                isUltrawide={isUltrawide}
                isPhoneDockedMode={ui.isPhoneDockedMode}
                rightRailTab={ui.rightRailTab}
                setRightRailTab={ui.setRightRailTab}
                topLeftControlsProps={topLeftControlsProps}
              />

              {!isUltrawide && ui.isPhoneDockedMode && ui.rightRailTab === 'phone' ? (
                <div className="flex-1 min-h-0 flex flex-col pointer-events-auto">
                  {renderDockedPhoneContent()}
                </div>
              ) : (
                <div className="flex-1 min-h-0 flex flex-col justify-between gap-2.5">
                  <div className="flex-1 min-h-0 flex flex-col justify-start gap-2 pointer-events-none">
                    {inCombat ? (
                      <CombatEncounterRailCard
                        session={session}
                        activeTargetObj={
                          (session?.nearby_enemies || session?.monsters || []).find(
                            (e) =>
                              e &&
                              (e.name === turnActions.selectedCombatTarget ||
                                (e.id && String(e.id) === String(turnActions.selectedCombatTarget)))
                          ) ||
                          (session?.nearby_enemies || session?.monsters || []).find(
                            (e) => e && e.name && (e.hp ?? 1) > 0
                          ) ||
                          null
                        }
                        selectedTargetName={turnActions.selectedCombatTarget}
                        onSelectTarget={turnActions.setSelectedCombatTarget}
                        previewPriority={combatPreviewPriority}
                        showEnemyHp={(settings.settings?.show_enemy_hp ?? 1) === 1}
                        showEnemyIntent={(settings.settings?.show_enemy_intent ?? 1) === 1}
                        showPercentages={(settings.settings?.show_percentages ?? 1) === 1}
                        showSocialMeter={(settings.settings?.show_social_meter ?? 0) === 1}
                        onSelectContact={ui.handleInspectSceneNpc}
                        selectedNpcName={ui.inspectedSceneNpc}
                        onQuickAction={handleAction}
                        className="pointer-events-auto min-h-0 flex-initial"
                      />
                    ) : (
                      <PresentNpcsCard
                        session={session}
                        onSelectContact={ui.handleInspectSceneNpc}
                        selectedNpcName={ui.inspectedSceneNpc}
                        showSocialMeter={(settings.settings?.show_social_meter ?? 0) === 1}
                        showStageCode={!isShareMode}
                        onQuickAction={handleAction}
                        collapsed={hud.npcsCollapsed}
                        onToggleCollapse={() => toggleHudField('npcsCollapsed')}
                        className="pointer-events-auto min-h-0 flex-initial"
                      />
                    )}
                    <SceneStatusCard
                      session={session}
                      showStageCode={!isShareMode}
                      className="pointer-events-auto min-h-0 flex-initial"
                    />
                  </div>

                  <div className="min-h-0 shrink-0 flex flex-col justify-end max-h-[42%] pointer-events-auto">
                    <LatestOutcomeCard
                      session={session}
                      collapsed={hud.outcomeCollapsed}
                      onToggleCollapse={() => toggleHudField('outcomeCollapsed')}
                      onOpenHistory={() => ui.openHistoryAtTurn(null, '', 'outcomes')}
                      className="max-h-full"
                    />
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      ) : (
        <div
          className="h-full w-full p-2 sm:p-3 flex flex-col gap-2 min-w-0 overflow-hidden"
          style={{ paddingBottom: 'max(0.5rem, env(safe-area-inset-bottom, 0px))' }}
        >
          <GameHeaderBar
            variant="mobile"
            menuItems={menuItems}
            menuHeaderSlot={menuHeaderSlot}
            topLeftControlsProps={topLeftControlsProps}
          />

          <main className="flex-1 min-h-0 flex flex-col gap-2 min-w-0">
            <GuestNudgeBanner
              user={user}
              onOpenAccountSettings={() => ui.openSettings('account')}
              compact
              className={
                isTabletLandscape
                  ? 'shrink-0 w-full max-w-[min(40rem,68vw)] mx-auto'
                  : 'shrink-0'
              }
            />
            {renderNarrationCard({
              compactDesktop: false,
              tabletLandscape: isTabletLandscape,
            })}
            {renderActionPanel()}
          </main>

          <div className="shrink-0 grid grid-cols-4 gap-1.5">
            <MotionButton
              onClick={() => ui.setMobileSheet('npcs')}
              className="hk-acrylic-pill min-h-[2.75rem] sm:h-10 py-1 px-1.5 sm:px-2 flex flex-col sm:flex-row items-center justify-center gap-0.5 sm:gap-1.5 text-[11px] sm:text-xs font-semibold text-gray-100 min-w-0 relative"
            >
              <Users size={14} className="text-fantasy-accent shrink-0" />
              <span className="truncate max-w-full">{t('scene.present', 'Present')}</span>
              {npcCount > 0 && (
                <span className="sm:static absolute top-1 right-1.5 hk-chip text-[11px] sm:text-[0.765rem] tabular-nums shrink-0 leading-none">
                  {npcCount}
                </span>
              )}
            </MotionButton>

            <MotionButton
              onClick={() => ui.setMobileSheet('outcome')}
              className="hk-acrylic-pill min-h-[2.75rem] sm:h-10 py-1 px-1.5 sm:px-2 flex flex-col sm:flex-row items-center justify-center gap-0.5 sm:gap-1.5 text-[11px] sm:text-xs font-semibold text-gray-100 min-w-0"
            >
              <ScrollText size={14} className="text-fantasy-accent shrink-0" />
              <span className="truncate max-w-full">{t('nav.outcomes', 'Outcome')}</span>
            </MotionButton>

            <MotionButton
              onClick={() => ui.openHistoryAtTurn()}
              className="hk-acrylic-pill min-h-[2.75rem] sm:h-10 py-1 px-1.5 sm:px-2 flex flex-col sm:flex-row items-center justify-center gap-0.5 sm:gap-1.5 text-[11px] sm:text-xs font-semibold text-gray-100 min-w-0"
            >
              <History size={14} className="text-fantasy-accent shrink-0" />
              <span className="truncate max-w-full">{t('history.title', 'History')}</span>
            </MotionButton>

            <MotionButton
              onClick={() => ui.setMobileSheet('actions')}
              className="hk-acrylic-pill min-h-[2.75rem] sm:h-10 py-1 px-1.5 sm:px-2 flex flex-col sm:flex-row items-center justify-center gap-0.5 sm:gap-1.5 text-[11px] sm:text-xs font-semibold text-gray-100 min-w-0 relative"
            >
              <Zap size={14} className="text-fantasy-accent shrink-0" />
              <span className="truncate max-w-full">{t('nav.actions_dock', 'Actions')}</span>
              {turnActions.isStealthActive && (
                <span className="sm:static absolute top-1.5 right-2 w-1.5 h-1.5 rounded-full bg-fantasy-accent animate-pulse shrink-0" />
              )}
            </MotionButton>
          </div>
        </div>
      )}

      {typeof document !== 'undefined' &&
        createPortal(
          <>
            <AnimatePresence>
              {!isDesktop && hud.leftPanel !== null && (
                <motion.div
                  data-motion="true"
                  initial={{ opacity: 0 }}
                  animate={{ opacity: 1 }}
                  exit={{ opacity: 0 }}
                  transition={{ duration: reducedMotion ? 0.12 : 0.2, ease: EASE_OUT }}
                  className="fixed inset-0 z-50 flex p-2 sm:p-3"
                  onClick={() => setHudField('leftPanel', null)}
                >
                  <div aria-hidden="true" className="fixed inset-0 hk-modal-backdrop-blur pointer-events-none" />
                  <motion.div
                    role="dialog"
                    aria-modal="true"
                    aria-label={
                      hud.leftPanel === 'map'
                        ? t('nav.map', 'World Map')
                        : t('nav.utility', 'Utilities')
                    }
                    initial={reducedMotion ? { opacity: 0 } : { opacity: 0, x: -24 }}
                    animate={reducedMotion ? { opacity: 1 } : { opacity: 1, x: 0 }}
                    exit={reducedMotion ? { opacity: 0 } : { opacity: 0, x: -24 }}
                    transition={reducedMotion ? { duration: 0.14 } : SPRING_PANEL}
                    onClick={(e) => e.stopPropagation()}
                    className={`hk-modal-scrim-frame relative ${
                      hud.leftPanel === 'map'
                        ? 'w-[min(35rem,94dvw)]'
                        : 'w-[min(30rem,94dvw)]'
                    } h-full flex z-10`}
                  >
                    <div className="hk-acrylic hk-modal-surface flex-1 min-h-0 flex overflow-hidden">
                      <GameLeftDrawerContent {...leftDrawerProps} />
                    </div>
                  </motion.div>
                </motion.div>
              )}
            </AnimatePresence>

            <AnimatePresence>
              {!isDesktop && ui.mobileSheet !== null && (
                <motion.div
                  data-motion="true"
                  initial={{ opacity: 0 }}
                  animate={{ opacity: 1 }}
                  exit={{ opacity: 0 }}
                  transition={{ duration: reducedMotion ? 0.12 : 0.2, ease: EASE_OUT }}
                  className="fixed inset-0 z-50 flex items-end justify-center sm:p-4"
                  onClick={() => ui.setMobileSheet(null)}
                >
                  <div aria-hidden="true" className="fixed inset-0 hk-modal-backdrop-blur pointer-events-none" />
                  <motion.div
                    role="dialog"
                    aria-modal="true"
                    aria-label={
                      ui.mobileSheet === 'npcs'
                        ? t('scene.present', 'Present in Scene')
                        : ui.mobileSheet === 'outcome'
                          ? t('scene.outcomes_title', 'Outcomes')
                          : t('nav.actions_dock', 'Special Actions')
                    }
                    initial={reducedMotion ? { opacity: 0 } : { opacity: 0, y: 28 }}
                    animate={reducedMotion ? { opacity: 1 } : { opacity: 1, y: 0 }}
                    exit={reducedMotion ? { opacity: 0 } : { opacity: 0, y: 28 }}
                    transition={reducedMotion ? { duration: 0.14 } : SPRING_PANEL}
                    onClick={(e) => e.stopPropagation()}
                    className="hk-modal-scrim-frame rounded-b-none sm:rounded-b-[1.25rem] w-full max-w-xl max-h-[78dvh] flex flex-col z-10"
                  >
                    <div
                      className="hk-acrylic hk-modal-surface flex-initial min-h-0 max-h-full rounded-b-none sm:rounded-b-2xl flex flex-col overflow-hidden"
                      style={{ paddingBottom: 'env(safe-area-inset-bottom, 0px)' }}
                    >
                    <div className="px-4 py-2 border-b border-fantasy-border/30 flex items-center justify-between gap-2 shrink-0">
                      <span className="text-xs font-semibold uppercase tracking-wider text-fantasy-accent">
                        {ui.mobileSheet === 'npcs'
                          ? t('scene.present', 'Present in Scene')
                          : ui.mobileSheet === 'outcome'
                            ? t('scene.outcomes_title', 'Outcomes')
                            : t('nav.actions_dock', 'Special Actions')}
                      </span>
                      <MotionButton
                        onClick={() => ui.setMobileSheet(null)}
                        className="hk-icon-btn h-7 min-w-7"
                        aria-label={t('common.close', 'Close')}
                      >
                        <X size={16} />
                      </MotionButton>
                    </div>

                    {ui.mobileSheet === 'npcs' && (
                      <div className="flex-initial min-h-0 flex flex-col overflow-hidden">
                        {ui.inspectedSceneNpc && resolvedSceneNpcProfile ? (
                          <NpcProfileSideCard
                            isSheet
                            profile={resolvedSceneNpcProfile}
                            session={session}
                            codexHook={codex}
                            onBack={() => ui.setInspectedSceneNpc(null)}
                            onClose={() => ui.setMobileSheet(null)}
                            onOpenInRoster={ui.handleOpenNpcInRoster}
                            onInspectLinkedNpc={(linkedName) => ui.setInspectedSceneNpc(linkedName)}
                          />
                        ) : (
                          <div className="flex-1 min-h-0 flex flex-col gap-2 overflow-hidden">
                            <PresentNpcsCard
                              session={session}
                              onSelectContact={ui.handleInspectSceneNpc}
                              selectedNpcName={ui.inspectedSceneNpc}
                              showSocialMeter={(settings.settings?.show_social_meter ?? 0) === 1}
                              showStageCode={!isShareMode}
                              onQuickAction={handleAction}
                              isSheet
                              className="flex-initial min-h-0"
                            />
                            <SceneStatusCard
                              session={session}
                              showStageCode={!isShareMode}
                              isSheet
                              className="flex-initial min-h-0"
                            />
                          </div>
                        )}
                      </div>
                    )}

                    {ui.mobileSheet === 'outcome' && (
                      <LatestOutcomeCard
                        session={session}
                        isSheet
                        onOpenHistory={() => {
                          ui.setMobileSheet(null);
                          ui.openHistoryAtTurn(null, '', 'outcomes');
                        }}
                        className="flex-1"
                      />
                    )}

                    {ui.mobileSheet === 'actions' && (
                      <div className="p-3 overflow-y-auto custom-scrollbar">
                        {!isShareMode && Boolean(user?.user_id) && inSandboxRoom && (
                          <DebugSandboxPanel
                            isSheet
                            user={user}
                            session={session}
                            processingTurn={turnActions.turnBusy}
                            onAction={(payload) => {
                              ui.setMobileSheet(null);
                              turnActions.handleAction(payload);
                            }}
                            onSessionUpdated={setSession}
                            onRefreshCharacter={refreshCharacter}
                            onRefreshCodex={codex.refreshCodex}
                            onRefreshSettings={settings.fetchSettings}
                          />
                        )}
                        <TacticalActionDock
                          {...dockProps}
                          compact
                          onOpenExamine={closeSheetThen(() => ui.setExamineModalOpen(true))}
                          onOpenQuickBelt={closeSheetThen(() => {
                            ui.setUseItemInitialTarget(null);
                            ui.setQuickBeltModalOpen(true);
                          })}
                          onOpenGiveGift={closeSheetThen(() => {
                            ui.setGiveGiftInitialTarget(null);
                            ui.setGiveGiftModalOpen(true);
                          })}
                        />
                      </div>
                    )}
                    </div>
                  </motion.div>
                </motion.div>
              )}
            </AnimatePresence>
          </>,
          document.body
        )}

      <GameViewModals
        session={session}
        setSession={setSession}
        user={user}
        authActions={authActions}
        character={character}
        inventory={inventory}
        codex={codex}
        phone={phone}
        settings={settings}
        inCombat={inCombat}
        onPreviewPriority={setCombatPreviewPriority}
        isStealthActive={turnActions.isStealthActive}
        processingTurn={turnActions.turnBusy}
        rerollImage={rerollImage}
        rerollingImage={rerollingImage}
        handleFastTravel={turnActions.handleFastTravel}
        handleAction={turnActions.handleAction}
        handlePrefillAction={ui.handlePrefillAction}
        handleSessionLoaded={turnActions.handleSessionLoaded}
        handleCheckpointLoaded={handleCheckpointLoadedWithToastReset}
        refreshCharacter={refreshCharacter}
        onSessionPatch={handleSessionComfortPatch}
        onCharacterImported={handleCharacterImported}
        onOpenOfflineReader={onOpenOfflineReader}
        tapestry={chronicleTapestry}
        historyModalOpen={ui.historyModalOpen}
        setHistoryModalOpen={ui.setHistoryModalOpen}
        historyTargetTurn={ui.historyTargetTurn}
        historyTargetPulse={ui.historyTargetPulse}
        historyInitialQuery={ui.historyInitialQuery}
        historyInitialView={ui.historyInitialView}
        onConsumeHistoryTarget={ui.handleConsumeHistoryTarget}
        worldMapExpandedOpen={ui.worldMapExpandedOpen}
        setWorldMapExpandedOpen={ui.setWorldMapExpandedOpen}
        worldMapTargetLocation={ui.worldMapTargetLocation}
        setWorldMapTargetLocation={ui.setWorldMapTargetLocation}
        merchantModalOpen={ui.merchantModalOpen}
        setMerchantModalOpen={ui.setMerchantModalOpen}
        bountyBoardModalOpen={ui.bountyBoardModalOpen}
        setBountyBoardModalOpen={ui.setBountyBoardModalOpen}
        bountyBoardFactionId={ui.bountyBoardFactionId}
        setBountyBoardFactionId={ui.setBountyBoardFactionId}
        phoneModalOpen={ui.isPhoneOverlayOpen}
        setPhoneModalOpen={ui.setPhoneModalOpen}
        phoneTurnBusy={turnActions.turnBusy}
        onTogglePhoneDock={onTogglePhoneDockWithPref}
        phoneActiveApp={ui.phoneActiveApp}
        onPhoneActiveAppChange={ui.setPhoneActiveApp}
        preservePhoneAppOnOpen={ui.preservePhoneAppOnOpen}
        phoneInitialNpc={ui.phoneInitialNpc}
        setPhoneInitialNpc={ui.setPhoneInitialNpc}
        savesModalOpen={ui.savesModalOpen}
        setSavesModalOpen={ui.setSavesModalOpen}
        settingsModalOpen={ui.settingsModalOpen}
        setSettingsModalOpen={ui.setSettingsModalOpen}
        settingsInitialTab={ui.settingsInitialTab}
        examineModalOpen={ui.examineModalOpen}
        setExamineModalOpen={ui.setExamineModalOpen}
        quickBeltModalOpen={ui.quickBeltModalOpen}
        setQuickBeltModalOpen={ui.setQuickBeltModalOpen}
        useItemInitialTarget={ui.useItemInitialTarget}
        setUseItemInitialTarget={ui.setUseItemInitialTarget}
        giveGiftModalOpen={ui.giveGiftModalOpen}
        setGiveGiftModalOpen={ui.setGiveGiftModalOpen}
        giveGiftInitialTarget={ui.giveGiftInitialTarget}
        setGiveGiftInitialTarget={ui.setGiveGiftInitialTarget}
        contractsModalOpen={ui.contractsModalOpen}
        setContractsModalOpen={ui.setContractsModalOpen}
        timeSkipModalOpen={ui.timeSkipModalOpen}
        setTimeSkipModalOpen={ui.setTimeSkipModalOpen}
        calendarModalOpen={ui.calendarModalOpen}
        setCalendarModalOpen={ui.setCalendarModalOpen}
        weatherModalOpen={ui.weatherModalOpen}
        setWeatherModalOpen={ui.setWeatherModalOpen}
        clockFormat={clockFormat}
        endSessionConfirmOpen={turnActions.endSessionConfirmOpen}
        setEndSessionConfirmOpen={turnActions.setEndSessionConfirmOpen}
        endingSessionBusy={turnActions.endingSessionBusy}
        onConfirmEndSession={turnActions.handleConfirmEndSession}
        commandPaletteOpen={ui.commandPaletteOpen}
        setCommandPaletteOpen={ui.setCommandPaletteOpen}
        hotkeysModalOpen={ui.hotkeysModalOpen}
        setHotkeysModalOpen={ui.setHotkeysModalOpen}
        retryConfirmOpen={turnActions.retryConfirmOpen}
        setRetryConfirmOpen={turnActions.setRetryConfirmOpen}
        retryingBusy={turnActions.retryingBusy}
        onConfirmRetry={turnActions.handleConfirmRetry}
        proseEntityIndex={proseEntityIndex}
        proseEntityLinks={proseEntityLinks}
        entityJumpHandlers={ui.entityJumpHandlers}
        speakingTurnId={speechState.speakingTurnId}
        speechSupported={speechSupported}
        onToggleReadAloudTurn={handleToggleReadAloudTurn}
        onPlayAllFromHistory={(rows, startIdx) => handlePlayAllTurns(rows, startIdx, 'hist')}
        onStopSpeech={handleStopSpeech}
        commandPaletteProps={{
          isSmartphoneAvailable,
          readingMode,
          showPercentages: (settings.settings?.show_percentages ?? 1) === 1,
          zenFocus: Boolean(hud.zenFocus),
          acrylicMode,
          sfxEnabled,
          onSelectChoice: turnActions.handleAction,
          onOpenWorldMap: () => ui.openWorldMap(null),
          onOpenExamine: () => {
            if (session?.id) ui.setExamineModalOpen(true);
          },
          onOpenPhone: handleOpenPhoneFresh,
          onOpenSaves: () => ui.setSavesModalOpen(true),
          onOpenHistory: (turnNum = null, q = '') => ui.openHistoryAtTurn(turnNum, q),
          onOpenInventory: () => ui.openUtilityTabFromShortcut('inventory'),
          onOpenCodex: () => ui.openUtilityTabFromShortcut('codex'),
          onOpenQuests: () => ui.openUtilityTabFromShortcut('quests'),
          onOpenClues: () => {
            ui.setTargetQuestSubTab('caseboard');
            ui.setTargetQuestSubTabPulse((prev) => prev + 1);
            ui.openUtilityTabFromShortcut('quests');
          },
          onOpenTimeSkip: () => {
            if (!turnActions.turnBusy && !inCombat) ui.setTimeSkipModalOpen(true);
          },
          onOpenCalendar: () => ui.setCalendarModalOpen(true),
          onOpenWeather: () => ui.setWeatherModalOpen(true),
          onOpenSettings: () => ui.openSettings('gameplay'),
          onOpenHotkeys: () => ui.openSettings('shortcuts'),
          onInspectNpc: ui.handleInspectNpcFromPalette,
          onOpenLocation: (locName) => ui.openWorldMap(locName),
          onOpenMessageContact: ui.handleMessageContact,
          onInspectItem: (item) => {
            if (!item) return;
            ui.setTargetItemId(item.id);
            ui.setTargetItemPulse((prev) => prev + 1);
            ui.openUtilityTabFromShortcut('inventory');
          },
          onInspectSpell: (spellName) => {
            if (!spellName) return;
            ui.setTargetSpellName(spellName);
            ui.setTargetSpellPulse((prev) => prev + 1);
            ui.openUtilityTabFromShortcut('hero');
          },
          onOpenLoreEntity: (name) => {
            if (!name) return;
            ui.entityJumpHandlers.onJumpLore({ name });
          },
          onToggleReadingMode: () =>
            setReadingMode(readingMode === 'scene' ? 'continuous' : 'scene'),
          onToggleShowPercentages: () => {
            const cur = (settings.settings?.show_percentages ?? 1) === 1;
            settings.updateSettings?.({ show_percentages: cur ? 0 : 1 });
          },
          onToggleZenFocus: ui.handleToggleZenFocus,
          onCycleAcrylicMode: cycleAcrylicMode,
          onToggleAudioMute: toggleSfxEnabled,
        }}
      />

      <AnimatePresence>
        {seasonArrivalToast &&
          (() => {
            const meta = getSeasonMeta(seasonArrivalToast.season);
            const ToastSeasonIcon = meta.Icon;
            const seasonName = formatSeasonLabel(seasonArrivalToast.season, t);
            const toastKind = seasonArrivalToast.kind || 'season';
            const uiLangCode = i18n?.language || 'en';
            const primaryFestObj = {
              id: seasonArrivalToast.festival_id,
              title: seasonArrivalToast.festival_title,
              short_summary: seasonArrivalToast.festival_summary,
              titles: seasonArrivalToast.festival_titles,
              short_summaries: seasonArrivalToast.festival_summaries,
              emoji: seasonArrivalToast.festival_emoji,
              kind: seasonArrivalToast.festival_kind || 'landmark',
              is_occult: Boolean(seasonArrivalToast.is_occult),
            };
            const toastFests =
              Array.isArray(seasonArrivalToast.festivals) &&
              seasonArrivalToast.festivals.length > 0
                ? seasonArrivalToast.festivals
                : seasonArrivalToast.festival_title || seasonArrivalToast.festival_id
                  ? [primaryFestObj]
                  : [];
            const joinedFestTitles = toastFests
              .map((f) => resolveLocalizedFestivalTitle(f, uiLangCode, t))
              .filter(Boolean)
              .join(' & ');
            const festSummaryText =
              resolveLocalizedFestivalSummary(toastFests[0] || primaryFestObj, uiLangCode, t) ||
              t('calendar.arrival_festival_body', {
                title: joinedFestTitles || seasonName,
                defaultValue: 'Special festivities and local events are underway today.',
              });
            const isFestToast = toastKind.includes('festival') && toastFests.length > 0;
            const hasSeasonPart = toastKind.includes('season');
            const hasPlayerBday = Boolean(seasonArrivalToast.has_player_birthday || toastKind.includes('player_birthday'));
            const hasSharedBday = Boolean(seasonArrivalToast.has_shared_birthday);
            const festMeta = isFestToast ? getFestivalBadgeMeta(toastFests[0]) : null;
            const playerBdayMeta = hasPlayerBday ? getFestivalBadgeMeta({ kind: 'player_birthday' }) : null;
            const ToastIcon =
              hasPlayerBday && !isFestToast && !hasSeasonPart && playerBdayMeta
                ? playerBdayMeta.Icon
                : toastKind === 'festival' && festMeta
                  ? festMeta.Icon
                  : ToastSeasonIcon;
            const iconBoxClass =
              hasPlayerBday && !isFestToast && !hasSeasonPart && playerBdayMeta
                ? playerBdayMeta.badgeClass
                : toastKind === 'festival' && festMeta
                  ? festMeta.badgeClass
                  : meta.badgeClass;
            const iconColorClass =
              hasPlayerBday && !isFestToast && !hasSeasonPart && playerBdayMeta
                ? playerBdayMeta.colorClass
                : toastKind === 'festival' && festMeta
                  ? festMeta.colorClass
                  : meta.colorClass;
            const cardBorderClass =
              hasPlayerBday && !isFestToast
                ? 'border-amber-300/60'
                : isFestToast && festMeta
                  ? festMeta.category === 'occult'
                    ? 'border-violet-400/45'
                    : 'border-amber-400/45'
                  : meta.borderClass;
            const pBdayNames = Array.isArray(seasonArrivalToast.player_birthdays)
              ? seasonArrivalToast.player_birthdays.map((pb) => pb?.name).filter(Boolean).join(', ')
              : '';
            const sharedNpcNames = Array.isArray(seasonArrivalToast.shared_npc_birthdays)
              ? seasonArrivalToast.shared_npc_birthdays.map((nb) => nb?.name || nb?.npc_key).filter(Boolean).join(', ')
              : '';

            return (
              <motion.div
                key={seasonArrivalToast.id}
                data-testid="season-arrival-toast"
                data-toast-kind={toastKind}
                role="status"
                aria-live="polite"
                initial={reducedMotion ? { opacity: 1 } : { opacity: 0, y: 16, scale: 0.97 }}
                animate={{ opacity: 1, y: 0, scale: 1 }}
                exit={reducedMotion ? { opacity: 0 } : { opacity: 0, y: 12, scale: 0.97 }}
                transition={SPRING_PANEL}
                className={`fixed bottom-5 right-4 sm:right-6 z-40 max-w-xs rounded-2xl border shadow-2xl px-3.5 py-3 flex items-start gap-2.5 hk-acrylic hk-popover ${cardBorderClass}`}
              >
                <button
                  type="button"
                  onClick={() => {
                    setSeasonArrivalToast(null);
                    ui.setCalendarModalOpen(true);
                  }}
                  className="flex items-start gap-2.5 text-left min-w-0 flex-1"
                >
                  <span className={`w-8 h-8 rounded-xl grid place-items-center shrink-0 ${iconBoxClass}`}>
                    <ToastIcon size={16} className={iconColorClass} aria-hidden="true" />
                  </span>
                  <span className="min-w-0 space-y-0.5 block">
                    {hasSeasonPart && isFestToast ? (
                      <>
                        <span className="block text-xs font-rpg font-bold text-gray-100 leading-snug">
                          {t('calendar.arrival_season_festival_title', {
                            season: seasonName,
                            year: seasonArrivalToast.year,
                            defaultValue: `${seasonName} Arrives (Year ${seasonArrivalToast.year})`,
                          })}
                        </span>
                        {joinedFestTitles && (
                          <span className="block text-[11px] font-semibold text-amber-200 leading-snug">
                            {joinedFestTitles}
                          </span>
                        )}
                        <span className="block text-[11px] text-gray-300 leading-snug">
                          {festSummaryText}
                        </span>
                      </>
                    ) : isFestToast ? (
                      <>
                        <span className="block text-xs font-rpg font-bold text-gray-100 leading-snug">
                          {joinedFestTitles ||
                            t('calendar.arrival_festival_title', 'Festival Arrives')}
                        </span>
                        <span className="block text-[11px] text-gray-300 leading-snug">
                          {festSummaryText}
                        </span>
                      </>
                    ) : hasSeasonPart ? (
                      <>
                        <span className="block text-xs font-rpg font-bold text-gray-100 leading-snug">
                          {t('calendar.arrival_toast_title', {
                            season: seasonName,
                            defaultValue: `${seasonName} Arrives`,
                          })}
                        </span>
                        <span className="block text-[11px] text-gray-300 leading-snug">
                          {t('calendar.arrival_toast_body', {
                            season: seasonName,
                            year: seasonArrivalToast.year,
                            defaultValue: `The season turns to ${seasonName} (Year ${seasonArrivalToast.year}).`,
                          })}
                        </span>
                      </>
                    ) : null}
                    {hasPlayerBday && (
                      <span
                        data-testid="arrival-toast-player-birthday"
                        className="block text-[11px] font-semibold text-amber-200 leading-snug pt-0.5"
                      >
                        {pBdayNames
                          ? t('calendar.arrival_player_birthday_named', {
                              names: pBdayNames,
                              defaultValue: `Happy Birthday, ${pBdayNames}!`,
                            })
                          : seasonArrivalToast.player_birthday_title ||
                            t('calendar.arrival_player_birthday_title', 'Happy Birthday!')}
                      </span>
                    )}
                    {hasSharedBday && (
                      <span
                        data-testid="arrival-toast-shared-birthday"
                        className="block text-[11px] text-pink-200 leading-snug"
                      >
                        {seasonArrivalToast.shared_birthday_note ||
                          t('calendar.arrival_shared_birthday_note', {
                            names: sharedNpcNames,
                            defaultValue: `Shared Birthday with ${sharedNpcNames}!`,
                          })}
                      </span>
                    )}
                  </span>
                </button>
                <button
                  type="button"
                  onClick={() => setSeasonArrivalToast(null)}
                  aria-label={t('common.close', 'Close')}
                  className="p-1 rounded-lg text-gray-400 hover:text-white hover:bg-gray-500/15 shrink-0"
                >
                  <X size={14} aria-hidden="true" />
                </button>
              </motion.div>
            );
          })()}
      </AnimatePresence>

      <PhoneNotificationToast
        toasts={phoneToasts}
        onDismiss={dismissPhoneToast}
        onOpenChat={(npcId) => {
          if (inCombat) return;
          ui.setPreservePhoneAppOnOpen(true);
          ui.setPhoneActiveApp('dms');
          if (npcId) ui.setPhoneInitialNpc(npcId);
          ui.setPhoneModalOpen(true);
          if (phonePrefs?.docked) ui.setRightRailTab('phone');
        }}
        onOpenFeed={() => {
          if (inCombat) return;
          ui.setPreservePhoneAppOnOpen(true);
          ui.setPhoneActiveApp('feed');
          ui.setPhoneModalOpen(true);
          if (phonePrefs?.docked) ui.setRightRailTab('phone');
        }}
      />
    </div>
  );
};

export default GameView;

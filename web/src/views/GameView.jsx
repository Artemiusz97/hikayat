import { lazy, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import {
  ArrowLeft,
  Bookmark,
  BookOpen,
  BookUser,
  Check,
  ChevronDown,
  Compass,
  DoorOpen,
  Download,
  FlagOff,
  Flame,
  Focus,
  FileJson,
  History,
  Image as ImageIcon,
  Keyboard,
  LogOut,
  Menu,
  Package,
  Printer,
  ScrollText,
  Search,
  Share2,
  Sliders,
  Smartphone,
  User,
  Users,
  Volume2,
  VolumeX,
  X,
  Zap,
} from 'lucide-react';
import { AnimatePresence, motion, useReducedMotion } from 'motion/react';
import { useTranslation } from 'react-i18next';
import { apiCall } from '../api/client';
import NpcProfileSideCard from '../components/Sidebar/contacts/NpcProfileSideCard';
import {
  EpistemicWatchStrip,
  LatestOutcomeCard,
  PresentNpcsCard,
} from '../components/Sidebar/WorldOutcomeSidebar';
import StoryFeed from '../components/StoryFeed/StoryFeed';
import { getOutcomeTierTheme } from '../components/StoryFeed/HistoryCard';
import ActionPanel from '../components/ActionPanel/ActionPanel';
import TacticalActionDock from '../components/Sidebar/TacticalActionDock';
import PhoneNotificationToast, {
  detectNewPhoneNotifications,
} from '../components/Phone/PhoneNotificationToast';
import LanguageSwitcher from '../components/Common/LanguageSwitcher';
import ThemeSwitcher from '../components/Common/ThemeSwitcher';
import AcrylicModeSwitcher from '../components/Common/AcrylicModeSwitcher';
import GameMenu from '../components/Common/GameMenu';
import GuestNudgeBanner from '../components/Common/GuestNudgeBanner';
import {
  AcrylicPanel,
  CollapsibleSection,
  EASE_OUT,
  LazyMount,
  MotionButton,
  SPRING_PANEL,
} from '../components/Common/MotionPrimitives';
import { copyToClipboard } from '../utils/clipboard';
import { useEscapeLayer } from '../hooks/useEscapeLayer';
import { useGameHotkeys } from '../hooks/useGameHotkeys';
import { useMediaQuery } from '../hooks/useMediaQuery';
import { useInventory } from '../hooks/useInventory';
import { useCodex } from '../hooks/useCodex';
import { usePhone } from '../hooks/usePhone';
import { useSettings } from '../hooks/useSettings';
import { useTabTurnNotification } from '../hooks/useTabTurnNotification';
import { useUiPreferences } from '../theme/UiPreferencesProvider';
import { formatCleanLocation } from '../utils/locationFormat';
import { buildProseEntityIndex } from '../utils/proseEntityLinker';
import { resolveLocalizedDeviceName } from '../utils/phoneDevice';
import { buildInviteLink } from '../utils/pendingJoin';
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
import {
  buildChronicleEpubFilename,
  buildPortableSaveFilename,
  downloadChronicleEpub,
  downloadChronicleHtml,
  downloadChronicleMarkdown,
  downloadPortableSaveBundle,
} from '../utils/chronicleExport';
import { isAnomalousScenarioKey, isCoopSession, isValidSessionId } from '../utils/session';
import { matchesNpcIdentity, resolveSceneNpcProfile } from '../utils/npcProfile';
import { isAnomalousNpc, normalizeActorName } from '../utils/sceneTargets';
import GameTopLeftControls from './GameTopLeftControls';
import GameLeftDrawerContent from './GameLeftDrawerContent';
import GameViewModals from './GameViewModals';

const DockedPhoneModal = lazy(() => import('../components/Phone/PhoneModal'));

const GameView = ({
  user,
  authActions = null,
  character,
  refreshCharacter,
  refreshCharacters = null,
  allocateStatPoint,
  session,
  setSession,
  refreshSession,
  lastSyncTimestamp,
  wsStatus = 'idle',
  processingTurn,
  pendingAction,
  isStreaming,
  isThinking = false,
  cancellingTurn = false,
  streamingNarrative,
  streamingState,
  waitingForParty,
  partyStatus,
  partyChatMessages = [],
  onlineUserIds = [],
  sendPartyChat,
  regenerateInviteCode = null,
  kickPartyMember = null,
  leaveCoopSession = null,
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
  const reducedMotion = useReducedMotion();
  const isDesktop = useMediaQuery('(min-width: 1280px)');
  const isUltrawide = useMediaQuery('(min-width: 1536px)');
  const {
    hud,
    clockFormat,
    readingMode,
    setReadingMode,
    acrylicMode,
    cycleAcrylicMode,
    rollRevealAnimation,
    proseEntityLinks,
    exportIncludeArt,
    setExportIncludeArt,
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

  const [activeUtilityTab, setActiveUtilityTab] = useState('hero');
  const [mobileSheet, setMobileSheet] = useState(null); // null | 'npcs' | 'outcome' | 'actions'
  const [historyModalOpen, setHistoryModalOpen] = useState(false);
  const [worldMapExpandedOpen, setWorldMapExpandedOpen] = useState(false);
  const [worldMapTargetLocation, setWorldMapTargetLocation] = useState(null);

  const [phoneModalOpen, setPhoneModalOpen] = useState(false);
  const [rightRailTab, setRightRailTab] = useState('hud'); // 'phone' | 'hud'
  const [phoneActiveApp, setPhoneActiveApp] = useState('home');
  const [preservePhoneAppOnOpen, setPreservePhoneAppOnOpen] = useState(false);
  const [phoneToasts, setPhoneToasts] = useState([]);
  const [speechState, setSpeechState] = useState(() => getSpeechState());
  const restoreDockedPhoneOnZenExitRef = useRef(false);
  const [merchantModalOpen, setMerchantModalOpen] = useState(false);
  const [savesModalOpen, setSavesModalOpen] = useState(false);
  const [settingsModalOpen, setSettingsModalOpen] = useState(false);
  const [settingsInitialTab, setSettingsInitialTab] = useState('preferences');
  const [leaveCoopConfirmOpen, setLeaveCoopConfirmOpen] = useState(false);
  const [leavingCoopBusy, setLeavingCoopBusy] = useState(false);
  const [timeSkipModalOpen, setTimeSkipModalOpen] = useState(false);
  const [quickBeltModalOpen, setQuickBeltModalOpen] = useState(false);
  const [giveGiftModalOpen, setGiveGiftModalOpen] = useState(false);
  const [examineModalOpen, setExamineModalOpen] = useState(false);
  const [useItemInitialTarget, setUseItemInitialTarget] = useState(null);
  const [giveGiftInitialTarget, setGiveGiftInitialTarget] = useState(null);
  const [contractsModalOpen, setContractsModalOpen] = useState(false);
  const [commandPaletteOpen, setCommandPaletteOpen] = useState(false);
  const [hotkeysModalOpen, setHotkeysModalOpen] = useState(false);
  const [retryConfirmOpen, setRetryConfirmOpen] = useState(false);
  const [retryingBusy, setRetryingBusy] = useState(false);
  const [targetItemId, setTargetItemId] = useState(null);
  const [targetItemPulse, setTargetItemPulse] = useState(0);
  const [targetSpellName, setTargetSpellName] = useState(null);
  const [targetSpellPulse, setTargetSpellPulse] = useState(0);
  const [targetQuestSubTab, setTargetQuestSubTab] = useState(null);
  const [targetQuestSubTabPulse, setTargetQuestSubTabPulse] = useState(0);
  const [targetLoreName, setTargetLoreName] = useState(null);
  const [targetLorePulse, setTargetLorePulse] = useState(0);
  const actionPanelRef = useRef(null);
  const inspectedNpcRequirePresentRef = useRef(true);

  const [selectedCombatTarget, setSelectedCombatTarget] = useState(null);
  const [headerCopied, setHeaderCopied] = useState(false);
  const [endSessionConfirmOpen, setEndSessionConfirmOpen] = useState(false);
  const [endingSessionBusy, setEndingSessionBusy] = useState(false);
  const headerCopyTimerRef = useRef(null);
  const [targetContactName, setTargetContactName] = useState(null);
  const [targetContactPulse, setTargetContactPulse] = useState(0);
  const [inspectedSceneNpc, setInspectedSceneNpc] = useState(null);
  const [phoneInitialNpc, setPhoneInitialNpc] = useState(null);
  const [prefillActionText, setPrefillActionText] = useState('');
  const [prefillActionPulse, setPrefillActionPulse] = useState(0);
  const [isStealthActive, setIsStealthActive] = useState(false);
  const [stealthError, setStealthError] = useState(null);
  const stealthPendingRef = useRef(false);
  const [lastSeenChatCount, setLastSeenChatCount] = useState(
    () => partyChatMessages.length
  );

  const inventory = useInventory(user);
  const codex = useCodex(session?.id, user, session, refreshSession);
  const phone = usePhone(session?.id, user);
  const settings = useSettings(user?.user_id);

  const openSettings = useCallback((tab = 'preferences') => {
    setSettingsInitialTab(tab);
    setSettingsModalOpen(true);
  }, []);

  const speechSupported = isSpeechSupported();
  const narrationLang =
    session?.narration_language ||
    settings.settings?.narration_language ||
    i18n.language ||
    'en';

  useEffect(() => subscribeSpeechState(setSpeechState), []);

  useEffect(() => () => {
    stopSpeech();
  }, []);

  useEffect(() => {
    stopSpeech();
  }, [session?.id]);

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

  const handleBecameMyTurn = useCallback(() => {
    playSfx('coopTurn', {
      eventId: `coop-turn:${session?.id ?? 's'}:${session?.turn_count ?? 0}:${session?.current_turn_index ?? 0}`,
    });
  }, [session?.id, session?.turn_count, session?.current_turn_index]);

  const tabNotificationCopy = useMemo(
    () => ({
      appTitle: t('nav.title', 'Hikayat'),
      turnReadyGeneric: t('notifications.turn_ready_generic', 'Your scene is ready'),
      yourTurnGeneric: t('notifications.your_turn_generic', 'Your turn in co-op'),
      coopUpdateGeneric: t('notifications.coop_update_generic', 'New activity in your co-op chronicle'),
    }),
    [t]
  );

  useTabTurnNotification({
    session,
    userId: user?.user_id,
    processingTurn,
    isStreaming,
    waitingForParty,
    lastSyncTimestamp,
    readyTitle: t('tab_notify.turn_ready', '✦ Turn Ready — Hikayat'),
    yourTurnTitle: t('tab_notify.your_turn', '✦ Your Turn! — Hikayat'),
    notificationsEnabled,
    notificationPreviews,
    onBecameMyTurn: handleBecameMyTurn,
    notificationCopy: tabNotificationCopy,
  });

  const resolvedSceneNpcProfile = useMemo(
    () =>
      inspectedSceneNpc
        ? resolveSceneNpcProfile(inspectedSceneNpc, session, codex)
        : null,
    [inspectedSceneNpc, session, codex]
  );

  const isPartyTabVisible =
    hud.leftPanel === 'utility' && activeUtilityTab === 'party';

  useEffect(() => {
    if (isPartyTabVisible) {
      setLastSeenChatCount(partyChatMessages.length);
    }
  }, [isPartyTabVisible, partyChatMessages.length]);

  const unreadChatCount = isPartyTabVisible
    ? 0
    : Math.max(0, partyChatMessages.length - lastSeenChatCount);

  useEffect(() => () => {
    if (headerCopyTimerRef.current) clearTimeout(headerCopyTimerRef.current);
  }, []);

  useEscapeLayer(
    !isDesktop && hud.leftPanel !== null,
    () => setHudField('leftPanel', null),
    'mobile-left-drawer-esc'
  );
  useEscapeLayer(
    !isDesktop && mobileSheet !== null,
    () => setMobileSheet(null),
    'mobile-sheet-esc'
  );

  useEffect(() => {
    if (!inspectedSceneNpc || !inspectedNpcRequirePresentRef.current) return;
    const currentList = Array.isArray(session?.current_npcs) ? session.current_npcs : [];
    const stillPresent = currentList.some(
      (entry) =>
        !isAnomalousNpc(entry) &&
        matchesNpcIdentity(entry, inspectedSceneNpc)
    );
    if (!stillPresent) {
      setInspectedSceneNpc(null);
    }
  }, [inspectedSceneNpc, session?.current_npcs]);

  useEffect(() => {
    setInspectedSceneNpc(null);
  }, [session?.id]);

  useEffect(() => {
    if (!isDesktop && mobileSheet !== 'npcs' && inspectedSceneNpc) {
      setInspectedSceneNpc(null);
    }
  }, [isDesktop, mobileSheet, inspectedSceneNpc]);

  useEscapeLayer(
    isDesktop && Boolean(inspectedSceneNpc),
    () => setInspectedSceneNpc(null),
    'npc-profile-side-esc'
  );
  useEscapeLayer(
    !isDesktop && mobileSheet === 'npcs' && Boolean(inspectedSceneNpc),
    () => setInspectedSceneNpc(null),
    'mobile-npc-profile-esc'
  );

  const handleConfirmEndSession = async () => {
    if (!endSession || endingSessionBusy) return;
    setEndingSessionBusy(true);
    try {
      await endSession();
      setEndSessionConfirmOpen(false);
    } finally {
      setEndingSessionBusy(false);
    }
  };

  const handleConfirmLeaveCoop = async () => {
    if (!leaveCoopSession || leavingCoopBusy) return;
    setLeavingCoopBusy(true);
    try {
      await leaveCoopSession();
      setLeaveCoopConfirmOpen(false);
    } finally {
      setLeavingCoopBusy(false);
    }
  };

  const handleConsumeTargetContact = useCallback(() => {
    setTargetContactName(null);
  }, []);

  const handleConsumeTargetItem = useCallback(() => {
    setTargetItemId(null);
  }, []);

  const handleConsumeTargetSpell = useCallback(() => {
    setTargetSpellName(null);
  }, []);

  const handleConsumeTargetQuestSubTab = useCallback(() => {
    setTargetQuestSubTab(null);
  }, []);

  const handleConsumeTargetLore = useCallback(() => {
    setTargetLoreName(null);
  }, []);

  const handleOpenNpcInRoster = (name, preferredTarget = null) => {
    setInspectedSceneNpc(null);
    setTargetContactName(name);
    setTargetContactPulse((prev) => prev + 1);
    const needle = String(name ?? '').trim().toLowerCase();
    const isPersonalOrAcq =
      preferredTarget === 'contacts' ||
      preferredTarget === 'acquaintances' ||
      (preferredTarget !== 'codex' &&
        needle &&
        ((codex.contacts || []).some(
          (c) =>
            !c.is_dispatch_channel &&
            (String(c.name ?? '').trim().toLowerCase() === needle ||
              String(c.id ?? '').trim().toLowerCase() === needle ||
              String(c.npc_id ?? '').trim().toLowerCase() === needle)
        ) ||
          (codex.acquaintances || []).some(
            (a) =>
              String(a.name ?? '').trim().toLowerCase() === needle ||
              String(a.id ?? '').trim().toLowerCase() === needle ||
              String(a.npc_id ?? '').trim().toLowerCase() === needle ||
              String(a.npc_key ?? '').trim().toLowerCase() === needle
          )));
    if (isDesktop && hud.zenFocus) {
      setHudField('zenFocus', false);
    }
    setActiveUtilityTab(isPersonalOrAcq ? 'contacts' : 'codex');
    setMobileSheet(null);
    setHudField('leftPanel', 'utility');
  };

  const handleInspectSceneNpc = (name) => {
    const cleanTarget = normalizeActorName(name).toLowerCase();
    if (!cleanTarget) return;
    inspectedNpcRequirePresentRef.current = true;
    setInspectedSceneNpc((prev) =>
      prev && (normalizeActorName(prev).toLowerCase() === cleanTarget || matchesNpcIdentity({ name: prev }, name))
        ? null
        : name
    );
  };

  const handleInspectNpcFromPalette = useCallback(
    (name, { isPresent = false } = {}) => {
      const cleanName = normalizeActorName(name) || String(name || '').trim();
      if (!cleanName) return;
      inspectedNpcRequirePresentRef.current = Boolean(isPresent);
      setInspectedSceneNpc(cleanName);
      if (!isDesktop) {
        setMobileSheet('npcs');
      }
    },
    [isDesktop]
  );

  const handleMessageContact = (npc) => {
    const npcKey = typeof npc === 'string' ? npc : npc?.npc_id || npc?.name;
    if (!npcKey) return;
    if (!isDesktop) setHudField('leftPanel', null);
    setMobileSheet(null);
    setPreservePhoneAppOnOpen(false);
    setPhoneActiveApp('dms');
    setPhoneInitialNpc(npcKey);
    setPhoneModalOpen(true);
    if (phonePrefs?.docked) {
      setRightRailTab('phone');
    }
  };

  const openWorldMap = (targetLoc) => {
    if (isDesktop && hud.zenFocus) {
      setHudField('zenFocus', false);
    }
    setWorldMapTargetLocation(typeof targetLoc === 'string' ? targetLoc : null);
    setMobileSheet(null);
    setHudField('leftPanel', 'map');
  };

  const handleShareAdventure = async () => {
    try {
      let shareUrl = window.location.origin;
      try {
        const res = await apiCall('/api/server/public-url');
        if (res?.public_url) {
          shareUrl = res.public_url;
        }
      } catch {
        // fallback
      }
      const inviteLink = buildInviteLink(session?.invite_code || session?.id, shareUrl);
      if (await copyToClipboard(inviteLink)) {
        setHeaderCopied(true);
        if (headerCopyTimerRef.current) clearTimeout(headerCopyTimerRef.current);
        headerCopyTimerRef.current = setTimeout(() => setHeaderCopied(false), 2500);
      }
    } catch (e) {
      console.error('Failed to copy adventure link:', e);
    }
  };

  const chronicleTapestry =
    codex?.campaignSpine?.chronicle_tapestry || session?.chronicle_tapestry || null;

  const hasExportableProse = Boolean(
    session &&
      ((Array.isArray(session.history) && session.history.length > 0) ||
        String(session.narrative || '').trim())
  );

  const handleExportMarkdown = () => {
    if (!hasExportableProse) {
      setSavesModalOpen(true);
      return;
    }
    downloadChronicleMarkdown(session, { character, tapestry: chronicleTapestry });
  };

  const handleExportHtml = () => {
    if (!hasExportableProse) {
      setSavesModalOpen(true);
      return;
    }
    downloadChronicleHtml(session, {
      character,
      tapestry: chronicleTapestry,
      embedImages: Boolean(exportIncludeArt),
    }).catch(() => {});
  };

  const handleExportEpub = () => {
    if (!session?.id) {
      setSavesModalOpen(true);
      return;
    }
    const incFlag = exportIncludeArt ? 1 : 0;
    downloadChronicleEpub(
      `/api/adventure/${session.id}/export/epub?include_images=${incFlag}`,
      buildChronicleEpubFilename(session)
    ).catch(() => {});
  };

  const handleExportSaveBundle = () => {
    if (!user?.user_id || !session?.id) {
      setSavesModalOpen(true);
      return;
    }
    downloadPortableSaveBundle(
      `/api/saves/export/${user.user_id}`,
      buildPortableSaveFilename(session)
    ).catch(() => {});
  };

  const handleCharacterImported = useCallback(async () => {
    await refreshCharacters?.();
    await refreshCharacter?.();
  }, [refreshCharacters, refreshCharacter]);

  useEffect(() => {
    const enemies = (
      session?.nearby_enemies ||
      session?.monsters ||
      []
    ).filter((e) => e && e.name && (e.hp ?? 1) > 0);
    if (enemies.length === 0) {
      setSelectedCombatTarget(null);
    } else if (
      !selectedCombatTarget ||
      !enemies.some((e) => e.name === selectedCombatTarget)
    ) {
      setSelectedCombatTarget(enemies[0].name);
    }
  }, [session?.nearby_enemies, session?.monsters, selectedCombatTarget]);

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
  const phoneOpenForSyncRef = useRef(phoneModalOpen);
  phoneOpenForSyncRef.current = phoneModalOpen;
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

  const turnBusy = Boolean(processingTurn || waitingForParty || isStreaming);
  const stealthActiveRef = useRef(isStealthActive);
  stealthActiveRef.current = isStealthActive;
  const stealthPromiseRef = useRef(null);
  const activeSessionIdRef = useRef(session?.id);
  activeSessionIdRef.current = session?.id;

  useEffect(() => {
    const isHidden = session?.stealth_state?.is_hidden;
    const nextHidden = typeof isHidden === 'boolean' ? isHidden : false;
    stealthActiveRef.current = nextHidden;
    setIsStealthActive(nextHidden);
  }, [session?.id, session?.stealth_state?.is_hidden]);

  const handleToggleStealth = async () => {
    if (stealthPendingRef.current) return stealthPromiseRef.current;
    const reqSid = session?.id;
    const prevState = stealthActiveRef.current;
    const nextState = !prevState;
    stealthActiveRef.current = nextState;
    setIsStealthActive(nextState);
    setStealthError(null);
    if (isValidSessionId(reqSid) && user?.user_id) {
      stealthPendingRef.current = true;
      const syncPromise = (async () => {
        try {
          const res = await apiCall('/api/adventure/toggle_stealth', {
            method: 'POST',
            body: JSON.stringify({
              session_id: reqSid,
              user_id: user.user_id,
              active: nextState,
            }),
          });
          if (String(activeSessionIdRef.current) !== String(reqSid)) {
            return;
          }
          if (res?.session) {
            const serverHidden = res.session?.stealth_state?.is_hidden;
            if (typeof serverHidden === 'boolean') {
              stealthActiveRef.current = serverHidden;
              setIsStealthActive(serverHidden);
            }
            if (setSession) {
              setSession((prev) =>
                prev && String(prev.id) === String(reqSid)
                  ? {
                      ...res.session,
                      scene_image_url:
                        res.session?.scene_image_url || prev?.scene_image_url || null,
                    }
                  : prev
              );
            }
          }
        } catch (err) {
          console.warn('Failed to sync stealth stance to server:', err);
          if (String(activeSessionIdRef.current) === String(reqSid)) {
            stealthActiveRef.current = prevState;
            setIsStealthActive(prevState);
            setStealthError(err?.message || 'Failed to sync stealth stance.');
          }
        } finally {
          stealthPendingRef.current = false;
          if (stealthPromiseRef.current === syncPromise) {
            stealthPromiseRef.current = null;
          }
        }
      })();
      stealthPromiseRef.current = syncPromise;
      return syncPromise;
    }
    return null;
  };

  const handleAction = async (actionData) => {
    const reqSid = session?.id;
    if (stealthPromiseRef.current) {
      try {
        await stealthPromiseRef.current;
      } catch {}
      if (reqSid != null && String(activeSessionIdRef.current) !== String(reqSid)) {
        return;
      }
    }
    const finalAction = { ...actionData };
    const intent = finalAction.intent || '';
    const isVoluntaryDisengage =
      intent === 'rest_sleep' || intent === 'dialogue_init';

    if (isVoluntaryDisengage) {
      finalAction.is_stealth = false;
    } else if (stealthActiveRef.current && finalAction.is_stealth !== false) {
      finalAction.is_stealth = true;
      finalAction.stance = finalAction.stance || 'stealth';
    }

    let outcome;
    try {
      outcome = await submitAction(finalAction);
    } catch {
      return;
    }
    if (!outcome) {
      return;
    }
    if (isVoluntaryDisengage) {
      stealthActiveRef.current = false;
      setIsStealthActive(false);
    }
    if (outcome?.status === 'accepted') {
      return;
    }
    const updatedStealth = outcome?.session?.stealth_state || outcome?.stealth_state;
    if (updatedStealth && typeof updatedStealth.is_hidden === 'boolean') {
      stealthActiveRef.current = updatedStealth.is_hidden;
      setIsStealthActive(updatedStealth.is_hidden);
    }
  };

  const handleFastTravel = async (destination) => {
    if (!destination || turnBusy) return;
    if (typeof destination === 'object' && destination.direct_choice) {
      await handleAction({
        intent: 'movement',
        direct_choice: destination.direct_choice,
      });
      return;
    }
    const cleanDest =
      formatCleanLocation(destination, { includeZone: true, style: 'badge' }) ||
      destination;
    await handleAction({
      label: t('atlas.traveling_to', {
        destination: cleanDest,
        defaultValue: `Traveling to ${cleanDest}...`,
      }),
      custom_action_text: `I travel to ${destination}.`,
      target_location: destination,
      intent: 'fast_travel',
    });
  };

  const handleCastSpell = async (spell) => {
    if (!spell?.name || turnBusy) return;
    await handleAction({
      custom_action_text: `Cast ${spell.name}`,
      stat: 'INT',
      mp_cost: Number(spell.mp_cost || 0),
    });
  };

  const inCombat = Boolean(
    session?.is_in_combat ||
      session?.in_combat ||
      session?.combat_state?.in_combat ||
      (session?.nearby_enemies || []).some((e) => e && (e.hp ?? 1) > 0) ||
      (session?.monsters || []).some((m) => m && (m.hp ?? 1) > 0)
  );
  const isZenDesktop = isDesktop && Boolean(hud.zenFocus);
  const isPhoneDockedMode = Boolean(
    isDesktop && !isZenDesktop && phoneModalOpen && phonePrefs?.docked && !inCombat
  );
  const isPhoneOverlayOpen = Boolean(phoneModalOpen && !isPhoneDockedMode);
  const isPhoneBlocking = Boolean(isPhoneOverlayOpen || phone.sendingChat);

  const handleSessionLoaded = (loadedSession) => {
    if (setSession && loadedSession) {
      setSession(loadedSession);
    }
    if (!loadedSession?.id || String(loadedSession.id) === String(session?.id)) {
      sidebarRefreshRef.current.refreshCharacter();
      sidebarRefreshRef.current.refreshInventory();
      sidebarRefreshRef.current.refreshCodex();
      sidebarRefreshRef.current.refreshPhone();
    }
  };

  const handleRetryGeneration = useCallback(async () => {
    if (!retryGeneration) return;
    await retryGeneration();
  }, [retryGeneration]);

  const handleRequestRetry = useCallback(() => {
    if (!retryGeneration || waitingForParty || processingTurn || isStreaming || isPhoneBlocking || retryingBusy) {
      return;
    }
    if (session?.is_fallback_generation || session?.is_truncated_generation) {
      handleRetryGeneration();
      return;
    }
    setRetryConfirmOpen(true);
  }, [
    retryGeneration,
    waitingForParty,
    processingTurn,
    isStreaming,
    isPhoneBlocking,
    retryingBusy,
    session?.is_fallback_generation,
    session?.is_truncated_generation,
    handleRetryGeneration,
  ]);

  const handleConfirmRetry = useCallback(async () => {
    if (!retryGeneration || retryingBusy) return;
    setRetryingBusy(true);
    try {
      await retryGeneration();
      setRetryConfirmOpen(false);
    } finally {
      setRetryingBusy(false);
    }
  }, [retryGeneration, retryingBusy]);

  const activeQuestCount =
    (codex.activeStoryQuest ? 1 : 0) +
    (codex.quests || []).filter(
      (q) =>
        q &&
        !(
          q.is_story_quest ||
          q.quest_type === 'Story Quest' ||
          q.quest_type === 'Main Quest'
        ) &&
        q.status === 'Active'
    ).length;
  const contactsCount =
    (codex.contacts || []).filter((c) => !c.is_dispatch_channel).length ||
    null;
  const knownWorldCount =
    (codex.lorebook?.entities || []).filter((e) => e.is_discovered !== false)
      .length || null;

  const isAnomalous = isAnomalousScenarioKey(session?.scenario);
  useEffect(() => {
    if (!isAnomalous && activeUtilityTab === 'contracts') {
      setActiveUtilityTab('hero');
    }
  }, [isAnomalous, activeUtilityTab]);
  const contractsBadge = session?.contracts_hud?.has_breach
    ? '!'
    : session?.contracts_hud?.available_count > 0
      ? `+${session.contracts_hud.available_count}`
      : session?.contracts_hud?.slot_used > 0
        ? `${session.contracts_hud.slot_used}/${session.contracts_hud.slot_capacity || 2}`
        : null;

  const utilityTabs = [
    {
      id: 'hero',
      label: t('nav.hero'),
      icon: User,
      badge: character?.pending_stat_points ? '!' : null,
    },
    {
      id: 'party',
      label: t('nav.party'),
      icon: Users,
      badge:
        unreadChatCount > 0
          ? unreadChatCount
          : (session.party_members?.length || 1) +
            (session.party_npcs?.length || 0),
      alert: unreadChatCount > 0,
    },
    {
      id: 'inventory',
      label: t('nav.inventory'),
      icon: Package,
      badge: inventory.items?.length || null,
    },
    {
      id: 'quests',
      label: t('nav.quests'),
      icon: Compass,
      badge: activeQuestCount || null,
    },
    {
      id: 'contacts',
      label: t('nav.contacts', 'Contacts'),
      icon: BookUser,
      badge: contactsCount,
    },
    {
      id: 'codex',
      label: t('nav.codex'),
      icon: BookOpen,
      badge: knownWorldCount,
    },
    ...(isAnomalous
      ? [
          {
            id: 'contracts',
            label: t('contracts.nav_label', 'Contracts'),
            icon: Flame,
            badge: contractsBadge,
            alert: Boolean(session?.contracts_hud?.has_breach),
          },
        ]
      : []),
  ];

  const handleToggleWorldMapDrawer = useCallback(() => {
    if (isDesktop && hud.zenFocus) {
      setHudField('zenFocus', false);
      setWorldMapTargetLocation(null);
      setHudField('leftPanel', 'map');
      return;
    }
    setWorldMapTargetLocation(null);
    toggleLeftPanel('map');
  }, [isDesktop, hud.zenFocus, setHudField, toggleLeftPanel]);

  const openUtilityTabFromShortcut = useCallback(
    (tabId, { toggleIfActive = false } = {}) => {
      if (isDesktop && hud.zenFocus) {
        setHudField('zenFocus', false);
        setActiveUtilityTab(tabId);
        setMobileSheet(null);
        setHudField('leftPanel', 'utility');
        return;
      }
      if (toggleIfActive && hud.leftPanel === 'utility' && activeUtilityTab === tabId) {
        setHudField('leftPanel', null);
        return;
      }
      setActiveUtilityTab(tabId);
      setMobileSheet(null);
      setHudField('leftPanel', 'utility');
    },
    [isDesktop, hud.zenFocus, hud.leftPanel, activeUtilityTab, setHudField]
  );

  const npcCount = Array.isArray(session?.current_npcs)
    ? session.current_npcs.length
    : 0;
  const hasPhoneAlerts = Boolean(
    phone.appointments?.length > 0 || phone.mediaGallery?.length > 0
  );
  const isSmartphoneAvailable = Boolean(
    session?.smartphone_available ?? phone.phoneData?.is_supported ?? phone.phoneData?.supported ?? false
  );
  const cleanDeviceName = resolveLocalizedDeviceName(t, phone.branding, session);
  const phoneAlertCount =
    (phone.appointments?.length || 0) + (phone.mediaGallery?.length || 0);
  const hasUtilityAlert = Boolean(
    character?.pending_stat_points ||
      unreadChatCount > 0 ||
      (isAnomalous &&
        (session?.contracts_hud?.has_breach ||
          session?.contracts_hud?.available_count > 0))
  );

  const coopSession = isCoopSession(session);
  const isCoopHost = Boolean(
    user?.user_id != null &&
      session?.host_user_id != null &&
      String(session.host_user_id) === String(user.user_id)
  );

  useEffect(() => {
    if (inCombat && phoneModalOpen) {
      setPhoneModalOpen(false);
    }
  }, [inCombat, phoneModalOpen]);

  const handleToggleZenFocus = useCallback(() => {
    if (!hud.zenFocus) {
      setInspectedSceneNpc(null);
      if (phoneModalOpen && phonePrefs?.docked) {
        restoreDockedPhoneOnZenExitRef.current = true;
        setPhoneModalOpen(false);
      }
      setHudField('zenFocus', true);
      return;
    }
    setHudField('zenFocus', false);
    if (restoreDockedPhoneOnZenExitRef.current && phonePrefs?.docked && !inCombat) {
      restoreDockedPhoneOnZenExitRef.current = false;
      setPreservePhoneAppOnOpen(true);
      setPhoneModalOpen(true);
      setRightRailTab('phone');
    } else if (phoneModalOpen && phonePrefs?.docked && !inCombat) {
      setRightRailTab('phone');
    }
  }, [hud.zenFocus, phoneModalOpen, phonePrefs?.docked, inCombat, setHudField]);

  const handleTogglePhoneDock = useCallback(() => {
    const nextDocked = !phonePrefs?.docked;
    setPreservePhoneAppOnOpen(true);
    setPhonePref('docked', nextDocked);
    if (nextDocked) {
      if (hud.zenFocus) {
        setHudField('zenFocus', false);
      }
      setRightRailTab('phone');
      setPhoneModalOpen(true);
    }
  }, [phonePrefs?.docked, setPhonePref, hud.zenFocus, setHudField]);

  const handleOpenPhoneFresh = useCallback(() => {
    if (!isSmartphoneAvailable || inCombat) return;
    if (isZenDesktop) {
      setPreservePhoneAppOnOpen(false);
      setPhoneActiveApp('home');
      setPhoneModalOpen(true);
      return;
    }
    if (phoneModalOpen && phonePrefs?.docked) {
      if (!isUltrawide && rightRailTab !== 'phone') {
        setRightRailTab('phone');
        return;
      }
      setPhoneModalOpen(false);
      return;
    }
    setPreservePhoneAppOnOpen(false);
    setPhoneActiveApp('home');
    setPhoneModalOpen(true);
    if (phonePrefs?.docked) {
      setRightRailTab('phone');
    }
  }, [
    isSmartphoneAvailable,
    inCombat,
    isZenDesktop,
    phoneModalOpen,
    phonePrefs?.docked,
    isUltrawide,
    rightRailTab,
  ]);

  const toastTimersRef = useRef(new Map());
  useEffect(() => {
    const timers = toastTimersRef.current;
    return () => {
      for (const id of timers.values()) {
        clearTimeout(id);
      }
      timers.clear();
    };
  }, []);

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
      for (const timerId of toastTimersRef.current.values()) {
        clearTimeout(timerId);
      }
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
      phoneModalOpen && (!isPhoneDockedMode || isUltrawide || rightRailTab === 'phone')
    );
    const suppressDmForActive =
      Boolean(phone.activeChatNpc) &&
      (wasSendingPhoneChatRef.current ||
        (isPhoneVisiblyOpen && phoneActiveApp === 'dms'));
    const { nextState, notifications } = detectNewPhoneNotifications({
      prevState: phoneNotifyRef.current,
      nextDms: phone.recentIncomingDms || [],
      nextGossip: phone.gossipFeed || [],
      activeChatNpc: phone.activeChatNpc,
      isViewingDms: Boolean(isPhoneVisiblyOpen && phoneActiveApp === 'dms'),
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
    phoneModalOpen,
    isPhoneDockedMode,
    isUltrawide,
    rightRailTab,
    phoneActiveApp,
    notificationsEnabled,
    notificationPreviews,
    cleanDeviceName,
    t,
  ]);

  const partyChatSeenRef = useRef({
    sessionId: session?.id ?? null,
    initialized: false,
    ids: new Set(),
  });
  useEffect(() => {
    const sid = session?.id ?? null;
    if (partyChatSeenRef.current.sessionId !== sid) {
      partyChatSeenRef.current = {
        sessionId: sid,
        initialized: false,
        ids: new Set(),
      };
    }
    const list = Array.isArray(partyChatMessages) ? partyChatMessages : [];
    if (!partyChatSeenRef.current.initialized) {
      partyChatSeenRef.current = {
        sessionId: sid,
        initialized: true,
        ids: new Set(list.map((m) => m?.id).filter(Boolean)),
      };
      return;
    }
    for (const msg of list) {
      if (!msg?.id || partyChatSeenRef.current.ids.has(msg.id)) continue;
      partyChatSeenRef.current.ids.add(msg.id);
      if (msg.user_id != null && String(msg.user_id) === String(user?.user_id)) {
        continue;
      }
      playSfx('chatPing', { eventId: `chat:${sid}:${msg.id}` });
      sendBackgroundNotification({
        enabled: notificationsEnabled,
        previewsEnabled: notificationPreviews,
        title: t('nav.party', 'Party'),
        genericBody: t('notifications.party_chat_generic', 'New party chat message'),
        previewBody: msg.message ? `${msg.sender || 'Party'}: ${msg.message}` : '',
        tag: `hikayat-chat-${sid}`,
      });
    }
  }, [
    session?.id,
    partyChatMessages,
    user?.user_id,
    notificationsEnabled,
    notificationPreviews,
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
    clueKeys: new Set(),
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
        clueKeys: new Set(),
      };
      return;
    }

    const prev = turnEventsRef.current;
    const resolvedNewTurn =
      !isNowBusy &&
      !waitingForParty &&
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
      lastEntrySig: !isNowBusy && !waitingForParty ? currentEntrySig : prev.lastEntrySig,
      wasBusy: isNowBusy,
      clueKeys: prev.clueKeys,
    };
  }, [
    session?.id,
    session?.history,
    processingTurn,
    isStreaming,
    waitingForParty,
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
    historyModalOpen ||
      worldMapExpandedOpen ||
      isPhoneOverlayOpen ||
      merchantModalOpen ||
      savesModalOpen ||
      settingsModalOpen ||
      examineModalOpen ||
      quickBeltModalOpen ||
      giveGiftModalOpen ||
      contractsModalOpen ||
      timeSkipModalOpen ||
      endSessionConfirmOpen ||
      leaveCoopConfirmOpen ||
      commandPaletteOpen ||
      hotkeysModalOpen ||
      retryConfirmOpen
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
          acquaintances: codex.acquaintances,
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
      codex.acquaintances,
      codex.lorebook,
      codex.clues,
      codex.factions,
      inventory.items,
      hasDebugRevealInfo,
    ]
  );

  const entityJumpRef = useRef(null);
  entityJumpRef.current = {
    onJumpNpc: (npcName, { isPresent } = {}) => {
      if (isPresent) {
        handleInspectNpcFromPalette(npcName, { isPresent: true });
      } else {
        handleOpenNpcInRoster(npcName);
      }
    },
    onJumpLocation: (locName) => openWorldMap(locName),
    onJumpClue: () => {
      setTargetQuestSubTab('caseboard');
      setTargetQuestSubTabPulse((prev) => prev + 1);
      openUtilityTabFromShortcut('quests');
    },
    onJumpItem: (entity) => {
      if (entity?.itemId != null) {
        setTargetItemId(entity.itemId);
        setTargetItemPulse((prev) => prev + 1);
      }
      openUtilityTabFromShortcut('inventory');
    },
    onJumpLore: (entity) => {
      if (entity?.name) {
        setTargetLoreName(entity.name);
        setTargetLorePulse((prev) => prev + 1);
      }
      openUtilityTabFromShortcut('codex');
    },
  };

  const entityJumpHandlers = useMemo(
    () => ({
      onJumpNpc: (...args) => entityJumpRef.current?.onJumpNpc?.(...args),
      onJumpLocation: (...args) => entityJumpRef.current?.onJumpLocation?.(...args),
      onJumpClue: (...args) => entityJumpRef.current?.onJumpClue?.(...args),
      onJumpItem: (...args) => entityJumpRef.current?.onJumpItem?.(...args),
      onJumpLore: (...args) => entityJumpRef.current?.onJumpLore?.(...args),
    }),
    []
  );

  const isGameOver = Boolean(session?.status === 'finished' || session?.is_game_over);

  useGameHotkeys({
    enabled: Boolean(session),
    isModalOpen: isAnyModalOpen,
    hasOverlayDrawerOpen: hud.leftPanel !== null || mobileSheet !== null,
    waitingForParty: Boolean(waitingForParty),
    isActionBusy: Boolean(turnBusy || isPhoneBlocking || isGameOver),
    isRetryBusy: Boolean(processingTurn || isStreaming || isPhoneBlocking || retryingBusy || !retryGeneration),
    onToggleCommandPalette: () => {
      if (endSessionConfirmOpen || leaveCoopConfirmOpen || retryConfirmOpen) return;
      setCommandPaletteOpen((prev) => !prev);
    },
    onTriggerChoiceIndex: (idx) => actionPanelRef.current?.triggerVisibleChoice?.(idx),
    onFocusCustomAction: () => actionPanelRef.current?.focusCustomAction?.(),
    onRequestRetry: handleRequestRetry,
    onToggleWorldMap: handleToggleWorldMapDrawer,
    onOpenExamine: () => {
      if (session?.id) setExamineModalOpen(true);
    },
    onOpenPhone: handleOpenPhoneFresh,
    onToggleInventory: () => openUtilityTabFromShortcut('inventory', { toggleIfActive: true }),
    onToggleCodex: () => openUtilityTabFromShortcut('codex', { toggleIfActive: true }),
    onToggleHistory: () => setHistoryModalOpen(true),
    onToggleZenFocus: handleToggleZenFocus,
    onToggleHotkeysHelp: () => setHotkeysModalOpen(true),
  });

  const menuItems = [
    {
      id: 'share',
      label: headerCopied
        ? t('coop.invite_copied', 'Invite Link Copied!')
        : t('coop.copy_invite_link', 'Copy Invite Link'),
      icon: headerCopied ? Check : Share2,
      onClick: handleShareAdventure,
      keepOpen: true,
      active: headerCopied,
      hidden: !coopSession,
    },
    {
      id: 'contracts',
      label: t('contracts.nav_label', 'Contracts'),
      icon: Flame,
      onClick: () => {
        setActiveUtilityTab('contracts');
        setHudField('leftPanel', 'utility');
      },
      hidden: !isAnomalous,
    },
    {
      id: 'saves',
      label: t('nav.saves'),
      icon: Bookmark,
      onClick: () => setSavesModalOpen(true),
    },
    {
      id: 'export_md',
      label: t('saves.export_md', 'Export Story (.md)'),
      icon: Download,
      onClick: handleExportMarkdown,
    },
    {
      id: 'export_html',
      label: t('saves.export_html', 'Illustrated HTML (Print-PDF)'),
      icon: Printer,
      onClick: handleExportHtml,
    },
    {
      id: 'export_epub',
      label: t('saves.export_epub', 'Export EPUB (.epub)'),
      icon: BookOpen,
      onClick: handleExportEpub,
    },
    {
      id: 'export_save_bundle',
      label: t('saves.export_hikayat_json', 'Portable Save (.hikayat.json)'),
      icon: FileJson,
      onClick: handleExportSaveBundle,
    },
    {
      id: 'export_include_art',
      label: `${t('saves.include_scene_art', 'Include Scene Art')}: ${
        exportIncludeArt ? t('common.on', 'ON') : t('common.off', 'OFF')
      }`,
      icon: ImageIcon,
      active: Boolean(exportIncludeArt),
      keepOpen: true,
      onClick: () => setExportIncludeArt(!exportIncludeArt),
    },
    {
      id: 'command_palette',
      label: `${t('palette.menu_label', 'Command Palette')} (Ctrl+K)`,
      icon: Search,
      onClick: () => setCommandPaletteOpen(true),
    },
    {
      id: 'zen_focus',
      label: hud.zenFocus
        ? t('zen.exit_menu', 'Exit Focus Mode (F)')
        : t('zen.enter_menu', 'Focus Reading Mode (F)'),
      icon: Focus,
      active: Boolean(hud.zenFocus),
      onClick: handleToggleZenFocus,
      hidden: !isDesktop,
    },
    {
      id: 'hotkeys',
      label: `${t('hotkeys.title', 'Keyboard Shortcuts')} (?)`,
      icon: Keyboard,
      onClick: () => setHotkeysModalOpen(true),
    },
    {
      id: 'settings',
      label: t('nav.settings'),
      icon: Sliders,
      onClick: () => openSettings('preferences'),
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
      id: 'leave_coop',
      label: t('coop.leave_coop', 'Leave Co-op Party'),
      icon: DoorOpen,
      onClick: () => setLeaveCoopConfirmOpen(true),
      tone: 'warn',
      hidden: !(coopSession && leaveCoopSession),
    },
    {
      id: 'end',
      label: t('nav.end_adventure'),
      icon: FlagOff,
      onClick: () => setEndSessionConfirmOpen(true),
      tone: 'warn',
      hidden: !endSession || (coopSession && !isCoopHost),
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
    <div className="flex items-center justify-between gap-1">
      <ThemeSwitcher compact />
      <AcrylicModeSwitcher showLabel className="min-w-0 flex-1" />
      <LanguageSwitcher settingsHook={settings} />
    </div>
  );

  const dockProps = {
    session,
    inCombat,
    disabled: waitingForParty,
    processing: processingTurn,
    isStealthActive,
    selectedCombatTarget,
    onToggleStealth: handleToggleStealth,
    onAction: handleAction,
    inventory: inventory?.items || [],
    presentNpcs: session?.current_npcs || [],
    currentUserId: user?.user_id,
  };

  const closeSheetThen = (fn) => () => {
    setMobileSheet(null);
    fn();
  };

  const leftDrawerProps = {
    leftPanel: hud.leftPanel,
    utilityTabs,
    activeUtilityTab,
    setActiveUtilityTab,
    setHudField,
    worldMapTargetLocation,
    setWorldMapTargetLocation,
    setWorldMapExpandedOpen,
    setContractsModalOpen,
    setMerchantModalOpen,
    session,
    user,
    character,
    inventory,
    codex,
    inCombat,
    isStreaming,
    processingTurn: turnBusy,
    onlineUserIds,
    partyChatMessages,
    sendPartyChat,
    regenerateInviteCode,
    kickPartyMember,
    leaveCoopSession,
    allocateStatPoint,
    refreshCharacter,
    handleAction,
    handleFastTravel,
    handleCastSpell,
    handleSessionLoaded,
    handleMessageContact,
    openWorldMap,
    targetContactName,
    setTargetContactName,
    targetContactPulse,
    setTargetContactPulse,
    handleConsumeTargetContact,
    targetItemId,
    targetItemPulse,
    onConsumeTargetItem: handleConsumeTargetItem,
    targetSpellName,
    targetSpellPulse,
    onConsumeTargetSpell: handleConsumeTargetSpell,
    targetQuestSubTab,
    targetQuestSubTabPulse,
    onConsumeTargetQuestSubTab: handleConsumeTargetQuestSubTab,
    targetLoreName,
    targetLorePulse,
    onConsumeTargetLore: handleConsumeTargetLore,
  };

  const handlePrefillAction = useCallback((text) => {
    const clean = String(text || '');
    if (!clean) return;
    setPrefillActionText(clean);
    setPrefillActionPulse((prev) => prev + 1);
  }, []);

  const handleConsumePrefillAction = useCallback(() => {
    setPrefillActionText('');
  }, []);

  const topLeftControlsProps = {
    session,
    leftPanel: hud.leftPanel,
    clockFormat,
    wsStatus,
    processingTurn: turnBusy,
    inCombat,
    hasUtilityAlert,
    isSmartphoneAvailable,
    onOpenPhone: handleOpenPhoneFresh,
    phoneModalOpen,
    hasPhoneAlerts,
    phoneAlertCount,
    cleanDeviceName,
    onToggleUtility: () => toggleLeftPanel('utility'),
    onToggleWorldMap: handleToggleWorldMapDrawer,
    onOpenTimeSkip: () => {
      if (!turnBusy && !inCombat) setTimeSkipModalOpen(true);
    },
  };

  const renderMuteButton = () => (
    <MotionButton
      type="button"
      data-testid="audio-mute-toggle"
      onClick={toggleSfxEnabled}
      aria-pressed={!sfxEnabled}
      aria-label={
        sfxEnabled
          ? t('audio.mute_btn', 'Mute Sound Effects')
          : t('audio.unmute_btn', 'Unmute Sound Effects')
      }
      title={
        sfxEnabled
          ? t('audio.mute_btn', 'Mute Sound Effects')
          : t('audio.unmute_btn', 'Unmute Sound Effects')
      }
      className={`hk-acrylic-pill h-10 w-10 grid place-items-center shrink-0 ${
        sfxEnabled
          ? 'text-gray-100 hover:text-fantasy-accent'
          : 'text-rose-300 ring-1 ring-rose-500/40'
      }`}
    >
      {sfxEnabled ? <Volume2 size={17} /> : <VolumeX size={17} />}
    </MotionButton>
  );

  const renderDockedPhoneContent = () => (
    <LazyMount open={true}>
      <DockedPhoneModal
        isOpen={true}
        onClose={() => setPhoneModalOpen(false)}
        phoneHook={phone}
        codexHook={codex}
        session={session}
        user={user}
        inCombat={inCombat}
        docked={true}
        turnBusy={turnBusy}
        onToggleDock={handleTogglePhoneDock}
        controlledActiveApp={phoneActiveApp}
        onActiveAppChange={setPhoneActiveApp}
        preserveActiveAppOnOpen={true}
        imageGenMode={settings.settings?.image_gen_enabled}
        initialChatNpc={phoneInitialNpc}
        onClearInitialChatNpc={() => setPhoneInitialNpc(null)}
        onRefreshInventory={inventory.refreshInventory}
        onRefreshCodex={codex.refreshCodex}
        onRefreshCharacter={refreshCharacter}
      />
    </LazyMount>
  );

  const renderHamburgerMenu = () => (
    <GameMenu
      items={menuItems}
      headerSlot={menuHeaderSlot}
      label={t('nav.menu', 'Menu')}
      icon={Menu}
      width={284}
      triggerClassName="hk-acrylic-pill h-10 w-10 grid place-items-center text-gray-100 hover:text-fantasy-accent shrink-0"
    />
  );

  const renderNarrationCard = ({ compactDesktop = false, wideFocus = false } = {}) => (
    <AcrylicPanel
      variant="reading"
      origin="center"
      className={
        compactDesktop
          ? `w-full ${wideFocus ? 'max-w-[50rem]' : 'max-w-[46rem]'} min-h-[12rem] max-h-full flex flex-col overflow-hidden pointer-events-auto`
          : 'flex-1 min-h-0 flex flex-col overflow-hidden'
      }
    >
      <StoryFeed
        history={session.history}
        currentScene={session}
        isStreaming={isStreaming}
        isThinking={isThinking}
        cancellingTurn={cancellingTurn}
        streamingNarrative={streamingNarrative}
        streamingState={streamingState}
        processing={processingTurn}
        pendingAction={pendingAction}
        onCancelTurn={cancelTurn}
        selectedCombatTarget={selectedCombatTarget}
        onSelectCombatTarget={setSelectedCombatTarget}
        showEnemyHp={(settings.settings?.show_enemy_hp ?? 1) === 1}
        showEnemyIntent={(settings.settings?.show_enemy_intent ?? 1) === 1}
        showPercentages={(settings.settings?.show_percentages ?? 1) === 1}
        rollRevealAnimation={rollRevealAnimation}
        entityIndex={proseEntityIndex}
        proseEntityLinks={proseEntityLinks}
        onEntityJump={entityJumpHandlers}
        readingMode={readingMode}
        onOpenHistory={() => setHistoryModalOpen(true)}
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
      currentUserId={user?.user_id}
      selectedCombatTarget={selectedCombatTarget}
      onSelectCombatTarget={setSelectedCombatTarget}
      onAction={handleAction}
      onRetry={handleRetryGeneration}
      onOpenMerchant={() => setMerchantModalOpen(true)}
      onOpenPhone={handleOpenPhoneFresh}
      onClosePhone={() => setPhoneModalOpen(false)}
      phoneOpen={phoneModalOpen}
      phoneDocked={isPhoneDockedMode}
      phoneSendingChat={Boolean(phone.sendingChat)}
      phoneHook={phone}
      showPercentages={(settings.settings?.show_percentages ?? 1) === 1}
      showEnemyHp={(settings.settings?.show_enemy_hp ?? 1) === 1}
      showEnemyIntent={(settings.settings?.show_enemy_intent ?? 1) === 1}
      processing={processingTurn}
      pendingAction={pendingAction}
      isStreaming={isStreaming}
      waitingForParty={waitingForParty}
      partyStatus={partyStatus}
      onSelectContact={handleOpenNpcInRoster}
      actionError={actionError || stealthError}
      clearActionError={() => {
        setStealthError(null);
        if (clearActionError) clearActionError();
      }}
      onReloadSession={(loadedSess) => {
        if (loadedSess && setSession) {
          setSession(loadedSess);
        } else if (refreshSession) {
          refreshSession();
        }
        if (refreshCharacter) {
          refreshCharacter();
        }
      }}
      onExitToDashboard={exitToDashboard}
      collapsed={hud.actionBarCollapsed}
      onToggleCollapse={() => toggleHudField('actionBarCollapsed')}
      prefillActionText={prefillActionText}
      prefillActionPulse={prefillActionPulse}
      onConsumePrefillAction={handleConsumePrefillAction}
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
        /* DESKTOP FLOATING SPATIAL HUD (>= 1280px) */
        <div className="h-full w-full p-3 flex gap-3 min-w-0 overflow-hidden relative">
          {isZenDesktop && (
            <MotionButton
              data-testid="zen-exit-pill"
              onClick={handleToggleZenFocus}
              aria-label={t('zen.exit_pill', 'Exit Focus Mode (F)')}
              title={t('zen.exit_pill', 'Exit Focus Mode (F)')}
              className="fixed top-3 right-3 z-30 hk-acrylic-pill h-9 px-3.5 inline-flex items-center gap-1.5 text-xs font-semibold text-gray-100 hover:text-fantasy-accent shadow-lg pointer-events-auto"
            >
              <Focus size={14} className="text-fantasy-accent shrink-0" />
              <span>{t('zen.exit_pill', 'Exit Focus Mode (F)')}</span>
            </MotionButton>
          )}
          <main className="flex-1 min-w-0 flex flex-col gap-2.5 h-full min-h-0">
            {/* Stage Row: Floating Top-Left Controls & Drawer + Full-Height Centered Narration */}
            <div className="relative flex-1 min-h-0 flex min-w-0 pointer-events-none">
              {!isZenDesktop && (
                <div className="pointer-events-none absolute inset-y-0 left-0 z-20 flex flex-col gap-2.5 min-h-0 max-w-full">
                  <div className="shrink-0 pointer-events-auto w-fit max-w-[max(var(--hk-right-rail-w),calc(50vw_-_23rem_-_1.75rem))]">
                    <GameTopLeftControls {...topLeftControlsProps} />
                  </div>

                  <AnimatePresence>
                    {hud.leftPanel !== null && (
                      <AcrylicPanel
                        key={`left-rail-${hud.leftPanel}`}
                        variant="panel"
                        origin="left"
                        className={`pointer-events-auto flex-1 min-h-0 flex overflow-hidden ${
                          hud.leftPanel === 'map'
                            ? 'w-[min(56vw,clamp(36rem,39vw,47rem))]'
                            : 'w-[min(46vw,clamp(26.5rem,30vw,37rem))]'
                        }`}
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
                  isZenDesktop || (isUltrawide && isPhoneDockedMode)
                    ? ''
                    : 'pl-[calc(var(--hk-right-rail-w)+0.75rem)]'
                }`}
              >
                <GuestNudgeBanner
                  user={user}
                  onOpenAccountSettings={() => openSettings('account')}
                  compact
                  className={`w-full ${isZenDesktop ? 'max-w-[50rem]' : 'max-w-[46rem]'} mb-2 pointer-events-auto shrink-0`}
                />
                <div className="flex-1 min-h-0 w-full flex flex-col items-center justify-start">
                  {renderNarrationCard({ compactDesktop: true, wideFocus: isZenDesktop })}
                </div>
              </section>

              <AnimatePresence>
                {inspectedSceneNpc && resolvedSceneNpcProfile && (
                  <AcrylicPanel
                    key="npc-profile-side-card"
                    variant="panel"
                    origin="right"
                    role="complementary"
                    aria-label={t('scene.npc_profile_panel', {
                      name: resolvedSceneNpcProfile.npc?.name || inspectedSceneNpc,
                      defaultValue: `${resolvedSceneNpcProfile.npc?.name || inspectedSceneNpc} Profile`,
                    })}
                    className="pointer-events-auto absolute top-[3.125rem] bottom-0 right-0 z-20 w-[clamp(21rem,24vw,26rem)] max-w-[calc(100%-1rem)] flex flex-col overflow-hidden"
                  >
                    <NpcProfileSideCard
                      profile={resolvedSceneNpcProfile}
                      session={session}
                      codexHook={codex}
                      onClose={() => setInspectedSceneNpc(null)}
                      onOpenInRoster={handleOpenNpcInRoster}
                      onInspectLinkedNpc={(linkedName) => setInspectedSceneNpc(linkedName)}
                    />
                  </AcrylicPanel>
                )}
              </AnimatePresence>
            </div>

            {/* Bottom Dock Row: Collapsible Special Actions Dock + Action Choices */}
            <div
              className={`shrink-0 flex items-end gap-3 min-w-0 ${
                isZenDesktop ? 'justify-center' : ''
              }`}
            >
              {!isZenDesktop && (
                <AcrylicPanel
                  variant="panel"
                  origin="bottom"
                  className="w-[min(34vw,23rem)] 2xl:w-[min(34vw,24.5rem)] shrink-0 overflow-hidden"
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
                      {hud.actionsDockCollapsed && isStealthActive && (
                        <span className="hk-chip hk-chip-accent text-[10px] shrink-0">🥷</span>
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
                        onOpenExamine={() => setExamineModalOpen(true)}
                        onOpenQuickBelt={() => {
                          setUseItemInitialTarget(null);
                          setQuickBeltModalOpen(true);
                        }}
                        onOpenGiveGift={() => {
                          setGiveGiftInitialTarget(null);
                          setGiveGiftModalOpen(true);
                        }}
                      />
                    </div>
                  </CollapsibleSection>
                </AcrylicPanel>
              )}

              <div className={isZenDesktop ? 'w-full max-w-[50rem]' : 'flex-1 min-w-0'}>
                {renderActionPanel()}
              </div>
            </div>
          </main>

          {/* Dedicated Ultrawide Docked Phone Rail (>= 1536px) */}
          {!isZenDesktop && isUltrawide && isPhoneDockedMode && (
            <aside
              data-testid="docked-phone-rail"
              aria-label={cleanDeviceName}
              className="w-[22rem] shrink-0 h-full min-h-0 flex flex-col pointer-events-auto"
            >
              {renderDockedPhoneContent()}
            </aside>
          )}

          {/* Right Column: Hamburger + Epistemic Watch + NPCs + Latest Outcome/History */}
          {!isZenDesktop && (
            <div
              data-testid="desktop-right-rail"
              className="w-[var(--hk-right-rail-w)] flex flex-col gap-2.5 shrink-0 min-h-0 h-full pointer-events-none"
            >
              <div className="flex items-center justify-end gap-1.5 shrink-0 pointer-events-auto">
                {!isUltrawide && isPhoneDockedMode && (
                  <div
                    role="tablist"
                    aria-label={t('phone.rail_switcher', 'Right Panel View')}
                    className="hk-acrylic-pill p-0.5 flex items-center gap-0.5 flex-1 min-w-0"
                  >
                    <button
                      type="button"
                      role="tab"
                      aria-selected={rightRailTab === 'phone'}
                      onClick={() => setRightRailTab('phone')}
                      className={`flex-1 flex items-center justify-center gap-1 px-2 py-1.5 rounded-full text-[11px] font-semibold transition-colors cursor-pointer min-w-0 ${
                        rightRailTab === 'phone'
                          ? 'bg-fantasy-accent/25 text-fantasy-accent border border-fantasy-accent/50'
                          : 'text-gray-300 hover:text-white'
                      }`}
                    >
                      <Smartphone size={12} className="shrink-0" />
                      <span className="truncate">{t('nav.phone', 'Phone')}</span>
                    </button>
                    <button
                      type="button"
                      role="tab"
                      aria-selected={rightRailTab === 'hud'}
                      onClick={() => setRightRailTab('hud')}
                      className={`flex-1 flex items-center justify-center gap-1 px-2 py-1.5 rounded-full text-[11px] font-semibold transition-colors cursor-pointer min-w-0 ${
                        rightRailTab === 'hud'
                          ? 'bg-fantasy-accent/25 text-fantasy-accent border border-fantasy-accent/50'
                          : 'text-gray-300 hover:text-white'
                      }`}
                    >
                      <Compass size={12} className="shrink-0" />
                      <span className="truncate">{t('phone.scene_hud_tab', 'Scene HUD')}</span>
                    </button>
                  </div>
                )}
                {renderMuteButton()}
                {renderHamburgerMenu()}
              </div>

              {!isUltrawide && isPhoneDockedMode && rightRailTab === 'phone' ? (
                <div className="flex-1 min-h-0 flex flex-col pointer-events-auto">
                  {renderDockedPhoneContent()}
                </div>
              ) : (
                <div className="flex-1 min-h-0 flex flex-col justify-between gap-2.5">
                  <div className="min-h-0 flex-initial flex flex-col gap-2 pointer-events-auto">
                    <EpistemicWatchStrip
                      session={session}
                      collapsed={hud.epistemicCollapsed}
                      onToggleCollapse={() => toggleHudField('epistemicCollapsed')}
                    />
                    <PresentNpcsCard
                      session={session}
                      onSelectContact={handleInspectSceneNpc}
                      selectedNpcName={inspectedSceneNpc}
                      onQuickAction={handleAction}
                      collapsed={hud.npcsCollapsed}
                      onToggleCollapse={() => toggleHudField('npcsCollapsed')}
                      className="min-h-0"
                    />
                  </div>

                  <div className="min-h-0 shrink-0 flex flex-col justify-end max-h-[42%] pointer-events-auto">
                    <LatestOutcomeCard
                      session={session}
                      collapsed={hud.outcomeCollapsed}
                      onToggleCollapse={() => toggleHudField('outcomeCollapsed')}
                      onOpenHistory={() => setHistoryModalOpen(true)}
                      className="max-h-full"
                    />
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      ) : (
        /* TABLET & MOBILE FLOATING HUD (< 1280px) */
        <div
          className="h-full w-full p-2 sm:p-3 flex flex-col gap-2 min-w-0 overflow-hidden"
          style={{ paddingBottom: 'max(0.5rem, env(safe-area-inset-bottom, 0px))' }}
        >
          {/* Floating Top Bar */}
          <header className="flex items-center gap-1.5 shrink-0 min-w-0">
            <GameTopLeftControls {...topLeftControlsProps} compact />
            {renderMuteButton()}
            {renderHamburgerMenu()}
          </header>

          {/* Center Narration + Action Bar */}
          <main className="flex-1 min-h-0 flex flex-col gap-2 min-w-0">
            <GuestNudgeBanner
              user={user}
              onOpenAccountSettings={() => openSettings('account')}
              compact
              className="shrink-0"
            />
            {renderNarrationCard({ compactDesktop: false })}
            {renderActionPanel()}
          </main>

          {/* Slim Non-Scrolling Bottom Quick-Access Strip */}
          <div className="shrink-0 grid grid-cols-4 gap-1.5">
            <MotionButton
              onClick={() => setMobileSheet('npcs')}
              className="hk-acrylic-pill min-h-[2.75rem] sm:h-10 py-1 px-1.5 sm:px-2 flex flex-col sm:flex-row items-center justify-center gap-0.5 sm:gap-1.5 text-[10px] sm:text-xs font-semibold text-gray-100 min-w-0 relative"
            >
              <Users size={14} className="text-fantasy-accent shrink-0" />
              <span className="truncate max-w-full">{t('scene.present', 'Present')}</span>
              {npcCount > 0 && (
                <span className="sm:static absolute top-1 right-1.5 hk-chip text-[9px] sm:text-[0.765rem] tabular-nums shrink-0 leading-none">
                  {npcCount}
                </span>
              )}
            </MotionButton>

            <MotionButton
              onClick={() => setMobileSheet('outcome')}
              className="hk-acrylic-pill min-h-[2.75rem] sm:h-10 py-1 px-1.5 sm:px-2 flex flex-col sm:flex-row items-center justify-center gap-0.5 sm:gap-1.5 text-[10px] sm:text-xs font-semibold text-gray-100 min-w-0"
            >
              <ScrollText size={14} className="text-fantasy-accent shrink-0" />
              <span className="truncate max-w-full">{t('nav.outcomes', 'Outcome')}</span>
            </MotionButton>

            <MotionButton
              onClick={() => setHistoryModalOpen(true)}
              className="hk-acrylic-pill min-h-[2.75rem] sm:h-10 py-1 px-1.5 sm:px-2 flex flex-col sm:flex-row items-center justify-center gap-0.5 sm:gap-1.5 text-[10px] sm:text-xs font-semibold text-gray-100 min-w-0"
            >
              <History size={14} className="text-fantasy-accent shrink-0" />
              <span className="truncate max-w-full">{t('history.title', 'History')}</span>
            </MotionButton>

            <MotionButton
              onClick={() => setMobileSheet('actions')}
              className="hk-acrylic-pill min-h-[2.75rem] sm:h-10 py-1 px-1.5 sm:px-2 flex flex-col sm:flex-row items-center justify-center gap-0.5 sm:gap-1.5 text-[10px] sm:text-xs font-semibold text-gray-100 min-w-0 relative"
            >
              <Zap size={14} className="text-fantasy-accent shrink-0" />
              <span className="truncate max-w-full">
                {t('nav.actions_dock', 'Actions')}
              </span>
              {isStealthActive && (
                <span className="sm:static absolute top-1.5 right-2 w-1.5 h-1.5 rounded-full bg-fantasy-accent animate-pulse shrink-0" />
              )}
            </MotionButton>
          </div>
        </div>
      )}

      {/* Overlay Left Drawer & Slide-Up Mobile/Tablet Acrylic Sheets (< 1280px) */}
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
                  className="fixed inset-0 z-50 flex bg-black/60 backdrop-blur-sm p-2 sm:p-3"
                  onClick={() => setHudField('leftPanel', null)}
                >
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
                    className={`hk-acrylic relative ${
                      hud.leftPanel === 'map'
                        ? 'w-[min(35rem,94dvw)]'
                        : 'w-[min(30rem,94dvw)]'
                    } h-full flex overflow-hidden z-10`}
                  >
                    <GameLeftDrawerContent {...leftDrawerProps} />
                  </motion.div>
                </motion.div>
              )}
            </AnimatePresence>

            <AnimatePresence>
              {!isDesktop && mobileSheet !== null && (
                <motion.div
                  data-motion="true"
                  initial={{ opacity: 0 }}
                  animate={{ opacity: 1 }}
                  exit={{ opacity: 0 }}
                  transition={{ duration: reducedMotion ? 0.12 : 0.2, ease: EASE_OUT }}
                  className="fixed inset-0 z-50 flex items-end justify-center bg-black/60 backdrop-blur-sm sm:p-4"
                  onClick={() => setMobileSheet(null)}
                >
                  <motion.div
                    role="dialog"
                    aria-modal="true"
                    aria-label={
                      mobileSheet === 'npcs'
                        ? t('scene.present', 'Present in Scene')
                        : mobileSheet === 'outcome'
                          ? t('scene.outcomes_title', 'Outcomes')
                          : t('nav.actions_dock', 'Special Actions')
                    }
                    initial={reducedMotion ? { opacity: 0 } : { opacity: 0, y: 28 }}
                    animate={reducedMotion ? { opacity: 1 } : { opacity: 1, y: 0 }}
                    exit={reducedMotion ? { opacity: 0 } : { opacity: 0, y: 28 }}
                    transition={reducedMotion ? { duration: 0.14 } : SPRING_PANEL}
                    onClick={(e) => e.stopPropagation()}
                    className="hk-acrylic w-full max-w-xl max-h-[78dvh] rounded-b-none sm:rounded-b-2xl flex flex-col overflow-hidden z-10"
                    style={{
                      paddingBottom: 'env(safe-area-inset-bottom, 0px)',
                    }}
                  >
                    <div className="px-4 py-2 border-b border-fantasy-border/30 flex items-center justify-between gap-2 shrink-0">
                      <span className="text-xs font-semibold uppercase tracking-wider text-fantasy-accent">
                        {mobileSheet === 'npcs'
                          ? t('scene.present', 'Present in Scene')
                          : mobileSheet === 'outcome'
                            ? t('scene.outcomes_title', 'Outcomes')
                            : t('nav.actions_dock', 'Special Actions')}
                      </span>
                      <MotionButton
                        onClick={() => setMobileSheet(null)}
                        className="hk-icon-btn h-7 min-w-7"
                        aria-label={t('common.close', 'Close')}
                      >
                        <X size={16} />
                      </MotionButton>
                    </div>

                    {mobileSheet === 'npcs' && (
                      <div className="flex-1 min-h-0 flex flex-col overflow-hidden">
                        {inspectedSceneNpc && resolvedSceneNpcProfile ? (
                          <NpcProfileSideCard
                            isSheet
                            profile={resolvedSceneNpcProfile}
                            session={session}
                            codexHook={codex}
                            onBack={() => setInspectedSceneNpc(null)}
                            onClose={() => setMobileSheet(null)}
                            onOpenInRoster={handleOpenNpcInRoster}
                            onInspectLinkedNpc={(linkedName) => setInspectedSceneNpc(linkedName)}
                          />
                        ) : (
                          <>
                            <EpistemicWatchStrip session={session} isSheet />
                            <PresentNpcsCard
                              session={session}
                              onSelectContact={handleInspectSceneNpc}
                              selectedNpcName={inspectedSceneNpc}
                              onQuickAction={handleAction}
                              isSheet
                              className="flex-1"
                            />
                          </>
                        )}
                      </div>
                    )}

                    {mobileSheet === 'outcome' && (
                      <LatestOutcomeCard
                        session={session}
                        isSheet
                        onOpenHistory={() => {
                          setMobileSheet(null);
                          setHistoryModalOpen(true);
                        }}
                        className="flex-1"
                      />
                    )}

                    {mobileSheet === 'actions' && (
                      <div className="p-3 overflow-y-auto custom-scrollbar">
                        <TacticalActionDock
                          {...dockProps}
                          compact
                          onOpenExamine={closeSheetThen(() => setExamineModalOpen(true))}
                          onOpenQuickBelt={closeSheetThen(() => {
                            setUseItemInitialTarget(null);
                            setQuickBeltModalOpen(true);
                          })}
                          onOpenGiveGift={closeSheetThen(() => {
                            setGiveGiftInitialTarget(null);
                            setGiveGiftModalOpen(true);
                          })}
                        />
                      </div>
                    )}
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
        isStealthActive={isStealthActive}
        waitingForParty={waitingForParty}
        processingTurn={turnBusy}
        rerollImage={rerollImage}
        rerollingImage={rerollingImage}
        handleFastTravel={handleFastTravel}
        handleAction={handleAction}
        handlePrefillAction={handlePrefillAction}
        handleSessionLoaded={handleSessionLoaded}
        refreshCharacter={refreshCharacter}
        onCharacterImported={handleCharacterImported}
        onOpenOfflineReader={onOpenOfflineReader}
        tapestry={chronicleTapestry}
        historyModalOpen={historyModalOpen}
        setHistoryModalOpen={setHistoryModalOpen}
        worldMapExpandedOpen={worldMapExpandedOpen}
        setWorldMapExpandedOpen={setWorldMapExpandedOpen}
        worldMapTargetLocation={worldMapTargetLocation}
        setWorldMapTargetLocation={setWorldMapTargetLocation}
        merchantModalOpen={merchantModalOpen}
        setMerchantModalOpen={setMerchantModalOpen}
        phoneModalOpen={isPhoneOverlayOpen}
        setPhoneModalOpen={setPhoneModalOpen}
        phoneTurnBusy={turnBusy}
        onTogglePhoneDock={handleTogglePhoneDock}
        phoneActiveApp={phoneActiveApp}
        onPhoneActiveAppChange={setPhoneActiveApp}
        preservePhoneAppOnOpen={preservePhoneAppOnOpen}
        phoneInitialNpc={phoneInitialNpc}
        setPhoneInitialNpc={setPhoneInitialNpc}
        savesModalOpen={savesModalOpen}
        setSavesModalOpen={setSavesModalOpen}
        settingsModalOpen={settingsModalOpen}
        setSettingsModalOpen={setSettingsModalOpen}
        settingsInitialTab={settingsInitialTab}
        leaveCoopConfirmOpen={leaveCoopConfirmOpen}
        setLeaveCoopConfirmOpen={setLeaveCoopConfirmOpen}
        leavingCoopBusy={leavingCoopBusy}
        onConfirmLeaveCoop={handleConfirmLeaveCoop}
        isCoopHost={isCoopHost}
        examineModalOpen={examineModalOpen}
        setExamineModalOpen={setExamineModalOpen}
        quickBeltModalOpen={quickBeltModalOpen}
        setQuickBeltModalOpen={setQuickBeltModalOpen}
        useItemInitialTarget={useItemInitialTarget}
        setUseItemInitialTarget={setUseItemInitialTarget}
        giveGiftModalOpen={giveGiftModalOpen}
        setGiveGiftModalOpen={setGiveGiftModalOpen}
        giveGiftInitialTarget={giveGiftInitialTarget}
        setGiveGiftInitialTarget={setGiveGiftInitialTarget}
        contractsModalOpen={contractsModalOpen}
        setContractsModalOpen={setContractsModalOpen}
        timeSkipModalOpen={timeSkipModalOpen}
        setTimeSkipModalOpen={setTimeSkipModalOpen}
        endSessionConfirmOpen={endSessionConfirmOpen}
        setEndSessionConfirmOpen={setEndSessionConfirmOpen}
        endingSessionBusy={endingSessionBusy}
        onConfirmEndSession={handleConfirmEndSession}
        commandPaletteOpen={commandPaletteOpen}
        setCommandPaletteOpen={setCommandPaletteOpen}
        hotkeysModalOpen={hotkeysModalOpen}
        setHotkeysModalOpen={setHotkeysModalOpen}
        retryConfirmOpen={retryConfirmOpen}
        setRetryConfirmOpen={setRetryConfirmOpen}
        retryingBusy={retryingBusy}
        onConfirmRetry={handleConfirmRetry}
        proseEntityIndex={proseEntityIndex}
        proseEntityLinks={proseEntityLinks}
        entityJumpHandlers={entityJumpHandlers}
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
          onSelectChoice: handleAction,
          onOpenWorldMap: () => openWorldMap(null),
          onOpenExamine: () => {
            if (session?.id) setExamineModalOpen(true);
          },
          onOpenPhone: handleOpenPhoneFresh,
          onOpenSaves: () => setSavesModalOpen(true),
          onOpenHistory: () => setHistoryModalOpen(true),
          onOpenInventory: () => openUtilityTabFromShortcut('inventory'),
          onOpenCodex: () => openUtilityTabFromShortcut('codex'),
          onOpenQuests: () => openUtilityTabFromShortcut('quests'),
          onOpenTimeSkip: () => {
            if (!turnBusy && !inCombat) setTimeSkipModalOpen(true);
          },
          onOpenSettings: () => openSettings('preferences'),
          onOpenHotkeys: () => setHotkeysModalOpen(true),
          onInspectNpc: handleInspectNpcFromPalette,
          onOpenLocation: (locName) => openWorldMap(locName),
          onInspectItem: (item) => {
            if (!item) return;
            setTargetItemId(item.id);
            setTargetItemPulse((prev) => prev + 1);
            openUtilityTabFromShortcut('inventory');
          },
          onInspectSpell: (spellName) => {
            if (!spellName) return;
            setTargetSpellName(spellName);
            setTargetSpellPulse((prev) => prev + 1);
            openUtilityTabFromShortcut('hero');
          },
          onToggleReadingMode: () =>
            setReadingMode(readingMode === 'scene' ? 'continuous' : 'scene'),
          onToggleShowPercentages: () => {
            const cur = (settings.settings?.show_percentages ?? 1) === 1;
            settings.updateSettings?.({ show_percentages: cur ? 0 : 1 });
          },
          onToggleZenFocus: handleToggleZenFocus,
          onCycleAcrylicMode: cycleAcrylicMode,
          onToggleAudioMute: toggleSfxEnabled,
        }}
      />

      <PhoneNotificationToast
        toasts={phoneToasts}
        onDismiss={dismissPhoneToast}
        onOpenChat={(npcId) => {
          if (inCombat) return;
          setPreservePhoneAppOnOpen(false);
          setPhoneActiveApp('dms');
          if (npcId) setPhoneInitialNpc(npcId);
          setPhoneModalOpen(true);
          if (phonePrefs?.docked) setRightRailTab('phone');
        }}
        onOpenFeed={() => {
          if (inCombat) return;
          setPreservePhoneAppOnOpen(false);
          setPhoneActiveApp('feed');
          setPhoneModalOpen(true);
          if (phonePrefs?.docked) setRightRailTab('phone');
        }}
      />
    </div>
  );
};

export default GameView;

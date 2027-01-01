import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useEscapeLayer } from './useEscapeLayer';
import { matchesNpcIdentity } from '../utils/npcProfile';
import { isAnomalousNpc, normalizeActorName } from '../utils/sceneTargets';

export function useGameViewUiState({
  session,
  hud,
  setHudField,
  phone,
  phonePrefs,
  isDesktop,
  isUltrawide,
  inCombat,
  codex,
}) {
  const [activeUtilityTab, setActiveUtilityTab] = useState('hero');
  const [mobileSheet, setMobileSheet] = useState(null);
  const [historyModalOpen, setHistoryModalOpen] = useState(false);
  const [historyTargetTurn, setHistoryTargetTurn] = useState(null);
  const [historyTargetPulse, setHistoryTargetPulse] = useState(0);
  const [historyInitialQuery, setHistoryInitialQuery] = useState('');
  const [historyInitialView, setHistoryInitialView] = useState('narration');
  const [worldMapExpandedOpen, setWorldMapExpandedOpen] = useState(false);
  const [worldMapTargetLocation, setWorldMapTargetLocation] = useState(null);

  const [phoneModalOpen, setPhoneModalOpen] = useState(false);
  const [rightRailTab, setRightRailTab] = useState('hud');
  const [phoneActiveApp, setPhoneActiveApp] = useState('home');
  const [preservePhoneAppOnOpen, setPreservePhoneAppOnOpen] = useState(false);
  const restoreDockedPhoneOnZenExitRef = useRef(false);

  const [merchantModalOpen, setMerchantModalOpen] = useState(false);
  const [bountyBoardModalOpen, setBountyBoardModalOpen] = useState(false);
  const [bountyBoardFactionId, setBountyBoardFactionId] = useState(null);
  const [savesModalOpen, setSavesModalOpen] = useState(false);
  const [settingsModalOpen, setSettingsModalOpen] = useState(false);
  const [settingsInitialTab, setSettingsInitialTab] = useState('gameplay');
  const [timeSkipModalOpen, setTimeSkipModalOpen] = useState(false);
  const [calendarModalOpen, setCalendarModalOpen] = useState(false);
  const [weatherModalOpen, setWeatherModalOpen] = useState(false);
  const [quickBeltModalOpen, setQuickBeltModalOpen] = useState(false);
  const [giveGiftModalOpen, setGiveGiftModalOpen] = useState(false);
  const [examineModalOpen, setExamineModalOpen] = useState(false);
  const [useItemInitialTarget, setUseItemInitialTarget] = useState(null);
  const [giveGiftInitialTarget, setGiveGiftInitialTarget] = useState(null);
  const [contractsModalOpen, setContractsModalOpen] = useState(false);
  const [commandPaletteOpen, setCommandPaletteOpen] = useState(false);
  const [hotkeysModalOpen, setHotkeysModalOpen] = useState(false);

  const [targetItemId, setTargetItemId] = useState(null);
  const [targetItemPulse, setTargetItemPulse] = useState(0);
  const [targetSpellName, setTargetSpellName] = useState(null);
  const [targetSpellPulse, setTargetSpellPulse] = useState(0);
  const [targetQuestSubTab, setTargetQuestSubTab] = useState(null);
  const [targetQuestSubTabPulse, setTargetQuestSubTabPulse] = useState(0);
  const [targetLoreName, setTargetLoreName] = useState(null);
  const [targetLorePulse, setTargetLorePulse] = useState(0);
  const [targetContactName, setTargetContactName] = useState(null);
  const [targetContactPulse, setTargetContactPulse] = useState(0);

  const [inspectedSceneNpc, setInspectedSceneNpc] = useState(null);
  const inspectedNpcRequirePresentRef = useRef(true);
  const [phoneInitialNpc, setPhoneInitialNpc] = useState(null);
  const [prefillActionText, setPrefillActionText] = useState('');
  const [prefillActionPulse, setPrefillActionPulse] = useState(0);

  const openSettings = useCallback((tab = 'gameplay') => {
    setSettingsInitialTab(tab);
    setSettingsModalOpen(true);
  }, []);

  const openHistoryAtTurn = useCallback(
    (turnNumber = null, initialQuery = '', initialView = 'narration') => {
      const hasTurn =
        turnNumber !== null && turnNumber !== undefined && turnNumber !== '';
      const parsed = hasTurn ? Number(turnNumber) : NaN;
      setHistoryTargetTurn(
        Number.isFinite(parsed) && parsed >= 0 ? parsed : null
      );
      setHistoryInitialQuery(String(initialQuery || ''));
      setHistoryInitialView(initialView === 'outcomes' ? 'outcomes' : 'narration');
      setHistoryTargetPulse((prev) => prev + 1);
      setHistoryModalOpen(true);
    },
    []
  );

  const handleConsumeHistoryTarget = useCallback(() => {
    setHistoryTargetTurn(null);
    setHistoryInitialQuery('');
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

  const handleOpenNpcInRoster = useCallback(
    (name, preferredTarget = null) => {
      setInspectedSceneNpc(null);
      setTargetContactName(name);
      setTargetContactPulse((prev) => prev + 1);
      const needle = String(name ?? '').trim().toLowerCase();
      const isPersonalContact =
        preferredTarget === 'contacts' ||
        (preferredTarget !== 'codex' &&
          needle &&
          (codex.contacts || []).some(
            (c) =>
              !c.is_dispatch_channel &&
              (String(c.name ?? '').trim().toLowerCase() === needle ||
                String(c.id ?? '').trim().toLowerCase() === needle ||
                String(c.npc_id ?? '').trim().toLowerCase() === needle)
          ));
      if (isDesktop && hud.zenFocus) {
        restoreDockedPhoneOnZenExitRef.current = false;
        setHudField('zenFocus', false);
      }
      setActiveUtilityTab(isPersonalContact ? 'contacts' : 'codex');
      setMobileSheet(null);
      setHudField('leftPanel', 'utility');
    },
    [codex.contacts, isDesktop, hud.zenFocus, setHudField]
  );

  const handleInspectSceneNpc = useCallback((name) => {
    const cleanTarget = normalizeActorName(name).toLowerCase();
    if (!cleanTarget) return;
    inspectedNpcRequirePresentRef.current = true;
    setInspectedSceneNpc((prev) =>
      prev && (normalizeActorName(prev).toLowerCase() === cleanTarget || matchesNpcIdentity({ name: prev }, name))
        ? null
        : name
    );
  }, []);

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

  const handleMessageContact = useCallback(
    (npc) => {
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
    },
    [isDesktop, setHudField, phonePrefs?.docked]
  );

  const openWorldMap = useCallback(
    (targetLoc) => {
      if (isDesktop && hud.zenFocus) {
        restoreDockedPhoneOnZenExitRef.current = false;
        setHudField('zenFocus', false);
      }
      setWorldMapTargetLocation(typeof targetLoc === 'string' ? targetLoc : null);
      setMobileSheet(null);
      setHudField('leftPanel', 'map');
    },
    [isDesktop, hud.zenFocus, setHudField]
  );

  const isZenDesktop = isDesktop && Boolean(hud.zenFocus);
  const isPhoneDockedMode = Boolean(
    isDesktop && !isZenDesktop && phoneModalOpen && phonePrefs?.docked && !inCombat
  );
  const isPhoneOverlayOpen = Boolean(phoneModalOpen && !isPhoneDockedMode);
  const isPhoneBlocking = Boolean(isPhoneOverlayOpen || phone.sendingChat);

  const handleToggleWorldMapDrawer = useCallback(() => {
    if (isDesktop && hud.zenFocus) {
      restoreDockedPhoneOnZenExitRef.current = false;
      setHudField('zenFocus', false);
      setWorldMapTargetLocation(null);
      setHudField('leftPanel', 'map');
      return;
    }
    setWorldMapTargetLocation(null);
    setHudField('leftPanel', hud.leftPanel === 'map' ? null : 'map');
  }, [isDesktop, hud.zenFocus, hud.leftPanel, setHudField]);

  const openUtilityTabFromShortcut = useCallback(
    (tabId, { toggleIfActive = false } = {}) => {
      if (isDesktop && hud.zenFocus) {
        restoreDockedPhoneOnZenExitRef.current = false;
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

  useEffect(() => {
    if (inCombat && phoneModalOpen) {
      restoreDockedPhoneOnZenExitRef.current = false;
      setPhoneModalOpen(false);
    }
  }, [inCombat, phoneModalOpen]);

  const handleToggleZenFocus = useCallback(() => {
    if (!hud.zenFocus) {
      setInspectedSceneNpc(null);
      const shouldRestoreDocked = Boolean(phoneModalOpen && phonePrefs?.docked);
      restoreDockedPhoneOnZenExitRef.current = shouldRestoreDocked;
      if (shouldRestoreDocked) {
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
    return nextDocked;
  }, [phonePrefs?.docked]);

  const handleOpenPhoneFresh = useCallback(
    (isSmartphoneAvailable) => {
      if (!isSmartphoneAvailable || inCombat) return;
      restoreDockedPhoneOnZenExitRef.current = false;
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
    },
    [inCombat, isZenDesktop, phoneModalOpen, phonePrefs?.docked, isUltrawide, rightRailTab]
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

  const handlePrefillAction = useCallback((text) => {
    const clean = String(text || '');
    if (!clean) return;
    setPrefillActionText(clean);
    setPrefillActionPulse((prev) => prev + 1);
  }, []);

  const handleConsumePrefillAction = useCallback(() => {
    setPrefillActionText('');
  }, []);

  const openBountyBoard = useCallback((factionId = null) => {
    setBountyBoardFactionId(factionId || null);
    setBountyBoardModalOpen(true);
  }, []);

  const isAnyUiModalOpen = Boolean(
    historyModalOpen ||
      worldMapExpandedOpen ||
      isPhoneOverlayOpen ||
      merchantModalOpen ||
      bountyBoardModalOpen ||
      savesModalOpen ||
      settingsModalOpen ||
      examineModalOpen ||
      quickBeltModalOpen ||
      giveGiftModalOpen ||
      contractsModalOpen ||
      timeSkipModalOpen ||
      calendarModalOpen ||
      weatherModalOpen ||
      commandPaletteOpen ||
      hotkeysModalOpen
  );

  return {
    activeUtilityTab,
    setActiveUtilityTab,
    mobileSheet,
    setMobileSheet,
    historyModalOpen,
    setHistoryModalOpen,
    historyTargetTurn,
    historyTargetPulse,
    historyInitialQuery,
    historyInitialView,
    openHistoryAtTurn,
    handleConsumeHistoryTarget,
    worldMapExpandedOpen,
    setWorldMapExpandedOpen,
    worldMapTargetLocation,
    setWorldMapTargetLocation,
    phoneModalOpen,
    setPhoneModalOpen,
    rightRailTab,
    setRightRailTab,
    phoneActiveApp,
    setPhoneActiveApp,
    preservePhoneAppOnOpen,
    setPreservePhoneAppOnOpen,
    merchantModalOpen,
    setMerchantModalOpen,
    bountyBoardModalOpen,
    setBountyBoardModalOpen,
    bountyBoardFactionId,
    setBountyBoardFactionId,
    openBountyBoard,
    savesModalOpen,
    setSavesModalOpen,
    settingsModalOpen,
    setSettingsModalOpen,
    settingsInitialTab,
    openSettings,
    timeSkipModalOpen,
    setTimeSkipModalOpen,
    calendarModalOpen,
    setCalendarModalOpen,
    weatherModalOpen,
    setWeatherModalOpen,
    quickBeltModalOpen,
    setQuickBeltModalOpen,
    giveGiftModalOpen,
    setGiveGiftModalOpen,
    examineModalOpen,
    setExamineModalOpen,
    useItemInitialTarget,
    setUseItemInitialTarget,
    giveGiftInitialTarget,
    setGiveGiftInitialTarget,
    contractsModalOpen,
    setContractsModalOpen,
    commandPaletteOpen,
    setCommandPaletteOpen,
    hotkeysModalOpen,
    setHotkeysModalOpen,
    targetItemId,
    setTargetItemId,
    targetItemPulse,
    setTargetItemPulse,
    targetSpellName,
    setTargetSpellName,
    targetSpellPulse,
    setTargetSpellPulse,
    targetQuestSubTab,
    setTargetQuestSubTab,
    targetQuestSubTabPulse,
    setTargetQuestSubTabPulse,
    targetLoreName,
    targetLorePulse,
    targetContactName,
    setTargetContactName,
    targetContactPulse,
    setTargetContactPulse,
    inspectedSceneNpc,
    setInspectedSceneNpc,
    phoneInitialNpc,
    setPhoneInitialNpc,
    prefillActionText,
    prefillActionPulse,
    isZenDesktop,
    isPhoneDockedMode,
    isPhoneOverlayOpen,
    isPhoneBlocking,
    isAnyUiModalOpen,
    handleConsumeTargetContact,
    handleConsumeTargetItem,
    handleConsumeTargetSpell,
    handleConsumeTargetQuestSubTab,
    handleConsumeTargetLore,
    handleOpenNpcInRoster,
    handleInspectSceneNpc,
    handleInspectNpcFromPalette,
    handleMessageContact,
    openWorldMap,
    handleToggleWorldMapDrawer,
    openUtilityTabFromShortcut,
    handleToggleZenFocus,
    handleTogglePhoneDock,
    handleOpenPhoneFresh,
    entityJumpHandlers,
    handlePrefillAction,
    handleConsumePrefillAction,
  };
}

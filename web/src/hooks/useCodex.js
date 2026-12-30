import { useState, useCallback, useEffect, useRef } from 'react';
import { useTranslation } from 'react-i18next';
import { apiCall } from '../api/client';
import { isValidSessionId, isAnomalousScenarioKey } from '../utils/session';

export const useCodex = (sessionId, user, session = null, onSessionRefresh = null) => {
  const [contacts, setContacts] = useState([]);
  const [factions, setFactions] = useState([]);
  const [agentDossier, setAgentDossier] = useState(null);
  const [lorebook, setLorebook] = useState({ categories: {}, entities: [] });
  const [worldPulse, setWorldPulse] = useState(null);
  const [commitments, setCommitments] = useState([]);
  const [quests, setQuests] = useState([]);
  const [availableBounties, setAvailableBounties] = useState([]);
  const [activeStoryQuest, setActiveStoryQuest] = useState(null);
  const [clues, setClues] = useState([]);
  const [currentChapter, setCurrentChapter] = useState(1);
  const [maxChapters, setMaxChapters] = useState(11);
  const [campaignSpine, setCampaignSpine] = useState(null);
  const [campaignEndGoals, setCampaignEndGoals] = useState([]);
  const [chapterDigest, setChapterDigest] = useState([]);
  const [campaignPhase, setCampaignPhase] = useState('chapter_active');
  const [chapterBridge, setChapterBridge] = useState(null);
  const [bountyBoardLockedReason, setBountyBoardLockedReason] = useState(null);
  const [campaignEndGoalsVeiled, setCampaignEndGoalsVeiled] = useState(false);
  const [prologueHorizonText, setPrologueHorizonText] = useState('');
  const [noticeBoardLabel, setNoticeBoardLabel] = useState('Bounty Board');
  const [playerProfile, setPlayerProfile] = useState(null);
  const [encyclopedia, setEncyclopedia] = useState(null);
  const [bestiary, setBestiary] = useState(null);
  const [archiveMode, setArchiveModeState] = useState('session');
  const [includeAllGenres, setIncludeAllGenresState] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const { i18n } = useTranslation();
  const activeUiLang = (i18n.resolvedLanguage || i18n.language || 'en').slice(0, 2);
  const isAnomalousScenario = isAnomalousScenarioKey(session?.scenario);

  const fetchSeqRef = useRef(0);
  const bestiarySeqRef = useRef(0);
  const encSeqRef = useRef(0);
  const abortRef = useRef(null);
  const archiveModeRef = useRef('session');
  const includeAllGenresRef = useRef(false);
  const activeSessionIdRef = useRef(sessionId);
  activeSessionIdRef.current = sessionId;
  const loadedSessionIdRef = useRef(null);

  const resetCodexState = useCallback(() => {
    setContacts([]);
    setFactions([]);
    setAgentDossier(null);
    setLorebook({ categories: {}, entities: [] });
    setWorldPulse(null);
    setCommitments([]);
    setQuests([]);
    setAvailableBounties([]);
    setActiveStoryQuest(null);
    setClues([]);
    setCurrentChapter(1);
    setMaxChapters(11);
    setCampaignSpine(null);
    setCampaignEndGoals([]);
    setChapterDigest([]);
    setCampaignPhase('chapter_active');
    setChapterBridge(null);
    setBountyBoardLockedReason(null);
    setCampaignEndGoalsVeiled(false);
    setPrologueHorizonText('');
    setNoticeBoardLabel('Bounty Board');
    setPlayerProfile(null);
    setEncyclopedia(null);
    setBestiary(null);
    archiveModeRef.current = 'session';
    includeAllGenresRef.current = false;
    fetchSeqRef.current += 1;
    bestiarySeqRef.current += 1;
    encSeqRef.current += 1;
    setArchiveModeState('session');
    setIncludeAllGenresState(false);
    setError(null);
  }, []);

  const fetchCodexData = useCallback(async () => {
    const curSidKey = isValidSessionId(sessionId) ? String(sessionId) : null;
    if (loadedSessionIdRef.current !== curSidKey) {
      loadedSessionIdRef.current = curSidKey;
      resetCodexState();
    }
    if (!curSidKey || !user) {
      setLoading(false);
      return;
    }
    const seq = ++fetchSeqRef.current;
    const bSeq = ++bestiarySeqRef.current;
    const eSeq = ++encSeqRef.current;
    if (abortRef.current) {
      try {
        abortRef.current.abort();
      } catch {}
    }
    const controller = new AbortController();
    abortRef.current = controller;
    try {
      setLoading(true);
      setError(null);

      const reqOpts = { signal: controller.signal };
      const curMode = archiveModeRef.current || 'session';
      const curAllGenres = Boolean(includeAllGenresRef.current);
      const requests = [
        apiCall(`/api/contacts/${sessionId}?user_id=${user.user_id}`, reqOpts),
        apiCall(`/api/factions/${sessionId}?user_id=${user.user_id}`, reqOpts),
        apiCall(`/api/lorebook/${sessionId}?user_id=${user.user_id}`, reqOpts),
        apiCall(`/api/quests/${sessionId}?user_id=${user.user_id}`, reqOpts),
        apiCall(
          `/api/codex/bestiary?session_id=${sessionId}&user_id=${user.user_id}&lang=${encodeURIComponent(activeUiLang)}&archive_mode=${encodeURIComponent(curMode)}&include_all_genres=${curAllGenres ? 'true' : 'false'}`,
          reqOpts
        ),
      ];
      if (isAnomalousScenario) {
        requests.push(
          apiCall(
            `/api/codex/encyclopedia?session_id=${sessionId}&user_id=${user.user_id}&lang=${encodeURIComponent(activeUiLang)}&archive_mode=${encodeURIComponent(curMode)}`,
            reqOpts
          )
        );
      }

      const [contactsRes, factionsRes, lorebookRes, questsRes, bestiaryRes, encyclopediaRes] = await Promise.allSettled(requests);
      if (fetchSeqRef.current !== seq || controller.signal.aborted) {
        return;
      }

      const coreRejections = [contactsRes, factionsRes, lorebookRes, questsRes]
        .filter((r) => r.status === 'rejected' && r.reason?.name !== 'AbortError' && !r.reason?.isUserAbort)
        .map((r) => r.reason);
      if (coreRejections.length > 0 && (coreRejections.length === 4 || contactsRes.status === 'rejected' || questsRes.status === 'rejected')) {
        setError(coreRejections[0]?.message || 'Failed to load codex data');
      }

      if (contactsRes.status === 'fulfilled') {
        const contactsData = contactsRes.value || {};
        setContacts(contactsData.contacts || []);
      }
      if (factionsRes.status === 'fulfilled') {
        const fData = factionsRes.value || {};
        setFactions(fData.factions || []);
        setAgentDossier(fData.agent_dossier || null);
      }
      if (lorebookRes.status === 'fulfilled') {
        const loreVal = lorebookRes.value || { categories: {}, entities: [] };
        setLorebook(loreVal);
        setCommitments(loreVal.commitments || []);
        if (loreVal.world_pulse) {
          setWorldPulse(loreVal.world_pulse);
        }
      }
      if (questsRes.status === 'fulfilled') {
        const qData = questsRes.value || {};
        setQuests(qData.quests || []);
        setAvailableBounties(qData.available_bounties || []);
        setActiveStoryQuest(qData.active_story_quest || null);
        setClues(qData.clues || []);
        setCurrentChapter(qData.current_chapter || 1);
        setMaxChapters(qData.max_chapters || 11);
        setCampaignSpine(qData.campaign_spine || null);
        setCampaignEndGoals(qData.campaign_end_goals || []);
        setChapterDigest(qData.chapter_digest || []);
        setCampaignPhase(qData.campaign_phase || 'chapter_active');
        setChapterBridge(qData.chapter_bridge || null);
        setBountyBoardLockedReason(qData.bounty_board_locked_reason || null);
        setCampaignEndGoalsVeiled(Boolean(qData.campaign_end_goals_veiled));
        setPrologueHorizonText(qData.prologue_horizon_text || '');
        if (qData.notice_board_label) {
          setNoticeBoardLabel(qData.notice_board_label);
        }
        if (qData.player_profile) {
          setPlayerProfile(qData.player_profile);
        }
      }
      if (bestiaryRes && bestiaryRes.status === 'fulfilled' && bestiarySeqRef.current === bSeq) {
        setBestiary(bestiaryRes.value || null);
      }
      if (encyclopediaRes && encyclopediaRes.status === 'fulfilled' && encSeqRef.current === eSeq) {
        setEncyclopedia(encyclopediaRes.value || null);
      } else if (!isAnomalousScenario && encSeqRef.current === eSeq) {
        setEncyclopedia(null);
      }
    } catch (err) {
      if (controller.signal.aborted || fetchSeqRef.current !== seq) return;
      console.error("Failed to load codex data:", err);
      setError(err.message || "Failed to load codex data");
    } finally {
      if (fetchSeqRef.current === seq) {
        setLoading(false);
      }
    }
  }, [sessionId, user, isAnomalousScenario, activeUiLang, resetCodexState]);

  useEffect(() => {
    fetchCodexData();
    return () => {
      if (abortRef.current) {
        try {
          abortRef.current.abort();
        } catch {}
      }
    };
  }, [fetchCodexData]);

  useEffect(() => {
    if (session?.world_pulse && String(activeSessionIdRef.current ?? '') === String(session?.id ?? '')) {
      setWorldPulse(session.world_pulse);
    }
  }, [session?.id, session?.world_pulse]);

  const factionHqAction = async (factionId, action, extraPayload = {}) => {
    if (!isValidSessionId(sessionId) || !user?.user_id) return null;
    const reqSid = String(sessionId);
    const data = await apiCall(`/api/factions/${sessionId}/hq-action`, {
      method: 'POST',
      body: JSON.stringify({
        user_id: user.user_id,
        faction_id: factionId,
        action,
        ...extraPayload,
      }),
    });
    if (String(activeSessionIdRef.current ?? '') !== reqSid) return null;
    if (data?.factions) setFactions(data.factions);
    if (data?.agent_dossier) setAgentDossier(data.agent_dossier);
    return data;
  };

  const generateBounties = async (forceRefresh = false, factionId = null, boardScope = null) => {
    if (!isValidSessionId(sessionId)) return null;
    const reqSid = String(sessionId);
    const data = await apiCall(`/api/quests/${sessionId}/bounties/generate`, {
      method: 'POST',
      body: JSON.stringify({
        user_id: user?.user_id,
        force_refresh: forceRefresh,
        faction_id: factionId || undefined,
        board_scope: boardScope || undefined,
      }),
    });
    if (String(activeSessionIdRef.current ?? '') !== reqSid) return null;
    syncQuestPayload(data);
    return data;
  };

  const syncQuestPayload = (data) => {
    if (!data) return;
    if (data.quests) setQuests(data.quests);
    if (data.available_bounties) setAvailableBounties(data.available_bounties);
    if ('active_story_quest' in data) setActiveStoryQuest(data.active_story_quest || null);
    if (data.clues) setClues(data.clues);
    if (data.current_chapter) setCurrentChapter(data.current_chapter);
    if (data.max_chapters) setMaxChapters(data.max_chapters);
    if (data.campaign_spine) setCampaignSpine(data.campaign_spine);
    if (data.chapter_digest) setChapterDigest(data.chapter_digest);
    if (data.campaign_end_goals) setCampaignEndGoals(data.campaign_end_goals);
    if ('campaign_phase' in data) setCampaignPhase(data.campaign_phase || 'chapter_active');
    if ('chapter_bridge' in data) setChapterBridge(data.chapter_bridge || null);
    if ('bounty_board_locked_reason' in data) setBountyBoardLockedReason(data.bounty_board_locked_reason || null);
    if ('campaign_end_goals_veiled' in data) setCampaignEndGoalsVeiled(Boolean(data.campaign_end_goals_veiled));
    if ('prologue_horizon_text' in data) setPrologueHorizonText(data.prologue_horizon_text || '');
    if (data.notice_board_label) setNoticeBoardLabel(data.notice_board_label);
    if (data.player_profile) setPlayerProfile(data.player_profile);
  };

  const bountyAction = async (questId, action = 'accept', haggleAdvance = false) => {
    if (!isValidSessionId(sessionId) || !questId) return null;
    const reqSid = String(sessionId);
    const data = await apiCall(`/api/quests/${sessionId}/bounties/action`, {
      method: 'POST',
      body: JSON.stringify({
        user_id: user?.user_id,
        quest_id: questId,
        action,
        haggle_advance: Boolean(haggleAdvance),
      }),
    });
    if (String(activeSessionIdRef.current ?? '') !== reqSid) return null;
    syncQuestPayload(data);
    return data;
  };

  const refreshBestiary = useCallback(async (modeOverride = null, allGenresOverride = null) => {
    if (!isValidSessionId(sessionId) || !user?.user_id) return null;
    const reqSid = String(sessionId);
    const seq = ++bestiarySeqRef.current;
    const effMode = modeOverride === 'account' || modeOverride === 'session'
      ? modeOverride
      : (archiveModeRef.current || 'session');
    const effAllGenres = typeof allGenresOverride === 'boolean'
      ? allGenresOverride
      : Boolean(includeAllGenresRef.current);
    try {
      const data = await apiCall(
        `/api/codex/bestiary?session_id=${sessionId}&user_id=${user.user_id}&lang=${encodeURIComponent(activeUiLang)}&archive_mode=${encodeURIComponent(effMode)}&include_all_genres=${effAllGenres ? 'true' : 'false'}`
      );
      if (String(activeSessionIdRef.current ?? '') === reqSid && bestiarySeqRef.current === seq && data) {
        setBestiary(data);
      }
      return data;
    } catch {
      return null;
    }
  }, [sessionId, user?.user_id, activeUiLang]);

  const refreshEncyclopediaIfActive = useCallback(async (modeOverride = null) => {
    if (!isAnomalousScenario || !isValidSessionId(sessionId) || !user?.user_id) return;
    const reqSid = String(sessionId);
    const seq = ++encSeqRef.current;
    const effMode = modeOverride === 'account' || modeOverride === 'session'
      ? modeOverride
      : (archiveModeRef.current || 'session');
    try {
      const encData = await apiCall(
        `/api/codex/encyclopedia?session_id=${sessionId}&user_id=${user.user_id}&lang=${encodeURIComponent(activeUiLang)}&archive_mode=${encodeURIComponent(effMode)}`
      );
      if (String(activeSessionIdRef.current ?? '') === reqSid && encSeqRef.current === seq && encData) {
        setEncyclopedia(encData);
      }
    } catch {
      // Non-fatal background refresh
    }
  }, [isAnomalousScenario, sessionId, user?.user_id, activeUiLang]);

  const setArchiveMode = useCallback((nextMode) => {
    const normalized = nextMode === 'account' ? 'account' : 'session';
    archiveModeRef.current = normalized;
    setArchiveModeState(normalized);
    refreshBestiary(normalized, includeAllGenresRef.current);
    if (isAnomalousScenario) {
      refreshEncyclopediaIfActive(normalized);
    }
  }, [refreshBestiary, refreshEncyclopediaIfActive, isAnomalousScenario]);

  const setIncludeAllGenres = useCallback((nextAll) => {
    const flag = Boolean(nextAll);
    includeAllGenresRef.current = flag;
    setIncludeAllGenresState(flag);
    refreshBestiary(archiveModeRef.current, flag);
  }, [refreshBestiary]);

  const deduceClues = async (clueAId, clueBId = null) => {
    if (!isValidSessionId(sessionId) || !clueAId) return null;
    const reqSid = String(sessionId);
    const body = {
      user_id: user?.user_id,
      clue_a_id: Number(clueAId),
    };
    if (clueBId !== null && clueBId !== undefined && clueBId !== '') {
      body.clue_b_id = Number(clueBId);
    }
    const data = await apiCall(`/api/quests/${sessionId}/clues/deduce`, {
      method: 'POST',
      body: JSON.stringify(body),
    });
    if (String(activeSessionIdRef.current ?? '') !== reqSid) return null;
    syncQuestPayload(data);
    await refreshEncyclopediaIfActive();
    if (String(activeSessionIdRef.current ?? '') === reqSid) {
      await onSessionRefresh?.();
    }
    return data;
  };

  const accuseSuspect = async (questId, suspectName, mode = 'private') => {
    if (!isValidSessionId(sessionId) || !questId || !suspectName) return null;
    const reqSid = String(sessionId);
    const data = await apiCall(`/api/quests/${sessionId}/caseboard/accuse`, {
      method: 'POST',
      body: JSON.stringify({
        user_id: user?.user_id,
        quest_id: questId,
        suspect_name: suspectName,
        mode,
      }),
    });
    if (String(activeSessionIdRef.current ?? '') !== reqSid) return null;
    syncQuestPayload(data);
    await onSessionRefresh?.();
    return data;
  };

  const turnInQuest = async (questId, disposition = 'deliver') => {
    if (!isValidSessionId(sessionId) || !questId || !user?.user_id) return null;
    const reqSid = String(sessionId);
    const data = await apiCall(`/api/quests/${sessionId}/turn-in`, {
      method: 'POST',
      body: JSON.stringify({
        user_id: user.user_id,
        quest_id: questId,
        disposition,
      }),
    });
    if (String(activeSessionIdRef.current ?? '') !== reqSid) return null;
    syncQuestPayload(data);
    await refreshEncyclopediaIfActive();
    if (String(activeSessionIdRef.current ?? '') === reqSid) {
      await onSessionRefresh?.();
    }
    return data;
  };

  const chooseEpilogue = async (choiceId = 'endless') => {
    if (!isValidSessionId(sessionId)) return null;
    const reqSid = String(sessionId);
    const data = await apiCall(`/api/quests/${sessionId}/epilogue`, {
      method: 'POST',
      body: JSON.stringify({
        user_id: user?.user_id,
        choice_id: choiceId,
      }),
    });
    if (String(activeSessionIdRef.current ?? '') !== reqSid) return null;
    syncQuestPayload(data);
    await onSessionRefresh?.();
    return data;
  };

  const cancelCommitment = async (commitmentId, reason = 'player_cancelled') => {
    if (!isValidSessionId(sessionId) || !commitmentId) return null;
    const reqSid = String(sessionId);
    const data = await apiCall(`/api/commitments/${sessionId}/${commitmentId}/cancel`, {
      method: 'POST',
      body: JSON.stringify({
        user_id: user?.user_id,
        reason,
      }),
    });
    if (String(activeSessionIdRef.current ?? '') !== reqSid) return null;
    if (data?.commitments) {
      setCommitments(data.commitments);
    } else {
      setCommitments(prev => prev.filter(c => (c.commitment_id || c.id) !== commitmentId));
    }
    return data;
  };

  const trackRumor = async (eventKey) => {
    if (!isValidSessionId(sessionId) || !eventKey) return null;
    const reqSid = String(sessionId);
    const data = await apiCall(`/api/adventure/${sessionId}/rumors/${encodeURIComponent(eventKey)}/track`, {
      method: 'POST',
      body: JSON.stringify({
        user_id: user?.user_id,
      }),
    });
    if (String(activeSessionIdRef.current ?? '') !== reqSid) return null;
    if (data?.world_pulse) {
      setWorldPulse(data.world_pulse);
    }
    if (Array.isArray(data?.quests)) {
      setQuests(data.quests);
    }
    return data;
  };

  return {
    contacts,
    factions,
    agentDossier,
    lorebook,
    worldPulse,
    commitments,
    quests,
    availableBounties,
    activeStoryQuest,
    clues,
    currentChapter,
    maxChapters,
    campaignSpine,
    campaignEndGoals,
    chapterDigest,
    campaignPhase,
    chapterBridge,
    bountyBoardLockedReason,
    campaignEndGoalsVeiled,
    prologueHorizonText,
    noticeBoardLabel,
    playerProfile,
    encyclopedia,
    bestiary,
    archiveMode,
    setArchiveMode,
    includeAllGenres,
    setIncludeAllGenres,
    refreshBestiary,
    loading,
    error,
    refreshCodex: fetchCodexData,
    factionHqAction,
    generateBounties,
    bountyAction,
    deduceClues,
    accuseSuspect,
    turnInQuest,
    chooseEpilogue,
    cancelCommitment,
    trackRumor,
  };
};

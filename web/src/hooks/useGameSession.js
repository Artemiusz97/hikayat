import { useState, useCallback, useEffect, useMemo, useRef } from 'react';
import { apiCall } from '../api/client';
import { useStreamingStore } from '../context/StreamingContext';
import { isValidSessionId } from '../utils/session';
import { useSceneImagePoll } from './session/useSceneImagePoll';
import { useTurnTransport } from './session/useTurnTransport';
import { useSessionSocket } from './session/useSessionSocket';

const emitActiveSessionChange = (sessionId) => {
  if (typeof window === 'undefined') return;
  const validSid = isValidSessionId(sessionId) ? sessionId : null;
  window.dispatchEvent(
    new CustomEvent('hikayat:active-session-change', { detail: { sessionId: validSid } })
  );
};

const waitWithSignal = (ms, signal) =>
  new Promise((resolve, reject) => {
    if (signal?.aborted) {
      const abortErr = new Error('Aborted');
      abortErr.name = 'AbortError';
      reject(abortErr);
      return;
    }
    const onAbort = () => {
      clearTimeout(timerId);
      const abortErr = new Error('Aborted');
      abortErr.name = 'AbortError';
      reject(abortErr);
    };
    const timerId = setTimeout(() => {
      if (signal) {
        signal.removeEventListener('abort', onAbort);
      }
      resolve();
    }, ms);
    if (signal) {
      signal.addEventListener('abort', onAbort, { once: true });
    }
  });

export const useGameSession = (user, character) => {
  const [session, setSession] = useState(null);
  const [loading, setLoading] = useState(true);
  const [waitingForParty, setWaitingForParty] = useState(false);
  const [partyStatus, setPartyStatus] = useState(null);
  const [lastSyncTimestamp, setLastSyncTimestamp] = useState(0);
  const [pausedOnDashboard, setPausedOnDashboard] = useState(false);
  const [actionError, setActionError] = useState(null);
  const [sessionNotice, setSessionNotice] = useState(null);

  const socketRef = useRef(null);
  const activeSessionIdRef = useRef(null);
  const fetchSessionAbortRef = useRef(null);
  const isInitialLoadRef = useRef(true);
  const fetchActiveSessionRef = useRef(null);
  const closeSocketRef = useRef(null);
  const setPartyChatMessagesRef = useRef(null);

  const partyMemberIdsSig = useMemo(() => {
    const list = Array.isArray(session?.party_members) ? session.party_members : [];
    return list
      .map((m) => String(m?.user_id ?? ''))
      .filter(Boolean)
      .sort()
      .join(',');
  }, [session?.party_members]);
  const partyMemberIdsSigRef = useRef(partyMemberIdsSig);
  partyMemberIdsSigRef.current = partyMemberIdsSig;

  const userId = user?.user_id;
  const activeCharacterId = character?.id;
  const prevUserIdRef = useRef(userId);
  const streamingStore = useStreamingStore();

  const {
    clearImagePoll,
    pollForSceneImage,
    rerollImage,
    rerollingImage,
  } = useSceneImagePoll({ session, user, setSession });

  const {
    processingTurn,
    pendingAction,
    setPendingAction,
    setIsStreaming,
    setIsThinking,
    cancellingTurn,
    setCancellingTurn,
    cancellingTurnRef,
    setStreamingNarrative,
    setStreamingState,
    clearStream,
    safetyTimerRef,
    turnAbortControllerRef,
    syncTurnRequestRef,
    processingTurnRef,
    activeTurnIdRef,
    turnGenerationRef,
    completedTurnIdsRef,
    recordCompletedTurnId,
    setProcessingState,
    clearSafetyTimer,
    armSafetyTimer,
    submitAction,
    retryGeneration,
    cancelTurn,
  } = useTurnTransport({
    session,
    user,
    setSession,
    setWaitingForParty,
    setPartyStatus,
    setLastSyncTimestamp,
    setActionError,
    pollForSceneImage,
    socketRef,
    streamingStore,
  });

  const tearDownActiveSession = useCallback((notice = null) => {
    turnGenerationRef.current += 1;
    if (fetchSessionAbortRef.current) {
      try {
        fetchSessionAbortRef.current.abort();
      } catch {}
      fetchSessionAbortRef.current = null;
    }
    if (turnAbortControllerRef.current) {
      try {
        turnAbortControllerRef.current.abort();
      } catch {}
      turnAbortControllerRef.current = null;
    }
    syncTurnRequestRef.current = false;
    activeSessionIdRef.current = null;
    emitActiveSessionChange(null);
    clearImagePoll();
    closeSocketRef.current?.();
    clearSafetyTimer();
    activeTurnIdRef.current = null;
    setProcessingState(false);
    setPendingAction(null);
    clearStream();
    setCancellingTurn(false);
    setWaitingForParty(false);
    setPartyStatus(null);
    setActionError(null);
    setPartyChatMessagesRef.current?.([]);
    setSession(null);
    setPausedOnDashboard(false);
    if (notice) {
      setSessionNotice(notice);
    }
  }, [
    turnGenerationRef,
    turnAbortControllerRef,
    syncTurnRequestRef,
    clearImagePoll,
    clearSafetyTimer,
    activeTurnIdRef,
    setProcessingState,
    setPendingAction,
    clearStream,
    setCancellingTurn,
    setWaitingForParty,
    setPartyStatus,
    setActionError,
  ]);

  const handleKickedFromSession = useCallback(
    (reason, kickedSid) => {
      if (
        kickedSid != null &&
        activeSessionIdRef.current != null &&
        String(activeSessionIdRef.current) !== String(kickedSid)
      ) {
        return;
      }
      tearDownActiveSession({ type: 'kicked', message: reason || '' });
    },
    [tearDownActiveSession]
  );

  const handleLeftSessionEvent = useCallback(
    (reason, leftSid) => {
      if (
        leftSid != null &&
        activeSessionIdRef.current != null &&
        String(activeSessionIdRef.current) !== String(leftSid)
      ) {
        return;
      }
      tearDownActiveSession({ type: 'left', message: reason || '' });
    },
    [tearDownActiveSession]
  );

  const handlePresenceMembersChanged = useCallback(
    (members) => {
      if (!isValidSessionId(activeSessionIdRef.current) || processingTurnRef.current) {
        return;
      }
      if (!Array.isArray(members) || members.length === 0) {
        return;
      }
      const nextSig = members
        .map((m) => String(m?.user_id ?? ''))
        .filter(Boolean)
        .sort()
        .join(',');
      if (nextSig && nextSig !== partyMemberIdsSigRef.current) {
        partyMemberIdsSigRef.current = nextSig;
        fetchActiveSessionRef.current?.({ silent: true });
      }
    },
    [processingTurnRef]
  );

  const {
    wsStatus,
    partyChatMessages,
    setPartyChatMessages,
    onlineUserIds,
    closeSocket,
    connectWebSocket,
    sendPartyChat,
  } = useSessionSocket({
    user,
    socketRef,
    activeSessionIdRef,
    safetyTimerRef,
    clearImagePoll,
    pollForSceneImage,
    clearSafetyTimer,
    armSafetyTimer,
    recordCompletedTurnId,
    completedTurnIdsRef,
    activeTurnIdRef,
    processingTurnRef,
    cancellingTurnRef,
    syncTurnRequestRef,
    setProcessingState,
    setPendingAction,
    setIsThinking,
    setCancellingTurn,
    setIsStreaming,
    setStreamingNarrative,
    setStreamingState,
    streamingStore,
    setActionError,
    setSession,
    setWaitingForParty,
    setPartyStatus,
    setLastSyncTimestamp,
    onKicked: handleKickedFromSession,
    onLeftSession: handleLeftSessionEvent,
    onPresenceMembersChanged: handlePresenceMembersChanged,
  });
  closeSocketRef.current = closeSocket;
  setPartyChatMessagesRef.current = setPartyChatMessages;

  const resetTransientTurnState = useCallback(() => {
    clearSafetyTimer();
    activeTurnIdRef.current = null;
    setProcessingState(false);
    setPendingAction(null);
    clearStream();
    setCancellingTurn(false);
    setWaitingForParty(false);
    setPartyStatus(null);
    setActionError(null);
    setPartyChatMessages([]);
  }, [
    clearSafetyTimer,
    activeTurnIdRef,
    setProcessingState,
    setPendingAction,
    clearStream,
    setCancellingTurn,
    setWaitingForParty,
    setPartyStatus,
    setActionError,
    setPartyChatMessages,
  ]);

  const fetchActiveSession = useCallback(async (options = {}) => {
    const isInitial = isInitialLoadRef.current;
    const silent = options?.silent ?? !isInitial;
    const fetchGen = turnGenerationRef.current;
    if (!userId) {
      if (fetchSessionAbortRef.current) {
        try {
          fetchSessionAbortRef.current.abort();
        } catch {}
        fetchSessionAbortRef.current = null;
      }
      resetTransientTurnState();
      setSession(null);
      setPausedOnDashboard(false);
      setLoading(false);
      isInitialLoadRef.current = true;
      return;
    }
    if (fetchSessionAbortRef.current) {
      try {
        fetchSessionAbortRef.current.abort();
      } catch {}
    }
    const controller = new AbortController();
    fetchSessionAbortRef.current = controller;
    let aborted = false;
    try {
      if (!silent) {
        setLoading(true);
      }
      const data = await apiCall(`/api/adventure/active-session/${userId}`, {
        signal: controller.signal,
      });
      if (fetchSessionAbortRef.current !== controller || turnGenerationRef.current !== fetchGen) {
        return;
      }
      if (data && data.session) {
        if (activeSessionIdRef.current && String(activeSessionIdRef.current) !== String(data.session.id)) {
          clearImagePoll();
          resetTransientTurnState();
        }
        activeSessionIdRef.current = isValidSessionId(data.session.id) ? data.session.id : null;
        emitActiveSessionChange(activeSessionIdRef.current);
        setSession(data.session);
        if (data.session.in_flight_turn) {
          setProcessingState(true);
          setPendingAction(data.session.in_flight_turn.action || { label: 'Resolving Action...' });
          setIsThinking(data.session.in_flight_turn.status === 'thinking');
          armSafetyTimer(245000);
        } else if (!syncTurnRequestRef.current) {
          clearSafetyTimer();
          setProcessingState(false);
          setPendingAction(null);
          setCancellingTurn(false);
          clearStream();
        }
        connectWebSocket(data.session.id);
      } else {
        activeSessionIdRef.current = null;
        emitActiveSessionChange(null);
        resetTransientTurnState();
        setSession(null);
      }
    } catch (e) {
      if (e?.isUserAbort || e?.name === 'AbortError') {
        aborted = true;
        return;
      }
      if (fetchSessionAbortRef.current !== controller || turnGenerationRef.current !== fetchGen) {
        return;
      }
      if (silent && activeSessionIdRef.current && e?.status !== 404) {
        console.warn('Transient active-session refresh failed; retaining current session:', e);
        return;
      }
      resetTransientTurnState();
      setSession(null);
    } finally {
      if (fetchSessionAbortRef.current === controller) {
        fetchSessionAbortRef.current = null;
      }
      if (!aborted) {
        isInitialLoadRef.current = false;
        if (!silent) {
          setLoading(false);
        }
      }
    }
  }, [
    userId,
    turnGenerationRef,
    clearImagePoll,
    resetTransientTurnState,
    connectWebSocket,
    armSafetyTimer,
    clearSafetyTimer,
    setProcessingState,
    syncTurnRequestRef,
    setPendingAction,
    setIsThinking,
    setCancellingTurn,
    clearStream,
  ]);
  fetchActiveSessionRef.current = fetchActiveSession;

  useEffect(() => {
    if (!userId) {
      setSessionNotice(null);
    }
  }, [userId]);

  useEffect(() => {
    if (prevUserIdRef.current !== userId) {
      prevUserIdRef.current = userId;
      isInitialLoadRef.current = true;
      setSession(null);
      setPausedOnDashboard(false);
      if (userId) {
        setLoading(true);
      }
    }
  }, [userId]);

  useEffect(() => {
    void activeCharacterId;
    fetchActiveSession();
    return () => {
      turnGenerationRef.current += 1;
      if (turnAbortControllerRef.current) {
        try {
          turnAbortControllerRef.current.abort();
        } catch {}
        turnAbortControllerRef.current = null;
      }
      syncTurnRequestRef.current = false;
      resetTransientTurnState();
      if (fetchSessionAbortRef.current) {
        try {
          fetchSessionAbortRef.current.abort();
        } catch {}
        fetchSessionAbortRef.current = null;
      }
      clearImagePoll();
      closeSocket();
    };
  }, [
    fetchActiveSession,
    activeCharacterId,
    clearImagePoll,
    closeSocket,
    turnGenerationRef,
    turnAbortControllerRef,
    syncTurnRequestRef,
    resetTransientTurnState,
  ]);

  useEffect(() => {
    if (session?.id && session.id !== 'embarking' && isValidSessionId(session.id)) {
      activeSessionIdRef.current = session.id;
      emitActiveSessionChange(session.id);
      connectWebSocket(session.id);
    } else {
      activeSessionIdRef.current = null;
      emitActiveSessionChange(null);
      clearImagePoll();
      closeSocket();
    }
  }, [session?.id, connectWebSocket, clearImagePoll, closeSocket]);

  const startSession = async (scenarioKey, mode = 'solo', options = {}) => {
    const startGen = ++turnGenerationRef.current;
    if (fetchSessionAbortRef.current) {
      try {
        fetchSessionAbortRef.current.abort();
      } catch {}
      fetchSessionAbortRef.current = null;
    }
    if (turnAbortControllerRef.current) {
      turnAbortControllerRef.current.abort();
      turnAbortControllerRef.current = null;
    }
    syncTurnRequestRef.current = false;
    clearImagePoll();
    const abortCtrl = new AbortController();
    turnAbortControllerRef.current = abortCtrl;
    const safeScenario = (!scenarioKey || ['none', 'null', 'undefined'].includes(String(scenarioKey).trim().toLowerCase()))
      ? 'fantasy'
      : scenarioKey;

    resetTransientTurnState();
    setSessionNotice(null);
    setPausedOnDashboard(false);
    setProcessingState(true);
    setPendingAction({ label: 'Embarking on new journey...' });
    setSession({
      id: 'embarking',
      scenario: safeScenario,
      scenario_display_name: options.scenario_display_name || safeScenario,
      current_location: 'Beginning Journey...',
      narrative: '',
      history: [],
      choices: [],
      party_members: user ? [user] : [],
      party_npcs: [],
      nearby_enemies: [],
    });

    const embarkStartedSec = Date.now() / 1000;
    const targetSlot = Number(options.slot || 1);
    let serverStartedSec = null;

    try {
      const data = await apiCall('/api/adventure/start', {
        timeout: 240000,
        method: 'POST',
        signal: abortCtrl.signal,
        body: JSON.stringify({
          ...options,
          user_id: user.user_id,
          scenario: safeScenario,
          mode: mode,
          capacity: options.capacity,
          tags: options.tags,
          async_start: true,
        }),
      });
      if (turnGenerationRef.current !== startGen || abortCtrl.signal.aborted) {
        return null;
      }

      let finalData = data;
      if (data?.status === 'accepted' && data?.start_id) {
        if (Number.isFinite(Number(data?.started_at))) {
          serverStartedSec = Number(data.started_at);
        }
        const pollDeadline = Date.now() + 360000;
        finalData = null;
        while (Date.now() < pollDeadline) {
          await waitWithSignal(2000, abortCtrl.signal);
          if (turnGenerationRef.current !== startGen || abortCtrl.signal.aborted) {
            return null;
          }
          let pollData = null;
          try {
            pollData = await apiCall(
              `/api/adventure/start-status/${user.user_id}/${encodeURIComponent(data.start_id)}`,
              {
                timeout: 15000,
                signal: abortCtrl.signal,
              }
            );
          } catch (pollErr) {
            if (
              pollErr?.isUserAbort ||
              pollErr?.name === 'AbortError' ||
              turnGenerationRef.current !== startGen ||
              abortCtrl.signal.aborted
            ) {
              return null;
            }
            if (pollErr?.status === 404) {
              throw pollErr;
            }
            if (pollErr?.status === 401 || pollErr?.status === 403) {
              pollErr.isTerminalStartError = true;
              throw pollErr;
            }
            console.warn('Transient embarkation poll error, retrying...', pollErr);
            continue;
          }
          if (turnGenerationRef.current !== startGen || abortCtrl.signal.aborted) {
            return null;
          }
          if (pollData?.status === 'completed' && pollData.session) {
            finalData = pollData;
            break;
          }
          if (pollData?.status === 'failed') {
            const failErr = new Error(pollData.error || 'Failed to embark on adventure.');
            failErr.status = pollData.status_code || 500;
            failErr.isTerminalStartError = true;
            throw failErr;
          }
        }
        if (!finalData?.session) {
          throw new Error('Embarkation timed out while waiting for the server.');
        }
      }

      activeSessionIdRef.current = isValidSessionId(finalData.session.id) ? finalData.session.id : null;
      emitActiveSessionChange(activeSessionIdRef.current);
      setSession(finalData.session);
      setPartyChatMessages([]);
      connectWebSocket(finalData.session.id);
      setLastSyncTimestamp(Date.now());
      return finalData;
    } catch (err) {
      if (err?.isUserAbort || err?.name === 'AbortError' || turnGenerationRef.current !== startGen) {
        return null;
      }
      const status = Number(err?.status || 0);
      const isNonRetryableClientErr = status >= 400 && status < 500 && status !== 404 && status !== 408;
      if (!err?.isTerminalStartError && !isNonRetryableClientErr) {
        try {
          const refStartedSec = serverStartedSec ?? embarkStartedSec;
          let recovered = null;
          const activeRes = await apiCall(`/api/adventure/active-session/${user.user_id}`, {
            timeout: 15000,
            signal: abortCtrl.signal,
          });
          if (turnGenerationRef.current !== startGen || abortCtrl.signal.aborted) {
            return null;
          }
          const activeSess = activeRes?.session;
          if (
            activeSess &&
            isValidSessionId(activeSess.id) &&
            Number(activeSess.slot || targetSlot) === targetSlot &&
            Number(activeSess.created_at || 0) >= refStartedSec - 15 &&
            (activeSess.narrative || activeSess.scene_title)
          ) {
            recovered = activeSess;
          }
          if (!recovered && options.character_id) {
            const listRes = await apiCall(`/api/adventure/character-sessions/${options.character_id}`, {
              timeout: 15000,
              signal: abortCtrl.signal,
            });
            if (turnGenerationRef.current !== startGen || abortCtrl.signal.aborted) {
              return null;
            }
            recovered =
              (listRes?.sessions || []).find(
                (s) =>
                  isValidSessionId(s?.id) &&
                  Number(s.slot || 1) === targetSlot &&
                  Number(s.created_at || 0) >= refStartedSec - 15 &&
                  (s.narrative || s.scene_title)
              ) || null;
          }
          if (recovered) {
            setSession(recovered);
            setPartyChatMessages([]);
            connectWebSocket(recovered.id);
            setLastSyncTimestamp(Date.now());
            return { success: true, session: recovered };
          }
        } catch (recErr) {
          if (
            recErr?.isUserAbort ||
            recErr?.name === 'AbortError' ||
            turnGenerationRef.current !== startGen ||
            abortCtrl.signal.aborted
          ) {
            return null;
          }
        }
      }
      setSession(null);
      setPausedOnDashboard(true);
      setActionError(err.message || 'Failed to embark on adventure.');
      throw err;
    } finally {
      if (turnAbortControllerRef.current === abortCtrl) {
        turnAbortControllerRef.current = null;
      }
      if (turnGenerationRef.current === startGen) {
        setProcessingState(false);
        setPendingAction(null);
      }
    }
  };

  const joinSession = useCallback(async (joinCode) => {
    const cleanCode = String(joinCode || '').trim();
    const joinGen = ++turnGenerationRef.current;
    if (fetchSessionAbortRef.current) {
      try {
        fetchSessionAbortRef.current.abort();
      } catch {}
      fetchSessionAbortRef.current = null;
    }
    if (turnAbortControllerRef.current) {
      turnAbortControllerRef.current.abort();
      turnAbortControllerRef.current = null;
    }
    syncTurnRequestRef.current = false;
    clearImagePoll();
    resetTransientTurnState();
    setSessionNotice(null);
    const abortCtrl = new AbortController();
    turnAbortControllerRef.current = abortCtrl;
    try {
      const data = await apiCall('/api/adventure/join', {
        method: 'POST',
        signal: abortCtrl.signal,
        body: JSON.stringify({
          user_id: user?.user_id,
          invite_code: cleanCode,
          join_code: cleanCode,
        }),
      });
      if (turnGenerationRef.current !== joinGen) {
        return null;
      }
      activeSessionIdRef.current = isValidSessionId(data.session.id) ? data.session.id : null;
      emitActiveSessionChange(activeSessionIdRef.current);
      setSession(data.session);
      setPausedOnDashboard(false);
      setPartyChatMessages([]);
      connectWebSocket(data.session.id);
      setLastSyncTimestamp(Date.now());
      return data;
    } catch (err) {
      if (err?.isUserAbort || err?.name === 'AbortError' || turnGenerationRef.current !== joinGen) {
        return null;
      }
      throw err;
    } finally {
      if (turnAbortControllerRef.current === abortCtrl) {
        turnAbortControllerRef.current = null;
      }
    }
  }, [
    user?.user_id,
    turnGenerationRef,
    turnAbortControllerRef,
    syncTurnRequestRef,
    clearImagePoll,
    resetTransientTurnState,
    setPartyChatMessages,
    connectWebSocket,
  ]);

  const regenerateInviteCode = useCallback(async () => {
    if (!isValidSessionId(session?.id) || !user?.user_id) return null;
    const reqSid = session.id;
    const res = await apiCall(`/api/adventure/${reqSid}/invite/regenerate`, {
      method: 'POST',
      body: JSON.stringify({ user_id: user.user_id }),
    });
    if (res?.invite_code) {
      setSession((prev) =>
        prev && String(prev.id) === String(reqSid)
          ? { ...prev, invite_code: res.invite_code }
          : prev
      );
      return res.invite_code;
    }
    return null;
  }, [session?.id, user?.user_id]);

  const kickPartyMember = useCallback(
    async (targetUserId) => {
      if (!isValidSessionId(session?.id) || !user?.user_id || targetUserId == null) {
        return null;
      }
      const reqSid = session.id;
      const res = await apiCall(`/api/adventure/${reqSid}/kick`, {
        method: 'POST',
        body: JSON.stringify({
          user_id: user.user_id,
          target_user_id: Number(targetUserId),
        }),
      });
      setSession((prev) => {
        if (!prev || String(prev.id) !== String(reqSid)) return prev;
        const remaining = Array.isArray(prev.party_members)
          ? prev.party_members.filter((m) => String(m?.user_id) !== String(targetUserId))
          : prev.party_members;
        return {
          ...prev,
          party_members: remaining,
          ...(res?.new_host_user_id != null ? { host_user_id: res.new_host_user_id } : {}),
          ...(res?.invite_code ? { invite_code: res.invite_code } : {}),
        };
      });
      fetchActiveSessionRef.current?.({ silent: true });
      return res;
    },
    [session?.id, user?.user_id]
  );

  const leaveCoopSession = useCallback(async () => {
    if (!isValidSessionId(session?.id) || !user?.user_id) return null;
    const reqSid = session.id;
    const res = await apiCall(`/api/adventure/${reqSid}/leave`, {
      method: 'POST',
      body: JSON.stringify({ user_id: user.user_id }),
    });
    tearDownActiveSession({ type: 'left', message: '' });
    return res;
  }, [session?.id, user?.user_id, tearDownActiveSession]);

  const exitToDashboard = useCallback(() => {
    setPausedOnDashboard(true);
  }, []);

  const resumeSession = useCallback(() => {
    setPausedOnDashboard(false);
  }, []);

  const replaceLoadedSession = useCallback(
    (loadedSession) => {
      if (!loadedSession) return;
      turnGenerationRef.current += 1;
      if (fetchSessionAbortRef.current) {
        try {
          fetchSessionAbortRef.current.abort();
        } catch {}
        fetchSessionAbortRef.current = null;
      }
      if (turnAbortControllerRef.current) {
        try {
          turnAbortControllerRef.current.abort();
        } catch {}
        turnAbortControllerRef.current = null;
      }
      syncTurnRequestRef.current = false;
      clearImagePoll();
      resetTransientTurnState();
      setSessionNotice(null);
      activeSessionIdRef.current = isValidSessionId(loadedSession.id) ? loadedSession.id : null;
      emitActiveSessionChange(activeSessionIdRef.current);
      setSession(loadedSession);
    },
    [
      turnGenerationRef,
      turnAbortControllerRef,
      syncTurnRequestRef,
      clearImagePoll,
      resetTransientTurnState,
    ]
  );

  const resumeSessionSlot = useCallback(async (sessionObj) => {
    if (!sessionObj?.id || !user?.user_id) return null;
    const resumeGen = ++turnGenerationRef.current;
    if (fetchSessionAbortRef.current) {
      try {
        fetchSessionAbortRef.current.abort();
      } catch {}
      fetchSessionAbortRef.current = null;
    }
    if (turnAbortControllerRef.current) {
      turnAbortControllerRef.current.abort();
      turnAbortControllerRef.current = null;
    }
    syncTurnRequestRef.current = false;
    clearImagePoll();
    resetTransientTurnState();
    setSessionNotice(null);
    const abortCtrl = new AbortController();
    turnAbortControllerRef.current = abortCtrl;
    try {
      const res = await apiCall('/api/adventure/resume', {
        method: 'POST',
        signal: abortCtrl.signal,
        body: JSON.stringify({
          user_id: user.user_id,
          session_id: sessionObj.id,
          character_id: character?.id,
        }),
      });
      if (turnGenerationRef.current !== resumeGen) {
        return null;
      }
      const activeSess = res?.session || sessionObj;
      activeSessionIdRef.current = isValidSessionId(activeSess.id) ? activeSess.id : null;
      emitActiveSessionChange(activeSessionIdRef.current);
      setSession(activeSess);
      if (activeSess?.in_flight_turn) {
        activeTurnIdRef.current = activeSess.in_flight_turn.turn_id || null;
        setProcessingState(true);
        setPendingAction(activeSess.in_flight_turn.action || { label: 'Resolving Action...' });
        setIsThinking(activeSess.in_flight_turn.status === 'thinking');
        armSafetyTimer(245000);
      }
      setPausedOnDashboard(false);
      connectWebSocket(activeSess.id);
      setLastSyncTimestamp(Date.now());
      return activeSess;
    } catch (e) {
      if (e?.isUserAbort || e?.name === 'AbortError' || turnGenerationRef.current !== resumeGen) {
        return null;
      }
      console.error('Failed to resume session slot', e);
      setActionError(e?.message || 'Failed to resume session slot.');
      return null;
    } finally {
      if (turnAbortControllerRef.current === abortCtrl) {
        turnAbortControllerRef.current = null;
      }
    }
  }, [
    user?.user_id,
    character?.id,
    connectWebSocket,
    turnGenerationRef,
    turnAbortControllerRef,
    syncTurnRequestRef,
    activeTurnIdRef,
    clearImagePoll,
    resetTransientTurnState,
    setProcessingState,
    setPendingAction,
    setIsThinking,
    setActionError,
    armSafetyTimer,
  ]);

  const endSessionById = useCallback(async (sessionId) => {
    if (!sessionId || !user?.user_id) return;
    try {
      await apiCall('/api/adventure/end', {
        method: 'POST',
        body: JSON.stringify({
          session_id: sessionId,
          user_id: user.user_id,
        }),
      });
      const isEndingActive =
        activeSessionIdRef.current != null &&
        String(activeSessionIdRef.current) === String(sessionId);
      if (isEndingActive) {
        turnGenerationRef.current += 1;
        if (turnAbortControllerRef.current) {
          try {
            turnAbortControllerRef.current.abort();
          } catch {}
          turnAbortControllerRef.current = null;
        }
        syncTurnRequestRef.current = false;
        activeSessionIdRef.current = null;
        emitActiveSessionChange(null);
        clearImagePoll();
        closeSocket();
        resetTransientTurnState();
      }
      setSession(prev => (prev && String(prev.id) === String(sessionId) ? null : prev));
      fetchActiveSession({ silent: true });
    } catch (e) {
      console.error('Failed to end session slot', e);
    }
  }, [
    user?.user_id,
    fetchActiveSession,
    turnGenerationRef,
    turnAbortControllerRef,
    syncTurnRequestRef,
    clearImagePoll,
    closeSocket,
    resetTransientTurnState,
  ]);

  const endSession = async () => {
    turnGenerationRef.current += 1;
    const endGen = turnGenerationRef.current;
    if (fetchSessionAbortRef.current) {
      try {
        fetchSessionAbortRef.current.abort();
      } catch {
        // ignore abort error
      }
      fetchSessionAbortRef.current = null;
    }
    if (turnAbortControllerRef.current) {
      turnAbortControllerRef.current.abort();
      turnAbortControllerRef.current = null;
    }
    syncTurnRequestRef.current = false;
    if (isValidSessionId(session?.id) && user?.user_id) {
      try {
        await apiCall('/api/adventure/end', {
          method: 'POST',
          body: JSON.stringify({
            session_id: session.id,
            user_id: user.user_id,
          }),
        });
      } catch (e) {
        console.warn('Failed to end session:', e);
      }
    }
    if (turnGenerationRef.current !== endGen) {
      return;
    }
    activeSessionIdRef.current = null;
    emitActiveSessionChange(null);
    clearImagePoll();
    closeSocket();
    setSession(null);
    setPausedOnDashboard(false);
    resetTransientTurnState();
  };

  const clearActionError = useCallback(() => setActionError(null), []);
  const clearSessionNotice = useCallback(() => setSessionNotice(null), []);
  const refreshSession = useCallback(() => fetchActiveSession({ silent: true }), [fetchActiveSession]);

  return {
    streamingStore,
    session,
    setSession,
    replaceLoadedSession,
    pausedOnDashboard,
    loading,
    processingTurn,
    pendingAction,
    cancellingTurn,
    waitingForParty,
    partyStatus,
    lastSyncTimestamp,
    wsStatus,
    partyChatMessages,
    onlineUserIds,
    sendPartyChat,
    startSession,
    joinSession,
    regenerateInviteCode,
    kickPartyMember,
    leaveCoopSession,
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
    sessionNotice,
    clearSessionNotice,
    refreshSession,
  };
};

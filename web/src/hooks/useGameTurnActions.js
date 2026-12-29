import { useCallback, useEffect, useRef, useState } from 'react';
import { apiCall } from '../api/client';
import { formatCleanLocation } from '../utils/locationFormat';
import { isValidSessionId } from '../utils/session';

export function useGameTurnActions({
  session,
  setSession,
  replaceLoadedSession = null,
  user,
  t,
  processingTurn,
  waitingForParty,
  isStreaming,
  isPhoneBlocking,
  submitAction,
  retryGeneration,
  endSession,
  leaveCoopSession,
  sidebarRefreshRef,
}) {
  const [selectedCombatTarget, setSelectedCombatTarget] = useState(null);
  const [isStealthActive, setIsStealthActive] = useState(false);
  const [stealthError, setStealthError] = useState(null);
  const stealthPendingRef = useRef(false);
  const stealthActiveRef = useRef(isStealthActive);
  stealthActiveRef.current = isStealthActive;
  const stealthPromiseRef = useRef(null);
  const activeSessionIdRef = useRef(session?.id);
  activeSessionIdRef.current = session?.id;

  const [retryConfirmOpen, setRetryConfirmOpen] = useState(false);
  const [retryingBusy, setRetryingBusy] = useState(false);
  const [endSessionConfirmOpen, setEndSessionConfirmOpen] = useState(false);
  const [endingSessionBusy, setEndingSessionBusy] = useState(false);
  const [leaveCoopConfirmOpen, setLeaveCoopConfirmOpen] = useState(false);
  const [leavingCoopBusy, setLeavingCoopBusy] = useState(false);

  const turnBusy = Boolean(processingTurn || waitingForParty || isStreaming);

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

  const handleCastSpell = async (spell, opts = {}) => {
    const spellId = spell?.id || spell?.spell_id || null;
    if ((!spell?.name && !spellId) || turnBusy) return;
    const isLockedStd =
      String(spell?.cast_mode_locked || '').trim().toLowerCase() === 'standard' ||
      spellId === 'clarity_t3_st' ||
      spellId === 'mana_tide_t2_st';
    const rawCastMode = opts?.cast_mode || opts?.castMode || 'standard';
    const castMode = isLockedStd ? 'standard' : rawCastMode;
    const allyTarget = opts?.ally_target ?? opts?.allyTarget ?? null;
    const imbueElement = opts?.imbue_element ?? opts?.imbueElement ?? null;
    await handleAction({
      custom_action_text: `Cast ${spell?.name || spellId}`,
      stat: spell?.stat || (spell?.discipline === 'support' ? 'END' : 'INT'),
      mp_cost: Number(spell?.mp_cost || 0),
      spell_id: spellId,
      cast_mode: castMode,
      ally_target: allyTarget || null,
      imbue_element: imbueElement || null,
    });
  };

  const handleSessionLoaded = (loadedSession) => {
    if (setSession && loadedSession) {
      setSession(loadedSession);
    }
    if (!loadedSession?.id || String(loadedSession.id) === String(session?.id)) {
      sidebarRefreshRef.current?.refreshCharacter?.();
      sidebarRefreshRef.current?.refreshInventory?.();
      sidebarRefreshRef.current?.refreshCodex?.();
      sidebarRefreshRef.current?.refreshPhone?.();
    }
  };

  const handleCheckpointLoaded = (loadedSession) => {
    if (loadedSession) {
      if (typeof replaceLoadedSession === 'function') {
        replaceLoadedSession(loadedSession);
      } else if (setSession) {
        setSession(loadedSession);
      }
    }
    if (!loadedSession?.id || String(loadedSession.id) === String(session?.id)) {
      sidebarRefreshRef.current?.refreshCharacter?.();
      sidebarRefreshRef.current?.refreshInventory?.();
      sidebarRefreshRef.current?.refreshCodex?.();
      sidebarRefreshRef.current?.refreshPhone?.();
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

  return {
    turnBusy,
    selectedCombatTarget,
    setSelectedCombatTarget,
    isStealthActive,
    stealthError,
    setStealthError,
    retryConfirmOpen,
    setRetryConfirmOpen,
    retryingBusy,
    endSessionConfirmOpen,
    setEndSessionConfirmOpen,
    endingSessionBusy,
    leaveCoopConfirmOpen,
    setLeaveCoopConfirmOpen,
    leavingCoopBusy,
    handleToggleStealth,
    handleAction,
    handleFastTravel,
    handleCastSpell,
    handleSessionLoaded,
    handleCheckpointLoaded,
    handleRetryGeneration,
    handleRequestRetry,
    handleConfirmRetry,
    handleConfirmEndSession,
    handleConfirmLeaveCoop,
  };
}

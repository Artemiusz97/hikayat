import { useEffect, useMemo, useRef } from 'react';

const DEFAULT_BASE_TITLE = 'Hikayat — Living Chronicles · Interactive RPG';

function resolveIsMyTurn(session, userId) {
  if (!session || String(session.mode || '').toLowerCase() !== 'turn') {
    return false;
  }
  const order = Array.isArray(session.turn_order) ? session.turn_order : [];
  if (order.length <= 1 || userId == null) {
    return false;
  }
  const idx = Number(session.current_turn_index ?? 0);
  const safeIdx = ((Math.floor(Number.isFinite(idx) ? idx : 0) % order.length) + order.length) % order.length;
  return String(order[safeIdx]) === String(userId);
}

/**
 * Updates `document.title` when a turn resolves or becomes the player's turn in
 * turn-based co-op while the browser tab is hidden, and restores the base title
 * automatically when the tab regains focus/visibility or unmounts.
 */
export function useTabTurnNotification({
  session,
  userId,
  processingTurn = false,
  isStreaming = false,
  waitingForParty = false,
  lastSyncTimestamp = 0,
  readyTitle = '✦ Turn Ready — Hikayat',
  yourTurnTitle = '✦ Your Turn! — Hikayat',
}) {
  const baseTitleRef = useRef(
    typeof document !== 'undefined' && document.title ? document.title : DEFAULT_BASE_TITLE
  );
  const prevSessionIdRef = useRef(session?.id ?? null);
  const prevBusyRef = useRef(Boolean(processingTurn || isStreaming));
  const prevSyncTsRef = useRef(lastSyncTimestamp || 0);

  const isTurnCoop = useMemo(
    () =>
      Boolean(
        session &&
          String(session.mode || '').toLowerCase() === 'turn' &&
          Array.isArray(session.turn_order) &&
          session.turn_order.length > 1
      ),
    [session]
  );

  const isMyTurn = useMemo(() => resolveIsMyTurn(session, userId), [session, userId]);
  const prevIsMyTurnRef = useRef(isMyTurn);

  useEffect(() => {
    if (typeof document === 'undefined' || typeof window === 'undefined') {
      return undefined;
    }
    const baseTitle = baseTitleRef.current;

    const resetTitle = () => {
      if (document.title !== baseTitle) {
        document.title = baseTitle;
      }
    };

    const handleVisibility = () => {
      if (!document.hidden) {
        resetTitle();
      }
    };

    document.addEventListener('visibilitychange', handleVisibility);
    window.addEventListener('focus', resetTitle);

    return () => {
      document.removeEventListener('visibilitychange', handleVisibility);
      window.removeEventListener('focus', resetTitle);
      resetTitle();
    };
  }, []);

  useEffect(() => {
    if (typeof document === 'undefined') {
      return;
    }
    const baseTitle = baseTitleRef.current;
    const currentSid = session?.id ?? null;
    const isSameSession = prevSessionIdRef.current === currentSid;
    const isBusy = Boolean(processingTurn || isStreaming);
    const turnFinished = isSameSession && prevBusyRef.current && !isBusy && !waitingForParty;
    const syncAdvanced =
      isSameSession &&
      (lastSyncTimestamp || 0) > 0 &&
      lastSyncTimestamp !== prevSyncTsRef.current &&
      !isBusy &&
      !waitingForParty;
    const becameMyTurn = isSameSession && isTurnCoop && !prevIsMyTurnRef.current && isMyTurn;

    if (!isSameSession || isBusy || !document.hidden) {
      if (document.title !== baseTitle && (!isSameSession || isBusy || !document.hidden)) {
        document.title = baseTitle;
      }
    } else if (becameMyTurn) {
      document.title = yourTurnTitle;
    } else if (isTurnCoop && prevIsMyTurnRef.current && !isMyTurn) {
      if (document.title !== baseTitle) {
        document.title = baseTitle;
      }
    } else if (turnFinished || syncAdvanced) {
      if (!isTurnCoop) {
        document.title = readyTitle;
      } else if (isMyTurn) {
        document.title = yourTurnTitle;
      } else if (document.title !== baseTitle) {
        document.title = baseTitle;
      }
    }

    prevSessionIdRef.current = currentSid;
    prevBusyRef.current = isBusy;
    prevSyncTsRef.current = lastSyncTimestamp || 0;
    prevIsMyTurnRef.current = isMyTurn;
  }, [
    session?.id,
    processingTurn,
    isStreaming,
    waitingForParty,
    lastSyncTimestamp,
    isTurnCoop,
    isMyTurn,
    readyTitle,
    yourTurnTitle,
  ]);
}

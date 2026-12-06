import { useEffect, useMemo, useRef } from 'react';
import { sendBackgroundNotification } from '../utils/webNotifications';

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
 * Updates `document.title` and triggers optional privacy-safe Web Notifications
 * when a turn resolves or becomes the player's turn in turn-based co-op while
 * the browser tab is hidden, restoring the base title on focus/visibility.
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
  notificationsEnabled = false,
  notificationPreviews = false,
  onBecameMyTurn = null,
  notificationCopy = null,
}) {
  const baseTitleRef = useRef(
    typeof document !== 'undefined' && document.title ? document.title : DEFAULT_BASE_TITLE
  );
  const prevSessionIdRef = useRef(session?.id ?? null);
  const prevBusyRef = useRef(Boolean(processingTurn || isStreaming));
  const prevSyncTsRef = useRef(lastSyncTimestamp || 0);
  const onBecameMyTurnRef = useRef(onBecameMyTurn);
  onBecameMyTurnRef.current = onBecameMyTurn;
  const notificationCopyRef = useRef(notificationCopy);
  notificationCopyRef.current = notificationCopy;
  const sceneTitleRef = useRef(session?.scene_title || '');
  sceneTitleRef.current = session?.scene_title || '';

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

    if (becameMyTurn) {
      onBecameMyTurnRef.current?.();
    }

    const copy = notificationCopyRef.current || {};
    const sceneTitle = String(sceneTitleRef.current || '').trim();

    if (!isSameSession || isBusy || !document.hidden) {
      if (document.title !== baseTitle && (!isSameSession || isBusy || !document.hidden)) {
        document.title = baseTitle;
      }
    } else if (becameMyTurn) {
      document.title = yourTurnTitle;
      sendBackgroundNotification({
        enabled: notificationsEnabled,
        previewsEnabled: notificationPreviews,
        title: copy.appTitle || 'Hikayat',
        genericBody: copy.yourTurnGeneric || 'Your turn in co-op',
        previewBody: sceneTitle
          ? `${copy.yourTurnGeneric || 'Your turn in co-op'} — ${sceneTitle}`
          : '',
        tag: `hikayat-turn-${currentSid}`,
      });
    } else if (isTurnCoop && prevIsMyTurnRef.current && !isMyTurn) {
      if (document.title !== baseTitle) {
        document.title = baseTitle;
      }
      if (syncAdvanced) {
        sendBackgroundNotification({
          enabled: notificationsEnabled,
          previewsEnabled: notificationPreviews,
          title: copy.appTitle || 'Hikayat',
          genericBody: copy.coopUpdateGeneric || 'Co-op chronicle updated',
          previewBody: sceneTitle
            ? `${copy.coopUpdateGeneric || 'Co-op chronicle updated'} — ${sceneTitle}`
            : '',
          tag: `hikayat-coop-${currentSid}`,
        });
      }
    } else if (turnFinished || syncAdvanced) {
      if (!isTurnCoop) {
        document.title = readyTitle;
        sendBackgroundNotification({
          enabled: notificationsEnabled,
          previewsEnabled: notificationPreviews,
          title: copy.appTitle || 'Hikayat',
          genericBody: copy.turnReadyGeneric || 'Your scene is ready',
          previewBody: sceneTitle
            ? `${copy.turnReadyGeneric || 'Your scene is ready'} — ${sceneTitle}`
            : '',
          tag: `hikayat-turn-${currentSid}`,
        });
      } else if (isMyTurn) {
        document.title = yourTurnTitle;
        sendBackgroundNotification({
          enabled: notificationsEnabled,
          previewsEnabled: notificationPreviews,
          title: copy.appTitle || 'Hikayat',
          genericBody: copy.yourTurnGeneric || 'Your turn in co-op',
          previewBody: sceneTitle
            ? `${copy.yourTurnGeneric || 'Your turn in co-op'} — ${sceneTitle}`
            : '',
          tag: `hikayat-turn-${currentSid}`,
        });
      } else {
        if (document.title !== baseTitle) {
          document.title = baseTitle;
        }
        sendBackgroundNotification({
          enabled: notificationsEnabled,
          previewsEnabled: notificationPreviews,
          title: copy.appTitle || 'Hikayat',
          genericBody: copy.coopUpdateGeneric || 'Co-op chronicle updated',
          previewBody: sceneTitle
            ? `${copy.coopUpdateGeneric || 'Co-op chronicle updated'} — ${sceneTitle}`
            : '',
          tag: `hikayat-coop-${currentSid}`,
        });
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
    notificationsEnabled,
    notificationPreviews,
  ]);
}

import { useEffect, useRef } from 'react';
import { sendBackgroundNotification } from '../utils/webNotifications';

const DEFAULT_BASE_TITLE = 'Hikayat — Living Chronicles · Interactive RPG';

/**
 * Updates `document.title` and triggers optional privacy-safe Web Notifications
 * when a turn resolves while the browser tab is hidden, restoring the base title
 * on focus/visibility.
 */
export function useTabTurnNotification({
  session,
  processingTurn = false,
  isStreaming = false,
  lastSyncTimestamp = 0,
  readyTitle = '✦ Turn Ready — Hikayat',
  notificationsEnabled = false,
  notificationPreviews = false,
  notificationCopy = null,
}) {
  const baseTitleRef = useRef(
    typeof document !== 'undefined' && document.title ? document.title : DEFAULT_BASE_TITLE
  );
  const prevSessionIdRef = useRef(session?.id ?? null);
  const prevBusyRef = useRef(Boolean(processingTurn || isStreaming));
  const prevSyncTsRef = useRef(lastSyncTimestamp || 0);
  const notificationCopyRef = useRef(notificationCopy);
  notificationCopyRef.current = notificationCopy;
  const sceneTitleRef = useRef(session?.scene_title || '');
  sceneTitleRef.current = session?.scene_title || '';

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
    const turnFinished = isSameSession && prevBusyRef.current && !isBusy;
    const syncAdvanced =
      isSameSession &&
      (lastSyncTimestamp || 0) > 0 &&
      lastSyncTimestamp !== prevSyncTsRef.current &&
      !isBusy;

    const copy = notificationCopyRef.current || {};
    const sceneTitle = String(sceneTitleRef.current || '').trim();

    if (!isSameSession || isBusy || !document.hidden) {
      if (document.title !== baseTitle) {
        document.title = baseTitle;
      }
    } else if (turnFinished || syncAdvanced) {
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
    }

    prevSessionIdRef.current = currentSid;
    prevBusyRef.current = isBusy;
    prevSyncTsRef.current = lastSyncTimestamp || 0;
  }, [
    session?.id,
    processingTurn,
    isStreaming,
    lastSyncTimestamp,
    readyTitle,
    notificationsEnabled,
    notificationPreviews,
  ]);
}

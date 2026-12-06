export function isWebNotificationSupported() {
  return typeof window !== 'undefined' && typeof window.Notification === 'function';
}

export function getNotificationPermission() {
  if (!isWebNotificationSupported()) return 'unsupported';
  return String(window.Notification.permission || 'default');
}

export async function requestNotificationPermission() {
  if (!isWebNotificationSupported()) return 'unsupported';
  if (window.Notification.permission === 'granted') return 'granted';
  if (typeof window.Notification.requestPermission !== 'function') {
    return getNotificationPermission();
  }
  try {
    const result = await window.Notification.requestPermission();
    return String(result || getNotificationPermission());
  } catch {
    return getNotificationPermission();
  }
}

export function sendBackgroundNotification({
  enabled = false,
  previewsEnabled = false,
  title = 'Hikayat',
  genericBody = 'Your scene is ready',
  previewBody = '',
  tag = 'hikayat-bg-notify',
} = {}) {
  if (!enabled) return null;
  if (!isWebNotificationSupported()) return null;
  if (getNotificationPermission() !== 'granted') return null;
  if (typeof document === 'undefined' || document.hidden !== true) return null;

  const cleanPreview = String(previewBody || '').trim();
  const body = Boolean(previewsEnabled) && cleanPreview ? cleanPreview : String(genericBody || 'Hikayat');

  try {
    const notif = new window.Notification(String(title || 'Hikayat'), {
      body,
      tag: String(tag || 'hikayat-bg-notify'),
      icon: '/icon-192.png',
    });
    notif.onclick = () => {
      try {
        if (typeof window !== 'undefined' && typeof window.focus === 'function') {
          window.focus();
        }
      } catch {}
      try {
        if (typeof notif.close === 'function') {
          notif.close();
        }
      } catch {}
    };
    return notif;
  } catch {
    return null;
  }
}

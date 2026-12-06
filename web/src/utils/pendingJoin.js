export const PENDING_JOIN_STORAGE_KEY = 'hikayat_pending_join';

const MAX_JOIN_CODE_LENGTH = 64;

function sanitizeJoinCode(rawCode) {
  if (typeof rawCode !== 'string' && typeof rawCode !== 'number') {
    return null;
  }
  const trimmed = String(rawCode).trim().slice(0, MAX_JOIN_CODE_LENGTH);
  return trimmed || null;
}

/**
 * Read any pending co-op invite code preserved in sessionStorage.
 * @returns {string|null}
 */
export function getPendingJoinCode() {
  if (typeof window === 'undefined' || !window.sessionStorage) {
    return null;
  }
  try {
    return sanitizeJoinCode(window.sessionStorage.getItem(PENDING_JOIN_STORAGE_KEY));
  } catch {
    return null;
  }
}

/**
 * Remove any persisted pending co-op invite code from sessionStorage.
 */
export function clearPendingJoinCode() {
  if (typeof window === 'undefined' || !window.sessionStorage) {
    return;
  }
  try {
    window.sessionStorage.removeItem(PENDING_JOIN_STORAGE_KEY);
  } catch {
    // Ignore storage quota/security errors
  }
}

/**
 * Capture `?join=<code>` on app mount into sessionStorage, strip `join` from the URL
 * while preserving pathname, remaining query parameters, and hash, and return the code.
 * @returns {string|null}
 */
export function capturePendingJoinFromUrl() {
  if (typeof window === 'undefined') {
    return null;
  }
  try {
    const params = new URLSearchParams(window.location.search || '');
    const code = sanitizeJoinCode(params.get('join'));
    if (code) {
      try {
        window.sessionStorage?.setItem(PENDING_JOIN_STORAGE_KEY, code);
      } catch {
        // Ignore storage errors
      }
      params.delete('join');
      const remainingQuery = params.toString();
      const pathname = window.location.pathname || '/';
      const hash = window.location.hash || '';
      const cleanUrl = `${pathname}${remainingQuery ? `?${remainingQuery}` : ''}${hash}`;
      if (window.history?.replaceState) {
        window.history.replaceState(window.history.state, '', cleanUrl);
      }
      return code;
    }
  } catch {
    // Ignore malformed URL errors
  }
  return getPendingJoinCode();
}

/**
 * Build a shareable Web SPA co-op invite URL for a given invite code and origin.
 * @param {string|number|null|undefined} inviteCode
 * @param {string} [baseUrl]
 * @returns {string}
 */
export function buildInviteLink(inviteCode, baseUrl) {
  const fallbackOrigin = typeof window !== 'undefined' ? window.location.origin : '';
  const origin = String(baseUrl || fallbackOrigin || '').trim().replace(/\/+$/, '');
  const cleanCode = sanitizeJoinCode(inviteCode);
  if (!cleanCode) {
    return origin;
  }
  return `${origin}/?join=${encodeURIComponent(cleanCode)}`;
}

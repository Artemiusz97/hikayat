/** @returns {Record<string, string>} */
export const getAuthHeaders = () => {
  /** @type {Record<string, string>} */
  const authHeaders = {};
  try {
    const rawUser = localStorage.getItem('cf_user');
    if (rawUser) {
      const parsed = JSON.parse(rawUser);
      if (parsed && typeof parsed.auth_token === 'string' && parsed.auth_token.trim()) {
        authHeaders['X-Hikayat-Token'] = parsed.auth_token.trim();
      }
    }
  } catch {
    // Ignore storage parse issues
  }
  return authHeaders;
};

/** @returns {string} */
export const createIdempotencyKey = () => {
  if (
    typeof globalThis !== 'undefined' &&
    globalThis.crypto &&
    typeof globalThis.crypto.randomUUID === 'function'
  ) {
    return globalThis.crypto.randomUUID();
  }
  if (
    typeof globalThis !== 'undefined' &&
    globalThis.crypto &&
    typeof globalThis.crypto.getRandomValues === 'function'
  ) {
    const bytes = new Uint8Array(16);
    globalThis.crypto.getRandomValues(bytes);
    bytes[6] = (bytes[6] & 0x0f) | 0x40;
    bytes[8] = (bytes[8] & 0x3f) | 0x80;
    const hex = Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
    return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
  }
  return `hk-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}-${Math.random().toString(36).slice(2, 10)}`;
};

/**
 * Format FastAPI `detail` payloads (string, 422 validation object list, or plain object) cleanly.
 * @param {any} detail
 * @param {string} [fallback]
 * @returns {string}
 */
export const formatApiErrorDetail = (detail, fallback = 'API Error') => {
  if (typeof detail === 'string') {
    return detail.trim() ? detail : fallback;
  }
  if (Array.isArray(detail)) {
    const parts = detail
      .map((item) => {
        if (typeof item === 'string') return item.trim();
        if (item && typeof item === 'object') {
          if (typeof item.msg === 'string' && item.msg.trim()) return item.msg.trim();
          if (typeof item.message === 'string' && item.message.trim()) return item.message.trim();
          try {
            return JSON.stringify(item);
          } catch {
            return '';
          }
        }
        return item == null ? '' : String(item);
      })
      .filter(Boolean);
    return parts.length > 0 ? parts.join('; ') : fallback;
  }
  if (detail && typeof detail === 'object') {
    if (typeof detail.msg === 'string' && detail.msg.trim()) return detail.msg.trim();
    if (typeof detail.message === 'string' && detail.message.trim()) return detail.message.trim();
    try {
      return JSON.stringify(detail);
    } catch {
      return fallback;
    }
  }
  return fallback;
};

/**
 * @param {string} endpoint
 * @param {import('./types').ApiCallOptions} [options]
 * @returns {Promise<any>}
 */
export const apiCall = async (endpoint, options = {}) => {
  const { idempotencyKey, timeout, headers: customHeaders, ...fetchOptions } = options;
  const timeoutMs = timeout || 120000;
  let timedOut = false;
  const controller = new AbortController();
  const id = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);
  const onExternalAbort = () => controller.abort();
  if (options.signal) {
    if (options.signal.aborted) {
      controller.abort();
    } else {
      options.signal.addEventListener('abort', onExternalAbort, { once: true });
    }
  }

  const authHeaders = getAuthHeaders();
  const cleanIdempotencyKey =
    typeof idempotencyKey === 'string' && idempotencyKey.trim()
      ? idempotencyKey.trim()
      : null;

  try {
    const res = await fetch(endpoint, {
      ...fetchOptions,
      signal: controller.signal,
      headers: {
        'Content-Type': 'application/json',
        ...authHeaders,
        ...(cleanIdempotencyKey ? { 'Idempotency-Key': cleanIdempotencyKey } : {}),
        ...customHeaders,
      },
    });
    clearTimeout(id);
    let data;
    try {
      data = await res.json();
    } catch {
      data = { detail: res.statusText || `HTTP ${res.status}` };
    }
    if (!res.ok) {
      if (res.status === 401 && !String(endpoint).startsWith('/api/auth/')) {
        window.dispatchEvent(new CustomEvent('hikayat:auth-expired'));
      }
      const apiError = /** @type {import('./types').ApiError} */ (
        new Error(formatApiErrorDetail(data?.detail, 'API Error'))
      );
      apiError.status = res.status;
      throw apiError;
    }
    return data;
  } catch (error) {
    clearTimeout(id);
    if (error.name === 'AbortError') {
      if (timedOut) {
        console.error(`API Timeout (${timeoutMs}ms) at ${endpoint}`);
        throw new Error(`Request timed out after ${Math.round(timeoutMs / 1000)}s`);
      }
      error.isUserAbort = true;
      throw error;
    }
    console.error(`API Error at ${endpoint}:`, error);
    throw error;
  } finally {
    clearTimeout(id);
    if (options.signal) {
      options.signal.removeEventListener('abort', onExternalAbort);
    }
  }
};

/**
 * Persist up to 4 pinned Quick-Belt consumable keys for the active character.
 * @param {number|string} userId
 * @param {string[]} keys
 * @param {number|string|null} [sessionId]
 * @param {number|string|null} [characterId]
 * @returns {Promise<{ success: boolean, pinned_quick_belt_keys: string[] }>}
 */
export const pinQuickBeltConsumables = (userId, keys, sessionId = null, characterId = null) => {
  const deduped = [];
  const seen = new Set();
  for (const raw of Array.isArray(keys) ? keys : []) {
    const clean = String(raw || '').trim().toLowerCase();
    if (!clean || seen.has(clean)) continue;
    seen.add(clean);
    deduped.push(clean);
    if (deduped.length >= 4) break;
  }
  return apiCall('/api/inventory/quick-belt/pin', {
    method: 'POST',
    body: JSON.stringify({
      user_id: userId,
      keys: deduped,
      session_id: sessionId ?? null,
      character_id: characterId ?? null,
    }),
  });
};

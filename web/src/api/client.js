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
  return `hk-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}-${Math.random().toString(36).slice(2, 10)}`;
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
        new Error(data.detail || 'API Error')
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

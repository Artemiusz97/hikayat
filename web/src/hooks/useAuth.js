import { useState, useCallback, useEffect, useRef } from 'react';
import { apiCall } from '../api/client';
import { clearOfflineChroniclesForUser } from '../utils/offlineChronicleStore';
import { isValidSessionId } from '../utils/session';

const CF_USER_STORAGE_KEY = 'cf_user';

export function normalizeAuthUser(raw, fallbackToken = null) {
  if (!raw || typeof raw !== 'object') return null;
  const rawId = raw.user_id_str ?? raw.user_id;
  if (rawId === null || rawId === undefined || String(rawId).trim() === '') {
    return null;
  }
  const userIdStr = String(rawId).trim();
  const isGuest = Boolean(raw.is_guest);
  const isAdmin = Boolean(raw.is_admin) && !isGuest;
  const username =
    String(raw.username || raw.display_name || '').trim() || `User-${userIdStr.slice(-4)}`;
  const displayName = String(raw.display_name || raw.username || '').trim() || username;
  const token =
    typeof raw.auth_token === 'string' && raw.auth_token.trim()
      ? raw.auth_token.trim()
      : typeof fallbackToken === 'string' && fallbackToken.trim()
        ? fallbackToken.trim()
        : '';

  const normalized = {
    ...raw,
    user_id: userIdStr,
    user_id_str: userIdStr,
    username,
    display_name: displayName,
    is_guest: isGuest,
    is_admin: isAdmin,
  };
  if (token) {
    normalized.auth_token = token;
  } else {
    delete normalized.auth_token;
  }
  return normalized;
}

function readPersistedUser() {
  try {
    const raw = localStorage.getItem(CF_USER_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    const normalized = normalizeAuthUser(parsed);
    if (!normalized || !normalized.auth_token) {
      return null;
    }
    return normalized;
  } catch {
    return null;
  }
}

export const useAuth = () => {
  const [user, setUser] = useState(null);
  const [character, setCharacter] = useState(null);
  const [characters, setCharacters] = useState([]);
  const [characterLoaded, setCharacterLoaded] = useState(false);
  const [loading, setLoading] = useState(true);

  const authEpochRef = useRef(0);
  const fetchAbortRef = useRef(null);
  const charFetchSeqRef = useRef(0);
  const charFetchAbortRef = useRef(null);
  const rosterFetchSeqRef = useRef(0);
  const rosterFetchAbortRef = useRef(null);
  const activeSessionIdRef = useRef(null);
  const userRef = useRef(user);
  userRef.current = user;
  const characterRef = useRef(character);
  characterRef.current = character;

  const cancelAuthFetches = useCallback(() => {
    charFetchSeqRef.current += 1;
    if (charFetchAbortRef.current) {
      try {
        charFetchAbortRef.current.abort();
      } catch {}
      charFetchAbortRef.current = null;
    }
    rosterFetchSeqRef.current += 1;
    if (rosterFetchAbortRef.current) {
      try {
        rosterFetchAbortRef.current.abort();
      } catch {}
      rosterFetchAbortRef.current = null;
    }
    if (fetchAbortRef.current) {
      try {
        fetchAbortRef.current.abort();
      } catch {}
      fetchAbortRef.current = null;
    }
  }, []);

  // Re-hydrate from localStorage on mount and validate token against GET /api/auth/me
  useEffect(() => {
    let cancelled = false;
    const mountEpoch = authEpochRef.current;
    const rawStored = (() => {
      try {
        return localStorage.getItem(CF_USER_STORAGE_KEY);
      } catch {
        return null;
      }
    })();

    if (!rawStored) {
      setLoading(false);
      return undefined;
    }

    const persisted = readPersistedUser();
    if (!persisted) {
      try {
        localStorage.removeItem(CF_USER_STORAGE_KEY);
      } catch {}
      setUser(null);
      setLoading(false);
      return undefined;
    }

    const controller = new AbortController();

    apiCall('/api/auth/me', { signal: controller.signal })
      .then((data) => {
        if (cancelled || controller.signal.aborted || authEpochRef.current !== mountEpoch) return;
        const fresh = normalizeAuthUser(data, persisted.auth_token);
        if (!fresh) {
          try {
            localStorage.removeItem(CF_USER_STORAGE_KEY);
          } catch {}
          setUser(null);
          return;
        }
        try {
          localStorage.setItem(CF_USER_STORAGE_KEY, JSON.stringify(fresh));
        } catch {}
        setUser(fresh);
      })
      .catch((err) => {
        if (
          cancelled ||
          err?.isUserAbort ||
          err?.name === 'AbortError' ||
          controller.signal.aborted ||
          authEpochRef.current !== mountEpoch
        ) {
          return;
        }
        const status = Number(err?.status || 0);
        if (status === 400 || status === 401 || status === 403 || status === 404) {
          try {
            localStorage.removeItem(CF_USER_STORAGE_KEY);
          } catch {}
          if (persisted?.user_id) {
            clearOfflineChroniclesForUser(persisted.user_id).catch(() => {});
          }
          setUser(null);
          setCharacter(null);
          setCharacters([]);
          setCharacterLoaded(false);
        } else {
          // Transient offline/5xx error: keep cached session so guest tokens are not orphaned.
          setUser(persisted);
        }
      })
      .finally(() => {
        if (!cancelled && authEpochRef.current === mountEpoch) {
          setLoading(false);
        }
      });

    return () => {
      cancelled = true;
      controller.abort();
    };
  }, []);

  const userId = user?.user_id;

  const fetchCharacters = useCallback(async (epoch = authEpochRef.current, signal = null) => {
    const curUser = userRef.current;
    if (!curUser || signal?.aborted || epoch !== authEpochRef.current) return;
    const seq = ++rosterFetchSeqRef.current;
    let localAbort = null;
    if (!signal) {
      if (rosterFetchAbortRef.current) {
        try {
          rosterFetchAbortRef.current.abort();
        } catch {}
      }
      localAbort = new AbortController();
      rosterFetchAbortRef.current = localAbort;
    }
    const effSignal = signal || localAbort?.signal;
    try {
      const data = await apiCall(`/api/characters/${curUser.user_id}`, effSignal ? { signal: effSignal } : {});
      if (effSignal?.aborted || epoch !== authEpochRef.current || seq !== rosterFetchSeqRef.current) return;
      const roster = data.characters || [];
      // Keep characters stably ordered by creation ID so their positions never jump when switching
      setCharacters([...roster].sort((a, b) => (a.id || 0) - (b.id || 0)));
    } catch (e) {
      if (e?.name === 'AbortError' || effSignal?.aborted || epoch !== authEpochRef.current || seq !== rosterFetchSeqRef.current) return;
      console.warn('Failed to fetch characters roster');
    } finally {
      if (localAbort && rosterFetchAbortRef.current === localAbort) {
        rosterFetchAbortRef.current = null;
      }
    }
  }, []);

  const fetchActiveCharacter = useCallback(async (epoch = authEpochRef.current, signal = null, explicitSessionId = undefined) => {
    const curUser = userRef.current;
    if (!curUser || signal?.aborted || epoch !== authEpochRef.current) return;
    const seq = ++charFetchSeqRef.current;
    let localAbort = null;
    if (!signal) {
      if (charFetchAbortRef.current) {
        try {
          charFetchAbortRef.current.abort();
        } catch {}
      }
      localAbort = new AbortController();
      charFetchAbortRef.current = localAbort;
    }
    const effSignal = signal || localAbort?.signal;
    const effSessionId = explicitSessionId !== undefined ? explicitSessionId : activeSessionIdRef.current;
    const sessionQuery = isValidSessionId(effSessionId)
      ? `?session_id=${encodeURIComponent(String(effSessionId))}`
      : '';
    let wasAborted = false;
    try {
      const data = await apiCall(`/api/character/${curUser.user_id}${sessionQuery}`, effSignal ? { signal: effSignal } : {});
      if (effSignal?.aborted || epoch !== authEpochRef.current || seq !== charFetchSeqRef.current) {
        wasAborted = true;
        return;
      }
      if (data && data.character) {
        const canonicalId = data.character.user_id_str || String(data.character.user_id);
        if (userRef.current && userRef.current.user_id !== canonicalId) {
          const updatedUser = normalizeAuthUser(
            { ...userRef.current, user_id: canonicalId, user_id_str: canonicalId },
            userRef.current.auth_token
          );
          if (updatedUser) {
            try {
              localStorage.setItem(CF_USER_STORAGE_KEY, JSON.stringify(updatedUser));
            } catch {}
            setUser(updatedUser);
          }
        }
        setCharacter({
          ...data.character,
          user_id: canonicalId,
          combat_attributes: data.combat_attributes,
          macc_pct: data.macc_pct,
          spell_crit_pct: data.spell_crit_pct,
          inventory_capacity: data.inventory_capacity,
          used_inventory_slots: data.used_inventory_slots,
          learned_spells: data.learned_spells,
          pinned_spells: data.pinned_spells,
          active_keystones: data.active_keystones,
          active_consumable_buffs: data.active_consumable_buffs,
          medium_loop_state: data.medium_loop_state,
          can_reattune_legacy_aether: data.can_reattune_legacy_aether,
          equipment: data.equipment,
          stat_names: data.stat_names,
          stat_effects: data.stat_effects,
        });
      } else {
        setCharacter(null);
      }
    } catch (e) {
      if (e?.name === 'AbortError' || e?.isUserAbort || effSignal?.aborted || epoch !== authEpochRef.current || seq !== charFetchSeqRef.current) {
        wasAborted = true;
        return;
      }
      setCharacter(null);
    } finally {
      if (localAbort && charFetchAbortRef.current === localAbort) {
        charFetchAbortRef.current = null;
      }
      if (!wasAborted && !effSignal?.aborted && epoch === authEpochRef.current && seq === charFetchSeqRef.current) {
        setCharacterLoaded(true);
      }
    }
  }, []);

  useEffect(() => {
    if (!userId) {
      setCharacter(null);
      setCharacters([]);
      setCharacterLoaded(false);
      return undefined;
    }
    setCharacterLoaded(false);
    if (fetchAbortRef.current) {
      fetchAbortRef.current.abort();
    }
    const controller = new AbortController();
    fetchAbortRef.current = controller;
    const epoch = authEpochRef.current;
    fetchCharacters(epoch, controller.signal);
    fetchActiveCharacter(epoch, controller.signal);
    return () => {
      controller.abort();
      if (fetchAbortRef.current === controller) {
        fetchAbortRef.current = null;
      }
    };
  }, [userId, fetchCharacters, fetchActiveCharacter]);

  const commitAuthenticatedUser = useCallback((rawUser, { preserveCharacters = false } = {}) => {
    const fallbackTok = preserveCharacters ? userRef.current?.auth_token : null;
    const normalized = normalizeAuthUser(rawUser, fallbackTok);
    if (!normalized) return null;
    try {
      localStorage.setItem(CF_USER_STORAGE_KEY, JSON.stringify(normalized));
    } catch {}
    userRef.current = normalized;
    setUser(normalized);
    return normalized;
  }, []);

  const loginGuest = useCallback(async (displayName = '') => {
    const cleanName = (displayName || '').trim();
    const loginEpoch = ++authEpochRef.current;
    cancelAuthFetches();
    const data = await apiCall('/api/auth/guest', {
      method: 'POST',
      body: JSON.stringify({ guest_name: cleanName, display_name: cleanName }),
    });
    if (authEpochRef.current !== loginEpoch) {
      return null;
    }
    return commitAuthenticatedUser({
      ...data,
      username: data.username || data.display_name || cleanName || 'Guest',
      display_name: data.display_name || data.username || cleanName || 'Guest',
      is_guest: true,
    });
  }, [cancelAuthFetches, commitAuthenticatedUser]);

  const loginAccount = useCallback(async (username, password) => {
    const cleanUsername = String(username || '').trim();
    const loginEpoch = ++authEpochRef.current;
    cancelAuthFetches();
    const data = await apiCall('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ username: cleanUsername, password }),
    });
    if (authEpochRef.current !== loginEpoch) {
      return null;
    }
    return commitAuthenticatedUser(data);
  }, [cancelAuthFetches, commitAuthenticatedUser]);

  const registerAccount = useCallback(async ({ username, password, displayName = '', inviteCode = '' }) => {
    const cleanUsername = String(username || '').trim();
    const cleanDisplay = String(displayName || '').trim();
    const cleanInvite = String(inviteCode || '').trim();
    const loginEpoch = ++authEpochRef.current;
    cancelAuthFetches();
    const payload = {
      username: cleanUsername,
      password,
    };
    if (cleanDisplay) payload.display_name = cleanDisplay;
    if (cleanInvite) payload.invite_code = cleanInvite;

    const data = await apiCall('/api/auth/register', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
    if (authEpochRef.current !== loginEpoch) {
      return null;
    }
    return commitAuthenticatedUser(data);
  }, [cancelAuthFetches, commitAuthenticatedUser]);

  const upgradeGuest = useCallback(async ({ username, password, displayName = '', inviteCode = '' }) => {
    const cleanUsername = String(username || '').trim();
    const cleanDisplay = String(displayName || '').trim();
    const cleanInvite = String(inviteCode || '').trim();
    const reqEpoch = authEpochRef.current;
    const payload = {
      username: cleanUsername,
      password,
    };
    if (cleanDisplay) payload.display_name = cleanDisplay;
    if (cleanInvite) payload.invite_code = cleanInvite;

    const data = await apiCall('/api/auth/upgrade-guest', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
    if (authEpochRef.current !== reqEpoch || !userRef.current) {
      return null;
    }
    return commitAuthenticatedUser(data, { preserveCharacters: true });
  }, [commitAuthenticatedUser]);

  const updateProfile = useCallback(async (displayName) => {
    const cleanDisplay = String(displayName || '').trim();
    const reqEpoch = authEpochRef.current;
    const data = await apiCall('/api/auth/profile', {
      method: 'PATCH',
      body: JSON.stringify({ display_name: cleanDisplay }),
    });
    if (authEpochRef.current !== reqEpoch || !userRef.current) {
      return null;
    }
    return commitAuthenticatedUser(data, { preserveCharacters: true });
  }, [commitAuthenticatedUser]);

  const changePassword = useCallback(async (currentPassword, newPassword) => {
    const reqEpoch = authEpochRef.current;
    const data = await apiCall('/api/auth/change-password', {
      method: 'POST',
      body: JSON.stringify({
        current_password: currentPassword,
        new_password: newPassword,
      }),
    });
    if (authEpochRef.current !== reqEpoch || !userRef.current) {
      return null;
    }
    return commitAuthenticatedUser(data, { preserveCharacters: true });
  }, [commitAuthenticatedUser]);

  const logout = useCallback(() => {
    const prevUserId = userRef.current?.user_id || readPersistedUser()?.user_id || null;
    if (prevUserId) {
      clearOfflineChroniclesForUser(prevUserId).catch(() => {});
    }
    const hadStored = (() => {
      try {
        return Boolean(localStorage.getItem(CF_USER_STORAGE_KEY));
      } catch {
        return false;
      }
    })();
    if (!userRef.current && !hadStored) {
      setCharacter(null);
      setCharacters([]);
      setCharacterLoaded(false);
      return;
    }
    authEpochRef.current += 1;
    cancelAuthFetches();
    activeSessionIdRef.current = null;
    try {
      localStorage.removeItem(CF_USER_STORAGE_KEY);
    } catch {}
    userRef.current = null;
    setUser(null);
    setCharacter(null);
    setCharacters([]);
    setCharacterLoaded(false);
  }, [cancelAuthFetches]);

  const deleteAccount = useCallback(async (password = null) => {
    const payload = password != null ? { password } : {};
    const res = await apiCall('/api/auth/account', {
      method: 'DELETE',
      body: JSON.stringify(payload),
    });
    logout();
    return res;
  }, [logout]);

  // Track active session id emitted by useGameSession so character refreshes stay session-scoped
  useEffect(() => {
    const handleActiveSessionChange = (event) => {
      const nextSid = event?.detail?.sessionId;
      activeSessionIdRef.current = isValidSessionId(nextSid) ? nextSid : null;
    };
    window.addEventListener('hikayat:active-session-change', handleActiveSessionChange);
    return () => window.removeEventListener('hikayat:active-session-change', handleActiveSessionChange);
  }, []);

  // Global 401 listener from non-auth API calls
  useEffect(() => {
    const handleExpired = () => logout();
    window.addEventListener('hikayat:auth-expired', handleExpired);
    return () => window.removeEventListener('hikayat:auth-expired', handleExpired);
  }, [logout]);

  // Multi-tab sync via browser storage events
  useEffect(() => {
    const handleStorage = (event) => {
      if (event.key !== CF_USER_STORAGE_KEY && event.key !== null) {
        return;
      }
      if (!event.newValue) {
        const clearedUid = userRef.current?.user_id;
        if (clearedUid) {
          clearOfflineChroniclesForUser(clearedUid).catch(() => {});
        }
        if (!userRef.current) return;
        authEpochRef.current += 1;
        cancelAuthFetches();
        userRef.current = null;
        setUser(null);
        setCharacter(null);
        setCharacters([]);
        setCharacterLoaded(false);
        setLoading(false);
        return;
      }

      let parsed = null;
      try {
        parsed = JSON.parse(event.newValue);
      } catch {
        parsed = null;
      }
      const next = normalizeAuthUser(parsed);
      if (!next || !next.auth_token) {
        const clearedUid = userRef.current?.user_id;
        if (clearedUid) {
          clearOfflineChroniclesForUser(clearedUid).catch(() => {});
        }
        if (!userRef.current) return;
        authEpochRef.current += 1;
        cancelAuthFetches();
        userRef.current = null;
        setUser(null);
        setCharacter(null);
        setCharacters([]);
        setCharacterLoaded(false);
        setLoading(false);
        return;
      }

      const prev = userRef.current;
      if (prev && String(prev.user_id) === String(next.user_id)) {
        const samePayload =
          prev.auth_token === next.auth_token &&
          prev.token_version === next.token_version &&
          prev.display_name === next.display_name &&
          prev.username === next.username &&
          Boolean(prev.is_guest) === Boolean(next.is_guest) &&
          Boolean(prev.is_admin) === Boolean(next.is_admin);
        if (!samePayload) {
          userRef.current = next;
          setUser(next);
        }
        return;
      }

      authEpochRef.current += 1;
      cancelAuthFetches();
      activeSessionIdRef.current = null;
      userRef.current = next;
      setCharacter(null);
      setCharacters([]);
      setCharacterLoaded(false);
      setUser(next);
      setLoading(false);
    };

    window.addEventListener('storage', handleStorage);
    return () => window.removeEventListener('storage', handleStorage);
  }, [cancelAuthFetches]);

  const allocateStatPoint = async (
    stat,
    { confirmApex = false, sessionId = undefined, characterId = undefined } = {}
  ) => {
    const curUser = userRef.current;
    if (!curUser?.user_id) return null;
    const effSessionId = sessionId !== undefined ? sessionId : activeSessionIdRef.current;
    const effCharacterId = characterId !== undefined ? characterId : characterRef.current?.id;
    const res = await apiCall('/api/character/allocate', {
      method: 'POST',
      body: JSON.stringify({
        user_id: curUser.user_id,
        stat,
        confirm_apex: Boolean(confirmApex),
        ...(isValidSessionId(effSessionId) ? { session_id: Number(effSessionId) } : {}),
        ...(effCharacterId ? { character_id: Number(effCharacterId) } : {}),
      }),
    });
    await fetchActiveCharacter();
    return res;
  };

  const respecAttributes = async (sessionId = undefined, characterId = undefined) => {
    const curUser = userRef.current;
    if (!curUser?.user_id) return null;
    const effSessionId = sessionId !== undefined ? sessionId : activeSessionIdRef.current;
    const effCharacterId = characterId !== undefined ? characterId : characterRef.current?.id;
    const res = await apiCall('/api/character/respec', {
      method: 'POST',
      body: JSON.stringify({
        user_id: curUser.user_id,
        ...(isValidSessionId(effSessionId) ? { session_id: Number(effSessionId) } : {}),
        ...(effCharacterId ? { character_id: Number(effCharacterId) } : {}),
      }),
    });
    await fetchActiveCharacter();
    return res;
  };

  const createCharacter = async (nameOrPayload, class_name) => {
    if (!user?.user_id) return null;
    const payload =
      typeof nameOrPayload === 'object' && nameOrPayload !== null
        ? { user_id: user.user_id, ...nameOrPayload }
        : { user_id: user.user_id, name: nameOrPayload, char_class: class_name || 'Warrior' };
    const res = await apiCall('/api/character/create', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
    activeSessionIdRef.current = null;
    await fetchCharacters();
    await fetchActiveCharacter(authEpochRef.current, null, null);
    return res;
  };

  const switchCharacter = async (charId) => {
    if (!user?.user_id) return null;
    const res = await apiCall('/api/character/switch', {
      method: 'POST',
      body: JSON.stringify({ user_id: user.user_id, character_id: charId }),
    });
    activeSessionIdRef.current = null;
    await fetchCharacters();
    await fetchActiveCharacter(authEpochRef.current, null, null);
    return res;
  };

  const deleteCharacter = async (characterId) => {
    if (!user || !characterId) return null;
    const res = await apiCall(`/api/character/${user.user_id}/${characterId}`, {
      method: 'DELETE',
    });
    activeSessionIdRef.current = null;
    await fetchCharacters();
    await fetchActiveCharacter(authEpochRef.current, null, null);
    return res;
  };

  const refreshCharacter = useCallback((sessionId = undefined) => {
    const normalizedSid =
      sessionId === null ? null : isValidSessionId(sessionId) ? sessionId : undefined;
    return fetchActiveCharacter(authEpochRef.current, null, normalizedSid);
  }, [fetchActiveCharacter]);
  const refreshCharacters = useCallback(() => fetchCharacters(), [fetchCharacters]);

  return {
    user,
    character,
    characters,
    characterLoaded,
    loading,
    loginGuest,
    loginAccount,
    registerAccount,
    upgradeGuest,
    updateProfile,
    changePassword,
    deleteAccount,
    logout,
    createCharacter,
    switchCharacter,
    deleteCharacter,
    allocateStatPoint,
    respecAttributes,
    refreshCharacter,
    refreshCharacters,
  };
};

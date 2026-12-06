import { useCallback, useEffect, useRef, useState } from 'react';

export const DRAFT_KEY_PREFIX = 'hikayat_draft_v1_';
export const DRAFT_INDEX_KEY = 'hikayat_draft_v1_index';
export const HISTORY_KEY_PREFIX = 'hikayat_custom_history_v1_';
export const MAX_DRAFT_SESSIONS = 20;
export const MAX_CUSTOM_HISTORY = 15;

const safeStorageGet = (key) => {
  try {
    return typeof localStorage !== 'undefined' ? localStorage.getItem(key) : null;
  } catch {
    return null;
  }
};

const safeStorageSet = (key, val) => {
  try {
    if (typeof localStorage !== 'undefined') {
      localStorage.setItem(key, val);
    }
  } catch {
    // ignore storage quota/privacy failures
  }
};

const safeStorageRemove = (key) => {
  try {
    if (typeof localStorage !== 'undefined') {
      localStorage.removeItem(key);
    }
  } catch {
    // ignore
  }
};

const readDraftIndex = () => {
  const raw = safeStorageGet(DRAFT_INDEX_KEY);
  if (!raw) return [];
  try {
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed.map(String).filter(Boolean) : [];
  } catch {
    return [];
  }
};

const writeDraftIndex = (ids) => {
  safeStorageSet(DRAFT_INDEX_KEY, JSON.stringify(ids.slice(-MAX_DRAFT_SESSIONS)));
};

const saveSessionDraft = (sessionId, text) => {
  if (sessionId === null || sessionId === undefined || sessionId === '') return;
  const sidKey = String(sessionId);
  const storageKey = `${DRAFT_KEY_PREFIX}${sidKey}`;
  const currentIdx = readDraftIndex().filter((id) => id !== sidKey);

  if (!text) {
    safeStorageRemove(storageKey);
    writeDraftIndex(currentIdx);
    return;
  }

  currentIdx.push(sidKey);
  while (currentIdx.length > MAX_DRAFT_SESSIONS) {
    const evictedId = currentIdx.shift();
    if (evictedId) {
      safeStorageRemove(`${DRAFT_KEY_PREFIX}${evictedId}`);
    }
  }
  safeStorageSet(storageKey, String(text));
  writeDraftIndex(currentIdx);
};

const loadSessionDraft = (sessionId) => {
  if (sessionId === null || sessionId === undefined || sessionId === '') return '';
  return safeStorageGet(`${DRAFT_KEY_PREFIX}${String(sessionId)}`) || '';
};

const loadSessionHistory = (sessionId) => {
  if (sessionId === null || sessionId === undefined || sessionId === '') return [];
  const raw = safeStorageGet(`${HISTORY_KEY_PREFIX}${String(sessionId)}`);
  if (!raw) return [];
  try {
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed)
      ? parsed.map(String).filter((s) => s.trim().length > 0).slice(0, MAX_CUSTOM_HISTORY)
      : [];
  } catch {
    return [];
  }
};

const saveSessionHistory = (sessionId, items) => {
  if (sessionId === null || sessionId === undefined || sessionId === '') return;
  safeStorageSet(
    `${HISTORY_KEY_PREFIX}${String(sessionId)}`,
    JSON.stringify(items.slice(0, MAX_CUSTOM_HISTORY))
  );
};

export function useCustomActionDraft(sessionId) {
  const sidKey =
    sessionId !== null && sessionId !== undefined && sessionId !== '' ? String(sessionId) : null;

  const [value, setValueState] = useState(() => loadSessionDraft(sidKey));
  const [history, setHistory] = useState(() => loadSessionHistory(sidKey));
  const [historyCursor, setHistoryCursor] = useState(-1);
  const stashedDraftRef = useRef('');
  const prevSidRef = useRef(sidKey);

  useEffect(() => {
    if (prevSidRef.current === sidKey) return;
    prevSidRef.current = sidKey;
    setValueState(loadSessionDraft(sidKey));
    setHistory(loadSessionHistory(sidKey));
    setHistoryCursor(-1);
    stashedDraftRef.current = '';
  }, [sidKey]);

  const setValue = useCallback(
    (nextVal) => {
      const text = String(nextVal ?? '');
      setValueState(text);
      setHistoryCursor(-1);
      saveSessionDraft(sidKey, text);
    },
    [sidKey]
  );

  const clearDraft = useCallback(() => {
    setValueState('');
    setHistoryCursor(-1);
    stashedDraftRef.current = '';
    saveSessionDraft(sidKey, '');
  }, [sidKey]);

  const commitSubmitted = useCallback(
    (submittedText) => {
      const clean = String(submittedText || '').trim();
      setValueState('');
      setHistoryCursor(-1);
      stashedDraftRef.current = '';
      saveSessionDraft(sidKey, '');
      if (!clean) return;
      setHistory((prev) => {
        const next = prev[0] === clean ? prev : [clean, ...prev].slice(0, MAX_CUSTOM_HISTORY);
        saveSessionHistory(sidKey, next);
        return next;
      });
    },
    [sidKey]
  );

  const handleKeyDown = useCallback(
    (e) => {
      if (
        e.isComposing ||
        e.nativeEvent?.isComposing ||
        e.keyCode === 229 ||
        e.nativeEvent?.keyCode === 229
      ) {
        return;
      }
      if (history.length === 0) return;

      if (e.key === 'ArrowUp') {
        if (historyCursor === -1) {
          if (value !== '') return;
          e.preventDefault();
          stashedDraftRef.current = '';
          setHistoryCursor(0);
          setValueState(history[0]);
        } else {
          e.preventDefault();
          const nextCursor = Math.min(history.length - 1, historyCursor + 1);
          setHistoryCursor(nextCursor);
          setValueState(history[nextCursor]);
        }
      } else if (e.key === 'ArrowDown' && historyCursor >= 0) {
        e.preventDefault();
        if (historyCursor === 0) {
          setHistoryCursor(-1);
          setValueState(stashedDraftRef.current);
        } else {
          const nextCursor = historyCursor - 1;
          setHistoryCursor(nextCursor);
          setValueState(history[nextCursor]);
        }
      }
    },
    [history, historyCursor, value]
  );

  return {
    value,
    setValue,
    clearDraft,
    commitSubmitted,
    handleKeyDown,
    history,
  };
}

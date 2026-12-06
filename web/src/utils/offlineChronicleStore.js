import { sanitizeProseForMarkdown } from './chronicleExport';

const DB_NAME = 'hikayat_offline_chronicles_v1';
const DB_VERSION = 1;
const STORE_NAME = 'chronicles';
const USER_INDEX = 'by_user_id';
const MAX_HISTORY_ENTRIES = 120;

export const MAX_OFFLINE_CHRONICLES_PER_USER = 10;

let shareModeOfflineDisabled = false;
let dbPromise = null;

function getIndexedDbApi() {
  if (typeof globalThis !== 'undefined' && globalThis.indexedDB) {
    return globalThis.indexedDB;
  }
  if (typeof window !== 'undefined' && window.indexedDB) {
    return window.indexedDB;
  }
  return null;
}

export function isOfflineStoreSupported() {
  const idb = getIndexedDbApi();
  return Boolean(idb && typeof idb.open === 'function');
}

export function setShareModeOfflineDisabled(disabled) {
  shareModeOfflineDisabled = Boolean(disabled);
}

export function isShareModeOfflineDisabled() {
  return shareModeOfflineDisabled;
}

function makeRecordKey(userId, sessionId) {
  return `${String(userId)}:${String(sessionId)}`;
}

function requestToPromise(req) {
  return new Promise((resolve, reject) => {
    if (!req) {
      resolve(undefined);
      return;
    }
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error || new Error('IndexedDB request failed'));
  });
}

function openOfflineDb() {
  const idb = getIndexedDbApi();
  if (!idb || typeof idb.open !== 'function') {
    return Promise.resolve(null);
  }
  if (dbPromise) return dbPromise;

  dbPromise = new Promise((resolve) => {
    try {
      const req = idb.open(DB_NAME, DB_VERSION);
      req.onupgradeneeded = () => {
        const database = req.result;
        let store;
        if (!database.objectStoreNames.contains(STORE_NAME)) {
          store = database.createObjectStore(STORE_NAME, { keyPath: 'key' });
        } else if (req.transaction) {
          store = req.transaction.objectStore(STORE_NAME);
        }
        if (store && !store.indexNames.contains(USER_INDEX)) {
          store.createIndex(USER_INDEX, 'user_id', { unique: false });
        }
      };
      req.onsuccess = () => {
        const database = req.result;
        if (database && typeof database === 'object') {
          database.onversionchange = () => {
            try {
              database.close();
            } catch {}
            dbPromise = null;
          };
        }
        resolve(database);
      };
      req.onerror = () => {
        dbPromise = null;
        resolve(null);
      };
      req.onblocked = () => {
        dbPromise = null;
        resolve(null);
      };
    } catch {
      dbPromise = null;
      resolve(null);
    }
  });

  return dbPromise;
}

function sanitizeHistoryEntryForCache(entry) {
  if (typeof entry === 'string') {
    const clean = sanitizeProseForMarkdown(entry);
    return clean || null;
  }
  if (!entry || typeof entry !== 'object') return null;

  let outcome = entry.outcome;
  if (typeof outcome === 'string') {
    outcome = { narrative: outcome };
  }
  const outcomeObj = outcome && typeof outcome === 'object' ? outcome : {};

  if (entry.type === 'scene') {
    return {
      type: 'scene',
      scene_title: sanitizeProseForMarkdown(entry.scene_title || ''),
      next_narrative: sanitizeProseForMarkdown(entry.next_narrative || entry.narrative || ''),
      current_day: entry.current_day ?? null,
      formatted_time: entry.formatted_time || '',
      current_location: entry.current_location || '',
    };
  }

  const cleanOutcome = sanitizeProseForMarkdown(
    entry.outcome_narrative ||
      outcomeObj.outcome_narrative ||
      (!entry.next_narrative ? outcomeObj.narrative || entry.narrative || '' : '')
  );
  const cleanNext = sanitizeProseForMarkdown(entry.next_narrative || outcomeObj.next_narrative || '');

  return {
    type: entry.type || 'turn',
    scene_title: sanitizeProseForMarkdown(entry.scene_title || outcomeObj.scene_title || ''),
    label: sanitizeProseForMarkdown(entry.label || entry.summary || ''),
    actor_name: sanitizeProseForMarkdown(entry.actor_name || entry.player_name || ''),
    outcome_narrative: cleanOutcome,
    next_narrative: cleanNext,
    current_day: entry.current_day ?? null,
    formatted_time: entry.formatted_time || '',
    current_location: entry.current_location || '',
    stat: entry.stat || outcomeObj.stat || null,
    tier: entry.tier || entry.check_tier || outcomeObj.check_tier || null,
    tier_label: entry.tier_label || outcomeObj.tier_label || null,
  };
}

/**
 * @param {any} session
 * @param {{ userId?: string | number | null, character?: any, updatedAt?: number | null }} [options]
 */
export function sanitizeSessionForOfflineCache(session, { userId = null, character = null, updatedAt = null } = {}) {
  if (userId == null || String(userId).trim() === '') return null;
  if (!session || typeof session !== 'object') return null;
  if (session.id == null || session.id === '' || session.id === 'embarking') return null;

  const uidStr = String(userId).trim();
  const rawHist = Array.isArray(session.history) ? session.history : [];
  const trimmedHist = rawHist
    .slice(-MAX_HISTORY_ENTRIES)
    .map(sanitizeHistoryEntryForCache)
    .filter(Boolean);

  const cleanNarrative = sanitizeProseForMarkdown(session.narrative || '');
  if (!cleanNarrative && trimmedHist.length === 0) {
    return null;
  }

  const charSummary =
    character && typeof character === 'object' && character.name
      ? {
          name: sanitizeProseForMarkdown(character.name),
          level: character.level ?? null,
          char_class: character.char_class || '',
        }
      : null;

  const ts = Number.isFinite(Number(updatedAt)) ? Number(updatedAt) : Date.now();
  const charName =
    charSummary?.name ||
    sanitizeProseForMarkdown(session.character_name || session.character?.name || '');

  return {
    key: makeRecordKey(uidStr, session.id),
    user_id: uidStr,
    id: session.id,
    scene_title: sanitizeProseForMarkdown(session.scene_title || '') || 'Hikayat Chronicle',
    scenario: String(session.scenario || 'fantasy'),
    scenario_display_name: sanitizeProseForMarkdown(session.scenario_display_name || ''),
    character_name: charName,
    character: charSummary,
    current_location: sanitizeProseForMarkdown(session.current_location || ''),
    current_day: session.current_day ?? 1,
    current_minute: session.current_minute ?? null,
    formatted_time: String(session.formatted_time || ''),
    turn_count:
      Number.isFinite(Number(session.turn_count)) && Number(session.turn_count) >= 0
        ? Math.floor(Number(session.turn_count))
        : trimmedHist.filter((e) => e && typeof e === 'object' && e.type !== 'scene').length,
    narration_language: String(session.narration_language || session.language || 'en'),
    updated_at: ts,
    narrative: cleanNarrative,
    history: trimmedHist,
  };
}

async function queryUserRecords(store, userId) {
  const uidStr = String(userId);
  if (typeof store.index === 'function' && store.indexNames?.contains(USER_INDEX)) {
    const rows = await requestToPromise(store.index(USER_INDEX).getAll(uidStr));
    return Array.isArray(rows) ? rows.filter((r) => r && String(r.user_id) === uidStr) : [];
  }
  const allRows = await requestToPromise(store.getAll());
  return Array.isArray(allRows) ? allRows.filter((r) => r && String(r.user_id) === uidStr) : [];
}

/**
 * @param {string | number} userId
 * @param {any} session
 * @param {{ character?: any, isShareMode?: boolean, updatedAt?: number | null }} [options]
 * @returns {Promise<boolean>}
 */
export async function saveOfflineChronicle(userId, session, options = {}) {
  const { character = null, isShareMode = false, updatedAt = null } = options || {};
  if (shareModeOfflineDisabled || isShareMode) {
    return false;
  }
  const record = sanitizeSessionForOfflineCache(session, { userId, character, updatedAt });
  if (!record) return false;

  const database = await openOfflineDb();
  if (!database) return false;

  try {
    return await new Promise((resolve) => {
      const tx = database.transaction(STORE_NAME, 'readwrite');
      const store = tx.objectStore(STORE_NAME);
      let wrote = false;

      tx.oncomplete = () => resolve(wrote);
      tx.onerror = () => resolve(false);
      tx.onabort = () => resolve(false);

      const putReq = store.put(record);
      putReq.onsuccess = async () => {
        wrote = true;
        try {
          const userRecords = await queryUserRecords(store, record.user_id);
          if (userRecords.length > MAX_OFFLINE_CHRONICLES_PER_USER) {
            userRecords.sort((a, b) => (Number(b.updated_at) || 0) - (Number(a.updated_at) || 0));
            const stale = userRecords.slice(MAX_OFFLINE_CHRONICLES_PER_USER);
            for (const oldRec of stale) {
              if (oldRec?.key) {
                store.delete(oldRec.key);
              }
            }
          }
        } catch {}
      };
    });
  } catch {
    return false;
  }
}

export async function listOfflineChronicles(userId) {
  if (userId == null || String(userId).trim() === '') return [];
  const database = await openOfflineDb();
  if (!database) return [];

  try {
    const tx = database.transaction(STORE_NAME, 'readonly');
    const store = tx.objectStore(STORE_NAME);
    const rows = await queryUserRecords(store, String(userId).trim());
    return rows.sort((a, b) => (Number(b?.updated_at) || 0) - (Number(a?.updated_at) || 0));
  } catch {
    return [];
  }
}

export async function getOfflineChronicle(userId, sessionId) {
  if (userId == null || String(userId).trim() === '' || sessionId == null || sessionId === '') {
    return null;
  }
  const database = await openOfflineDb();
  if (!database) return null;

  try {
    const tx = database.transaction(STORE_NAME, 'readonly');
    const store = tx.objectStore(STORE_NAME);
    const row = await requestToPromise(store.get(makeRecordKey(String(userId).trim(), sessionId)));
    if (!row || String(row.user_id) !== String(userId).trim()) return null;
    return row;
  } catch {
    return null;
  }
}

export async function deleteOfflineChronicle(userId, sessionId) {
  if (userId == null || String(userId).trim() === '' || sessionId == null || sessionId === '') {
    return false;
  }
  const database = await openOfflineDb();
  if (!database) return false;

  try {
    return await new Promise((resolve) => {
      const tx = database.transaction(STORE_NAME, 'readwrite');
      const store = tx.objectStore(STORE_NAME);
      tx.oncomplete = () => resolve(true);
      tx.onerror = () => resolve(false);
      tx.onabort = () => resolve(false);
      store.delete(makeRecordKey(String(userId).trim(), sessionId));
    });
  } catch {
    return false;
  }
}

export async function clearOfflineChroniclesForUser(userId) {
  if (userId == null || String(userId).trim() === '') return 0;
  const uidStr = String(userId).trim();
  const database = await openOfflineDb();
  if (!database) return 0;

  try {
    return await new Promise((resolve) => {
      const tx = database.transaction(STORE_NAME, 'readwrite');
      const store = tx.objectStore(STORE_NAME);
      let deletedCount = 0;

      tx.oncomplete = () => resolve(deletedCount);
      tx.onerror = () => resolve(0);
      tx.onabort = () => resolve(0);

      queryUserRecords(store, uidStr)
        .then((rows) => {
          for (const row of rows) {
            if (row?.key) {
              store.delete(row.key);
              deletedCount += 1;
            }
          }
        })
        .catch(() => {});
    });
  } catch {
    return 0;
  }
}

export async function _resetOfflineStoreForTests() {
  shareModeOfflineDisabled = false;
  if (dbPromise) {
    try {
      const dbInst = await dbPromise;
      dbInst?.close?.();
    } catch {}
  }
  dbPromise = null;
}

import { sanitizeProseForMarkdown } from './chronicleExport';

export const SPEECH_LANG_CODES = ['en', 'pl', 'ms', 'de', 'zh'];

const LANG_PREFIX_PREFERENCES = {
  en: ['en-us', 'en-gb', 'en-au', 'en'],
  pl: ['pl-pl', 'pl'],
  ms: ['ms-my', 'ms', 'id-id', 'id'],
  de: ['de-de', 'de-at', 'de-ch', 'de'],
  zh: ['zh-cn', 'zh-tw', 'zh-hk', 'zh'],
};

let playbackToken = 0;
let activeState = {
  speakingTurnId: null,
  isSpeaking: false,
  isPaused: false,
  isQueueMode: false,
};

const stateListeners = new Set();

function emitState() {
  const snapshot = { ...activeState };
  for (const listener of stateListeners) {
    try {
      listener(snapshot);
    } catch {}
  }
}

function setSpeechState(patch) {
  activeState = { ...activeState, ...patch };
  emitState();
}

export function getSpeechState() {
  return { ...activeState };
}

export function subscribeSpeechState(listener) {
  if (typeof listener !== 'function') return () => {};
  stateListeners.add(listener);
  return () => stateListeners.delete(listener);
}

export function isSpeechSupported() {
  if (typeof window === 'undefined') return false;
  return (
    Boolean(window.speechSynthesis) &&
    typeof window.speechSynthesis.speak === 'function' &&
    typeof window.SpeechSynthesisUtterance === 'function'
  );
}

export function normalizeSpeechLangCode(langCode) {
  const raw = String(langCode || 'en').trim().toLowerCase().replace('_', '-');
  if (!raw) return 'en';
  const primary = raw.split('-')[0];
  if (primary === 'id') return 'ms';
  return SPEECH_LANG_CODES.includes(primary) ? primary : primary;
}

export function getVoiceLanguageGroup(voiceLang) {
  const norm = String(voiceLang || '').trim().toLowerCase().replace('_', '-');
  const primary = norm.split('-')[0];
  if (primary === 'id') return 'ms';
  return SPEECH_LANG_CODES.includes(primary) ? primary : 'other';
}

export function getAvailableVoices() {
  if (!isSpeechSupported() || typeof window.speechSynthesis.getVoices !== 'function') {
    return [];
  }
  try {
    const list = window.speechSynthesis.getVoices();
    return Array.isArray(list) ? list : [];
  } catch {
    return [];
  }
}

export function subscribeVoices(listener) {
  if (typeof listener !== 'function' || !isSpeechSupported()) return () => {};
  const synth = window.speechSynthesis;
  if (typeof synth.addEventListener === 'function') {
    synth.addEventListener('voiceschanged', listener);
    return () => synth.removeEventListener('voiceschanged', listener);
  }
  return () => {};
}

export function selectBestVoice(voices, langCode = 'en', preferredVoiceUri = '') {
  const list = Array.isArray(voices) ? voices.filter(Boolean) : [];
  if (list.length === 0) return null;

  const pinned = String(preferredVoiceUri || '').trim();
  if (pinned) {
    const pinnedMatch = list.find(
      (v) => String(v.voiceURI || '') === pinned || String(v.name || '') === pinned
    );
    if (pinnedMatch) return pinnedMatch;
  }

  const rawLang = String(langCode || 'en').trim().toLowerCase().replace('_', '-');
  const baseLang = normalizeSpeechLangCode(rawLang);
  const prefs = LANG_PREFIX_PREFERENCES[baseLang] || [rawLang, baseLang];

  for (const pref of prefs) {
    const exactLocal = list.find(
      (v) => String(v.lang || '').toLowerCase().replace('_', '-') === pref && v.localService
    );
    if (exactLocal) return exactLocal;
    const exactAny = list.find(
      (v) => String(v.lang || '').toLowerCase().replace('_', '-') === pref
    );
    if (exactAny) return exactAny;
  }

  const primaryPrefix = `${baseLang}-`;
  const prefixLocal = list.find(
    (v) => String(v.lang || '').toLowerCase().replace('_', '-').startsWith(primaryPrefix) && v.localService
  );
  if (prefixLocal) return prefixLocal;
  const prefixAny = list.find(
    (v) => String(v.lang || '').toLowerCase().replace('_', '-').startsWith(primaryPrefix)
  );
  if (prefixAny) return prefixAny;

  return null;
}

function cleanMarkdownMarkersForSpeech(text) {
  if (!text) return '';
  return String(text)
    .replace(/\*\*([^*]+)\*\*/g, '$1')
    .replace(/__([^_]+)__/g, '$1')
    .replace(/`([^`]+)`/g, '$1')
    .replace(/(^|[\s(])\*([^*\n]+)\*(?=[\s).,!?;:]|$)/gm, '$1$2')
    .replace(/^#{1,6}\s+/gm, '')
    .replace(/^>\s?/gm, '')
    .replace(/[ \t]+/g, ' ')
    .replace(/\n{3,}/g, '\n\n')
    .trim();
}

/**
 * Extract only speakable narrative prose (`outcome_narrative` + `next_narrative`) from a turn entry,
 * deliberately excluding action labels, scene titles, and stat/skill-check badges.
 */
export function extractSpeakableTurnText(entry) {
  if (!entry) return '';
  if (typeof entry === 'string') {
    return cleanMarkdownMarkersForSpeech(sanitizeProseForMarkdown(entry));
  }
  if (typeof entry !== 'object') return '';

  if (entry.type === 'scene') {
    const rawScene = entry.next_narrative || entry.narrative || '';
    return cleanMarkdownMarkersForSpeech(sanitizeProseForMarkdown(rawScene));
  }

  let outcome = entry.outcome;
  if (typeof outcome === 'string') {
    outcome = { narrative: outcome };
  }
  const outcomeObj = outcome && typeof outcome === 'object' ? outcome : {};

  const rawOutcome =
    entry.outcome_narrative ||
    outcomeObj.outcome_narrative ||
    (!entry.next_narrative ? outcomeObj.narrative || entry.narrative || '' : '');
  const rawNext = entry.next_narrative || outcomeObj.next_narrative || '';

  const cleanOutcome = cleanMarkdownMarkersForSpeech(sanitizeProseForMarkdown(rawOutcome));
  const cleanNext = cleanMarkdownMarkersForSpeech(sanitizeProseForMarkdown(rawNext));

  if (cleanOutcome && cleanNext && cleanOutcome !== cleanNext) {
    return `${cleanOutcome}\n\n${cleanNext}`;
  }
  return cleanOutcome || cleanNext || '';
}

function splitLongSentence(sentence, maxChars) {
  const clean = sentence.trim();
  if (!clean) return [];
  if (clean.length <= maxChars) return [clean];

  const chunks = [];
  let remaining = clean;

  while (remaining.length > maxChars) {
    const windowSlice = remaining.slice(0, maxChars + 1);
    let splitIdx = -1;

    // Prefer splitting at clause boundaries (, ; : — – 、 ， ；) near the end of the window
    for (let i = Math.min(maxChars, windowSlice.length - 1); i >= Math.floor(maxChars * 0.4); i -= 1) {
      if (/[,;:—–、，；]/.test(windowSlice[i])) {
        splitIdx = i + 1;
        break;
      }
    }

    // Fallback to whitespace word boundary
    if (splitIdx === -1) {
      for (let i = Math.min(maxChars, windowSlice.length - 1); i >= Math.floor(maxChars * 0.35); i -= 1) {
        if (/\s/.test(windowSlice[i])) {
          splitIdx = i;
          break;
        }
      }
    }

    // Final hard slice (e.g., unbroken CJK run)
    if (splitIdx <= 0) {
      splitIdx = maxChars;
    }

    const head = remaining.slice(0, splitIdx).trim();
    if (head) chunks.push(head);
    remaining = remaining.slice(splitIdx).trim();
  }

  if (remaining) {
    chunks.push(remaining);
  }
  return chunks;
}

/**
 * Split narrative text into sentence-sized utterance chunks (<= maxChars)
 * to prevent Chromium's ~15-second SpeechSynthesisUtterance cutoff bug.
 */
export function splitIntoSpeechChunks(text, maxChars = 220) {
  const clean = String(text || '').trim();
  if (!clean) return [];
  const cap = Math.max(40, Number(maxChars) || 220);

  const paragraphs = clean
    .split(/\n+/)
    .map((p) => p.trim())
    .filter(Boolean);

  const result = [];
  const sentenceRe = /[^.!?…。！？]+(?:[.!?…。！？]+["'”’)\]]*|$)/g;

  for (const para of paragraphs) {
    const matches = para.match(sentenceRe) || [para];
    for (const rawSent of matches) {
      const pieces = splitLongSentence(rawSent, cap);
      for (const piece of pieces) {
        if (piece) result.push(piece);
      }
    }
  }

  return result;
}

function clampRate(rate) {
  const n = Number(rate);
  if (!Number.isFinite(n)) return 1.0;
  return Math.min(1.6, Math.max(0.75, Math.round(n * 100) / 100));
}

function clampPitch(pitch) {
  const n = Number(pitch);
  if (!Number.isFinite(n)) return 1.0;
  return Math.min(1.4, Math.max(0.6, Math.round(n * 100) / 100));
}

function cancelNativeSpeech() {
  if (!isSpeechSupported()) return;
  try {
    window.speechSynthesis.cancel();
  } catch {}
}

function speakChunkSequence(chunks, { token, lang, voiceUri, rate, pitch, onFinished, onFailed }) {
  if (!isSpeechSupported() || chunks.length === 0) {
    onFinished?.();
    return;
  }

  const synth = window.speechSynthesis;
  const voices = getAvailableVoices();
  const chosenVoice = selectBestVoice(voices, lang, voiceUri);
  const resolvedLang = chosenVoice?.lang || normalizeSpeechLangCode(lang);
  const safeRate = clampRate(rate);
  const safePitch = clampPitch(pitch);

  let idx = 0;

  const speakNext = () => {
    if (token !== playbackToken) return;
    if (idx >= chunks.length) {
      onFinished?.();
      return;
    }

    const chunkText = chunks[idx];
    idx += 1;

    try {
      const utter = new window.SpeechSynthesisUtterance(chunkText);
      utter.rate = safeRate;
      utter.pitch = safePitch;
      if (resolvedLang) utter.lang = resolvedLang;
      if (chosenVoice) utter.voice = chosenVoice;

      utter.onend = () => {
        if (token !== playbackToken) return;
        speakNext();
      };
      utter.onerror = () => {
        if (token !== playbackToken) return;
        onFailed?.();
      };

      synth.speak(utter);
    } catch {
      onFailed?.();
    }
  };

  speakNext();
}

export function stopSpeech() {
  playbackToken += 1;
  cancelNativeSpeech();
  setSpeechState({
    speakingTurnId: null,
    isSpeaking: false,
    isPaused: false,
    isQueueMode: false,
  });
}

export function pauseSpeech() {
  if (!isSpeechSupported() || !activeState.isSpeaking) return false;
  try {
    window.speechSynthesis.pause?.();
    setSpeechState({ isPaused: true });
    return true;
  } catch {
    return false;
  }
}

export function resumeSpeech() {
  if (!isSpeechSupported() || !activeState.isSpeaking) return false;
  try {
    window.speechSynthesis.resume?.();
    setSpeechState({ isPaused: false });
    return true;
  } catch {
    return false;
  }
}

export function speakTurn(
  entry,
  { turnId = null, lang = 'en', voiceUri = '', rate = 1.0, pitch = 1.0, maxChars = 220 } = {}
) {
  if (!isSpeechSupported()) return false;
  const text = extractSpeakableTurnText(entry);
  const chunks = splitIntoSpeechChunks(text, maxChars);
  if (chunks.length === 0) return false;

  playbackToken += 1;
  const token = playbackToken;
  cancelNativeSpeech();

  const resolvedTurnId = turnId ?? 'turn-0';
  setSpeechState({
    speakingTurnId: resolvedTurnId,
    isSpeaking: true,
    isPaused: false,
    isQueueMode: false,
  });

  speakChunkSequence(chunks, {
    token,
    lang,
    voiceUri,
    rate,
    pitch,
    onFinished: () => {
      if (token === playbackToken) {
        setSpeechState({
          speakingTurnId: null,
          isSpeaking: false,
          isPaused: false,
          isQueueMode: false,
        });
      }
    },
    onFailed: () => {
      if (token === playbackToken) {
        setSpeechState({
          speakingTurnId: null,
          isSpeaking: false,
          isPaused: false,
          isQueueMode: false,
        });
      }
    },
  });

  return true;
}

/**
 * @param {any[]} entries
 * @param {number} [startIndex]
 * @param {{
 *   getTurnId?: (entry: any, idx: number, queueIndex?: number) => string,
 *   lang?: string,
 *   voiceUri?: string,
 *   rate?: number,
 *   pitch?: number,
 *   maxChars?: number,
 * }} [options]
 * @returns {boolean}
 */
export function speakQueueFrom(
  entries,
  startIndex = 0,
  {
    getTurnId = (_entry, idx) => `turn-${idx}`,
    lang = 'en',
    voiceUri = '',
    rate = 1.0,
    pitch = 1.0,
    maxChars = 220,
  } = {}
) {
  if (!isSpeechSupported() || !Array.isArray(entries) || entries.length === 0) {
    return false;
  }

  const queue = [];
  const start = Math.max(0, Math.floor(Number(startIndex) || 0));
  for (let i = start; i < entries.length; i += 1) {
    const raw = entries[i];
    const entryObj = raw && typeof raw === 'object' && 'entry' in raw && 'idx' in raw ? raw.entry : raw;
    const rawIdx = raw && typeof raw === 'object' && 'idx' in raw ? raw.idx : i;
    const text = extractSpeakableTurnText(entryObj);
    const chunks = splitIntoSpeechChunks(text, maxChars);
    if (chunks.length > 0) {
      queue.push({
        turnId: getTurnId(entryObj, rawIdx, i),
        chunks,
      });
    }
  }

  if (queue.length === 0) return false;

  playbackToken += 1;
  const token = playbackToken;
  cancelNativeSpeech();

  let qIdx = 0;

  const playNextItem = () => {
    if (token !== playbackToken) return;
    if (qIdx >= queue.length) {
      setSpeechState({
        speakingTurnId: null,
        isSpeaking: false,
        isPaused: false,
        isQueueMode: false,
      });
      return;
    }

    const item = queue[qIdx];
    qIdx += 1;

    setSpeechState({
      speakingTurnId: item.turnId,
      isSpeaking: true,
      isPaused: false,
      isQueueMode: true,
    });

    speakChunkSequence(item.chunks, {
      token,
      lang,
      voiceUri,
      rate,
      pitch,
      onFinished: playNextItem,
      onFailed: () => {
        if (token === playbackToken) {
          setSpeechState({
            speakingTurnId: null,
            isSpeaking: false,
            isPaused: false,
            isQueueMode: false,
          });
        }
      },
    });
  };

  playNextItem();
  return true;
}

export function _resetSpeechNarratorForTests() {
  playbackToken += 1;
  cancelNativeSpeech();
  activeState = {
    speakingTurnId: null,
    isSpeaking: false,
    isPaused: false,
    isQueueMode: false,
  };
  emitState();
}

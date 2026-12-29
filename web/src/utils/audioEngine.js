export const SFX_NAMES = [
  'choiceClick',
  'checkSuccess',
  'checkPyrrhicSuccess',
  'checkCritSuccess',
  'checkFail',
  'checkCritFail',
  'clueFound',
  'phoneDm',
  'coopTurn',
  'chatPing',
];

const DEFAULT_CONFIG = {
  enabled: true,
  volume: 0.35,
};

const MAX_SEEN_EVENT_IDS = 120;

let audioConfig = { ...DEFAULT_CONFIG };
let sharedAudioCtx = null;
const seenEventIds = new Set();

function clampVolume(value) {
  const num = Number(value);
  if (!Number.isFinite(num)) return DEFAULT_CONFIG.volume;
  return Math.min(1, Math.max(0, Math.round(num * 100) / 100));
}

function getAudioContextConstructor() {
  if (typeof window === 'undefined') return null;
  const win = /** @type {Window & typeof globalThis & { webkitAudioContext?: typeof AudioContext }} */ (
    window
  );
  return win.AudioContext || win.webkitAudioContext || null;
}

export function isAudioSupported() {
  return Boolean(getAudioContextConstructor());
}

/**
 * @param {{ enabled?: boolean, volume?: number }} [options]
 */
export function configureAudio({ enabled, volume } = {}) {
  if (typeof enabled === 'boolean') {
    audioConfig.enabled = enabled;
  }
  if (volume !== undefined && volume !== null) {
    audioConfig.volume = clampVolume(volume);
  }
}

export function getAudioConfig() {
  return { ...audioConfig };
}

function getOrCreateAudioContext() {
  const Ctor = getAudioContextConstructor();
  if (!Ctor) return null;
  try {
    if (!sharedAudioCtx || sharedAudioCtx.state === 'closed') {
      sharedAudioCtx = new Ctor();
    }
    return sharedAudioCtx;
  } catch {
    return null;
  }
}

export function unlockAudio() {
  if (!audioConfig.enabled || audioConfig.volume <= 0) return null;
  const ctx = getOrCreateAudioContext();
  if (ctx && ctx.state === 'suspended' && typeof ctx.resume === 'function') {
    Promise.resolve(ctx.resume()).catch(() => {});
  }
  return ctx;
}

function scheduleTone(ctx, now, masterGain, { freqStart, freqEnd = null, type = 'sine', delay = 0, duration = 0.08, gain = 0.3 }) {
  try {
    const osc = ctx.createOscillator();
    const env = ctx.createGain();
    const startAt = now + Math.max(0, delay);
    const dur = Math.max(0.02, duration);
    const peakGain = Math.max(0.0001, Math.min(1, masterGain * gain));

    osc.type = type;
    if (osc.frequency && typeof osc.frequency.setValueAtTime === 'function') {
      osc.frequency.setValueAtTime(freqStart, startAt);
      if (freqEnd && freqEnd !== freqStart && typeof osc.frequency.exponentialRampToValueAtTime === 'function') {
        osc.frequency.exponentialRampToValueAtTime(Math.max(20, freqEnd), startAt + dur);
      }
    }

    if (env.gain && typeof env.gain.setValueAtTime === 'function') {
      env.gain.setValueAtTime(0.0001, startAt);
      if (typeof env.gain.linearRampToValueAtTime === 'function') {
        env.gain.linearRampToValueAtTime(peakGain, startAt + Math.min(0.012, dur * 0.25));
      } else {
        env.gain.setValueAtTime(peakGain, startAt);
      }
      if (typeof env.gain.exponentialRampToValueAtTime === 'function') {
        env.gain.exponentialRampToValueAtTime(0.0001, startAt + dur);
      }
    }

    osc.connect(env);
    env.connect(ctx.destination);
    osc.start(startAt);
    osc.stop(startAt + dur + 0.01);
    return true;
  } catch {
    return false;
  }
}

const CUE_RECIPES = {
  choiceClick: [
    { freqStart: 540, freqEnd: 680, type: 'sine', delay: 0, duration: 0.045, gain: 0.25 },
  ],
  checkSuccess: [
    { freqStart: 523.25, type: 'sine', delay: 0, duration: 0.09, gain: 0.32 },
    { freqStart: 659.25, type: 'sine', delay: 0.07, duration: 0.14, gain: 0.36 },
  ],
  checkPyrrhicSuccess: [
    { freqStart: 523.25, type: 'sine', delay: 0, duration: 0.09, gain: 0.28 },
    { freqStart: 392.0, freqEnd: 349.23, type: 'triangle', delay: 0.075, duration: 0.15, gain: 0.26 },
  ],
  checkCritSuccess: [
    { freqStart: 523.25, type: 'triangle', delay: 0, duration: 0.08, gain: 0.3 },
    { freqStart: 659.25, type: 'triangle', delay: 0.06, duration: 0.09, gain: 0.34 },
    { freqStart: 783.99, type: 'sine', delay: 0.12, duration: 0.1, gain: 0.36 },
    { freqStart: 1046.5, type: 'sine', delay: 0.18, duration: 0.2, gain: 0.38 },
  ],
  checkFail: [
    { freqStart: 329.63, type: 'triangle', delay: 0, duration: 0.11, gain: 0.28 },
    { freqStart: 261.63, freqEnd: 235, type: 'triangle', delay: 0.085, duration: 0.15, gain: 0.26 },
  ],
  checkCritFail: [
    { freqStart: 196.0, type: 'triangle', delay: 0, duration: 0.12, gain: 0.3 },
    { freqStart: 138.59, freqEnd: 110.0, type: 'sawtooth', delay: 0.1, duration: 0.22, gain: 0.18 },
  ],
  clueFound: [
    { freqStart: 783.99, type: 'sine', delay: 0, duration: 0.08, gain: 0.26 },
    { freqStart: 987.77, type: 'sine', delay: 0.065, duration: 0.09, gain: 0.28 },
    { freqStart: 1174.66, type: 'sine', delay: 0.13, duration: 0.18, gain: 0.3 },
  ],
  phoneDm: [
    { freqStart: 880.0, type: 'sine', delay: 0, duration: 0.06, gain: 0.28 },
    { freqStart: 1174.66, type: 'sine', delay: 0.075, duration: 0.12, gain: 0.32 },
  ],
  coopTurn: [
    { freqStart: 587.33, type: 'sine', delay: 0, duration: 0.1, gain: 0.3 },
    { freqStart: 880.0, type: 'sine', delay: 0.09, duration: 0.18, gain: 0.34 },
  ],
  chatPing: [
    { freqStart: 698.46, freqEnd: 740.0, type: 'sine', delay: 0, duration: 0.07, gain: 0.22 },
  ],
};

function recordEventId(eventId) {
  if (!eventId) return true;
  const key = String(eventId);
  if (seenEventIds.has(key)) return false;
  if (seenEventIds.size >= MAX_SEEN_EVENT_IDS) {
    const first = seenEventIds.values().next().value;
    if (first !== undefined) seenEventIds.delete(first);
  }
  seenEventIds.add(key);
  return true;
}

function scheduleRecipe(ctx, recipe, masterGain, eventId) {
  if (eventId && !recordEventId(eventId)) {
    return false;
  }
  const now = Number.isFinite(ctx.currentTime) ? ctx.currentTime : 0;
  let scheduledAny = false;
  for (const step of recipe) {
    if (scheduleTone(ctx, now, masterGain, step)) {
      scheduledAny = true;
    }
  }
  return scheduledAny;
}

export function playSfx(cueName, options = {}) {
  const recipe = CUE_RECIPES[cueName];
  if (!recipe) return false;

  const effectiveEnabled =
    typeof options.enabled === 'boolean' ? options.enabled : audioConfig.enabled;
  const effectiveVolume =
    options.volume !== undefined && options.volume !== null
      ? clampVolume(options.volume)
      : audioConfig.volume;

  if (!effectiveEnabled || effectiveVolume <= 0) return false;
  if (!isAudioSupported()) return false;

  if (options.eventId && seenEventIds.has(String(options.eventId))) {
    return false;
  }

  const ctx = getOrCreateAudioContext();
  if (!ctx) return false;

  // Subtle non-fatiguing master gain ceiling (~0.22 at 100% volume)
  const masterGain = effectiveVolume * 0.22;
  if (ctx.state === 'suspended') {
    if (typeof ctx.resume === 'function') {
      const requestedAt = Date.now();
      Promise.resolve(ctx.resume())
        .then(() => {
          if (ctx.state === 'running' && Date.now() - requestedAt < 500) {
            scheduleRecipe(ctx, recipe, masterGain, options.eventId);
          }
        })
        .catch(() => {});
    }
    return false;
  }

  return scheduleRecipe(ctx, recipe, masterGain, options.eventId);
}

export function _resetAudioEngineForTests() {
  audioConfig = { ...DEFAULT_CONFIG };
  seenEventIds.clear();
  if (sharedAudioCtx && typeof sharedAudioCtx.close === 'function') {
    try {
      sharedAudioCtx.close();
    } catch {}
  }
  sharedAudioCtx = null;
}

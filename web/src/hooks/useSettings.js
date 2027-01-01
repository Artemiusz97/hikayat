import { useState, useEffect, useCallback, useRef } from 'react';
import { apiCall } from '../api/client';
import i18n from '../i18n';

const VALID_STYLES = new Set(['normal', 'vivid', 'noir', 'witty', 'shakespearean', 'brainrot']);
const VALID_PACINGS = new Set(['concise', 'adaptive', 'novelistic']);
const VALID_DIALOGUES = new Set(['off', 'natural', 'rich', 'script']);
const VALID_PROTAGONIST_VOICES = new Set(['silent', 'balanced', 'voiced']);

const STYLE_ALIASES = {
  standard: 'normal',
  satirical: 'witty',
};

const PACING_ALIASES = {
  balanced: 'adaptive',
  direct: 'concise',
  default: 'adaptive',
  standard: 'adaptive',
};

const DIALOGUE_ALIASES = {
  adaptive: 'natural',
  balanced: 'natural',
  minimal: 'natural',
  default: 'natural',
  concise: 'natural',
  atmospheric: 'natural',
};

const PROTAGONIST_VOICE_ALIASES = {
  mute: 'silent',
  quiet: 'silent',
  default: 'balanced',
  standard: 'balanced',
  natural: 'balanced',
  expressive: 'voiced',
  speaking: 'voiced',
  talkative: 'voiced',
};

export function normalizeNarrationSettings(raw) {
  const src = raw && typeof raw === 'object' ? raw : {};
  const rawStyle = String(src.verbosity ?? src.narrative_style ?? 'normal').trim().toLowerCase();
  const hasExplicitPacing = src.narrative_pacing != null && String(src.narrative_pacing).trim() !== '';
  const rawPacing = String(src.narrative_pacing ?? 'adaptive').trim().toLowerCase();
  const rawDialogue = String(src.dialogue_mode ?? 'natural').trim().toLowerCase();

  let verbosity;
  let narrative_pacing;

  if (rawStyle === 'concise' || rawStyle === 'direct') {
    verbosity = 'normal';
    if (hasExplicitPacing) {
      const mappedPacing = PACING_ALIASES[rawPacing] || rawPacing;
      narrative_pacing = VALID_PACINGS.has(mappedPacing) ? mappedPacing : 'concise';
    } else {
      narrative_pacing = 'concise';
    }
  } else {
    const mappedStyle = STYLE_ALIASES[rawStyle] || rawStyle;
    verbosity = VALID_STYLES.has(mappedStyle) ? mappedStyle : 'normal';
    const mappedPacing = PACING_ALIASES[rawPacing] || rawPacing;
    narrative_pacing = VALID_PACINGS.has(mappedPacing) ? mappedPacing : 'adaptive';
  }

  const mappedDialogue = DIALOGUE_ALIASES[rawDialogue] || rawDialogue;
  const dialogue_mode = VALID_DIALOGUES.has(mappedDialogue) ? mappedDialogue : 'natural';

  const rawVoice = String(src.protagonist_voice ?? 'balanced').trim().toLowerCase();
  const mappedVoice = PROTAGONIST_VOICE_ALIASES[rawVoice] || rawVoice;
  const protagonist_voice = VALID_PROTAGONIST_VOICES.has(mappedVoice) ? mappedVoice : 'balanced';

  return {
    ...src,
    verbosity,
    narrative_pacing,
    dialogue_mode,
    protagonist_voice,
  };
}

export const useSettings = (userId) => {
  const [settings, setSettings] = useState({
    stream_narrative: 1,
    verbosity: 'normal',
    narrative_pacing: 'adaptive',
    dialogue_mode: 'natural',
    protagonist_voice: 'balanced',
    show_percentages: 1,
    show_enemy_hp: 1,
    show_enemy_intent: 1,
    image_gen_enabled: 0,
    sdxl_intimate_explicitness: 'explicit',
    sdxl_intimate_framing: 'pov',
    language: 'en',
    season_length: 21,
    seasonal_mechanics_intensity: 'balanced'
  });
  const settingsRef = useRef(settings);
  settingsRef.current = settings;
  const fetchAbortRef = useRef(null);
  const fetchSeqRef = useRef(0);
  const updateSeqRef = useRef(0);
  const activeUserIdRef = useRef(userId);
  activeUserIdRef.current = userId;
  const savingCountRef = useRef(0);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);

  const fetchSettings = useCallback(async () => {
    if (fetchAbortRef.current) {
      try {
        fetchAbortRef.current.abort();
      } catch {}
      fetchAbortRef.current = null;
    }
    const seq = ++fetchSeqRef.current;
    if (!userId) {
      setLoading(false);
      return;
    }
    const controller = new AbortController();
    fetchAbortRef.current = controller;
    try {
      setLoading(true);
      const data = await apiCall(`/api/settings/${userId}`, {
        signal: controller.signal,
      });
      if (controller.signal.aborted || fetchSeqRef.current !== seq) {
        return;
      }
      if (data && data.settings) {
        const normalized = normalizeNarrationSettings(data.settings);
        settingsRef.current = normalized;
        setSettings(normalized);
        const uiLang = normalized.ui_language || localStorage.getItem('hikayat_ui_language') || normalized.language;
        if (uiLang && uiLang !== i18n.language) {
          i18n.changeLanguage(uiLang);
          localStorage.setItem('hikayat_ui_language', uiLang);
        }
      }
    } catch (err) {
      if (err?.isUserAbort || err?.name === 'AbortError' || controller.signal.aborted || fetchSeqRef.current !== seq) {
        return;
      }
      console.error('Failed to fetch settings:', err);
      setError(err.message || 'Could not load settings');
    } finally {
      if (fetchAbortRef.current === controller) {
        fetchAbortRef.current = null;
      }
      if (fetchSeqRef.current === seq) {
        setLoading(false);
      }
    }
  }, [userId]);

  useEffect(() => {
    updateSeqRef.current += 1;
    savingCountRef.current = 0;
    setSaving(false);
    fetchSettings();
    return () => {
      if (fetchAbortRef.current) {
        try {
          fetchAbortRef.current.abort();
        } catch {}
        fetchAbortRef.current = null;
      }
    };
  }, [fetchSettings]);

  const updateSettings = async (newFields) => {
    const reqUserId = userId;
    if (!reqUserId) return;
    if (fetchAbortRef.current) {
      try {
        fetchAbortRef.current.abort();
      } catch {}
      fetchAbortRef.current = null;
    }
    fetchSeqRef.current += 1;
    const seq = ++updateSeqRef.current;
    savingCountRef.current += 1;
    try {
      setSaving(true);
      setError(null);
      const merged = normalizeNarrationSettings({ ...settingsRef.current, ...newFields, user_id: reqUserId });
      settingsRef.current = merged;
      // Optimistic update
      setSettings(prev => normalizeNarrationSettings({ ...prev, ...newFields, user_id: reqUserId }));

      const res = await apiCall(`/api/settings/${reqUserId}`, {
        method: 'POST',
        body: JSON.stringify(merged)
      });
      if (res && res.settings && activeUserIdRef.current === reqUserId && seq === updateSeqRef.current) {
        const normalizedRes = normalizeNarrationSettings(res.settings);
        settingsRef.current = normalizedRes;
        setSettings(normalizedRes);
      }
      return res;
    } catch (err) {
      console.error('Failed to save settings:', err);
      if (activeUserIdRef.current === reqUserId && seq === updateSeqRef.current) {
        setError(err.message || 'Could not save settings');
        // Re-fetch on error to revert
        fetchSettings();
      }
      throw err;
    } finally {
      if (activeUserIdRef.current === reqUserId) {
        savingCountRef.current = Math.max(0, savingCountRef.current - 1);
        if (savingCountRef.current === 0) {
          setSaving(false);
        }
      }
    }
  };

  return {
    settings,
    loading,
    saving,
    error,
    fetchSettings,
    updateSettings
  };
};

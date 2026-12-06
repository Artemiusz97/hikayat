import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Volume2 } from 'lucide-react';
import {
  DEFAULT_TTS_PITCH,
  DEFAULT_TTS_RATE,
  MAX_TTS_PITCH,
  MAX_TTS_RATE,
  MIN_TTS_PITCH,
  MIN_TTS_RATE,
  useUiPreferences,
} from '../../../theme/UiPreferencesProvider';
import { playSfx, unlockAudio } from '../../../utils/audioEngine';
import {
  getAvailableVoices,
  getVoiceLanguageGroup,
  isSpeechSupported,
  stopSpeech,
  subscribeVoices,
} from '../../../utils/speechNarrator';

const SettingsAudioTab = ({ isOpen }) => {
  const { t } = useTranslation();
  const {
    sfxEnabled,
    setSfxEnabled,
    sfxVolume,
    setSfxVolume,
    ttsVoiceUri,
    setTtsVoiceUri,
    ttsRate,
    setTtsRate,
    ttsPitch,
    setTtsPitch,
    ttsAutoRead,
    setTtsAutoRead,
  } = useUiPreferences();

  const [voices, setVoices] = useState(() => getAvailableVoices());
  const speechSupported = isSpeechSupported();

  useEffect(() => {
    if (!isOpen || !speechSupported) return undefined;
    setVoices(getAvailableVoices());
    return subscribeVoices(() => setVoices(getAvailableVoices()));
  }, [isOpen, speechSupported]);

  return (
    <div className="hk-flat-section space-y-3.5">
      <div className="flex items-center justify-between gap-2">
        <label className="text-xs font-semibold text-gray-300 uppercase tracking-wider flex items-center gap-1.5">
          <Volume2 size={14} className="text-fantasy-accent shrink-0" />
          <span>{t('audio.section_title', 'Audio & Voice Narration')}</span>
        </label>
        <button
          type="button"
          onClick={() => {
            unlockAudio();
            playSfx('checkSuccess', { enabled: true, volume: sfxVolume > 0 ? sfxVolume : 0.35 });
          }}
          className="text-[10.5px] font-semibold px-2.5 py-0.5 rounded-lg border border-fantasy-border/50 bg-gray-500/10 text-gray-200 hover:text-fantasy-accent hover:border-fantasy-accent/50 transition-colors shrink-0"
        >
          {t('audio.test_sfx', 'Test Sound')}
        </button>
      </div>

      {/* SFX Enabled Toggle */}
      <div className="flex items-center justify-between gap-4">
        <div className="min-w-0">
          <span className="text-xs font-semibold text-gray-200 block">
            {t('audio.sfx_enabled', 'Procedural UI & Check Sound Effects')}
          </span>
          <span className="text-[11px] text-gray-400">
            {t('audio.sfx_desc', 'Subtle synthesized cues for choices, dice checks, clues, and phone messages.')}
          </span>
        </div>
        <button
          type="button"
          role="switch"
          aria-checked={sfxEnabled}
          aria-label={t('audio.sfx_enabled', 'Procedural UI & Check Sound Effects')}
          onClick={() => setSfxEnabled(!sfxEnabled)}
          className={`hk-toggle ${sfxEnabled ? 'is-on' : ''}`}
        />
      </div>

      {/* SFX Volume Slider */}
      <div className={`space-y-1.5 transition-opacity ${sfxEnabled ? '' : 'opacity-50'}`}>
        <div className="flex items-center justify-between gap-2">
          <span className="text-xs font-semibold text-gray-200">
            {t('audio.volume_label', 'SFX Volume')}
          </span>
          <span className="hk-chip hk-chip-accent font-mono tabular-nums">
            {Math.round((sfxVolume ?? 0.35) * 100)}%
          </span>
        </div>
        <input
          type="range"
          min={0}
          max={100}
          step={5}
          disabled={!sfxEnabled}
          value={Math.round((sfxVolume ?? 0.35) * 100)}
          aria-label={t('audio.volume_label', 'SFX Volume')}
          onChange={(e) => setSfxVolume(Number(e.target.value) / 100)}
          className="w-full h-1.5 rounded-full bg-gray-500/25 accent-fantasy-accent cursor-pointer disabled:cursor-not-allowed"
        />
      </div>

      {/* Web Speech API TTS Narration Controls */}
      <div className="pt-3 border-t border-fantasy-border/25 space-y-3">
        <div className="flex items-center justify-between gap-2">
          <span className="text-xs font-semibold text-gray-200">
            {t('tts.title', 'Browser Voice Narration (Read Aloud)')}
          </span>
          {!speechSupported && (
            <span className="text-[10px] font-mono text-gray-400">
              {t('tts.unsupported', 'Unsupported in this browser')}
            </span>
          )}
        </div>

        {speechSupported && (
          <>
            <div className="space-y-1.5">
              <label htmlFor="hk-tts-voice-select" className="text-[11px] font-semibold text-gray-300 block">
                {t('tts.voice_label', 'Narrator Voice')}
              </label>
              <select
                id="hk-tts-voice-select"
                value={ttsVoiceUri}
                onChange={(e) => {
                  stopSpeech();
                  setTtsVoiceUri(e.target.value);
                }}
                className="hk-input text-xs bg-fantasy-panel text-gray-100"
              >
                <option value="">
                  {t('tts.voice_auto', 'Auto (Match Narration Language)')}
                </option>
                {['en', 'pl', 'ms', 'de', 'zh', 'other'].map((grp) => {
                  const groupVoices = voices.filter(
                    (v) => getVoiceLanguageGroup(v.lang) === grp
                  );
                  if (groupVoices.length === 0) return null;
                  const grpLabel =
                    grp === 'other'
                      ? t('tts.voice_group_other', 'Other Languages')
                      : grp.toUpperCase();
                  return (
                    <optgroup key={grp} label={grpLabel}>
                      {groupVoices.map((v) => {
                        const val = v.voiceURI || v.name;
                        return (
                          <option key={val} value={val}>
                            {v.name} ({v.lang})
                          </option>
                        );
                      })}
                    </optgroup>
                  );
                })}
              </select>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div className="space-y-1">
                <div className="flex items-center justify-between text-[11px]">
                  <span className="font-semibold text-gray-300">
                    {t('tts.rate_label', 'Speech Speed')}
                  </span>
                  <div className="flex items-center gap-1.5">
                    {ttsRate !== DEFAULT_TTS_RATE && (
                      <button
                        type="button"
                        onClick={() => setTtsRate(DEFAULT_TTS_RATE)}
                        className="text-[10px] text-gray-400 hover:text-fantasy-accent"
                      >
                        {t('settings.reset_default', 'Reset')}
                      </button>
                    )}
                    <span className="font-mono text-fantasy-accent tabular-nums">
                      {Number(ttsRate ?? 1).toFixed(2).replace(/\.00$/, '.0')}x
                    </span>
                  </div>
                </div>
                <input
                  type="range"
                  min={MIN_TTS_RATE}
                  max={MAX_TTS_RATE}
                  step={0.05}
                  value={ttsRate}
                  aria-label={t('tts.rate_label', 'Speech Speed')}
                  onChange={(e) => setTtsRate(Number(e.target.value))}
                  className="w-full h-1.5 rounded-full bg-gray-500/25 accent-fantasy-accent cursor-pointer"
                />
              </div>

              <div className="space-y-1">
                <div className="flex items-center justify-between text-[11px]">
                  <span className="font-semibold text-gray-300">
                    {t('tts.pitch_label', 'Voice Pitch')}
                  </span>
                  <div className="flex items-center gap-1.5">
                    {ttsPitch !== DEFAULT_TTS_PITCH && (
                      <button
                        type="button"
                        onClick={() => setTtsPitch(DEFAULT_TTS_PITCH)}
                        className="text-[10px] text-gray-400 hover:text-fantasy-accent"
                      >
                        {t('settings.reset_default', 'Reset')}
                      </button>
                    )}
                    <span className="font-mono text-fantasy-accent tabular-nums">
                      {Number(ttsPitch ?? 1).toFixed(2).replace(/\.00$/, '.0')}
                    </span>
                  </div>
                </div>
                <input
                  type="range"
                  min={MIN_TTS_PITCH}
                  max={MAX_TTS_PITCH}
                  step={0.05}
                  value={ttsPitch}
                  aria-label={t('tts.pitch_label', 'Voice Pitch')}
                  onChange={(e) => setTtsPitch(Number(e.target.value))}
                  className="w-full h-1.5 rounded-full bg-gray-500/25 accent-fantasy-accent cursor-pointer"
                />
              </div>
            </div>

            <div className="flex items-center justify-between gap-4 pt-1">
              <div className="min-w-0">
                <span className="text-xs font-semibold text-gray-200 block">
                  {t('tts.auto_read', 'Auto-read new turns')}
                </span>
                <span className="text-[11px] text-gray-400">
                  {t('tts.auto_read_desc', 'Automatically begin reading newly finished scene prose aloud.')}
                </span>
              </div>
              <button
                type="button"
                role="switch"
                aria-checked={ttsAutoRead}
                aria-label={t('tts.auto_read', 'Auto-read new turns')}
                onClick={() => setTtsAutoRead(!ttsAutoRead)}
                className={`hk-toggle ${ttsAutoRead ? 'is-on' : ''}`}
              />
            </div>
          </>
        )}
      </div>
    </div>
  );
};

export default SettingsAudioTab;

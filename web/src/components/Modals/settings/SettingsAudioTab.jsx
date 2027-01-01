import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Mic, Volume2 } from 'lucide-react';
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
import {
  SettingSliderRow,
  SettingToggleRow,
  SettingsGroup,
} from './SettingsPrimitives';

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

  const sfxVolumePct = Math.round((sfxVolume ?? 0.35) * 100);

  return (
    <div>
      {/* Section 1: Sound Effects */}
      <SettingsGroup
        title={t('settings.audio_sfx_group', 'Sound Effects')}
        icon={Volume2}
        action={
          <button
            type="button"
            onClick={() => {
              unlockAudio();
              playSfx('checkSuccess', { enabled: true, volume: sfxVolume > 0 ? sfxVolume : 0.35 });
            }}
            className="text-xs font-semibold px-2.5 py-1 rounded-lg border border-fantasy-border/50 bg-gray-500/10 text-gray-200 hover:text-fantasy-accent hover:border-fantasy-accent/50 transition-colors shrink-0"
          >
            {t('audio.test_sfx', 'Test Sound')}
          </button>
        }
      >
        <SettingToggleRow
          title={t('audio.sfx_enabled', 'Procedural UI & Check Sound Effects')}
          description={t('audio.sfx_desc', 'Subtle synthesized cues for choices, dice checks, clues, and phone messages.')}
          checked={sfxEnabled}
          onChange={() => setSfxEnabled(!sfxEnabled)}
        />

        <SettingSliderRow
          title={t('audio.volume_label', 'SFX Volume')}
          value={sfxVolumePct}
          displayValue={`${sfxVolumePct}%`}
          min={0}
          max={100}
          step={5}
          disabled={!sfxEnabled}
          dimmed={!sfxEnabled}
          onChange={(e) => setSfxVolume(Number(e.target.value) / 100)}
        />
      </SettingsGroup>

      {/* Section 2: Voice Narration */}
      <SettingsGroup
        title={t('settings.audio_voice_group', 'Voice Narration')}
        icon={Mic}
        action={
          !speechSupported ? (
            <span className="text-xs font-mono text-gray-300">
              {t('tts.unsupported', 'Unsupported in this browser')}
            </span>
          ) : null
        }
      >
        {speechSupported && (
          <>
            <div className="space-y-1.5">
              <label htmlFor="hk-tts-voice-select" className="text-xs font-semibold text-gray-100 block">
                {t('tts.voice_label', 'Narrator Voice')}
              </label>
              <select
                id="hk-tts-voice-select"
                value={ttsVoiceUri}
                onChange={(e) => {
                  stopSpeech();
                  setTtsVoiceUri(e.target.value);
                }}
                className="hk-input h-9 text-xs bg-fantasy-panel text-gray-100"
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

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <SettingSliderRow
                title={t('tts.rate_label', 'Speech Speed')}
                value={ttsRate}
                displayValue={`${Number(ttsRate ?? 1).toFixed(2).replace(/\.00$/, '.0')}x`}
                min={MIN_TTS_RATE}
                max={MAX_TTS_RATE}
                step={0.05}
                showReset={ttsRate !== DEFAULT_TTS_RATE}
                resetLabel={t('settings.reset_default', 'Reset')}
                onReset={() => setTtsRate(DEFAULT_TTS_RATE)}
                onChange={(e) => setTtsRate(Number(e.target.value))}
              />

              <SettingSliderRow
                title={t('tts.pitch_label', 'Voice Pitch')}
                value={ttsPitch}
                displayValue={Number(ttsPitch ?? 1).toFixed(2).replace(/\.00$/, '.0')}
                min={MIN_TTS_PITCH}
                max={MAX_TTS_PITCH}
                step={0.05}
                showReset={ttsPitch !== DEFAULT_TTS_PITCH}
                resetLabel={t('settings.reset_default', 'Reset')}
                onReset={() => setTtsPitch(DEFAULT_TTS_PITCH)}
                onChange={(e) => setTtsPitch(Number(e.target.value))}
              />
            </div>

            <SettingToggleRow
              title={t('tts.auto_read', 'Auto-read new turns')}
              description={t('tts.auto_read_desc', 'Automatically begin reading newly finished scene prose aloud.')}
              checked={ttsAutoRead}
              onChange={() => setTtsAutoRead(!ttsAutoRead)}
            />
          </>
        )}
      </SettingsGroup>
    </div>
  );
};

export default SettingsAudioTab;

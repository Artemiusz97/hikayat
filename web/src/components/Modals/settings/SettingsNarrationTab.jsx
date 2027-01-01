import { useTranslation } from 'react-i18next';
import {
  BookOpen,
  Image as ImageIcon,
  MessageSquare,
  Sliders,
  Sparkles,
  Zap,
} from 'lucide-react';
import { normalizeNarrationSettings } from '../../../hooks/useSettings';
import { useOptionalUiPreferences } from '../../../theme/UiPreferencesProvider';
import { CollapsibleSection } from '../../Common/MotionPrimitives';
import {
  SettingChoiceGrid,
  SettingRow,
  SettingSegmented,
  SettingToggleRow,
  SettingsGroup,
} from './SettingsPrimitives';

const SettingsNarrationTab = ({
  settings = {},
  saving = false,
  updateSettings = () => {},
  onImageModeSaved = null,
}) => {
  const { t } = useTranslation();
  const uiPrefs = useOptionalUiPreferences();
  const readingMode = uiPrefs?.readingMode ?? 'continuous';
  const setReadingMode = uiPrefs?.setReadingMode ?? (() => {});
  const proseEntityLinks = uiPrefs?.proseEntityLinks ?? true;
  const setProseEntityLinks = uiPrefs?.setProseEntityLinks ?? (() => {});

  const rawVerb = String(settings?.verbosity ?? 'normal').trim().toLowerCase();
  const normalized = normalizeNarrationSettings(settings);
  const activeStyle = normalized.verbosity || 'normal';
  const activePacing = normalized.narrative_pacing || 'adaptive';
  const activeDialogue = normalized.dialogue_mode || 'natural';
  const activeVoice = normalized.protagonist_voice || 'balanced';
  const isStreamingOn = (settings?.stream_narrative ?? 1) === 1;
  const imageMode = settings?.image_gen_enabled ?? 0;

  const handleVerbosityChange = (val) => {
    if (!settings?.narrative_pacing && (rawVerb === 'concise' || rawVerb === 'direct')) {
      updateSettings({ verbosity: val, narrative_pacing: 'concise' });
    } else {
      updateSettings({ verbosity: val });
    }
  };

  const handlePacingChange = (val) => {
    updateSettings({ narrative_pacing: val });
  };

  const handleDialogueModeChange = (val) => {
    updateSettings({ dialogue_mode: val });
  };

  const handleProtagonistVoiceChange = (val) => {
    updateSettings({ protagonist_voice: val });
  };

  const handleToggleStreaming = () => {
    Promise.resolve(updateSettings({ stream_narrative: isStreamingOn ? 0 : 1 })).catch(() => {});
  };

  const handleImageModeChange = async (mode) => {
    try {
      await updateSettings({ image_gen_enabled: mode });
      onImageModeSaved?.(mode);
    } catch {}
  };

  const handleExplicitnessChange = async (val) => {
    try {
      await updateSettings({ sdxl_intimate_explicitness: val });
    } catch {}
  };

  const handleFramingChange = async (val) => {
    try {
      await updateSettings({ sdxl_intimate_framing: val });
    } catch {}
  };

  return (
    <div>
      {/* Section 1: Narrative Style */}
      <SettingsGroup
        title={t('settings.narrative_style', 'Narrative Style')}
        icon={BookOpen}
      >
        <SettingChoiceGrid
          value={activeStyle}
          onChange={handleVerbosityChange}
          columnsClass="grid-cols-2 sm:grid-cols-3"
          options={[
            { id: 'normal', label: t('settings.style_normal_label', '⚖️ Standard'), desc: t('settings.style_normal_desc', 'Clean, direct modern prose') },
            { id: 'vivid', label: t('settings.style_vivid_label', '✨ Vivid'), desc: t('settings.style_vivid_desc', 'Deep sensory prose') },
            { id: 'noir', label: t('settings.style_noir_label', '🕵️ Noir'), desc: t('settings.style_noir_desc', 'Clipped, cynical pulp noir') },
            { id: 'witty', label: t('settings.style_witty_label', '🎩 Witty'), desc: t('settings.style_witty_desc', 'Bold deadpan satire & roasts') },
            { id: 'shakespearean', label: t('settings.style_shakespearean_label', '🎭 Shakespearean'), desc: t('settings.style_shakespearean_desc', 'Ornate dramatic flourish') },
            { id: 'brainrot', label: t('settings.style_brainrot_label', '🧠 Brainrot'), desc: t('settings.style_brainrot_desc', 'Gen Z / Alpha meme slang') },
          ]}
        />
      </SettingsGroup>

      {/* Section 2: Narrative Pacing */}
      <SettingsGroup
        title={t('settings.narrative_pacing', 'Narrative Pacing')}
        icon={Zap}
      >
        <SettingChoiceGrid
          value={activePacing}
          onChange={handlePacingChange}
          columnsClass="grid-cols-1 sm:grid-cols-3"
          options={[
            { id: 'concise', label: t('settings.pacing_concise_label', '⚡ Concise'), desc: t('settings.pacing_concise_desc', 'Tight, fast-moving beats') },
            { id: 'adaptive', label: t('settings.pacing_adaptive_label', '🧠 Adaptive'), desc: t('settings.pacing_adaptive_desc', 'Flexes with each beat') },
            { id: 'novelistic', label: t('settings.pacing_novelistic_label', '📖 Novelistic'), desc: t('settings.pacing_novelistic_desc', 'Unhurried slow-burn depth') },
          ]}
        />
      </SettingsGroup>

      {/* Section 3: Dialogue Style */}
      <SettingsGroup
        title={t('settings.dialogue_mode', 'Dialogue Style')}
        icon={Sliders}
      >
        <SettingChoiceGrid
          value={activeDialogue}
          onChange={handleDialogueModeChange}
          columnsClass="grid-cols-2"
          options={[
            { id: 'off', label: t('settings.dialogue_off_label', '🔇 Off'), desc: t('settings.dialogue_off_desc', 'Pure narration only') },
            { id: 'natural', label: t('settings.dialogue_natural_label', '💬 Natural'), desc: t('settings.dialogue_natural_desc', 'Adapts to scene & pacing') },
            { id: 'rich', label: t('settings.dialogue_rich_label', '🎭 Rich'), desc: t('settings.dialogue_rich_desc', 'Banter-driven novel prose') },
            { id: 'script', label: t('settings.dialogue_script_label', '🎬 Script'), desc: t('settings.dialogue_script_desc', 'Stage-play formatted lines') },
          ]}
        />
      </SettingsGroup>

      {/* Section 4: Protagonist Voice */}
      <SettingsGroup
        title={t('settings.protagonist_voice', 'Protagonist Voice')}
        icon={MessageSquare}
      >
        <SettingChoiceGrid
          value={activeVoice}
          onChange={handleProtagonistVoiceChange}
          columnsClass="grid-cols-1 sm:grid-cols-3"
          options={[
            { id: 'silent', label: t('settings.voice_silent_label', '🤐 Silent'), desc: t('settings.voice_silent_desc', 'Acts through gestures & deeds only') },
            { id: 'balanced', label: t('settings.voice_balanced_label', '🗣️ Balanced'), desc: t('settings.voice_balanced_desc', 'Brief lines faithful to your choice') },
            { id: 'voiced', label: t('settings.voice_voiced_label', '🎭 Voiced'), desc: t('settings.voice_voiced_desc', 'Expressive in-character dialogue') },
          ]}
        />
        {activeDialogue === 'off' && (
          <p className="text-xs text-gray-300 leading-snug">
            {t(
              'settings.protagonist_voice_off_hint',
              'Dialogue Style is set to Off — spoken quotes are muted for everyone until you switch Dialogue back on.'
            )}
          </p>
        )}
      </SettingsGroup>

      {/* Section 5: Reading & Delivery */}
      <SettingsGroup
        title={t('settings.group_reading_delivery', 'Reading & Delivery')}
        icon={Sparkles}
      >
        <SettingToggleRow
          title={t('settings.streaming', 'Real-Time Narrative Streaming')}
          checked={isStreamingOn}
          disabled={saving}
          onChange={handleToggleStreaming}
        />

        <SettingRow
          title={t('settings.reading_mode_label', 'Narration Reading Mode')}
          control={
            <SettingSegmented
              ariaLabel={t('settings.reading_mode_label', 'Narration Reading Mode')}
              value={readingMode}
              onChange={setReadingMode}
              options={[
                { id: 'continuous', label: t('settings.reading_mode_continuous', 'Continuous Feed') },
                { id: 'scene', label: t('settings.reading_mode_scene', 'Current Scene') },
              ]}
            />
          }
        />

        <SettingToggleRow
          title={t('settings.prose_entity_links', 'Hypertext Entity Links')}
          description={t(
            'settings.prose_entity_links_desc',
            'Subtly underline discovered NPCs, locations, clues, items, and lore in story prose for quick-peek cards.'
          )}
          checked={proseEntityLinks}
          onChange={() => setProseEntityLinks(!proseEntityLinks)}
        />
      </SettingsGroup>

      {/* Section 6: AI Scene Illustrations */}
      <SettingsGroup
        title={t('settings.image_gen', 'AI Scene Illustrations')}
        icon={ImageIcon}
      >
        <SettingRow
          title={t('settings.image_gen', 'AI Scene Illustrations')}
          control={
            <SettingSegmented
              ariaLabel={t('settings.image_gen', 'AI Scene Illustrations')}
              value={imageMode}
              disabled={saving}
              onChange={handleImageModeChange}
              options={[
                { id: 1, label: t('settings.image_mode_auto_badge', 'Auto') },
                { id: 2, label: t('settings.image_mode_on_demand_badge', 'On-Demand') },
                { id: 0, label: t('settings.image_mode_disabled_label', 'Disabled') },
              ]}
            />
          }
        />

        <CollapsibleSection isOpen={imageMode > 0}>
          <div className="pt-3 border-t border-fantasy-border/25 space-y-3">
            <SettingRow
              title={t('settings.sdxl_explicitness_label', 'Explicitness Level')}
              description={t(
                'settings.sdxl_explicitness_desc',
                'Applies only to adult intimate scenes in NSFW scenarios and Room of Desires.'
              )}
              control={
                <SettingSegmented
                  ariaLabel={t('settings.sdxl_explicitness_label', 'Explicitness Level')}
                  value={settings?.sdxl_intimate_explicitness || 'explicit'}
                  disabled={saving}
                  onChange={handleExplicitnessChange}
                  options={[
                    { id: 'explicit', label: t('settings.sdxl_explicitness_explicit', 'Explicit') },
                    { id: 'suggestive', label: t('settings.sdxl_explicitness_suggestive', 'Suggestive') },
                  ]}
                />
              }
            />

            <SettingRow
              title={t('settings.sdxl_framing_label', '1-on-1 Intimate Framing')}
              description={t(
                'settings.sdxl_framing_desc',
                'Choose first-person partner focus or wide framing showing both characters.'
              )}
              control={
                <SettingSegmented
                  ariaLabel={t('settings.sdxl_framing_label', '1-on-1 Intimate Framing')}
                  value={settings?.sdxl_intimate_framing || 'pov'}
                  disabled={saving}
                  onChange={handleFramingChange}
                  options={[
                    { id: 'pov', label: t('settings.sdxl_framing_pov', 'POV Focus') },
                    { id: 'duo', label: t('settings.sdxl_framing_duo', 'Duo Framing') },
                  ]}
                />
              }
            />
          </div>
        </CollapsibleSection>
      </SettingsGroup>
    </div>
  );
};

export default SettingsNarrationTab;

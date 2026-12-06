import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  Activity,
  Bell,
  Contrast,
  HardDrive,
  Layers,
  RefreshCw,
  Sparkles,
  Type,
  Volume2,
} from 'lucide-react';
import {
  DEFAULT_ACRYLIC_OPACITY,
  DEFAULT_TEXT_SCALE,
  DEFAULT_TTS_PITCH,
  DEFAULT_TTS_RATE,
  MAX_ACRYLIC_OPACITY,
  MAX_TEXT_SCALE,
  MAX_TTS_PITCH,
  MAX_TTS_RATE,
  MIN_ACRYLIC_OPACITY,
  MIN_TEXT_SCALE,
  MIN_TTS_PITCH,
  MIN_TTS_RATE,
  TEXT_SCALE_STEP,
  useUiPreferences,
} from '../../../theme/UiPreferencesProvider';
import {
  NARRATION_FONT_PRESETS,
  THEME_DEFAULT_FONT_ID,
  UI_FONT_PRESETS,
  resolveFontSelection,
} from '../../../utils/fonts';
import { playSfx, unlockAudio } from '../../../utils/audioEngine';
import {
  getAvailableVoices,
  getVoiceLanguageGroup,
  isSpeechSupported,
  stopSpeech,
  subscribeVoices,
} from '../../../utils/speechNarrator';
import {
  getNotificationPermission,
  isWebNotificationSupported,
  requestNotificationPermission,
} from '../../../utils/webNotifications';
import { clearOfflineChroniclesForUser } from '../../../utils/offlineChronicleStore';
import { CollapsibleSection, MotionButton } from '../../Common/MotionPrimitives';

const SettingsInterfaceTab = ({
  isOpen,
  settings,
  saving,
  updateSettings,
  user,
}) => {
  const { t } = useTranslation();
  const {
    acrylicMode,
    setAcrylicMode,
    acrylicOpacity,
    setAcrylicOpacity,
    textScale,
    setTextScale,
    illustratedBackdrops,
    setIllustratedBackdrops,
    uiFont,
    setUiFont,
    narrationFont,
    setNarrationFont,
    customFonts,
    customFontsLoading,
    refreshCustomFonts,
    ambientSceneBackdrop,
    setAmbientSceneBackdrop,
    rollRevealAnimation,
    setRollRevealAnimation,
    proseEntityLinks,
    setProseEntityLinks,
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
    notificationsEnabled,
    setNotificationsEnabled,
    notificationPreviews,
    setNotificationPreviews,
  } = useUiPreferences();

  const [voices, setVoices] = useState(() => getAvailableVoices());
  const speechSupported = isSpeechSupported();
  const webNotifySupported = isWebNotificationSupported();
  const [notifyPermission, setNotifyPermission] = useState(() => getNotificationPermission());
  const [offlineClearedNotice, setOfflineClearedNotice] = useState(false);

  useEffect(() => {
    if (!isOpen || !speechSupported) return undefined;
    setVoices(getAvailableVoices());
    return subscribeVoices(() => setVoices(getAvailableVoices()));
  }, [isOpen, speechSupported]);

  useEffect(() => {
    if (isOpen) {
      setNotifyPermission(getNotificationPermission());
      setOfflineClearedNotice(false);
      refreshCustomFonts();
    }
  }, [isOpen, refreshCustomFonts]);

  const uiResolved = resolveFontSelection(uiFont, 'ui', customFonts);
  const narrationResolved = resolveFontSelection(narrationFont, 'narration', customFonts);
  const hasFontOverride =
    uiFont !== THEME_DEFAULT_FONT_ID || narrationFont !== THEME_DEFAULT_FONT_ID;

  return (
    <div>
      {/* Section 0: Display & Atmosphere */}
      <div className="hk-flat-section space-y-3.5">
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <Sparkles size={16} className="text-fantasy-accent shrink-0" />
            <span className="font-semibold text-gray-100 text-sm">
              {t('settings.display_atmosphere', 'Display & Atmosphere')}
            </span>
          </div>
          <p className="text-xs text-gray-400 leading-relaxed">
            {t('settings.acrylic_mode_desc', 'Control frosted glass translucency across floating HUD windows.')}
          </p>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
          {[
            { id: 'full', icon: Sparkles, label: t('theme.acrylic_full', 'Full Acrylic') },
            { id: 'focused', icon: Layers, label: t('theme.acrylic_focused', 'Translucent') },
            { id: 'solid', icon: Contrast, label: t('theme.acrylic_solid', 'Solid') },
          ].map((m) => {
            const Icon = m.icon;
            const isSelected = acrylicMode === m.id;
            return (
              <MotionButton
                key={m.id}
                onClick={() => setAcrylicMode(m.id)}
                aria-pressed={isSelected}
                className={`p-2.5 rounded-xl text-left transition-all border flex items-center gap-2 ${
                  isSelected
                    ? 'bg-fantasy-accent/15 border-fantasy-accent text-fantasy-accent'
                    : 'bg-gray-500/10 border-fantasy-border/40 text-gray-300 hover:border-fantasy-border hover:text-gray-100'
                }`}
              >
                <Icon size={14} className="shrink-0" />
                <span className="text-xs font-semibold truncate">{m.label}</span>
              </MotionButton>
            );
          })}
        </div>

        {/* Translucency / Window Opacity Slider (auto-hidden in Solid mode) */}
        <CollapsibleSection isOpen={acrylicMode !== 'solid'}>
          <div className="space-y-2 pt-1">
            <div className="flex items-center justify-between gap-2">
              <div className="min-w-0">
                <span className="text-xs font-semibold text-gray-200 block">
                  {t('settings.acrylic_opacity', 'Window Opacity')}
                </span>
                <span className="text-[11px] text-gray-400 block">
                  {t('settings.acrylic_opacity_desc', 'Adjust frosted glass opacity from nearly transparent to nearly solid.')}
                </span>
              </div>
              <div className="flex items-center gap-1.5 shrink-0">
                {acrylicOpacity !== DEFAULT_ACRYLIC_OPACITY && (
                  <button
                    type="button"
                    onClick={() => {
                      if (acrylicMode === 'solid') setAcrylicMode('full');
                      setAcrylicOpacity(DEFAULT_ACRYLIC_OPACITY);
                    }}
                    className="text-[10px] font-semibold px-2 py-0.5 rounded-md border border-fantasy-border/50 text-gray-300 hover:text-fantasy-accent hover:border-fantasy-accent/50 transition-colors"
                  >
                    {t('settings.reset_default', 'Reset')}
                  </button>
                )}
                <span className="hk-chip hk-chip-accent font-mono tabular-nums">
                  {acrylicOpacity}%
                </span>
              </div>
            </div>
            <input
              type="range"
              min={MIN_ACRYLIC_OPACITY}
              max={MAX_ACRYLIC_OPACITY}
              step={1}
              value={acrylicOpacity}
              aria-label={t('settings.acrylic_opacity', 'Window Opacity')}
              onChange={(e) => {
                const next = Number(e.target.value);
                if (acrylicMode === 'solid') setAcrylicMode('full');
                setAcrylicOpacity(next);
              }}
              className="w-full h-1.5 rounded-full bg-gray-500/25 accent-fantasy-accent cursor-pointer"
            />
            <div className="grid grid-cols-3 items-center text-[10px] text-gray-400 font-medium">
              <span className="text-left">{t('settings.acrylic_transparent', 'Transparent')}</span>
              <span className="text-center">{t('settings.text_size_default', 'Default')}</span>
              <span className="text-right">{t('settings.acrylic_solid', 'Solid')}</span>
            </div>
          </div>
        </CollapsibleSection>

        {/* Text Size Scale Slider */}
        <div className="space-y-2 pt-1 border-t border-fantasy-border/25">
          <div className="flex items-center justify-between gap-2">
            <div className="min-w-0">
              <span className="text-xs font-semibold text-gray-200 flex items-center gap-1.5">
                <Type size={13} className="text-fantasy-accent shrink-0" />
                <span>{t('settings.text_size', 'Text Size')}</span>
              </span>
              <span className="text-[11px] text-gray-400 block mt-0.5">
                {t('settings.text_size_desc', 'Scale interface and narration text size. Panels and controls rescale automatically to prevent clipping.')}
              </span>
            </div>
            <div className="flex items-center gap-1.5 shrink-0">
              {textScale !== DEFAULT_TEXT_SCALE && (
                <button
                  type="button"
                  onClick={() => setTextScale(DEFAULT_TEXT_SCALE)}
                  className="text-[10px] font-semibold px-2 py-0.5 rounded-md border border-fantasy-border/50 text-gray-300 hover:text-fantasy-accent hover:border-fantasy-accent/50 transition-colors"
                >
                  {t('settings.reset_default', 'Reset')}
                </button>
              )}
              <span className="hk-chip hk-chip-accent font-mono tabular-nums">
                {textScale}%
              </span>
            </div>
          </div>
          <input
            type="range"
            min={MIN_TEXT_SCALE}
            max={MAX_TEXT_SCALE}
            step={TEXT_SCALE_STEP}
            value={textScale}
            aria-label={t('settings.text_size', 'Text Size')}
            onChange={(e) => setTextScale(Number(e.target.value))}
            className="w-full h-1.5 rounded-full bg-gray-500/25 accent-fantasy-accent cursor-pointer"
          />
          <div className="grid grid-cols-3 items-center text-[10px] text-gray-400 font-medium">
            <span className="text-left">{t('settings.text_size_smaller', 'Smaller')}</span>
            <span className="text-center">{t('settings.text_size_default', 'Default')}</span>
            <span className="text-right">{t('settings.text_size_larger', 'Larger')}</span>
          </div>
        </div>

        {/* Illustrated Backdrops vs Pattern Background Toggle */}
        <div className="flex items-center justify-between gap-4 pt-1">
          <div className="min-w-0">
            <span className="text-xs font-semibold text-gray-200 block">
              {t('settings.illustrated_backdrops', 'Illustrated Backdrops')}
            </span>
            <span className="text-[11px] text-gray-400 block">
              {t('settings.illustrated_backdrops_desc', 'Show full-screen scenario artwork. Turn off for a clean pattern background that highlights frosted glass.')}
            </span>
          </div>
          <button
            type="button"
            role="switch"
            aria-checked={illustratedBackdrops}
            aria-label={t('settings.illustrated_backdrops', 'Illustrated Backdrops')}
            onClick={() => setIllustratedBackdrops(!illustratedBackdrops)}
            className={`hk-toggle ${illustratedBackdrops ? 'is-on' : ''}`}
          />
        </div>

        <div className={`flex items-center justify-between gap-4 pt-1 transition-opacity ${illustratedBackdrops ? '' : 'opacity-50'}`}>
          <div className="min-w-0">
            <span className="text-xs font-semibold text-gray-200 block">
              {t('settings.ambient_backdrop', 'Ambient Scene Backdrop')}
            </span>
            <span className="text-[11px] text-gray-400 block">
              {t('settings.ambient_backdrop_desc', 'Softly blend live AI-generated scene illustrations into the full-screen background.')}
            </span>
          </div>
          <button
            type="button"
            role="switch"
            disabled={!illustratedBackdrops}
            aria-checked={ambientSceneBackdrop}
            aria-label={t('settings.ambient_backdrop', 'Ambient Scene Backdrop')}
            onClick={() => setAmbientSceneBackdrop(!ambientSceneBackdrop)}
            className={`hk-toggle ${ambientSceneBackdrop ? 'is-on' : ''} disabled:cursor-not-allowed`}
          />
        </div>

        {/* Roll Reveal Sweep Animation Toggle */}
        <div className="flex items-center justify-between gap-4 pt-2 border-t border-fantasy-border/25">
          <div className="min-w-0">
            <span className="text-xs font-semibold text-gray-200 block">
              {t('settings.roll_reveal_animation', 'Roll Reveal Sweep Animation')}
            </span>
            <span className="text-[11px] text-gray-400 block">
              {t(
                'settings.roll_reveal_animation_desc',
                'Show a brief probability sweep inside the newest turn check badge when percentages are enabled.'
              )}
            </span>
          </div>
          <button
            type="button"
            role="switch"
            aria-checked={rollRevealAnimation}
            aria-label={t('settings.roll_reveal_animation', 'Roll Reveal Sweep Animation')}
            onClick={() => setRollRevealAnimation(!rollRevealAnimation)}
            className={`hk-toggle ${rollRevealAnimation ? 'is-on' : ''}`}
          />
        </div>

        {/* Living Hypertext Prose Entity Links Toggle */}
        <div className="flex items-center justify-between gap-4 pt-1">
          <div className="min-w-0">
            <span className="text-xs font-semibold text-gray-200 block">
              {t('settings.prose_entity_links', 'Hypertext Entity Links')}
            </span>
            <span className="text-[11px] text-gray-400 block">
              {t(
                'settings.prose_entity_links_desc',
                'Subtly underline discovered NPCs, locations, clues, items, and lore in story prose for quick-peek cards.'
              )}
            </span>
          </div>
          <button
            type="button"
            role="switch"
            aria-checked={proseEntityLinks}
            aria-label={t('settings.prose_entity_links', 'Hypertext Entity Links')}
            onClick={() => setProseEntityLinks(!proseEntityLinks)}
            className={`hk-toggle ${proseEntityLinks ? 'is-on' : ''}`}
          />
        </div>
      </div>

      {/* Section 2: Typography & Custom Fonts */}
      <div className="hk-flat-section space-y-3.5">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="space-y-1 min-w-0 flex-1">
            <div className="flex items-center gap-2">
              <Type size={16} className="text-fantasy-accent shrink-0" />
              <span className="font-semibold text-gray-100 text-sm">
                {t('settings.fonts_title', 'Fonts')}
              </span>
            </div>
            <p className="text-xs text-gray-400 leading-relaxed">
              {t(
                'settings.fonts_desc',
                'Customize interface and story narration fonts independently, or drop .ttf/.otf/.woff/.woff2 files into custom_fonts/.'
              )}
            </p>
          </div>
          <div className="flex items-center gap-1.5 shrink-0">
            {hasFontOverride && (
              <button
                type="button"
                onClick={() => {
                  setUiFont(THEME_DEFAULT_FONT_ID);
                  setNarrationFont(THEME_DEFAULT_FONT_ID);
                }}
                className="text-[10px] font-semibold px-2.5 py-1 rounded-lg border border-fantasy-border/50 text-gray-300 hover:text-fantasy-accent hover:border-fantasy-accent/50 transition-colors"
              >
                {t('settings.reset_default', 'Reset')}
              </button>
            )}
            <button
              type="button"
              onClick={refreshCustomFonts}
              disabled={customFontsLoading}
              className="inline-flex items-center gap-1.5 text-[11px] font-semibold px-2.5 py-1 rounded-lg border border-fantasy-border/50 bg-gray-500/10 text-gray-200 hover:text-fantasy-accent hover:border-fantasy-accent/50 transition-colors disabled:opacity-50"
            >
              <RefreshCw
                size={12}
                className={customFontsLoading ? 'animate-spin' : ''}
              />
              <span>{t('settings.fonts_refresh', 'Refresh')}</span>
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div className="space-y-1.5 min-w-0">
            <label
              htmlFor="hk-ui-font-select"
              className="text-xs font-semibold text-gray-200 block"
            >
              {t('settings.font_interface', 'Interface Font')}
            </label>
            <select
              id="hk-ui-font-select"
              value={uiResolved.valid ? uiFont : THEME_DEFAULT_FONT_ID}
              onChange={(e) => setUiFont(e.target.value)}
              className="hk-input text-xs bg-fantasy-panel text-gray-100"
            >
              <optgroup label={t('settings.fonts_builtin', 'Built-in Presets')}>
                {UI_FONT_PRESETS.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.labelKey ? t(p.labelKey, p.defaultLabel) : p.label}
                  </option>
                ))}
              </optgroup>
              {customFonts.length > 0 && (
                <optgroup
                  label={t('settings.fonts_custom_group', 'Custom Fonts (custom_fonts/)')}
                >
                  {customFonts.map((cf) => (
                    <option key={cf.id} value={cf.id}>
                      {cf.label}
                    </option>
                  ))}
                </optgroup>
              )}
            </select>
          </div>

          <div className="space-y-1.5 min-w-0">
            <label
              htmlFor="hk-narration-font-select"
              className="text-xs font-semibold text-gray-200 block"
            >
              {t('settings.font_narration', 'Narration Font')}
            </label>
            <select
              id="hk-narration-font-select"
              value={
                narrationResolved.valid ? narrationFont : THEME_DEFAULT_FONT_ID
              }
              onChange={(e) => setNarrationFont(e.target.value)}
              className="hk-input text-xs bg-fantasy-panel text-gray-100"
            >
              <optgroup label={t('settings.fonts_builtin', 'Built-in Presets')}>
                {NARRATION_FONT_PRESETS.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.labelKey ? t(p.labelKey, p.defaultLabel) : p.label}
                  </option>
                ))}
              </optgroup>
              {customFonts.length > 0 && (
                <optgroup
                  label={t('settings.fonts_custom_group', 'Custom Fonts (custom_fonts/)')}
                >
                  {customFonts.map((cf) => (
                    <option key={cf.id} value={cf.id}>
                      {cf.label}
                    </option>
                  ))}
                </optgroup>
              )}
            </select>
          </div>
        </div>

        <div className="text-[11px] text-gray-400">
          {customFonts.length > 0 ? (
            <span className="text-fantasy-accent font-medium">
              {t('settings.fonts_custom_loaded', {
                count: customFonts.length,
                defaultValue: `${customFonts.length} custom font(s) loaded from custom_fonts/`,
              })}
            </span>
          ) : (
            <span>
              {t(
                'settings.fonts_empty_hint',
                'Drop .ttf, .otf, .woff, or .woff2 files into the custom_fonts/ folder, then click Refresh.'
              )}
            </span>
          )}
        </div>

        {/* Live Typography Preview */}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
          <div
            className="p-3 rounded-xl border border-fantasy-border/40 bg-black/25 space-y-1 min-w-0"
            style={{ fontFamily: uiResolved.stack || 'var(--font-sans)' }}
          >
            <div className="text-[10px] font-semibold uppercase tracking-wider text-fantasy-accent">
              {t('settings.font_preview_ui', 'Interface Preview')}
            </div>
            <div className="text-xs text-gray-100 font-semibold">
              HP 300/300 • MP 75/75 • Turn 12
            </div>
            <div className="text-[11px] text-gray-400">
              {t(
                'settings.font_preview_ui_sample',
                'Menus, buttons, stats, and action pills use this font.'
              )}
            </div>
          </div>

          <div
            className="p-3 rounded-xl border border-fantasy-border/40 bg-black/25 space-y-1 min-w-0"
            style={{
              fontFamily:
                narrationResolved.stack ||
                "ui-serif, Georgia, Cambria, 'Times New Roman', Times, serif",
            }}
          >
            <div
              className="text-[10px] font-semibold uppercase tracking-wider text-fantasy-accent"
              style={{ fontFamily: uiResolved.stack || 'var(--font-sans)' }}
            >
              {t('settings.font_preview_narration', 'Narration Preview')}
            </div>
            <p className="text-sm text-gray-100 leading-relaxed">
              {t(
                'settings.font_preview_narration_sample',
                'Lantern light flickers across the wet cobblestones as an unspoken promise lingers in the rain.'
              )}{' '}
              <strong>Bold</strong> · <em>Italic</em>
            </p>
          </div>
        </div>
      </div>

      {/* Section 4: Combat UI Toggles */}
      <div className="hk-flat-section space-y-3">
        <label className="text-xs font-semibold text-gray-300 uppercase tracking-wider flex items-center gap-1.5">
          <Activity size={14} className="text-fantasy-accent" />
          {t('settings.combat_interface', 'Combat Interface')}
        </label>
        <div className="flex items-center justify-between gap-4">
          <div>
            <span className="text-xs font-semibold text-gray-200 block">
              {t('settings.show_enemy_hp', 'Show Enemy Health Bars')}
            </span>
            <span className="text-[11px] text-gray-400">
              {t('settings.show_enemy_hp_desc', 'Display exact HP values and visual bars for enemies')}
            </span>
          </div>
          <button
            type="button"
            role="switch"
            aria-checked={(settings.show_enemy_hp ?? 1) === 1}
            aria-label={t('settings.show_enemy_hp', 'Show Enemy Health Bars')}
            onClick={() => updateSettings({ show_enemy_hp: (settings.show_enemy_hp ?? 1) === 1 ? 0 : 1 })}
            disabled={saving}
            className={`hk-toggle ${(settings.show_enemy_hp ?? 1) === 1 ? 'is-on' : ''}`}
          />
        </div>
        <div className="flex items-center justify-between gap-4">
          <div>
            <span className="text-xs font-semibold text-gray-200 block">
              {t('settings.show_enemy_intent', 'Show Combat Intent')}
            </span>
            <span className="text-[11px] text-gray-400">
              {t('settings.show_enemy_intent_desc', 'Display what actions enemies are planning')}
            </span>
          </div>
          <button
            type="button"
            role="switch"
            aria-checked={(settings.show_enemy_intent ?? 1) === 1}
            aria-label={t('settings.show_enemy_intent', 'Show Combat Intent')}
            onClick={() => updateSettings({ show_enemy_intent: (settings.show_enemy_intent ?? 1) === 1 ? 0 : 1 })}
            disabled={saving}
            className={`hk-toggle ${(settings.show_enemy_intent ?? 1) === 1 ? 'is-on' : ''}`}
          />
        </div>
      </div>

      {/* Section 5: Procedural SFX Audio & Read-Aloud Narration (TTS) */}
      <div className="hk-flat-section space-y-3.5">
        <div className="flex items-center justify-between gap-2">
          <label className="text-xs font-semibold text-gray-300 uppercase tracking-wider flex items-center gap-1.5">
            <Volume2 size={14} className="text-fantasy-accent" />
            <span>{t('audio.section_title', 'Audio & Voice Narration')}</span>
          </label>
          <button
            type="button"
            onClick={() => {
              unlockAudio();
              playSfx('checkSuccess', { enabled: true, volume: sfxVolume > 0 ? sfxVolume : 0.35 });
            }}
            className="text-[10.5px] font-semibold px-2.5 py-0.5 rounded-lg border border-fantasy-border/50 bg-gray-500/10 text-gray-200 hover:text-fantasy-accent hover:border-fantasy-accent/50 transition-colors"
          >
            {t('audio.test_sfx', 'Test Sound')}
          </button>
        </div>

        {/* SFX Enabled Toggle */}
        <div className="flex items-center justify-between gap-4">
          <div>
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
                <div>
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

      {/* Section 6: Background Notifications & Offline Cache */}
      <div className="hk-flat-section space-y-3">
        <div className="flex items-center justify-between gap-2">
          <label className="text-xs font-semibold text-gray-300 uppercase tracking-wider flex items-center gap-1.5">
            <Bell size={14} className="text-fantasy-accent" />
            <span>{t('notifications.section_title', 'Background Alerts & Offline Cache')}</span>
          </label>
          <span className="hk-chip text-[10px] font-mono">
            {t(`notifications.perm_${notifyPermission}`, notifyPermission)}
          </span>
        </div>

        <div className="flex items-center justify-between gap-4">
          <div>
            <span className="text-xs font-semibold text-gray-200 block">
              {t('notifications.enable_label', 'Background Tab Notifications')}
            </span>
            <span className="text-[11px] text-gray-400">
              {t('notifications.enable_desc', 'Show a desktop alert only when another tab is focused and your turn or DM arrives.')}
            </span>
          </div>
          <button
            type="button"
            role="switch"
            disabled={!webNotifySupported}
            aria-checked={notificationsEnabled}
            aria-label={t('notifications.enable_label', 'Background Tab Notifications')}
            onClick={async () => {
              const next = !notificationsEnabled;
              if (next && webNotifySupported && getNotificationPermission() === 'default') {
                const perm = await requestNotificationPermission();
                setNotifyPermission(perm);
                setNotificationsEnabled(perm === 'granted');
                return;
              }
              setNotifyPermission(getNotificationPermission());
              setNotificationsEnabled(next);
            }}
            className={`hk-toggle ${notificationsEnabled ? 'is-on' : ''} disabled:cursor-not-allowed`}
          />
        </div>

        <div className={`flex items-center justify-between gap-4 transition-opacity ${notificationsEnabled ? '' : 'opacity-55'}`}>
          <div>
            <span className="text-xs font-semibold text-gray-200 block">
              {t('notifications.previews_label', 'Show notification previews')}
            </span>
            <span className="text-[11px] text-gray-400">
              {t('notifications.previews_desc', 'When off (recommended for privacy), alerts use spoiler-free generic text.')}
            </span>
          </div>
          <button
            type="button"
            role="switch"
            aria-checked={notificationPreviews}
            aria-label={t('notifications.previews_label', 'Show notification previews')}
            onClick={() => setNotificationPreviews(!notificationPreviews)}
            className={`hk-toggle ${notificationPreviews ? 'is-on' : ''}`}
          />
        </div>

        {user?.user_id && (
          <div className="pt-2.5 border-t border-fantasy-border/25 flex items-center justify-between gap-3 flex-wrap">
            <div className="min-w-0">
              <span className="text-xs font-semibold text-gray-200 flex items-center gap-1.5">
                <HardDrive size={13} className="text-fantasy-accent shrink-0" />
                <span>{t('offline.cache_title', 'Offline Chronicle Cache')}</span>
              </span>
              <span className="text-[11px] text-gray-400 block mt-0.5">
                {offlineClearedNotice
                  ? t('offline.cache_cleared', 'Offline chronicle cache cleared.')
                  : t('offline.cache_desc', 'Automatically clears when you sign out and stays off in Share Mode.')}
              </span>
            </div>
            <MotionButton
              type="button"
              onClick={async () => {
                await clearOfflineChroniclesForUser(user.user_id);
                setOfflineClearedNotice(true);
              }}
              className="hk-btn hk-btn-ghost h-8 px-2.5 text-xs text-rose-300 border border-rose-500/35 hover:bg-rose-500/15"
            >
              {t('offline.clear_cache', 'Clear Offline Cache')}
            </MotionButton>
          </div>
        )}
      </div>
    </div>
  );
};

export default SettingsInterfaceTab;

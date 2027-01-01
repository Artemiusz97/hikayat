import { useEffect } from 'react';
import { useTranslation } from 'react-i18next';
import { Contrast, Layers, RefreshCw, Sparkles, Type } from 'lucide-react';
import {
  DEFAULT_ACRYLIC_OPACITY,
  DEFAULT_BACKDROP_SCRIM_INTENSITY,
  DEFAULT_TEXT_SCALE,
  MAX_ACRYLIC_OPACITY,
  MAX_BACKDROP_SCRIM_INTENSITY,
  MAX_TEXT_SCALE,
  MIN_ACRYLIC_OPACITY,
  MIN_BACKDROP_SCRIM_INTENSITY,
  MIN_TEXT_SCALE,
  TEXT_SCALE_STEP,
  useUiPreferences,
} from '../../../theme/UiPreferencesProvider';
import {
  NARRATION_FONT_PRESETS,
  THEME_DEFAULT_FONT_ID,
  UI_FONT_PRESETS,
  resolveFontSelection,
} from '../../../utils/fonts';
import { CollapsibleSection } from '../../Common/MotionPrimitives';
import {
  SettingRow,
  SettingSegmented,
  SettingSliderRow,
  SettingToggleRow,
  SettingsGroup,
} from './SettingsPrimitives';

const SettingsInterfaceTab = ({ isOpen }) => {
  const { t } = useTranslation();
  const {
    acrylicMode,
    setAcrylicMode,
    hudLayoutStyle,
    setHudLayoutStyle,
    acrylicOpacity,
    setAcrylicOpacity,
    backdropScrimIntensity,
    setBackdropScrimIntensity,
    textScale,
    setTextScale,
    illustratedBackdrops,
    uiFont,
    setUiFont,
    narrationFont,
    setNarrationFont,
    customFonts,
    customFontsLoading,
    refreshCustomFonts,
    ambientSceneBackdrop,
    setAmbientSceneBackdrop,
    weatherAmbientParticles,
    setWeatherAmbientParticles,
    reducedEffects,
    setReducedEffects,
  } = useUiPreferences();

  useEffect(() => {
    if (isOpen) {
      refreshCustomFonts();
    }
  }, [isOpen, refreshCustomFonts]);

  const uiResolved = resolveFontSelection(uiFont, 'ui', customFonts);
  const narrationResolved = resolveFontSelection(narrationFont, 'narration', customFonts);
  const hasFontOverride =
    uiFont !== THEME_DEFAULT_FONT_ID || narrationFont !== THEME_DEFAULT_FONT_ID;

  return (
    <div>
      {/* Section 1: Window & Scale */}
      <SettingsGroup
        title={t('settings.group_window_scale', 'Window & Scale')}
        icon={Sparkles}
      >
        <SettingRow
          title={t('settings.window_style', 'Window Style')}
          control={
            <SettingSegmented
              ariaLabel={t('settings.window_style', 'Window Style')}
              value={acrylicMode}
              onChange={setAcrylicMode}
              options={[
                { id: 'full', icon: Sparkles, label: t('theme.acrylic_full', 'Full Acrylic') },
                { id: 'focused', icon: Layers, label: t('theme.acrylic_focused', 'Translucent') },
                { id: 'solid', icon: Contrast, label: t('theme.acrylic_solid', 'Solid') },
              ]}
            />
          }
        />

        <CollapsibleSection isOpen={acrylicMode !== 'solid'}>
          <div className="pt-1">
            <SettingSliderRow
              title={t('settings.acrylic_opacity', 'Window Opacity')}
              value={acrylicOpacity}
              displayValue={`${acrylicOpacity}%`}
              min={MIN_ACRYLIC_OPACITY}
              max={MAX_ACRYLIC_OPACITY}
              step={1}
              showReset={acrylicOpacity !== DEFAULT_ACRYLIC_OPACITY}
              resetLabel={t('settings.reset_default', 'Reset')}
              onReset={() => {
                if (acrylicMode === 'solid') setAcrylicMode('full');
                setAcrylicOpacity(DEFAULT_ACRYLIC_OPACITY);
              }}
              onChange={(e) => {
                const next = Number(e.target.value);
                if (acrylicMode === 'solid') setAcrylicMode('full');
                setAcrylicOpacity(next);
              }}
              labels={[
                t('settings.acrylic_transparent', 'Transparent'),
                t('settings.text_size_default', 'Default'),
                t('settings.acrylic_solid', 'Solid'),
              ]}
            />
          </div>
        </CollapsibleSection>

        <div className="pt-2 border-t border-fantasy-border/25">
          <SettingRow
            testId="setting-hud-layout-row"
            title={t('settings.hud_layout', 'HUD Layout')}
            description={
              hudLayoutStyle === 'style_2'
                ? t(
                    'settings.hud_layout_desc_style_2',
                    'Controls & status top-left · Scene rail flush to top.'
                  )
                : hudLayoutStyle === 'style_3'
                  ? t(
                      'settings.hud_layout_desc_style_3',
                      'Time, Calendar & Weather centered · Scene rail flush to top.'
                    )
                  : t(
                      'settings.hud_layout_desc_style_1',
                      'Controls top-left · Time, Calendar & Weather top-right.'
                    )
            }
            control={
              <SettingSegmented
                ariaLabel={t('settings.hud_layout', 'HUD Layout')}
                value={hudLayoutStyle}
                onChange={setHudLayoutStyle}
                options={[
                  { id: 'style_1', label: t('settings.hud_layout_style_1', 'Style 1') },
                  { id: 'style_2', label: t('settings.hud_layout_style_2', 'Style 2') },
                  { id: 'style_3', label: t('settings.hud_layout_style_3', 'Style 3') },
                ]}
              />
            }
          />
        </div>

        <div className="pt-2 border-t border-fantasy-border/25">
          <SettingSliderRow
            title={t('settings.text_size', 'Text Size')}
            value={textScale}
            displayValue={`${textScale}%`}
            min={MIN_TEXT_SCALE}
            max={MAX_TEXT_SCALE}
            step={TEXT_SCALE_STEP}
            showReset={textScale !== DEFAULT_TEXT_SCALE}
            resetLabel={t('settings.reset_default', 'Reset')}
            onReset={() => setTextScale(DEFAULT_TEXT_SCALE)}
            onChange={(e) => setTextScale(Number(e.target.value))}
            labels={[
              t('settings.text_size_smaller', 'Smaller'),
              t('settings.text_size_default', 'Default'),
              t('settings.text_size_larger', 'Larger'),
            ]}
          />
        </div>
      </SettingsGroup>

      {/* Section 2: Visual Effects */}
      <SettingsGroup
        title={t('settings.group_visual_effects', 'Visual Effects')}
        icon={Layers}
      >
        <SettingToggleRow
          title={t('settings.ambient_backdrop', 'Ambient Scene Backdrop')}
          description={t(
            'settings.ambient_backdrop_desc',
            'Softly blend live AI-generated scene illustrations into the full-screen background.'
          )}
          checked={ambientSceneBackdrop}
          disabled={!illustratedBackdrops}
          dimmed={!illustratedBackdrops}
          onChange={() => setAmbientSceneBackdrop(!ambientSceneBackdrop)}
        />

        <div className="pt-2 border-t border-fantasy-border/25">
          <SettingSliderRow
            testId="setting-backdrop-scrim-row"
            title={t('backdrop.scrim_intensity', 'Scrim & Theme Tint')}
            description={t(
              'backdrop.scrim_intensity_desc',
              'Control theme dimming and ambient tint over background artwork. Set to 0% for raw wallpaper colors.'
            )}
            value={backdropScrimIntensity}
            displayValue={
              backdropScrimIntensity === 0
                ? t('backdrop.scrim_off', 'Off')
                : `${backdropScrimIntensity}%`
            }
            min={MIN_BACKDROP_SCRIM_INTENSITY}
            max={MAX_BACKDROP_SCRIM_INTENSITY}
            step={1}
            disabled={!illustratedBackdrops}
            dimmed={!illustratedBackdrops}
            showReset={backdropScrimIntensity !== DEFAULT_BACKDROP_SCRIM_INTENSITY}
            resetLabel={t('settings.reset_default', 'Reset')}
            onReset={() => setBackdropScrimIntensity(DEFAULT_BACKDROP_SCRIM_INTENSITY)}
            onChange={(e) => setBackdropScrimIntensity(Number(e.target.value))}
            labels={[
              t('backdrop.scrim_off', 'Off'),
              t('backdrop.scrim_subtle', 'Subtle'),
              t('backdrop.scrim_default', 'Default'),
            ]}
          />
        </div>

        <SettingToggleRow
          title={t('settings.weather_particles_title', 'Ambient Weather Particles')}
          description={t(
            'settings.weather_particles_desc',
            'Show subtle falling rain, snow, mist, or sakura drifting gently behind the story surface.'
          )}
          checked={weatherAmbientParticles}
          onChange={() => setWeatherAmbientParticles(!weatherAmbientParticles)}
        />

        <SettingToggleRow
          title={t('settings.reduced_effects_title', 'Reduced Effects')}
          description={t(
            'settings.reduced_effects_desc',
            'Disable frosted-glass blur, particle overlays, and UI animations for smoother performance or lower motion.'
          )}
          checked={reducedEffects}
          onChange={() => setReducedEffects(!reducedEffects)}
        />
      </SettingsGroup>

      {/* Section 3: Fonts */}
      <SettingsGroup
        title={t('settings.fonts_title', 'Fonts')}
        icon={Type}
        action={
          <>
            {hasFontOverride && (
              <button
                type="button"
                onClick={() => {
                  setUiFont(THEME_DEFAULT_FONT_ID);
                  setNarrationFont(THEME_DEFAULT_FONT_ID);
                }}
                className="text-xs font-semibold px-2.5 py-1 rounded-lg border border-fantasy-border/50 text-gray-200 hover:text-fantasy-accent hover:border-fantasy-accent/50 transition-colors"
              >
                {t('settings.reset_default', 'Reset')}
              </button>
            )}
            <button
              type="button"
              onClick={refreshCustomFonts}
              disabled={customFontsLoading}
              className="inline-flex items-center gap-1.5 text-xs font-semibold px-2.5 py-1 rounded-lg border border-fantasy-border/50 bg-gray-500/10 text-gray-200 hover:text-fantasy-accent hover:border-fantasy-accent/50 transition-colors disabled:opacity-60"
            >
              <RefreshCw
                size={12}
                className={customFontsLoading ? 'animate-spin' : ''}
                aria-hidden="true"
              />
              <span>{t('settings.fonts_refresh', 'Refresh')}</span>
            </button>
          </>
        }
      >
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div className="space-y-1.5 min-w-0">
            <label
              htmlFor="hk-ui-font-select"
              className="text-xs font-semibold text-gray-100 block"
            >
              {t('settings.font_interface', 'Interface Font')}
            </label>
            <select
              id="hk-ui-font-select"
              value={uiResolved.valid ? uiFont : THEME_DEFAULT_FONT_ID}
              onChange={(e) => setUiFont(e.target.value)}
              className="hk-input h-9 text-xs bg-fantasy-panel text-gray-100"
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
              className="text-xs font-semibold text-gray-100 block"
            >
              {t('settings.font_narration', 'Narration Font')}
            </label>
            <select
              id="hk-narration-font-select"
              value={narrationResolved.valid ? narrationFont : THEME_DEFAULT_FONT_ID}
              onChange={(e) => setNarrationFont(e.target.value)}
              className="hk-input h-9 text-xs bg-fantasy-panel text-gray-100"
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

        <p className="text-xs leading-snug">
          {customFonts.length > 0 ? (
            <span className="text-fantasy-accent font-medium">
              {t('settings.fonts_custom_loaded', {
                count: customFonts.length,
                defaultValue: `${customFonts.length} custom font(s) loaded from custom_fonts/`,
              })}
            </span>
          ) : (
            <span className="text-gray-300">
              {t(
                'settings.fonts_empty_hint',
                'Drop .ttf, .otf, .woff, or .woff2 files into the custom_fonts/ folder, then click Refresh.'
              )}
            </span>
          )}
        </p>

        {/* Live Typography Preview */}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
          <div
            className="p-2.5 rounded-xl border border-fantasy-border/35 bg-gray-500/10 space-y-1 min-w-0"
            style={{ fontFamily: uiResolved.stack || 'var(--font-sans)' }}
          >
            <div className="text-[11px] font-semibold uppercase tracking-wider text-fantasy-accent">
              {t('settings.font_preview_ui', 'Interface Preview')}
            </div>
            <div className="text-xs text-gray-100 font-semibold">
              HP 300/300 • MP 75/75 • Turn 12
            </div>
            <div className="text-xs text-gray-300 leading-snug">
              {t(
                'settings.font_preview_ui_sample',
                'Menus, buttons, stats, and action pills use this font.'
              )}
            </div>
          </div>

          <div
            className="p-2.5 rounded-xl border border-fantasy-border/35 bg-gray-500/10 space-y-1 min-w-0"
            style={{
              fontFamily:
                narrationResolved.stack ||
                "ui-serif, Georgia, Cambria, 'Times New Roman', Times, serif",
            }}
          >
            <div
              className="text-[11px] font-semibold uppercase tracking-wider text-fantasy-accent"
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
      </SettingsGroup>
    </div>
  );
};

export default SettingsInterfaceTab;

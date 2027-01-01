import { useId, useRef, useState } from 'react';
import { Check, Image as ImageIcon, ImageOff, Wand2 } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import {
  BACKDROP_GROUPS,
  BACKDROP_META,
  DEFAULT_BACKDROP_MODE,
  resolveActiveBackdropId,
  resolveAutoBackdropId,
} from '../../theme/backgrounds';
import { useOptionalTheme } from '../../theme/ThemeProvider';
import {
  DEFAULT_BACKDROP_SCRIM_INTENSITY,
  MAX_BACKDROP_SCRIM_INTENSITY,
  MIN_BACKDROP_SCRIM_INTENSITY,
  useUiPreferences,
} from '../../theme/UiPreferencesProvider';
import { SettingSliderRow } from '../Modals/settings/SettingsPrimitives';
import AnchoredPopover from './AnchoredPopover';

/** Full background image picker (used inside Settings and the header popover). */
export const BackdropGrid = ({
  compact = false,
  session = null,
  isMenu = false,
  showPatternToggle = true,
  onPicked,
}) => {
  const { t } = useTranslation();
  const themeCtx = useOptionalTheme();
  const activeTheme = themeCtx?.activeTheme ?? null;
  const {
    backdropMode,
    illustratedBackdrops,
    setIllustratedBackdrops,
    selectBackdrop,
    backdropScrimIntensity,
    setBackdropScrimIntensity,
  } = useUiPreferences();
  const groupHeadingPrefix = useId();

  const autoBackdropId = resolveAutoBackdropId({ session, isMenu, activeTheme });
  const activeBackdropId = resolveActiveBackdropId({
    session,
    isMenu,
    activeTheme,
    backdropMode,
  });
  const isAuto = illustratedBackdrops && backdropMode === DEFAULT_BACKDROP_MODE;
  const autoMeta = BACKDROP_META[autoBackdropId] || BACKDROP_META.menu;
  const autoLabel = t(autoMeta.labelKey, autoMeta.defaultLabel);

  return (
    <div className="space-y-3.5">
      <div className="space-y-2">
        <button
          type="button"
          role="switch"
          aria-checked={isAuto}
          onClick={() =>
            selectBackdrop(isAuto ? autoBackdropId : DEFAULT_BACKDROP_MODE)
          }
          className={`w-full flex items-center gap-3 rounded-lg border px-3 py-2.5 text-left ${
            isAuto
              ? 'border-fantasy-accent/60 bg-fantasy-accent/10'
              : 'border-fantasy-border bg-black/20 hover:border-fantasy-accent/40'
          }`}
        >
          <span
            className={`grid place-items-center w-8 h-8 rounded-md shrink-0 ${
              isAuto ? 'bg-fantasy-accent text-black' : 'bg-black/30 text-gray-400'
            }`}
          >
            <Wand2 size={16} />
          </span>
          <span className="flex-1 min-w-0">
            <span className="block text-sm font-semibold text-gray-100 leading-snug">
              {t('backdrop.auto', 'Match theme & realm')}
            </span>
            <span className="block text-xs text-gray-400 leading-snug">
              {isAuto
                ? t('backdrop.auto_active', {
                    name: autoLabel,
                    defaultValue: `Auto · ${autoLabel}`,
                  })
                : t(
                    'backdrop.auto_desc',
                    'Follows your theme defaults and current scenario'
                  )}
            </span>
          </span>
          <span
            className={`hk-toggle shrink-0 ${isAuto ? 'is-on' : ''}`}
            aria-hidden="true"
          />
        </button>

        {showPatternToggle && (
          <button
            type="button"
            role="switch"
            aria-checked={!illustratedBackdrops}
            onClick={() => setIllustratedBackdrops(!illustratedBackdrops)}
            className={`w-full flex items-center gap-3 rounded-lg border px-3 py-2 text-left ${
              !illustratedBackdrops
                ? 'border-fantasy-accent/60 bg-fantasy-accent/10'
                : 'border-fantasy-border bg-black/20 hover:border-fantasy-accent/40'
            }`}
          >
            <span
              className={`grid place-items-center w-8 h-8 rounded-md shrink-0 ${
                !illustratedBackdrops
                  ? 'bg-fantasy-accent text-black'
                  : 'bg-black/30 text-gray-400'
              }`}
            >
              <ImageOff size={16} />
            </span>
            <span className="flex-1 min-w-0">
              <span className="block text-sm font-semibold text-gray-100 leading-snug">
                {t('backdrop.pattern_only', 'Pattern only')}
              </span>
              <span className="block text-xs text-gray-400 leading-snug">
                {t(
                  'backdrop.pattern_only_desc',
                  'Hide background artwork for a clean frosted-glass surface'
                )}
              </span>
            </span>
            <span
              className={`hk-toggle shrink-0 ${!illustratedBackdrops ? 'is-on' : ''}`}
              aria-hidden="true"
            />
          </button>
        )}

        {illustratedBackdrops && (
          <div className="pt-2.5 border-t border-fantasy-border/40">
            <SettingSliderRow
              testId="backdrop-scrim-slider"
              title={t('backdrop.scrim_intensity', 'Scrim & Theme Tint')}
              value={backdropScrimIntensity}
              displayValue={
                backdropScrimIntensity === 0
                  ? t('backdrop.scrim_off', 'Off')
                  : `${backdropScrimIntensity}%`
              }
              min={MIN_BACKDROP_SCRIM_INTENSITY}
              max={MAX_BACKDROP_SCRIM_INTENSITY}
              step={1}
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
        )}
      </div>

      {BACKDROP_GROUPS.map((group) => {
        const headingId = `${groupHeadingPrefix}-${group.id}`;
        return (
          <section key={group.id} aria-labelledby={headingId} className="space-y-2">
            <h4
              id={headingId}
              className="px-0.5 text-[11px] font-semibold uppercase tracking-wider text-gray-400"
            >
              {t(group.labelKey, group.defaultLabel)}
            </h4>
            <div
              className={`grid gap-2 ${
                compact ? 'grid-cols-2' : 'grid-cols-2 sm:grid-cols-3 md:grid-cols-4'
              }`}
            >
              {group.backdropIds.map((id) => {
                const meta = BACKDROP_META[id];
                if (!meta) return null;
                const selected = illustratedBackdrops && !isAuto && backdropMode === id;
                const showing = illustratedBackdrops && activeBackdropId === id;
                return (
                  <button
                    key={id}
                    type="button"
                    aria-pressed={selected}
                    onClick={() => {
                      selectBackdrop(id);
                      onPicked?.(id);
                    }}
                    className={`group relative flex flex-col gap-1.5 rounded-lg border p-1.5 text-left ${
                      selected
                        ? 'border-fantasy-accent ring-2 ring-fantasy-accent/30'
                        : showing
                          ? 'border-fantasy-accent/55'
                          : 'border-fantasy-border hover:border-gray-500'
                    }`}
                  >
                    <span className="relative block w-full aspect-[16/9] overflow-hidden rounded-md bg-black/30">
                      <img
                        src={meta.url}
                        alt=""
                        loading="lazy"
                        decoding="async"
                        className="w-full h-full object-cover transition-transform duration-300 group-hover:scale-[1.03]"
                      />
                    </span>
                    <span className="block px-0.5 pb-0.5 text-[11px] font-medium text-gray-200 leading-tight min-w-0 break-words">
                      {t(meta.labelKey, meta.defaultLabel)}
                    </span>
                    {selected && (
                      <span className="absolute top-2.5 right-2.5 grid place-items-center w-5 h-5 rounded-full bg-fantasy-accent text-black shadow">
                        <Check size={12} strokeWidth={3} />
                      </span>
                    )}
                  </button>
                );
              })}
            </div>
          </section>
        );
      })}
    </div>
  );
};

/** Compact header button + viewport-aware backdrop gallery popover. */
const BackdropSwitcher = ({
  align = 'end',
  session = null,
  isMenu = false,
  className = '',
}) => {
  const { t } = useTranslation();
  const themeCtx = useOptionalTheme();
  const activeTheme = themeCtx?.activeTheme ?? null;
  const { backdropMode, illustratedBackdrops } = useUiPreferences();
  const [open, setOpen] = useState(false);
  const btnRef = useRef(null);

  const isCustomOverride =
    illustratedBackdrops && backdropMode !== DEFAULT_BACKDROP_MODE;
  const activeBackdropId = resolveActiveBackdropId({
    session,
    isMenu,
    activeTheme,
    backdropMode,
  });
  const activeMeta = BACKDROP_META[activeBackdropId] || BACKDROP_META.menu;
  const activeLabel = t(activeMeta.labelKey, activeMeta.defaultLabel);
  const baseTitle = t('backdrop.title', 'Background Image');
  const fullLabel = !illustratedBackdrops
    ? `${baseTitle}: ${t('backdrop.pattern_only', 'Pattern only')}`
    : isCustomOverride
      ? `${baseTitle}: ${activeLabel}`
      : `${baseTitle}: ${t('backdrop.auto_active', {
          name: activeLabel,
          defaultValue: `Auto · ${activeLabel}`,
        })}`;

  return (
    <div className={`relative ${className}`}>
      <button
        ref={btnRef}
        type="button"
        data-testid="backdrop-switcher-btn"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        aria-haspopup="dialog"
        title={fullLabel}
        aria-label={fullLabel}
        className={`hk-icon-btn relative ${isCustomOverride ? 'text-fantasy-accent' : ''}`}
      >
        {illustratedBackdrops ? <ImageIcon size={16} /> : <ImageOff size={16} />}
        {isCustomOverride && (
          <span
            aria-hidden="true"
            className="w-1.5 h-1.5 rounded-full bg-fantasy-accent absolute top-1.5 right-1.5"
          />
        )}
      </button>
      <AnchoredPopover
        anchorRef={btnRef}
        open={open}
        onClose={() => setOpen(false)}
        width={408}
        align={align}
        label={baseTitle}
        className="p-3"
      >
        <div className="mb-2.5 px-0.5 text-xs font-semibold text-gray-400">
          {baseTitle}
        </div>
        <BackdropGrid
          compact
          session={session}
          isMenu={isMenu}
          showPatternToggle
        />
      </AnchoredPopover>
    </div>
  );
};

export default BackdropSwitcher;

import { CalendarDays, CloudSun, RefreshCw, Skull, Sparkles } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import {
  SEASONS_ORDER,
  WEATHER_ARCHETYPES,
  formatSeasonLabel,
  formatWeatherLabel,
  normalizeSeasonLength,
  resolveLocalizedFestivalTitle,
} from '../../../utils/calendarFormat';
import { MotionButton } from '../../Common/MotionPrimitives';

const DebugCalendarSection = ({
  session,
  uiLang,
  debugBusy,
  isTemporalStasis,
  sbYear,
  setSbYear,
  sbSeason,
  setSbSeason,
  sbDay,
  setSbDay,
  sbWeather,
  setSbWeather,
  availableFestivals,
  sbFestivalId,
  setSbFestivalId,
  effSeasonalIntensityLabel,
  effComfortMeta,
  effCondChips,
  effApexSummary,
  onDebugUpdate,
}) => {
  const { t } = useTranslation();

  return (
    <div className="space-y-2.5 pt-2">
      <div className="space-y-1.5">
        <div className="text-[11px] font-semibold text-gray-200 flex items-center gap-1.5">
          <CalendarDays size={12} className="text-fantasy-accent shrink-0" aria-hidden="true" />
          <span>{t('settings.sandbox_jump_date', 'Jump to Calendar Date')}</span>
        </div>
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-1.5 items-end">
          <label className="block space-y-1 text-[11px] text-gray-300">
            <span>{t('settings.sandbox_year_label', 'Year')}</span>
            <input
              type="number"
              min={1}
              max={9999}
              value={sbYear}
              data-testid="sandbox-year-input"
              onChange={(e) => setSbYear(Math.max(1, Math.min(9999, Number(e.target.value) || 1)))}
              className="w-full px-2 py-1 rounded-lg bg-fantasy-panel/70 border border-fantasy-border/45 text-xs text-gray-100 tabular-nums"
            />
          </label>
          <label className="block space-y-1 text-[11px] text-gray-300">
            <span>{t('settings.sandbox_season_label', 'Season')}</span>
            <select
              value={sbSeason}
              data-testid="sandbox-season-select"
              onChange={(e) => setSbSeason(e.target.value)}
              className="w-full px-2 py-1 rounded-lg bg-fantasy-panel/70 border border-fantasy-border/45 text-xs text-gray-100"
            >
              {SEASONS_ORDER.map((s) => (
                <option key={s} value={s}>
                  {formatSeasonLabel(s, t)}
                </option>
              ))}
            </select>
          </label>
          <label className="block space-y-1 text-[11px] text-gray-300">
            <span>{t('settings.sandbox_day_label', 'Day')}</span>
            <input
              type="number"
              min={1}
              max={normalizeSeasonLength(session?.season_length)}
              value={sbDay}
              data-testid="sandbox-day-input"
              onChange={(e) => {
                const maxD = normalizeSeasonLength(session?.season_length);
                setSbDay(Math.max(1, Math.min(maxD, Number(e.target.value) || 1)));
              }}
              className="w-full px-2 py-1 rounded-lg bg-fantasy-panel/70 border border-fantasy-border/45 text-xs text-gray-100 tabular-nums"
            />
          </label>
          <MotionButton
            type="button"
            data-testid="sandbox-apply-date-btn"
            disabled={!session?.id || debugBusy || isTemporalStasis}
            onClick={() =>
              onDebugUpdate(
                {
                  action: 'set_calendar_date',
                  session_id: session?.id,
                  target_year: sbYear,
                  target_season: sbSeason,
                  target_day_of_season: sbDay,
                },
                `${formatSeasonLabel(sbSeason, t)} ${sbDay}, ${t('calendar.year_short', {
                  year: sbYear,
                  defaultValue: `Yr ${sbYear}`,
                })}`
              )
            }
            className="py-1 px-2.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-emerald-200 text-xs font-semibold leading-snug transition-colors disabled:opacity-45 disabled:cursor-not-allowed"
          >
            {t('settings.sandbox_apply_date', 'Set Date')}
          </MotionButton>
        </div>
      </div>

      <div className="space-y-1.5 pt-2 border-t border-fantasy-border/25">
        <div className="text-[11px] font-semibold text-gray-200 flex items-center gap-1.5">
          <Sparkles size={12} className="text-amber-300 shrink-0" aria-hidden="true" />
          <span>{t('settings.sandbox_jump_festival_label', 'Jump to Festival')}</span>
        </div>
        <div
          data-testid="sandbox-jump-festival-section"
          className="grid grid-cols-[minmax(0,1fr)_auto] gap-1.5 items-center"
        >
          <select
            value={sbFestivalId}
            data-testid="sandbox-festival-select"
            aria-label={t('settings.sandbox_jump_festival_label', 'Jump to Festival')}
            disabled={!session?.id || availableFestivals.length === 0}
            onChange={(e) => setSbFestivalId(e.target.value)}
            className="w-full px-2 py-1 rounded-lg bg-fantasy-panel/70 border border-fantasy-border/45 text-xs text-gray-100 disabled:opacity-50"
          >
            {availableFestivals.length === 0 ? (
              <option value="">
                {t('settings.sandbox_no_festivals', 'No festivals loaded')}
              </option>
            ) : (
              SEASONS_ORDER.map((sKey) => {
                const group = availableFestivals.filter((f) => f.season === sKey);
                if (group.length === 0) return null;
                return (
                  <optgroup key={sKey} label={formatSeasonLabel(sKey, t)}>
                    {group.map((f) => {
                      const fTitle = resolveLocalizedFestivalTitle(f, uiLang, t);
                      const sShort = formatSeasonLabel(f.season, t, { short: true });
                      const yrSuffix =
                        Number(f.min_year || 1) > 1
                          ? ` · ${t('calendar.year_short', {
                              year: f.min_year,
                              defaultValue: `Yr ${f.min_year}`,
                            })}+`
                          : '';
                      return (
                        <option key={f.id} value={f.id}>
                          {`${f.emoji || '🎉'} ${fTitle} (${sShort} ${f.start_day}${yrSuffix})`}
                        </option>
                      );
                    })}
                  </optgroup>
                );
              })
            )}
          </select>
          <MotionButton
            type="button"
            data-testid="sandbox-jump-festival-btn"
            disabled={!session?.id || !sbFestivalId || debugBusy || isTemporalStasis}
            onClick={() => {
              const picked = availableFestivals.find((f) => f.id === sbFestivalId);
              const pickedTitle = picked
                ? resolveLocalizedFestivalTitle(picked, uiLang, t)
                : sbFestivalId;
              onDebugUpdate(
                {
                  action: 'jump_to_festival',
                  session_id: session?.id,
                  festival_id: sbFestivalId,
                },
                pickedTitle
              );
            }}
            className="py-1 px-3 rounded-lg bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/40 text-amber-200 text-xs font-semibold leading-snug transition-colors disabled:opacity-45 disabled:cursor-not-allowed"
          >
            {t('settings.sandbox_jump_festival_btn', 'Jump')}
          </MotionButton>
        </div>
      </div>

      <div className="space-y-1.5 pt-2 border-t border-fantasy-border/25">
        <div className="text-[11px] font-semibold text-gray-200 flex items-center gap-1.5">
          <CloudSun size={12} className="text-sky-300 shrink-0" aria-hidden="true" />
          <span>{t('settings.sandbox_weather_label', 'Weather Override')}</span>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-1.5 items-center">
          <select
            value={sbWeather}
            data-testid="sandbox-weather-select"
            aria-label={t('settings.sandbox_weather_label', 'Weather Override')}
            onChange={(e) => setSbWeather(e.target.value)}
            className="w-full px-2 py-1 rounded-lg bg-fantasy-panel/70 border border-fantasy-border/45 text-xs text-gray-100"
          >
            {WEATHER_ARCHETYPES.map((arch) => (
              <option key={arch} value={arch}>
                {formatWeatherLabel({ archetype: arch }, t)}
              </option>
            ))}
          </select>
          <MotionButton
            type="button"
            data-testid="sandbox-lock-weather-btn"
            disabled={!session?.id || debugBusy}
            onClick={() =>
              onDebugUpdate(
                {
                  action: 'set_weather_override',
                  session_id: session?.id,
                  weather_override: sbWeather,
                },
                formatWeatherLabel({ archetype: sbWeather }, t)
              )
            }
            className="py-1 px-2.5 rounded-lg bg-sky-500/15 hover:bg-sky-500/25 border border-sky-500/40 text-sky-200 text-xs font-semibold leading-snug transition-colors disabled:opacity-45 disabled:cursor-not-allowed"
          >
            {t('settings.sandbox_weather_apply', 'Lock Weather')}
          </MotionButton>
          <MotionButton
            type="button"
            data-testid="sandbox-clear-weather-btn"
            disabled={!session?.id || debugBusy}
            onClick={() =>
              onDebugUpdate(
                {
                  action: 'reset_weather_override',
                  session_id: session?.id,
                },
                t('settings.sandbox_weather_clear', 'Clear Weather Lock')
              )
            }
            className="py-1 px-2.5 rounded-lg bg-gray-500/15 hover:bg-gray-500/25 border border-fantasy-border/40 text-gray-200 text-xs font-semibold leading-snug transition-colors disabled:opacity-45 disabled:cursor-not-allowed"
          >
            {t('settings.sandbox_weather_clear', 'Clear Weather Lock')}
          </MotionButton>
        </div>
      </div>

      <div className="space-y-1.5 pt-2 border-t border-fantasy-border/25">
        <div
          data-testid="sandbox-seasonal-telemetry"
          className="grid grid-cols-2 gap-1.5 text-left text-[11px]"
        >
          <div className="flex items-center justify-between gap-1.5 px-2 py-1 rounded border border-fantasy-border/30 bg-white/5">
            <span className="text-gray-300">{t('settings.seasonal_telemetry_intensity', 'Intensity')}</span>
            <span className="font-semibold text-amber-200">{effSeasonalIntensityLabel}</span>
          </div>
          <div className="flex items-center justify-between gap-1.5 px-2 py-1 rounded border border-fantasy-border/30 bg-white/5">
            <span className="text-gray-300">{t('settings.seasonal_telemetry_comfort', 'Comfort')}</span>
            <span className="font-semibold text-sky-200">{effComfortMeta ? effComfortMeta.label : '—'}</span>
          </div>
          <div className="flex items-center justify-between gap-1.5 px-2 py-1 rounded border border-fantasy-border/30 bg-white/5">
            <span className="text-gray-300">{t('settings.seasonal_telemetry_modifiers', 'Active Modifiers')}</span>
            <span className="font-mono font-bold text-gray-100 tabular-nums">{effCondChips.length}</span>
          </div>
          <div className="flex items-center justify-between gap-1.5 px-2 py-1 rounded border border-fantasy-border/30 bg-white/5">
            <span className="text-gray-300">{t('settings.seasonal_telemetry_apex', 'Apex Contract')}</span>
            <span className="font-semibold text-rose-200 break-words">{effApexSummary}</span>
          </div>
        </div>

        <div className="grid grid-cols-2 gap-1.5">
          <MotionButton
            type="button"
            data-testid="sandbox-spawn-apex-btn"
            disabled={!session?.id || debugBusy || isTemporalStasis}
            onClick={() =>
              onDebugUpdate(
                {
                  action: 'spawn_seasonal_apex',
                  session_id: session?.id,
                },
                t(
                  'settings.sandbox_spawn_apex_notice',
                  'Seasonal Apex Contract checked / spawned!'
                )
              )
            }
            className="py-1 px-2.5 rounded-lg bg-rose-500/15 hover:bg-rose-500/25 border border-rose-500/40 text-rose-200 text-xs font-semibold flex items-center justify-center gap-1 leading-snug text-center transition-colors disabled:opacity-45 disabled:cursor-not-allowed"
          >
            <Skull size={12} className="shrink-0" aria-hidden="true" />
            <span>{t('settings.sandbox_spawn_apex_btn', 'Spawn Seasonal Apex Contract')}</span>
          </MotionButton>
          <MotionButton
            type="button"
            data-testid="sandbox-refresh-shop-btn"
            disabled={!session?.id || debugBusy || isTemporalStasis}
            onClick={() =>
              onDebugUpdate(
                {
                  action: 'force_festival_shop_refresh',
                  session_id: session?.id,
                },
                t(
                  'settings.sandbox_refresh_shop_notice',
                  'Seasonal & festival shop cache cleared!'
                )
              )
            }
            className="py-1 px-2.5 rounded-lg bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/40 text-amber-200 text-xs font-semibold flex items-center justify-center gap-1 leading-snug text-center transition-colors disabled:opacity-45 disabled:cursor-not-allowed"
          >
            <RefreshCw size={12} className="shrink-0" aria-hidden="true" />
            <span>{t('settings.sandbox_refresh_shop_btn', 'Force Shop Seasonal Refresh')}</span>
          </MotionButton>
        </div>
      </div>
    </div>
  );
};

export default DebugCalendarSection;

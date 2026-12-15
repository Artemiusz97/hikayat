import { useMemo } from 'react';
import { useTranslation } from 'react-i18next';
import {
  CalendarDays,
  Gauge,
  Home,
  Hourglass,
  Sliders,
  Thermometer,
  X,
} from 'lucide-react';
import { AcrylicModal, MotionButton } from '../Common/MotionPrimitives';
import {
  formatFeelBandLabel,
  formatForecastTempRange,
  formatSeasonDate,
  formatSeasonalIntensityLabel,
  formatWeatherFrontStatus,
  formatWeatherLabel,
  formatWeatherPeriodLabel,
  formatWeatherTemp,
  getCalendarWeekdayLabel,
  getConditionChipMeta,
  getSeasonMeta,
  getWeatherIconMeta,
  normalizeTodayPeriods,
  resolveActiveConditionsState,
  resolveClientCalendarDate,
  resolveWeatherFrontMeta,
} from '../../utils/calendarFormat';

const WeatherForecastModal = ({
  isOpen,
  onClose,
  session,
  onSwitchToCalendar = null,
}) => {
  const { t } = useTranslation();

  const weather = session?.weather || null;
  const calendarDate = useMemo(() => resolveClientCalendarDate(session), [session]);
  const seasonMeta = getSeasonMeta(calendarDate.season);
  const SeasonIcon = seasonMeta.Icon;

  const active = weather?.active || {
    archetype: 'clear',
    feel_band: 'mild',
    period: 'morning',
  };
  const activeMeta = getWeatherIconMeta(active);
  const ActiveWeatherIcon = activeMeta.Icon;
  const activeTempText = formatWeatherTemp(active, t);
  const activeFeelText = formatFeelBandLabel(active.feel_band, t, active.feel_label || '');
  const isIndoor = Boolean(weather?.is_indoor || active.is_indoor);
  const isOverride = Boolean(weather?.is_override || active.is_override);
  const isStasis = Boolean(weather?.is_temporal_stasis || calendarDate.is_temporal_stasis);
  const pausedWeather = weather?.mortal_world_paused || null;
  const pausedMeta = pausedWeather ? getWeatherIconMeta(pausedWeather) : null;
  const PausedIcon = pausedMeta?.Icon || null;

  const activeConditions = useMemo(() => resolveActiveConditionsState(session), [session]);
  const intensityLabel = formatSeasonalIntensityLabel(activeConditions.intensity, t);
  const suppressedReason = useMemo(() => {
    if (isStasis || activeConditions.suppressedReason === 'stasis') return 'stasis';
    if (activeConditions.suppressedReason === 'sealed_domain') return 'sealed_domain';
    if (isIndoor || activeConditions.suppressedReason === 'indoor') return 'indoor';
    if (activeConditions.suppressedReason === 'cozy' || activeConditions.intensity === 'cozy') {
      return 'cozy';
    }
    return '';
  }, [activeConditions.suppressedReason, activeConditions.intensity, isIndoor, isStasis]);

  const visibleConditionChips = useMemo(() => {
    if (suppressedReason === 'stasis') return [];
    if (suppressedReason === 'indoor' || suppressedReason === 'sealed_domain') {
      return activeConditions.chips.filter(
        (c) =>
          c?.category === 'comfort' ||
          c?.category === 'shelter' ||
          c?.id === 'sheltered_indoor'
      );
    }
    if (suppressedReason === 'cozy') {
      return activeConditions.chips.filter(
        (c) => c?.category !== 'combat' && c?.category !== 'elemental' && c?.category !== 'hazard'
      );
    }
    return activeConditions.chips;
  }, [activeConditions.chips, suppressedReason]);

  const intensityBadgeClass =
    activeConditions.intensity === 'cozy'
      ? 'bg-emerald-500/15 text-emerald-200 border border-emerald-400/35'
      : activeConditions.intensity === 'harsh'
        ? 'bg-rose-500/15 text-rose-200 border border-rose-400/35'
        : 'bg-sky-500/15 text-sky-200 border border-sky-400/35';

  const suppressedNoticeText = suppressedReason
    ? suppressedReason === 'stasis'
      ? t(
          'weather.suppressed_stasis',
          'Temporal Stasis suspends all outdoor seasonal weather modifiers here.'
        )
      : suppressedReason === 'indoor'
        ? t(
            'weather.suppressed_indoor',
            'Sheltered indoors — outdoor elemental shifts, rain soak, and wind acoustics are muted.'
          )
        : suppressedReason === 'sealed_domain'
          ? t(
              'weather.suppressed_sealed_domain',
              'Sealed Anomaly Domain overrides outdoor weather modifiers.'
            )
          : t(
              'weather.suppressed_cozy',
              'Cozy Mode active — combat and exposure weather penalties are disabled.'
            )
    : '';

  const todayPeriods = useMemo(() => normalizeTodayPeriods(weather?.today_periods), [weather?.today_periods]);
  const forecastList = useMemo(
    () => (Array.isArray(weather?.forecast_7d) ? weather.forecast_7d : []),
    [weather?.forecast_7d]
  );
  const activeFront = useMemo(
    () => (!isStasis ? resolveWeatherFrontMeta(weather?.active_front, t) : null),
    [isStasis, weather?.active_front, t]
  );
  const activeFrontStatus = useMemo(
    () => (!isStasis && weather?.active_front ? formatWeatherFrontStatus(weather.active_front, t) : ''),
    [isStasis, weather?.active_front, t]
  );
  const upcomingFront = useMemo(
    () => (!isStasis ? resolveWeatherFrontMeta(weather?.upcoming_front_advisory, t) : null),
    [isStasis, weather?.upcoming_front_advisory, t]
  );
  const upcomingFrontStatus = useMemo(
    () =>
      !isStasis && weather?.upcoming_front_advisory
        ? formatWeatherFrontStatus(weather.upcoming_front_advisory, t)
        : '',
    [isStasis, weather?.upcoming_front_advisory, t]
  );

  return (
    <AcrylicModal
      isOpen={isOpen}
      onClose={onClose}
      label={t('weather.modal_title', 'Weather & Atmosphere')}
      maxWidthClass="max-w-4xl"
    >
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-2 px-4 sm:px-5 py-3.5 border-b border-fantasy-border/35 shrink-0">
        <div className="flex items-center gap-2.5 min-w-0">
          <span className={`w-8 h-8 rounded-xl grid place-items-center shrink-0 ${activeMeta.badgeClass}`}>
            <ActiveWeatherIcon size={17} className={activeMeta.colorClass} aria-hidden="true" />
          </span>
          <div>
            <h2 className="font-rpg font-bold text-base sm:text-lg text-gray-100 leading-snug">
              {t('weather.modal_title', 'Weather & Atmosphere')}
            </h2>
            <p className="text-xs text-gray-400">
              {t('weather.modal_subtitle', 'Current Sky & 7-Day Outlook')}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {typeof onSwitchToCalendar === 'function' && (
            <MotionButton
              type="button"
              onClick={onSwitchToCalendar}
              data-testid="weather-switch-to-calendar"
              className="px-3 py-1.5 rounded-xl border border-fantasy-border/45 bg-fantasy-panel/75 hover:border-fantasy-accent/55 text-xs font-semibold text-gray-200 hover:text-fantasy-accent inline-flex items-center gap-1.5 whitespace-nowrap"
            >
              <CalendarDays size={14} className="shrink-0" aria-hidden="true" />
              <span>{t('weather.view_calendar', 'Open Almanac')}</span>
            </MotionButton>
          )}
          <MotionButton
            type="button"
            onClick={onClose}
            aria-label={t('common.close', 'Close')}
            className="p-1.5 rounded-lg text-gray-400 hover:text-white hover:bg-gray-500/15 transition-colors"
          >
            <X size={18} />
          </MotionButton>
        </div>
      </div>

      {/* Scrollable Body */}
      <div className="flex-1 min-h-0 overflow-y-auto overscroll-contain px-4 sm:px-5 py-4 space-y-4 custom-scrollbar">
        {/* Current Conditions Hero */}
        <section
          data-testid="weather-hero-card"
          className="rounded-2xl border border-fantasy-border/40 bg-fantasy-panel/75 p-4 space-y-3"
        >
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <span className={`w-12 h-12 rounded-2xl grid place-items-center shrink-0 ${activeMeta.badgeClass}`}>
                <ActiveWeatherIcon size={24} className={activeMeta.colorClass} aria-hidden="true" />
              </span>
              <div>
                <div className="text-[11px] font-bold uppercase tracking-wider text-gray-400">
                  {t('weather.current_conditions', 'Current Conditions')} ·{' '}
                  {formatWeatherPeriodLabel(active.period || 'morning', t)}
                </div>
                <div className="text-lg font-rpg font-bold text-gray-100">
                  {formatWeatherLabel(active, t)}
                </div>
                <div className="flex items-center gap-1.5 text-xs text-gray-300 mt-0.5">
                  <SeasonIcon size={13} className={seasonMeta.colorClass} aria-hidden="true" />
                  <span>{formatSeasonDate(calendarDate, t)}</span>
                </div>
              </div>
            </div>

            <div className="flex flex-col items-end gap-1">
              <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-xl border border-white/15 bg-black/25">
                <Thermometer size={14} className="text-amber-300" aria-hidden="true" />
                {active.show_temp_c === true ? (
                  <span className="text-sm font-bold text-gray-100 tabular-nums">
                    {activeTempText}
                    {activeFeelText ? ` · ${activeFeelText}` : ''}
                  </span>
                ) : (
                  <span className="text-sm font-semibold text-gray-100">
                    {activeFeelText || activeTempText}
                  </span>
                )}
              </div>
              <span className="text-[10px] text-gray-400 uppercase tracking-wider">
                {t('weather.thermal_feel', 'Thermal Feel')}
              </span>
            </div>
          </div>

          {(isIndoor || isOverride || isStasis) && (
            <div className="flex flex-wrap items-center gap-2 pt-1">
              {isIndoor && (
                <span className="px-2.5 py-1 rounded-lg text-[11px] font-semibold bg-amber-500/15 text-amber-200 border border-amber-400/35 inline-flex items-center gap-1.5">
                  <Home size={12} aria-hidden="true" />
                  <span>{t('weather.indoor_badge', 'Indoors (Sheltered)')}</span>
                </span>
              )}
              {isOverride && (
                <span className="px-2.5 py-1 rounded-lg text-[11px] font-semibold bg-violet-500/15 text-violet-200 border border-violet-400/35 inline-flex items-center gap-1.5">
                  <Sliders size={12} aria-hidden="true" />
                  <span>{t('weather.override_badge', 'Sandbox Override')}</span>
                </span>
              )}
              {isStasis && (
                <span className="px-2.5 py-1 rounded-lg text-[11px] font-semibold bg-cyan-500/15 text-cyan-200 border border-cyan-400/35 inline-flex items-center gap-1.5">
                  <Hourglass size={12} aria-hidden="true" />
                  <span>{t('calendar.stasis_pill_hint', 'Temporal Stasis')}</span>
                </span>
              )}
            </div>
          )}

          {/* Active Conditions Strip */}
          <div className="pt-2.5 border-t border-fantasy-border/25 space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-[11px] font-bold uppercase tracking-wider text-gray-300">
                {t('weather.active_conditions_title', 'Active Conditions')}
              </span>
              <span
                data-testid="weather-intensity-badge"
                className={`px-2 py-0.5 rounded-full text-[11px] font-semibold inline-flex items-center gap-1 leading-snug ${intensityBadgeClass}`}
              >
                <Gauge size={11} aria-hidden="true" />
                <span>{intensityLabel}</span>
              </span>
            </div>

            {suppressedNoticeText && (
              <p
                data-testid="weather-conditions-suppressed"
                className="text-xs text-gray-300/90 leading-relaxed bg-black/20 border border-fantasy-border/30 rounded-xl px-3 py-1.5"
              >
                {suppressedNoticeText}
              </p>
            )}

            <div
              data-testid="weather-active-conditions"
              className="flex flex-wrap items-center gap-1.5"
            >
              {visibleConditionChips.length > 0 ? (
                visibleConditionChips.map((chip, idx) => {
                  const chipMeta = getConditionChipMeta(chip, t);
                  const ChipIcon = chipMeta.Icon;
                  return (
                    <span
                      key={`${chipMeta.id}-${idx}`}
                      data-testid={`weather-condition-chip-${chipMeta.id}`}
                      title={chipMeta.detail || chipMeta.label}
                      className={`px-2.5 py-1 rounded-full text-[11px] font-semibold inline-flex items-center gap-1.5 leading-snug ${chipMeta.pillClass}`}
                    >
                      <ChipIcon size={12} className={chipMeta.colorClass} aria-hidden="true" />
                      <span>{chipMeta.label}</span>
                    </span>
                  );
                })
              ) : !suppressedNoticeText ? (
                <span className="text-xs text-gray-400 leading-snug">
                  {t(
                    'weather.active_conditions_calm',
                    'Skies are calm with no active weather modifiers.'
                  )}
                </span>
              ) : null}
            </div>
          </div>
        </section>

        {/* Named Weather Front Active / 2-Day Advance Advisory Banner */}
        {!isStasis && (activeFront || upcomingFront) && (
          <section
            data-testid="weather-front-banner"
            className="space-y-2"
          >
            {activeFront && (() => {
              const FrontIcon = activeFront.Icon;
              const sevLabel =
                activeFront.severity === 'severe'
                  ? t('weather.front_severity_severe', 'Severe')
                  : t('weather.front_severity_moderate', 'Moderate');
              return (
                <div
                  data-testid="weather-active-front-card"
                  className={`rounded-2xl border p-3.5 flex flex-wrap items-start justify-between gap-2.5 ${activeFront.bannerClass}`}
                >
                  <div className="flex items-start gap-2.5 min-w-0 flex-1">
                    <span className={`w-8 h-8 rounded-xl grid place-items-center shrink-0 ${activeFront.badgeClass}`}>
                      <FrontIcon size={16} className={activeFront.colorClass} aria-hidden="true" />
                    </span>
                    <div className="min-w-0 space-y-0.5">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="text-[10px] font-bold uppercase tracking-wider text-gray-300">
                          {t('weather.active_front_label', 'Active Weather Front')}
                        </span>
                        <span className={`px-2 py-0.5 rounded-full text-[10px] font-semibold leading-snug ${activeFront.pillClass}`}>
                          {sevLabel}
                        </span>
                      </div>
                      <div className="text-sm font-rpg font-bold text-gray-100 leading-snug">
                        {activeFront.name}
                      </div>
                      {activeFrontStatus && (
                        <div className="text-xs text-gray-200/90 tabular-nums leading-snug">
                          {activeFrontStatus}
                        </div>
                      )}
                    </div>
                  </div>
                </div>
              );
            })()}
            {upcomingFront && (() => {
              const AdvIcon = upcomingFront.Icon;
              return (
                <div
                  data-testid="weather-upcoming-front-advisory"
                  className={`rounded-2xl border border-dashed p-3 flex flex-wrap items-start justify-between gap-2.5 ${upcomingFront.bannerClass}`}
                >
                  <div className="flex items-start gap-2.5 min-w-0 flex-1">
                    <span className={`w-8 h-8 rounded-xl grid place-items-center shrink-0 ${upcomingFront.badgeClass}`}>
                      <AdvIcon size={16} className={upcomingFront.colorClass} aria-hidden="true" />
                    </span>
                    <div className="min-w-0 space-y-0.5">
                      <div className="text-[10px] font-bold uppercase tracking-wider text-gray-300">
                        {t('weather.upcoming_front_label', 'Incoming Front Advisory')}
                      </div>
                      <div className="text-sm font-semibold text-gray-100 leading-snug">
                        {upcomingFront.name}
                      </div>
                      {upcomingFrontStatus && (
                        <div className="text-xs text-gray-200/90 leading-snug">
                          {upcomingFrontStatus}
                        </div>
                      )}
                    </div>
                  </div>
                </div>
              );
            })()}
          </section>
        )}

        {/* Mortal World (Paused) Card during Temporal Stasis */}
        {pausedWeather && PausedIcon && (
          <section
            data-testid="weather-mortal-paused-card"
            className="rounded-2xl border border-cyan-500/35 bg-cyan-950/35 p-3.5 flex flex-wrap items-center justify-between gap-3"
          >
            <div className="flex items-start gap-2.5 min-w-0">
              <span className="w-8 h-8 rounded-lg bg-cyan-500/15 ring-1 ring-cyan-400/35 grid place-items-center shrink-0">
                <Hourglass size={15} className="text-cyan-300" aria-hidden="true" />
              </span>
              <div className="min-w-0 space-y-0.5">
                <h3 className="text-xs font-bold uppercase tracking-wider text-cyan-200">
                  {t('weather.mortal_world_paused_title', 'Mortal World (Paused)')}
                </h3>
                <p className="text-xs text-cyan-100/80">
                  {t('weather.mortal_world_paused_desc', 'Atmospheric conditions in the mortal realm hold steady until your return.')}
                </p>
              </div>
            </div>
            <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-xl bg-black/30 border border-cyan-400/25">
              <PausedIcon size={15} className={pausedMeta.colorClass} aria-hidden="true" />
              <span className="text-xs font-semibold text-gray-100">
                {formatWeatherLabel(pausedWeather, t)}
              </span>
              {formatWeatherTemp(pausedWeather, t) && (
                <span className="text-xs text-cyan-200 tabular-nums">
                  · {formatWeatherTemp(pausedWeather, t)}
                </span>
              )}
            </div>
          </section>
        )}

        {/* Today's 4-Period Progression */}
        {todayPeriods.length > 0 && (
          <section className="space-y-2">
            <h3 className="text-xs font-bold uppercase tracking-wider text-gray-300">
              {t('weather.today_periods_title', "Today's 4-Period Progression")}
            </h3>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
              {todayPeriods.map((entry, idx) => {
                const meta = getWeatherIconMeta(entry);
                const PIcon = meta.Icon;
                return (
                  <div
                    key={entry.period || idx}
                    data-testid={`weather-period-${entry.period || idx}`}
                    className={`rounded-xl border p-3 space-y-1.5 ${
                      entry.is_current
                        ? 'border-fantasy-accent bg-fantasy-accent/15'
                        : 'border-fantasy-border/35 bg-fantasy-panel/60'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-1">
                      <span className="text-[11px] font-bold uppercase tracking-wider text-gray-300">
                        {formatWeatherPeriodLabel(entry.period, t)}
                      </span>
                      {entry.is_current && (
                        <span className="px-1.5 py-px rounded text-[10px] font-bold bg-fantasy-accent/25 text-fantasy-accent">
                          {t('weather.now_badge', 'Now')}
                        </span>
                      )}
                    </div>
                    <div className="flex items-center gap-2">
                      <PIcon size={16} className={meta.colorClass} aria-hidden="true" />
                      <span className="text-xs font-semibold text-gray-100">
                        {formatWeatherLabel(entry, t, { short: true })}
                      </span>
                    </div>
                    <div className="text-[11px] text-gray-300 tabular-nums">
                      {formatWeatherTemp(entry, t)}
                    </div>
                  </div>
                );
              })}
            </div>
          </section>
        )}

        {/* 7-Day Deterministic Forecast */}
        <section className="space-y-2">
          <h3 className="text-xs font-bold uppercase tracking-wider text-gray-300">
            {t('weather.forecast_7d_title', '7-Day Outlook')}
          </h3>
          {forecastList.length === 0 ? (
            <div className="rounded-xl border border-fantasy-border/30 bg-black/20 p-4 text-xs text-gray-400">
              {t('weather.forecast_unavailable', 'Forecast data will appear once the session advances.')}
            </div>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              {forecastList.map((dayItem, idx) => {
                const meta = getWeatherIconMeta(dayItem);
                const FIcon = meta.Icon;
                const dateLabel = formatSeasonDate(dayItem, t, { short: true, includeYear: false });
                const weekdayText = getCalendarWeekdayLabel(
                  dayItem?.weekday_index != null || dayItem?.day_of_season != null ? dayItem : idx + 1,
                  t,
                  { short: true }
                );
                const rangeText = formatForecastTempRange(dayItem, t);
                const dayFrontMeta = !isStasis ? resolveWeatherFrontMeta(dayItem?.weather_front, t) : null;
                const DayFrontIcon = dayFrontMeta?.Icon || null;

                return (
                  <div
                    key={`fc-${dayItem.total_day ?? dayItem.day_offset ?? idx}`}
                    data-testid={`weather-forecast-day-${dayItem.day_offset ?? idx}`}
                    className="rounded-xl border border-fantasy-border/35 bg-fantasy-panel/60 p-3 flex flex-wrap items-center justify-between gap-2.5"
                  >
                    <div className="flex items-center gap-2.5 min-w-0 flex-1">
                      <span className={`w-8 h-8 rounded-lg grid place-items-center shrink-0 ${meta.badgeClass}`}>
                        <FIcon size={16} className={meta.colorClass} aria-hidden="true" />
                      </span>
                      <div className="min-w-0 space-y-0.5">
                        <div className="text-xs font-bold text-gray-100">
                          {weekdayText} · {dateLabel}
                        </div>
                        <div className="text-xs text-gray-300">
                          {formatWeatherLabel(dayItem, t)}
                        </div>
                        {dayFrontMeta && DayFrontIcon && (
                          <span
                            data-testid={`weather-forecast-front-${dayItem.day_offset ?? idx}`}
                            className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold leading-snug mt-0.5 ${dayFrontMeta.pillClass}`}
                          >
                            <DayFrontIcon size={10} className={dayFrontMeta.colorClass} aria-hidden="true" />
                            <span>{dayFrontMeta.shortName}</span>
                          </span>
                        )}
                      </div>
                    </div>
                    {rangeText && (
                      <span className="text-xs font-semibold text-gray-200 tabular-nums whitespace-nowrap shrink-0">
                        {rangeText}
                      </span>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </section>
      </div>
    </AcrylicModal>
  );
};

export default WeatherForecastModal;

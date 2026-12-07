import { useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  CalendarDays,
  ChevronLeft,
  ChevronRight,
  CloudSun,
  Hourglass,
  Sunrise,
  Sunset,
  X,
} from 'lucide-react';
import { apiCall } from '../../api/client';
import { AcrylicModal, MotionButton } from '../Common/MotionPrimitives';
import { formatClockTime } from '../../utils/timeFormat';
import {
  buildFallbackYearOverview,
  formatForecastTempRange,
  formatSeasonDate,
  formatSeasonLabel,
  formatWeatherLabel,
  formatWeatherTemp,
  getCalendarWeekdayLabel,
  getSeasonMeta,
  getWeatherIconMeta,
  isSessionTemporalStasis,
  resolveClientCalendarDate,
} from '../../utils/calendarFormat';

const CalendarModal = ({
  isOpen,
  onClose,
  session,
  userId = null,
  clockFormat = '24h',
  onSwitchToWeather = null,
}) => {
  const { t } = useTranslation();

  const getDayKey = (d) => `${d?.year ?? 1}-${d?.season ?? 'spring'}-${d?.day_of_season ?? 1}`;

  const sid = session?.id ?? session?.session_id ?? null;
  const seasonLen = session?.season_length ?? session?.calendar?.season_length ?? 14;
  const currDay = session?.current_day ?? session?.day ?? session?.calendar?.total_day ?? 1;
  const clientToday = useMemo(() => resolveClientCalendarDate(session), [session]);
  const clientTodayRef = useRef(clientToday);
  clientTodayRef.current = clientToday;

  const [viewedYear, setViewedYear] = useState(() => clientToday.year || 1);
  const [fetchedOverview, setFetchedOverview] = useState(null);
  const [loading, setLoading] = useState(false);
  const [selectedDayKey, setSelectedDayKey] = useState(() => getDayKey(clientToday));

  useEffect(() => {
    setFetchedOverview(null);
    if (!isOpen) return;
    const snapToday = clientTodayRef.current;
    setViewedYear(snapToday.year || 1);
    setSelectedDayKey(getDayKey(snapToday));
  }, [isOpen, sid]);

  useEffect(() => {
    if (!isOpen) return undefined;
    const uid = userId ?? session?.user_id ?? session?.host_user_id;
    if (!sid || !uid) {
      setFetchedOverview(null);
      return undefined;
    }

    const controller = new AbortController();
    let active = true;
    setLoading(true);

    apiCall(
      `/api/adventure/${sid}/calendar?user_id=${encodeURIComponent(uid)}&year=${viewedYear}`,
      { signal: controller.signal }
    )
      .then((res) => {
        if (!active || !res || typeof res !== 'object') return;
        setFetchedOverview(res);
      })
      .catch(() => {
        if (active) setFetchedOverview(null);
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
      controller.abort();
    };
  }, [isOpen, sid, session?.user_id, session?.host_user_id, userId, viewedYear, seasonLen, currDay]);

  const fallbackOverview = useMemo(
    () => buildFallbackYearOverview(session, viewedYear, t),
    [session, viewedYear, t]
  );

  const overview = useMemo(() => {
    if (
      fetchedOverview &&
      Number(fetchedOverview.year) === Number(viewedYear) &&
      (!sid || String(fetchedOverview.session_id ?? '') === String(sid)) &&
      Number(fetchedOverview.season_length ?? seasonLen) === Number(seasonLen) &&
      Number(
        fetchedOverview.today?.total_day ?? fetchedOverview.calendar?.total_day ?? currDay
      ) === Number(currDay)
    ) {
      return fetchedOverview;
    }
    return fallbackOverview;
  }, [fetchedOverview, viewedYear, sid, seasonLen, currDay, fallbackOverview]);

  const seasonsList = useMemo(
    () => (Array.isArray(overview?.seasons) ? overview.seasons : fallbackOverview.seasons),
    [overview, fallbackOverview]
  );

  const allDaysFlat = useMemo(() => {
    const out = [];
    for (const s of seasonsList) {
      const days = Array.isArray(s.weeks) ? s.weeks.flat() : Array.isArray(s.days) ? s.days : [];
      for (const d of days) {
        if (d && typeof d === 'object') out.push(d);
      }
    }
    return out;
  }, [seasonsList]);

  const selectedDay = useMemo(() => {
    const exact = allDaysFlat.find((d) => getDayKey(d) === selectedDayKey);
    if (exact) return exact;
    const todayMatch = allDaysFlat.find((d) => d.is_today);
    return todayMatch || allDaysFlat[0] || clientToday;
  }, [allDaysFlat, selectedDayKey, clientToday]);

  const isStasis = Boolean(overview?.is_temporal_stasis || isSessionTemporalStasis(session));
  const realmDisplay =
    overview?.realm_name ||
    clientToday.realm_name ||
    session?.realm_hud?.realm_name ||
    t('calendar.stasis_default_realm', 'the Spirit Realm');

  const weatherByDay = overview?.weather_by_day || {};
  const commitmentsByDay = overview?.commitments_by_day || {};
  const eventsByDay = overview?.events_by_day || {};

  const selKey = String(selectedDay?.total_day || 1);
  const selWeather = weatherByDay[selKey] || null;
  const selCommitments = Array.isArray(commitmentsByDay[selKey]) ? commitmentsByDay[selKey] : [];
  const selEvents = Array.isArray(eventsByDay[selKey]) ? eventsByDay[selKey] : [];
  const selWeatherMeta = selWeather ? getWeatherIconMeta(selWeather) : null;
  const SelWeatherIcon = selWeatherMeta?.Icon || null;
  const selSeasonMeta = getSeasonMeta(selectedDay?.season);
  const SelSeasonIcon = selSeasonMeta.Icon;

  return (
    <AcrylicModal
      isOpen={isOpen}
      onClose={onClose}
      label={t('calendar.modal_title', 'Almanac & Calendar')}
      maxWidthClass="max-w-5xl"
    >
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-2 px-4 sm:px-5 py-3.5 border-b border-fantasy-border/35 shrink-0">
        <div className="flex items-center gap-2.5 min-w-0">
          <span className={`w-8 h-8 rounded-xl grid place-items-center shrink-0 ${selSeasonMeta.badgeClass}`}>
            <CalendarDays size={17} className={selSeasonMeta.colorClass} aria-hidden="true" />
          </span>
          <div>
            <h2 className="font-rpg font-bold text-base sm:text-lg text-gray-100 leading-snug">
              {t('calendar.modal_title', 'Almanac & Calendar')}
            </h2>
            <p className="text-xs text-gray-400">
              {t('calendar.modal_subtitle', {
                year: overview?.year || viewedYear,
                daysPerYear: overview?.days_per_year || 56,
                defaultValue: `Year ${overview?.year || viewedYear} • ${overview?.days_per_year || 56}-Day Cycle`,
              })}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {/* Year Switcher */}
          <div className="inline-flex items-center gap-1 rounded-xl border border-fantasy-border/40 bg-fantasy-panel/70 px-1.5 py-1">
            <MotionButton
              type="button"
              disabled={viewedYear <= 1}
              onClick={() => setViewedYear((y) => Math.max(1, y - 1))}
              aria-label={t('calendar.prev_year', 'Previous year')}
              title={t('calendar.prev_year', 'Previous year')}
              className="p-1 rounded-lg text-gray-300 hover:text-white hover:bg-gray-500/15 disabled:opacity-35 disabled:cursor-not-allowed"
            >
              <ChevronLeft size={15} aria-hidden="true" />
            </MotionButton>
            <span className="px-2 text-xs font-semibold text-gray-100 tabular-nums whitespace-nowrap">
              {t('calendar.year_label', { year: viewedYear, defaultValue: `Year ${viewedYear}` })}
            </span>
            <MotionButton
              type="button"
              onClick={() => setViewedYear((y) => Math.min(9999, y + 1))}
              aria-label={t('calendar.next_year', 'Next year')}
              title={t('calendar.next_year', 'Next year')}
              className="p-1 rounded-lg text-gray-300 hover:text-white hover:bg-gray-500/15"
            >
              <ChevronRight size={15} aria-hidden="true" />
            </MotionButton>
          </div>

          {typeof onSwitchToWeather === 'function' && (
            <MotionButton
              type="button"
              onClick={onSwitchToWeather}
              data-testid="calendar-switch-to-weather"
              className="px-3 py-1.5 rounded-xl border border-fantasy-border/45 bg-fantasy-panel/75 hover:border-fantasy-accent/55 text-xs font-semibold text-gray-200 hover:text-fantasy-accent inline-flex items-center gap-1.5 whitespace-nowrap"
            >
              <CloudSun size={14} className="shrink-0" aria-hidden="true" />
              <span>{t('calendar.view_weather', 'Weather Forecast')}</span>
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
        {isStasis && (
          <div
            data-testid="calendar-stasis-banner"
            className="flex items-start gap-3 p-3 rounded-xl border border-cyan-500/35 bg-cyan-950/35 text-cyan-100"
          >
            <span className="w-8 h-8 rounded-lg bg-cyan-500/15 ring-1 ring-cyan-400/35 grid place-items-center shrink-0 mt-0.5">
              <Hourglass size={16} className="text-cyan-300" aria-hidden="true" />
            </span>
            <div className="min-w-0 space-y-0.5">
              <div className="text-xs font-bold uppercase tracking-wider text-cyan-200">
                {t('calendar.stasis_banner_title', 'Temporal Stasis Active')}
              </div>
              <p className="text-xs text-cyan-100/85 leading-relaxed">
                {t('calendar.stasis_banner_desc', {
                  realm: realmDisplay,
                  defaultValue: `Time in ${realmDisplay} runs apart from mortal seasons. This almanac preserves your mortal-world anchor date.`,
                })}
              </p>
            </div>
          </div>
        )}

        {/* 2x2 Four-Season Grid */}
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {seasonsList.map((seasonEntry) => {
            const sKey = seasonEntry.key || seasonEntry.season || 'spring';
            const meta = getSeasonMeta(sKey);
            const SIcon = meta.Icon;
            const days = Array.isArray(seasonEntry.weeks)
              ? seasonEntry.weeks.flat()
              : Array.isArray(seasonEntry.days)
                ? seasonEntry.days
                : [];
            const sunriseText = formatClockTime(seasonEntry.sunrise_minute ?? 360, clockFormat);
            const sunsetText = formatClockTime(seasonEntry.sunset_minute ?? 1110, clockFormat);

            return (
              <section
                key={sKey}
                data-testid={`calendar-season-${sKey}`}
                className={`rounded-2xl border p-3.5 space-y-3 ${meta.borderClass} ${meta.surfaceClass}`}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className={`w-7 h-7 rounded-lg grid place-items-center ${meta.badgeClass}`}>
                      <SIcon size={15} className={meta.colorClass} aria-hidden="true" />
                    </span>
                    <h3 className={`font-rpg font-bold text-sm ${meta.accentTextClass}`}>
                      {formatSeasonLabel(sKey, t)}
                    </h3>
                  </div>
                  <div className="flex items-center gap-2.5 text-[11px] text-gray-300 tabular-nums">
                    <span className="inline-flex items-center gap-1" title={t('calendar.sunrise', 'Sunrise')}>
                      <Sunrise size={12} className="text-amber-300" aria-hidden="true" />
                      <span>{sunriseText}</span>
                    </span>
                    <span className="inline-flex items-center gap-1" title={t('calendar.sunset', 'Sunset')}>
                      <Sunset size={12} className="text-orange-300" aria-hidden="true" />
                      <span>{sunsetText}</span>
                    </span>
                  </div>
                </div>

                {/* 7-column day grid */}
                <div className="grid grid-cols-7 gap-1.5">
                  {days.map((dayObj) => {
                    const dk = String(dayObj.total_day);
                    const cellKey = getDayKey(dayObj);
                    const isSelected = getDayKey(selectedDay) === cellKey;
                    const hasWeather = Boolean(weatherByDay[dk]);
                    const hasCommitment = Array.isArray(commitmentsByDay[dk]) && commitmentsByDay[dk].length > 0;
                    const hasEvent = Array.isArray(eventsByDay[dk]) && eventsByDay[dk].length > 0;

                    return (
                      <button
                        key={cellKey}
                        type="button"
                        onClick={() => setSelectedDayKey(cellKey)}
                        aria-pressed={isSelected}
                        data-testid={`calendar-day-${sKey}-${dayObj.day_of_season}`}
                        title={formatSeasonDate(dayObj, t)}
                        className={`rounded-xl py-1.5 px-1 border text-center transition-colors flex flex-col items-center justify-between min-h-[2.75rem] ${
                          dayObj.is_today
                            ? 'border-fantasy-accent bg-fantasy-accent/20 text-white ring-1 ring-fantasy-accent/60 font-bold'
                            : isSelected
                              ? 'border-white/55 bg-white/15 text-white font-semibold'
                              : dayObj.is_past
                                ? 'border-white/10 bg-black/20 text-gray-400 hover:border-white/25 hover:text-gray-200'
                                : 'border-white/15 bg-black/30 text-gray-200 hover:border-white/35'
                        }`}
                      >
                        <span className="text-xs tabular-nums leading-none">
                          {dayObj.day_of_season}
                        </span>
                        <span className="flex items-center justify-center gap-0.5 min-h-[6px] mt-1">
                          {hasWeather && (
                            <span aria-hidden="true" className="w-1.5 h-1.5 rounded-full bg-sky-400" />
                          )}
                          {hasCommitment && (
                            <span aria-hidden="true" className="w-1.5 h-1.5 rounded-full bg-amber-400" />
                          )}
                          {hasEvent && (
                            <span aria-hidden="true" className="w-1.5 h-1.5 rounded-full bg-violet-400" />
                          )}
                        </span>
                      </button>
                    );
                  })}
                </div>
              </section>
            );
          })}
        </div>

        {/* Selected Day Details Panel */}
        <section
          data-testid="calendar-day-detail"
          className="rounded-2xl border border-fantasy-border/40 bg-fantasy-panel/70 p-4 space-y-3"
        >
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-fantasy-border/25 pb-2.5">
            <div className="flex flex-wrap items-center gap-2">
              <span className={`w-7 h-7 rounded-lg grid place-items-center ${selSeasonMeta.badgeClass}`}>
                <SelSeasonIcon size={15} className={selSeasonMeta.colorClass} aria-hidden="true" />
              </span>
              <div>
                <h3 className="text-sm font-bold text-gray-100">
                  {formatSeasonDate(selectedDay, t)} · {getCalendarWeekdayLabel(selectedDay, t)}
                </h3>
                <p className="text-[11px] text-gray-400 tabular-nums">
                  {t('calendar.world_day_counter', {
                    day: selectedDay?.total_day || 1,
                    defaultValue: `World Day ${selectedDay?.total_day || 1}`,
                  })}
                </p>
              </div>
              {selectedDay?.is_today && (
                <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-fantasy-accent/20 text-fantasy-accent border border-fantasy-accent/45">
                  {t('calendar.today_badge', 'Today')}
                </span>
              )}
            </div>

            {loading && (
              <span className="text-[11px] text-gray-400">
                {t('calendar.syncing', 'Syncing almanac...')}
              </span>
            )}
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {/* Day Weather Card */}
            <div className="rounded-xl border border-fantasy-border/30 bg-black/25 p-3 space-y-1.5">
              <div className="text-[11px] font-bold uppercase tracking-wider text-gray-400">
                {t('calendar.weather_forecast_badge', 'Forecast')}
              </div>
              {selWeather && SelWeatherIcon ? (
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className={`w-7 h-7 rounded-lg grid place-items-center ${selWeatherMeta.badgeClass}`}>
                      <SelWeatherIcon size={15} className={selWeatherMeta.colorClass} aria-hidden="true" />
                    </span>
                    <span className="text-sm font-semibold text-gray-100">
                      {formatWeatherLabel(selWeather, t)}
                    </span>
                  </div>
                  <span className="text-xs font-semibold text-gray-300 tabular-nums">
                    {selWeather.temp_min_c != null || selWeather.temp_max_c != null || selWeather.feel_min
                      ? formatForecastTempRange(selWeather, t)
                      : formatWeatherTemp(selWeather, t)}
                  </span>
                </div>
              ) : (
                <p className="text-xs text-gray-400">
                  {t('calendar.no_weather_far_day', 'Atmospheric outlook extends 7 days ahead from the current date.')}
                </p>
              )}
            </div>

            {/* Commitments & Events */}
            <div className="rounded-xl border border-fantasy-border/30 bg-black/25 p-3 space-y-2">
              <div className="text-[11px] font-bold uppercase tracking-wider text-gray-400">
                {t('calendar.commitments_heading', 'Scheduled Commitments')}
              </div>
              {selCommitments.length === 0 && selEvents.length === 0 ? (
                <p className="text-xs text-gray-400">
                  {t('calendar.no_commitments', 'No scheduled commitments on this day.')}
                </p>
              ) : (
                <ul className="space-y-1.5 text-xs">
                  {selCommitments.map((cm, idx) => (
                    <li key={`cm-${cm.id || cm.commitment_key || idx}`} className="flex items-start gap-2 text-amber-200">
                      <span aria-hidden="true" className="w-1.5 h-1.5 rounded-full bg-amber-400 mt-1.5 shrink-0" />
                      <span>
                        {cm.title || cm.target_entity || cm.commitment_key}
                        {cm.target_location ? ` · ${cm.target_location}` : ''}
                      </span>
                    </li>
                  ))}
                  {selEvents.map((ev, idx) => (
                    <li key={`ev-${ev.event_key || idx}`} className="flex items-start gap-2 text-violet-200">
                      <span aria-hidden="true" className="w-1.5 h-1.5 rounded-full bg-violet-400 mt-1.5 shrink-0" />
                      <span>
                        {ev.title || ev.event_key}
                        {ev.location_name ? ` · ${ev.location_name}` : ''}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        </section>
      </div>
    </AcrylicModal>
  );
};

export default CalendarModal;

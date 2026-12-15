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
import CalendarDayDetailPanel from './CalendarDayDetailPanel';
import { formatClockTime } from '../../utils/timeFormat';
import {
  buildFallbackYearOverview,
  buildPinsIndexForYear,
  computeCalendarCellDisplay,
  formatSeasonDate,
  formatSeasonLabel,
  getSeasonMeta,
  hasPlayerBirthdayClaimedThisYear,
  isSessionTemporalStasis,
  resolveClientCalendarDate,
  resolveLocalizedFestivalTitle,
  resolveTodayCalendarHighlights,
} from '../../utils/calendarFormat';

const CalendarModal = ({
  isOpen,
  onClose,
  session,
  userId = null,
  character = null,
  clockFormat = '24h',
  onSwitchToWeather = null,
  onSessionPatch = null,
  onSessionUpdated = null,
  onRefreshCharacter = null,
}) => {
  const { t, i18n } = useTranslation();
  const uiLang = i18n?.language || 'en';

  const getDayKey = (d) => `${d?.year ?? 1}-${d?.season ?? 'spring'}-${d?.day_of_season ?? 1}`;

  const sid = session?.id ?? session?.session_id ?? null;
  const seasonLen = session?.season_length ?? session?.calendar?.season_length ?? 21;
  const currDay = session?.current_day ?? session?.day ?? session?.calendar?.total_day ?? 1;
  const clientToday = useMemo(() => resolveClientCalendarDate(session), [session]);
  const clientTodayRef = useRef(clientToday);
  clientTodayRef.current = clientToday;
  const currentYear = clientToday.year || 1;
  const maxViewYear = currentYear + 1;

  const [viewYear, setViewYear] = useState(currentYear);
  const [fetchedOverview, setFetchedOverview] = useState(null);
  const [localUserPins, setLocalUserPins] = useState(null);
  const [calendarRefreshNonce, setCalendarRefreshNonce] = useState(0);
  const [loading, setLoading] = useState(false);
  const [selectedDayKey, setSelectedDayKey] = useState(() => getDayKey(clientToday));
  const [activeFilter, setActiveFilter] = useState('all');

  useEffect(() => {
    setFetchedOverview(null);
    setLocalUserPins(null);
    if (!isOpen) return;
    const snapToday = clientTodayRef.current;
    setViewYear(snapToday.year || 1);
    setSelectedDayKey(getDayKey(snapToday));
    setActiveFilter('all');
  }, [isOpen, sid]);

  useEffect(() => {
    setViewYear((prev) => Math.max(1, Math.min(maxViewYear, Number(prev) || currentYear)));
  }, [maxViewYear, currentYear]);

  const weatherArchetype = session?.weather?.active?.archetype || null;
  const weatherIsOverride = Boolean(session?.weather?.active?.is_override);
  const seasonalIntensity = session?.seasonal_mechanics_intensity || '';

  useEffect(() => {
    if (!isOpen) return undefined;
    const uid = userId ?? session?.user_id ?? session?.host_user_id;
    if (!sid) {
      setFetchedOverview(null);
      return undefined;
    }

    const controller = new AbortController();
    let active = true;
    setLoading(true);

    const params = new URLSearchParams();
    if (uid != null && uid !== '') {
      params.set('user_id', String(uid));
    }
    params.set('year', String(viewYear));

    apiCall(`/api/adventure/${sid}/calendar?${params.toString()}`, {
      signal: controller.signal,
    })
      .then((res) => {
        if (!active || !res || typeof res !== 'object') return;
        setFetchedOverview(res);
        if (Array.isArray(res.user_pins)) {
          setLocalUserPins(res.user_pins);
        }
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
  }, [
    isOpen,
    sid,
    session?.user_id,
    session?.host_user_id,
    userId,
    viewYear,
    seasonLen,
    currDay,
    uiLang,
    weatherArchetype,
    weatherIsOverride,
    seasonalIntensity,
    calendarRefreshNonce,
  ]);

  const fallbackOverview = useMemo(
    () => buildFallbackYearOverview(session, viewYear, t),
    [session, viewYear, t]
  );

  const overview = useMemo(() => {
    if (
      fetchedOverview &&
      Number(fetchedOverview.year) === Number(viewYear) &&
      (!sid || String(fetchedOverview.session_id ?? '') === String(sid)) &&
      Number(fetchedOverview.season_length ?? seasonLen) === Number(seasonLen) &&
      Number(
        fetchedOverview.today?.total_day ?? fetchedOverview.calendar?.total_day ?? currDay
      ) === Number(currDay) &&
      (!seasonalIntensity ||
        !fetchedOverview.seasonal_mechanics_intensity ||
        String(fetchedOverview.seasonal_mechanics_intensity) === String(seasonalIntensity))
    ) {
      return fetchedOverview;
    }
    return fallbackOverview;
  }, [fetchedOverview, viewYear, sid, seasonLen, currDay, seasonalIntensity, fallbackOverview]);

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

  const weatherByDay = useMemo(() => overview?.weather_by_day || {}, [overview?.weather_by_day]);
  const commitmentsByDay = useMemo(() => overview?.commitments_by_day || {}, [overview?.commitments_by_day]);
  const eventsByDay = useMemo(() => overview?.events_by_day || {}, [overview?.events_by_day]);
  const festivalsByDay = useMemo(() => overview?.festivals_by_day || {}, [overview?.festivals_by_day]);
  const windowsByDay = useMemo(() => overview?.windows_by_day || {}, [overview?.windows_by_day]);
  const birthdaysByDay = useMemo(() => overview?.birthdays_by_day || {}, [overview?.birthdays_by_day]);
  const festivalsBySeasonDay = useMemo(
    () => overview?.festivals_by_season_day || {},
    [overview?.festivals_by_season_day]
  );
  const birthdaysBySeasonDay = useMemo(
    () => overview?.birthdays_by_season_day || {},
    [overview?.birthdays_by_season_day]
  );
  const playerBirthdaysByDay = useMemo(
    () => overview?.player_birthdays_by_day || {},
    [overview?.player_birthdays_by_day]
  );
  const playerBirthdaysBySeasonDay = useMemo(
    () => overview?.player_birthdays_by_season_day || {},
    [overview?.player_birthdays_by_season_day]
  );
  const festivalMemoriesByDay = useMemo(
    () => overview?.festival_memories_by_day || {},
    [overview?.festival_memories_by_day]
  );
  const festivalMemoriesBySeasonDay = useMemo(
    () => overview?.festival_memories_by_season_day || {},
    [overview?.festival_memories_by_season_day]
  );
  const operationalFlagsByDay = useMemo(
    () => overview?.operational_flags_by_day || {},
    [overview?.operational_flags_by_day]
  );
  const operationalFlagsBySeasonDay = useMemo(
    () => overview?.operational_flags_by_season_day || {},
    [overview?.operational_flags_by_season_day]
  );
  const effectiveUserPins = useMemo(() => {
    if (Array.isArray(localUserPins)) return localUserPins;
    if (Array.isArray(overview?.user_pins)) return overview.user_pins;
    return null;
  }, [localUserPins, overview?.user_pins]);
  const computedPinsBySeasonDay = useMemo(() => {
    if (Array.isArray(effectiveUserPins)) {
      return buildPinsIndexForYear(effectiveUserPins, viewYear, seasonLen);
    }
    return overview?.pins_by_season_day || {};
  }, [effectiveUserPins, viewYear, seasonLen, overview?.pins_by_season_day]);
  const pinsByDay = useMemo(() => overview?.pins_by_day || {}, [overview?.pins_by_day]);
  const totalUserPinsCount = Array.isArray(effectiveUserPins)
    ? effectiveUserPins.length
    : Object.values(overview?.pins_by_season_day || {}).reduce(
        (acc, arr) => acc + (Array.isArray(arr) ? arr.length : 0),
        0
      );

  const resolveDayBuckets = useMemo(
    () => (dayObj) => {
      const hasExactDay = dayObj?.has_exact_day !== false && dayObj?.total_day != null;
      const dk = hasExactDay ? String(dayObj.total_day) : null;
      const sdayKey =
        dayObj?.season && dayObj?.day_of_season != null
          ? `${dayObj.season}:${dayObj.day_of_season}`
          : null;
      const sdayFests =
        sdayKey && Array.isArray(festivalsBySeasonDay[sdayKey])
          ? festivalsBySeasonDay[sdayKey]
          : null;
      const festivals = sdayFests || (dk ? festivalsByDay[dk] : undefined);
      const windows =
        dk && Array.isArray(windowsByDay[dk])
          ? windowsByDay[dk]
          : sdayFests
            ? sdayFests.filter((ev) => ev && ev.kind === 'window')
            : undefined;
      const birthdays =
        sdayKey && Array.isArray(birthdaysBySeasonDay[sdayKey])
          ? birthdaysBySeasonDay[sdayKey]
          : dk
            ? birthdaysByDay[dk]
            : undefined;
      const playerBirthdays =
        sdayKey && Array.isArray(playerBirthdaysBySeasonDay[sdayKey])
          ? playerBirthdaysBySeasonDay[sdayKey]
          : dk && Array.isArray(playerBirthdaysByDay[dk])
            ? playerBirthdaysByDay[dk]
            : [];
      const memories =
        dk && Array.isArray(festivalMemoriesByDay[dk])
          ? festivalMemoriesByDay[dk]
          : sdayKey && Array.isArray(festivalMemoriesBySeasonDay[sdayKey])
            ? festivalMemoriesBySeasonDay[sdayKey]
            : [];
      const pins = Array.isArray(effectiveUserPins)
        ? (sdayKey && Array.isArray(computedPinsBySeasonDay[sdayKey])
            ? computedPinsBySeasonDay[sdayKey]
            : [])
        : sdayKey && Array.isArray(computedPinsBySeasonDay[sdayKey])
          ? computedPinsBySeasonDay[sdayKey]
          : dk && Array.isArray(pinsByDay[dk])
            ? pinsByDay[dk]
            : [];
      const operationalFlags =
        dk && operationalFlagsByDay[dk]
          ? operationalFlagsByDay[dk]
          : sdayKey && operationalFlagsBySeasonDay[sdayKey]
            ? operationalFlagsBySeasonDay[sdayKey]
            : null;
      return {
        dk,
        festivals,
        windows,
        birthdays,
        playerBirthdays,
        memories,
        pins,
        operationalFlags,
        weather: dk ? weatherByDay[dk] || null : null,
        commitments: dk && Array.isArray(commitmentsByDay[dk]) ? commitmentsByDay[dk] : [],
        worldEvents: dk && Array.isArray(eventsByDay[dk]) ? eventsByDay[dk] : [],
      };
    },
    [
      festivalsByDay,
      windowsByDay,
      birthdaysByDay,
      festivalsBySeasonDay,
      birthdaysBySeasonDay,
      playerBirthdaysByDay,
      playerBirthdaysBySeasonDay,
      festivalMemoriesByDay,
      festivalMemoriesBySeasonDay,
      effectiveUserPins,
      computedPinsBySeasonDay,
      pinsByDay,
      operationalFlagsByDay,
      operationalFlagsBySeasonDay,
      weatherByDay,
      commitmentsByDay,
      eventsByDay,
    ]
  );

  const hasOccultLayer = useMemo(() => {
    if (typeof overview?.has_occult_layer === 'boolean') {
      return overview.has_occult_layer;
    }
    if (session?.calendar?.has_occult_layer) {
      return true;
    }
    return [
      ...Object.values(festivalsByDay),
      ...Object.values(festivalsBySeasonDay),
    ]
      .flat()
      .some((ev) => ev && (ev.kind === 'occult' || ev.is_occult || ev.is_masked_omen));
  }, [
    overview?.has_occult_layer,
    session?.calendar?.has_occult_layer,
    festivalsByDay,
    festivalsBySeasonDay,
  ]);

  useEffect(() => {
    if (activeFilter === 'occult' && !hasOccultLayer) {
      setActiveFilter('all');
    }
  }, [activeFilter, hasOccultLayer]);

  const effectiveFilter = activeFilter === 'occult' && !hasOccultLayer ? 'all' : activeFilter;

  const todayAnchor = overview?.today || clientToday;
  const todayTotalKey = String(todayAnchor?.total_day ?? currDay ?? 1);
  const { nextFestival } = resolveTodayCalendarHighlights(
    overview,
    {
      lang: uiLang,
      t,
      fallbackSession: session,
      fallbackTodayFestivals: festivalsByDay[todayTotalKey],
    }
  );

  const selBuckets = useMemo(() => resolveDayBuckets(selectedDay), [resolveDayBuckets, selectedDay]);
  const selEvents = selBuckets.worldEvents;
  const selCellDisplay = useMemo(
    () =>
      computeCalendarCellDisplay(selectedDay, {
        festivals: selBuckets.festivals,
        windows: selBuckets.windows,
        birthdays: selBuckets.birthdays,
        playerBirthdays: selBuckets.playerBirthdays,
        pins: selBuckets.pins,
        commitments: selBuckets.commitments,
        worldEvents: selEvents,
        filter: 'all',
      }),
    [selectedDay, selBuckets, selEvents]
  );

  const selSeasonMeta = getSeasonMeta(selectedDay?.season);

  const sessionActiveConditions =
    session?.weather?.active_conditions ||
    session?.active_conditions ||
    null;
  const overviewIntensity = overview?.seasonal_mechanics_intensity || '';
  const activeConditions =
    seasonalIntensity && overviewIntensity && String(overviewIntensity) !== String(seasonalIntensity)
      ? sessionActiveConditions || overview?.active_conditions || null
      : overview?.active_conditions || sessionActiveConditions || null;

  const activeApexContract = useMemo(() => {
    const direct =
      overview?.active_apex_contract ||
      session?.active_apex_contract ||
      session?.calendar?.active_apex_contract ||
      null;
    if (direct && typeof direct === 'object') return direct;
    const questPool = [
      ...(Array.isArray(session?.active_quests) ? session.active_quests : []),
      ...(Array.isArray(session?.quests) ? session.quests : []),
    ];
    const questMatch = questPool.find((q) => {
      if (!q || typeof q !== 'object') return false;
      const qid = String(q.quest_id || '').toUpperCase();
      const status = String(q.status || 'Active').trim().toLowerCase();
      if (['completed', 'failed', 'expired', 'abandoned'].includes(status)) return false;
      return qid.startsWith('APEX-') || q.board_source === 'seasonal_apex';
    });
    if (questMatch) return questMatch;
    const evMatch = (Array.isArray(selEvents) ? selEvents : []).find(
      (ev) =>
        ev &&
        (ev.event_subtype === 'seasonal_apex' ||
          String(ev.event_key || '').toUpperCase().startsWith('APEX-'))
    );
    return evMatch || null;
  }, [overview, session, selEvents]);

  const festivalDiscountPct = useMemo(() => {
    const rawMult =
      overview?.festival_discount_multiplier ??
      session?.festival_discount_multiplier ??
      session?.merchant?.festival_discount_multiplier;
    const mult = Number(rawMult);
    if (Number.isFinite(mult) && mult > 0 && mult < 1) {
      return Math.round((1 - mult) * 100);
    }
    return 0;
  }, [overview, session]);

  const filterOptions = useMemo(() => {
    const opts = [
      { id: 'all', label: t('calendar.filter_all', 'All') },
      { id: 'festivals', label: t('calendar.filter_festivals', 'Events') },
    ];
    if (hasOccultLayer) {
      opts.push({ id: 'occult', label: t('calendar.filter_occult', 'Occult') });
    }
    opts.push({ id: 'birthdays', label: t('calendar.filter_birthdays', 'Birthdays') });
    opts.push({ id: 'pins', label: t('calendar.filter_pins', 'Pins') });
    return opts;
  }, [hasOccultLayer, t]);

  const effectiveUid = userId ?? session?.user_id ?? session?.host_user_id ?? null;
  const canEditPins = Boolean(sid && effectiveUid != null && effectiveUid !== '');
  const playerBirthdayClaimedThisYear = Boolean(
    overview?.player_birthday_claimed_this_year ||
      hasPlayerBirthdayClaimedThisYear(session, effectiveUid)
  );

  const patchCalendarPinsIntoSession = (res) => {
    if (!res || typeof onSessionPatch !== 'function') return;
    if (Array.isArray(res.today_pins) || Array.isArray(res.upcoming_7d_pins)) {
      onSessionPatch({
        calendar: {
          ...(session?.calendar || {}),
          ...(Array.isArray(res.today_pins) ? { today_pins: res.today_pins } : {}),
          ...(Array.isArray(res.upcoming_7d_pins) ? { upcoming_7d_pins: res.upcoming_7d_pins } : {}),
        },
      });
    }
  };

  const handleCreatePin = async (pinPayload) => {
    if (!canEditPins) return;
    const res = await apiCall(`/api/adventure/${sid}/calendar/pins`, {
      method: 'POST',
      body: JSON.stringify({
        user_id: Number(effectiveUid),
        ...pinPayload,
      }),
    });
    if (res && Array.isArray(res.pins)) {
      setLocalUserPins(res.pins);
    }
    patchCalendarPinsIntoSession(res);
  };

  const handleUpdatePin = async (pinId, patch) => {
    if (!canEditPins) return;
    const res = await apiCall(`/api/adventure/${sid}/calendar/pins/${encodeURIComponent(String(pinId))}`, {
      method: 'PUT',
      body: JSON.stringify({
        user_id: Number(effectiveUid),
        ...patch,
      }),
    });
    if (res && Array.isArray(res.pins)) {
      setLocalUserPins(res.pins);
    }
    patchCalendarPinsIntoSession(res);
  };

  const handleDeletePin = async (pinId) => {
    if (!canEditPins) return;
    const qs = `?user_id=${encodeURIComponent(String(effectiveUid))}`;
    const res = await apiCall(`/api/adventure/${sid}/calendar/pins/${encodeURIComponent(String(pinId))}${qs}`, {
      method: 'DELETE',
    });
    if (res && Array.isArray(res.pins)) {
      setLocalUserPins(res.pins);
    }
    patchCalendarPinsIntoSession(res);
  };

  const handleSaveCharacterBirthday = async (bdayPayload) => {
    if (!character || effectiveUid == null || effectiveUid === '') return;
    const res = await apiCall('/api/character/appearance', {
      method: 'POST',
      body: JSON.stringify({
        user_id: Number(effectiveUid),
        character_id: character.id,
        ...bdayPayload,
      }),
    });
    if (res?.session && typeof onSessionUpdated === 'function') {
      onSessionUpdated(res.session);
    }
    if (typeof onRefreshCharacter === 'function') {
      await onRefreshCharacter();
    }
    setCalendarRefreshNonce((prev) => prev + 1);
  };

  const handleJumpToday = () => {
    setViewYear(currentYear);
    setSelectedDayKey(getDayKey(todayAnchor));
  };

  const handleJumpNextFestival = () => {
    if (!nextFestival) return;
    const targetYr = Number(nextFestival.year || todayAnchor?.year || currentYear);
    if (targetYr < 1 || targetYr > maxViewYear) return;
    setViewYear(targetYr);
    setSelectedDayKey(
      `${targetYr}-${nextFestival.season || 'spring'}-${nextFestival.day_of_season || 1}`
    );
  };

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
                year: overview?.year || currentYear,
                daysPerYear: overview?.days_per_year || 84,
                defaultValue: `Year ${overview?.year || currentYear} • ${overview?.days_per_year || 84}-Day Cycle`,
              })}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {/* Year < / > Stepper (Year 1..currentYear+1) */}
          <div
            data-testid="calendar-year-stepper"
            className="inline-flex items-center gap-1 rounded-xl border border-fantasy-border/45 bg-black/25 px-1.5 py-1"
          >
            <button
              type="button"
              data-testid="calendar-year-prev"
              aria-label={t('calendar.prev_year', 'Previous year')}
              disabled={viewYear <= 1}
              onClick={() => setViewYear((prev) => Math.max(1, prev - 1))}
              className="p-1 rounded-lg text-gray-200 hover:text-fantasy-accent hover:bg-white/10 disabled:opacity-35 disabled:cursor-not-allowed transition-colors"
            >
              <ChevronLeft size={14} aria-hidden="true" />
            </button>
            <span
              data-testid="calendar-year-display"
              className="px-1.5 text-xs font-bold text-gray-100 tabular-nums leading-snug"
            >
              {t('calendar.year_label', {
                year: viewYear,
                defaultValue: `Year ${viewYear}`,
              })}
            </span>
            <button
              type="button"
              data-testid="calendar-year-next"
              aria-label={t('calendar.next_year', 'Next year')}
              disabled={viewYear >= maxViewYear}
              onClick={() => setViewYear((prev) => Math.min(maxViewYear, prev + 1))}
              className="p-1 rounded-lg text-gray-200 hover:text-fantasy-accent hover:bg-white/10 disabled:opacity-35 disabled:cursor-not-allowed transition-colors"
            >
              <ChevronRight size={14} aria-hidden="true" />
            </button>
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

        {/* Wrap-Safe Filter Pills */}
        <div
          data-testid="calendar-filter-bar"
          role="group"
          aria-label={t('calendar.filter_bar_aria', 'Filter almanac markers')}
          className="flex flex-wrap items-center gap-1.5"
        >
          {filterOptions.map((opt) => {
            const isActive = effectiveFilter === opt.id;
            return (
              <button
                key={opt.id}
                type="button"
                data-testid={`calendar-filter-${opt.id}`}
                aria-pressed={isActive}
                onClick={() => setActiveFilter(opt.id)}
                className={`px-3 py-1 rounded-full text-xs font-semibold border leading-snug transition-colors ${
                  isActive
                    ? opt.id === 'occult'
                      ? 'bg-violet-500/25 border-violet-400/65 text-violet-100'
                      : opt.id === 'birthdays'
                        ? 'bg-pink-500/25 border-pink-400/65 text-pink-100'
                        : opt.id === 'pins'
                          ? 'bg-cyan-500/25 border-cyan-400/65 text-cyan-100'
                          : 'bg-fantasy-accent/20 border-fantasy-accent/65 text-fantasy-accent'
                    : 'bg-black/25 border-fantasy-border/40 text-gray-300 hover:border-white/40 hover:text-white'
                }`}
              >
                {opt.label}
              </button>
            );
          })}
        </div>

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
                    <h3 className={`font-rpg font-bold text-sm leading-snug ${meta.accentTextClass}`}>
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
                    const dayBuckets = resolveDayBuckets(dayObj);
                    const cellKey = getDayKey(dayObj);
                    const isSelected = getDayKey(selectedDay) === cellKey;
                    const cellDisplay = computeCalendarCellDisplay(dayObj, {
                      festivals: dayBuckets.festivals,
                      windows: dayBuckets.windows,
                      birthdays: dayBuckets.birthdays,
                      playerBirthdays: dayBuckets.playerBirthdays,
                      pins: dayBuckets.pins,
                      commitments: dayBuckets.commitments,
                      worldEvents: dayBuckets.worldEvents,
                      filter: effectiveFilter,
                    });

                    const cellTitles = [
                      formatSeasonDate(dayObj, t),
                      ...cellDisplay.festivals.map((f) => resolveLocalizedFestivalTitle(f, uiLang, t)),
                      ...(cellDisplay.playerBirthdays.length > 0
                        ? [
                            t('calendar.player_birthday_tooltip', {
                              names: cellDisplay.playerBirthdays.map((pb) => pb.name || 'Traveler').join(', '),
                              defaultValue: `Happy Birthday: ${cellDisplay.playerBirthdays.map((pb) => pb.name || 'Traveler').join(', ')}`,
                            }),
                          ]
                        : []),
                      ...(cellDisplay.birthdays.length > 0
                        ? [
                            t('calendar.cell_birthdays_tooltip', {
                              names: cellDisplay.birthdays.map((b) => b.name || b.npc_key).join(', '),
                              defaultValue: `Birthday: ${cellDisplay.birthdays.map((b) => b.name || b.npc_key).join(', ')}`,
                            }),
                          ]
                        : []),
                      ...cellDisplay.pins.slice(0, 2).map((p) => `📌 ${p.text}`),
                    ]
                      .filter(Boolean)
                      .join(' • ');

                    let cellClasses = '';
                    if (dayObj.is_today) {
                      cellClasses =
                        'border-fantasy-accent bg-fantasy-accent/20 text-white ring-1 ring-fantasy-accent/60 font-bold';
                    } else if (isSelected) {
                      cellClasses = 'border-white/55 bg-white/15 text-white font-semibold';
                    } else if (cellDisplay.hasWindowTint && cellDisplay.windowMeta?.tintClass) {
                      cellClasses = `${cellDisplay.windowMeta.tintClass} text-gray-100 hover:border-white/45`;
                    } else if (dayObj.is_past) {
                      cellClasses =
                        'border-white/10 bg-black/20 text-gray-400 hover:border-white/25 hover:text-gray-200';
                    } else {
                      cellClasses = 'border-white/15 bg-black/30 text-gray-200 hover:border-white/35';
                    }

                    const dimNonMatch =
                      effectiveFilter !== 'all' &&
                      !cellDisplay.matchesFilter &&
                      !dayObj.is_today &&
                      !isSelected;

                    return (
                      <button
                        key={cellKey}
                        type="button"
                        onClick={() => setSelectedDayKey(cellKey)}
                        aria-pressed={isSelected}
                        data-testid={`calendar-day-${sKey}-${dayObj.day_of_season}`}
                        title={cellTitles}
                        className={`relative overflow-hidden rounded-xl py-1.5 px-1 border text-center transition-colors flex flex-col items-center justify-center gap-1 min-h-[3.1rem] ${cellClasses} ${
                          dimNonMatch ? 'opacity-45' : ''
                        }`}
                      >
                        {cellDisplay.hasWindowTint && cellDisplay.windowMeta?.stripClass && (
                          <span
                            data-testid="calendar-window-tint"
                            aria-hidden="true"
                            className={`absolute top-0 inset-x-0 h-1 ${cellDisplay.windowMeta.stripClass}`}
                          />
                        )}

                        <span className="text-xs tabular-nums leading-none mt-0.5">
                          {dayObj.day_of_season}
                        </span>

                        {cellDisplay.visibleBadges.length > 0 && (
                          <span className="flex flex-wrap items-center justify-center gap-0.5 mt-1">
                            {cellDisplay.visibleBadges.map((badge) => {
                              const BIcon = badge.meta.Icon;
                              return (
                                <span
                                  key={badge.id}
                                  data-testid={`calendar-cell-badge-${badge.meta.category}`}
                                  aria-hidden="true"
                                  className={`inline-flex items-center justify-center rounded-full leading-none ${
                                    (badge.kind === 'birthday' || badge.kind === 'player_birthday' || badge.kind === 'pin') &&
                                    badge.count > 1
                                      ? 'h-4 px-1 gap-0.5 text-[9px] font-bold tabular-nums'
                                      : 'w-4 h-4'
                                  } ${badge.meta.badgeClass}`}
                                >
                                  <BIcon size={10} className={badge.meta.colorClass} />
                                  {(badge.kind === 'birthday' || badge.kind === 'player_birthday' || badge.kind === 'pin') &&
                                    badge.count > 1 && (
                                    <span>{badge.count}</span>
                                  )}
                                </span>
                              );
                            })}
                            {cellDisplay.overflowCount > 0 && (
                              <span
                                data-testid="calendar-cell-overflow"
                                className="px-1 rounded text-[9px] font-bold tabular-nums bg-white/15 text-gray-100 leading-tight"
                              >
                                +{cellDisplay.overflowCount}
                              </span>
                            )}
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

        {/* Selected Day Details Panel */}
        <CalendarDayDetailPanel
          selectedDay={selectedDay}
          selEvents={selEvents}
          selFestivals={selCellDisplay.festivals}
          selWindows={selCellDisplay.windows}
          selBirthdays={selCellDisplay.birthdays}
          selPlayerBirthdays={selCellDisplay.playerBirthdays}
          selMemories={selBuckets.memories}
          selPins={selCellDisplay.pins}
          selOperationalFlags={selBuckets.operationalFlags}
          totalUserPinsCount={totalUserPinsCount}
          canEditPins={canEditPins}
          onCreatePin={handleCreatePin}
          onUpdatePin={handleUpdatePin}
          onDeletePin={handleDeletePin}
          character={character}
          todayDate={todayAnchor}
          seasonLength={seasonLen}
          playerBirthdayClaimedThisYear={playerBirthdayClaimedThisYear}
          onSaveCharacterBirthday={character ? handleSaveCharacterBirthday : null}
          activeConditions={activeConditions}
          isStasis={isStasis}
          hasOccultLayer={hasOccultLayer}
          activeApexContract={activeApexContract}
          festivalDiscountPct={festivalDiscountPct}
          nextEvent={nextFestival}
          onJumpNextEvent={handleJumpNextFestival}
          onJumpToday={handleJumpToday}
          currentYear={currentYear}
          viewYear={viewYear}
          maxViewYear={maxViewYear}
          clockFormat={clockFormat}
          loading={loading}
          lang={uiLang}
          t={t}
        />
      </div>
    </AcrylicModal>
  );
};

export default CalendarModal;

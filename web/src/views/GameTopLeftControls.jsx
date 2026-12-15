import { Compass, Map, Smartphone, WifiOff } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { MotionButton } from '../components/Common/MotionPrimitives';
import {
  formatClockTime,
  getDayOfWeekLabel,
  getTimeOfDayPhaseInfo,
} from '../utils/timeFormat';
import {
  formatSeasonDate,
  formatWeatherFrontStatus,
  formatWeatherLabel,
  formatWeatherTemp,
  getComfortBadgeMeta,
  getSeasonMeta,
  getWeatherIconMeta,
  resolveClientCalendarDate,
  resolveTodayCalendarHighlights,
  resolveWeatherComfortState,
  resolveWeatherFrontMeta,
} from '../utils/calendarFormat';

const GameTopLeftControls = ({
  compact = false,
  session,
  leftPanel,
  clockFormat,
  wsStatus = 'idle',
  processingTurn = false,
  inCombat = false,
  hasUtilityAlert = false,
  isSmartphoneAvailable = false,
  onOpenPhone,
  phoneModalOpen = false,
  hasPhoneAlerts = false,
  phoneAlertCount = 0,
  cleanDeviceName = '',
  onToggleUtility,
  onToggleWorldMap,
  onOpenTimeSkip,
  onOpenCalendar = null,
  onOpenWeather = null,
}) => {
  const { t, i18n } = useTranslation();

  const calendarDate = resolveClientCalendarDate(session);
  const seasonMeta = getSeasonMeta(calendarDate.season);
  const SeasonIcon = seasonMeta.Icon;
  const seasonDateFull = formatSeasonDate(calendarDate, t);
  const seasonDateShort = formatSeasonDate(calendarDate, t, { short: true });
  const uiLang = i18n?.language || 'en';
  const {
    isStasis,
    hasActiveFestival,
    hasActiveOccult,
    festivalTitleJoined,
  } = resolveTodayCalendarHighlights(session, { lang: uiLang, t });
  const festivalHintSuffix = festivalTitleJoined
    ? ` • ${festivalTitleJoined}`
    : hasActiveFestival
      ? ` • ${t('calendar.festival_active_pill', 'Festival Today')}`
      : '';
  const activePlayerBirthdays =
    !isStasis && Array.isArray(session?.calendar?.active_player_birthdays)
      ? session.calendar.active_player_birthdays.filter((pb) => pb && typeof pb === 'object')
      : [];
  const playerBdayTooltipSuffix =
    activePlayerBirthdays.length > 0
      ? ` • ${t('calendar.player_birthday_tooltip', {
          names: activePlayerBirthdays.map((pb) => pb.name || 'Traveler').join(', '),
          defaultValue: `Happy Birthday: ${activePlayerBirthdays.map((pb) => pb.name || 'Traveler').join(', ')}`,
        })}`
      : '';
  const todayPins = Array.isArray(session?.calendar?.today_pins)
    ? session.calendar.today_pins.filter((p) => p && typeof p === 'object' && String(p.text || '').trim())
    : [];
  const pinsTooltipLines = todayPins.slice(0, 3).map((p) => `📌 ${String(p.text).trim()}`);
  if (todayPins.length > 3) {
    pinsTooltipLines.push(
      t('calendar.pins_tooltip_more', {
        count: todayPins.length - 3,
        defaultValue: `+${todayPins.length - 3} more`,
      })
    );
  }
  const pinsTooltipSuffix = pinsTooltipLines.length > 0 ? `\n${pinsTooltipLines.join('\n')}` : '';

  const activeWeather = session?.weather?.active || {
    archetype: 'clear',
    feel_band: 'mild',
  };
  const weatherMeta = getWeatherIconMeta(activeWeather);
  const WeatherIcon = weatherMeta.Icon;
  const weatherFull = formatWeatherLabel(activeWeather, t);
  const weatherShort = formatWeatherLabel(activeWeather, t, { short: true });
  const weatherTemp = formatWeatherTemp(activeWeather, t);
  const activeFrontMeta = !isStasis ? resolveWeatherFrontMeta(session?.weather?.active_front, t) : null;
  const activeFrontStatus =
    !isStasis && session?.weather?.active_front
      ? formatWeatherFrontStatus(session.weather.active_front, t)
      : '';
  const frontTooltipSuffix = activeFrontMeta
    ? ` • ${t('weather.front_tooltip_format', {
        name: activeFrontMeta.name,
        status: activeFrontStatus,
        defaultValue: `${activeFrontMeta.name} (${activeFrontStatus})`,
      })}`
    : '';
  const weatherComfort = resolveWeatherComfortState(session);
  const comfortMeta = weatherComfort
    ? getComfortBadgeMeta(weatherComfort.comfort_state, t)
    : null;
  const showExposureDot = Boolean(!isStasis && weatherComfort?.exposure_warning);
  const comfortTooltipDetail =
    !isStasis && weatherComfort && comfortMeta
      ? [
          comfortMeta.label,
          weatherComfort.protection_sources?.length
            ? t('character.comfort_protected_hint', {
                sources: weatherComfort.protection_sources.join(', '),
                defaultValue: `Protected by: ${weatherComfort.protection_sources.join(', ')}`,
              })
            : weatherComfort.prose_summary || '',
        ]
          .filter(Boolean)
          .join(' — ')
      : '';
  const weatherTooltipSuffix = `${frontTooltipSuffix}${comfortTooltipDetail ? ` • ${comfortTooltipDetail}` : ''}`;

  const currentDay = Number(session?.current_day || 1);
  const currentMinute =
    session?.current_minute !== undefined && session?.current_minute !== null
      ? Number(session.current_minute)
      : 480;
  const turnCount = Number.isFinite(Number(session?.turn_count))
    ? Math.max(0, Math.floor(Number(session.turn_count)))
    : Array.isArray(session?.history)
      ? session.history.filter(
          (entry) => entry && typeof entry === 'object' && entry.type !== 'scene'
        ).length
      : 0;

  const dayLabel = getDayOfWeekLabel(currentDay, t);
  const shortDayLabel = getDayOfWeekLabel(currentDay, t, { short: true });
  const formattedClock = formatClockTime(currentMinute, clockFormat);
  const timePhase = getTimeOfDayPhaseInfo(currentMinute, t, calendarDate.season);
  const TimePhaseIcon = timePhase.Icon;
  const turnLabel = t('scene.turn_counter', {
    count: turnCount,
    defaultValue: `Turn ${turnCount}`,
  });
  const shortTurnLabel = t('scene.turn_counter_short', {
    count: turnCount,
    defaultValue: `T${turnCount}`,
  });
  const dayCountLabel = t('scene.day_counter', {
    count: currentDay,
    defaultValue: `Day ${currentDay}`,
  });

  const realmHud = session?.realm_hud;
  const showRealmPill = Boolean(realmHud?.show_realm_badge && realmHud?.realm_name);

  return (
    <div
      className={
        compact
          ? 'flex flex-wrap items-center gap-1.5 min-w-0 flex-1'
          : 'flex flex-wrap items-center gap-1.5 min-w-0'
      }
    >
      {showRealmPill && (
        <span
          title={
            realmHud.docked_realm_name
              ? `${realmHud.realm_name} · ${t('atlas.docked_at', 'Docked:')} ${realmHud.docked_realm_name}`
              : realmHud.realm_name
          }
          className={`hk-acrylic-pill min-h-10 h-auto py-1.5 px-2.5 inline-flex items-center gap-1.5 text-xs font-semibold text-cyan-200 border border-cyan-500/40 shrink-0 ${
            compact ? 'max-w-[7.5rem] sm:max-w-[11rem]' : 'max-w-[11rem]'
          }`}
        >
          <span aria-hidden="true">{realmHud.portal_icon || '🌀'}</span>
          <span className="truncate">{realmHud.realm_name}</span>
          {realmHud.comms_isolated && (
            <span title={t('phone.no_signal_short', 'No Signal')} aria-hidden="true">📵</span>
          )}
          {Number(realmHud.time_scale ?? 1) <= 0 && (
            <span title={t('atlas.stasis_badge', 'Temporal Stasis')} aria-hidden="true">⏳</span>
          )}
        </span>
      )}
      <MotionButton
        onClick={onToggleUtility}
        aria-expanded={leftPanel === 'utility'}
        aria-label={
          hasUtilityAlert
            ? `${t('nav.utility', 'Utilities')} — ${t('nav.utility_alerts', 'Alerts active')}`
            : t('nav.utility', 'Utilities')
        }
        title={t('nav.utility', 'Utilities')}
        className={`hk-acrylic-pill w-10 h-10 grid place-items-center shrink-0 relative ${
          leftPanel === 'utility'
            ? 'text-fantasy-accent ring-1 ring-fantasy-accent/60'
            : 'text-gray-100 hover:text-fantasy-accent'
        }`}
      >
        <Compass size={18} />
        {hasUtilityAlert && (
          <>
            <span aria-hidden="true" className="absolute top-1.5 right-1.5 w-2 h-2 rounded-full bg-fantasy-accent animate-pulse" />
            <span className="sr-only">{t('nav.utility_alerts', 'Alerts active')}</span>
          </>
        )}
      </MotionButton>

      {isSmartphoneAvailable && (
        <MotionButton
          type="button"
          disabled={inCombat}
          onClick={onOpenPhone}
          title={hasPhoneAlerts ? `${cleanDeviceName} (${phoneAlertCount})` : cleanDeviceName}
          aria-label={hasPhoneAlerts ? `${cleanDeviceName} (${phoneAlertCount})` : cleanDeviceName}
          className={`hk-acrylic-pill w-10 h-10 grid place-items-center shrink-0 relative ${
            phoneModalOpen
              ? 'text-fantasy-accent ring-1 ring-fantasy-accent/60'
              : 'text-gray-100 hover:text-fantasy-accent'
          } disabled:opacity-45 disabled:cursor-not-allowed`}
        >
          <Smartphone size={18} />
          {hasPhoneAlerts && (
            <>
              <span aria-hidden="true" className="absolute top-1.5 right-1.5 w-2 h-2 rounded-full bg-pink-400 animate-pulse" />
              <span className="sr-only">
                {`${cleanDeviceName} (${phoneAlertCount})`}
              </span>
            </>
          )}
        </MotionButton>
      )}

      <MotionButton
        onClick={onToggleWorldMap}
        aria-expanded={leftPanel === 'map'}
        aria-label={t('nav.map', 'World Map')}
        title={t('nav.map', 'World Map')}
        className={`hk-acrylic-pill w-10 h-10 grid place-items-center shrink-0 ${
          leftPanel === 'map'
            ? 'text-fantasy-accent ring-1 ring-fantasy-accent/60'
            : 'text-gray-100 hover:text-fantasy-accent'
        }`}
      >
        <Map size={18} />
      </MotionButton>

      <MotionButton
        onClick={onOpenTimeSkip}
        disabled={processingTurn || inCombat}
        data-testid="hud-clock-pill"
        title={
          inCombat
            ? `${dayLabel} • ${formattedClock} (${timePhase.label}) • ${seasonDateFull} (${dayCountLabel}) • ${turnLabel} — ${t('actions.cannot_rest_combat', 'Cannot rest during combat')}`
            : `${dayLabel} • ${formattedClock} (${timePhase.label}) • ${seasonDateFull} (${dayCountLabel}) • ${turnLabel} — ${t('actions.open_chronos', 'Skip time or rest')}`
        }
        className={`hk-acrylic-pill min-h-10 h-auto ${
          compact ? 'px-3 py-1.5 gap-2' : 'px-4 sm:px-5 py-1.5 gap-2.5'
        } inline-flex items-center shrink-0 disabled:opacity-75`}
      >
        <span
          aria-hidden="true"
          className={`inline-grid place-items-center shrink-0 rounded-full ${
            compact ? 'w-6 h-6' : 'w-7 h-7'
          } ${timePhase.badgeClass}`}
        >
          <TimePhaseIcon
            size={compact ? 16 : 19}
            strokeWidth={2.15}
            className={timePhase.colorClass}
            aria-hidden="true"
          />
        </span>
        <span
          className={`inline-flex items-center ${
            compact ? 'gap-1.5 text-[11px]' : 'gap-2 text-xs'
          } font-semibold text-gray-100 tabular-nums whitespace-nowrap`}
        >
          <span>{compact ? shortDayLabel : dayLabel}</span>
          <span aria-hidden="true" className="opacity-45">•</span>
          <span>{formattedClock}</span>
          <span aria-hidden="true" className="opacity-45">•</span>
          <span>{compact ? shortTurnLabel : turnLabel}</span>
        </span>
      </MotionButton>

      <MotionButton
        type="button"
        onClick={onOpenCalendar}
        data-testid="hud-calendar-pill"
        aria-label={
          isStasis
            ? `${seasonDateFull} — ${t('calendar.stasis_pill_hint', 'Temporal Stasis')} — ${t('calendar.open_calendar', 'Open Almanac & Calendar')}${todayPins.length > 0 ? ` — ${pinsTooltipLines.join(', ')}` : ''}`
            : `${seasonDateFull} (${dayCountLabel})${festivalHintSuffix}${playerBdayTooltipSuffix}${todayPins.length > 0 ? ` • ${pinsTooltipLines.join(', ')}` : ''} — ${t('calendar.open_calendar', 'Open Almanac & Calendar')}`
        }
        title={`${seasonDateFull} (${dayCountLabel})${festivalHintSuffix}${playerBdayTooltipSuffix}${isStasis ? ` • ${t('calendar.stasis_pill_hint', 'Temporal Stasis')}` : ''} — ${t('calendar.open_calendar', 'Open Almanac & Calendar')}${pinsTooltipSuffix}`}
        className={`hk-acrylic-pill min-h-10 h-auto relative ${
          compact ? 'px-2.5 py-1.5 gap-1.5' : 'px-3.5 py-1.5 gap-2'
        } inline-flex items-center shrink-0 hover:text-fantasy-accent ${
          hasActiveFestival
            ? hasActiveOccult
              ? 'border-violet-400/45'
              : 'border-amber-400/45'
            : ''
        }`}
      >
        <span
          aria-hidden="true"
          className={`inline-grid place-items-center shrink-0 rounded-full ${
            compact ? 'w-6 h-6' : 'w-7 h-7'
          } ${seasonMeta.badgeClass}`}
        >
          <SeasonIcon
            size={compact ? 14 : 16}
            strokeWidth={2.1}
            className={seasonMeta.colorClass}
            aria-hidden="true"
          />
        </span>
        <span
          className={`inline-flex items-center ${
            compact ? 'gap-1 text-[11px]' : 'gap-1.5 text-xs'
          } font-semibold text-gray-100 tabular-nums whitespace-nowrap`}
        >
          <span>{compact ? seasonDateShort : seasonDateFull}</span>
          {isStasis && (
            <span
              data-testid="hud-calendar-stasis-badge"
              aria-hidden="true"
              className="text-[11px]"
            >
              ⏳
            </span>
          )}
        </span>
        {hasActiveFestival && (
          <span
            data-testid="hud-calendar-festival-indicator"
            aria-hidden="true"
            className={`absolute top-1 right-1 w-2 h-2 rounded-full animate-pulse ${
              hasActiveOccult
                ? 'bg-violet-400 shadow-[0_0_8px_rgba(167,139,250,0.85)]'
                : 'bg-amber-400 shadow-[0_0_8px_rgba(251,191,36,0.85)]'
            }`}
          />
        )}
        {!hasActiveFestival && activePlayerBirthdays.length > 0 && (
          <span
            data-testid="hud-calendar-birthday-indicator"
            aria-hidden="true"
            className="absolute top-1 right-1 w-2 h-2 rounded-full bg-amber-300 shadow-[0_0_8px_rgba(252,211,77,0.9)] animate-pulse"
          />
        )}
      </MotionButton>

      <MotionButton
        type="button"
        onClick={onOpenWeather}
        data-testid="hud-weather-pill"
        aria-label={`${weatherFull}${weatherTemp ? `, ${weatherTemp}` : ''}${weatherTooltipSuffix} — ${t('weather.open_weather', 'Open Weather Forecast')}`}
        title={`${weatherFull}${weatherTemp ? ` • ${weatherTemp}` : ''}${weatherTooltipSuffix} — ${t('weather.open_weather', 'Open Weather Forecast')}`}
        className={`hk-acrylic-pill min-h-10 h-auto relative ${
          compact ? 'px-2.5 py-1.5 gap-1.5' : 'px-3.5 py-1.5 gap-2'
        } inline-flex items-center shrink-0 hover:text-fantasy-accent`}
      >
        <span
          aria-hidden="true"
          className={`inline-grid place-items-center shrink-0 rounded-full ${
            compact ? 'w-6 h-6' : 'w-7 h-7'
          } ${weatherMeta.badgeClass}`}
        >
          <WeatherIcon
            size={compact ? 14 : 16}
            strokeWidth={2.1}
            className={weatherMeta.colorClass}
            aria-hidden="true"
          />
        </span>
        <span
          data-testid="hud-weather-pill-text"
          className={`inline-flex items-center ${
            compact ? 'gap-1 text-[11px]' : 'gap-1.5 text-xs'
          } font-semibold text-gray-100 whitespace-nowrap`}
        >
          <span>{compact ? weatherShort : weatherFull}</span>
          {!compact && weatherTemp && (
            <>
              <span aria-hidden="true" className="opacity-45">•</span>
              <span className="tabular-nums text-gray-200">{weatherTemp}</span>
            </>
          )}
        </span>
        {showExposureDot && comfortMeta && (
          <>
            <span
              data-testid="hud-weather-exposure-dot"
              aria-hidden="true"
              className={`absolute top-1 right-1 w-2 h-2 rounded-full ${
                weatherComfort.comfort_state === 'soaked' ||
                weatherComfort.comfort_state === 'chilled'
                  ? 'bg-sky-400 shadow-[0_0_8px_rgba(56,189,248,0.85)]'
                  : 'bg-amber-400 shadow-[0_0_8px_rgba(251,191,36,0.85)]'
              }`}
            />
            <span className="sr-only">
              {t('weather.exposure_dot_sr', {
                state: comfortMeta.label,
                defaultValue: `Weather comfort notice: ${comfortMeta.label}`,
              })}
            </span>
          </>
        )}
      </MotionButton>

      {wsStatus === 'reconnecting' && (
        <span
          role="status"
          aria-live="polite"
          className="hk-acrylic-pill h-10 px-3 inline-flex items-center gap-1.5 shrink-0 text-xs font-semibold text-amber-300 border border-amber-500/40 bg-amber-950/50"
        >
          <WifiOff size={13} className="animate-pulse shrink-0" />
          <span className={compact ? 'hidden sm:inline' : ''}>
            {t('status.reconnecting', 'Reconnecting…')}
          </span>
        </span>
      )}
    </div>
  );
};

export default GameTopLeftControls;

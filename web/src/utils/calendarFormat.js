import {
  Cloud,
  CloudDrizzle,
  CloudFog,
  CloudLightning,
  CloudRain,
  CloudSnow,
  CloudSun,
  Flame,
  Flower2,
  Leaf,
  Snowflake,
  Sparkles,
  Sun,
  Wind,
} from 'lucide-react';
import { getDayOfWeekLabel, normalizeMinute, SEASONAL_SUN_MINUTES } from './timeFormat';

export const SEASONS_ORDER = Object.freeze(['spring', 'summer', 'autumn', 'winter']);
export const VALID_SEASON_LENGTHS = Object.freeze([14, 21, 28]);
export const WEATHER_PERIODS = Object.freeze(['morning', 'afternoon', 'evening', 'night']);
export const WEATHER_ARCHETYPES = Object.freeze([
  'clear',
  'partly_cloudy',
  'overcast',
  'breeze',
  'fog',
  'light_rain',
  'heavy_rain',
  'thunderstorm',
  'heatwave',
  'light_snow',
  'heavy_snow',
  'blizzard',
]);

export const SEASON_META = Object.freeze({
  spring: Object.freeze({
    key: 'spring',
    index: 0,
    iconKey: 'flower2',
    Icon: Flower2,
    emoji: '🌸',
    labelKey: 'calendar.season_spring',
    shortKey: 'calendar.season_spring_short',
    defaultLabel: 'Spring',
    defaultShort: 'Spr',
    colorClass: 'text-emerald-300',
    badgeClass: 'bg-emerald-500/15 ring-1 ring-emerald-400/35',
    borderClass: 'border-emerald-400/35',
    surfaceClass: 'bg-emerald-500/10',
    accentTextClass: 'text-emerald-200',
    pillActiveClass: 'bg-emerald-500/20 border-emerald-400/60 text-emerald-100',
  }),
  summer: Object.freeze({
    key: 'summer',
    index: 1,
    iconKey: 'sun',
    Icon: Sun,
    emoji: '☀️',
    labelKey: 'calendar.season_summer',
    shortKey: 'calendar.season_summer_short',
    defaultLabel: 'Summer',
    defaultShort: 'Sum',
    colorClass: 'text-amber-300',
    badgeClass: 'bg-amber-500/15 ring-1 ring-amber-400/35',
    borderClass: 'border-amber-400/35',
    surfaceClass: 'bg-amber-500/10',
    accentTextClass: 'text-amber-200',
    pillActiveClass: 'bg-amber-500/20 border-amber-400/60 text-amber-100',
  }),
  autumn: Object.freeze({
    key: 'autumn',
    index: 2,
    iconKey: 'leaf',
    Icon: Leaf,
    emoji: '🍂',
    labelKey: 'calendar.season_autumn',
    shortKey: 'calendar.season_autumn_short',
    defaultLabel: 'Autumn',
    defaultShort: 'Aut',
    colorClass: 'text-orange-300',
    badgeClass: 'bg-orange-500/15 ring-1 ring-orange-400/35',
    borderClass: 'border-orange-400/35',
    surfaceClass: 'bg-orange-500/10',
    accentTextClass: 'text-orange-200',
    pillActiveClass: 'bg-orange-500/20 border-orange-400/60 text-orange-100',
  }),
  winter: Object.freeze({
    key: 'winter',
    index: 3,
    iconKey: 'snowflake',
    Icon: Snowflake,
    emoji: '❄️',
    labelKey: 'calendar.season_winter',
    shortKey: 'calendar.season_winter_short',
    defaultLabel: 'Winter',
    defaultShort: 'Win',
    colorClass: 'text-sky-300',
    badgeClass: 'bg-sky-500/15 ring-1 ring-sky-400/35',
    borderClass: 'border-sky-400/35',
    surfaceClass: 'bg-sky-500/10',
    accentTextClass: 'text-sky-200',
    pillActiveClass: 'bg-sky-500/20 border-sky-400/60 text-sky-100',
  }),
});

export const WEATHER_ARCHETYPE_META = Object.freeze({
  clear: Object.freeze({
    key: 'clear',
    iconKey: 'sun',
    Icon: Sun,
    labelKey: 'weather.arch_clear',
    shortKey: 'weather.arch_clear_short',
    defaultLabel: 'Clear Sky',
    defaultShort: 'Clear',
    colorClass: 'text-amber-300',
    badgeClass: 'bg-amber-500/15 ring-1 ring-amber-400/35',
    particleKind: 'none',
  }),
  partly_cloudy: Object.freeze({
    key: 'partly_cloudy',
    iconKey: 'cloud_sun',
    Icon: CloudSun,
    labelKey: 'weather.arch_partly_cloudy',
    shortKey: 'weather.arch_partly_cloudy_short',
    defaultLabel: 'Partly Cloudy',
    defaultShort: 'Cloudy',
    colorClass: 'text-amber-200',
    badgeClass: 'bg-sky-400/15 ring-1 ring-sky-300/30',
    particleKind: 'none',
  }),
  overcast: Object.freeze({
    key: 'overcast',
    iconKey: 'cloud',
    Icon: Cloud,
    labelKey: 'weather.arch_overcast',
    shortKey: 'weather.arch_overcast_short',
    defaultLabel: 'Overcast',
    defaultShort: 'Overcast',
    colorClass: 'text-slate-300',
    badgeClass: 'bg-slate-400/15 ring-1 ring-slate-400/30',
    particleKind: 'none',
  }),
  breeze: Object.freeze({
    key: 'breeze',
    iconKey: 'wind',
    Icon: Wind,
    labelKey: 'weather.arch_breeze',
    shortKey: 'weather.arch_breeze_short',
    defaultLabel: 'Breeze',
    defaultShort: 'Breeze',
    colorClass: 'text-teal-300',
    badgeClass: 'bg-teal-400/15 ring-1 ring-teal-400/30',
    particleKind: 'none',
  }),
  fog: Object.freeze({
    key: 'fog',
    iconKey: 'cloud_fog',
    Icon: CloudFog,
    labelKey: 'weather.arch_fog',
    shortKey: 'weather.arch_fog_short',
    defaultLabel: 'Fog',
    defaultShort: 'Fog',
    colorClass: 'text-zinc-300',
    badgeClass: 'bg-zinc-400/15 ring-1 ring-zinc-400/30',
    particleKind: 'mist',
  }),
  light_rain: Object.freeze({
    key: 'light_rain',
    iconKey: 'cloud_drizzle',
    Icon: CloudDrizzle,
    labelKey: 'weather.arch_light_rain',
    shortKey: 'weather.arch_light_rain_short',
    defaultLabel: 'Light Rain',
    defaultShort: 'Drizzle',
    colorClass: 'text-sky-300',
    badgeClass: 'bg-sky-400/15 ring-1 ring-sky-400/35',
    particleKind: 'rain',
  }),
  heavy_rain: Object.freeze({
    key: 'heavy_rain',
    iconKey: 'cloud_rain',
    Icon: CloudRain,
    labelKey: 'weather.arch_heavy_rain',
    shortKey: 'weather.arch_heavy_rain_short',
    defaultLabel: 'Heavy Rain',
    defaultShort: 'Rain',
    colorClass: 'text-blue-300',
    badgeClass: 'bg-blue-500/15 ring-1 ring-blue-400/35',
    particleKind: 'heavy_rain',
  }),
  thunderstorm: Object.freeze({
    key: 'thunderstorm',
    iconKey: 'cloud_lightning',
    Icon: CloudLightning,
    labelKey: 'weather.arch_thunderstorm',
    shortKey: 'weather.arch_thunderstorm_short',
    defaultLabel: 'Thunderstorm',
    defaultShort: 'Storm',
    colorClass: 'text-indigo-300',
    badgeClass: 'bg-indigo-500/15 ring-1 ring-indigo-400/40',
    particleKind: 'heavy_rain',
  }),
  heatwave: Object.freeze({
    key: 'heatwave',
    iconKey: 'flame',
    Icon: Flame,
    labelKey: 'weather.arch_heatwave',
    shortKey: 'weather.arch_heatwave_short',
    defaultLabel: 'Heatwave',
    defaultShort: 'Hot',
    colorClass: 'text-orange-400',
    badgeClass: 'bg-orange-500/15 ring-1 ring-orange-400/40',
    particleKind: 'sparks',
  }),
  light_snow: Object.freeze({
    key: 'light_snow',
    iconKey: 'snowflake',
    Icon: Snowflake,
    labelKey: 'weather.arch_light_snow',
    shortKey: 'weather.arch_light_snow_short',
    defaultLabel: 'Light Snow',
    defaultShort: 'Flurries',
    colorClass: 'text-sky-200',
    badgeClass: 'bg-sky-400/15 ring-1 ring-sky-300/35',
    particleKind: 'snow',
  }),
  heavy_snow: Object.freeze({
    key: 'heavy_snow',
    iconKey: 'cloud_snow',
    Icon: CloudSnow,
    labelKey: 'weather.arch_heavy_snow',
    shortKey: 'weather.arch_heavy_snow_short',
    defaultLabel: 'Heavy Snow',
    defaultShort: 'Snow',
    colorClass: 'text-blue-200',
    badgeClass: 'bg-blue-400/15 ring-1 ring-blue-300/35',
    particleKind: 'snow',
  }),
  blizzard: Object.freeze({
    key: 'blizzard',
    iconKey: 'cloud_snow',
    Icon: CloudSnow,
    labelKey: 'weather.arch_blizzard',
    shortKey: 'weather.arch_blizzard_short',
    defaultLabel: 'Blizzard',
    defaultShort: 'Blizzard',
    colorClass: 'text-cyan-200',
    badgeClass: 'bg-cyan-400/20 ring-1 ring-cyan-300/45',
    particleKind: 'blizzard',
  }),
});

export const SPIRIT_REALM_WEATHER_META = Object.freeze({
  key: 'spirit_realm',
  iconKey: 'sparkles',
  Icon: Sparkles,
  colorClass: 'text-fuchsia-300',
  badgeClass: 'bg-fuchsia-500/15 ring-1 ring-fuchsia-400/35',
  particleKind: 'sparks',
});

const FEEL_BAND_KEYS = Object.freeze({
  freezing: { key: 'weather.feel_freezing', def: 'Freezing' },
  cold: { key: 'weather.feel_cold', def: 'Cold' },
  chilly: { key: 'weather.feel_chilly', def: 'Chilly' },
  crisp: { key: 'weather.feel_crisp', def: 'Crisp' },
  mild: { key: 'weather.feel_mild', def: 'Mild' },
  warm: { key: 'weather.feel_warm', def: 'Warm' },
  hot: { key: 'weather.feel_hot', def: 'Hot' },
  scorching: { key: 'weather.feel_scorching', def: 'Scorching' },
});

const PERIOD_LABEL_KEYS = Object.freeze({
  morning: { key: 'weather.period_morning', def: 'Morning' },
  afternoon: { key: 'weather.period_afternoon', def: 'Afternoon' },
  evening: { key: 'weather.period_evening', def: 'Evening' },
  night: { key: 'weather.period_night', def: 'Night' },
});

const tr = (t, key, def, opts) => (typeof t === 'function' ? t(key, opts ? { ...opts, defaultValue: def } : def) : def);

export const normalizeSeasonLength = (val) => {
  const num = Number(val);
  return VALID_SEASON_LENGTHS.includes(num) ? num : 14;
};

export const normalizeSeasonKey = (season) => {
  const raw = String(season || 'spring').trim().toLowerCase();
  return SEASON_META[raw] ? raw : 'spring';
};

export const getSeasonMeta = (season) => SEASON_META[normalizeSeasonKey(season)];

export const getWeatherPeriodForMinute = (totalMinutes, _season = 'spring') => {
  const norm = normalizeMinute(totalMinutes);
  if (norm >= 360 && norm < 720) return 'morning';
  if (norm >= 720 && norm < 1020) return 'afternoon';
  if (norm >= 1020 && norm < 1200) return 'evening';
  return 'night';
};

export const getCalendarWeekdayLabel = (calOrDay, t = null, { short = false } = {}) => {
  if (typeof calOrDay === 'number') {
    return getDayOfWeekLabel(calOrDay, t, { short });
  }
  if (calOrDay && typeof calOrDay === 'object') {
    if (calOrDay.weekday_index != null && Number.isFinite(Number(calOrDay.weekday_index))) {
      const wIdx = ((Math.floor(Number(calOrDay.weekday_index)) % 7) + 7) % 7;
      return getDayOfWeekLabel(wIdx + 1, t, { short });
    }
    if (calOrDay.day_of_season != null && Number.isFinite(Number(calOrDay.day_of_season))) {
      const wIdx = (Math.max(1, Math.floor(Number(calOrDay.day_of_season))) - 1) % 7;
      return getDayOfWeekLabel(wIdx + 1, t, { short });
    }
    if (calOrDay.total_day != null) {
      return getDayOfWeekLabel(calOrDay.total_day, t, { short });
    }
  }
  return getDayOfWeekLabel(1, t, { short });
};

export const getWeatherIconMeta = (weatherOrArchetype) => {
  if (!weatherOrArchetype) return WEATHER_ARCHETYPE_META.clear;
  if (typeof weatherOrArchetype === 'string') {
    const k = weatherOrArchetype.trim().toLowerCase();
    if (k === 'spirit_realm' || k === 'sparkles') return SPIRIT_REALM_WEATHER_META;
    return WEATHER_ARCHETYPE_META[k] || WEATHER_ARCHETYPE_META.clear;
  }
  const overlay = String(weatherOrArchetype.overlay_profile || '').trim().toLowerCase();
  const iconKey = String(weatherOrArchetype.icon_key || '').trim().toLowerCase();
  if (overlay === 'spirit_realm' || iconKey === 'sparkles') {
    return SPIRIT_REALM_WEATHER_META;
  }
  const arch = String(weatherOrArchetype.archetype || '').trim().toLowerCase();
  return WEATHER_ARCHETYPE_META[arch] || WEATHER_ARCHETYPE_META.clear;
};

export const computeFallbackCalendarDate = (currentDay = 1, seasonLength = 14) => {
  const len = normalizeSeasonLength(seasonLength);
  const totalDay = Math.max(1, Math.floor(Number(currentDay) || 1));
  const daysPerYear = len * 4;
  const zeroIdx = totalDay - 1;
  const year = Math.floor(zeroIdx / daysPerYear) + 1;
  const dayInYear = zeroIdx % daysPerYear;
  const seasonIndex = Math.floor(dayInYear / len);
  const dayOfSeason = (dayInYear % len) + 1;
  const season = SEASONS_ORDER[seasonIndex] || 'spring';
  const meta = getSeasonMeta(season);
  const sun = SEASONAL_SUN_MINUTES[season] || SEASONAL_SUN_MINUTES.spring;
  const weekdayIndex = zeroIdx % 7;

  return {
    year,
    season,
    season_index: meta.index,
    season_name: meta.defaultLabel,
    season_short: meta.defaultShort,
    season_icon_key: meta.iconKey,
    season_emoji: meta.emoji,
    accent_token: season,
    day_of_season: dayOfSeason,
    season_length: len,
    days_per_year: daysPerYear,
    total_day: totalDay,
    weekday_index: weekdayIndex,
    sunrise_minute: sun.sunrise,
    sunset_minute: sun.sunset,
    is_temporal_stasis: false,
    realm_name: '',
    arrival_toast: null,
  };
};

export const resolveClientCalendarDate = (session, seasonLengthOverride = null) => {
  const backendCal = session?.calendar;
  if (backendCal && typeof backendCal === 'object' && backendCal.season && backendCal.day_of_season != null) {
    const season = normalizeSeasonKey(backendCal.season);
    const meta = getSeasonMeta(season);
    const sun = SEASONAL_SUN_MINUTES[season] || SEASONAL_SUN_MINUTES.spring;
    const len = normalizeSeasonLength(backendCal.season_length ?? seasonLengthOverride ?? session?.season_length ?? 14);
    const totalDay = Math.max(1, Math.floor(Number(backendCal.total_day ?? session?.current_day ?? session?.day ?? 1) || 1));
    const dayOfSeason = Math.max(1, Math.floor(Number(backendCal.day_of_season) || 1));
    return {
      ...backendCal,
      season,
      season_index: backendCal.season_index ?? meta.index,
      season_icon_key: backendCal.season_icon_key || meta.iconKey,
      season_emoji: backendCal.season_emoji || meta.emoji,
      season_length: len,
      days_per_year: backendCal.days_per_year || len * 4,
      total_day: totalDay,
      weekday_index: backendCal.weekday_index ?? (dayOfSeason - 1) % 7,
      sunrise_minute: backendCal.sunrise_minute ?? sun.sunrise,
      sunset_minute: backendCal.sunset_minute ?? sun.sunset,
      is_temporal_stasis: Boolean(backendCal.is_temporal_stasis),
    };
  }
  const day = session?.current_day ?? session?.day ?? 1;
  const len = seasonLengthOverride ?? session?.season_length ?? 14;
  return computeFallbackCalendarDate(day, len);
};

export const isSessionTemporalStasis = (session) =>
  Boolean(
    session?.calendar?.is_temporal_stasis ||
      session?.weather?.is_temporal_stasis ||
      session?.weather?.mortal_world_paused ||
      session?.weather?.active?.is_temporal_stasis ||
      session?.realm_hud?.is_temporal_stasis
  );

export const buildFallbackYearOverview = (session, yearOverride = null, t = null) => {
  const today = resolveClientCalendarDate(session);
  const len = today.season_length || 14;
  const daysPerYear = len * SEASONS_ORDER.length;
  const targetYear = Math.max(1, Math.floor(Number(yearOverride ?? today.year) || 1));
  const todaySeasonIdx = Number.isFinite(Number(today.season_index))
    ? Number(today.season_index)
    : getSeasonMeta(today.season).index;
  const todayDos = Math.max(1, Math.floor(Number(today.day_of_season) || 1));
  const todayCalIdx = (today.year - 1) * daysPerYear + todaySeasonIdx * len + (todayDos - 1);

  const seasons = SEASONS_ORDER.map((seasonKey, sIdx) => {
    const meta = getSeasonMeta(seasonKey);
    const sun = SEASONAL_SUN_MINUTES[seasonKey] || SEASONAL_SUN_MINUTES.spring;
    const days = Array.from({ length: len }, (_, dIdx) => {
      const dayOfSeason = dIdx + 1;
      const cellCalIdx = (targetYear - 1) * daysPerYear + sIdx * len + dIdx;
      const rawDay = today.total_day + (cellCalIdx - todayCalIdx);
      const totalDay = Math.max(1, rawDay);
      const wIdx = dIdx % 7;
      return {
        year: targetYear,
        season: seasonKey,
        season_index: meta.index,
        day_of_season: dayOfSeason,
        total_day: totalDay,
        has_exact_day: rawDay >= 1,
        weekday_index: wIdx,
        weekday_name: getDayOfWeekLabel(wIdx + 1, t),
        weekday_short: getDayOfWeekLabel(wIdx + 1, t, { short: true }),
        is_today: cellCalIdx === todayCalIdx,
        is_past: cellCalIdx < todayCalIdx,
        is_future: cellCalIdx > todayCalIdx,
      };
    });
    const weeks = [];
    for (let i = 0; i < days.length; i += 7) {
      weeks.push(days.slice(i, i + 7));
    }
    return {
      key: seasonKey,
      index: meta.index,
      name: formatSeasonLabel(seasonKey, t),
      short_name: formatSeasonLabel(seasonKey, t, { short: true }),
      emoji: meta.emoji,
      icon_key: meta.iconKey,
      sunrise_minute: sun.sunrise,
      sunset_minute: sun.sunset,
      weeks,
      days,
    };
  });

  const forecastList = Array.isArray(session?.weather?.forecast_7d) ? session.weather.forecast_7d : [];
  const weatherByDay = {};
  if (session?.weather?.active) {
    weatherByDay[String(today.total_day)] = {
      ...session.weather.active,
      today_periods: session.weather.today_periods || null,
    };
  }
  for (const item of forecastList) {
    const offset = Number(item?.day_offset);
    if (Number.isFinite(offset) && offset >= 0) {
      weatherByDay[String(today.total_day + offset)] = item;
    }
  }

  return {
    session_id: session?.id ?? session?.session_id ?? null,
    year: targetYear,
    season_length: len,
    days_per_year: len * 4,
    today,
    seasons,
    calendar: today,
    weather: session?.weather || null,
    weather_by_day: weatherByDay,
    commitments_by_day: {},
    events_by_day: {},
    is_temporal_stasis: isSessionTemporalStasis(session),
    realm_name: today.realm_name || session?.realm_hud?.realm_name || '',
  };
};

export const offsetCalendarDate = (baseCal, dayOffset = 0) => {
  const resolved =
    baseCal && baseCal.season && baseCal.day_of_season != null
      ? baseCal
      : computeFallbackCalendarDate(1, 14);
  const len = normalizeSeasonLength(resolved.season_length);
  const daysPerYear = len * SEASONS_ORDER.length;
  const startSeasonIdx = Math.max(
    0,
    Math.min(
      SEASONS_ORDER.length - 1,
      Number.isFinite(Number(resolved.season_index))
        ? Number(resolved.season_index)
        : getSeasonMeta(resolved.season).index
    )
  );
  const startYear = Math.max(1, Math.floor(Number(resolved.year) || 1));
  const startDayOfSeason = Math.max(1, Math.floor(Number(resolved.day_of_season) || 1));
  const offset = Math.floor(Number(dayOffset) || 0);
  const absIdx = Math.max(
    0,
    (startYear - 1) * daysPerYear + startSeasonIdx * len + (startDayOfSeason - 1) + offset
  );
  const year = Math.floor(absIdx / daysPerYear) + 1;
  const dayInYear = absIdx % daysPerYear;
  const seasonIdx = Math.floor(dayInYear / len);
  const dayOfSeason = (dayInYear % len) + 1;
  const season = SEASONS_ORDER[seasonIdx] || 'spring';
  const meta = getSeasonMeta(season);
  const sun = SEASONAL_SUN_MINUTES[season] || SEASONAL_SUN_MINUTES.spring;
  const baseTotalDay = Math.max(1, Math.floor(Number(resolved.total_day) || 1));
  const totalDay = Math.max(1, baseTotalDay + offset);

  return {
    year,
    season,
    season_index: meta.index,
    season_name: meta.defaultLabel,
    season_short: meta.defaultShort,
    season_icon_key: meta.iconKey,
    season_emoji: meta.emoji,
    accent_token: season,
    day_of_season: dayOfSeason,
    season_length: len,
    days_per_year: daysPerYear,
    total_day: totalDay,
    weekday_index: (dayOfSeason - 1) % 7,
    sunrise_minute: sun.sunrise,
    sunset_minute: sun.sunset,
    is_temporal_stasis: Boolean(resolved.is_temporal_stasis),
    realm_name: resolved.realm_name || '',
  };
};

export const formatSeasonLabel = (season, t = null, { short = false } = {}) => {
  const meta = getSeasonMeta(season);
  return tr(t, short ? meta.shortKey : meta.labelKey, short ? meta.defaultShort : meta.defaultLabel);
};

export const formatSeasonDate = (cal, t = null, { short = false, includeYear = true } = {}) => {
  if (!cal) return '';
  const seasonText = formatSeasonLabel(cal.season, t, { short });
  const dayNum = Math.max(1, Number(cal.day_of_season ?? 1) || 1);
  if (short) {
    return tr(t, 'calendar.date_short_format', `${seasonText} ${dayNum}`, {
      season: seasonText,
      seasonShort: seasonText,
      day: dayNum,
      year: cal.year || 1,
    });
  }
  if (!includeYear) {
    return `${seasonText} ${dayNum}`;
  }
  const yearNum = Math.max(1, Number(cal.year ?? 1) || 1);
  const yearShort = tr(t, 'calendar.year_short', `Yr ${yearNum}`, { year: yearNum });
  return tr(t, 'calendar.date_format', `${seasonText} ${dayNum}, ${yearShort}`, {
    season: seasonText,
    day: dayNum,
    year: yearNum,
    yearShort,
  });
};

export const formatWeatherPeriodLabel = (period, t = null) => {
  const key = String(period || 'morning').trim().toLowerCase();
  const entry = PERIOD_LABEL_KEYS[key] || PERIOD_LABEL_KEYS.morning;
  return tr(t, entry.key, entry.def);
};

export const formatFeelBandLabel = (feelBand, t = null, fallback = '') => {
  const key = String(feelBand || '').trim().toLowerCase();
  const entry = FEEL_BAND_KEYS[key];
  if (entry) return tr(t, entry.key, fallback || entry.def);
  return fallback || tr(t, 'weather.feel_mild', 'Mild');
};

export const formatWeatherLabel = (weatherEntry, t = null, { short = false } = {}) => {
  if (!weatherEntry) return formatWeatherLabel({ archetype: 'clear' }, t, { short });
  const overlay = String(weatherEntry.overlay_profile || 'standard').trim().toLowerCase();
  const isCustomOverlay = overlay && overlay !== 'standard' && overlay !== 'default';
  if (isCustomOverlay) {
    const candidate = short ? weatherEntry.short_label || weatherEntry.label : weatherEntry.label;
    if (candidate) return candidate;
  }
  const meta = getWeatherIconMeta(weatherEntry);
  if (meta.key === 'spirit_realm') {
    return tr(t, 'weather.spirit_ether_calm', weatherEntry.label || 'Still Ether');
  }
  const fallback = short ? meta.defaultShort : meta.defaultLabel;
  return tr(t, short ? meta.shortKey : meta.labelKey, fallback);
};

export const formatWeatherTemp = (weatherEntry, t = null) => {
  if (!weatherEntry) return '';
  if (weatherEntry.show_temp_c === true && Number.isFinite(Number(weatherEntry.temp_c))) {
    return `${Math.round(Number(weatherEntry.temp_c))}°C`;
  }
  return formatFeelBandLabel(weatherEntry.feel_band, t, weatherEntry.feel_label || '');
};

export const formatForecastTempRange = (forecastEntry, t = null) => {
  if (!forecastEntry) return '';
  const lowRaw = forecastEntry.temp_min_c ?? forecastEntry.temp_low_c;
  const highRaw = forecastEntry.temp_max_c ?? forecastEntry.temp_high_c;
  const low = Number(lowRaw);
  const high = Number(highRaw);
  if (forecastEntry.show_temp_c === true && Number.isFinite(low) && Number.isFinite(high)) {
    const rLo = Math.round(low);
    const rHi = Math.round(high);
    return rLo === rHi ? `${rLo}°C` : `${rLo}°C – ${rHi}°C`;
  }
  const fMin = forecastEntry.feel_min ? formatFeelBandLabel(String(forecastEntry.feel_min).toLowerCase(), t, forecastEntry.feel_min) : '';
  const fMax = forecastEntry.feel_max ? formatFeelBandLabel(String(forecastEntry.feel_max).toLowerCase(), t, forecastEntry.feel_max) : '';
  if (fMin && fMax) {
    return fMin === fMax ? fMin : `${fMin} – ${fMax}`;
  }
  return formatFeelBandLabel(forecastEntry.feel_band, t, forecastEntry.feel_label || fMin || fMax || '');
};

export const normalizeTodayPeriods = (todayPeriods) => {
  if (!todayPeriods) return [];
  if (Array.isArray(todayPeriods)) {
    return todayPeriods.filter((item) => item && typeof item === 'object');
  }
  if (typeof todayPeriods === 'object') {
    return WEATHER_PERIODS.filter((p) => todayPeriods[p] && typeof todayPeriods[p] === 'object').map((p) => ({
      period: p,
      ...todayPeriods[p],
    }));
  }
  return [];
};

export const resolveArrivalWeather = (session, dayOffset = 0, targetMinute = 480) => {
  const weather = session?.weather;
  if (!weather) return null;
  const targetPeriod = getWeatherPeriodForMinute(targetMinute);
  const offset = Math.max(0, Math.floor(Number(dayOffset) || 0));

  if (offset === 0) {
    const periods = normalizeTodayPeriods(weather.today_periods);
    const match = periods.find((item) => item.period === targetPeriod);
    if (match) return match;
    return weather.active || null;
  }

  const list = Array.isArray(weather.forecast_7d) ? weather.forecast_7d : [];
  const exact = list.find((item) => Number(item?.day_offset) === offset) || (offset <= list.length ? list[offset - 1] : null);
  if (!exact) return null;
  if (exact.periods && typeof exact.periods === 'object' && exact.periods[targetPeriod]) {
    return { ...exact.periods[targetPeriod], period: targetPeriod };
  }
  return exact;
};

export const resolveWeatherParticleKind = (session, uiPrefs = null) => {
  if (uiPrefs && uiPrefs.weatherAmbientParticles === false) return 'none';
  const active = session?.weather?.active;
  if (!active) return 'none';

  const explicit = String(active.particle_kind || '').trim().toLowerCase();
  if (explicit && explicit !== 'none') return explicit;

  const arch = String(active.archetype || '').trim().toLowerCase();
  const season = normalizeSeasonKey(session?.calendar?.season);
  if (season === 'spring' && (arch === 'breeze' || arch === 'partly_cloudy')) {
    return 'sakura';
  }
  if (season === 'autumn' && (arch === 'breeze' || arch === 'overcast')) {
    return 'leaves';
  }
  const meta = getWeatherIconMeta(active);
  return meta.particleKind || 'none';
};

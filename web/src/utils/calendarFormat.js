import {
  AlertTriangle,
  BookOpen,
  Cake,
  Cloud,
  CloudDrizzle,
  CloudFog,
  CloudLightning,
  CloudRain,
  CloudSnow,
  CloudSun,
  Coffee,
  Compass,
  Droplets,
  EyeOff,
  Flame,
  Flower2,
  Gift,
  Heart,
  HelpCircle,
  Home,
  Leaf,
  Moon,
  PartyPopper,
  Pin,
  Radiation,
  Shield,
  Skull,
  Snowflake,
  Sparkles,
  Sprout,
  Star,
  Store,
  Sun,
  Sunrise,
  Thermometer,
  Trophy,
  Umbrella,
  Waves,
  Wheat,
  Wind,
  Zap,
} from 'lucide-react';
import { getDayOfWeekLabel, normalizeMinute, SEASONAL_SUN_MINUTES } from './timeFormat';
import {
  buildOperationalSchedulePills,
  buildPinsIndexForYear,
  clampPinDayForSeasonLength,
  computeSmartTimeSkipPresets,
  extractClientCharacterBirthday,
  formatFestivalMemoryStamp,
  formatPlayerBirthdayDisplay,
  formatWeatherFrontStatus,
  hasPlayerBirthdayClaimedThisYear,
  mapPlayerBirthdayToSeasonLength,
  parseHhmmToMinute,
  pinMatchesCalendarDate,
  resolvePinsForDate,
  resolveWeatherFrontMeta,
} from './calendarUxHelpers';

export {
  buildOperationalSchedulePills,
  buildPinsIndexForYear,
  clampPinDayForSeasonLength,
  computeSmartTimeSkipPresets,
  extractClientCharacterBirthday,
  formatFestivalMemoryStamp,
  formatPlayerBirthdayDisplay,
  formatWeatherFrontStatus,
  hasPlayerBirthdayClaimedThisYear,
  mapPlayerBirthdayToSeasonLength,
  parseHhmmToMinute,
  pinMatchesCalendarDate,
  resolvePinsForDate,
  resolveWeatherFrontMeta,
};

export const FESTIVAL_ICON_MAP = Object.freeze({
  book: BookOpen,
  compass: Compass,
  flame: Flame,
  flower2: Flower2,
  heart: Heart,
  'help-circle': HelpCircle,
  leaf: Leaf,
  moon: Moon,
  snowflake: Snowflake,
  sparkles: Sparkles,
  sprout: Sprout,
  sun: Sun,
  sunrise: Sunrise,
  trophy: Trophy,
  wheat: Wheat,
  cake: Cake,
  gift: Gift,
  party: PartyPopper,
});

const WINDOW_ACCENT_STYLES = Object.freeze({
  pink: Object.freeze({
    tintClass: 'bg-pink-500/12 border-pink-400/30',
    stripClass: 'bg-pink-400/70',
    colorClass: 'text-pink-300',
    badgeClass: 'bg-pink-500/20 text-pink-200 border border-pink-400/35',
    pillClass: 'bg-pink-500/15 text-pink-200 border border-pink-400/30',
    dotClass: 'bg-pink-400',
    cardClass: 'border-pink-400/30 bg-pink-500/10',
  }),
  amber: Object.freeze({
    tintClass: 'bg-amber-500/10 border-amber-400/30',
    stripClass: 'bg-amber-400/70',
    colorClass: 'text-amber-300',
    badgeClass: 'bg-amber-500/20 text-amber-200 border border-amber-400/35',
    pillClass: 'bg-amber-500/15 text-amber-200 border border-amber-400/30',
    dotClass: 'bg-amber-400',
    cardClass: 'border-amber-400/30 bg-amber-500/10',
  }),
  orange: Object.freeze({
    tintClass: 'bg-orange-500/10 border-orange-400/30',
    stripClass: 'bg-orange-400/70',
    colorClass: 'text-orange-300',
    badgeClass: 'bg-orange-500/20 text-orange-200 border border-orange-400/35',
    pillClass: 'bg-orange-500/15 text-orange-200 border border-orange-400/30',
    dotClass: 'bg-orange-400',
    cardClass: 'border-orange-400/30 bg-orange-500/10',
  }),
  sky: Object.freeze({
    tintClass: 'bg-sky-500/10 border-sky-400/30',
    stripClass: 'bg-sky-400/70',
    colorClass: 'text-sky-300',
    badgeClass: 'bg-sky-500/20 text-sky-200 border border-sky-400/35',
    pillClass: 'bg-sky-500/15 text-sky-200 border border-sky-400/30',
    dotClass: 'bg-sky-400',
    cardClass: 'border-sky-400/30 bg-sky-500/10',
  }),
  emerald: Object.freeze({
    tintClass: 'bg-emerald-500/10 border-emerald-400/30',
    stripClass: 'bg-emerald-400/70',
    colorClass: 'text-emerald-300',
    badgeClass: 'bg-emerald-500/20 text-emerald-200 border border-emerald-400/35',
    pillClass: 'bg-emerald-500/15 text-emerald-200 border border-emerald-400/30',
    dotClass: 'bg-emerald-400',
    cardClass: 'border-emerald-400/30 bg-emerald-500/10',
  }),
  violet: Object.freeze({
    tintClass: 'bg-violet-500/10 border-violet-400/30',
    stripClass: 'bg-violet-400/70',
    colorClass: 'text-violet-300',
    badgeClass: 'bg-violet-500/20 text-violet-200 border border-violet-400/35',
    pillClass: 'bg-violet-500/15 text-violet-200 border border-violet-400/30',
    dotClass: 'bg-violet-400',
    cardClass: 'border-violet-400/30 bg-violet-500/10',
  }),
});

export const SEASONS_ORDER = Object.freeze(['spring', 'summer', 'autumn', 'winter']);
export const VALID_SEASON_LENGTHS = Object.freeze([14, 21, 28]);
export const VALID_SEASONAL_INTENSITIES = Object.freeze(['cozy', 'balanced', 'harsh']);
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
  return VALID_SEASON_LENGTHS.includes(num) ? num : 21;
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

export const computeFallbackCalendarDate = (currentDay = 1, seasonLength = 21) => {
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
    const len = normalizeSeasonLength(backendCal.season_length ?? seasonLengthOverride ?? session?.season_length ?? 21);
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
  const len = seasonLengthOverride ?? session?.season_length ?? 21;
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
  const len = today.season_length || 21;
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

  const stasisNow = isSessionTemporalStasis(session);
  const activeFests = !stasisNow && Array.isArray(session?.calendar?.active_festivals)
    ? session.calendar.active_festivals
    : [];
  const activeWins = !stasisNow && Array.isArray(session?.calendar?.active_windows)
    ? session.calendar.active_windows
    : [];
  const activeBdays = !stasisNow && Array.isArray(session?.calendar?.active_birthdays)
    ? session.calendar.active_birthdays
    : [];

  const festivalsByDay = {};
  const windowsByDay = {};
  const birthdaysByDay = {};

  if (activeFests.length > 0 || activeWins.length > 0) {
    const seenTodayIds = new Set();
    const todayCombined = [];
    for (const item of [...activeFests, ...activeWins]) {
      if (!item || typeof item !== 'object') continue;
      const iid = String(item.id || item.title || '');
      if (iid && seenTodayIds.has(iid)) continue;
      if (iid) seenTodayIds.add(iid);
      todayCombined.push(item);
    }
    if (todayCombined.length > 0) {
      festivalsByDay[String(today.total_day)] = todayCombined;
    }
  }
  if (activeWins.length > 0) {
    windowsByDay[String(today.total_day)] = activeWins;
  }
  if (activeBdays.length > 0) {
    birthdaysByDay[String(today.total_day)] = activeBdays;
  }

  const upcomingMarkers = !stasisNow && Array.isArray(session?.calendar?.upcoming_7d_markers)
    ? session.calendar.upcoming_7d_markers
    : [];
  for (const mk of upcomingMarkers) {
    if (!mk || typeof mk !== 'object') continue;
    const mkDay = mk.total_day != null ? Number(mk.total_day) : today.total_day + Number(mk.offset || 0);
    if (!Number.isFinite(mkDay) || mkDay < 1) continue;
    const mkKey = String(Math.floor(mkDay));
    if (Array.isArray(mk.festivals) && mk.festivals.length > 0 && !festivalsByDay[mkKey]) {
      festivalsByDay[mkKey] = mk.festivals;
    }
    if (Array.isArray(mk.birthdays) && mk.birthdays.length > 0 && !birthdaysByDay[mkKey]) {
      birthdaysByDay[mkKey] = mk.birthdays;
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
    active_front: session?.weather?.active_front || null,
    upcoming_front_advisory: session?.weather?.upcoming_front_advisory || null,
    active_conditions: session?.weather?.active_conditions || session?.active_conditions || null,
    weather_comfort: session?.weather_comfort || session?.weather?.weather_comfort || null,
    seasonal_mechanics_intensity:
      session?.seasonal_mechanics_intensity ??
      session?.calendar?.seasonal_mechanics_intensity ??
      session?.weather_comfort?.intensity ??
      null,
    weather_by_day: weatherByDay,
    commitments_by_day: {},
    events_by_day: {},
    festivals_by_day: festivalsByDay,
    windows_by_day: windowsByDay,
    birthdays_by_day: birthdaysByDay,
    festival_memories_by_day: {},
    player_birthdays_by_day: {},
    pins_by_day: {},
    operational_flags_by_day:
      !stasisNow && session?.calendar?.today_operational_flags
        ? { [String(today.total_day)]: session.calendar.today_operational_flags }
        : {},
    active_festivals: activeFests,
    active_today: activeFests,
    active_windows: activeWins,
    active_birthdays: activeBdays,
    active_player_birthdays:
      !stasisNow && Array.isArray(session?.calendar?.active_player_birthdays)
        ? session.calendar.active_player_birthdays
        : [],
    today_pins: Array.isArray(session?.calendar?.today_pins) ? session.calendar.today_pins : [],
    upcoming_7d_pins: Array.isArray(session?.calendar?.upcoming_7d_pins)
      ? session.calendar.upcoming_7d_pins
      : [],
    today_operational_flags:
      !stasisNow && session?.calendar?.today_operational_flags
        ? session.calendar.today_operational_flags
        : {},
    tomorrow_operational_flags:
      !stasisNow && session?.calendar?.tomorrow_operational_flags
        ? session.calendar.tomorrow_operational_flags
        : {},
    player_birthday_claimed_this_year: Boolean(session?.calendar?.player_birthday_claimed_this_year),
    next_festival: !stasisNow ? (session?.calendar?.next_festival || null) : null,
    upcoming_7d_markers: upcomingMarkers,
    has_occult_layer:
      typeof session?.calendar?.has_occult_layer === 'boolean'
        ? session.calendar.has_occult_layer
        : undefined,
    is_temporal_stasis: stasisNow,
    realm_name: today.realm_name || session?.realm_hud?.realm_name || '',
  };
};

export const offsetCalendarDate = (baseCal, dayOffset = 0) => {
  const resolved =
    baseCal && baseCal.season && baseCal.day_of_season != null
      ? baseCal
      : computeFallbackCalendarDate(1, 21);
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
  if (season === 'spring' && arch === 'breeze') {
    return 'sakura';
  }
  if (season === 'autumn' && arch === 'breeze') {
    return 'leaves';
  }
  const meta = getWeatherIconMeta(active);
  return meta.particleKind || 'none';
};

export const getFestivalBadgeMeta = (event) => {
  const iconKey = String(event?.icon_key || '').trim().toLowerCase();
  const accent = String(event?.accent_token || '').trim().toLowerCase();
  const kind = String(event?.kind || '').trim().toLowerCase();

  if (kind === 'player_birthday' || Boolean(event?.is_player) || Boolean(event?._isPlayerBirthday)) {
    return {
      category: 'player_birthday',
      Icon: Star,
      emoji: '⭐',
      colorClass: 'text-amber-300',
      badgeClass: 'bg-amber-400/25 text-amber-100 border border-amber-300/65',
      pillClass: 'bg-amber-500/20 text-amber-100 border border-amber-300/50',
      dotClass: 'bg-amber-300',
      cardClass: 'border-amber-300/50 bg-amber-500/15',
      tintClass: '',
      stripClass: '',
    };
  }

  if (kind === 'pin' || Boolean(event?._isPin)) {
    return {
      category: 'pin',
      Icon: Pin,
      emoji: '📌',
      colorClass: 'text-cyan-300',
      badgeClass: 'bg-cyan-500/20 text-cyan-100 border border-cyan-400/45',
      pillClass: 'bg-cyan-500/15 text-cyan-200 border border-cyan-400/35',
      dotClass: 'bg-cyan-400',
      cardClass: 'border-cyan-400/40 bg-cyan-500/10',
      tintClass: '',
      stripClass: '',
    };
  }

  if (kind === 'birthday' || Boolean(event?._isBirthday)) {
    return {
      category: 'birthday',
      Icon: Cake,
      emoji: '🎂',
      colorClass: 'text-pink-300',
      badgeClass: 'bg-pink-500/20 text-pink-200 border border-pink-400/45',
      pillClass: 'bg-pink-500/15 text-pink-200 border border-pink-400/35',
      dotClass: 'bg-pink-400',
      cardClass: 'border-pink-400/35 bg-pink-500/10',
      tintClass: '',
      stripClass: '',
    };
  }

  if (event?.is_masked_omen) {
    return {
      category: 'masked_omen',
      Icon: HelpCircle,
      emoji: '❔',
      colorClass: 'text-violet-300',
      badgeClass: 'bg-violet-500/20 text-violet-200 border border-violet-400/45',
      pillClass: 'bg-violet-500/15 text-violet-200 border border-violet-400/40',
      dotClass: 'bg-violet-400',
      cardClass: 'border-violet-400/40 bg-violet-950/35',
      tintClass: '',
      stripClass: '',
    };
  }

  if (kind === 'occult' || Boolean(event?.is_occult) || event?.layer === 'anomalous_incursions') {
    return {
      category: 'occult',
      Icon: FESTIVAL_ICON_MAP[iconKey] || Moon,
      emoji: event?.emoji || '🌙',
      colorClass: 'text-violet-300',
      badgeClass: 'bg-violet-500/20 text-violet-200 border border-violet-400/45',
      pillClass: 'bg-violet-500/15 text-violet-200 border border-violet-400/35',
      dotClass: 'bg-violet-400',
      cardClass: 'border-violet-400/35 bg-violet-500/10',
      tintClass: '',
      stripClass: '',
    };
  }

  if (
    Boolean(event?.is_nsfw_event || event?.requires_nsfw) ||
    accent === 'rose' ||
    String(event?.id || '').toLowerCase().includes('nsfw')
  ) {
    return {
      category: 'nsfw',
      Icon: FESTIVAL_ICON_MAP[iconKey] || Heart,
      emoji: event?.emoji || '🌹',
      colorClass: 'text-rose-300',
      badgeClass: 'bg-rose-500/20 text-rose-200 border border-rose-400/45',
      pillClass: 'bg-rose-500/15 text-rose-200 border border-rose-400/35',
      dotClass: 'bg-rose-400',
      cardClass: 'border-rose-400/35 bg-rose-500/10',
      tintClass: '',
      stripClass: '',
    };
  }

  if (kind === 'window') {
    const winPalette = WINDOW_ACCENT_STYLES[accent] || WINDOW_ACCENT_STYLES.emerald;
    return {
      category: 'window',
      Icon: FESTIVAL_ICON_MAP[iconKey] || Sparkles,
      emoji: event?.emoji || '✨',
      ...winPalette,
    };
  }

  return {
    category: 'landmark',
    Icon: FESTIVAL_ICON_MAP[iconKey] || PartyPopper,
    emoji: event?.emoji || '🎉',
    colorClass: 'text-amber-300',
    badgeClass: 'bg-amber-500/20 text-amber-200 border border-amber-400/45',
    pillClass: 'bg-amber-500/15 text-amber-200 border border-amber-400/35',
    dotClass: 'bg-amber-400',
    cardClass: 'border-amber-400/35 bg-amber-500/10',
    tintClass: '',
    stripClass: '',
  };
};

const normalizeUiLangCode = (lang) =>
  String(lang || 'en').trim().toLowerCase().split(/[-_]/)[0] || 'en';

export const resolveLocalizedFestivalTitle = (event, lang = 'en', t = null) => {
  if (!event || typeof event !== 'object') return '';
  if (event.is_masked_omen) {
    return tr(t, 'calendar.masked_omen_title', '??? — Uncharted Omen');
  }
  const code = normalizeUiLangCode(lang);
  return String(
    event.titles?.[code] ||
      event.festival_titles?.[code] ||
      event.titles?.en ||
      event.festival_titles?.en ||
      event.title ||
      event.festival_title ||
      event.id ||
      ''
  ).trim();
};

export const resolveLocalizedFestivalSummary = (event, lang = 'en', t = null) => {
  if (!event || typeof event !== 'object') return '';
  if (event.is_masked_omen) {
    return tr(
      t,
      'calendar.masked_omen_summary',
      'Whispers point to a hidden date veiled beyond mortal awareness.'
    );
  }
  const code = normalizeUiLangCode(lang);
  return String(
    event.short_summaries?.[code] ||
      event.festival_summaries?.[code] ||
      event.short_summaries?.en ||
      event.festival_summaries?.en ||
      event.short_summary ||
      event.festival_summary ||
      event.summary ||
      ''
  ).trim();
};

export const computeCalendarCellDisplay = (
  _dayObj,
  {
    festivals = [],
    windows = [],
    birthdays = [],
    playerBirthdays = [],
    pins = [],
    commitments = [],
    worldEvents = [],
    filter = 'all',
  } = {}
) => {
  const safeFilter = ['all', 'festivals', 'occult', 'birthdays', 'pins'].includes(filter)
    ? filter
    : 'all';
  const rawFests = Array.isArray(festivals) ? festivals.filter((x) => x && typeof x === 'object') : [];
  const rawWins = Array.isArray(windows) ? windows.filter((x) => x && typeof x === 'object') : [];
  const safeBirthdays = Array.isArray(birthdays)
    ? birthdays.filter((x) => x && typeof x === 'object')
    : [];
  const safePlayerBirthdays = Array.isArray(playerBirthdays)
    ? playerBirthdays.filter((x) => x && typeof x === 'object')
    : [];
  const safePins = Array.isArray(pins)
    ? pins.filter((x) => x && typeof x === 'object')
    : [];
  const safeCommitments = Array.isArray(commitments) ? commitments.filter(Boolean) : [];
  const safeWorldEvents = Array.isArray(worldEvents) ? worldEvents.filter(Boolean) : [];

  const nonWindowFestivals = [];
  const allWindows = [];
  const seenWinKeys = new Set();

  for (const w of rawWins) {
    const wk = String(w.id || w.title || '');
    if (wk && seenWinKeys.has(wk)) continue;
    if (wk) seenWinKeys.add(wk);
    allWindows.push(w);
  }
  for (const ev of rawFests) {
    if (ev.kind === 'window') {
      const wk = String(ev.id || ev.title || '');
      if (wk && seenWinKeys.has(wk)) continue;
      if (wk) seenWinKeys.add(wk);
      allWindows.push(ev);
    } else {
      nonWindowFestivals.push(ev);
    }
  }

  const occultItems = [];
  const landmarkItems = [];
  for (const ev of nonWindowFestivals) {
    const isOccultItem =
      ev.kind === 'occult' || Boolean(ev.is_occult) || Boolean(ev.is_masked_omen);
    if (isOccultItem) {
      occultItems.push(ev);
    } else {
      landmarkItems.push(ev);
    }
  }

  const toEventBadge = (ev, idx) => ({
    id: String(ev.id || `fest-${idx}`),
    kind: ev.kind === 'occult' || ev.is_occult || ev.is_masked_omen ? 'occult' : 'festival',
    event: ev,
    meta: getFestivalBadgeMeta(ev),
    count: 1,
  });

  const playerBirthdayBadge =
    safePlayerBirthdays.length > 0
      ? {
          id: 'player_birthdays',
          kind: 'player_birthday',
          event: null,
          playerBirthdays: safePlayerBirthdays,
          meta: getFestivalBadgeMeta({ kind: 'player_birthday' }),
          count: safePlayerBirthdays.length,
        }
      : null;

  const birthdayBadge =
    safeBirthdays.length > 0
      ? {
          id: 'birthdays',
          kind: 'birthday',
          event: null,
          birthdays: safeBirthdays,
          meta: getFestivalBadgeMeta({ kind: 'birthday' }),
          count: safeBirthdays.length,
        }
      : null;

  const pinBadge =
    safePins.length > 0
      ? {
          id: 'pins',
          kind: 'pin',
          event: null,
          pins: safePins,
          meta: getFestivalBadgeMeta({ kind: 'pin' }),
          count: safePins.length,
        }
      : null;

  let badgeItems = [];
  if (safeFilter === 'all') {
    // Preserve Landmark + Occult priority; elevate Player Birthday when present; group NPC Birthdays and Pins
    if (landmarkItems.length > 0) {
      badgeItems.push(toEventBadge(landmarkItems[0], 0));
    }
    if (occultItems.length > 0) {
      badgeItems.push(toEventBadge(occultItems[0], 1));
    }
    if (playerBirthdayBadge) {
      badgeItems.push(playerBirthdayBadge);
    }
    if (birthdayBadge) {
      badgeItems.push(birthdayBadge);
    }
    if (pinBadge) {
      badgeItems.push(pinBadge);
    }
    for (let i = 1; i < landmarkItems.length; i += 1) {
      badgeItems.push(toEventBadge(landmarkItems[i], i + 10));
    }
    for (let i = 1; i < occultItems.length; i += 1) {
      badgeItems.push(toEventBadge(occultItems[i], i + 30));
    }
  } else if (safeFilter === 'festivals') {
    badgeItems = [
      ...landmarkItems.map((ev, i) => toEventBadge(ev, i)),
      ...occultItems.map((ev, i) => toEventBadge(ev, i + 20)),
    ];
  } else if (safeFilter === 'occult') {
    badgeItems = occultItems.map((ev, i) => toEventBadge(ev, i));
  } else if (safeFilter === 'birthdays') {
    badgeItems = [
      ...(playerBirthdayBadge ? [playerBirthdayBadge] : []),
      ...(birthdayBadge ? [birthdayBadge] : []),
    ];
  } else if (safeFilter === 'pins') {
    badgeItems = pinBadge ? [pinBadge] : [];
  }

  const visibleBadges = badgeItems.slice(0, 2);
  const overflowCount = Math.max(0, badgeItems.length - 2);
  const showWindows =
    (safeFilter === 'all' || safeFilter === 'festivals') && allWindows.length > 0;
  const activeWindow = showWindows ? allWindows[0] : null;
  const windowMeta = activeWindow ? getFestivalBadgeMeta(activeWindow) : null;
  const matchesFilter =
    safeFilter === 'all' || visibleBadges.length > 0 || showWindows;

  return {
    visibleBadges,
    overflowCount,
    totalBadgeCount: badgeItems.length,
    hasWindowTint: Boolean(activeWindow),
    activeWindow,
    windowMeta,
    windows: allWindows,
    festivals: nonWindowFestivals,
    birthdays: safeBirthdays,
    playerBirthdays: safePlayerBirthdays,
    pins: safePins,
    commitmentsCount: safeCommitments.length,
    worldEventsCount: safeWorldEvents.length,
    showCommitmentDot: safeFilter === 'all' && safeCommitments.length > 0,
    showWorldEventDot: safeFilter === 'all' && safeWorldEvents.length > 0,
    matchesFilter,
  };
};

export const getFestivalScheduleFlags = (ev) => {
  if (!ev || typeof ev !== 'object' || ev.is_masked_omen) {
    return {
      hasExtendedHours: false,
      extendedUntilMinute: null,
      hasVisitorCampus: false,
      hasNoClasses: false,
    };
  }
  const ovr =
    ev.schedule_overrides && typeof ev.schedule_overrides === 'object'
      ? ev.schedule_overrides
      : {};
  let extendedUntilMinute = null;
  if (
    ovr.extended_hours_until_minute != null &&
    Number.isFinite(Number(ovr.extended_hours_until_minute))
  ) {
    extendedUntilMinute =
      ((Math.trunc(Number(ovr.extended_hours_until_minute)) % 1440) + 1440) % 1440;
  } else if (Number(ovr.commercial_close_minute) >= 1440) {
    extendedUntilMinute = Math.trunc(Number(ovr.commercial_close_minute)) % 1440;
  } else if (Number(ovr.curfew_minute) >= 1440) {
    extendedUntilMinute = Math.trunc(Number(ovr.curfew_minute)) % 1440;
  }
  return {
    hasExtendedHours: extendedUntilMinute !== null,
    extendedUntilMinute,
    hasVisitorCampus: Boolean(ovr.unlock_campus_weekend || ev.public_visitor_campus),
    hasNoClasses: Boolean(ovr.suspend_school_classes),
  };
};

export const resolveTodayCalendarHighlights = (
  source,
  { lang = 'en', t = null, fallbackSession = null, fallbackTodayFestivals = null } = {}
) => {
  const isStasis = Boolean(
    source?.is_temporal_stasis ||
      isSessionTemporalStasis(source) ||
      (fallbackSession && isSessionTemporalStasis(fallbackSession))
  );
  const rawFestivals = Array.isArray(source?.active_festivals)
    ? source.active_festivals
    : Array.isArray(source?.active_today)
      ? source.active_today
      : Array.isArray(source?.calendar?.active_festivals)
        ? source.calendar.active_festivals
        : Array.isArray(fallbackSession?.calendar?.active_festivals)
          ? fallbackSession.calendar.active_festivals
          : Array.isArray(fallbackTodayFestivals)
            ? fallbackTodayFestivals
            : [];
  const activeFestivals = !isStasis
    ? rawFestivals.filter(
        (ev) => ev && typeof ev === 'object' && ev.kind !== 'window' && !ev.is_masked_omen
      )
    : [];

  const rawBirthdays = Array.isArray(source?.active_birthdays)
    ? source.active_birthdays
    : Array.isArray(source?.calendar?.active_birthdays)
      ? source.calendar.active_birthdays
      : Array.isArray(fallbackSession?.calendar?.active_birthdays)
        ? fallbackSession.calendar.active_birthdays
        : [];
  const activeBirthdays = !isStasis
    ? rawBirthdays.filter((b) => b && typeof b === 'object' && (b.name || b.npc_key))
    : [];

  const hasActiveFestival =
    !isStasis &&
    Boolean(
      source?.has_active_landmark_festival ||
        source?.calendar?.has_active_landmark_festival ||
        fallbackSession?.calendar?.has_active_landmark_festival ||
        activeFestivals.length > 0
    );
  const hasActiveOccult = activeFestivals.some(
    (ev) => ev.is_occult || ev.kind === 'occult'
  );
  const festivalTitles = activeFestivals
    .map((ev) => resolveLocalizedFestivalTitle(ev, lang, t))
    .filter(Boolean);
  const festivalTitleJoined = festivalTitles.join(' & ');
  const birthdayNamesJoined = activeBirthdays
    .map((b) => b.name || b.npc_key)
    .filter(Boolean)
    .join(', ');
  const nextFestival = !isStasis
    ? source?.next_festival ||
      source?.calendar?.next_festival ||
      fallbackSession?.calendar?.next_festival ||
      null
    : null;

  return {
    isStasis,
    activeFestivals,
    activeBirthdays,
    hasActiveFestival,
    hasActiveOccult,
    hasHighlight: activeFestivals.length > 0 || activeBirthdays.length > 0,
    festivalTitles,
    festivalTitleJoined,
    birthdayNamesJoined,
    nextFestival,
  };
};

export const computeSeasonArrivalToastUpdate = (seenSet, prevMeta, session) => {
  const sid = session?.id ?? session?.session_id ?? null;
  const turnNum = Number(session?.turn_count ?? 0);
  const currDay = Number(session?.current_day ?? session?.day ?? 1);
  const prevSid = prevMeta?.sid ?? null;
  const sessionSwitched =
    prevSid !== null && sid !== null && String(prevSid) !== String(sid);
  if (
    prevMeta &&
    (String(prevSid ?? '') !== String(sid ?? '') ||
      turnNum < Number(prevMeta.turn ?? -1) ||
      currDay < Number(prevMeta.day ?? -1))
  ) {
    seenSet.clear();
  }
  const nextMeta = { sid, turn: turnNum, day: currDay };
  const inStasis = Boolean(session && isSessionTemporalStasis(session));
  if (!sid || inStasis) {
    return { nextMeta, clearToast: true, toast: undefined };
  }
  const rawToast = session?.calendar?.arrival_toast || session?.season_arrival_toast;
  if (!rawToast) {
    return { nextMeta, clearToast: sessionSwitched, toast: undefined };
  }

  const isObj = typeof rawToast === 'object';
  const seasonKey =
    (isObj ? rawToast.season : null) ||
    session?.calendar?.season ||
    'spring';
  const yearNum =
    (isObj ? rawToast.year : null) ||
    session?.calendar?.year ||
    1;
  const seasonDay =
    (isObj ? rawToast.season_day ?? rawToast.day_of_season : null) ||
    session?.calendar?.day_of_season ||
    1;

  const unfilteredActiveFests = Array.isArray(session?.calendar?.active_festivals)
    ? session.calendar.active_festivals
    : [];
  const activeFests = unfilteredActiveFests.filter(
    (ev) => ev && typeof ev === 'object' && ev.kind !== 'window' && !ev.is_masked_omen
  );
  const findActiveFest = (fid) =>
    activeFests.find((ev) => ev && String(ev.id || '') === String(fid || '')) || null;
  const isMaskedOrWindowActive = (fid) =>
    Boolean(
      fid &&
        unfilteredActiveFests.some(
          (ev) =>
            ev &&
            String(ev.id || '') === String(fid) &&
            (ev.kind === 'window' || ev.is_masked_omen)
        )
    );

  const rawFestId = isObj ? String(rawToast.festival_id || '').trim() : '';
  const toastPrimaryBlocked = Boolean(
    isObj &&
      (rawToast.is_masked_omen ||
        rawToast.festival_kind === 'window' ||
        isMaskedOrWindowActive(rawFestId))
  );
  const festivalId = toastPrimaryBlocked ? '' : rawFestId;
  const rawKind = isObj ? String(rawToast.kind || '').trim().toLowerCase() : '';
  const hasPlayerBdayFlag = Boolean(
    isObj &&
      (rawToast.has_player_birthday ||
        rawKind.includes('player_birthday') ||
        (Array.isArray(rawToast.player_birthdays) && rawToast.player_birthdays.length > 0))
  );
  const hasSharedBdayFlag = Boolean(
    isObj &&
      (rawToast.has_shared_birthday ||
        (Array.isArray(rawToast.shared_npc_birthdays) && rawToast.shared_npc_birthdays.length > 0))
  );
  const VALID_TOAST_KINDS = [
    'season',
    'festival',
    'season_and_festival',
    'player_birthday',
    'season_and_player_birthday',
    'festival_and_player_birthday',
    'season_festival_and_player_birthday',
  ];
  let kind = 'season';
  if (VALID_TOAST_KINDS.includes(rawKind)) {
    kind = rawKind;
  } else if (festivalId || (isObj && rawToast.festival_title && !toastPrimaryBlocked)) {
    kind = hasPlayerBdayFlag ? 'festival_and_player_birthday' : 'festival';
  } else if (hasPlayerBdayFlag) {
    kind = 'player_birthday';
  }

  const rawFestList =
    isObj && Array.isArray(rawToast.festivals)
      ? rawToast.festivals.filter(
          (ev) => ev && typeof ev === 'object' && ev.kind !== 'window' && !ev.is_masked_omen
        )
      : [];
  const enrichedFests = rawFestList.map((f) => {
    const match = findActiveFest(f.id);
    return {
      ...match,
      ...f,
      short_summary: f.short_summary || match?.short_summary || '',
      titles: f.titles || match?.titles || undefined,
      short_summaries: f.short_summaries || match?.short_summaries || undefined,
    };
  });

  const isFestivalToast = kind.includes('festival');
  const rawPrimaryActive = isFestivalToast
    ? (festivalId ? findActiveFest(festivalId) : null) ||
      enrichedFests[0] ||
      activeFests[0] ||
      null
    : null;
  const hasVisibleFestPayload = Boolean(
    rawPrimaryActive ||
      enrichedFests.length > 0 ||
      (!toastPrimaryBlocked && isObj && rawToast.festival_title)
  );
  if (kind === 'festival' && !hasVisibleFestPayload && !hasPlayerBdayFlag) {
    return { nextMeta, clearToast: sessionSwitched, toast: undefined };
  }
  if (kind === 'season_and_festival' && !hasVisibleFestPayload) {
    kind = hasPlayerBdayFlag ? 'season_and_player_birthday' : 'season';
  } else if (kind === 'festival_and_player_birthday' && !hasVisibleFestPayload) {
    kind = 'player_birthday';
  } else if (kind === 'season_festival_and_player_birthday' && !hasVisibleFestPayload) {
    kind = 'season_and_player_birthday';
  }

  const showFest = kind.includes('festival') && hasVisibleFestPayload;
  const safeFestTitleInput =
    showFest && !toastPrimaryBlocked && isObj ? rawToast.festival_title : '';
  const safeFestSummaryInput =
    showFest && !toastPrimaryBlocked && isObj ? rawToast.festival_summary : '';
  const festivalTitle = showFest
    ? String(safeFestTitleInput || rawPrimaryActive?.title || festivalId || '').trim()
    : '';
  const festivalSummary = showFest
    ? String(
        safeFestSummaryInput ||
          rawPrimaryActive?.short_summary ||
          enrichedFests[0]?.short_summary ||
          ''
      ).trim()
    : '';
  const festivalTitles = showFest
    ? (!toastPrimaryBlocked && isObj && rawToast.festival_titles) ||
      rawPrimaryActive?.titles ||
      enrichedFests[0]?.titles ||
      undefined
    : undefined;
  const festivalSummaries = showFest
    ? (!toastPrimaryBlocked && isObj && rawToast.festival_summaries) ||
      rawPrimaryActive?.short_summaries ||
      enrichedFests[0]?.short_summaries ||
      undefined
    : undefined;

  const toastPlayerBirthdays =
    hasPlayerBdayFlag && isObj && Array.isArray(rawToast.player_birthdays)
      ? rawToast.player_birthdays.filter((pb) => pb && typeof pb === 'object')
      : [];
  const toastSharedNpcBirthdays =
    hasSharedBdayFlag && isObj && Array.isArray(rawToast.shared_npc_birthdays)
      ? rawToast.shared_npc_birthdays.filter((nb) => nb && typeof nb === 'object')
      : [];

  const toastIdentity =
    (isObj && rawToast.id && !toastPrimaryBlocked ? rawToast.id : null) ||
    (showFest ? festivalId : '') ||
    `${yearNum}-${seasonKey}-${seasonDay}`;
  const toastKey = `${sid}:${turnNum}:${kind}:${yearNum}:${seasonKey}:${toastIdentity}`;
  if (seenSet.has(toastKey)) {
    return { nextMeta, clearToast: false, toast: undefined };
  }
  seenSet.add(toastKey);

  return {
    nextMeta,
    clearToast: false,
    toast: {
      id: toastKey,
      backendId: isObj && rawToast.id ? String(rawToast.id) : null,
      kind,
      season: seasonKey,
      year: yearNum,
      season_day: seasonDay,
      is_new_year: Boolean(isObj && rawToast.is_new_year),
      festival_id: showFest ? festivalId || null : null,
      festival_title: festivalTitle,
      festival_summary: festivalSummary,
      festival_titles: festivalTitles,
      festival_summaries: festivalSummaries,
      festival_emoji: showFest
        ? (!toastPrimaryBlocked && isObj && rawToast.festival_emoji) ||
          rawPrimaryActive?.emoji ||
          '🎉'
        : '🎉',
      festival_kind: showFest
        ? (!toastPrimaryBlocked && isObj && rawToast.festival_kind) ||
          rawPrimaryActive?.kind ||
          'landmark'
        : 'landmark',
      is_occult: showFest
        ? Boolean(
            (!toastPrimaryBlocked && isObj && rawToast.is_occult) ||
              rawPrimaryActive?.is_occult
          )
        : false,
      festivals: showFest ? enrichedFests : [],
      has_player_birthday: hasPlayerBdayFlag,
      player_birthdays: toastPlayerBirthdays,
      player_birthday_title: hasPlayerBdayFlag && isObj ? String(rawToast.player_birthday_title || '').trim() : '',
      has_shared_birthday: hasSharedBdayFlag,
      shared_npc_birthdays: toastSharedNpcBirthdays,
      shared_birthday_note: hasSharedBdayFlag && isObj ? String(rawToast.shared_birthday_note || '').trim() : '',
      combined_kinds:
        isObj && Array.isArray(rawToast.combined_kinds)
          ? rawToast.combined_kinds.map((k) => String(k))
          : [],
    },
  };
};

export const resolveTimeSkipCalendarAlerts = (
  session,
  currentDay = 1,
  targetDayOffset = 0,
  { character = null } = {}
) => {
  if (!session || isSessionTemporalStasis(session)) return [];
  const offsetInt = Math.max(0, Math.floor(Number(targetDayOffset) || 0));
  const todayPins = Array.isArray(session?.calendar?.today_pins)
    ? session.calendar.today_pins.filter((p) => p && typeof p === 'object' && p.text)
    : [];
  if (offsetInt <= 0 && todayPins.length === 0) return [];

  const baseDay = Math.max(
    1,
    Math.floor(Number(currentDay ?? session?.current_day ?? session?.calendar?.total_day ?? 1) || 1)
  );
  const targetDay = baseDay + offsetInt;
  const markers = Array.isArray(session?.calendar?.upcoming_7d_markers)
    ? session.calendar.upcoming_7d_markers
    : [];

  const alerts = [];
  const seenPlayerBdayDays = new Set();

  for (const pin of todayPins) {
    alerts.push({
      key: `pin-today-${pin.id || pin.text}`,
      type: 'pin',
      relation: offsetInt === 0 ? 'arrival' : 'crossed',
      dayOffset: 0,
      totalDay: baseDay,
      season: session?.calendar?.season,
      dayOfSeason: session?.calendar?.day_of_season,
      text: String(pin.text),
      recurring: Boolean(pin.recurring),
      pin,
      meta: getFestivalBadgeMeta({ kind: 'pin' }),
    });
  }

  if (offsetInt > 0) {
    for (const marker of markers) {
      if (!marker || typeof marker !== 'object') continue;
      const mDay =
        marker.total_day != null
          ? Number(marker.total_day)
          : baseDay + Number(marker.offset || 0);
      if (!Number.isFinite(mDay) || mDay <= baseDay || mDay > targetDay) continue;
      const dayOffset = mDay - baseDay;
      const relation = mDay === targetDay ? 'arrival' : 'crossed';

      const fests = Array.isArray(marker.festivals) ? marker.festivals : [];
      for (const ev of fests) {
        if (!ev || typeof ev !== 'object' || ev.is_masked_omen) continue;
        const isOccult = Boolean(ev.is_occult) || ev.kind === 'occult';
        alerts.push({
          key: `fest-${mDay}-${ev.id || ev.title}`,
          type: isOccult ? 'occult' : 'festival',
          relation,
          dayOffset,
          totalDay: mDay,
          season: marker.season,
          dayOfSeason: marker.day_of_season,
          title: ev.title || ev.id || '',
          event: { ...ev, kind: ev.kind || (isOccult ? 'occult' : 'landmark') },
          meta: getFestivalBadgeMeta(ev),
        });
      }

      const pbdays = Array.isArray(marker.player_birthdays) ? marker.player_birthdays : [];
      for (const pb of pbdays) {
        if (!pb || typeof pb !== 'object') continue;
        const pName = String(pb.name || 'Traveler').trim();
        seenPlayerBdayDays.add(`${mDay}:${pb.user_id || pName}`);
        alerts.push({
          key: `pbday-${mDay}-${pb.user_id || pName}`,
          type: 'player_birthday',
          relation,
          dayOffset,
          totalDay: mDay,
          season: marker.season,
          dayOfSeason: marker.day_of_season,
          name: pName,
          birthday: pb,
          meta: getFestivalBadgeMeta({ kind: 'player_birthday' }),
        });
      }

      const bdays = Array.isArray(marker.birthdays) ? marker.birthdays : [];
      for (const b of bdays) {
        if (!b || typeof b !== 'object') continue;
        const npcName = String(b.name || b.npc_key || '').trim();
        if (!npcName) continue;
        alerts.push({
          key: `bday-${mDay}-${b.npc_key || npcName}`,
          type: 'birthday',
          relation,
          dayOffset,
          totalDay: mDay,
          season: marker.season,
          dayOfSeason: marker.day_of_season,
          name: npcName,
          birthday: b,
          meta: getFestivalBadgeMeta({ kind: 'birthday' }),
        });
      }
    }

    if (character && session?.calendar?.season) {
      const charBday = extractClientCharacterBirthday(character);
      if (charBday) {
        const baseCal = resolveClientCalendarDate(session);
        const mapped = mapPlayerBirthdayToSeasonLength(
          charBday.birthday_season,
          charBday.birthday_day,
          charBday.birthday_origin_season_length,
          baseCal.season_length
        );
        for (let off = 1; off <= offsetInt; off += 1) {
          const checkCal = offsetCalendarDate(baseCal, off);
          if (checkCal.season === mapped.season && checkCal.day_of_season === mapped.day_of_season) {
            const mDay = baseDay + off;
            const cName = String(character.name || 'Traveler').trim();
            const dedupeKey = `${mDay}:${character.user_id || cName}`;
            if (![...seenPlayerBdayDays].some((k) => k.startsWith(`${mDay}:`))) {
              seenPlayerBdayDays.add(dedupeKey);
              alerts.push({
                key: `pbday-char-${mDay}-${cName}`,
                type: 'player_birthday',
                relation: off === offsetInt ? 'arrival' : 'crossed',
                dayOffset: off,
                totalDay: mDay,
                season: checkCal.season,
                dayOfSeason: checkCal.day_of_season,
                name: cName,
                birthday: { ...mapped, name: cName, is_player: true },
                meta: getFestivalBadgeMeta({ kind: 'player_birthday' }),
              });
            }
          }
        }
      }
    }

    const upcomingPins = Array.isArray(session?.calendar?.upcoming_7d_pins)
      ? session.calendar.upcoming_7d_pins
      : [];
    for (const pin of upcomingPins) {
      if (!pin || typeof pin !== 'object' || !pin.text) continue;
      const pDay =
        pin.total_day != null
          ? Number(pin.total_day)
          : pin.day_offset != null
            ? baseDay + Number(pin.day_offset)
            : pin.offset != null
              ? baseDay + Number(pin.offset)
              : null;
      if (!Number.isFinite(pDay) || pDay <= baseDay || pDay > targetDay) continue;
      const dayOffset = pDay - baseDay;
      alerts.push({
        key: `pin-${pDay}-${pin.id || pin.text}`,
        type: 'pin',
        relation: pDay === targetDay ? 'arrival' : 'crossed',
        dayOffset,
        totalDay: pDay,
        season: pin.season,
        dayOfSeason: pin.day_of_season,
        text: String(pin.text),
        recurring: Boolean(pin.recurring),
        pin,
        meta: getFestivalBadgeMeta({ kind: 'pin' }),
      });
    }
  }

  return alerts.sort((a, b) => a.dayOffset - b.dayOffset);
};

export const normalizeSeasonalIntensity = (value) => {
  const clean = String(value || 'balanced').trim().toLowerCase();
  return VALID_SEASONAL_INTENSITIES.includes(clean) ? clean : 'balanced';
};

export const formatSeasonalIntensityLabel = (intensity, t = null) => {
  const norm = normalizeSeasonalIntensity(intensity);
  const defaults = {
    cozy: 'Cozy',
    balanced: 'Balanced',
    harsh: 'Harsh',
  };
  return tr(t, `settings.seasonal_intensity_${norm}_label`, defaults[norm] || 'Balanced');
};

export const COMFORT_BADGE_META = Object.freeze({
  sheltered: Object.freeze({
    key: 'sheltered',
    Icon: Home,
    labelKey: 'weather.comfort_sheltered',
    defaultLabel: 'Sheltered',
    colorClass: 'text-emerald-300',
    badgeClass: 'bg-emerald-500/15 text-emerald-200 border border-emerald-400/35',
    dotClass: 'bg-emerald-400',
    isExposureWarning: false,
  }),
  cozy: Object.freeze({
    key: 'cozy',
    Icon: Coffee,
    labelKey: 'weather.comfort_cozy',
    defaultLabel: 'Cozy',
    colorClass: 'text-amber-300',
    badgeClass: 'bg-amber-500/15 text-amber-200 border border-amber-400/35',
    dotClass: 'bg-amber-400',
    isExposureWarning: false,
  }),
  crisp: Object.freeze({
    key: 'crisp',
    Icon: Wind,
    labelKey: 'weather.comfort_crisp',
    defaultLabel: 'Crisp',
    colorClass: 'text-teal-300',
    badgeClass: 'bg-teal-500/15 text-teal-200 border border-teal-400/35',
    dotClass: 'bg-teal-400',
    isExposureWarning: false,
  }),
  mild: Object.freeze({
    key: 'mild',
    Icon: Sun,
    labelKey: 'weather.comfort_mild',
    defaultLabel: 'Mild',
    colorClass: 'text-slate-300',
    badgeClass: 'bg-slate-500/15 text-slate-200 border border-slate-400/35',
    dotClass: 'bg-slate-400',
    isExposureWarning: false,
  }),
  soaked: Object.freeze({
    key: 'soaked',
    Icon: Droplets,
    labelKey: 'weather.comfort_soaked',
    defaultLabel: 'Soaked',
    colorClass: 'text-sky-300',
    badgeClass: 'bg-sky-500/20 text-sky-200 border border-sky-400/45',
    dotClass: 'bg-sky-400',
    isExposureWarning: true,
  }),
  chilled: Object.freeze({
    key: 'chilled',
    Icon: Snowflake,
    labelKey: 'weather.comfort_chilled',
    defaultLabel: 'Chilled',
    colorClass: 'text-cyan-300',
    badgeClass: 'bg-cyan-500/20 text-cyan-200 border border-cyan-400/45',
    dotClass: 'bg-cyan-400',
    isExposureWarning: true,
  }),
  overheated: Object.freeze({
    key: 'overheated',
    Icon: Flame,
    labelKey: 'weather.comfort_overheated',
    defaultLabel: 'Overheated',
    colorClass: 'text-orange-300',
    badgeClass: 'bg-orange-500/20 text-orange-200 border border-orange-400/45',
    dotClass: 'bg-orange-400',
    isExposureWarning: true,
  }),
  exposed: Object.freeze({
    key: 'exposed',
    Icon: AlertTriangle,
    labelKey: 'weather.comfort_exposed',
    defaultLabel: 'Exposed',
    colorClass: 'text-rose-300',
    badgeClass: 'bg-amber-500/20 text-rose-200 border border-rose-400/45',
    dotClass: 'bg-amber-400',
    isExposureWarning: true,
  }),
});

export const getComfortBadgeMeta = (comfortState, t = null) => {
  const key = String(comfortState || 'mild').trim().toLowerCase();
  const base = COMFORT_BADGE_META[key] || COMFORT_BADGE_META.mild;
  return {
    ...base,
    label: tr(t, base.labelKey, base.defaultLabel),
  };
};

const CONDITION_ICON_MAP = Object.freeze({
  sun: Sun,
  cloud_sun: CloudSun,
  cloud: Cloud,
  wind: Wind,
  cloud_fog: CloudFog,
  cloud_drizzle: CloudDrizzle,
  cloud_rain: CloudRain,
  cloud_lightning: CloudLightning,
  thermometer_sun: Flame,
  cloud_snow: CloudSnow,
  snowflake: Snowflake,
  moon: Moon,
  flame: Flame,
  zap: Zap,
  waves: Waves,
  radiation: Radiation,
  droplets: Droplets,
  eye_off: EyeOff,
  home: Home,
  sparkles: Sparkles,
  alert_triangle: AlertTriangle,
  store: Store,
  skull: Skull,
  shield: Shield,
  umbrella: Umbrella,
  coffee: Coffee,
  thermometer: Thermometer,
});

const CONDITION_TONE_STYLES = Object.freeze({
  sky: {
    colorClass: 'text-sky-300',
    pillClass: 'bg-sky-500/15 text-sky-200 border border-sky-400/35',
  },
  amber: {
    colorClass: 'text-amber-300',
    pillClass: 'bg-amber-500/15 text-amber-200 border border-amber-400/35',
  },
  orange: {
    colorClass: 'text-orange-300',
    pillClass: 'bg-orange-500/15 text-orange-200 border border-orange-400/35',
  },
  rose: {
    colorClass: 'text-rose-300',
    pillClass: 'bg-rose-500/15 text-rose-200 border border-rose-400/35',
  },
  violet: {
    colorClass: 'text-violet-300',
    pillClass: 'bg-violet-500/15 text-violet-200 border border-violet-400/35',
  },
  indigo: {
    colorClass: 'text-indigo-300',
    pillClass: 'bg-indigo-500/15 text-indigo-200 border border-indigo-400/35',
  },
  emerald: {
    colorClass: 'text-emerald-300',
    pillClass: 'bg-emerald-500/15 text-emerald-200 border border-emerald-400/35',
  },
  cyan: {
    colorClass: 'text-cyan-300',
    pillClass: 'bg-cyan-500/15 text-cyan-200 border border-cyan-400/35',
  },
  teal: {
    colorClass: 'text-teal-300',
    pillClass: 'bg-teal-500/15 text-teal-200 border border-teal-400/35',
  },
  lime: {
    colorClass: 'text-lime-300',
    pillClass: 'bg-lime-500/15 text-lime-200 border border-lime-400/35',
  },
  slate: {
    colorClass: 'text-slate-300',
    pillClass: 'bg-slate-500/15 text-slate-200 border border-slate-400/35',
  },
});

const CONDITION_CATEGORY_DEFAULTS = Object.freeze({
  elemental: { icon: Zap, tone: 'sky', key: 'weather.active_conditions_cat_elemental', def: 'Elemental Shift' },
  combat: { icon: Zap, tone: 'sky', key: 'weather.active_conditions_cat_combat', def: 'Combat Weather' },
  hazard: { icon: AlertTriangle, tone: 'amber', key: 'weather.active_conditions_cat_hazard', def: 'Weather Hazard' },
  stealth: { icon: EyeOff, tone: 'indigo', key: 'weather.active_conditions_cat_stealth', def: 'Stealth Masking' },
  comfort: { icon: Coffee, tone: 'emerald', key: 'weather.active_conditions_cat_comfort', def: 'Thermal Comfort' },
  shelter: { icon: Home, tone: 'emerald', key: 'weather.active_conditions_cat_shelter', def: 'Indoor Shelter' },
  festival: { icon: Sparkles, tone: 'amber', key: 'weather.active_conditions_cat_festival', def: 'Festival Tide' },
  festival_shop: { icon: Store, tone: 'amber', key: 'weather.active_conditions_cat_festival_shop', def: 'Festival Stalls' },
  folklore: { icon: Moon, tone: 'violet', key: 'weather.active_conditions_cat_folklore', def: 'Folklore Surge' },
  apex: { icon: Skull, tone: 'rose', key: 'weather.active_conditions_cat_apex', def: 'Apex Contract' },
});

export const getConditionChipMeta = (chip, t = null) => {
  const safeChip = chip && typeof chip === 'object' ? chip : {};
  const category = String(safeChip.category || 'elemental').trim().toLowerCase();
  const catDef = CONDITION_CATEGORY_DEFAULTS[category] || CONDITION_CATEGORY_DEFAULTS.elemental;
  const iconKey = String(safeChip.icon_key || '').trim().toLowerCase();
  const toneKey = String(safeChip.tone || catDef.tone).trim().toLowerCase();
  const toneStyle = CONDITION_TONE_STYLES[toneKey] || CONDITION_TONE_STYLES[catDef.tone] || CONDITION_TONE_STYLES.slate;
  const Icon = CONDITION_ICON_MAP[iconKey] || catDef.icon || Sparkles;
  const label = String(safeChip.label || '').trim() || tr(t, catDef.key, catDef.def);
  const detail = String(safeChip.detail || safeChip.description || '').trim();
  const id = String(safeChip.id || category || label).trim();

  return {
    id,
    category,
    Icon,
    tone: toneKey,
    colorClass: toneStyle.colorClass,
    pillClass: toneStyle.pillClass,
    label,
    detail,
  };
};

export const resolveActiveConditionsState = (session) => {
  const raw = session?.weather?.active_conditions || session?.active_conditions || null;
  const intensity = normalizeSeasonalIntensity(
    raw?.intensity ?? session?.seasonal_mechanics_intensity ?? session?.weather_comfort?.intensity
  );
  const isIndoor = Boolean(
    raw?.is_indoor ?? session?.weather?.is_indoor ?? session?.weather?.active?.is_indoor
  );
  const isTemporalStasis = Boolean(
    raw?.is_temporal_stasis ?? isSessionTemporalStasis(session)
  );
  let suppressedReason = String(raw?.suppressed_reason || '').trim().toLowerCase();
  if (!suppressedReason) {
    if (isTemporalStasis) suppressedReason = 'stasis';
    else if (isIndoor) suppressedReason = 'indoor';
    else if (intensity === 'cozy') suppressedReason = 'cozy';
  }
  const chips = Array.isArray(raw?.chips)
    ? raw.chips.filter((c) => c && typeof c === 'object')
    : [];
  const llmAtmosphereCues = Array.isArray(raw?.llm_atmosphere_cues)
    ? raw.llm_atmosphere_cues.filter(Boolean)
    : [];

  return {
    hasData: Boolean(raw && typeof raw === 'object'),
    intensity,
    chips,
    isIndoor,
    isTemporalStasis,
    suppressedReason,
    llmAtmosphereCues,
  };
};

export const resolveWeatherComfortState = (session, character = null) => {
  const raw =
    session?.weather_comfort ||
    character?.weather_comfort ||
    session?.weather?.weather_comfort ||
    null;
  if (!raw || typeof raw !== 'object') {
    return null;
  }

  const rawState = String(raw.comfort_state || raw.state || 'mild').trim().toLowerCase();
  const comfortState = COMFORT_BADGE_META[rawState] ? rawState : 'mild';
  const exposureWarning =
    raw.exposure_warning != null
      ? Boolean(raw.exposure_warning)
      : ['soaked', 'chilled', 'overheated', 'exposed'].includes(comfortState);
  const festivalAttireActive =
    raw.festival_attire_active != null
      ? Boolean(raw.festival_attire_active)
      : Number(raw.festival_impression_bonus || raw.festival_cha_bonus || 0) > 0;
  const umbrellaSharedWith = String(
    raw.umbrella_shared_with ||
      (raw.duo_umbrella?.shared
        ? raw.duo_umbrella.sheltered_npc_name || raw.duo_umbrella.sheltered_npc_key || ''
        : '')
  ).trim();
  const protectionSources = Array.isArray(raw.protection_sources)
    ? raw.protection_sources.filter(Boolean).map((s) => String(s))
    : Array.isArray(raw.readiness?.active_sources)
      ? raw.readiness.active_sources.filter(Boolean).map((s) => String(s))
      : [];
  const hasWeatherProtection =
    raw.has_weather_protection != null
      ? Boolean(raw.has_weather_protection)
      : comfortState === 'sheltered' ||
        comfortState === 'cozy' ||
        comfortState === 'crisp' ||
        protectionSources.length > 0;
  const cozyRecoveryBonus = Number(raw.cozy_indoor_recovery_bonus || 0);
  const proseSummary = String(
    raw.prose_summary ||
      (Array.isArray(raw.prose_cues) ? raw.prose_cues.filter(Boolean).join(' ') : '')
  ).trim();

  return {
    ...raw,
    comfort_state: comfortState,
    exposure_warning: exposureWarning,
    festival_attire_active: festivalAttireActive,
    umbrella_shared_with: umbrellaSharedWith,
    protection_sources: protectionSources,
    has_weather_protection: hasWeatherProtection,
    cozy_indoor_recovery_bonus: Number.isFinite(cozyRecoveryBonus) ? cozyRecoveryBonus : 0,
    prose_summary: proseSummary,
    intensity: normalizeSeasonalIntensity(raw.intensity ?? session?.seasonal_mechanics_intensity),
    is_wet: Boolean(raw.is_wet || raw.should_be_wet || raw.is_wet_db),
    hp_drain: 0,
  };
};

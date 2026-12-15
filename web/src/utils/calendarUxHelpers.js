import {
  AlertTriangle,
  Cake,
  Clock,
  Cloud,
  CloudDrizzle,
  CloudFog,
  CloudLightning,
  CloudRain,
  CloudSnow,
  Flame,
  GraduationCap,
  Moon,
  Pin,
  Radiation,
  ShieldAlert,
  Snowflake,
  Sparkles,
  Store,
  Sunrise,
  Sun,
  Wind,
  Zap,
} from 'lucide-react';
import { formatClockTime, normalizeMinute } from './timeFormat';

const FRONT_ICON_MAP = Object.freeze({
  cloud: Cloud,
  cloud_drizzle: CloudDrizzle,
  cloud_fog: CloudFog,
  cloud_lightning: CloudLightning,
  cloud_rain: CloudRain,
  cloud_snow: CloudSnow,
  flame: Flame,
  radiation: Radiation,
  snowflake: Snowflake,
  sun: Sun,
  wind: Wind,
  zap: Zap,
});

const FRONT_TONE_STYLES = Object.freeze({
  sky: {
    colorClass: 'text-sky-300',
    pillClass: 'bg-sky-500/15 text-sky-200 border border-sky-400/35',
    badgeClass: 'bg-sky-500/20 text-sky-100 border border-sky-400/40',
    bannerClass: 'border-sky-400/40 bg-sky-950/35',
  },
  blue: {
    colorClass: 'text-blue-300',
    pillClass: 'bg-blue-500/15 text-blue-200 border border-blue-400/35',
    badgeClass: 'bg-blue-500/20 text-blue-100 border border-blue-400/40',
    bannerClass: 'border-blue-400/40 bg-blue-950/35',
  },
  cyan: {
    colorClass: 'text-cyan-300',
    pillClass: 'bg-cyan-500/15 text-cyan-200 border border-cyan-400/35',
    badgeClass: 'bg-cyan-500/20 text-cyan-100 border border-cyan-400/40',
    bannerClass: 'border-cyan-400/40 bg-cyan-950/35',
  },
  indigo: {
    colorClass: 'text-indigo-300',
    pillClass: 'bg-indigo-500/15 text-indigo-200 border border-indigo-400/35',
    badgeClass: 'bg-indigo-500/20 text-indigo-100 border border-indigo-400/40',
    bannerClass: 'border-indigo-400/40 bg-indigo-950/35',
  },
  amber: {
    colorClass: 'text-amber-300',
    pillClass: 'bg-amber-500/15 text-amber-200 border border-amber-400/35',
    badgeClass: 'bg-amber-500/20 text-amber-100 border border-amber-400/40',
    bannerClass: 'border-amber-400/40 bg-amber-950/35',
  },
  orange: {
    colorClass: 'text-orange-300',
    pillClass: 'bg-orange-500/15 text-orange-200 border border-orange-400/35',
    badgeClass: 'bg-orange-500/20 text-orange-100 border border-orange-400/40',
    bannerClass: 'border-orange-400/40 bg-orange-950/35',
  },
  rose: {
    colorClass: 'text-rose-300',
    pillClass: 'bg-rose-500/15 text-rose-200 border border-rose-400/35',
    badgeClass: 'bg-rose-500/20 text-rose-100 border border-rose-400/40',
    bannerClass: 'border-rose-400/40 bg-rose-950/35',
  },
  violet: {
    colorClass: 'text-violet-300',
    pillClass: 'bg-violet-500/15 text-violet-200 border border-violet-400/35',
    badgeClass: 'bg-violet-500/20 text-violet-100 border border-violet-400/40',
    bannerClass: 'border-violet-400/40 bg-violet-950/35',
  },
  emerald: {
    colorClass: 'text-emerald-300',
    pillClass: 'bg-emerald-500/15 text-emerald-200 border border-emerald-400/35',
    badgeClass: 'bg-emerald-500/20 text-emerald-100 border border-emerald-400/40',
    bannerClass: 'border-emerald-400/40 bg-emerald-950/35',
  },
  lime: {
    colorClass: 'text-lime-300',
    pillClass: 'bg-lime-500/15 text-lime-200 border border-lime-400/35',
    badgeClass: 'bg-lime-500/20 text-lime-100 border border-lime-400/40',
    bannerClass: 'border-lime-400/40 bg-lime-950/35',
  },
});

const SEASONS_LIST = ['spring', 'summer', 'autumn', 'winter'];
const VALID_SLENS = [14, 21, 28];
const PERIOD_STARTS = Object.freeze([
  { period: 'morning', minute: 360 },
  { period: 'afternoon', minute: 720 },
  { period: 'evening', minute: 1020 },
  { period: 'night', minute: 1200 },
]);
const SEVERE_WEATHER_ARCHETYPES = new Set([
  'blizzard',
  'thunderstorm',
  'heavy_rain',
  'heavy_snow',
  'acid_rain',
  'rad_storm',
  'ion_storm',
  'ash_storm',
]);
const CALM_WEATHER_ARCHETYPES = new Set([
  'clear',
  'partly_cloudy',
  'overcast',
  'breeze',
  'fog',
]);

const tr = (t, key, def, opts) =>
  typeof t === 'function' ? t(key, opts ? { ...opts, defaultValue: def } : def) : def;

const normLen = (val) => {
  const num = Number(val);
  return VALID_SLENS.includes(num) ? num : 21;
};

const normSeason = (val) => {
  const s = String(val || '').trim().toLowerCase();
  return SEASONS_LIST.includes(s) ? s : '';
};

const normLang = (lang) =>
  String(lang || 'en').trim().toLowerCase().split(/[-_]/)[0] || 'en';

export const resolveWeatherFrontMeta = (front, _t = null) => {
  if (!front || typeof front !== 'object') return null;
  const name = String(front.name || front.short_name || front.id || '').trim();
  if (!name) return null;
  const severity = String(front.severity || 'moderate').trim().toLowerCase();
  const category = String(front.category || 'rain').trim().toLowerCase();
  const rawTone = String(front.accent_token || '').trim().toLowerCase();
  const fallbackTone =
    severity === 'severe'
      ? 'rose'
      : category === 'heat'
        ? 'orange'
        : category === 'cold' || category === 'snow'
          ? 'cyan'
          : category === 'acid' || category === 'toxic'
            ? 'lime'
            : category === 'storm' || category === 'electric'
              ? 'indigo'
              : 'sky';
  const toneKey = FRONT_TONE_STYLES[rawTone] ? rawTone : fallbackTone;
  const style = FRONT_TONE_STYLES[toneKey] || FRONT_TONE_STYLES.sky;
  const iconKey = String(front.icon_key || '').trim().toLowerCase();
  const fallbackIcon =
    category === 'heat'
      ? Flame
      : category === 'cold' || category === 'snow'
        ? CloudSnow
        : category === 'storm' || category === 'electric'
          ? CloudLightning
          : category === 'wind'
            ? Wind
            : CloudRain;
  const Icon = FRONT_ICON_MAP[iconKey] || fallbackIcon;
  const durationDays = Math.max(1, Math.floor(Number(front.duration_days) || 2));
  const dayIndex = Math.max(1, Math.floor(Number(front.day_index) || 1));
  const daysRemaining =
    front.days_remaining != null
      ? Math.max(0, Math.floor(Number(front.days_remaining) || 0))
      : Math.max(0, durationDays - dayIndex);
  const daysUntil =
    front.days_until != null ? Math.max(0, Math.floor(Number(front.days_until) || 0)) : null;

  return {
    id: String(front.id || ''),
    name,
    shortName: String(front.short_name || name).trim(),
    severity,
    category,
    iconKey: iconKey || 'cloud_rain',
    Icon,
    accentToken: toneKey,
    colorClass: style.colorClass,
    pillClass: style.pillClass,
    badgeClass: style.badgeClass,
    bannerClass: style.bannerClass,
    dayIndex,
    durationDays,
    daysRemaining,
    daysUntil,
    startDay: front.start_day != null ? Number(front.start_day) : null,
    endDay: front.end_day != null ? Number(front.end_day) : null,
    advisoryText: String(front.advisory_text || '').trim(),
  };
};

export const formatWeatherFrontStatus = (front, t = null) => {
  const meta = resolveWeatherFrontMeta(front, t);
  if (!meta) return '';
  if (meta.daysUntil !== null && meta.daysUntil > 0) {
    if (meta.advisoryText) return meta.advisoryText;
    if (meta.daysUntil === 1) {
      return tr(t, 'weather.front_arrives_tomorrow', 'Arrives tomorrow');
    }
    return tr(t, 'weather.front_arrives_in_days', `Arrives in ${meta.daysUntil} days`, {
      count: meta.daysUntil,
    });
  }
  return tr(
    t,
    'weather.front_day_of_total',
    `Day ${meta.dayIndex} of ${meta.durationDays}`,
    {
      day: meta.dayIndex,
      total: meta.durationDays,
    }
  );
};

export const extractClientCharacterBirthday = (character) => {
  if (!character || typeof character !== 'object') return null;
  const app =
    character.appearance && typeof character.appearance === 'object'
      ? character.appearance
      : null;
  const nested =
    character.birthday && typeof character.birthday === 'object' ? character.birthday : null;
  const rawSeason =
    nested?.birthday_season ?? character.birthday_season ?? app?.birthday_season ?? '';
  const rawDay = nested?.birthday_day ?? character.birthday_day ?? app?.birthday_day ?? null;
  const rawOrigin =
    nested?.birthday_origin_season_length ??
    character.birthday_origin_season_length ??
    app?.birthday_origin_season_length ??
    21;
  const season = normSeason(rawSeason);
  const originLen = normLen(rawOrigin);
  const dayNum = Math.floor(Number(rawDay));
  if (!season || !Number.isFinite(dayNum) || dayNum < 1) return null;
  return {
    birthday_season: season,
    birthday_day: Math.max(1, Math.min(originLen, dayNum)),
    birthday_origin_season_length: originLen,
  };
};

export const mapPlayerBirthdayToSeasonLength = (
  birthdaySeason,
  birthdayDay,
  originSeasonLength,
  targetSeasonLength
) => {
  const season = normSeason(birthdaySeason) || 'spring';
  const origLen = normLen(originSeasonLength);
  const tgtLen = normLen(targetSeasonLength);
  const origDay = Math.max(1, Math.min(origLen, Math.floor(Number(birthdayDay) || 1)));
  let mappedDay = origDay;
  if (origLen !== tgtLen && origLen > 1) {
    const ratio = (origDay - 1) / (origLen - 1);
    mappedDay = Math.max(1, Math.min(tgtLen, 1 + Math.round(ratio * (tgtLen - 1))));
  } else {
    mappedDay = Math.min(tgtLen, origDay);
  }
  return {
    season,
    day_of_season: mappedDay,
    season_length: tgtLen,
    origin_day: origDay,
    origin_season_length: origLen,
    is_mapped: origLen !== tgtLen,
  };
};

export const formatPlayerBirthdayDisplay = (
  birthdayOrChar,
  targetSeasonLength = null,
  t = null
) => {
  if (!birthdayOrChar || typeof birthdayOrChar !== 'object') return null;
  let season = '';
  let originDay = null;
  let originLen = 21;
  if (birthdayOrChar.season && birthdayOrChar.day_of_season != null && birthdayOrChar.origin_day != null) {
    season = normSeason(birthdayOrChar.season);
    originDay = Math.floor(Number(birthdayOrChar.origin_day));
    originLen = normLen(birthdayOrChar.origin_season_length ?? 21);
  } else if (birthdayOrChar.birthday_season && birthdayOrChar.birthday_day != null) {
    season = normSeason(birthdayOrChar.birthday_season);
    originDay = Math.floor(Number(birthdayOrChar.birthday_day));
    originLen = normLen(birthdayOrChar.birthday_origin_season_length ?? 21);
  } else {
    const extracted = extractClientCharacterBirthday(birthdayOrChar);
    if (!extracted) return null;
    season = extracted.birthday_season;
    originDay = extracted.birthday_day;
    originLen = extracted.birthday_origin_season_length;
  }
  if (!season || !Number.isFinite(originDay) || originDay < 1) return null;
  const effTargetLen = normLen(targetSeasonLength ?? birthdayOrChar.season_length ?? originLen);
  const mapped = mapPlayerBirthdayToSeasonLength(season, originDay, originLen, effTargetLen);
  const seasonLabel = tr(
    t,
    `calendar.season_${mapped.season}`,
    mapped.season.charAt(0).toUpperCase() + mapped.season.slice(1)
  );
  const label = `${seasonLabel} ${mapped.day_of_season}`;
  const originLabel = `${seasonLabel} ${mapped.origin_day}`;
  return {
    season: mapped.season,
    day: mapped.day_of_season,
    originDay: mapped.origin_day,
    originSeasonLength: mapped.origin_season_length,
    targetSeasonLength: mapped.season_length,
    isMapped: mapped.is_mapped,
    label,
    originLabel,
  };
};

export const hasPlayerBirthdayClaimedThisYear = (session, userId = null) => {
  if (!session || typeof session !== 'object') return false;
  if (session.calendar?.player_birthday_claimed_this_year === true) return true;
  if (session.player_birthday_claimed_this_year === true) return true;
  const awarded =
    session.calendar_state?.player_birthday_awarded ||
    session.player_birthday_awarded ||
    null;
  if (!awarded || typeof awarded !== 'object') return false;
  const year = Math.max(1, Math.floor(Number(session.calendar?.year ?? 1) || 1));
  const uid = Number(userId ?? session.user_id ?? session.host_user_id ?? 0);
  if (!uid) return false;
  return ['dm', 'treat', 'gift'].some((ch) => Boolean(awarded[`${year}:${uid}:${ch}`]));
};

export const formatFestivalMemoryStamp = (memory, lang = 'en', t = null) => {
  if (!memory || typeof memory !== 'object') return null;
  const code = normLang(lang);
  const title = String(
    memory.titles?.[code] ||
      memory.titles?.en ||
      memory.festival_title ||
      memory.festival_id ||
      ''
  ).trim();
  const companions = Array.isArray(memory.companions) ? memory.companions : [];
  const companionNames = companions
    .map((c) => (typeof c === 'string' ? c.trim() : String(c?.name || c?.npc_key || '').trim()))
    .filter(Boolean);
  const bounties = Array.isArray(memory.completed_bounties)
    ? memory.completed_bounties.map((b) => String(b || '').trim()).filter(Boolean)
    : [];
  const isSolo = Boolean(memory.solo) || companionNames.length === 0;
  const companionsLine = isSolo
    ? tr(t, 'calendar.memory_solo', 'Experienced solo')
    : tr(t, 'calendar.memory_celebrated_with', `Celebrated with ${companionNames.join(', ')}`, {
        names: companionNames.join(', '),
      });
  const bountiesLine =
    bounties.length > 0
      ? tr(t, 'calendar.memory_bounty_won', `Bounty completed: ${bounties.join(', ')}`, {
          bounties: bounties.join(', '),
        })
      : '';
  return {
    year: Math.max(1, Math.floor(Number(memory.year) || 1)),
    festivalId: String(memory.festival_id || ''),
    title,
    companionNames,
    companionsLine,
    bounties,
    bountiesLine,
    solo: isSolo,
    emoji: String(memory.emoji || (memory.is_occult ? '🌙' : '🎉')),
    isOccult: Boolean(memory.is_occult),
  };
};

export const clampPinDayForSeasonLength = (dayOfSeason, seasonLength = 21) => {
  const slen = normLen(seasonLength);
  const d = Math.floor(Number(dayOfSeason) || 1);
  return Math.max(1, Math.min(slen, d));
};

export const pinMatchesCalendarDate = (pin, dateObj = null) => {
  if (!pin || typeof pin !== 'object' || !dateObj || typeof dateObj !== 'object') return false;
  const pinSeason = normSeason(pin.season);
  const targetSeason = normSeason(dateObj.season);
  if (!pinSeason || pinSeason !== targetSeason) return false;
  const targetYear = Math.max(1, Math.floor(Number(dateObj.year) || 1));
  const pinYear = Math.max(1, Math.floor(Number(pin.year) || 1));
  const isRecurring = Boolean(pin.recurring);
  if (isRecurring ? targetYear < pinYear : targetYear !== pinYear) {
    return false;
  }
  const slen = normLen(dateObj.season_length ?? pin.origin_season_length ?? 21);
  const clampedPinDay = clampPinDayForSeasonLength(pin.day_of_season, slen);
  const targetDay = clampPinDayForSeasonLength(dateObj.day_of_season, slen);
  return clampedPinDay === targetDay;
};

export const resolvePinsForDate = (pins, dateObj) => {
  if (!Array.isArray(pins) || !dateObj) return [];
  return pins.filter((p) => pinMatchesCalendarDate(p, dateObj));
};

export const buildPinsIndexForYear = (userPins, year, seasonLength = 21) => {
  const bySeasonDay = {};
  if (!Array.isArray(userPins) || userPins.length === 0) return bySeasonDay;
  const targetYear = Math.max(1, Math.floor(Number(year) || 1));
  const slen = normLen(seasonLength);
  for (const pin of userPins) {
    if (!pin || typeof pin !== 'object') continue;
    const pinSeason = normSeason(pin.season);
    if (!pinSeason) continue;
    const pinYear = Math.max(1, Math.floor(Number(pin.year) || 1));
    if (pin.recurring ? targetYear < pinYear : targetYear !== pinYear) continue;
    const clampedDay = clampPinDayForSeasonLength(pin.day_of_season, slen);
    const key = `${pinSeason}:${clampedDay}`;
    if (!bySeasonDay[key]) bySeasonDay[key] = [];
    bySeasonDay[key].push({
      ...pin,
      resolved_day_of_season: clampedDay,
      resolved_year: targetYear,
    });
  }
  return bySeasonDay;
};

export const parseHhmmToMinute = (hhmm) => {
  if (typeof hhmm !== 'string') return null;
  const m = /^(\d{1,2}):(\d{2})$/.exec(hhmm.trim());
  if (!m) return null;
  const hh = Number(m[1]);
  const mm = Number(m[2]);
  if (!Number.isFinite(hh) || !Number.isFinite(mm) || hh < 0 || hh > 23 || mm < 0 || mm > 59) {
    return null;
  }
  return hh * 60 + mm;
};

const extractCardOverrideCoverage = (activeFestivals = [], activeWindows = []) => {
  let hasNoClasses = false;
  let hasVisitorCampus = false;
  let hasExtendedHours = false;
  const all = [
    ...(Array.isArray(activeFestivals) ? activeFestivals : []),
    ...(Array.isArray(activeWindows) ? activeWindows : []),
  ];
  for (const ev of all) {
    if (!ev || typeof ev !== 'object' || ev.is_masked_omen) continue;
    const ovr = ev.schedule_overrides && typeof ev.schedule_overrides === 'object' ? ev.schedule_overrides : {};
    if (ovr.suspend_school_classes) hasNoClasses = true;
    if (ovr.unlock_campus_weekend || ev.public_visitor_campus) hasVisitorCampus = true;
    if (
      ovr.extended_hours_until_minute != null ||
      Number(ovr.commercial_close_minute) >= 1440 ||
      Number(ovr.curfew_minute) >= 1440
    ) {
      hasExtendedHours = true;
    }
  }
  return { hasNoClasses, hasVisitorCampus, hasExtendedHours };
};

export const buildOperationalSchedulePills = (
  flags,
  {
    t = null,
    clockFormat = '24h',
    targetMinute = null,
    arrivalWeather = null,
    dedupeFestivalCardFlags = false,
    activeFestivals = [],
    activeWindows = [],
    isStasis = false,
  } = {}
) => {
  if (isStasis || !flags || typeof flags !== 'object') return [];
  const normMin = targetMinute != null && Number.isFinite(Number(targetMinute))
    ? normalizeMinute(Number(targetMinute))
    : null;
  const cardCoverage = dedupeFestivalCardFlags
    ? extractCardOverrideCoverage(activeFestivals, activeWindows)
    : { hasNoClasses: false, hasVisitorCampus: false, hasExtendedHours: false };

  const pills = [];

  if (flags.classes_suspended && !cardCoverage.hasNoClasses) {
    if (normMin === null || (normMin >= 420 && normMin < 960)) {
      pills.push({
        id: 'classes_suspended',
        Icon: GraduationCap,
        label: tr(t, 'calendar.op_classes_suspended', 'Classes Suspended'),
        pillClass: 'bg-sky-500/15 text-sky-200 border border-sky-400/35',
        colorClass: 'text-sky-300',
      });
    }
  }

  if (flags.campus_open_visitors && !cardCoverage.hasVisitorCampus) {
    if (normMin === null || (normMin >= 420 && normMin < 1320)) {
      pills.push({
        id: 'campus_open_visitors',
        Icon: Store,
        label: tr(t, 'calendar.op_campus_open_visitors', 'Campus Open to Visitors'),
        pillClass: 'bg-amber-500/15 text-amber-200 border border-amber-400/35',
        colorClass: 'text-amber-300',
      });
    }
  }

  if (flags.extended_hours_until && !cardCoverage.hasExtendedHours) {
    const extMin = parseHhmmToMinute(String(flags.extended_hours_until));
    const displayExt = extMin !== null ? formatClockTime(extMin, clockFormat) : String(flags.extended_hours_until);
    const activeAtTarget =
      normMin === null ||
      normMin >= 1080 ||
      (extMin !== null && extMin < 360 && normMin < extMin);
    if (activeAtTarget) {
      pills.push({
        id: 'extended_hours_until',
        Icon: Clock,
        label: tr(t, 'calendar.override_open_late', `Open Until ${displayExt}`, {
          time: displayExt,
        }),
        pillClass: 'bg-indigo-500/15 text-indigo-200 border border-indigo-400/35',
        colorClass: 'text-indigo-300',
      });
    }
  }

  if (flags.festival_eve_prep) {
    if (normMin === null || (normMin >= 720 && normMin < 1320)) {
      pills.push({
        id: 'festival_eve_prep',
        Icon: Sparkles,
        label: tr(t, 'calendar.op_festival_eve_prep', 'Festival Eve Prep'),
        pillClass: 'bg-amber-500/15 text-amber-200 border border-amber-400/35',
        colorClass: 'text-amber-300',
      });
    }
  }

  if (flags.morning_after_late_start) {
    if (normMin === null || (normMin >= 360 && normMin < 720)) {
      pills.push({
        id: 'morning_after_late_start',
        Icon: Sunrise,
        label: tr(t, 'calendar.op_morning_after_late_start', 'Late Morning Start'),
        pillClass: 'bg-teal-500/15 text-teal-200 border border-teal-400/35',
        colorClass: 'text-teal-300',
      });
    }
  }

  if (flags.seasonal_venue_pivot) {
    if (normMin === null || (normMin >= 360 && normMin < 1320)) {
      pills.push({
        id: 'seasonal_venue_pivot',
        Icon: Snowflake,
        label: tr(t, 'calendar.op_seasonal_venue_pivot', 'Winter Indoor Shift'),
        pillClass: 'bg-cyan-500/15 text-cyan-200 border border-cyan-400/35',
        colorClass: 'text-cyan-300',
      });
    }
  }

  if (flags.sunset_curfew) {
    const curfewMin = parseHhmmToMinute(String(flags.sunset_curfew));
    const displayCurfew = curfewMin !== null ? formatClockTime(curfewMin, clockFormat) : String(flags.sunset_curfew);
    const activeAtTarget =
      normMin === null ||
      (curfewMin !== null ? normMin >= curfewMin || normMin < 360 : normMin >= 1140 || normMin < 360);
    if (activeAtTarget) {
      pills.push({
        id: 'sunset_curfew',
        Icon: Moon,
        label: tr(t, 'calendar.op_sunset_curfew', `Curfew at ${displayCurfew}`, {
          time: displayCurfew,
        }),
        pillClass: 'bg-rose-500/15 text-rose-200 border border-rose-400/35',
        colorClass: 'text-rose-300',
      });
    }
  }

  if (flags.storm_shelter_advisory) {
    let showStorm = true;
    if (normMin !== null && arrivalWeather && typeof arrivalWeather === 'object') {
      const arch = String(arrivalWeather.archetype || '').trim().toLowerCase();
      if (arch && CALM_WEATHER_ARCHETYPES.has(arch) && !SEVERE_WEATHER_ARCHETYPES.has(arch)) {
        showStorm = false;
      }
    }
    if (showStorm) {
      pills.push({
        id: 'storm_shelter_advisory',
        Icon: ShieldAlert,
        label: tr(t, 'calendar.op_storm_shelter_advisory', 'Storm Shelter Advisory'),
        pillClass: 'bg-amber-500/20 text-amber-100 border border-amber-400/45',
        colorClass: 'text-amber-300',
      });
    }
  }

  if (flags.weather_front && typeof flags.weather_front === 'object') {
    const fMeta = resolveWeatherFrontMeta(flags.weather_front, t);
    if (fMeta) {
      pills.push({
        id: 'weather_front',
        Icon: fMeta.Icon,
        label: fMeta.name,
        pillClass: fMeta.pillClass,
        colorClass: fMeta.colorClass,
      });
    }
  }

  return pills;
};

const MIN_SMART_SKIP = 15;
const MAX_SMART_SKIP = 1440;

const toLocalMinutes = (mortalDiff, timeScale = 1) => {
  const safeScale = Number.isFinite(Number(timeScale)) && Number(timeScale) > 0 ? Number(timeScale) : 1;
  return Math.round(mortalDiff / safeScale);
};

export const computeSmartTimeSkipPresets = (
  session,
  {
    currentMinute = 480,
    currentDay = 1,
    timeScale = 1,
    canSleep = false,
    isTemporalStasis = false,
    clockFormat = '24h',
    lang: _lang = 'en',
    t = null,
    character = null,
  } = {}
) => {
  const safeScale = Number.isFinite(Number(timeScale)) ? Number(timeScale) : 1;
  if (!session || isTemporalStasis || safeScale <= 0) return [];

  const curNorm = normalizeMinute(currentMinute);
  const presets = [];

  // 1. Next Weather Shift (within 15m..1440m)
  const weather = session.weather;
  const activeArch = String(weather?.active?.archetype || '').trim().toLowerCase();
  if (weather && activeArch) {
    let shiftCandidate = null;
    const rawToday = weather.today_periods;
    const todayMap = {};
    if (Array.isArray(rawToday)) {
      for (const p of rawToday) {
        if (p && p.period) todayMap[p.period] = p;
      }
    } else if (rawToday && typeof rawToday === 'object') {
      Object.assign(todayMap, rawToday);
    }

    for (const slot of PERIOD_STARTS) {
      if (slot.minute <= curNorm) continue;
      const entry = todayMap[slot.period];
      const nextArch = String(entry?.archetype || '').trim().toLowerCase();
      if (nextArch && nextArch !== activeArch) {
        const mortalDiff = slot.minute - curNorm;
        const localDiff = toLocalMinutes(mortalDiff, safeScale);
        if (localDiff >= MIN_SMART_SKIP && localDiff <= MAX_SMART_SKIP) {
          shiftCandidate = { minutes: localDiff, targetMinute: slot.minute, entry };
          break;
        }
      }
    }

    if (!shiftCandidate) {
      const fcList = Array.isArray(weather.forecast_7d) ? weather.forecast_7d : [];
      const tomorrowFc = fcList.find((item) => Number(item?.day_offset) === 1) || fcList[0] || null;
      const tmrwPeriods = tomorrowFc?.periods && typeof tomorrowFc.periods === 'object' ? tomorrowFc.periods : null;
      if (tmrwPeriods) {
        for (const slot of PERIOD_STARTS) {
          const entry = tmrwPeriods[slot.period];
          const nextArch = String(entry?.archetype || '').trim().toLowerCase();
          if (nextArch && nextArch !== activeArch) {
            const mortalDiff = 1440 - curNorm + slot.minute;
            const localDiff = toLocalMinutes(mortalDiff, safeScale);
            if (localDiff >= MIN_SMART_SKIP && localDiff <= MAX_SMART_SKIP) {
              shiftCandidate = { minutes: localDiff, targetMinute: slot.minute, entry };
              break;
            }
          }
        }
      }
    }

    if (!shiftCandidate && weather.next_period_hint?.period) {
      const hintPeriod = String(weather.next_period_hint.period).toLowerCase();
      const hintSlot = PERIOD_STARTS.find((s) => s.period === hintPeriod);
      if (hintSlot) {
        const mortalDiff = hintSlot.minute > curNorm
          ? hintSlot.minute - curNorm
          : 1440 - curNorm + hintSlot.minute;
        const localDiff = toLocalMinutes(mortalDiff, safeScale);
        if (localDiff >= MIN_SMART_SKIP && localDiff <= MAX_SMART_SKIP) {
          shiftCandidate = {
            minutes: localDiff,
            targetMinute: hintSlot.minute,
            entry: weather.next_period_hint,
          };
        }
      }
    }

    if (shiftCandidate) {
      const shiftTimeStr = formatClockTime(shiftCandidate.targetMinute, clockFormat);
      presets.push({
        kind: 'weather_shift',
        minutes: shiftCandidate.minutes,
        suggestedMode: 'wait',
        Icon: CloudRain,
        label: tr(t, 'timeskip.smart_weather_shift', `Weather Shift (${shiftTimeStr})`, {
          time: shiftTimeStr,
        }),
      });
    }
  }

  // 2. Festival Evening (18:00) or Extended Hours (22:00)
  const activeFests = Array.isArray(session.calendar?.active_festivals)
    ? session.calendar.active_festivals.filter(
        (ev) => ev && typeof ev === 'object' && ev.kind !== 'window' && !ev.is_masked_omen
      )
    : [];
  const todayOp = session.calendar?.today_operational_flags || {};
  const hasExtendedToday = Boolean(
    todayOp.extended_hours_until ||
      activeFests.some((ev) => {
        const ovr = ev.schedule_overrides || {};
        return (
          ovr.extended_hours_until_minute != null ||
          Number(ovr.commercial_close_minute) >= 1440 ||
          Number(ovr.curfew_minute) >= 1440
        );
      })
  );
  if (activeFests.length > 0 || todayOp.extended_hours_until) {
    if (curNorm < 1080) {
      const localDiff = toLocalMinutes(1080 - curNorm, safeScale);
      if (localDiff >= MIN_SMART_SKIP && localDiff <= MAX_SMART_SKIP) {
        presets.push({
          kind: 'festival_evening',
          minutes: localDiff,
          suggestedMode: 'wait',
          Icon: Sparkles,
          label: tr(t, 'timeskip.smart_festival_evening', 'Festival Evening (18:00)'),
        });
      }
    } else if (hasExtendedToday && curNorm < 1320) {
      const localDiff = toLocalMinutes(1320 - curNorm, safeScale);
      if (localDiff >= MIN_SMART_SKIP && localDiff <= MAX_SMART_SKIP) {
        presets.push({
          kind: 'festival_extended',
          minutes: localDiff,
          suggestedMode: 'wait',
          Icon: Clock,
          label: tr(t, 'timeskip.smart_festival_extended', 'Extended Hours (22:00)'),
        });
      }
    }
  }

  // 3. Festival Dawn / Birthday Dawn (07:30 tomorrow, strictly <= 1440m)
  const markers = Array.isArray(session.calendar?.upcoming_7d_markers)
    ? session.calendar.upcoming_7d_markers
    : [];
  const baseDay = Math.max(1, Math.floor(Number(currentDay ?? session.current_day ?? 1) || 1));
  const tmrwMarker = markers.find(
    (mk) =>
      mk &&
      (Number(mk.offset) === 1 || Number(mk.total_day) === baseDay + 1)
  );
  const tmrwHasFest = Boolean(
    tmrwMarker && Array.isArray(tmrwMarker.festivals) && tmrwMarker.festivals.some((f) => f && !f.is_masked_omen)
  );
  const tmrwHasNpcBday = Boolean(
    tmrwMarker && Array.isArray(tmrwMarker.birthdays) && tmrwMarker.birthdays.length > 0
  );
  let tmrwHasPlayerBday = Boolean(
    tmrwMarker && Array.isArray(tmrwMarker.player_birthdays) && tmrwMarker.player_birthdays.length > 0
  );
  if (!tmrwHasPlayerBday && character && session.calendar?.season) {
    const bday = extractClientCharacterBirthday(character);
    if (bday) {
      const slen = normLen(session.calendar.season_length ?? session.season_length ?? 21);
      const mapped = mapPlayerBirthdayToSeasonLength(
        bday.birthday_season,
        bday.birthday_day,
        bday.birthday_origin_season_length,
        slen
      );
      const curSIdx = Math.max(0, SEASONS_LIST.indexOf(normSeason(session.calendar.season) || 'spring'));
      const curDos = Math.max(1, Math.floor(Number(session.calendar.day_of_season) || 1));
      const tmrwSIdx = curDos < slen ? curSIdx : (curSIdx + 1) % 4;
      const tmrwDos = curDos < slen ? curDos + 1 : 1;
      if (mapped.season === SEASONS_LIST[tmrwSIdx] && mapped.day_of_season === tmrwDos) {
        tmrwHasPlayerBday = true;
      }
    }
  }
  if (tmrwHasFest || tmrwHasNpcBday || tmrwHasPlayerBday) {
    const mortalDiff = 1440 - curNorm + 450; // 07:30 tomorrow
    const localDiff = toLocalMinutes(mortalDiff, safeScale);
    if (localDiff >= MIN_SMART_SKIP && localDiff <= MAX_SMART_SKIP) {
      const label = tmrwHasFest
        ? tr(t, 'timeskip.smart_festival_dawn', 'Festival Dawn (07:30)')
        : tr(t, 'timeskip.smart_birthday_dawn', 'Birthday Dawn (07:30)');
      presets.push({
        kind: 'festival_dawn',
        minutes: localDiff,
        suggestedMode: canSleep && localDiff >= 360 ? 'rest' : 'wait',
        Icon: tmrwHasFest ? Sunrise : Cake,
        label,
      });
    }
  }

  return presets.slice(0, 3);
};

export const SMART_ALERT_ICONS = Object.freeze({
  AlertTriangle,
  Pin,
  Cake,
});

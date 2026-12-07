import {
  CloudSun,
  Moon,
  MoonStar,
  Sun,
  SunMedium,
  Sunrise,
  Sunset,
} from 'lucide-react';

export const DAYS_OF_WEEK_KEYS = [
  'monday',
  'tuesday',
  'wednesday',
  'thursday',
  'friday',
  'saturday',
  'sunday',
];

export const DEFAULT_DAY_NAMES = {
  monday: 'Monday',
  tuesday: 'Tuesday',
  wednesday: 'Wednesday',
  thursday: 'Thursday',
  friday: 'Friday',
  saturday: 'Saturday',
  sunday: 'Sunday',
};

export const DEFAULT_DAY_SHORT_NAMES = {
  monday: 'Mon',
  tuesday: 'Tue',
  wednesday: 'Wed',
  thursday: 'Thu',
  friday: 'Fri',
  saturday: 'Sat',
  sunday: 'Sun',
};

export const normalizeMinute = (totalMinutes) => {
  const num = Number(totalMinutes);
  const safe = Number.isFinite(num) ? Math.floor(num) : 480;
  return ((safe % 1440) + 1440) % 1440;
};

export const getDayOfWeekIndex = (currentDay) => {
  const num = Number(currentDay);
  const safeDay = Number.isFinite(num) && num >= 1 ? Math.floor(num) : 1;
  return (safeDay - 1) % 7;
};

export const getDayOfWeekKey = (currentDay) =>
  DAYS_OF_WEEK_KEYS[getDayOfWeekIndex(currentDay)];

export const isWeekendDay = (currentDay) => {
  const idx = getDayOfWeekIndex(currentDay);
  return idx === 5 || idx === 6;
};

export const getDayOfWeekLabel = (currentDay, t = null, { short = false } = {}) => {
  const key = getDayOfWeekKey(currentDay);
  const fallback = short ? DEFAULT_DAY_SHORT_NAMES[key] : DEFAULT_DAY_NAMES[key];
  if (typeof t === 'function') {
    const scope = short ? 'time.days_short' : 'time.days';
    return t(`${scope}.${key}`, fallback);
  }
  return fallback;
};

export const formatClockTime = (totalMinutes, clockFormat = '24h') => {
  const norm = normalizeMinute(totalMinutes);
  const hours = Math.floor(norm / 60);
  const mins = norm % 60;
  const mm = String(mins).padStart(2, '0');
  if (clockFormat === '12h') {
    const period = hours >= 12 ? 'PM' : 'AM';
    const h12 = hours % 12 === 0 ? 12 : hours % 12;
    return `${h12}:${mm} ${period}`;
  }
  return `${String(hours).padStart(2, '0')}:${mm}`;
};

export const SEASONAL_JS_PHASE_BOUNDS = Object.freeze({
  spring: Object.freeze([300, 420, 660, 840, 1020, 1200]),
  summer: Object.freeze([270, 390, 660, 840, 1110, 1260]),
  autumn: Object.freeze([330, 450, 660, 840, 990, 1140]),
  winter: Object.freeze([390, 480, 660, 840, 930, 1080]),
});

export const SEASONAL_SUN_MINUTES = Object.freeze({
  spring: Object.freeze({ sunrise: 360, sunset: 1110 }),
  summer: Object.freeze({ sunrise: 315, sunset: 1200 }),
  autumn: Object.freeze({ sunrise: 390, sunset: 1065 }),
  winter: Object.freeze({ sunrise: 435, sunset: 1005 }),
});

export const getTimeOfDayPhaseInfo = (totalMinutes, t = null, season = 'spring') => {
  const norm = normalizeMinute(totalMinutes);
  const tr = (k, def) => (typeof t === 'function' ? t(k, def) : def);
  const seasonKey = String(season || 'spring').trim().toLowerCase();
  const [midnightEnd, dawnEnd, morningEnd, noonEnd, afternoonEnd, duskEnd] =
    SEASONAL_JS_PHASE_BOUNDS[seasonKey] || SEASONAL_JS_PHASE_BOUNDS.spring;

  if (norm < midnightEnd) {
    return {
      key: 'midnight',
      label: tr('timeskip.phase_midnight', 'Midnight'),
      Icon: MoonStar,
      colorClass: 'text-indigo-300',
      badgeClass: 'bg-indigo-400/15 ring-1 ring-indigo-400/30',
      emoji: '🌌',
    };
  }
  if (norm < dawnEnd) {
    return {
      key: 'dawn',
      label: tr('timeskip.phase_dawn', 'Dawn'),
      Icon: Sunrise,
      colorClass: 'text-amber-300',
      badgeClass: 'bg-amber-400/15 ring-1 ring-amber-400/30',
      emoji: '🌅',
    };
  }
  if (norm < morningEnd) {
    return {
      key: 'morning',
      label: tr('timeskip.phase_morning', 'Morning'),
      Icon: CloudSun,
      colorClass: 'text-amber-400',
      badgeClass: 'bg-amber-400/15 ring-1 ring-amber-400/35',
      emoji: '🌤️',
    };
  }
  if (norm < noonEnd) {
    return {
      key: 'noon',
      label: tr('timeskip.phase_noon', 'Noon'),
      Icon: Sun,
      colorClass: 'text-amber-400',
      badgeClass: 'bg-amber-400/20 ring-1 ring-amber-400/35',
      emoji: '☀️',
    };
  }
  if (norm < afternoonEnd) {
    return {
      key: 'afternoon',
      label: tr('timeskip.phase_afternoon', 'Afternoon'),
      Icon: SunMedium,
      colorClass: 'text-amber-300',
      badgeClass: 'bg-amber-400/15 ring-1 ring-amber-400/30',
      emoji: '☀️',
    };
  }
  if (norm < duskEnd) {
    return {
      key: 'dusk',
      label: tr('timeskip.phase_dusk', 'Dusk'),
      Icon: Sunset,
      colorClass: 'text-orange-400',
      badgeClass: 'bg-orange-400/15 ring-1 ring-orange-400/35',
      emoji: '🌇',
    };
  }
  return {
    key: 'night',
    label: tr('timeskip.phase_night', 'Night'),
    Icon: Moon,
    colorClass: 'text-indigo-300',
    badgeClass: 'bg-indigo-400/15 ring-1 ring-indigo-400/30',
    emoji: '🌙',
  };
};

export const formatSaveDate = (ts) => {
  if (!ts) return '';
  return new Date(ts * 1000).toLocaleString([], {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
};

// Canonical seasonal daylight boundaries shared across HUD clock badges and backdrop grading.
// Pure ES module with zero React dependencies.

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

export const SEASONAL_BACKDROP_MINUTES = Object.freeze(
  Object.fromEntries(
    Object.entries(SEASONAL_JS_PHASE_BOUNDS).map(([seasonKey, bounds]) => [
      seasonKey,
      Object.freeze({
        dawnStart: bounds[0],
        dayStart: bounds[1],
        duskStart: bounds[4],
        nightStart: bounds[5],
      }),
    ])
  )
);

export const normalizeSeasonKey = (season) => {
  const key = String(season || 'spring').trim().toLowerCase();
  return SEASONAL_JS_PHASE_BOUNDS[key] ? key : 'spring';
};

/**
 * @param {string | { season?: string, sunrise_minute?: number, sunset_minute?: number } | null} [seasonOrCalendar]
 */
export const getSeasonalDaylightBounds = (seasonOrCalendar = 'spring') => {
  if (seasonOrCalendar !== null && typeof seasonOrCalendar === 'object') {
    const seasonKey = normalizeSeasonKey(seasonOrCalendar.season);
    const base = SEASONAL_BACKDROP_MINUTES[seasonKey] || SEASONAL_BACKDROP_MINUTES.spring;
    const sunDefaults = SEASONAL_SUN_MINUTES[seasonKey] || SEASONAL_SUN_MINUTES.spring;
    const rawRise = Number(seasonOrCalendar.sunrise_minute);
    const rawSet = Number(seasonOrCalendar.sunset_minute);
    if (
      Number.isFinite(rawRise) &&
      Number.isFinite(rawSet) &&
      (rawRise !== sunDefaults.sunrise || rawSet !== sunDefaults.sunset)
    ) {
      return {
        dawnStart: Math.max(0, Math.min(rawRise - 45, 480)),
        dayStart: Math.max(rawRise + 30, Math.min(600, rawRise + 60)),
        duskStart: Math.max(720, rawSet - 90),
        nightStart: Math.min(1380, rawSet + 90),
      };
    }
    return base;
  }
  const seasonKey = normalizeSeasonKey(seasonOrCalendar);
  return SEASONAL_BACKDROP_MINUTES[seasonKey] || SEASONAL_BACKDROP_MINUTES.spring;
};

// Scenario-aware backdrop registry and time-of-day atmospheric grading.
// Pure ES module with zero React dependencies.
import {
  SEASONAL_BACKDROP_MINUTES,
  getSeasonalDaylightBounds,
} from '../utils/seasonalDaylight.js';

export { SEASONAL_BACKDROP_MINUTES, getSeasonalDaylightBounds };

export const DEFAULT_BACKDROP_MODE = 'auto';

export const IN_GAME_BACKGROUND_IDS = [
  'fantasy',
  'dark_fantasy',
  'isekai_fantasy',
  'sci_fi',
  'cyberpunk',
  'steampunk',
  'high_school_drama',
  'slice_of_life',
  'nuclear_post_apocalypse',
  'anomalous_incursions',
  'anomalous_high_school',
];

export const SAKURA_BACKGROUND_IDS = [
  'sakura_canopy',
  'sakura_pond',
  'sakura_night_pagoda',
  'sakura_night_pond',
];

export const BACKGROUND_IDS = ['menu', ...IN_GAME_BACKGROUND_IDS, ...SAKURA_BACKGROUND_IDS];

export const BACKGROUND_URLS = Object.fromEntries(
  BACKGROUND_IDS.map((id) => [id, `/backgrounds/${id}.webp`])
);

export const THEME_DEFAULT_BACKDROPS = {
  sakura: { menu: 'sakura_canopy', game: 'sakura_pond' },
  sakura_night: { menu: 'sakura_night_pagoda', game: 'sakura_night_pond' },
};

// Measured average relative luminance tiers for adaptive frosted-glass contrast.
export const BACKDROP_TONES = {
  dark_fantasy: 'dark',
  anomalous_incursions: 'dark',
  anomalous_high_school: 'dark',
  sci_fi: 'dark',
  sakura_night_pagoda: 'dark',
  sakura_night_pond: 'dark',
  cyberpunk: 'dark',
  nuclear_post_apocalypse: 'medium',
  menu: 'medium',
  steampunk: 'medium',
  high_school_drama: 'medium',
  slice_of_life: 'medium',
  isekai_fantasy: 'medium',
  fantasy: 'medium',
  sakura_pond: 'light',
  sakura_canopy: 'light',
};

export function resolveBackdropTone(backdropId, { hasAmbientScene = false } = {}) {
  const base = BACKDROP_TONES[backdropId] || 'medium';
  if (hasAmbientScene && base === 'light') {
    return 'medium';
  }
  return base;
}

const TRUE_COLOR_BACKGROUND_SET = new Set(SAKURA_BACKGROUND_IDS);

export function isTrueColorBackdrop(id) {
  return TRUE_COLOR_BACKGROUND_SET.has(id);
}

const BACKDROP_DEFAULT_LABELS = {
  sakura_canopy: 'Haru Spring Canopy',
  sakura_pond: 'Kyoto Dawn Pond',
  sakura_night_pagoda: 'Yozakura Crescent Pagoda',
  sakura_night_pond: 'Moonlit Kyoto Pond',
  menu: 'Hikayat Hearth',
  fantasy: 'Realms of Myth',
  dark_fantasy: 'Ashen Crowns',
  isekai_fantasy: 'Sky Guild',
  sci_fi: 'Outer Rim',
  cyberpunk: 'Neon Chrome',
  steampunk: 'Brass & Aether',
  high_school_drama: 'Rooftop Dusk',
  slice_of_life: 'Evening Café',
  nuclear_post_apocalypse: 'Fallout Aurora',
  anomalous_incursions: 'Metro Rift',
  anomalous_high_school: 'Anomalous High',
};

export const BACKDROP_META = Object.fromEntries(
  BACKGROUND_IDS.map((id) => [
    id,
    {
      id,
      url: BACKGROUND_URLS[id],
      labelKey: `backdrop.names.${id}`,
      defaultLabel: BACKDROP_DEFAULT_LABELS[id] || id,
    },
  ])
);

export const BACKDROP_GROUPS = [
  {
    id: 'sakura',
    labelKey: 'backdrop.groups.sakura',
    defaultLabel: 'Sakura Collection',
    backdropIds: SAKURA_BACKGROUND_IDS,
  },
  {
    id: 'realms',
    labelKey: 'backdrop.groups.realms',
    defaultLabel: 'Realms & Menu',
    backdropIds: ['menu', ...IN_GAME_BACKGROUND_IDS],
  },
];

export function isValidBackdropMode(mode) {
  return mode === DEFAULT_BACKDROP_MODE || Boolean(mode && BACKGROUND_URLS[mode]);
}

export function resolveAutoBackdropId({
  session = null,
  isMenu = false,
  activeTheme = null,
} = {}) {
  if (activeTheme && THEME_DEFAULT_BACKDROPS[activeTheme]) {
    return isMenu
      ? THEME_DEFAULT_BACKDROPS[activeTheme].menu
      : THEME_DEFAULT_BACKDROPS[activeTheme].game;
  }
  return resolveScenarioBackdrop(isMenu ? null : session);
}

export function resolveActiveBackdropId({
  session = null,
  isMenu = false,
  activeTheme = null,
  backdropMode = DEFAULT_BACKDROP_MODE,
} = {}) {
  if (backdropMode && backdropMode !== DEFAULT_BACKDROP_MODE && BACKGROUND_URLS[backdropMode]) {
    return backdropMode;
  }
  return resolveAutoBackdropId({ session, isMenu, activeTheme });
}

const IN_GAME_SET = new Set(IN_GAME_BACKGROUND_IDS);

const normalizeTags = (source) => {
  const asList = (v) =>
    Array.isArray(v)
      ? v
      : typeof v === 'string' && v
        ? v.split(/[\s,|]+/)
        : [];
  return asList(source?.scenario_tags)
    .concat(asList(source?.tags))
    .map((x) => String(x).toLowerCase().trim())
    .filter(Boolean);
};

/**
 * Resolve a session or scenario-like object to one of the 12 bundled backdrop IDs.
 * Returns `'menu'` when no scenario source is active.
 */
export function resolveScenarioBackdrop(source) {
  if (!source) return 'menu';

  const rawKey = String(
    source.scenario || source.scenario_key || source.key || ''
  )
    .trim()
    .toLowerCase();

  const baseKey = rawKey.replace(/^(?:nsfw_|gore_|furry_)+/i, '');
  if (baseKey && IN_GAME_SET.has(baseKey)) {
    return baseKey;
  }

  const tags = normalizeTags(source);
  const hay = [
    rawKey,
    ...tags,
    source.scenario_display_name,
    source.display_name,
  ]
    .filter(Boolean)
    .join(' ')
    .toLowerCase();

  if (
    hay.includes('anomal') &&
    (hay.includes('school') || hay.includes('campus') || hay.includes('academy'))
  ) {
    return 'anomalous_high_school';
  }
  if (
    hay.includes('anomal') ||
    hay.includes('incursion') ||
    hay.includes('urban_fantasy') ||
    hay.includes('urban fantasy')
  ) {
    return 'anomalous_incursions';
  }
  if (
    hay.includes('apocalyp') ||
    hay.includes('wasteland') ||
    hay.includes('nuclear') ||
    hay.includes('fallout') ||
    hay.includes('post_apocalypse') ||
    hay.includes('post-apocalypse')
  ) {
    return 'nuclear_post_apocalypse';
  }
  if (
    hay.includes('cyber') ||
    hay.includes('neon') ||
    hay.includes('chrome')
  ) {
    return 'cyberpunk';
  }
  if (
    hay.includes('sci_fi') ||
    hay.includes('sci-fi') ||
    hay.includes('space') ||
    hay.includes('outer rim') ||
    hay.includes('star')
  ) {
    return 'sci_fi';
  }
  if (
    hay.includes('steam') ||
    hay.includes('brass') ||
    hay.includes('aether')
  ) {
    return 'steampunk';
  }
  if (
    hay.includes('dark_fantasy') ||
    hay.includes('dark fantasy') ||
    hay.includes('grimdark') ||
    hay.includes('horror') ||
    hay.includes('cursed')
  ) {
    return 'dark_fantasy';
  }
  if (hay.includes('isekai')) {
    return 'isekai_fantasy';
  }
  if (
    hay.includes('high_school') ||
    hay.includes('high school') ||
    hay.includes('school') ||
    hay.includes('academy')
  ) {
    return 'high_school_drama';
  }
  if (
    hay.includes('slice_of_life') ||
    hay.includes('slice of life') ||
    hay.includes('cozy') ||
    hay.includes('cafe') ||
    hay.includes('latte')
  ) {
    return 'slice_of_life';
  }

  return 'fantasy';
}

/**
 * Parse a session clock string (e.g. "Day 1 • 08:00", "7:30 PM", "Dusk")
 * into a coarse time-of-day atmospheric phase using seasonal daylight bounds.
 */
export function resolveTimeOfDayPhase(formattedTime, currentMinute = null, seasonOrCalendar = 'spring') {
  const text = formattedTime ? String(formattedTime).trim() : '';

  let totalMinutes = null;

  if (text) {
    // 12-hour format with AM/PM (check first so "7:30 PM" becomes 19)
    const match12 = text.match(/\b(1[0-2]|0?[1-9]):([0-5]\d)\s*(AM|PM)\b/i);
    if (match12) {
      const rawH = Number(match12[1]);
      const rawM = Number(match12[2]);
      const mer = match12[3].toUpperCase();
      const hour = mer === 'PM' ? (rawH === 12 ? 12 : rawH + 12) : (rawH === 12 ? 0 : rawH);
      totalMinutes = hour * 60 + rawM;
    } else {
      // 24-hour format HH:MM
      const match24 = text.match(/\b([01]?\d|2[0-3]):([0-5]\d)\b/);
      if (match24) {
        totalMinutes = Number(match24[1]) * 60 + Number(match24[2]);
      }
    }
  }

  if (
    (totalMinutes === null || Number.isNaN(totalMinutes)) &&
    currentMinute !== null &&
    currentMinute !== undefined &&
    currentMinute !== ''
  ) {
    const parsedMinute = Number(currentMinute);
    if (Number.isFinite(parsedMinute)) {
      totalMinutes = ((Math.floor(parsedMinute) % 1440) + 1440) % 1440;
    }
  }

  if (totalMinutes !== null && !Number.isNaN(totalMinutes)) {
    const bounds = getSeasonalDaylightBounds(seasonOrCalendar);
    if (totalMinutes >= bounds.dawnStart && totalMinutes < bounds.dayStart) return 'dawn';
    if (totalMinutes >= bounds.dayStart && totalMinutes < bounds.duskStart) return 'day';
    if (totalMinutes >= bounds.duskStart && totalMinutes < bounds.nightStart) return 'dusk';
    return 'night';
  }

  if (!text) return 'neutral';
  const lower = text.toLowerCase();
  if (/\b(dawn|sunrise|early morning)\b/.test(lower)) return 'dawn';
  if (/\b(morning|noon|midday|afternoon|daytime)\b/.test(lower)) return 'day';
  if (/\b(dusk|sunset|evening|twilight)\b/.test(lower)) return 'dusk';
  if (/\b(night|midnight|late night)\b/.test(lower)) return 'night';

  return 'neutral';
}

// Gentle atmospheric overlays (0.10-0.22 opacity) so artwork remains crisp.
export const TIME_OF_DAY_GRADES = {
  dawn: 'linear-gradient(180deg, oklch(0.74 0.11 35 / 0.14) 0%, oklch(0.68 0.08 260 / 0.10) 100%)',
  day: 'linear-gradient(180deg, oklch(0.88 0.04 95 / 0.10) 0%, transparent 65%)',
  dusk: 'linear-gradient(180deg, oklch(0.55 0.14 25 / 0.16) 0%, oklch(0.32 0.11 290 / 0.18) 100%)',
  night: 'linear-gradient(180deg, oklch(0.16 0.05 260 / 0.22) 0%, oklch(0.10 0.04 255 / 0.20) 100%)',
  neutral: 'none',
};

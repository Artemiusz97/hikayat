// Hikayat theme registry.
//
// Plain ES module with zero dependencies so it can be imported both by the
// React app (metadata, scenario resolution) and by `tailwind.config.js`
// (which compiles every theme into `[data-theme="..."]` CSS variable blocks).
//
// Colours are expressed as OKLCH triplets ("L C H") so a whole tonal ramp can
// be generated from a single hue + chroma, and so Tailwind's `/opacity`
// modifiers keep working via `oklch(var(--x) / <alpha-value>)`.

export const SHADES = [50, 100, 200, 300, 400, 500, 600, 700, 800, 900, 950];

// Lightness ladders used to generate ramps (dark scheme orientation).
const NEUTRAL_L = { 50: 0.985, 100: 0.962, 200: 0.918, 300: 0.86, 400: 0.72, 500: 0.585, 600: 0.475, 700: 0.385, 800: 0.295, 900: 0.225, 950: 0.155 };
const NEUTRAL_C = { 50: 0.3, 100: 0.4, 200: 0.55, 300: 0.7, 400: 0.9, 500: 1, 600: 1, 700: 1, 800: 1, 900: 1, 950: 1 };
const ACCENT_L = { 50: 0.985, 100: 0.96, 200: 0.925, 300: 0.88, 400: 0.825, 500: 0.765, 600: 0.665, 700: 0.555, 800: 0.47, 900: 0.405, 950: 0.27 };
const ACCENT_C = { 50: 0.02, 100: 0.05, 200: 0.09, 300: 0.13, 400: 0.155, 500: 0.165, 600: 0.155, 700: 0.135, 800: 0.115, 900: 0.095, 950: 0.065 };
// Light schemes use deeper ink tones (50-500) so text remains legible on translucent glass over dark backdrops.
const LIGHT_NEUTRAL_L = { 50: 0.08, 100: 0.11, 200: 0.15, 300: 0.21, 400: 0.28, 500: 0.34, 600: 0.72, 700: 0.86, 800: 0.918, 900: 0.962, 950: 0.985 };
const LIGHT_ACCENT_L = { 50: 0.20, 100: 0.25, 200: 0.31, 300: 0.37, 400: 0.43, 500: 0.50, 600: 0.78, 700: 0.85, 800: 0.90, 900: 0.945, 950: 0.975 };

const f = (n) => Number(n.toFixed(4));

/**
 * Theme definitions.
 *  - scheme: 'dark' | 'light' (light schemes invert every tonal ramp so
 *    existing `text-gray-200` / `bg-black/40` classes stay legible).
 *  - neutral: [hue, chroma] used to tint the gray/neutral ramp.
 *  - accent:  [hue, chromaFactor] used to build the amber/accent ramp.
 *  - surface: explicit OKLCH triplets for structural tokens.
 */
export const THEMES = {
  ember: {
    labelKey: 'theme.names.ember', label: 'Ember', emoji: '🔥', scheme: 'dark', group: 'scenario',
    neutral: [48, 0.028], accent: [80, 1.1],
    surface: {
      bg: '0.15 0.022 45',
      deep: '0.115 0.018 42',
      panel: '0.185 0.042 46',
      border: '0.36 0.065 55',
      accent: '0.78 0.135 80',
      accentHover: '0.85 0.13 86',
      accent2: '0.67 0.165 40',
      ink: '0.1 0.012 45',
      paper: '0.99 0.008 75',
      shadow: '0.04 0.02 38',
    },
    alpha: { panel: 0.9, bg: 1 },
    font: { display: "'Cinzel', serif", sans: "'Inter', system-ui, sans-serif" },
    swatch: ['#231710', '#d9a441', '#df6b35'],
  },
  nebula: {
    labelKey: 'theme.names.nebula', label: 'Nebula', emoji: '🌌', scheme: 'dark', group: 'scenario',
    neutral: [282, 0.042], accent: [214, 1.05],
    surface: {
      bg: '0.145 0.042 284',
      deep: '0.11 0.036 286',
      panel: '0.185 0.056 284',
      border: '0.35 0.085 286',
      accent: '0.80 0.13 214',
      accentHover: '0.87 0.115 208',
      accent2: '0.68 0.175 308',
      ink: '0.09 0.025 284',
      paper: '0.99 0.012 245',
      shadow: '0.04 0.04 286',
    },
    alpha: { panel: 0.88, bg: 1 },
    font: { display: "'Space Grotesk', 'Inter', sans-serif", sans: "'Inter', system-ui, sans-serif" },
    swatch: ['#181230', '#53d5f7', '#c06ef3'],
  },
  neon: {
    labelKey: 'theme.names.neon', label: 'Neon', emoji: '🌃', scheme: 'dark', group: 'scenario',
    neutral: [305, 0.038], accent: [345, 1.38],
    surface: {
      bg: '0.125 0.035 304',
      deep: '0.09 0.028 302',
      panel: '0.165 0.055 308',
      border: '0.36 0.11 326',
      accent: '0.72 0.24 345',
      accentHover: '0.79 0.21 350',
      accent2: '0.82 0.155 198',
      ink: '0.07 0.025 304',
      paper: '0.99 0.012 330',
      shadow: '0.04 0.05 320',
    },
    alpha: { panel: 0.88, bg: 1 },
    font: { display: "'Space Grotesk', 'Inter', sans-serif", sans: "'Inter', system-ui, sans-serif" },
    swatch: ['#190c24', '#ff3fa4', '#00e5ff'],
  },
  brass: {
    labelKey: 'theme.names.brass', label: 'Brass', emoji: '⚙️', scheme: 'dark', group: 'scenario',
    neutral: [54, 0.034], accent: [60, 1.1],
    surface: {
      bg: '0.165 0.026 52',
      deep: '0.13 0.022 50',
      panel: '0.205 0.044 54',
      border: '0.38 0.068 60',
      accent: '0.73 0.135 60',
      accentHover: '0.80 0.13 66',
      accent2: '0.69 0.115 178',
      ink: '0.11 0.015 52',
      paper: '0.985 0.016 74',
      shadow: '0.05 0.025 50',
    },
    alpha: { panel: 0.92, bg: 1 },
    font: { display: "'Cinzel', serif", sans: "'Inter', system-ui, sans-serif" },
    swatch: ['#261b12', '#d28f47', '#42b3a8'],
  },
  crimson: {
    labelKey: 'theme.names.crimson', label: 'Crimson', emoji: '🩸', scheme: 'dark', group: 'scenario',
    neutral: [18, 0.032], accent: [24, 1.2],
    surface: {
      bg: '0.13 0.026 18',
      deep: '0.098 0.022 16',
      panel: '0.17 0.048 18',
      border: '0.33 0.082 20',
      accent: '0.64 0.205 24',
      accentHover: '0.71 0.195 27',
      accent2: '0.82 0.075 56',
      ink: '0.08 0.016 18',
      paper: '0.985 0.012 24',
      shadow: '0.035 0.03 16',
    },
    alpha: { panel: 0.92, bg: 1 },
    font: { display: "'Cinzel', serif", sans: "'Inter', system-ui, sans-serif" },
    swatch: ['#200c0e', '#df433b', '#dfc5a4'],
  },
  containment: {
    labelKey: 'theme.names.containment', label: 'Containment', emoji: '🧿', scheme: 'dark', group: 'scenario',
    neutral: [240, 0.034], accent: [292, 1.12],
    surface: {
      bg: '0.145 0.026 240',
      deep: '0.115 0.022 238',
      panel: '0.185 0.042 240',
      border: '0.34 0.06 245',
      accent: '0.73 0.17 292',
      accentHover: '0.80 0.15 292',
      accent2: '0.79 0.095 196',
      ink: '0.09 0.016 240',
      paper: '0.99 0.01 235',
      shadow: '0.04 0.025 240',
    },
    alpha: { panel: 0.9, bg: 1 },
    font: { display: "'Space Grotesk', 'Inter', sans-serif", sans: "'Inter', system-ui, sans-serif" },
    swatch: ['#121b26', '#ad7cf6', '#6fd6e8'],
  },
  wasteland: {
    labelKey: 'theme.names.wasteland', label: 'Wasteland', emoji: '☢️', scheme: 'dark', group: 'scenario',
    neutral: [104, 0.036], accent: [122, 1.15],
    surface: {
      bg: '0.16 0.028 104',
      deep: '0.128 0.024 102',
      panel: '0.20 0.045 106',
      border: '0.35 0.066 108',
      accent: '0.81 0.175 122',
      accentHover: '0.87 0.16 124',
      accent2: '0.70 0.145 54',
      ink: '0.10 0.018 104',
      paper: '0.985 0.022 112',
      shadow: '0.045 0.025 100',
    },
    alpha: { panel: 0.92, bg: 1 },
    font: { display: "'Space Grotesk', 'Inter', sans-serif", sans: "'Inter', system-ui, sans-serif" },
    swatch: ['#1e2213', '#b8df44', '#d98a3c'],
  },
  daylight: {
    labelKey: 'theme.names.daylight', label: 'Daylight', emoji: '🌤️', scheme: 'light', group: 'scenario',
    neutral: [58, 0.018], accent: [28, 1.08],
    surface: {
      bg: '0.972 0.012 74',
      deep: '0.948 0.018 72',
      panel: '0.988 0.014 74',
      border: '0.88 0.032 62',
      accent: '0.44 0.165 28',
      accentHover: '0.38 0.175 28',
      accent2: '0.48 0.135 76',
      ink: '0.995 0.004 72',
      paper: '0.11 0.016 45',
      shadow: '0.42 0.045 48',
    },
    alpha: { panel: 0.92, bg: 1 },
    font: { display: "'Inter', system-ui, sans-serif", sans: "'Inter', system-ui, sans-serif" },
    swatch: ['#fbf4e9', '#df5a3f', '#dda84b'],
  },
  sakura: {
    labelKey: 'theme.names.sakura', label: 'Sakura', emoji: '🌸', scheme: 'light', group: 'signature', manualOnly: true,
    neutral: [350, 0.024], accent: [352, 1.1],
    surface: {
      bg: '0.968 0.018 355',
      deep: '0.942 0.028 352',
      panel: '0.982 0.022 355',
      border: '0.865 0.048 350',
      accent: '0.41 0.185 352',
      accentHover: '0.36 0.195 350',
      accent2: '0.38 0.14 322',
      ink: '0.995 0.006 355',
      paper: '0.11 0.036 336',
      shadow: '0.42 0.065 340',
    },
    alpha: { panel: 0.78, bg: 0.90 },
    font: { display: "'Cinzel', serif", sans: "'Inter', system-ui, sans-serif" },
    swatch: ['#fdeef3', '#db4f7d', '#8c4488'],
  },
  sakura_night: {
    labelKey: 'theme.names.sakura_night', label: 'Sakura Night', emoji: '🌙', scheme: 'dark', group: 'signature', manualOnly: true,
    neutral: [324, 0.036], accent: [348, 1.24],
    surface: {
      bg: '0.132 0.036 318',
      deep: '0.094 0.030 315',
      panel: '0.172 0.048 318',
      border: '0.36 0.088 334',
      accent: '0.74 0.175 352',
      accentHover: '0.81 0.16 352',
      accent2: '0.86 0.115 86',
      ink: '0.068 0.020 318',
      paper: '0.965 0.016 346',
      shadow: '0.032 0.026 314',
    },
    alpha: { panel: 0.90, bg: 1 },
    font: { display: "'Cinzel', serif", sans: "'Inter', system-ui, sans-serif" },
    swatch: ['#191024', '#f47aa8', '#f7dc9c'],
  },
  midas: {
    labelKey: 'theme.names.midas', label: 'Pimped Out', emoji: '💰', scheme: 'dark', group: 'signature', manualOnly: true,
    neutral: [82, 0.022], accent: [86, 1.3],
    surface: {
      bg: '0.105 0.008 82',
      deep: '0.072 0.006 82',
      panel: '0.135 0.018 82',
      border: '0.62 0.125 86',
      accent: '0.84 0.16 88',
      accentHover: '0.91 0.14 92',
      accent2: '0.96 0.055 95',
      ink: '0.05 0.006 80',
      paper: '0.99 0.018 92',
      shadow: '0.02 0.012 80',
    },
    alpha: { panel: 0.90, bg: 1 },
    font: { display: "'Cinzel', serif", sans: "'Inter', system-ui, sans-serif" },
    swatch: ['#0b0905', '#f5c542', '#fff7d6'],
  },
  royal_purple: {
    labelKey: 'theme.names.royal_purple', label: 'Royal Purple', emoji: '👑', scheme: 'dark', group: 'signature', manualOnly: true,
    neutral: [302, 0.034], accent: [86, 1.3],
    surface: {
      bg: '0.118 0.050 304',
      deep: '0.082 0.042 304',
      panel: '0.152 0.066 304',
      border: '0.62 0.125 86',
      accent: '0.84 0.16 88',
      accentHover: '0.91 0.14 92',
      accent2: '0.78 0.145 304',
      ink: '0.055 0.016 304',
      paper: '0.975 0.014 304',
      shadow: '0.022 0.026 302',
    },
    alpha: { panel: 0.90, bg: 1 },
    font: { display: "'Cinzel', serif", sans: "'Inter', system-ui, sans-serif" },
    swatch: ['#1e0c33', '#f5c542', '#b983ff'],
  },
  crystal: {
    labelKey: 'theme.names.crystal', label: 'Liquid Crystal', emoji: '💎', scheme: 'light', group: 'signature', manualOnly: true,
    neutral: [222, 0.02], accent: [220, 1.25],
    surface: {
      bg: '0.925 0.032 220',
      deep: '0.875 0.045 224',
      panel: '0.965 0.012 222',
      border: '0.82 0.035 222',
      accent: '0.39 0.18 222',
      accentHover: '0.34 0.195 222',
      accent2: '0.40 0.135 190',
      ink: '0.995 0.003 220',
      paper: '0.10 0.025 225',
      shadow: '0.35 0.08 230',
    },
    alpha: { panel: 0.68, bg: 0.60 },
    font: { display: "'Space Grotesk', 'Inter', sans-serif", sans: "'Inter', system-ui, sans-serif" },
    swatch: ['#cceeff', '#0284c7', '#14b8a6'],
  },
  obsidian: {
    labelKey: 'theme.names.obsidian', label: 'Obsidian Fluid', emoji: '🌑', scheme: 'dark', group: 'signature', manualOnly: true,
    neutral: [230, 0.016], accent: [192, 1.3],
    surface: {
      bg: '0.082 0.014 235',
      deep: '0.048 0.01 235',
      panel: '0.115 0.022 232',
      border: '0.25 0.045 215',
      accent: '0.79 0.165 192',
      accentHover: '0.86 0.145 188',
      accent2: '0.58 0.16 250',
      ink: '0.04 0.008 235',
      paper: '0.99 0.006 215',
      shadow: '0.01 0.015 235',
    },
    alpha: { panel: 0.65, bg: 0.70 },
    font: { display: "'Space Grotesk', 'Inter', sans-serif", sans: "'Inter', system-ui, sans-serif" },
    swatch: ['#07090d', '#2ad4e0', '#4f6cf0'],
  },
  christmas: {
    labelKey: 'theme.names.christmas', label: 'Christmas', emoji: '🎄', scheme: 'dark', group: 'seasonal', manualOnly: true,
    neutral: [158, 0.036], accent: [22, 1.22],
    surface: {
      bg: '0.138 0.030 158',
      deep: '0.102 0.024 160',
      panel: '0.178 0.048 158',
      border: '0.35 0.072 154',
      accent: '0.64 0.21 22',
      accentHover: '0.71 0.195 25',
      accent2: '0.82 0.145 84',
      ink: '0.075 0.018 158',
      paper: '0.988 0.010 90',
      shadow: '0.035 0.025 162',
    },
    alpha: { panel: 0.90, bg: 1 },
    font: { display: "'Inter', system-ui, sans-serif", sans: "'Inter', system-ui, sans-serif" },
    swatch: ['#0f2219', '#e04646', '#ecc15b'],
  },
  halloween: {
    labelKey: 'theme.names.halloween', label: 'Halloween', emoji: '🎃', scheme: 'dark', group: 'seasonal', manualOnly: true,
    neutral: [292, 0.036], accent: [44, 1.25],
    surface: {
      bg: '0.125 0.032 294',
      deep: '0.092 0.026 296',
      panel: '0.165 0.044 292',
      border: '0.36 0.088 296',
      accent: '0.73 0.195 44',
      accentHover: '0.80 0.18 48',
      accent2: '0.72 0.19 306',
      ink: '0.068 0.018 294',
      paper: '0.985 0.014 68',
      shadow: '0.03 0.025 294',
    },
    alpha: { panel: 0.90, bg: 1 },
    font: { display: "'Cinzel', serif", sans: "'Inter', system-ui, sans-serif" },
    swatch: ['#171022', '#f97316', '#a855f7'],
  },
  cny: {
    labelKey: 'theme.names.cny', label: 'Chinese New Year', emoji: '🧧', scheme: 'dark', group: 'seasonal', manualOnly: true,
    neutral: [22, 0.056], accent: [86, 1.3],
    surface: {
      bg: '0.165 0.075 22',
      deep: '0.125 0.062 20',
      panel: '0.225 0.105 24',
      border: '0.64 0.135 84',
      accent: '0.84 0.16 88',
      accentHover: '0.91 0.14 92',
      accent2: '0.95 0.065 92',
      ink: '0.08 0.028 20',
      paper: '0.988 0.018 86',
      shadow: '0.04 0.035 18',
    },
    alpha: { panel: 0.91, bg: 1 },
    font: { display: "'Cinzel', serif", sans: "'Inter', system-ui, sans-serif" },
    swatch: ['#591010', '#f5c542', '#e03e2d'],
  },
};

export const THEME_GROUPS = [
  {
    id: 'scenario',
    labelKey: 'theme.groups.scenario',
    defaultLabel: 'Scenarios',
    themeIds: ['ember', 'nebula', 'neon', 'brass', 'crimson', 'containment', 'wasteland', 'daylight'],
  },
  {
    id: 'signature',
    labelKey: 'theme.groups.signature',
    defaultLabel: 'Signature',
    themeIds: ['crystal', 'obsidian', 'sakura', 'sakura_night', 'midas', 'royal_purple'],
  },
  {
    id: 'seasonal',
    labelKey: 'theme.groups.seasonal',
    defaultLabel: 'Seasonal',
    themeIds: ['halloween', 'christmas', 'cny'],
  },
];

export const DEFAULT_THEME = 'ember';
export const THEME_IDS = Object.keys(THEMES);
export const LEGACY_THEME_ALIASES = { aero: 'crystal' };
export const resolveThemeAlias = (id) => LEGACY_THEME_ALIASES[id] || id;

/** Build the CSS custom property map for a single theme. */
export function buildThemeVars(id) {
  const t = THEMES[id];
  const light = t.scheme === 'light';
  const vars = {};
  const [nh, nc] = t.neutral;
  const [ah, af] = t.accent;
  for (const s of SHADES) {
    // Light schemes use dedicated ink lightness for readable text while keeping airy surface shades.
    const src = light ? 1000 - s : s;
    const nL = light ? LIGHT_NEUTRAL_L[s] : NEUTRAL_L[src];
    const aL = light ? LIGHT_ACCENT_L[s] : ACCENT_L[src];
    vars[`--g-${s}`] = `${f(nL)} ${f(nc * NEUTRAL_C[src])} ${nh}`;
    vars[`--a-${s}`] = `${f(aL)} ${f(ACCENT_C[src] * af)} ${ah}`;
  }
  const sf = t.surface;
  Object.assign(vars, {
    '--bg': sf.bg,
    '--bg-deep': sf.deep,
    '--panel': sf.panel,
    '--border': sf.border,
    '--accent': sf.accent,
    '--accent-hover': sf.accentHover,
    '--accent-2': sf.accent2,
    // `black`/`white` swap in light schemes: overlays become frosted, and
    // text on accent buttons stays legible.
    '--black': sf.ink,
    '--white': sf.paper,
    '--shadow': sf.shadow,
    '--panel-a': String(t.alpha.panel),
    '--bg-a': String(t.alpha.bg),
    '--font-display': t.font.display,
    '--font-sans': t.font.sans,
    'color-scheme': t.scheme,
  });
  return vars;
}

// Scenario → theme resolution. Ordered by specificity: the first matching
// rule wins, so hybrid scenarios (e.g. urban fantasy + horror) land on the
// most distinctive palette.
const TAG_RULES = [
  ['cyberpunk', 'neon'],
  ['space', 'nebula'],
  ['steampunk', 'brass'],
  ['post_apocalypse', 'wasteland'],
  ['urban_fantasy', 'containment'],
  ['grimdark', 'crimson'],
  ['horror', 'crimson'],
  ['gore', 'crimson'],
  ['high_school', 'daylight'],
  ['slice_of_life', 'daylight'],
  ['isekai', 'ember'],
  ['fantasy', 'ember'],
];

const KEYWORD_RULES = [
  [/cyber|neon|chrome/i, 'neon'],
  [/sci[_\s-]?fi|space|outer rim|star/i, 'nebula'],
  [/steam|brass|aether/i, 'brass'],
  [/apocalyp|fallout|wasteland|nuclear/i, 'wasteland'],
  [/anomal|incursion|urban/i, 'containment'],
  [/dark[_\s-]?fantasy|grimdark|cursed|horror|gore/i, 'crimson'],
  [/high[_\s-]?school|slice[_\s-]?of[_\s-]?life|latte|rooftop/i, 'daylight'],
  [/fantasy|isekai|myth|magic/i, 'ember'],
];

/** Pick the best theme for a session/scenario-like object. */
export function resolveScenarioTheme(source) {
  if (!source) return DEFAULT_THEME;
  const asList = (v) => (Array.isArray(v) ? v : typeof v === 'string' && v ? v.split(/[\s,|]+/) : []);
  const tags = asList(source.scenario_tags)
    .concat(asList(source.tags))
    .map((x) => String(x).toLowerCase().trim());
  for (const [tag, theme] of TAG_RULES) {
    if (tags.includes(tag)) return theme;
  }
  const hay = [source.scenario, source.scenario_key, source.key, source.scenario_display_name, source.display_name]
    .filter(Boolean)
    .join(' ');
  for (const [re, theme] of KEYWORD_RULES) {
    if (re.test(hay)) return theme;
  }
  return DEFAULT_THEME;
}

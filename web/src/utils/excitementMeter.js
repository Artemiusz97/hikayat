/**
 * Shared Excitement Meter helpers: status-key mapping, qualitative bands,
 * delta formatting, and 5-language i18n resolution.
 */

export const deriveExcitementStatusKey = (rawStatus, meter = 0) => {
  const stLow = String(rawStatus || '').trim().toLowerCase();
  if (stLow) {
    if (stLow.includes('climaxed (spent)') || stLow === 'climaxed_spent') return 'climaxed_spent';
    if (stLow.includes('climaxed (hypersensitive)') || stLow === 'climaxed_hypersensitive') return 'climaxed_hypersensitive';
    if (stLow.includes('climax reached') || stLow.includes('climax') || stLow === 'climax_reached') return 'climax_reached';
    if (stLow.includes('turned off') || stLow.includes('recoiling') || stLow === 'turned_off_recoiling') return 'turned_off_recoiling';
    if (stLow.includes('aftershocks') || stLow === 'aftershocks') return 'aftershocks';
    if (stLow.includes('cooling down') || stLow === 'cooling_down') return 'cooling_down';
    if (stLow.includes('cooled down') || stLow === 'cooled_down') return 'cooled_down';
    if (stLow.includes('lingering heat') || stLow === 'lingering_heat') return 'lingering_heat';
    if (stLow.includes('catching breath') || stLow === 'catching_breath') return 'catching_breath';
    if (stLow.includes('watching with arousal') || stLow === 'watching_with_arousal') return 'watching_with_arousal';
    if (stLow.includes('on the brink') || stLow.includes('edging') || stLow === 'on_the_brink') return 'on_the_brink';
    if (stLow.includes('deepening pleasure') || stLow === 'deepening_pleasure') return 'deepening_pleasure';
    if (stLow.includes('rising pleasure') || stLow === 'rising_pleasure') return 'rising_pleasure';
    if (stLow.includes('stirring') || stLow === 'stirring') return 'stirring';
    if (stLow.includes('maintaining rhythm') || stLow === 'maintaining_rhythm') return 'maintaining_rhythm';
    if (stLow.includes('sensual warmth') || stLow === 'sensual_warmth') return 'sensual_warmth';
    if (stLow.includes('arousal building') || stLow === 'arousal_building') return 'arousal_building';
    if (stLow.includes('warming up') || stLow === 'warming_up') return 'warming_up';
  }

  const m = Number(meter || 0);
  if (m >= 100) return 'climax_reached';
  if (m >= 75) return 'on_the_brink';
  if (m >= 50) return 'deepening_pleasure';
  if (m >= 25) return 'rising_pleasure';
  if (m > 0) return 'stirring';
  return 'warming_up';
};

export const getQualitativeBandKey = (meter = 0, climaxed = false) => {
  const m = Number(meter || 0);
  if (climaxed || m >= 100) return 'peak';
  if (m >= 75) return 'on_the_brink';
  if (m >= 50) return 'breathless';
  if (m >= 25) return 'flushed';
  return 'simmering';
};

const SPECIAL_QUALITATIVE_STATUS_KEYS = new Set([
  'turned_off_recoiling',
  'climaxed_spent',
  'climaxed_hypersensitive',
  'aftershocks',
  'cooling_down',
  'cooled_down',
]);

const DEFAULT_STATUS_FALLBACKS = {
  warming_up: 'Warming Up',
  stirring: 'Stirring',
  arousal_building: 'Arousal Building',
  rising_pleasure: 'Rising Pleasure',
  sensual_warmth: 'Sensual Warmth',
  deepening_pleasure: 'Deepening Pleasure',
  maintaining_rhythm: 'Maintaining Rhythm',
  on_the_brink: 'On the Brink',
  climax_reached: 'Climax Reached!',
  climaxed_spent: 'Climaxed (Spent)',
  climaxed_hypersensitive: 'Climaxed (Hypersensitive)',
  aftershocks: 'Trembling from Aftershocks',
  turned_off_recoiling: 'Turned Off / Recoiling',
  cooling_down: 'Cooling Down',
  cooled_down: 'Cooled Down',
  lingering_heat: 'Lingering Heat',
  catching_breath: 'Catching Breath',
  watching_with_arousal: 'Watching with Arousal',
};

const DEFAULT_BAND_FALLBACKS = {
  simmering: 'Simmering',
  flushed: 'Flushed',
  breathless: 'Breathless',
  on_the_brink: 'On the Brink',
  peak: 'Peak',
};

export const getExcitementDisplayText = ({
  statusKey = '',
  rawStatus = '',
  meter = 0,
  climaxed = false,
  mode = 'numeric',
  t,
}) => {
  const resolvedKey = statusKey || deriveExcitementStatusKey(rawStatus, meter);
  const translate = typeof t === 'function' ? t : (_k, fb) => fb;

  if (mode === 'qualitative') {
    if (SPECIAL_QUALITATIVE_STATUS_KEYS.has(resolvedKey)) {
      return translate(
        `outcomes.excitement_status.${resolvedKey}`,
        DEFAULT_STATUS_FALLBACKS[resolvedKey] || DEFAULT_BAND_FALLBACKS.simmering
      );
    }
    const bandKey = getQualitativeBandKey(meter, climaxed);
    return translate(
      `outcomes.excitement_bands.${bandKey}`,
      DEFAULT_BAND_FALLBACKS[bandKey] || 'Simmering'
    );
  }

  return translate(
    `outcomes.excitement_status.${resolvedKey}`,
    DEFAULT_STATUS_FALLBACKS[resolvedKey] ||
      String(rawStatus || '').trim() ||
      DEFAULT_BAND_FALLBACKS[getQualitativeBandKey(meter, climaxed)]
  );
};

export const formatExcitementDelta = (delta) => {
  const num = Number(delta);
  if (!Number.isFinite(num) || num === 0) return '';
  const rounded = Math.round(num);
  if (rounded === 0) return '';
  return rounded > 0 ? `+${rounded}%` : `${rounded}%`;
};

export const getLocalizedActTypeLabel = (actType, t) => {
  const norm = String(actType || '').trim().toLowerCase();
  if (!norm || norm === 'none') return '';
  if (norm === 'foreplay_nongenital') {
    return typeof t === 'function' ? t('outcomes.foreplay', 'Foreplay') : 'Foreplay';
  }
  const fallback = norm.replace(/_/g, ' ');
  return typeof t === 'function'
    ? t(`outcomes.act_types.${norm}`, fallback)
    : fallback;
};

const STAGE_CODE_TO_KEY = {
  s0: 'social',
  s1: 'soft_romance',
  s2: 'charged',
  s3: 'early_intimacy',
  s4: 'foreplay',
  s5: 'intercourse',
  s6: 'aftercare',
};

const STAGE_KEY_TO_CODE = {
  social: 'S0',
  soft_romance: 'S1',
  charged: 'S2',
  early_intimacy: 'S3',
  foreplay: 'S4',
  intercourse: 'S5',
  aftercare: 'S6',
};

const DEFAULT_STAGE_FALLBACKS = {
  soft_romance: 'Soft Romance',
  charged: 'Charged',
  early_intimacy: 'Early Intimacy',
  foreplay: 'Foreplay',
  intercourse: 'Intercourse',
  aftercare: 'Aftercare',
};

export const resolveIntimacyStageKey = (stageOrKey) => {
  const raw = String(stageOrKey || '').trim().toLowerCase();
  if (!raw || raw === 's0' || raw === 'social' || raw === 'none') return '';
  const norm = STAGE_CODE_TO_KEY[raw] || raw;
  return DEFAULT_STAGE_FALLBACKS[norm] ? norm : '';
};

export const getIntimacyStageCode = (stageOrKey, { includeSocial = false } = {}) => {
  const raw = String(stageOrKey || '').trim().toLowerCase();
  if (!raw || raw === 'none') return '';
  if (raw === 's0' || raw === 'social') return includeSocial ? 'S0' : '';
  const normKey = STAGE_CODE_TO_KEY[raw] || raw;
  return STAGE_KEY_TO_CODE[normKey] || '';
};

export const getIntimacyStageLabel = (stageKey, t) => {
  const normKey = resolveIntimacyStageKey(stageKey);
  if (!normKey) return '';
  const fallback = DEFAULT_STAGE_FALLBACKS[normKey];
  return typeof t === 'function'
    ? t(`outcomes.intimacy_stages.${normKey}`, fallback)
    : fallback;
};

export const formatIntimacyStageBadge = (
  stageOrKey,
  t,
  { showCode = false, includeSocial = false } = {}
) => {
  const raw = String(stageOrKey || '').trim().toLowerCase();
  if (!raw || raw === 'none') return '';
  const translate = typeof t === 'function' ? t : (_k, fb) => fb;
  const code = getIntimacyStageCode(raw, { includeSocial });
  let label = '';
  if (raw === 's0' || raw === 'social') {
    if (!includeSocial) return '';
    label = translate('outcomes.intimacy_stages.social', 'Social');
  } else {
    label = getIntimacyStageLabel(raw, t);
  }
  if (!label) return showCode ? code : '';
  return showCode && code ? `${code} · ${label}` : label;
};

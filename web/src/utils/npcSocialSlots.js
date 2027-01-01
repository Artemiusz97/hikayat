import { GENERAL_BODY_PREFERENCE_KEYS, formatBodyPreferenceLabel } from './anatomyOptions';

export const DISLIKE_PREFIXES = [
  'dislike', 'dislikes', 'hate', 'hates', 'fear', 'fears', 'avoid', 'avoids',
  'detest', 'detests', 'loathe', 'loathes', 'resent', 'resents', 'resist', 'resists',
  'disdain', 'disdains', 'repulsed', 'repulses', 'averse',
];

const GENERAL_BODY_PREF_SET = new Set(GENERAL_BODY_PREFERENCE_KEYS);

export const WEATHER_GROUP_KEYS = new Set([
  'sunny_clear', 'breeze_mild', 'fog_overcast', 'rain_storms', 'snow_cold',
]);

export const SEASON_KEYS = new Set(['spring', 'summer', 'autumn', 'winter']);

export const stripRedundantPreferencePrefix = (label) => {
  const s = String(label || '').trim();
  if (!s || s === '???') return s;
  const stripped = s.replace(/^(?:likes|dislikes)\s*:?\s+/i, '').trim();
  return stripped || s;
};

export const isMaskedSlotValue = (value, t) => {
  const s = String(value || '').trim();
  if (!s) return false;
  const maskedToken = t ? t('social.masked_slot', '???') : '???';
  return s === '???' || s === maskedToken;
};

export const resolveSocialSlotEntries = (
  rawEntries,
  discoveredIds,
  keyPrefix,
  t,
  { isFantasy = false } = {}
) => {
  if (!Array.isArray(rawEntries)) return [];
  const ids = Array.isArray(discoveredIds) ? discoveredIds : [];
  let discIdx = 0;
  const maskedToken = t ? t('social.masked_slot', '???') : '???';
  return rawEntries
    .map((entry) => {
      const text = typeof entry === 'string'
        ? entry.trim()
        : String(entry?.label || entry?.name || '').trim();
      if (!text) return null;
      if (isMaskedSlotValue(text, t)) {
        return { label: maskedToken, masked: true };
      }
      const canonicalId = ids[discIdx];
      discIdx += 1;
      const localized = canonicalId && t
        ? (keyPrefix === 'social.topics' && canonicalId === 'anomalies_occult' && isFantasy
            ? t('social.topics_fantasy.anomalies_occult', text)
            : t(`${keyPrefix}.${canonicalId}`, text))
        : text;
      return { label: localized, masked: false };
    })
    .filter(Boolean);
};

const appendUniqueLabels = (target, seenLower, items, { stripPrefix = false } = {}) => {
  items.forEach((raw) => {
    const base = String(raw || '').trim();
    if (!base) return;
    const label = stripPrefix ? stripRedundantPreferencePrefix(base) : base;
    if (!label) return;
    const key = label.toLowerCase();
    if (seenLower.has(key)) return;
    seenLower.add(key);
    target.push(label);
  });
};

export const resolveNpcSocialProfile = (npc, session, t) => {
  const basic = npc?.basic_info || {};
  const appearance = npc?.appearance || {};
  const rawDislikes = npc?.dislikes || basic.dislikes || [];
  const baseDislikes = rawDislikes
    .map((d) => (typeof d === 'string' ? d : (d?.dislike || d?.name || d?.label || '')))
    .filter(Boolean);

  const rawPreferences = npc?.preferences || npc?.likes || [];
  const baseDislikeLowerSet = new Set(baseDislikes.map((d) => d.toLowerCase().trim()));
  const basePreferences = rawPreferences
    .map((p) => (typeof p === 'string' ? p : (p?.preference || p?.name || p?.label || '')))
    .filter((p) => {
      if (!p) return false;
      const pLow = p.toLowerCase().trim();
      if (baseDislikeLowerSet.has(pLow)) return false;
      const firstWord = pLow.split(/\s+/)[0];
      if (DISLIKE_PREFIXES.includes(firstWord)) return false;
      return true;
    });

  const scenKey = String(session?.scenario || '').trim().toLowerCase();
  const isFantasyScenario = /(?:fantasy|isekai|arcane|magic|medieval)/.test(scenKey)
    && !/(?:anomalous|cyberpunk|sci_fi|scifi|high_school|modern|postapoc|steampunk|folklore|slice_of_life)/.test(scenKey);

  const hobbyEntries = resolveSocialSlotEntries(npc?.hobbies, npc?.discovered_hobbies, 'social.hobbies', t);
  const likedTopicEntries = resolveSocialSlotEntries(
    npc?.liked_topics,
    npc?.discovered_liked_topics,
    'social.topics',
    t,
    { isFantasy: isFantasyScenario }
  );
  const dislikedTopicEntries = resolveSocialSlotEntries(
    npc?.disliked_topics,
    npc?.discovered_disliked_topics,
    'social.topics',
    t,
    { isFantasy: isFantasyScenario }
  );

  const seasonalTastes = npc?.seasonal_tastes && typeof npc.seasonal_tastes === 'object'
    ? npc.seasonal_tastes
    : {};

  const formatWeatherValue = (keyVal, labelVal) => {
    const k = String(keyVal || '').trim().toLowerCase();
    const s = String(labelVal || '').trim();
    if (isMaskedSlotValue(k, t) || isMaskedSlotValue(s, t)) return '';
    if (k && WEATHER_GROUP_KEYS.has(k)) return t ? t(`social.weather_groups.${k}`, s || k) : (s || k);
    if (!s) return '';
    if (WEATHER_GROUP_KEYS.has(s.toLowerCase())) return t ? t(`social.weather_groups.${s.toLowerCase()}`, s) : s;
    return s;
  };

  const formatSeasonValue = (keyVal, labelVal) => {
    const k = String(keyVal || '').trim().toLowerCase();
    const s = String(labelVal || '').trim();
    if (isMaskedSlotValue(k, t) || isMaskedSlotValue(s, t)) return '';
    if (k && SEASON_KEYS.has(k)) return t ? t(`calendar.season_${k}`, s || k) : (s || k);
    if (!s) return '';
    if (SEASON_KEYS.has(s.toLowerCase())) return t ? t(`calendar.season_${s.toLowerCase()}`, s) : s;
    return s;
  };

  const formatFestivalValue = (val) => {
    const s = String(val || '').trim();
    if (!s || isMaskedSlotValue(s, t)) return '';
    return s;
  };

  const collectAxisPairs = (pluralKeys, pluralLabels, singularKey, singularLabel) => {
    if (Array.isArray(pluralKeys) || Array.isArray(pluralLabels)) {
      const kArr = Array.isArray(pluralKeys) ? pluralKeys : [];
      const lArr = Array.isArray(pluralLabels) ? pluralLabels : [];
      const len = Math.max(kArr.length, lArr.length);
      const pairs = [];
      for (let i = 0; i < len; i += 1) {
        pairs.push([kArr[i] ?? '', lArr[i] ?? '']);
      }
      return pairs;
    }
    if (singularKey || singularLabel) {
      return [[singularKey || '', singularLabel || '']];
    }
    return [];
  };

  const likedSeasonPairs = collectAxisPairs(
    seasonalTastes.liked_season_keys,
    seasonalTastes.liked_seasons,
    seasonalTastes.liked_season_key,
    seasonalTastes.liked_season
  );
  const dislikedSeasonPairs = collectAxisPairs(
    seasonalTastes.disliked_season_keys,
    seasonalTastes.disliked_seasons,
    seasonalTastes.disliked_season_key,
    seasonalTastes.disliked_season
  );
  const likedWeatherPairs = collectAxisPairs(
    seasonalTastes.liked_weather_keys,
    seasonalTastes.liked_weathers,
    seasonalTastes.liked_weather_key,
    seasonalTastes.liked_weather
  );
  const dislikedWeatherPairs = collectAxisPairs(
    seasonalTastes.disliked_weather_keys,
    seasonalTastes.disliked_weathers,
    seasonalTastes.disliked_weather_key,
    seasonalTastes.disliked_weather
  );

  const countMaskedPairs = (pairs) =>
    pairs.filter(([kVal, lVal]) => isMaskedSlotValue(kVal, t) || isMaskedSlotValue(lVal, t)).length;

  const maskedSeasonalCount =
    countMaskedPairs(likedSeasonPairs)
    + countMaskedPairs(dislikedSeasonPairs)
    + countMaskedPairs(likedWeatherPairs)
    + countMaskedPairs(dislikedWeatherPairs)
    + (isMaskedSlotValue(seasonalTastes.favorite_festival_title || seasonalTastes.favorite_festival, t) ? 1 : 0);

  const maskedTopicCount = [...likedTopicEntries, ...dislikedTopicEntries].filter((e) => e.masked).length;

  const generalBodyLikes = (Array.isArray(appearance.body_likes) ? appearance.body_likes : [])
    .map((k) => String(k || '').trim().toLowerCase())
    .filter((k) => GENERAL_BODY_PREF_SET.has(k));
  const generalBodyDislikes = (Array.isArray(appearance.body_dislikes) ? appearance.body_dislikes : [])
    .map((k) => String(k || '').trim().toLowerCase())
    .filter((k) => GENERAL_BODY_PREF_SET.has(k));

  const addRawAndLocalized = (targetSet, rawVal, locVal) => {
    const rClean = stripRedundantPreferencePrefix(rawVal).toLowerCase();
    if (rClean && !isMaskedSlotValue(rClean, t)) targetSet.add(rClean);
    const lClean = stripRedundantPreferencePrefix(locVal).toLowerCase();
    if (lClean && !isMaskedSlotValue(lClean, t)) targetSet.add(lClean);
  };

  const rawFoldedPrefSet = new Set();
  (Array.isArray(npc?.liked_topics) ? npc.liked_topics : []).forEach((v) => {
    const s = String(v || '').trim();
    if (s && !isMaskedSlotValue(s, t)) rawFoldedPrefSet.add(s.toLowerCase());
  });
  (Array.isArray(npc?.discovered_liked_topics) ? npc.discovered_liked_topics : []).forEach((tid) => {
    const id = String(tid || '').trim().toLowerCase();
    if (!id || !t) return;
    const stdLbl = String(t(`social.topics.${id}`, '') || '').trim();
    if (stdLbl) rawFoldedPrefSet.add(stdLbl.toLowerCase());
    if (id === 'anomalies_occult') {
      const fanLbl = String(t('social.topics_fantasy.anomalies_occult', '') || '').trim();
      if (fanLbl) rawFoldedPrefSet.add(fanLbl.toLowerCase());
    }
  });
  const likedSeasonLabels = likedSeasonPairs.map(([kVal, lVal]) => {
    const loc = formatSeasonValue(kVal, lVal);
    addRawAndLocalized(rawFoldedPrefSet, lVal, loc);
    return loc;
  }).filter(Boolean);
  const likedWeatherLabels = likedWeatherPairs.map(([kVal, lVal]) => {
    const loc = formatWeatherValue(kVal, lVal);
    addRawAndLocalized(rawFoldedPrefSet, lVal, loc);
    return loc;
  }).filter(Boolean);
  const likedBodyPrefLabels = generalBodyLikes.map((k) => {
    const enLbl = formatBodyPreferenceLabel(k, null);
    const locLbl = formatBodyPreferenceLabel(k, t);
    addRawAndLocalized(rawFoldedPrefSet, enLbl, locLbl);
    return locLbl;
  }).filter(Boolean);

  const rawFoldedDislikeSet = new Set();
  (Array.isArray(npc?.disliked_topics) ? npc.disliked_topics : []).forEach((v) => {
    const s = String(v || '').trim();
    if (s && !isMaskedSlotValue(s, t)) rawFoldedDislikeSet.add(s.toLowerCase());
  });
  (Array.isArray(npc?.discovered_disliked_topics) ? npc.discovered_disliked_topics : []).forEach((tid) => {
    const id = String(tid || '').trim().toLowerCase();
    if (!id || !t) return;
    const stdLbl = String(t(`social.topics.${id}`, '') || '').trim();
    if (stdLbl) rawFoldedDislikeSet.add(stdLbl.toLowerCase());
    if (id === 'anomalies_occult') {
      const fanLbl = String(t('social.topics_fantasy.anomalies_occult', '') || '').trim();
      if (fanLbl) rawFoldedDislikeSet.add(fanLbl.toLowerCase());
    }
  });
  const dislikedSeasonLabels = dislikedSeasonPairs.map(([kVal, lVal]) => {
    const loc = formatSeasonValue(kVal, lVal);
    addRawAndLocalized(rawFoldedDislikeSet, lVal, loc);
    return loc;
  }).filter(Boolean);
  const dislikedWeatherLabels = dislikedWeatherPairs.map(([kVal, lVal]) => {
    const loc = formatWeatherValue(kVal, lVal);
    addRawAndLocalized(rawFoldedDislikeSet, lVal, loc);
    return loc;
  }).filter(Boolean);
  const dislikedBodyPrefLabels = generalBodyDislikes.map((k) => {
    const enLbl = formatBodyPreferenceLabel(k, null);
    const locLbl = formatBodyPreferenceLabel(k, t);
    addRawAndLocalized(rawFoldedDislikeSet, enLbl, locLbl);
    return locLbl;
  }).filter(Boolean);

  const preferences = [];
  const prefSeen = new Set();
  appendUniqueLabels(
    preferences,
    prefSeen,
    basePreferences.filter((p) => {
      const pClean = stripRedundantPreferencePrefix(p).toLowerCase();
      return !rawFoldedPrefSet.has(String(p || '').trim().toLowerCase()) && !rawFoldedPrefSet.has(pClean);
    }),
    { stripPrefix: true }
  );
  appendUniqueLabels(preferences, prefSeen, likedTopicEntries.filter((e) => !e.masked).map((e) => e.label));
  appendUniqueLabels(preferences, prefSeen, [
    ...likedSeasonLabels,
    ...likedWeatherLabels,
    formatFestivalValue(seasonalTastes.favorite_festival_title || seasonalTastes.favorite_festival),
    ...likedBodyPrefLabels,
  ]);

  const dislikes = [];
  const dislikeSeen = new Set();
  appendUniqueLabels(
    dislikes,
    dislikeSeen,
    baseDislikes.filter((d) => {
      const dClean = stripRedundantPreferencePrefix(d).toLowerCase();
      return !rawFoldedDislikeSet.has(String(d || '').trim().toLowerCase()) && !rawFoldedDislikeSet.has(dClean);
    }),
    { stripPrefix: true }
  );
  appendUniqueLabels(dislikes, dislikeSeen, dislikedTopicEntries.filter((e) => !e.masked).map((e) => e.label));
  appendUniqueLabels(dislikes, dislikeSeen, [
    ...dislikedSeasonLabels,
    ...dislikedWeatherLabels,
    ...dislikedBodyPrefLabels,
  ]);

  const hasSocialProfileSlots = Boolean(
    hobbyEntries.length > 0 || maskedTopicCount > 0 || maskedSeasonalCount > 0
  );

  return {
    hobbyEntries,
    preferences,
    dislikes,
    maskedTopicCount,
    maskedSeasonalCount,
    hasSocialProfileSlots,
  };
};

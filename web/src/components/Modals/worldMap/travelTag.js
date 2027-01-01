/**
 * Localizes backend-emitted World Atlas travel ETA tag strings without breaking wire compatibility.
 */
export function formatLocalizedTravelTag(rawTag, t) {
  const clean = String(rawTag || '').trim();
  if (!clean) return '';
  const low = clean.toLowerCase();
  if (low === 'here') return '';

  const transitPrefixRe = /^transit\s*[•·-]\s*/i;
  const hasTransitPrefix = transitPrefixRe.test(clean);
  const body = hasTransitPrefix ? clean.replace(transitPrefixRe, '').trim() : clean;
  const bodyLow = body.toLowerCase();

  let localized = body;
  const etaMatch = body.match(/^(~?\d+h(?:\s*\d+m)?|~?\d+m)\s+(walk|transit|trek)$/i);
  if (etaMatch) {
    const duration = etaMatch[1];
    const mode = etaMatch[2].toLowerCase();
    if (mode === 'walk') {
      localized = t('atlas.eta_walk', { duration, defaultValue: `${duration} walk` });
    } else if (mode === 'transit') {
      localized = t('atlas.eta_transit', { duration, defaultValue: `${duration} transit` });
    } else {
      localized = t('atlas.eta_trek', { duration, defaultValue: `${duration} trek` });
    }
  } else if (bodyLow === 'cross-region travel' || bodyLow === 'inter-zone travel') {
    localized = t('atlas.cross_region_travel', 'Cross-Region Travel');
  } else if (bodyLow === 'instant local') {
    localized = t('atlas.instant_local', 'Instant Local');
  } else if (bodyLow === 'travel') {
    localized = t('atlas.travel', 'Travel');
  } else if (bodyLow === 'here') {
    return '';
  }

  if (hasTransitPrefix) {
    return t('atlas.eta_transit_prefix', {
      eta: localized,
      defaultValue: `Transit • ${localized}`,
    });
  }
  return localized;
}

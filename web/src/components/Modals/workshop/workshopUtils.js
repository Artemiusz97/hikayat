import { formatScenarioCurrency } from '../../../utils/currency';
import {
  INT_PCT_STAT_KEYS,
  RATIO_PCT_STAT_KEYS,
  resolveAffixLabel,
  resolveElementLabel,
  resolveModLabel,
} from '../../../utils/equipmentLabels';

export function formatAffixChip(affix, t, scenario) {
  if (!affix || typeof affix !== 'object') return '';
  if (typeof affix.label === 'string' && affix.label.trim() && affix.value === undefined) {
    return affix.label.trim();
  }
  const key = String(affix.key || '').trim().toLowerCase();
  if (!key) return typeof affix.label === 'string' ? affix.label.trim() : '';
  const rawVal = affix.value;
  if (key.endsWith('_convert')) {
    const elem = key.slice(0, -'_convert'.length);
    const num = Number(rawVal);
    if (!Number.isFinite(num)) return resolveAffixLabel(t, key, scenario);
    const pct = Math.abs(num) <= 1 ? Math.round(num * 100) : Math.round(num);
    return `${pct}% ${resolveElementLabel(t, elem, scenario)}`;
  }
  const label = resolveAffixLabel(t, key, scenario);
  if (typeof rawVal === 'number' && Number.isFinite(rawVal)) {
    if (key === 'status_duration') {
      return `${label} ${rawVal > 0 ? `+${Math.round(rawVal)}` : Math.round(rawVal)}t`;
    }
    const isPct =
      Boolean(affix.is_pct) ||
      RATIO_PCT_STAT_KEYS.has(key) ||
      INT_PCT_STAT_KEYS.has(key) ||
      key.endsWith('_ward') ||
      key.endsWith('_res');
    if (isPct) {
      const pct =
        RATIO_PCT_STAT_KEYS.has(key) || Math.abs(rawVal) < 1
          ? Math.round(rawVal * 100)
          : Math.round(rawVal);
      return `${label} ${pct > 0 ? `+${pct}` : pct}%`;
    }
    return `${label} ${rawVal > 0 ? `+${rawVal}` : rawVal}`;
  }
  return label;
}

export function formatWarningMessage(code, t, modsToStrip, refundCredit, scenario) {
  if (code === 'mods_will_be_stripped') {
    const base = t(
      'workshop.warnings.mods_will_be_stripped',
      'Awakening this item strips installed mods and credits 50% of paid mod cost.'
    );
    const names = (Array.isArray(modsToStrip) ? modsToStrip : [])
      .map((m) => resolveModLabel(t, m))
      .filter(Boolean)
      .join(', ');
    const creditText =
      Number(refundCredit || 0) > 0
        ? ` (+${formatScenarioCurrency(refundCredit, scenario)})`
        : '';
    return names ? `${base} [${names}]${creditText}` : `${base}${creditText}`;
  }
  if (code === 'mod_refund_exceeds_fee') {
    return t(
      'workshop.warnings.mod_refund_exceeds_fee',
      'Mod refund credit exceeds the awakening fee; upgrade cost is capped at 0.'
    );
  }
  if (code === 'legacy_affixes_will_reroll') {
    return t(
      'workshop.warnings.legacy_affixes_will_reroll',
      'Legacy enchantment affixes will be rerolled cleanly on re-attunement.'
    );
  }
  return String(code || '').replace(/_/g, ' ');
}

export function resolveLiveActionFeeAndWarnings(actObj, chosenCandidate, item, discountPct = 0) {
  if (!actObj || !actObj.available) {
    return { cost: 0, warnings: [], modsToStrip: [], modRefundCredit: 0 };
  }
  const up = actObj.upgrade_preview && typeof actObj.upgrade_preview === 'object' ? actObj.upgrade_preview : {};
  const baseWarnings = Array.from(
    new Set([
      ...(Array.isArray(actObj.warnings) ? actObj.warnings : []),
      ...(Array.isArray(up.warnings) ? up.warnings : []),
    ])
  );
  const baseModsToStrip =
    Array.isArray(actObj.mods_to_strip) && actObj.mods_to_strip.length > 0
      ? actObj.mods_to_strip
      : Array.isArray(up.mods_to_strip)
        ? up.mods_to_strip
        : [];
  const serverRefund = Number(actObj.mod_refund_credit ?? up.mod_refund_credit ?? 0);
  const serverHasStrip = serverRefund > 0 || baseWarnings.includes('mods_will_be_stripped');

  if (!chosenCandidate) {
    return {
      cost: Number(actObj.cost || 0),
      warnings: baseWarnings,
      modsToStrip: baseModsToStrip,
      modRefundCredit: serverRefund,
    };
  }

  const candStrip = Boolean(chosenCandidate.strip_on_convert);
  const candRefund = Number(chosenCandidate.mod_refund_credit || 0);
  if (candStrip === serverHasStrip) {
    return {
      cost: Number(actObj.cost || 0),
      warnings: baseWarnings,
      modsToStrip: baseModsToStrip,
      modRefundCredit: candStrip ? candRefund || serverRefund : 0,
    };
  }

  let grossCost = Number(actObj.cost || 0);
  if (serverHasStrip) {
    if (baseWarnings.includes('mod_refund_exceeds_fee') && actObj.raw_cost !== undefined && actObj.raw_cost !== null) {
      const factor = Math.max(0, 1 - Number(discountPct || 0) / 100);
      grossCost = Math.max(1, Math.round(Number(actObj.raw_cost) * factor));
    } else {
      grossCost = Number(actObj.cost || 0) + serverRefund;
    }
  }

  const installedMods = Array.isArray(item?.mod_slots?.installed) ? item.mod_slots.installed : [];
  const convMods = installedMods.filter(
    (m) =>
      Boolean(m?.is_conversion_mod) ||
      Object.keys(m?.deltas || {}).some((k) => String(k).toLowerCase().endsWith('_convert'))
  );

  if (candStrip) {
    const net = grossCost - candRefund;
    const nextWarnings = baseWarnings.filter(
      (w) => w !== 'mods_will_be_stripped' && w !== 'mod_refund_exceeds_fee'
    );
    nextWarnings.push('mods_will_be_stripped');
    if (net < 0) nextWarnings.push('mod_refund_exceeds_fee');
    return {
      cost: Math.max(0, net),
      warnings: nextWarnings,
      modsToStrip: baseModsToStrip.length > 0 ? baseModsToStrip : convMods,
      modRefundCredit: candRefund,
    };
  }

  return {
    cost: Math.max(0, grossCost),
    warnings: baseWarnings.filter((w) => w !== 'mods_will_be_stripped' && w !== 'mod_refund_exceeds_fee'),
    modsToStrip: [],
    modRefundCredit: 0,
  };
}

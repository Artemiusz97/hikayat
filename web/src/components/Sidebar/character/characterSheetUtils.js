import {
  BookOpen,
  Coffee,
  Cpu,
  Droplets,
  Flame,
  FlaskConical,
  Snowflake,
  Sparkles,
  Utensils,
  Wrench,
  Zap,
} from 'lucide-react';
import {
  GROUPED_WARD_CLUSTERS,
  formatSignaturePassiveSummary,
  formatStatKeyHumanLabel,
  resolveCanonicalElement,
  resolveElementLabel,
  resolveGroupedWardLabel,
} from '../../../utils/equipmentLabels';
import { extractGearPassivesAndCurse, parseItemEffectJson } from './equipmentHelpers';
import {
  formatAssetTexture,
  normalizeAssetTextureClient,
  stripTextureFromSizeClient,
} from '../../../utils/anatomyOptions';

export const ADULT_AGE_GROUP_SET = new Set(['young_adult', 'adult', 'middle_aged', 'elder']);

export function parseSkillProgressObj(character) {
  const raw = character?.skill_progress;
  if (raw && typeof raw === 'object' && !Array.isArray(raw)) return raw;
  if (typeof raw === 'string' && raw.trim()) {
    try {
      const parsed = JSON.parse(raw);
      if (parsed && typeof parsed === 'object') return parsed;
    } catch {
      return {};
    }
  }
  return {};
}

export function canCharacterReattuneLegacyAether(character, isAnomalous, reattuneDoneLocal = false) {
  if (reattuneDoneLocal) return false;
  const attrLow = String(character?.attribute || '').trim().toLowerCase();
  if (character?.can_reattune_legacy_aether === false) return false;
  if (character?.can_reattune_legacy_aether === true) {
    return !attrLow || attrLow === 'aether';
  }
  const prog = parseSkillProgressObj(character);
  return isAnomalous && attrLow === 'aether' && !prog.legacy_aether_reattuned;
}

export const getScenarioSkillsMeta = (scenarioKey) => {
  const key = String(scenarioKey || 'fantasy').trim().toLowerCase();
  if (key.includes('anomalous')) {
    return {
      labelKey: 'character.skills_abilities',
      defaultLabel: 'Abilities',
      shortLabelKey: 'character.skills_abilities',
      shortDefaultLabel: 'Abilities',
      icon: Zap,
    };
  }
  if (key.includes('cyberpunk')) {
    return {
      labelKey: 'character.skills_cyberware',
      defaultLabel: 'Cyberware & Skills',
      shortLabelKey: 'character.tab_skills_short',
      shortDefaultLabel: 'Skills',
      icon: Cpu,
    };
  }
  if (key.includes('sci_fi') || key.includes('scifi')) {
    return {
      labelKey: 'character.skills_tech',
      defaultLabel: 'Tech & Skills',
      shortLabelKey: 'character.tab_skills_short',
      shortDefaultLabel: 'Skills',
      icon: Cpu,
    };
  }
  if (key.includes('steampunk')) {
    return {
      labelKey: 'character.skills_gadgets',
      defaultLabel: 'Gadgets & Skills',
      shortLabelKey: 'character.tab_skills_short',
      shortDefaultLabel: 'Skills',
      icon: Wrench,
    };
  }
  if (key.includes('post_apocalypse') || key.includes('postapoc')) {
    return {
      labelKey: 'character.skills_perks',
      defaultLabel: 'Survival Skills',
      shortLabelKey: 'character.tab_skills_short',
      shortDefaultLabel: 'Skills',
      icon: Zap,
    };
  }
  if (key.includes('high_school') || key.includes('highschool') || key.includes('slice_of_life')) {
    return {
      labelKey: 'character.skills_generic',
      defaultLabel: 'Skills',
      shortLabelKey: 'character.tab_skills_short',
      shortDefaultLabel: 'Skills',
      icon: Zap,
    };
  }
  return {
    labelKey: 'character.grimoire',
    defaultLabel: 'Grimoire',
    shortLabelKey: 'character.grimoire',
    shortDefaultLabel: 'Grimoire',
    icon: BookOpen,
  };
};

export const parseStatusEffectsList = (rawStatusEffects) => {
  let statusList = [];
  if (Array.isArray(rawStatusEffects)) {
    statusList = rawStatusEffects;
  } else if (typeof rawStatusEffects === 'string' && rawStatusEffects.trim()) {
    try {
      statusList = JSON.parse(rawStatusEffects);
    } catch {
      statusList = rawStatusEffects.split(',').map((s) => s.trim()).filter(Boolean);
    }
  }
  if (!Array.isArray(statusList)) return [];
  return statusList.filter((s) => {
    const str = typeof s === 'string' ? s.trim() : (s?.name || '').trim();
    return str && !['[]', '{}', '""', "''", 'none', 'null'].includes(str.toLowerCase());
  });
};

export const parseAndTranslateStatus = (effect, t) => {
  let effName = typeof effect === 'string' ? effect : (effect?.name || 'Effect');
  const rawRem = typeof effect === 'object' && effect !== null
    ? (effect.remaining_duration ?? effect.duration ?? null)
    : null;
  let duration = rawRem !== null && rawRem !== undefined && Number(rawRem) > 0 ? Number(rawRem) : null;
  let durationUnit = typeof effect === 'object' && effect?.duration_type === 'minutes' ? 'm' : 't';
  const stacks = typeof effect === 'object' && effect !== null
    ? Math.max(1, Number(effect.intensity_stacks || effect.stacks || 1))
    : 1;

  const match = typeof effName === 'string' ? effName.match(/^(.*?)\s*\[(\d+)\s*(min|m|turns?|t)\]$/i) : null;
  if (match) {
    effName = match[1].trim();
    duration = Number(match[2]);
    durationUnit = match[3].toLowerCase().startsWith('m') ? 'm' : 't';
  }

  let modifierTag = null;
  let bareStatLabel = null;
  if (typeof effName === 'string') {
    const statMatch = effName.match(/^(.+?)\s*\[([+-]\d+%?\s+[A-Za-z_]+)\]$/);
    if (statMatch) {
      effName = statMatch[1].trim();
      modifierTag = statMatch[2].trim();
    } else {
      const bareMatch = effName.match(/^\[([+-]\d+%?\s+[A-Za-z_]+)\]$/);
      if (bareMatch) {
        bareStatLabel = bareMatch[1].trim();
        effName = bareStatLabel;
      }
    }
  }

  const translateBase = (rawPart) => {
    const pk = rawPart.trim().toLowerCase().replace(/[\s-]+/g, '_');
    return t(`conditions.${pk}`, rawPart.trim());
  };

  let displayLabel = bareStatLabel
    ? bareStatLabel
    : effName.includes(' & ')
      ? effName.split(' & ').map(translateBase).join(' & ')
      : translateBase(effName);

  if (modifierTag) {
    displayLabel = `${displayLabel} (${modifierTag})`;
  }

  const stackSuffix = stacks > 1 ? ` x${stacks}` : '';
  const formattedText = duration !== null && duration > 0
    ? `${displayLabel}${stackSuffix} [${duration}${durationUnit}]`
    : `${displayLabel}${stackSuffix}`;

  return { effName, displayLabel, duration, durationUnit, stacks, formattedText };
};

export const formatTitle = (str) => {
  if (!str) return '';
  return String(str).replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
};

export const formatFusedAsset = (sizeStr, texStr, isMale = false, t = null) => {
  const s = String(sizeStr || (isMale ? 'Average' : 'Modest B-Cup')).replace(/^[()]+|[()]+$/g, '').trim();
  const normTex = normalizeAssetTextureClient(texStr, isMale);
  const texTranslated = normTex ? formatAssetTexture(normTex, isMale, t) : '';
  const baseSize = stripTextureFromSizeClient(s, isMale) || s;

  const bareFemale = { flat: 'AA-Cup', small: 'B-Cup', average: 'C-Cup', large: 'D-Cup', huge: 'E-Cup' };
  const bareMale = { flat: 'Tiny', small: 'Compact', average: 'Average', large: 'Large', huge: 'Huge' };
  const sLow = baseSize.toLowerCase().trim();
  const normalizedBase = !isMale && bareFemale[sLow]
    ? bareFemale[sLow]
    : isMale && bareMale[sLow]
      ? bareMale[sLow]
      : baseSize;

  const bKey = normalizedBase.toLowerCase().replace(/[\s-]+/g, '_');
  const bTranslated = t ? t(`anatomy.${bKey}`, normalizedBase) : normalizedBase;

  if (!texTranslated) return formatTitle(bTranslated);

  if (!isMale) {
    const cupMatch = normalizedBase.match(/\b([A-Ha-h]+(?:\+)?-Cup)\b/i);
    if (cupMatch) {
      const cupPart = cupMatch[1].toUpperCase().replace(/-CUP$/, '-Cup');
      return `${formatTitle(texTranslated)} ${cupPart}`;
    }
    const redundant = ['generous', 'voluptuous', 'modest', 'petite', 'heavy', 'bountiful', 'shapely', 'toned', 'firm', 'soft', 'full', 'small', 'large', 'average'];
    const filtered = normalizedBase.split(/\s+/).filter((w) => !redundant.includes(w.toLowerCase())).join(' ').trim();
    if (filtered) return `${formatTitle(texTranslated)} ${formatTitle(filtered)}`;
    return `${formatTitle(texTranslated)} ${formatTitle(bTranslated)}`;
  }

  const inchMatch = normalizedBase.match(/(\d+(?:\.\d+)?\s*(?:"|inch(?:es)?))/i);
  if (inchMatch) {
    let inchPart = inchMatch[1].trim();
    if (/inch/i.test(inchPart)) {
      const num = (inchPart.match(/\d+(?:\.\d+)?/) || [])[0];
      inchPart = `${num}"`;
    }
    return `${formatTitle(texTranslated)} ${inchPart}`;
  }
  const redundant = ['thick', 'long', 'massive', 'compact', 'slender', 'sturdy', 'dense', 'toned', 'formidable', 'large', 'huge', 'small'];
  const filtered = normalizedBase.split(/\s+/).filter((w) => !redundant.includes(w.toLowerCase())).join(' ').trim();
  if (filtered) return `${formatTitle(texTranslated)} ${formatTitle(filtered)}`;
  return `${formatTitle(texTranslated)} ${formatTitle(bTranslated)}`;
};

export const WARD_CHIP_STYLES = {
  thermal_ward: 'bg-cyan-950/65 text-cyan-200 border-cyan-700/60',
  storm_ward: 'bg-amber-950/65 text-amber-200 border-amber-700/60',
  terra_ward: 'bg-emerald-950/65 text-emerald-200 border-emerald-700/60',
  hazard_ward: 'bg-emerald-950/65 text-emerald-200 border-emerald-700/60',
  astral_ward: 'bg-violet-950/65 text-violet-200 border-violet-700/60',
};

export const BUILDCRAFT_STAT_SPECS = [
  { key: 'crit_damage', labelKey: 'affixes.crit_damage', fallback: 'Crit Damage', kind: 'ratio' },
  { key: 'execute_bonus', labelKey: 'affixes.execute_bonus', fallback: 'Execute Bonus', kind: 'ratio' },
  { key: 'counter_thorns', labelKey: 'affixes.counter_thorns', fallback: 'Counter Thorns', kind: 'ratio' },
  { key: 'riposte_chance', labelKey: 'affixes.riposte_chance', fallback: 'Riposte Chance', kind: 'ratio' },
  { key: 'bleed_chance', labelKey: 'affixes.bleed_chance', fallback: 'Bleed Chance', kind: 'ratio' },
  { key: 'hp_on_kill', labelKey: 'affixes.hp_on_kill', fallback: 'HP on Kill', kind: 'int' },
  { key: 'mp_on_kill', labelKey: 'affixes.mp_on_kill', fallback: 'MP on Kill', kind: 'int' },
  { key: 'mp_on_hit', labelKey: 'affixes.mp_on_hit', fallback: 'MP on Hit', kind: 'int' },
  { key: 'guard_bonus', labelKey: 'affixes.guard_bonus', fallback: 'Guard Bonus', kind: 'int' },
  { key: 'first_strike_crit', labelKey: 'affixes.first_strike_crit', fallback: 'First-Strike Crit', kind: 'int_pct' },
  { key: 'status_duration', labelKey: 'affixes.status_duration', fallback: 'Status Duration', kind: 'turns' },
];

export const buildBuildcraftStatsRows = (ca, t) => {
  const safeCa = ca && typeof ca === 'object' ? ca : {};
  const rows = [];
  for (const spec of BUILDCRAFT_STAT_SPECS) {
    const raw = Number(safeCa[spec.key] ?? 0);
    if (!Number.isFinite(raw) || raw === 0) continue;
    let display;
    if (spec.kind === 'ratio') {
      const pct = Math.abs(raw) <= 1 ? Math.round(raw * 100) : Math.round(raw);
      if (pct === 0) continue;
      display = pct > 0 ? `+${pct}%` : `${pct}%`;
    } else if (spec.kind === 'int_pct') {
      const rounded = Math.round(raw);
      if (rounded === 0) continue;
      display = rounded > 0 ? `+${rounded}%` : `${rounded}%`;
    } else if (spec.kind === 'turns') {
      const rounded = Math.round(raw);
      if (rounded === 0) continue;
      display = rounded > 0 ? `+${rounded}t` : `${rounded}t`;
    } else {
      const rounded = Math.round(raw);
      if (rounded === 0) continue;
      display = rounded > 0 ? `+${rounded}` : `${rounded}`;
    }
    rows.push({
      key: spec.key,
      label: t(spec.labelKey, spec.fallback),
      display,
    });
  }
  return rows;
};

export const CANONICAL_RES_DISPLAY_ORDER = [
  'fire',
  'water',
  'wind',
  'earth',
  'ice',
  'electric',
  'bio',
  'arcane',
  'aether',
  'holy',
  'dark',
  'psychic',
  'energy',
  'physical',
];

export const STATUS_RES_DISPLAY_ORDER = ['stun_res', 'knockdown_res', 'hazard_res'];

export const buildWardsAndPassivesModel = (character, ca, t, scenarioKey) => {
  const safeCa = ca && typeof ca === 'object' ? ca : {};
  const equippedItems = Array.isArray(character?.equipment)
    ? character.equipment.filter((itm) => itm && typeof itm === 'object')
    : character?.equipment && typeof character.equipment === 'object'
      ? Object.values(character.equipment).filter((itm) => itm && typeof itm === 'object')
      : [];

  const wardTotals = {};
  const hasExplicitGroupedWards =
    safeCa.grouped_wards &&
    typeof safeCa.grouped_wards === 'object' &&
    !Array.isArray(safeCa.grouped_wards) &&
    Object.keys(safeCa.grouped_wards).length > 0;

  if (hasExplicitGroupedWards) {
    for (const wk of Object.keys(GROUPED_WARD_CLUSTERS)) {
      const val = Math.round(Number(safeCa.grouped_wards[wk] || 0) || 0);
      if (val !== 0) wardTotals[wk] = val;
    }
  } else {
    for (const item of equippedItems) {
      const parsed = parseItemEffectJson(item.effect) || {};
      const itemWards =
        (item.grouped_wards && typeof item.grouped_wards === 'object' ? item.grouped_wards : null) ||
        (item.inspect_data?.grouped_wards && typeof item.inspect_data.grouped_wards === 'object'
          ? item.inspect_data.grouped_wards
          : null) ||
        (item.metadata?.grouped_wards && typeof item.metadata.grouped_wards === 'object'
          ? item.metadata.grouped_wards
          : null) ||
        {};
      const statMods = {
        ...(parsed.stat_modifiers && typeof parsed.stat_modifiers === 'object' ? parsed.stat_modifiers : {}),
        ...(item.metadata?.stat_modifiers && typeof item.metadata.stat_modifiers === 'object'
          ? item.metadata.stat_modifiers
          : {}),
        ...(item.stat_modifiers && typeof item.stat_modifiers === 'object' ? item.stat_modifiers : {}),
      };
      const installedMods = Array.isArray(item.mod_slots?.installed)
        ? item.mod_slots.installed
        : Array.isArray(item.components?.mods)
          ? item.components.mods
          : Array.isArray(item.metadata?.components?.mods)
            ? item.metadata.components.mods
            : Array.isArray(parsed.components?.mods)
              ? parsed.components.mods
              : [];

      for (const wk of Object.keys(GROUPED_WARD_CLUSTERS)) {
        const hasItemWard = Object.prototype.hasOwnProperty.call(itemWards, wk);
        let add = Number(hasItemWard ? itemWards[wk] : statMods[wk]) || 0;
        if (!hasItemWard) {
          for (const modRec of installedMods) {
            add += Number(modRec?.deltas?.[wk] || 0) || 0;
          }
        }
        const rounded = Math.round(add);
        if (rounded !== 0) {
          wardTotals[wk] = (wardTotals[wk] || 0) + rounded;
        }
      }
    }
  }

  const groupedWardRows = Object.keys(GROUPED_WARD_CLUSTERS)
    .filter((wk) => Number(wardTotals[wk] || 0) !== 0)
    .map((wk) => ({
      key: wk,
      label: resolveGroupedWardLabel(t, wk),
      pct: Math.round(Number(wardTotals[wk])),
      chipClass:
        Number(wardTotals[wk]) < 0
          ? 'bg-rose-950/70 text-rose-200 border-rose-700/60'
          : WARD_CHIP_STYLES[wk] || 'bg-cyan-950/65 text-cyan-200 border-cyan-700/60',
    }));

  const resByCanon = new Map();
  const rawGearDr =
    safeCa.gear_dr && typeof safeCa.gear_dr === 'object' && !Array.isArray(safeCa.gear_dr)
      ? safeCa.gear_dr
      : {};

  for (const [rawKey, rawVal] of Object.entries(rawGearDr)) {
    const num = Number(rawVal);
    if (!Number.isFinite(num) || num === 0) continue;
    const pct = Math.round(num * 100);
    if (pct === 0) continue;
    const rawLow = String(rawKey || '').trim().toLowerCase();
    if (!rawLow) continue;
    const canon = rawLow === 'aether' ? 'aether' : resolveCanonicalElement(rawLow);
    const isExact = rawLow === canon;
    if (!resByCanon.has(canon) || isExact) {
      resByCanon.set(canon, pct);
    }
  }

  if (
    resByCanon.has('arcane') &&
    resByCanon.has('aether') &&
    resByCanon.get('arcane') === resByCanon.get('aether')
  ) {
    resByCanon.delete('aether');
  }

  for (const el of CANONICAL_RES_DISPLAY_ORDER) {
    if (resByCanon.has(el)) continue;
    const fallbackVal = Math.round(Number(safeCa[`${el}_res`] || 0) || 0);
    if (fallbackVal !== 0) {
      if (el === 'aether' && resByCanon.get('arcane') === fallbackVal) continue;
      resByCanon.set(el, fallbackVal);
    }
  }

  const resistanceRows = CANONICAL_RES_DISPLAY_ORDER.filter((el) => resByCanon.has(el)).map((el) => ({
    key: el,
    label: resolveElementLabel(t, el, scenarioKey),
    pct: resByCanon.get(el),
  }));

  const omniPct = Math.round(Number(safeCa.omni_res || 0) || 0);
  if (omniPct !== 0) {
    resistanceRows.push({
      key: 'omni_res',
      label: t('affixes.omni_res', 'Omni Resist'),
      pct: omniPct,
    });
  }

  const regenRows = [];
  const hpRegen = Math.round(Number(safeCa.hp_regen ?? 0) || 0);
  const mpRegen = Math.round(Number(safeCa.mp_regen ?? 0) || 0);
  const rawTurnRegen = Number(safeCa.turn_regen_pct ?? safeCa.anomalous_passives?.turn_regen_pct ?? 0) || 0;
  if (hpRegen !== 0) {
    regenRows.push({
      key: 'hp_regen',
      label: t('affixes.hp_regen', 'HP Regen'),
      display: hpRegen > 0 ? `+${hpRegen}` : `${hpRegen}`,
    });
  }
  if (mpRegen !== 0) {
    regenRows.push({
      key: 'mp_regen',
      label: t('affixes.mp_regen', 'MP Regen'),
      display: mpRegen > 0 ? `+${mpRegen}` : `${mpRegen}`,
    });
  }
  if (rawTurnRegen !== 0) {
    const turnPct =
      Math.abs(rawTurnRegen) <= 1 ? Math.round(rawTurnRegen * 100) : Math.round(rawTurnRegen);
    if (turnPct !== 0) {
      regenRows.push({
        key: 'turn_regen',
        label: t('character.regen_label', 'Regeneration'),
        display: turnPct > 0 ? `+${turnPct}%` : `${turnPct}%`,
      });
    }
  }

  const statusResMap = new Map();
  const rawStatusRes =
    safeCa.status_res && typeof safeCa.status_res === 'object' && !Array.isArray(safeCa.status_res)
      ? safeCa.status_res
      : {};
  for (const [rawK, rawV] of Object.entries(rawStatusRes)) {
    const kLow = String(rawK || '').trim().toLowerCase();
    if (!kLow) continue;
    const normK = kLow.endsWith('_res') ? kLow : `${kLow}_res`;
    const pct = Math.round(Number(rawV) || 0);
    if (pct !== 0) statusResMap.set(normK, pct);
  }
  for (const stdKey of STATUS_RES_DISPLAY_ORDER) {
    if (statusResMap.has(stdKey)) continue;
    const pct = Math.round(Number(safeCa[stdKey] || 0) || 0);
    if (pct !== 0) statusResMap.set(stdKey, pct);
  }
  const orderedStatusKeys = [
    ...STATUS_RES_DISPLAY_ORDER.filter((k) => statusResMap.has(k)),
    ...Array.from(statusResMap.keys())
      .filter((k) => !STATUS_RES_DISPLAY_ORDER.includes(k))
      .sort(),
  ];
  const statusResRows = orderedStatusKeys.map((k) => ({
    key: k,
    label: formatStatKeyHumanLabel(k, t, scenarioKey),
    pct: statusResMap.get(k),
  }));

  const signaturePassiveRows = [];
  const seenSig = new Set();
  const pushSig = (sigObj, fallbackIdx) => {
    if (!sigObj || typeof sigObj !== 'object') return;
    const summary = formatSignaturePassiveSummary(sigObj, t, scenarioKey);
    const name = String(sigObj.name || t('equipment.signature_passive', 'Signature Passive')).trim();
    const dedupeKey = `${String(sigObj.id || name).toLowerCase()}::${summary.toLowerCase()}`;
    if (!summary && !sigObj.name) return;
    if (seenSig.has(dedupeKey)) return;
    seenSig.add(dedupeKey);
    signaturePassiveRows.push({
      key: sigObj.id || `sig-${fallbackIdx}`,
      name,
      summary,
    });
  };

  const rawSig = safeCa.signature_passives;
  if (rawSig && typeof rawSig === 'object' && Array.isArray(rawSig.passives) && rawSig.passives.length > 0) {
    rawSig.passives.forEach((p, idx) => pushSig(p, idx));
  } else if (Array.isArray(rawSig) && rawSig.length > 0) {
    rawSig.forEach((p, idx) => pushSig(p, idx));
  } else if (rawSig && typeof rawSig === 'object' && !Array.isArray(rawSig)) {
    const hasFlatSig =
      (Array.isArray(rawSig.on_hit_debuffs) && rawSig.on_hit_debuffs.length > 0) ||
      (rawSig.dr_bonus && typeof rawSig.dr_bonus === 'object' && Object.keys(rawSig.dr_bonus).length > 0) ||
      Boolean(rawSig.armor_penetration) ||
      Boolean(rawSig.stability_shred_bonus) ||
      Boolean(rawSig.description);
    if (hasFlatSig) pushSig(rawSig, 0);
  }
  if (signaturePassiveRows.length === 0) {
    equippedItems.forEach((item, idx) => {
      const pc = extractGearPassivesAndCurse(item, t, scenarioKey);
      if (pc.signaturePassive) pushSig(pc.signaturePassive, idx);
    });
  }

  const anomalousPassiveRows = [];
  const seenAnom = new Set();
  const pushAnomLabel = (key, label) => {
    const clean = String(label || '').trim();
    if (!clean || seenAnom.has(clean.toLowerCase())) return;
    seenAnom.add(clean.toLowerCase());
    anomalousPassiveRows.push({ key, label: clean });
  };

  const ampLabel = t('affixes.elemental_amp', 'Elemental Amp');
  const emittedAmpEls = new Set();
  const pushElemAmpEntries = (ampMap, keyPrefix) => {
    if (!ampMap || typeof ampMap !== 'object' || Array.isArray(ampMap)) return;
    for (const [el, v] of Object.entries(ampMap)) {
      const canonEl = String(el || '').trim().toLowerCase() === 'aether'
        ? 'aether'
        : resolveCanonicalElement(el);
      if (!canonEl || emittedAmpEls.has(canonEl)) continue;
      const num = Number(v);
      if (!Number.isFinite(num) || num === 0) continue;
      const pct = Math.abs(num) <= 1 ? Math.round(num * 100) : Math.round(num);
      if (pct !== 0) {
        emittedAmpEls.add(canonEl);
        pushAnomLabel(
          `${keyPrefix}-${canonEl}`,
          `${pct > 0 ? `+${pct}` : pct}% ${resolveElementLabel(t, el, scenarioKey)} (${ampLabel})`
        );
      }
    }
  };

  const rawAnom = safeCa.anomalous_passives;
  pushElemAmpEntries(safeCa.elemental_amp, 'ca-amp');
  if (Array.isArray(rawAnom) && rawAnom.length > 0) {
    rawAnom.forEach((p, idx) => {
      if (!p || typeof p !== 'object') return;
      pushAnomLabel(
        p.id || `anom-${idx}`,
        p.label || p.description || formatSignaturePassiveSummary(p, t, scenarioKey)
      );
    });
  } else if (rawAnom && typeof rawAnom === 'object' && !Array.isArray(rawAnom)) {
    const namedBuffs =
      rawAnom.named_buffs && typeof rawAnom.named_buffs === 'object' ? rawAnom.named_buffs : {};
    for (const [bName, bObj] of Object.entries(namedBuffs)) {
      if (!bObj || typeof bObj !== 'object') continue;
      const rawBuffName = String(bObj.buff_name || '').trim();
      const displayBuffName = rawBuffName || formatStatKeyHumanLabel(bName, t, scenarioKey);
      if (bObj.label) {
        pushAnomLabel(`buff-${bName}`, bObj.label);
      } else if (bObj.stat_target && bObj.bonus_val) {
        const bVal = Number(bObj.bonus_val);
        const targetLabel = formatStatKeyHumanLabel(bObj.stat_target, t, scenarioKey);
        pushAnomLabel(
          `buff-${bName}`,
          `${displayBuffName}: ${bVal > 0 ? `+${bVal}` : bVal} ${targetLabel}`
        );
      } else {
        pushAnomLabel(`buff-${bName}`, displayBuffName);
      }
    }
    pushElemAmpEntries(rawAnom.elemental_amp, 'amp');
    if (Array.isArray(rawAnom.on_hit_debuffs)) {
      rawAnom.on_hit_debuffs.forEach((db, idx) => {
        if (!db || typeof db !== 'object') return;
        const statusName = String(db.status || db.ailment || '').trim();
        if (!statusName) return;
        const statusKey = statusName.toLowerCase().replace(/[\s-]+/g, '_');
        const statusFallback = formatStatKeyHumanLabel(statusKey, t, scenarioKey) || statusName;
        const localizedStatus = t(`conditions.${statusKey}`, statusFallback);
        const ch = Number(db.chance ?? db.proc_chance ?? 0);
        const pct = ch > 0 ? `${Math.round(ch <= 1 ? ch * 100 : ch)}% ` : '';
        pushAnomLabel(`debuff-${idx}-${statusKey}`, `${pct}${localizedStatus}`);
      });
    }
  }
  if (anomalousPassiveRows.length === 0) {
    equippedItems.forEach((item, idx) => {
      const pc = extractGearPassivesAndCurse(item, t, scenarioKey);
      pc.anomalousPassives.forEach((p, pIdx) => {
        pushAnomLabel(p.id || `item-anom-${idx}-${pIdx}`, p.label || p.description);
      });
    });
  }

  const purifiedRows = [];
  const rawPurified = Array.isArray(safeCa.purified_relics) ? safeCa.purified_relics : [];
  if (rawPurified.length > 0) {
    rawPurified.forEach((entry, idx) => {
      if (!entry || typeof entry !== 'object') return;
      purifiedRows.push({
        key: `purified-${idx}`,
        itemName: String(entry.item_name || entry.name || '').trim(),
        elementLabel: entry.element ? resolveElementLabel(t, entry.element, scenarioKey) : '',
      });
    });
  } else if (safeCa.is_purified_relic || character?.is_purified_relic) {
    purifiedRows.push({
      key: 'purified-char',
      itemName: '',
      elementLabel: '',
    });
  } else {
    equippedItems.forEach((item, idx) => {
      const pc = extractGearPassivesAndCurse(item, t, scenarioKey);
      if (pc.isPurifiedRelic) {
        purifiedRows.push({
          key: `item-purified-${idx}`,
          itemName: String(item.name || '').trim(),
          elementLabel: item.element ? resolveElementLabel(t, item.element, scenarioKey) : '',
        });
      }
    });
  }

  const hpDrainSuffix = `${t('common.hp', 'HP')}/t`;
  const cursedRows = [];
  const normalizeCurse = (entry, fallbackItemName, key) => {
    if (!entry || typeof entry !== 'object') return null;
    const itemName = String(entry.item_name || fallbackItemName || '').trim();
    const rawDesc = String(entry.label || entry.description || '').trim();
    const detail = rawDesc && rawDesc.toLowerCase() !== 'cursed' ? rawDesc : '';
    const penalties = [];
    let hasHpDrain = false;
    const hpDrain = Math.round(Number(entry.hp_drain_per_turn || 0) || 0);
    if (hpDrain > 0) {
      hasHpDrain = true;
      penalties.push(`-${hpDrain} ${hpDrainSuffix}`);
    }
    const resPen = Math.round(Number(entry.res_penalty_pct || 0) || 0);
    if (resPen > 0 && entry.element) {
      penalties.push(`-${resPen}% ${resolveElementLabel(t, entry.element, scenarioKey)}`);
    }
    return { key, itemName, detail, penalties, hasHpDrain };
  };

  if (Array.isArray(safeCa.cursed_drawbacks) && safeCa.cursed_drawbacks.length > 0) {
    safeCa.cursed_drawbacks.forEach((entry, idx) => {
      const norm = normalizeCurse(entry, '', `curse-${idx}`);
      if (norm) cursedRows.push(norm);
    });
  } else if (safeCa.cursed_drawback && typeof safeCa.cursed_drawback === 'object') {
    const norm = normalizeCurse(safeCa.cursed_drawback, '', 'curse-singular');
    if (norm) cursedRows.push(norm);
  } else if (character?.cursed_drawback && typeof character.cursed_drawback === 'object') {
    const norm = normalizeCurse(character.cursed_drawback, '', 'curse-char-singular');
    if (norm) cursedRows.push(norm);
  } else {
    equippedItems.forEach((item, idx) => {
      const pc = extractGearPassivesAndCurse(item, t, scenarioKey);
      if (pc.isCursed && pc.cursedDrawback) {
        const norm = normalizeCurse(pc.cursedDrawback, item.name, `item-curse-${idx}`);
        if (norm) cursedRows.push(norm);
      }
    });
  }

  const standaloneDrain = Math.round(Number(safeCa.cursed_hp_drain_per_turn || 0) || 0);
  if (standaloneDrain > 0 && !cursedRows.some((row) => row.hasHpDrain)) {
    cursedRows.push({
      key: 'curse-hp-drain',
      itemName: t('equipment.cursed_relic', 'Cursed Relic'),
      detail: '',
      penalties: [`-${standaloneDrain} ${hpDrainSuffix}`],
      hasHpDrain: true,
    });
  }

  const hasAny =
    groupedWardRows.length > 0 ||
    resistanceRows.length > 0 ||
    regenRows.length > 0 ||
    statusResRows.length > 0 ||
    signaturePassiveRows.length > 0 ||
    anomalousPassiveRows.length > 0 ||
    purifiedRows.length > 0 ||
    cursedRows.length > 0;

  return {
    groupedWardRows,
    resistanceRows,
    regenRows,
    statusResRows,
    signaturePassiveRows,
    anomalousPassiveRows,
    purifiedRows,
    cursedRows,
    hasAny,
  };
};

export const CONSUMABLE_SLOT_META = {
  meal: {
    key: 'meal',
    labelKey: 'consumables.slot_meal',
    fallback: 'Meal',
    Icon: Utensils,
    pillClass: 'bg-amber-950/45 border-amber-700/55 text-amber-100',
    slotClass: 'text-amber-300',
  },
  drink: {
    key: 'drink',
    labelKey: 'consumables.slot_drink',
    fallback: 'Drink',
    Icon: Coffee,
    pillClass: 'bg-sky-950/45 border-sky-700/55 text-sky-100',
    slotClass: 'text-sky-300',
  },
  elixir: {
    key: 'elixir',
    labelKey: 'consumables.slot_elixir',
    fallback: 'Elixir',
    Icon: FlaskConical,
    pillClass: 'bg-emerald-950/45 border-emerald-700/55 text-emerald-100',
    slotClass: 'text-emerald-300',
  },
  coating: {
    key: 'coating',
    labelKey: 'consumables.slot_coating',
    fallback: 'Coating',
    Icon: Flame,
    pillClass: 'bg-violet-950/45 border-violet-700/55 text-violet-100',
    slotClass: 'text-violet-300',
  },
  aura: {
    key: 'aura',
    labelKey: 'consumables.slot_aura',
    fallback: 'Aura',
    Icon: Sparkles,
    pillClass: 'bg-pink-950/45 border-pink-700/55 text-pink-100',
    slotClass: 'text-pink-300',
  },
};

export const THERMAL_EFFECT_META = {
  warming: {
    Icon: Flame,
    labelKey: 'consumables.badge_warming',
    fallback: 'Warming',
    chipClass: 'bg-orange-950/60 border-orange-600/50 text-orange-200',
  },
  cooling: {
    Icon: Snowflake,
    labelKey: 'consumables.badge_cooling',
    fallback: 'Cooling',
    chipClass: 'bg-cyan-950/60 border-cyan-600/50 text-cyan-200',
  },
  drying: {
    Icon: Droplets,
    labelKey: 'consumables.badge_drying',
    fallback: 'Drying',
    chipClass: 'bg-sky-950/60 border-sky-600/50 text-sky-200',
  },
};

export const CONSUMABLE_BADGE_KEY_MAP = {
  'ooc prep': 'consumables.badge_ooc_prep',
  focus: 'consumables.badge_focus',
  morale: 'consumables.badge_morale',
  warming: 'consumables.badge_warming',
  cooling: 'consumables.badge_cooling',
  drying: 'consumables.badge_drying',
  shareable: 'consumables.badge_shareable',
  cleanse: 'consumables.badge_cleanse',
  'study shield': 'consumables.badge_study_shield',
  '18+ drink': 'consumables.badge_alcohol',
  covert: 'consumables.badge_covert',
  intimate: 'consumables.badge_intimate',
};

export const LEGACY_CONSUMABLE_SLOT_BY_NAME = {
  'well-fed': 'meal',
  refreshed: 'drink',
  focused: 'drink',
  tipsy: 'drink',
  drunk: 'drink',
  'pheromone aura': 'aura',
  'relaxed & warm': 'aura',
  'scent-masked': 'elixir',
};

export const translateConsumableCondition = (rawName, t) => {
  const clean = String(rawName || '').trim();
  if (!clean) return '';
  const andKey = clean.toLowerCase().replace(/\s*&\s*/g, '_and_').replace(/[\s-]+/g, '_');
  const translatedAnd = t(`conditions.${andKey}`, '');
  if (translatedAnd) return translatedAnd;
  const plainKey = clean.toLowerCase().replace(/[\s-]+/g, '_');
  return t(`conditions.${plainKey}`, clean);
};

export const normalizeConsumableSlotKey = (rawSlot) => {
  const low = String(rawSlot || '').trim().toLowerCase();
  if (low === 'narrative' || low === 'aura') return 'aura';
  if (low === 'meal' || low === 'drink' || low === 'elixir' || low === 'coating') return low;
  return 'elixir';
};

export const deriveFallbackConsumableBuffs = (statusList) => {
  if (!Array.isArray(statusList) || statusList.length === 0) return [];
  const derived = [];
  for (const eff of statusList) {
    if (!eff || typeof eff !== 'object') continue;
    const meta = eff.metadata && typeof eff.metadata === 'object' ? eff.metadata : {};
    const mods = meta.modifiers && typeof meta.modifiers === 'object' ? meta.modifiers : {};
    const rawName = String(eff.name || meta.raw_tag || '').trim();
    const nameLow = rawName.toLowerCase();
    const cat = String(eff.category || '').trim().toLowerCase();
    const rawSlot =
      eff.slot ||
      meta.consumable_slot ||
      (cat === 'meal' || cat === 'drink' ? cat : '') ||
      LEGACY_CONSUMABLE_SLOT_BY_NAME[nameLow] ||
      '';
    if (!rawSlot) continue;

    const durType = String(eff.duration_type || '').trim().toLowerCase();
    const remVal = Number(eff.remaining_duration ?? eff.duration ?? 0);
    const remainingMinutes = durType === 'minutes' && remVal > 0 ? remVal : null;
    const remainingTurns = durType === 'turns' && remVal > 0 ? remVal : null;
    if (remainingMinutes === null && remainingTurns === null && (durType === 'minutes' || durType === 'turns')) {
      continue;
    }

    const thermal = String(mods.thermal_effect || meta.thermal_effect || '').trim().toLowerCase() || null;
    const badges = [];
    if (mods.special_deltas && typeof mods.special_deltas === 'object') {
      for (const [sk, sv] of Object.entries(mods.special_deltas)) {
        const iv = Math.round(Number(sv) || 0);
        if (iv !== 0) badges.push(`${iv > 0 ? `+${iv}` : iv} ${String(sk).toUpperCase()}`);
      }
    }
    if (mods.max_hp_bonus_pct) {
      badges.push(`+${Math.round(Number(mods.max_hp_bonus_pct) * 100)}% Max HP`);
    }
    if (mods.hp_regen) badges.push(`+${Math.round(Number(mods.hp_regen))} HP/r`);
    if (mods.mp_regen) badges.push(`+${Math.round(Number(mods.mp_regen))} MP/r`);
    if (mods.dt_flat) badges.push(`${Number(mods.dt_flat) > 0 ? `+${mods.dt_flat}` : mods.dt_flat} DT`);
    if (mods.study_fatigue_shield) badges.push('Study Shield');
    if (mods.morale_boost) badges.push('Morale');

    derived.push({
      slot: rawSlot,
      name: rawName,
      category: cat || rawSlot,
      summary_badges: badges,
      remaining_minutes: remainingMinutes,
      remaining_turns: remainingTurns,
      thermal_effect: thermal,
      is_negative: nameLow === 'drunk' || cat === 'debuff',
    });
  }
  return derived;
};

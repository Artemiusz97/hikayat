import { useState, useEffect, useRef } from 'react';
import { useTranslation } from 'react-i18next';
import {
  Activity,
  AlertTriangle,
  BookOpen,
  ChevronDown,
  Coffee,
  Cpu,
  Crown,
  Droplets,
  Flame,
  FlaskConical,
  Heart,
  Plus,
  RotateCcw,
  Shield,
  ShieldCheck,
  Shirt,
  Snowflake,
  Sparkles,
  Swords,
  Thermometer,
  Umbrella,
  Utensils,
  Wrench,
  X,
  Zap,
} from 'lucide-react';
import { apiCall } from '../../../api/client';
import { getComfortBadgeMeta, resolveWeatherComfortState } from '../../../utils/calendarFormat';
import {
  GROUPED_WARD_CLUSTERS,
  formatSignaturePassiveSummary,
  formatStatKeyHumanLabel,
  resolveCanonicalElement,
  resolveElementLabel,
  resolveGroupedWardLabel,
} from '../../../utils/equipmentLabels';
import { extractGearPassivesAndCurse, parseItemEffectJson } from './equipmentHelpers';
import { AcrylicModal, CollapsibleSection, MotionButton } from '../../Common/MotionPrimitives';
import CurrencyBadge from '../../Common/CurrencyBadge';
import CharacterGrimoireSection from './CharacterGrimoireSection';
import {
  ApexConfirmModal,
  RespecConfirmModal,
  formatAllocationDeltaSummary,
} from './CoreAttributeModals';
import {
  PLAYER_AGE_GROUP_OPTIONS,
  formatAgeCategory,
  formatGender,
  formatPhysique,
  formatRace,
  formatStature,
  normalizePhysiqueClient,
  normalizePlayerAgeGroupClient,
  normalizeStatureClient,
} from '../../../utils/npcDemographics';
import {
  REAR_SIZE_OPTIONS,
  STATURE_OPTIONS,
  classifyAssetSizeTierClient,
  classifyRearSizeTierClient,
  formatAssetTexture,
  formatFusedRear,
  getAllowedPhysiqueOptions,
  getAllowedRearTextureOptions,
  getAllowedTextureOptions,
  getSpeciesSurfaceClient,
  healPhysiqueForSelection,
  healRearTextureForSelection,
  healTextureForSelection,
  isFemaleGender,
  isFeralRearExcluded,
  isMaleGender,
  normalizeAssetTextureClient,
  rollClientAssetTexture,
  rollClientBuild,
  rollClientRearTexture,
  stripRearTextureFromSizeClient,
  stripTextureFromSizeClient,
} from '../../../utils/anatomyOptions';

const getScenarioSkillsMeta = (scenarioKey) => {
  const key = String(scenarioKey || 'fantasy').trim().toLowerCase();
  if (key.includes('anomalous')) {
    return {
      labelKey: 'character.skills_abilities',
      defaultLabel: 'Abilities',
      icon: Zap,
    };
  }
  if (key.includes('cyberpunk')) {
    return {
      labelKey: 'character.skills_cyberware',
      defaultLabel: 'Cyberware & Skills',
      icon: Cpu,
    };
  }
  if (key.includes('sci_fi') || key.includes('scifi')) {
    return {
      labelKey: 'character.skills_tech',
      defaultLabel: 'Tech & Skills',
      icon: Cpu,
    };
  }
  if (key.includes('steampunk')) {
    return {
      labelKey: 'character.skills_gadgets',
      defaultLabel: 'Gadgets & Skills',
      icon: Wrench,
    };
  }
  if (key.includes('post_apocalypse') || key.includes('postapoc')) {
    return {
      labelKey: 'character.skills_perks',
      defaultLabel: 'Survival Skills',
      icon: Zap,
    };
  }
  if (key.includes('high_school') || key.includes('highschool') || key.includes('slice_of_life')) {
    return {
      labelKey: 'character.skills_generic',
      defaultLabel: 'Skills',
      icon: Zap,
    };
  }
  return {
    labelKey: 'character.grimoire',
    defaultLabel: 'Grimoire',
    icon: BookOpen,
  };
};

const ADULT_AGE_GROUP_SET = new Set(['young_adult', 'adult', 'middle_aged', 'elder']);

const StatBar = ({ label, current, max, color, icon: Icon, extraText }) => {
  const safeCurrent = Math.max(0, current || 0);
  const safeMax = Math.max(1, max || 1);
  const pct = Math.min(100, Math.round((safeCurrent / safeMax) * 100));

  return (
    <div className="space-y-1">
      <div className="flex justify-between items-center text-xs">
        <div className="flex items-center gap-1.5 font-bold text-gray-200 uppercase tracking-wider">
          <Icon size={13} className={color.text} />
          <span>{label}</span>
        </div>
        <div className="flex items-center gap-1.5">
          {extraText && <span className="text-[10px] text-gray-400 font-medium">{extraText}</span>}
          <span className="font-mono tabular-nums text-gray-100 font-bold text-xs">{safeCurrent} / {safeMax}</span>
          <span className="text-[10px] font-mono tabular-nums text-gray-400 font-medium">({pct}%)</span>
        </div>
      </div>
      <div className="h-2 sm:h-2.5 w-full bg-black/80 rounded-full overflow-hidden border border-fantasy-border/70 p-0.5">
        <div 
          className={`h-full ${color.bg} rounded-full transition-all duration-500 ease-out`}
          style={{ width: `${pct}%` }}
        />
      </div>
    </div>
  );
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

  // Support bracketed duration strings like "Refractory Recovery [28 min]" or "Aroused [3 turns]"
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

const formatTitle = (str) => {
  if (!str) return '';
  return String(str).replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
};

const formatFusedAsset = (sizeStr, texStr, isMale = false, t = null) => {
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
    const filtered = normalizedBase.split(/\s+/).filter(w => !redundant.includes(w.toLowerCase())).join(' ').trim();
    if (filtered) return `${formatTitle(texTranslated)} ${formatTitle(filtered)}`;
    return `${formatTitle(texTranslated)} ${formatTitle(bTranslated)}`;
  } else {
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
    const filtered = normalizedBase.split(/\s+/).filter(w => !redundant.includes(w.toLowerCase())).join(' ').trim();
    if (filtered) return `${formatTitle(texTranslated)} ${formatTitle(filtered)}`;
    return `${formatTitle(texTranslated)} ${formatTitle(bTranslated)}`;
  }
};

export const StatusEffectBadge = ({ effect }) => {
  const { t } = useTranslation();
  const { effName, displayLabel, duration, durationUnit, stacks } = parseAndTranslateStatus(effect, t);
  
  const lower = effName.toLowerCase();
  const isNegative = ['bleed', 'poison', 'burn', 'stun', 'prone', 'weaken', 'wound', 'curse', 'drain', 'freeze', 'misfortune', 'soaked', 'chilled', 'overheated', 'exposed'].some(k => lower.includes(k));
  const isPositive = ['shield', 'buff', 'bless', 'haste', 'regen', 'focus', 'inspire', 'guard', 'satisfied', 'omikuji', 'fortune', 'warm', 'cooling', 'vigor', 'cozy', 'sheltered'].some(k => lower.includes(k));

  const badgeColor = isNegative 
    ? 'bg-red-950/70 text-red-300 border-red-700/70' 
    : isPositive 
      ? 'bg-emerald-950/70 text-emerald-300 border-emerald-700/70' 
      : 'bg-amber-950/70 text-amber-300 border-amber-700/70';

  const stackLabel = stacks > 1 ? ` x${stacks}` : '';
  const tooltip = duration !== null && duration > 0
    ? `${displayLabel}${stackLabel} (${duration}${durationUnit === 'm' ? ' min' : ' turns'} remaining)` 
    : `${displayLabel}${stackLabel}`;

  return (
    <span 
      className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded text-[11px] font-semibold border ${badgeColor}`}
      title={tooltip}
    >
      <span className="w-1.5 h-1.5 rounded-full bg-current motion-safe:animate-pulse shrink-0"></span>
      <span>{displayLabel}{stackLabel}</span>
      {duration !== null && duration > 0 && <span className="opacity-75 text-[9px] font-mono font-bold">({duration}{durationUnit})</span>}
    </span>
  );
};

const WARD_CHIP_STYLES = {
  thermal_ward: 'bg-cyan-950/65 text-cyan-200 border-cyan-700/60',
  storm_ward: 'bg-amber-950/65 text-amber-200 border-amber-700/60',
  terra_ward: 'bg-emerald-950/65 text-emerald-200 border-emerald-700/60',
  hazard_ward: 'bg-emerald-950/65 text-emerald-200 border-emerald-700/60',
  astral_ward: 'bg-violet-950/65 text-violet-200 border-violet-700/60',
};

const BUILDCRAFT_STAT_SPECS = [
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

const buildBuildcraftStatsRows = (ca, t) => {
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

const CANONICAL_RES_DISPLAY_ORDER = [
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

const STATUS_RES_DISPLAY_ORDER = ['stun_res', 'knockdown_res', 'hazard_res'];

const buildWardsAndPassivesModel = (character, ca, t, scenarioKey) => {
  const safeCa = ca && typeof ca === 'object' ? ca : {};
  const equippedItems = Array.isArray(character?.equipment)
    ? character.equipment.filter((itm) => itm && typeof itm === 'object')
    : character?.equipment && typeof character.equipment === 'object'
      ? Object.values(character.equipment).filter((itm) => itm && typeof itm === 'object')
      : [];

  // 1. Grouped Wards (prefer combat_attributes.grouped_wards, fallback to equipped items)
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

  // 2. Elemental Resistances (deduping legacy alias mirrors in gear_dr)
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

  // 3. Regeneration strip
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

  // 4. Status Resistances (stun_res, knockdown_res, hazard_res + any extras)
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

  // 5. Active Signature & Anomalous Passives (with equipped-item fallback)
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

  // 6. Purified Relics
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

  // 7. Cursed Relic Warnings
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

const CONSUMABLE_SLOT_META = {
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

const THERMAL_EFFECT_META = {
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

const CONSUMABLE_BADGE_KEY_MAP = {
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

const LEGACY_CONSUMABLE_SLOT_BY_NAME = {
  'well-fed': 'meal',
  refreshed: 'drink',
  focused: 'drink',
  tipsy: 'drink',
  drunk: 'drink',
  'pheromone aura': 'aura',
  'relaxed & warm': 'aura',
  'scent-masked': 'elixir',
};

const translateConsumableCondition = (rawName, t) => {
  const clean = String(rawName || '').trim();
  if (!clean) return '';
  const andKey = clean.toLowerCase().replace(/\s*&\s*/g, '_and_').replace(/[\s-]+/g, '_');
  const translatedAnd = t(`conditions.${andKey}`, '');
  if (translatedAnd) return translatedAnd;
  const plainKey = clean.toLowerCase().replace(/[\s-]+/g, '_');
  return t(`conditions.${plainKey}`, clean);
};

const normalizeConsumableSlotKey = (rawSlot) => {
  const low = String(rawSlot || '').trim().toLowerCase();
  if (low === 'narrative' || low === 'aura') return 'aura';
  if (low === 'meal' || low === 'drink' || low === 'elixir' || low === 'coating') return low;
  return 'elixir';
};

const deriveFallbackConsumableBuffs = (statusList) => {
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

const CharacterSheet = ({
  character,
  session = null,
  weatherComfort = null,
  activeConsumableBuffs = null,
  scenario = null,
  playerProfile = null,
  onAllocateStat,
  onRespecAttributes = null,
  onCastSpell,
  onRefreshCharacter = null,
  processingTurn,
  targetSpellName = null,
  targetSpellPulse = 0,
  onConsumeTargetSpell = null,
}) => {
  const { t } = useTranslation();
  const [allocating, setAllocating] = useState(null);
  const [hoveredAllocStat, setHoveredAllocStat] = useState(null);
  const [apexModalStat, setApexModalStat] = useState(null);
  const [apexError, setApexError] = useState(null);
  const [showRespecModal, setShowRespecModal] = useState(false);
  const [respecSubmitting, setRespecSubmitting] = useState(false);
  const [respecError, setRespecError] = useState(null);
  const [showAppearanceModal, setShowAppearanceModal] = useState(false);
  const [editBSize, setEditBSize] = useState(character?.appearance?.breast_size || character?.breast_size || 'average');
  const [editPSize, setEditPSize] = useState(character?.appearance?.penis_size || character?.penis_size || 'average');
  const [editTexture, setEditTexture] = useState(character?.appearance?.asset_texture || character?.asset_texture || '');
  const [editRSize, setEditRSize] = useState(character?.appearance?.rear_size || character?.rear_size || 'average');
  const [editRTexture, setEditRTexture] = useState(character?.appearance?.rear_texture || character?.rear_texture || '');
  const [savingApp, setSavingApp] = useState(false);
  const [specialOpen, setSpecialOpen] = useState(true);
  const [combatStatsOpen, setCombatStatsOpen] = useState(true);
  const [wardsOpen, setWardsOpen] = useState(true);
  const [skillsOpen, setSkillsOpen] = useState(true);
  const [highlightedSpellKey, setHighlightedSpellKey] = useState(null);
  const spellCardRefs = useRef({});

  useEffect(() => {
    if (!targetSpellPulse || !targetSpellName) return;
    setSkillsOpen(true);
    const needle = String(targetSpellName).trim().toLowerCase();
    setHighlightedSpellKey(needle);
    onConsumeTargetSpell?.();
    const frame = requestAnimationFrame(() => {
      spellCardRefs.current[needle]?.scrollIntoView?.({ block: 'nearest' });
    });
    return () => cancelAnimationFrame(frame);
  }, [targetSpellPulse, targetSpellName, onConsumeTargetSpell]);

  const isMale = isMaleGender(character?.gender);
  const isFemale = isFemaleGender(character?.gender);
  const feralRearExcluded = isFeralRearExcluded(character?.race);
  const charPresent = Boolean(character);
  const charStature = normalizeStatureClient(character?.appearance?.stature || character?.stature) || 'average';
  const charPhysique = healPhysiqueForSelection(normalizePhysiqueClient(character?.appearance?.physique || character?.physique) || 'Average', character?.gender, charStature, character?.race) || 'Average';
  const charBSizeRaw = character?.appearance?.breast_size || character?.breast_size || 'average';
  const charPSizeRaw = character?.appearance?.penis_size || character?.penis_size || 'average';
  const charRSizeRaw = character?.appearance?.rear_size || character?.rear_size || 'average';
  const charBSize = classifyAssetSizeTierClient(charBSizeRaw, false);
  const charPSize = classifyAssetSizeTierClient(charPSizeRaw, true);
  const charRSize = classifyRearSizeTierClient(charRSizeRaw);
  const charAssetTex = healTextureForSelection(
    character?.appearance?.asset_texture || character?.asset_texture || '',
    isMale,
    isMale ? charPSize : charBSize
  );
  const charRearTex = healRearTextureForSelection(
    character?.appearance?.rear_texture || character?.rear_texture || '',
    charRSize
  );

  const isAgeLocked = Boolean(
    playerProfile?.age_locked_by_scenario || character?.age_locked_by_scenario
  );
  const isAdultFieldAgent = Boolean(playerProfile?.is_adult_field_agent);
  const rawCharAgeForUi = character?.age_group || character?.appearance?.age_group || '';
  const normRawCharAge = normalizePlayerAgeGroupClient(rawCharAgeForUi);
  const charAgeGroup =
    isAdultFieldAgent && !ADULT_AGE_GROUP_SET.has(normRawCharAge)
      ? normalizePlayerAgeGroupClient(
          ADULT_AGE_GROUP_SET.has(normalizePlayerAgeGroupClient(playerProfile?.age_group))
            ? playerProfile?.age_group
            : 'young_adult'
        )
      : normalizePlayerAgeGroupClient(
          rawCharAgeForUi || (!isAgeLocked ? playerProfile?.age_group : '')
        );
  const [editAgeGroup, setEditAgeGroup] = useState(charAgeGroup);
  const [editStature, setEditStature] = useState(charStature);
  const [editPhysique, setEditPhysique] = useState(charPhysique);
  const prevModalOpenRef = useRef(false);

  useEffect(() => {
    const opening = showAppearanceModal && !prevModalOpenRef.current;
    prevModalOpenRef.current = showAppearanceModal;
    if (charPresent && opening) {
      setEditAgeGroup(charAgeGroup);
      setEditStature(charStature);
      setEditPhysique(charPhysique);
      setEditBSize(charBSize);
      setEditPSize(charPSize);
      setEditTexture(charAssetTex);
      setEditRSize(charRSize);
      setEditRTexture(charRearTex);
    }
  }, [charPresent, charAgeGroup, charStature, charPhysique, charBSize, charPSize, charAssetTex, charRSize, charRearTex, showAppearanceModal]);

  const effScenario = String(scenario?.scenario || (typeof scenario === 'string' ? scenario : '') || character?.scenario || '').toLowerCase();
  const isNsfw = Boolean(
    scenario?.is_nsfw ||
    (Array.isArray(scenario?.tags) && scenario.tags.includes('nsfw')) ||
    effScenario.includes('nsfw')
  );
  const allowedEditPhysiques = getAllowedPhysiqueOptions(character?.gender, editStature, character?.race);
  const editSizeTier = isMale ? classifyAssetSizeTierClient(editPSize, true) : classifyAssetSizeTierClient(editBSize, false);
  const allowedEditTextures = getAllowedTextureOptions(isMale, editSizeTier);
  const editRearTier = classifyRearSizeTierClient(editRSize);
  const allowedEditRearTextures = getAllowedRearTextureOptions(editRearTier);
  const editSpeciesSurface = getSpeciesSurfaceClient(character?.race, character?.appearance?.skin_type);

  const handleSaveAppearance = async () => {
    setSavingApp(true);
    try {
      const payload = {
        user_id: character.user_id,
        character_id: character.id,
        stature: editStature || 'average',
        physique: healPhysiqueForSelection(editPhysique, character?.gender, editStature, character?.race) || 'Average',
        ...(!isAgeLocked ? { age_group: editAgeGroup } : {}),
      };
      if (isNsfw) {
        if (isMale) {
          payload.penis_size = editPSize !== charPSize ? editPSize : (stripTextureFromSizeClient(charPSizeRaw, true) || editPSize);
        } else {
          payload.breast_size = editBSize !== charBSize ? editBSize : (stripTextureFromSizeClient(charBSizeRaw, false) || editBSize);
        }
        payload.asset_texture = editTexture ? healTextureForSelection(editTexture, isMale, editSizeTier) : '';
        if (!feralRearExcluded) {
          payload.rear_size = editRSize !== charRSize ? editRSize : (stripRearTextureFromSizeClient(charRSizeRaw) || editRSize);
          payload.rear_texture = editRTexture ? healRearTextureForSelection(editRTexture, editRearTier) : '';
        }
      }
      const res = await apiCall('/api/character/appearance', {
        method: 'POST',
        body: JSON.stringify(payload),
      });
      if (res?.character) {
        await onRefreshCharacter?.();
      }
      setShowAppearanceModal(false);
    } catch (err) {
      console.error('Failed to update appearance:', err);
    } finally {
      setSavingApp(false);
    }
  };

  if (!character) return null;

  const pendingPoints = character.pending_stat_points || 0;
  const tempHp = Number(character.temp_hp || character.combat_attributes?.temp_hp || 0);
  const isNonCombat = Boolean(character.is_non_combat || character.combat_attributes?.is_non_combat);
  const ca = character.combat_attributes || {};
  const specialMods = character.special_modifiers || ca.special_modifiers || null;

  const handleAllocate = async (stat, { confirmApex = false } = {}) => {
    if (!onAllocateStat || allocating) return;
    setAllocating(stat);
    try {
      if (confirmApex) {
        await onAllocateStat(stat, { confirmApex: true });
        setApexModalStat(null);
        setApexError(null);
      } else {
        await onAllocateStat(stat);
      }
    } catch (err) {
      console.error("Allocation failed:", err);
      if (confirmApex) {
        setApexError(err?.message || t('common.error', 'Error'));
      }
    } finally {
      setAllocating(null);
    }
  };

  const handleConfirmRespec = async () => {
    if (!onRespecAttributes || respecSubmitting) return;
    setRespecSubmitting(true);
    setRespecError(null);
    try {
      await onRespecAttributes(session?.id ?? null, character?.id ?? null);
      setShowRespecModal(false);
    } catch (err) {
      console.error('Respec failed:', err);
      setRespecError(err?.message || t('common.error', 'Error'));
    } finally {
      setRespecSubmitting(false);
    }
  };

  // Status effects parsing
  let statusList = [];
  if (Array.isArray(character.status_effects)) {
    statusList = character.status_effects;
  } else if (typeof character.status_effects === 'string' && character.status_effects.trim()) {
    try {
      statusList = JSON.parse(character.status_effects);
    } catch {
      statusList = character.status_effects.split(',').map(s => s.trim()).filter(Boolean);
    }
  }
  if (Array.isArray(statusList)) {
    statusList = statusList.filter(s => {
      const str = typeof s === 'string' ? s.trim() : (s?.name || '').trim();
      return str && !['[]', '{}', '""', "''", 'none', 'null'].includes(str.toLowerCase());
    });
  } else {
    statusList = [];
  }

  // Core 7 attributes
  const coreStats = [
    { key: 'str_', label: 'STR', name: 'STR', val: character.str_ ?? character.str ?? 1, fullLabel: t('stats.str', 'Strength'), desc: t('stats.str_desc', 'Melee damage multiplier & inventory capacity'), icon: '💪' },
    { key: 'agi', label: 'AGI', name: 'AGI', val: character.agi ?? 1, fullLabel: t('stats.agi', 'Agility'), desc: t('stats.agi_desc', 'Evasion, attack speed & turn initiative'), icon: '🏹' },
    { key: 'end_', label: 'END', name: 'END', val: character.end_ ?? character.end ?? 1, fullLabel: t('stats.end', 'Endurance'), desc: t('stats.end_desc', 'Max HP, minor MP & damage threshold'), icon: '🛡️' },
    { key: 'int_', label: 'INT', name: 'INT', val: character.int_ ?? character.int ?? 1, fullLabel: t('stats.int', 'Intelligence'), desc: t('stats.int_desc', 'Max MP (primary), magic power & mental acuity'), icon: '🧠' },
    { key: 'per_', label: 'PER', name: 'PER', val: character.per_ ?? character.per ?? 1, fullLabel: t('stats.per', 'Perception'), desc: t('stats.per_desc', 'Ranged accuracy & discovering hidden clues'), icon: '👁️' },
    { key: 'cha', label: 'CHA', name: 'CHA', val: character.cha ?? 1, fullLabel: t('stats.cha', 'Charisma'), desc: t('stats.cha_desc', 'Social checks, discounts & persuasion'), icon: '🗣️' },
    { key: 'luk', label: 'LUK', name: 'LUK', val: character.luk ?? 1, fullLabel: t('stats.luk', 'Luck'), desc: t('stats.luk_desc', 'Critical strike chance & rare loot'), icon: '🍀' },
  ];
  const coreStatsByName = Object.fromEntries(coreStats.map((s) => [s.name, s]));
  const rawAttributeGroups =
    character.core_attributes && typeof character.core_attributes === 'object'
      ? character.core_attributes
      : { body: ['STR', 'AGI', 'END'], mind: ['INT', 'PER', 'CHA'], fate: ['LUK'] };
  const coreAttributeGroups = [
    { id: 'body', label: t('stats.group_body', 'Body'), stats: rawAttributeGroups.body || ['STR', 'AGI', 'END'] },
    { id: 'mind', label: t('stats.group_mind', 'Mind'), stats: rawAttributeGroups.mind || ['INT', 'PER', 'CHA'] },
    { id: 'fate', label: t('stats.group_fate', 'Fate'), stats: rawAttributeGroups.fate || ['LUK'] },
  ];
  const activeBreakpoints = Array.isArray(character.breakpoints)
    ? character.breakpoints
    : Array.isArray(ca.breakpoints)
      ? ca.breakpoints
      : [];
  const apexStat = character.apex_stat || ca.apex_stat || null;
  const aptitudeInfo = character.aptitude_title || ca.aptitude_title || null;
  const aptitudeLabel =
    aptitudeInfo && typeof aptitudeInfo === 'object'
      ? t(`attr.aptitude.${aptitudeInfo.key}`, aptitudeInfo.label || '')
      : typeof aptitudeInfo === 'string'
        ? aptitudeInfo
        : '';
  const aptitudeIsApex = Boolean(aptitudeInfo && typeof aptitudeInfo === 'object' && aptitudeInfo.is_apex);
  const allocationPreviewMap =
    character.allocation_preview && typeof character.allocation_preview === 'object'
      ? character.allocation_preview
      : {};
  const respecInfo =
    character.respec_info && typeof character.respec_info === 'object' ? character.respec_info : null;
  const isOverCapacity = Boolean(character.is_over_capacity);

  const rawMagicDr = ca.magic_dr ?? 0;
  const magicDrPct =
    Math.abs(Number(rawMagicDr)) <= 1 && Number(rawMagicDr) !== 0
      ? Number((Number(rawMagicDr) * 100).toFixed(1))
      : Number(rawMagicDr || 0);

  const combatGrid = [
    { label: 'ATK', val: ca.attack_power ?? ca.atk ?? 0 },
    { label: 'MATK', val: ca.magic_attack ?? ca.matk ?? ca.spell_power ?? 0 },
    { label: 'DEF', val: ca.phys_dt ?? ca.defense ?? ca.def ?? 0 },
    { label: 'MDEF', val: ca.magic_dt ?? ca.magic_defense ?? ca.mdef ?? ca.magic_resist ?? 0 },
    { label: 'MDR%', val: `${magicDrPct}%` },
    { label: 'ACC%', val: `${ca.acc ?? ca.accuracy ?? 0}%` },
    { label: t('character.macc_pct', 'MACC%'), val: `${character.macc_pct ?? ca.macc ?? 66}%` },
    { label: 'Crit%', val: `${ca.crit_chance ?? ca.crit_success ?? ca.crit_pct ?? ca.crit ?? 0}%` },
    { label: t('character.spell_crit_pct', 'Spell Crit%'), val: `${character.spell_crit_pct ?? ca.spell_crit_chance ?? 0}%` },
    { label: 'EVA%', val: `${ca.evasion_chance ?? ca.evasion_pct ?? ca.evasion ?? ca.eva ?? 0}%` },
    { label: 'Block%', val: `${ca.block_chance ?? ca.block_pct ?? ca.block ?? 0}%` },
    { label: 'INIT', val: ca.initiative ?? ca.init ?? 0 },
  ];

  const isRangedModel = (m) => m === 'projectile_flat' || m === 'draw_hybrid';
  const isMeleeModel = (m) => m === 'melee_mult' || m === 'unarmed';
  const isMixedDualWield = Boolean(
    (isRangedModel(ca.main_hand_model) && isMeleeModel(ca.off_hand_model)) ||
    (isRangedModel(ca.off_hand_model) && isMeleeModel(ca.main_hand_model))
  );
  const mixedMeleePower = isMixedDualWield
    ? isRangedModel(ca.main_hand_model)
      ? (ca.off_hand_power ?? ca.attack_power ?? ca.atk ?? 0)
      : (ca.main_hand_power ?? ca.attack_power ?? ca.atk ?? 0)
    : 0;
  const mixedRangedPower = isMixedDualWield
    ? (ca.ranged_atk ??
        (isRangedModel(ca.main_hand_model) ? ca.main_hand_power : ca.off_hand_power) ??
        0)
    : 0;

  const charLevelNum = Math.max(1, Number(character.level || 1));
  const nextLevelXp = Math.max(
    1,
    Number(character.xp_for_next_level ?? (75 + (charLevelNum - 1) * 35))
  );
  const xpPct = Math.min(100, Math.round(((character.xp || 0) / nextLevelXp) * 100));
  const skillsMeta = getScenarioSkillsMeta(scenario || character?.scenario);
  const scenarioKey = scenario || character?.scenario;
  const wardsModel = buildWardsAndPassivesModel(character, ca, t, scenarioKey);
  const buildcraftStatsRows = buildBuildcraftStatsRows(ca, t);
  const comfort = resolveWeatherComfortState(
    weatherComfort ? { weather_comfort: weatherComfort } : session,
    character
  );
  const comfortMeta = comfort ? getComfortBadgeMeta(comfort.comfort_state, t) : null;
  const ComfortIcon = comfortMeta?.Icon || null;
  const comfortTooltip = comfort && comfortMeta
    ? [
        comfortMeta.label,
        comfort.protection_sources?.length
          ? t('character.comfort_protected_hint', {
              sources: comfort.protection_sources.join(', '),
              defaultValue: `Protected by: ${comfort.protection_sources.join(', ')}`,
            })
          : '',
        comfort.comfort_state === 'cozy' || comfort.cozy_indoor_recovery_bonus > 0
          ? t(
              'character.comfort_cozy_recovery_hint',
              '+10% recovery boost when resting or enjoying warm treats indoors'
            )
          : '',
        comfort.prose_summary || '',
      ]
        .filter(Boolean)
        .join(' — ')
    : '';

  const explicitBuffsList = Array.isArray(activeConsumableBuffs)
    ? activeConsumableBuffs
    : Array.isArray(character?.active_consumable_buffs)
      ? character.active_consumable_buffs
      : Array.isArray(character?.data?.active_consumable_buffs)
        ? character.data.active_consumable_buffs
        : Array.isArray(session?.active_consumable_buffs)
          ? session.active_consumable_buffs
          : null;
  const resolvedConsumableBuffs = (
    explicitBuffsList !== null ? explicitBuffsList : deriveFallbackConsumableBuffs(statusList)
  ).filter((b) => b && typeof b === 'object' && String(b.name || '').trim());

  return (
    <div className="space-y-3 select-none">
      
      {/* Hero Header */}
      <div className="space-y-2 border-b border-fantasy-border/35 pb-3">
        <div className="flex items-center gap-2.5">
          <div className="grid place-items-center w-10 h-10 rounded-full bg-fantasy-accent/15 text-fantasy-accent font-bold shrink-0">
            {(character.name || '?').charAt(0).toUpperCase()}
          </div>
          <div className="min-w-0 flex-1">
            <h2 className="hk-display font-bold text-lg text-gray-50 leading-tight break-words">{character.name}</h2>
            <p className="text-xs text-gray-400 leading-snug break-words" title={`Lv.${character.level || 1} ${character.char_class || character.class_name || 'Adventurer'}`}>
              <span className="text-fantasy-accent font-semibold">Lv.{character.level || 1}</span> {character.char_class || character.class_name || 'Adventurer'}
            </p>
            {aptitudeLabel && (
              <div className="mt-1">
                <span
                  data-testid="aptitude-crest-pill"
                  className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full border text-[10.5px] font-bold leading-snug ${
                    aptitudeIsApex
                      ? 'bg-gradient-to-r from-amber-500/25 via-yellow-400/25 to-amber-500/25 border-amber-400/75 text-amber-200'
                      : 'bg-indigo-950/60 border-indigo-600/55 text-indigo-200'
                  }`}
                >
                  {aptitudeIsApex ? (
                    <Crown size={11} className="text-amber-300 shrink-0" aria-hidden="true" />
                  ) : (
                    <Sparkles size={11} className="text-indigo-300 shrink-0" aria-hidden="true" />
                  )}
                  <span>{aptitudeLabel}</span>
                </span>
              </div>
            )}
          </div>
          <CurrencyBadge
            amount={character.gold !== undefined ? character.gold : 0}
            scenario={scenario || character?.scenario}
            size="lg"
          />
        </div>
        <div className="flex items-center gap-1 flex-wrap text-xs text-gray-300">
          {character.race && <span className="hk-chip">{formatRace(character.race, t)}</span>}
          {character.gender && (() => {
            const gInfo = formatGender(character.gender, t);
            return (
              <span className="hk-chip">
                {gInfo ? `${gInfo.symbol ? `${gInfo.symbol} ` : ''}${gInfo.label}` : character.gender}
              </span>
            );
          })()}
          {(() => {
            const rawAgeForBadge = character?.age_group || character?.appearance?.age_group || '';
            const normRawForBadge = rawAgeForBadge ? normalizePlayerAgeGroupClient(rawAgeForBadge) : '';
            const displayAgeGroup = isAgeLocked
              ? (playerProfile?.age_group || playerProfile?.age_bracket || 'teen')
              : isAdultFieldAgent && !ADULT_AGE_GROUP_SET.has(normRawForBadge)
                ? (ADULT_AGE_GROUP_SET.has(normalizePlayerAgeGroupClient(playerProfile?.age_group))
                    ? playerProfile?.age_group
                    : 'young_adult')
                : (rawAgeForBadge || playerProfile?.age_group || playerProfile?.age_bracket || '');
            const ageBadgeInfo = formatAgeCategory(displayAgeGroup, t);
            if (!playerProfile?.badge_label && !ageBadgeInfo) return null;
            const roleSuffix = playerProfile?.is_student
              ? ` • ${t('scene.student_tag', 'Student')}`
              : playerProfile?.is_adult_field_agent
              ? ` • ${t('character.role_field_agent', 'Field Agent')}`
              : '';
            const badgeText = ageBadgeInfo
              ? `${ageBadgeInfo.label}${roleSuffix}`
              : (playerProfile?.badge_label || '');
            const badgeStyle = playerProfile?.is_student
              ? 'bg-sky-950/70 border-sky-700/60 text-sky-200'
              : playerProfile?.is_adult_field_agent
              ? 'bg-emerald-950/70 border-emerald-700/60 text-emerald-200'
              : (ageBadgeInfo?.pillClass || 'bg-emerald-950/70 border-emerald-700/60 text-emerald-200');
            return (
              <span className={`px-2 py-0.5 rounded-md border font-semibold text-xs ${badgeStyle}`}>
                {badgeText}
              </span>
            );
          })()}
          {playerProfile?.is_student && playerProfile?.student_grade && (
            <span className="hk-chip text-indigo-200 border-indigo-700/50 bg-indigo-950/50">
              {playerProfile.student_grade}
            </span>
          )}
          <button
            type="button"
            onClick={() => setShowAppearanceModal(true)}
            className="px-2.5 py-0.5 rounded-md bg-fantasy-accent/15 hover:bg-fantasy-accent/25 border border-fantasy-accent/40 text-amber-200 font-semibold text-xs flex items-center gap-1 transition-colors"
            title={t('character.customize_build_tooltip', 'Click to customize height & physique')}
          >
            <span>📐 {[formatStature(charStature, t), formatPhysique(charPhysique, t)].filter(Boolean).join(' • ')}</span>
          </button>
              {isNsfw && (isFemale || Boolean(character.appearance?.breast_size || character.breast_size)) && (
                <button
                  type="button"
                  onClick={() => setShowAppearanceModal(true)}
                  className="px-2.5 py-0.5 rounded-md bg-pink-950/70 hover:bg-pink-900/90 border border-pink-700/70 text-pink-300 font-semibold text-xs flex items-center gap-1 transition-colors"
                  title={t('character.customize_breast_tooltip', 'Click to customize breast size & tactile flavor')}
                >
                  {(() => {
                    const rawBSize = character.appearance?.breast_size || character.breast_size || 'Modest B-Cup';
                    const rawTex = character.appearance?.asset_texture || character.asset_texture || '';
                    const fused = formatFusedAsset(rawBSize, rawTex, false, t);
                    return (
                      <span>🔞 {t('anatomy.breast_size', 'Breast Size')}: {fused}</span>
                    );
                  })()}
                </button>
              )}
              {isNsfw && isMale && (
                <button
                  type="button"
                  onClick={() => setShowAppearanceModal(true)}
                  className="px-2.5 py-0.5 rounded-md bg-purple-950/70 hover:bg-purple-900/90 border border-purple-700/70 text-purple-300 font-semibold text-xs flex items-center gap-1 transition-colors"
                  title={t('character.customize_penis_tooltip', 'Click to customize penis size & tactile flavor')}
                >
                  {(() => {
                    const rawPSize = character.appearance?.penis_size || character.penis_size || 'Average';
                    const rawTex = character.appearance?.asset_texture || character.asset_texture || '';
                    const fused = formatFusedAsset(rawPSize, rawTex, true, t);
                    return (
                      <span>🔞 {t('anatomy.penis_size', 'Penis Size')}: {fused}</span>
                    );
                  })()}
                </button>
              )}
              {isNsfw && !feralRearExcluded && (
                <button
                  type="button"
                  onClick={() => setShowAppearanceModal(true)}
                  className="px-2.5 py-0.5 rounded-md bg-rose-950/70 hover:bg-rose-900/90 border border-rose-700/70 text-rose-200 font-semibold text-xs flex items-center gap-1 transition-colors"
                  title={t('character.customize_rear_tooltip', 'Click to customize rear size & tactile flavor')}
                >
                  {(() => {
                    const rawRSize = character.appearance?.rear_size || character.rear_size || 'average';
                    const rawRTex = character.appearance?.rear_texture || character.rear_texture || '';
                    const fusedRear = formatFusedRear(rawRSize, rawRTex, t).label || rawRSize;
                    return (
                      <span>🍑 {t('anatomy.rear_size', 'Rear')}: {fusedRear}</span>
                    );
                  })()}
                </button>
              )}
        </div>
      </div>

      {/* Roleplay Mode Notice */}
      {isNonCombat && (
        <div className="bg-cyan-950/40 border border-cyan-800/60 px-3 py-1.5 rounded-lg text-xs text-cyan-200 flex items-center gap-2 shadow-sm">
          <Sparkles size={14} className="text-cyan-400 shrink-0" />
          <span className="leading-tight">{t('stats.social_scenario_notice', 'Social / Roleplay Scenario: Attributes scale social influence and stamina.')}</span>
        </div>
      )}

      {/* Status Effect & Clothing Status Strip (Above Vitals) */}
      <div className="space-y-2 pb-2.5 border-b border-fantasy-border/35 text-xs">
        <div className="flex items-start justify-between gap-2">
          <span className="text-gray-300 font-medium flex items-center gap-1.5 min-w-0 pt-0.5">
            <Activity size={14} className="text-amber-400 shrink-0" />
            <span className="leading-snug break-words">{t('stats.status_effect', 'Status Effect')}:</span>
          </span>
          {statusList && statusList.length > 0 ? (
            <div className="flex flex-wrap justify-end gap-1">
              {statusList.map((eff, idx) => (
                <StatusEffectBadge key={idx} effect={eff} />
              ))}
            </div>
          ) : (
            <span className="font-semibold text-gray-400 bg-gray-500/15 px-2.5 py-0.5 rounded-lg border border-fantasy-border/35 text-xs shrink-0">
              {t('stats.status_none', 'None')}
            </span>
          )}
        </div>

        {character.clothing_status && (
          <div className="flex items-center justify-between gap-2">
            <span className="text-gray-300 font-medium flex items-center gap-1.5 min-w-0">
              <Shirt size={14} className="text-sky-400 shrink-0" />
              <span className="leading-snug break-words">{t('stats.clothing_status', 'Clothing Status')}:</span>
            </span>
            <span className="font-semibold text-gray-100 bg-gray-500/15 px-2.5 py-0.5 rounded-lg border border-fantasy-border/40 text-xs shrink-0">
              {character.clothing_status}
            </span>
          </div>
        )}

        {comfort && comfortMeta && ComfortIcon && (
          <div
            data-testid="character-weather-comfort"
            className="flex flex-wrap items-center justify-between gap-2 pt-0.5"
          >
            <span className="text-gray-300 font-medium flex items-center gap-1.5">
              <Thermometer size={14} className="text-sky-400 shrink-0" aria-hidden="true" />
              <span>{t('character.weather_comfort_title', 'Weather & Attire')}:</span>
            </span>
            <div className="flex flex-wrap items-center justify-end gap-1.5">
              <span
                data-testid="character-comfort-pill"
                title={comfortTooltip}
                className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[11px] font-semibold leading-snug ${comfortMeta.badgeClass}`}
              >
                <ComfortIcon size={12} className={comfortMeta.colorClass} aria-hidden="true" />
                <span>{comfortMeta.label}</span>
              </span>

              {comfort.festival_attire_active && (
                <span
                  data-testid="character-festival-attire-pill"
                  title={t(
                    'character.festival_attire_tooltip',
                    'Festive attire grants a warm social impression bonus during active celebrations.'
                  )}
                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold leading-snug bg-amber-500/15 text-amber-200 border border-amber-400/35"
                >
                  <Sparkles size={11} className="text-amber-300 shrink-0" aria-hidden="true" />
                  <span>{t('character.festival_attire_badge', 'Festival Attire')}</span>
                </span>
              )}

              {comfort.umbrella_shared_with && (
                <span
                  data-testid="character-umbrella-shared-pill"
                  title={
                    comfort.prose_summary ||
                    t('character.umbrella_shared_tooltip', {
                      name: comfort.umbrella_shared_with,
                      defaultValue: `Sharing outdoor cover with ${comfort.umbrella_shared_with}.`,
                    })
                  }
                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold leading-snug bg-sky-500/15 text-sky-200 border border-sky-400/35"
                >
                  <Umbrella size={11} className="text-sky-300 shrink-0" aria-hidden="true" />
                  <span>
                    {t('character.umbrella_shared_badge', {
                      name: comfort.umbrella_shared_with,
                      defaultValue: `Sharing with ${comfort.umbrella_shared_with}`,
                    })}
                  </span>
                </span>
              )}
            </div>
          </div>
        )}

        {/* Active Consumable Buff Pills */}
        <div
          data-testid="active-consumable-buffs-section"
          className="space-y-1.5 pt-1 border-t border-fantasy-border/25"
        >
          <div className="flex items-center gap-1.5 text-gray-300 font-medium">
            <FlaskConical size={13} className="text-emerald-400 shrink-0" aria-hidden="true" />
            <span className="leading-snug break-words">
              {t('consumables.active_buffs_title', 'Active Consumable Buffs')}
            </span>
          </div>

          {resolvedConsumableBuffs.length === 0 ? (
            <p
              data-testid="active-consumable-buffs-empty"
              className="text-[11px] text-gray-400 leading-snug break-words px-2 py-1 rounded-lg bg-black/30 border border-fantasy-border/35"
            >
              {t('consumables.no_active_buffs', 'No active meal, drink, elixir, or coating buffs.')}
            </p>
          ) : (
            <div data-testid="active-consumable-buffs-list" className="flex flex-wrap gap-1.5">
              {resolvedConsumableBuffs.map((buff, idx) => {
                const slotKey = normalizeConsumableSlotKey(buff.slot || buff.category);
                const slotMeta = CONSUMABLE_SLOT_META[slotKey] || CONSUMABLE_SLOT_META.elixir;
                const SlotIcon = slotMeta.Icon;
                const isNegative = Boolean(buff.is_negative);
                const pillStyle = isNegative
                  ? 'bg-rose-950/55 border-rose-700/65 text-rose-100'
                  : slotMeta.pillClass;
                const slotTextStyle = isNegative ? 'text-rose-300' : slotMeta.slotClass;

                const remMinutes =
                  buff.remaining_minutes !== null && buff.remaining_minutes !== undefined
                    ? Number(buff.remaining_minutes)
                    : null;
                const remTurns =
                  buff.remaining_turns !== null && buff.remaining_turns !== undefined
                    ? Number(buff.remaining_turns)
                    : null;
                const durationText =
                  remMinutes !== null && Number.isFinite(remMinutes) && remMinutes > 0
                    ? t('consumables.remaining_minutes', {
                        minutes: remMinutes,
                        defaultValue: `${remMinutes}m`,
                      })
                    : remTurns !== null && Number.isFinite(remTurns) && remTurns > 0
                      ? t('consumables.remaining_turns', {
                          turns: remTurns,
                          defaultValue: `${remTurns}t`,
                        })
                      : null;

                const thermalKey = String(buff.thermal_effect || '').trim().toLowerCase();
                const thermalMeta = THERMAL_EFFECT_META[thermalKey] || null;
                const ThermalIcon = thermalMeta?.Icon || null;

                const rawSummaryBadges = Array.isArray(buff.summary_badges)
                  ? buff.summary_badges
                  : [];
                const displayBadges = rawSummaryBadges
                  .map((b) => String(b || '').trim())
                  .filter((b) => {
                    if (!b) return false;
                    if (thermalMeta && b.toLowerCase() === thermalKey) return false;
                    return true;
                  })
                  .map((b) => {
                    const mappedKey = CONSUMABLE_BADGE_KEY_MAP[b.toLowerCase()];
                    return mappedKey ? t(mappedKey, b) : b;
                  });

                return (
                  <div
                    key={`${slotKey}-${buff.name}-${idx}`}
                    data-testid={`consumable-buff-pill-${slotKey}`}
                    className={`flex flex-col gap-1 px-2.5 py-1.5 rounded-lg border text-[11px] leading-snug max-w-full min-w-0 ${pillStyle}`}
                  >
                    <div className="flex flex-wrap items-center gap-1.5">
                      <SlotIcon size={12} className={`${slotTextStyle} shrink-0`} aria-hidden="true" />
                      <span
                        data-testid={`consumable-buff-slot-${slotKey}`}
                        className={`text-[10px] font-bold uppercase tracking-wider leading-snug ${slotTextStyle}`}
                      >
                        {t(slotMeta.labelKey, slotMeta.fallback)}
                      </span>
                      <span className="font-semibold leading-snug break-words">
                        {translateConsumableCondition(buff.name, t)}
                      </span>
                      {durationText && (
                        <span
                          data-testid={`consumable-buff-duration-${slotKey}`}
                          className="font-mono tabular-nums text-[10px] px-1.5 py-0.5 rounded bg-black/35 border border-current/25 font-bold leading-none"
                        >
                          {durationText}
                        </span>
                      )}
                      {thermalMeta && ThermalIcon && (
                        <span
                          data-testid={`consumable-buff-thermal-${slotKey}`}
                          className={`inline-flex items-center gap-1 text-[10px] px-1.5 py-0.5 rounded border font-semibold leading-none ${thermalMeta.chipClass}`}
                        >
                          <ThermalIcon size={10} className="shrink-0" aria-hidden="true" />
                          <span>{t(thermalMeta.labelKey, thermalMeta.fallback)}</span>
                        </span>
                      )}
                    </div>
                    {displayBadges.length > 0 && (
                      <div className="flex flex-wrap gap-1">
                        {displayBadges.map((badgeLabel, bIdx) => (
                          <span
                            key={`${slotKey}-sb-${bIdx}`}
                            className="text-[10px] px-1.5 py-0.5 rounded bg-black/30 border border-current/20 font-mono leading-snug break-words"
                          >
                            {badgeLabel}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>

      {/* Vitals (HP, Temp Shield & MP) */}
      <div className="space-y-2 pb-3 border-b border-fantasy-border/35">
        {tempHp > 0 && (
          <div className="flex justify-end mb-0.5">
            <span className="text-[10px] font-mono font-bold px-2 py-0.5 rounded bg-cyan-950/90 text-cyan-300 border border-cyan-600/70 flex items-center gap-1">
              <Shield size={10} /> +{tempHp} {t('inventory.shield', 'Shield')}
            </span>
          </div>
        )}
        <StatBar 
          label={t('stats.hp')} current={character.hp} max={character.max_hp} 
          icon={Heart} color={{ text: 'text-health', bg: 'bg-health' }} 
          extraText={tempHp > 0 ? `+${tempHp} Shield` : null}
        />
        <StatBar 
          label={t('stats.mp')} current={character.mp} max={character.max_mp} 
          icon={Zap} color={{ text: 'text-mana', bg: 'bg-mana' }} 
        />
        {/* XP Bar */}
        <div className="pt-1.5 border-t border-fantasy-border/30 space-y-1">
          <div className="flex justify-between items-center text-xs text-gray-200">
            <span className="uppercase font-semibold tracking-wider text-gray-400 text-[11px] flex items-center gap-1">
              <Sparkles size={11} className="text-purple-400" />
              <span>{t('stats.xp')}</span>
            </span>
            <span className="font-mono tabular-nums text-xs font-semibold text-purple-200">{character.xp || 0} / {nextLevelXp} XP ({xpPct}%)</span>
          </div>
          <div className="h-2 w-full bg-black/80 rounded-full overflow-hidden border border-fantasy-border/50 p-0.5">
            <div 
              className="h-full bg-purple-500 rounded-full transition-all duration-500 ease-out"
              style={{ width: `${xpPct}%` }}
            />
          </div>
        </div>
      </div>

      {/* Pending Stat Points Alert */}
      {pendingPoints > 0 && (
        <div className="bg-amber-950/45 border border-amber-500/60 p-2.5 rounded-lg flex items-center justify-between text-xs text-amber-200 shadow-sm animate-pulse">
          <div className="flex items-center gap-1.5">
            <Sparkles size={14} className="text-amber-400" />
            <span className="font-bold">
              {pendingPoints === 1
                ? t('stats.unspent_points_one', { count: 1, defaultValue: '1 unspent point!' })
                : t('stats.unspent_points_other', { count: pendingPoints, defaultValue: `${pendingPoints} unspent points!` })}
            </span>
          </div>
          <span className="text-[11px] uppercase font-extrabold text-amber-300 tracking-wider bg-amber-900/50 px-2 py-0.5 rounded border border-amber-600/50">
            {t('stats.allocate_below', 'Allocate Below')}
          </span>
        </div>
      )}

      {/* Core Attributes Grouped Grid (Body / Mind / Fate) */}
      <div className="space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <button
            type="button"
            onClick={() => setSpecialOpen((v) => !v)}
            aria-expanded={specialOpen}
            className="flex-1 py-1 text-xs uppercase font-bold text-gray-200 hover:text-fantasy-accent tracking-wider flex justify-between items-center transition-colors min-w-0"
          >
            <span className="flex items-center gap-1.5 min-w-0 text-left">
              <Sparkles size={14} className="text-amber-400 shrink-0" />
              <span className="leading-snug break-words">{t('stats.core_attributes', 'Core Attributes')}</span>
            </span>
            <ChevronDown
              size={14}
              className={`text-gray-400 shrink-0 transition-transform duration-200 ${specialOpen ? 'rotate-180' : ''}`}
            />
          </button>
          {(onRespecAttributes || respecInfo) && (() => {
            const blocked = respecInfo?.blocked_reason || null;
            const respecBlockedTooltipMap = {
              in_combat: t('stats.respec_blocked_in_combat', 'Cannot retrain attributes during combat.'),
              in_combat_sim: t('stats.respec_blocked_in_combat_sim', 'Cannot retrain attributes inside the Combat Simulation Room.'),
              in_desire_room: t('stats.respec_blocked_in_desire_room', 'Cannot retrain attributes inside the Room of Desires.'),
              not_in_safe_hub: t('stats.respec_blocked_not_safe_hub', 'Retraining is only available at a safe hub (home, clinic, shrine, dojo, or faction HQ).'),
              insufficient_gold: t('stats.respec_blocked_insufficient_gold', {
                gold: Number(respecInfo?.gold_cost || 0),
                defaultValue: `Insufficient gold (${Number(respecInfo?.gold_cost || 0)}G required).`,
              }),
            };
            const blockedTooltip = blocked ? (respecBlockedTooltipMap[blocked] || blocked) : undefined;
            return (
              <button
                type="button"
                data-testid="respec-attributes-btn"
                disabled={Boolean(processingTurn || blocked)}
                title={blockedTooltip}
                onClick={() => {
                  setRespecError(null);
                  setShowRespecModal(true);
                }}
                className="px-2 py-1 rounded-lg border border-fantasy-border/65 bg-black/45 hover:bg-fantasy-accent/15 hover:border-fantasy-accent/55 text-[10.5px] font-bold text-gray-200 inline-flex items-center gap-1 leading-snug transition-colors disabled:opacity-45 disabled:cursor-not-allowed shrink-0"
              >
                <RotateCcw size={11} aria-hidden="true" />
                <span>{t('stats.retrain_attributes', 'Retrain Attributes')}</span>
              </button>
            );
          })()}
        </div>

        <CollapsibleSection isOpen={specialOpen}>
          <div className="space-y-2.5 pt-0.5">
            {isOverCapacity && (
              <div
                data-testid="over-capacity-banner"
                role="alert"
                className="p-2 rounded-lg bg-rose-950/60 border border-rose-500/60 text-[11px] text-rose-100 flex items-start gap-1.5 leading-snug break-words"
              >
                <AlertTriangle size={13} className="text-rose-300 shrink-0 mt-0.5" aria-hidden="true" />
                <span>
                  {t(
                    'stats.over_capacity_banner',
                    'Over Carry Capacity: Drop or store items to restore full mobility.'
                  )}
                </span>
              </div>
            )}

            {coreAttributeGroups.map((group) => (
              <div
                key={group.id}
                data-testid={`core-group-${group.id}`}
                className="space-y-1.5"
              >
                <div className="text-[10px] font-bold uppercase tracking-[0.14em] text-gray-400 px-0.5 leading-snug break-words">
                  {group.label}
                </div>
                <div className="grid grid-cols-[repeat(auto-fill,minmax(5.6rem,1fr))] gap-2">
                  {group.stats.map((statCode) => {
                    const st = coreStatsByName[statCode];
                    if (!st) return null;
                    const statDelta = Number(specialMods?.deltas?.[st.name] ?? 0);
                    const effectiveVal =
                      specialMods?.effective?.[st.name] ??
                      Math.max(1, Number(st.val ?? 1) + statDelta);
                    const breakdownList = Array.isArray(specialMods?.breakdown?.[st.name])
                      ? specialMods.breakdown[st.name]
                      : [];
                    const breakdownLines = breakdownList
                      .filter((entry) => entry && Number(entry.delta || 0) !== 0)
                      .map((entry) => {
                        const srcLabel = t(`stats.modifier_source.${entry.source}`, entry.source);
                        const dNum = Number(entry.delta);
                        return `${srcLabel}: ${dNum > 0 ? `+${dNum}` : dNum}`;
                      });
                    const tileTooltip =
                      statDelta !== 0
                        ? [
                            `${st.fullLabel}: ${st.val} -> ${effectiveVal} (${statDelta > 0 ? `+${statDelta}` : statDelta})`,
                            ...breakdownLines,
                          ].join(' | ')
                        : st.desc;

                    const isApexStat = apexStat === st.name || Number(st.val || 1) >= 11;
                    const statBps = activeBreakpoints.filter((bp) => bp && bp.stat === st.name);
                    const allocPreview = allocationPreviewMap[st.name] || null;
                    const isApexStep = Boolean(
                      allocPreview ? allocPreview.is_apex_step : Number(st.val || 1) === 10
                    );
                    const canAllocateThis = Boolean(
                      pendingPoints > 0 &&
                        Number(st.val || 1) < 11 &&
                        (allocPreview
                          ? allocPreview.eligible
                          : isApexStep
                            ? charLevelNum >= 15 && pendingPoints >= 2 && !apexStat
                            : pendingPoints >= 1)
                    );
                    const blockedReason = allocPreview?.blocked_reason || null;
                    const allocBlockedHint =
                      blockedReason === 'apex_level_locked'
                        ? t('stats.apex_blocked_level', 'Requires Level 15+')
                        : blockedReason === 'apex_insufficient_points'
                          ? t('stats.apex_blocked_points', 'Requires 2 unspent attribute points')
                          : blockedReason === 'apex_already_claimed'
                            ? t('stats.apex_blocked_claimed', 'Tier-11 Apex already claimed on another attribute')
                            : `Add +1 to ${st.fullLabel}`;

                    const previewLines =
                      hoveredAllocStat === st.name && allocPreview
                        ? formatAllocationDeltaSummary(allocPreview, isNonCombat, t)
                        : [];

                    return (
                      <div
                        key={st.key}
                        data-testid={`special-stat-${st.name.toLowerCase()}`}
                        title={tileTooltip}
                        className={`bg-gradient-to-b from-black/55 to-black/80 p-2.5 rounded-lg border transition-all flex flex-col justify-between min-h-[5.5rem] shadow-sm relative group ${
                          isApexStat
                            ? 'border-amber-400/80 ring-1 ring-amber-400/35'
                            : 'border-fantasy-border/70 hover:border-fantasy-accent/60'
                        }`}
                      >
                        <div>
                          <div className="flex items-center justify-between gap-1">
                            <span className="text-xs font-bold text-gray-200 uppercase tracking-wider">{st.label}</span>
                            {isApexStat ? (
                              <span
                                data-testid={`apex-badge-${st.name.toLowerCase()}`}
                                className="px-1.5 py-0.5 rounded bg-gradient-to-r from-amber-500/35 via-yellow-400/35 to-amber-500/35 border border-amber-400 text-[9px] font-extrabold uppercase tracking-wider text-amber-200 leading-none"
                              >
                                {t('stats.apex_badge', 'APEX')}
                              </span>
                            ) : (
                              <span className="text-[11px] opacity-75">{st.icon}</span>
                            )}
                          </div>
                          <div className="text-[10.5px] text-gray-400 font-medium leading-tight break-words" title={st.desc}>
                            {st.fullLabel}
                          </div>
                        </div>

                        <div className="flex items-baseline justify-center gap-1 my-0.5 flex-wrap">
                          <span className="font-mono tabular-nums text-xl font-bold text-amber-300">{st.val}</span>
                          {statDelta !== 0 && (
                            <span
                              data-testid={`special-delta-${st.name.toLowerCase()}`}
                              className={`font-mono tabular-nums text-xs font-bold px-1 py-0.5 rounded border leading-none ${
                                statDelta > 0
                                  ? 'text-emerald-300 bg-emerald-950/70 border-emerald-600/50'
                                  : 'text-rose-300 bg-rose-950/70 border-rose-600/50'
                              }`}
                            >
                              {statDelta > 0 ? `+${statDelta}` : statDelta}
                            </span>
                          )}
                        </div>

                        {statBps.length > 0 && (
                          <div className="flex flex-wrap justify-center gap-1 mb-1">
                            {statBps.map((bp) => (
                              <span
                                key={bp.id}
                                title={t(isNonCombat ? bp.non_combat_summary_key : bp.summary_key, bp.title)}
                                className={`px-1 py-0.5 rounded text-[9px] font-mono font-bold border leading-none ${
                                  bp.is_apex
                                    ? 'bg-amber-500/25 border-amber-400/70 text-amber-200'
                                    : 'bg-indigo-950/65 border-indigo-600/55 text-indigo-200'
                                }`}
                              >
                                T{bp.tier}
                              </span>
                            ))}
                          </div>
                        )}

                        {pendingPoints > 0 && Number(st.val || 1) < 11 && (
                          <div className="relative">
                            <button
                              type="button"
                              onClick={() => {
                                if (isApexStep) {
                                  setApexError(null);
                                  setApexModalStat(st.name);
                                } else {
                                  handleAllocate(st.name);
                                }
                              }}
                              onMouseEnter={() => setHoveredAllocStat(st.name)}
                              onMouseLeave={() =>
                                setHoveredAllocStat((cur) => (cur === st.name ? null : cur))
                              }
                              onFocus={() => setHoveredAllocStat(st.name)}
                              onBlur={() =>
                                setHoveredAllocStat((cur) => (cur === st.name ? null : cur))
                              }
                              disabled={allocating !== null || !canAllocateThis}
                              className={`mt-0.5 flex items-center justify-center gap-0.5 w-full py-0.5 rounded text-[10px] font-bold transition-all disabled:opacity-45 disabled:cursor-not-allowed border ${
                                isApexStep
                                  ? 'bg-amber-500/30 hover:bg-amber-500/45 text-amber-200 border-amber-400/70'
                                  : 'bg-amber-500/25 hover:bg-amber-500/40 text-amber-300 border-amber-500/50'
                              }`}
                              title={allocBlockedHint}
                            >
                              <Plus size={10} />
                              <span>{isApexStep ? t('stats.apex_badge', 'APEX') : t('stats.add', 'Add')}</span>
                            </button>

                            {previewLines.length > 0 && (
                              <div
                                data-testid={`allocation-delta-preview-${st.name.toLowerCase()}`}
                                role="status"
                                className="mt-1 p-1.5 rounded-md bg-black/95 border border-amber-500/45 text-[10px] text-amber-100 leading-snug break-words space-y-0.5 shadow-lg"
                              >
                                {previewLines.map((line, pIdx) => (
                                  <div key={pIdx}>{line}</div>
                                ))}
                              </div>
                            )}
                          </div>
                        )}
                      </div>
                    );
                  })}

                  {group.id === 'fate' && (
                    <div
                      className={`bg-gradient-to-b from-black/55 to-black/80 p-2.5 rounded-lg border flex flex-col justify-between min-h-[5.5rem] shadow-sm text-center ${
                        isOverCapacity
                          ? 'border-rose-500/75 bg-rose-950/30'
                          : 'border-fantasy-border/70'
                      }`}
                    >
                      <div>
                        <div className="text-xs font-bold text-gray-300 uppercase tracking-wider leading-snug break-words">
                          {t('stats.slots_label', 'Slots')}
                        </div>
                        <div className="text-[10.5px] text-gray-400 font-medium leading-snug break-words">
                          {t('character.capacity', 'Capacity')}
                        </div>
                      </div>
                      <div
                        className={`font-mono tabular-nums text-xs sm:text-[0.875rem] font-bold my-auto ${
                          isOverCapacity ? 'text-rose-200' : 'text-gray-200'
                        }`}
                      >
                        {character.used_inventory_slots ?? 0} / {character.inventory_capacity ?? 10}
                      </div>
                    </div>
                  )}
                </div>
              </div>
            ))}

            {/* Active Breakpoint Pills */}
            {activeBreakpoints.length > 0 && (
              <div
                data-testid="active-breakpoints-list"
                className="pt-1.5 border-t border-fantasy-border/30 space-y-1.5"
              >
                <div className="text-[10px] font-bold uppercase tracking-[0.14em] text-gray-400 leading-snug break-words">
                  {t('stats.active_breakpoints', 'Active Breakpoints')}
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {activeBreakpoints.map((bp) => {
                    const bpTitle = t(`attr.breakpoint.${bp.id}.title`, bp.title || bp.id);
                    const summaryText = t(
                      isNonCombat ? bp.non_combat_summary_key : bp.summary_key,
                      ''
                    );
                    return (
                      <div
                        key={bp.id}
                        data-testid={`breakpoint-pill-${bp.id}`}
                        title={summaryText}
                        className={`px-2 py-1 rounded-lg border text-[10.5px] leading-snug break-words max-w-full ${
                          bp.is_apex
                            ? 'bg-amber-950/60 border-amber-400/70 text-amber-100'
                            : 'bg-indigo-950/45 border-indigo-600/50 text-indigo-100'
                        }`}
                      >
                        <div className="font-bold flex flex-wrap items-center gap-1">
                          <span className="font-mono text-[9.5px] px-1 py-0.5 rounded bg-black/40 border border-current/25">
                            {bp.stat} {bp.tier}
                          </span>
                          <span>{bpTitle}</span>
                        </div>
                        {summaryText && (
                          <p className="text-[10px] opacity-85 mt-0.5 leading-snug break-words">
                            {summaryText}
                          </p>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>
            )}
          </div>
        </CollapsibleSection>
      </div>

      {/* Derived Combat Attributes Grid */}
      <div className="pt-1.5 border-t border-fantasy-border/40 space-y-1.5">
        <button
          type="button"
          onClick={() => setCombatStatsOpen((v) => !v)}
          aria-expanded={combatStatsOpen}
          className="w-full py-1 text-xs uppercase font-bold text-gray-300 hover:text-fantasy-accent tracking-wider flex justify-between items-center transition-colors"
        >
          <span className="flex items-center gap-1.5 min-w-0 text-left">
            <Swords size={14} className="text-rose-400 shrink-0" />
            <span className="leading-snug break-words">{t('stats.combat_tactical_stats', 'Combat & Tactical Stats')}</span>
          </span>
          <ChevronDown
            size={14}
            className={`text-gray-400 shrink-0 transition-transform duration-200 ${combatStatsOpen ? 'rotate-180' : ''}`}
          />
        </button>
        <CollapsibleSection isOpen={combatStatsOpen}>
          <div className="grid grid-cols-[repeat(auto-fill,minmax(4.6rem,1fr))] gap-1.5 text-center pt-0.5">
            {combatGrid.map((cg) => (
              <div key={cg.label} className="bg-black/45 border border-fantasy-border/60 hover:border-fantasy-border/90 rounded-lg p-2 shadow-sm transition-colors">
                <div className="text-[10px] font-bold text-gray-400 uppercase leading-snug break-words">{cg.label}</div>
                <div className="text-[13px] font-mono tabular-nums font-bold text-gray-100 mt-0.5">{cg.val}</div>
              </div>
            ))}
          </div>
          {isMixedDualWield && (
            <div className="grid grid-cols-2 gap-1.5 pt-1.5 text-center">
              <div
                data-testid="combat-mixed-melee-power"
                className="bg-amber-950/35 border border-amber-600/45 rounded-lg p-2 shadow-sm"
              >
                <div className="text-[10px] font-bold text-amber-300 uppercase leading-snug break-words">
                  {t('equipment.melee_power', 'Melee Power')}
                </div>
                <div className="text-[13px] font-mono tabular-nums font-bold text-amber-100 mt-0.5">
                  {mixedMeleePower}
                </div>
              </div>
              <div
                data-testid="combat-mixed-ranged-power"
                className="bg-cyan-950/35 border border-cyan-600/45 rounded-lg p-2 shadow-sm"
              >
                <div className="text-[10px] font-bold text-cyan-300 uppercase leading-snug break-words">
                  {t('equipment.ranged_power', 'Ranged Power')}
                </div>
                <div className="text-[13px] font-mono tabular-nums font-bold text-cyan-100 mt-0.5">
                  {mixedRangedPower}
                </div>
              </div>
            </div>
          )}
          {buildcraftStatsRows.length > 0 && (
            <div data-testid="character-buildcraft-stats" className="pt-2 space-y-1">
              <div className="text-[10.5px] font-bold uppercase tracking-wider text-gray-400 leading-snug break-words">
                {t('character.buildcraft_stats_label', 'Buildcraft Combat Stats')}
              </div>
              <div className="flex flex-wrap gap-1.5">
                {buildcraftStatsRows.map((row) => (
                  <span
                    key={row.key}
                    className="inline-flex flex-wrap max-w-full min-w-0 items-center gap-1 px-2 py-0.5 rounded-md border text-[11px] font-semibold leading-snug break-words bg-amber-950/40 text-amber-100 border-amber-700/50"
                  >
                    <span>{row.label}</span>
                    <span className="font-mono tabular-nums text-amber-300">{row.display}</span>
                  </span>
                ))}
              </div>
            </div>
          )}
        </CollapsibleSection>
      </div>

      {/* Collapsible Wards, Resistances & Gear Passives */}
      <div className="pt-1.5 border-t border-fantasy-border/40 space-y-1.5">
        <button
          type="button"
          data-testid="character-wards-toggle"
          onClick={() => setWardsOpen((v) => !v)}
          aria-expanded={wardsOpen}
          className="w-full py-1 text-xs uppercase font-bold text-gray-300 hover:text-fantasy-accent tracking-wider flex justify-between items-center gap-2 transition-colors"
        >
          <span className="flex items-center gap-1.5 min-w-0 text-left">
            <ShieldCheck size={14} className="text-cyan-400 shrink-0" aria-hidden="true" />
            <span className="leading-snug break-words">
              {t('character.wards_passives_title', 'Wards, Resistances & Gear Passives')}
            </span>
          </span>
          <ChevronDown
            size={14}
            className={`text-gray-400 shrink-0 transition-transform duration-200 ${wardsOpen ? 'rotate-180' : ''}`}
          />
        </button>
        <CollapsibleSection isOpen={wardsOpen}>
          <div data-testid="character-wards-section" className="space-y-2.5 pt-0.5 text-xs">
            {!wardsModel.hasAny ? (
              <p
                data-testid="character-wards-empty"
                className="text-[11px] text-gray-400 leading-snug break-words px-2 py-1.5 rounded-lg bg-black/35 border border-fantasy-border/40"
              >
                {t('character.no_wards_or_passives', 'No active wards, resistances, or gear passives.')}
              </p>
            ) : (
              <>
                {wardsModel.groupedWardRows.length > 0 && (
                  <div data-testid="character-grouped-wards" className="space-y-1">
                    <div className="text-[10.5px] font-bold uppercase tracking-wider text-gray-400 leading-snug break-words">
                      {t('character.grouped_wards_label', 'Grouped Wards')}
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {wardsModel.groupedWardRows.map((row) => (
                        <span
                          key={row.key}
                          className={`inline-flex flex-wrap max-w-full min-w-0 items-center gap-1 px-2 py-0.5 rounded-md border text-[11px] font-semibold leading-snug break-words ${row.chipClass}`}
                        >
                          <span>{row.label}</span>
                          <span className="font-mono tabular-nums">
                            {row.pct > 0 ? `+${row.pct}%` : `${row.pct}%`}
                          </span>
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                {wardsModel.resistanceRows.length > 0 && (
                  <div data-testid="character-elemental-resistances" className="space-y-1">
                    <div className="text-[10.5px] font-bold uppercase tracking-wider text-gray-400 leading-snug break-words">
                      {t('character.elemental_resistances_label', 'Elemental Resistances')}
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {wardsModel.resistanceRows.map((row) => (
                        <span
                          key={row.key}
                          className={`inline-flex flex-wrap max-w-full min-w-0 items-center gap-1 px-2 py-0.5 rounded-md border text-[11px] font-semibold leading-snug break-words ${
                            row.pct < 0
                              ? 'bg-rose-950/70 text-rose-200 border-rose-700/60'
                              : 'bg-teal-950/60 text-teal-200 border-teal-700/55'
                          }`}
                        >
                          <span>{row.label}</span>
                          <span className="font-mono tabular-nums">
                            {row.pct > 0 ? `+${row.pct}%` : `${row.pct}%`}
                          </span>
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                {wardsModel.regenRows.length > 0 && (
                  <div data-testid="character-regen-strip" className="space-y-1">
                    <div className="text-[10.5px] font-bold uppercase tracking-wider text-gray-400 leading-snug break-words">
                      {t('character.regen_label', 'Regeneration')}
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {wardsModel.regenRows.map((row) => (
                        <span
                          key={row.key}
                          className="inline-flex flex-wrap max-w-full min-w-0 items-center gap-1 px-2 py-0.5 rounded-md border text-[11px] font-semibold leading-snug break-words bg-emerald-950/55 text-emerald-200 border-emerald-700/55"
                        >
                          <span className="font-mono tabular-nums">{row.display}</span>
                          <span>{row.label}</span>
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                {wardsModel.statusResRows.length > 0 && (
                  <div data-testid="character-status-resistances" className="space-y-1">
                    <div className="text-[10.5px] font-bold uppercase tracking-wider text-gray-400 leading-snug break-words">
                      {t('character.status_resistances_label', 'Status Resistances')}
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {wardsModel.statusResRows.map((row) => (
                        <span
                          key={row.key}
                          className="inline-flex flex-wrap max-w-full min-w-0 items-center gap-1 px-2 py-0.5 rounded-md border text-[11px] font-semibold leading-snug break-words bg-sky-950/55 text-sky-200 border-sky-700/55"
                        >
                          <span>{row.label}</span>
                          <span className="font-mono tabular-nums">
                            {row.pct > 0 ? `+${row.pct}%` : `${row.pct}%`}
                          </span>
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                {(wardsModel.signaturePassiveRows.length > 0 ||
                  wardsModel.anomalousPassiveRows.length > 0) && (
                  <div data-testid="character-active-passives" className="space-y-1.5">
                    <div className="text-[10.5px] font-bold uppercase tracking-wider text-gray-400 leading-snug break-words">
                      {t('character.active_passives_label', 'Active Gear Passives')}
                    </div>
                    <div className="space-y-1">
                      {wardsModel.signaturePassiveRows.map((row) => (
                        <div
                          key={row.key}
                          className="px-2 py-1.5 rounded-md bg-violet-950/45 border border-violet-700/55 text-[11px] leading-snug break-words"
                        >
                          <div className="font-bold text-violet-200 flex items-center gap-1 flex-wrap">
                            <Sparkles size={11} className="text-violet-300 shrink-0" aria-hidden="true" />
                            <span>{row.name}</span>
                          </div>
                          {row.summary && (
                            <p className="text-violet-100/85 mt-0.5 leading-snug break-words">
                              {row.summary}
                            </p>
                          )}
                        </div>
                      ))}
                      {wardsModel.anomalousPassiveRows.length > 0 && (
                        <div className="flex flex-wrap gap-1.5">
                          {wardsModel.anomalousPassiveRows.map((row) => (
                            <span
                              key={row.key}
                              className="inline-flex items-center px-2 py-0.5 rounded-md border text-[11px] font-semibold leading-snug break-words bg-purple-950/60 text-purple-200 border-purple-700/55"
                            >
                              {row.label}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  </div>
                )}

                {wardsModel.purifiedRows.length > 0 && (
                  <div data-testid="character-purified-relics" className="flex flex-wrap gap-1.5">
                    {wardsModel.purifiedRows.map((row) => (
                      <span
                        key={row.key}
                        className="inline-flex items-center gap-1 flex-wrap px-2 py-0.5 rounded-md border text-[11px] font-semibold leading-snug break-words bg-emerald-950/65 text-emerald-200 border-emerald-600/60"
                      >
                        <ShieldCheck size={11} className="text-emerald-300 shrink-0" aria-hidden="true" />
                        <span>{t('equipment.purified_relic', 'Purified Relic')}</span>
                        {row.itemName && (
                          <span className="text-emerald-100/90 font-normal">
                            ({row.itemName}{row.elementLabel ? ` • ${row.elementLabel}` : ''})
                          </span>
                        )}
                      </span>
                    ))}
                  </div>
                )}

                {wardsModel.cursedRows.length > 0 && (
                  <div
                    data-testid="character-cursed-warnings"
                    className="space-y-1 p-2 rounded-lg bg-rose-950/45 border border-rose-700/65"
                  >
                    <div className="text-[10.5px] font-bold uppercase tracking-wider text-rose-200 flex items-center gap-1 leading-snug break-words">
                      <AlertTriangle size={12} className="text-rose-400 shrink-0" aria-hidden="true" />
                      <span>{t('character.cursed_warnings_label', 'Cursed Relic Warnings')}</span>
                    </div>
                    <div className="space-y-1">
                      {wardsModel.cursedRows.map((row) => (
                        <div
                          key={row.key}
                          className="text-[11px] text-rose-100 leading-snug break-words"
                        >
                          <div className="flex flex-wrap items-center gap-x-1.5 gap-y-0.5">
                            {row.itemName && (
                              <span className="font-bold text-rose-200">{row.itemName}</span>
                            )}
                            {row.detail && <span>{row.detail}</span>}
                            {row.penalties.map((pen, pIdx) => (
                              <span
                                key={pIdx}
                                className="font-mono tabular-nums px-1.5 py-0.5 rounded bg-rose-900/60 border border-rose-700/60 text-rose-100 text-[10.5px]"
                              >
                                {pen}
                              </span>
                            ))}
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </>
            )}
          </div>
        </CollapsibleSection>
      </div>

      {/* Dynamic Scenario Skills / Abilities / Grimoire */}
      <CharacterGrimoireSection
        character={character}
        session={session}
        scenarioKey={scenarioKey}
        skillsMeta={skillsMeta}
        skillsOpen={skillsOpen}
        setSkillsOpen={setSkillsOpen}
        onCastSpell={onCastSpell}
        onRefreshCharacter={onRefreshCharacter}
        processingTurn={processingTurn}
        highlightedSpellKey={highlightedSpellKey}
        spellCardRefs={spellCardRefs}
      />

      {/* Appearance & Physical Build Live Customization Modal */}
      <AcrylicModal
        isOpen={showAppearanceModal}
        onClose={() => setShowAppearanceModal(false)}
        label={t('character.customize_appearance', 'Customize Appearance')}
        maxWidthClass="max-w-md"
        zIndexClass="z-[100]"
        className="p-5 space-y-4"
      >
        <div className="flex items-center justify-between border-b border-fantasy-border/35 pb-3">
          <div className="flex items-center gap-2 min-w-0">
            <span className="text-lg shrink-0">📐</span>
            <div className="min-w-0">
              <h3 className="font-rpg font-bold text-sm text-fantasy-accent leading-snug break-words">
                {t('character.customize_appearance', 'Customize Appearance')}
              </h3>
              <p className="text-[10px] text-gray-400 leading-snug break-words">
                {t('character.appearance_desc', "Live update your character's build and appearance")}
              </p>
            </div>
          </div>
          <MotionButton
            onClick={() => setShowAppearanceModal(false)}
            aria-label={t('common.close', 'Close')}
            className="hk-icon-btn h-7 min-w-7 shrink-0"
          >
            <X size={16} />
          </MotionButton>
        </div>

        <div className="space-y-4 text-xs">
          {/* Section 1: Physical Build (always shown for SFW & NSFW) */}
          <div className="space-y-2.5">
            <div className="flex items-center justify-between">
              <h4 className="text-[11px] uppercase tracking-wider font-bold text-amber-300">
                📐 {t('character.physical_build_section', 'Physical Build')}
              </h4>
              <button
                type="button"
                onClick={() => {
                  const rolled = rollClientBuild(character?.race, character?.gender);
                  setEditStature(rolled.stature);
                  setEditPhysique(rolled.physique);
                }}
                className="text-[10px] text-fantasy-accent hover:text-amber-300 flex items-center gap-1 font-semibold"
              >
                🎲 {t('build.roll_build', 'Roll Build')}
              </button>
            </div>
            <div>
              <label className="block text-[10px] uppercase tracking-wider font-bold text-gray-300 mb-1">
                {t('character.age_group_label', 'Age Group')}
              </label>
              <select
                value={isAgeLocked ? 'teen' : editAgeGroup}
                disabled={isAgeLocked}
                onChange={(e) => setEditAgeGroup(e.target.value)}
                className="w-full bg-fantasy-dark/70 border border-fantasy-border/60 p-2 rounded-lg text-xs text-gray-100 disabled:opacity-60 disabled:cursor-not-allowed"
              >
                {isAgeLocked ? (
                  <option value="teen">{t('scene.age_teen', 'Teen')}</option>
                ) : (
                  (isAdultFieldAgent
                    ? PLAYER_AGE_GROUP_OPTIONS.filter((opt) => ADULT_AGE_GROUP_SET.has(opt.value))
                    : PLAYER_AGE_GROUP_OPTIONS
                  ).map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {t(opt.i18nKey, opt.fallback)}{opt.rangeHint ? ` ${opt.rangeHint}` : ''}
                    </option>
                  ))
                )}
              </select>
              {isAgeLocked && (
                <p className="mt-1 text-[10px] text-sky-300/90">
                  🔒 {t('character.age_group_locked_note', 'Locked to Teen by the active school scenario.')}
                </p>
              )}
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-[10px] uppercase tracking-wider font-bold text-gray-300 mb-1">
                  {t('build.height_label', 'Height')}
                </label>
                <select
                  value={editStature}
                  onChange={(e) => {
                    const nextStature = e.target.value;
                    setEditStature(nextStature);
                    setEditPhysique(healPhysiqueForSelection(editPhysique, character?.gender, nextStature, character?.race) || 'Average');
                  }}
                  className="w-full bg-fantasy-dark/70 border border-fantasy-border/60 p-2 rounded-lg text-xs text-gray-100"
                >
                  {STATURE_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {t(opt.i18nKey, opt.fallback)}{opt.rangeHint ? ` ${opt.rangeHint}` : ''}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-[10px] uppercase tracking-wider font-bold text-gray-300 mb-1">
                  {t('build.physique_label', 'Physique')}
                </label>
                <select
                  value={editPhysique}
                  onChange={(e) => setEditPhysique(e.target.value)}
                  className="w-full bg-fantasy-dark/70 border border-fantasy-border/60 p-2 rounded-lg text-xs text-gray-100"
                >
                  {allowedEditPhysiques.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {t(opt.i18nKey, opt.fallback)}
                    </option>
                  ))}
                </select>
              </div>
            </div>
          </div>

          {/* Section 2: Intimate Anatomy (NSFW scenarios only) */}
          {isNsfw && (
            <div className="space-y-3.5 pt-3 border-t border-fantasy-border/35">
              <h4 className="text-[11px] uppercase tracking-wider font-bold text-pink-300">
                🔞 {t('character.intimate_anatomy_section', 'Intimate Anatomy')}
              </h4>
              {isMale ? (
                <div>
                  <label className="block text-[11px] uppercase tracking-wider font-bold text-purple-300 mb-1">
                    {t('character.penis_size_tier', 'Penis Size Tier')}
                  </label>
                  <select
                    value={editPSize}
                    onChange={(e) => {
                      const nextSz = e.target.value;
                      setEditPSize(nextSz);
                      if (editTexture) {
                        setEditTexture(healTextureForSelection(editTexture, true, classifyAssetSizeTierClient(nextSz, true)));
                      }
                    }}
                    className="w-full bg-fantasy-dark/70 border border-fantasy-border/60 p-2 rounded-lg text-xs text-gray-100"
                  >
                    <option value="small">{t('character.penis_compact', 'Petite / Modest (Compact)')}</option>
                    <option value="average">{t('character.penis_average', 'Proportional (Average)')}</option>
                    <option value="large">{t('character.penis_large', 'Well-Endowed / Formidable (Large)')}</option>
                    <option value="huge">{t('character.penis_huge', 'Massive / Heavy (Huge)')}</option>
                  </select>
                </div>
              ) : (
                <div>
                  <label className="block text-[11px] uppercase tracking-wider font-bold text-pink-300 mb-1">
                    {t('character.breast_size_tier', 'Breast Size Tier')}
                  </label>
                  <select
                    value={editBSize}
                    onChange={(e) => {
                      const nextSz = e.target.value;
                      setEditBSize(nextSz);
                      if (editTexture) {
                        setEditTexture(healTextureForSelection(editTexture, false, classifyAssetSizeTierClient(nextSz, false)));
                      }
                    }}
                    className="w-full bg-fantasy-dark/70 border border-fantasy-border/60 p-2 rounded-lg text-xs text-gray-100"
                  >
                    <option value="flat">{t('character.breast_flat', 'Flat (AA-Cup / Barely There)')}</option>
                    <option value="small">{t('character.breast_petite', 'Petite / Modest (A-B Cup)')}</option>
                    <option value="average">{t('character.breast_proportional', 'Proportional (C-Cup)')}</option>
                    <option value="large">{t('character.breast_voluptuous', 'Voluptuous / Full (D-DD Cup)')}</option>
                    <option value="huge">{t('character.breast_bountiful', 'Bountiful / Massive (E+ Cup)')}</option>
                  </select>
                </div>
              )}

              <div>
                <div className="flex items-center justify-between mb-1">
                  <label className="block text-[11px] uppercase tracking-wider font-bold text-gray-300">
                    {t('character.tactile_texture', 'Tactile Texture / Feature')} ({isMale ? 'Phallus' : 'Breasts'})
                  </label>
                  <button
                    type="button"
                    onClick={() => {
                      setEditTexture(rollClientAssetTexture(isMale, editSizeTier, character?.race, editPhysique));
                    }}
                    className="text-[10px] text-pink-400 hover:text-pink-300 flex items-center gap-1 font-semibold"
                  >
                    <Sparkles size={11} /> {t('character.roll_feature', 'Roll Feature')}
                  </button>
                </div>
                <select
                  value={editTexture}
                  onChange={(e) => setEditTexture(e.target.value)}
                  className="w-full bg-fantasy-dark/70 border border-fantasy-border/60 p-2 rounded-lg text-xs text-gray-100"
                >
                  <option value="">{t('character.auto_assign_anatomy', 'Auto-Assign from Race & Build (Dynamic Roll)')}</option>
                  {allowedEditTextures.map(opt => (
                    <option key={opt.value} value={opt.value}>{t(opt.i18nKey, opt.fallback)}</option>
                  ))}
                </select>
              </div>

              {/* Rear / Ass Anatomy (All Genders, NSFW only, non-feral) */}
              {!feralRearExcluded && (
                <div className="pt-2.5 border-t border-fantasy-border/25 space-y-3">
                  <div>
                    <label className="block text-[11px] uppercase tracking-wider font-bold text-rose-300 mb-1">
                      {t('character.rear_size_tier', 'Rear / Ass Size Tier')}
                    </label>
                    <select
                      value={editRSize}
                      onChange={(e) => {
                        const nextSz = e.target.value;
                        setEditRSize(nextSz);
                        if (editRTexture) {
                          setEditRTexture(healRearTextureForSelection(editRTexture, classifyRearSizeTierClient(nextSz)));
                        }
                      }}
                      className="w-full bg-fantasy-dark/70 border border-fantasy-border/60 p-2 rounded-lg text-xs text-gray-100"
                    >
                      {REAR_SIZE_OPTIONS.map((opt) => (
                        <option key={opt.value} value={opt.value}>{t(opt.selectKey, opt.selectFallback)}</option>
                      ))}
                    </select>
                  </div>

                  <div>
                    <div className="flex items-center justify-between mb-1">
                      <label className="block text-[11px] uppercase tracking-wider font-bold text-gray-300">
                        {t('character.rear_texture', 'Rear Tactile Texture')}
                      </label>
                      <button
                        type="button"
                        onClick={() => {
                          setEditRTexture(rollClientRearTexture(editRearTier, character?.race, editPhysique));
                        }}
                        className="text-[10px] text-rose-300 hover:text-rose-200 flex items-center gap-1 font-semibold"
                      >
                        <Sparkles size={11} /> {t('character.roll_rear_feature', 'Roll Rear Feature')}
                      </button>
                    </div>
                    <select
                      value={editRTexture}
                      onChange={(e) => setEditRTexture(e.target.value)}
                      className="w-full bg-fantasy-dark/70 border border-fantasy-border/60 p-2 rounded-lg text-xs text-gray-100"
                    >
                      <option value="">{t('character.auto_assign_anatomy', 'Auto-Assign from Race & Build (Dynamic Roll)')}</option>
                      {allowedEditRearTextures.map((opt) => (
                        <option key={opt.value} value={opt.value}>{t(opt.i18nKey, opt.label)}</option>
                      ))}
                    </select>
                  </div>

                  {editSpeciesSurface && (
                    <p className="mt-1.5 text-[10px] text-amber-300/90 flex items-center gap-1">
                      ✨ {t('anatomy.species_surface.label', 'Auto species surface')}:{' '}
                      <strong className="font-semibold">{t(editSpeciesSurface.i18nKey, editSpeciesSurface.fallback)}</strong>
                    </p>
                  )}
                </div>
              )}
              {feralRearExcluded && editSpeciesSurface && (
                <p className="mt-1.5 text-[10px] text-amber-300/90 flex items-center gap-1">
                  ✨ {t('anatomy.species_surface.label', 'Auto species surface')}:{' '}
                  <strong className="font-semibold">{t(editSpeciesSurface.i18nKey, editSpeciesSurface.fallback)}</strong>
                </p>
              )}
            </div>
          )}
        </div>

        <div className="flex items-center justify-end gap-2 pt-3 border-t border-fantasy-border/35">
          <MotionButton
            onClick={() => setShowAppearanceModal(false)}
            className="px-3 py-1.5 rounded-lg border border-fantasy-border/60 text-xs text-gray-300 hover:text-white hover:bg-gray-500/15"
          >
            {t('common.cancel', 'Cancel')}
          </MotionButton>
          <MotionButton
            onClick={handleSaveAppearance}
            disabled={savingApp}
            className="px-4 py-1.5 rounded-lg bg-fantasy-accent hover:bg-amber-400 text-black font-bold text-xs uppercase disabled:opacity-50 transition-colors"
          >
            {savingApp ? t('common.saving', 'Saving...') : t('common.save_changes', 'Save Changes')}
          </MotionButton>
        </div>
      </AcrylicModal>

      <ApexConfirmModal
        isOpen={Boolean(apexModalStat)}
        stat={apexModalStat}
        statLabel={apexModalStat ? coreStatsByName[apexModalStat]?.fullLabel : ''}
        submitting={allocating !== null}
        error={apexError}
        onClose={() => {
          setApexModalStat(null);
          setApexError(null);
        }}
        onConfirm={() => {
          if (apexModalStat) {
            handleAllocate(apexModalStat, { confirmApex: true });
          }
        }}
      />

      <RespecConfirmModal
        isOpen={showRespecModal}
        respecInfo={respecInfo}
        apexStat={apexStat}
        submitting={respecSubmitting}
        error={respecError}
        onClose={() => {
          setShowRespecModal(false);
          setRespecError(null);
        }}
        onConfirm={handleConfirmRespec}
      />

    </div>
  );
};

export default CharacterSheet;

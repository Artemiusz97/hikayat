import {
  Footprints,
  Glasses,
  Hand,
  HardHat,
  Heart,
  Layers,
  Shield,
  ShieldCheck,
  Shirt,
  Sparkles,
  Sword,
  Swords,
} from 'lucide-react';

import {
  isMagicEnabledScenario,
  resolveEnchantmentLabel,
  resolveQualityLabel,
} from '../../../utils/equipmentLabels';

export const CANONICAL_EQUIPMENT_SLOTS = [
  'Main Weapon',
  'Off-Hand Weapon',
  'Shield',
  'Armor',
  'Head',
  'Face',
  'Outer Top',
  'Inner Top',
  'Bottom',
  'Gloves',
  'Shoes',
  'Bra',
  'Underwear',
  'Accessory 1',
  'Accessory 2',
  'Accessory 3',
  'Accessory 4',
  'Accessory 5',
];

export const DEFAULT_SFW_COMBAT_SLOTS = [
  'Main Weapon',
  'Off-Hand Weapon',
  'Shield',
  'Armor',
  'Head',
  'Face',
  'Outer Top',
  'Inner Top',
  'Bottom',
  'Gloves',
  'Shoes',
  'Accessory 1',
  'Accessory 2',
  'Accessory 3',
  'Accessory 4',
  'Accessory 5',
];

export const ACCESSORY_SLOTS = [
  'Accessory 1',
  'Accessory 2',
  'Accessory 3',
  'Accessory 4',
  'Accessory 5',
];

export const SLOT_GROUPS = [
  {
    id: 'combat_hands',
    labelKey: 'inventory.group_combat_hands',
    defaultLabel: 'Combat Hands',
    slots: ['Main Weapon', 'Off-Hand Weapon', 'Shield'],
  },
  {
    id: 'apparel_armor',
    labelKey: 'inventory.group_apparel_armor',
    defaultLabel: 'Apparel & Armor',
    slots: ['Head', 'Face', 'Outer Top', 'Inner Top', 'Armor', 'Bottom', 'Gloves', 'Shoes'],
  },
  {
    id: 'undergarments',
    labelKey: 'inventory.group_undergarments',
    defaultLabel: 'Undergarments',
    slots: ['Bra', 'Underwear'],
  },
  {
    id: 'accessories',
    labelKey: 'inventory.group_accessories',
    defaultLabel: 'Accessories',
    slots: ACCESSORY_SLOTS,
  },
];

export const SEASONAL_BADGE_TONE_CLASSES = {
  sky: 'bg-sky-950/75 text-sky-200 border-sky-700/60',
  cyan: 'bg-cyan-950/75 text-cyan-200 border-cyan-700/60',
  emerald: 'bg-emerald-950/75 text-emerald-200 border-emerald-700/60',
  amber: 'bg-amber-950/75 text-amber-200 border-amber-700/60',
  teal: 'bg-teal-950/75 text-teal-200 border-teal-700/60',
  violet: 'bg-violet-950/75 text-violet-200 border-violet-700/60',
  rose: 'bg-rose-950/75 text-rose-200 border-rose-700/60',
  pink: 'bg-pink-950/75 text-pink-200 border-pink-700/60',
  purple: 'bg-purple-950/75 text-purple-200 border-purple-700/60',
};

const SLOT_ICONS = {
  'Main Weapon': Sword,
  'Off-Hand Weapon': Swords,
  Weapon: Sword,
  Shield: Shield,
  Armor: ShieldCheck,
  Head: HardHat,
  Face: Glasses,
  'Outer Top': Shirt,
  'Inner Top': Shirt,
  Top: Shirt,
  Bottom: Layers,
  Gloves: Hand,
  Shoes: Footprints,
  Bra: Heart,
  Underwear: Heart,
  'Accessory 1': Sparkles,
  'Accessory 2': Sparkles,
  'Accessory 3': Sparkles,
  'Accessory 4': Sparkles,
  'Accessory 5': Sparkles,
};

export function getSlotIcon(slotName) {
  return SLOT_ICONS[slotName] || Shield;
}

export function normalizeSlotKey(slotName) {
  return String(slotName || '')
    .trim()
    .toLowerCase()
    .replace(/[\s-]+/g, '_');
}

export function getSlotTestId(slotName) {
  return `equipment-slot-${normalizeSlotKey(slotName)}`;
}

export function getSlotLabel(slotName, t) {
  if (!slotName) return '';
  const key = normalizeSlotKey(slotName);
  return t ? t(`inventory.${key}`, slotName) : slotName;
}

export function getEffectiveVisibleSlots(visibleSlots, equipment = {}) {
  if (Array.isArray(visibleSlots) && visibleSlots.length > 0) {
    return visibleSlots;
  }
  const base = [...DEFAULT_SFW_COMBAT_SLOTS];
  if (equipment && typeof equipment === 'object') {
    if (equipment.Bra && !base.includes('Bra')) base.push('Bra');
    if (equipment.Underwear && !base.includes('Underwear')) base.push('Underwear');
  }
  return base;
}

export function getValidSlots(item) {
  if (!item || typeof item !== 'object') return [];
  if (
    !item.equipped &&
    (item.is_passive_pack ||
      item.inspect_data?.is_passive_pack ||
      item.inspect_data?.is_equippable === false)
  ) {
    return [];
  }
  if (Array.isArray(item.valid_slots)) {
    return item.valid_slots.filter(Boolean);
  }
  return [];
}

export function getItemCategory(item) {
  if (!item || typeof item !== 'object') return 'Misc';
  if (item.inspect_data?.category) {
    return item.inspect_data.category;
  }
  const type = String(item.type || item.item_type || '').toLowerCase();
  if (item.is_key_item || type.includes('quest') || type.includes('key') || type.includes('token')) {
    return 'Quest';
  }
  if (type.includes('digital') || type.includes('photo') || type.includes('video')) {
    return 'Digital';
  }
  if (
    type.includes('potion') ||
    type.includes('consumable') ||
    type.includes('scroll') ||
    type.includes('food') ||
    type.includes('drink') ||
    type.includes('spellbook')
  ) {
    return 'Usables';
  }
  const slots = Array.isArray(item.valid_slots) ? item.valid_slots : [];
  if (
    slots.some((s) => ['Main Weapon', 'Off-Hand Weapon', 'Weapon'].includes(s)) ||
    type.includes('weapon')
  ) {
    return 'Weapons';
  }
  if (
    slots.some((s) => ['Armor', 'Shield', 'Head', 'Face', 'Gloves', 'Shoes'].includes(s)) ||
    ['armor', 'shield', 'head', 'helmet', 'headwear', 'face', 'facewear', 'eyewear', 'mask', 'glove', 'shoe', 'boot'].some(
      (k) => type.includes(k)
    )
  ) {
    return 'Armor';
  }
  if (
    slots.some((s) => ['Inner Top', 'Outer Top', 'Bottom', 'Top'].includes(s)) ||
    ['clothing', 'outer', 'inner', 'top', 'bottom'].some((k) => type.includes(k))
  ) {
    return 'Clothing';
  }
  if (
    slots.some((s) => ['Bra', 'Underwear'].includes(s)) ||
    ['bra', 'underwear', 'lingerie'].some((k) => type.includes(k))
  ) {
    return 'Undergarments';
  }
  if (
    slots.some((s) => String(s).startsWith('Accessory')) ||
    type.includes('accessory') ||
    type.includes('ring')
  ) {
    return 'Accessories';
  }
  return 'Misc';
}

export function parseItemEffectJson(effect) {
  if (!effect || typeof effect !== 'string') return null;
  const match = effect.match(/\[(?:GEAR|ITEM)_JSON\]([\s\S]*)$/);
  if (!match) return null;
  try {
    const parsed = JSON.parse(match[1].trim());
    return parsed && typeof parsed === 'object' ? parsed : null;
  } catch {
    return null;
  }
}

export function getCleanEffect(item) {
  if (!item || typeof item !== 'object') return '';
  if (item.clean_effect !== undefined) return item.clean_effect;
  if (item.effect && !String(item.effect).startsWith('[')) return item.effect;
  return '';
}

export function getSeasonalBadgesList(item) {
  const rawList = Array.isArray(item?.seasonal_badges)
    ? item.seasonal_badges
    : Array.isArray(item?.inspect_data?.seasonal_badges)
      ? item.inspect_data.seasonal_badges
      : [];
  if (rawList.length === 0) return [];
  const seenKeys = new Set();
  const deduped = [];
  for (const badge of rawList) {
    if (!badge || !badge.key || seenKeys.has(badge.key)) continue;
    seenKeys.add(badge.key);
    deduped.push(badge);
  }
  return deduped;
}

const EQUIPMENT_SKIP_MOD_KEYS = new Set([
  'init',
  'initiative',
  'init_mod',
  'magic_dt',
  'magic_dr',
  'magical_res',
  'magic_res',
  'phys_dt',
  'dt',
  'base_dt',
  'crit_bonus',
  'crit',
  'block_chance',
  'block',
  'mp_regen',
]);

function normalizeMagicDrFraction(val) {
  const num = Number(val);
  if (!Number.isFinite(num) || num === 0) return 0;
  return Math.abs(num) <= 1 ? num : num / 100;
}

function titleRangeBand(band) {
  const s = String(band || '').trim().toLowerCase();
  if (!s) return '—';
  return s.charAt(0).toUpperCase() + s.slice(1);
}

function parseBadgesFallback(badges) {
  const out = { stat_modifiers: {} };
  if (!Array.isArray(badges)) return out;
  for (const raw of badges) {
    const s = String(raw || '').trim();
    if (!s) continue;
    let m = s.match(/^(\d+(?:\.\d+)?)x\s*DMG$/i);
    if (m) {
      out.multiplier = Number(m[1]);
      continue;
    }
    m = s.match(/^\+?(-?\d+(?:\.\d+)?)%\s*Crit$/i);
    if (m) {
      out.crit_bonus = Number(m[1]);
      continue;
    }
    m = s.match(/^\+?(-?\d+(?:\.\d+)?)\s*Phys\s*DT$/i);
    if (m) {
      out.phys_dt = Number(m[1]);
      out.base_dt = Number(m[1]);
      continue;
    }
    m = s.match(/^\+?(-?\d+(?:\.\d+)?)\s*Magic\s*DT$/i);
    if (m) {
      out.magic_dt = Number(m[1]);
      continue;
    }
    m = s.match(/^\+?(-?\d+(?:\.\d+)?)\s*DT$/i);
    if (m) {
      out.base_dt = Number(m[1]);
      out.phys_dt = Number(m[1]);
      continue;
    }
    m = s.match(/^\+?(-?\d+(?:\.\d+)?)%\s*Magic\s*DR$/i);
    if (m) {
      out.magic_dr = Number(m[1]) / 100;
      continue;
    }
    m = s.match(/^\+?(-?\d+(?:\.\d+)?)%\s*Block$/i);
    if (m) {
      out.block_chance = Number(m[1]);
      continue;
    }
    m = s.match(/^\+?(-?\d+(?:\.\d+)?)\s*MP\s*Regen$/i);
    if (m) {
      out.mp_regen = Number(m[1]);
      continue;
    }
    m = s.match(/^Range:\s*(.+)$/i);
    if (m) {
      out.range_band = m[1].trim().toLowerCase();
      continue;
    }
    m = s.match(/^([+-]?\d+(?:\.\d+)?)\s*INIT$/i);
    if (m) {
      out.init_mod = Number(m[1]);
      continue;
    }
    m = s.match(/^([+-]?\d+(?:\.\d+)?)%\s+(.+?)\s+Res$/i);
    if (m) {
      const chan = `${m[2].trim().toLowerCase().replace(/\s+/g, '_')}_res`;
      out.stat_modifiers[chan] = Number(m[1]);
      continue;
    }
    m = s.match(/^([+-]?\d+(?:\.\d+)?)\s+([A-Za-z_]+)$/);
    if (m) {
      const key = m[2].trim().toLowerCase();
      out.stat_modifiers[key] = Number(m[1]);
    }
  }
  return out;
}

function extractItemStatsMeta(item, isWeaponSlot = false) {
  if (!item || typeof item !== 'object') return {};
  const parsed = parseItemEffectJson(item.effect) || {};
  const badgeFallback = parseBadgesFallback(item.inspect_data?.stat_badges);

  const rawStatMods =
    item.stat_modifiers && typeof item.stat_modifiers === 'object'
      ? item.stat_modifiers
      : parsed.stat_modifiers && typeof parsed.stat_modifiers === 'object'
        ? parsed.stat_modifiers
        : {};
  const rawSocialMods =
    item.social_modifiers && typeof item.social_modifiers === 'object'
      ? item.social_modifiers
      : parsed.social_modifiers && typeof parsed.social_modifiers === 'object'
        ? parsed.social_modifiers
        : {};

  const mergedStatMods = { ...badgeFallback.stat_modifiers, ...rawStatMods };
  for (const k of ['eva', 'acc']) {
    if (item[k] !== undefined && mergedStatMods[k] === undefined) {
      mergedStatMods[k] = item[k];
    } else if (parsed[k] !== undefined && mergedStatMods[k] === undefined) {
      mergedStatMods[k] = parsed[k];
    }
  }
  if (!isWeaponSlot && mergedStatMods.crit_bonus === undefined && mergedStatMods.crit === undefined) {
    if (item.crit_bonus !== undefined) {
      mergedStatMods.crit_bonus = item.crit_bonus;
    } else if (item.crit !== undefined) {
      mergedStatMods.crit = item.crit;
    } else if (parsed.crit_bonus !== undefined) {
      mergedStatMods.crit_bonus = parsed.crit_bonus;
    } else if (parsed.crit !== undefined) {
      mergedStatMods.crit = parsed.crit;
    }
  }

  const physDt =
    item.phys_dt ??
    item.base_dt ??
    item.dt ??
    parsed.phys_dt ??
    parsed.base_dt ??
    parsed.dt ??
    item.type_dt?.physical ??
    parsed.type_dt?.physical ??
    badgeFallback.phys_dt ??
    badgeFallback.base_dt;
  const magicDt =
    item.magic_dt ??
    parsed.magic_dt ??
    mergedStatMods.magic_dt ??
    item.type_dt?.magical ??
    parsed.type_dt?.magical ??
    badgeFallback.magic_dt;
  const magicDr = normalizeMagicDrFraction(
    item.magic_dr ??
      parsed.magic_dr ??
      mergedStatMods.magic_dr ??
      mergedStatMods.magical_res ??
      mergedStatMods.magic_res ??
      item.type_dr?.magical ??
      parsed.type_dr?.magical ??
      badgeFallback.magic_dr ??
      0
  );
  const initMod =
    item.init_mod ??
    parsed.init_mod ??
    mergedStatMods.init_mod ??
    mergedStatMods.init ??
    mergedStatMods.initiative ??
    badgeFallback.init_mod;
  const mpRegen =
    item.mp_regen ??
    parsed.mp_regen ??
    mergedStatMods.mp_regen ??
    badgeFallback.mp_regen;
  const rangeBand = String(
    item.range_band || parsed.range_band || badgeFallback.range_band || ''
  )
    .trim()
    .toLowerCase();

  return {
    ...parsed,
    ...item,
    multiplier:
      item.multiplier ??
      item.damage_mult ??
      parsed.multiplier ??
      parsed.damage_mult ??
      badgeFallback.multiplier,
    crit_bonus:
      item.crit_bonus ??
      item.crit ??
      parsed.crit_bonus ??
      parsed.crit ??
      badgeFallback.crit_bonus,
    base_dt: physDt,
    phys_dt: physDt,
    magic_dt: magicDt,
    magic_dr: magicDr,
    init_mod: initMod,
    mp_regen: mpRegen,
    range_band: rangeBand,
    block_chance:
      item.block_chance ?? parsed.block_chance ?? badgeFallback.block_chance,
    stat_modifiers: mergedStatMods,
    social_modifiers: rawSocialMods,
  };
}

function mergeNormalizedStatModifiers(meta) {
  if (!meta || typeof meta !== 'object') return {};
  const statRaw =
    meta.stat_modifiers && typeof meta.stat_modifiers === 'object' ? meta.stat_modifiers : {};
  const socRaw =
    meta.social_modifiers && typeof meta.social_modifiers === 'object' ? meta.social_modifiers : {};
  const merged = { ...statRaw };
  const isStoreOrSeasonal = Boolean(
    meta.seasonal_tag || meta.festival_limited || meta.store_category
  );
  for (const [sk, sv] of Object.entries(socRaw)) {
    if (
      Object.prototype.hasOwnProperty.call(merged, sk) &&
      (merged[sk] === sv || isStoreOrSeasonal)
    ) {
      continue;
    }
    const baseNum = Number(merged[sk] || 0);
    const addNum = Number(sv);
    merged[sk] = Number.isNaN(baseNum) || Number.isNaN(addNum) ? sv : baseNum + addNum;
  }
  for (const key of Object.keys(merged)) {
    if (EQUIPMENT_SKIP_MOD_KEYS.has(String(key).trim().toLowerCase())) {
      delete merged[key];
    }
  }
  return merged;
}

function parseRawStatDeltas(rawStatDeltas) {
  if (!rawStatDeltas) return [];
  if (Array.isArray(rawStatDeltas)) {
    return rawStatDeltas
      .map((row) => {
        const key = row.label || row.stat || 'STAT';
        const display =
          row.display || (row.new && row.current ? `${row.current} → ${row.new}` : null);
        if (row.change_type === 'categorical' || row.delta === null) {
          if (row.current && row.new && row.current !== row.new) {
            return { key, num: null, display };
          }
          return null;
        }
        const num = Number(row.delta);
        if (Number.isNaN(num) || num === 0) return null;
        return { key, num, display };
      })
      .filter(Boolean);
  }
  return Object.entries(rawStatDeltas)
    .map(([statName, deltaVal]) => ({
      key: statName,
      num: Number(deltaVal),
      display: null,
    }))
    .filter((r) => !Number.isNaN(r.num) && r.num !== 0);
}

export function getStatDeltaRows(item, selectedSlot = null, equipment = {}) {
  if (!item || typeof item !== 'object') return [];
  const inspectData = item.inspect_data || {};
  const validSlots = getValidSlots(item);
  const serverTargetSlot = inspectData.target_slot || '';
  const effectiveServerTarget = serverTargetSlot || validSlots[0] || '';
  const compareSlot =
    selectedSlot && validSlots.includes(selectedSlot)
      ? selectedSlot
      : effectiveServerTarget;

  const rawStatDeltas =
    inspectData.stat_deltas || inspectData.comparison || inspectData.vs_equipped || null;
  const hasServerDeltas = Array.isArray(rawStatDeltas)
    ? rawStatDeltas.length > 0
    : Boolean(
        rawStatDeltas &&
          typeof rawStatDeltas === 'object' &&
          Object.keys(rawStatDeltas).length > 0
      );

  if (
    hasServerDeltas &&
    (!selectedSlot || (effectiveServerTarget && compareSlot === effectiveServerTarget))
  ) {
    return parseRawStatDeltas(rawStatDeltas);
  }

  if (!compareSlot) {
    return hasServerDeltas ? parseRawStatDeltas(rawStatDeltas) : [];
  }

  const isWeaponSlot = compareSlot === 'Main Weapon' || compareSlot === 'Off-Hand Weapon';
  const newMeta = extractItemStatsMeta(item, isWeaponSlot);
  const newTags = getCandidateTags(item);
  const isNarrative =
    Boolean(newMeta.is_narrative) ||
    newTags.has('narrative') ||
    String(inspectData.category_label || '').toLowerCase().startsWith('narrative');
  if (isNarrative) return [];

  const curItem = equipment?.[compareSlot] || null;
  const curMeta = curItem ? extractItemStatsMeta(curItem, isWeaponSlot) : {};
  const rows = [];

  if (isWeaponSlot) {
    const curMult = curItem ? Number(curMeta.multiplier ?? 1.0) || 0 : 0.0;
    const newMult = Number(newMeta.multiplier ?? 1.0) || 1.0;
    const dMult = Math.round((newMult - curMult) * 100) / 100;
    if (dMult !== 0) {
      rows.push({
        key: 'Multiplier',
        num: dMult,
        display: `${curMult.toFixed(2)}x → ${newMult.toFixed(2)}x`,
      });
    }
  }

  const curInit = curItem ? Number(curMeta.init_mod ?? 0) || 0 : 0;
  const newInit = Number(newMeta.init_mod ?? 0) || 0;
  const dInit = Math.round(newInit - curInit);
  if (dInit !== 0) {
    const fmtSigned = (v) => (v > 0 ? `+${v}` : `${v}`);
    rows.push({
      key: 'INIT',
      num: dInit,
      display: `${fmtSigned(curInit)} → ${fmtSigned(newInit)}`,
    });
  }

  const curPhysDt = curItem ? Number(curMeta.phys_dt ?? curMeta.base_dt ?? 0) || 0 : 0;
  const newPhysDt = Number(newMeta.phys_dt ?? newMeta.base_dt ?? 0) || 0;
  const dPhysDt = Math.round((newPhysDt - curPhysDt) * 10) / 10;
  if (dPhysDt !== 0) {
    rows.push({
      key: 'Phys DT',
      num: dPhysDt,
      display: `${Math.trunc(curPhysDt)} DT → ${Math.trunc(newPhysDt)} DT`,
    });
  }

  const curMagicDt = curItem ? Number(curMeta.magic_dt ?? 0) || 0 : 0;
  const newMagicDt = Number(newMeta.magic_dt ?? 0) || 0;
  const dMagicDt = Math.round((newMagicDt - curMagicDt) * 10) / 10;
  if (dMagicDt !== 0) {
    rows.push({
      key: 'Magic DT',
      num: dMagicDt,
      display: `${Math.trunc(curMagicDt)} DT → ${Math.trunc(newMagicDt)} DT`,
    });
  }

  const curMdrPct = curItem ? Math.round((Number(curMeta.magic_dr ?? 0) || 0) * 100) : 0;
  const newMdrPct = Math.round((Number(newMeta.magic_dr ?? 0) || 0) * 100);
  const dMdr = newMdrPct - curMdrPct;
  if (dMdr !== 0) {
    rows.push({
      key: 'Magic DR/Ward',
      num: dMdr,
      display: `${curMdrPct}% → ${newMdrPct}%`,
    });
  }

  const curCrit = curItem ? Number(curMeta.crit_bonus ?? 0) || 0 : 0.0;
  const newCrit = Number(newMeta.crit_bonus ?? 0) || 0.0;
  const dCrit = Math.round((newCrit - curCrit) * 10) / 10;
  if (dCrit !== 0) {
    rows.push({
      key: 'Crit',
      num: dCrit,
      display: `+${Math.trunc(curCrit)}% → +${Math.trunc(newCrit)}%`,
    });
  }

  const curBlk = curItem ? Number(curMeta.block_chance ?? 0) || 0 : 0.0;
  const newBlk = Number(newMeta.block_chance ?? 0) || 0.0;
  const dBlk = Math.round((newBlk - curBlk) * 10) / 10;
  if (dBlk !== 0) {
    rows.push({
      key: 'Block',
      num: dBlk,
      display: `${Math.trunc(curBlk)}% → ${Math.trunc(newBlk)}%`,
    });
  }

  const curRange = curItem ? String(curMeta.range_band || '').trim().toLowerCase() : '';
  const newRange = String(newMeta.range_band || '').trim().toLowerCase();
  if ((curRange || newRange) && curRange !== newRange) {
    rows.push({
      key: 'Range',
      num: null,
      display: `${titleRangeBand(curRange)} → ${titleRangeBand(newRange)}`,
    });
  }

  const curMpr = curItem ? Number(curMeta.mp_regen ?? 0) || 0 : 0;
  const newMpr = Number(newMeta.mp_regen ?? 0) || 0;
  const dMpr = Math.round(newMpr - curMpr);
  if (dMpr !== 0) {
    rows.push({
      key: 'MP Regen',
      num: dMpr,
      display: `+${curMpr} → +${newMpr}`,
    });
  }

  const curMods = curItem ? mergeNormalizedStatModifiers(curMeta) : {};
  const newMods = mergeNormalizedStatModifiers(newMeta);
  const allKeys = Array.from(
    new Set([...Object.keys(curMods), ...Object.keys(newMods)])
  ).sort();
  for (const k of allKeys) {
    const cVal = Number(curMods[k] || 0) || 0;
    const nVal = Number(newMods[k] || 0) || 0;
    if (cVal === 0 && nVal === 0) continue;
    const dVal = Math.round((nVal - cVal) * 100) / 100;
    if (dVal !== 0) {
      const fmt = (v) => (v > 0 ? `+${v}` : `${v}`);
      rows.push({
        key: k.toUpperCase(),
        num: dVal,
        display: `${fmt(cVal)} → ${fmt(nVal)}`,
      });
    }
  }

  return rows;
}

export function getWeaponHandedness(item) {
  if (!item || typeof item !== 'object') return null;
  const parsed = parseItemEffectJson(item.effect);
  const raw = String(
    item.handedness || item.inspect_data?.handedness || parsed?.handedness || ''
  )
    .trim()
    .toLowerCase();
  if (raw === '2h' || raw === 'two-handed' || raw === 'two_handed') return '2H';
  if (raw === 'versatile') return 'Versatile';
  if (raw === '1h' || raw === 'one-handed' || raw === 'one_handed') return '1H';
  const badges = Array.isArray(item.inspect_data?.stat_badges) ? item.inspect_data.stat_badges : [];
  if (badges.includes('2H')) return '2H';
  if (badges.includes('Versatile')) return 'Versatile';
  if (badges.includes('1H')) return '1H';
  const validSlots = Array.isArray(item.valid_slots) ? item.valid_slots : [];
  if (validSlots.includes('Main Weapon') && validSlots.includes('Off-Hand Weapon')) return '1H';
  if (validSlots.length === 1 && validSlots[0] === 'Main Weapon') {
    if (String(item.name || '').toLowerCase().includes('longsword')) return 'Versatile';
    return '2H';
  }
  return null;
}

function getCandidateTags(item) {
  const parsed = parseItemEffectJson(item?.effect);
  const rawTags = [
    ...(Array.isArray(item?.tags) ? item.tags : []),
    ...(Array.isArray(parsed?.tags) ? parsed.tags : []),
    ...(Array.isArray(parsed?.special_traits) ? parsed.special_traits : []),
  ];
  return new Set(rawTags.map((tg) => String(tg).trim().toLowerCase()).filter(Boolean));
}

function getNewlyLockedSlotsByCandidate(targetSlot, candidateItem) {
  const parsed = parseItemEffectJson(candidateItem?.effect);
  const tags = getCandidateTags(candidateItem);
  if (targetSlot === 'Main Weapon' && getWeaponHandedness(candidateItem) === '2H') {
    return ['Off-Hand Weapon', 'Shield'];
  }
  if (targetSlot === 'Shield') return ['Off-Hand Weapon'];
  if (targetSlot === 'Off-Hand Weapon') return ['Shield'];
  if (targetSlot === 'Head') {
    const enclosed = Boolean(
      candidateItem?.enclosed ?? parsed?.enclosed ?? tags.has('enclosed')
    );
    if (enclosed) return ['Face'];
  }
  if (targetSlot === 'Armor') {
    const coverage = String(
      candidateItem?.coverage || parsed?.coverage || ''
    )
      .trim()
      .toLowerCase();
    if (coverage === 'full_suit' || tags.has('full_suit') || tags.has('sealed_suit')) {
      const sealedHelmet = Boolean(
        candidateItem?.sealed_helmet ??
          parsed?.sealed_helmet ??
          (tags.has('sealed_suit') || tags.has('sealed_helmet'))
      );
      return sealedHelmet ? ['Outer Top', 'Head', 'Face'] : ['Outer Top'];
    }
  }
  if (targetSlot === 'Inner Top') {
    const fullBody = Boolean(
      candidateItem?.full_body ?? parsed?.full_body ?? tags.has('full_body')
    );
    if (fullBody) return ['Bottom'];
  }
  if (targetSlot === 'Bra') {
    const fullSet = Boolean(
      candidateItem?.full_undergarment_set ??
        parsed?.full_undergarment_set ??
        (tags.has('full_undergarment_set') || tags.has('lingerie_set'))
    );
    if (fullSet) return ['Underwear'];
  }
  return [];
}

export function getDisplacedPreview(targetSlot, candidateItem, equipment = {}, slotStates = {}) {
  if (!targetSlot) return [];
  const seenSlots = new Set();
  const displaced = [];
  const candId = candidateItem?.id;

  const pushSlot = (slot) => {
    if (!slot || seenSlots.has(slot)) return;
    const occ = equipment?.[slot];
    if (!occ) return;
    if (candId !== undefined && candId !== null && occ.id === candId) return;
    seenSlots.add(slot);
    displaced.push({ slot, item: occ });
  };

  pushSlot(targetSlot);

  const st = slotStates?.[targetSlot];
  if (st?.status === 'locked' && st.locked_by) {
    pushSlot(st.locked_by);
  }

  for (const lockedSlot of getNewlyLockedSlotsByCandidate(targetSlot, candidateItem)) {
    pushSlot(lockedSlot);
  }

  return displaced;
}

export function resolveSmartEquipPlan(
  item,
  { equipment = {}, slotStates = {}, selectedSlot = null } = {}
) {
  const validSlots = getValidSlots(item);
  if (validSlots.length === 0) {
    return { mode: 'none', validSlots: [], displacedItems: [], targetSlot: null, options: [] };
  }

  if (selectedSlot && validSlots.includes(selectedSlot)) {
    const displacedItems = getDisplacedPreview(selectedSlot, item, equipment, slotStates);
    return {
      mode: 'direct',
      targetSlot: selectedSlot,
      validSlots,
      displacedItems,
      options: [],
    };
  }

  if (validSlots.length === 1) {
    const targetSlot = validSlots[0];
    const displacedItems = getDisplacedPreview(targetSlot, item, equipment, slotStates);
    return {
      mode: 'direct',
      targetSlot,
      validSlots,
      displacedItems,
      options: [],
    };
  }

  if (validSlots.includes('Main Weapon') && validSlots.includes('Off-Hand Weapon')) {
    const mainWeapon = equipment?.['Main Weapon'] || null;
    const mainHand = mainWeapon ? getWeaponHandedness(mainWeapon) : null;
    if (!mainWeapon || mainHand === '2H') {
      const displacedItems = getDisplacedPreview('Main Weapon', item, equipment, slotStates);
      return {
        mode: 'direct',
        targetSlot: 'Main Weapon',
        validSlots,
        displacedItems,
        options: [],
      };
    }
    return {
      mode: 'picker',
      targetSlot: null,
      validSlots,
      displacedItems: [],
      options: ['Main Weapon', 'Off-Hand Weapon'],
    };
  }

  if (validSlots.every((s) => String(s).startsWith('Accessory'))) {
    const firstEmpty = validSlots.find((s) => !equipment?.[s]);
    if (firstEmpty) {
      return {
        mode: 'direct',
        targetSlot: firstEmpty,
        validSlots,
        displacedItems: [],
        options: [],
      };
    }
    return {
      mode: 'picker',
      targetSlot: null,
      validSlots,
      displacedItems: [],
      options: validSlots,
    };
  }

  return {
    mode: 'picker',
    targetSlot: null,
    validSlots,
    displacedItems: [],
    options: validSlots,
  };
}

export function canSwapWeaponHands(equipment = {}) {
  const offHand = equipment?.['Off-Hand Weapon'] || null;
  if (!offHand) return false;
  const main = equipment?.['Main Weapon'] || null;
  if (main?.is_pact_locked || offHand?.is_pact_locked) return false;
  if (!main) return true;
  const mainHand = getWeaponHandedness(main);
  return mainHand !== '2H' && mainHand !== 'Versatile';
}

export function extractEquipmentDetailBadges(item, t, scenario = null) {
  if (!item || typeof item !== 'object') return [];
  const parsed = parseItemEffectJson(item.effect) || {};
  const innerMeta =
    item.metadata && typeof item.metadata === 'object' && !Array.isArray(item.metadata)
      ? item.metadata
      : {};
  const meta = { ...parsed, ...innerMeta, ...item };
  const traits =
    (item.traits && typeof item.traits === 'object' ? item.traits : null) ||
    (innerMeta.traits && typeof innerMeta.traits === 'object' ? innerMeta.traits : null) ||
    (parsed.traits && typeof parsed.traits === 'object' ? parsed.traits : {});
  const badges = [];
  const seen = new Set();
  const push = (key, label, tone) => {
    if (!label || seen.has(key)) return;
    seen.add(key);
    badges.push({ key, label, tone });
  };

  if (meta.quality_tier || meta.quality_name) {
    push('quality', resolveQualityLabel(t, meta, scenario), 'amber');
  }

  const magicEnabled = isMagicEnabledScenario(scenario);
  if (magicEnabled && (meta.enchantment_tier || meta.enchantment_name)) {
    push('enchantment', resolveEnchantmentLabel(t, meta, scenario), 'violet');
  }

  const damageModel = String(meta.damage_model || traits.damage_model || '').trim().toLowerCase();
  const projDmg = meta.projectile_damage ?? parsed.projectile_damage;
  const multVal = meta.multiplier ?? parsed.multiplier;
  if (damageModel === 'projectile_flat' || (damageModel === 'draw_hybrid' && projDmg != null)) {
    if (projDmg != null) {
      push(
        'projectile_base',
        `${t ? t('equipment.projectile_base', 'Projectile Base') : 'Projectile Base'}: ${projDmg}`,
        'cyan'
      );
    }
  } else if (
    damageModel === 'melee_mult' &&
    multVal != null &&
    Number.isFinite(Number(multVal))
  ) {
    push(
      'melee_mult',
      `${t ? t('equipment.melee_mult', 'Melee Multiplier') : 'Melee Multiplier'}: ${Number(multVal).toFixed(2)}x`,
      'cyan'
    );
  }

  const stealth =
    (meta.stealth_profile && typeof meta.stealth_profile === 'object'
      ? meta.stealth_profile
      : null) ||
    (parsed.stealth_profile && typeof parsed.stealth_profile === 'object'
      ? parsed.stealth_profile
      : null);
  if (stealth) {
    if (stealth.noise !== undefined && stealth.noise !== null) {
      push(
        'noise',
        `${t ? t('equipment.noise', 'Noise') : 'Noise'}: ${stealth.noise}`,
        'slate'
      );
    }
    if (stealth.concealment !== undefined && stealth.concealment !== null && Number(stealth.concealment) !== 0) {
      const cVal = Number(stealth.concealment);
      push(
        'concealment',
        `${t ? t('equipment.concealment', 'Concealment') : 'Concealment'}: ${cVal > 0 ? `+${cVal}` : cVal}`,
        cVal > 0 ? 'emerald' : 'amber'
      );
    }
  }

  const thermal =
    (meta.thermal_profile && typeof meta.thermal_profile === 'object'
      ? meta.thermal_profile
      : null) ||
    (parsed.thermal_profile && typeof parsed.thermal_profile === 'object'
      ? parsed.thermal_profile
      : null);
  if (thermal) {
    if (Number(thermal.insulation || 0) >= 1) {
      push(
        'thermal_insulated',
        t ? t('equipment.thermal_insulated', 'Insulated') : 'Insulated',
        'cyan'
      );
    }
    if (Number(thermal.breathability || 0) >= 1) {
      push(
        'thermal_breathable',
        t ? t('equipment.thermal_breathable', 'Breathable') : 'Breathable',
        'emerald'
      );
    }
    if (thermal.waterproof) {
      push(
        'thermal_rainproof',
        t ? t('equipment.thermal_rainproof', 'Rainproof') : 'Rainproof',
        'sky'
      );
    }
    if (thermal.hazard_seal) {
      push(
        'thermal_hazard_seal',
        t ? t('equipment.thermal_hazard_seal', 'Hazard Sealed') : 'Hazard Sealed',
        'amber'
      );
    }
  }

  const social =
    (meta.social_profile && typeof meta.social_profile === 'object'
      ? meta.social_profile
      : null) ||
    (parsed.social_profile && typeof parsed.social_profile === 'object'
      ? parsed.social_profile
      : null);
  if (social) {
    const vis = String(social.visibility || '').trim().toLowerCase();
    if (vis === 'concealable' || vis === 'overt_light' || vis === 'overt_heavy') {
      const visFallback =
        vis === 'concealable'
          ? 'Concealable'
          : vis === 'overt_light'
            ? 'Overt (Light)'
            : 'Overt (Heavy)';
      push(
        'visibility',
        t ? t(`equipment.visibility_${vis}`, visFallback) : visFallback,
        vis === 'overt_heavy' ? 'rose' : 'slate'
      );
    }
    const styleVal = String(social.style || social.cut_style || '').trim();
    if (styleVal) {
      const prettyStyle = styleVal
        .replace(/_/g, ' ')
        .replace(/\b\w/g, (ch) => ch.toUpperCase());
      push(
        'style',
        `${t ? t('equipment.style', 'Style') : 'Style'}: ${prettyStyle}`,
        'pink'
      );
    }
  }

  const uTags = Array.isArray(meta.utility_tags)
    ? meta.utility_tags
    : Array.isArray(parsed.utility_tags)
      ? parsed.utility_tags
      : [];
  for (const rawTag of uTags) {
    const tagStr = String(rawTag || '').trim();
    if (tagStr === 'study_focus') {
      push(
        'study_focus',
        t ? t('equipment.study_focus', 'Study Focus') : 'Study Focus',
        'sky'
      );
    } else if (tagStr.startsWith('carry_bonus:')) {
      const bonus = tagStr.slice('carry_bonus:'.length);
      push(
        'carry_bonus',
        `${t ? t('equipment.carry_bonus', 'Carry Bonus') : 'Carry Bonus'}: +${bonus}`,
        'emerald'
      );
    }
  }

  return badges;
}

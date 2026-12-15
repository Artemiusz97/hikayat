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
    m = s.match(/^\+?(-?\d+(?:\.\d+)?)\s*DT$/i);
    if (m) {
      out.base_dt = Number(m[1]);
      continue;
    }
    m = s.match(/^\+?(-?\d+(?:\.\d+)?)%\s*Block$/i);
    if (m) {
      out.block_chance = Number(m[1]);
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
    base_dt: item.base_dt ?? item.dt ?? parsed.base_dt ?? parsed.dt ?? badgeFallback.base_dt,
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
  const baseDtVal = Number(meta.base_dt || meta.dt || 0) || 0;
  if (baseDtVal > 0) {
    delete merged.dt;
  }
  return merged;
}

function parseRawStatDeltas(rawStatDeltas) {
  if (!rawStatDeltas) return [];
  if (Array.isArray(rawStatDeltas)) {
    return rawStatDeltas
      .map((row) => ({
        key: row.label || row.stat || 'STAT',
        num: Number(row.delta),
        display: row.new && row.current ? `${row.current} → ${row.new}` : null,
      }))
      .filter((r) => !Number.isNaN(r.num) && r.num !== 0);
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
    const curCrit = curItem ? Number(curMeta.crit_bonus ?? 0) || 0 : 0.0;
    const newCrit = Number(newMeta.crit_bonus ?? 0) || 0.0;
    const dCrit = Math.round((newCrit - curCrit) * 10) / 10;
    if (dCrit !== 0) {
      rows.push({
        key: 'Crit Bonus',
        num: dCrit,
        display: `+${Math.trunc(curCrit)}% → +${Math.trunc(newCrit)}%`,
      });
    }
  } else {
    const curDt = curItem ? Number(curMeta.base_dt ?? 0) || 0 : 0.0;
    const newDt = Number(newMeta.base_dt ?? 0) || 0.0;
    if (
      curDt ||
      newDt ||
      ['Armor', 'Head', 'Gloves', 'Shoes', 'Shield'].includes(compareSlot)
    ) {
      const dDt = Math.round((newDt - curDt) * 10) / 10;
      if (dDt !== 0) {
        rows.push({
          key: 'Defense (DT)',
          num: dDt,
          display: `${Math.trunc(curDt)} DT → ${Math.trunc(newDt)} DT`,
        });
      }
    }
    const curBlk = curItem ? Number(curMeta.block_chance ?? 0) || 0 : 0.0;
    const newBlk = Number(newMeta.block_chance ?? 0) || 0.0;
    if (compareSlot === 'Shield' || curBlk || newBlk) {
      const dBlk = Math.round((newBlk - curBlk) * 10) / 10;
      if (dBlk !== 0) {
        rows.push({
          key: 'Block Chance',
          num: dBlk,
          display: `${Math.trunc(curBlk)}% → ${Math.trunc(newBlk)}%`,
        });
      }
    }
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

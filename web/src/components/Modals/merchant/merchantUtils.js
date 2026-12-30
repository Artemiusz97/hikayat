export const BUYBACK_CAP_DISPLAY = 15;
export const BULK_SELL_MAX_ITEMS = 50;

const NON_COMBAT_SHOP_SCENARIOS = new Set([
  'high_school_drama',
  'high_school',
  'highschool',
  'highschool_drama',
  'high_school_romance',
  'slice_of_life',
]);

const SHOP_BADGE_KEY_MAP = {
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

const QUALITY_RANK_MAP = {
  q4: 4,
  masterwork: 4,
  q3: 3,
  fine: 3,
  q2: 2,
  sturdy: 2,
  q1: 1,
  standard: 1,
  common: 1,
};

const QUALITY_LABEL_MAP = {
  masterwork: 'Q4',
  q4: 'Q4',
  fine: 'Q3',
  q3: 'Q3',
  sturdy: 'Q2',
  q2: 'Q2',
  standard: 'Q1',
  common: 'Q1',
  q1: 'Q1',
};

const ENCHANT_LABEL_MAP = {
  mythic: 'E3',
  e3: 'E3',
  major: 'E2',
  e2: 'E2',
  minor: 'E1',
  e1: 'E1',
};

const DISCOUNT_SOURCE_KEYS = {
  charisma: 'merchant.discount_source_charisma',
  cha: 'merchant.discount_source_charisma',
  loyalty: 'merchant.discount_source_loyalty',
  patronage: 'merchant.discount_source_loyalty',
  haggle: 'merchant.discount_source_haggle',
  student: 'merchant.discount_source_student',
  festival: 'merchant.discount_source_festival',
  spirit_court: 'merchant.discount_source_spirit_court',
  shop: 'merchant.discount_source_shop',
};

const RANK_KEY_BY_LABEL = {
  newcomer: 'merchant.rank_newcomer',
  regular: 'merchant.rank_regular',
  valued_patron: 'merchant.rank_valued_patron',
  vip: 'merchant.rank_vip',
};

const RANK_LABEL_BY_INDEX = ['newcomer', 'regular', 'valued_patron', 'vip'];

export const isNonCombatShopContext = (scenarioKey, explicitFlag) => {
  const norm = String(scenarioKey || '').trim().toLowerCase().replace(/[-\s]+/g, '_');
  if (norm.includes('anomalous')) return false;
  if (explicitFlag === true) return true;
  return NON_COMBAT_SHOP_SCENARIOS.has(norm) || norm.includes('slice_of_life');
};

export const getShopBadgeToneClass = (rawLabel) => {
  const low = String(rawLabel || '').trim().toLowerCase();
  if (low === 'warming') {
    return 'bg-orange-950/60 text-orange-200 border-orange-600/45';
  }
  if (low === 'cooling' || low === 'drying') {
    return 'bg-sky-950/60 text-sky-200 border-sky-600/45';
  }
  if (low === 'focus' || low === 'morale' || low === 'shareable' || low === 'study shield') {
    return 'bg-emerald-950/55 text-emerald-200 border-emerald-700/50';
  }
  if (low.startsWith('duration:') || low.startsWith('taste:') || low === 'ooc prep') {
    return 'bg-gray-800/70 text-gray-200 border-fantasy-border/50';
  }
  return 'bg-cyan-950/60 text-cyan-200 border-cyan-700/45 font-mono';
};

export const normalizeShopDisplayBadges = (item, { isNonCombat, skipLabels = new Set(), t }) => {
  const meta = item?.metadata && typeof item.metadata === 'object' ? item.metadata : {};
  const role = String(item?.consumable_role || meta?.consumable_role || '').trim().toLowerCase();
  const typeLow = String(item?.item_type || '').trim().toLowerCase();
  const isItemNonCombat =
    isNonCombat ||
    item?.combat_usable === false ||
    meta?.combat_usable === false ||
    role === 'food' ||
    role === 'drink' ||
    typeLow === 'food' ||
    typeLow === 'drink';

  const rawList = [
    ...(Array.isArray(item?.stat_badges) ? item.stat_badges : []),
    ...(Array.isArray(item?.badges) ? item.badges : []),
  ];
  const seen = new Set();
  const out = [];
  for (const raw of rawList) {
    const clean = String(raw || '').trim();
    if (!clean) continue;
    const low = clean.toLowerCase();
    if (skipLabels.has(low)) continue;
    if (
      isNonCombat &&
      (/^(?:hp|mp):\s*max\(/i.test(clean) || /^(?:aoe\s*)?dmg/i.test(clean) || /^\d+\s*dmg$/i.test(clean))
    ) {
      continue;
    }
    if (isItemNonCombat && /^\+100\s*init$/i.test(clean)) {
      continue;
    }
    const mappedKey = SHOP_BADGE_KEY_MAP[low];
    const displayLabel = mappedKey ? t(mappedKey, clean) : clean;
    const dedupeKey = displayLabel.toLowerCase();
    if (seen.has(dedupeKey)) continue;
    seen.add(dedupeKey);
    out.push({
      raw: clean,
      label: displayLabel,
      toneClass: getShopBadgeToneClass(clean),
    });
  }
  return out;
};

export const isSeasonalPinnedItem = (item) => {
  if (!item || typeof item !== 'object') return false;
  const meta = item.metadata && typeof item.metadata === 'object' ? item.metadata : {};
  return Boolean(
    item.festival_limited ||
      item.seasonal_tag ||
      item.pinned_section ||
      item.requires_spirit_bazaar ||
      meta.festival_limited ||
      meta.seasonal_tag ||
      meta.requires_spirit_bazaar
  );
};

export const normalizeVendorList = (shop) => {
  if (!shop || typeof shop !== 'object') return [];
  if (Array.isArray(shop.co_located_vendors) && shop.co_located_vendors.length > 0) {
    return shop.co_located_vendors.map((v, idx) => ({
      vendor_key: String(v?.vendor_key || v?.primary_merchant_type || `vendor_${idx}`),
      vendor_kind: String(v?.vendor_kind || 'primary'),
      primary_merchant_type: String(v?.primary_merchant_type || v?.type || ''),
      display_name: String(v?.display_name || v?.title || shop.merchant_name || ''),
      subtitle: String(v?.subtitle || v?.description || ''),
      emoji: v?.emoji || '🛍️',
      clerk_name: String(v?.clerk_name || ''),
      clerk_role: String(v?.clerk_role || ''),
      hours_summary: String(v?.hours_summary || v?.shift_label || ''),
      is_open: v?.is_open !== false,
      closed_message: String(v?.closed_message || ''),
      commerce_tier: String(v?.commerce_tier || shop.commerce_tier || ''),
    }));
  }
  if (Array.isArray(shop.available_stores) && shop.available_stores.length > 0) {
    return shop.available_stores.map((st, idx) => ({
      vendor_key: String(st?.vendor_key || st?.type || `store_${idx}`),
      vendor_kind: String(st?.vendor_kind || 'stall'),
      primary_merchant_type: String(st?.type || ''),
      display_name: String(st?.title || st?.display_name || st?.type || ''),
      subtitle: String(st?.description || ''),
      emoji: st?.emoji || '🛍️',
      clerk_name: '',
      clerk_role: '',
      hours_summary: String(st?.hours_summary || ''),
      is_open: st?.is_open !== false,
      closed_message: String(st?.closed_message || ''),
      commerce_tier: String(shop.commerce_tier || ''),
    }));
  }
  return [];
};

export const getQualityRank = (item) => {
  const meta = item?.metadata && typeof item.metadata === 'object' ? item.metadata : {};
  const raw = String(item?.quality_tier || meta?.quality_tier || '').trim().toLowerCase();
  if (raw && QUALITY_RANK_MAP[raw] !== undefined) return QUALITY_RANK_MAP[raw];
  return 0;
};

export const getQualityBadgeLabel = (item) => {
  const meta = item?.metadata && typeof item.metadata === 'object' ? item.metadata : {};
  const raw = String(item?.quality_tier || meta?.quality_tier || '').trim().toLowerCase();
  return QUALITY_LABEL_MAP[raw] || '';
};

export const getEnchantBadgeLabel = (item) => {
  const meta = item?.metadata && typeof item.metadata === 'object' ? item.metadata : {};
  const raw = String(item?.enchantment_tier || meta?.enchantment_tier || '').trim().toLowerCase();
  return ENCHANT_LABEL_MAP[raw] || '';
};

export const getItemCategoryKey = (item) => {
  const raw = String(item?.category || item?.store_category || '').trim().toLowerCase();
  if (raw) {
    if (raw === 'clothing') return 'apparel';
    if (raw === 'food' || raw === 'drinks' || raw === 'meds') return 'consumables';
    if (raw === 'arcane') return 'spellbooks';
    return raw;
  }
  if (isSeasonalPinnedItem(item)) return 'seasonal';
  const typeLow = String(item?.item_type || '').trim().toLowerCase();
  if (typeLow.includes('weapon') || typeLow.includes('shield')) return 'weapons';
  if (['armor', 'head', 'face', 'gloves', 'shoes'].some((k) => typeLow.includes(k))) return 'armor';
  if (typeLow.includes('bag') || typeLow.includes('satchel') || typeLow.includes('backpack')) return 'bags';
  if (typeLow.includes('spellbook') || typeLow.includes('grimoire') || typeLow.includes('schematic') || typeLow.includes('datapad')) {
    return 'spellbooks';
  }
  if (typeLow.includes('gift')) return 'gifts';
  if (['potion', 'elixir', 'remedy', 'food', 'drink', 'consumable', 'throwable', 'coating'].some((k) => typeLow.includes(k))) {
    return 'consumables';
  }
  return 'misc';
};

export const getItemRowKey = (item, idx = 0) =>
  String(item?.item_uid || `${String(item?.name || 'item').replace(/\s+/g, '_')}_${idx}`);

export const formatDiscountBreakdownTooltip = (item, t) => {
  const rows = Array.isArray(item?.discount_breakdown) ? item.discount_breakdown : [];
  if (rows.length === 0) return undefined;
  const parts = rows
    .filter((entry) => entry && Number(entry.pct) > 0)
    .map((entry) => {
      const srcRaw = String(entry.source || 'shop').trim().toLowerCase();
      const srcKey = DISCOUNT_SOURCE_KEYS[srcRaw];
      const srcLabel = srcKey ? t(srcKey, srcRaw) : srcRaw;
      return `${srcLabel} -${Number(entry.pct)}%`;
    });
  if (parts.length === 0) return undefined;
  return `${t('merchant.discount_breakdown_title', 'Price savings')}: ${parts.join(', ')}`;
};

export const getLocalizedRankLabel = (rankLabel, rank, t) => {
  const norm = String(rankLabel || RANK_LABEL_BY_INDEX[rank] || 'newcomer').trim().toLowerCase();
  const key = RANK_KEY_BY_LABEL[norm] || 'merchant.rank_newcomer';
  const fallback = norm
    .split('_')
    .map((w) => (w ? w[0].toUpperCase() + w.slice(1) : ''))
    .join(' ');
  return t(key, fallback || 'Newcomer');
};

export const isLowerTierSellItem = (item) => {
  if (!item || item.can_sell === false) return false;
  const qRank = getQualityRank(item);
  if (qRank === 1) return true;
  if (qRank >= 3) return false;
  const tier = Number(item.tier || 0);
  return tier >= 3;
};

export const matchesBuySearch = (item, query) => {
  const q = String(query || '').trim().toLowerCase();
  if (!q) return true;
  const meta = item?.metadata && typeof item.metadata === 'object' ? item.metadata : {};
  const parts = [
    item?.name,
    item?.item_type,
    item?.category_label,
    item?.clean_effect,
    item?.description,
    ...(Array.isArray(item?.stat_badges) ? item.stat_badges : []),
    ...(Array.isArray(item?.affixes) ? item.affixes : []),
    ...(Array.isArray(item?.mods) ? item.mods : []),
    ...(Array.isArray(meta?.tags) ? meta.tags : []),
    ...(Array.isArray(item?.tags) ? item.tags : []),
  ];
  return parts.some((p) => String(p || '').toLowerCase().includes(q));
};

export const filterAndSortBuyItems = (items, { category = 'all', query = '', sortBy = 'featured' }) => {
  const filtered = (Array.isArray(items) ? items : []).filter((item) => {
    if (!item || typeof item !== 'object') return false;
    if (!matchesBuySearch(item, query)) return false;
    if (category === 'all') return true;
    if (category === 'featured') return item.shelf === 'featured' || Boolean(item.weather_featured);
    if (category === 'back_room') return item.shelf === 'back_room' || item.back_room_min_rank != null;
    if (category === 'seasonal') return isSeasonalPinnedItem(item) || getItemCategoryKey(item) === 'seasonal';
    return getItemCategoryKey(item) === category;
  });

  const sorted = [...filtered];
  if (sortBy === 'price_asc') {
    sorted.sort((a, b) => (a.final_price ?? a.price ?? 0) - (b.final_price ?? b.price ?? 0));
  } else if (sortBy === 'price_desc') {
    sorted.sort((a, b) => (b.final_price ?? b.price ?? 0) - (a.final_price ?? a.price ?? 0));
  } else if (sortBy === 'quality') {
    sorted.sort((a, b) => getQualityRank(b) - getQualityRank(a) || (a.final_price ?? a.price ?? 0) - (b.final_price ?? b.price ?? 0));
  } else {
    sorted.sort((a, b) => {
      const aFeat = a.shelf === 'featured' || a.weather_featured ? 0 : a.shelf === 'back_room' ? 2 : 1;
      const bFeat = b.shelf === 'featured' || b.weather_featured ? 0 : b.shelf === 'back_room' ? 2 : 1;
      return aFeat - bFeat;
    });
  }
  return sorted;
};

export const groupNearbyShops = (nearbyShops, t) => {
  const buildingMap = new Map();
  const districtMap = new Map();
  for (const entry of Array.isArray(nearbyShops) ? nearbyShops : []) {
    if (!entry || typeof entry !== 'object') continue;
    const isBuilding = String(entry.scope || '').toLowerCase() === 'building';
    const rawGroup = String(entry.group_label || entry.parent_name || '').trim();
    const cleanFacilityName = String(
      entry.parent_name || rawGroup.replace(/^Inside\s+/i, '') || 'Building'
    ).trim();
    const cleanZoneName = String(
      entry.parent_name || rawGroup.replace(/^In\s+/i, '') || 'District'
    ).trim();
    const label = isBuilding
      ? t('merchant.nearby_inside_facility', {
          name: cleanFacilityName,
          defaultValue: `Inside ${cleanFacilityName}`,
        })
      : t('merchant.nearby_in_zone', {
          name: cleanZoneName,
          defaultValue: `In ${cleanZoneName}`,
        });
    const targetMap = isBuilding ? buildingMap : districtMap;
    if (!targetMap.has(label)) targetMap.set(label, []);
    targetMap.get(label).push(entry);
  }
  const out = [];
  for (const [label, shops] of buildingMap.entries()) {
    out.push({ scope: 'building', label, shops });
  }
  for (const [label, shops] of districtMap.entries()) {
    out.push({ scope: 'district', label, shops });
  }
  return out;
};

export const extractItemListField = (item, fieldName) => {
  const meta = item?.metadata && typeof item.metadata === 'object' ? item.metadata : {};
  const raw = item?.[fieldName] ?? meta?.[fieldName];
  if (!Array.isArray(raw)) return [];
  return raw
    .map((entry) => {
      if (typeof entry === 'string') return entry.trim();
      if (entry && typeof entry === 'object') {
        return String(entry.label || entry.name || entry.description || '').trim();
      }
      return '';
    })
    .filter(Boolean);
};

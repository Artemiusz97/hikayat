const QUALITY_TIER_ALIASES = {
  crude: 'crude',
  worn: 'crude',
  q1: 'crude',
  standard: 'standard',
  regular: 'standard',
  q2: 'standard',
  fine: 'fine',
  high_quality: 'fine',
  fine_wrought: 'fine',
  q3: 'fine',
  masterwork: 'masterwork',
  q4: 'masterwork',
};

const ENCHANTMENT_TIER_ALIASES = {
  none: 'none',
  mundane: 'none',
  unenchanted: 'none',
  uninfused: 'none',
  e0: 'none',
  minor: 'minor',
  tier_3: 'minor',
  t3: 'minor',
  e1: 'minor',
  major: 'major',
  tier_2: 'major',
  t2: 'major',
  e2: 'major',
  mythic: 'mythic',
  tier_1: 'mythic',
  t1: 'mythic',
  legendary: 'mythic',
  e3: 'mythic',
};

const DEFAULT_QUALITY_NAMES = {
  crude: 'Crude',
  standard: 'Standard',
  fine: 'Fine-Wrought',
  masterwork: 'Masterwork',
};

const DEFAULT_ENCHANTMENT_NAMES = {
  none: 'Mundane',
  minor: 'Minor Enchantment',
  major: 'Major Enchantment',
  mythic: 'Mythic Relic',
};

const MAGIC_ENABLED_TAGS = new Set(['fantasy', 'steampunk', 'urban_fantasy', 'isekai']);

const NON_MAGIC_SCENARIO_KEYS = new Set([
  'sci_fi',
  'cyberpunk',
  'nuclear_post_apocalypse',
  'high_school_drama',
  'nsfw_high_school_drama',
  'furry_high_school_drama',
  'nsfw_furry_high_school_drama',
  'slice_of_life',
  'high_school',
  'highschool',
  'scifi',
  'post_apocalypse',
  'postapoc',
]);

const MAGIC_SCENARIO_KEYS = new Set([
  'fantasy',
  'dark_fantasy',
  'isekai_fantasy',
  'nsfw_isekai_fantasy',
  'anomalous_incursions',
  'nsfw_gore_anomalous_incursions',
  'furry_anomalous_incursions',
  'nsfw_furry_gore_anomalous_incursions',
  'anomalous_high_school',
  'nsfw_gore_anomalous_high_school',
  'furry_anomalous_high_school',
  'nsfw_furry_gore_anomalous_high_school',
  'urban_anomalies',
  'urban_fantasy',
  'steampunk',
]);

const ANOMALOUS_SCENARIO_KEYS = new Set([
  'anomalous_incursions',
  'nsfw_gore_anomalous_incursions',
  'furry_anomalous_incursions',
  'nsfw_furry_gore_anomalous_incursions',
  'anomalous_high_school',
  'nsfw_gore_anomalous_high_school',
  'furry_anomalous_high_school',
  'nsfw_furry_gore_anomalous_high_school',
  'urban_anomalies',
]);

const CLOTHING_ITEM_TYPES = new Set([
  'clothing',
  'apparel',
  'accessories',
  'accessory',
  'undergarment',
  'undergarments',
  'lingerie',
  'bra',
  'underwear',
  'outer_top',
  'inner_top',
  'outer top',
  'inner top',
  'bottom',
]);

const CLOTHING_SLOTS = new Set([
  'Outer Top',
  'Inner Top',
  'Bottom',
  'Bra',
  'Underwear',
  'Accessory 1',
  'Accessory 2',
  'Accessory 3',
  'Accessory 4',
  'Accessory 5',
]);

const PROP_ITEM_TYPES = new Set(['props', 'prop', 'tools', 'tool', 'bags', 'bag']);

const PROP_ARCHETYPES = new Set([
  'school_satchel',
  'canvas_backpack',
  'tote_bag',
  'binder_folder',
  'fountain_pen',
  'mechanical_pencil',
  'wooden_ruler',
  'umbrella',
  'tennis_racket',
  'smart_stylus',
  'acoustic_guitar',
  'sketchbook',
]);

function normalizeScenarioInputs(scenario) {
  if (!scenario) {
    return { rawStr: 'fantasy', key: 'fantasy', baseKey: '', tags: [] };
  }
  if (typeof scenario === 'object') {
    const key = String(scenario.key || scenario.scenario || '').trim().toLowerCase();
    const baseKey = String(scenario.base_scenario || '').trim().toLowerCase();
    const name = String(scenario.name || '').trim().toLowerCase();
    const rawTagSrc = scenario.tags || scenario.combinator_genres || [];
    const tags = Array.isArray(rawTagSrc)
      ? rawTagSrc.map((tag) => String(tag || '').trim().toLowerCase().replace(/[\s-]+/g, '_')).filter(Boolean)
      : String(rawTagSrc || '')
          .split(/[,+\s]+/)
          .map((tag) => tag.trim().toLowerCase().replace(/[\s-]+/g, '_'))
          .filter(Boolean);
    return {
      rawStr: key || baseKey || name || 'fantasy',
      key,
      baseKey,
      name,
      tags,
      isCombinator: Boolean(scenario.is_combinator || scenario.combinator_genres),
    };
  }
  const rawStr = String(scenario).trim().toLowerCase();
  return { rawStr, key: rawStr, baseKey: '', name: '', tags: [], isCombinator: rawStr.startsWith('custom_combinator_') };
}

function extractCombinatorTokens(rawStr) {
  const cleaned = String(rawStr || '')
    .replace(/^custom_combinator_/, '')
    .replace(/\(.*?\)/g, '')
    .toLowerCase();
  return cleaned
    .split(/[,+\-_]+|\s+/)
    .map((tok) => tok.trim())
    .filter(Boolean);
}

function isAnomalousScenario(scenario) {
  if (!scenario) return false;
  const info = normalizeScenarioInputs(scenario);
  if (ANOMALOUS_SCENARIO_KEYS.has(info.key) || ANOMALOUS_SCENARIO_KEYS.has(info.baseKey)) {
    return true;
  }
  if (info.name && (info.name.includes('anomalous incursions') || info.name.includes('anomalous high'))) {
    return true;
  }
  if (info.isCombinator) return false;
  return info.rawStr === 'anomalous' || info.rawStr.includes('anomalous_incursions') || info.rawStr.includes('anomalous_high_school');
}

export function isMagicEnabledScenario(scenario) {
  if (!scenario) return true;
  const info = normalizeScenarioInputs(scenario);
  if (!info.rawStr || info.rawStr === 'none' || info.rawStr === 'null' || info.rawStr === 'undefined') {
    return true;
  }
  if (info.isCombinator && info.tags.length > 0) {
    return info.tags.some((tag) => MAGIC_ENABLED_TAGS.has(tag));
  }
  if (NON_MAGIC_SCENARIO_KEYS.has(info.key) || NON_MAGIC_SCENARIO_KEYS.has(info.baseKey)) {
    return false;
  }
  if (MAGIC_SCENARIO_KEYS.has(info.key) || MAGIC_SCENARIO_KEYS.has(info.baseKey)) {
    return true;
  }
  if (info.tags.length > 0) {
    return info.tags.some((tag) => MAGIC_ENABLED_TAGS.has(tag));
  }
  if (info.rawStr.startsWith('custom_combinator_')) {
    const joined = info.rawStr.slice('custom_combinator_'.length).replace(/[\s-]+/g, '_');
    if (
      joined.includes('fantasy') ||
      joined.includes('steampunk') ||
      joined.includes('urban_fantasy') ||
      joined.includes('isekai')
    ) {
      return true;
    }
    const tokens = extractCombinatorTokens(info.rawStr);
    return tokens.some((tok) => MAGIC_ENABLED_TAGS.has(tok));
  }
  if (isAnomalousScenario(scenario)) return true;
  if (
    info.rawStr.includes('steampunk') ||
    info.rawStr.includes('fantasy') ||
    info.rawStr.includes('isekai') ||
    info.rawStr.includes('urban_fantasy')
  ) {
    return true;
  }
  if (
    info.rawStr.includes('cyberpunk') ||
    info.rawStr.includes('sci_fi') ||
    info.rawStr.includes('scifi') ||
    info.rawStr.includes('post_apoc') ||
    info.rawStr.includes('postapoc') ||
    info.rawStr.includes('high_school') ||
    info.rawStr.includes('slice_of_life')
  ) {
    return false;
  }
  return true;
}

export function resolveQualityGenreFamily(scenario) {
  if (isAnomalousScenario(scenario)) return 'modern';
  const info = normalizeScenarioInputs(scenario);
  const tagSet = new Set(info.tags);

  if (tagSet.has('steampunk') || info.rawStr.includes('steampunk')) {
    return 'steampunk';
  }
  if (
    tagSet.has('cyberpunk') ||
    tagSet.has('space') ||
    info.rawStr.includes('cyberpunk') ||
    info.rawStr.includes('sci_fi') ||
    info.rawStr.includes('scifi') ||
    info.rawStr.includes('space')
  ) {
    return 'sci_fi';
  }
  if (
    tagSet.has('post_apocalypse') ||
    info.rawStr.includes('post_apocalypse') ||
    info.rawStr.includes('postapoc') ||
    info.rawStr.includes('nuclear')
  ) {
    return 'nuclear_post_apocalypse';
  }
  if (
    tagSet.has('high_school') ||
    tagSet.has('slice_of_life') ||
    info.rawStr.includes('high_school') ||
    info.rawStr.includes('highschool') ||
    info.rawStr.includes('slice_of_life')
  ) {
    return 'high_school';
  }
  if (tagSet.has('urban_fantasy') || info.rawStr.includes('urban_fantasy') || info.rawStr.includes('modern')) {
    return 'modern';
  }
  return 'fantasy';
}

function unwrapMeta(meta) {
  if (!meta || typeof meta !== 'object' || Array.isArray(meta)) return {};
  const inner = meta.metadata;
  if (inner && typeof inner === 'object' && !Array.isArray(inner)) {
    return { ...meta, ...inner };
  }
  return meta;
}

export function resolveItemLabelCategory(meta, genreFamily = 'fantasy') {
  const m = unwrapMeta(meta);
  const traits = m.traits && typeof m.traits === 'object' ? m.traits : {};
  const itemType = String(m.item_type || m.type || '').trim().toLowerCase();
  const slot = String(m.slot || '').trim();
  const archetype = String(m.archetype || '').trim().toLowerCase();
  const family = String(traits.family || '').trim().toLowerCase();

  if (family === 'bag' || PROP_ITEM_TYPES.has(itemType) || PROP_ARCHETYPES.has(archetype)) {
    return genreFamily === 'high_school' ? 'props' : 'clothing';
  }
  if (CLOTHING_ITEM_TYPES.has(itemType) || CLOTHING_SLOTS.has(slot)) {
    return 'clothing';
  }
  return 'gear';
}

function translateWithFallback(t, key, fallback) {
  if (typeof t !== 'function') return fallback;
  const translated = t(key, { defaultValue: fallback });
  if (!translated || translated === key) return fallback;
  return translated;
}

export function resolveQualityLabel(t, meta, scenario) {
  const m = unwrapMeta(meta);
  const rawQ = String(m.quality_tier || 'standard')
    .trim()
    .toLowerCase()
    .replace(/[\s-]+/g, '_');
  const canonQ = QUALITY_TIER_ALIASES[rawQ] || 'standard';
  const genreFamily = resolveQualityGenreFamily(scenario);
  const category = resolveItemLabelCategory(m, genreFamily);
  const fallback = String(m.quality_name || DEFAULT_QUALITY_NAMES[canonQ] || 'Standard');
  return translateWithFallback(t, `equipment.quality.${genreFamily}.${category}.${canonQ}`, fallback);
}

export function resolveEnchantmentLabel(t, meta, scenario) {
  const m = unwrapMeta(meta);
  const rawE = String(m.enchantment_tier || 'none')
    .trim()
    .toLowerCase()
    .replace(/[\s-]+/g, '_');
  const canonE = ENCHANTMENT_TIER_ALIASES[rawE] || 'none';
  const magicEnabled = isMagicEnabledScenario(scenario);

  if (!magicEnabled) {
    return translateWithFallback(t, 'equipment.enchantment.non_magic.none', 'Mundane');
  }

  const info = normalizeScenarioInputs(scenario);
  let enchFamily = 'fantasy';
  if (isAnomalousScenario(scenario) || info.rawStr.includes('anomalous')) {
    enchFamily = 'anomalous';
  } else if (info.rawStr.includes('steampunk') || info.tags.includes('steampunk')) {
    enchFamily = 'steampunk';
  }

  const fallback = String(m.enchantment_name || DEFAULT_ENCHANTMENT_NAMES[canonE] || 'Mundane');
  return translateWithFallback(t, `equipment.enchantment.${enchFamily}.${canonE}`, fallback);
}

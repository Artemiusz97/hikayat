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

export const GROUPED_WARD_CLUSTERS = {
  thermal_ward: ['fire', 'ice'],
  storm_ward: ['wind', 'electric'],
  terra_ward: ['earth', 'water'],
  hazard_ward: ['bio'],
  astral_ward: ['arcane', 'holy', 'dark', 'psychic'],
};

const ELEMENT_EQUIVALENCE_GROUPS = {
  fire: ['fire', 'flame', 'burn', 'heat'],
  water: ['water', 'aqua', 'hydro', 'tidal', 'ocean', 'torrent', 'rain'],
  wind: ['wind', 'air', 'gale', 'tempest', 'aero', 'zephyr', 'cyclone', 'breeze', 'thunder'],
  earth: ['earth', 'stone', 'rock', 'terra', 'geomantic', 'boulder', 'ground'],
  ice: ['ice', 'cold', 'frost', 'chill', 'cryo'],
  electric: ['electric', 'shock', 'lightning', 'electricity', 'arc', 'emp'],
  bio: ['bio', 'poison', 'toxic', 'venom', 'acid', 'corrosive', 'spore'],
  arcane: ['arcane', 'aether', 'magical', 'sorcery', 'force', 'hume', 'rift'],
  holy: ['holy', 'radiant', 'divine', 'sacred', 'light'],
  dark: ['dark', 'shadow', 'necrotic', 'void', 'umbral', 'evil'],
  psychic: ['psychic', 'psionic', 'mental', 'mind', 'cognito', 'neural'],
  energy: ['energy', 'plasma', 'laser', 'ion'],
  ballistic: ['ballistic', 'ranged', 'shot', 'bullet', 'arrow', 'bolt'],
  explosive: ['explosive', 'blast', 'concussive'],
  physical: [
    'physical',
    'slash',
    'slashing',
    'hack',
    'thrust',
    'pierce',
    'piercing',
    'stabbing',
    'blunt',
    'strike',
    'crush',
    'crushing',
    'slam',
    'bludgeoning',
  ],
};

const ELEMENT_ALIAS_TO_CANONICAL = Object.entries(ELEMENT_EQUIVALENCE_GROUPS).reduce(
  (acc, [canon, aliases]) => {
    for (const alias of aliases) {
      acc[alias] = canon;
    }
    return acc;
  },
  {}
);

const GENRE_ELEMENT_DISPLAY_SKINS = {
  electric: {
    fantasy: 'elements.lightning',
    steampunk: 'elements.lightning',
    anomalous_incursions: 'elements.electric',
    sci_fi: 'elements.arc_emp',
    cyberpunk: 'elements.arc_emp',
    post_apoc: 'elements.arc_emp',
  },
  bio: {
    fantasy: 'elements.poison',
    steampunk: 'elements.poison',
    anomalous_incursions: 'elements.bio',
    sci_fi: 'elements.toxin',
    cyberpunk: 'elements.toxin',
    post_apoc: 'elements.toxin',
  },
  arcane: {
    anomalous_incursions: 'elements.aether',
    default: 'elements.arcane',
  },
  psychic: {
    anomalous_incursions: 'elements.cognito',
    cyberpunk: 'elements.neural',
    sci_fi: 'elements.neural',
    default: 'elements.psychic',
  },
  ice: {
    fantasy: 'elements.frost',
    steampunk: 'elements.frost',
    anomalous_incursions: 'elements.ice',
    sci_fi: 'elements.cryo',
    cyberpunk: 'elements.cryo',
    post_apoc: 'elements.cryo',
  },
  wind: {
    default: 'elements.wind',
  },
};

const DEFAULT_ELEMENT_LABELS = {
  'elements.physical': 'Physical',
  'elements.ballistic': 'Ballistic',
  'elements.explosive': 'Explosive',
  'elements.energy': 'Energy',
  'elements.fire': 'Fire',
  'elements.water': 'Water',
  'elements.wind': 'Wind',
  'elements.earth': 'Earth',
  'elements.ice': 'Ice',
  'elements.frost': 'Frost',
  'elements.cryo': 'Cryo',
  'elements.electric': 'Electric',
  'elements.lightning': 'Lightning',
  'elements.arc_emp': 'Arc / EMP',
  'elements.bio': 'Bio',
  'elements.poison': 'Poison',
  'elements.toxin': 'Toxin',
  'elements.arcane': 'Arcane',
  'elements.aether': 'Aether',
  'elements.holy': 'Holy',
  'elements.dark': 'Dark',
  'elements.psychic': 'Psychic',
  'elements.cognito': 'Cognito',
  'elements.neural': 'Neural',
};

const DEFAULT_GROUPED_WARD_LABELS = {
  thermal_ward: 'Thermal Ward',
  storm_ward: 'Storm Ward',
  terra_ward: 'Terra Ward',
  hazard_ward: 'Hazard Ward',
  astral_ward: 'Astral Ward',
};

const DEFAULT_MOUNT_GROUP_LABELS = {
  muzzle: 'Muzzle',
  optic: 'Optic',
  underbarrel: 'Underbarrel',
  internals: 'Internals',
  emitter: 'Emitter',
  limbs_string: 'Limbs & String',
  edge_core: 'Edge & Core',
  grip: 'Grip',
  coating: 'Coating',
  guard_hilt: 'Guard & Hilt',
  plating: 'Plating',
  lining: 'Lining',
  system: 'System',
};

const DEFAULT_STAT_KEY_LABELS = {
  dt_bonus: 'Physical DT',
  magic_dt: 'Magic DT',
  base_dt: 'Base DT',
  base_magic_dt: 'Magic DT',
  phys_dt: 'Phys DT',
  magic_dr: 'Magic DR',
  def: 'DEF',
  mdef: 'MDEF',
  ceramic_insert: 'Ceramic Insert',
  ballistic_weave: 'Ballistic Weave',
  anti_puncture: 'Anti-Puncture',
  ablative_coating: 'Ablative Coating',
  thermal_ward: 'Thermal Ward',
  storm_ward: 'Storm Ward',
  terra_ward: 'Terra Ward',
  hazard_ward: 'Hazard Ward',
  astral_ward: 'Astral Ward',
  physical_res: 'Physical Resist',
  omni_res: 'Omni Resist',
  energy_res: 'Energy Resist',
  stun_res: 'Stun Resist',
  knockdown_res: 'Knockdown Resist',
  hazard_res: 'Hazard Resist',
  armor_penetration: 'Armor Penetration',
  poise_shred: 'Poise Shred',
  lifesteal: 'Lifesteal',
  ambush_bonus: 'Ambush Bonus',
  elemental_amp: 'Elemental Amp',
  init_mod: 'Initiative',
  init: 'Initiative',
  initiative: 'Initiative',
  block_chance: 'Block Chance',
  block: 'Block Chance',
  crit: 'Crit Chance',
  crit_bonus: 'Crit Chance',
  crit_damage: 'Crit Damage',
  execute_bonus: 'Execute Bonus',
  bleed_chance: 'Bleed Chance',
  first_strike_crit: 'First-Strike Crit',
  spell_crit_bonus: 'Spell Crit',
  counter_thorns: 'Counter Thorns',
  riposte_chance: 'Riposte Chance',
  guard_bonus: 'Guard Bonus',
  status_duration: 'Status Duration',
  hp_on_kill: 'HP on Kill',
  mp_on_kill: 'MP on Kill',
  mp_on_hit: 'MP on Hit',
  blind_immune: 'Blind Immunity',
  gas_immune: 'Gas Immunity',
  breathability_delta: 'Breathability',
  atk_pct: 'ATK %',
  matk_pct: 'MATK %',
  acc: 'Accuracy',
  macc: 'Spell Accuracy',
  eva: 'Evasion',
  max_hp: 'Max HP',
  max_mp: 'Max MP',
  hp_regen: 'HP Regen',
  mp_regen: 'MP Regen',
  mp_discount: 'MP Discount',
  stealth: 'Stealth',
  thermal_comfort: 'Thermal Comfort',
  carry_bonus: 'Carry Capacity',
  noise: 'Noise',
  noise_delta: 'Noise',
  concealment: 'Concealment',
  concealment_delta: 'Concealment',
  insulation_delta: 'Insulation',
  projectile_damage: 'Projectile Base',
  projectile_damage_delta: 'Projectile DMG',
  mult_delta: 'DMG Mult',
  impression_bonus: 'Social Impression',
  cha: 'Charisma',
  per: 'Perception',
  str: 'STR',
  end: 'END',
  int: 'INT',
  agi: 'AGI',
  luk: 'LUK',
  atk: 'ATK',
  matk: 'MATK',
};

export const RATIO_PCT_STAT_KEYS = new Set([
  'armor_penetration',
  'poise_shred',
  'lifesteal',
  'ambush_bonus',
  'elemental_amp',
  'atk_pct',
  'matk_pct',
  'crit_damage',
  'execute_bonus',
  'bleed_chance',
  'counter_thorns',
  'riposte_chance',
]);

export const INT_PCT_STAT_KEYS = new Set([
  'block_chance',
  'block',
  'crit',
  'crit_bonus',
  'spell_crit_bonus',
  'first_strike_crit',
  'physical_res',
  'omni_res',
  'energy_res',
  'stun_res',
  'knockdown_res',
  'hazard_res',
  'thermal_ward',
  'storm_ward',
  'terra_ward',
  'hazard_ward',
  'astral_ward',
]);

function humanizeToken(raw) {
  return String(raw || '')
    .trim()
    .replace(/[_-]+/g, ' ')
    .replace(/\s+/g, ' ')
    .replace(/\b\w/g, (ch) => ch.toUpperCase());
}

export function resolveCanonicalElement(raw) {
  const cleaned = String(raw || '').trim().toLowerCase();
  if (!cleaned) return 'physical';
  return ELEMENT_ALIAS_TO_CANONICAL[cleaned] || cleaned;
}

function normalizeElementSkinBucket(scenario) {
  if (isAnomalousScenario(scenario)) return 'anomalous_incursions';
  const info = normalizeScenarioInputs(scenario);
  const tagSet = new Set(info.tags);
  if (tagSet.has('cyberpunk') || info.rawStr.includes('cyber')) return 'cyberpunk';
  if (
    tagSet.has('space') ||
    tagSet.has('sci_fi') ||
    info.rawStr.includes('sci_fi') ||
    info.rawStr.includes('scifi') ||
    info.rawStr.includes('space')
  ) {
    return 'sci_fi';
  }
  if (
    tagSet.has('post_apocalypse') ||
    info.rawStr.includes('post_apoc') ||
    info.rawStr.includes('nuclear') ||
    info.rawStr.includes('wasteland') ||
    info.rawStr.includes('fallout')
  ) {
    return 'post_apoc';
  }
  if (
    tagSet.has('steampunk') ||
    info.rawStr.includes('steampunk') ||
    info.rawStr.includes('clockwork') ||
    info.rawStr.includes('victorian')
  ) {
    return 'steampunk';
  }
  return 'fantasy';
}

export function getElementDisplayKey(rawElem, scenario = null) {
  const cleaned = String(rawElem || '').trim().toLowerCase();
  if (!cleaned) return 'elements.physical';
  if (cleaned.startsWith('elements.')) return cleaned;
  const canon = resolveCanonicalElement(cleaned);
  const bucket = normalizeElementSkinBucket(scenario);
  const skins = GENRE_ELEMENT_DISPLAY_SKINS[canon];
  if (skins) {
    return skins[bucket] || skins.default || `elements.${canon}`;
  }
  return `elements.${canon}`;
}

export function resolveElementLabel(t, elem, scenario = null) {
  const dispKey = getElementDisplayKey(elem, scenario);
  const fallback = DEFAULT_ELEMENT_LABELS[dispKey] || humanizeToken(dispKey.replace(/^elements\./, ''));
  return translateWithFallback(t, dispKey, fallback);
}

export function resolveGroupedWardLabel(t, wardKey) {
  const norm = String(wardKey || '').trim().toLowerCase();
  const fallback = DEFAULT_GROUPED_WARD_LABELS[norm] || humanizeToken(norm);
  return translateWithFallback(t, `grouped_wards.${norm}`, fallback);
}

export function resolveAffixLabel(t, affixKey, scenario = null) {
  const norm = String(affixKey || '').trim().toLowerCase();
  if (!norm) return '';
  if (norm.endsWith('_convert')) {
    const elem = norm.slice(0, -'_convert'.length);
    return `${resolveElementLabel(t, elem, scenario)} Conversion`;
  }
  if (Object.prototype.hasOwnProperty.call(DEFAULT_GROUPED_WARD_LABELS, norm)) {
    return resolveGroupedWardLabel(t, norm);
  }
  const fallback = DEFAULT_STAT_KEY_LABELS[norm] || humanizeToken(norm);
  return translateWithFallback(t, `affixes.${norm}`, fallback);
}

export function resolveModLabel(t, modOrId) {
  if (!modOrId) return '';
  if (typeof modOrId === 'string') {
    const norm = modOrId.trim().toLowerCase();
    return translateWithFallback(t, `mods.${norm}`, humanizeToken(norm));
  }
  const modId = String(modOrId.mod_id || '').trim().toLowerCase();
  const nameKey = String(modOrId.name_key || (modId ? `mods.${modId}` : '')).trim();
  const fallback = String(modOrId.name || humanizeToken(modId || nameKey.replace(/^mods\./, '')));
  return nameKey ? translateWithFallback(t, nameKey, fallback) : fallback;
}

export function resolveMountGroupLabel(t, mountGroup) {
  const norm = String(mountGroup || '').trim().toLowerCase();
  if (!norm) return '';
  const fallback = DEFAULT_MOUNT_GROUP_LABELS[norm] || humanizeToken(norm);
  return translateWithFallback(t, `mount_groups.${norm}`, fallback);
}

export function formatStatKeyHumanLabel(rawKey, t = null, scenario = null) {
  const norm = String(rawKey || '').trim().toLowerCase();
  if (!norm) return '';
  if (norm.endsWith('_convert')) {
    const elem = norm.slice(0, -'_convert'.length);
    return resolveElementLabel(t, elem, scenario);
  }
  if (Object.prototype.hasOwnProperty.call(DEFAULT_GROUPED_WARD_LABELS, norm)) {
    return resolveGroupedWardLabel(t, norm);
  }
  if (t && typeof t === 'function') {
    const affixTry = t(`affixes.${norm}`, { defaultValue: '' });
    if (affixTry && affixTry !== `affixes.${norm}`) return affixTry;
  }
  if (DEFAULT_STAT_KEY_LABELS[norm]) return DEFAULT_STAT_KEY_LABELS[norm];
  if (norm.endsWith('_res')) {
    return `${humanizeToken(norm.slice(0, -4))} Resist`;
  }
  if (norm.endsWith('_ward')) {
    return `${humanizeToken(norm.slice(0, -5))} Ward`;
  }
  if (norm.endsWith('_pct')) {
    const base = norm.slice(0, -4);
    return `${DEFAULT_STAT_KEY_LABELS[base] || humanizeToken(base)} %`;
  }
  return humanizeToken(norm);
}

function formatSignedNumber(num) {
  return num > 0 ? `+${num}` : `${num}`;
}

export function formatModDeltaSummary(deltas, t = null, scenario = null) {
  if (!deltas || typeof deltas !== 'object' || Array.isArray(deltas)) return [];
  const chips = [];
  for (const [rawKey, rawVal] of Object.entries(deltas)) {
    const key = String(rawKey || '').trim().toLowerCase();
    if (!key || rawVal === null || rawVal === undefined || rawVal === false) continue;
    if (key === 'suppressed' && rawVal === true) {
      chips.push('Suppressed');
      continue;
    }
    if (key === 'hazard_seal' && rawVal === true) {
      chips.push(translateWithFallback(t, 'equipment.thermal_hazard_seal', 'Hazard Sealed'));
      continue;
    }
    if (key === 'functional_traits' && Array.isArray(rawVal)) {
      for (const ft of rawVal) {
        if (ft) chips.push(humanizeToken(ft));
      }
      continue;
    }
    if (key === 'on_hit_debuffs' && Array.isArray(rawVal)) {
      for (const db of rawVal) {
        if (!db || !db.status) continue;
        const pct = db.chance ? `${Math.round(Number(db.chance) * 100)}% ` : '';
        chips.push(`${pct}${db.status}`);
      }
      continue;
    }
    if (key === 'type_dt' && rawVal && typeof rawVal === 'object') {
      for (const [dtKey, dtVal] of Object.entries(rawVal)) {
        const num = Number(dtVal);
        if (!Number.isFinite(num) || num === 0) continue;
        chips.push(`${formatSignedNumber(num)} ${humanizeToken(dtKey)} DT`);
      }
      continue;
    }
    if (key.endsWith('_convert')) {
      const elem = key.slice(0, -'_convert'.length);
      const num = Number(rawVal);
      if (!Number.isFinite(num) || num === 0) continue;
      const pct = Math.abs(num) <= 1 ? Math.round(num * 100) : Math.round(num);
      chips.push(`${pct}% ${resolveElementLabel(t, elem, scenario)}`);
      continue;
    }
    if (key === 'mult_delta') {
      const num = Number(rawVal);
      if (!Number.isFinite(num) || num === 0) continue;
      chips.push(`${num > 0 ? '+' : ''}${num.toFixed(2)}x DMG`);
      continue;
    }
    if (typeof rawVal === 'number' && rawVal !== 0) {
      const label = formatStatKeyHumanLabel(key, t, scenario);
      if (key === 'blind_immune' || key === 'gas_immune') {
        chips.push(label);
      } else if (key === 'status_duration') {
        chips.push(`${formatSignedNumber(Math.round(rawVal))}t ${label}`);
      } else if (RATIO_PCT_STAT_KEYS.has(key)) {
        const pct = Math.abs(rawVal) <= 1 ? Math.round(rawVal * 100) : Math.round(rawVal);
        chips.push(`${formatSignedNumber(pct)}% ${label}`);
      } else if (INT_PCT_STAT_KEYS.has(key) || key.endsWith('_res') || key.endsWith('_ward')) {
        chips.push(`${formatSignedNumber(Math.round(rawVal))}% ${label}`);
      } else {
        chips.push(`${formatSignedNumber(rawVal)} ${label}`);
      }
    }
  }
  return chips;
}

const PASSIVE_SCALAR_KEYS = [
  'armor_penetration',
  'crit_damage',
  'execute_bonus',
  'counter_thorns',
  'riposte_chance',
  'bleed_chance',
  'lifesteal',
  'ambush_bonus',
  'poise_shred',
  'spell_crit_bonus',
  'first_strike_crit',
  'init_mod',
  'eva',
  'hp_on_kill',
  'mp_on_kill',
  'mp_on_hit',
  'guard_bonus',
  'status_duration',
  'thermal_comfort',
  'stealth',
];

export function resolveSignaturePassivePayload(sig, item = null) {
  if (!sig || typeof sig !== 'object') return null;
  if (
    !sig.weapon &&
    !sig.wearable &&
    !sig.warding
  ) {
    return sig;
  }
  const slotLow = String(item?.slot || '').trim().toLowerCase();
  const typeLow = String(item?.item_type || '').trim().toLowerCase();
  let subKey = 'wearable';
  if (typeLow === 'weapon' || slotLow.includes('weapon')) {
    subKey = 'weapon';
  } else if (
    ['inner top', 'outer top', 'bottom', 'top'].includes(slotLow) ||
    slotLow.startsWith('accessory') ||
    typeLow === 'clothing'
  ) {
    subKey = 'warding';
  }
  const sub = sig[subKey] || sig.wearable || sig.warding || sig.weapon || {};
  const out = { ...sig, ...sub };
  delete out.weapon;
  delete out.wearable;
  delete out.warding;
  return out;
}

export function formatSignaturePassiveSummary(sig, t = null, scenario = null) {
  if (!sig || typeof sig !== 'object') return '';
  if (typeof sig.description === 'string' && sig.description.trim()) {
    return sig.description.trim();
  }
  const parts = [];
  if (Array.isArray(sig.on_hit_debuffs)) {
    for (const db of sig.on_hit_debuffs) {
      if (!db || !db.status) continue;
      const pct = db.chance ? `${Math.round(Number(db.chance) * 100)}% ` : '';
      const dur = db.duration ? ` (${db.duration}t)` : '';
      parts.push(`${pct}${db.status}${dur}`);
    }
  }
  if (sig.retaliation_ward && typeof sig.retaliation_ward === 'object') {
    const rw = sig.retaliation_ward;
    if (rw.status) {
      const pct = rw.chance ? `${Math.round(Number(rw.chance) * 100)}% ` : '';
      const dur = rw.duration ? ` (${rw.duration}t)` : '';
      parts.push(`${pct}Retaliation ${rw.status}${dur}`);
    }
  }
  if (sig.stability_shred_bonus) {
    const ss = Number(sig.stability_shred_bonus);
    if (Number.isFinite(ss) && ss !== 0) {
      const pct = Math.abs(ss) <= 1 ? Math.round(ss * 100) : Math.round(ss);
      const matchHint = sig.matching_weakness_only ? ' (matching weakness)' : '';
      parts.push(`${formatSignedNumber(pct)}% Stability Shred${matchHint}`);
    }
  }
  if (sig.dr_bonus && typeof sig.dr_bonus === 'object') {
    for (const [el, val] of Object.entries(sig.dr_bonus)) {
      const num = Number(val);
      if (!Number.isFinite(num) || num === 0) continue;
      parts.push(`${formatSignedNumber(Math.round(num))}% ${resolveElementLabel(t, el, scenario)} DR`);
    }
  }
  if (sig.status_res && typeof sig.status_res === 'object') {
    for (const [st, val] of Object.entries(sig.status_res)) {
      const num = Number(val);
      if (!Number.isFinite(num) || num === 0) continue;
      parts.push(`${formatSignedNumber(Math.round(num))}% ${humanizeToken(st)} Resist`);
    }
  }
  if (sig.spell_mp_discount_extra) {
    const disc = Math.round(Number(sig.spell_mp_discount_extra));
    if (Number.isFinite(disc) && disc !== 0) {
      parts.push(`-${Math.abs(disc)} Spell MP Cost`);
    }
  }
  if (sig.turn_regen_pct !== undefined && sig.turn_regen_pct !== null) {
    const tr = sig.turn_regen_pct;
    if (typeof tr === 'object' && !Array.isArray(tr)) {
      for (const [resKey, rawV] of Object.entries(tr)) {
        const num = Number(rawV);
        if (!Number.isFinite(num) || num === 0) continue;
        const pct = Math.abs(num) <= 1 ? Math.round(num * 100) : Math.round(num);
        parts.push(`${formatSignedNumber(pct)}% ${resKey.toUpperCase()}/turn`);
      }
    } else {
      const num = Number(tr);
      if (Number.isFinite(num) && num !== 0) {
        const pct = Math.abs(num) <= 1 ? Math.round(num * 100) : Math.round(num);
        parts.push(`${formatSignedNumber(pct)}% Regen/turn`);
      }
    }
  }
  for (const key of PASSIVE_SCALAR_KEYS) {
    const rawV = sig[key];
    if (rawV === undefined || rawV === null || rawV === false) continue;
    const num = Number(rawV);
    if (!Number.isFinite(num) || num === 0) continue;
    const label = formatStatKeyHumanLabel(key, t, scenario);
    if (key === 'status_duration') {
      parts.push(`${formatSignedNumber(Math.round(num))}t ${label}`);
    } else if (RATIO_PCT_STAT_KEYS.has(key)) {
      const pct = Math.abs(num) <= 1 ? Math.round(num * 100) : Math.round(num);
      parts.push(`${formatSignedNumber(pct)}% ${label}`);
    } else if (INT_PCT_STAT_KEYS.has(key)) {
      parts.push(`${formatSignedNumber(Math.round(num))}% ${label}`);
    } else {
      parts.push(`${formatSignedNumber(Math.round(num))} ${label}`);
    }
  }
  return parts.join(' • ');
}

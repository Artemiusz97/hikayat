const NON_CONSUMABLE_TYPES = new Set([
  'weapon',
  'armor',
  'shield',
  'accessory',
  'helmet',
  'head',
  'headwear',
  'boots',
  'shoes',
  'gloves',
  'ring',
  'amulet',
  'cloak',
  'clothing',
  'top',
  'bottom',
  'outerwear',
  'lingerie',
  'bra',
  'underwear',
  'misc',
  'gift',
  'novelty',
  'key item',
  'quest',
  'quest item',
  'narrative artifact',
  'narrative',
  'spellbook',
  'digital media',
]);

const CONSUMABLE_TYPES = new Set([
  'potion',
  'consumable',
  'food',
  'drink',
  'remedy',
  'tonic',
  'scroll',
  'elixir',
  'throwable',
  'tactical',
  'coating',
  'venom',
  'oil',
]);

const HOSTILE_KEYWORDS = [
  'sleep',
  'sleeping',
  'sedative',
  'tranquil',
  'poison',
  'toxin',
  'venom',
  'paralyz',
  'chloroform',
  'aphrodisiac',
  'love potion',
  'truth serum',
  'drugged',
  'spiked',
  'smoke bomb',
  'flashbang',
  'grenade',
  'acid flask',
  'firebomb',
  'explosive',
  'corrosive',
];

const FOOD_DRINK_KEYWORDS = [
  'tea',
  'coffee',
  'latte',
  'boba',
  'wine',
  'ale',
  'beer',
  'sake',
  'cider',
  'whiskey',
  'cocktail',
  'snack',
  'bento',
  'meal',
  'ration',
  'cake',
  'chocolate',
  'candy',
  'soup',
  'stew',
  'bread',
  'rice',
  'noodle',
  'pastry',
  'juice',
  'milk',
  'water',
  'soda',
  'onigiri',
];

const OOC_COVERT_NARRATIVE_EFFECTS = new Set([
  'covert_toxin',
  'sleeping_draught',
  'truth_serum',
  'sedative',
  'aphrodisiac',
  'aphrodisiac_elixir',
  'pheromone',
  'pheromone_perfume',
  'massage_oil',
  'warming_massage_oil',
]);

const OOC_COVERT_KEYWORDS = [
  'truth serum',
  'sleeping',
  'sedative',
  'chloroform',
  'aphrodisiac',
  'love potion',
  'pheromone',
  'massage oil',
  'covert toxin',
];

const COMBAT_QUICK_BELT_ROLES = new Set([
  'potion',
  'remedy',
  'elixir',
  'coating',
  'throwable',
  'tactical',
]);

const NON_COMBAT_QUICK_BELT_ROLES = new Set(['food', 'drink', 'narrative']);

const NARRATIVE_KEYWORDS = [
  ...FOOD_DRINK_KEYWORDS,
  'perfume',
  'incense',
  'aphrodisiac',
  'draught',
  'sedative',
  'sleeping',
  'love potion',
  'truth serum',
  'pheromone',
];

export const isKeyQuestItem = (item) => {
  if (!item || typeof item !== 'object') return false;
  if (item?.inspect_data?.is_key_item) return true;
  if (item.is_quest_locked || item.is_key_item) return true;
  const type = String(item.type || item.item_type || '').toLowerCase();
  const eff = String(item.effect || '').toLowerCase();
  return (
    type.includes('key') ||
    type.includes('quest') ||
    type.includes('narrative artifact') ||
    eff.includes('important narrative item:') ||
    eff.includes('"is_key_item":true') ||
    eff.includes('"is_key_item": true')
  );
};

export const isHostileConsumable = (item) => {
  if (!item || typeof item !== 'object') return false;
  if (typeof item?.inspect_data?.is_hostile_consumable === 'boolean') {
    return item.inspect_data.is_hostile_consumable;
  }
  const combined = `${item.name || ''} ${item.clean_effect || ''} ${item.effect || ''}`.toLowerCase();
  return HOSTILE_KEYWORDS.some((kw) => combined.includes(kw));
};

export const getConsumableUsageMode = (item) => {
  if (!item || typeof item !== 'object') return 'non_consumable';
  const serverMode = item?.inspect_data?.usage_mode;
  if (serverMode) return serverMode;
  if (item?.can_dry_wet || item?.inspect_data?.can_dry_wet) {
    return 'mechanical';
  }

  if (isKeyQuestItem(item)) return 'non_consumable';
  const type = String(item.type || item.item_type || '').trim().toLowerCase();
  const name = String(item.name || '').trim().toLowerCase();
  const rawEff = String(item.effect || '').trim();
  const eff = String(item.clean_effect || rawEff).toLowerCase();

  if (
    type === 'spellbook' ||
    rawEff.startsWith('[SPELLBOOK_JSON]') ||
    rawEff.startsWith('[DIGITAL_JSON]') ||
    type.includes('digital')
  ) {
    return 'non_consumable';
  }
  if (
    (rawEff.startsWith('[GEAR_JSON]') || rawEff.startsWith('[ITEM_JSON]')) &&
    !CONSUMABLE_TYPES.has(type)
  ) {
    return 'non_consumable';
  }
  if (
    NON_CONSUMABLE_TYPES.has(type) &&
    !CONSUMABLE_TYPES.has(type) &&
    !['potion', 'elixir', 'tonic', 'draught', 'remedy', 'aphrodisiac', 'sedative'].some((kw) =>
      name.includes(kw)
    )
  ) {
    return 'non_consumable';
  }

  if (
    type === 'throwable' ||
    ['bomb', 'grenade', 'flashbang', 'acid flask', 'firebomb', 'explosive'].some((kw) =>
      `${name} ${eff}`.includes(kw)
    )
  ) {
    return 'throwable';
  }

  const hasMech =
    /(?:\bheal|\brestor|\bcure|\+|\bhp\b|\bmp\b|\batk\b|\bdef\b|\beva\b|\bdt\b|\bdr\b|mikstura|pulih|heilen|治疗|恢复)/i.test(
      eff
    ) || ['healing', 'mana', 'antidote'].some((kw) => name.includes(kw));

  const hasNarr =
    type === 'food' ||
    type === 'drink' ||
    isHostileConsumable(item) ||
    NARRATIVE_KEYWORDS.some((kw) => `${name} ${eff}`.includes(kw));

  if (!hasMech && !hasNarr) {
    if (
      CONSUMABLE_TYPES.has(type) ||
      ['potion', 'elixir', 'tonic', 'draught', 'remedy', 'snack', 'ration', 'tea'].some((kw) =>
        name.includes(kw)
      )
    ) {
      return 'narrative';
    }
    return 'non_consumable';
  }
  if (hasMech && hasNarr) return 'hybrid';
  if (hasMech) return 'mechanical';
  return 'narrative';
};

export const isUsableConsumable = (item) => {
  const mode = getConsumableUsageMode(item);
  return mode === 'mechanical' || mode === 'narrative' || mode === 'hybrid' || mode === 'throwable';
};

const _isSpellbookItem = (item) => {
  if (!item || typeof item !== 'object') return false;
  const type = String(item.type || item.item_type || '').trim().toLowerCase();
  const rawEff = String(item.effect || '').trim();
  const name = String(item.name || '').trim();
  return (
    type === 'spellbook' ||
    rawEff.startsWith('[SPELLBOOK_JSON]') ||
    /^(spellbook|grimoire|tome):/i.test(name)
  );
};

export const isCombatQuickBeltConsumable = (item) => {
  if (!item || typeof item !== 'object') return false;
  if (item.equipped || isKeyQuestItem(item) || _isSpellbookItem(item)) return false;
  const mode = getConsumableUsageMode(item);
  if (mode === 'non_consumable') return false;

  if (typeof item?.inspect_data?.combat_usable === 'boolean') {
    return item.inspect_data.combat_usable;
  }

  const role = String(item?.inspect_data?.consumable_role || item?.consumable_role || '')
    .trim()
    .toLowerCase();
  const narrEff = String(item?.inspect_data?.narrative_effect || item?.narrative_effect || '')
    .trim()
    .toLowerCase();
  const tacticalKind = String(item?.inspect_data?.tactical_kind || item?.tactical_kind || '')
    .trim()
    .toLowerCase();

  if (NON_COMBAT_QUICK_BELT_ROLES.has(role)) return false;
  if (OOC_COVERT_NARRATIVE_EFFECTS.has(narrEff)) return false;
  if (role === 'covert') {
    return (
      narrEff === 'blade_venom' ||
      tacticalKind === 'weapon_coating' ||
      tacticalKind === 'smoke_bomb' ||
      tacticalKind === 'flashbang'
    );
  }
  if (COMBAT_QUICK_BELT_ROLES.has(role)) return true;

  if (item?.can_dry_wet || item?.inspect_data?.can_dry_wet) return false;

  const type = String(item.type || item.item_type || '').trim().toLowerCase();
  if (type === 'food' || type === 'drink') return false;

  const combined = `${item.name || ''} ${item.clean_effect || ''} ${item.effect || ''}`.toLowerCase();
  if (
    OOC_COVERT_KEYWORDS.some((kw) => combined.includes(kw)) &&
    !['blade venom', 'coating', 'bomb', 'grenade', 'flashbang'].some((kw) => combined.includes(kw))
  ) {
    return false;
  }
  if (FOOD_DRINK_KEYWORDS.some((kw) => combined.includes(kw))) {
    return false;
  }
  if (
    ['potion', 'remedy', 'elixir', 'tonic', 'throwable', 'tactical', 'coating', 'venom'].includes(
      type
    )
  ) {
    return true;
  }
  return mode === 'throwable' || mode === 'mechanical' || mode === 'hybrid';
};

export const canShareConsumable = (item) => {
  if (!item || typeof item !== 'object') return false;
  if (item.equipped || isKeyQuestItem(item) || _isSpellbookItem(item)) return false;
  if (typeof item?.inspect_data?.can_share === 'boolean') {
    return item.inspect_data.can_share;
  }
  const role = String(item?.inspect_data?.consumable_role || item?.consumable_role || '')
    .trim()
    .toLowerCase();
  if (role === 'food' || role === 'drink') return true;
  if (role) return false;

  const type = String(item.type || item.item_type || '').trim().toLowerCase();
  if (type === 'food' || type === 'drink') return !isHostileConsumable(item);
  if (type === 'consumable' && !isHostileConsumable(item)) {
    const combined = `${item.name || ''} ${item.clean_effect || ''}`.toLowerCase();
    return FOOD_DRINK_KEYWORDS.some((kw) => combined.includes(kw));
  }
  return false;
};

export const getConsumableSubCategory = (item) => {
  if (_isSpellbookItem(item)) return 'spellbooks';
  const role = String(item?.inspect_data?.consumable_role || item?.consumable_role || '')
    .trim()
    .toLowerCase();
  const type = String(item?.type || item?.item_type || '').trim().toLowerCase();
  if (role === 'food' || role === 'drink' || type === 'food' || type === 'drink' || canShareConsumable(item)) {
    return 'food_drinks';
  }
  return 'potions_tactical';
};

export const getQuickBeltPinKey = (item) => {
  if (!item || typeof item !== 'object') return '';
  const explicitKey = String(item?.inspect_data?.pin_key || '').trim().toLowerCase();
  if (explicitKey) return explicitKey;
  const archId = String(item?.archetype_id || item?.inspect_data?.archetype_id || '')
    .trim()
    .toLowerCase();
  if (archId) return archId;
  const normName = String(item.name || '').trim().toLowerCase().replace(/\s+/g, ' ');
  const normType = String(item.item_type || item.type || '')
    .trim()
    .toLowerCase()
    .replace(/\s+/g, ' ');
  if (!normName && !normType) return '';
  return `${normName}|${normType}`;
};

export const getQuickBeltCategory = (item) => {
  if (!item || typeof item !== 'object') return 'recovery';
  const role = String(item?.inspect_data?.consumable_role || item?.consumable_role || '')
    .trim()
    .toLowerCase();
  const narrEff = String(item?.inspect_data?.narrative_effect || item?.narrative_effect || '')
    .trim()
    .toLowerCase();
  const tacticalKind = String(item?.inspect_data?.tactical_kind || item?.tactical_kind || '')
    .trim()
    .toLowerCase();

  // Respect explicit canonical role / tactical_kind first before falling back to name keywords.
  if (role === 'throwable' || tacticalKind === 'smoke_bomb' || tacticalKind === 'flashbang') {
    return 'throwables';
  }
  if (role === 'coating' || tacticalKind === 'weapon_coating' || narrEff === 'blade_venom') {
    return 'coatings';
  }
  if (role === 'remedy') {
    return 'remedies';
  }
  if (role === 'elixir') {
    return 'elixirs_wards';
  }
  if (role === 'potion') {
    return 'recovery';
  }

  const type = String(item.type || item.item_type || '').trim().toLowerCase();
  const combined = `${item.name || ''} ${item.clean_effect || ''} ${item.effect || ''}`.toLowerCase();

  if (
    type === 'throwable' ||
    getConsumableUsageMode(item) === 'throwable' ||
    ['bomb', 'grenade', 'flashbang', 'acid flask', 'firebomb', 'salt pouch'].some((kw) =>
      combined.includes(kw)
    )
  ) {
    return 'throwables';
  }
  if (
    type === 'coating' ||
    type === 'venom' ||
    ['coating', 'whetstone', 'blade venom'].some((kw) => combined.includes(kw))
  ) {
    return 'coatings';
  }
  if (
    type === 'remedy' ||
    ['antidote', 'coagulant', 'panacea', 'remedy', 'cleanse'].some((kw) => combined.includes(kw))
  ) {
    return 'remedies';
  }
  if (
    type === 'elixir' ||
    type === 'tonic' ||
    ['elixir', 'tonic', 'ward', 'barrier', 'aegis', 'stim', 'stabilizer', 'veil'].some((kw) =>
      combined.includes(kw)
    )
  ) {
    return 'elixirs_wards';
  }
  return 'recovery';
};

const QUICK_BELT_CATEGORY_RANK = {
  recovery: 1,
  remedies: 2,
  coatings: 3,
  elixirs_wards: 4,
  throwables: 5,
};

export const sortCombatQuickBeltItems = (items, pinnedKeys = []) => {
  const list = Array.isArray(items) ? [...items] : [];
  const normalizedPins = (Array.isArray(pinnedKeys) ? pinnedKeys : [])
    .map((k) => String(k || '').trim().toLowerCase())
    .filter(Boolean);
  const pinIndex = new Map();
  normalizedPins.forEach((k, idx) => {
    if (!pinIndex.has(k)) pinIndex.set(k, idx);
  });

  return list.sort((a, b) => {
    const aKey = getQuickBeltPinKey(a);
    const bKey = getQuickBeltPinKey(b);
    const aPin = aKey && pinIndex.has(aKey) ? pinIndex.get(aKey) : -1;
    const bPin = bKey && pinIndex.has(bKey) ? pinIndex.get(bKey) : -1;

    if (aPin >= 0 && bPin >= 0) return aPin - bPin;
    if (aPin >= 0) return -1;
    if (bPin >= 0) return 1;

    const aRank = QUICK_BELT_CATEGORY_RANK[getQuickBeltCategory(a)] ?? 99;
    const bRank = QUICK_BELT_CATEGORY_RANK[getQuickBeltCategory(b)] ?? 99;
    return aRank - bRank;
  });
};

export const getAllowedUseActions = ({ item, targetType = 'self', inCombat = false }) => {
  const mode = getConsumableUsageMode(item);
  if (mode === 'non_consumable') {
    return {
      canQuickUse: false,
      canTurnUse: false,
      canShare: false,
      canGift: false,
      mode,
      combatBlocked: false,
    };
  }

  const combatUsable = isCombatQuickBeltConsumable(item);
  const shareable = canShareConsumable(item);
  const giftable = !isKeyQuestItem(item) && !item?.is_pact_locked;

  if (inCombat) {
    if (!combatUsable) {
      return {
        canQuickUse: false,
        canTurnUse: false,
        canShare: false,
        canGift: false,
        mode,
        combatBlocked: true,
      };
    }
    return {
      canQuickUse: false,
      canTurnUse: true,
      canShare: false,
      canGift: false,
      mode,
      combatBlocked: false,
    };
  }

  const isRecipient =
    targetType === 'npc' || targetType === 'companion' || targetType === 'player';
  const canShare = isRecipient && shareable;
  const canGift = isRecipient && giftable;

  if (
    targetType === 'npc' ||
    targetType === 'contact' ||
    targetType === 'enemy' ||
    targetType === 'monster'
  ) {
    return {
      canQuickUse: false,
      canTurnUse: true,
      canShare,
      canGift,
      mode,
      combatBlocked: false,
    };
  }
  if (mode === 'mechanical') {
    return {
      canQuickUse: true,
      canTurnUse: false,
      canShare,
      canGift,
      mode,
      combatBlocked: false,
    };
  }
  if (mode === 'narrative' || mode === 'throwable') {
    return {
      canQuickUse: false,
      canTurnUse: true,
      canShare,
      canGift,
      mode,
      combatBlocked: false,
    };
  }
  if (mode === 'hybrid') {
    return {
      canQuickUse: true,
      canTurnUse: true,
      canShare,
      canGift,
      mode,
      combatBlocked: false,
    };
  }
  return {
    canQuickUse: false,
    canTurnUse: false,
    canShare: false,
    canGift: false,
    mode,
    combatBlocked: false,
  };
};

const ENVELOPE_TAG_NAMES = [
  'GEAR_JSON',
  'ITEM_JSON',
  'SPELLBOOK_JSON',
  'CONSUMABLE_JSON',
  'DIGITAL_JSON',
];
const PAIRED_ENVELOPE_TAG_RE = new RegExp(
  `\\[(${ENVELOPE_TAG_NAMES.join('|')})(?:\\b|:)[\\s\\S]*?\\[\\/\\1\\]`,
  'gi'
);
const ENVELOPE_TAG_HEAD_RE = new RegExp(
  `^\\[(?:${ENVELOPE_TAG_NAMES.join('|')})(?::|\\])`,
  'i'
);
const TRAILING_ENVELOPE_TAG_RE = new RegExp(
  `\\[(?:${ENVELOPE_TAG_NAMES.join('|')})(?:\\]|\\s*:)[\\s\\S]*$`,
  'i'
);

export const stripEnvelopeTags = (text) => {
  if (text == null) return '';
  const src = String(text)
    .replace(/\r\n?/g, '\n')
    .replace(PAIRED_ENVELOPE_TAG_RE, '');

  let out = '';
  let i = 0;
  const len = src.length;
  while (i < len) {
    if (src[i] === '[') {
      const slice = src.slice(i, i + 24);
      const headMatch = slice.match(ENVELOPE_TAG_HEAD_RE);
      if (headMatch) {
        const tagToken = headMatch[0];
        let j = i + tagToken.length;
        if (tagToken.endsWith(':')) {
          let depth = 1;
          let inStr = false;
          let esc = false;
          while (j < len && depth > 0) {
            const ch = src[j];
            if (inStr) {
              if (esc) esc = false;
              else if (ch === '\\') esc = true;
              else if (ch === '"') inStr = false;
            } else if (ch === '"') {
              inStr = true;
            } else if (ch === '[') {
              depth += 1;
            } else if (ch === ']') {
              depth -= 1;
            }
            j += 1;
          }
          i = j;
          continue;
        }
        while (j < len && (src[j] === ' ' || src[j] === '\t')) {
          j += 1;
        }
        if (j < len && src[j] === '{') {
          let depth = 0;
          let inStr = false;
          let esc = false;
          while (j < len) {
            const ch = src[j];
            if (inStr) {
              if (esc) esc = false;
              else if (ch === '\\') esc = true;
              else if (ch === '"') inStr = false;
            } else if (ch === '"') {
              inStr = true;
            } else if (ch === '{') {
              depth += 1;
            } else if (ch === '}') {
              depth -= 1;
              if (depth === 0) {
                j += 1;
                break;
              }
            }
            j += 1;
          }
          i = j;
          continue;
        }
        const nl = src.indexOf('\n', i);
        i = nl === -1 ? len : nl;
        continue;
      }
    }
    out += src[i];
    i += 1;
  }

  return out
    .replace(TRAILING_ENVELOPE_TAG_RE, '')
    .replace(/[ \t]{2,}/g, ' ')
    .replace(/\s*\n\s*/g, ' ')
    .trim();
};

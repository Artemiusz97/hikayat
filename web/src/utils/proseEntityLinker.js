import { formatCleanLocation } from './locationFormat.js';
import { isAnomalousNpc, normalizeActorName } from './sceneTargets.js';

const CJK_CHAR_RE = /\p{Script=Han}/u;
const REF_TAG_RE = /<ref\s+char="([^"]+)"(?:\s+role="([^"]*)")?>([\s\S]*?)<\/ref>/gi;

const SMALL_TITLE_CONNECTORS = new Set([
  'a', 'an', 'and', 'at', 'by', 'de', 'der', 'di', 'die', 'das', 'for', 'from',
  'in', 'into', 'la', 'le', 'of', 'on', 'or', 'the', 'to', 'van', 'von', 'with',
  'i', 'w', 'z', 'do', 'na', 'od', 'dan', 'ke', 'dari', 'di', 'yg',
]);

const GENERIC_LATIN_STOPWORDS = new Set([
  // Common nouns & concrete scene props explicitly guarded against false positives
  'key', 'keys', 'note', 'notes', 'door', 'doors', 'room', 'rooms', 'ring', 'rings',
  'book', 'books', 'coin', 'coins', 'letter', 'letters', 'blade', 'blades', 'sword', 'swords',
  'water', 'tea', 'bag', 'bags', 'box', 'boxes', 'map', 'maps', 'pen', 'pens', 'cup', 'cups',
  'bed', 'beds', 'chair', 'chairs', 'table', 'tables', 'desk', 'desks', 'hall', 'halls',
  'path', 'paths', 'road', 'roads', 'gate', 'gates', 'wall', 'walls', 'floor', 'floors',
  'house', 'home', 'shop', 'store', 'food', 'bread', 'gold', 'silver', 'iron', 'wood',
  'stone', 'paper', 'glass', 'cloth', 'cloak', 'coat', 'boots', 'hat', 'shield', 'staff',
  'dagger', 'potion', 'scroll', 'amulet', 'bottle', 'candle', 'lantern', 'chest', 'lock',
  'window', 'stairs', 'garden', 'market', 'tavern', 'inn', 'street', 'alley', 'forest',
  'river', 'bridge', 'tower', 'castle', 'temple', 'church', 'school', 'office', 'clinic',
  'cafe', 'bar', 'park', 'area', 'place', 'spot', 'zone', 'city', 'town', 'village',
  'man', 'woman', 'boy', 'girl', 'child', 'kid', 'guard', 'merchant', 'stranger', 'person',
  'friend', 'enemy', 'boss', 'king', 'queen', 'lord', 'lady', 'sir', 'miss', 'doctor',
  'master', 'hero', 'player', 'you', 'one', 'two', 'three', 'day', 'night', 'time',
  'hand', 'head', 'eye', 'eyes', 'heart', 'shadow', 'light', 'fire', 'wind', 'rain',
  'blood', 'voice', 'name', 'mark', 'sign', 'clue', 'lead', 'case', 'file', 'card',
  'phone', 'mail', 'list', 'item', 'gear', 'weapon', 'armor', 'spell', 'skill',
  // Common English verbs / prepositions / adjectives
  'the', 'and', 'for', 'with', 'from', 'that', 'this', 'these', 'those', 'there', 'here',
  'who', 'what', 'when', 'where', 'why', 'how', 'all', 'any', 'some', 'old', 'new', 'red',
  // Polish generic nouns
  'klucz', 'notatka', 'drzwi', 'pokój', 'pokoj', 'pierścień', 'księga', 'moneta', 'list',
  'miecz', 'woda', 'herbata', 'torba', 'mapa', 'stół', 'dom', 'miasto', 'ulica', 'las',
  // German generic nouns
  'schlüssel', 'notiz', 'tür', 'tur', 'raum', 'zimmer', 'buch', 'münze', 'brief', 'klinge',
  'schwert', 'wasser', 'tee', 'tisch', 'haus', 'stadt', 'wald',
  // Malay generic nouns
  'kunci', 'nota', 'pintu', 'bilik', 'cincin', 'buku', 'syiling', 'surat', 'bilah',
  'pedang', 'air', 'teh', 'meja', 'rumah', 'bandar', 'jalan', 'hutan',
]);

const GENERIC_CJK_STOPWORDS = new Set([
  '房间', '钥匙', '笔记', '纸条', '房门', '门锁', '戒指', '书本', '金币', '银币',
  '信件', '刀剑', '茶水', '清水', '桌子', '椅子', '衣服', '口袋', '地方', '这里', '那里',
]);

const TYPE_PRIORITY = {
  npc: 0,
  location: 1,
  clue: 2,
  item: 3,
  lore: 4,
};

const escapeRegExp = (str) => String(str).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

const isMultiWordCapitalizedTitle = (words) => {
  if (!Array.isArray(words) || words.length < 2) return false;
  let sawContentWord = false;
  for (const w of words) {
    const clean = w.replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}]+$/gu, '');
    if (!clean) continue;
    const low = clean.toLowerCase();
    if (SMALL_TITLE_CONNECTORS.has(low)) continue;
    sawContentWord = true;
    if (!/^\p{Lu}/u.test(clean)) return false;
  }
  return sawContentWord;
};

/**
 * Evaluate whether an entity name can safely be auto-linked inside prose without
 * high false-positive noise.
 */
export function evaluateEntityLinkability(rawName) {
  const name = String(rawName || '').trim();
  if (!name || name.length > 64) {
    return { linkable: false, isCjk: false, requireCapitalizedMatch: false };
  }

  if (CJK_CHAR_RE.test(name)) {
    const core = name.replace(/[\s\p{P}]/gu, '');
    if (core.length < 2 || GENERIC_CJK_STOPWORDS.has(core) || GENERIC_CJK_STOPWORDS.has(name)) {
      return { linkable: false, isCjk: true, requireCapitalizedMatch: false };
    }
    return { linkable: true, isCjk: true, requireCapitalizedMatch: false };
  }

  const words = name.split(/\s+/).filter(Boolean);
  if (words.length === 1) {
    const base = words[0].replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}]+$/gu, '');
    if (base.length < 3) {
      return { linkable: false, isCjk: false, requireCapitalizedMatch: false };
    }
    if (GENERIC_LATIN_STOPWORDS.has(base.toLowerCase())) {
      return { linkable: false, isCjk: false, requireCapitalizedMatch: false };
    }
    return { linkable: true, isCjk: false, requireCapitalizedMatch: false };
  }

  const compactLen = name.replace(/\s+/g, '').length;
  if (compactLen < 4) {
    return { linkable: false, isCjk: false, requireCapitalizedMatch: false };
  }

  const nonConnectors = words
    .map((w) => w.replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}]+$/gu, ''))
    .filter((w) => w && !SMALL_TITLE_CONNECTORS.has(w.toLowerCase()));
  if (nonConnectors.length === 0) {
    return { linkable: false, isCjk: false, requireCapitalizedMatch: false };
  }

  const hasGenericWord = nonConnectors.some((w) => GENERIC_LATIN_STOPWORDS.has(w.toLowerCase()));
  const allGenericWords = nonConnectors.every((w) => GENERIC_LATIN_STOPWORDS.has(w.toLowerCase()));
  const capitalizedTitle = isMultiWordCapitalizedTitle(words);

  if (allGenericWords && !capitalizedTitle) {
    return { linkable: false, isCjk: false, requireCapitalizedMatch: false };
  }

  return {
    linkable: true,
    isCjk: false,
    requireCapitalizedMatch: hasGenericWord && capitalizedTitle,
  };
}

const matchesWordsAsTitle = (matchedText) => {
  const words = String(matchedText || '').split(/\s+/).filter(Boolean);
  return isMultiWordCapitalizedTitle(words);
};

const pickSafeSnippet = (raw, maxLen = 140) => {
  const str = String(raw || '').replace(/\s+/g, ' ').trim();
  if (!str) return '';
  if (str.length <= maxLen) return str;
  const sliced = str.slice(0, maxLen);
  const lastSpace = sliced.lastIndexOf(' ');
  const cut = lastSpace >= Math.floor(maxLen * 0.55) ? sliced.slice(0, lastSpace) : sliced;
  return `${cut.trimEnd()}…`;
};

const resolveNpcPresenceAndPublicMeta = (rawEntry, { isPresent, deceasedSet, debugRevealAll }) => {
  const obj = typeof rawEntry === 'object' && rawEntry ? rawEntry : { name: String(rawEntry || '') };
  const name = (normalizeActorName(obj) || String(obj.name || obj.npc_name || '')).trim();
  const key = name.toLowerCase();

  const statusLow = String(obj.status || obj.vital_status || '').trim().toLowerCase();
  const isDeceased = Boolean(
    obj.is_deceased ||
      obj.alive === false ||
      statusLow === 'deceased' ||
      statusLow === 'dead' ||
      deceasedSet.has(key)
  );
  const presence = isDeceased ? 'deceased' : isPresent ? 'present' : 'elsewhere';

  const canRevealDebug = Boolean(debugRevealAll || obj.debug_revealed);
  const srcObj = canRevealDebug && obj.debug_profile ? { ...obj, ...obj.debug_profile } : obj;
  const basic = srcObj.basic_info && typeof srcObj.basic_info === 'object' ? srcObj.basic_info : {};

  // Strictly discovery-only public fields (never expose secret/hidden_agenda unless debugRevealAll)
  const role = String(
    srcObj.public_role ||
      srcObj.role ||
      srcObj.occupation ||
      basic.public_role ||
      basic.role ||
      basic.occupation ||
      ''
  ).trim();
  const faction = String(srcObj.faction || basic.faction || srcObj.affiliation || '').trim();
  const activity = isPresent
    ? String(srcObj.current_activity || srcObj.activity || '').trim()
    : '';
  const publicDesc =
    obj.is_discovered === false && !isPresent && !canRevealDebug
      ? ''
      : pickSafeSnippet(srcObj.description || basic.description || '');

  const subtitleParts = [role, faction, activity].filter(Boolean);
  return {
    name,
    subtitle: subtitleParts.join(' · '),
    snippet: publicDesc,
    presence,
  };
};

/**
 * Memoizable per-session entity index built exclusively from already-loaded client state
 * (zero extra API calls).
 */
export function buildProseEntityIndex({
  session = null,
  codex = null,
  inventory = null,
  debugRevealAll = false,
} = {}) {
  const entitiesByKey = new Map();

  const deceasedSet = new Set();
  for (const dList of [session?.deceased_characters, session?.dead_npcs]) {
    if (!Array.isArray(dList)) continue;
    for (const d of dList) {
      const nm = normalizeActorName(d) || (typeof d === 'string' ? d : d?.name || '');
      if (nm) deceasedSet.add(String(nm).trim().toLowerCase());
    }
  }

  const registerEntity = (record) => {
    const cleanName = String(record?.name || '').trim();
    if (!cleanName) return;
    const key = cleanName.toLowerCase();
    const existing = entitiesByKey.get(key);
    if (existing) {
      const existingPrio = TYPE_PRIORITY[existing.type] ?? 99;
      const nextPrio = TYPE_PRIORITY[record.type] ?? 99;
      // Merge richer NPC presence/details without letting lower-priority types overwrite NPCs
      if (existing.type === 'npc' && record.type === 'npc') {
        entitiesByKey.set(key, {
          ...existing,
          presence:
            existing.presence === 'deceased' || record.presence === 'deceased'
              ? 'deceased'
              : existing.presence === 'present' || record.presence === 'present'
                ? 'present'
                : 'elsewhere',
          subtitle: existing.subtitle || record.subtitle,
          snippet: existing.snippet || record.snippet,
        });
      } else if (nextPrio < existingPrio) {
        entitiesByKey.set(key, { ...record, key });
      }
      return;
    }

    const linkEval = evaluateEntityLinkability(cleanName);
    entitiesByKey.set(key, {
      ...record,
      name: cleanName,
      key,
      linkable: linkEval.linkable,
      isCjk: linkEval.isCjk,
      requireCapitalizedMatch: linkEval.requireCapitalizedMatch,
    });
  };

  // 1. NPCs (present scene NPCs -> contacts -> acquaintances -> discovered person lore)
  const presentNpcs = Array.isArray(session?.current_npcs) ? session.current_npcs : [];
  for (const npc of presentNpcs) {
    if (!npc || isAnomalousNpc(npc)) continue;
    const meta = resolveNpcPresenceAndPublicMeta(npc, { isPresent: true, deceasedSet, debugRevealAll });
    if (!meta.name) continue;
    registerEntity({
      type: 'npc',
      ...meta,
    });
  }

  const contacts = Array.isArray(codex?.contacts) ? codex.contacts : [];
  for (const c of contacts) {
    if (!c || c.is_dispatch_channel) continue;
    if (c.is_discovered === false && !debugRevealAll) continue;
    const meta = resolveNpcPresenceAndPublicMeta(c, { isPresent: false, deceasedSet, debugRevealAll });
    if (!meta.name) continue;
    registerEntity({
      type: 'npc',
      ...meta,
    });
  }

  const acquaintances = Array.isArray(codex?.acquaintances) ? codex.acquaintances : [];
  for (const acq of acquaintances) {
    if (!acq) continue;
    if (acq.is_discovered === false && !debugRevealAll) continue;
    const meta = resolveNpcPresenceAndPublicMeta(acq, { isPresent: false, deceasedSet, debugRevealAll });
    if (!meta.name) continue;
    registerEntity({
      type: 'npc',
      ...meta,
    });
  }

  const loreEntities = Array.isArray(codex?.lorebook?.entities) ? codex.lorebook.entities : [];
  for (const ent of loreEntities) {
    if (!ent || ent.entity_type !== 'person') continue;
    if (ent.is_discovered === false && !debugRevealAll) continue;
    const meta = resolveNpcPresenceAndPublicMeta(ent, { isPresent: false, deceasedSet, debugRevealAll });
    if (!meta.name) continue;
    registerEntity({
      type: 'npc',
      ...meta,
    });
  }

  // 2. Discovered Locations (current_location, lore places, session locations/world_nodes, choice targets)
  const pushLocation = (rawLoc, desc = '') => {
    const rawStr = String(rawLoc || '').trim();
    if (!rawStr) return;
    const shortDisplay = (formatCleanLocation(rawStr, { style: 'badge' }) || rawStr).trim();
    if (shortDisplay) {
      registerEntity({
        type: 'location',
        name: shortDisplay,
        fullLocation: rawStr,
        subtitle: shortDisplay !== rawStr ? formatCleanLocation(rawStr, { includeZone: true, style: 'badge' }) : '',
        snippet: pickSafeSnippet(desc),
      });
    }
  };

  if (session?.current_location) {
    pushLocation(session.current_location);
  }
  for (const ent of loreEntities) {
    const etype = String(ent?.entity_type || '').toLowerCase();
    if (etype !== 'place' && etype !== 'location') continue;
    if (ent.is_discovered === false && !debugRevealAll) continue;
    pushLocation(ent.name || ent.location, ent.description);
  }
  for (const locSource of [session?.locations, session?.known_locations, session?.world_nodes]) {
    if (!Array.isArray(locSource)) continue;
    for (const loc of locSource) {
      if (!loc) continue;
      if (typeof loc === 'string') {
        pushLocation(loc);
      } else if (typeof loc === 'object') {
        if (loc.is_discovered === false && !debugRevealAll) continue;
        pushLocation(loc.name || loc.location || loc.label, loc.description || '');
      }
    }
  }
  if (Array.isArray(session?.choices)) {
    for (const ch of session.choices) {
      if (ch?.target_location) {
        pushLocation(ch.target_location);
      }
    }
  }

  // 3. Active Clues
  const cluesList = [
    ...(Array.isArray(codex?.clues) ? codex.clues : []),
    ...(Array.isArray(session?.clues) ? session.clues : []),
  ];
  for (const clue of cluesList) {
    if (!clue || typeof clue !== 'object') continue;
    const clueTitle = String(clue.title || clue.name || '').trim();
    if (!clueTitle || clueTitle.length > 60) continue;
    registerEntity({
      type: 'clue',
      name: clueTitle,
      clueId: clue.id ?? null,
      subtitle: [clue.category, clue.linked_npc].filter(Boolean).join(' · '),
      snippet: pickSafeSnippet(clue.lead_text || clue.clue_text || clue.description || ''),
    });
  }

  // 4. Inventory Items
  const itemsList = Array.isArray(inventory?.items)
    ? inventory.items
    : Array.isArray(inventory)
      ? inventory
      : [];
  for (const item of itemsList) {
    if (!item || !item.name) continue;
    registerEntity({
      type: 'item',
      name: item.name,
      itemId: item.id ?? null,
      subtitle: item.item_type || item.type || (item.equipped ? 'Equipped' : ''),
      snippet: pickSafeSnippet(item.clean_effect || item.description || ''),
    });
  }

  // 5. Lore Entities & Factions
  for (const ent of loreEntities) {
    const etype = String(ent?.entity_type || '').toLowerCase();
    if (!ent || etype === 'person' || etype === 'place' || etype === 'location') continue;
    if (ent.name === '_macro_world_state' || ent.is_macro_world_state) continue;
    if (ent.is_discovered === false && !debugRevealAll) continue;
    registerEntity({
      type: 'lore',
      name: ent.name,
      subtitle: ent.entity_type_label || etype.replace(/_/g, ' '),
      snippet: pickSafeSnippet(ent.description || ''),
    });
  }
  const factionsList = Array.isArray(codex?.factions) ? codex.factions : [];
  for (const fac of factionsList) {
    if (!fac || !fac.name) continue;
    if (fac.is_discovered === false && !debugRevealAll) continue;
    registerEntity({
      type: 'lore',
      name: fac.name,
      subtitle: fac.category_tag?.label || '',
      snippet: pickSafeSnippet(fac.description || fac.notes || ''),
    });
  }

  // Sort longest-match-first, ties broken by type priority
  const matchable = Array.from(entitiesByKey.values())
    .filter((e) => e.linkable)
    .sort((a, b) => {
      if (b.name.length !== a.name.length) return b.name.length - a.name.length;
      return (TYPE_PRIORITY[a.type] ?? 99) - (TYPE_PRIORITY[b.type] ?? 99);
    })
    .slice(0, 160);

  let matcherRegex = null;
  if (matchable.length > 0) {
    const parts = [];
    // Order longest-first regardless of script:
    // Latin words use Unicode letter/digit lookarounds; CJK uses direct substring matching.
    for (const ent of matchable) {
      const escaped = escapeRegExp(ent.name);
      if (ent.isCjk) {
        parts.push(escaped);
      } else {
        parts.push(`(?<![\\p{L}\\p{N}_])(?:${escaped})(?![\\p{L}\\p{N}_])`);
      }
    }
    matcherRegex = new RegExp(`(${parts.join('|')})`, 'giu');
  }

  return {
    entitiesByKey,
    matchable,
    matcherRegex,
    lookupByName: (rawName, fallbackRole = '') => {
      const clean = String(rawName || '').trim();
      if (!clean) return null;
      const found = entitiesByKey.get(clean.toLowerCase());
      if (found) return found;
      return {
        type: 'npc',
        name: clean,
        key: clean.toLowerCase(),
        presence: deceasedSet.has(clean.toLowerCase()) ? 'deceased' : 'elsewhere',
        subtitle: String(fallbackRole || '').trim(),
        snippet: '',
      };
    },
  };
}

/**
 * Split a prose paragraph into typed tokens while:
 * 1) Preserving `<ref char="..." role="...">...</ref>` segments first (never auto-linking inside)
 * 2) Auto-linking at most the FIRST occurrence per paragraph of each distinct entity
 * 3) Respecting `enabled` flag (`proseEntityLinks` user preference)
 */
export function tokenizeProseParagraph(paragraph, entityIndex = null, { enabled = true } = {}) {
  if (!paragraph || typeof paragraph !== 'string') return [];

  const tokens = [];
  const linkedKeysInParagraph = new Set();
  const canAutoLink = Boolean(enabled && entityIndex?.matcherRegex && entityIndex?.entitiesByKey);

  const pushAutoLinkedText = (chunk) => {
    if (!chunk) return;
    if (!canAutoLink) {
      tokens.push({ type: 'text', text: chunk });
      return;
    }

    const regex = entityIndex.matcherRegex;
    regex.lastIndex = 0;
    let lastPos = 0;
    let m;

    while ((m = regex.exec(chunk)) !== null) {
      const matchStart = m.index;
      const matchedText = m[0];
      const matchEnd = regex.lastIndex;

      if (matchStart > lastPos) {
        tokens.push({ type: 'text', text: chunk.slice(lastPos, matchStart) });
      }

      const entity = entityIndex.entitiesByKey.get(matchedText.toLowerCase());
      const passesCapCheck = !entity?.requireCapitalizedMatch || matchesWordsAsTitle(matchedText);

      if (entity && passesCapCheck && !linkedKeysInParagraph.has(entity.key)) {
        linkedKeysInParagraph.add(entity.key);
        tokens.push({ type: 'entity', text: matchedText, entity });
      } else {
        tokens.push({ type: 'text', text: matchedText });
      }

      lastPos = matchEnd;
      if (matchEnd === matchStart) {
        regex.lastIndex += 1;
      }
    }

    if (lastPos < chunk.length) {
      tokens.push({ type: 'text', text: chunk.slice(lastPos) });
    }
  };

  if (!paragraph.includes('<ref')) {
    pushAutoLinkedText(paragraph);
    return tokens;
  }

  REF_TAG_RE.lastIndex = 0;
  let lastIndex = 0;
  let refMatch;
  while ((refMatch = REF_TAG_RE.exec(paragraph)) !== null) {
    const matchStart = refMatch.index;
    const matchEnd = REF_TAG_RE.lastIndex;
    if (matchStart > lastIndex) {
      pushAutoLinkedText(paragraph.slice(lastIndex, matchStart));
    }
    const charName = refMatch[1];
    const charRole = refMatch[2] || '';
    const innerText = refMatch[3];
    tokens.push({
      type: 'ref',
      text: innerText,
      charName,
      charRole,
      entity: entityIndex?.lookupByName
        ? entityIndex.lookupByName(charName, charRole)
        : {
            type: 'npc',
            name: charName,
            key: charName.toLowerCase(),
            presence: 'elsewhere',
            subtitle: charRole,
            snippet: '',
          },
    });
    lastIndex = matchEnd;
  }

  if (lastIndex < paragraph.length) {
    pushAutoLinkedText(paragraph.slice(lastIndex));
  }

  return tokens;
}

/**
 * Safely splits plain text into highlighted vs unhighlighted segments (no innerHTML).
 */
export function splitHighlightedSegments(text, query) {
  const str = String(text || '');
  const needle = String(query || '').trim();
  if (!str || !needle) {
    return [{ text: str, matched: false }];
  }
  const strLow = str.toLowerCase();
  const needleLow = needle.toLowerCase();
  const out = [];
  let cursor = 0;
  while (cursor < str.length) {
    const hitIdx = strLow.indexOf(needleLow, cursor);
    if (hitIdx === -1) {
      out.push({ text: str.slice(cursor), matched: false });
      break;
    }
    if (hitIdx > cursor) {
      out.push({ text: str.slice(cursor, hitIdx), matched: false });
    }
    out.push({ text: str.slice(hitIdx, hitIdx + needle.length), matched: true });
    cursor = hitIdx + needle.length;
  }
  return out;
}

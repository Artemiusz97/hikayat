/**
 * Clean, grammatically natural location formatting helpers for Quests, Codex,
 * Smartphone, and World Map badges (while leaving Scene & World's tiered display intact).
 */

export const dedupeLocationStutter = (text) => {
  if (!text) return '';
  let res = String(text);
  // 1. 'WordA-WordB WordA ...' -> 'WordA-WordB ...' (e.g. 'Neon-Mirage Neon Shopping Arcade' -> 'Neon-Mirage Shopping Arcade')
  res = res.replace(/\b([A-Za-z]{3,})(-[A-Za-z0-9]+)\s+\1\b/gi, '$1$2');
  // 2. 'WordA-WordB WordB ...' -> 'WordA-WordB ...' (e.g. 'Ouka-Central Central Transit' -> 'Ouka-Central Transit')
  res = res.replace(/\b([A-Za-z0-9]+-([A-Za-z]{3,}))\s+\2\b/gi, '$1');
  // 3. 'WordA WordA ...' -> 'WordA ...'
  res = res.replace(/\b([A-Za-z]{3,})\s+\1\b/gi, '$1');
  return res;
};

export const parseCleanLocationParts = (rawLoc) => {
  if (!rawLoc) {
    return { zone: '', facility: '', subRoom: '', primary: '', secondary: '' };
  }
  const cleanRaw = dedupeLocationStutter(String(rawLoc).trim());
  const parts = cleanRaw
    .split(/\s*(?:➔|->|✖)\s*/)
    .map(p => dedupeLocationStutter(p.trim()))
    .filter(Boolean);

  while (parts.length > 1 && parts[parts.length - 1].toLowerCase() === 'main area') {
    parts.pop();
  }

  if (parts.length === 0) {
    return { zone: '', facility: '', subRoom: '', primary: cleanRaw, secondary: '' };
  }

  if (parts.length === 1) {
    return { zone: parts[0], facility: parts[0], subRoom: '', primary: parts[0], secondary: '' };
  }

  if (parts.length === 2) {
    const [zone, facility] = parts;
    if (facility.toLowerCase() === zone.toLowerCase() || facility.toLowerCase().includes(zone.toLowerCase())) {
      return { zone, facility, subRoom: '', primary: facility, secondary: '' };
    }
    return { zone, facility, subRoom: '', primary: facility, secondary: zone };
  }

  const zone = parts[0];
  const facility = parts[1];
  const subRoom = parts[parts.length - 1];
  if (subRoom.toLowerCase() === facility.toLowerCase()) {
    const sameZone = facility.toLowerCase() === zone.toLowerCase() || facility.toLowerCase().includes(zone.toLowerCase());
    return { zone, facility, subRoom: '', primary: facility, secondary: sameZone ? '' : zone };
  }
  return {
    zone,
    facility,
    subRoom,
    primary: `${subRoom} · ${facility}`,
    secondary: zone && !facility.toLowerCase().includes(zone.toLowerCase()) ? zone : '',
  };
};

export const formatFullLocationPath = (rawLoc) => {
  if (!rawLoc) return '';
  const cleaned = String(rawLoc)
    .replace(/([A-Za-z]{3,})(-[A-Za-z0-9]+)\s+\1\b/gi, '$1$2')
    .replace(/([A-Za-z0-9]+-([A-Za-z]{3,}))\s+\2\b/gi, '$1');
  return cleaned
    .split(/\s*(?:➔|->|✖|\|)\s*/)
    .map((p) => p.trim())
    .filter(Boolean)
    .join(' · ');
};

export const getLeafLocationLabel = (session, fallback = 'Hikayat') => {
  const raw = session?.current_location || '';
  const parts = String(raw)
    .split(/\s*(?:->|→|➔|>|›|»|\|)\s*/)
    .map((part) => part.trim())
    .filter(Boolean);
  return parts[parts.length - 1] || session?.scene_title || fallback;
};

const normalizeRealmNamesSet = (realmNames) => {
  const out = new Set();
  if (!realmNames) return out;
  if (typeof realmNames === 'string') {
    const single = dedupeLocationStutter(realmNames.trim()).toLowerCase();
    if (single) out.add(single);
    return out;
  }
  for (const item of realmNames) {
    const cleaned = dedupeLocationStutter(String(item ?? '').trim()).toLowerCase();
    if (cleaned) out.add(cleaned);
  }
  return out;
};

export const getSceneLocationHeaderParts = (session, fallback = 'Hikayat') => {
  const raw = session?.current_location || '';
  const cleanRaw = dedupeLocationStutter(String(raw).trim());
  let parts = cleanRaw
    .split(/\s*(?:->|→|➔|✖|>|›|»|\|)\s*/)
    .map((part) => dedupeLocationStutter(part.trim()))
    .filter(Boolean);

  while (parts.length > 1 && parts[parts.length - 1].toLowerCase() === 'main area') {
    parts.pop();
  }

  const realmSet = normalizeRealmNamesSet([
    session?.active_realm_name,
    session?.realm_hud?.realm_name,
    session?.current_realm?.name,
  ]);
  while (parts.length >= 4 && realmSet.has(parts[0].toLowerCase())) {
    parts = parts.slice(1);
  }

  if (parts.length === 0) {
    return { primary: session?.scene_title || fallback, secondary: '' };
  }
  if (parts.length === 1) {
    return { primary: parts[0], secondary: '' };
  }
  if (parts.length === 2) {
    return { primary: parts[1], secondary: '' };
  }

  const primary = parts[1];
  const primaryLow = primary.toLowerCase();
  const tail = [];
  for (const seg of parts.slice(2)) {
    const segLow = seg.toLowerCase();
    if (segLow === primaryLow) continue;
    if (tail.length > 0 && tail[tail.length - 1].toLowerCase() === segLow) continue;
    tail.push(seg);
  }
  return { primary, secondary: tail.join(' · ') };
};

export const formatCleanLocation = (
  rawLoc,
  { includeZone = true, style = 'badge', realmNames = null, roomDepth = null } = {}
) => {
  if (!rawLoc) return '';
  const cleanRaw = dedupeLocationStutter(String(rawLoc).trim());
  let parts = cleanRaw
    .split(/\s*(?:➔|->|✖)\s*/)
    .map((p) => dedupeLocationStutter(p.trim()))
    .filter(Boolean);

  while (parts.length > 1 && parts[parts.length - 1].toLowerCase() === 'main area') {
    parts.pop();
  }

  if (parts.length === 0) return '';
  if (parts.length === 1) return parts[0];

  const realmSet = normalizeRealmNamesSet(realmNames);
  while (parts.length >= 4 && realmSet.has(parts[0].toLowerCase())) {
    parts = parts.slice(1);
  }

  const parsedDepth =
    roomDepth !== null && roomDepth !== undefined && typeof roomDepth !== 'boolean'
      ? Number(roomDepth)
      : NaN;
  const effDepth = Number.isInteger(parsedDepth) ? parsedDepth : null;

  if (effDepth !== null && effDepth < 2) {
    const maxLen = 2 + Math.max(effDepth, 1);
    while (parts.length > maxLen) {
      parts = parts.slice(1);
    }
  }

  const isDeepRoom =
    (effDepth !== null && effDepth >= 2 && parts.length >= 3) ||
    (effDepth === null && parts.length >= 4);

  let room = '';
  let contextLabel = '';
  if (isDeepRoom) {
    room = parts[parts.length - 1];
    const immediateParent = parts[parts.length - 2];
    if (immediateParent && room.toLowerCase() !== immediateParent.toLowerCase()) {
      contextLabel = immediateParent;
    } else if (
      parts[0] &&
      room.toLowerCase() !== parts[0].toLowerCase() &&
      !room.toLowerCase().includes(parts[0].toLowerCase())
    ) {
      contextLabel = parts[0];
    }
  } else {
    const zone = parts[0];
    const facility = parts[1];
    if (parts.length === 2) {
      room = facility;
    } else {
      const subRoom = parts[parts.length - 1];
      room = subRoom.toLowerCase() === facility.toLowerCase() ? facility : subRoom;
    }
    contextLabel =
      zone &&
      room.toLowerCase() !== zone.toLowerCase() &&
      !room.toLowerCase().includes(zone.toLowerCase())
        ? zone
        : '';
  }

  if (style === 'short' || !includeZone || !contextLabel) {
    return room;
  }

  if (style === 'prose') {
    const roomWithArticle = /^the\s+/i.test(room) ? room : `the ${room}`;
    return `${roomWithArticle} in ${contextLabel}`;
  }

  // Default 'badge' style: Room · Zone (or Leaf · ImmediateParent for depth >= 2)
  return `${room} · ${contextLabel}`;
};

const PROSE_LOC_SEG = `[A-Z0-9\\u00C0-\\u024F\\u1E00-\\u1EFF\\u4E00-\\u9FFF][A-Za-z0-9\\u00C0-\\u024F\\u1E00-\\u1EFF\\u4E00-\\u9FFF.\\-'’:]*(?:\\s+(?:(?:of|the|&|in|der|die|das|des|dem|den|und|im|am|zur|zum|w|z|ze|we|na|do|od|di|ke|dari)\\s+)?[A-Z0-9\\u00C0-\\u024F\\u1E00-\\u1EFF\\u4E00-\\u9FFF][A-Za-z0-9\\u00C0-\\u024F\\u1E00-\\u1EFF\\u4E00-\\u9FFF.\\-'’:]*){0,7}`;
const PROSE_TIERED_ARROW_RE = new RegExp(
  `(${PROSE_LOC_SEG})\\s*(?:➔|->|✖)\\s*(${PROSE_LOC_SEG})(?:\\s*(?:➔|->|✖)\\s*(${PROSE_LOC_SEG}))?(?:\\s*(?:➔|->|✖)\\s*(${PROSE_LOC_SEG}))?(?:\\s*(?:➔|->|✖)\\s*(${PROSE_LOC_SEG}))?`,
  'g'
);

export const cleanProseLocations = (text, { includeZone = true } = {}) => {
  if (!text) return '';
  const deduped = dedupeLocationStutter(String(text));
  if (!deduped.includes('➔') && !deduped.includes('->') && !deduped.includes('✖')) {
    return deduped;
  }

  return deduped.replace(PROSE_TIERED_ARROW_RE, (match, seg1, seg2, seg3, seg4, seg5) => {
    const segs = [seg1, seg2, seg3, seg4, seg5]
      .map((s) => (s || '').trim())
      .filter(Boolean);
    if (segs.length === 0) return match;

    let trailingPunct = '';
    const lastIdx = segs.length - 1;
    if (segs[lastIdx].endsWith('.') && !/\b[A-Z]\.[A-Z]\.$/.test(segs[lastIdx])) {
      trailingPunct = '.';
      segs[lastIdx] = segs[lastIdx].slice(0, -1).trimEnd();
    }

    const combined = segs.filter(Boolean).join(' ➔ ');
    const formatted = formatCleanLocation(combined, { includeZone, style: 'prose' });
    return `${formatted}${trailingPunct}`;
  });
};

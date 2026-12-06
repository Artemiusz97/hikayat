const SLUG_UNDERSCORE_RE = /^[\p{L}\p{N}]+(?:'[\p{L}\p{N}]+)?(?:[_-][\p{L}\p{N}]+(?:'[\p{L}\p{N}]+)?)+$/u;
const SLUG_KEBAB_LOWER_RE = /^[\p{Ll}\p{N}]+(?:'[\p{Ll}\p{N}]+)?(?:-[\p{Ll}\p{N}]+(?:'[\p{Ll}\p{N}]+)?)+$/u;

// ESLint uses no-control-regex; strip C0 controls via code-point filter instead of \x00-\x1f literals.
const stripControlAndNormalize = (raw) => {
  let out = '';
  const src = String(raw || '');
  for (let i = 0; i < src.length; i += 1) {
    const code = src.charCodeAt(i);
    out += code <= 31 || code === 127 ? ' ' : src[i];
  }
  return out.replace(/\s+/g, ' ').trim().slice(0, 100).trim();
};

const isUnderscoreSlug = (val) =>
  !val.includes(' ') && val.includes('_') && SLUG_UNDERSCORE_RE.test(val);

const isKebabSlug = (val) =>
  !val.includes(' ') &&
  !val.includes('_') &&
  val.includes('-') &&
  SLUG_KEBAB_LOWER_RE.test(val);

export const formatFocalPointLabel = (raw) => {
  const cleaned = stripControlAndNormalize(raw);
  if (!cleaned) return '';
  const hasOuterBrackets = cleaned.startsWith('[') && cleaned.endsWith(']');
  const inner = hasOuterBrackets ? cleaned.slice(1, -1).trim() : cleaned;
  if (!inner) return '';
  if (isUnderscoreSlug(inner) || isKebabSlug(inner)) {
    const allUpper = inner === inner.toUpperCase();
    return inner
      .split(/[_-]+/)
      .filter(Boolean)
      .map((w) => {
        const apIdx = w.indexOf("'");
        const stem = apIdx >= 0 ? w.slice(0, apIdx) : w;
        const tail = apIdx >= 0 ? w.slice(apIdx) : '';
        if (
          !allUpper &&
          stem.length >= 2 &&
          stem.length <= 5 &&
          stem === stem.toUpperCase() &&
          /\p{L}/u.test(stem)
        ) {
          return stem + tail.toLowerCase();
        }
        return w.slice(0, 1).toUpperCase() + w.slice(1).toLowerCase();
      })
      .join(' ');
  }
  return cleaned;
};

/**
 * Resolves a player's normalized micro-spatial anchor record from
 * `session.player_anchors`, preserving explicit empty `focal_point` after
 * stepping out and isolating co-op teammates from each other's anchors.
 */
export const resolvePlayerRoomAnchor = (session, currentUserId = null) => {
  const anchors =
    session?.player_anchors && typeof session.player_anchors === 'object'
      ? session.player_anchors
      : {};
  const keys = Object.keys(anchors);
  const hasUserId =
    currentUserId !== null &&
    currentUserId !== undefined &&
    String(currentUserId).trim() !== '';
  const uidStr = hasUserId ? String(currentUserId).trim() : '';
  const strongKeys = hasUserId ? [`user_${uidStr}`, uidStr] : [];
  const cleanCharName = String(session?.character_name || '').trim();
  const charSlug = cleanCharName
    ? cleanCharName.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '')
    : '';
  const charKey = charSlug ? `char_${charSlug}` : '';
  const isCoop =
    (Array.isArray(session?.turn_order) && session.turn_order.length > 1) ||
    keys.length > 1 ||
    (hasUserId &&
      session?.host_user_id !== null &&
      session?.host_user_id !== undefined &&
      String(session.host_user_id) !== uidStr);

  let rec = null;
  for (const k of strongKeys) {
    if (anchors[k] && typeof anchors[k] === 'object') {
      rec = anchors[k];
      break;
    }
  }
  if (!rec && charKey) {
    if (anchors[charKey] && typeof anchors[charKey] === 'object') {
      rec = anchors[charKey];
    } else {
      const charLow = cleanCharName.toLowerCase();
      for (const [k, v] of Object.entries(anchors)) {
        if (
          v &&
          typeof v === 'object' &&
          String(v.char_name || '').trim().toLowerCase() === charLow &&
          (!hasUserId || !k.startsWith('user_') || strongKeys.includes(k))
        ) {
          rec = v;
          break;
        }
      }
    }
  }
  // Only fall back to the host anchor when no specific player was requested (co-op isolation)
  if (
    !rec &&
    strongKeys.length === 0 &&
    session?.host_user_id !== null &&
    session?.host_user_id !== undefined
  ) {
    rec = anchors[`user_${session.host_user_id}`] || null;
  }
  if (!rec && strongKeys.length === 0 && anchors.player && typeof anchors.player === 'object') {
    rec = anchors.player;
  }
  if (!rec && keys.length === 1) {
    const onlyKey = keys[0];
    const isForeignKey =
      strongKeys.length > 0 &&
      ((onlyKey.startsWith('user_') && !strongKeys.includes(onlyKey)) ||
        (onlyKey.startsWith('char_') && onlyKey !== charKey) ||
        (onlyKey === 'player' && isCoop));
    if (!isForeignKey && anchors[onlyKey] && typeof anchors[onlyKey] === 'object') {
      rec = anchors[onlyKey];
    }
  }
  let focalPoint = '';
  if (rec) {
    focalPoint =
      'focal_point' in rec
        ? String(rec.focal_point || '')
        : String(session?.focal_point || '');
  } else if (!(strongKeys.length > 0 && keys.length > 0)) {
    focalPoint = String(session?.focal_point || '');
  }
  return {
    focalPoint: formatFocalPointLabel(focalPoint),
    anchorSlug: String(rec?.anchor_prop_slug || '').trim(),
    coverActive: Boolean(rec?.cover_active),
    isDialogueFocal: Boolean(rec?.is_dialogue_focal),
  };
};

export const GENERIC_BOARD_SOURCES = new Set([
  'general',
  'freelance_app',
  'seasonal_apex',
  'story_quest',
  'campus_general',
]);

const ACRONYM_STOP_WORDS = new Set(['of', 'the', 'and', 'for', '&']);

export const isSchoolBountyItem = (bounty) =>
  Boolean(bounty?.bounty_scope === 'school' || bounty?.is_school_bounty);

export const isFactionBountyItem = (bounty) => {
  if (!bounty || bounty.bounty_scope === 'generic') return false;
  if (bounty.bounty_scope === 'faction') return true;
  const src = String(bounty.board_source || '').trim().toLowerCase();
  if (src && GENERIC_BOARD_SOURCES.has(src)) return false;
  const qid = String(bounty.quest_id || '').toUpperCase();
  return Boolean(
    bounty.faction_id ||
      bounty.faction_name ||
      bounty.is_spirit_court_commission ||
      (src && !GENERIC_BOARD_SOURCES.has(src)) ||
      qid.startsWith('FBNT-') ||
      qid.startsWith('MAND-')
  );
};

export const formatFactionAcronym = (faction) => {
  const explicit = String(faction?.acronym || '').trim();
  if (explicit && explicit.replace(/[^a-zA-Z0-9]/g, '').length >= 2) {
    return explicit;
  }
  const rawName = String(faction?.name || '').trim();
  if (!rawName) return '';
  const words = rawName
    .replace(/-/g, ' ')
    .split(/\s+/)
    .filter((w) => w && !ACRONYM_STOP_WORDS.has(w.toLowerCase()));
  const initials = words
    .map((w) => w[0])
    .filter((ch) => ch && /[a-zA-Z0-9]/.test(ch))
    .map((ch) => ch.toUpperCase());
  if (initials.length >= 2) {
    return `${initials.join('.')}.`;
  }
  return rawName;
};

export const getFactionBoardPillLabel = (faction, t) => {
  if (!faction) return '';
  const translate = typeof t === 'function' ? t : (_k, d) => d;
  if (String(faction.archetype_key || '').toLowerCase() === 'public_agency') {
    return translate('phone.bounties.tab_public', 'Public');
  }
  if (faction.diplomatic_stance === 'spirit_court' || faction.is_school_club) {
    return faction.name;
  }
  if (faction.archetype_key || faction.is_member) {
    return formatFactionAcronym(faction) || faction.name;
  }
  return faction.name;
};

export const resolveGeneralBoardMeta = ({ factions = [], t } = {}) => {
  const translate = typeof t === 'function' ? t : (_k, d, o) => {
    let out = d || _k;
    if (o && typeof o === 'object') {
      Object.entries(o).forEach(([key, val]) => {
        out = out.replace(new RegExp(`\\{\\{${key}\\}\\}`, 'g'), String(val));
      });
    }
    return out;
  };

  const nonClub = (Array.isArray(factions) ? factions : []).filter(
    (f) => f && !f.is_school_club
  );
  const eligible = nonClub.filter((f) => f.bounty_board_eligible !== false);

  const joinedFaction =
    eligible.find((f) => Boolean(f.is_member)) ||
    nonClub.find((f) => Boolean(f.is_member)) ||
    null;
  const publicAgencyFaction =
    eligible.find((f) => String(f.archetype_key || '').toLowerCase() === 'public_agency') ||
    null;

  const eligibleFactions = [];
  const seen = new Set();
  const pushUnique = (fac) => {
    if (!fac) return;
    const key = fac.faction_id || fac.name;
    if (key && seen.has(key)) return;
    if (key) seen.add(key);
    eligibleFactions.push(fac);
  };
  if (joinedFaction && joinedFaction.bounty_board_eligible !== false) {
    pushUnique(joinedFaction);
  }
  if (publicAgencyFaction) {
    pushUnique(publicAgencyFaction);
  }
  eligible.forEach(pushUnique);

  const isPublicAgencyMember = Boolean(
    joinedFaction && String(joinedFaction.archetype_key || '').toLowerCase() === 'public_agency'
  );
  const isJoinedNonPublic = Boolean(joinedFaction && !isPublicAgencyMember);

  let factionTabLabel;
  let factionTabTitle;
  let defaultFactionTarget = null;

  if (isJoinedNonPublic) {
    factionTabLabel =
      formatFactionAcronym(joinedFaction) || translate('phone.bounties.tab_faction', 'Faction');
    factionTabTitle = joinedFaction.name;
    defaultFactionTarget =
      joinedFaction.bounty_board_eligible !== false
        ? joinedFaction
        : eligibleFactions[0] || null;
  } else if (isPublicAgencyMember || (!joinedFaction && publicAgencyFaction)) {
    factionTabLabel = translate('phone.bounties.tab_public', 'Public');
    factionTabTitle = publicAgencyFaction?.name
      ? translate('phone.bounties.public_board_tooltip', '{{name}} (Public Commissions)', {
          name: publicAgencyFaction.name,
        })
      : translate('phone.bounties.tab_public', 'Public');
    defaultFactionTarget = publicAgencyFaction || joinedFaction || null;
  } else {
    factionTabLabel = translate('phone.bounties.tab_faction', 'Faction');
    factionTabTitle = undefined;
    defaultFactionTarget = eligibleFactions.length === 1 ? eligibleFactions[0] : null;
  }

  return {
    eligibleFactions,
    joinedFaction,
    publicAgencyFaction,
    factionTabLabel,
    factionTabTitle,
    defaultFactionTarget,
  };
};

export const matchesFactionFilter = (bounty, selectedFactionKey, factionsList = []) => {
  if (!bounty || !selectedFactionKey || selectedFactionKey === 'all') return true;
  const bFaction = String(
    bounty.faction_id || bounty.faction_name || bounty.faction || ''
  ).toLowerCase();
  const bSource = String(bounty.board_source || '').toLowerCase();
  const targetF = (Array.isArray(factionsList) ? factionsList : []).find(
    (f) => f && (f.faction_id === selectedFactionKey || f.name === selectedFactionKey)
  );
  const targetId = String(targetF?.faction_id || selectedFactionKey || '').toLowerCase();
  const targetName = String(targetF?.name || '').toLowerCase();
  const targetArch = String(targetF?.archetype_key || '').toLowerCase();
  return Boolean(
    (targetArch && bSource === targetArch) ||
      (targetId && bFaction === targetId) ||
      (targetName && bFaction.includes(targetName)) ||
      (bounty.title && targetName && bounty.title.toLowerCase().includes(targetName)) ||
      (bounty.objective && targetName && bounty.objective.toLowerCase().includes(targetName))
  );
};

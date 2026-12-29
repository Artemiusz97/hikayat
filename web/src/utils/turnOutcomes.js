const parseClues = (raw) => {
  if (!raw) return [];
  if (Array.isArray(raw)) {
    return raw
      .map((c) =>
        String(typeof c === 'string' ? c : c?.text || c?.lead || '')
          .replace(/^[\s•*\-\d.)]+/, '')
          .trim()
      )
      .filter(Boolean);
  }
  return String(raw)
    .split(/\r?\n/)
    .map((line) => line.replace(/^[\s•*\-\d.)]+/, '').trim())
    .filter((line) => line.length > 0);
};

const normalizeClue = (str) => {
  return String(str || '')
    .toLowerCase()
    .replace(/[^a-z0-9]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
};

export const extractTurnOutcomes = (
  entry,
  turnNumber,
  seenClues = new Set(),
  seenCompletedSubs = new Set()
) => {
  if (!entry || typeof entry !== 'object' || entry.type === 'scene') return null;

  const outcome =
    typeof entry.outcome === 'object' && entry.outcome ? entry.outcome : {};
  const rawCheck = entry.check || outcome.check || outcome.skill_check || {};
  const checkTier =
    entry.tier ||
    entry.check_tier ||
    outcome.check_tier ||
    rawCheck.check_tier ||
    rawCheck.tier ||
    null;
  const tierLabel =
    entry.tier_label ||
    outcome.tier_label ||
    rawCheck.tier_label ||
    (checkTier === 'partial_success' ? 'Pyrrhic Success' : checkTier) ||
    null;
  const checkStat = entry.stat || outcome.stat || rawCheck.stat || null;
  const checkChance =
    entry.chance ??
    outcome.chance ??
    rawCheck.chance ??
    rawCheck.success_pct ??
    null;
  const checkRoll = entry.roll ?? outcome.roll ?? rawCheck.roll ?? null;
  const rawBreakdown =
    entry.check_breakdown ||
    outcome.check_breakdown ||
    rawCheck.breakdown ||
    {};
  const softenedByLuck = Boolean(
    entry.softened_by_luck ??
      outcome.softened_by_luck ??
      rawCheck.softened_by_luck ??
      rawBreakdown.softened_by_luck
  );
  const rawPyrrhicPct =
    entry.pyrrhic_pct ??
    outcome.pyrrhic_pct ??
    rawCheck.pyrrhic_pct ??
    rawBreakdown.pyrrhic_pct ??
    null;
  const pyrrhicPct =
    rawPyrrhicPct !== null &&
    rawPyrrhicPct !== undefined &&
    Number.isFinite(Number(rawPyrrhicPct))
      ? Number(rawPyrrhicPct)
      : null;

  const xpGained = Number(entry.xp_gained || outcome.xp_gained || 0);
  const levelsGained = Array.isArray(entry.levels_gained)
    ? entry.levels_gained
    : [];
  const mpSpent = Number(entry.mp_spent || 0);

  const charOutcomes = Array.isArray(entry.character_outcomes)
    ? entry.character_outcomes
    : Array.isArray(outcome.character_outcomes)
      ? outcome.character_outcomes
      : [];

  let hpDelta = 0;
  let mpDelta = mpSpent > 0 ? -mpSpent : 0;
  let goldDelta = Number(
    entry.gold_delta ?? outcome.gold_delta ?? outcome.gold_change ?? 0
  );
  const itemsGained = new Set();
  const itemsLost = new Set();
  const statusEffects = new Set();

  (Array.isArray(entry.items_gained) ? entry.items_gained : []).forEach((it) => {
    const name = typeof it === 'string' ? it : it?.name;
    if (name) itemsGained.add(name);
  });
  (Array.isArray(entry.loot) ? entry.loot : []).forEach((it) => {
    const name = typeof it === 'string' ? it : it?.name;
    if (name) itemsGained.add(name);
  });

  charOutcomes.forEach((co) => {
    if (!co || typeof co !== 'object') return;
    hpDelta += Number(co.hp_change || 0);
    mpDelta += Number(co.mp_change || 0);
    goldDelta += Number(co.gold_change || 0);
    (Array.isArray(co.items_gained) ? co.items_gained : []).forEach((it) => {
      const name = typeof it === 'string' ? it : it?.name;
      if (name) itemsGained.add(name);
    });
    (Array.isArray(co.loot) ? co.loot : []).forEach((it) => {
      const name = typeof it === 'string' ? it : it?.name;
      if (name) itemsGained.add(name);
    });
    (Array.isArray(co.items_lost) ? co.items_lost : []).forEach((it) => {
      const name = typeof it === 'string' ? it : it?.name;
      if (name) itemsLost.add(name);
    });
    (Array.isArray(co.status_effects) ? co.status_effects : []).forEach((st) => {
      const name = String(
        typeof st === 'string' ? st : st?.name || ''
      ).trim();
      if (
        name &&
        !['[]', '{}', '""', "''", 'none', 'null'].includes(name.toLowerCase())
      ) {
        statusEffects.add(name);
      }
    });
  });

  const rawRelUpdates = (
    Array.isArray(entry.relationship_updates)
      ? entry.relationship_updates
      : outcome.relationship_updates || []
  ).filter(
    (r) =>
      r &&
      (typeof r === 'string' ||
        Number(r.delta_score ?? r.delta ?? 0) !== 0 ||
        r.milestone_event)
  );
  const seenRelNames = new Set();
  const relUpdates = [];
  rawRelUpdates.forEach((r) => {
    const rawName =
      typeof r === 'string' ? r : r.npc_name || r.npc || r.name || '';
    const cleanName = String(rawName).trim().toLowerCase();
    if (cleanName) {
      if (!seenRelNames.has(cleanName)) {
        seenRelNames.add(cleanName);
        relUpdates.push(r);
      }
    } else {
      relUpdates.push(r);
    }
  });
  const facUpdates = (
    Array.isArray(entry.faction_updates)
      ? entry.faction_updates
      : outcome.faction_updates || []
  ).filter(
    (f) =>
      f &&
      (typeof f === 'string' || Number(f.delta_score ?? f.delta ?? 0) !== 0)
  );

  const rawQuests = Array.isArray(entry.quest_updates)
    ? entry.quest_updates
    : outcome.quest_updates || [];
  const questUpdates = [];
  rawQuests.forEach((q) => {
    if (!q || typeof q !== 'object') return;

    const allClues = parseClues(q.current_clues);
    const newCluesThisTurn = [];
    allClues.forEach((clue) => {
      const norm = normalizeClue(clue);
      if (norm && !seenClues.has(norm)) {
        seenClues.add(norm);
        newCluesThisTurn.push(clue);
      }
    });

    const rawSubs = Array.isArray(q.completed_sub_quest_ids)
      ? q.completed_sub_quest_ids
      : [];
    const newCompletedSubs = [];
    const qKey = String(q.quest_id || q.title || 'quest')
      .toLowerCase()
      .trim();
    rawSubs.forEach((subId) => {
      const subKey = `${qKey}_sub_${subId}`;
      if (!seenCompletedSubs.has(subKey)) {
        seenCompletedSubs.add(subKey);
        newCompletedSubs.push(subId);
      }
    });

    const hasStatusChange =
      q.status === 'Completed' || q.status === 'Failed';
    const hasCompletedSubs = newCompletedSubs.length > 0;
    const hasNewClues = newCluesThisTurn.length > 0;

    if (hasStatusChange || hasCompletedSubs || hasNewClues) {
      questUpdates.push({
        ...q,
        completed_sub_quest_ids: newCompletedSubs,
        new_clues: newCluesThisTurn,
      });
    }
  });

  const rawCombat =
    entry.combat_log || outcome.combat_log || outcome._combat_log || [];
  const combatLines = Array.isArray(rawCombat)
    ? rawCombat.filter(Boolean).map(String)
    : typeof rawCombat === 'string' && rawCombat.trim()
      ? rawCombat.split('\n').filter(Boolean)
      : [];
  if (entry.enemy_attack_notice) {
    combatLines.push(String(entry.enemy_attack_notice));
  }

  const rawSocialPills =
    entry.social_feedback_pills || outcome.social_feedback_pills || [];
  const socialFeedbackPills = Array.isArray(rawSocialPills)
    ? rawSocialPills.filter(Boolean).map((p) =>
        typeof p === 'string'
          ? { label: p, tone: 'neutral' }
          : {
              key: p.key || '',
              label: p.label || '',
              detail: p.detail || '',
              tone: p.tone || 'neutral',
            }
      )
    : [];
  const intimateUpdate =
    outcome.intimate_update || entry.intimate_update || null;
  const refractoryNotice =
    outcome._refractory_recovered_notice ||
    entry._refractory_recovered_notice ||
    null;

  const explicitTurn = Number(entry.turn_number ?? entry.turn);
  const resolvedTurnNumber =
    Number.isFinite(explicitTurn) && explicitTurn > 0
      ? explicitTurn
      : turnNumber;

  return {
    turnNumber: resolvedTurnNumber,
    label: entry.label || entry.summary || 'Action',
    characterName: entry.character_name || 'Hero',
    location: entry.location || outcome.location || '',
    checkTier,
    tierLabel,
    checkStat,
    checkChance,
    checkRoll,
    softenedByLuck,
    pyrrhicPct,
    xpGained,
    levelsGained,
    hpDelta,
    mpDelta,
    goldDelta,
    itemsGained: Array.from(itemsGained),
    itemsLost: Array.from(itemsLost),
    statusEffects: Array.from(statusEffects),
    relUpdates,
    socialFeedbackPills,
    facUpdates,
    questUpdates,
    combatLines,
    intimateUpdate,
    refractoryNotice,
  };
};

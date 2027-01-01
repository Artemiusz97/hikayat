export const SIDE_RANK = {
  player: 0,
  ally: 1,
  enemy: 2,
};

export function compareQueueEntries(a, b) {
  if (b.effectiveScore !== a.effectiveScore) {
    return b.effectiveScore - a.effectiveScore;
  }
  if (b.effectiveAgi !== a.effectiveAgi) {
    return b.effectiveAgi - a.effectiveAgi;
  }
  if (a.sideRank !== b.sideRank) {
    return a.sideRank - b.sideRank;
  }
  if (a.cid !== b.cid) {
    return a.cid < b.cid ? -1 : 1;
  }
  return a.idx - b.idx;
}

export function getStatusLabel(st) {
  if (typeof st === 'string') return st.trim();
  if (st && typeof st === 'object') return String(st.name || st.label || '').trim();
  return '';
}

export function resolveOvercastTelegraph(entry) {
  if (!entry || typeof entry !== 'object') return null;
  if (entry.boss_overcast_telegraph && typeof entry.boss_overcast_telegraph === 'object') {
    return {
      skill_name: entry.boss_overcast_telegraph.skill_name || 'Arcane Overcast',
      init_priority: Number(entry.boss_overcast_telegraph.init_priority ?? -25),
    };
  }
  if (entry.telegraphed_overcast && typeof entry.telegraphed_overcast === 'object') {
    return {
      skill_name: entry.telegraphed_overcast.skill_name || 'Arcane Overcast',
      init_priority: Number(entry.telegraphed_overcast.init_priority ?? -25),
    };
  }
  const telSk = entry.telegraphed_skill;
  if (telSk && typeof telSk === 'object' && (telSk.is_overcast || telSk.cast_mode === 'overcast')) {
    return {
      skill_name: telSk.skill_name || telSk.name || 'Arcane Overcast',
      init_priority: Number(telSk.init_priority ?? -25),
    };
  }
  return null;
}

export function enrichPredictedInitiative(session, rawMonsters = []) {
  const rawOrder = Array.isArray(session?.predicted_initiative)
    ? session.predicted_initiative
    : [];
  if (rawOrder.length === 0) return [];

  const rosterByName = new Map();
  const registerActor = (actor) => {
    if (!actor || typeof actor !== 'object') return;
    const key = String(actor.name || actor.character_name || '').trim().toLowerCase();
    if (key && !rosterByName.has(key)) {
      rosterByName.set(key, actor);
    }
  };

  registerActor(session?.character);
  (Array.isArray(session?.party_npcs) ? session.party_npcs : []).forEach(registerActor);
  (Array.isArray(rawMonsters) ? rawMonsters : []).forEach(registerActor);

  return rawOrder.map((entry) => {
    if (!entry || typeof entry !== 'object') return entry;
    const match = rosterByName.get(String(entry.name || '').trim().toLowerCase());
    if (!match) return entry;
    return {
      ...entry,
      hp: entry.hp ?? match.hp,
      max_hp: entry.max_hp ?? match.max_hp,
      status_effects: entry.status_effects ?? match.status_effects,
      boss_overcast_telegraph: entry.boss_overcast_telegraph ?? match.boss_overcast_telegraph ?? null,
      telegraphed_overcast: entry.telegraphed_overcast ?? match.telegraphed_overcast ?? null,
      telegraphed_skill: entry.telegraphed_skill ?? match.telegraphed_skill ?? null,
    };
  });
}

export function sortPredictedOrder(predictedOrder = [], previewPriority = 0) {
  if (!Array.isArray(predictedOrder) || predictedOrder.length === 0) {
    return [];
  }
  const numericPreview =
    previewPriority === null || previewPriority === undefined ? 0 : Number(previewPriority || 0);

  const normalized = predictedOrder
    .filter((entry) => entry && typeof entry === 'object')
    .map((entry, idx) => {
      const side = entry.side === 'player' || entry.side === 'ally' ? entry.side : 'enemy';
      const sideRank =
        entry.side_rank !== undefined && entry.side_rank !== null
          ? Number(entry.side_rank)
          : SIDE_RANK[side] ?? 2;
      const cid = String(entry.combatant_id ?? entry.id ?? entry.name ?? `${side}_${idx}`);
      const baseScore = Number(entry.init_score ?? entry.initiative ?? 0);
      const baseActionPrio = Number(entry.action_priority ?? 0);
      const effectiveAgi = Number(entry.effective_agi ?? 0);
      return {
        ...entry,
        idx,
        side,
        sideRank,
        cid,
        baseScore,
        baseActionPrio,
        effectiveAgi,
        effectiveScore: baseScore,
      };
    });

  const baseSorted = [...normalized].sort(compareQueueEntries);
  const baseIndexByCid = new Map();
  baseSorted.forEach((item, index) => {
    baseIndexByCid.set(`${item.cid}#${item.idx}`, index);
  });

  const previewed = normalized.map((item) => {
    const isPlayerShift = item.side === 'player' && numericPreview !== 0;
    const effectiveScore = isPlayerShift
      ? item.baseScore - item.baseActionPrio + numericPreview
      : item.baseScore;
    return {
      ...item,
      effectiveScore,
      isPreviewShifted: isPlayerShift,
    };
  });

  const finalSorted = [...previewed].sort(compareQueueEntries);
  return finalSorted.map((item, newIdx) => {
    const baseIdx = baseIndexByCid.get(`${item.cid}#${item.idx}`) ?? newIdx;
    return {
      ...item,
      rankDelta: baseIdx - newIdx,
    };
  });
}

/**
 * Builds the right-rail encounter roster:
 * - At rest (`previewPriority === null`), returns enemy entries only (no permanent player row).
 * - While hovering/focusing an action (`previewPriority !== null`), inserts a transient
 *   player preview marker at the computed turn-order position.
 */
export function buildEncounterRailEntries(enemies = [], predictedOrder = [], previewPriority = null) {
  const monsterList = Array.isArray(enemies) ? enemies.filter((m) => m && m.name) : [];
  const hasPreview = previewPriority !== null && previewPriority !== undefined && Number.isFinite(Number(previewPriority));
  const numericPreview = hasPreview ? Number(previewPriority) : 0;

  const orderById = new Map();
  const orderByName = new Map();
  let playerEntry = null;

  (Array.isArray(predictedOrder) ? predictedOrder : []).forEach((entry, idx) => {
    if (!entry || typeof entry !== 'object') return;
    if (entry.side === 'player') {
      playerEntry = { ...entry, idx };
      return;
    }
    if (entry.side === 'ally') return;
    const idKey = entry.combatant_id ?? entry.id;
    const nameKey = String(entry.name || '').trim().toLowerCase();
    if (idKey !== undefined && idKey !== null && idKey !== '') {
      orderById.set(String(idKey), entry);
    }
    if (nameKey && !orderByName.has(nameKey)) {
      orderByName.set(nameKey, entry);
    }
  });

  const items = monsterList.map((monster, idx) => {
    const mId = monster.id !== undefined && monster.id !== null ? String(monster.id) : '';
    const mNameKey = String(monster.name || '').trim().toLowerCase();
    const matchedOrder = (mId && orderById.get(mId)) || orderByName.get(mNameKey) || null;
    const maxHp = Math.max(1, Number(monster.max_hp || monster.hp || 100));
    const curHp = Math.max(0, Number(monster.hp !== undefined ? monster.hp : maxHp));
    const isDefeated = curHp <= 0;
    const baseScore = matchedOrder
      ? Number(matchedOrder.init_score ?? matchedOrder.initiative ?? 0)
      : Number(monster.init_score ?? monster.initiative ?? 0);
    const effectiveAgi = matchedOrder
      ? Number(matchedOrder.effective_agi ?? 0)
      : Number(monster.stats?.agi ?? monster.stats?.AGI ?? 0);

    return {
      kind: 'enemy',
      key: `${mId || mNameKey || 'enemy'}-${idx}`,
      cid: mId || mNameKey || `enemy_${idx}`,
      idx,
      side: 'enemy',
      sideRank: isDefeated ? 9 : SIDE_RANK.enemy,
      hasInit: Boolean(matchedOrder) || monster.init_score !== undefined || monster.initiative !== undefined,
      effectiveScore: baseScore,
      effectiveAgi,
      isDefeated,
      monster,
      curHp,
      maxHp,
    };
  });

  if (hasPreview) {
    const baseScore = playerEntry
      ? Number(playerEntry.init_score ?? playerEntry.initiative ?? 0)
      : 0;
    const baseActionPrio = playerEntry ? Number(playerEntry.action_priority ?? 0) : 0;
    const effectiveAgi = playerEntry ? Number(playerEntry.effective_agi ?? 0) : 0;
    items.push({
      kind: 'player_preview',
      key: 'player-turn-preview',
      cid: String(playerEntry?.combatant_id ?? playerEntry?.id ?? 'player'),
      idx: items.length,
      side: 'player',
      sideRank: SIDE_RANK.player,
      hasInit: Boolean(playerEntry),
      effectiveScore: playerEntry ? baseScore - baseActionPrio + numericPreview : numericPreview,
      effectiveAgi,
      delta: numericPreview,
    });
  }

  items.sort((a, b) => {
    const aDead = a.kind === 'enemy' && a.isDefeated ? 1 : 0;
    const bDead = b.kind === 'enemy' && b.isDefeated ? 1 : 0;
    if (aDead !== bDead) return aDead - bDead;
    return compareQueueEntries(a, b);
  });

  let activeRank = 0;
  return items.map((item) => {
    if (item.kind === 'enemy' && item.isDefeated) {
      return { ...item, rank: null };
    }
    activeRank += 1;
    return { ...item, rank: activeRank };
  });
}

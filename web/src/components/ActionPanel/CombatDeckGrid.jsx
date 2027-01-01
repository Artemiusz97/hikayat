import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Hand, Lock, Shield, Skull, Users } from 'lucide-react';
import { apiCall } from '../../api/client';
import { playSfx, unlockAudio } from '../../utils/audioEngine';
import {
  getAllowedUseActions,
  isCombatQuickBeltConsumable,
  isHostileConsumable,
  sortCombatQuickBeltItems,
  stripEnvelopeTags,
} from '../../utils/consumables';
import { groupInventoryItems, isAnomalousNpc, normalizeActorName } from '../../utils/sceneTargets';
import { resolveChoiceSocialCategory } from './actionLens';
import ActionChoiceCard from './ActionChoiceCard';
import EnemyTacticalCard from './EnemyTacticalCard';
import {
  STAT_EMOJI,
  cleanChoiceDisplayLabel,
  extractChoiceMetadataChips,
  getChoiceInteractionIcon,
  getChoiceQuestBadge,
  getChoiceQuestIcon,
  getChoiceStatBadgeMeta,
  getDiscoveredEnemyWeaknesses,
  getDiscoveredResonanceMeta,
  getDiscoveredTargetMatchups,
  getSocialCategoryMeta,
  isAutoNonLethalScenario,
} from './choiceHelpers';
import { resolveElementLabel } from '../../utils/equipmentLabels';
import {
  CANONICAL_MAGIC_ELEMENTS,
  buildMediumLoopBadges,
  computeCastModeMp,
  computeCastModePriority,
  getAllyTargetOptions,
  isCastModeEligible,
  isCastModeLockedStandard,
  resolveArtLabel,
  resolveRuneDescription,
  resolveRuneLabel,
  resolveSpellSystemMode,
  supportsAllyTargetPicker,
} from '../../utils/magicLabels';

const RANGE_BAND_LABELS = {
  melee: { key: 'combat.range_melee', fallback: 'Melee' },
  reach: { key: 'combat.range_reach', fallback: 'Reach' },
  ranged: { key: 'combat.range_ranged', fallback: 'Ranged' },
};

function buildUseStoryText(item, target) {
  const itemName = item?.name || 'item';
  if (!target || target.type === 'self') {
    return `Use ${itemName} on myself.`;
  }
  if (target.type === 'monster') {
    return `Use ${itemName} against ${target.label || target.name}.`;
  }
  return `Use ${itemName} on ${target.label || target.name}.`;
}

function getItemCleanEffect(item) {
  if (!item || typeof item !== 'object') return '';
  if (item.clean_effect !== undefined && item.clean_effect !== null) {
    return String(item.clean_effect).trim();
  }
  return stripEnvelopeTags(item.effect || '');
}

function isGuaranteedCombatAction(item) {
  if (!item || typeof item !== 'object') return false;
  if (item.auto_hit === true) return true;
  const ctype = String(item.choice_type || '').toUpperCase();
  const req = item.requirement;
  const hit = item.hit_chance ?? item.success_pct ?? item.chance;
  if (ctype === 'DEFENSIVE_GUARD' && (req === 0 || req === undefined || req === null)) return true;
  return req === 0 && hit === 100;
}

const FLEE_SCENE_LABEL_RE = /^(?:🏃\s*)?(?:disengage\s*&\s*flee|flee\s+battle)$/i;
const SPELL_NOISE_PAREN_TOKEN_RE = /^(?:\d+\s*mp|ready|aoe|st|chain|\d+\/\d+\s*pips?|[●○]+\s*\d+\/\d+\s*pips?)$/i;

function isRedundantSceneFleeChoice(choice) {
  if (!choice || typeof choice !== 'object') return false;
  const ctype = String(choice.choice_type || '').toUpperCase();
  const actionCat = String(choice.action_category || '').toLowerCase();
  const subIntent = String(choice.sub_intent || '').toLowerCase();
  if (ctype === 'EVADE_TACTICAL_FLEE' || actionCat === 'flee' || subIntent === 'combat_flee') {
    return true;
  }
  const rawLabel = String(choice.label || choice.text || '').trim();
  return FLEE_SCENE_LABEL_RE.test(rawLabel);
}

function cleanSpellDisplayTitle(rawTitle, isUltimate) {
  let title = String(rawTitle || '').trim();
  const extractedTags = [];
  if (isUltimate) {
    title = title.replace(/^([^A-Za-z0-9]*)ultimate\s*:\s*/i, '$1');
  }
  title = title.replace(/\s*\(([^)]*)\)\s*$/g, (match, inner) => {
    if (!/\b(?:mp|pips?)\b/i.test(inner)) return match;
    const parts = inner
      .split(/\s*[•·,|]\s*/)
      .map((p) => p.trim())
      .filter(Boolean);
    for (const part of parts) {
      if (SPELL_NOISE_PAREN_TOKEN_RE.test(part)) continue;
      if (/\b\d+\s*mp\b/i.test(part) || /\b\d+\/\d+\s*pips?\b/i.test(part)) continue;
      extractedTags.push(part);
    }
    return '';
  });
  return { title: title.trim() || String(rawTitle || '').trim(), extractedTags };
}

function cleanSpellSubtitle(rawSub) {
  return String(rawSub || '')
    .trim()
    .replace(/^(?:SIGNATURE ULTIMATE(?:\s*\([^)]*\))?\s*:\s*|0\s*MP\s+Awakened Basic Strike\s*[:;]\s*)/i, '')
    .trim();
}

function cleanDeckTags(
  rawTags,
  { isAttackTab, isTacticsTab, isSpellTab, isRetreatCard, isUltimate, autoHit, hoistedStanceTagSet }
) {
  const seen = new Set();
  const out = [];
  for (const rawTag of rawTags) {
    const normalized = String(rawTag || '')
      .trim()
      .replace(/([+-]\d+)\s+Priority\b/i, '$1 INIT');
    const key = normalized.toLowerCase();
    if (!key || seen.has(key)) continue;
    if (isAttackTab && hoistedStanceTagSet.has(key)) continue;
    if (isTacticsTab) {
      if (autoHit && key === 'auto') continue;
      if (isRetreatCard && key === 'flee') continue;
    }
    if (isSpellTab) {
      if (key === 'attack') continue;
      if (isUltimate && key === 'ultimate') continue;
      if (autoHit && key === 'auto') continue;
      if (/^\d+\s*mp$/i.test(key)) continue;
    }
    seen.add(key);
    out.push(normalized);
  }
  return out;
}

export default function CombatDeckGrid({
  session,
  character = null,
  currentUserId = null,
  livingEnemies = null,
  activeTargetObj,
  selectedTargetName,
  onSelectTarget = null,
  onCycleTarget,
  combatTab,
  setCombatTab,
  equippedWeaponSummary = null,
  choices,
  deckAttacks,
  deckSpells,
  deckTactics,
  inventoryItems = null,
  pinnedQuickBeltKeys = [],
  deckTriggerRef = null,
  fleeChoice,
  showPercentages,
  showEnemyHp,
  showEnemyIntent,
  processing: _processing,
  isBusy,
  isRetryBusy: _isRetryBusy,
  isChoicePending,
  isStealthActive = false,
  onAction,
  onRetry: _onRetry,
  onSessionUpdate = null,
  onPreviewPriority = null,
  clearPreviewValue = 0,
  showInlineTargetPills = true,
  showInlineEnemyCard = true,
  stanceTags = null,
}) {
  const { t } = useTranslation();
  const combatTabRefs = useRef({});
  const [togglingNonLethal, setTogglingNonLethal] = useState(false);
  const [nonLethalError, setNonLethalError] = useState(null);
  const [selectedItemTargetKey, setSelectedItemTargetKey] = useState('self:self');
  const [spellPinFilter, setSpellPinFilter] = useState('all'); // 'all' | 'pinned'
  const [castModesBySpell, setCastModesBySpell] = useState({});
  const [allyTargetsBySpell, setAllyTargetsBySpell] = useState({});
  const [imbueElementsBySpell, setImbueElementsBySpell] = useState({});

  const spellMode = resolveSpellSystemMode(session);
  const isAnomDeck = Boolean(
    spellMode === 'anomalous' ||
      session?.max_ult_pips ||
      String(session?.scenario || '').toLowerCase().includes('anomalous')
  );
  const hideMagicTab = spellMode === 'none';

  useEffect(() => {
    if (hideMagicTab && combatTab === 'spells' && setCombatTab) {
      setCombatTab('attacks');
    }
  }, [hideMagicTab, combatTab, setCombatTab]);

  const effectiveCombatTab = hideMagicTab && combatTab === 'spells' ? 'attacks' : combatTab;

  const pinnedSpellSet = useMemo(() => {
    const out = new Set();
    const pushList = (arr) => {
      if (!Array.isArray(arr)) return;
      for (const sid of arr) {
        const clean = String(sid || '').trim().toLowerCase();
        if (clean) out.add(clean);
      }
    };
    pushList(character?.pinned_spells);
    pushList(character?.skill_progress?.pinned_spells);
    pushList(session?.pinned_spells);
    pushList(session?.character?.pinned_spells);
    pushList(session?.character?.skill_progress?.pinned_spells);
    return out;
  }, [character, session]);

  const allyTargetOptions = useMemo(
    () => getAllyTargetOptions(session, character || session?.character, currentUserId, t),
    [session, character, currentUserId, t]
  );

  const mediumLoopBadges = useMemo(() => {
    if (!isAnomDeck) return [];
    const mlState =
      character?.medium_loop_state ||
      session?.medium_loop_state ||
      session?.character?.medium_loop_state ||
      null;
    return buildMediumLoopBadges(mlState, session?.construct_status, t);
  }, [isAnomDeck, character?.medium_loop_state, session?.medium_loop_state, session?.character?.medium_loop_state, session?.construct_status, t]);
  const rawPips =
    session?.ult_pips ??
    (typeof session?.player_resonance_pips === 'object'
      ? Object.values(session?.player_resonance_pips || {})[0]
      : session?.player_resonance_pips);
  const ultPips = Math.max(0, Math.min(3, Number(rawPips) || 0));
  const pipDots = `${'●'.repeat(ultPips)}${'○'.repeat(3 - ultPips)}`;

  const enemiesList = useMemo(() => {
    if (Array.isArray(livingEnemies) && livingEnemies.length > 0) {
      return livingEnemies.filter((e) => e && e.name && (e.hp ?? 1) > 0);
    }
    const fromSess = (session?.nearby_enemies || session?.monsters || []).filter(
      (e) => e && e.name && (e.hp ?? 1) > 0
    );
    if (fromSess.length > 0) return fromSess;
    return activeTargetObj ? [activeTargetObj] : [];
  }, [livingEnemies, session?.nearby_enemies, session?.monsters, activeTargetObj]);

  const usableItems = useMemo(() => {
    const src = Array.isArray(inventoryItems)
      ? inventoryItems
      : Array.isArray(session?.inventory)
        ? session.inventory
        : [];
    const combatItems = groupInventoryItems(src.filter((it) => isCombatQuickBeltConsumable(it)));
    return sortCombatQuickBeltItems(combatItems, pinnedQuickBeltKeys);
  }, [inventoryItems, session?.inventory, pinnedQuickBeltKeys]);

  const itemTargets = useMemo(() => {
    const selfTarget = {
      key: 'self:self',
      type: 'self',
      name: 'self',
      label: character?.name || t('inventory.target_yourself', 'Yourself'),
      userId: currentUserId ?? session?.character?.user_id ?? null,
    };

    const list = [selfTarget];
    const seen = new Set();

    (Array.isArray(session?.party_npcs) ? session.party_npcs : []).forEach((entry) => {
      if (isAnomalousNpc(entry)) return;
      const npcName = normalizeActorName(entry);
      const low = npcName.toLowerCase();
      if (!npcName || seen.has(`companion:${low}`)) return;
      seen.add(`companion:${low}`);
      list.push({ key: `companion:${low}`, type: 'companion', name: npcName, label: npcName, userId: null });
    });

    enemiesList.forEach((enemy, idx) => {
      const eName = String(enemy.name || `Enemy ${idx + 1}`).trim();
      const low = eName.toLowerCase();
      if (!eName || seen.has(`monster:${low}`)) return;
      seen.add(`monster:${low}`);
      list.push({ key: `monster:${low}`, type: 'monster', name: eName, label: eName, userId: null });
    });

    return list;
  }, [character?.name, currentUserId, session?.character?.user_id, session?.party_npcs, enemiesList, t]);

  useEffect(() => {
    if (!itemTargets.some((tgt) => tgt.key === selectedItemTargetKey)) {
      setSelectedItemTargetKey('self:self');
    }
  }, [itemTargets, selectedItemTargetKey]);

  const emitPreview = useCallback(
    (prio) => {
      onPreviewPriority?.(Number.isFinite(Number(prio)) ? Number(prio) : 0);
    },
    [onPreviewPriority]
  );

  const emitClearPreview = useCallback(() => {
    onPreviewPriority?.(clearPreviewValue);
  }, [onPreviewPriority, clearPreviewValue]);

  useEffect(() => {
    return () => {
      emitClearPreview();
    };
  }, [emitClearPreview]);

  const selectedItemTarget = useMemo(
    () => itemTargets.find((tgt) => tgt.key === selectedItemTargetKey) || itemTargets[0],
    [itemTargets, selectedItemTargetKey]
  );

  const sceneChoiceEntries = useMemo(
    () =>
      (choices || [])
        .map((choice, originalIdx) => ({ choice, originalIdx }))
        .filter(({ choice }) => !isRedundantSceneFleeChoice(choice)),
    [choices]
  );

  const hasQuestSceneChoice = useMemo(
    () => sceneChoiceEntries.some(({ choice }) => Boolean(getChoiceQuestIcon(choice))),
    [sceneChoiceEntries]
  );

  const weaponSummary = equippedWeaponSummary || session?.combat_deck?.equipped_weapon_summary || null;
  const effectiveStanceTags = useMemo(() => {
    if (Array.isArray(stanceTags) && stanceTags.length > 0) return stanceTags;
    const deckStance =
      session?.combat_decks_by_target?.[selectedTargetName]?.stance_tags ||
      session?.combat_deck?.stance_tags ||
      [];
    return Array.isArray(deckStance) ? deckStance : [];
  }, [stanceTags, session?.combat_decks_by_target, session?.combat_deck?.stance_tags, selectedTargetName]);
  const hoistedStanceTagSet = useMemo(
    () => new Set(effectiveStanceTags.map((tg) => String(tg || '').trim().toLowerCase()).filter(Boolean)),
    [effectiveStanceTags]
  );
  const hideNonLethalToggle = isAutoNonLethalScenario(session);
  const isNonLethal = Boolean(session?.non_lethal_mode);
  const isFleeLocked = Boolean(
    session?.lockdown_until_cleared ||
      session?.active_realm?.lockdown_until_cleared ||
      session?.realm_hud?.lockdown_until_cleared ||
      fleeChoice?.lockdown_blocked ||
      fleeChoice?.disabled
  );

  const triggerChoiceCard = useCallback(
    (choice, idx) => {
      if (isBusy || !choice) return false;
      emitClearPreview();
      unlockAudio();
      playSfx('choiceClick');
      onAction({
        choice_index: idx,
        direct_choice: choice,
        combat_target: selectedTargetName,
      });
      return true;
    },
    [isBusy, emitClearPreview, onAction, selectedTargetName]
  );

  const triggerQuickBeltItem = useCallback(
    (item) => {
      if (isBusy || !item) return false;
      emitClearPreview();
      unlockAudio();
      playSfx('choiceClick');
      const tgt = selectedItemTarget || itemTargets[0];
      const { mode } = getAllowedUseActions({
        item,
        targetType: tgt.type,
        inCombat: true,
      });
      const stealthNow = Boolean(
        isStealthActive || session?.is_stealth || session?.stealth_state?.active
      );
      onAction({
        choice_index: null,
        action_type: 'quick_belt_item',
        action_priority: 100,
        intent: 'use_item',
        item_id: item.id,
        target: tgt.name,
        target_type: tgt.type,
        target_name: tgt.name,
        target_npc:
          tgt.type === 'npc' || tgt.type === 'companion' ? tgt.name : null,
        target_user_id: tgt.userId ?? null,
        use_mode: mode,
        combat_target: tgt.type === 'monster' ? tgt.name : null,
        is_stealth: stealthNow,
        stance: stealthNow ? 'stealth' : null,
        custom_action_text: buildUseStoryText(item, tgt),
      });
      return true;
    },
    [
      isBusy,
      emitClearPreview,
      selectedItemTarget,
      itemTargets,
      isStealthActive,
      session?.is_stealth,
      session?.stealth_state?.active,
      onAction,
    ]
  );

  const resolveDeckItemOptions = useCallback(
    (item, idx, isSpellTab) => {
      const cardTitle = String(item.label || item.name || item.text || '').trim();
      const spellKey = String(item.spell_id || item.id || cardTitle || idx).trim().toLowerCase();
      const isCastEligible = isSpellTab && isCastModeEligible(item);
      const isLockedStd = isSpellTab && isCastModeLockedStandard(item);
      const selectedCastMode =
        !isCastEligible || isLockedStd ? 'standard' : castModesBySpell[spellKey] || 'standard';
      const baseMpCost = item.mp_cost || 0;
      const mpCost = isCastEligible ? computeCastModeMp(baseMpCost, selectedCastMode) : baseMpCost;
      const baseInit = item.init_priority ?? item.action_priority ?? 0;
      const effectivePriority = isCastEligible
        ? computeCastModePriority(baseInit, selectedCastMode)
        : baseInit;
      const canAfford =
        item.can_afford !== false &&
        (!isCastEligible ||
          character?.mp === undefined ||
          Number(character.mp) >= mpCost);
      const showAllyPicker = isSpellTab && supportsAllyTargetPicker(item);
      const selectedAllyTarget = showAllyPicker
        ? (allyTargetsBySpell[spellKey] ?? allyTargetOptions[0]?.value ?? 'self')
        : null;
      const showImbuePicker = isSpellTab && spellKey === 'elemental_imbue_t3_st';
      const selectedImbueElement = showImbuePicker
        ? (imbueElementsBySpell[spellKey] || item.element || 'fire')
        : null;

      return {
        cardTitle,
        spellKey,
        isCastEligible,
        isLockedStd,
        selectedCastMode,
        mpCost,
        baseInit,
        effectivePriority,
        canAfford,
        showAllyPicker,
        selectedAllyTarget,
        showImbuePicker,
        selectedImbueElement,
      };
    },
    [
      castModesBySpell,
      character?.mp,
      allyTargetsBySpell,
      allyTargetOptions,
      imbueElementsBySpell,
    ]
  );

  const triggerDeckAction = useCallback(
    (item, opts, isSpellTab) => {
      if (isBusy || !item || !opts.canAfford || item.disabled) return false;
      emitClearPreview();
      unlockAudio();
      playSfx('choiceClick');
      if (isSpellTab) {
        const nextChoice = {
          ...item,
          ...(opts.isCastEligible ? { cast_mode: opts.selectedCastMode } : {}),
          ...(opts.selectedAllyTarget ? { ally_target: opts.selectedAllyTarget } : {}),
          ...(opts.selectedImbueElement ? { imbue_element: opts.selectedImbueElement } : {}),
        };
        onAction({
          direct_choice: nextChoice,
          ...(opts.isCastEligible ? { cast_mode: opts.selectedCastMode } : {}),
          ...(opts.selectedAllyTarget ? { ally_target: opts.selectedAllyTarget } : {}),
          ...(opts.selectedImbueElement ? { imbue_element: opts.selectedImbueElement } : {}),
          combat_target: selectedTargetName,
        });
      } else {
        onAction({ direct_choice: item?._originalChoice || item, combat_target: selectedTargetName });
      }
      return true;
    },
    [isBusy, emitClearPreview, onAction, selectedTargetName]
  );

  const handleToggleNonLethal = async () => {
    if (togglingNonLethal || isBusy || !session?.id) return;
    const uid =
      currentUserId ??
      session?.character?.user_id ??
      session?.host_user_id ??
      session?.user_id;
    if (uid === null || uid === undefined) return;
    setTogglingNonLethal(true);
    setNonLethalError(null);
    try {
      const res = await apiCall('/api/adventure/toggle_non_lethal', {
        method: 'POST',
        body: JSON.stringify({
          session_id: session.id,
          user_id: uid,
          active: !isNonLethal,
        }),
      });
      if (onSessionUpdate) {
        onSessionUpdate((prev) =>
          res?.session
            ? res.session
            : prev
              ? { ...prev, non_lethal_mode: res?.non_lethal_mode ?? !isNonLethal }
              : prev
        );
      }
    } catch (err) {
      console.error('Failed to toggle non-lethal mode:', err);
      setNonLethalError(
        err?.message ||
          t('combat.non_lethal_toggle_error', 'Could not update combat lethality mode.')
      );
    } finally {
      setTogglingNonLethal(false);
    }
  };

  const handleTabChange = (nextId) => {
    emitClearPreview();
    setCombatTab(nextId);
  };

  const rawSpellsList = useMemo(
    () => (Array.isArray(deckSpells) ? deckSpells : []),
    [deckSpells]
  );
  const showAllPinnedFilter = effectiveCombatTab === 'spells' && rawSpellsList.length > 8;
  const filteredSpells = useMemo(() => {
    if (!showAllPinnedFilter || spellPinFilter !== 'pinned') return rawSpellsList;
    return rawSpellsList.filter((sp) => {
      const spKey = String(sp?.spell_id || sp?.id || '').trim().toLowerCase();
      return Boolean(sp?.is_pinned) || (spKey && pinnedSpellSet.has(spKey));
    });
  }, [rawSpellsList, showAllPinnedFilter, spellPinFilter, pinnedSpellSet]);

  const effectiveTacticsItems = useMemo(() => {
    const base = Array.isArray(deckTactics) ? deckTactics : [];
    if (!fleeChoice) return base;
    const retreatCard = {
      ...fleeChoice,
      _originalChoice: fleeChoice,
      _isTacticalRetreat: true,
      label: t('combat.tactical_retreat', 'Tactical Retreat'),
      description: isFleeLocked
        ? t(
            'combat.flee_lockdown_tooltip',
            'Escape is blocked while this area is locked down. Clear all hostiles to lift the lockdown.'
          )
        : t('combat.tactical_retreat_hint', 'Disengage from combat'),
      label_detail: isFleeLocked
        ? t(
            'combat.flee_lockdown_tooltip',
            'Escape is blocked while this area is locked down. Clear all hostiles to lift the lockdown.'
          )
        : t('combat.tactical_retreat_hint', 'Disengage from combat'),
      stat: fleeChoice.stat || 'AGI',
      action_priority: fleeChoice.action_priority ?? 20,
      tactical_tags: Array.isArray(fleeChoice.tactical_tags) && fleeChoice.tactical_tags.length > 0
        ? fleeChoice.tactical_tags
        : [`+${fleeChoice.action_priority ?? 20} INIT`],
      disabled: isFleeLocked,
    };
    return [...base, retreatCard];
  }, [deckTactics, fleeChoice, isFleeLocked, t]);

  const deckItems = useMemo(
    () =>
      effectiveCombatTab === 'attacks'
        ? deckAttacks
        : effectiveCombatTab === 'spells'
          ? filteredSpells
          : effectiveTacticsItems,
    [effectiveCombatTab, deckAttacks, filteredSpells, effectiveTacticsItems]
  );

  useEffect(() => {
    if (!deckTriggerRef) return undefined;
    deckTriggerRef.current = (visibleIdx) => {
      if (typeof visibleIdx !== 'number' || visibleIdx < 0 || visibleIdx >= 9 || isBusy) {
        return false;
      }
      if (effectiveCombatTab === 'choices') {
        const entry = sceneChoiceEntries[visibleIdx];
        if (!entry) return false;
        return triggerChoiceCard(entry.choice, entry.originalIdx);
      }
      if (effectiveCombatTab === 'items') {
        return triggerQuickBeltItem(usableItems[visibleIdx]);
      }
      const item = (deckItems || [])[visibleIdx];
      if (!item) return false;
      const isSpellTab = effectiveCombatTab === 'spells';
      const opts = resolveDeckItemOptions(item, visibleIdx, isSpellTab);
      return triggerDeckAction(item, opts, isSpellTab);
    };
    return () => {
      if (deckTriggerRef) deckTriggerRef.current = null;
    };
  }, [
    deckTriggerRef,
    isBusy,
    effectiveCombatTab,
    sceneChoiceEntries,
    usableItems,
    deckItems,
    triggerChoiceCard,
    triggerQuickBeltItem,
    resolveDeckItemOptions,
    triggerDeckAction,
  ]);

  const tabs = [
    { id: 'attacks', label: `⚔️ ${t('combat.attack', 'Attack')}` },
    ...(!hideMagicTab
      ? [
          {
            id: 'spells',
            label: isAnomDeck
              ? `🧬 ${t('awakened.abilities_tab', 'Abilities')}${rawSpellsList.length ? ` (${rawSpellsList.length})` : ''}`
              : `🔮 ${t('combat.magic', 'Magic')}${rawSpellsList.length ? ` (${rawSpellsList.length})` : ''}`,
          },
        ]
      : []),
    { id: 'tactics', label: `🧠 ${t('combat.tactics', 'Tactics')}` },
    {
      id: 'items',
      label: `🎒 ${t('combat.items_tab', 'Items')}${usableItems.length ? ` (${usableItems.length})` : ''}`,
    },
    {
      id: 'choices',
      label: `📜 ${t('combat.scene_tab', 'Scene')}`,
      hasDot: hasQuestSceneChoice,
    },
  ];

  const handleEnemyPillClick = (enemyName) => {
    if (onSelectTarget) {
      onSelectTarget(enemyName);
    } else if (onCycleTarget) {
      onCycleTarget();
    }
  };

  const rangeMeta = weaponSummary?.range_band
    ? RANGE_BAND_LABELS[String(weaponSummary.range_band).toLowerCase()] || null
    : null;
  const inspectedEnemy = activeTargetObj || enemiesList[0] || null;

  return (
    <div className="space-y-1.5">
      {/* Optional Inline Multi-Enemy Target Pills (hidden on desktop when right-rail owns targeting) */}
      {showInlineTargetPills && (
        <div className="flex flex-wrap items-center justify-between gap-1.5 pb-1.5 border-b border-red-900/40">
          <div className="flex flex-wrap items-center gap-1.5 min-w-0">
            {enemiesList.map((enemy, idx) => {
              const eName = String(enemy.name || `Enemy ${idx + 1}`).trim();
              const isSelected = Boolean(
                activeTargetObj
                  ? activeTargetObj.name === eName ||
                      (enemy.id && activeTargetObj.id && String(enemy.id) === String(activeTargetObj.id))
                  : idx === 0
              );
              const discWeak = getDiscoveredEnemyWeaknesses(enemy);
              const maxHp = enemy.max_hp ?? 100;
              const curHp = enemy.hp ?? maxHp;
              const telegraphLabel =
                showEnemyIntent && enemy.telegraphed_skill && typeof enemy.telegraphed_skill === 'object'
                  ? enemy.telegraphed_skill.skill_name ||
                    enemy.telegraphed_skill.telegraphed_label ||
                    enemy.telegraphed_skill.name
                  : '';

              return (
                <button
                  key={`${enemy.id || eName}-${idx}`}
                  type="button"
                  aria-pressed={isSelected}
                  data-enemy-target-pill={eName}
                  onClick={() => handleEnemyPillClick(eName)}
                  title={t('actions.cycle_target', 'Click to select target enemy')}
                  className={`px-2.5 py-0.5 rounded-full border text-[11px] font-mono font-bold flex flex-wrap items-center gap-1 transition-colors ${
                    isSelected
                      ? 'bg-red-950/75 hover:bg-red-900/75 border-amber-400 text-amber-100 ring-1 ring-amber-400/60'
                      : 'border-red-900/55 text-gray-200 hover:border-amber-500/50'
                  }`}
                >
                  <span className="leading-snug">
                    {isSelected ? '🎯 ' : ''}
                    {eName}
                    {(showEnemyIntent || showPercentages) ? ` Lv.${enemy.level || 1}` : ''}
                    {showEnemyHp ? ` (${curHp}/${maxHp})` : ''}
                  </span>
                  {enemy.threat_gap_tier && (
                    <span
                      data-testid="deck-threat-gap-badge"
                      className={`text-[11px] px-1.5 py-0.5 rounded border font-bold uppercase tracking-wider leading-none ${
                        enemy.threat_gap_tier === 'overwhelming'
                          ? 'bg-rose-950/75 border-rose-500/75 text-rose-200'
                          : 'bg-amber-950/75 border-amber-500/70 text-amber-200'
                      }`}
                    >
                      {enemy.threat_gap_tier === 'overwhelming'
                        ? t('combat.threat_gap_overwhelming', 'Overwhelming')
                        : t('combat.threat_gap_formidable', 'Formidable')}
                    </span>
                  )}
                  {enemy.tether_vessel_name && (
                    <span className="text-[11px] px-1 rounded bg-amber-950/70 border border-amber-600/50 text-amber-300">
                      {enemy.tether_sealed
                        ? `⛓️ ${t('codex.tether_sealed', 'Tether Sealed')}`
                        : `🏺 ${enemy.tether_vessel_name}`}
                    </span>
                  )}
                  {telegraphLabel && (
                    <span className="text-[11px] px-1 rounded bg-amber-950/75 border border-amber-500/65 text-amber-200 font-bold">
                      ⚠️ {telegraphLabel}
                    </span>
                  )}
                  {discWeak.length > 0 && (
                    <span className="text-[11px] px-1 rounded bg-amber-500/15 border border-amber-400/50 text-amber-200">
                      🔥 {discWeak.join(', ')}
                    </span>
                  )}
                </button>
              );
            })}
          </div>
        </div>
      )}

      {nonLethalError && (
        <div
          role="alert"
          className="flex items-center justify-between gap-2 px-2.5 py-1 rounded-lg bg-rose-950/70 border border-rose-500/60 text-[11px] text-rose-200"
        >
          <span className="leading-snug break-words">{nonLethalError}</span>
          <button
            type="button"
            onClick={() => setNonLethalError(null)}
            aria-label={t('common.close', 'Close')}
            className="text-rose-300 hover:text-white px-1 rounded shrink-0"
          >
            ✕
          </button>
        </div>
      )}

      {showInlineEnemyCard && inspectedEnemy && (
        <EnemyTacticalCard
          enemy={inspectedEnemy}
          scenario={session?.scenario}
          showEnemyIntent={showEnemyIntent}
        />
      )}

      {/* Single-Line Unified Command Bar: 5 Tabs (Left) + Focus / Ult Pips / Lethal Mode (Right) */}
      <div className="flex flex-wrap sm:flex-nowrap items-center justify-between gap-2 pb-1.5 border-b border-fantasy-border/25">
        <div
          role="tablist"
          aria-label={t('actions.combat_categories_aria', 'Combat Action Categories')}
          className="flex flex-wrap sm:flex-nowrap items-center gap-0.5 shrink-0"
        >
          {tabs.map((tab, idx, arr) => {
            const active = effectiveCombatTab === tab.id;
            return (
              <button
                key={tab.id}
                ref={(el) => {
                  combatTabRefs.current[tab.id] = el;
                }}
                type="button"
                role="tab"
                aria-selected={active}
                tabIndex={active ? 0 : -1}
                onClick={() => handleTabChange(tab.id)}
                onKeyDown={(e) => {
                  let nextIdx = null;
                  if (e.key === 'ArrowRight') nextIdx = (idx + 1) % arr.length;
                  else if (e.key === 'ArrowLeft') nextIdx = (idx - 1 + arr.length) % arr.length;
                  else if (e.key === 'Home') nextIdx = 0;
                  else if (e.key === 'End') nextIdx = arr.length - 1;
                  if (nextIdx !== null) {
                    e.preventDefault();
                    const nextId = arr[nextIdx].id;
                    handleTabChange(nextId);
                    combatTabRefs.current[nextId]?.focus();
                  }
                }}
                className={`px-2 py-1 rounded-lg text-xs font-semibold inline-flex items-center gap-1 whitespace-nowrap transition-colors ${
                  active
                    ? 'bg-amber-500/20 text-amber-200 border border-amber-400/55'
                    : 'text-gray-300 hover:text-gray-100 border border-transparent'
                }`}
              >
                <span className="leading-none">{tab.label}</span>
                {tab.hasDot && (
                  <span
                    data-testid="scene-quest-dot"
                    title={t('combat.scene_quest_available', 'Quest action available')}
                    className="w-2 h-2 rounded-full bg-amber-400 ring-1 ring-amber-200/80 shrink-0"
                    aria-label={t('combat.scene_quest_available', 'Quest action available')}
                  />
                )}
              </button>
            );
          })}
        </div>

        <div className="flex flex-wrap sm:flex-nowrap items-center gap-1 shrink-0 whitespace-nowrap">
          {isAnomDeck && mediumLoopBadges.map((badge) => (
            <span
              key={badge.key}
              title={badge.tooltip || undefined}
              className={`px-2 py-0.5 rounded-full text-[11px] font-mono font-semibold border leading-none cursor-help ${badge.className}`}
            >
              {badge.label}
            </span>
          ))}
          {isAnomDeck && (
            <span
              title={`${t('awakened.ult_pips_label', 'Resonance Pips')}: ${t('combat.ult_pips_tooltip', 'Resonance Pips: +1 per landed hit, +1 on Poise Breach; unlocks 0 MP Ultimate at 3/3.')}`}
              className={`px-2 py-0.5 rounded-full text-[11px] font-mono font-semibold border leading-none cursor-help ${
                ultPips >= 3
                  ? 'bg-purple-950/75 border-purple-400 text-purple-200 animate-pulse'
                  : 'border-cyan-500/50 bg-cyan-950/40 text-cyan-200'
              }`}
            >
              {ultPips >= 3
                ? `🌟 ${t('awakened.ult_ready', 'ULT READY')} [${pipDots}]`
                : `${t('combat.ult_pips_compact', { dots: pipDots, defaultValue: `Ult ${pipDots}` })} ${ultPips}/3`}
            </span>
          )}
          {!hideNonLethalToggle && (
            <button
              type="button"
              data-testid="toggle-non-lethal-btn"
              aria-pressed={isNonLethal}
              disabled={isBusy || togglingNonLethal}
              onClick={handleToggleNonLethal}
              title={t(
                'combat.non_lethal_toggle_tooltip',
                'Switch between Lethal and Non-Lethal (knockout) strikes'
              )}
              className={`px-2 py-0.5 rounded-full text-[11px] font-semibold border inline-flex items-center gap-1 leading-none transition-colors disabled:opacity-50 ${
                isNonLethal
                  ? 'bg-emerald-950/70 border-emerald-400/65 text-emerald-200 hover:bg-emerald-900/60'
                  : 'bg-rose-950/60 border-rose-500/55 text-rose-200 hover:bg-rose-900/60'
              }`}
            >
              {isNonLethal ? <Hand size={11} aria-hidden="true" /> : <Skull size={11} aria-hidden="true" />}
              <span>
                {isNonLethal
                  ? t('combat.non_lethal_on', 'Non-Lethal')
                  : t('combat.lethal_mode', 'Lethal')}
              </span>
            </button>
          )}
        </div>
      </div>

      {/* Attack Tab Weapon + Hoisted Stance Summary (rendered ONCE above cards — zero Target echo!) */}
      {effectiveCombatTab === 'attacks' && weaponSummary?.name && (
        <div
          data-testid="equipped-weapon-summary"
          className="flex flex-wrap items-center gap-1.5 text-xs text-gray-200"
        >
          <span aria-hidden="true">{weaponSummary.icon || '⚔️'}</span>
          <span className="font-semibold text-gray-100 leading-snug">
            {weaponSummary.name}
            {weaponSummary.dual_wield_name ? ` + ${weaponSummary.dual_wield_name}` : ''}
          </span>
          {rangeMeta && (
            <span className="px-1.5 py-0.5 rounded bg-amber-500/15 border border-amber-400/45 text-[11px] font-mono font-semibold text-amber-200 leading-none">
              {t(rangeMeta.key, rangeMeta.fallback)}
            </span>
          )}
          {effectiveStanceTags.length > 0 && (
            <span className="text-xs text-gray-300 leading-snug">
              · {effectiveStanceTags.join(' · ')}
            </span>
          )}
        </div>
      )}

      {/* All / Pinned filter pill when > 8 spells */}
      {showAllPinnedFilter && (
        <div
          data-testid="deck-all-pinned-filter"
          className="flex flex-wrap items-center gap-1.5"
        >
          <button
            type="button"
            aria-pressed={spellPinFilter === 'all'}
            onClick={() => setSpellPinFilter('all')}
            className={`px-2.5 py-0.5 rounded-full text-[11px] font-bold border transition-colors ${
              spellPinFilter === 'all'
                ? 'bg-indigo-600/35 border-indigo-400 text-indigo-100'
                : 'border-fantasy-border/50 text-gray-300 hover:text-white'
            }`}
          >
            {t('combat.all_pinned_all', 'All')} ({rawSpellsList.length})
          </button>
          <button
            type="button"
            aria-pressed={spellPinFilter === 'pinned'}
            onClick={() => setSpellPinFilter('pinned')}
            className={`px-2.5 py-0.5 rounded-full text-[11px] font-bold border transition-colors ${
              spellPinFilter === 'pinned'
                ? 'bg-amber-500/25 border-amber-400 text-amber-100'
                : 'border-fantasy-border/50 text-gray-300 hover:text-white'
            }`}
          >
            <span aria-hidden="true">📌</span> <span>{t('combat.all_pinned_pinned', 'Pinned')}</span>
          </button>
        </div>
      )}

      {/* Tab Content */}
      {effectiveCombatTab === 'choices' ? (
        <div className="hk-choice-grid max-h-[28dvh] sm:max-h-[32dvh] lg:max-h-[36dvh] overflow-y-auto custom-scrollbar pr-0.5">
          {sceneChoiceEntries.length === 0 ? (
            <div className="col-span-full text-center py-2 text-xs text-gray-300 italic">
              {t('combat.scene_empty', 'No scene actions right now.')}
            </div>
          ) : (
            sceneChoiceEntries.map(({ choice, originalIdx }, idx) => {
              const pct = choice.success_pct !== undefined ? choice.success_pct : choice.chance;
              const mpCost = choice.mp_cost || 0;
              const questIcon = getChoiceQuestIcon(choice);
              const questBadge = getChoiceQuestBadge(questIcon, t);
              const socialCategory = choice?.social_category ? resolveChoiceSocialCategory(choice) : null;
              const socialMeta = getSocialCategoryMeta(socialCategory);
              const resonanceMeta = getDiscoveredResonanceMeta(choice?.discovered_resonance);
              const isQuestHighlighted = Boolean(questIcon && ['⭐', '🎯', '⚡'].includes(questIcon));
              const statMeta = getChoiceStatBadgeMeta(choice);
              const interactionMeta = getChoiceInteractionIcon(choice, { socialMeta });
              const cleanDisplayLabel = cleanChoiceDisplayLabel(choice, questIcon);
              const metaChips = extractChoiceMetadataChips(choice);
              const isPending = isChoicePending(choice, originalIdx);

              return (
                <ActionChoiceCard
                  key={originalIdx}
                  hotkey={idx < 9 ? idx + 1 : null}
                  icon={interactionMeta.icon}
                  iconChipClass={interactionMeta.chipClass}
                  iconTitle={
                    interactionMeta.titleKey
                      ? t(interactionMeta.titleKey, interactionMeta.fallbackTitle)
                      : undefined
                  }
                  iconDataAttrs={
                    interactionMeta.socialCategoryId
                      ? { 'data-social-category-chip': interactionMeta.socialCategoryId }
                      : undefined
                  }
                  secondaryRail={
                    resonanceMeta && !isPending ? (
                      <span
                        data-discovered-resonance={resonanceMeta.key}
                        title={t(resonanceMeta.labelKey, resonanceMeta.fallbackLabel)}
                        className={`w-6 py-0.5 rounded border inline-flex items-center justify-center text-[11px] leading-none ${resonanceMeta.className}`}
                      >
                        <span aria-hidden="true">{resonanceMeta.icon}</span>
                      </span>
                    ) : null
                  }
                  questEyebrow={
                    questBadge ? (
                      <span
                        title={questBadge.label}
                        className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[11px] font-mono font-extrabold uppercase tracking-wider leading-snug border ${questBadge.className}`}
                      >
                        <span aria-hidden="true" className="text-xs leading-none">{questBadge.icon}</span>
                        <span className="leading-snug">{questBadge.label}</span>
                      </span>
                    ) : null
                  }
                  title={cleanDisplayLabel}
                  titleClassName={
                    isQuestHighlighted
                      ? 'font-semibold text-amber-50 group-hover:text-white'
                      : 'font-medium text-gray-100 group-hover:text-white'
                  }
                  subtitle={choice.description || choice.label_detail || ''}
                  metadataChips={metaChips}
                  statLabel={statMeta.stat}
                  statEmoji={statMeta.emoji}
                  hasCheck={!statMeta.isFree}
                  pct={pct}
                  oddsBreakdown={choice.odds_breakdown}
                  showPercentages={showPercentages}
                  mpCost={mpCost}
                  isPending={isPending}
                  disabled={isBusy}
                  dataSocialCategory={socialCategory || undefined}
                  onClick={() => triggerChoiceCard(choice, originalIdx)}
                  className={
                    isPending
                      ? 'bg-amber-950/70 border border-amber-400 ring-2 ring-amber-400 shadow-[0_0_15px_rgba(245,158,11,0.35)] !opacity-100'
                      : isQuestHighlighted
                        ? 'bg-amber-500/15 border border-amber-400/65 hover:border-amber-300 hover:bg-amber-500/25 shadow-[0_0_12px_rgba(245,158,11,0.16)]'
                        : 'bg-black/50 border border-fantasy-border hover:border-fantasy-accent hover:bg-fantasy-accent/10'
                  }
                />
              );
            })
          )}
        </div>
      ) : effectiveCombatTab === 'items' ? (
        <div className="space-y-1.5">
          {/* Compact Inline Quick-Belt Target Selector */}
          <div
            data-testid="inline-item-targets"
            className="flex flex-wrap items-center gap-1"
          >
            <span className="text-[11px] font-mono uppercase tracking-wider text-gray-300 inline-flex items-center gap-1 mr-1">
              <Users size={11} className="text-fantasy-accent" aria-hidden="true" />
              {t('inventory.target', 'Target:')}
            </span>
            {itemTargets.map((tgt) => {
              const active = selectedItemTarget?.key === tgt.key;
              return (
                <button
                  key={tgt.key}
                  type="button"
                  aria-pressed={active}
                  onClick={() => setSelectedItemTargetKey(tgt.key)}
                  className={`px-2 py-0.5 rounded-full border text-[11px] font-semibold transition-colors ${
                    active
                      ? tgt.type === 'monster'
                        ? 'bg-rose-950/75 border-rose-400 text-rose-100'
                        : 'bg-emerald-950/75 border-emerald-400 text-emerald-100'
                      : 'border-fantasy-border/45 text-gray-200 hover:bg-white/10'
                  }`}
                >
                  {tgt.type === 'monster' ? '🎯 ' : tgt.type === 'self' ? '🧍 ' : '🤝 '}
                  {tgt.label}
                </button>
              );
            })}
          </div>

          <div className="hk-combat-card-grid max-h-[28dvh] sm:max-h-[32dvh] lg:max-h-[36dvh] overflow-y-auto custom-scrollbar pr-0.5">
            {usableItems.length === 0 ? (
              <div className="col-span-full text-center py-2 text-xs text-gray-300 italic">
                {t('combat.quick_belt_empty', 'No quick-belt consumables in pack.')}
              </div>
            ) : (
              usableItems.map((item, idx) => {
                const hostile = isHostileConsumable(item);
                const matchups = getDiscoveredTargetMatchups(activeTargetObj, item);
                const tags = [
                  t('combat.quick_belt_priority_badge', '+100 INIT'),
                  ...(Number(item.count || 1) > 1 ? [`x${item.count}`] : []),
                  ...(hostile ? [t('quickbelt.hostile_tag', 'Hostile / Covert')] : []),
                ];
                return (
                  <ActionChoiceCard
                    key={item.id ?? `${item.name}-${idx}`}
                    hotkey={idx < 9 ? idx + 1 : null}
                    icon={hostile ? '💥' : '🧪'}
                    iconChipClass={
                      hostile
                        ? 'bg-rose-950/60 border-rose-500/50 text-rose-200'
                        : 'bg-emerald-950/60 border-emerald-500/50 text-emerald-200'
                    }
                    title={item.name}
                    titleClassName="font-semibold text-gray-100 group-hover:text-white"
                    subtitle={getItemCleanEffect(item)}
                    tacticalTags={tags}
                    matchupBadges={matchups}
                    specialRight={
                      <span
                        data-check-capsule="true"
                        className="inline-flex flex-col items-stretch min-w-[3.1rem] rounded-lg border border-emerald-500/60 overflow-hidden shrink-0 font-mono leading-none"
                      >
                        <span className="flex items-center justify-center px-1.5 py-[2px] text-[11px] font-bold uppercase bg-black/25 text-amber-300">
                          +100
                        </span>
                        <span className="flex items-center justify-center px-1.5 py-[2px] text-[11px] font-extrabold uppercase bg-emerald-950/75 text-emerald-300 border-t border-emerald-700/50">
                          {t('combat.auto_capsule', 'AUTO')}
                        </span>
                      </span>
                    }
                    disabled={isBusy}
                    onMouseEnter={() => emitPreview(100)}
                    onMouseLeave={emitClearPreview}
                    onFocus={() => emitPreview(100)}
                    onBlur={emitClearPreview}
                    onClick={() => triggerQuickBeltItem(item)}
                    className="bg-emerald-950/20 border border-emerald-500/35 hover:border-amber-400 hover:bg-emerald-900/30"
                  />
                );
              })
            )}
          </div>
        </div>
      ) : (
        <div className="hk-combat-card-grid max-h-[28dvh] sm:max-h-[32dvh] lg:max-h-[36dvh] overflow-y-auto custom-scrollbar pr-0.5">
          {deckItems.length === 0 ? (
            <div className="col-span-full text-center py-2 text-xs text-gray-300 italic">
              {effectiveCombatTab === 'spells' && spellPinFilter === 'pinned'
                ? t('combat.pinned_empty', 'No pinned spells yet. Pin favorites in your Grimoire.')
                : t('combat.deck_empty_tab', {
                    tab: effectiveCombatTab,
                    defaultValue: `No ${effectiveCombatTab} available right now.`,
                  })}
            </div>
          ) : (
            deckItems.map((item, idx) => {
              const isSpellTab = effectiveCombatTab === 'spells';
              const isAttackTab = effectiveCombatTab === 'attacks';
              const isTacticsTab = effectiveCombatTab === 'tactics';
              const isRetreatCard = Boolean(item._isTacticalRetreat);
              const rawSubtitle = String(item.description || item.label_detail || '').trim();
              const isWeaponEchoSubtitle = Boolean(
                isAttackTab &&
                  weaponSummary?.name &&
                  rawSubtitle.toLowerCase().includes(`with ${weaponSummary.name.toLowerCase()}`)
              );
              const opts = resolveDeckItemOptions(item, idx, isSpellTab);
              const {
                cardTitle,
                spellKey,
                isCastEligible,
                isLockedStd,
                selectedCastMode,
                mpCost,
                baseInit,
                effectivePriority,
                canAfford,
                showAllyPicker,
                selectedAllyTarget,
                showImbuePicker,
                selectedImbueElement,
              } = opts;

              const cleanedSpellTitle = isSpellTab
                ? cleanSpellDisplayTitle(cardTitle, Boolean(item.is_ultimate))
                : { title: cardTitle, extractedTags: [] };
              const displayTitle = cleanedSpellTitle.title;

              const pct = item.hit_chance !== undefined ? item.hit_chance : item.success_pct !== undefined ? item.success_pct : item.chance;
              const itemStat = String(item.stat || 'STR').toUpperCase();
              const isFree = ['NONE', 'FREE', ''].includes(itemStat);
              const itemEmoji = isRetreatCard ? '🏃' : isFree ? '🛡️' : STAT_EMOJI[itemStat] || '⚔️';
              const autoHit = isGuaranteedCombatAction(item);
              const isPending = isChoicePending(item);
              const matchups = getDiscoveredTargetMatchups(activeTargetObj, item);
              const rawTags = [
                ...(Array.isArray(item.tactical_tags) ? item.tactical_tags : []),
                ...cleanedSpellTitle.extractedTags,
              ];
              const tags = cleanDeckTags(rawTags, {
                isAttackTab,
                isTacticsTab,
                isSpellTab,
                isRetreatCard,
                isUltimate: Boolean(item.is_ultimate),
                autoHit,
                hoistedStanceTagSet,
              });
              const hideTacticsSubtitle =
                isTacticsTab && tags.length > 0 && !(isRetreatCard && isFleeLocked);
              const cardSubtitle =
                isWeaponEchoSubtitle || hideTacticsSubtitle
                  ? ''
                  : isSpellTab
                    ? cleanSpellSubtitle(rawSubtitle)
                    : rawSubtitle;
              const cardTitleTooltip =
                hideTacticsSubtitle || isSpellTab ? rawSubtitle || undefined : undefined;

              let specialRight = null;
              if (item.is_pact_skill && !isPending) {
                specialRight = (
                  <span
                    className={`font-mono flex items-center gap-0.5 text-[11px] px-1.5 py-0.5 rounded border ${
                      item.is_lethal_overdraw
                        ? 'bg-red-950/90 text-red-200 border-red-400 font-bold animate-pulse'
                        : 'bg-rose-950/80 text-rose-200 border-rose-500/70 font-bold'
                    }`}
                    title={
                      item.is_lethal_overdraw
                        ? t('contracts.lethal_overdraw', 'Lethal Overdraw • Blood Debt')
                        : undefined
                    }
                  >
                    {item.is_lethal_overdraw ? '⚠️ Debt' : `🩸 ${item.pact_hp_cost || 0} HP`} • 0 MP
                  </span>
                );
              } else if (item.is_ultimate && !isPending) {
                specialRight = (
                  <span
                    className={`font-mono flex items-center gap-0.5 text-[11px] px-1.5 py-0.5 rounded border ${
                      canAfford
                        ? 'bg-purple-950/80 text-purple-200 border-purple-400/70 font-bold'
                        : 'border-fantasy-border/50 text-gray-300'
                    }`}
                  >
                    🌟 {item.pip_cost || 3} Pips • 0 MP
                  </span>
                );
              }

              const cardToneClass = isPending
                ? 'bg-amber-950/70 border border-amber-400 ring-2 ring-amber-400 shadow-[0_0_15px_rgba(245,158,11,0.35)] !opacity-100'
                : isRetreatCard
                  ? isFleeLocked
                    ? 'border border-amber-500/45 bg-amber-950/20 text-gray-200 cursor-not-allowed'
                    : 'border border-rose-500/45 bg-rose-950/20 hover:border-rose-400 hover:bg-rose-900/30'
                  : item.subdue_highlighted
                    ? 'bg-emerald-950/70 border border-emerald-400 ring-1 ring-emerald-400/50 hover:bg-emerald-900/60 text-emerald-100'
                    : item.is_pact_skill
                      ? item.is_lethal_overdraw
                        ? 'bg-red-950/70 border border-red-500 ring-1 ring-red-500/60 hover:bg-red-900/60'
                        : 'bg-rose-950/55 border border-rose-500/80 hover:border-rose-300 hover:bg-rose-900/45'
                      : item.is_ultimate && canAfford
                        ? 'bg-purple-950/60 border border-purple-400 ring-1 ring-purple-400/50 hover:bg-purple-900/50'
                        : 'bg-white/[0.03] border border-fantasy-border/50 hover:border-amber-400/70 hover:bg-amber-500/10';

              const cardNode = (
                <ActionChoiceCard
                  key={!isSpellTab ? `${cardTitle}-${idx}` : undefined}
                  hotkey={idx < 9 ? idx + 1 : null}
                  hideIconRail={true}
                  cardTitleTooltip={cardTitleTooltip}
                  subtitleLineClamp={isSpellTab ? 1 : 2}
                  icon={
                    isRetreatCard && isFleeLocked ? (
                      <Lock size={13} className="text-amber-300" aria-hidden="true" />
                    ) : item.choice_type === 'DEFENSIVE_GUARD' ? (
                      <Shield size={13} className="text-emerald-300" aria-hidden="true" />
                    ) : (
                      itemEmoji
                    )
                  }
                  iconChipClass={
                    isRetreatCard
                      ? 'bg-rose-950/45 border-rose-500/45 text-rose-200'
                      : 'bg-red-950/45 border-red-800/40 text-amber-300'
                  }
                  title={displayTitle}
                  titleClassName="font-semibold text-gray-100 group-hover:text-white"
                  subtitle={cardSubtitle}
                  tacticalTags={tags}
                  matchupBadges={matchups}
                  statLabel={itemStat}
                  statEmoji={itemEmoji}
                  hasCheck={!isFree}
                  pct={pct}
                  oddsBreakdown={item.odds_breakdown}
                  showPercentages={showPercentages}
                  mpCost={mpCost}
                  autoHit={autoHit}
                  specialRight={specialRight}
                  isPending={isPending}
                  disabled={isBusy || !canAfford || Boolean(item.disabled)}
                  onMouseEnter={() => {
                    if (!item.disabled) emitPreview(effectivePriority);
                  }}
                  onMouseLeave={emitClearPreview}
                  onFocus={() => {
                    if (!item.disabled) emitPreview(effectivePriority);
                  }}
                  onBlur={emitClearPreview}
                  onClick={() => triggerDeckAction(item, opts, isSpellTab)}
                  className={
                    isSpellTab
                      ? 'w-full border-0 rounded-none bg-transparent shadow-none !ring-0 hover:bg-transparent'
                      : cardToneClass
                  }
                />
              );

              if (!isSpellTab) {
                return cardNode;
              }

              const spellRunes = Array.isArray(item.runes) ? item.runes : [];
              const artLabel = item.art ? resolveArtLabel(t, item.art, session) : '';
              const showTempoPill = isCastEligible && !isLockedStd;
              const hasSpellFooter =
                Boolean(artLabel) ||
                spellRunes.length > 0 ||
                Boolean(item.relic_harmony) ||
                Boolean(item.resonance_active) ||
                Boolean(item.weakness_coverage) ||
                Boolean(item.is_silent) ||
                showTempoPill ||
                isLockedStd ||
                showAllyPicker ||
                showImbuePicker;

              const modeBtnSpecs = isAnomDeck
                ? [
                    {
                      id: 'snap',
                      label: t('awakened.resonance_tempo.snap', 'Quick Pulse'),
                      hint: t('awakened.resonance_tempo.quick_pulse_hint', 'Discreet swift release'),
                    },
                    {
                      id: 'standard',
                      label: t('awakened.resonance_tempo.standard', 'Standard'),
                      hint: t('awakened.resonance_tempo.standard_hint', 'Controlled resonance'),
                    },
                    {
                      id: 'overcast',
                      label: t('awakened.resonance_tempo.overcast', 'Overdrive'),
                      hint: t(
                        'awakened.resonance_tempo.overdrive_hint',
                        'Heavy surge (+35% Stability shred; loud in public)'
                      ),
                    },
                  ]
                : [
                    {
                      id: 'snap',
                      label: t('combat.cast_modes.snap', 'Snap'),
                      hint: t('combat.cast_modes.snap_hint', '+20 INIT • 0.75x MP • 0.80x Power'),
                    },
                    {
                      id: 'standard',
                      label: t('combat.cast_modes.standard', 'Standard'),
                      hint: t('combat.cast_modes.standard_hint', 'Baseline timing, MP & power'),
                    },
                    {
                      id: 'overcast',
                      label: t('combat.cast_modes.overcast', 'Overcast'),
                      hint: t(
                        'combat.cast_modes.overcast_hint',
                        '-25 INIT • 1.50x MP • 1.40x Power • +1t Status'
                      ),
                    },
                  ];

              return (
                <div
                  key={`${spellKey}-${idx}`}
                  data-testid={`spell-deck-row-${spellKey}`}
                  className={`rounded-xl transition-all flex flex-col justify-between min-w-0 overflow-hidden ${cardToneClass}`}
                >
                  {cardNode}
                  {hasSpellFooter && (
                    <div className="flex flex-wrap items-center justify-between gap-1 px-2.5 py-1 border-t border-fantasy-border/25 text-[11px]">
                      {artLabel && (
                        <span className="px-1.5 py-0.5 rounded bg-indigo-950/65 border border-indigo-700/50 text-indigo-200 font-semibold leading-snug">
                          {artLabel}
                        </span>
                      )}
                      {item.relic_harmony ? (
                        <span
                          title={t(
                            'combat.relic_harmony_hint',
                            'Matches Awakened Attribute (+12% power, +10% ailment)'
                          )}
                          className="px-1.5 py-0.5 rounded bg-violet-950/70 border border-violet-500/55 text-violet-200 font-semibold leading-snug"
                        >
                          🌟 {t('combat.relic_harmony', 'Relic Harmony')}
                        </span>
                      ) : (
                        item.resonance_active && (
                          <span
                            title={t(
                              'combat.catalyst_resonance_hint',
                              'Matches equipped catalyst element (+12% power, +10% ailment)'
                            )}
                            className="px-1.5 py-0.5 rounded bg-cyan-950/70 border border-cyan-500/55 text-cyan-200 font-semibold leading-snug"
                          >
                            ✨ {t('combat.catalyst_resonance', 'Catalyst Resonance')}
                          </span>
                        )
                      )}
                      {item.weakness_coverage && (
                        <span
                          title={t(
                            'combat.weakness_coverage_hint',
                            'Exploits a discovered enemy weakness'
                          )}
                          className="px-1.5 py-0.5 rounded bg-amber-950/70 border border-amber-500/55 text-amber-200 font-semibold leading-snug"
                        >
                          🎯 {t('combat.weakness_coverage', 'Weakness Coverage')}
                        </span>
                      )}
                      {item.is_silent && (
                        <span className="px-1.5 py-0.5 rounded border border-fantasy-border/50 text-gray-200 font-semibold leading-snug">
                          🤫 {t('combat.silent_cast', 'Silent')}
                        </span>
                      )}
                      {spellRunes.map((runeId) => (
                        <span
                          key={runeId}
                          title={resolveRuneDescription(t, runeId) || undefined}
                          className="px-1.5 py-0.5 rounded bg-purple-950/65 border border-purple-700/50 text-purple-200 font-semibold leading-snug"
                        >
                          ◈ {resolveRuneLabel(t, runeId)}
                        </span>
                      ))}

                      {showTempoPill && (
                        <div
                          role="group"
                          aria-label={
                            isAnomDeck
                              ? t('awakened.resonance_tempo.label', 'Resonance Tempo')
                              : t('combat.cast_modes.label', 'Cast Mode')
                          }
                          className="inline-flex flex-wrap items-center gap-0.5 p-0.5 rounded-md border border-fantasy-border/40"
                        >
                          {modeBtnSpecs.map((mSpec) => {
                            const active = selectedCastMode === mSpec.id;
                            const nextPrio = computeCastModePriority(baseInit, mSpec.id);
                            return (
                              <button
                                key={mSpec.id}
                                type="button"
                                aria-pressed={active}
                                title={mSpec.hint}
                                disabled={isBusy}
                                onClick={() => {
                                  setCastModesBySpell((prev) => ({ ...prev, [spellKey]: mSpec.id }));
                                  emitPreview(nextPrio);
                                }}
                                className={`px-1.5 py-0.5 rounded text-[11px] font-bold leading-snug transition-colors ${
                                  active
                                    ? mSpec.id === 'snap'
                                      ? 'bg-emerald-600/40 text-emerald-100 border border-emerald-400/70'
                                      : mSpec.id === 'overcast'
                                        ? 'bg-fuchsia-600/40 text-fuchsia-100 border border-fuchsia-400/70'
                                        : 'bg-indigo-600/40 text-indigo-100 border border-indigo-400/70'
                                    : 'text-gray-300 hover:text-white border border-transparent'
                                }`}
                              >
                                {mSpec.label}
                              </button>
                            );
                          })}
                        </div>
                      )}

                      {isLockedStd && (
                        <span className="px-1.5 py-0.5 rounded border border-fantasy-border/40 text-gray-300 font-semibold leading-snug">
                          {t('combat.cast_modes.locked_standard', 'Locked to Standard')}
                        </span>
                      )}

                      {showAllyPicker && (
                        <label className="inline-flex flex-wrap items-center gap-1 text-gray-200">
                          <span className="font-semibold">{t('combat.select_ally', 'Target Ally')}:</span>
                          <select
                            aria-label={t('combat.select_ally', 'Target Ally')}
                            value={selectedAllyTarget}
                            disabled={isBusy}
                            onChange={(e) =>
                              setAllyTargetsBySpell((prev) => ({
                                ...prev,
                                [spellKey]: e.target.value,
                              }))
                            }
                            className="bg-black/45 border border-fantasy-border/55 rounded px-1.5 py-0.5 text-[11px] text-gray-100 focus:border-fantasy-accent focus:outline-none"
                          >
                            {allyTargetOptions.map((opt) => (
                              <option key={opt.key} value={opt.value}>
                                {opt.label}
                              </option>
                            ))}
                          </select>
                        </label>
                      )}

                      {showImbuePicker && (
                        <label className="inline-flex flex-wrap items-center gap-1 text-gray-200">
                          <span className="font-semibold">{t('combat.select_element', 'Imbue Element')}:</span>
                          <select
                            aria-label={t('combat.select_element', 'Imbue Element')}
                            value={selectedImbueElement}
                            disabled={isBusy}
                            onChange={(e) =>
                              setImbueElementsBySpell((prev) => ({
                                ...prev,
                                [spellKey]: e.target.value,
                              }))
                            }
                            className="bg-black/45 border border-fantasy-border/55 rounded px-1.5 py-0.5 text-[11px] text-gray-100 focus:border-fantasy-accent focus:outline-none"
                          >
                            {CANONICAL_MAGIC_ELEMENTS.map((el) => (
                              <option key={el} value={el}>
                                {resolveElementLabel(t, el, session?.scenario)}
                              </option>
                            ))}
                          </select>
                        </label>
                      )}
                    </div>
                  )}
                </div>
              );
            })
          )}
        </div>
      )}
    </div>
  );
}

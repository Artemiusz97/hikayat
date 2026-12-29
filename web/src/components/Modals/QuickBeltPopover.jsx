import { useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  AlertTriangle,
  Check,
  FlaskConical,
  Gift,
  HeartHandshake,
  Loader2,
  Package,
  Pin,
  PinOff,
  Sparkles,
  Swords,
  User,
  Users,
  X,
  Zap,
} from 'lucide-react';
import { AcrylicModal, MotionButton } from '../Common/MotionPrimitives';
import {
  getAllowedUseActions,
  getQuickBeltCategory,
  getQuickBeltPinKey,
  isCombatQuickBeltConsumable,
  isHostileConsumable,
  isUsableConsumable,
  sortCombatQuickBeltItems,
} from '../../utils/consumables';
import { groupInventoryItems, isAnomalousNpc, normalizeActorName } from '../../utils/sceneTargets';

const EMPTY_LIST = [];

const buildUseStoryText = (item, target) => {
  const itemName = item?.name || 'item';
  if (!target || target.type === 'self') {
    return `Use ${itemName} on myself.`;
  }
  if (target.type === 'monster') {
    return `Use ${itemName} against ${target.label || target.name}.`;
  }
  return `Use ${itemName} on ${target.label || target.name}.`;
};

const QUICK_BELT_CATEGORY_META = {
  pinned: { key: 'quickbelt.cat_pinned', fallback: 'Pinned' },
  recovery: { key: 'quickbelt.cat_recovery', fallback: 'Recovery' },
  remedies: { key: 'quickbelt.cat_remedies', fallback: 'Remedies' },
  coatings: { key: 'quickbelt.cat_coatings', fallback: 'Coatings' },
  elixirs_wards: { key: 'quickbelt.cat_elixirs_wards', fallback: 'Elixirs & Wards' },
  throwables: { key: 'quickbelt.cat_throwables', fallback: 'Throwables' },
};

const QuickBeltPopover = ({
  isOpen,
  onClose,
  items = null,
  inventoryHook = null,
  pinnedQuickBeltKeys = null,
  onTogglePin = null,
  onQuickUse = null,
  onAction = null,
  onRefreshCharacter = null,
  session = null,
  character = null,
  currentUserId = null,
  presentNpcs = EMPTY_LIST,
  combatEnemies = EMPTY_LIST,
  inCombat = false,
  processing = false,
  isStealthActive = false,
  initialTarget = null,
  onClearInitialTarget = null,
  onPreviewPriority = null,
}) => {
  const { t } = useTranslation();
  const [selectedTargetKey, setSelectedTargetKey] = useState('self:self');
  const [busyItemId, setBusyItemId] = useState(null);
  const [feedback, setFeedback] = useState(null);

  const inventoryItems = useMemo(() => {
    if (Array.isArray(items)) return items;
    if (Array.isArray(inventoryHook?.items)) return inventoryHook.items;
    return [];
  }, [items, inventoryHook?.items]);

  const effectivePinnedKeys = useMemo(() => {
    const raw = Array.isArray(pinnedQuickBeltKeys)
      ? pinnedQuickBeltKeys
      : Array.isArray(inventoryHook?.pinnedQuickBeltKeys)
        ? inventoryHook.pinnedQuickBeltKeys
        : [];
    return raw.map((k) => String(k || '').trim().toLowerCase()).filter(Boolean);
  }, [pinnedQuickBeltKeys, inventoryHook?.pinnedQuickBeltKeys]);

  const pinnedSet = useMemo(() => new Set(effectivePinnedKeys), [effectivePinnedKeys]);
  const effectiveOnTogglePin = onTogglePin || inventoryHook?.toggleQuickBeltPin || null;

  const allUsableItems = useMemo(
    () => groupInventoryItems(inventoryItems.filter((it) => isUsableConsumable(it))),
    [inventoryItems]
  );

  const usableItems = useMemo(() => {
    if (!inCombat) {
      return allUsableItems;
    }
    const combatItems = allUsableItems.filter((it) => isCombatQuickBeltConsumable(it));
    return sortCombatQuickBeltItems(combatItems, effectivePinnedKeys);
  }, [allUsableItems, inCombat, effectivePinnedKeys]);

  const hasOnlyOocConsumablesInCombat = useMemo(
    () =>
      Boolean(
        inCombat &&
          usableItems.length === 0 &&
          allUsableItems.some((it) => !isCombatQuickBeltConsumable(it))
      ),
    [inCombat, usableItems.length, allUsableItems]
  );

  const targetGroups = useMemo(() => {
    const selfTarget = {
      key: 'self:self',
      type: 'self',
      name: 'self',
      label: character?.name || t('inventory.target_yourself', 'Yourself'),
      userId: currentUserId ?? null,
      hp: character?.hp,
      maxHp: character?.max_hp,
      mp: character?.mp,
      maxMp: character?.max_mp,
    };

    const partyTargets = [];
    const seenPartyNpc = new Set();

    const rawPartyMembers = Array.isArray(session?.party_members) ? session.party_members : [];
    rawPartyMembers.forEach((member) => {
      if (!member) return;
      if (
        currentUserId !== null &&
        currentUserId !== undefined &&
        String(member.user_id) === String(currentUserId)
      ) {
        return;
      }
      const mName = String(
        member.name || member.char_name || member.username || `Adventurer ${member.user_id}`
      ).trim();
      partyTargets.push({
        key: `player:${member.user_id}`,
        type: 'player',
        name: mName,
        label: mName,
        userId: member.user_id,
        hp: member.hp,
        maxHp: member.max_hp,
        mp: member.mp,
        maxMp: member.max_mp,
      });
    });

    const rawPartyNpcs = Array.isArray(session?.party_npcs) ? session.party_npcs : [];
    rawPartyNpcs.forEach((entry) => {
      if (isAnomalousNpc(entry)) return;
      const npcName = normalizeActorName(entry);
      if (!npcName || seenPartyNpc.has(npcName.toLowerCase())) return;
      seenPartyNpc.add(npcName.toLowerCase());
      partyTargets.push({
        key: `companion:${npcName.toLowerCase()}`,
        type: 'companion',
        name: npcName,
        label: npcName,
        userId: null,
      });
    });

    const npcTargets = [];
    const seenNpcs = new Set();
    const rawNpcs =
      Array.isArray(presentNpcs) && presentNpcs.length > 0
        ? presentNpcs
        : Array.isArray(session?.current_npcs)
          ? session.current_npcs
          : [];

    rawNpcs.forEach((entry) => {
      if (isAnomalousNpc(entry)) return;
      const npcName = normalizeActorName(entry);
      if (!npcName) return;
      const lower = npcName.toLowerCase();
      if (seenPartyNpc.has(lower) || seenNpcs.has(lower)) return;
      seenNpcs.add(lower);
      npcTargets.push({
        key: `npc:${lower}`,
        type: 'npc',
        name: npcName,
        label: npcName,
        userId: null,
      });
    });

    const enemyTargets = [];
    if (inCombat) {
      const seenEnemies = new Set();
      const rawEnemies =
        Array.isArray(combatEnemies) && combatEnemies.length > 0
          ? combatEnemies
          : Array.isArray(session?.combat_state?.enemies)
            ? session.combat_state.enemies
            : [];

      rawEnemies.forEach((enemy, idx) => {
        if (!enemy || typeof enemy !== 'object') return;
        const hp = Number(enemy.hp ?? enemy.max_hp ?? 1);
        if (enemy.defeated || hp <= 0) return;
        const eName = String(enemy.name || `Enemy ${idx + 1}`).trim();
        const keyLower = eName.toLowerCase();
        if (!eName || seenEnemies.has(keyLower)) return;
        seenEnemies.add(keyLower);
        enemyTargets.push({
          key: `monster:${keyLower}`,
          type: 'monster',
          name: eName,
          label: eName,
          userId: null,
          hp: enemy.hp,
          maxHp: enemy.max_hp,
        });
      });
    }

    return {
      selfTarget,
      partyTargets,
      npcTargets,
      enemyTargets,
      allTargets: [selfTarget, ...partyTargets, ...npcTargets, ...enemyTargets],
    };
  }, [
    character?.name,
    character?.hp,
    character?.max_hp,
    character?.mp,
    character?.max_mp,
    currentUserId,
    session?.party_members,
    session?.party_npcs,
    session?.current_npcs,
    session?.combat_state?.enemies,
    presentNpcs,
    combatEnemies,
    inCombat,
    t,
  ]);

  useEffect(() => {
    if (!isOpen) return;
    setFeedback(null);
    setBusyItemId(null);

    if (initialTarget && (initialTarget.name || initialTarget.userId || initialTarget.type)) {
      const reqType = String(initialTarget.type || '').toLowerCase();
      const reqName = String(initialTarget.name || '').trim().toLowerCase();
      const reqUid =
        initialTarget.userId !== undefined && initialTarget.userId !== null
          ? String(initialTarget.userId)
          : null;

      const matched =
        targetGroups.allTargets.find((tgt) => {
          if (
            reqUid &&
            tgt.userId !== null &&
            String(tgt.userId) === reqUid &&
            tgt.type === 'player'
          ) {
            return true;
          }
          if (reqType && tgt.type === reqType && reqName && tgt.name.toLowerCase() === reqName) {
            return true;
          }
          return false;
        }) ||
        targetGroups.allTargets.find((tgt) => reqName && tgt.name.toLowerCase() === reqName);

      if (matched) {
        setSelectedTargetKey(matched.key);
        return;
      }
    }

    setSelectedTargetKey((prev) => {
      if (targetGroups.allTargets.some((tgt) => tgt.key === prev)) return prev;
      return 'self:self';
    });
  }, [isOpen, initialTarget, targetGroups.allTargets]);

  const selectedTarget = useMemo(
    () =>
      targetGroups.allTargets.find((tgt) => tgt.key === selectedTargetKey) ||
      targetGroups.selfTarget,
    [targetGroups, selectedTargetKey]
  );

  useEffect(() => {
    if (!isOpen || !inCombat) {
      onPreviewPriority?.(0);
      return undefined;
    }
    onPreviewPriority?.(100);
    return () => {
      onPreviewPriority?.(0);
    };
  }, [isOpen, inCombat, onPreviewPriority]);

  const handleClose = () => {
    setFeedback(null);
    setBusyItemId(null);
    onPreviewPriority?.(0);
    onClearInitialTarget?.();
    onClose?.();
  };

  const handlePinClick = async (item) => {
    if (!effectiveOnTogglePin) return;
    const pinKey = getQuickBeltPinKey(item);
    if (!pinKey) return;
    const isPinned = pinnedSet.has(pinKey);
    if (!isPinned && effectivePinnedKeys.length >= 4) {
      setFeedback({
        ok: false,
        text: t('quickbelt.pin_limit_reached', 'You can pin up to 4 Quick-Belt favorites.'),
      });
      return;
    }
    setFeedback(null);
    try {
      const res = await effectiveOnTogglePin(pinKey);
      if (res?.limitReached) {
        setFeedback({
          ok: false,
          text: t('quickbelt.pin_limit_reached', 'You can pin up to 4 Quick-Belt favorites.'),
        });
      }
    } catch (err) {
      setFeedback({
        ok: false,
        text: err?.message || t('quickbelt.use_failed', 'Could not use item.'),
      });
    }
  };

  const handleQuickUseClick = async (item) => {
    if (busyItemId || processing || inCombat) return;
    const execQuickUse =
      onQuickUse ||
      (inventoryHook?.useItem
        ? (itemId, tgtType, tgtName, tgtUserId) =>
            inventoryHook.useItem(itemId, session?.id ?? null, tgtType, tgtName, tgtUserId)
        : null);
    if (!execQuickUse) return;

    setBusyItemId(item.id);
    setFeedback(null);
    try {
      const res = await execQuickUse(
        item.id,
        selectedTarget.type,
        selectedTarget.name,
        selectedTarget.userId ?? null
      );
      if (onRefreshCharacter) {
        await onRefreshCharacter();
      }
      setFeedback({
        ok: true,
        text: res?.message || t('quickbelt.used_success', 'Used {{item}}.', { item: item.name }),
      });
    } catch (err) {
      setFeedback({
        ok: false,
        text: err?.message || t('quickbelt.use_failed', 'Could not use item.'),
      });
    } finally {
      setBusyItemId(null);
    }
  };

  const handleStoryUseClick = (item, mode) => {
    if (busyItemId || processing || !onAction) return;
    handleClose();
    if (inCombat) {
      onAction({
        choice_index: null,
        action_type: 'quick_belt_item',
        action_priority: 100,
        intent: 'use_item',
        item_id: item.id,
        target: selectedTarget.name,
        target_type: selectedTarget.type,
        target_name: selectedTarget.name,
        target_npc:
          selectedTarget.type === 'npc' || selectedTarget.type === 'companion'
            ? selectedTarget.name
            : null,
        target_user_id: selectedTarget.userId ?? null,
        use_mode: mode,
        combat_target: selectedTarget.type === 'monster' ? selectedTarget.name : null,
        is_stealth: Boolean(isStealthActive),
        stance: isStealthActive ? 'stealth' : null,
        custom_action_text: buildUseStoryText(item, selectedTarget),
      });
      return;
    }
    onAction({
      choice_index: null,
      intent: 'use_item',
      item_id: item.id,
      target_type: selectedTarget.type,
      target_name: selectedTarget.name,
      target_npc:
        selectedTarget.type === 'npc' || selectedTarget.type === 'companion'
          ? selectedTarget.name
          : null,
      target_user_id: selectedTarget.userId ?? null,
      use_mode: mode,
      combat_target: selectedTarget.type === 'monster' ? selectedTarget.name : null,
      is_stealth: Boolean(isStealthActive),
      stance: isStealthActive ? 'stealth' : null,
      custom_action_text: buildUseStoryText(item, selectedTarget),
    });
  };

  const handleShareClick = (item) => {
    if (busyItemId || processing || inCombat || !onAction) return;
    if (
      selectedTarget.type !== 'npc' &&
      selectedTarget.type !== 'companion' &&
      selectedTarget.type !== 'player'
    ) {
      return;
    }
    handleClose();
    onAction({
      choice_index: null,
      intent: 'share_consumable',
      item_id: item.id,
      target_type: selectedTarget.type,
      target_name: selectedTarget.name,
      target_npc:
        selectedTarget.type === 'npc' || selectedTarget.type === 'companion'
          ? selectedTarget.name
          : null,
      target_user_id: selectedTarget.userId ?? null,
      custom_action_text: `Share ${item.name} with ${selectedTarget.label || selectedTarget.name}.`,
    });
  };

  const handleGiftClick = (item) => {
    if (busyItemId || processing || inCombat || !onAction) return;
    if (
      selectedTarget.type !== 'npc' &&
      selectedTarget.type !== 'companion' &&
      selectedTarget.type !== 'player'
    ) {
      return;
    }
    handleClose();
    onAction({
      choice_index: null,
      intent: 'gift_offer',
      item_id: item.id,
      target_type: selectedTarget.type,
      target_name: selectedTarget.name,
      target_npc:
        selectedTarget.type === 'npc' || selectedTarget.type === 'companion'
          ? selectedTarget.name
          : null,
      target_user_id: selectedTarget.userId ?? null,
      custom_action_text:
        selectedTarget.type === 'player'
          ? `Give ${item.name} to ${selectedTarget.label || selectedTarget.name}.`
          : `Offer and give ${item.name} to ${selectedTarget.label || selectedTarget.name}.`,
    });
  };

  const renderTargetChip = (tgt) => {
    const active = selectedTarget?.key === tgt.key;
    const hasHp =
      tgt.hp !== undefined && tgt.hp !== null && tgt.maxHp !== undefined && tgt.maxHp !== null;
    const hasMp =
      tgt.mp !== undefined && tgt.mp !== null && tgt.maxMp !== undefined && tgt.maxMp !== null;
    return (
      <button
        key={tgt.key}
        type="button"
        onClick={() => setSelectedTargetKey(tgt.key)}
        className={`px-2.5 py-1.5 rounded-xl border text-left transition-colors flex flex-wrap items-center gap-1.5 text-xs ${
          active
            ? 'bg-fantasy-accent/20 border-fantasy-accent text-fantasy-accent font-semibold'
            : 'bg-white/5 border-fantasy-border/35 text-gray-200 hover:bg-white/10'
        }`}
      >
        <span className="break-words leading-snug">{tgt.label}</span>
        {hasHp && (
          <span className="text-[10px] font-mono text-rose-300/90 shrink-0">
            {tgt.hp}/{tgt.maxHp}
          </span>
        )}
        {hasMp && (
          <span className="text-[10px] font-mono text-sky-300/90 shrink-0">
            • {tgt.mp}/{tgt.maxMp}
          </span>
        )}
      </button>
    );
  };

  let lastCategoryRendered = null;

  return (
    <AcrylicModal
      isOpen={isOpen}
      onClose={handleClose}
      label={t('quickbelt.title', 'Use Item')}
      maxWidthClass="max-w-lg"
      className="p-4 sm:p-5 space-y-4 max-h-[85dvh] flex flex-col overflow-hidden"
    >
      {/* Header */}
      <div className="flex items-start justify-between gap-3 border-b border-fantasy-border/35 pb-3 shrink-0">
        <div className="min-w-0">
          <div className="flex items-center gap-2 flex-wrap">
            <FlaskConical size={17} className="text-emerald-300 shrink-0" />
            <h3 className="font-rpg font-bold text-fantasy-accent text-base leading-snug">
              {t('quickbelt.title', 'Use Item')}
            </h3>
            {inCombat && effectiveOnTogglePin && (
              <span className="text-[10px] px-2 py-0.5 rounded-full bg-white/5 border border-fantasy-border/35 text-gray-300 leading-snug">
                {t('quickbelt.pin_limit_hint', 'Max 4 pinned items')} ({effectivePinnedKeys.length}/4)
              </span>
            )}
          </div>
          <p className="text-xs text-gray-400 mt-1 leading-snug">
            {t('quickbelt.subtitle', 'Choose a recipient and apply a consumable or throwable.')}
          </p>
        </div>
        <button
          type="button"
          onClick={handleClose}
          className="p-1.5 rounded-lg text-gray-400 hover:text-gray-100 hover:bg-white/10 transition-colors"
          aria-label={t('common.close', 'Close')}
        >
          <X size={16} />
        </button>
      </div>

      {/* Combat turn notice */}
      {inCombat && (
        <div className="shrink-0 rounded-xl px-3 py-2 bg-rose-500/15 border border-rose-400/35 text-xs text-rose-200 flex items-center gap-2">
          <Swords size={14} className="shrink-0 text-rose-300" />
          <span className="leading-snug">
            {t(
              'quickbelt.combat_priority_note',
              'Combat active: Quick-Belt item resolves first (+100 INIT) and consumes your round action.'
            )}
          </span>
        </div>
      )}

      {/* Feedback banner */}
      {feedback && (
        <div
          role={feedback.ok ? 'status' : 'alert'}
          className={`shrink-0 rounded-xl px-3 py-2 border text-xs flex items-center gap-2 ${
            feedback.ok
              ? 'bg-emerald-500/15 border-emerald-400/40 text-emerald-200'
              : 'bg-rose-500/15 border-rose-400/40 text-rose-200'
          }`}
        >
          {feedback.ok ? (
            <Check size={14} className="shrink-0" />
          ) : (
            <AlertTriangle size={14} className="shrink-0" />
          )}
          <span className="leading-snug">{feedback.text}</span>
        </div>
      )}

      {/* Target selector groups */}
      <div className="shrink-0 space-y-2.5 bg-black/25 border border-fantasy-border/25 rounded-xl p-3">
        <div className="text-[11px] font-bold uppercase tracking-wider text-gray-300 flex items-center gap-1.5">
          <User size={12} className="text-fantasy-accent" />
          <span>{t('inventory.target', 'Target:')}</span>
        </div>

        {/* Self */}
        <div className="flex flex-wrap gap-1.5">{renderTargetChip(targetGroups.selfTarget)}</div>

        {/* Party Members (Co-op Players + Companions) */}
        {targetGroups.partyTargets.length > 0 && (
          <div className="space-y-1">
            <div className="text-[10px] font-semibold uppercase tracking-wider text-cyan-300/90 flex items-center gap-1">
              <Users size={11} />
              <span>{t('quickbelt.group_party', 'Party Members')}</span>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {targetGroups.partyTargets.map(renderTargetChip)}
            </div>
          </div>
        )}

        {/* Present NPCs */}
        {targetGroups.npcTargets.length > 0 && (
          <div className="space-y-1">
            <div className="text-[10px] font-semibold uppercase tracking-wider text-amber-300/90">
              {t('quickbelt.group_npcs', 'Present NPCs')}
            </div>
            <div className="flex flex-wrap gap-1.5">
              {targetGroups.npcTargets.map(renderTargetChip)}
            </div>
          </div>
        )}

        {/* Enemies (Combat only) */}
        {inCombat && targetGroups.enemyTargets.length > 0 && (
          <div className="space-y-1">
            <div className="text-[10px] font-semibold uppercase tracking-wider text-rose-300/90 flex items-center gap-1">
              <Swords size={11} />
              <span>{t('quickbelt.group_enemies', 'Enemies')}</span>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {targetGroups.enemyTargets.map(renderTargetChip)}
            </div>
          </div>
        )}
      </div>

      {/* Usable items list */}
      <div className="flex-1 min-h-0 overflow-y-auto space-y-2 pr-1">
        {usableItems.length === 0 ? (
          <div className="text-center py-8 text-gray-400 space-y-2 px-2">
            <Package size={24} className="mx-auto opacity-45" />
            {hasOnlyOocConsumablesInCombat ? (
              <p className="text-xs text-amber-200/90 leading-relaxed">
                {t(
                  'quickbelt.combat_only_ooc_hint',
                  'Meals & drinks are out-of-combat prep tools. Active food and drink buffs carry into combat automatically.'
                )}
              </p>
            ) : (
              <p className="text-xs leading-snug">
                {t('quickbelt.empty', 'No quick-usable items in pack')}
              </p>
            )}
          </div>
        ) : (
          usableItems.map((item) => {
            const { canQuickUse, canTurnUse, canShare, canGift, mode } = getAllowedUseActions({
              item,
              targetType: selectedTarget.type,
              inCombat,
            });
            const hostile = isHostileConsumable(item);
            const showHostileWarn = hostile && selectedTarget.type === 'npc';
            const cleanEffect =
              item.clean_effect !== undefined
                ? item.clean_effect
                : item.effect && !String(item.effect).startsWith('[')
                  ? item.effect
                  : '';
            const isBusy = busyItemId === item.id;
            const pinKey = getQuickBeltPinKey(item);
            const isPinned = Boolean(pinKey && pinnedSet.has(pinKey));
            const itemCat = inCombat
              ? isPinned
                ? 'pinned'
                : getQuickBeltCategory(item)
              : null;
            const showCatHeader = Boolean(inCombat && itemCat && itemCat !== lastCategoryRendered);
            if (itemCat) lastCategoryRendered = itemCat;
            const catMeta = itemCat ? QUICK_BELT_CATEGORY_META[itemCat] : null;
            const canPinThisItem = Boolean(
              effectiveOnTogglePin && pinKey && isCombatQuickBeltConsumable(item)
            );

            return (
              <div key={item.id} className="space-y-1.5">
                {showCatHeader && catMeta && (
                  <div className="text-[10px] font-bold uppercase tracking-wider text-gray-400 pt-1 px-0.5 leading-snug">
                    {t(catMeta.key, catMeta.fallback)}
                  </div>
                )}

                <div
                  data-testid="quickbelt-item-card"
                  className="rounded-xl p-3 bg-gray-500/10 border border-fantasy-border/30 space-y-2"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-1.5 flex-wrap">
                        <span
                          data-testid="quickbelt-item-name"
                          className="text-xs font-bold text-gray-100 leading-snug break-words"
                        >
                          {item.name}
                        </span>
                        {Number(item.count || 1) > 1 && (
                          <span className="text-[10px] font-mono font-bold px-1.5 py-0.5 rounded bg-fantasy-accent/20 text-fantasy-accent border border-fantasy-accent/35">
                            x{item.count}
                          </span>
                        )}
                        {item.inspect_data?.duration_label && (
                          <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-sky-500/15 text-sky-200 border border-sky-400/35">
                            {item.inspect_data.duration_label}
                          </span>
                        )}
                        {hostile && (
                          <span className="text-[10px] px-1.5 py-0.5 rounded bg-rose-500/20 text-rose-300 border border-rose-400/40 font-semibold leading-snug">
                            {t('quickbelt.hostile_tag', 'Hostile / Covert')}
                          </span>
                        )}
                      </div>
                      {cleanEffect && (
                        <p className="text-[11px] text-gray-300 mt-0.5 leading-snug break-words">
                          {cleanEffect}
                        </p>
                      )}
                    </div>

                    {canPinThisItem && (
                      <button
                        type="button"
                        onClick={() => handlePinClick(item)}
                        aria-label={
                          isPinned
                            ? t('quickbelt.unpin_item', 'Unpin from Quick-Belt')
                            : t('quickbelt.pin_item', 'Pin to Quick-Belt')
                        }
                        title={
                          isPinned
                            ? t('quickbelt.unpin_item', 'Unpin from Quick-Belt')
                            : t('quickbelt.pin_item', 'Pin to Quick-Belt')
                        }
                        className={`p-1.5 rounded-lg border text-xs transition-colors shrink-0 ${
                          isPinned
                            ? 'bg-fantasy-accent/20 border-fantasy-accent/60 text-fantasy-accent hover:bg-fantasy-accent/30'
                            : 'bg-white/5 border-fantasy-border/35 text-gray-400 hover:text-gray-200 hover:bg-white/10'
                        }`}
                      >
                        {isPinned ? <PinOff size={12} /> : <Pin size={12} />}
                      </button>
                    )}
                  </div>

                  {showHostileWarn && (
                    <div className="rounded-lg px-2.5 py-1.5 bg-amber-500/15 border border-amber-400/35 text-[11px] text-amber-200 flex items-center gap-1.5">
                      <AlertTriangle size={12} className="shrink-0 text-amber-300" />
                      <span className="leading-snug">
                        {t(
                          'quickbelt.hostile_warning',
                          'Covert/hostile item: triggers an AGI/CHA check on NPCs; failure damages affinity & spikes detection.'
                        )}
                      </span>
                    </div>
                  )}

                  <div className="flex flex-wrap items-center justify-end gap-2 pt-1">
                    {canQuickUse && (
                      <MotionButton
                        type="button"
                        disabled={Boolean(busyItemId) || processing}
                        onClick={() => handleQuickUseClick(item)}
                        className="px-3 py-1.5 rounded-lg bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-400/45 text-emerald-200 text-xs font-semibold flex items-center gap-1.5 leading-snug disabled:opacity-40"
                      >
                        {isBusy ? (
                          <Loader2 size={12} className="animate-spin" />
                        ) : (
                          <Zap size={12} />
                        )}
                        <span>{t('quickbelt.quick_use', 'Quick Use (0 Turns)')}</span>
                      </MotionButton>
                    )}
                    {canShare && !inCombat && (
                      <MotionButton
                        type="button"
                        disabled={Boolean(busyItemId) || processing || !onAction}
                        onClick={() => handleShareClick(item)}
                        title={t(
                          'inventory.share_tooltip',
                          'Share a meal or drink in a 1-turn story scene'
                        )}
                        className="px-3 py-1.5 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/30 border border-cyan-400/45 text-cyan-200 text-xs font-semibold flex items-center gap-1.5 leading-snug disabled:opacity-40"
                      >
                        <HeartHandshake size={12} />
                        <span>{t('quickbelt.share_btn', 'Share')}</span>
                      </MotionButton>
                    )}
                    {canGift && !inCombat && (
                      <MotionButton
                        type="button"
                        disabled={Boolean(busyItemId) || processing || !onAction}
                        onClick={() => handleGiftClick(item)}
                        className="px-3 py-1.5 rounded-lg bg-amber-500/20 hover:bg-amber-500/30 border border-amber-400/45 text-amber-200 text-xs font-semibold flex items-center gap-1.5 leading-snug disabled:opacity-40"
                      >
                        <Gift size={12} />
                        <span>{t('quickbelt.gift_btn', 'Gift')}</span>
                      </MotionButton>
                    )}
                    {canTurnUse && (
                      <MotionButton
                        type="button"
                        disabled={Boolean(busyItemId) || processing || !onAction}
                        onClick={() => handleStoryUseClick(item, mode)}
                        className="px-3 py-1.5 rounded-lg bg-fantasy-accent/20 hover:bg-fantasy-accent/30 border border-fantasy-accent/50 text-fantasy-accent text-xs font-semibold flex items-center gap-1.5 leading-snug disabled:opacity-40"
                      >
                        <Sparkles size={12} />
                        <span>
                          {inCombat
                            ? t('quickbelt.combat_quick_use_btn', 'Use (+100 INIT)')
                            : t('quickbelt.use_in_story', 'Use in Story (1 Turn)')}
                        </span>
                      </MotionButton>
                    )}
                  </div>
                </div>
              </div>
            );
          })
        )}
      </div>
    </AcrylicModal>
  );
};

export default QuickBeltPopover;

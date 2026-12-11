import { useEffect, useState, useMemo } from 'react';
import { useTranslation } from 'react-i18next';
import {
  Shield, Sword, Sparkles, Trash2, BookOpen,
  Camera, Video, Package, Check, X, HardHat, Footprints, User, Users, Skull, AlertTriangle, FlaskConical, Zap
} from 'lucide-react';
import CurrencyBadge from '../../Common/CurrencyBadge';
import {
  getAllowedUseActions,
  isHostileConsumable,
  isUsableConsumable,
} from '../../../utils/consumables';
import { groupInventoryItems, isAnomalousNpc, normalizeActorName } from '../../../utils/sceneTargets';

const SLOT_ICONS = {
  Weapon: Sword,
  Shield: Shield,
  Armor: Shield,
  Head: HardHat,
  Top: Shield,
  Bottom: Shield,
  Gloves: Sparkles,
  Shoes: Footprints,
  'Accessory 1': Sparkles,
  'Accessory 2': Sparkles,
  'Accessory 3': Sparkles,
  'Accessory 4': Sparkles,
};

const getItemCategory = (item) => {
  if (item?.inspect_data?.category) {
    return item.inspect_data.category;
  }
  const type = (item.type || item.item_type || '').toLowerCase();
  if (item.is_key_item || type.includes('quest') || type.includes('key') || type.includes('token')) return 'Quest';
  if (type.includes('digital') || type.includes('photo') || type.includes('video')) return 'Digital';
  if (type.includes('potion') || type.includes('consumable') || type.includes('scroll') || type.includes('food') || type.includes('drink') || type.includes('spellbook')) return 'Usables';
  const slots = Array.isArray(item.valid_slots) ? item.valid_slots : [];
  if (slots.includes('Weapon') || type.includes('weapon')) return 'Weapons';
  if (slots.some((s) => ['Armor', 'Shield', 'Head', 'Gloves', 'Shoes', 'Top', 'Bottom'].includes(s)) || type.includes('armor') || type.includes('shield') || type.includes('helm') || type.includes('boot')) return 'Armor';
  return 'Misc';
};

const SEASONAL_BADGE_TONE_CLASSES = {
  sky: 'bg-sky-950/75 text-sky-200 border-sky-700/60',
  cyan: 'bg-cyan-950/75 text-cyan-200 border-cyan-700/60',
  emerald: 'bg-emerald-950/75 text-emerald-200 border-emerald-700/60',
  amber: 'bg-amber-950/75 text-amber-200 border-amber-700/60',
  teal: 'bg-teal-950/75 text-teal-200 border-teal-700/60',
  violet: 'bg-violet-950/75 text-violet-200 border-violet-700/60',
  rose: 'bg-rose-950/75 text-rose-200 border-rose-700/60',
  pink: 'bg-pink-950/75 text-pink-200 border-pink-700/60',
  purple: 'bg-purple-950/75 text-purple-200 border-purple-700/60',
};

const getInferredValidSlots = (item) => {
  if (!item || typeof item !== 'object') return [];
  if (
    !item?.equipped &&
    (item?.is_passive_pack ||
      item?.inspect_data?.is_passive_pack ||
      item?.inspect_data?.is_equippable === false)
  ) {
    return [];
  }
  if (Array.isArray(item.valid_slots) && item.valid_slots.length > 0) {
    return item.valid_slots;
  }
  if (item?.inspect_data?.is_equippable === false) {
    return [];
  }
  const targetSlot = item?.inspect_data?.target_slot;
  if (targetSlot) {
    return targetSlot.startsWith('Accessory')
      ? ['Accessory 1', 'Accessory 2', 'Accessory 3', 'Accessory 4']
      : [targetSlot];
  }
  const type = (item.type || item.item_type || '').toLowerCase();
  const nameLow = String(item.name || '').toLowerCase();
  if (type.includes('spellbook')) return [];
  if (type.includes('lingerie')) {
    return nameLow.includes('choker')
      ? ['Accessory 1', 'Accessory 2', 'Accessory 3', 'Accessory 4']
      : ['Top'];
  }
  if (type.includes('clothing') || type.includes('outerwear')) {
    return ['Top'];
  }
  if (type.includes('weapon')) return ['Weapon'];
  if (type.includes('armor')) return ['Armor'];
  if (type.includes('shield')) return ['Shield'];
  if (type.includes('helm') || type.includes('head')) return ['Head'];
  if (type.includes('boot')) return ['Shoes'];
  if (type.includes('glove')) return ['Gloves'];
  if (type.includes('top')) return ['Top'];
  if (type.includes('bottom')) return ['Bottom'];
  if (type.includes('ring') || type.includes('accessory')) {
    return ['Accessory 1', 'Accessory 2', 'Accessory 3', 'Accessory 4'];
  }
  if (/(raincoat|parka|poncho|yukata|kimono|coat|jacket|wrap)/.test(nameLow)) {
    return ['Top'];
  }
  if (/(mask|hat|hood|headwear|circlet)/.test(nameLow)) {
    return ['Head'];
  }
  return [];
};

const InventoryPanel = ({
  inventoryHook,
  onRefreshCharacter,
  onRefreshCodex,
  sessionId,
  session,
  onAction = null,
  inCombat = false,
  currentUserId = null,
  targetItemId = null,
  targetItemPulse = 0,
  onConsumeTargetItem = null,
}) => {
  const { t } = useTranslation();
  const {
    items, equipment, capacity, propertyBonusSlots = 0, usedSlots, gold,
    loading, equipItem, unequipSlot, dropItem, useItem: applyUseItem
  } = inventoryHook;

  const [activeTab, setActiveTab] = useState('backpack');
  const [filterCat, setFilterCat] = useState('All');
  const [actionInProgress, setActionInProgress] = useState(null);
  const [confirmDropId, setConfirmDropId] = useState(null);
  const [targetPickerItemId, setTargetPickerItemId] = useState(null);
  const [slotPickerItemId, setSlotPickerItemId] = useState(null);
  const [inspectedItemId, setInspectedItemId] = useState(null);
  const [useFeedback, setUseFeedback] = useState(null);

  useEffect(() => {
    if (!targetItemPulse || targetItemId === null || targetItemId === undefined) return;
    const match = (items || []).find((it) => it && String(it.id) === String(targetItemId));
    if (match?.equipped) {
      setActiveTab('gear');
    } else {
      setActiveTab('backpack');
      setFilterCat('All');
      setInspectedItemId(targetItemId);
    }
    onConsumeTargetItem?.();
  }, [targetItemPulse, targetItemId, items, onConsumeTargetItem]);

  // Extract present NPCs, companions, and nearby enemies for the inline target picker
  const partyCompanions = (session?.party_npcs || [])
    .filter((n) => !isAnomalousNpc(n))
    .map((n) => normalizeActorName(n))
    .filter(Boolean);
  const sceneNpcs = (session?.current_npcs || [])
    .filter((n) => !isAnomalousNpc(n))
    .map((n) => normalizeActorName(n))
    .filter((n) => n && !partyCompanions.includes(n));
  const nearbyEnemies = (session?.nearby_enemies || session?.monsters || [])
    .map((e) => normalizeActorName(e))
    .filter(Boolean);

  const handleEquip = async (itemId, targetSlot) => {
    setActionInProgress(itemId);
    setSlotPickerItemId(null);
    setUseFeedback(null);
    try {
      await equipItem(itemId, targetSlot);
      if (onRefreshCharacter) onRefreshCharacter();
    } catch (err) {
      setUseFeedback({ type: 'error', text: err.message || 'Failed to equip item' });
    } finally {
      setActionInProgress(null);
    }
  };

  const handleUnequip = async (slot) => {
    setActionInProgress(slot);
    setUseFeedback(null);
    try {
      await unequipSlot(slot);
      if (onRefreshCharacter) onRefreshCharacter();
    } catch (err) {
      setUseFeedback({ type: 'error', text: err.message || 'Failed to unequip slot' });
    } finally {
      setActionInProgress(null);
    }
  };

  const [selectedPickerTarget, setSelectedPickerTarget] = useState(null);

  const partyPlayers = useMemo(() => {
    const raw = Array.isArray(session?.party_members) ? session.party_members : [];
    return raw
      .filter(
        (m) =>
          m &&
          !(currentUserId !== null && currentUserId !== undefined && String(m.user_id) === String(currentUserId))
      )
      .map((m) => ({
        userId: m.user_id,
        name: String(m.name || m.char_name || m.username || `Adventurer ${m.user_id}`).trim(),
      }));
  }, [session?.party_members, currentUserId]);

  const mergedEnemies = useMemo(() => {
    const activeCombat = inCombat && Array.isArray(session?.combat_state?.enemies)
      ? session.combat_state.enemies
          .filter((e) => e && !e.defeated && Number(e.hp ?? e.max_hp ?? 1) > 0)
          .map((e) => String(e.name || '').trim())
          .filter(Boolean)
      : [];
    return Array.from(new Set([...(Array.isArray(nearbyEnemies) ? nearbyEnemies : []), ...activeCombat]));
  }, [inCombat, session?.combat_state?.enemies, nearbyEnemies]);

  const handleUse = async (itemId, targetType = 'self', targetName = 'self', targetUserId = null) => {
    if (!applyUseItem) return;
    setActionInProgress(itemId);
    setTargetPickerItemId(null);
    setSelectedPickerTarget(null);
    setUseFeedback(null);
    try {
      const res = await applyUseItem(itemId, sessionId, targetType, targetName, targetUserId);
      if (res?.message) {
        setUseFeedback({ type: 'success', text: res.message.replace(/\*\*/g, '') });
      }
      if (onRefreshCharacter) onRefreshCharacter();
      if (onRefreshCodex) onRefreshCodex();
    } catch (err) {
      setUseFeedback({ type: 'error', text: err.message || 'Could not use item' });
    } finally {
      setActionInProgress(null);
    }
  };

  const handleStoryUse = (item, targetType = 'self', targetName = 'self', targetUserId = null) => {
    if (!onAction) return;
    setTargetPickerItemId(null);
    setSelectedPickerTarget(null);
    setUseFeedback(null);
    const storyText =
      targetType === 'self'
        ? `Use ${item.name} on myself.`
        : targetType === 'monster'
          ? `Use ${item.name} against ${targetName}.`
          : `Use ${item.name} on ${targetName}.`;
    const mode = getAllowedUseActions({ item, targetType, inCombat }).mode;
    onAction({
      choice_index: null,
      intent: 'use_item',
      item_id: item.id,
      target_type: targetType,
      target_name: targetName,
      target_npc: targetType === 'npc' || targetType === 'companion' ? targetName : null,
      target_user_id: targetUserId ?? null,
      use_mode: mode,
      combat_target: targetType === 'monster' ? targetName : null,
      custom_action_text: storyText,
    });
  };

  const handleDrop = async (itemId) => {
    setActionInProgress(itemId);
    setUseFeedback(null);
    try {
      await dropItem(itemId);
      setConfirmDropId(null);
      if (onRefreshCharacter) onRefreshCharacter();
    } catch (err) {
      setUseFeedback({ type: 'error', text: err.message || 'Failed to drop item' });
    } finally {
      setActionInProgress(null);
    }
  };

  const renderSeasonalBadges = (targetItem, keyPrefix) => {
    const rawList = Array.isArray(targetItem?.seasonal_badges)
      ? targetItem.seasonal_badges
      : Array.isArray(targetItem?.inspect_data?.seasonal_badges)
        ? targetItem.inspect_data.seasonal_badges
        : [];
    if (rawList.length === 0) return null;
    const seenKeys = new Set();
    const deduped = [];
    for (const badge of rawList) {
      if (!badge || !badge.key || seenKeys.has(badge.key)) continue;
      seenKeys.add(badge.key);
      deduped.push(badge);
    }
    if (deduped.length === 0) return null;
    return (
      <div className="flex flex-wrap gap-1 mt-1">
        {deduped.map((badge) => {
          const toneCls =
            SEASONAL_BADGE_TONE_CLASSES[badge.tone] || SEASONAL_BADGE_TONE_CLASSES.amber;
          return (
            <span
              key={`${keyPrefix}-${badge.key}`}
              data-testid={`item-seasonal-badge-${badge.key}`}
              className={`text-[9.5px] px-1.5 py-0.5 rounded border font-semibold leading-snug ${toneCls}`}
            >
              {t(`inventory.seasonal_badge.${badge.key}`, badge.label || badge.key)}
            </span>
          );
        })}
      </div>
    );
  };

  const categories = ['All', 'Weapons', 'Armor', 'Usables', 'Digital', 'Quest', 'Misc'];

  const backpackItems = items.filter(it => !it.equipped);

  // Group duplicate unequipped items by name + item_type + effect
  const groupedItems = useMemo(
    () => groupInventoryItems(backpackItems),
    [backpackItems]
  );

  const filteredItems = groupedItems.filter(it => {
    if (filterCat === 'All') return true;
    return getItemCategory(it) === filterCat;
  });

  const encumbrancePct = Math.min(100, Math.round((usedSlots / Math.max(1, capacity)) * 100));
  const isNearFull = encumbrancePct >= 80;
  const isFull = encumbrancePct >= 100;

  return (
    <div className="space-y-3 min-w-0">

      {/* Top Bar: Subtabs & Gold */}
      <div className="flex items-center justify-between gap-2 border-b border-fantasy-border/35 pb-2.5">
        <div className="flex items-center gap-1">
          <button
            onClick={() => setActiveTab('backpack')}
            className={`px-2.5 py-1 rounded text-[11px] font-semibold uppercase tracking-wider transition-colors ${
              activeTab === 'backpack'
                ? 'bg-fantasy-accent/20 text-fantasy-accent border border-fantasy-accent/40'
                : 'text-gray-400 hover:text-gray-200'
            }`}
          >
            {t('inventory.backpack')} ({backpackItems.length})
          </button>
          <button
            onClick={() => setActiveTab('gear')}
            className={`px-2.5 py-1 rounded text-[11px] font-semibold uppercase tracking-wider transition-colors ${
              activeTab === 'gear'
                ? 'bg-fantasy-accent/20 text-fantasy-accent border border-fantasy-accent/40'
                : 'text-gray-400 hover:text-gray-200'
            }`}
          >
            {t('inventory.equipped_gear')}
          </button>
        </div>

        <CurrencyBadge
          amount={gold}
          scenario={session?.scenario}
          size="md"
        />
      </div>

      {/* Item Action Feedback Banner */}
      {useFeedback && (
        <div className={`p-2 rounded border text-xs flex items-start justify-between gap-2 ${
          useFeedback.type === 'error'
            ? 'bg-red-950/60 border-red-800/70 text-red-200'
            : 'bg-emerald-950/60 border-emerald-700/70 text-emerald-200'
        }`}>
          <span className="leading-relaxed whitespace-pre-line text-[11px]">{useFeedback.text}</span>
          <button onClick={() => setUseFeedback(null)} className="text-gray-400 hover:text-white shrink-0">
            <X size={12} />
          </button>
        </div>
      )}

      {/* Backpack View */}
      {activeTab === 'backpack' && (
        <div className="space-y-2">

          {/* Encumbrance Bar */}
          <div className="bg-black/40 p-2 rounded-md border border-fantasy-border/40">
            <div className="flex justify-between items-center text-xs mb-1">
              <span className="text-gray-400 font-medium flex items-center gap-1 text-[11px]">
                <Package size={12} className={isFull ? 'text-red-400' : 'text-fantasy-accent'} />
                <span>{t('inventory.capacity')}</span>
              </span>
              <span className={`font-mono font-bold text-[11px] ${isFull ? 'text-red-400' : isNearFull ? 'text-amber-400' : 'text-gray-300'}`}>
                {usedSlots} / {capacity}{propertyBonusSlots > 0 ? ` (+${propertyBonusSlots} 🏠)` : ''}
              </span>
            </div>
            <div className="h-1.5 w-full bg-black/80 rounded-full overflow-hidden border border-fantasy-border/50">
              <div
                className={`h-full transition-all duration-300 ${
                  isFull ? 'bg-red-500' : isNearFull ? 'bg-amber-500' : 'bg-fantasy-accent'
                }`}
                style={{ width: `${encumbrancePct}%` }}
              />
            </div>
          </div>

          {/* Category Filter Pills */}
          <div className="flex flex-wrap gap-1">
            {categories.map(cat => {
              const labelMap = {
                All: t('inventory.all'),
                Weapons: t('inventory.weapons'),
                Armor: t('inventory.armor'),
                Usables: t('inventory.consumables'),
                Digital: t('inventory.digital'),
                Quest: t('quests.story_quest'),
                Misc: t('inventory.misc')
              };
              return (
                <button
                  key={cat}
                  onClick={() => setFilterCat(cat)}
                  className={`px-2 py-0.5 rounded text-[10.5px] font-medium transition-colors ${
                    filterCat === cat
                      ? 'bg-fantasy-border text-fantasy-accent border border-fantasy-accent/50'
                      : 'bg-black/40 text-gray-400 hover:text-gray-200 border border-fantasy-border/30'
                  }`}
                >
                  {labelMap[cat] || cat}
                </button>
              );
            })}
          </div>

          {/* Items List */}
          <div className="divide-y divide-fantasy-border/30">
            {loading && items.length === 0 ? (
              <p className="text-xs text-gray-500 italic text-center py-6">{t('inventory.checking_pack')}</p>
            ) : filteredItems.length === 0 ? (
              <div className="text-center py-8 text-gray-400">
                <Package size={24} className="mx-auto mb-1.5 opacity-40" />
                <p className="text-xs">{t('inventory.no_items')}</p>
              </div>
            ) : (
              filteredItems.map(item => {
                const category = getItemCategory(item);
                const validSlots = getInferredValidSlots(item);
                const isSpellbook = (item.item_type || '').toLowerCase() === 'spellbook' || (item.name || '').toLowerCase().match(/^(spellbook|grimoire|tome):/);
                const isDigital = category === 'Digital';
                const isKeyItem = Boolean(item.is_key_item || category === 'Quest');
                const isPactLocked = Boolean(item.is_pact_locked);
                const isDirectOnly = isSpellbook || isDigital;
                const usable = isDirectOnly || isUsableConsumable(item);
                const isBusy = actionInProgress === item.id;
                const showTargetPicker = targetPickerItemId === item.id;
                const showSlotPicker = slotPickerItemId === item.id;
                const isInspected = inspectedItemId === item.id;
                const cleanEffect = item.clean_effect !== undefined ? item.clean_effect : (item.effect && !item.effect.startsWith('[') ? item.effect : '');
                const inspectData = item.inspect_data || {};
                const rawStatDeltas = inspectData.stat_deltas || inspectData.comparison || inspectData.vs_equipped || {};
                const statDeltaRows = Array.isArray(rawStatDeltas)
                  ? rawStatDeltas
                      .map((row) => ({
                        key: row.label || row.stat || 'STAT',
                        num: Number(row.delta),
                        display: row.new && row.current ? `${row.current} → ${row.new}` : null,
                      }))
                      .filter((r) => !Number.isNaN(r.num) && r.num !== 0)
                  : Object.entries(rawStatDeltas)
                      .map(([statName, deltaVal]) => ({
                        key: statName,
                        num: Number(deltaVal),
                        display: null,
                      }))
                      .filter((r) => !Number.isNaN(r.num) && r.num !== 0);

                return (
                  <div
                    key={item.id}
                    className="py-2.5 space-y-2"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-1.5 flex-wrap">
                          {isDigital ? (
                            (item.name || '').toLowerCase().includes('video')
                              ? <Video size={13} className="text-cyan-400 shrink-0" />
                              : <Camera size={13} className="text-pink-400 shrink-0" />
                          ) : isSpellbook ? (
                            <BookOpen size={13} className="text-indigo-400 shrink-0" />
                          ) : category === 'Weapons' ? (
                            <Sword size={13} className="text-amber-400 shrink-0" />
                          ) : category === 'Armor' ? (
                            <Shield size={13} className="text-blue-400 shrink-0" />
                          ) : (
                            <Sparkles size={13} className="text-purple-400 shrink-0" />
                          )}
                          <span className="font-medium text-xs text-gray-200 truncate">{item.name}</span>
                          {item.count > 1 && (
                            <span className="text-[10px] font-mono font-bold px-1.5 py-0.5 bg-fantasy-accent/20 text-fantasy-accent rounded border border-fantasy-accent/40">
                              x{item.count}
                            </span>
                          )}
                          {item.count > 1 && ['potion', 'food', 'drink', 'consumable'].includes((item.item_type || item.type || '').toLowerCase()) && (item.slot_cost ?? 1) > 0 && (
                            <span className="text-[9px] font-mono px-1 py-0.5 bg-emerald-950/70 text-emerald-300 rounded border border-emerald-800/60" title={t('inventory.stack_tooltip', 'Consumables stack up to 5 per slot')}>
                              {Math.ceil(item.count / 5) * (item.slot_cost ?? 1)} slot{Math.ceil(item.count / 5) * (item.slot_cost ?? 1) > 1 ? 's' : ''}
                            </span>
                          )}
                          {isKeyItem && (
                            <span className="text-[9px] px-1.5 py-0.5 bg-amber-950/80 text-amber-300 rounded border border-amber-700/60 font-bold flex items-center gap-0.5">
                              🔒 {t('inventory.key_item')}
                            </span>
                          )}
                          {isPactLocked && (
                            <span className="text-[9px] px-1.5 py-0.5 bg-rose-950/85 text-rose-200 rounded border border-rose-600/60 font-bold flex items-center gap-0.5" title={t('contracts.pact_bound_locked', 'Bound to an active Entity Contract — sever the covenant to remove.')}>
                              🩸 {t('contracts.pact_bound', 'Pact-Bound')}
                            </span>
                          )}
                          {item.slot_cost === 0 && (
                            <span className="text-[9px] px-1 py-0.5 bg-cyan-950 text-cyan-300 rounded border border-cyan-800">
                              0-Slot
                            </span>
                          )}
                        </div>

                        {cleanEffect && (
                          <p className="text-[11px] text-gray-400 mt-0.5 truncate">{cleanEffect}</p>
                        )}
                        {renderSeasonalBadges(item, `bp-${item.id}`)}
                      </div>

                      {/* Item Actions */}
                      <div className="flex items-center gap-1 shrink-0">
                        <button
                          type="button"
                          onClick={() => setInspectedItemId(isInspected ? null : item.id)}
                          className={`px-1.5 py-1 rounded text-[10px] font-bold border transition-colors ${
                            isInspected
                              ? 'bg-cyan-950/70 text-cyan-200 border-cyan-600/60'
                              : 'bg-black/60 hover:bg-neutral-800 text-gray-400 hover:text-gray-200 border-fantasy-border/60'
                          }`}
                          title={t('inventory.inspect_tooltip', 'Inspect Item Details & Stat Comparison')}
                        >
                          🔍 {t('inventory.inspect')}
                        </button>

                        {usable && (
                          <button
                            onClick={() => {
                              if (isDirectOnly) {
                                handleUse(item.id, 'self', 'self');
                              } else {
                                setTargetPickerItemId(showTargetPicker ? null : item.id);
                              }
                            }}
                            disabled={isBusy}
                            className="px-2 py-1 bg-emerald-900/40 hover:bg-emerald-800/60 text-emerald-300 border border-emerald-700/50 rounded text-[10px] font-bold uppercase transition-colors disabled:opacity-50"
                            title={isSpellbook ? 'Study Spellbook' : isDigital ? 'Inspect Media' : 'Use or Gift Item'}
                          >
                            {isBusy ? '...' : isSpellbook ? t('inventory.study') : isDigital ? t('inventory.view') : t('inventory.use')}
                          </button>
                        )}

                        {validSlots.length > 0 && (
                          <button
                            onClick={() => {
                              if (validSlots.length === 1) {
                                handleEquip(item.id, validSlots[0]);
                              } else {
                                setSlotPickerItemId(showSlotPicker ? null : item.id);
                              }
                            }}
                            disabled={isBusy}
                            className="px-2 py-1 bg-fantasy-accent/15 hover:bg-fantasy-accent/25 text-fantasy-accent border border-fantasy-accent/40 rounded text-[10px] font-bold uppercase transition-colors disabled:opacity-50"
                            title={validSlots.length === 1 ? `Equip into ${validSlots[0]}` : 'Choose Equipment Slot'}
                          >
                            {isBusy ? '...' : t('inventory.equip')}
                          </button>
                        )}

                        {/* Drop Button / Confirmation (Disabled on Key Items & Pact-Bound Gear) */}
                        {!isKeyItem && !isPactLocked && (
                          confirmDropId === item.id ? (
                            <div className="flex items-center gap-0.5">
                              <button
                                onClick={() => handleDrop(item.id)}
                                disabled={isBusy}
                                className="p-1 bg-red-900/60 hover:bg-red-800 text-red-300 rounded"
                                title={t('inventory.confirm_drop', 'Confirm Drop')}
                              >
                                <Check size={12} />
                              </button>
                              <button
                                onClick={() => setConfirmDropId(null)}
                                className="p-1 bg-gray-800 hover:bg-gray-700 text-gray-300 rounded"
                                title={t('inventory.cancel_drop', 'Cancel')}
                              >
                                <X size={12} />
                              </button>
                            </div>
                          ) : (
                            <button
                              onClick={() => setConfirmDropId(item.id)}
                              className="p-1 text-gray-500 hover:text-red-400 transition-colors"
                              title={t('inventory.drop_item', 'Drop Item')}
                            >
                              <Trash2 size={12} />
                            </button>
                          )
                        )}
                      </div>
                    </div>

                    {/* Multi-Slot Equip Picker Pills */}
                    {showSlotPicker && validSlots.length > 1 && (
                      <div className="pt-2 border-t border-fantasy-border/50 flex flex-wrap gap-1.5 items-center bg-black/40 p-2 rounded">
                        <span className="text-[10px] uppercase tracking-wider text-gray-400 font-bold mr-1">{t('inventory.equip_slot')}</span>
                        {validSlots.map((slotName) => (
                          <button
                            key={slotName}
                            type="button"
                            onClick={() => handleEquip(item.id, slotName)}
                            className="px-2 py-0.5 rounded bg-fantasy-accent/20 hover:bg-fantasy-accent/35 text-fantasy-accent border border-fantasy-accent/50 text-[10px] font-bold transition-colors"
                          >
                            {t('inventory.' + slotName.toLowerCase().replace(/[\s-]+/g, '_'), slotName)}
                          </button>
                        ))}
                      </div>
                    )}

                    {/* Inline Inspector Drawer */}
                    {isInspected && (
                      <div className="pt-2 border-t border-fantasy-border/50 bg-black/60 p-2.5 rounded space-y-2 text-[11px]">
                        <div className="flex items-center justify-between text-gray-300">
                          <span className="font-bold text-cyan-300 uppercase text-[10px] tracking-wider">
                            🔍 {t('inventory.item_inspector')} — {item.item_type || category}
                          </span>
                          {inspectData.slot && (
                            <span className="text-[10px] font-mono text-gray-400">Slot: {inspectData.slot}</span>
                          )}
                        </div>

                        {inspectData.stats_summary ? (
                          <p className="text-gray-200 font-mono text-[11px] bg-black/50 p-1.5 rounded border border-fantasy-border/40">
                            {inspectData.stats_summary}
                          </p>
                        ) : cleanEffect ? (
                          <p className="text-gray-300">{cleanEffect}</p>
                        ) : (
                          <p className="text-gray-500 italic">{t('inventory.no_stat_mods')}</p>
                        )}
                        {renderSeasonalBadges(item, `insp-${item.id}`)}

                        {isSpellbook && inspectData.arcane_compatible === false && (
                          <div className="p-1.5 rounded bg-amber-950/60 border border-amber-700/60 text-amber-200 text-[10px]">
                            ⚠️ Your class archetype is not naturally attuned to arcane spellcraft (higher INT required).
                          </div>
                        )}

                        {/* 🔄 vs Equipped Stat Delta Comparison Table */}
                        {statDeltaRows.length > 0 && (
                          <div className="space-y-1 pt-1">
                            <span className="text-[10px] font-bold uppercase tracking-wider text-gray-400 block">
                              🔄 {t('inventory.vs_equipped')}
                            </span>
                            <div className="grid grid-cols-2 sm:grid-cols-3 gap-1">
                              {statDeltaRows.map(({ key: statName, num, display }) => {
                                const isUp = num > 0;
                                return (
                                  <div
                                    key={statName}
                                    className={`px-2 py-1 rounded border font-mono text-[10px] flex items-center justify-between gap-1 ${
                                      isUp
                                        ? 'bg-emerald-950/50 border-emerald-700/50 text-emerald-300'
                                        : 'bg-red-950/50 border-red-800/50 text-red-300'
                                    }`}
                                    title={display || undefined}
                                  >
                                    <span className="uppercase leading-tight break-words">{statName}</span>
                                    <span className="font-bold shrink-0">
                                      {isUp ? `🔺 +${num}` : `🔻 ${num}`}
                                    </span>
                                  </div>
                                );
                              })}
                            </div>
                          </div>
                        )}
                      </div>
                    )}

                    {/* Inline Contextual Target Picker Popover */}
                    {showTargetPicker && (() => {
                      const pickerTargets = [
                        {
                          key: 'self:self',
                          type: 'self',
                          name: 'self',
                          label: t('inventory.target_yourself'),
                          userId: currentUserId ?? null,
                        },
                        ...partyPlayers.map((p) => ({
                          key: `player:${p.userId}`,
                          type: 'player',
                          name: p.name,
                          label: `${p.name} (${t('inventory.target_party')})`,
                          userId: p.userId,
                        })),
                        ...partyCompanions.map((name) => ({
                          key: `companion:${name}`,
                          type: 'companion',
                          name,
                          label: `${name} (${t('inventory.target_party')})`,
                          userId: null,
                        })),
                        ...sceneNpcs.map((name) => ({
                          key: `npc:${name}`,
                          type: 'npc',
                          name,
                          label: name,
                          userId: null,
                        })),
                        ...mergedEnemies.map((name) => ({
                          key: `monster:${name}`,
                          type: 'monster',
                          name,
                          label: name,
                          userId: null,
                        })),
                      ];

                      const activeTarget =
                        (selectedPickerTarget?.itemId === item.id &&
                          pickerTargets.find((tgt) => tgt.key === selectedPickerTarget.key)) ||
                        pickerTargets[0];

                      const { canQuickUse, canTurnUse } = getAllowedUseActions({
                        item,
                        targetType: activeTarget.type,
                        inCombat,
                      });
                      const showHostileWarn =
                        isHostileConsumable(item) && activeTarget.type === 'npc';

                      return (
                        <div className="pt-2 border-t border-fantasy-border/50 space-y-2 bg-black/40 p-2 rounded">
                          <div className="flex flex-wrap gap-1 items-center">
                            <span className="text-[10px] uppercase tracking-wider text-gray-400 font-bold mr-1">
                              {t('inventory.target')}
                            </span>
                            {pickerTargets.map((tgt) => {
                              const isSelected = activeTarget.key === tgt.key;
                              return (
                                <button
                                  key={tgt.key}
                                  type="button"
                                  onClick={() =>
                                    setSelectedPickerTarget({ itemId: item.id, key: tgt.key })
                                  }
                                  className={`flex items-center gap-1 px-2 py-0.5 rounded border text-[10px] font-semibold transition-colors ${
                                    isSelected
                                      ? 'bg-fantasy-accent/25 border-fantasy-accent text-fantasy-accent'
                                      : tgt.type === 'monster'
                                        ? 'bg-red-950/40 hover:bg-red-900/60 border-red-800/50 text-red-200'
                                        : tgt.type === 'npc'
                                          ? 'bg-amber-950/40 hover:bg-amber-900/60 border-amber-800/50 text-amber-200'
                                          : tgt.type === 'player' || tgt.type === 'companion'
                                            ? 'bg-cyan-950/40 hover:bg-cyan-900/60 border-cyan-800/50 text-cyan-200'
                                            : 'bg-emerald-950/40 hover:bg-emerald-900/60 border-emerald-800/50 text-emerald-200'
                                  }`}
                                >
                                  {tgt.type === 'self' && <User size={10} />}
                                  {(tgt.type === 'player' || tgt.type === 'companion') && <Users size={10} />}
                                  {tgt.type === 'monster' && <Skull size={10} />}
                                  <span>{tgt.label}</span>
                                </button>
                              );
                            })}
                          </div>

                          {showHostileWarn && (
                            <div className="rounded px-2 py-1 bg-amber-500/15 border border-amber-400/35 text-[10px] text-amber-200 flex items-center gap-1">
                              <AlertTriangle size={11} className="shrink-0 text-amber-300" />
                              <span>
                                {t(
                                  'quickbelt.hostile_warning',
                                  'Covert/hostile item: triggers an AGI/CHA check on NPCs; failure damages affinity & spikes detection.'
                                )}
                              </span>
                            </div>
                          )}

                          <div className="flex flex-wrap items-center justify-end gap-1.5">
                            {canQuickUse && (
                              <button
                                type="button"
                                disabled={isBusy}
                                onClick={() =>
                                  handleUse(
                                    item.id,
                                    activeTarget.type,
                                    activeTarget.name,
                                    activeTarget.userId
                                  )
                                }
                                className="flex items-center gap-1 px-2.5 py-1 rounded bg-emerald-900/60 hover:bg-emerald-800 border border-emerald-500/50 text-emerald-200 text-[10px] font-bold disabled:opacity-40"
                              >
                                <Zap size={10} />
                                <span>{t('quickbelt.quick_use', 'Quick Use (0 Turns)')}</span>
                              </button>
                            )}
                            {canTurnUse && onAction && (
                              <button
                                type="button"
                                disabled={isBusy}
                                onClick={() =>
                                  handleStoryUse(
                                    item,
                                    activeTarget.type,
                                    activeTarget.name,
                                    activeTarget.userId
                                  )
                                }
                                className="flex items-center gap-1 px-2.5 py-1 rounded bg-fantasy-accent/20 hover:bg-fantasy-accent/35 border border-fantasy-accent/55 text-fantasy-accent text-[10px] font-bold disabled:opacity-40"
                              >
                                <FlaskConical size={10} />
                                <span>{t('quickbelt.use_in_story', 'Use in Story (1 Turn)')}</span>
                              </button>
                            )}
                          </div>
                        </div>
                      );
                    })()}
                  </div>
                );
              })
            )}
          </div>
        </div>
      )}

      {/* Equipped Gear View */}
      {activeTab === 'gear' && (
        <div className="divide-y divide-fantasy-border/30">
          {Object.entries(equipment || {}).map(([slot, equippedItem]) => {
            const Icon = SLOT_ICONS[slot] || Shield;
            const isBusy = actionInProgress === slot;
            const eqCleanEffect = equippedItem?.clean_effect !== undefined ? equippedItem.clean_effect : equippedItem?.effect;

            return (
              <div
                key={slot}
                className="py-2.5 flex items-center justify-between gap-2"
              >
                <div className="flex items-center gap-2.5 min-w-0">
                  <div className={`w-8 h-8 rounded border flex items-center justify-center shrink-0 ${
                    equippedItem
                      ? 'bg-fantasy-dark border-fantasy-accent/50 text-fantasy-accent'
                      : 'bg-black/60 border-fantasy-border/40 text-gray-600'
                  }`}>
                    <Icon size={16} />
                  </div>
                  <div className="min-w-0">
                    <span className="text-[10px] uppercase font-bold text-gray-500 tracking-wider block">{t('inventory.' + slot.toLowerCase().replace(/[\s-]+/g, '_'), slot)}</span>
                    {equippedItem ? (
                      <div>
                        <div className="flex items-center gap-1.5 flex-wrap">
                          <span className="text-xs font-semibold text-gray-200 truncate">{equippedItem.name}</span>
                          {equippedItem.is_pact_locked && (
                            <span className="text-[9px] px-1.5 py-0.5 bg-rose-950/85 text-rose-200 rounded border border-rose-600/60 font-bold">
                              🩸 {t('contracts.pact_bound', 'Pact-Bound')}
                            </span>
                          )}
                        </div>
                        {eqCleanEffect && (
                          <span className="text-[10px] text-gray-400 block truncate">{eqCleanEffect}</span>
                        )}
                        {renderSeasonalBadges(equippedItem, `eq-${slot}`)}
                      </div>
                    ) : (
                      <span className="text-xs text-gray-600 italic">{t('inventory.empty_slot')}</span>
                    )}
                  </div>
                </div>

                {equippedItem && (
                  equippedItem.is_pact_locked ? (
                    <span
                      className="px-2 py-1 bg-rose-950/50 text-rose-300 border border-rose-800/60 rounded text-[10px] font-bold uppercase shrink-0 cursor-not-allowed"
                      title={t('contracts.pact_bound_locked', 'Bound to an active Entity Contract — sever the covenant to remove.')}
                    >
                      🔒 {t('contracts.pact_bound', 'Pact-Bound')}
                    </span>
                  ) : (
                    <button
                      onClick={() => handleUnequip(slot)}
                      disabled={isBusy}
                      className="px-2 py-1 bg-black/60 hover:bg-red-950/40 text-gray-400 hover:text-red-300 border border-fantasy-border hover:border-red-800/60 rounded text-[10px] font-bold uppercase transition-colors shrink-0 disabled:opacity-50"
                    >
                      {isBusy ? '...' : t('inventory.unequip')}
                    </button>
                  )
                )}
              </div>
            );
          })}
        </div>
      )}

    </div>
  );
};

export default InventoryPanel;

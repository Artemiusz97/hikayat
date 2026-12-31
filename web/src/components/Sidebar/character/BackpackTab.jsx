import { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  AlertTriangle,
  ArrowLeftRight,
  BookOpen,
  Camera,
  Check,
  FlaskConical,
  Gift,
  HeartHandshake,
  Package,
  Shield,
  Skull,
  Sparkles,
  Sword,
  Trash2,
  User,
  Users,
  Video,
  X,
  Zap,
} from 'lucide-react';
import {
  getAllowedUseActions,
  getConsumableSubCategory,
  isHostileConsumable,
  isUsableConsumable,
} from '../../../utils/consumables';
import { isMagicEnabledScenario } from '../../../utils/equipmentLabels';
import { groupInventoryItems, isAnomalousNpc, normalizeActorName } from '../../../utils/sceneTargets';
import {
  SEASONAL_BADGE_TONE_CLASSES,
  getCleanEffect,
  getDisplacedPreview,
  getItemCategory,
  getSeasonalBadgesList,
  getSlotLabel,
  getStatDeltaRows,
  resolveSmartEquipPlan,
} from './equipmentHelpers';

const STACKABLE_DISPLAY_TYPES = new Set([
  'potion',
  'food',
  'drink',
  'consumable',
  'throwable',
  'remedy',
  'elixir',
]);

const BackpackTab = ({
  items = [],
  equipment = {},
  slotStates = {},
  visibleSlots = [],
  capacity = 10,
  propertyBonusSlots = 0,
  usedSlots = 0,
  isOverCapacity = false,
  loading = false,
  session = null,
  inCombat = false,
  currentUserId = null,
  magicEnabled = undefined,
  onAction = null,
  actionInProgress = null,
  inspectedItemId = null,
  onToggleInspect,
  onEquip,
  onUse,
  onStoryUse,
  onShare,
  onGift,
  onDrop,
}) => {
  const { t } = useTranslation();
  const [filterCat, setFilterCat] = useState('All');
  const [usableSubFilter, setUsableSubFilter] = useState('all');
  const [confirmDropId, setConfirmDropId] = useState(null);
  const [targetPickerItemId, setTargetPickerItemId] = useState(null);
  const [slotPickerItemId, setSlotPickerItemId] = useState(null);
  const [selectedPickerTarget, setSelectedPickerTarget] = useState(null);

  const effectiveMagicEnabled =
    typeof magicEnabled === 'boolean'
      ? magicEnabled
      : isMagicEnabledScenario(session?.scenario);

  const undergarmentsEnabled =
    visibleSlots.includes('Bra') || visibleSlots.includes('Underwear');

  const categories = useMemo(
    () => [
      'All',
      'Weapons',
      'Armor',
      'Clothing',
      'Accessories',
      ...(undergarmentsEnabled ? ['Undergarments'] : []),
      'Usables',
      'Digital',
      'Quest',
      'Misc',
    ],
    [undergarmentsEnabled]
  );

  const categoryLabels = {
    All: t('inventory.all', 'All Items'),
    Weapons: t('inventory.weapons', 'Weapons'),
    Armor: t('inventory.armor', 'Armor'),
    Clothing: t('inventory.cat_clothing', 'Clothing'),
    Accessories: t('inventory.cat_accessories', 'Accessories'),
    Undergarments: t('inventory.cat_undergarments', 'Undergarments'),
    Usables: t('inventory.consumables', 'Consumables'),
    Digital: t('inventory.digital', 'Digital'),
    Quest: t('quests.story_quest', 'Story Quest'),
    Misc: t('inventory.misc', 'Misc'),
  };

  const usableSubFilters = useMemo(
    () => [
      { id: 'all', label: t('inventory.subfilter_all', 'All Usables') },
      {
        id: 'potions_tactical',
        label: t('inventory.subfilter_potions_tactical', 'Potions & Tactical'),
      },
      { id: 'food_drinks', label: t('inventory.subfilter_food_drinks', 'Food & Drinks') },
      ...(effectiveMagicEnabled
        ? [{ id: 'spellbooks', label: t('inventory.subfilter_spellbooks', 'Spellbooks') }]
        : []),
    ],
    [effectiveMagicEnabled, t]
  );

  const activeUsableSubFilter =
    !effectiveMagicEnabled && usableSubFilter === 'spellbooks' ? 'all' : usableSubFilter;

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

  const partyPlayers = [];

  const mergedEnemies = useMemo(() => {
    const activeCombat =
      inCombat && Array.isArray(session?.combat_state?.enemies)
        ? session.combat_state.enemies
            .filter((e) => e && !e.defeated && Number(e.hp ?? e.max_hp ?? 1) > 0)
            .map((e) => String(e.name || '').trim())
            .filter(Boolean)
        : [];
    return Array.from(
      new Set([...(Array.isArray(nearbyEnemies) ? nearbyEnemies : []), ...activeCombat])
    );
  }, [inCombat, session?.combat_state?.enemies, nearbyEnemies]);

  const backpackItems = useMemo(() => (items || []).filter((it) => !it?.equipped), [items]);
  const groupedItems = useMemo(() => groupInventoryItems(backpackItems), [backpackItems]);
  const filteredItems = useMemo(() => {
    if (filterCat === 'All') return groupedItems;
    if (filterCat === 'Usables') {
      const usables = groupedItems.filter(
        (it) => getItemCategory(it) === 'Usables' || isUsableConsumable(it)
      );
      if (activeUsableSubFilter === 'all') return usables;
      return usables.filter((it) => getConsumableSubCategory(it) === activeUsableSubFilter);
    }
    return groupedItems.filter((it) => getItemCategory(it) === filterCat);
  }, [groupedItems, filterCat, activeUsableSubFilter]);

  const encumbrancePct = Math.min(100, Math.round((usedSlots / Math.max(1, capacity)) * 100));
  const isOverCap = Boolean(isOverCapacity || usedSlots > capacity);
  const isNearFull = encumbrancePct >= 80;
  const isFull = isOverCap || encumbrancePct >= 100;

  const dispatchShareAction = (item, target) => {
    if (onShare) {
      onShare(item, target.type, target.name, target.userId);
      return;
    }
    onAction?.({
      choice_index: null,
      intent: 'share_consumable',
      item_id: item.id,
      target_type: target.type,
      target_name: target.name,
      target_npc: target.type === 'npc' || target.type === 'companion' ? target.name : null,
      target_user_id: target.userId ?? null,
      custom_action_text: `Share ${item.name} with ${target.name}.`,
    });
  };

  const dispatchGiftAction = (item, target) => {
    if (onGift) {
      onGift(item, target.type, target.name, target.userId);
      return;
    }
    onAction?.({
      choice_index: null,
      intent: 'gift_offer',
      item_id: item.id,
      target_type: target.type,
      target_name: target.name,
      target_npc: target.type === 'npc' || target.type === 'companion' ? target.name : null,
      target_user_id: target.userId ?? null,
      custom_action_text: `Offer and give ${item.name} to ${target.name}.`,
    });
  };

  return (
    <div className="space-y-2 min-w-0">
      {/* Encumbrance Bar */}
      <div className="bg-black/40 p-2 rounded-md border border-fantasy-border/40 space-y-1.5">
        <div className="flex justify-between items-center text-xs">
          <span className="text-gray-300 font-medium flex items-center gap-1 text-[11px] leading-snug">
            <Package size={12} className={isFull ? 'text-red-300' : 'text-fantasy-accent'} aria-hidden="true" />
            <span>{t('inventory.capacity')}</span>
          </span>
          <span
            className={`font-mono font-bold text-[11px] ${
              isFull ? 'text-red-300' : isNearFull ? 'text-amber-300' : 'text-gray-200'
            }`}
          >
            {usedSlots} / {capacity}
            {propertyBonusSlots > 0 ? ` (+${propertyBonusSlots} 🏠)` : ''}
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
        {isOverCap && (
          <div
            data-testid="backpack-over-capacity-alert"
            role="alert"
            className="flex items-start gap-1.5 pt-1 text-xs text-red-200 leading-snug break-words"
          >
            <AlertTriangle size={12} className="text-red-300 shrink-0 mt-0.5" aria-hidden="true" />
            <span>
              {t('inventory.over_capacity_notice', {
                excess: Math.max(1, usedSlots - capacity),
                defaultValue: `Overencumbered (+${Math.max(1, usedSlots - capacity)}): -15 EVA, -15 INIT, -10% AGI checks. New pickups and purchases are blocked until space is freed.`,
              })}
            </span>
          </div>
        )}
      </div>

      {/* Category Filter Pills */}
      <div className="flex flex-wrap gap-1">
        {categories.map((cat) => (
          <button
            key={cat}
            type="button"
            onClick={() => setFilterCat(cat)}
            className={`px-2 py-0.5 rounded text-[10.5px] font-medium leading-snug transition-colors ${
              filterCat === cat
                ? 'bg-fantasy-border text-fantasy-accent border border-fantasy-accent/50'
                : 'bg-black/40 text-gray-400 hover:text-gray-200 border border-fantasy-border/30'
            }`}
          >
            {categoryLabels[cat] || cat}
          </button>
        ))}
      </div>

      {/* Usables Sub-Filter Pills */}
      {filterCat === 'Usables' && (
        <div
          data-testid="usables-subfilter-pills"
          className="flex flex-wrap gap-1 pt-0.5"
        >
          {usableSubFilters.map((sub) => (
            <button
              key={sub.id}
              type="button"
              onClick={() => setUsableSubFilter(sub.id)}
              className={`px-2 py-0.5 rounded text-[10px] font-semibold leading-snug transition-colors ${
                activeUsableSubFilter === sub.id
                  ? 'bg-emerald-950/70 text-emerald-200 border border-emerald-500/50'
                  : 'bg-black/30 text-gray-400 hover:text-gray-200 border border-fantasy-border/25'
              }`}
            >
              {sub.label}
            </button>
          ))}
        </div>
      )}

      {/* Items List */}
      <div className="divide-y divide-fantasy-border/30">
        {loading && items.length === 0 ? (
          <p className="text-xs text-gray-500 italic text-center py-6">
            {t('inventory.checking_pack')}
          </p>
        ) : filteredItems.length === 0 ? (
          <div className="text-center py-8 text-gray-400">
            <Package size={24} className="mx-auto mb-1.5 opacity-40" />
            <p className="text-xs">{t('inventory.no_items')}</p>
          </div>
        ) : (
          filteredItems.map((item) => {
            const category = getItemCategory(item);
            const plan = resolveSmartEquipPlan(item, { equipment, slotStates });
            const isSpellbook =
              (item.item_type || '').toLowerCase() === 'spellbook' ||
              (item.name || '').toLowerCase().match(/^(spellbook|grimoire|tome):/);
            const isDigital = category === 'Digital';
            const isKeyItem = Boolean(item.is_key_item || category === 'Quest');
            const isPactLocked = Boolean(item.is_pact_locked);
            const isDirectOnly = isSpellbook || isDigital;
            const usable = isDirectOnly || isUsableConsumable(item);
            const isBusy = actionInProgress === item.id;
            const showTargetPicker = targetPickerItemId === item.id;
            const showSlotPicker = slotPickerItemId === item.id && plan.mode === 'picker';
            const isInspected = inspectedItemId === item.id;
            const cleanEffect = getCleanEffect(item);
            const inspectData = item.inspect_data || {};
            const seasonalBadges = getSeasonalBadgesList(item);
            const statDeltaRows = getStatDeltaRows(item, null, equipment);
            const isDirectSwap =
              plan.mode === 'direct' &&
              (plan.displacedItems.length > 0 ||
                slotStates?.[plan.targetSlot]?.status === 'locked');
            const displacedNames = plan.displacedItems
              .map((entry) => entry.item?.name)
              .filter(Boolean)
              .join(', ');

            return (
              <div key={item.id} className="py-2.5 space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-1.5 flex-wrap">
                      {isDigital ? (
                        (item.name || '').toLowerCase().includes('video') ? (
                          <Video size={13} className="text-cyan-400 shrink-0" />
                        ) : (
                          <Camera size={13} className="text-pink-400 shrink-0" />
                        )
                      ) : isSpellbook ? (
                        <BookOpen size={13} className="text-indigo-400 shrink-0" />
                      ) : category === 'Weapons' ? (
                        <Sword size={13} className="text-amber-400 shrink-0" />
                      ) : category === 'Armor' ? (
                        <Shield size={13} className="text-blue-400 shrink-0" />
                      ) : (
                        <Sparkles size={13} className="text-purple-400 shrink-0" />
                      )}
                      <span
                        className="font-medium text-xs text-gray-200 leading-snug break-words"
                        title={item.name}
                      >
                        {item.name}
                      </span>
                      {item.count > 1 && (
                        <span className="text-[10px] font-mono font-bold px-1.5 py-0.5 bg-fantasy-accent/20 text-fantasy-accent rounded border border-fantasy-accent/40">
                          x{item.count}
                        </span>
                      )}
                      {item.count > 1 &&
                        STACKABLE_DISPLAY_TYPES.has(
                          (item.item_type || item.type || '').toLowerCase()
                        ) &&
                        (item.slot_cost ?? 1) > 0 && (
                          <span
                            className="text-[9px] font-mono px-1 py-0.5 bg-emerald-950/70 text-emerald-300 rounded border border-emerald-800/60"
                            title={t(
                              'inventory.stack_tooltip',
                              'Consumables stack up to 5 per slot'
                            )}
                          >
                            {Math.ceil(item.count / 5) * (item.slot_cost ?? 1)} slot
                            {Math.ceil(item.count / 5) * (item.slot_cost ?? 1) > 1 ? 's' : ''}
                          </span>
                        )}
                      {isKeyItem && (
                        <span className="text-[9px] px-1.5 py-0.5 bg-amber-950/80 text-amber-300 rounded border border-amber-700/60 font-bold flex items-center gap-0.5 leading-snug">
                          🔒 {t('inventory.key_item')}
                        </span>
                      )}
                      {isPactLocked && (
                        <span
                          className="text-[9px] px-1.5 py-0.5 bg-rose-950/85 text-rose-200 rounded border border-rose-600/60 font-bold flex items-center gap-0.5 leading-snug"
                          title={t(
                            'contracts.pact_bound_locked',
                            'Bound to an active Entity Contract — sever the covenant to remove.'
                          )}
                        >
                          🩸 {t('contracts.pact_bound', 'Pact-Bound')}
                        </span>
                      )}
                      {item.slot_cost === 0 && (
                        <span className="text-[9px] px-1 py-0.5 bg-cyan-950 text-cyan-300 rounded border border-cyan-800 leading-snug">
                          0-Slot
                        </span>
                      )}
                    </div>

                    {cleanEffect && (
                      <p className="text-[11px] text-gray-400 mt-0.5 leading-snug break-words">
                        {cleanEffect}
                      </p>
                    )}

                    {seasonalBadges.length > 0 && (
                      <div className="flex flex-wrap gap-1 mt-1">
                        {seasonalBadges.map((badge) => {
                          const toneCls =
                            SEASONAL_BADGE_TONE_CLASSES[badge.tone] ||
                            SEASONAL_BADGE_TONE_CLASSES.amber;
                          return (
                            <span
                              key={`bp-${item.id}-${badge.key}`}
                              data-testid={`item-seasonal-badge-${badge.key}`}
                              className={`text-[9.5px] px-1.5 py-0.5 rounded border font-semibold leading-snug ${toneCls}`}
                            >
                              {t(`inventory.seasonal_badge.${badge.key}`, badge.label || badge.key)}
                            </span>
                          );
                        })}
                      </div>
                    )}

                    {isDirectSwap && (
                      <div className="inline-flex items-center gap-1 mt-1 text-[10px] text-amber-300 bg-amber-950/45 border border-amber-700/50 rounded px-1.5 py-0.5 leading-snug">
                        <ArrowLeftRight size={10} className="shrink-0" aria-hidden="true" />
                        <span>
                          {displacedNames
                            ? t('inventory.replaces_hint', {
                                item: displacedNames,
                                defaultValue: `Replaces ${displacedNames}`,
                              })
                            : slotStates?.[plan.targetSlot]?.lock_reason ||
                              getSlotLabel(plan.targetSlot, t)}
                        </span>
                      </div>
                    )}
                  </div>

                  {/* Item Actions */}
                  <div className="flex flex-wrap items-center gap-1 shrink-0">
                    <button
                      type="button"
                      onClick={() => onToggleInspect?.(isInspected ? null : item.id)}
                      className={`px-1.5 py-1 rounded text-[10px] font-bold border leading-snug transition-colors ${
                        isInspected
                          ? 'bg-cyan-950/70 text-cyan-200 border-cyan-600/60'
                          : 'bg-black/60 hover:bg-neutral-800 text-gray-400 hover:text-gray-200 border-fantasy-border/60'
                      }`}
                      title={t(
                        'inventory.inspect_tooltip',
                        'Inspect Item Details & Stat Comparison'
                      )}
                    >
                      🔍 {t('inventory.inspect')}
                    </button>

                    {usable && (
                      <button
                        type="button"
                        onClick={() => {
                          if (isDirectOnly) {
                            onUse?.(item.id, 'self', 'self');
                          } else {
                            setTargetPickerItemId(showTargetPicker ? null : item.id);
                          }
                        }}
                        disabled={isBusy}
                        className="px-2 py-1 bg-emerald-900/40 hover:bg-emerald-800/60 text-emerald-300 border border-emerald-700/50 rounded text-[10px] font-bold uppercase leading-snug transition-colors disabled:opacity-50"
                        title={
                          isSpellbook
                            ? 'Study Spellbook'
                            : isDigital
                              ? 'Inspect Media'
                              : 'Use or Gift Item'
                        }
                      >
                        {isBusy
                          ? '...'
                          : isSpellbook
                            ? t('inventory.study')
                            : isDigital
                              ? t('inventory.view')
                              : t('inventory.use')}
                      </button>
                    )}

                    {plan.mode !== 'none' && (
                      <button
                        type="button"
                        onClick={() => {
                          if (plan.mode === 'direct' && plan.targetSlot) {
                            setSlotPickerItemId(null);
                            onEquip?.(item.id, plan.targetSlot);
                          } else {
                            setSlotPickerItemId(showSlotPicker ? null : item.id);
                          }
                        }}
                        disabled={isBusy}
                        className={`px-2 py-1 rounded text-[10px] font-bold uppercase leading-snug border transition-colors disabled:opacity-50 ${
                          isDirectSwap
                            ? 'bg-amber-950/60 hover:bg-amber-900/75 text-amber-200 border-amber-600/60'
                            : 'bg-fantasy-accent/15 hover:bg-fantasy-accent/25 text-fantasy-accent border-fantasy-accent/40'
                        }`}
                        title={
                          plan.mode === 'direct'
                            ? `Equip into ${plan.targetSlot}`
                            : 'Choose Equipment Slot'
                        }
                      >
                        {isBusy
                          ? '...'
                          : isDirectSwap
                            ? t('inventory.swap', 'Swap')
                            : t('inventory.equip')}
                      </button>
                    )}

                    {/* Drop Button / Confirmation */}
                    {!isKeyItem &&
                      !isPactLocked &&
                      (confirmDropId === item.id ? (
                        <div className="flex items-center gap-0.5">
                          <button
                            type="button"
                            onClick={async () => {
                              await onDrop?.(item.id);
                              setConfirmDropId(null);
                            }}
                            disabled={isBusy}
                            className="p-1 bg-red-900/60 hover:bg-red-800 text-red-300 rounded"
                            title={t('inventory.confirm_drop', 'Confirm Drop')}
                          >
                            <Check size={12} />
                          </button>
                          <button
                            type="button"
                            onClick={() => setConfirmDropId(null)}
                            className="p-1 bg-gray-800 hover:bg-gray-700 text-gray-300 rounded"
                            title={t('inventory.cancel_drop', 'Cancel')}
                          >
                            <X size={12} />
                          </button>
                        </div>
                      ) : (
                        <button
                          type="button"
                          onClick={() => setConfirmDropId(item.id)}
                          className="p-1 text-gray-500 hover:text-red-400 transition-colors"
                          title={t('inventory.drop_item', 'Drop Item')}
                        >
                          <Trash2 size={12} />
                        </button>
                      ))}
                  </div>
                </div>

                {/* Multi-Slot Equip Picker Pills */}
                {showSlotPicker && (
                  <div className="pt-2 border-t border-fantasy-border/50 flex flex-wrap gap-1.5 items-center bg-black/40 p-2 rounded">
                    <span className="text-[10px] uppercase tracking-wider text-gray-400 font-bold mr-1 leading-snug">
                      {t('inventory.equip_slot')}
                    </span>
                    {plan.options.map((slotName) => {
                      const optDisplaced = getDisplacedPreview(
                        slotName,
                        item,
                        equipment,
                        slotStates
                      );
                      const hasConflict =
                        optDisplaced.length > 0 || slotStates?.[slotName]?.status === 'locked';
                      const occupantName = optDisplaced
                        .map((d) => d.item?.name)
                        .filter(Boolean)
                        .join(', ');
                      return (
                        <button
                          key={slotName}
                          type="button"
                          onClick={() => {
                            setSlotPickerItemId(null);
                            onEquip?.(item.id, slotName);
                          }}
                          className={`px-2 py-0.5 rounded text-[10px] font-bold leading-snug border transition-colors ${
                            hasConflict
                              ? 'bg-amber-950/55 hover:bg-amber-900/70 text-amber-200 border-amber-600/60'
                              : 'bg-fantasy-accent/20 hover:bg-fantasy-accent/35 text-fantasy-accent border-fantasy-accent/50'
                          }`}
                        >
                          {getSlotLabel(slotName, t)}
                          {occupantName ? ` (${occupantName})` : ''}
                        </button>
                      );
                    })}
                  </div>
                )}

                {/* Inline Inspector Drawer */}
                {isInspected && (
                  <div className="pt-2 border-t border-fantasy-border/50 bg-black/60 p-2.5 rounded space-y-2 text-[11px]">
                    <div className="flex flex-wrap items-center justify-between gap-1 text-gray-300">
                      <span className="font-bold text-cyan-300 uppercase text-[10px] tracking-wider leading-snug">
                        🔍 {t('inventory.item_inspector')} — {item.item_type || category}
                      </span>
                      {inspectData.slot && (
                        <span className="text-[10px] font-mono text-gray-400">
                          Slot: {inspectData.slot}
                        </span>
                      )}
                    </div>

                    {inspectData.stats_summary ? (
                      <p className="text-gray-200 font-mono text-[11px] bg-black/50 p-1.5 rounded border border-fantasy-border/40 break-words">
                        {inspectData.stats_summary}
                      </p>
                    ) : cleanEffect ? (
                      <p className="text-gray-300 break-words">{cleanEffect}</p>
                    ) : (
                      <p className="text-gray-500 italic">{t('inventory.no_stat_mods')}</p>
                    )}

                    {seasonalBadges.length > 0 && (
                      <div className="flex flex-wrap gap-1 mt-1">
                        {seasonalBadges.map((badge) => {
                          const toneCls =
                            SEASONAL_BADGE_TONE_CLASSES[badge.tone] ||
                            SEASONAL_BADGE_TONE_CLASSES.amber;
                          return (
                            <span
                              key={`insp-${item.id}-${badge.key}`}
                              data-testid={`item-seasonal-badge-${badge.key}`}
                              className={`text-[9.5px] px-1.5 py-0.5 rounded border font-semibold leading-snug ${toneCls}`}
                            >
                              {t(`inventory.seasonal_badge.${badge.key}`, badge.label || badge.key)}
                            </span>
                          );
                        })}
                      </div>
                    )}

                    {isSpellbook && inspectData.arcane_compatible === false && (
                      <div className="p-1.5 rounded bg-amber-950/60 border border-amber-700/60 text-amber-200 text-[10px]">
                        ⚠️ Your class archetype is not naturally attuned to arcane spellcraft (higher
                        INT required).
                      </div>
                    )}

                    {statDeltaRows.length > 0 && (
                      <div className="space-y-1 pt-1">
                        <span className="text-[10px] font-bold uppercase tracking-wider text-gray-400 block leading-snug">
                          🔄 {t('inventory.vs_equipped')}
                        </span>
                        <div className="grid grid-cols-2 sm:grid-cols-3 gap-1">
                          {statDeltaRows.map(({ key: statName, num, display }) => {
                            const isCategorical =
                              num === null || num === undefined || Number.isNaN(num);
                            const isUp = !isCategorical && num > 0;
                            return (
                              <div
                                key={statName}
                                className={`px-2 py-1 rounded border font-mono text-[10px] flex items-center justify-between gap-1 ${
                                  isCategorical
                                    ? 'bg-slate-900/60 border-slate-600/50 text-slate-200'
                                    : isUp
                                      ? 'bg-emerald-950/50 border-emerald-700/50 text-emerald-300'
                                      : 'bg-red-950/50 border-red-800/50 text-red-300'
                                }`}
                                title={display || undefined}
                              >
                                <span className="uppercase leading-tight break-words">
                                  {statName}
                                </span>
                                <span className="font-bold shrink-0">
                                  {isCategorical
                                    ? display || '—'
                                    : isUp
                                      ? `🔺 +${num}`
                                      : `🔻 ${num}`}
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
                {showTargetPicker &&
                  (() => {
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

                    const { canQuickUse, canTurnUse, canShare, canGift, combatBlocked } =
                      getAllowedUseActions({
                        item,
                        targetType: activeTarget.type,
                        inCombat,
                      });
                    const showHostileWarn =
                      isHostileConsumable(item) && activeTarget.type === 'npc';

                    return (
                      <div className="pt-2 border-t border-fantasy-border/50 space-y-2 bg-black/40 p-2 rounded">
                        <div className="flex flex-wrap gap-1 items-center">
                          <span className="text-[10px] uppercase tracking-wider text-gray-400 font-bold mr-1 leading-snug">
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
                                className={`flex items-center gap-1 px-2 py-0.5 rounded border text-[10px] font-semibold leading-snug transition-colors ${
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
                                {(tgt.type === 'player' || tgt.type === 'companion') && (
                                  <Users size={10} />
                                )}
                                {tgt.type === 'monster' && <Skull size={10} />}
                                <span>{tgt.label}</span>
                              </button>
                            );
                          })}
                        </div>

                        {showHostileWarn && (
                          <div className="rounded px-2 py-1 bg-amber-500/15 border border-amber-400/35 text-[10px] text-amber-200 flex items-center gap-1">
                            <AlertTriangle size={11} className="shrink-0 text-amber-300" />
                            <span className="leading-snug">
                              {t(
                                'quickbelt.hostile_warning',
                                'Covert/hostile item: triggers an AGI/CHA check on NPCs; failure damages affinity & spikes detection.'
                              )}
                            </span>
                          </div>
                        )}

                        {combatBlocked && (
                          <div className="rounded px-2 py-1 bg-amber-500/15 border border-amber-400/35 text-[10px] text-amber-200 flex items-center gap-1">
                            <AlertTriangle size={11} className="shrink-0 text-amber-300" />
                            <span className="leading-snug">
                              {t(
                                'inventory.combat_ooc_blocked_tooltip',
                                'Food and drinks can only be consumed outside combat; active meal/drink buffs carry into combat.'
                              )}
                            </span>
                          </div>
                        )}

                        <div className="flex flex-wrap items-center justify-end gap-1.5">
                          {canQuickUse && (
                            <button
                              type="button"
                              disabled={isBusy}
                              onClick={async () => {
                                setTargetPickerItemId(null);
                                setSelectedPickerTarget(null);
                                await onUse?.(
                                  item.id,
                                  activeTarget.type,
                                  activeTarget.name,
                                  activeTarget.userId
                                );
                              }}
                              className="flex items-center gap-1 px-2.5 py-1 rounded bg-emerald-900/60 hover:bg-emerald-800 border border-emerald-500/50 text-emerald-200 text-[10px] font-bold leading-snug disabled:opacity-40"
                            >
                              <Zap size={10} />
                              <span>{t('quickbelt.quick_use', 'Quick Use (0 Turns)')}</span>
                            </button>
                          )}

                          {canShare && (onShare || onAction) && (
                            <button
                              type="button"
                              disabled={isBusy}
                              onClick={() => {
                                setTargetPickerItemId(null);
                                setSelectedPickerTarget(null);
                                dispatchShareAction(item, activeTarget);
                              }}
                              title={t(
                                'inventory.share_tooltip',
                                'Share a meal or drink in a 1-turn story scene'
                              )}
                              className="flex items-center gap-1 px-2.5 py-1 rounded bg-cyan-900/60 hover:bg-cyan-800 border border-cyan-500/50 text-cyan-200 text-[10px] font-bold leading-snug disabled:opacity-40"
                            >
                              <HeartHandshake size={10} />
                              <span>{t('inventory.share_action', 'Share')}</span>
                            </button>
                          )}

                          {canGift && (onGift || onAction) && (
                            <button
                              type="button"
                              disabled={isBusy}
                              onClick={() => {
                                setTargetPickerItemId(null);
                                setSelectedPickerTarget(null);
                                dispatchGiftAction(item, activeTarget);
                              }}
                              className="flex items-center gap-1 px-2.5 py-1 rounded bg-amber-900/60 hover:bg-amber-800 border border-amber-500/50 text-amber-200 text-[10px] font-bold leading-snug disabled:opacity-40"
                            >
                              <Gift size={10} />
                              <span>{t('inventory.gift_action', 'Gift')}</span>
                            </button>
                          )}

                          {(combatBlocked || (canTurnUse && onAction)) && (
                            <button
                              type="button"
                              disabled={isBusy || combatBlocked || !onAction}
                              title={
                                combatBlocked
                                  ? t(
                                      'inventory.combat_ooc_blocked_tooltip',
                                      'Food and drinks can only be consumed outside combat; active meal/drink buffs carry into combat.'
                                    )
                                  : undefined
                              }
                              onClick={() => {
                                if (combatBlocked) return;
                                setTargetPickerItemId(null);
                                setSelectedPickerTarget(null);
                                onStoryUse?.(
                                  item,
                                  activeTarget.type,
                                  activeTarget.name,
                                  activeTarget.userId
                                );
                              }}
                              className="flex items-center gap-1 px-2.5 py-1 rounded bg-fantasy-accent/20 hover:bg-fantasy-accent/35 border border-fantasy-accent/55 text-fantasy-accent text-[10px] font-bold leading-snug disabled:opacity-40 disabled:cursor-not-allowed"
                            >
                              <FlaskConical size={10} />
                              <span>{t('inventory.use_in_story', 'Use in Story (1 Turn)')}</span>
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
  );
};

export default BackpackTab;

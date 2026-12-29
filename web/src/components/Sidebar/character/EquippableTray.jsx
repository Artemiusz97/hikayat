import { useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ArrowLeftRight, Shield, Sparkles, Sword } from 'lucide-react';
import { groupInventoryItems } from '../../../utils/sceneTargets';
import {
  SEASONAL_BADGE_TONE_CLASSES,
  getCleanEffect,
  getDisplacedPreview,
  getItemCategory,
  getSeasonalBadgesList,
  getSlotLabel,
  getStatDeltaRows,
  getValidSlots,
  resolveSmartEquipPlan,
} from './equipmentHelpers';

const TRAY_CATEGORIES = [
  { id: 'All', labelKey: 'inventory.all', defaultLabel: 'All Items' },
  { id: 'Weapons', labelKey: 'inventory.weapons', defaultLabel: 'Weapons' },
  { id: 'Armor', labelKey: 'inventory.armor', defaultLabel: 'Armor' },
  { id: 'Clothing', labelKey: 'inventory.cat_clothing', defaultLabel: 'Clothing' },
  { id: 'Accessories', labelKey: 'inventory.cat_accessories', defaultLabel: 'Accessories' },
  {
    id: 'Undergarments',
    labelKey: 'inventory.cat_undergarments',
    defaultLabel: 'Undergarments',
    requiresUndergarments: true,
  },
];

const EquippableTray = ({
  items = [],
  equipment = {},
  slotStates = {},
  visibleSlots = [],
  selectedSlot = null,
  onClearSlotFilter,
  onEquip,
  actionInProgress = null,
  mode = 'drawer',
}) => {
  const { t } = useTranslation();
  const [filterCat, setFilterCat] = useState('All');
  const [slotPickerItemId, setSlotPickerItemId] = useState(null);
  const [inspectedItemId, setInspectedItemId] = useState(null);

  useEffect(() => {
    if (selectedSlot) {
      setFilterCat('All');
    }
    setSlotPickerItemId(null);
  }, [selectedSlot]);

  const undergarmentsEnabled =
    visibleSlots.includes('Bra') || visibleSlots.includes('Underwear');

  const equippableItems = useMemo(() => {
    const raw = (items || []).filter((it) => !it?.equipped && getValidSlots(it).length > 0);
    return groupInventoryItems(raw);
  }, [items]);

  const visibleCategories = useMemo(
    () => TRAY_CATEGORIES.filter((cat) => !cat.requiresUndergarments || undergarmentsEnabled),
    [undergarmentsEnabled]
  );

  const filteredItems = useMemo(() => {
    return equippableItems.filter((item) => {
      const validSlots = getValidSlots(item);
      if (selectedSlot && !validSlots.includes(selectedSlot)) {
        return false;
      }
      if (filterCat !== 'All' && getItemCategory(item) !== filterCat) {
        return false;
      }
      return true;
    });
  }, [equippableItems, selectedSlot, filterCat]);

  return (
    <section data-testid="equippable-tray" className="space-y-2 min-w-0">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-[11px] font-bold uppercase tracking-wider text-gray-300 leading-snug">
          {t('inventory.equippable_items', 'Equippable Items')}
        </h3>

        {selectedSlot && (
          <div className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-md bg-fantasy-accent/15 border border-fantasy-accent/45 text-[11px] text-fantasy-accent font-semibold">
            <span className="leading-snug">
              {t('inventory.slot_filter', {
                slot: getSlotLabel(selectedSlot, t),
                defaultValue: `Slot: ${getSlotLabel(selectedSlot, t)}`,
              })}
            </span>
            <button
              type="button"
              onClick={() => onClearSlotFilter?.()}
              className="px-1 rounded hover:bg-fantasy-accent/25 text-fantasy-accent font-bold leading-snug"
            >
              × {t('inventory.clear_slot_filter', 'Clear')}
            </button>
          </div>
        )}
      </div>

      {/* Category Filter Pills */}
      <div className="flex flex-wrap gap-1">
        {visibleCategories.map((cat) => (
          <button
            key={cat.id}
            type="button"
            onClick={() => setFilterCat(cat.id)}
            className={`px-2 py-0.5 rounded text-[10.5px] font-medium leading-snug transition-colors ${
              filterCat === cat.id
                ? 'bg-fantasy-border text-fantasy-accent border border-fantasy-accent/50'
                : 'bg-black/40 text-gray-400 hover:text-gray-200 border border-fantasy-border/30'
            }`}
          >
            {t(cat.labelKey, cat.defaultLabel)}
          </button>
        ))}
      </div>

      {/* Items */}
      {filteredItems.length === 0 ? (
        <div className="rounded-lg border border-fantasy-border/35 bg-black/25 px-3 py-4 text-center text-xs text-gray-400">
          {t('inventory.no_equippable_items', 'No equippable items match this filter.')}
        </div>
      ) : (
        <div
          className={
            mode === 'modal'
              ? 'space-y-2'
              : 'divide-y divide-fantasy-border/30 rounded-lg border border-fantasy-border/35 bg-black/25 px-2.5'
          }
        >
          {filteredItems.map((item) => {
            const category = getItemCategory(item);
            const plan = resolveSmartEquipPlan(item, {
              equipment,
              slotStates,
              selectedSlot,
            });
            const isBusy = actionInProgress === item.id;
            const showPicker = slotPickerItemId === item.id && plan.mode === 'picker';
            const isInspected = inspectedItemId === item.id;
            const cleanEffect = getCleanEffect(item);
            const statsSummary = item.inspect_data?.stats_summary;
            const seasonalBadges = getSeasonalBadgesList(item);
            const statDeltaRows = getStatDeltaRows(item, selectedSlot, equipment);

            const isDirectSwap =
              plan.mode === 'direct' &&
              (plan.displacedItems.length > 0 ||
                slotStates?.[plan.targetSlot]?.status === 'locked');
            const displacedNames = plan.displacedItems
              .map((entry) => entry.item?.name)
              .filter(Boolean)
              .join(', ');

            return (
              <div
                key={item.id}
                data-testid={`tray-item-${item.id}`}
                className={
                  mode === 'modal'
                    ? 'p-2.5 rounded-lg border border-fantasy-border/40 bg-black/35 space-y-2'
                    : 'py-2.5 space-y-2'
                }
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex items-center gap-1.5 flex-wrap">
                      {category === 'Weapons' ? (
                        <Sword size={13} className="text-amber-400 shrink-0" aria-hidden="true" />
                      ) : category === 'Armor' ? (
                        <Shield size={13} className="text-blue-400 shrink-0" aria-hidden="true" />
                      ) : (
                        <Sparkles size={13} className="text-purple-400 shrink-0" aria-hidden="true" />
                      )}
                      <span
                        className="font-medium text-xs text-gray-100 leading-snug break-words"
                        title={item.name}
                      >
                        {item.name}
                      </span>
                      {item.count > 1 && (
                        <span className="text-[10px] font-mono font-bold px-1.5 py-0.5 bg-fantasy-accent/20 text-fantasy-accent rounded border border-fantasy-accent/40">
                          x{item.count}
                        </span>
                      )}
                    </div>

                    <div className="flex flex-wrap items-center gap-1">
                      {plan.validSlots.slice(0, 2).map((slotName) => (
                        <span
                          key={slotName}
                          className="text-[9.5px] px-1.5 py-0.5 rounded bg-black/50 border border-fantasy-border/45 text-gray-300 leading-snug"
                        >
                          {getSlotLabel(slotName, t)}
                        </span>
                      ))}
                      {plan.validSlots.length > 2 && (
                        <span className="text-[9.5px] px-1.5 py-0.5 rounded bg-black/50 border border-fantasy-border/45 text-gray-400 leading-snug">
                          +{plan.validSlots.length - 2}
                        </span>
                      )}
                    </div>

                    {(statsSummary || cleanEffect) && (
                      <p className="text-[11px] text-gray-400 leading-snug break-words">
                        {statsSummary || cleanEffect}
                      </p>
                    )}

                    {seasonalBadges.length > 0 && (
                      <div className="flex flex-wrap gap-1">
                        {seasonalBadges.map((badge) => {
                          const toneCls =
                            SEASONAL_BADGE_TONE_CLASSES[badge.tone] ||
                            SEASONAL_BADGE_TONE_CLASSES.amber;
                          return (
                            <span
                              key={`tray-${item.id}-${badge.key}`}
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
                      <div className="inline-flex items-center gap-1 text-[10px] text-amber-300 bg-amber-950/45 border border-amber-700/50 rounded px-1.5 py-0.5 leading-snug">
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

                  <div className="flex items-center gap-1 shrink-0">
                    <button
                      type="button"
                      onClick={() => setInspectedItemId(isInspected ? null : item.id)}
                      className={`px-1.5 py-1 rounded text-[10px] font-bold border leading-snug transition-colors ${
                        isInspected
                          ? 'bg-cyan-950/70 text-cyan-200 border-cyan-600/60'
                          : 'bg-black/60 hover:bg-neutral-800 text-gray-400 hover:text-gray-200 border-fantasy-border/60'
                      }`}
                      title={t('inventory.inspect_tooltip', 'Inspect Item Details & Stat Comparison')}
                    >
                      🔍 {t('inventory.inspect', 'Inspect')}
                    </button>

                    <button
                      type="button"
                      disabled={isBusy}
                      onClick={() => {
                        if (plan.mode === 'direct' && plan.targetSlot) {
                          onEquip?.(item.id, plan.targetSlot);
                        } else if (plan.mode === 'picker') {
                          setSlotPickerItemId(showPicker ? null : item.id);
                        }
                      }}
                      className={`px-2 py-1 rounded text-[10px] font-bold uppercase leading-snug border transition-colors disabled:opacity-50 ${
                        isDirectSwap
                          ? 'bg-amber-950/60 hover:bg-amber-900/75 text-amber-200 border-amber-600/60'
                          : 'bg-fantasy-accent/15 hover:bg-fantasy-accent/25 text-fantasy-accent border-fantasy-accent/40'
                      }`}
                    >
                      {isBusy
                        ? '...'
                        : isDirectSwap
                          ? t('inventory.swap', 'Swap')
                          : t('inventory.equip', 'Equip')}
                    </button>
                  </div>
                </div>

                {showPicker && (
                  <div className="pt-2 border-t border-fantasy-border/50 flex flex-wrap gap-1.5 items-center bg-black/40 p-2 rounded">
                    <span className="text-[10px] uppercase tracking-wider text-gray-400 font-bold mr-1">
                      {t('inventory.equip_slot', 'Equip Slot:')}
                    </span>
                    {plan.options.map((slotName) => {
                      const optDisplaced = getDisplacedPreview(slotName, item, equipment, slotStates);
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
                          disabled={isBusy}
                          onClick={() => {
                            setSlotPickerItemId(null);
                            onEquip?.(item.id, slotName);
                          }}
                          title={
                            occupantName
                              ? t('inventory.replaces_hint', {
                                  item: occupantName,
                                  defaultValue: `Replaces ${occupantName}`,
                                })
                              : getSlotLabel(slotName, t)
                          }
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

                {isInspected && (
                  <div className="pt-2 border-t border-fantasy-border/50 bg-black/60 p-2.5 rounded space-y-2 text-[11px]">
                    <div className="flex flex-wrap items-center justify-between gap-1 text-gray-300">
                      <span className="font-bold text-cyan-300 uppercase text-[10px] tracking-wider">
                        🔍 {t('inventory.item_inspector', 'Item Inspector')} —{' '}
                        {item.item_type || category}
                      </span>
                      {item.inspect_data?.slot && (
                        <span className="text-[10px] font-mono text-gray-400">
                          {item.inspect_data.slot}
                        </span>
                      )}
                    </div>

                    {statsSummary ? (
                      <p className="text-gray-200 font-mono text-[11px] bg-black/50 p-1.5 rounded border border-fantasy-border/40 break-words">
                        {statsSummary}
                      </p>
                    ) : cleanEffect ? (
                      <p className="text-gray-300 break-words">{cleanEffect}</p>
                    ) : (
                      <p className="text-gray-500 italic">
                        {t('inventory.no_stat_mods', 'No additional stat modifiers recorded.')}
                      </p>
                    )}

                    {statDeltaRows.length > 0 && (
                      <div className="space-y-1 pt-1">
                        <span className="text-[10px] font-bold uppercase tracking-wider text-gray-400 block">
                          🔄 {t('inventory.vs_equipped', 'vs Equipped Comparison')}
                        </span>
                        <div className="grid grid-cols-2 sm:grid-cols-3 gap-1">
                          {statDeltaRows.map(({ key: statName, num, display }) => {
                            const isCategorical = num === null || num === undefined || Number.isNaN(num);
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
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
};

export default EquippableTray;

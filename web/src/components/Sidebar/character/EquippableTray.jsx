import { useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { AlertTriangle, ArrowLeftRight, Shield, ShieldCheck, Sparkles, Sword } from 'lucide-react';
import { groupInventoryItems } from '../../../utils/sceneTargets';
import {
  formatModDeltaSummary,
  formatSignaturePassiveSummary,
  resolveModLabel,
  resolveMountGroupLabel,
} from '../../../utils/equipmentLabels';
import {
  SEASONAL_BADGE_TONE_CLASSES,
  extractEquipmentDetailBadges,
  extractGearPassivesAndCurse,
  extractModSlotSummary,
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
  scenario = null,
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
    <section data-testid="equippable-tray" className="hk-flat-section space-y-2 min-w-0">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-[11px] font-bold uppercase tracking-wider text-gray-200 leading-snug">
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

      {/* Hide category filter pills when the backpack has zero equippable items */}
      {equippableItems.length > 0 && (
        <div className="flex flex-wrap gap-1">
          {visibleCategories.map((cat) => (
            <button
              key={cat.id}
              type="button"
              onClick={() => setFilterCat(cat.id)}
              className={`px-2 py-0.5 rounded text-[11px] font-medium leading-snug transition-colors ${
                filterCat === cat.id
                  ? 'bg-fantasy-border text-fantasy-accent border border-fantasy-accent/50'
                  : 'bg-black/40 text-gray-300 hover:text-gray-100 border border-fantasy-border/30'
              }`}
            >
              {t(cat.labelKey, cat.defaultLabel)}
            </button>
          ))}
        </div>
      )}

      {/* Items */}
      {equippableItems.length === 0 ? (
        <p className="text-xs text-gray-300 leading-snug">
          {selectedSlot
            ? t('inventory.no_slot_equippable', {
                slot: getSlotLabel(selectedSlot, t),
                defaultValue: `No backpack items fit ${getSlotLabel(selectedSlot, t)}.`,
              })
            : t('inventory.no_spare_equippable', 'No spare equippable gear in backpack.')}
        </p>
      ) : filteredItems.length === 0 ? (
        <div className="rounded-lg border border-fantasy-border/35 bg-black/25 px-3 py-3 text-center text-xs text-gray-300">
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
            const modSlots = extractModSlotSummary(item);
            const showModPips = (modSlots.eligible && modSlots.max > 0) || modSlots.used > 0;
            const gearPC = extractGearPassivesAndCurse(item, t, scenario);
            const detailBadges = isInspected
              ? extractEquipmentDetailBadges(item, t, scenario)
              : [];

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
                        <span className="text-[11px] font-mono font-bold px-1.5 py-0.5 bg-fantasy-accent/20 text-fantasy-accent rounded border border-fantasy-accent/40 leading-snug">
                          x{item.count}
                        </span>
                      )}
                    </div>

                    <div className="flex flex-wrap items-center gap-1">
                      {plan.validSlots.slice(0, 2).map((slotName) => (
                        <span
                          key={slotName}
                          className="text-[11px] px-1.5 py-0.5 rounded bg-black/50 border border-fantasy-border/45 text-gray-300 leading-snug"
                        >
                          {getSlotLabel(slotName, t)}
                        </span>
                      ))}
                      {plan.validSlots.length > 2 && (
                        <span className="text-[11px] px-1.5 py-0.5 rounded bg-black/50 border border-fantasy-border/45 text-gray-300 leading-snug">
                          +{plan.validSlots.length - 2}
                        </span>
                      )}
                    </div>

                    {(statsSummary || cleanEffect) && (
                      <p className="text-xs text-gray-300 leading-snug break-words">
                        {statsSummary || cleanEffect}
                      </p>
                    )}

                    {(showModPips || gearPC.isPurifiedRelic) && (
                      <div className="flex flex-wrap items-center gap-1">
                        {showModPips && (
                          <span className="inline-flex items-center gap-1 text-[11px] px-1.5 py-0.5 rounded bg-cyan-950/70 text-cyan-200 border border-cyan-700/55 font-semibold leading-snug">
                            <span className="inline-flex items-center gap-0.5" aria-hidden="true">
                              {Array.from({ length: Math.max(modSlots.max, modSlots.used) }).map(
                                (_, idx) => (
                                  <span
                                    key={idx}
                                    className={`w-1.5 h-1.5 rounded-full border ${
                                      idx < modSlots.used
                                        ? 'bg-cyan-300 border-cyan-200'
                                        : 'bg-transparent border-cyan-500/60'
                                    }`}
                                  />
                                )
                              )}
                            </span>
                            <span>
                              {t('equipment.mod_slots', {
                                used: modSlots.used,
                                max: modSlots.max,
                                defaultValue: `Mods ${modSlots.used}/${modSlots.max}`,
                              })}
                            </span>
                          </span>
                        )}
                        {gearPC.isPurifiedRelic && (
                          <span className="inline-flex items-center gap-1 text-[11px] px-1.5 py-0.5 rounded bg-emerald-950/75 text-emerald-200 border border-emerald-700/55 font-semibold leading-snug">
                            <ShieldCheck size={10} aria-hidden="true" />
                            <span>{t('equipment.purified_relic', 'Purified Relic')}</span>
                          </span>
                        )}
                      </div>
                    )}

                    {modSlots.installed.length > 0 && (
                      <div className="flex flex-wrap gap-1">
                        {modSlots.installed.map((mod) => {
                          const modDeltas = formatModDeltaSummary(mod.deltas, t, scenario);
                          return (
                            <span
                              key={`tray-mod-${item.id}-${mod.mod_id}`}
                              className="inline-flex flex-wrap items-center gap-1 text-[11px] px-1.5 py-0.5 rounded bg-slate-900/75 border border-cyan-800/55 text-cyan-100 leading-snug"
                            >
                              <span className="font-semibold">{resolveModLabel(t, mod)}</span>
                              {mod.mount_group && (
                                <span className="text-cyan-300">
                                  ({resolveMountGroupLabel(t, mod.mount_group)})
                                </span>
                              )}
                              {modDeltas.length > 0 && (
                                <span className="text-gray-200">{modDeltas.join(', ')}</span>
                              )}
                            </span>
                          );
                        })}
                      </div>
                    )}

                    {gearPC.isCursed && gearPC.cursedDrawback && (
                      <div className="flex items-start gap-1.5 text-[11px] text-rose-200 bg-rose-950/55 border border-rose-700/60 rounded px-2 py-1 leading-snug">
                        <AlertTriangle size={11} className="shrink-0 mt-0.5" aria-hidden="true" />
                        <span className="break-words">{gearPC.cursedDrawback.label}</span>
                      </div>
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
                              className={`text-[11px] px-1.5 py-0.5 rounded border font-semibold leading-snug ${toneCls}`}
                            >
                              {t(`inventory.seasonal_badge.${badge.key}`, badge.label || badge.key)}
                            </span>
                          );
                        })}
                      </div>
                    )}

                    {isDirectSwap && (
                      <div className="inline-flex items-center gap-1 text-[11px] text-amber-200 bg-amber-950/45 border border-amber-700/50 rounded px-1.5 py-0.5 leading-snug">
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
                      className={`px-1.5 py-1 rounded text-[11px] font-bold border leading-snug transition-colors ${
                        isInspected
                          ? 'bg-cyan-950/70 text-cyan-200 border-cyan-600/60'
                          : 'bg-black/60 hover:bg-neutral-800 text-gray-300 hover:text-gray-100 border-fantasy-border/60'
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
                      className={`px-2 py-1 rounded text-[11px] font-bold uppercase leading-snug border transition-colors disabled:opacity-50 ${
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
                    <span className="text-[11px] uppercase tracking-wider text-gray-300 font-bold mr-1">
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
                          className={`px-2 py-0.5 rounded text-[11px] font-bold leading-snug border transition-colors ${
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
                  <div className="pt-2 border-t border-fantasy-border/50 bg-black/60 p-2.5 rounded space-y-2 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-1 text-gray-200">
                      <span className="font-bold text-cyan-300 uppercase text-[11px] tracking-wider leading-snug">
                        🔍 {t('inventory.item_inspector', 'Item Inspector')} —{' '}
                        {item.item_type || category}
                      </span>
                      {item.inspect_data?.slot && (
                        <span className="text-[11px] font-mono text-gray-300">
                          {item.inspect_data.slot}
                        </span>
                      )}
                    </div>

                    {statsSummary ? (
                      <p className="text-gray-100 font-mono text-xs bg-black/50 p-1.5 rounded border border-fantasy-border/40 break-words">
                        {statsSummary}
                      </p>
                    ) : cleanEffect ? (
                      <p className="text-gray-200 break-words">{cleanEffect}</p>
                    ) : (
                      <p className="text-gray-300 italic">
                        {t('inventory.no_stat_mods', 'No additional stat modifiers recorded.')}
                      </p>
                    )}

                    {detailBadges.length > 0 && (
                      <div className="flex flex-wrap gap-1">
                        {detailBadges.map((badge) => {
                          const toneCls =
                            SEASONAL_BADGE_TONE_CLASSES[badge.tone] ||
                            'bg-slate-900/75 text-slate-200 border-slate-600/60';
                          return (
                            <span
                              key={`tray-det-${item.id}-${badge.key}`}
                              className={`text-[11px] px-1.5 py-0.5 rounded border font-semibold leading-snug ${toneCls}`}
                            >
                              {badge.label}
                            </span>
                          );
                        })}
                      </div>
                    )}

                    {(gearPC.signaturePassive ||
                      gearPC.anomalousPassives.length > 0 ||
                      gearPC.grantedSpell?.name) && (
                      <div className="space-y-1 pt-1">
                        {gearPC.signaturePassive && (
                          <div className="rounded border border-violet-700/50 bg-violet-950/35 px-2 py-1 space-y-0.5">
                            <span className="text-[11px] font-bold uppercase tracking-wider text-violet-200 block leading-snug">
                              {t('equipment.signature_passive', 'Signature Passive')}:{' '}
                              {gearPC.signaturePassive.name}
                            </span>
                            {formatSignaturePassiveSummary(gearPC.signaturePassive, t, scenario) && (
                              <span className="text-xs text-violet-100 leading-snug block break-words">
                                {formatSignaturePassiveSummary(gearPC.signaturePassive, t, scenario)}
                              </span>
                            )}
                          </div>
                        )}
                        {gearPC.anomalousPassives.length > 0 && (
                          <div className="rounded border border-purple-700/50 bg-purple-950/35 px-2 py-1 space-y-0.5">
                            <span className="text-[11px] font-bold uppercase tracking-wider text-purple-200 block leading-snug">
                              {t('equipment.anomalous_passives', 'Anomalous Passives')}
                            </span>
                            <div className="flex flex-wrap gap-1">
                              {gearPC.anomalousPassives.map((pEntry, idx) => (
                                <span
                                  key={`tray-ap-${item.id}-${idx}`}
                                  className="text-[11px] text-purple-100 bg-purple-950/60 border border-purple-700/50 rounded px-1.5 py-0.5 leading-snug"
                                >
                                  {pEntry.label}
                                </span>
                              ))}
                            </div>
                          </div>
                        )}
                        {gearPC.grantedSpell?.name && (
                          <div className="rounded border border-sky-700/50 bg-sky-950/35 px-2 py-1 text-xs text-sky-200 leading-snug">
                            <span className="font-bold">
                              {t('equipment.granted_spell', 'Granted Spell')}:
                            </span>{' '}
                            {gearPC.grantedSpell.name}
                          </div>
                        )}
                      </div>
                    )}

                    {statDeltaRows.length > 0 && (
                      <div className="space-y-1 pt-1">
                        <span className="text-[11px] font-bold uppercase tracking-wider text-gray-300 block">
                          🔄 {t('inventory.vs_equipped', 'vs Equipped Comparison')}
                        </span>
                        <div className="grid grid-cols-2 sm:grid-cols-3 gap-1">
                          {statDeltaRows.map(({ key: statName, num, display }) => {
                            const isCategorical = num === null || num === undefined || Number.isNaN(num);
                            const isUp = !isCategorical && num > 0;
                            return (
                              <div
                                key={statName}
                                className={`px-2 py-1 rounded border font-mono text-[11px] flex items-center justify-between gap-1 ${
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

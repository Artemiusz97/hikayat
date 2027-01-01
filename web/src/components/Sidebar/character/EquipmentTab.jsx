import { useMemo } from 'react';
import { useTranslation } from 'react-i18next';
import { ArrowLeftRight, Maximize2, Swords, X } from 'lucide-react';
import EquipmentSlotTile from './EquipmentSlotTile';
import EquippableTray from './EquippableTray';
import {
  CANONICAL_EQUIPMENT_SLOTS,
  SEASONAL_BADGE_TONE_CLASSES,
  SLOT_GROUPS,
  canSwapWeaponHands,
  extractEquipmentDetailBadges,
  getCleanEffect,
  getEffectiveVisibleSlots,
  getSeasonalBadgesList,
  getSlotLabel,
} from './equipmentHelpers';

const EquipmentTab = ({
  mode = 'drawer',
  items = [],
  equipment = {},
  visibleSlots = [],
  slotStates = {},
  combatStance = null,
  selectedSlot = null,
  onSelectSlot,
  onEquip,
  onUnequip,
  onSwapHands,
  onExpandModal = null,
  actionInProgress = null,
  scenario = null,
}) => {
  const { t } = useTranslation();

  const effectiveVisibleSlots = useMemo(
    () => getEffectiveVisibleSlots(visibleSlots, equipment),
    [visibleSlots, equipment]
  );

  const visibleSlotSet = useMemo(() => new Set(effectiveVisibleSlots), [effectiveVisibleSlots]);

  const legacyExtraSlots = useMemo(() => {
    const canonicalSet = new Set(CANONICAL_EQUIPMENT_SLOTS);
    return Object.entries(equipment || {})
      .filter(([slotName, val]) => val && !canonicalSet.has(slotName) && !visibleSlotSet.has(slotName))
      .map(([slotName]) => slotName);
  }, [equipment, visibleSlotSet]);

  const firstVisibleGroupId = useMemo(() => {
    const first = SLOT_GROUPS.find((g) => g.slots.some((s) => visibleSlotSet.has(s)));
    return first ? first.id : null;
  }, [visibleSlotSet]);

  const showSwapHands = canSwapWeaponHands(equipment);
  const selectedEquippedItem = selectedSlot ? equipment?.[selectedSlot] || null : null;
  const selectedBadges = selectedEquippedItem ? getSeasonalBadgesList(selectedEquippedItem) : [];
  const selectedDetailBadges = selectedEquippedItem
    ? extractEquipmentDetailBadges(selectedEquippedItem, t, scenario)
    : [];
  const selectedCleanEffect = selectedEquippedItem ? getCleanEffect(selectedEquippedItem) : '';
  const selectedStatsSummary = selectedEquippedItem?.inspect_data?.stats_summary || '';

  const handleToggleSlot = (slot) => {
    onSelectSlot?.(selectedSlot === slot ? null : slot);
  };

  const handleSelectBlocker = (blockerSlot) => {
    if (blockerSlot) {
      onSelectSlot?.(blockerSlot);
    }
  };

  const renderExpandButton = () => (
    <button
      type="button"
      onClick={onExpandModal}
      title={t('inventory.expand_equipment', 'Expand Equipment')}
      className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-black/55 hover:bg-fantasy-accent/15 text-gray-200 hover:text-fantasy-accent border border-fantasy-border/60 hover:border-fantasy-accent/45 text-[11px] font-semibold leading-snug transition-colors"
    >
      <Maximize2 size={11} className="shrink-0" aria-hidden="true" />
      <span>{t('nav.expand', 'Expand')}</span>
    </button>
  );

  const renderSelectedSlotDetail = () => {
    if (mode !== 'drawer' || !selectedSlot || !selectedEquippedItem) return null;
    return (
      <div
        data-testid="selected-slot-detail"
        className="rounded-lg border border-fantasy-accent/45 bg-black/55 p-2.5 space-y-1.5"
      >
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0 space-y-0.5">
            <span className="text-[11px] uppercase font-bold tracking-wider text-fantasy-accent block leading-snug">
              {getSlotLabel(selectedSlot, t)}
            </span>
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-xs font-semibold text-gray-100 leading-snug break-words">
                {selectedEquippedItem.name}
              </span>
              {selectedEquippedItem.is_pact_locked && (
                <span
                  className="text-[11px] px-1.5 py-0.5 bg-rose-950/85 text-rose-200 rounded border border-rose-600/60 font-bold leading-snug"
                  title={t(
                    'contracts.pact_bound_locked',
                    'Bound to an active Entity Contract — sever the covenant to remove.'
                  )}
                >
                  🔒 {t('contracts.pact_bound', 'Pact-Bound')}
                </span>
              )}
            </div>
          </div>

          <div className="flex items-center gap-1 shrink-0">
            {!selectedEquippedItem.is_pact_locked && (
              <button
                type="button"
                disabled={actionInProgress === selectedSlot}
                onClick={() => onUnequip?.(selectedSlot)}
                className="px-2 py-1 rounded bg-black/65 hover:bg-red-950/50 text-gray-200 hover:text-red-200 border border-fantasy-border/60 hover:border-red-700/60 text-[11px] font-bold uppercase leading-snug transition-colors disabled:opacity-50"
              >
                {actionInProgress === selectedSlot ? '...' : t('inventory.unequip', 'Unequip')}
              </button>
            )}
            <button
              type="button"
              onClick={() => onSelectSlot?.(null)}
              aria-label={t('inventory.clear_slot_filter', 'Clear')}
              title={t('inventory.clear_slot_filter', 'Clear')}
              className="p-1 rounded bg-black/60 hover:bg-neutral-800 text-gray-300 hover:text-gray-100 border border-fantasy-border/50"
            >
              <X size={12} aria-hidden="true" />
            </button>
          </div>
        </div>

        {(selectedStatsSummary || selectedCleanEffect) && (
          <p className="text-xs text-gray-200 leading-snug break-words">
            {selectedStatsSummary || selectedCleanEffect}
          </p>
        )}

        {selectedDetailBadges.length > 0 && (
          <div className="flex flex-wrap gap-1">
            {selectedDetailBadges.map((badge) => {
              const toneCls =
                SEASONAL_BADGE_TONE_CLASSES[badge.tone] ||
                'bg-slate-900/75 text-slate-200 border-slate-600/60';
              return (
                <span
                  key={`sel-detail-${selectedSlot}-${badge.key}`}
                  className={`text-[11px] px-1.5 py-0.5 rounded border font-semibold leading-snug ${toneCls}`}
                >
                  {badge.label}
                </span>
              );
            })}
          </div>
        )}

        {selectedBadges.length > 0 && (
          <div className="flex flex-wrap gap-1">
            {selectedBadges.map((badge) => {
              const toneCls =
                SEASONAL_BADGE_TONE_CLASSES[badge.tone] || SEASONAL_BADGE_TONE_CLASSES.amber;
              return (
                <span
                  key={`sel-${selectedSlot}-${badge.key}`}
                  data-testid={`item-seasonal-badge-${badge.key}`}
                  className={`text-[11px] px-1.5 py-0.5 rounded border font-semibold leading-snug ${toneCls}`}
                >
                  {t(`inventory.seasonal_badge.${badge.key}`, badge.label || badge.key)}
                </span>
              );
            })}
          </div>
        )}
      </div>
    );
  };

  const gapCls = mode === 'modal' ? 'gap-2' : 'gap-1.5';

  return (
    <div className="space-y-3 min-w-0">
      {/* Grouped Slot Grid with Combat Stance & Actions Inline on Header */}
      <div className="space-y-3">
        {SLOT_GROUPS.map((group) => {
          const groupSlots = group.slots.filter((s) => visibleSlotSet.has(s));
          if (groupSlots.length === 0) return null;

          const isCombatHands = group.id === 'combat_hands';
          const isAccessories = group.id === 'accessories';
          const occupiedCount = groupSlots.filter((s) => Boolean(equipment?.[s])).length;
          const showExpandHere = mode === 'drawer' && onExpandModal && group.id === firstVisibleGroupId;
          const showSwapHere = isCombatHands && showSwapHands;
          const showStanceHere = isCombatHands && Boolean(combatStance);

          let slotContent = null;
          if (isCombatHands && mode === 'modal') {
            slotContent = (
              <div className={`grid ${groupSlots.length === 1 ? 'grid-cols-1' : 'grid-cols-1 sm:grid-cols-3'} ${gapCls} items-start`}>
                {groupSlots.map((slot) => (
                  <EquipmentSlotTile
                    key={slot}
                    slot={slot}
                    equippedItem={equipment?.[slot] || null}
                    slotState={slotStates?.[slot] || null}
                    isSelected={selectedSlot === slot}
                    isBusy={actionInProgress === slot}
                    compactEmpty={false}
                    onSelectSlot={handleToggleSlot}
                    onSelectBlocker={handleSelectBlocker}
                    onUnequip={onUnequip}
                    scenario={scenario}
                  />
                ))}
              </div>
            );
          } else if (isCombatHands) {
            const occupiedOrLocked = groupSlots.filter(
              (s) => Boolean(equipment?.[s]) || slotStates?.[s]?.status === 'locked'
            );
            const loneOccupiedSpan =
              groupSlots.length > 1 && occupiedOrLocked.length === 1 ? occupiedOrLocked[0] : null;
            slotContent = (
              <div className={`grid ${groupSlots.length === 1 ? 'grid-cols-1' : 'grid-cols-2'} ${gapCls} items-start`}>
                {groupSlots.map((slot) => {
                  const isSpan = loneOccupiedSpan === slot;
                  const tile = (
                    <EquipmentSlotTile
                      key={slot}
                      slot={slot}
                      equippedItem={equipment?.[slot] || null}
                      slotState={slotStates?.[slot] || null}
                      isSelected={selectedSlot === slot}
                      isBusy={actionInProgress === slot}
                      compactEmpty={true}
                      onSelectSlot={handleToggleSlot}
                      onSelectBlocker={handleSelectBlocker}
                      onUnequip={onUnequip}
                      scenario={scenario}
                    />
                  );
                  return isSpan ? (
                    <div key={slot} className="col-span-2 min-w-0">
                      {tile}
                    </div>
                  ) : (
                    tile
                  );
                })}
              </div>
            );
          } else if (isAccessories) {
            const occupiedOrLocked = groupSlots.filter(
              (s) => Boolean(equipment?.[s]) || slotStates?.[s]?.status === 'locked'
            );
            const emptySlots = groupSlots.filter(
              (s) => !equipment?.[s] && slotStates?.[s]?.status !== 'locked'
            );
            slotContent = (
              <div className="space-y-1.5">
                {occupiedOrLocked.length > 0 && (
                  <div className={`grid ${occupiedOrLocked.length === 1 ? 'grid-cols-1' : 'grid-cols-2'} ${gapCls} items-start`}>
                    {occupiedOrLocked.map((slot) => (
                      <EquipmentSlotTile
                        key={slot}
                        slot={slot}
                        equippedItem={equipment?.[slot] || null}
                        slotState={slotStates?.[slot] || null}
                        isSelected={selectedSlot === slot}
                        isBusy={actionInProgress === slot}
                        compactEmpty={false}
                        onSelectSlot={handleToggleSlot}
                        onSelectBlocker={handleSelectBlocker}
                        onUnequip={onUnequip}
                        scenario={scenario}
                      />
                    ))}
                  </div>
                )}
                {emptySlots.length > 0 && (
                  <div className="flex flex-wrap gap-1.5">
                    {emptySlots.map((slot) => (
                      <EquipmentSlotTile
                        key={slot}
                        slot={slot}
                        equippedItem={null}
                        slotState={slotStates?.[slot] || null}
                        isSelected={selectedSlot === slot}
                        isBusy={actionInProgress === slot}
                        compactEmpty={true}
                        onSelectSlot={handleToggleSlot}
                        onSelectBlocker={handleSelectBlocker}
                        onUnequip={onUnequip}
                        scenario={scenario}
                      />
                    ))}
                  </div>
                )}
              </div>
            );
          } else {
            const gridCols =
              group.id === 'undergarments' && groupSlots.length === 1
                ? 'grid-cols-1'
                : 'grid-cols-2';
            slotContent = (
              <div className={`grid ${gridCols} ${gapCls} items-start`}>
                {groupSlots.map((slot) => (
                  <EquipmentSlotTile
                    key={slot}
                    slot={slot}
                    equippedItem={equipment?.[slot] || null}
                    slotState={slotStates?.[slot] || null}
                    isSelected={selectedSlot === slot}
                    isBusy={actionInProgress === slot}
                    compactEmpty={false}
                    onSelectSlot={handleToggleSlot}
                    onSelectBlocker={handleSelectBlocker}
                    onUnequip={onUnequip}
                    scenario={scenario}
                  />
                ))}
              </div>
            );
          }

          return (
            <div key={group.id} className="space-y-1.5">
              <div className="flex flex-wrap items-center justify-between gap-1.5">
                <div className="flex flex-wrap items-center gap-1.5 min-w-0">
                  <h4 className="text-[11px] font-bold uppercase tracking-wider text-gray-300 leading-snug">
                    {t(group.labelKey, group.defaultLabel)}
                  </h4>
                  {isAccessories && (
                    <span className="text-[11px] font-mono text-gray-300 leading-snug">
                      ({occupiedCount}/{groupSlots.length})
                    </span>
                  )}
                  {showStanceHere && (
                    <div
                      data-testid="combat-stance-pill"
                      title={combatStance.summary || undefined}
                      className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-fantasy-accent/15 border border-fantasy-accent/40 text-fantasy-accent text-[11px] font-semibold leading-snug"
                    >
                      <Swords size={11} className="shrink-0" aria-hidden="true" />
                      <span>
                        {t(
                          combatStance.label_key || `inventory.stance_${combatStance.id}`,
                          combatStance.id
                        )}
                      </span>
                    </div>
                  )}
                </div>

                {(showSwapHere || showExpandHere) && (
                  <div className="flex flex-wrap items-center gap-1.5 shrink-0">
                    {showSwapHere && (
                      <button
                        type="button"
                        disabled={actionInProgress === 'swap-hands'}
                        onClick={() => onSwapHands?.()}
                        className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-black/55 hover:bg-fantasy-accent/15 text-gray-200 hover:text-fantasy-accent border border-fantasy-border/60 hover:border-fantasy-accent/45 text-[11px] font-semibold leading-snug transition-colors disabled:opacity-50"
                      >
                        <ArrowLeftRight size={11} className="shrink-0" aria-hidden="true" />
                        <span>{t('inventory.swap_hands', 'Swap Hands')}</span>
                      </button>
                    )}
                    {showExpandHere && renderExpandButton()}
                  </div>
                )}
              </div>

              {slotContent}

              {selectedSlot && groupSlots.includes(selectedSlot) && renderSelectedSlotDetail()}
            </div>
          );
        })}

        {legacyExtraSlots.length > 0 && (
          <div className="space-y-1.5">
            {firstVisibleGroupId === null && mode === 'drawer' && onExpandModal && (
              <div className="flex justify-end">{renderExpandButton()}</div>
            )}
            <div className={`grid grid-cols-2 ${gapCls} items-start`}>
              {legacyExtraSlots.map((slot) => (
                <EquipmentSlotTile
                  key={slot}
                  slot={slot}
                  equippedItem={equipment?.[slot] || null}
                  slotState={slotStates?.[slot] || null}
                  isSelected={selectedSlot === slot}
                  isBusy={actionInProgress === slot}
                  compactEmpty={false}
                  onSelectSlot={handleToggleSlot}
                  onSelectBlocker={handleSelectBlocker}
                  onUnequip={onUnequip}
                  scenario={scenario}
                />
              ))}
            </div>
            {selectedSlot && legacyExtraSlots.includes(selectedSlot) && renderSelectedSlotDetail()}
          </div>
        )}
      </div>

      {/* Drawer mode places EquippableTray directly below without nested vertical scrollbar */}
      {mode === 'drawer' && (
        <EquippableTray
          items={items}
          equipment={equipment}
          slotStates={slotStates}
          visibleSlots={effectiveVisibleSlots}
          selectedSlot={selectedSlot}
          onClearSlotFilter={() => onSelectSlot?.(null)}
          onEquip={onEquip}
          actionInProgress={actionInProgress}
          mode="drawer"
          scenario={scenario}
        />
      )}
    </div>
  );
};

export default EquipmentTab;

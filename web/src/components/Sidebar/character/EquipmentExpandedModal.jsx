import { useMemo } from 'react';
import { useTranslation } from 'react-i18next';
import { Shield, X } from 'lucide-react';
import { AcrylicModal } from '../../Common/MotionPrimitives';
import EquipmentTab from './EquipmentTab';
import EquippableTray from './EquippableTray';
import { getEffectiveVisibleSlots } from './equipmentHelpers';

const EquipmentExpandedModal = ({
  isOpen,
  onClose,
  items = [],
  equipment = {},
  visibleSlots = [],
  slotStates = {},
  combatStance = null,
  combatSummary = null,
  selectedSlot = null,
  onSelectSlot,
  onEquip,
  onUnequip,
  onSwapHands,
  actionInProgress = null,
  useFeedback = null,
  onDismissFeedback = null,
  scenario = null,
}) => {
  const { t } = useTranslation();

  const effectiveVisibleSlots = useMemo(
    () => getEffectiveVisibleSlots(visibleSlots, equipment),
    [visibleSlots, equipment]
  );

  const summaryCells = useMemo(() => {
    const cs = combatSummary || {};
    const critVal = Number(cs.crit ?? 0);
    const critDisplay = `${Number.isInteger(critVal) ? critVal : critVal.toFixed(1)}%`;
    const cells = [
      { label: 'ATK', value: cs.atk ?? 0 },
      { label: 'MATK', value: cs.matk ?? 0 },
      { label: 'DT', value: cs.base_dt ?? 0 },
      { label: 'EVA', value: cs.eva ?? 0 },
      { label: 'ACC', value: cs.acc ?? 0 },
      { label: 'CRIT', value: critDisplay },
    ];
    const isRangedModel = (m) => m === 'projectile_flat' || m === 'draw_hybrid';
    const isMeleeModel = (m) => m === 'melee_mult' || m === 'unarmed';
    if (
      (isRangedModel(cs.main_hand_model) && isMeleeModel(cs.off_hand_model)) ||
      (isRangedModel(cs.off_hand_model) && isMeleeModel(cs.main_hand_model))
    ) {
      const meleePower = isRangedModel(cs.main_hand_model)
        ? (cs.off_hand_power ?? cs.atk ?? 0)
        : (cs.main_hand_power ?? cs.atk ?? 0);
      const rangedPower =
        cs.ranged_atk ??
        (isRangedModel(cs.main_hand_model) ? cs.main_hand_power : cs.off_hand_power) ??
        0;
      cells.push(
        { label: t('equipment.melee_power', 'Melee Power'), value: meleePower },
        { label: t('equipment.ranged_power', 'Ranged Power'), value: rangedPower }
      );
    }
    return cells;
  }, [combatSummary, t]);

  const specialDeltaEntries = useMemo(() => {
    const deltas = combatSummary?.special_deltas;
    if (!deltas || typeof deltas !== 'object') return [];
    return Object.entries(deltas).filter(([, val]) => Number(val) !== 0);
  }, [combatSummary]);

  return (
    <AcrylicModal
      isOpen={isOpen}
      onClose={onClose}
      label={t('inventory.equipment', 'Equipment')}
      maxWidthClass="max-w-5xl"
    >
      {/* Modal Header */}
      <div className="px-4 py-3 border-b border-fantasy-border/35 flex items-center justify-between gap-3 shrink-0">
        <div className="flex items-center gap-2 min-w-0">
          <div className="w-8 h-8 rounded-lg bg-fantasy-accent/15 border border-fantasy-accent/40 grid place-items-center text-fantasy-accent shrink-0">
            <Shield size={16} aria-hidden="true" />
          </div>
          <h2 className="hk-display font-bold text-sm sm:text-base text-gray-100 leading-snug">
            {t('inventory.equipment', 'Equipment')}
          </h2>
        </div>

        <button
          type="button"
          onClick={onClose}
          aria-label={t('common.close', 'Close')}
          title={t('common.close', 'Close')}
          className="hk-icon-btn h-8 min-w-8"
        >
          <X size={16} aria-hidden="true" />
        </button>
      </div>

      {/* Scrollable Modal Body */}
      <div className="flex-1 min-h-0 overflow-y-auto overscroll-contain p-4 space-y-3">
        {useFeedback && (
          <div
            role={useFeedback.type === 'error' ? 'alert' : 'status'}
            className={`p-2 rounded border text-xs flex items-start justify-between gap-2 ${
              useFeedback.type === 'error'
                ? 'bg-red-950/60 border-red-800/70 text-red-200'
                : useFeedback.type === 'swap'
                  ? 'bg-amber-950/60 border-amber-700/70 text-amber-200'
                  : 'bg-emerald-950/60 border-emerald-700/70 text-emerald-200'
            }`}
          >
            <span className="leading-relaxed whitespace-pre-line text-[11px]">{useFeedback.text}</span>
            {onDismissFeedback && (
              <button
                type="button"
                onClick={onDismissFeedback}
                aria-label={t('common.close', 'Close')}
                className="text-gray-400 hover:text-white shrink-0"
              >
                <X size={12} aria-hidden="true" />
              </button>
            )}
          </div>
        )}

        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
          {/* Left Pane: Live Stat Summary + Grouped Slot Grid */}
          <div className="lg:col-span-5 space-y-3 min-w-0">
            <div
              data-testid="equipment-stat-summary"
              className="rounded-lg border border-fantasy-border/45 bg-black/45 p-2.5 space-y-2"
            >
              <div className="flex flex-wrap items-center justify-between gap-1.5">
                <h3 className="text-[10.5px] font-bold uppercase tracking-wider text-fantasy-accent leading-snug">
                  {t('inventory.stat_summary', 'Stat Summary')}
                </h3>
                {Number(combatSummary?.block_chance || 0) > 0 && (
                  <span className="text-[10px] font-mono font-semibold px-1.5 py-0.5 rounded bg-cyan-950/60 border border-cyan-700/50 text-cyan-200">
                    BLOCK {combatSummary.block_chance}%
                  </span>
                )}
              </div>

              <div className="grid grid-cols-3 gap-1.5">
                {summaryCells.map((cell) => (
                  <div
                    key={cell.label}
                    className="rounded border border-fantasy-border/35 bg-black/50 px-2 py-1 flex items-center justify-between gap-1"
                  >
                    <span className="text-[10px] font-bold text-gray-400">{cell.label}</span>
                    <span className="text-xs font-mono font-bold text-gray-100">{cell.value}</span>
                  </div>
                ))}
              </div>

              {specialDeltaEntries.length > 0 && (
                <div className="flex flex-wrap gap-1 pt-0.5">
                  {specialDeltaEntries.map(([stat, val]) => {
                    const num = Number(val);
                    return (
                      <span
                        key={stat}
                        className={`text-[10px] font-mono font-semibold px-1.5 py-0.5 rounded border ${
                          num > 0
                            ? 'bg-emerald-950/55 border-emerald-700/50 text-emerald-300'
                            : 'bg-red-950/55 border-red-800/50 text-red-300'
                        }`}
                      >
                        {num > 0 ? `+${num}` : num} {stat.toUpperCase()}
                      </span>
                    );
                  })}
                </div>
              )}
            </div>

            <EquipmentTab
              mode="modal"
              items={items}
              equipment={equipment}
              visibleSlots={effectiveVisibleSlots}
              slotStates={slotStates}
              combatStance={combatStance}
              selectedSlot={selectedSlot}
              onSelectSlot={onSelectSlot}
              onEquip={onEquip}
              onUnequip={onUnequip}
              onSwapHands={onSwapHands}
              actionInProgress={actionInProgress}
              scenario={scenario}
            />
          </div>

          {/* Right Pane: Equippable Items Tray */}
          <div className="lg:col-span-7 space-y-3 min-w-0">
            <EquippableTray
              items={items}
              equipment={equipment}
              slotStates={slotStates}
              visibleSlots={effectiveVisibleSlots}
              selectedSlot={selectedSlot}
              onClearSlotFilter={() => onSelectSlot?.(null)}
              onEquip={onEquip}
              actionInProgress={actionInProgress}
              mode="modal"
            />
          </div>
        </div>
      </div>
    </AcrylicModal>
  );
};

export default EquipmentExpandedModal;

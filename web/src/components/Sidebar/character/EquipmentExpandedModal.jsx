import { useMemo } from 'react';
import { useTranslation } from 'react-i18next';
import { AlertTriangle, Shield, ShieldCheck, Sparkles, X } from 'lucide-react';
import { AcrylicModal } from '../../Common/MotionPrimitives';
import {
  GROUPED_WARD_CLUSTERS,
  formatModDeltaSummary,
  formatSignaturePassiveSummary,
  resolveModLabel,
  resolveMountGroupLabel,
} from '../../../utils/equipmentLabels';
import EquipmentTab from './EquipmentTab';
import EquippableTray from './EquippableTray';
import {
  SEASONAL_BADGE_TONE_CLASSES,
  extractEquipmentDetailBadges,
  extractGearPassivesAndCurse,
  extractModSlotSummary,
  formatGroupedWardBadge,
  getCleanEffect,
  getEffectiveVisibleSlots,
  getSeasonalBadgesList,
  getSlotLabel,
} from './equipmentHelpers';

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
  isOverCapacity = false,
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

  const selectedEquippedItem = selectedSlot ? equipment?.[selectedSlot] || null : null;
  const inspectorData = useMemo(() => {
    if (!selectedEquippedItem) return null;
    const modSlots = extractModSlotSummary(selectedEquippedItem);
    const gearPC = extractGearPassivesAndCurse(selectedEquippedItem, t, scenario);
    const rawWards =
      selectedEquippedItem.grouped_wards && typeof selectedEquippedItem.grouped_wards === 'object'
        ? selectedEquippedItem.grouped_wards
        : selectedEquippedItem.inspect_data?.grouped_wards &&
            typeof selectedEquippedItem.inspect_data.grouped_wards === 'object'
          ? selectedEquippedItem.inspect_data.grouped_wards
          : {};
    const wardBadges = Object.keys(GROUPED_WARD_CLUSTERS)
      .map((wk) => formatGroupedWardBadge(wk, rawWards[wk], t))
      .filter(Boolean);
    const showMods = (modSlots.eligible && modSlots.max > 0) || modSlots.installed.length > 0;
    const detailBadges = extractEquipmentDetailBadges(selectedEquippedItem, t, scenario);
    const seasonalBadges = getSeasonalBadgesList(selectedEquippedItem);
    const statsSummary = selectedEquippedItem.inspect_data?.stats_summary || '';
    const cleanEffect = getCleanEffect(selectedEquippedItem);
    return {
      modSlots,
      showMods,
      gearPC,
      wardBadges,
      detailBadges,
      seasonalBadges,
      statsSummary,
      cleanEffect,
    };
  }, [selectedEquippedItem, t, scenario]);

  const showOverCapChip = Boolean(isOverCapacity || combatSummary?.is_over_capacity);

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
            <span className="leading-relaxed whitespace-pre-line text-xs">{useFeedback.text}</span>
            {onDismissFeedback && (
              <button
                type="button"
                onClick={onDismissFeedback}
                aria-label={t('common.close', 'Close')}
                className="text-gray-300 hover:text-white shrink-0"
              >
                <X size={12} aria-hidden="true" />
              </button>
            )}
          </div>
        )}

        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
          {/* Left Pane (7 cols): Roomy Grouped Slot Grid */}
          <div className="lg:col-span-7 space-y-3 min-w-0">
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

          {/* Right Pane (5 cols): Stat Summary + Unified Slot Inspector + Equippable Tray */}
          <div className="lg:col-span-5 space-y-3 min-w-0">
            <div
              data-testid="equipment-stat-summary"
              className="rounded-lg border border-fantasy-border/45 bg-black/45 p-2.5 space-y-2"
            >
              <div className="flex flex-wrap items-center justify-between gap-1.5">
                <h3 className="text-[11px] font-bold uppercase tracking-wider text-fantasy-accent leading-snug">
                  {t('inventory.stat_summary', 'Stat Summary')}
                </h3>
                <div className="flex flex-wrap items-center gap-1">
                  {showOverCapChip && (
                    <span className="inline-flex items-center gap-1 text-[11px] font-semibold px-1.5 py-0.5 rounded bg-red-950/75 border border-red-700/60 text-red-200 leading-snug">
                      <AlertTriangle size={10} aria-hidden="true" />
                      <span>{t('inventory.overencumbered', 'Overencumbered')}</span>
                    </span>
                  )}
                  {Number(combatSummary?.block_chance || 0) > 0 && (
                    <span className="text-[11px] font-mono font-semibold px-1.5 py-0.5 rounded bg-cyan-950/60 border border-cyan-700/50 text-cyan-200 leading-snug">
                      BLOCK {combatSummary.block_chance}%
                    </span>
                  )}
                </div>
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-3 gap-1.5">
                {summaryCells.map((cell) => (
                  <div
                    key={cell.label}
                    className="rounded border border-fantasy-border/35 bg-black/50 px-2 py-1 flex items-center justify-between gap-1"
                  >
                    <span className="text-[11px] font-bold text-gray-300">{cell.label}</span>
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
                        className={`text-[11px] font-mono font-semibold px-1.5 py-0.5 rounded border leading-snug ${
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

            {/* Unified Selected Slot Inspector */}
            {selectedSlot && selectedEquippedItem && inspectorData ? (
              <div
                data-testid="expanded-equipped-inspector"
                className="rounded-lg border border-fantasy-accent/45 bg-black/50 p-3 space-y-2 min-w-0"
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0 space-y-0.5">
                    <span className="text-[11px] font-bold uppercase tracking-wider text-fantasy-accent block leading-snug">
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

                {(inspectorData.statsSummary || inspectorData.cleanEffect) && (
                  <p className="text-xs text-gray-200 leading-snug break-words">
                    {inspectorData.statsSummary || inspectorData.cleanEffect}
                  </p>
                )}

                {(inspectorData.showMods ||
                  inspectorData.gearPC.isPurifiedRelic ||
                  inspectorData.detailBadges.length > 0 ||
                  inspectorData.seasonalBadges.length > 0) && (
                  <div className="flex flex-wrap items-center gap-1">
                    {inspectorData.showMods && (
                      <span className="inline-flex items-center gap-1 text-[11px] font-semibold px-1.5 py-0.5 rounded bg-cyan-950/70 text-cyan-200 border border-cyan-700/55 leading-snug">
                        <span className="inline-flex items-center gap-0.5" aria-hidden="true">
                          {Array.from({
                            length: Math.max(inspectorData.modSlots.max, inspectorData.modSlots.used),
                          }).map((_, idx) => (
                            <span
                              key={idx}
                              className={`w-1.5 h-1.5 rounded-full border ${
                                idx < inspectorData.modSlots.used
                                  ? 'bg-cyan-300 border-cyan-200'
                                  : 'bg-transparent border-cyan-500/60'
                              }`}
                            />
                          ))}
                        </span>
                        <span>
                          {t('equipment.mod_slots', {
                            used: inspectorData.modSlots.used,
                            max: inspectorData.modSlots.max,
                            defaultValue: `Mods ${inspectorData.modSlots.used}/${inspectorData.modSlots.max}`,
                          })}
                        </span>
                      </span>
                    )}
                    {inspectorData.gearPC.isPurifiedRelic && (
                      <span className="inline-flex items-center gap-1 text-[11px] font-semibold px-1.5 py-0.5 rounded bg-emerald-950/75 text-emerald-200 border border-emerald-700/55 leading-snug">
                        <ShieldCheck size={10} aria-hidden="true" />
                        <span>{t('equipment.purified_relic', 'Purified Relic')}</span>
                      </span>
                    )}
                    {inspectorData.detailBadges.map((badge) => {
                      const toneCls =
                        SEASONAL_BADGE_TONE_CLASSES[badge.tone] ||
                        'bg-slate-900/75 text-slate-200 border-slate-600/60';
                      return (
                        <span
                          key={`modal-det-${selectedSlot}-${badge.key}`}
                          className={`text-[11px] px-1.5 py-0.5 rounded border font-semibold leading-snug ${toneCls}`}
                        >
                          {badge.label}
                        </span>
                      );
                    })}
                    {inspectorData.seasonalBadges.map((badge) => {
                      const toneCls =
                        SEASONAL_BADGE_TONE_CLASSES[badge.tone] || SEASONAL_BADGE_TONE_CLASSES.amber;
                      return (
                        <span
                          key={`modal-seas-${selectedSlot}-${badge.key}`}
                          data-testid={`item-seasonal-badge-${badge.key}`}
                          className={`text-[11px] px-1.5 py-0.5 rounded border font-semibold leading-snug ${toneCls}`}
                        >
                          {t(`inventory.seasonal_badge.${badge.key}`, badge.label || badge.key)}
                        </span>
                      );
                    })}
                  </div>
                )}

                {inspectorData.wardBadges.length > 0 && (
                  <div className="space-y-1">
                    <span className="text-[11px] font-bold uppercase tracking-wider text-gray-300 block leading-snug">
                      {t('equipment.grouped_wards', 'Grouped Wards')}
                    </span>
                    <div className="flex flex-wrap gap-1">
                      {inspectorData.wardBadges.map((wb) => (
                        <span
                          key={wb.key}
                          className={`text-[11px] font-semibold px-1.5 py-0.5 rounded border leading-snug ${
                            SEASONAL_BADGE_TONE_CLASSES[wb.tone] || SEASONAL_BADGE_TONE_CLASSES.cyan
                          }`}
                        >
                          {wb.label}
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                {inspectorData.modSlots.installed.length > 0 && (
                  <div className="space-y-1">
                    <span className="text-[11px] font-bold uppercase tracking-wider text-cyan-200 block leading-snug">
                      {t('equipment.installed_mods', 'Installed Mods')}
                    </span>
                    <div className="space-y-1">
                      {inspectorData.modSlots.installed.map((mod) => {
                        const modDeltas = formatModDeltaSummary(mod.deltas, t, scenario);
                        return (
                          <div
                            key={`modal-mod-${mod.mod_id}`}
                            className="rounded border border-cyan-800/50 bg-slate-950/60 px-2 py-1 space-y-0.5"
                          >
                            <div className="flex flex-wrap items-center gap-1.5 text-xs">
                              <span className="font-semibold text-gray-100 leading-snug">
                                {resolveModLabel(t, mod)}
                              </span>
                              {mod.mount_group && (
                                <span className="text-[11px] px-1.5 py-0.5 rounded bg-cyan-950/60 text-cyan-200 border border-cyan-800/55 leading-snug">
                                  {resolveMountGroupLabel(t, mod.mount_group)}
                                </span>
                              )}
                            </div>
                            {modDeltas.length > 0 && (
                              <p className="text-xs text-gray-200 leading-snug break-words">
                                {modDeltas.join(' • ')}
                              </p>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  </div>
                )}

                {inspectorData.gearPC.signaturePassive && (
                  <div className="rounded border border-violet-700/50 bg-violet-950/35 px-2 py-1.5 space-y-0.5">
                    <div className="flex flex-wrap items-center gap-1 text-[11px] font-bold uppercase tracking-wider text-violet-200 leading-snug">
                      <Sparkles size={11} aria-hidden="true" />
                      <span>
                        {t('equipment.signature_passive', 'Signature Passive')}:{' '}
                        {inspectorData.gearPC.signaturePassive.name}
                      </span>
                    </div>
                    {formatSignaturePassiveSummary(
                      inspectorData.gearPC.signaturePassive,
                      t,
                      scenario
                    ) && (
                      <p className="text-xs text-violet-100 leading-snug break-words">
                        {formatSignaturePassiveSummary(
                          inspectorData.gearPC.signaturePassive,
                          t,
                          scenario
                        )}
                      </p>
                    )}
                  </div>
                )}

                {inspectorData.gearPC.anomalousPassives.length > 0 && (
                  <div className="rounded border border-purple-700/50 bg-purple-950/35 px-2 py-1.5 space-y-1">
                    <span className="text-[11px] font-bold uppercase tracking-wider text-purple-200 block leading-snug">
                      {t('equipment.anomalous_passives', 'Anomalous Passives')}
                    </span>
                    <div className="flex flex-wrap gap-1">
                      {inspectorData.gearPC.anomalousPassives.map((pEntry, idx) => (
                        <span
                          key={`modal-ap-${idx}`}
                          className="text-[11px] text-purple-100 bg-purple-950/60 border border-purple-700/50 rounded px-1.5 py-0.5 leading-snug"
                        >
                          {pEntry.label}
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                {inspectorData.gearPC.grantedSpell?.name && (
                  <div className="rounded border border-sky-700/50 bg-sky-950/35 px-2 py-1 text-xs text-sky-200 leading-snug">
                    <span className="font-bold">
                      {t('equipment.granted_spell', 'Granted Spell')}:
                    </span>{' '}
                    {inspectorData.gearPC.grantedSpell.name}
                  </div>
                )}

                {inspectorData.gearPC.isCursed && inspectorData.gearPC.cursedDrawback && (
                  <div className="flex items-start gap-1.5 rounded border border-rose-700/60 bg-rose-950/55 px-2 py-1.5 text-xs text-rose-200 leading-snug">
                    <AlertTriangle size={12} className="shrink-0 mt-0.5" aria-hidden="true" />
                    <span className="break-words">{inspectorData.gearPC.cursedDrawback.label}</span>
                  </div>
                )}
              </div>
            ) : (
              <div className="rounded-lg border border-fantasy-border/35 bg-black/30 p-3 space-y-1">
                <h3 className="text-[11px] font-bold uppercase tracking-wider text-gray-300 leading-snug">
                  {t('inventory.slot_inspector', 'Slot Inspector')}
                </h3>
                <p className="text-xs text-gray-300 leading-snug">
                  {t(
                    'inventory.select_slot_prompt',
                    'Select any slot on the left to inspect its stats, mods, and passives, or filter matching backpack gear.'
                  )}
                </p>
              </div>
            )}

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
              scenario={scenario}
            />
          </div>
        </div>
      </div>
    </AcrylicModal>
  );
};

export default EquipmentExpandedModal;

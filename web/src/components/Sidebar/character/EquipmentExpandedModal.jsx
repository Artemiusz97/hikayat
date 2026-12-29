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
  extractGearPassivesAndCurse,
  extractModSlotSummary,
  formatGroupedWardBadge,
  getEffectiveVisibleSlots,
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
    const hasContent =
      showMods ||
      wardBadges.length > 0 ||
      Boolean(gearPC.signaturePassive) ||
      gearPC.anomalousPassives.length > 0 ||
      Boolean(gearPC.grantedSpell?.name) ||
      gearPC.isPurifiedRelic ||
      gearPC.isCursed;
    return hasContent ? { modSlots, showMods, gearPC, wardBadges } : null;
  }, [selectedEquippedItem, t, scenario]);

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

            {inspectorData && selectedEquippedItem && (
              <div
                data-testid="expanded-equipped-inspector"
                className="rounded-lg border border-fantasy-accent/40 bg-black/50 p-2.5 space-y-2 min-w-0"
              >
                <div className="flex flex-wrap items-center justify-between gap-1.5">
                  <span className="text-[10.5px] font-bold uppercase tracking-wider text-fantasy-accent leading-snug">
                    {selectedEquippedItem.name}
                  </span>
                  <div className="flex flex-wrap items-center gap-1">
                    {inspectorData.showMods && (
                      <span className="inline-flex items-center gap-1 text-[9.5px] font-semibold px-1.5 py-0.5 rounded bg-cyan-950/70 text-cyan-200 border border-cyan-700/55 leading-snug">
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
                      <span className="inline-flex items-center gap-1 text-[9.5px] font-semibold px-1.5 py-0.5 rounded bg-emerald-950/75 text-emerald-200 border border-emerald-700/55 leading-snug">
                        <ShieldCheck size={10} aria-hidden="true" />
                        <span>{t('equipment.purified_relic', 'Purified Relic')}</span>
                      </span>
                    )}
                  </div>
                </div>

                {inspectorData.wardBadges.length > 0 && (
                  <div className="space-y-1">
                    <span className="text-[9.5px] font-bold uppercase tracking-wider text-gray-400 block leading-snug">
                      {t('equipment.grouped_wards', 'Grouped Wards')}
                    </span>
                    <div className="flex flex-wrap gap-1">
                      {inspectorData.wardBadges.map((wb) => (
                        <span
                          key={wb.key}
                          className={`text-[10px] font-semibold px-1.5 py-0.5 rounded border leading-snug ${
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
                    <span className="text-[9.5px] font-bold uppercase tracking-wider text-cyan-300 block leading-snug">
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
                            <div className="flex flex-wrap items-center gap-1.5 text-[10.5px]">
                              <span className="font-semibold text-gray-100 leading-snug">
                                {resolveModLabel(t, mod)}
                              </span>
                              {mod.mount_group && (
                                <span className="text-[9.5px] px-1.5 py-0.5 rounded bg-cyan-950/60 text-cyan-200 border border-cyan-800/55 leading-snug">
                                  {resolveMountGroupLabel(t, mod.mount_group)}
                                </span>
                              )}
                            </div>
                            {modDeltas.length > 0 && (
                              <p className="text-[10px] text-gray-300 leading-snug break-words">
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
                    <div className="flex flex-wrap items-center gap-1 text-[10px] font-bold uppercase tracking-wider text-violet-300 leading-snug">
                      <Sparkles size={10} aria-hidden="true" />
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
                      <p className="text-[10.5px] text-violet-100 leading-snug break-words">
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
                    <span className="text-[10px] font-bold uppercase tracking-wider text-purple-300 block leading-snug">
                      {t('equipment.anomalous_passives', 'Anomalous Passives')}
                    </span>
                    <div className="flex flex-wrap gap-1">
                      {inspectorData.gearPC.anomalousPassives.map((pEntry, idx) => (
                        <span
                          key={`modal-ap-${idx}`}
                          className="text-[10px] text-purple-100 bg-purple-950/60 border border-purple-700/50 rounded px-1.5 py-0.5 leading-snug"
                        >
                          {pEntry.label}
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                {inspectorData.gearPC.grantedSpell?.name && (
                  <div className="rounded border border-sky-700/50 bg-sky-950/35 px-2 py-1 text-[10.5px] text-sky-200 leading-snug">
                    <span className="font-bold">
                      {t('equipment.granted_spell', 'Granted Spell')}:
                    </span>{' '}
                    {inspectorData.gearPC.grantedSpell.name}
                  </div>
                )}

                {inspectorData.gearPC.isCursed && inspectorData.gearPC.cursedDrawback && (
                  <div className="flex items-start gap-1.5 rounded border border-rose-700/60 bg-rose-950/55 px-2 py-1.5 text-[10.5px] text-rose-200 leading-snug">
                    <AlertTriangle size={12} className="shrink-0 mt-0.5" aria-hidden="true" />
                    <span className="break-words">{inspectorData.gearPC.cursedDrawback.label}</span>
                  </div>
                )}
              </div>
            )}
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
              scenario={scenario}
            />
          </div>
        </div>
      </div>
    </AcrylicModal>
  );
};

export default EquipmentExpandedModal;

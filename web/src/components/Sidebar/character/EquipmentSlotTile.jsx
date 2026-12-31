import { useTranslation } from 'react-i18next';
import { AlertTriangle, Lock, Plus, ShieldCheck, Sparkles, X } from 'lucide-react';
import {
  extractGearPassivesAndCurse,
  extractModSlotSummary,
  getSlotIcon,
  getSlotLabel,
  getSlotTestId,
} from './equipmentHelpers';

const EquipmentSlotTile = ({
  slot,
  equippedItem = null,
  slotState = null,
  isSelected = false,
  isBusy = false,
  compactEmpty = false,
  onSelectSlot,
  onSelectBlocker,
  onUnequip,
  scenario = null,
}) => {
  const { t } = useTranslation();
  const Icon = getSlotIcon(slot);
  const slotLabel = getSlotLabel(slot, t);

  const isOccupied = Boolean(equippedItem);
  const isLocked = !isOccupied && slotState?.status === 'locked' && Boolean(slotState?.locked_by);
  const status = isOccupied ? 'occupied' : isLocked ? 'locked' : 'empty';
  const isPactLocked = Boolean(equippedItem?.is_pact_locked);
  const blockerLabel = slotState?.locked_by ? getSlotLabel(slotState.locked_by, t) : '';
  const modSlots = isOccupied ? extractModSlotSummary(equippedItem) : null;
  const gearPC = isOccupied ? extractGearPassivesAndCurse(equippedItem, t, scenario) : null;
  const showModPips = Boolean(
    modSlots && ((modSlots.eligible && modSlots.max > 0) || modSlots.used > 0)
  );
  const hasPassives = Boolean(
    gearPC && (gearPC.signaturePassive || gearPC.anomalousPassives.length > 0)
  );

  const handleTileClick = () => {
    if (isLocked && slotState?.locked_by) {
      onSelectBlocker?.(slotState.locked_by);
      return;
    }
    onSelectSlot?.(slot);
  };

  const containerTone = isSelected
    ? 'border-fantasy-accent bg-fantasy-accent/15 ring-1 ring-fantasy-accent/45'
    : isOccupied
      ? 'border-fantasy-accent/40 bg-black/55 hover:border-fantasy-accent/70'
      : isLocked
        ? 'border-amber-800/45 bg-black/25 opacity-75 hover:opacity-95 hover:border-amber-600/60'
        : compactEmpty
          ? 'border-dashed border-fantasy-border/55 bg-black/20 hover:border-fantasy-accent/50 hover:bg-black/35'
          : 'border-fantasy-border/45 bg-black/30 hover:border-fantasy-accent/45 hover:bg-black/45';

  if (compactEmpty && !isOccupied && !isLocked) {
    return (
      <div
        data-testid={getSlotTestId(slot)}
        data-slot-name={slot}
        data-slot-status={status}
        className={`group relative rounded-lg border transition-colors min-w-0 ${containerTone}`}
      >
        <button
          type="button"
          onClick={handleTileClick}
          aria-pressed={isSelected}
          title={slotLabel}
          className="w-full min-w-0 text-left px-2.5 py-1.5 flex items-center gap-1.5 rounded-lg focus-visible:outline focus-visible:outline-2 focus-visible:outline-fantasy-accent"
        >
          <Plus size={12} className="text-gray-400 shrink-0" aria-hidden="true" />
          <span className="min-w-0 flex-1 text-[11px] font-semibold uppercase tracking-wider leading-snug break-words text-gray-300">
            {slotLabel}
          </span>
        </button>
      </div>
    );
  }

  return (
    <div
      data-testid={getSlotTestId(slot)}
      data-slot-name={slot}
      data-slot-status={status}
      className={`group relative rounded-lg border transition-colors min-w-0 ${containerTone}`}
    >
      <button
        type="button"
        onClick={handleTileClick}
        aria-pressed={isSelected}
        title={isLocked && slotState?.lock_reason ? slotState.lock_reason : equippedItem?.name || slotLabel}
        className={`w-full min-w-0 text-left p-2 flex flex-col justify-start gap-1 rounded-lg focus-visible:outline focus-visible:outline-2 focus-visible:outline-fantasy-accent ${
          isOccupied ? 'pr-7' : ''
        }`}
      >
        <div className="flex items-start gap-1.5 min-w-0 w-full">
          {isLocked ? (
            <Lock size={12} className="text-amber-400 shrink-0 mt-0.5" aria-hidden="true" />
          ) : (
            <Icon
              size={13}
              className={`shrink-0 mt-0.5 ${isOccupied ? 'text-fantasy-accent' : 'text-gray-400'}`}
              aria-hidden="true"
            />
          )}
          <span className="min-w-0 flex-1 text-[11px] font-bold uppercase tracking-wider leading-snug break-words text-gray-300">
            {slotLabel}
          </span>
        </div>

        <div className="min-w-0 w-full space-y-1">
          {isOccupied ? (
            <>
              <span
                className="text-xs font-semibold text-gray-100 leading-snug break-words block"
                title={equippedItem.name}
              >
                {equippedItem.name}
              </span>
              {(showModPips || gearPC?.isPurifiedRelic || gearPC?.isCursed || hasPassives) && (
                <div className="flex flex-wrap items-center gap-1 pt-0.5">
                  {showModPips && (
                    <span className="inline-flex items-center gap-1 text-[11px] font-semibold px-1.5 py-0.5 rounded bg-cyan-950/70 text-cyan-200 border border-cyan-700/55 leading-snug">
                      <span className="inline-flex items-center gap-0.5" aria-hidden="true">
                        {Array.from({ length: Math.max(modSlots.max, modSlots.used) }).map((_, idx) => (
                          <span
                            key={idx}
                            className={`w-1.5 h-1.5 rounded-full border ${
                              idx < modSlots.used
                                ? 'bg-cyan-300 border-cyan-200'
                                : 'bg-transparent border-cyan-500/60'
                            }`}
                          />
                        ))}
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
                  {hasPassives && (
                    <span className="inline-flex items-center gap-0.5 text-[11px] font-semibold px-1.5 py-0.5 rounded bg-violet-950/70 text-violet-200 border border-violet-700/55 leading-snug">
                      <Sparkles size={10} aria-hidden="true" />
                      <span>
                        {gearPC?.signaturePassive
                          ? t('equipment.signature_passive', 'Signature Passive')
                          : t('equipment.anomalous_passives', 'Anomalous Passives')}
                      </span>
                    </span>
                  )}
                  {gearPC?.isPurifiedRelic && (
                    <span className="inline-flex items-center gap-0.5 text-[11px] font-semibold px-1.5 py-0.5 rounded bg-emerald-950/75 text-emerald-200 border border-emerald-700/55 leading-snug">
                      <ShieldCheck size={10} aria-hidden="true" />
                      <span>{t('equipment.purified_relic', 'Purified Relic')}</span>
                    </span>
                  )}
                  {gearPC?.isCursed && (
                    <span className="inline-flex items-center gap-0.5 text-[11px] font-semibold px-1.5 py-0.5 rounded bg-rose-950/80 text-rose-200 border border-rose-700/60 leading-snug">
                      <AlertTriangle size={10} aria-hidden="true" />
                      <span>{t('equipment.cursed_relic', 'Cursed Relic')}</span>
                    </span>
                  )}
                </div>
              )}
            </>
          ) : isLocked ? (
            <span className="text-[11px] text-amber-300 leading-snug break-words block">
              {t('inventory.locked_by', {
                blocker: blockerLabel,
                defaultValue: `Locked by ${blockerLabel}`,
              })}
            </span>
          ) : (
            <span className="text-[11px] text-gray-400 italic leading-snug break-words block">
              {t('inventory.empty_slot', 'Empty Slot')}
            </span>
          )}
        </div>
      </button>

      {isOccupied &&
        (isPactLocked ? (
          <span
            className="absolute top-1.5 right-1.5 px-1 py-0.5 rounded bg-rose-950/90 border border-rose-600/60 text-rose-200 text-[11px] leading-none"
            title={t(
              'contracts.pact_bound_locked',
              'Bound to an active Entity Contract — sever the covenant to remove.'
            )}
            aria-label={t('contracts.pact_bound', 'Pact-Bound')}
          >
            🔒
          </span>
        ) : (
          <button
            type="button"
            disabled={isBusy}
            onClick={() => onUnequip?.(slot)}
            aria-label={`${t('inventory.unequip', 'Unequip')} ${slotLabel}`}
            title={t('inventory.unequip', 'Unequip')}
            className="hk-hover-reveal absolute top-1.5 right-1.5 w-5 h-5 rounded grid place-items-center bg-black/70 hover:bg-red-950/75 text-gray-300 hover:text-red-200 border border-fantasy-border/50 hover:border-red-700/60 transition-colors disabled:opacity-40"
          >
            <X size={11} aria-hidden="true" />
          </button>
        ))}
    </div>
  );
};

export default EquipmentSlotTile;

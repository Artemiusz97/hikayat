import { useTranslation } from 'react-i18next';
import { Lock, X } from 'lucide-react';
import { getSlotIcon, getSlotLabel, getSlotTestId } from './equipmentHelpers';

const EquipmentSlotTile = ({
  slot,
  equippedItem = null,
  slotState = null,
  isSelected = false,
  isBusy = false,
  onSelectSlot,
  onSelectBlocker,
  onUnequip,
}) => {
  const { t } = useTranslation();
  const Icon = getSlotIcon(slot);
  const slotLabel = getSlotLabel(slot, t);

  const isOccupied = Boolean(equippedItem);
  const isLocked = !isOccupied && slotState?.status === 'locked' && Boolean(slotState?.locked_by);
  const status = isOccupied ? 'occupied' : isLocked ? 'locked' : 'empty';
  const isPactLocked = Boolean(equippedItem?.is_pact_locked);
  const blockerLabel = slotState?.locked_by ? getSlotLabel(slotState.locked_by, t) : '';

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
        : 'border-fantasy-border/45 bg-black/30 hover:border-fantasy-accent/45 hover:bg-black/45';

  return (
    <div
      data-testid={getSlotTestId(slot)}
      data-slot-name={slot}
      data-slot-status={status}
      className={`relative rounded-lg border transition-colors min-w-0 ${containerTone}`}
    >
      <button
        type="button"
        onClick={handleTileClick}
        aria-pressed={isSelected}
        title={isLocked && slotState?.lock_reason ? slotState.lock_reason : equippedItem?.name || slotLabel}
        className={`w-full min-w-0 h-full text-left p-2 flex flex-col justify-between gap-1 rounded-lg focus-visible:outline focus-visible:outline-2 focus-visible:outline-fantasy-accent ${
          isOccupied ? 'pr-7' : ''
        }`}
      >
        <div className="flex items-start gap-1.5 min-w-0 w-full">
          {isLocked ? (
            <Lock size={12} className="text-amber-400 shrink-0 mt-0.5" aria-hidden="true" />
          ) : (
            <Icon
              size={13}
              className={`shrink-0 mt-0.5 ${isOccupied ? 'text-fantasy-accent' : 'text-gray-500'}`}
              aria-hidden="true"
            />
          )}
          <span className="min-w-0 flex-1 text-[10px] font-bold uppercase tracking-wider leading-snug break-words text-gray-300">
            {slotLabel}
          </span>
        </div>

        <div className="min-w-0 w-full">
          {isOccupied ? (
            <span
              className="text-xs font-semibold text-gray-100 leading-snug break-words block"
              title={equippedItem.name}
            >
              {equippedItem.name}
            </span>
          ) : isLocked ? (
            <span className="text-[10.5px] text-amber-300/90 leading-snug break-words block">
              {t('inventory.locked_by', {
                blocker: blockerLabel,
                defaultValue: `Locked by ${blockerLabel}`,
              })}
            </span>
          ) : (
            <span className="text-[10.5px] text-gray-500 italic leading-snug break-words block">
              {t('inventory.empty_slot', 'Empty Slot')}
            </span>
          )}
        </div>
      </button>

      {isOccupied &&
        (isPactLocked ? (
          <span
            className="absolute top-1.5 right-1.5 px-1 py-0.5 rounded bg-rose-950/90 border border-rose-600/60 text-rose-200 text-[10px] leading-none"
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
            className="absolute top-1.5 right-1.5 w-5 h-5 rounded grid place-items-center bg-black/70 hover:bg-red-950/75 text-gray-400 hover:text-red-300 border border-fantasy-border/50 hover:border-red-700/60 transition-colors disabled:opacity-40"
          >
            <X size={11} aria-hidden="true" />
          </button>
        ))}
    </div>
  );
};

export default EquipmentSlotTile;

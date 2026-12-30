import { useMemo } from 'react';
import { useTranslation } from 'react-i18next';
import { AlertTriangle, Package } from 'lucide-react';
import { MotionButton } from '../../Common/MotionPrimitives';
import { formatScenarioCurrency } from '../../../utils/currency';
import { stripEnvelopeTags } from '../../../utils/consumables';
import {
  BULK_SELL_MAX_ITEMS,
  BUYBACK_CAP_DISPLAY,
  getQualityBadgeLabel,
  isLowerTierSellItem,
} from './merchantUtils';

const MerchantSellTab = ({
  sellableItems,
  scenarioKey,
  busyKey,
  selectedIds,
  onSetSelectedIds,
  onSellSingle,
  onSellBulk,
}) => {
  const { t } = useTranslation();

  const items = useMemo(
    () => (Array.isArray(sellableItems) ? sellableItems : []),
    [sellableItems]
  );

  const selectedSet = useMemo(() => new Set(selectedIds), [selectedIds]);
  const eligibleItems = useMemo(
    () => items.filter((it) => it && it.can_sell !== false),
    [items]
  );
  const selectedTotal = useMemo(
    () =>
      items.reduce(
        (sum, it) => (it && it.can_sell !== false && selectedSet.has(it.id) ? sum + Number(it.sell_price || 0) : sum),
        0
      ),
    [items, selectedSet]
  );
  const hasAnySelected = selectedIds.length > 0;
  const atBulkLimit = selectedIds.length >= BULK_SELL_MAX_ITEMS;
  const overBulkLimit = selectedIds.length > BULK_SELL_MAX_ITEMS;
  const showBuybackWarning = selectedIds.length > BUYBACK_CAP_DISPLAY;
  const isBulkBusy = busyKey === 'sell-bulk';

  const toggleItem = (itemId) => {
    if (selectedSet.has(itemId)) {
      onSetSelectedIds(selectedIds.filter((id) => id !== itemId));
    } else if (selectedIds.length < BULK_SELL_MAX_ITEMS) {
      onSetSelectedIds([...selectedIds, itemId]);
    }
  };

  if (items.length === 0) {
    return (
      <div className="text-center py-10 text-gray-300">
        <Package size={24} className="mx-auto mb-1.5 text-gray-400" aria-hidden="true" />
        <p className="text-xs">
          {t('merchant.no_sellable', 'No unequipped sellable items in your pack.')}
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-2 pb-1">
      {/* Smart Sell Presets & Bulk CTA */}
      <div className="pb-2 border-b border-fantasy-border/35 flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() =>
              onSetSelectedIds(eligibleItems.slice(0, BULK_SELL_MAX_ITEMS).map((it) => it.id))
            }
            className="px-2.5 py-1 rounded-lg bg-gray-500/10 hover:bg-gray-500/20 border border-fantasy-border/45 text-xs font-semibold text-gray-200 leading-snug cursor-pointer"
          >
            {t('merchant.select_all', 'Select All')}
          </button>
          <button
            type="button"
            disabled={!hasAnySelected}
            onClick={() => onSetSelectedIds([])}
            className="px-2.5 py-1 rounded-lg bg-gray-500/10 hover:bg-gray-500/20 border border-fantasy-border/45 text-xs font-semibold text-gray-200 leading-snug disabled:opacity-40 cursor-pointer"
          >
            {t('merchant.clear_selection', 'Clear')}
          </button>
          <button
            type="button"
            data-testid="sell-preset-specialist"
            onClick={() =>
              onSetSelectedIds(
                eligibleItems
                  .filter((it) => Boolean(it.is_specialist))
                  .slice(0, BULK_SELL_MAX_ITEMS)
                  .map((it) => it.id)
              )
            }
            className="px-2.5 py-1 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/45 text-xs font-semibold text-emerald-200 leading-snug cursor-pointer"
          >
            {t('merchant.select_specialist_preset', 'Select Specialist (+20%)')}
          </button>
          <button
            type="button"
            data-testid="sell-preset-lower-tier"
            onClick={() =>
              onSetSelectedIds(
                eligibleItems
                  .filter(isLowerTierSellItem)
                  .slice(0, BULK_SELL_MAX_ITEMS)
                  .map((it) => it.id)
              )
            }
            className="px-2.5 py-1 rounded-lg bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/45 text-xs font-semibold text-amber-200 leading-snug cursor-pointer"
          >
            {t('merchant.select_lower_tier_preset', 'Select Lower-Tier (Q1/T3)')}
          </button>
        </div>

        <MotionButton
          data-testid="sell-bulk-btn"
          disabled={!hasAnySelected || overBulkLimit || Boolean(busyKey)}
          onClick={() => onSellBulk(selectedIds)}
          className="px-3 py-1.5 rounded-lg bg-emerald-500/20 hover:bg-emerald-500/30 text-emerald-200 border border-emerald-500/50 text-xs font-bold font-mono tabular-nums disabled:opacity-40 leading-snug cursor-pointer"
        >
          {isBulkBusy
            ? '...'
            : hasAnySelected
              ? t('merchant.sell_selected_cta', {
                  count: selectedIds.length,
                  price: formatScenarioCurrency(selectedTotal, scenarioKey),
                  defaultValue: `Sell Selected (${selectedIds.length}) +${formatScenarioCurrency(selectedTotal, scenarioKey)}`,
                })
              : t('merchant.sell_selected_short', 'Sell Selected')}
        </MotionButton>
      </div>

      {eligibleItems.length > BULK_SELL_MAX_ITEMS && atBulkLimit && (
        <div
          data-testid="bulk-sell-max-notice"
          className="rounded-xl border border-sky-500/45 bg-sky-500/10 px-3 py-1.5 text-xs text-sky-100 leading-snug"
        >
          {t('merchant.bulk_sell_max_limit', {
            max: BULK_SELL_MAX_ITEMS,
            defaultValue: `Bulk sell is capped at ${BULK_SELL_MAX_ITEMS} items per transaction.`,
          })}
        </div>
      )}

      {showBuybackWarning && (
        <div
          data-testid="buyback-cap-warning"
          role="alert"
          className="rounded-xl border border-amber-500/50 bg-amber-500/15 px-3 py-2 text-xs text-amber-100 flex items-start gap-2"
        >
          <AlertTriangle size={14} className="text-amber-300 shrink-0 mt-0.5" aria-hidden="true" />
          <span className="leading-snug">
            {t('merchant.buyback_cap_warning', {
              count: selectedIds.length,
              cap: BUYBACK_CAP_DISPLAY,
              defaultValue: `${selectedIds.length} items selected — Same-Day Buyback keeps only the ${BUYBACK_CAP_DISPLAY} highest-payout items.`,
            })}
          </span>
        </div>
      )}

      <div className="divide-y divide-fantasy-border/30">
        {items.map((item) => {
          const isCursedBlocked = item.can_sell === false;
          const isChecked = !isCursedBlocked && selectedSet.has(item.id);
          const isSelling = busyKey === `sell:${item.id}`;
          const qualityLabel = getQualityBadgeLabel(item);
          const sellDesc =
            item.clean_effect || stripEnvelopeTags(item.description || item.effect || '');
          const bestBuyer = item.best_buyer_hint && typeof item.best_buyer_hint === 'object'
            ? item.best_buyer_hint
            : null;
          const bestBuyerText = bestBuyer
            ? bestBuyer.nearby_open_shop_name
              ? t('merchant.best_buyer_hint_shop', {
                  craft: bestBuyer.preferred_craft_label,
                  shop: bestBuyer.nearby_open_shop_name,
                  defaultValue: `Best buyer: ${bestBuyer.preferred_craft_label} (+20%) — ${bestBuyer.nearby_open_shop_name}`,
                })
              : t('merchant.best_buyer_hint', {
                  craft: bestBuyer.preferred_craft_label,
                  defaultValue: `Best buyer: ${bestBuyer.preferred_craft_label} (+20%)`,
                })
            : '';

          return (
            <div
              key={item.id}
              data-testid={`sell-row-${item.id}`}
              className={`py-2.5 flex flex-wrap items-start justify-between gap-3 ${
                isCursedBlocked ? 'opacity-75' : ''
              }`}
            >
              <div className="flex items-start gap-2.5 min-w-0 flex-1">
                <input
                  type="checkbox"
                  checked={isChecked}
                  disabled={isCursedBlocked || Boolean(busyKey) || (!isChecked && atBulkLimit)}
                  aria-label={t('merchant.select_item_aria', {
                    name: item.name,
                    defaultValue: `Select ${item.name}`,
                  })}
                  onChange={() => toggleItem(item.id)}
                  className="mt-1 h-4 w-4 rounded border-fantasy-border bg-gray-900 text-emerald-500 accent-emerald-500 shrink-0 disabled:cursor-not-allowed"
                />

                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex items-center flex-wrap gap-1.5">
                    <span className="font-semibold text-sm text-gray-100 leading-snug">
                      {item.name}
                    </span>
                    {qualityLabel && (
                      <span className="text-[11px] px-1.5 py-0.5 rounded bg-amber-950/65 text-amber-200 border border-amber-600/45 font-mono leading-none">
                        {qualityLabel}
                      </span>
                    )}
                    {item.tier && (
                      <span className="text-[11px] px-1.5 py-0.5 rounded bg-indigo-950/70 text-indigo-200 border border-indigo-700/50 font-mono leading-none">
                        T{item.tier}
                      </span>
                    )}
                    <span className="text-[11px] px-1.5 py-0.5 rounded-md bg-gray-500/15 text-gray-200 border border-fantasy-border/45 font-mono leading-none">
                      {item.item_type || 'Item'}
                    </span>
                    {item.is_specialist && !isCursedBlocked && (
                      <span className="text-[11px] px-1.5 py-0.5 rounded-full bg-emerald-500/15 text-emerald-200 border border-emerald-500/45 font-semibold leading-none">
                        {t('merchant.specialist_bonus_badge', 'Specialist +20%')}
                      </span>
                    )}
                    {item.anti_arbitrage_capped && !isCursedBlocked && (
                      <span className="text-[11px] px-1.5 py-0.5 rounded bg-gray-800/75 text-gray-300 border border-fantasy-border/50 font-mono leading-none">
                        {t('merchant.anti_arbitrage_cap_badge', '50% cap')}
                      </span>
                    )}
                    {isCursedBlocked && (
                      <span className="text-[11px] px-1.5 py-0.5 rounded-full bg-rose-950/75 text-rose-200 border border-rose-600/50 font-semibold leading-none">
                        {t('merchant.cursed_relic_blocked', 'Unpurified cursed relic')}
                      </span>
                    )}
                  </div>

                  {sellDesc && (
                    <p className="text-xs text-gray-300 leading-snug">{sellDesc}</p>
                  )}

                  {isCursedBlocked ? (
                    <p className="text-xs text-rose-200 leading-snug">
                      {item.sell_blocked_reason ||
                        t(
                          'merchant.cursed_relic_hint_default',
                          'Purify at a Workshop or Shrine, or fence at a Black Market / Cult / Spirit Curio stall.'
                        )}
                    </p>
                  ) : (
                    bestBuyerText && (
                      <p className="text-xs text-amber-200 leading-snug">{bestBuyerText}</p>
                    )
                  )}
                </div>
              </div>

              <MotionButton
                onClick={() => onSellSingle(item)}
                disabled={isCursedBlocked || isSelling || Boolean(busyKey)}
                className="px-3 py-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 text-emerald-200 border border-emerald-500/45 text-xs font-bold font-mono tabular-nums inline-flex items-center gap-1 shrink-0 disabled:opacity-40 transition-colors cursor-pointer"
              >
                <span>
                  {isSelling
                    ? '...'
                    : isCursedBlocked
                      ? t('merchant.sell_quick', 'Sell')
                      : t('merchant.sell_action', {
                          price: formatScenarioCurrency(item.sell_price, scenarioKey),
                          defaultValue: `Sell +${formatScenarioCurrency(item.sell_price, scenarioKey)}`,
                        })}
                </span>
              </MotionButton>
            </div>
          );
        })}
      </div>
    </div>
  );
};

export default MerchantSellTab;

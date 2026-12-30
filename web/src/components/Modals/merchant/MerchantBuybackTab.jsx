import { useTranslation } from 'react-i18next';
import { History, RotateCcw } from 'lucide-react';
import { MotionButton } from '../../Common/MotionPrimitives';
import { formatScenarioCurrency } from '../../../utils/currency';
import { BUYBACK_CAP_DISPLAY } from './merchantUtils';

const MerchantBuybackTab = ({
  buybackItems,
  gold,
  scenarioKey,
  busyKey,
  onBuyback,
}) => {
  const { t } = useTranslation();
  const items = Array.isArray(buybackItems) ? buybackItems : [];

  return (
    <div className="space-y-2 pb-1">
      <div className="pb-2 border-b border-fantasy-border/35 flex flex-wrap items-center justify-between gap-2">
        <div className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-gray-200">
          <History size={13} className="text-amber-300 shrink-0" aria-hidden="true" />
          <span>{t('merchant.buyback_title', 'Same-Day Buyback')}</span>
        </div>
        <p className="text-xs text-gray-300 leading-snug">
          {t('merchant.buyback_hint', {
            cap: BUYBACK_CAP_DISPLAY,
            defaultValue: `Sold items stay retrievable at exact sell price until tomorrow's restock (top ${BUYBACK_CAP_DISPLAY} highest-payout).`,
          })}
        </p>
      </div>

      {items.length === 0 ? (
        <div className="text-center py-10 text-gray-300">
          <History size={24} className="mx-auto mb-1.5 text-gray-400" aria-hidden="true" />
          <p className="text-xs">{t('merchant.buyback_empty', 'No items sold here today.')}</p>
        </div>
      ) : (
        <div className="divide-y divide-fantasy-border/30">
          {items.map((entry) => {
            const price = Number(entry.sell_price || 0);
            const canAfford = Number(gold || 0) >= price;
            const isRestoring = busyKey === `buyback:${entry.buyback_id}`;
            return (
              <div
                key={entry.buyback_id}
                data-testid={`buyback-row-${entry.buyback_id}`}
                className="py-2.5 flex flex-wrap items-center justify-between gap-3"
              >
                <div className="min-w-0 flex-1 space-y-0.5">
                  <div className="flex items-center flex-wrap gap-1.5">
                    <span className="font-semibold text-sm text-gray-100 leading-snug">
                      {entry.name}
                    </span>
                    <span className="text-[11px] px-1.5 py-0.5 rounded-md bg-gray-500/15 text-gray-200 border border-fantasy-border/45 font-mono leading-none">
                      {entry.item_type || 'Item'}
                    </span>
                    {entry.is_specialist && (
                      <span className="text-[11px] px-1.5 py-0.5 rounded-full bg-emerald-500/15 text-emerald-200 border border-emerald-500/45 font-semibold leading-none">
                        {t('merchant.specialist_bonus_badge', 'Specialist +20%')}
                      </span>
                    )}
                  </div>
                </div>

                <MotionButton
                  onClick={() => onBuyback(entry)}
                  disabled={!canAfford || isRestoring || Boolean(busyKey)}
                  className="px-3 py-1.5 rounded-lg bg-amber-500/20 hover:bg-amber-500/30 text-amber-200 border border-amber-500/50 text-xs font-bold font-mono tabular-nums inline-flex items-center gap-1.5 shrink-0 disabled:opacity-40 transition-colors cursor-pointer"
                >
                  <RotateCcw size={12} aria-hidden="true" />
                  <span>
                    {isRestoring
                      ? '...'
                      : `${t('merchant.buyback_btn', 'Buy Back')} ${formatScenarioCurrency(price, scenarioKey)}`}
                  </span>
                </MotionButton>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};

export default MerchantBuybackTab;

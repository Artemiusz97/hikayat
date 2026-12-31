import {
  Coins,
  Crown,
  Disc,
  DollarSign,
  JapaneseYen,
  PoundSterling,
} from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { getScenarioCurrency } from '../../utils/currency';

const ICON_MAP = {
  yen: JapaneseYen,
  dollar: DollarSign,
  pound: PoundSterling,
  caps: Disc,
  crown: Crown,
  coins: Coins,
};

const CurrencyBadge = ({
  amount = 0,
  scenario = 'fantasy',
  size = 'md',
  className = '',
}) => {
  const { t } = useTranslation();
  const cur = getScenarioCurrency(scenario);
  const CurrencyIcon = ICON_MAP[cur.icon] || Coins;
  const label = t(`currency.${cur.key}`, cur.name);
  const formattedNum = Number(amount || 0).toLocaleString();
  const isLg = size === 'lg';
  const isSm = size === 'sm';

  const glyphSize = cur.icon === 'cyber'
    ? (isLg ? 'text-xs' : 'text-[11px]')
    : (isLg ? 'text-sm' : isSm ? 'text-xs' : 'text-[13px]');

  return (
    <span
      title={label}
      aria-label={`${label}: ${formattedNum}`}
      className={`inline-flex items-center shrink-0 rounded-full bg-amber-500/12 border border-amber-500/35 text-amber-200 leading-none ${
        isLg ? 'h-9 px-3.5 gap-2' : isSm ? 'h-7 px-2.5 gap-1.5' : 'h-8 px-3 gap-1.5'
      } ${className}`}
    >
      <span className="text-amber-300 inline-flex items-center justify-center shrink-0">
        {cur.icon === 'credit' || cur.icon === 'cyber' ? (
          <span className={`font-bold leading-none ${glyphSize}`}>{cur.symbol}</span>
        ) : (
          <CurrencyIcon size={isLg ? 15 : isSm ? 12 : 14} aria-hidden="true" />
        )}
      </span>
      <span className="inline-flex items-baseline gap-1 leading-none">
        <span className={`font-bold font-mono tabular-nums text-amber-100 ${isLg ? 'text-sm' : isSm ? 'text-xs' : 'text-[13px]'}`}>
          {formattedNum}
        </span>
        {!isSm && (
          <span className="text-[11px] uppercase tracking-wider font-semibold text-amber-300">
            {label}
          </span>
        )}
      </span>
    </span>
  );
};

export default CurrencyBadge;

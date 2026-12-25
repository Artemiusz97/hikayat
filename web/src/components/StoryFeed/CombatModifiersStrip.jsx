import { useTranslation } from 'react-i18next';
import { CloudRain, Info, Shield, Sparkles, TrendingDown, TrendingUp } from 'lucide-react';

const TONE_STYLES = {
  buff: {
    chip: 'border-emerald-400/45 bg-emerald-950/45 text-emerald-200',
    icon: TrendingUp,
  },
  debuff: {
    chip: 'border-rose-400/45 bg-rose-950/45 text-rose-200',
    icon: TrendingDown,
  },
  neutral: {
    chip: 'border-amber-400/40 bg-amber-950/35 text-amber-200',
    icon: Info,
  },
};

function isNumericDelta(delta) {
  if (typeof delta === 'number' && Number.isFinite(delta)) return true;
  if (typeof delta === 'string') {
    return /^[+-]?\d+(?:\.\d+)?%?(?:\s*\w+)?$/i.test(delta.trim());
  }
  return false;
}

function formatNumericDeltaText(delta, stat) {
  if (typeof delta === 'number') {
    const signed = delta > 0 ? `+${delta}` : `${delta}`;
    return stat ? `${signed} ${stat}` : signed;
  }
  const cleanDelta = String(delta ?? '').trim();
  if (!cleanDelta) return '';
  if (cleanDelta.includes('%') || !stat) {
    return cleanDelta;
  }
  return `${cleanDelta} ${stat}`;
}

function resolveChipIcon(chip, defaultIcon) {
  const source = String(chip?.source || '').toLowerCase();
  if (source.includes('weather')) return CloudRain;
  if (source.includes('cover')) return Shield;
  if (source.includes('intel') || source.includes('caseboard')) return Sparkles;
  return defaultIcon;
}

const CombatModifiersStrip = ({ modifierChips = [], showPercentages = true }) => {
  const { t } = useTranslation();

  const validChips = Array.isArray(modifierChips)
    ? modifierChips.filter((c) => c && typeof c === 'object')
    : [];

  if (validChips.length === 0) {
    return null;
  }

  return (
    <div
      data-testid="combat-modifiers-strip"
      className="flex flex-wrap gap-1.5 items-center"
      aria-label={t('combat.modifiers_strip_label', 'Active Battlefield Modifiers')}
    >
      {validChips.map((chip, idx) => {
        const tone = chip.tone === 'buff' || chip.tone === 'debuff' ? chip.tone : 'neutral';
        const toneMeta = TONE_STYLES[tone];
        const Icon = resolveChipIcon(chip, toneMeta.icon);
        const label = chip.label_key
          ? t(chip.label_key, chip.label_fallback || chip.label || chip.stat || chip.id || 'Modifier')
          : String(chip.label_fallback || chip.label || chip.stat || chip.id || 'Modifier');
        const hasNumeric = isNumericDelta(chip.delta);
        const numericText =
          showPercentages && hasNumeric
            ? formatNumericDeltaText(chip.delta, chip.stat)
            : '';
        const sourceLabel = chip.source
          ? String(chip.source).replace(/_/g, ' ')
          : t('combat.modifier_source_combat', 'Battlefield');
        const scopeLabel =
          chip.actor_scope && !['all', 'party'].includes(String(chip.actor_scope).toLowerCase())
            ? ` (${chip.actor_scope})`
            : '';
        const tooltip = showPercentages && hasNumeric && numericText
          ? `${sourceLabel}: ${label}${scopeLabel} [${numericText}]`
          : `${sourceLabel}: ${label}${scopeLabel}`;

        return (
          <span
            key={`${chip.id || 'mod'}-${chip.actor_scope || 'all'}-${idx}`}
            title={tooltip}
            className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-[10.5px] leading-snug ${toneMeta.chip}`}
          >
            <Icon size={11} className="shrink-0" />
            <span className="font-medium">{label}</span>
            {scopeLabel && (
              <span className="opacity-75 text-[9.5px]">{scopeLabel}</span>
            )}
            {numericText && (
              <span className="font-mono tabular-nums font-bold px-1 py-0.2 rounded bg-black/35 text-[10px]">
                {numericText}
              </span>
            )}
          </span>
        );
      })}
    </div>
  );
};

export default CombatModifiersStrip;

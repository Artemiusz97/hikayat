import { useTranslation } from 'react-i18next';
import { X } from 'lucide-react';
import { ATLAS_LEGEND_KEYS, getAtlasIconMeta } from './WorldMapIconTooltip';

const WorldMapLegendBar = ({ id, isOpen = false, onClose = null }) => {
  const { t } = useTranslation();

  if (!isOpen) return null;

  return (
    <section
      id={id}
      aria-label={t('atlas.legend_title', 'Atlas Icon Legend')}
      className="px-4 sm:px-6 py-3 border-b border-fantasy-border/25 bg-white/[0.03] shrink-0 space-y-2.5"
    >
      <div className="flex items-center justify-between gap-2 min-w-0">
        <h3 className="text-xs font-bold uppercase tracking-wider text-fantasy-accent leading-snug break-words min-w-0">
          {t('atlas.legend_title', 'Atlas Icon Legend')}
        </h3>
        {typeof onClose === 'function' && (
          <button
            type="button"
            onClick={onClose}
            aria-label={t('common.close', 'Close')}
            title={t('common.close', 'Close')}
            className="hk-icon-btn h-7 w-7 min-h-[28px] min-w-[28px] shrink-0"
          >
            <X size={14} aria-hidden="true" />
          </button>
        )}
      </div>

      <dl className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2 min-w-0">
        {ATLAS_LEGEND_KEYS.map((key) => {
          const item = getAtlasIconMeta(key, t);
          return (
            <div
              key={key}
              data-legend-key={key}
              className="rounded-xl border px-2.5 py-2 flex items-start gap-2 min-w-0 border-fantasy-border/30 bg-white/[0.04]"
            >
              <span
                aria-hidden="true"
                className={`inline-flex items-center justify-center rounded-md border px-1.5 py-0.5 text-[11px] leading-tight shrink-0 ${item.chipCls}`}
              >
                {item.legendGlyph}
              </span>
              <div className="min-w-0 space-y-0.5">
                <dt className="text-xs font-semibold text-gray-100 leading-snug break-words">
                  {item.label}
                </dt>
                <dd className="text-xs text-gray-300 leading-snug break-words">
                  {item.description}
                </dd>
              </div>
            </div>
          );
        })}
      </dl>
    </section>
  );
};

export default WorldMapLegendBar;

import { useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ChevronDown, MapPin } from 'lucide-react';
import { CollapsibleSection } from '../../Common/MotionPrimitives';
import { groupNearbyShops } from './merchantUtils';

const NearbyDistrictFooter = ({ nearbyShops, defaultExpanded = false }) => {
  const { t } = useTranslation();
  const [expanded, setExpanded] = useState(defaultExpanded);

  useEffect(() => {
    setExpanded(defaultExpanded);
  }, [defaultExpanded]);

  const groups = useMemo(() => groupNearbyShops(nearbyShops, t), [nearbyShops, t]);
  const openCount = useMemo(
    () => (Array.isArray(nearbyShops) ? nearbyShops.filter((s) => s?.is_open).length : 0),
    [nearbyShops]
  );

  if (groups.length === 0) return null;

  return (
    <div
      data-testid="nearby-district-footer"
      className="border-t border-fantasy-border/40 rounded-b-2xl shrink-0"
    >
      <button
        type="button"
        aria-expanded={expanded}
        onClick={() => setExpanded((prev) => !prev)}
        className="w-full px-4 py-2 flex flex-wrap items-center justify-between gap-2 text-left hover:bg-gray-500/10 transition-colors cursor-pointer"
      >
        <span className="inline-flex flex-wrap items-center gap-2 text-xs font-semibold text-gray-200">
          <MapPin size={13} className="text-fantasy-accent shrink-0" aria-hidden="true" />
          <span>{t('merchant.nearby_title', 'Nearby in This District')}</span>
          <span className="text-[11px] px-1.5 py-0.5 rounded-full bg-emerald-950/65 text-emerald-200 border border-emerald-700/45 font-mono leading-none">
            {t('merchant.nearby_open_count', {
              count: openCount,
              defaultValue: `${openCount} open`,
            })}
          </span>
        </span>

        <span className="inline-flex items-center gap-2 text-xs text-gray-300">
          <span>{t('merchant.nearby_read_only', 'Read-only guide — travel to trade')}</span>
          <ChevronDown
            size={14}
            aria-hidden="true"
            className={`transition-transform ${expanded ? 'rotate-180' : ''}`}
          />
        </span>
      </button>

      <CollapsibleSection isOpen={expanded}>
        <div className="px-4 pb-3 pt-1 space-y-2.5 max-h-48 overflow-y-auto custom-scrollbar">
          {groups.map((grp) => (
            <div key={`${grp.scope}-${grp.label}`} className="space-y-1">
              <div className="text-[11px] font-bold uppercase tracking-wider text-gray-300">
                {grp.label}
              </div>
              <div className="divide-y divide-fantasy-border/25">
                {grp.shops.map((entry) => (
                  <div
                    key={entry.node_id}
                    className="py-1.5 flex flex-wrap items-center justify-between gap-2 text-xs"
                  >
                    <div className="inline-flex flex-wrap items-center gap-2 min-w-0">
                      <span aria-hidden="true">{entry.emoji || '🏪'}</span>
                      <span className="font-semibold text-gray-100 leading-snug">
                        {entry.name}
                      </span>
                      {entry.specialty_label && (
                        <span className="text-gray-300 leading-snug">{entry.specialty_label}</span>
                      )}
                    </div>
                    <div className="inline-flex flex-wrap items-center gap-1.5 shrink-0">
                      {entry.hours_summary && (
                        <span className="font-mono text-[11px] text-gray-300">
                          {entry.hours_summary}
                        </span>
                      )}
                      <span
                        className={`text-[11px] px-1.5 py-0.5 rounded-full border font-semibold leading-none ${
                          entry.is_open
                            ? 'bg-emerald-950/65 text-emerald-200 border-emerald-700/50'
                            : 'bg-rose-950/70 text-rose-200 border-rose-700/50'
                        }`}
                      >
                        {entry.is_open
                          ? t('merchant.open_short', 'Open')
                          : t('merchant.closed_short', 'Closed')}
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      </CollapsibleSection>
    </div>
  );
};

export default NearbyDistrictFooter;

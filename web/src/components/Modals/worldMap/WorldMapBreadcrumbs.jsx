import { useTranslation } from 'react-i18next';
import { ArrowLeft } from 'lucide-react';

const QUICK_FILTERS = [
  { key: 'all', icon: '', labelKey: 'atlas.filter_all', fallback: 'All' },
  { key: 'quests', icon: '⭐', labelKey: 'atlas.filter_quests', fallback: 'Quests' },
  { key: 'shops', icon: '🛍️', labelKey: 'atlas.filter_shops', fallback: 'Shops' },
  { key: 'npcs', icon: '👤', labelKey: 'atlas.filter_npcs', fallback: 'NPCs' },
  { key: 'discreet', icon: '🤫', labelKey: 'atlas.filter_discreet', fallback: 'Discreet / Private' },
];

const WorldMapBreadcrumbs = ({
  activeZoneObj = null,
  activeFacility = null,
  activeUnit = null,
  headerContent = null,
  onPopDrill = null,
  quickFilter = 'all',
  onChangeQuickFilter = null,
  useTwoColumnDrawer = false,
  otherMatchingFacilitiesCount = 0,
}) => {
  const { t } = useTranslation();

  const regionLabel = activeZoneObj?.display_name || activeZoneObj?.zone_name || '';
  const facilityLabel = activeFacility?.display_name || activeFacility?.name || '';
  const showUnitCrumb = Boolean(
    activeFacility && activeUnit && !activeUnit.unit_interior_hidden
  );
  const showParentEyebrow = Boolean(activeFacility && regionLabel);
  const otherCount = Number(otherMatchingFacilitiesCount) || 0;

  return (
    <div
      className={`${useTwoColumnDrawer ? 'px-3.5 py-2.5 space-y-2' : 'px-4 sm:px-5 py-3 space-y-2.5'} border-b border-fantasy-border/25 shrink-0 min-w-0`}
    >
      {showParentEyebrow && (
        <nav
          aria-label={t('atlas.back_to_region', 'Back to Region')}
          className="min-w-0"
        >
          <ol className="flex flex-wrap items-center gap-x-1.5 gap-y-1 text-xs min-w-0">
            <li className="flex items-center gap-1.5 min-w-0">
              <button
                type="button"
                onClick={() => onPopDrill?.(0)}
                className="inline-flex items-center gap-1 text-fantasy-accent hover:text-fantasy-accent-hover underline-offset-2 hover:underline font-semibold leading-snug break-words text-left cursor-pointer"
              >
                {!showUnitCrumb && <ArrowLeft size={13} className="shrink-0" aria-hidden="true" />}
                <span>{regionLabel}</span>
              </button>
            </li>

            {showUnitCrumb && facilityLabel && (
              <li className="flex items-center gap-1.5 min-w-0">
                <span aria-hidden="true" className="text-gray-300 select-none shrink-0">
                  ›
                </span>
                <button
                  type="button"
                  onClick={() => onPopDrill?.(1)}
                  className="text-fantasy-accent hover:text-fantasy-accent-hover underline-offset-2 hover:underline font-semibold leading-snug break-words text-left cursor-pointer"
                >
                  {facilityLabel}
                </button>
              </li>
            )}
          </ol>
        </nav>
      )}

      {headerContent}

      <div
        role="group"
        className="flex flex-wrap items-center gap-1.5 min-w-0"
      >
        {QUICK_FILTERS.map((chip) => {
          const isActive = (quickFilter || 'all') === chip.key;
          const labelText = t(chip.labelKey, chip.fallback);
          return (
            <button
              key={chip.key}
              type="button"
              aria-pressed={isActive}
              onClick={() => onChangeQuickFilter?.(chip.key)}
              className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-[11px] font-semibold leading-snug break-words transition-colors cursor-pointer min-h-[28px] focus:outline-none focus-visible:ring-1 focus-visible:ring-fantasy-accent ${
                isActive
                  ? 'bg-fantasy-accent/20 text-fantasy-accent border-fantasy-accent/65'
                  : 'bg-white/[0.05] text-gray-200 border-fantasy-border/35 hover:bg-white/[0.10] hover:text-gray-100'
              }`}
            >
              {chip.icon && (
                <span aria-hidden="true" className="shrink-0">
                  {chip.icon}
                </span>
              )}
              <span>{labelText}</span>
            </button>
          );
        })}
      </div>

      {activeFacility && otherCount > 0 && (
        <div className="min-w-0">
          <button
            type="button"
            onClick={() => onPopDrill?.(0)}
            className="w-full rounded-lg border border-fantasy-accent/40 bg-fantasy-accent/10 hover:bg-fantasy-accent/15 text-left px-2.5 py-1.5 text-xs font-medium text-fantasy-accent leading-snug break-words cursor-pointer transition-colors"
          >
            {otherCount === 1
              ? t('atlas.other_matches_banner', {
                  count: 1,
                  defaultValue: '1 other place in this region matches — View all',
                })
              : t('atlas.other_matches_banner_plural', {
                  count: otherCount,
                  defaultValue: `${otherCount} other places in this region match — View all`,
                })}
          </button>
        </div>
      )}
    </div>
  );
};

export default WorldMapBreadcrumbs;

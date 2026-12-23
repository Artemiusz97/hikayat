import { useTranslation } from 'react-i18next';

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
  const unitLabel = showUnitCrumb ? (activeUnit?.name || activeUnit?.label || '') : '';
  const otherCount = Number(otherMatchingFacilitiesCount) || 0;

  return (
    <div
      className={`${useTwoColumnDrawer ? 'px-3 py-2 space-y-2' : 'px-4 sm:px-6 py-2.5 space-y-2'} border-b border-fantasy-border/50 bg-fantasy-darker/55 shrink-0 min-w-0`}
    >
      {regionLabel && (
        <nav
          aria-label={t('atlas.back_to_region', 'Back to Region')}
          className="min-w-0"
        >
          <ol className="flex flex-wrap items-center gap-x-1.5 gap-y-1 text-xs min-w-0">
            <li className="flex items-center gap-1.5 min-w-0">
              {activeFacility ? (
                <button
                  type="button"
                  onClick={() => onPopDrill?.(0)}
                  className="text-fantasy-accent hover:text-fantasy-accent-hover underline-offset-2 hover:underline font-medium leading-snug break-words text-left cursor-pointer"
                >
                  {regionLabel}
                </button>
              ) : (
                <span
                  aria-current="page"
                  className="text-gray-100 font-semibold leading-snug break-words"
                >
                  {regionLabel}
                </span>
              )}
            </li>

            {activeFacility && facilityLabel && (
              <li className="flex items-center gap-1.5 min-w-0">
                <span aria-hidden="true" className="text-gray-500 select-none shrink-0">
                  ›
                </span>
                {showUnitCrumb ? (
                  <button
                    type="button"
                    onClick={() => onPopDrill?.(1)}
                    className="text-fantasy-accent hover:text-fantasy-accent-hover underline-offset-2 hover:underline font-medium leading-snug break-words text-left cursor-pointer"
                  >
                    {facilityLabel}
                  </button>
                ) : (
                  <span
                    aria-current="page"
                    className="text-gray-100 font-semibold leading-snug break-words"
                  >
                    {facilityLabel}
                  </span>
                )}
              </li>
            )}

            {showUnitCrumb && unitLabel && (
              <li className="flex items-center gap-1.5 min-w-0">
                <span aria-hidden="true" className="text-gray-500 select-none shrink-0">
                  ›
                </span>
                <span
                  aria-current="page"
                  className="text-gray-100 font-semibold leading-snug break-words"
                >
                  {unitLabel}
                </span>
              </li>
            )}
          </ol>
        </nav>
      )}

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
              className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-[11px] font-semibold leading-snug break-words transition-colors cursor-pointer min-h-[30px] focus:outline-none focus-visible:ring-1 focus-visible:ring-fantasy-accent ${
                isActive
                  ? 'bg-fantasy-accent/20 text-fantasy-accent border-fantasy-accent/65'
                  : 'bg-black/25 text-gray-300 border-fantasy-border/60 hover:border-fantasy-accent/40 hover:text-gray-100'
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
            className="hk-card w-full text-left px-2.5 py-1.5 text-[11px] font-medium text-fantasy-accent border-fantasy-accent/40 bg-fantasy-accent/10 hover:bg-fantasy-accent/15 leading-snug break-words cursor-pointer transition-colors"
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

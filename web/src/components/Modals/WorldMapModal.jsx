import { useId } from 'react';
import { useTranslation } from 'react-i18next';
import { ArrowLeft, ArrowRight, CloudRain, Compass, Crosshair, Map, Navigation, RefreshCw } from 'lucide-react';
import { formatMarkerObjective, getNonDefaultAccessBadge, useWorldMapModel } from './worldMap/useWorldMapModel';
import WorldMapHeader from './worldMap/WorldMapHeader';
import WorldMapLegendBar from './worldMap/WorldMapLegendBar';
import WorldMapZoneList from './worldMap/WorldMapZoneList';
import WorldMapBreadcrumbs from './worldMap/WorldMapBreadcrumbs';
import WorldMapFacilityRow from './worldMap/WorldMapFacilityRow';
import WorldMapIconTooltip, { getAtlasIconMeta } from './worldMap/WorldMapIconTooltip';
import WorldMapRoomTree from './worldMap/WorldMapRoomTree';

const WorldMapModal = ({
  isOpen,
  onClose,
  session,
  user,
  onTravel,
  initialTargetLocation,
  processingTurn = false,
  mode = 'modal',
  onExpandModal = null,
}) => {
  const { t } = useTranslation();
  const legendId = useId();
  const {
    dialogRef,
    titleId,
    placeRefs,
    roomRefs,
    isDrawer,
    useTwoColumnDrawer,
    isCompact,
    mapData,
    leftTab,
    setLeftTab,
    searchQuery,
    setSearchQuery,
    highlightedTarget,
    setMobileView,
    loading,
    error,
    fetchLocations,
    handleDialogClose,
    zones,
    realmGateways,
    offRealmQuestDests,
    canTravel,
    travelBlockedReason,
    activeZoneObj,
    activeQuestDestinations,
    trimmedQuery,
    filteredZones,
    filteredQuests,
    primaryPlaces,
    filteredPlaces,
    activeFacility,
    activeUnit,
    drillIntoFacility,
    drillIntoUnit,
    popDrillTo,
    quickFilter,
    setQuickFilter,
    legendOpen,
    toggleLegend,
    activeTooltip,
    openTooltip,
    closeTooltip,
    expandedRoomIds,
    toggleRoomExpanded,
    openQuestRoomIds,
    toggleQuestDrawer,
    filteredRoomTree,
    otherMatchingFacilitiesCount,
    handleTravel,
    handleSelectZone,
    handleLocateQuest,
    cleanCurrLoc,
    fullCurrLocTooltip,
    showLeftRail,
    showRightPane,
  } = useWorldMapModel({
    isOpen,
    onClose,
    session,
    user,
    onTravel,
    initialTargetLocation,
    processingTurn,
    mode,
  });

  const wideModal = !isCompact && !isDrawer;
  const inUnitView = Boolean(activeFacility && activeUnit);
  const activeHeaderEntity = inUnitView ? activeUnit : activeFacility;
  const activeHeaderName = inUnitView
    ? (activeUnit?.name || activeUnit?.label || '')
    : (activeFacility?.display_name || activeFacility?.name || '');
  const activeHeaderIsHere = Boolean(
    inUnitView ? activeUnit?.is_current_room : activeFacility?.is_current_place
  );
  const activeHeaderValue = inUnitView
    ? (activeUnit?.value || `${activeZoneObj?.zone_name || ''} ➔ ${activeFacility?.name || ''} ➔ ${activeUnit?.name || ''}`)
    : (activeFacility?.value || `${activeZoneObj?.zone_name || ''} ➔ ${activeFacility?.name || ''}`);
  const activeHeaderAccess = activeHeaderEntity
    ? getNonDefaultAccessBadge(
        activeHeaderEntity.access_badge,
        Boolean(activeHeaderEntity.is_curfew_active),
        Boolean(activeHeaderEntity.schedule_locked),
        t
      )
    : null;
  const drilledDirectQuests = !inUnitView && Array.isArray(activeFacility?.direct_quest_markers)
    ? activeFacility.direct_quest_markers
    : [];

  const atlasContent = (
    <div className={isDrawer ? 'flex-1 min-h-0 flex flex-col overflow-hidden' : 'hk-acrylic hk-modal-surface flex-1 min-h-0 flex flex-col overflow-hidden rounded-none md:rounded-2xl border-0 md:border'}>
      <WorldMapHeader
        titleId={titleId}
        isDrawer={isDrawer}
        mapData={mapData}
        activeQuestDestinations={activeQuestDestinations}
        cleanCurrLoc={cleanCurrLoc}
        fullCurrLocTooltip={fullCurrLocTooltip}
        loading={loading}
        canTravel={canTravel}
        travelBlockedReason={travelBlockedReason}
        legendOpen={legendOpen}
        legendId={legendId}
        onToggleLegend={toggleLegend}
        onRefresh={fetchLocations}
        onExpandModal={onExpandModal}
        onClose={onClose}
      />

      <WorldMapLegendBar
        id={legendId}
        isOpen={legendOpen}
        onClose={toggleLegend}
      />

      {/* Main Body */}
      {loading && !mapData ? (
        <div className="flex-1 flex flex-col items-center justify-center py-16 px-4 text-gray-300 space-y-3">
          <Compass size={34} className="animate-spin text-fantasy-accent opacity-80" aria-hidden="true" />
          <p className="text-sm text-gray-300">{t('atlas.charting', 'Charting discovered regions and waypoints...')}</p>
        </div>
      ) : error ? (
        <div className="flex-1 flex flex-col items-center justify-center p-8 text-center space-y-3">
          <p className="text-sm text-rose-300 max-w-md hk-atlas-prose">{error}</p>
          <button
            type="button"
            onClick={fetchLocations}
            className="hk-btn hk-btn-ghost min-h-[44px] md:min-h-[36px]"
          >
            <RefreshCw size={15} aria-hidden="true" />
            <span>{t('atlas.refresh', 'Refresh Atlas')}</span>
          </button>
        </div>
      ) : zones.length === 0 ? (
        <div className="flex-1 flex flex-col items-center justify-center p-10 text-center text-gray-400 space-y-2">
          <Map size={36} className="mx-auto opacity-35" aria-hidden="true" />
          <p className="text-base font-semibold text-gray-200">{t('atlas.no_regions_title', 'No Regions Charted Yet')}</p>
          <p className="text-sm max-w-md hk-atlas-prose">{t('atlas.no_regions_desc', 'Explore your surroundings to unlock regions and fast-travel destinations.')}</p>
        </div>
      ) : (
        <div
          className={`flex-1 min-h-0 grid overflow-hidden ${
            useTwoColumnDrawer
              ? 'grid-cols-[minmax(14rem,36%)_minmax(0,1fr)]'
              : isDrawer
                ? 'grid-cols-1'
                : 'grid-cols-1 md:grid-cols-12'
          }`}
        >
          {/* LEFT RAIL */}
          {showLeftRail && (
            <WorldMapZoneList
              useTwoColumnDrawer={useTwoColumnDrawer}
              isDrawer={isDrawer}
              isCompact={isCompact}
              leftTab={leftTab}
              setLeftTab={setLeftTab}
              searchQuery={searchQuery}
              setSearchQuery={setSearchQuery}
              trimmedQuery={trimmedQuery}
              zones={zones}
              filteredZones={filteredZones}
              activeZoneObj={activeZoneObj}
              activeQuestDestinations={activeQuestDestinations}
              filteredQuests={filteredQuests}
              realmGateways={realmGateways}
              offRealmQuestDests={offRealmQuestDests}
              processingTurn={processingTurn}
              canTravel={canTravel}
              travelBlockedReason={travelBlockedReason}
              onSelectZone={handleSelectZone}
              onLocateQuest={handleLocateQuest}
              onTravel={handleTravel}
            />
          )}

          {/* RIGHT PANE: Breadcrumb Drill-Down (Region › Facility › Unit) */}
          {showRightPane && (
            <section className={`${useTwoColumnDrawer || isDrawer ? 'min-w-0' : 'md:col-span-8 min-w-0'} flex flex-col min-h-0 overflow-hidden`}>
              {activeZoneObj && (
                <>
                  {/* Compact Drill-Down Sticky Navigation */}
                  {isCompact && (
                    <div className="px-4 py-2 border-b border-fantasy-border/60 bg-fantasy-darker/75 flex items-center justify-between gap-2 shrink-0 flex-wrap">
                      <button
                        type="button"
                        onClick={() => {
                          if (inUnitView) {
                            popDrillTo(1);
                          } else if (activeFacility) {
                            popDrillTo(0);
                          } else {
                            setMobileView('list');
                          }
                        }}
                        className="hk-btn hk-btn-ghost min-h-[44px] px-3 text-sm"
                      >
                        <ArrowLeft size={16} aria-hidden="true" />
                        <span>
                          {inUnitView
                            ? t('atlas.back_to_facility', 'Back to Facility')
                            : activeFacility
                              ? t('atlas.back_to_region', 'Back to Region')
                              : t('atlas.back_to_regions', 'Regions')}
                        </span>
                      </button>
                      {activeQuestDestinations.length > 0 && (
                        <button
                          type="button"
                          onClick={() => {
                            setLeftTab('quests');
                            setMobileView('list');
                          }}
                          className="hk-btn hk-btn-ghost min-h-[44px] px-3 text-sm text-amber-300"
                        >
                          <Crosshair size={15} aria-hidden="true" />
                          <span>{t('atlas.tab_quests', 'Quests')} ({activeQuestDestinations.length})</span>
                        </button>
                      )}
                    </div>
                  )}

                  {/* Region View Banner (Approach B theme + ETA/Current Region pill) */}
                  {!activeFacility ? (
                    <div className={`${useTwoColumnDrawer ? 'px-3.5 py-2.5' : 'px-4 sm:px-6 py-3.5'} border-b border-fantasy-border/60 bg-fantasy-darker/40 shrink-0 space-y-1`}>
                      <div className="flex items-start justify-between gap-2 flex-wrap">
                        <h3 className={`hk-atlas-heading font-rpg font-bold ${useTwoColumnDrawer ? 'text-sm sm:text-base' : 'text-base sm:text-lg'} text-gray-100 flex items-center gap-1.5 flex-wrap min-w-0`}>
                          <span aria-hidden="true">{activeZoneObj.emoji || '🗺️'}</span>
                          <span className="break-words">{activeZoneObj.display_name || activeZoneObj.zone_name}</span>
                        </h3>
                        <div className="flex flex-wrap items-center gap-1.5 shrink-0">
                          <span className="text-[11px] font-mono text-fantasy-accent bg-fantasy-accent/10 px-2 py-0.5 rounded-lg border border-fantasy-accent/30">
                            {activeZoneObj.is_current
                              ? t('atlas.current_region', '📍 Current Region')
                              : `🧭 ${activeZoneObj.travel_tag || t('atlas.cross_region_travel', 'Cross-Region Travel')}`}
                          </span>
                          {!activeZoneObj.is_current && Number(activeZoneObj.weather_delay_minutes || 0) > 0 && (
                            <span
                              data-testid="worldmap-weather-delay-badge"
                              title={t('atlas.weather_delay_tooltip', {
                                minutes: Number(activeZoneObj.weather_delay_minutes),
                                defaultValue: `Includes +${Number(activeZoneObj.weather_delay_minutes)}m outdoor weather delay`,
                              })}
                              className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-sky-500/15 text-sky-200 border border-sky-400/35 leading-snug"
                            >
                              <CloudRain size={11} className="text-sky-300 shrink-0" aria-hidden="true" />
                              <span className="tabular-nums">
                                {t('atlas.weather_delay_badge', {
                                  minutes: Number(activeZoneObj.weather_delay_minutes),
                                  defaultValue: `+${Number(activeZoneObj.weather_delay_minutes)}m weather`,
                                })}
                              </span>
                            </span>
                          )}
                        </div>
                      </div>
                      {activeZoneObj.theme && (
                        <p className={`${useTwoColumnDrawer ? 'text-xs' : 'text-sm'} text-gray-400 hk-atlas-prose leading-relaxed`}>
                          {activeZoneObj.theme}
                        </p>
                      )}
                    </div>
                  ) : (
                    /* Drilled Facility / Unit Compact Header */
                    <div className={`${useTwoColumnDrawer ? 'px-3.5 py-2' : 'px-4 sm:px-6 py-2.5'} border-b border-fantasy-border/50 bg-fantasy-darker/40 shrink-0 flex flex-wrap items-center justify-between gap-2 min-w-0`}>
                      <div className="flex flex-wrap items-center gap-2 min-w-0">
                        <h3 className={`hk-atlas-heading font-rpg font-bold ${useTwoColumnDrawer ? 'text-sm' : 'text-base'} text-gray-100 break-words min-w-0`}>
                          {activeHeaderName}
                        </h3>
                        {activeHeaderIsHere && (
                          <span className="text-[11px] px-2 py-0.5 rounded-full bg-emerald-950/75 text-emerald-300 border border-emerald-600/50 font-semibold leading-none">
                            {t('atlas.here', 'Here')}
                          </span>
                        )}
                        {activeHeaderAccess && (activeHeaderAccess.iconOnly && activeHeaderAccess.iconKey ? (() => {
                          const meta = getAtlasIconMeta(activeHeaderAccess.iconKey, t);
                          return (
                            <WorldMapIconTooltip
                              id={`header-${activeHeaderEntity?.node_id || 'active'}-${activeHeaderAccess.iconKey}`}
                              icon={meta.icon}
                              ariaLabel={meta.label}
                              title={meta.label}
                              description={meta.description}
                              className={meta.chipCls}
                              activeTooltip={activeTooltip}
                              onOpen={openTooltip}
                              onClose={closeTooltip}
                              stopPropagation={true}
                              align="start"
                              popoverClassName="max-w-[min(16rem,calc(100vw-3rem))]"
                            />
                          );
                        })() : (
                          <span className={`text-[11px] px-2 py-0.5 rounded-full border font-medium leading-snug ${activeHeaderAccess.cls}`}>
                            {activeHeaderAccess.label}
                          </span>
                        ))}
                      </div>
                      {!activeHeaderIsHere && (
                        <button
                          type="button"
                          disabled={processingTurn || !canTravel || activeFacility?.can_travel === false}
                          title={!canTravel ? (travelBlockedReason || t('atlas.travel_blocked', 'Fast travel is currently unavailable.')) : undefined}
                          onClick={() => handleTravel(activeHeaderValue)}
                          className={`hk-btn hk-btn-ghost border border-fantasy-border/70 shrink-0 ${
                            useTwoColumnDrawer ? 'h-8 min-h-[32px] text-xs px-2.5' : 'min-h-[36px] text-xs sm:text-sm px-3'
                          }`}
                        >
                          <span>
                            {activeHeaderEntity?.travel_tag
                              ? t('atlas.travel_with_tag', {
                                  tag: activeHeaderEntity.travel_tag,
                                  defaultValue: `Travel (${activeHeaderEntity.travel_tag})`,
                                })
                              : t('atlas.travel', 'Travel')}
                          </span>
                          <ArrowRight size={13} aria-hidden="true" />
                        </button>
                      )}
                    </div>
                  )}

                  {/* Clickable Breadcrumbs + Quick Filter Chips + Other-Matches Banner */}
                  <WorldMapBreadcrumbs
                    activeZoneObj={activeZoneObj}
                    activeFacility={activeFacility}
                    activeUnit={inUnitView ? activeUnit : null}
                    onPopDrill={popDrillTo}
                    quickFilter={quickFilter}
                    onChangeQuickFilter={setQuickFilter}
                    useTwoColumnDrawer={useTwoColumnDrawer}
                    otherMatchingFacilitiesCount={otherMatchingFacilitiesCount}
                  />

                  {/* Scrollable Main Pane Body */}
                  <div className={`hk-atlas-scroll flex-1 min-h-0 overflow-y-auto custom-scrollbar ${useTwoColumnDrawer ? 'p-3 space-y-2' : 'p-4 sm:p-5 space-y-2.5'}`}>
                    {activeFacility ? (
                      <>
                        {drilledDirectQuests.length > 0 && (
                          <div className="border-l-2 border-amber-400/80 bg-amber-950/30 rounded-r-lg px-3 py-2 space-y-1 min-w-0">
                            {drilledDirectQuests.map((qm, qmIdx) => (
                              <p key={qmIdx} className="text-xs sm:text-sm text-gray-100 leading-snug hk-atlas-prose break-words">
                                {formatMarkerObjective(qm)}
                              </p>
                            ))}
                          </div>
                        )}
                        {filteredRoomTree.length === 0 ? (
                          <div className="p-8 text-center space-y-3 text-gray-400">
                            {trimmedQuery || quickFilter !== 'all' ? (
                              <>
                                <p className="text-sm hk-atlas-prose">{t('atlas.no_search_results', 'No matching regions, locations, or rooms found.')}</p>
                                <button
                                  type="button"
                                  onClick={() => {
                                    setSearchQuery('');
                                    setQuickFilter('all');
                                  }}
                                  className="hk-btn hk-btn-ghost min-h-[40px] md:min-h-[36px]"
                                >
                                  {t('atlas.clear_search', 'Clear search')}
                                </button>
                              </>
                            ) : (
                              <>
                                <p className="text-sm hk-atlas-prose">
                                  {t('atlas.hub_ready', {
                                    zone: activeHeaderName || activeZoneObj.zone_name,
                                    defaultValue: `Main hub of ${activeHeaderName || activeZoneObj.zone_name} is ready for exploration.`,
                                  })}
                                </p>
                                <button
                                  type="button"
                                  onClick={() => popDrillTo(0)}
                                  className="hk-btn hk-btn-ghost min-h-[40px] md:min-h-[36px]"
                                >
                                  {t('atlas.back_to_region', 'Back to Region')}
                                </button>
                              </>
                            )}
                          </div>
                        ) : (
                          <WorldMapRoomTree
                            nodes={filteredRoomTree}
                            place={activeFacility}
                            activeZoneObj={activeZoneObj}
                            wideModal={wideModal}
                            useTwoColumnDrawer={useTwoColumnDrawer}
                            quickFilter={quickFilter}
                            trimmedQuery={trimmedQuery}
                            highlightedTarget={highlightedTarget}
                            expandedRoomIds={expandedRoomIds}
                            openQuestRoomIds={openQuestRoomIds}
                            roomRefs={roomRefs}
                            activeTooltip={activeTooltip}
                            onOpenTooltip={openTooltip}
                            onCloseTooltip={closeTooltip}
                            processingTurn={processingTurn}
                            canTravel={canTravel}
                            travelBlockedReason={travelBlockedReason}
                            onTravel={handleTravel}
                            onDrillUnit={drillIntoUnit}
                            onToggleRoomExpanded={toggleRoomExpanded}
                            onToggleQuestDrawer={toggleQuestDrawer}
                          />
                        )}
                      </>
                    ) : primaryPlaces.length === 0 ? (
                      <div className="hk-card p-6 text-center space-y-3.5">
                        <p className="text-sm text-gray-300 hk-atlas-prose">
                          {t('atlas.hub_ready', {
                            zone: activeZoneObj.zone_name,
                            defaultValue: `Main hub of ${activeZoneObj.zone_name} is ready for exploration.`,
                          })}
                        </p>
                        <button
                          type="button"
                          disabled={processingTurn || !canTravel}
                          onClick={() => handleTravel(activeZoneObj.zone_name)}
                          className="hk-btn hk-btn-primary min-h-[44px] md:min-h-[38px] text-sm"
                        >
                          <Navigation size={15} aria-hidden="true" />
                          <span>
                            {t('atlas.travel_to_zone', {
                              zone: activeZoneObj.zone_name,
                              defaultValue: `Travel to ${activeZoneObj.zone_name}`,
                            })}
                          </span>
                        </button>
                      </div>
                    ) : filteredPlaces.length === 0 ? (
                      <div className="p-8 text-center space-y-3 text-gray-400">
                        <p className="text-sm hk-atlas-prose">{t('atlas.no_search_results', 'No matching regions, locations, or rooms found.')}</p>
                        <button
                          type="button"
                          onClick={() => {
                            setSearchQuery('');
                            setQuickFilter('all');
                          }}
                          className="hk-btn hk-btn-ghost min-h-[44px] md:min-h-[36px]"
                        >
                          {t('atlas.clear_search', 'Clear search')}
                        </button>
                      </div>
                    ) : (
                      filteredPlaces.map((place, idx) => (
                        <WorldMapFacilityRow
                          key={`${session?.id ?? 'none'}::${activeZoneObj.zone_name}::${place.node_id || place.name || idx}`}
                          place={place}
                          activeZoneObj={activeZoneObj}
                          useTwoColumnDrawer={useTwoColumnDrawer}
                          highlightedTarget={highlightedTarget}
                          processingTurn={processingTurn}
                          canTravel={canTravel}
                          travelBlockedReason={travelBlockedReason}
                          placeRefs={placeRefs}
                          activeTooltip={activeTooltip}
                          onOpenTooltip={openTooltip}
                          onCloseTooltip={closeTooltip}
                          onInspect={drillIntoFacility}
                          onTravel={handleTravel}
                        />
                      ))
                    )}
                  </div>
                </>
              )}
            </section>
          )}
        </div>
      )}
    </div>
  );

  if (isDrawer) {
    return isOpen ? atlasContent : null;
  }

  return (
    <dialog
      ref={dialogRef}
      className="hk-atlas-dialog"
      aria-labelledby={titleId}
      {...{ closedby: 'any' }}
      onClose={handleDialogClose}
    >
      {isOpen && atlasContent}
    </dialog>
  );
};

export default WorldMapModal;

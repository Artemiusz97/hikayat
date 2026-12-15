import { useTranslation } from 'react-i18next';
import { ArrowLeft, CloudRain, Compass, Crosshair, Map, Navigation, RefreshCw } from 'lucide-react';
import { useWorldMapModel } from './worldMap/useWorldMapModel';
import WorldMapHeader from './worldMap/WorldMapHeader';
import WorldMapZoneList from './worldMap/WorldMapZoneList';
import WorldMapNodeCard from './worldMap/WorldMapNodeCard';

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
    expandedPlaces,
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
    handleTravel,
    handleSelectZone,
    handleLocateQuest,
    togglePlaceExpanded,
    cleanCurrLoc,
    fullCurrLocTooltip,
    showLeftRail,
    showRightPane,
    facilityBadgeLabels,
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
        onRefresh={fetchLocations}
        onExpandModal={onExpandModal}
        onClose={onClose}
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

          {/* RIGHT PANE: Selected Region Locations & Tier 3 Rooms */}
          {showRightPane && (
            <section className={`${useTwoColumnDrawer || isDrawer ? 'min-w-0' : 'md:col-span-8 min-w-0'} flex flex-col min-h-0 overflow-hidden`}>
              {activeZoneObj && (
                <>
                  {/* Compact Drill-Down Sticky Navigation */}
                  {isCompact && (
                    <div className="px-4 py-2 border-b border-fantasy-border/60 bg-fantasy-darker/75 flex items-center justify-between gap-2 shrink-0">
                      <button
                        type="button"
                        onClick={() => setMobileView('list')}
                        className="hk-btn hk-btn-ghost min-h-[44px] px-3 text-sm"
                      >
                        <ArrowLeft size={16} aria-hidden="true" />
                        <span>{t('atlas.back_to_regions', 'Regions')}</span>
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

                  {/* Region Banner Header */}
                  <div className={`${useTwoColumnDrawer ? 'px-3.5 py-2.5' : 'px-4 sm:px-6 py-4'} border-b border-fantasy-border/60 bg-fantasy-darker/40 shrink-0 space-y-1`}>
                    <div className="flex items-start justify-between gap-2 flex-wrap">
                      <h3 className={`hk-atlas-heading font-rpg font-bold ${useTwoColumnDrawer ? 'text-sm sm:text-base' : 'text-base sm:text-lg'} text-gray-100 flex items-center gap-1.5 flex-wrap`}>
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

                  {/* Primary Locations Vertical List */}
                  <div className={`hk-atlas-scroll flex-1 min-h-0 overflow-y-auto custom-scrollbar ${useTwoColumnDrawer ? 'p-3 space-y-2.5' : 'p-4 sm:p-5 space-y-3.5'}`}>
                    {primaryPlaces.length === 0 ? (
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
                          onClick={() => setSearchQuery('')}
                          className="hk-btn hk-btn-ghost min-h-[44px] md:min-h-[36px]"
                        >
                          {t('atlas.clear_search', 'Clear search')}
                        </button>
                      </div>
                    ) : (
                      filteredPlaces.map((place, idx) => (
                        <WorldMapNodeCard
                          key={`${session?.id ?? 'none'}::${activeZoneObj.zone_name}::${place.name || idx}`}
                          place={place}
                          activeZoneObj={activeZoneObj}
                          useTwoColumnDrawer={useTwoColumnDrawer}
                          trimmedQuery={trimmedQuery}
                          highlightedTarget={highlightedTarget}
                          expandedPlaces={expandedPlaces}
                          facilityBadgeLabels={facilityBadgeLabels}
                          processingTurn={processingTurn}
                          canTravel={canTravel}
                          travelBlockedReason={travelBlockedReason}
                          placeRefs={placeRefs}
                          roomRefs={roomRefs}
                          onTogglePlaceExpanded={togglePlaceExpanded}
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

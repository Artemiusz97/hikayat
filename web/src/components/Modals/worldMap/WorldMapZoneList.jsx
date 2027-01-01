import { useTranslation } from 'react-i18next';
import { ArrowRight, ChevronRight, CloudRain, Compass, Crosshair, MapPin, Navigation, Search, X } from 'lucide-react';
import { formatMarkerObjective, getQuestBadgeMeta } from './useWorldMapModel';
import { formatLocalizedTravelTag } from './travelTag';

const WorldMapZoneList = ({
  useTwoColumnDrawer,
  isDrawer,
  isCompact,
  leftTab,
  setLeftTab,
  searchQuery,
  setSearchQuery,
  trimmedQuery,
  zones,
  filteredZones,
  activeZoneObj,
  activeQuestDestinations,
  filteredQuests,
  realmGateways,
  offRealmQuestDests,
  processingTurn,
  canTravel,
  travelBlockedReason,
  onSelectZone,
  onLocateQuest,
  onTravel,
}) => {
  const { t } = useTranslation();

  return (
    <aside
      className={`${
        useTwoColumnDrawer
          ? 'min-w-0 border-r border-fantasy-border/25'
          : isDrawer
            ? 'min-w-0'
            : 'md:col-span-4 min-w-0 border-b md:border-b-0 md:border-r border-fantasy-border/25'
      } flex flex-col min-h-0 overflow-hidden`}
    >
      {/* Sticky Rail Controls */}
      <div className={`${useTwoColumnDrawer ? 'p-2.5 space-y-2' : 'p-3.5 space-y-2.5'} border-b border-fantasy-border/25 shrink-0`}>
        <div className="hk-segmented" role="tablist">
          <button
            type="button"
            role="tab"
            aria-selected={leftTab === 'regions'}
            onClick={() => setLeftTab('regions')}
            className={useTwoColumnDrawer ? 'min-h-[34px] text-xs px-1 gap-1' : 'min-h-[44px] md:min-h-[36px] text-sm px-2'}
          >
            <Compass size={useTwoColumnDrawer ? 13 : 15} className="shrink-0" aria-hidden="true" />
            <span className="break-words leading-snug">{t('atlas.tab_regions', 'Regions')} ({zones.length})</span>
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={leftTab === 'quests'}
            onClick={() => setLeftTab('quests')}
            className={useTwoColumnDrawer ? 'min-h-[34px] text-xs px-1 gap-1' : 'min-h-[44px] md:min-h-[36px] text-sm px-2'}
          >
            <Crosshair size={useTwoColumnDrawer ? 13 : 15} className="shrink-0" aria-hidden="true" />
            <span className="break-words leading-snug">{t('atlas.tab_quests', 'Quests')} ({activeQuestDestinations.length})</span>
          </button>
        </div>

        <div className="relative">
          <Search
            size={13}
            className="absolute left-2.5 top-1/2 -translate-y-1/2 text-gray-400 pointer-events-none"
            aria-hidden="true"
          />
          <input
            type="search"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder={t('atlas.search_placeholder', 'Search regions, places, or rooms...')}
            aria-label={t('atlas.search_placeholder', 'Search regions, places, or rooms...')}
            className="hk-search-input pr-8"
          />
          {searchQuery && (
            <button
              type="button"
              onClick={() => setSearchQuery('')}
              className="absolute right-1 top-1/2 -translate-y-1/2 hk-icon-btn h-6 min-w-6 w-6 p-0"
              aria-label={t('atlas.clear_search', 'Clear search')}
              title={t('atlas.clear_search', 'Clear search')}
            >
              <X size={14} aria-hidden="true" />
            </button>
          )}
        </div>
      </div>

      {/* Rail Scroll List */}
      <div className={`hk-atlas-scroll flex-1 min-h-0 overflow-y-auto custom-scrollbar ${useTwoColumnDrawer ? 'p-1.5 divide-y divide-fantasy-border/20' : 'p-2.5 divide-y divide-fantasy-border/20'}`}>
        {leftTab === 'regions' ? (
          <>
            {filteredZones.length === 0 ? (
              <div className="p-6 text-center space-y-3 text-gray-300">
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
              filteredZones.map((z) => {
                const isSelected = activeZoneObj?.zone_name === z.zone_name;
                const questCount = z.quest_count || (z.quest_markers?.length ?? 0);
                const hasQuest = questCount > 0;
                const placeCount = z.places_count ?? (z.primary_locations?.length ?? 0);
                const primaryQuestMeta = hasQuest
                  ? getQuestBadgeMeta(z.quest_markers?.[0]?.quest_tag || z.active_tags?.find(tag => /climax|quest|bounty|meetup/i.test(tag)) || '', t)
                  : null;

                return (
                  <button
                    key={z.zone_name}
                    type="button"
                    onClick={() => onSelectZone(z.zone_name)}
                    className={`w-full text-left flex flex-col min-w-0 rounded-lg transition-colors cursor-pointer ${
                      useTwoColumnDrawer ? 'px-2.5 py-2 gap-1 min-h-[38px]' : 'px-3 py-2.5 gap-1 min-h-[44px]'
                    } ${
                      isSelected
                        ? 'border-l-2 border-fantasy-accent bg-fantasy-accent/12'
                        : hasQuest
                          ? 'hover:bg-white/[0.06] border-l-2 border-amber-400/60'
                          : 'hover:bg-white/[0.06]'
                    }`}
                  >
                    <div className="flex items-start justify-between flex-wrap gap-x-2 gap-y-1 w-full min-w-0">
                      <div className="flex items-start gap-1.5 min-w-0 flex-1">
                        <span className={`${useTwoColumnDrawer ? 'text-xs' : 'text-sm'} leading-snug shrink-0`} aria-hidden="true">
                          {z.is_current ? '🧭' : (z.emoji || '📍')}
                        </span>
                        <span className={`${useTwoColumnDrawer ? 'text-[13px]' : 'text-sm'} font-semibold text-gray-100 leading-snug break-words min-w-0`}>
                          {z.display_name || z.zone_name}
                        </span>
                      </div>
                      <div className="flex items-center justify-end gap-1 min-w-0 max-w-[48%] ml-auto">
                        {hasQuest && primaryQuestMeta && (
                          <span className={`px-1.5 py-0.5 rounded-full border text-[11px] font-semibold leading-snug break-words text-right min-w-0 ${primaryQuestMeta.badgeCls}`}>
                            {primaryQuestMeta.icon}{' '}
                            {questCount === 1
                              ? t('atlas.region_quest_count', { count: 1, defaultValue: '1 Quest' })
                              : t('atlas.region_quest_count_plural', { count: questCount, defaultValue: `${questCount} Quests` })}
                          </span>
                        )}
                        {isCompact && (
                          <ChevronRight size={16} className="text-gray-300 shrink-0" aria-hidden="true" />
                        )}
                      </div>
                    </div>

                    <div className="flex items-center flex-wrap gap-x-2 gap-y-0.5 text-[11px] min-w-0">
                      {z.is_current ? (
                        <span className="px-1.5 py-0.5 rounded-full bg-emerald-950/70 text-emerald-300 border border-emerald-700/50 font-semibold leading-none">
                          {t('atlas.here', 'Here')}
                        </span>
                      ) : formatLocalizedTravelTag(z.travel_tag, t) ? (
                        <span className="inline-flex flex-wrap items-center gap-1.5">
                          <span className="text-gray-300 font-mono leading-snug">
                            ⏱ {formatLocalizedTravelTag(z.travel_tag, t)}
                          </span>
                          {Number(z.weather_delay_minutes || 0) > 0 && (
                            <span
                              data-testid="worldmap-weather-delay-badge"
                              title={t('atlas.weather_delay_tooltip', {
                                minutes: Number(z.weather_delay_minutes),
                                defaultValue: `Includes +${Number(z.weather_delay_minutes)}m outdoor weather delay`,
                              })}
                              className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-full text-[11px] bg-sky-500/15 text-sky-200 border border-sky-400/35 font-semibold leading-snug"
                            >
                              <CloudRain size={10} className="text-sky-300 shrink-0" aria-hidden="true" />
                              <span className="tabular-nums">
                                {t('atlas.weather_delay_badge', {
                                  minutes: Number(z.weather_delay_minutes),
                                  defaultValue: `+${Number(z.weather_delay_minutes)}m weather`,
                                })}
                              </span>
                            </span>
                          )}
                        </span>
                      ) : null}

                      <span className="text-gray-300 leading-snug">
                        {placeCount === 1
                          ? t('atlas.places_count', { count: 1, defaultValue: '1 place' })
                          : t('atlas.places_count_plural', { count: placeCount, defaultValue: `${placeCount} places` })}
                      </span>
                    </div>
                  </button>
                );
              })
            )}
            {realmGateways.length > 0 && (
              <div className="pt-2 mt-2 border-t border-fantasy-border/45 space-y-2">
                <div className="text-[11px] font-bold uppercase tracking-wider text-cyan-300/90 px-0.5 flex items-center gap-1.5">
                  <span aria-hidden="true">🌀</span>
                  <span>{t('atlas.realm_gateways_heading', 'Realm Gateways')}</span>
                </div>
                {realmGateways.map((gw, gwIdx) => {
                  const actionLabel =
                    gw.action_kind === 'starship_jump'
                      ? t('atlas.plot_ftl_jump', 'Plot FTL Jump')
                      : gw.action_kind === 'recall_starship'
                        ? t('atlas.recall_starship', 'Recall Starship')
                        : t('atlas.cross_portal', 'Cross Portal');
                  return (
                    <div
                      key={`${gw.access_point_node_id}-${gw.target_realm_id}-${gwIdx}`}
                      className="hk-card p-2.5 space-y-1.5 border-cyan-700/45 bg-cyan-950/15"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <div className="text-xs font-semibold text-gray-100 flex items-center gap-1.5 flex-wrap min-w-0">
                            <span aria-hidden="true">{gw.icon || '🌀'}</span>
                            <span className="break-words leading-snug min-w-0">{gw.target_realm_name}</span>
                            {gw.is_locked && (
                              <span className="text-[11px] px-1.5 py-0.5 rounded bg-rose-950/70 text-rose-200 border border-rose-700/50">🔒</span>
                            )}
                            {Number(gw.off_realm_objective_count || 0) > 0 && (
                              <span className="text-[11px] px-1.5 py-0.5 rounded-full bg-amber-950/75 text-amber-200 border border-amber-500/50 font-bold">
                                🎯 {gw.off_realm_objective_count}
                              </span>
                            )}
                          </div>
                          <div className="text-xs text-gray-300 break-words leading-snug min-w-0">
                            {gw.access_point_name}
                          </div>
                        </div>
                      </div>
                      {gw.can_cross_now ? (
                        <button
                          type="button"
                          disabled={processingTurn || !canTravel}
                          onClick={() =>
                            onTravel({
                              direct_choice: {
                                label: gw.label,
                                intent: 'movement',
                                sub_intent: gw.action_kind || 'portal_cross',
                                target_node_id: gw.target_node_id || '',
                                target_realm_id: gw.target_realm_id || '',
                                vessel_realm_id: gw.vessel_realm_id || '',
                                portal_edge_type: gw.edge_type || '',
                              },
                            })
                          }
                          className="hk-btn hk-btn-primary w-full min-h-[34px] text-xs px-2.5"
                        >
                          <span>{actionLabel}</span>
                          <ArrowRight size={13} aria-hidden="true" />
                        </button>
                      ) : gw.access_point_location ? (
                        <button
                          type="button"
                          disabled={processingTurn || !canTravel}
                          onClick={() => onTravel(gw.access_point_location)}
                          className="hk-btn hk-btn-ghost border border-fantasy-border/70 w-full min-h-[34px] text-xs px-2.5"
                        >
                          <Navigation size={12} className="shrink-0" aria-hidden="true" />
                          <span className="break-words leading-snug">{t('atlas.route_to_ap', 'Route to Access Point')}</span>
                        </button>
                      ) : null}
                    </div>
                  );
                })}
              </div>
            )}
          </>
        ) : filteredQuests.length === 0 ? (
          <div className="p-6 text-center space-y-3 text-gray-300">
            <p className="text-sm hk-atlas-prose">
              {trimmedQuery
                ? t('atlas.no_search_results', 'No matching regions, locations, or rooms found.')
                : t('atlas.no_active_quests', 'No active quest destinations charted yet.')}
            </p>
            {trimmedQuery && (
              <button
                type="button"
                onClick={() => setSearchQuery('')}
                className="hk-btn hk-btn-ghost min-h-[44px] md:min-h-[36px]"
              >
                {t('atlas.clear_search', 'Clear search')}
              </button>
            )}
          </div>
        ) : (
          filteredQuests.map((qd, idx) => {
            const badge = getQuestBadgeMeta(qd.quest_kind || qd.quest_tag || qd.marker, t);
            const isAtTarget = Boolean(qd.is_current_room || (qd.is_current_place && !qd.sub_name));
            const placeDisplay = qd.place_display_name || qd.place_name;
            const destHeading = qd.sub_name ? qd.sub_name : placeDisplay;
            const destContext = qd.sub_name
              ? `${placeDisplay} · ${qd.zone_name}`
              : qd.zone_name;

            return (
              <div
                key={`${qd.value}-${idx}`}
                className={`hk-card p-3.5 space-y-2.5 ${badge.surfaceCls}`}
              >
                <div className="flex items-center justify-between gap-2 flex-wrap">
                  <span className={`text-xs font-bold px-2.5 py-0.5 rounded-full border ${badge.badgeCls}`}>
                    {badge.icon} {badge.label}
                  </span>
                  {isAtTarget ? (
                    <span className="text-xs px-2 py-0.5 rounded-full bg-emerald-950/70 text-emerald-300 border border-emerald-700/50 font-semibold">
                      {t('atlas.here', 'Here')}
                    </span>
                  ) : formatLocalizedTravelTag(qd.travel_tag, t) ? (
                    <span className="inline-flex flex-wrap items-center gap-1.5">
                      <span className="text-xs font-mono text-gray-300">
                        ⏱ {formatLocalizedTravelTag(qd.travel_tag, t)}
                      </span>
                      {Number(qd.weather_delay_minutes || 0) > 0 && (
                        <span
                          data-testid="worldmap-weather-delay-badge"
                          title={t('atlas.weather_delay_tooltip', {
                            minutes: Number(qd.weather_delay_minutes),
                            defaultValue: `Includes +${Number(qd.weather_delay_minutes)}m outdoor weather delay`,
                          })}
                          className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-full text-[11px] bg-sky-500/15 text-sky-200 border border-sky-400/35 font-semibold leading-snug"
                        >
                          <CloudRain size={10} className="text-sky-300 shrink-0" aria-hidden="true" />
                          <span className="tabular-nums">
                            {t('atlas.weather_delay_badge', {
                              minutes: Number(qd.weather_delay_minutes),
                              defaultValue: `+${Number(qd.weather_delay_minutes)}m weather`,
                            })}
                          </span>
                        </span>
                      )}
                    </span>
                  ) : null}
                </div>

                <div className="space-y-0.5">
                  <div className="text-[15px] font-semibold text-gray-100 leading-snug break-words">
                    {destHeading}
                  </div>
                  <div className="text-xs text-gray-300 break-words">
                    {destContext}
                  </div>
                </div>

                <p className="text-sm text-gray-200 leading-relaxed hk-atlas-prose">
                  {formatMarkerObjective(qd.marker)}
                </p>

                <div className="flex flex-wrap items-center gap-2 pt-0.5">
                  <button
                    type="button"
                    onClick={() => onLocateQuest(qd)}
                    className="hk-btn hk-btn-ghost min-h-[44px] md:min-h-[36px] text-sm px-3"
                  >
                    <MapPin size={14} aria-hidden="true" />
                    <span>{t('atlas.locate', 'Locate')}</span>
                  </button>
                  {!isAtTarget && (
                    <button
                      type="button"
                      disabled={processingTurn || !canTravel || qd.can_travel === false}
                      title={!canTravel ? (travelBlockedReason || t('atlas.travel_blocked', 'Fast travel is currently unavailable.')) : undefined}
                      onClick={() => onTravel(qd.value)}
                      className="hk-btn hk-btn-primary min-h-[44px] md:min-h-[36px] text-sm px-3.5"
                    >
                      <span>{t('atlas.travel', 'Travel')}</span>
                      <ArrowRight size={14} aria-hidden="true" />
                    </button>
                  )}
                </div>
              </div>
            );
          })
        )}
        {leftTab === 'quests' && offRealmQuestDests.length > 0 && (
          <div className="pt-2.5 mt-2.5 border-t border-fantasy-border/25 space-y-2">
            <div className="text-xs font-semibold uppercase tracking-wider text-gray-300 px-0.5">
              {t('atlas.in_another_realm', 'In Another Realm')}
            </div>
            {offRealmQuestDests.map((oq, oqIdx) => (
              <button
                key={`${oq.access_point_node_id}-${oq.target_realm_id}-${oqIdx}`}
                type="button"
                disabled={!oq.access_point_location || processingTurn || !canTravel}
                onClick={() => oq.access_point_location && onTravel(oq.access_point_location)}
                className="w-full rounded-lg border text-left p-2.5 border-fantasy-border/35 bg-white/[0.04] hover:border-cyan-500/50 transition-colors space-y-1"
              >
                <div className="flex items-center justify-between gap-2 text-xs font-semibold text-gray-200 min-w-0">
                  <span className="break-words leading-snug min-w-0">
                    {oq.icon || '🌀'} {t('atlas.return_via_ap', {
                      ap: oq.access_point_name,
                      defaultValue: `In Another Realm — return via ${oq.access_point_name}`,
                    })}
                  </span>
                  <span className="text-[11px] px-1.5 py-0.5 rounded-full bg-amber-950/70 text-amber-200 border border-amber-600/45 shrink-0">
                    {oq.objective_count}
                  </span>
                </div>
                <div className="text-xs text-gray-300 break-words leading-snug min-w-0">
                  {oq.target_realm_name}{oq.markers?.[0] ? ` · ${oq.markers[0]}` : ''}
                </div>
              </button>
            ))}
          </div>
        )}
      </div>
    </aside>
  );
};

export default WorldMapZoneList;

import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ArrowRight, ChevronDown, ChevronRight, CloudRain } from 'lucide-react';
import {
  formatMarkerObjective,
  getNonDefaultAccessBadge,
  getQuestBadgeMeta,
  getSubItemsForPlace,
  textMatchesQuery,
} from './useWorldMapModel';

const VISIBLE_NPC_CHIP_LIMIT = 3;

const WorldMapNodeCard = ({
  place,
  activeZoneObj,
  useTwoColumnDrawer,
  trimmedQuery,
  highlightedTarget,
  expandedPlaces,
  facilityBadgeLabels,
  processingTurn,
  canTravel,
  travelBlockedReason,
  placeRefs,
  roomRefs,
  onTogglePlaceExpanded,
  onTravel,
}) => {
  const { t } = useTranslation();
  const [expandedPlaceNpcs, setExpandedPlaceNpcs] = useState({});
  const [expandedSubNpcs, setExpandedSubNpcs] = useState({});

  const placeName = place.name;
  const placeDisplayName = place.display_name || placeName;
  const placeKey = `${activeZoneObj.zone_name}::${placeName}`;
  const placeRefKey = placeKey.toLowerCase();
  const isHere = Boolean(place.is_current_place);
  const placeKnownNpcs = Array.isArray(place.known_npcs_here) ? place.known_npcs_here : [];
  const placeNpcTotal = Math.max(placeKnownNpcs.length, Number(place.known_npcs_total) || 0);
  const showAllPlaceNpcs = Boolean(expandedPlaceNpcs[placeRefKey]);
  const visiblePlaceNpcs = showAllPlaceNpcs
    ? placeKnownNpcs
    : placeKnownNpcs.slice(0, VISIBLE_NPC_CHIP_LIMIT);
  const hiddenPlaceNpcCount = Math.max(0, placeNpcTotal - VISIBLE_NPC_CHIP_LIMIT);

  useEffect(() => {
    setExpandedPlaceNpcs({});
    setExpandedSubNpcs({});
  }, [placeRefKey]);
  const destValue = place.value || `${activeZoneObj.zone_name} ➔ ${placeName}`;
  const subLocationItems = getSubItemsForPlace(place);

  const subQuestCount = Number(
    place.sub_quest_count ??
      subLocationItems.reduce(
        (acc, s) => acc + ((typeof s === 'object' && s !== null && Array.isArray(s.quest_markers)) ? s.quest_markers.length : 0),
        0
      )
  );
  const directQuestMarkers = Array.isArray(place.direct_quest_markers)
    ? place.direct_quest_markers
    : (subQuestCount > 0 ? [] : (Array.isArray(place.quest_markers) ? place.quest_markers : []));
  const hasDirectQuest = directQuestMarkers.length > 0;
  const directQuestMeta = hasDirectQuest
    ? getQuestBadgeMeta(place.direct_quest_tag || directQuestMarkers[0], t)
    : null;
  const subQuestMeta = subQuestCount > 0
    ? getQuestBadgeMeta((place.sub_quest_tags && place.sub_quest_tags[0]) || place.quest_tag || '', t)
    : null;

  const isTargetPlace = Boolean(
    highlightedTarget &&
    (!highlightedTarget.zoneName || highlightedTarget.zoneName.toLowerCase() === activeZoneObj.zone_name.toLowerCase()) &&
    highlightedTarget.placeName &&
    highlightedTarget.placeName.toLowerCase() === placeName.toLowerCase()
  );
  const subMatchesQuery = Boolean(
    trimmedQuery &&
    subLocationItems.some(sub =>
      typeof sub === 'object' && sub !== null
        ? textMatchesQuery(sub.name || sub.label, trimmedQuery) ||
          (sub.quest_markers || []).some(m => textMatchesQuery(m, trimmedQuery)) ||
          (sub.known_npcs_here || []).some(kn => textMatchesQuery(kn?.name, trimmedQuery))
        : textMatchesQuery(sub, trimmedQuery)
    )
  );
  const defaultExpanded = Boolean(
    isHere || subQuestCount > 0 || hasDirectQuest || isTargetPlace || subMatchesQuery
  );
  const isExpanded = expandedPlaces[placeKey] !== undefined
    ? expandedPlaces[placeKey]
    : defaultExpanded;

  const rawBadges = String(place.badges || '');
  const facilityPills = facilityBadgeLabels.filter(fb => rawBadges.includes(fb.icon));
  const nonDefaultAccess = getNonDefaultAccessBadge(
    place.access_badge,
    place.is_curfew_active,
    place.schedule_locked,
    t
  );

  const cardToneCls = isHere
    ? 'border-emerald-500/60 bg-emerald-950/15'
    : hasDirectQuest
      ? (directQuestMeta?.surfaceCls || 'border-amber-500/60 bg-amber-950/15')
      : subQuestCount > 0
        ? 'border-fantasy-accent/45'
        : '';

  return (
    <article
      ref={(el) => {
        if (el) placeRefs.current[placeRefKey] = el;
      }}
      className={`hk-card ${useTwoColumnDrawer ? 'p-3 space-y-2' : 'p-4 space-y-3'} ${cardToneCls} ${
        isTargetPlace && !highlightedTarget?.subName ? 'ring-2 ring-fantasy-accent' : ''
      }`}
    >
      {/* Building Card Header */}
      <div className={`flex flex-col ${useTwoColumnDrawer ? 'gap-2' : 'sm:flex-row sm:items-start justify-between gap-3'}`}>
        <div className="min-w-0 flex-1 space-y-1.5">
          <div className="flex items-start flex-wrap gap-1.5">
            <span className={`${useTwoColumnDrawer ? 'text-sm' : 'text-base'} leading-snug shrink-0`} aria-hidden="true">
              {place.archetype_emoji || place.emoji || '📍'}
            </span>
            <h4 className={`${useTwoColumnDrawer ? 'text-sm' : 'text-[15px]'} font-semibold text-gray-100 leading-snug break-words`}>
              {placeDisplayName}
            </h4>
            {isHere && (
              <span className="text-xs px-2 py-0.5 rounded-full bg-emerald-950/75 text-emerald-300 border border-emerald-600/50 font-semibold">
                {t('atlas.here', 'Here')}
              </span>
            )}
            {hasDirectQuest && directQuestMeta && (
              <span className={`text-xs px-2.5 py-0.5 rounded-full border font-bold ${directQuestMeta.badgeCls}`}>
                {directQuestMeta.icon} {directQuestMeta.label}
              </span>
            )}
            {!hasDirectQuest && subQuestCount > 0 && subQuestMeta && (
              <span className="text-xs font-semibold text-fantasy-accent flex items-center gap-1">
                <span>{subQuestMeta.icon}</span>
                <span>
                  {subQuestCount === 1
                    ? t('atlas.quests_inside', { count: 1, defaultValue: '1 quest inside' })
                    : t('atlas.quests_inside_plural', { count: subQuestCount, defaultValue: `${subQuestCount} quests inside` })}
                </span>
              </span>
            )}
          </div>

          {/* Quiet Secondary Metadata Line */}
          <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1.5 text-xs text-gray-400">
            {!isHere && place.travel_tag && (
              <span className="font-mono text-gray-300">
                ⏱ {place.travel_tag}
              </span>
            )}
            {!isHere && Number(place.weather_delay_minutes || 0) > 0 && (
              <span
                data-testid="worldmap-weather-delay-badge"
                title={t('atlas.weather_delay_tooltip', {
                  minutes: Number(place.weather_delay_minutes),
                  defaultValue: `Includes +${Number(place.weather_delay_minutes)}m outdoor weather delay`,
                })}
                className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-sky-500/15 text-sky-200 border border-sky-400/35 font-semibold leading-snug"
              >
                <CloudRain size={11} className="text-sky-300 shrink-0" aria-hidden="true" />
                <span className="tabular-nums">
                  {t('atlas.weather_delay_badge', {
                    minutes: Number(place.weather_delay_minutes),
                    defaultValue: `+${Number(place.weather_delay_minutes)}m weather`,
                  })}
                </span>
              </span>
            )}
            {place.archetype && (
              <span>{place.archetype}</span>
            )}
            {place.is_transit_hub && (
              <span className="px-2 py-0.5 rounded-full bg-cyan-950/50 text-cyan-200 border border-cyan-800/50 font-medium">
                🚀 {t('atlas.transit_hub', 'Transit Hub')}
              </span>
            )}
            {nonDefaultAccess && (
              <span className={`px-2 py-0.5 rounded-full border font-medium ${nonDefaultAccess.cls}`}>
                {nonDefaultAccess.label}
              </span>
            )}
            {place.anomalous_site_meta?.badge && (() => {
              const tone = place.anomalous_site_meta.badge_tone || 'amber';
              const pillCls = tone === 'emerald'
                ? 'bg-emerald-950/70 text-emerald-200 border-emerald-500/60'
                : tone === 'crimson'
                  ? 'bg-fuchsia-950/70 text-fuchsia-200 border-fuchsia-500/60'
                  : tone === 'red'
                    ? 'bg-rose-950/70 text-rose-200 border-rose-500/60'
                    : tone === 'slate'
                      ? 'bg-slate-900/75 text-slate-200 border-slate-600/60'
                      : 'bg-amber-950/70 text-amber-200 border-amber-500/60';
              return (
                <span
                  className={`px-2 py-0.5 rounded-full font-semibold border ${pillCls}`}
                  title={place.anomalous_site_meta.tooltip || ''}
                >
                  {place.anomalous_site_meta.badge}
                </span>
              );
            })()}
            {facilityPills.map((fp, fIdx) => (
              <span key={fIdx} className={`px-2 py-0.5 rounded-full border font-medium ${fp.color}`}>
                {fp.label}
              </span>
            ))}
          </div>

          {/* Live Occupancy */}
          {(placeKnownNpcs.length > 0 || place.unmet_activity_count > 0) && (
            <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
              {visiblePlaceNpcs.map((kn, knIdx) => (
                <span
                  key={knIdx}
                  className={`text-xs px-2.5 py-0.5 rounded-full border font-medium inline-flex items-center gap-1 ${
                    kn.status === 'Rendezvous'
                      ? 'bg-amber-950/60 text-amber-200 border-amber-500/50'
                      : 'bg-sky-950/50 text-sky-200 border-sky-700/45'
                  }`}
                >
                  <span>👤 {kn.name}</span>
                  {kn.status === 'Rendezvous' && (
                    <span className="text-amber-300 font-semibold">{t('atlas.meetup', '• Meetup')}</span>
                  )}
                </span>
              ))}
              {placeKnownNpcs.length > VISIBLE_NPC_CHIP_LIMIT && (
                <button
                  type="button"
                  onClick={() =>
                    setExpandedPlaceNpcs((prev) => ({
                      ...prev,
                      [placeRefKey]: !prev[placeRefKey],
                    }))
                  }
                  aria-expanded={showAllPlaceNpcs}
                  className="text-xs px-2.5 py-0.5 rounded-full border border-sky-700/45 bg-sky-950/35 hover:bg-sky-900/50 text-sky-200 font-medium whitespace-normal leading-snug cursor-pointer transition-colors"
                >
                  {showAllPlaceNpcs
                    ? t('world_map.show_less', 'Show less')
                    : t('world_map.more_npcs', {
                        count: hiddenPlaceNpcCount,
                        defaultValue: `+${hiddenPlaceNpcCount} more`,
                      })}
                </button>
              )}
              {place.unmet_activity_count > 0 && (
                <span className="text-xs px-2 py-0.5 rounded-full bg-black/40 text-gray-400 border border-fantasy-border/50 font-mono">
                  👥 +{place.unmet_activity_count}
                </span>
              )}
            </div>
          )}

          {/* Persistent Memory Residue */}
          {place.scene_residue && (
            <p className="text-xs text-gray-400 italic hk-atlas-prose pt-0.5">
              💭 {t('atlas.memory_prefix', 'Memory:')} &ldquo;{place.scene_residue}&rdquo;
            </p>
          )}
        </div>

        {/* Primary Building Travel Action */}
        <div className="shrink-0">
          {isHere ? (
            <span className="inline-flex items-center px-3 py-1.5 rounded-lg bg-emerald-950/60 text-emerald-300 border border-emerald-700/50 text-xs font-semibold">
              {t('atlas.current_location', 'Current Location')}
            </span>
          ) : (
            <button
              type="button"
              disabled={processingTurn || !canTravel || place.can_travel === false}
              title={!canTravel ? (travelBlockedReason || t('atlas.travel_blocked', 'Fast travel is currently unavailable.')) : undefined}
              onClick={() => onTravel(destValue)}
              className={`hk-btn ${
                useTwoColumnDrawer
                  ? 'h-8 min-h-[32px] text-xs px-2.5'
                  : 'min-h-[44px] md:min-h-[36px] text-sm px-3.5'
              } ${
                hasDirectQuest ? 'hk-btn-primary' : 'hk-btn-ghost border border-fantasy-border/70'
              }`}
            >
              <span>{t('atlas.travel_here', 'Travel Here')}</span>
              <ArrowRight size={14} aria-hidden="true" />
            </button>
          )}
        </div>
      </div>

      {/* Building-Level Direct Quest Objective Callout */}
      {hasDirectQuest && (
        <div className="border-l-2 border-amber-400/80 bg-amber-950/30 rounded-r-lg px-3 py-2 space-y-1">
          {directQuestMarkers.map((qm, qmIdx) => (
            <p key={qmIdx} className="text-sm text-gray-100 leading-snug hk-atlas-prose">
              {formatMarkerObjective(qm)}
            </p>
          ))}
        </div>
      )}

      {/* Tier 3 Rooms / Wings */}
      {!place.is_unpurchased_realty && subLocationItems.length > 0 && (
        <div className="pt-2 border-t border-fantasy-border/45 space-y-2">
          <button
            type="button"
            onClick={() => onTogglePlaceExpanded(placeKey, isExpanded)}
            aria-expanded={isExpanded}
            className="w-full flex items-center justify-between gap-2 text-left py-1.5 px-1 min-h-[40px] md:min-h-[32px] text-xs font-semibold text-gray-300 hover:text-gray-100 transition-colors"
          >
            <span className="flex items-center gap-1.5">
              {isExpanded
                ? <ChevronDown size={15} className="text-fantasy-accent shrink-0" aria-hidden="true" />
                : <ChevronRight size={15} className="text-gray-400 shrink-0" aria-hidden="true" />}
              <span>
                {t('atlas.rooms_wings', 'Rooms / Wings:').replace(/[:：]\s*$/, '')} ({subLocationItems.length})
              </span>
            </span>
            {!isExpanded && subQuestCount > 0 && subQuestMeta && (
              <span className={`px-2 py-0.5 rounded-full border text-xs font-semibold ${subQuestMeta.badgeCls}`}>
                {subQuestMeta.icon} {subQuestCount === 1
                  ? t('atlas.quests_inside', { count: 1, defaultValue: '1 quest inside' })
                  : t('atlas.quests_inside_plural', { count: subQuestCount, defaultValue: `${subQuestCount} quests inside` })}
              </span>
            )}
          </button>

          {isExpanded && (() => {
            const roomIds = new Set(
              subLocationItems
                .filter((s) => typeof s === 'object' && s !== null && s.node_id)
                .map((s) => s.node_id)
            );
            const childrenByParentId = {};
            const topLevelSubs = [];
            subLocationItems.forEach((sub, sIdx) => {
              const pSubId =
                typeof sub === 'object' && sub !== null
                  ? String(sub.parent_sub_id || '').trim()
                  : '';
              if (pSubId && roomIds.has(pSubId) && pSubId !== sub.node_id) {
                if (!childrenByParentId[pSubId]) childrenByParentId[pSubId] = [];
                childrenByParentId[pSubId].push({ sub, sIdx });
              } else {
                topLevelSubs.push({ sub, sIdx });
              }
            });

            const renderSubRoomCard = (sub, sIdx, isNested) => {
              const isObj = typeof sub === 'object' && sub !== null;
              const subName = isObj ? (sub.name || sub.label) : sub;
              if (!subName) return null;

              const subHere = Boolean(isObj && sub.is_current_room);
              const subValue = (isObj && sub.value) ? sub.value : `${activeZoneObj.zone_name} ➔ ${placeName} ➔ ${subName}`;
              const subEta = isObj ? (sub.travel_tag || '') : '';
              const subBadge = isObj ? String(sub.access_badge || '') : '';
              const subLocked = Boolean(
                isObj && !sub.is_unlocked && (
                  subBadge.includes('Closed') ||
                  subBadge.includes('Locked') ||
                  subBadge === 'Restricted' ||
                  subBadge === 'Private'
                )
              );
              const subAccessPill = isObj
                ? getNonDefaultAccessBadge(subBadge, false, subLocked, t)
                : null;

              const subQuestMarkers = isObj && Array.isArray(sub.quest_markers) ? sub.quest_markers : [];
              const subQuestTags = isObj && Array.isArray(sub.quest_tags) && sub.quest_tags.length > 0
                ? sub.quest_tags
                : (isObj && sub.quest_tag ? [sub.quest_tag] : []);
              const subHasQuest = subQuestMarkers.length > 0 || subQuestTags.length > 0;
              const primarySubQuestMeta = subHasQuest
                ? getQuestBadgeMeta((isObj && sub.quest_kind) || subQuestTags[0] || subQuestMarkers[0], t)
                : null;

              const subTagLabels = isObj ? [
                sub.is_faction_hq ? `🏛️ ${t('atlas.sub_tag_hq', 'Club HQ')}` : '',
                sub.has_bounty_board ? `📋 ${t('atlas.sub_tag_board', 'Notice Board')}` : '',
                sub.has_merchant_shop ? `🛍️ ${t('atlas.sub_tag_shop', 'Merchant / Quartermaster')}` : '',
                sub.is_transit_hub ? `🚀 ${t('atlas.sub_tag_transit', 'Transit Hub')}` : '',
                sub.is_private ? `🔒 ${t('atlas.sub_tag_private', 'Private')}` : '',
                (!sub.is_private && sub.is_discreet) ? `🤫 ${t('atlas.sub_tag_discreet', 'Discreet')}` : '',
              ].filter(Boolean) : [];

              const isTargetSub = Boolean(
                isTargetPlace &&
                highlightedTarget?.subName &&
                highlightedTarget.subName.toLowerCase() === subName.toLowerCase()
              );
              const roomRefKey = `${activeZoneObj.zone_name}::${placeName}::${subName}`.toLowerCase();
              const subKnownNpcs = isObj && Array.isArray(sub.known_npcs_here) ? sub.known_npcs_here : [];
              const subNpcTotal = Math.max(
                subKnownNpcs.length,
                isObj ? Number(sub.known_npcs_total) || 0 : 0
              );
              const showAllSubNpcs = Boolean(expandedSubNpcs[roomRefKey]);
              const visibleSubNpcs = showAllSubNpcs
                ? subKnownNpcs
                : subKnownNpcs.slice(0, VISIBLE_NPC_CHIP_LIMIT);
              const hiddenSubNpcCount = Math.max(0, subNpcTotal - VISIBLE_NPC_CHIP_LIMIT);

              const roomToneCls = subHere
                ? 'border-emerald-600/60 bg-emerald-950/20'
                : subHasQuest
                  ? (primarySubQuestMeta?.surfaceCls || 'border-amber-500/60 bg-amber-950/20')
                  : 'border-fantasy-border/55 bg-fantasy-darker/35';

              return (
                <div
                  key={`${subName}-${sIdx}`}
                  ref={(el) => {
                    if (el) roomRefs.current[roomRefKey] = el;
                  }}
                  data-nested-sub-room={isNested ? 'true' : undefined}
                  className={`${useTwoColumnDrawer ? 'p-2.5 gap-2' : 'p-3 sm:flex-row sm:items-center gap-2.5'} rounded-xl border flex flex-col justify-between transition-colors ${roomToneCls} ${
                    isTargetSub ? 'ring-2 ring-fantasy-accent' : ''
                  }`}
                >
                  <div className="min-w-0 flex-1 space-y-1.5">
                    <div className="flex items-start flex-wrap gap-2">
                      <span className="text-sm leading-snug shrink-0" aria-hidden="true">
                        {subHere ? '📍' : (subLocked ? '🔒' : '↳')}
                      </span>
                      <span className="text-sm font-semibold text-gray-100 leading-snug break-words">
                        {subName}
                      </span>
                      {subQuestTags.map((qTag, qtIdx) => {
                        const tagMeta = getQuestBadgeMeta(qTag, t);
                        return (
                          <span
                            key={qtIdx}
                            className={`text-xs px-2.5 py-0.5 rounded-full border font-bold ${tagMeta.badgeCls}`}
                          >
                            {tagMeta.icon} {tagMeta.label}
                          </span>
                        );
                      })}
                    </div>

                    {/* Room Secondary Metadata */}
                    {((!subHere && subEta) || (!subHere && isObj && Number(sub.weather_delay_minutes || 0) > 0) || subAccessPill || subTagLabels.length > 0 || (isObj && sub.anomalous_site_meta?.badge) || subKnownNpcs.length > 0) && (
                      <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-xs text-gray-400">
                        {!subHere && subEta && (
                          <span className="font-mono text-gray-300">⏱ {subEta}</span>
                        )}
                        {!subHere && isObj && Number(sub.weather_delay_minutes || 0) > 0 && (
                          <span
                            data-testid="worldmap-weather-delay-badge"
                            title={t('atlas.weather_delay_tooltip', {
                              minutes: Number(sub.weather_delay_minutes),
                              defaultValue: `Includes +${Number(sub.weather_delay_minutes)}m outdoor weather delay`,
                            })}
                            className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-sky-500/15 text-sky-200 border border-sky-400/35 font-semibold leading-snug"
                          >
                            <CloudRain size={11} className="text-sky-300 shrink-0" aria-hidden="true" />
                            <span className="tabular-nums">
                              {t('atlas.weather_delay_badge', {
                                minutes: Number(sub.weather_delay_minutes),
                                defaultValue: `+${Number(sub.weather_delay_minutes)}m weather`,
                              })}
                            </span>
                          </span>
                        )}
                        {subAccessPill && (
                          <span className={`px-2 py-0.5 rounded-full border font-medium ${subAccessPill.cls}`}>
                            {subAccessPill.label}
                          </span>
                        )}
                        {subTagLabels.map((lbl, lIdx) => (
                          <span key={lIdx} className="text-gray-300">{lbl}</span>
                        ))}
                        {isObj && sub.anomalous_site_meta?.badge && (
                          <span
                            className={`px-2 py-0.5 rounded-full border font-semibold ${
                              sub.anomalous_site_meta.badge_tone === 'emerald'
                                ? 'bg-emerald-950/70 text-emerald-200 border-emerald-600/60'
                                : 'bg-amber-950/70 text-amber-200 border-amber-600/60'
                            }`}
                            title={sub.anomalous_site_meta.tooltip || ''}
                          >
                            {sub.anomalous_site_meta.badge}
                          </span>
                        )}
                        {visibleSubNpcs.map((kn, knIdx) => (
                          <span
                            key={knIdx}
                            className={kn.status === 'Rendezvous' ? 'text-amber-300 font-medium' : 'text-sky-300'}
                          >
                            👤 {kn.name}{kn.status === 'Rendezvous' ? ` ${t('atlas.meetup', '• Meetup')}` : ''}
                          </span>
                        ))}
                        {subKnownNpcs.length > VISIBLE_NPC_CHIP_LIMIT && (
                          <button
                            type="button"
                            onClick={() =>
                              setExpandedSubNpcs((prev) => ({
                                ...prev,
                                [roomRefKey]: !prev[roomRefKey],
                              }))
                            }
                            aria-expanded={showAllSubNpcs}
                            className="text-xs px-2 py-0.5 rounded-full border border-sky-700/45 bg-sky-950/35 hover:bg-sky-900/50 text-sky-200 font-medium whitespace-normal leading-snug cursor-pointer transition-colors"
                          >
                            {showAllSubNpcs
                              ? t('world_map.show_less', 'Show less')
                              : t('world_map.more_npcs', {
                                  count: hiddenSubNpcCount,
                                  defaultValue: `+${hiddenSubNpcCount} more`,
                                })}
                          </button>
                        )}
                      </div>
                    )}

                    {/* Tier 3 Pinned Quest / Bounty Objective Text */}
                    {subQuestMarkers.length > 0 && (
                      <div className="space-y-1 pt-0.5">
                        {subQuestMarkers.map((qm, qmIdx) => (
                          <p key={qmIdx} className="text-sm text-gray-100 leading-snug hk-atlas-prose">
                            {formatMarkerObjective(qm)}
                          </p>
                        ))}
                      </div>
                    )}
                  </div>

                  {/* Tier 3 Room Travel Button */}
                  <div className="shrink-0">
                    {subHere ? (
                      <span className="inline-flex items-center px-2.5 py-1 rounded-lg bg-emerald-950/65 text-emerald-300 border border-emerald-700/50 text-xs font-semibold">
                        {t('atlas.here', 'Here')}
                      </span>
                    ) : (
                      <button
                        type="button"
                        disabled={processingTurn || !canTravel || place.can_travel === false}
                        title={!canTravel ? (travelBlockedReason || t('atlas.travel_blocked', 'Fast travel is currently unavailable.')) : undefined}
                        onClick={() => onTravel(subValue)}
                        className={`hk-btn ${
                          useTwoColumnDrawer
                            ? 'h-8 min-h-[32px] text-xs px-2.5'
                            : 'min-h-[44px] md:min-h-[36px] text-xs sm:text-sm px-3'
                        } ${
                          subHasQuest ? 'hk-btn-primary' : 'hk-btn-ghost border border-fantasy-border/70'
                        }`}
                      >
                        <span>{t('atlas.travel', 'Travel')}</span>
                        <ArrowRight size={13} aria-hidden="true" />
                      </button>
                    )}
                  </div>
                </div>
              );
            };

            return (
              <div className="space-y-2">
                {topLevelSubs.map(({ sub, sIdx }) => {
                  const isObj = typeof sub === 'object' && sub !== null;
                  const subKey = isObj ? (sub.node_id || sub.name || sIdx) : `${sub}-${sIdx}`;
                  const children = (isObj && sub.node_id && childrenByParentId[sub.node_id]) || [];
                  if (children.length === 0) {
                    return renderSubRoomCard(sub, sIdx, false);
                  }
                  return (
                    <div key={`group-${subKey}`} className="space-y-1.5">
                      {renderSubRoomCard(sub, sIdx, false)}
                      <div className="ml-4 pl-2.5 border-l-2 border-fantasy-border/50 space-y-1.5">
                        {children.map((ch) => renderSubRoomCard(ch.sub, ch.sIdx, true))}
                      </div>
                    </div>
                  );
                })}
              </div>
            );
          })()}
        </div>
      )}
    </article>
  );
};

export default WorldMapNodeCard;

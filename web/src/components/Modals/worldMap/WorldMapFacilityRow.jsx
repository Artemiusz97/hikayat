import { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ArrowRight, ChevronRight, CloudRain } from 'lucide-react';
import {
  formatMarkerObjective,
  getNonDefaultAccessBadge,
  getQuestBadgeMeta,
} from './useWorldMapModel';
import WorldMapIconTooltip, { getAtlasIconMeta } from './WorldMapIconTooltip';
import { formatLocalizedTravelTag } from './travelTag';

const NPC_POPOVER_NAME_CAP = 8;
const ROOM_ONLY_INTERIOR_ICONS = new Set(['unit', 'alcove', 'discreet', 'private']);

const countVisibleRoomsInTree = (nodes) => {
  if (!Array.isArray(nodes) || nodes.length === 0) return 0;
  let total = 0;
  for (const node of nodes) {
    if (!node || typeof node !== 'object') continue;
    total += 1;
    if (!node.unit_interior_hidden && Array.isArray(node.children) && node.children.length > 0) {
      total += countVisibleRoomsInTree(node.children);
    }
  }
  return total;
};

const getFacilityFeatureIcons = (place, nonDefaultAccess) => {
  const ordered = [];
  const seen = new Set();
  const push = (key) => {
    if (!key || seen.has(key)) return;
    seen.add(key);
    ordered.push(key);
  };

  if (Array.isArray(place?.feature_icons) && place.feature_icons.length > 0) {
    for (const k of place.feature_icons) push(k);
  } else {
    const rawBadges = String(place?.badges || '');
    if (place?.is_faction_hq || rawBadges.includes('🏛️')) push('hq');
    if (place?.has_bounty_board || rawBadges.includes('📋') || rawBadges.includes('📻')) push('board');
    if (place?.has_merchant_shop || rawBadges.includes('🛍️')) push('shop');
    if (place?.is_transit_hub || rawBadges.includes('🚀')) push('transit');
    if (rawBadges.includes('🏠')) push('home');
    if (place?.is_patron_dwelling) push('patron');
    if (place?.is_discreet) push('discreet');
    if (place?.is_private) push('private');
  }

  if (nonDefaultAccess?.iconOnly && nonDefaultAccess.iconKey) {
    push(nonDefaultAccess.iconKey);
  }

  return ordered;
};

const buildGroupedNpcSummary = (place, placeDisplayName) => {
  const rawGroups = Array.isArray(place?.known_npcs_by_room) && place.known_npcs_by_room.length > 0
    ? place.known_npcs_by_room
    : (Array.isArray(place?.known_npcs_here) && place.known_npcs_here.length > 0
        ? [{
            room_name: placeDisplayName,
            npc_names: place.known_npcs_here
              .map((kn) => (typeof kn === 'object' && kn !== null ? String(kn.name || '').trim() : String(kn || '').trim()))
              .filter(Boolean),
          }]
        : []);

  let rawTotal = 0;
  let shownCount = 0;
  const displaySegments = [];

  for (const grp of rawGroups) {
    const roomName = String(grp?.room_name || placeDisplayName || '').trim();
    const names = Array.isArray(grp?.npc_names)
      ? grp.npc_names.map((n) => String(n || '').trim()).filter(Boolean)
      : [];
    if (names.length === 0) continue;
    rawTotal += names.length;
    if (shownCount < NPC_POPOVER_NAME_CAP) {
      const slice = names.slice(0, NPC_POPOVER_NAME_CAP - shownCount);
      if (slice.length > 0) {
        shownCount += slice.length;
        displaySegments.push(roomName ? `${roomName}: ${slice.join(', ')}` : slice.join(', '));
      }
    }
  }

  const totalCount = Math.max(
    rawTotal,
    Number(place?.known_npcs_total) || 0,
    Array.isArray(place?.known_npcs_here) ? place.known_npcs_here.length : 0
  );
  const remainingCount = Math.max(0, totalCount - shownCount);

  return {
    totalCount,
    summaryText: displaySegments.join(' · '),
    remainingCount,
  };
};

const getAnomalousBadgeClass = (tone) => {
  if (tone === 'emerald') return 'bg-emerald-950/70 text-emerald-200 border-emerald-500/60';
  if (tone === 'crimson') return 'bg-fuchsia-950/70 text-fuchsia-200 border-fuchsia-500/60';
  if (tone === 'red') return 'bg-rose-950/70 text-rose-200 border-rose-500/60';
  if (tone === 'slate') return 'bg-slate-900/75 text-slate-200 border-slate-600/60';
  return 'bg-amber-950/70 text-amber-200 border-amber-500/60';
};

const WorldMapFacilityRow = ({
  place,
  activeZoneObj,
  useTwoColumnDrawer = false,
  highlightedTarget = null,
  processingTurn = false,
  canTravel = true,
  travelBlockedReason = '',
  placeRefs = null,
  activeTooltip,
  onOpenTooltip,
  onCloseTooltip,
  onInspect = null,
  onTravel,
}) => {
  const { t } = useTranslation();
  const [openQuestKey, setOpenQuestKey] = useState(null);

  const placeName = place?.name || '';
  const placeDisplayName = place?.display_name || placeName;
  const zoneName = activeZoneObj?.zone_name || '';
  const placeRefKey = `${zoneName}::${placeName}`.toLowerCase();
  const isDirectQuestOpen = openQuestKey === placeRefKey;
  const isHere = Boolean(place?.is_current_place);
  const destValue = place?.value || `${zoneName} ➔ ${placeName}`;
  const roomTree = useMemo(
    () => (Array.isArray(place?.room_tree) ? place.room_tree : []),
    [place?.room_tree]
  );

  const visibleRoomCount = useMemo(() => {
    if (place?.total_room_count !== undefined && place?.total_room_count !== null) {
      const parsed = Number(place.total_room_count);
      if (Number.isFinite(parsed) && parsed >= 0) return parsed;
    }
    return countVisibleRoomsInTree(roomTree);
  }, [place?.total_room_count, roomTree]);

  const isSingleLeafEntranceRoom =
    roomTree.length === 1 &&
    !(Array.isArray(roomTree[0]?.children) && roomTree[0].children.length > 0) &&
    (roomTree[0]?.space_role || 'room') === 'room';

  const canInspect = Boolean(
    !place?.is_unpurchased_realty &&
    place?.node_id &&
    visibleRoomCount > 0 &&
    !isSingleLeafEntranceRoom &&
    typeof onInspect === 'function'
  );

  const nonDefaultAccess = getNonDefaultAccessBadge(
    place?.access_badge,
    Boolean(place?.is_curfew_active),
    Boolean(place?.schedule_locked),
    t
  );
  const featureIcons = useMemo(() => {
    const raw = getFacilityFeatureIcons(place, nonDefaultAccess);
    return canInspect ? raw.filter((key) => !ROOM_ONLY_INTERIOR_ICONS.has(key)) : raw;
  }, [place, nonDefaultAccess, canInspect]);

  const directQuestMarkers = Array.isArray(place?.direct_quest_markers)
    ? place.direct_quest_markers
    : (Number(place?.sub_quest_count || 0) > 0 ? [] : (Array.isArray(place?.quest_markers) ? place.quest_markers : []));
  const subQuestCount = Number(place?.sub_quest_count || 0);
  const hasDirectQuest = directQuestMarkers.length > 0;
  const directQuestMeta = hasDirectQuest
    ? getQuestBadgeMeta(place?.direct_quest_tag || directQuestMarkers[0], t)
    : null;
  const subQuestMeta = !hasDirectQuest && subQuestCount > 0
    ? getQuestBadgeMeta((place?.sub_quest_tags && place.sub_quest_tags[0]) || place?.quest_tag || '', t)
    : null;

  const npcSummary = useMemo(
    () => buildGroupedNpcSummary(place, placeDisplayName),
    [place, placeDisplayName]
  );

  const isTargetPlace = Boolean(
    highlightedTarget &&
    (!highlightedTarget.zoneName || highlightedTarget.zoneName.toLowerCase() === zoneName.toLowerCase()) &&
    highlightedTarget.placeName &&
    highlightedTarget.placeName.toLowerCase() === placeName.toLowerCase()
  );

  const weatherDelay = Number(place?.weather_delay_minutes || 0);
  const cardToneCls = isHere
    ? 'border-l-2 border-emerald-400 bg-emerald-500/[0.07]'
    : hasDirectQuest
      ? (directQuestMeta?.surfaceCls || 'border-l-2 border-amber-400/75 bg-amber-500/[0.06]')
      : subQuestCount > 0
        ? 'border-l-2 border-fantasy-accent/55'
        : '';

  const localizedTravelTag = !isHere ? formatLocalizedTravelTag(place?.travel_tag, t) : '';
  const travelLabel = localizedTravelTag
    ? t('atlas.travel_with_tag', {
        tag: localizedTravelTag,
        defaultValue: `Travel · ${localizedTravelTag}`,
      })
    : t('atlas.travel', 'Travel');

  const tooltipShared = {
    activeTooltip,
    onOpen: onOpenTooltip,
    onClose: onCloseTooltip,
    stopPropagation: true,
    popoverClassName: 'max-w-[min(16rem,calc(100vw-3rem))]',
  };

  return (
    <article
      ref={(el) => {
        if (placeRefs?.current && el) placeRefs.current[placeRefKey] = el;
      }}
      onClick={canInspect ? () => onInspect(place.node_id) : undefined}
      className={`${useTwoColumnDrawer ? 'px-3.5 py-2.5' : 'px-4 sm:px-5 py-3'} transition-colors ${
        canInspect ? 'cursor-pointer hover:bg-fantasy-accent/[0.07]' : ''
      } ${cardToneCls} ${
        isTargetPlace && !highlightedTarget?.subName ? 'ring-1 ring-inset ring-fantasy-accent' : ''
      } min-w-0`}
    >
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2.5 min-w-0">
        {/* Anchored Emoji + Title Block (zero orphan emoji / room count wrapping) */}
        <div className="flex items-start gap-2 min-w-0 flex-1">
          <span className="text-sm leading-snug shrink-0 mt-0.5" aria-hidden="true">
            {place?.archetype_emoji || place?.emoji || '📍'}
          </span>
          <div className="min-w-0 flex-1 space-y-1.5">
            {/* Primary Line: Title + Single Here + Action-Critical Pills */}
            <div className="flex flex-wrap items-center gap-x-1.5 gap-y-1 min-w-0">
              <h4 className={`${useTwoColumnDrawer ? 'text-[13px]' : 'text-sm sm:text-[15px]'} font-semibold text-gray-100 leading-snug break-words min-w-0`}>
                {placeDisplayName}
              </h4>
              {isHere && (
                <span className="text-[11px] px-2 py-0.5 rounded-full bg-emerald-950/75 text-emerald-300 border border-emerald-500/50 font-semibold leading-none shrink-0">
                  {t('atlas.here', 'Here')}
                </span>
              )}
              {hasDirectQuest && directQuestMeta && (
                !canInspect ? (
                  <button
                    type="button"
                    aria-expanded={isDirectQuestOpen}
                    title={t('atlas.active_quest_objective_here', 'Active Quest Objective Here')}
                    onClick={(e) => {
                      e.stopPropagation();
                      setOpenQuestKey((prev) => (prev === placeRefKey ? null : placeRefKey));
                    }}
                    className={`inline-flex items-center gap-1 text-[11px] px-2 py-0.5 rounded-full border font-bold leading-snug cursor-pointer ${directQuestMeta.badgeCls}`}
                  >
                    <span aria-hidden="true">{directQuestMeta.icon}</span>
                    <span>
                      {directQuestMarkers.length > 1
                        ? `${directQuestMeta.label} (${directQuestMarkers.length})`
                        : directQuestMeta.label}
                    </span>
                  </button>
                ) : (
                  <span className={`text-[11px] px-2 py-0.5 rounded-full border font-bold leading-snug ${directQuestMeta.badgeCls}`}>
                    {directQuestMeta.icon} {directQuestMeta.label}
                  </span>
                )
              )}
              {!hasDirectQuest && subQuestCount > 0 && subQuestMeta && (
                <span className={`text-[11px] px-2 py-0.5 rounded-full border font-semibold leading-snug ${subQuestMeta.badgeCls}`}>
                  {subQuestMeta.icon}{' '}
                  {subQuestCount === 1
                    ? t('atlas.region_quest_count', { count: 1, defaultValue: '1 Quest' })
                    : t('atlas.region_quest_count_plural', { count: subQuestCount, defaultValue: `${subQuestCount} Quests` })}
                </span>
              )}
              {nonDefaultAccess && !nonDefaultAccess.iconOnly && (
                <span className={`text-[11px] px-2 py-0.5 rounded-full border font-medium leading-snug ${nonDefaultAccess.cls}`}>
                  {nonDefaultAccess.label}
                </span>
              )}
              {place?.anomalous_site_meta?.badge && (
                <span
                  className={`text-[11px] px-2 py-0.5 rounded-full border font-semibold leading-snug ${getAnomalousBadgeClass(place.anomalous_site_meta.badge_tone)}`}
                  title={place.anomalous_site_meta.tooltip || ''}
                >
                  {place.anomalous_site_meta.badge}
                </span>
              )}
              {!isHere && weatherDelay > 0 && (
                <span
                  data-testid="worldmap-weather-delay-badge"
                  title={t('atlas.weather_delay_tooltip', {
                    minutes: weatherDelay,
                    defaultValue: `Includes +${weatherDelay}m outdoor weather delay`,
                  })}
                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-sky-500/15 text-sky-200 border border-sky-400/35 text-[11px] font-semibold leading-snug"
                >
                  <CloudRain size={10} className="text-sky-300 shrink-0" aria-hidden="true" />
                  <span className="tabular-nums">
                    {t('atlas.weather_delay_badge', {
                      minutes: weatherDelay,
                      defaultValue: `+${weatherDelay}m weather`,
                    })}
                  </span>
                </span>
              )}
            </div>

            {/* Secondary Compact Metadata Line: Archetype + Room Count Trigger + High-Signal Icon Chips */}
            {(place?.archetype || canInspect || featureIcons.length > 0 || place?.scene_residue || npcSummary.totalCount > 0 || Number(place?.unmet_activity_count || 0) > 0) && (
              <div className="flex flex-wrap items-center gap-1.5 text-xs text-gray-300 min-w-0">
                {place?.archetype && (
                  <span className="text-xs text-gray-300 leading-snug break-words">
                    {place.archetype}
                  </span>
                )}

                {canInspect && (
                  <>
                    {place?.archetype && (
                      <span aria-hidden="true" className="text-gray-400">·</span>
                    )}
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        onInspect(place.node_id);
                      }}
                      className="inline-flex items-center gap-0.5 text-xs font-medium text-fantasy-accent hover:text-fantasy-accent-hover underline-offset-2 hover:underline cursor-pointer"
                    >
                      <span className="tabular-nums">
                        {visibleRoomCount === 1
                          ? t('atlas.rooms_count', { count: 1, defaultValue: '1 room' })
                          : t('atlas.rooms_count_plural', { count: visibleRoomCount, defaultValue: `${visibleRoomCount} rooms` })}
                      </span>
                      <ChevronRight size={13} aria-hidden="true" />
                    </button>
                  </>
                )}

                {featureIcons.map((iconKey) => {
                  const meta = getAtlasIconMeta(iconKey, t);
                  return (
                    <WorldMapIconTooltip
                      key={`${place?.node_id || placeName}-${iconKey}`}
                      id={`fac-${place?.node_id || placeName}-${iconKey}`}
                      icon={meta.icon}
                      ariaLabel={meta.label}
                      title={meta.label}
                      description={meta.description}
                      className={meta.chipCls}
                      align="start"
                      {...tooltipShared}
                    />
                  );
                })}

                {place?.scene_residue && (() => {
                  const memMeta = getAtlasIconMeta('memory', t);
                  return (
                    <WorldMapIconTooltip
                      key={`fac-${place?.node_id || placeName}-memory`}
                      id={`fac-${place?.node_id || placeName}-memory`}
                      icon={memMeta.icon}
                      ariaLabel={memMeta.label}
                      title={memMeta.label}
                      description={place.scene_residue}
                      className={memMeta.chipCls}
                      align="start"
                      {...tooltipShared}
                    />
                  );
                })()}

                {npcSummary.totalCount > 0 && (() => {
                  const npcMeta = getAtlasIconMeta('npc_summary', t);
                  const npcLabel = t('atlas.npc_count_title', {
                    count: npcSummary.totalCount,
                    defaultValue: `${npcSummary.totalCount} known present`,
                  });
                  return (
                    <WorldMapIconTooltip
                      key={`fac-${place?.node_id || placeName}-npcs`}
                      id={`fac-${place?.node_id || placeName}-npcs`}
                      icon={npcMeta.icon}
                      label={String(npcSummary.totalCount)}
                      ariaLabel={npcLabel}
                      title={npcLabel}
                      description={npcSummary.summaryText || npcMeta.description}
                      className={npcMeta.chipCls}
                      align="start"
                      {...tooltipShared}
                    >
                      {npcSummary.remainingCount > 0 && (
                        <span className="text-fantasy-accent font-semibold">
                          {t('world_map.more_npcs', {
                            count: npcSummary.remainingCount,
                            defaultValue: `+${npcSummary.remainingCount} more`,
                          })}
                        </span>
                      )}
                    </WorldMapIconTooltip>
                  );
                })()}

                {Number(place?.unmet_activity_count || 0) > 0 && (
                  <span className="text-[11px] px-1.5 py-0.5 rounded-md bg-white/[0.05] text-gray-300 border border-fantasy-border/35 font-mono leading-none">
                    👥 +{place.unmet_activity_count}
                  </span>
                )}
              </div>
            )}
          </div>
        </div>

        {/* Right Action: Single Travel button (row itself is clickable to inspect) */}
        {!isHere && (
          <div className="flex items-center gap-1.5 shrink-0">
            <button
              type="button"
              disabled={processingTurn || !canTravel || place?.can_travel === false}
              title={!canTravel ? (travelBlockedReason || t('atlas.travel_blocked', 'Fast travel is currently unavailable.')) : undefined}
              onClick={(e) => {
                e.stopPropagation();
                onTravel?.(destValue);
              }}
              className={`hk-btn whitespace-nowrap ${
                useTwoColumnDrawer
                  ? 'h-8 min-h-[32px] text-xs px-2.5'
                  : 'min-h-[38px] md:min-h-[34px] text-xs sm:text-sm px-3'
              } ${
                hasDirectQuest ? 'hk-btn-primary' : 'hk-btn-ghost border border-fantasy-border/45'
              }`}
            >
              <span>{travelLabel}</span>
              <ArrowRight size={13} aria-hidden="true" />
            </button>
          </div>
        )}
      </div>

      {/* Collapsible direct quest objective drawer for un-inspectable facility cards */}
      {!canInspect && hasDirectQuest && isDirectQuestOpen && (
        <div
          onClick={(e) => e.stopPropagation()}
          className="mt-2 pt-2 border-t border-fantasy-border/25 space-y-1.5 min-w-0"
        >
          {directQuestMarkers.map((qm, qmIdx) => (
            <p key={qmIdx} className="text-xs text-gray-100 leading-snug hk-atlas-prose break-words">
              {formatMarkerObjective(qm)}
            </p>
          ))}
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              setOpenQuestKey(null);
            }}
            className="text-xs font-semibold text-fantasy-accent hover:text-fantasy-accent-hover underline-offset-2 hover:underline cursor-pointer"
          >
            {t('atlas.hide_quest', 'Hide quest')}
          </button>
        </div>
      )}
    </article>
  );
};

export default WorldMapFacilityRow;

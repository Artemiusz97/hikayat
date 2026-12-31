import { useTranslation } from 'react-i18next';
import { ArrowRight, ChevronDown, ChevronRight, CloudRain } from 'lucide-react';
import {
  formatMarkerObjective,
  getNonDefaultAccessBadge,
  getQuestBadgeMeta,
} from './useWorldMapModel';
import WorldMapIconTooltip, { getAtlasIconMeta } from './WorldMapIconTooltip';

const NPC_POPOVER_NAME_CAP = 8;

const hasQuestInSubtree = (node) => {
  if (!node || typeof node !== 'object') return false;
  if (
    (Array.isArray(node.quest_markers) && node.quest_markers.length > 0) ||
    (Array.isArray(node.quest_tags) && node.quest_tags.length > 0) ||
    node.quest_tag
  ) {
    return true;
  }
  if (!node.unit_interior_hidden && Array.isArray(node.children)) {
    return node.children.some(hasQuestInSubtree);
  }
  return false;
};

const getRoomFeatureIcons = (node, nonDefaultAccess) => {
  const ordered = [];
  const seen = new Set();
  const push = (key) => {
    if (!key || seen.has(key)) return;
    seen.add(key);
    ordered.push(key);
  };

  if (Array.isArray(node?.feature_icons) && node.feature_icons.length > 0) {
    for (const k of node.feature_icons) push(k);
  } else {
    if (node?.is_faction_hq) push('hq');
    if (node?.has_bounty_board) push('board');
    if (node?.has_merchant_shop) push('shop');
    if (node?.is_transit_hub) push('transit');
    if (node?.is_patron_dwelling) push('patron');
    if (node?.space_role === 'unit' || node?.space_role === 'wing') push('unit');
    if (node?.space_role === 'alcove') push('alcove');
    if (node?.is_private) push('private');
    if (!node?.is_private && node?.is_discreet) push('discreet');
  }

  if (nonDefaultAccess?.iconOnly && nonDefaultAccess.iconKey) {
    push(nonDefaultAccess.iconKey);
  }

  return ordered;
};

const buildRoomNpcSummary = (npcs, total) => {
  const names = (Array.isArray(npcs) ? npcs : [])
    .map((kn) => {
      if (typeof kn !== 'object' || kn === null) return String(kn || '').trim();
      const base = String(kn.name || '').trim();
      return base;
    })
    .filter(Boolean);
  const totalCount = Math.max(names.length, Number(total) || 0);
  const shown = names.slice(0, NPC_POPOVER_NAME_CAP);
  const remainingCount = Math.max(0, totalCount - shown.length);
  return {
    totalCount,
    summaryText: shown.join(', '),
    remainingCount,
  };
};

const getAnomalousBadgeClass = (tone) => {
  if (tone === 'emerald') return 'bg-emerald-950/70 text-emerald-200 border-emerald-600/60';
  if (tone === 'crimson') return 'bg-fuchsia-950/70 text-fuchsia-200 border-fuchsia-600/60';
  if (tone === 'red') return 'bg-rose-950/70 text-rose-200 border-rose-600/60';
  if (tone === 'slate') return 'bg-slate-900/75 text-slate-200 border-slate-600/60';
  return 'bg-amber-950/70 text-amber-200 border-amber-600/60';
};

const WorldMapRoomTree = ({
  nodes = [],
  place = null,
  activeZoneObj = null,
  wideModal = true,
  useTwoColumnDrawer = false,
  quickFilter = 'all',
  trimmedQuery = '',
  highlightedTarget = null,
  expandedRoomIds = {},
  openQuestRoomIds = {},
  roomRefs = null,
  activeTooltip,
  onOpenTooltip,
  onCloseTooltip,
  processingTurn = false,
  canTravel = true,
  travelBlockedReason = '',
  onTravel,
  onDrillUnit,
  onToggleRoomExpanded,
  onToggleQuestDrawer,
  depth = 0,
}) => {
  const { t } = useTranslation();

  if (!Array.isArray(nodes) || nodes.length === 0) return null;

  const zoneName = activeZoneObj?.zone_name || '';
  const placeName = place?.name || '';
  const isTargetPlace = Boolean(
    highlightedTarget &&
    (!highlightedTarget.zoneName || highlightedTarget.zoneName.toLowerCase() === zoneName.toLowerCase()) &&
    highlightedTarget.placeName &&
    highlightedTarget.placeName.toLowerCase() === placeName.toLowerCase()
  );

  const tooltipShared = {
    activeTooltip,
    onOpen: onOpenTooltip,
    onClose: onCloseTooltip,
    stopPropagation: true,
    popoverClassName: 'max-w-[min(16rem,calc(100vw-3rem))]',
  };

  return (
    <div className={depth === 0 ? 'space-y-1.5 min-w-0' : 'space-y-1 min-w-0'}>
      {nodes.map((node, idx) => {
        if (!node || typeof node !== 'object') return null;
        const nodeId = node.node_id || `${placeName}-${depth}-${idx}`;
        const nodeName = node.name || node.label || '';
        if (!nodeName) return null;

        const spaceRole = node.space_role || 'room';
        const isAlcove = spaceRole === 'alcove';
        const isContainer = spaceRole === 'unit' || spaceRole === 'wing';
        const isUnitHidden = Boolean(node.unit_interior_hidden);
        const children = !isUnitHidden && Array.isArray(node.children) ? node.children : [];
        const hasVisibleChildren = children.length > 0;
        const descendantCount = Number(node.descendant_count || children.length || 0);

        const isHere = Boolean(node.is_current_room);
        const nodeValue = node.value || `${zoneName} ➔ ${placeName} ➔ ${nodeName}`;
        const isLockedLive = Boolean(node.is_curfew_active || node.schedule_locked);
        const nonDefaultAccess = getNonDefaultAccessBadge(
          node.access_badge,
          Boolean(node.is_curfew_active),
          Boolean(node.schedule_locked),
          t
        );
        const featureIcons = getRoomFeatureIcons(node, nonDefaultAccess).filter(
          (key) => !(isAlcove && key === 'alcove')
        );

        const questMarkers = Array.isArray(node.quest_markers) ? node.quest_markers : [];
        const questTags = Array.isArray(node.quest_tags) && node.quest_tags.length > 0
          ? node.quest_tags
          : (node.quest_tag ? [node.quest_tag] : []);
        const hasQuest = questMarkers.length > 0 || questTags.length > 0;
        const questMeta = hasQuest
          ? getQuestBadgeMeta(node.quest_kind || questTags[0] || questMarkers[0], t)
          : null;
        const isQuestOpen = Boolean(openQuestRoomIds[nodeId]);

        const isTargetRoom = Boolean(
          isTargetPlace &&
          highlightedTarget?.subName &&
          highlightedTarget.subName.toLowerCase() === nodeName.toLowerCase()
        );

        const hasFilterOrSearch = Boolean((quickFilter && quickFilter !== 'all') || trimmedQuery);
        const defaultExpanded = hasVisibleChildren && Boolean(
          node.is_current_ancestor ||
          node.is_current_room ||
          hasQuestInSubtree(node) ||
          hasFilterOrSearch ||
          !isContainer
        );
        const isExpanded = expandedRoomIds[nodeId] !== undefined
          ? Boolean(expandedRoomIds[nodeId])
          : defaultExpanded;

        const roomNpcs = Array.isArray(node.known_npcs_here) ? node.known_npcs_here : [];
        const npcSummary = buildRoomNpcSummary(roomNpcs, node.known_npcs_total);
        const showInlineNpcs = wideModal && !useTwoColumnDrawer && roomNpcs.length > 0 && roomNpcs.length <= 2 && npcSummary.totalCount <= 2;

        const roomRefKey = `${zoneName}::${placeName}::${nodeName}`.toLowerCase();
        const weatherDelay = Number(node.weather_delay_minutes || 0);

        const rowToneCls = isHere
          ? 'border-emerald-600/60 bg-emerald-950/20'
          : isAlcove
            ? 'border-violet-500/45 bg-violet-950/15'
            : hasQuest
              ? (questMeta?.surfaceCls || 'border-amber-500/55 bg-amber-950/15')
              : 'border-fantasy-border/50 bg-fantasy-darker/35';

        const branchGuideCls = depth > 0
          ? (isAlcove
              ? 'ml-3 pl-2.5 border-l-2 border-dashed border-violet-500/70'
              : 'ml-3 pl-2.5 border-l-2 border-fantasy-border/65')
          : '';

        const content = (
          <div className="space-y-1 min-w-0">
            <div
              ref={(el) => {
                if (roomRefs?.current && el) roomRefs.current[roomRefKey] = el;
              }}
              data-space-role={spaceRole}
              data-nested-sub-room={depth > 0 ? 'true' : undefined}
              className={`rounded-lg border px-2.5 py-1.5 min-w-0 transition-colors ${rowToneCls} ${
                isTargetRoom ? 'ring-2 ring-fantasy-accent' : ''
              }`}
            >
              <div className="flex flex-wrap items-center justify-between gap-x-2 gap-y-1.5 min-w-0">
                <div className="flex flex-wrap items-center gap-x-1.5 gap-y-1 min-w-0 flex-1">
                  {/* Leading toggle or space glyph */}
                  {isUnitHidden ? (
                    <span
                      className="text-xs leading-none shrink-0"
                      title={t('atlas.unit_hidden_hint', 'Interior hidden until unlocked or invited')}
                      aria-label={t('atlas.unit_hidden_hint', 'Interior hidden until unlocked or invited')}
                    >
                      🔒
                    </span>
                  ) : hasVisibleChildren ? (
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        onToggleRoomExpanded?.(nodeId, isExpanded);
                      }}
                      aria-expanded={isExpanded}
                      aria-label={isExpanded
                        ? t('atlas.collapse_room', { name: nodeName, defaultValue: `Collapse ${nodeName}` })
                        : t('atlas.expand_room', { name: nodeName, defaultValue: `Expand ${nodeName}` })}
                      className="inline-flex items-center justify-center h-6 w-6 rounded hover:bg-white/10 text-gray-300 hover:text-gray-100 shrink-0 cursor-pointer"
                    >
                      {isExpanded
                        ? <ChevronDown size={14} className="text-fantasy-accent" aria-hidden="true" />
                        : <ChevronRight size={14} aria-hidden="true" />}
                    </button>
                  ) : isAlcove ? (() => {
                    const alcoveMeta = getAtlasIconMeta('alcove', t);
                    return (
                      <WorldMapIconTooltip
                        key={`room-${nodeId}-alcove`}
                        id={`room-${nodeId}-alcove`}
                        icon="◌"
                        ariaLabel={alcoveMeta.label}
                        title={alcoveMeta.label}
                        description={alcoveMeta.description}
                        className="bg-violet-950/45 text-violet-200 border-dashed border-violet-500/70 hover:border-violet-300 min-h-[22px] min-w-[22px] px-1 py-0.5"
                        align="start"
                        {...tooltipShared}
                      />
                    );
                  })() : isHere ? (
                    <span className="text-xs leading-none shrink-0" aria-hidden="true">📍</span>
                  ) : isLockedLive ? (
                    <span className="text-xs leading-none shrink-0" aria-hidden="true">🔒</span>
                  ) : isContainer ? (
                    <span className="text-xs leading-none shrink-0" aria-hidden="true">🚪</span>
                  ) : null}

                  <span className={`${useTwoColumnDrawer ? 'text-xs' : 'text-sm'} font-medium text-gray-100 leading-snug break-words min-w-0`}>
                    {nodeName}
                  </span>

                  {/* Icon-only feature badges */}
                  {featureIcons.map((iconKey) => {
                    const meta = getAtlasIconMeta(iconKey, t);
                    return (
                      <WorldMapIconTooltip
                        key={`${nodeId}-${iconKey}`}
                        id={`room-${nodeId}-${iconKey}`}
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

                  {/* Live/action-critical pills */}
                  {nonDefaultAccess && !nonDefaultAccess.iconOnly && (
                    <span className={`text-[11px] px-1.5 py-0.5 rounded-full border font-medium leading-snug ${nonDefaultAccess.cls}`}>
                      {nonDefaultAccess.label}
                    </span>
                  )}

                  {node.anomalous_site_meta?.badge && (
                    <span
                      className={`text-[11px] px-1.5 py-0.5 rounded-full border font-semibold leading-snug ${getAnomalousBadgeClass(node.anomalous_site_meta.badge_tone)}`}
                      title={node.anomalous_site_meta.tooltip || ''}
                    >
                      {node.anomalous_site_meta.badge}
                    </span>
                  )}

                  {!isHere && weatherDelay > 0 && (
                    <span
                      data-testid="worldmap-weather-delay-badge"
                      title={t('atlas.weather_delay_tooltip', {
                        minutes: weatherDelay,
                        defaultValue: `Includes +${weatherDelay}m outdoor weather delay`,
                      })}
                      className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-full bg-sky-500/15 text-sky-200 border border-sky-400/35 text-[11px] font-semibold leading-snug"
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

                  {/* Clickable Quest Pill (toggles collapsible inline objective drawer) */}
                  {hasQuest && questMeta && (
                    <button
                      type="button"
                      aria-expanded={isQuestOpen}
                      onClick={(e) => {
                        e.stopPropagation();
                        onToggleQuestDrawer?.(nodeId);
                      }}
                      className={`inline-flex items-center gap-1 text-[11px] px-2 py-0.5 rounded-full border font-bold leading-snug cursor-pointer ${questMeta.badgeCls}`}
                    >
                      <span aria-hidden="true">{questMeta.icon}</span>
                      <span>
                        {questMarkers.length > 1 ? `${questMeta.label} (${questMarkers.length})` : questMeta.label}
                      </span>
                    </button>
                  )}

                  {/* Memory icon chip */}
                  {node.scene_residue && (() => {
                    const memMeta = getAtlasIconMeta('memory', t);
                    return (
                      <WorldMapIconTooltip
                        key={`room-${nodeId}-memory`}
                        id={`room-${nodeId}-memory`}
                        icon={memMeta.icon}
                        ariaLabel={memMeta.label}
                        title={memMeta.label}
                        description={node.scene_residue}
                        className={memMeta.chipCls}
                        align="start"
                        {...tooltipShared}
                      />
                    );
                  })()}

                  {/* NPC chips: names inline only on wide modal with <= 2 NPCs; otherwise 👤 N popover */}
                  {showInlineNpcs ? (
                    roomNpcs.map((kn, knIdx) => (
                      <span
                        key={`${nodeId}-npc-${knIdx}`}
                        className={`text-[11px] px-1.5 py-0.5 rounded-full border leading-snug ${
                          kn.status === 'Rendezvous'
                            ? 'bg-amber-950/60 text-amber-200 border-amber-500/50 font-medium'
                            : 'bg-sky-950/45 text-sky-200 border-sky-700/45'
                        }`}
                      >
                        👤 {kn.name}{kn.status === 'Rendezvous' ? ` ${t('atlas.meetup', '• Meetup')}` : ''}
                      </span>
                    ))
                  ) : npcSummary.totalCount > 0 ? (() => {
                    const npcMeta = getAtlasIconMeta('npc_summary', t);
                    const npcLabel = t('atlas.npc_count_title', {
                      count: npcSummary.totalCount,
                      defaultValue: `${npcSummary.totalCount} known present`,
                    });
                    return (
                      <WorldMapIconTooltip
                        key={`room-${nodeId}-npcs`}
                        id={`room-${nodeId}-npcs`}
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
                  })() : null}

                  {!isHere && node.travel_tag && node.travel_tag !== 'Here' && (
                    <span className="text-[11px] font-mono text-gray-400 shrink-0">
                      ⏱ {node.travel_tag}
                    </span>
                  )}
                </div>

                {/* Right-side compact controls */}
                <div className="flex flex-wrap items-center gap-1.5 shrink-0">
                  {isContainer && !isUnitHidden && hasVisibleChildren && typeof onDrillUnit === 'function' && (
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        onDrillUnit(nodeId);
                      }}
                      className={`hk-btn hk-btn-ghost border border-sky-700/55 text-sky-200 hover:border-sky-400/70 ${
                        useTwoColumnDrawer ? 'h-7 min-h-[28px] text-[11px] px-2' : 'min-h-[32px] text-xs px-2.5'
                      }`}
                    >
                      <span>
                        {t('atlas.open_unit', {
                          count: descendantCount,
                          defaultValue: `Open (${descendantCount})`,
                        })}
                      </span>
                      <ChevronRight size={13} aria-hidden="true" />
                    </button>
                  )}

                  {isHere ? (
                    <span className="inline-flex items-center px-2 py-0.5 rounded-md bg-emerald-950/65 text-emerald-300 border border-emerald-700/50 text-[11px] font-semibold">
                      {t('atlas.here', 'Here')}
                    </span>
                  ) : (
                    <button
                      type="button"
                      disabled={processingTurn || !canTravel || place?.can_travel === false}
                      title={!canTravel ? (travelBlockedReason || t('atlas.travel_blocked', 'Fast travel is currently unavailable.')) : undefined}
                      onClick={() => onTravel?.(nodeValue)}
                      className={`hk-btn ${
                        useTwoColumnDrawer ? 'h-7 min-h-[28px] text-[11px] px-2' : 'min-h-[32px] text-xs px-2.5'
                      } ${
                        hasQuest ? 'hk-btn-primary' : 'hk-btn-ghost border border-fantasy-border/70'
                      }`}
                    >
                      <span>{t('atlas.travel', 'Travel')}</span>
                      <ArrowRight size={12} aria-hidden="true" />
                    </button>
                  )}
                </div>
              </div>

              {/* Collapsible inline quest objective drawer */}
              {isQuestOpen && questMarkers.length > 0 && (
                <div className="mt-2 pt-2 border-t border-fantasy-border/45 space-y-1.5 min-w-0">
                  {questMarkers.map((qm, qmIdx) => (
                    <p key={qmIdx} className="text-xs text-gray-100 leading-snug hk-atlas-prose break-words">
                      {formatMarkerObjective(qm)}
                    </p>
                  ))}
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      onToggleQuestDrawer?.(nodeId);
                    }}
                    className="text-[11px] font-semibold text-fantasy-accent hover:text-fantasy-accent-hover underline-offset-2 hover:underline cursor-pointer"
                  >
                    {t('atlas.hide_quest', 'Hide quest')}
                  </button>
                </div>
              )}
            </div>

            {hasVisibleChildren && isExpanded && (
              <WorldMapRoomTree
                nodes={children}
                place={place}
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
                onOpenTooltip={onOpenTooltip}
                onCloseTooltip={onCloseTooltip}
                processingTurn={processingTurn}
                canTravel={canTravel}
                travelBlockedReason={travelBlockedReason}
                onTravel={onTravel}
                onDrillUnit={onDrillUnit}
                onToggleRoomExpanded={onToggleRoomExpanded}
                onToggleQuestDrawer={onToggleQuestDrawer}
                depth={depth + 1}
              />
            )}
          </div>
        );

        return depth > 0 ? (
          <div
            key={nodeId}
            data-branch-guide={isAlcove ? 'alcove' : 'enclosed'}
            className={branchGuideCls}
          >
            {content}
          </div>
        ) : (
          <div key={nodeId} className="min-w-0">
            {content}
          </div>
        );
      })}
    </div>
  );
};

export default WorldMapRoomTree;

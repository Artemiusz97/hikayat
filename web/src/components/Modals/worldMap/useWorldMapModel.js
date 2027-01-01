import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { apiCall } from '../../../api/client';
import { useMediaQuery } from '../../../hooks/useMediaQuery';
import {
  cleanProseLocations,
  formatCleanLocation,
  formatFullLocationPath,
  parseCleanLocationParts,
} from '../../../utils/locationFormat';
import { isValidSessionId } from '../../../utils/session';
import { isTopEscapeLayer, registerEscapeLayer } from '../../Common/MotionPrimitives';

export const getFacilityBadgeLabels = (t) => [
  { icon: '📋', label: t('atlas.badge_notice_board', '📋 Notice Board'), color: 'bg-amber-950/45 text-amber-300 border-amber-700/45' },
  { icon: '💾', label: t('atlas.badge_job_terminal', '💾 Job Terminal'), color: 'bg-cyan-950/45 text-cyan-300 border-cyan-700/45' },
  { icon: '📡', label: t('atlas.badge_comm_terminal', '📡 Comm Terminal'), color: 'bg-cyan-950/45 text-cyan-300 border-cyan-700/45' },
  { icon: '📻', label: t('atlas.badge_dispatch_board', '📻 Dispatch Board'), color: 'bg-amber-950/45 text-amber-300 border-amber-700/45' },
  { icon: '🛍️', label: t('atlas.badge_merchant_shop', '🛍️ Merchant Shop'), color: 'bg-purple-950/45 text-purple-300 border-purple-700/45' },
  { icon: '🏛️', label: t('atlas.badge_faction_hq', '🏛️ Faction HQ'), color: 'bg-blue-950/45 text-blue-300 border-blue-700/45' },
  { icon: '🏠', label: t('atlas.badge_home', '🏠 Home'), color: 'bg-emerald-950/45 text-emerald-300 border-emerald-700/45' },
];

export const extractZoneFromTarget = (targetStr, zones = []) => {
  if (!targetStr || !zones.length) return null;
  const parts = String(targetStr).split(/\s*(?:➔|->|>)\s*/).map(s => s.trim()).filter(Boolean);
  const candidateZone = parts[0] || '';
  const candidatePlace = parts[1] || parts[0] || '';
  const exactZone = zones.find(z => z.zone_name.toLowerCase() === candidateZone.toLowerCase());
  if (exactZone) return exactZone.zone_name;
  const partialZone = zones.find(
    z => z.zone_name.toLowerCase().includes(candidateZone.toLowerCase()) ||
         candidateZone.toLowerCase().includes(z.zone_name.toLowerCase())
  );
  if (partialZone) return partialZone.zone_name;
  if (candidatePlace) {
    const placeLow = candidatePlace.toLowerCase();
    const byPlace = zones.find(z =>
      (z.primary_locations || []).some(
        p => (p.name || '').toLowerCase() === placeLow || (p.display_name || '').toLowerCase() === placeLow
      )
    );
    if (byPlace) return byPlace.zone_name;
  }
  return null;
};

export const inferQuestKind = (kindOrTag = '') => {
  const s = String(kindOrTag || '').toLowerCase();
  if (s === 'climax' || s.includes('⚡') || s.includes('climax')) return 'climax';
  if (s === 'bounty' || s.includes('🎯') || s.includes('bounty') || s.includes('🛡️') || s.includes('👹') || s.includes('💋') || s.includes('🕵')) return 'bounty';
  if (s === 'meetup' || s.includes('💌') || s.includes('meetup')) return 'meetup';
  if (s === 'story' || s.includes('⭐') || s.includes('story') || s.includes('bonus')) return 'story';
  return 'story';
};

export const getQuestBadgeMeta = (kindOrTag, t) => {
  const kind = inferQuestKind(kindOrTag);
  if (kind === 'climax') {
    return {
      kind,
      icon: '⚡',
      label: t('atlas.story_climax', 'Story Climax'),
      badgeCls: 'bg-fuchsia-950/75 text-fuchsia-200 border-fuchsia-500/60',
      surfaceCls: 'border-fuchsia-500/55 bg-fuchsia-950/15',
    };
  }
  if (kind === 'bounty') {
    return {
      kind,
      icon: '🎯',
      label: t('atlas.bounty_target', 'Bounty'),
      badgeCls: 'bg-rose-950/75 text-rose-200 border-rose-500/60',
      surfaceCls: 'border-rose-500/55 bg-rose-950/15',
    };
  }
  if (kind === 'meetup') {
    return {
      kind,
      icon: '💌',
      label: t('atlas.meetup_label', 'Meetup'),
      badgeCls: 'bg-sky-950/75 text-sky-200 border-sky-500/60',
      surfaceCls: 'border-sky-500/55 bg-sky-950/15',
    };
  }
  return {
    kind: 'story',
    icon: '⭐',
    label: t('atlas.story_quest', 'Story Quest'),
    badgeCls: 'bg-amber-950/75 text-amber-200 border-amber-500/60',
    surfaceCls: 'border-amber-500/55 bg-amber-950/15',
  };
};

export const formatMarkerObjective = (rawMarker) => {
  const cleaned = cleanProseLocations(rawMarker || '');
  const withoutEmoji = cleaned.replace(/^(?:[\p{Extended_Pictographic}\u2600-\u27BF\s]|\uFE0F|\u200D)+/u, '');
  if (/^\[Bonus Lead\]/i.test(withoutEmoji)) {
    return withoutEmoji.replace(/^\[Bonus Lead\]\s*/i, 'Bonus Lead — ');
  }
  return withoutEmoji.replace(/^\[(Story Climax|Story|Bounty|Meetup)\]\s*/i, '');
};

export const getNonDefaultAccessBadge = (accessBadge, isCurfewActive, scheduleLocked, t) => {
  if (!accessBadge) return null;
  const isForSale = accessBadge.startsWith('For Sale');
  const isOwnedHome = accessBadge === 'Owned Residence' || accessBadge === 'Starter Quarters';
  const isCurfew = Boolean(isCurfewActive || accessBadge.includes('Curfew'));
  const isClosedOrLocked = Boolean(scheduleLocked || accessBadge.includes('Closed') || accessBadge.includes('Locked'));

  if (!isForSale && !isOwnedHome && !isCurfew && !isClosedOrLocked && !['Unlocked', 'Restricted', 'Private'].includes(accessBadge)) {
    return null; // Omit noisy default "Open" status
  }

  let label = accessBadge;
  let cls = 'bg-white/[0.06] text-gray-200 border-fantasy-border/50';
  let iconOnly = false;
  let iconKey = '';
  if (isForSale) {
    label = `🏷️ ${t('realty.badge_for_sale', 'For Sale')}${accessBadge.includes('—') ? ' — ' + accessBadge.split('—')[1].trim() : ''}`;
    cls = 'bg-amber-950/65 text-amber-200 border-amber-500/60';
  } else if (isOwnedHome) {
    label = `🏠 ${accessBadge === 'Owned Residence' ? t('realty.badge_owned', 'Owned Residence') : t('realty.badge_starter', 'Starter Quarters')}`;
    cls = 'bg-emerald-950/65 text-emerald-200 border-emerald-500/60';
  } else if (accessBadge === 'Unlocked') {
    label = t('atlas.access_unlocked', '🔓 Unlocked');
    cls = 'bg-teal-950/55 text-teal-200 border-teal-700/60';
  } else if (isCurfew || isClosedOrLocked) {
    label = `🔒 ${accessBadge}`;
    cls = 'bg-rose-950/65 text-rose-200 border-rose-700/60';
  } else if (accessBadge === 'Restricted') {
    label = t('atlas.access_restricted', '⛔ Restricted');
    cls = 'bg-orange-950/65 text-orange-200 border-orange-700/60';
    iconOnly = true;
    iconKey = 'restricted';
  } else if (accessBadge === 'Private') {
    label = t('atlas.access_private', '🏠 Private');
    cls = 'bg-purple-950/65 text-purple-200 border-purple-700/60';
    iconOnly = true;
    iconKey = 'private';
  }
  return iconOnly ? { label, cls, iconOnly: true, iconKey } : { label, cls, iconOnly: false };
};

export const getSubItemsForPlace = (place) => {
  if (Array.isArray(place?.sub_location_details) && place.sub_location_details.length > 0) {
    return place.sub_location_details;
  }
  return Array.isArray(place?.sub_locations) ? place.sub_locations : [];
};

export const textMatchesQuery = (text, q) => Boolean(text && String(text).toLowerCase().includes(q));

export const isContainerSpaceRole = (node) =>
  node?.space_role === 'unit' || node?.space_role === 'wing';

const findCurrentRoomPath = (nodes, trail = []) => {
  if (!Array.isArray(nodes)) return null;
  for (const node of nodes) {
    if (!node || typeof node !== 'object') continue;
    const nextTrail = [...trail, node];
    if (node.is_current_room) return nextTrail;
    if (!node.unit_interior_hidden && Array.isArray(node.children) && node.children.length > 0) {
      const hit = findCurrentRoomPath(node.children, nextTrail);
      if (hit) return hit;
    }
  }
  return null;
};

const roomNodeHasQuest = (node) =>
  Boolean(
    (Array.isArray(node?.quest_markers) && node.quest_markers.length > 0) ||
    (Array.isArray(node?.quest_tags) && node.quest_tags.length > 0) ||
    node?.quest_tag
  );

const roomNodeHasShop = (node) =>
  Boolean(
    node?.has_merchant_shop ||
    (Array.isArray(node?.feature_icons) && node.feature_icons.includes('shop'))
  );

const roomNodeHasNpcs = (node) => {
  if (Array.isArray(node?.known_npcs_here) && node.known_npcs_here.length > 0) {
    return true;
  }
  const hasChildren = Array.isArray(node?.children) && node.children.length > 0;
  return Boolean(
    !hasChildren &&
    !node?.unit_interior_hidden &&
    Number(node?.known_npcs_total || 0) > 0
  );
};

const roomNodeIsDiscreetOrPrivate = (node) => {
  const icons = Array.isArray(node?.feature_icons) ? node.feature_icons : [];
  return Boolean(
    node?.is_discreet ||
    node?.is_private ||
    node?.space_role === 'alcove' ||
    node?.privacy_tier === 'discreet' ||
    node?.privacy_tier === 'private' ||
    node?.access_badge === 'Private' ||
    icons.includes('discreet') ||
    icons.includes('alcove') ||
    icons.includes('private')
  );
};

export const roomNodeMatchesQuickFilter = (node, quickFilter = 'all') => {
  if (!quickFilter || quickFilter === 'all') return true;
  if (!node || typeof node !== 'object') return false;
  if (quickFilter === 'quests') return roomNodeHasQuest(node);
  if (quickFilter === 'shops') return roomNodeHasShop(node);
  if (quickFilter === 'npcs') return roomNodeHasNpcs(node);
  if (quickFilter === 'discreet') return roomNodeIsDiscreetOrPrivate(node);
  return true;
};

export const roomNodeMatchesSearch = (node, q) => {
  if (!q) return true;
  if (typeof node !== 'object' || node === null) return textMatchesQuery(node, q);
  return Boolean(
    textMatchesQuery(node.name || node.label, q) ||
    textMatchesQuery(node.scene_residue, q) ||
    (Array.isArray(node.quest_markers) && node.quest_markers.some(m => textMatchesQuery(m, q))) ||
    (Array.isArray(node.known_npcs_here) && node.known_npcs_here.some(kn => textMatchesQuery(kn?.name, q)))
  );
};

export const filterRoomTree = (nodes, quickFilter = 'all', q = '') => {
  if (!Array.isArray(nodes) || nodes.length === 0) return [];
  const hasFilter = Boolean(quickFilter && quickFilter !== 'all');
  const hasQuery = Boolean(q);
  if (!hasFilter && !hasQuery) return nodes;

  const out = [];
  for (const node of nodes) {
    if (!node || typeof node !== 'object') continue;
    const rawChildren = Array.isArray(node.children) ? node.children : [];
    const filteredChildren = rawChildren.length > 0
      ? filterRoomTree(rawChildren, quickFilter, q)
      : [];
    const selfMatches =
      (!hasFilter || roomNodeMatchesQuickFilter(node, quickFilter)) &&
      (!hasQuery || roomNodeMatchesSearch(node, q));
    if (selfMatches || filteredChildren.length > 0) {
      out.push(
        filteredChildren.length === rawChildren.length &&
          filteredChildren.every((c, idx) => c === rawChildren[idx])
          ? node
          : { ...node, children: filteredChildren }
      );
    }
  }
  return out;
};

export const findRoomNodeById = (nodes, targetId) => {
  if (!targetId || !Array.isArray(nodes)) return null;
  for (const node of nodes) {
    if (!node || typeof node !== 'object') continue;
    if (node.node_id === targetId) return node;
    if (Array.isArray(node.children) && node.children.length > 0) {
      const hit = findRoomNodeById(node.children, targetId);
      if (hit) return hit;
    }
  }
  return null;
};

export const findRoomPathInTree = (nodes, { nodeId = '', subName = '' } = {}, trail = []) => {
  if (!Array.isArray(nodes)) return null;
  const targetNameLow = subName ? String(subName).trim().toLowerCase() : '';
  for (const node of nodes) {
    if (!node || typeof node !== 'object') continue;
    const nextTrail = [...trail, node];
    if (nodeId && node.node_id === nodeId) return nextTrail;
    if (!nodeId && targetNameLow && String(node.name || node.label || '').trim().toLowerCase() === targetNameLow) {
      return nextTrail;
    }
    if (Array.isArray(node.children) && node.children.length > 0) {
      const hit = findRoomPathInTree(node.children, { nodeId, subName }, nextTrail);
      if (hit) return hit;
    }
  }
  return null;
};

const roomTreeMatchesQuickFilter = (nodes, quickFilter) => {
  if (!Array.isArray(nodes)) return false;
  return nodes.some(
    (node) =>
      roomNodeMatchesQuickFilter(node, quickFilter) ||
      roomTreeMatchesQuickFilter(node?.children, quickFilter)
  );
};

export const placeMatchesQuickFilter = (place, quickFilter = 'all') => {
  if (!quickFilter || quickFilter === 'all') return true;
  if (!place || typeof place !== 'object') return false;
  const icons = Array.isArray(place.feature_icons) ? place.feature_icons : [];
  const rawBadges = String(place.badges || '');
  if (quickFilter === 'quests') {
    const direct = Array.isArray(place.direct_quest_markers) ? place.direct_quest_markers : (place.quest_markers || []);
    if (direct.length > 0 || Number(place.sub_quest_count || 0) > 0) return true;
  } else if (quickFilter === 'shops') {
    if (place.has_merchant_shop || icons.includes('shop') || rawBadges.includes('🛍️')) return true;
  } else if (quickFilter === 'npcs') {
    if ((Array.isArray(place.known_npcs_here) && place.known_npcs_here.length > 0) || Number(place.known_npcs_total || 0) > 0) {
      return true;
    }
  } else if (quickFilter === 'discreet') {
    if (
      place.is_discreet ||
      place.is_private ||
      place.access_badge === 'Private' ||
      icons.includes('discreet') ||
      icons.includes('alcove') ||
      icons.includes('private')
    ) {
      return true;
    }
  }
  if (Array.isArray(place.room_tree) && roomTreeMatchesQuickFilter(place.room_tree, quickFilter)) {
    return true;
  }
  return getSubItemsForPlace(place).some(sub => roomNodeMatchesQuickFilter(sub, quickFilter));
};

const roomTreeMatchesSearch = (nodes, q) => {
  if (!Array.isArray(nodes)) return false;
  return nodes.some(
    (node) => roomNodeMatchesSearch(node, q) || roomTreeMatchesSearch(node?.children, q)
  );
};

export const placeMatchesSearch = (place, q) => {
  if (!q) return true;
  if (textMatchesQuery(place?.name, q) || textMatchesQuery(place?.display_name, q) || textMatchesQuery(place?.archetype, q) || textMatchesQuery(place?.scene_residue, q)) {
    return true;
  }
  if ((place?.quest_markers || []).some(m => textMatchesQuery(m, q))) return true;
  if ((place?.known_npcs_here || []).some(kn => textMatchesQuery(kn?.name, q))) return true;
  if (Array.isArray(place?.room_tree) && roomTreeMatchesSearch(place.room_tree, q)) return true;
  return getSubItemsForPlace(place).some(sub => roomNodeMatchesSearch(sub, q));
};

const collectAncestorIdsWithMatchingChildren = (nodes, quickFilter, q, out = {}) => {
  if (!Array.isArray(nodes)) return out;
  for (const node of nodes) {
    if (!node || typeof node !== 'object') continue;
    if (Array.isArray(node.children) && node.children.length > 0) {
      const matched = filterRoomTree(node.children, quickFilter, q);
      if (matched.length > 0 && node.node_id) {
        out[node.node_id] = true;
      }
      collectAncestorIdsWithMatchingChildren(node.children, quickFilter, q, out);
    }
  }
  return out;
};

const findNearestVisibleAncestorUnit = (pathNodes) => {
  if (!Array.isArray(pathNodes) || pathNodes.length <= 1) return null;
  for (let i = pathNodes.length - 2; i >= 0; i -= 1) {
    const candidate = pathNodes[i];
    if (isContainerSpaceRole(candidate) && !candidate.unit_interior_hidden && candidate.node_id) {
      return candidate;
    }
  }
  return null;
};

const findFacilityByPlace = (zoneObj, { facilityNodeId = '', placeName = '' } = {}) => {
  const places = zoneObj?.primary_locations || [];
  if (facilityNodeId) {
    const byId = places.find(p => p.node_id === facilityNodeId);
    if (byId) return byId;
  }
  if (placeName) {
    const low = String(placeName).trim().toLowerCase();
    const byName = places.find(
      p => (p.name || '').trim().toLowerCase() === low || (p.display_name || '').trim().toLowerCase() === low
    );
    if (byName) return byName;
  }
  return null;
};

export const zoneMatchesSearch = (zone, q) => {
  if (!q) return true;
  if (textMatchesQuery(zone?.zone_name, q) || textMatchesQuery(zone?.display_name, q) || textMatchesQuery(zone?.theme, q)) return true;
  return (zone?.primary_locations || []).some(p => placeMatchesSearch(p, q));
};

export function useWorldMapModel({
  isOpen,
  onClose,
  session,
  user,
  onTravel,
  initialTargetLocation,
  processingTurn = false,
  mode = 'modal',
}) {
  const { t } = useTranslation();
  const dialogRef = useRef(null);
  const titleId = useId();
  const placeRefs = useRef({});
  const roomRefs = useRef({});
  const isMobile = useMediaQuery('(max-width: 767px)');
  const isDesktopWide = useMediaQuery('(min-width: 1280px)');
  const isDrawer = mode === 'drawer';
  const useTwoColumnDrawer = isDrawer && isDesktopWide;
  const isCompact = isMobile || (isDrawer && !useTwoColumnDrawer);

  const [mapData, setMapData] = useState(null);
  const [selectedZone, setSelectedZone] = useState(null);
  const [drillStack, setDrillStack] = useState([]);
  const [quickFilter, setQuickFilter] = useState('all');
  const [legendOpen, setLegendOpen] = useState(false);
  const [activeTooltip, setActiveTooltip] = useState(null);
  const [expandedRoomIds, setExpandedRoomIds] = useState({});
  const [openQuestRoomIds, setOpenQuestRoomIds] = useState({});
  const [leftTab, setLeftTab] = useState('regions');
  const [searchQuery, setSearchQuery] = useState('');
  const [expandedPlaces, setExpandedPlaces] = useState({});
  const [highlightedTarget, setHighlightedTarget] = useState(null);
  const [mobileView, setMobileView] = useState('list');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  const abortRef = useRef(null);
  const seqRef = useRef(0);
  const wasOpenRef = useRef(false);
  const lastSessionIdRef = useRef(session?.id ?? null);
  const lastInitialTargetRef = useRef(initialTargetLocation ?? null);
  const lastCurrentZoneRef = useRef(null);
  const searchQueryRef = useRef(searchQuery);
  const tRef = useRef(t);
  tRef.current = t;

  useEffect(() => {
    searchQueryRef.current = searchQuery;
  }, [searchQuery]);

  const fetchLocations = useCallback(async () => {
    if (!isValidSessionId(session?.id)) return;
    if (abortRef.current) {
      try {
        abortRef.current.abort();
      } catch {}
    }
    const seq = ++seqRef.current;
    const controller = new AbortController();
    abortRef.current = controller;

    const cleanInitialTarget = initialTargetLocation ?? null;
    const sessionChanged = lastSessionIdRef.current !== session?.id;
    const isFreshOpenOrSwitch =
      (!wasOpenRef.current && isOpen) ||
      sessionChanged ||
      Boolean(cleanInitialTarget && cleanInitialTarget !== lastInitialTargetRef.current);
    if (sessionChanged) {
      setMapData(null);
    }

    setLoading(true);
    setError(null);
    try {
      const uidParam = user?.user_id ? `?user_id=${user.user_id}` : '';
      const data = await apiCall(`/api/locations/${session.id}${uidParam}`, {
        signal: controller.signal,
      });
      if (seq !== seqRef.current) return;
      wasOpenRef.current = isOpen;
      lastSessionIdRef.current = session?.id;
      lastInitialTargetRef.current = cleanInitialTarget;
      setMapData(data);
      const zones = data?.zones || [];
      const matchedInitial = extractZoneFromTarget(initialTargetLocation, zones);
      const currentZone = zones.find(z => z.is_current) || zones[0] || null;
      const currentZoneName = currentZone ? currentZone.zone_name : null;

      if (isFreshOpenOrSwitch) {
        const cdp = data?.current_drill_path || null;
        const drillZoneMatch =
          !matchedInitial && cdp?.zone_name
            ? zones.find(z => z.zone_name === cdp.zone_name)?.zone_name || null
            : null;
        const nextZone = matchedInitial || drillZoneMatch || currentZoneName;
        const nextZoneObj = zones.find(z => z.zone_name === nextZone) || null;
        setSelectedZone(nextZone);
        setExpandedPlaces({});
        setExpandedRoomIds({});
        setOpenQuestRoomIds({});
        setQuickFilter('all');
        setLegendOpen(false);
        setActiveTooltip(null);
        setSearchQuery('');
        setLeftTab('regions');

        let nextStack = [];
        const nextExpandedRooms = {};
        const nextOpenQuests = {};

        if (initialTargetLocation) {
          const parsed = parseCleanLocationParts(initialTargetLocation);
          setHighlightedTarget({
            zoneName: nextZone,
            placeName: parsed.facility || '',
            subName: parsed.subRoom || '',
          });
          const targetFac = findFacilityByPlace(nextZoneObj, { placeName: parsed.facility });
          if (targetFac?.node_id) {
            nextStack = [targetFac.node_id];
            if (parsed.subRoom && Array.isArray(targetFac.room_tree)) {
              const path = findRoomPathInTree(targetFac.room_tree, { subName: parsed.subRoom });
              if (path && path.length > 0) {
                for (let i = 0; i < path.length - 1; i += 1) {
                  if (path[i]?.node_id) nextExpandedRooms[path[i].node_id] = true;
                }
                const ancUnit = findNearestVisibleAncestorUnit(path);
                if (ancUnit) nextStack = [targetFac.node_id, ancUnit.node_id];
                const leaf = path[path.length - 1];
                if (leaf?.node_id && roomNodeHasQuest(leaf)) {
                  nextOpenQuests[leaf.node_id] = true;
                }
              }
            }
          }
        } else {
          setHighlightedTarget(null);
          if (cdp?.facility_node_id) {
            const curFac = findFacilityByPlace(nextZoneObj, { facilityNodeId: cdp.facility_node_id });
            if (curFac?.node_id) {
              nextStack = [curFac.node_id];
              if (cdp.unit_node_id && Array.isArray(curFac.room_tree)) {
                const unitPath = findRoomPathInTree(curFac.room_tree, { nodeId: cdp.unit_node_id });
                const unitNode = unitPath ? unitPath[unitPath.length - 1] : null;
                if (unitNode && !unitNode.unit_interior_hidden && unitNode.node_id) {
                  nextStack = [curFac.node_id, unitNode.node_id];
                  for (const node of unitPath) {
                    if (node?.node_id) nextExpandedRooms[node.node_id] = true;
                  }
                }
              }
              if (cdp.room_node_id && Array.isArray(curFac.room_tree)) {
                const roomPath = findRoomPathInTree(curFac.room_tree, { nodeId: cdp.room_node_id });
                if (roomPath) {
                  for (let i = 0; i < roomPath.length - 1; i += 1) {
                    if (roomPath[i]?.node_id) nextExpandedRooms[roomPath[i].node_id] = true;
                  }
                }
              }
            }
          }
        }

        setDrillStack(nextStack);
        setExpandedRoomIds(nextExpandedRooms);
        setOpenQuestRoomIds(nextOpenQuests);

        if (nextZone) {
          setMobileView('detail');
        } else {
          setMobileView('list');
        }
      } else if (
        currentZoneName &&
        currentZoneName !== lastCurrentZoneRef.current &&
        !searchQueryRef.current.trim()
      ) {
        setSelectedZone(currentZoneName);
        setDrillStack([]);
        setActiveTooltip(null);
      }
      lastCurrentZoneRef.current = currentZoneName;
    } catch (err) {
      if (err?.isUserAbort || err?.name === 'AbortError' || seq !== seqRef.current) return;
      setError(err.message || tRef.current('atlas.load_failed', 'Failed to load world map.'));
    } finally {
      if (seq === seqRef.current) {
        setLoading(false);
        if (abortRef.current === controller) {
          abortRef.current = null;
        }
      }
    }
  }, [isOpen, session?.id, user?.user_id, initialTargetLocation]);

  // Native <dialog> open/close synchronization (modal mode) or direct fetch (drawer mode)
  useEffect(() => {
    if (!isOpen) {
      wasOpenRef.current = false;
      if (abortRef.current) {
        try {
          abortRef.current.abort();
        } catch {}
        abortRef.current = null;
      }
    }
    if (isDrawer) {
      if (isOpen) {
        fetchLocations();
      }
      return () => {
        if (abortRef.current) {
          try {
            abortRef.current.abort();
          } catch {}
        }
      };
    }
    const dialog = dialogRef.current;
    if (!dialog) return undefined;
    if (isOpen) {
      if (!dialog.open) {
        dialog.showModal();
      }
      fetchLocations();
    } else if (dialog.open) {
      dialog.close();
    }
    return () => {
      if (abortRef.current) {
        try {
          abortRef.current.abort();
        } catch {}
      }
    };
  }, [isDrawer, isOpen, fetchLocations, session?.current_location, session?.turn_count]);

  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    if (isDrawer || !isOpen) return undefined;
    const token = Symbol('world-map-esc');
    const unregister = registerEscapeLayer(token);
    const onKeyDown = (e) => {
      if (e.key === 'Escape' && !e.defaultPrevented && isTopEscapeLayer(token)) {
        e.preventDefault();
        e.stopPropagation();
        const dialog = dialogRef.current;
        if (dialog?.open) {
          dialog.close();
        } else if (onCloseRef.current) {
          onCloseRef.current();
        }
      }
    };
    window.addEventListener('keydown', onKeyDown, true);
    return () => {
      unregister();
      window.removeEventListener('keydown', onKeyDown, true);
    };
  }, [isDrawer, isOpen]);

  // Progressive enhancement fallback for browsers without native <dialog closedby="any">
  useEffect(() => {
    if (isDrawer) return undefined;
    const dialog = dialogRef.current;
    if (!dialog || typeof HTMLDialogElement === 'undefined') return undefined;
    if ('closedBy' in HTMLDialogElement.prototype) return undefined;

    const isOutside = (e) => {
      const r = dialog.getBoundingClientRect();
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    };
    let pressedOutside = false;
    const onPointerDown = (e) => {
      pressedOutside = isOutside(e);
    };
    const onPointerUp = (e) => {
      if (pressedOutside && isOutside(e)) {
        dialog.close();
      }
      pressedOutside = false;
    };
    dialog.addEventListener('pointerdown', onPointerDown);
    dialog.addEventListener('pointerup', onPointerUp);
    return () => {
      dialog.removeEventListener('pointerdown', onPointerDown);
      dialog.removeEventListener('pointerup', onPointerUp);
    };
  }, [isDrawer]);

  const handleDialogClose = () => {
    if (dialogRef.current) {
      dialogRef.current.returnValue = '';
    }
    if (onClose) onClose();
  };

  const zones = useMemo(() => mapData?.zones || [], [mapData?.zones]);
  const realmGateways = useMemo(() => mapData?.realm_gateways || [], [mapData?.realm_gateways]);
  const offRealmQuestDests = useMemo(
    () => mapData?.off_realm_quest_destinations || [],
    [mapData?.off_realm_quest_destinations]
  );
  const canTravel = mapData?.can_travel !== false;
  const travelBlockedReason = mapData?.travel_blocked_reason || '';
  const activeZoneObj = zones.find(z => z.zone_name === selectedZone) || zones[0] || null;

  const activeQuestDestinations = useMemo(() => {
    if (Array.isArray(mapData?.active_quest_destinations)) {
      return mapData.active_quest_destinations;
    }
    return zones.flatMap(z =>
      (z.primary_locations || []).flatMap(p => {
        const subEntries = getSubItemsForPlace(p).flatMap(sub =>
          (typeof sub === 'object' && sub !== null ? (sub.quest_markers || []) : []).map(qm => ({
            zone_name: z.zone_name,
            place_name: p.name,
            place_display_name: p.display_name || p.name,
            sub_name: sub.name,
            value: sub.value || `${z.zone_name} ➔ ${p.name} ➔ ${sub.name}`,
            marker: qm,
            quest_tag: sub.quest_tag || p.quest_tag || '⭐ Story Quest',
            quest_kind: sub.quest_kind || '',
            is_current_place: Boolean(sub.is_current_room),
            is_current_room: Boolean(sub.is_current_room),
            can_travel: p.can_travel !== false,
            travel_tag: sub.travel_tag || p.travel_tag || '',
          }))
        );
        const directMarkers = Array.isArray(p.direct_quest_markers) ? p.direct_quest_markers : (p.quest_markers || []);
        const directEntries = directMarkers.map(qm => ({
          zone_name: z.zone_name,
          place_name: p.name,
          place_display_name: p.display_name || p.name,
          sub_name: '',
          value: p.value || `${z.zone_name} ➔ ${p.name}`,
          marker: qm,
          quest_tag: p.direct_quest_tag || p.quest_tag || '⭐ Story Quest',
          quest_kind: '',
          is_current_place: Boolean(p.is_current_place),
          is_current_room: false,
          can_travel: p.can_travel !== false,
          travel_tag: p.travel_tag || '',
        }));
        return [...subEntries, ...directEntries];
      })
    );
  }, [mapData, zones]);

  const trimmedQuery = searchQuery.trim().toLowerCase();

  const filteredZones = useMemo(
    () => (trimmedQuery ? zones.filter(z => zoneMatchesSearch(z, trimmedQuery)) : zones),
    [zones, trimmedQuery]
  );

  const filteredQuests = useMemo(() => {
    if (!trimmedQuery) return activeQuestDestinations;
    return activeQuestDestinations.filter(qd =>
      textMatchesQuery(qd.zone_name, trimmedQuery) ||
      textMatchesQuery(qd.place_name, trimmedQuery) ||
      textMatchesQuery(qd.place_display_name, trimmedQuery) ||
      textMatchesQuery(qd.sub_name, trimmedQuery) ||
      textMatchesQuery(qd.quest_tag, trimmedQuery) ||
      textMatchesQuery(qd.marker, trimmedQuery)
    );
  }, [activeQuestDestinations, trimmedQuery]);

  const primaryPlaces = useMemo(
    () => activeZoneObj?.primary_locations || [],
    [activeZoneObj?.primary_locations]
  );

  const activeFacility = useMemo(() => {
    if (!drillStack.length) return null;
    const facId = drillStack[0];
    return primaryPlaces.find(p => p.node_id === facId) || null;
  }, [drillStack, primaryPlaces]);

  const activeUnit = useMemo(() => {
    if (drillStack.length < 2 || !activeFacility) return null;
    const unitNode = findRoomNodeById(activeFacility.room_tree, drillStack[1]);
    if (!unitNode || unitNode.unit_interior_hidden) return null;
    return unitNode;
  }, [drillStack, activeFacility]);

  const activeRootRoomNodes = useMemo(() => {
    if (activeUnit) return Array.isArray(activeUnit.children) ? activeUnit.children : [];
    if (activeFacility) return Array.isArray(activeFacility.room_tree) ? activeFacility.room_tree : [];
    return [];
  }, [activeFacility, activeUnit]);

  const filteredRoomTree = useMemo(
    () => filterRoomTree(activeRootRoomNodes, quickFilter, trimmedQuery),
    [activeRootRoomNodes, quickFilter, trimmedQuery]
  );

  const filteredPlaces = useMemo(() => {
    const byFilter = quickFilter && quickFilter !== 'all'
      ? primaryPlaces.filter(p => placeMatchesQuickFilter(p, quickFilter))
      : primaryPlaces;
    if (!trimmedQuery) return byFilter;
    const matched = byFilter.filter(p => placeMatchesSearch(p, trimmedQuery));
    if (matched.length > 0) return matched;
    if (textMatchesQuery(activeZoneObj?.zone_name, trimmedQuery) || textMatchesQuery(activeZoneObj?.theme, trimmedQuery)) {
      return byFilter;
    }
    return [];
  }, [primaryPlaces, activeZoneObj, quickFilter, trimmedQuery]);

  const otherMatchingFacilitiesCount = useMemo(() => {
    if (drillStack.length === 0 || !activeFacility) return 0;
    const hasFilter = Boolean(quickFilter && quickFilter !== 'all');
    if (!hasFilter && !trimmedQuery) return 0;
    return primaryPlaces.filter((p) => {
      const isSame = activeFacility.node_id && p.node_id
        ? p.node_id === activeFacility.node_id
        : p.name === activeFacility.name;
      if (isSame) return false;
      return (
        (!hasFilter || placeMatchesQuickFilter(p, quickFilter)) &&
        (!trimmedQuery || placeMatchesSearch(p, trimmedQuery))
      );
    }).length;
  }, [drillStack.length, activeFacility, primaryPlaces, quickFilter, trimmedQuery]);

  // Auto-expand ancestor rooms that hold matching descendants when filter or search changes
  useEffect(() => {
    const hasFilter = Boolean(quickFilter && quickFilter !== 'all');
    if (!hasFilter && !trimmedQuery) return;
    const toExpand = collectAncestorIdsWithMatchingChildren(
      activeRootRoomNodes,
      quickFilter,
      trimmedQuery
    );
    const ids = Object.keys(toExpand);
    if (ids.length === 0) return;
    setExpandedRoomIds((prev) => {
      let changed = false;
      const next = { ...prev };
      for (const id of ids) {
        if (!next[id]) {
          next[id] = true;
          changed = true;
        }
      }
      return changed ? next : prev;
    });
  }, [activeRootRoomNodes, quickFilter, trimmedQuery]);

  useEffect(() => {
    if (!isOpen || !highlightedTarget || !activeZoneObj) return;
    if (highlightedTarget.zoneName && highlightedTarget.zoneName !== activeZoneObj.zone_name) return;

    const rafId = requestAnimationFrame(() => {
      const targetSubKey = highlightedTarget.subName
        ? `${activeZoneObj.zone_name}::${highlightedTarget.placeName}::${highlightedTarget.subName}`.toLowerCase()
        : '';
      const targetPlaceKey = highlightedTarget.placeName
        ? `${activeZoneObj.zone_name}::${highlightedTarget.placeName}`.toLowerCase()
        : '';
      const el = (targetSubKey && roomRefs.current[targetSubKey]) || (targetPlaceKey && placeRefs.current[targetPlaceKey]);
      if (el && typeof el.scrollIntoView === 'function') {
        el.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
      }
    });
    return () => cancelAnimationFrame(rafId);
  }, [isOpen, highlightedTarget, activeZoneObj, mobileView]);

  const handleTravel = (destValue) => {
    if (!destValue || !onTravel || processingTurn || !canTravel) return;
    setActiveTooltip(null);
    onClose();
    Promise.resolve(onTravel(destValue)).catch((err) => {
      console.error('Fast travel failed:', err);
    });
  };

  const handleSelectZone = (zoneName) => {
    setSelectedZone(zoneName);
    setDrillStack([]);
    setHighlightedTarget(null);
    setActiveTooltip(null);
    if (isCompact) {
      setMobileView('detail');
    }
  };

  const drillIntoFacility = useCallback((facilityNodeId) => {
    if (!facilityNodeId) return;
    const target = primaryPlaces.find(p => p.node_id === facilityNodeId);
    if (!target) return;
    setDrillStack([target.node_id]);
    setActiveTooltip(null);
    if (isCompact) {
      setMobileView('detail');
    }
  }, [primaryPlaces, isCompact]);

  const drillIntoUnit = useCallback((unitNodeId) => {
    if (!unitNodeId || !activeFacility) return;
    const path = findRoomPathInTree(activeFacility.room_tree, { nodeId: unitNodeId });
    const unitNode = path ? path[path.length - 1] : null;
    if (!unitNode || unitNode.unit_interior_hidden || !isContainerSpaceRole(unitNode)) return;
    setDrillStack([activeFacility.node_id, unitNode.node_id]);
    setExpandedRoomIds((prev) => {
      const next = { ...prev };
      for (const n of path) {
        if (n?.node_id) next[n.node_id] = true;
      }
      return next;
    });
    setActiveTooltip(null);
  }, [activeFacility]);

  const popDrillTo = useCallback((depth = 0) => {
    const safeDepth = Math.max(0, Math.floor(Number(depth) || 0));
    setDrillStack(prev => (safeDepth === 0 ? [] : prev.slice(0, safeDepth)));
    setActiveTooltip(null);
  }, []);

  const toggleLegend = useCallback(() => {
    setLegendOpen(prev => !prev);
  }, []);

  const openTooltip = useCallback((payload) => {
    setActiveTooltip(payload || null);
  }, []);

  const closeTooltip = useCallback(() => {
    setActiveTooltip(null);
  }, []);

  const toggleQuestDrawer = useCallback((roomNodeId) => {
    if (!roomNodeId) return;
    setOpenQuestRoomIds(prev => ({ ...prev, [roomNodeId]: !prev[roomNodeId] }));
  }, []);

  const toggleRoomExpanded = useCallback((roomNodeId, currentExpanded) => {
    if (!roomNodeId) return;
    setExpandedRoomIds(prev => ({
      ...prev,
      [roomNodeId]: currentExpanded !== undefined ? !currentExpanded : !prev[roomNodeId],
    }));
  }, []);

  const handleJumpToCurrentLocation = useCallback(() => {
    const cdp = mapData?.current_drill_path || null;
    const currentZone =
      (cdp?.zone_name && zones.find(z => z.zone_name === cdp.zone_name)) ||
      zones.find(z => z.is_current) ||
      zones[0] ||
      null;
    if (!currentZone) return;

    setSelectedZone(currentZone.zone_name);
    setLeftTab('regions');
    setSearchQuery('');
    setQuickFilter('all');
    setActiveTooltip(null);

    const curFac =
      (cdp?.facility_node_id && findFacilityByPlace(currentZone, { facilityNodeId: cdp.facility_node_id })) ||
      (currentZone.primary_locations || []).find(p => p.is_current_place) ||
      null;

    if (curFac?.node_id) {
      const expandIds = {};
      let leafName = '';
      if (Array.isArray(curFac.room_tree)) {
        const roomPath =
          (cdp?.room_node_id && findRoomPathInTree(curFac.room_tree, { nodeId: cdp.room_node_id })) ||
          findCurrentRoomPath(curFac.room_tree);
        if (roomPath && roomPath.length > 0) {
          for (let i = 0; i < roomPath.length - 1; i += 1) {
            if (roomPath[i]?.node_id) expandIds[roomPath[i].node_id] = true;
          }
          leafName = roomPath[roomPath.length - 1]?.name || '';
        }
      }
      setDrillStack([curFac.node_id]);
      if (Object.keys(expandIds).length > 0) {
        setExpandedRoomIds(prev => ({ ...prev, ...expandIds }));
      }
      setHighlightedTarget({
        zoneName: currentZone.zone_name,
        placeName: curFac.name || '',
        subName: leafName,
      });
    } else {
      setDrillStack([]);
      setHighlightedTarget(null);
    }

    if (isCompact) {
      setMobileView('detail');
    }
  }, [mapData?.current_drill_path, zones, isCompact]);

  const handleLocateQuest = (qd) => {
    if (!qd) return;
    setSelectedZone(qd.zone_name);
    setActiveTooltip(null);

    const targetZone = zones.find(z => z.zone_name === qd.zone_name) || null;
    let targetFac = findFacilityByPlace(targetZone, {
      facilityNodeId: qd.facility_node_id || '',
      placeName: qd.place_name || '',
    });
    if (!targetFac && qd.node_id && targetZone) {
      targetFac = (targetZone.primary_locations || []).find(
        p => Boolean(findRoomNodeById(p.room_tree, qd.node_id))
      ) || null;
    }

    if (qd.place_name) {
      const pKey = `${qd.zone_name}::${qd.place_name}`;
      setExpandedPlaces(prev => ({ ...prev, [pKey]: true }));
    }

    let nextStack = [];
    const expandIds = {};
    let drawerNodeId = '';

    if (targetFac?.node_id) {
      nextStack = [targetFac.node_id];
      drawerNodeId = qd.node_id || targetFac.node_id;
      if ((qd.node_id || qd.sub_name) && Array.isArray(targetFac.room_tree)) {
        let path = qd.node_id
          ? findRoomPathInTree(targetFac.room_tree, { nodeId: qd.node_id })
          : null;
        if (!path && qd.sub_name) {
          path = findRoomPathInTree(targetFac.room_tree, { subName: qd.sub_name });
        }
        if (path && path.length > 0) {
          for (let i = 0; i < path.length - 1; i += 1) {
            if (path[i]?.node_id) expandIds[path[i].node_id] = true;
          }
          const ancUnit = findNearestVisibleAncestorUnit(path);
          if (ancUnit) nextStack = [targetFac.node_id, ancUnit.node_id];
          const leaf = path[path.length - 1];
          if (leaf?.node_id) drawerNodeId = leaf.node_id;
        }
      }
    } else if (qd.node_id) {
      drawerNodeId = qd.node_id;
    }

    setDrillStack(nextStack);
    if (Object.keys(expandIds).length > 0) {
      setExpandedRoomIds(prev => ({ ...prev, ...expandIds }));
    }
    if (drawerNodeId) {
      setOpenQuestRoomIds(prev => ({ ...prev, [drawerNodeId]: true }));
    }

    setHighlightedTarget({
      zoneName: qd.zone_name,
      placeName: qd.place_name || '',
      subName: qd.sub_name || '',
    });
    if (isCompact) {
      setMobileView('detail');
    }
  };

  const togglePlaceExpanded = (placeKey, currentExpanded) => {
    setExpandedPlaces(prev => ({ ...prev, [placeKey]: !currentExpanded }));
  };

  const rawCurrLoc = session?.current_location || mapData?.current_location || '';
  const displayCurrLoc = useMemo(() => {
    if (!rawCurrLoc) return '';
    const displayMap = new Map();
    for (const z of zones) {
      if (z?.zone_name && z?.display_name) {
        displayMap.set(String(z.zone_name).trim().toLowerCase(), String(z.display_name));
      }
      for (const p of z?.primary_locations || []) {
        if (p?.name && p?.display_name) {
          displayMap.set(String(p.name).trim().toLowerCase(), String(p.display_name));
        }
      }
    }
    if (displayMap.size === 0) return rawCurrLoc;
    return String(rawCurrLoc)
      .split(/\s*(?:➔|->)\s*/)
      .map((seg) => {
        const mapped = displayMap.get(seg.trim().toLowerCase());
        return mapped || seg;
      })
      .join(' ➔ ');
  }, [rawCurrLoc, zones]);
  const cleanCurrLoc = displayCurrLoc
    ? formatCleanLocation(displayCurrLoc, { includeZone: true, style: 'badge' })
    : t('atlas.unknown_area', 'Unknown Area');
  const fullCurrLocTooltip = displayCurrLoc ? formatFullLocationPath(displayCurrLoc) : '';

  const showLeftRail = !isCompact || mobileView === 'list';
  const showRightPane = !isCompact || mobileView === 'detail';
  const facilityBadgeLabels = useMemo(() => getFacilityBadgeLabels(t), [t]);

  return {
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
    drillStack,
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
    handleJumpToCurrentLocation,
    handleLocateQuest,
    togglePlaceExpanded,
    cleanCurrLoc,
    fullCurrLocTooltip,
    showLeftRail,
    showRightPane,
    facilityBadgeLabels,
  };
}

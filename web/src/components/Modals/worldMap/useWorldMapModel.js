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
  let cls = 'bg-black/45 text-gray-300 border-fantasy-border/60';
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
  } else if (accessBadge === 'Private') {
    label = t('atlas.access_private', '🏠 Private');
    cls = 'bg-purple-950/65 text-purple-200 border-purple-700/60';
  }
  return { label, cls };
};

export const getSubItemsForPlace = (place) => {
  if (Array.isArray(place?.sub_location_details) && place.sub_location_details.length > 0) {
    return place.sub_location_details;
  }
  return Array.isArray(place?.sub_locations) ? place.sub_locations : [];
};

export const textMatchesQuery = (text, q) => Boolean(text && String(text).toLowerCase().includes(q));

export const placeMatchesSearch = (place, q) => {
  if (!q) return true;
  if (textMatchesQuery(place?.name, q) || textMatchesQuery(place?.display_name, q) || textMatchesQuery(place?.archetype, q) || textMatchesQuery(place?.scene_residue, q)) {
    return true;
  }
  if ((place?.quest_markers || []).some(m => textMatchesQuery(m, q))) return true;
  if ((place?.known_npcs_here || []).some(kn => textMatchesQuery(kn?.name, q))) return true;
  return getSubItemsForPlace(place).some(sub => {
    if (typeof sub !== 'object' || sub === null) return textMatchesQuery(sub, q);
    return (
      textMatchesQuery(sub.name || sub.label, q) ||
      (sub.quest_markers || []).some(m => textMatchesQuery(m, q)) ||
      (sub.known_npcs_here || []).some(kn => textMatchesQuery(kn?.name, q))
    );
  });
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
    wasOpenRef.current = isOpen;
    lastSessionIdRef.current = session?.id;
    lastInitialTargetRef.current = cleanInitialTarget;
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
      setMapData(data);
      const zones = data?.zones || [];
      const matchedInitial = extractZoneFromTarget(initialTargetLocation, zones);
      const currentZone = zones.find(z => z.is_current) || zones[0] || null;
      const currentZoneName = currentZone ? currentZone.zone_name : null;

      if (isFreshOpenOrSwitch) {
        const nextZone = matchedInitial || currentZoneName;
        setSelectedZone(nextZone);
        setExpandedPlaces({});
        setSearchQuery('');
        setLeftTab('regions');

        if (initialTargetLocation) {
          const parsed = parseCleanLocationParts(initialTargetLocation);
          setHighlightedTarget({
            zoneName: nextZone,
            placeName: parsed.facility || '',
            subName: parsed.subRoom || '',
          });
        } else {
          setHighlightedTarget(null);
        }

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
      }
      lastCurrentZoneRef.current = currentZoneName;
    } catch (err) {
      if (err?.isUserAbort || err?.name === 'AbortError' || seq !== seqRef.current) return;
      setError(err.message || t('atlas.load_failed', 'Failed to load world map.'));
    } finally {
      if (seq === seqRef.current) {
        setLoading(false);
        if (abortRef.current === controller) {
          abortRef.current = null;
        }
      }
    }
  }, [isOpen, session?.id, user?.user_id, initialTargetLocation, t]);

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
  const filteredPlaces = useMemo(() => {
    if (!trimmedQuery) return primaryPlaces;
    const matched = primaryPlaces.filter(p => placeMatchesSearch(p, trimmedQuery));
    if (matched.length > 0) return matched;
    if (textMatchesQuery(activeZoneObj?.zone_name, trimmedQuery) || textMatchesQuery(activeZoneObj?.theme, trimmedQuery)) {
      return primaryPlaces;
    }
    return [];
  }, [primaryPlaces, activeZoneObj, trimmedQuery]);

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
    onClose();
    Promise.resolve(onTravel(destValue)).catch((err) => {
      console.error('Fast travel failed:', err);
    });
  };

  const handleSelectZone = (zoneName) => {
    setSelectedZone(zoneName);
    setHighlightedTarget(null);
    if (isCompact) {
      setMobileView('detail');
    }
  };

  const handleLocateQuest = (qd) => {
    if (!qd) return;
    setSelectedZone(qd.zone_name);
    if (qd.place_name) {
      const pKey = `${qd.zone_name}::${qd.place_name}`;
      setExpandedPlaces(prev => ({ ...prev, [pKey]: true }));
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
    handleTravel,
    handleSelectZone,
    handleLocateQuest,
    togglePlaceExpanded,
    cleanCurrLoc,
    fullCurrLocTooltip,
    showLeftRail,
    showRightPane,
    facilityBadgeLabels,
  };
}

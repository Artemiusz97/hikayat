import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react';
import {
  Bookmark,
  BookOpen,
  CalendarDays,
  CloudSun,
  Compass,
  Eye,
  Focus,
  History,
  Keyboard,
  Loader2,
  Map as MapIcon,
  MapPin,
  MessageSquare,
  Moon,
  Package,
  Percent,
  Search,
  Sliders,
  Smartphone,
  Sparkles,
  User,
  Volume2,
  VolumeX,
  Wand2,
  X,
  Zap,
} from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { apiCall } from '../../api/client';
import { AcrylicModal, MotionButton } from '../Common/MotionPrimitives';
import { useEscapeLayer } from '../../hooks/useEscapeLayer';
import { fuzzyMatchItem } from '../../utils/fuzzySearch';
import { isAnomalousNpc, normalizeActorName } from '../../utils/sceneTargets';
import { formatCleanLocation } from '../../utils/locationFormat';
import { isValidSessionId } from '../../utils/session';

const ARCHIVE_SOURCE_META = {
  digest: { icon: BookOpen, badgeKey: 'palette.archive_src_digest', fallback: 'Digest' },
  history: { icon: History, badgeKey: 'palette.archive_src_history', fallback: 'Chronicle' },
  clue: { icon: Sparkles, badgeKey: 'palette.archive_src_clue', fallback: 'Clue' },
  lore: { icon: Compass, badgeKey: 'palette.archive_src_lore', fallback: 'Lore' },
  contact: { icon: User, badgeKey: 'palette.archive_src_contact', fallback: 'Contact' },
  quest: { icon: Bookmark, badgeKey: 'palette.archive_src_quest', fallback: 'Quest' },
  message: { icon: MessageSquare, badgeKey: 'palette.archive_src_message', fallback: 'Message' },
};

function renderHighlightedText(text, query) {
  const str = String(text || '');
  const q = String(query || '').trim();
  if (!str || q.length < 2) return str;
  const escaped = q.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  try {
    const parts = str.split(new RegExp(`(${escaped})`, 'gi'));
    if (parts.length <= 1) return str;
    return parts.map((part, idx) =>
      part.toLowerCase() === q.toLowerCase() ? (
        <mark key={idx} className="bg-fantasy-accent/30 text-amber-100 rounded px-0.5">
          {part}
        </mark>
      ) : (
        part
      )
    );
  } catch {
    return str;
  }
}

const CommandPaletteModal = ({
  isOpen,
  onClose,
  session,
  character,
  inventory,
  codex,
  inCombat = false,
  isSmartphoneAvailable = false,
  waitingForParty = false,
  processingTurn = false,
  readingMode = 'continuous',
  showPercentages = true,
  zenFocus = false,
  acrylicMode = 'full',
  sfxEnabled = true,
  onSelectChoice,
  onOpenWorldMap,
  onOpenExamine,
  onOpenPhone,
  onOpenSaves,
  onOpenHistory,
  onOpenInventory,
  onOpenCodex,
  onOpenQuests,
  onOpenCalendar,
  onOpenWeather,
  onOpenTimeSkip,
  onOpenSettings,
  onOpenHotkeys,
  onInspectNpc,
  onOpenLocation,
  onInspectItem,
  onInspectSpell,
  onOpenClues,
  onOpenMessageContact,
  onOpenLoreEntity,
  onToggleReadingMode,
  onToggleShowPercentages,
  onToggleZenFocus,
  onCycleAcrylicMode,
  onToggleAudioMute,
}) => {
  const { t } = useTranslation();
  const [query, setQuery] = useState('');
  const [activeIndex, setActiveIndex] = useState(0);
  const [archiveState, setArchiveState] = useState({ status: 'idle', results: [], error: null });
  const inputRef = useRef(null);
  const optionRefs = useRef({});
  const archiveAbortRef = useRef(null);
  const listboxId = useId();

  useEscapeLayer(isOpen, onClose, 'command-palette-esc');

  useEffect(() => {
    if (!isOpen) {
      if (archiveAbortRef.current) {
        archiveAbortRef.current.abort();
        archiveAbortRef.current = null;
      }
      setArchiveState({ status: 'idle', results: [], error: null });
      return undefined;
    }
    setQuery('');
    setActiveIndex(0);
    setArchiveState({ status: 'idle', results: [], error: null });
    const frame = requestAnimationFrame(() => {
      inputRef.current?.focus();
    });
    return () => cancelAnimationFrame(frame);
  }, [isOpen]);

  useEffect(() => {
    const trimmed = query.trim();
    if (!isOpen || !isValidSessionId(session?.id) || trimmed.length < 2) {
      if (archiveAbortRef.current) {
        archiveAbortRef.current.abort();
        archiveAbortRef.current = null;
      }
      setArchiveState({ status: 'idle', results: [], error: null });
      return undefined;
    }

    let cancelled = false;
    setArchiveState((prev) => ({
      status: 'loading',
      results: prev.results,
      error: null,
    }));

    const timer = setTimeout(() => {
      if (cancelled) return;
      if (archiveAbortRef.current) {
        archiveAbortRef.current.abort();
      }
      const controller = new AbortController();
      archiveAbortRef.current = controller;

      apiCall(
        `/api/search/${session.id}?q=${encodeURIComponent(trimmed)}&limit=15`,
        { signal: controller.signal }
      )
        .then((res) => {
          if (cancelled) return;
          setArchiveState({
            status: 'done',
            results: Array.isArray(res?.results) ? res.results : [],
            error: null,
          });
        })
        .catch((err) => {
          if (cancelled || err?.name === 'AbortError' || err?.isUserAbort) return;
          setArchiveState({
            status: 'error',
            results: [],
            error: err?.message || t('palette.archive_error', 'Archive search failed'),
          });
        });
    }, 150);

    return () => {
      cancelled = true;
      clearTimeout(timer);
      if (archiveAbortRef.current) {
        archiveAbortRef.current.abort();
        archiveAbortRef.current = null;
      }
    };
  }, [isOpen, query, session?.id, t]);

  const rawItems = useMemo(() => {
    if (!isOpen) return [];
    const items = [];
    const choiceDisabled = Boolean(waitingForParty || processingTurn);

    // 1. Current Choices
    const sceneChoices = Array.isArray(session?.choices) ? session.choices : [];
    if (inCombat) {
      const enemies = (session?.nearby_enemies || session?.monsters || []).filter(
        (e) => e && e.name && (e.hp ?? 1) > 0
      );
      const targetName = enemies[0]?.name || null;
      const deck =
        (targetName && session?.combat_decks_by_target?.[targetName]) ||
        session?.combat_deck ||
        {};
      const deckEntries = [
        ...(Array.isArray(deck.attacks) ? deck.attacks : []),
        ...(Array.isArray(deck.spells) ? deck.spells : []),
        ...(Array.isArray(deck.tactics) ? deck.tactics : []),
        ...(deck.flee ? [deck.flee] : []),
      ];
      deckEntries.forEach((entry, idx) => {
        if (!entry) return;
        const label = String(entry.label || entry.name || entry.text || '').trim();
        if (!label) return;
        const pct = entry.success_pct ?? entry.chance;
        const stat = String(entry.stat || 'STR').toUpperCase();
        items.push({
          id: `combat-deck-${idx}-${label}`,
          section: 'choices',
          title: label,
          subtitle: entry.description || stat,
          badge: showPercentages && pct != null ? `${pct}%` : stat,
          icon: Zap,
          disabled: choiceDisabled || entry.can_afford === false,
          keywords: [stat, targetName, entry.action_category].filter(Boolean),
          onRun: () =>
            onSelectChoice?.({
              direct_choice: entry,
              combat_target: targetName,
            }),
        });
      });
    }

    sceneChoices.forEach((choice, idx) => {
      if (!choice) return;
      const label = String(choice.label || choice.text || '').trim();
      if (!label) return;
      const stat = String(choice.stat || 'FREE').toUpperCase();
      const isFree = stat === 'NONE' || stat === 'FREE' || !stat;
      const pct = choice.success_pct ?? choice.chance;
      items.push({
        id: `choice-${idx}`,
        section: 'choices',
        title: label,
        subtitle: choice.target_npc || choice.target_location || (isFree ? t('combat.free_action', 'Free Action') : stat),
        badge:
          showPercentages && !isFree && pct != null
            ? `${stat} ${pct}%`
            : isFree
              ? t('combat.free_action', 'Free Action')
              : stat,
        icon: Sparkles,
        disabled: choiceDisabled,
        keywords: [
          stat,
          choice.intent,
          choice.target_npc,
          choice.target_location,
          choice.action_lens,
        ].filter(Boolean),
        onRun: () =>
          onSelectChoice?.({
            choice_index: idx,
            direct_choice: choice,
          }),
      });
    });

    // 2. Navigation & Actions
    const navActions = [
      {
        id: 'nav-map',
        title: t('nav.map', 'World Map'),
        subtitle: t('scene.open_map', 'Open World Map & Fast Travel'),
        shortcut: 'M',
        icon: MapIcon,
        keywords: ['map', 'atlas', 'travel', 'regions'],
        onRun: () => onOpenWorldMap?.(),
      },
      {
        id: 'nav-examine',
        title: t('stealth_dock.examine', 'Examine'),
        subtitle: t('stealth_dock.tooltip_examine_zero_turn', 'Inspect surroundings and clues'),
        shortcut: 'E',
        icon: Eye,
        keywords: ['examine', 'intel', 'inspect', 'clues', 'props'],
        onRun: () => onOpenExamine?.(),
      },
      ...(isSmartphoneAvailable && !inCombat
        ? [
            {
              id: 'nav-phone',
              title: t('nav.phone', 'Phone'),
              subtitle: t('nav.smartphone', 'Smartphone'),
              shortcut: 'P',
              icon: Smartphone,
              keywords: ['phone', 'messages', 'contacts', 'smartphone'],
              onRun: () => onOpenPhone?.(),
            },
          ]
        : []),
      {
        id: 'nav-saves',
        title: t('nav.saves', 'Checkpoints'),
        subtitle: t('saves.title', 'Chronicle Checkpoints'),
        icon: Bookmark,
        keywords: ['saves', 'checkpoints', 'load', 'save'],
        onRun: () => onOpenSaves?.(),
      },
      {
        id: 'nav-history',
        title: t('history.title', 'Turn History'),
        subtitle: t('history.view_turns', 'View Turns History'),
        shortcut: 'H',
        icon: History,
        keywords: ['history', 'log', 'chronicle', 'turns'],
        onRun: () => onOpenHistory?.(),
      },
      {
        id: 'nav-inventory',
        title: t('nav.inventory', 'Inventory'),
        subtitle: t('inventory.backpack', 'Backpack'),
        shortcut: 'I',
        icon: Package,
        keywords: ['inventory', 'items', 'gear', 'equipment', 'bag'],
        onRun: () => onOpenInventory?.(),
      },
      {
        id: 'nav-codex',
        title: t('nav.codex', 'Codex'),
        subtitle: t('codex.title', 'World Codex'),
        shortcut: 'C',
        icon: BookOpen,
        keywords: ['codex', 'lore', 'factions', 'characters', 'contacts'],
        onRun: () => onOpenCodex?.(),
      },
      {
        id: 'nav-quests',
        title: t('nav.quests', 'Quests'),
        subtitle: t('quests.journal', 'Quest Journal'),
        icon: Compass,
        keywords: ['quests', 'journal', 'bounties', 'objectives', 'caseboard'],
        onRun: () => onOpenQuests?.(),
      },
      {
        id: 'nav-calendar',
        title: t('palette.open_calendar', 'Calendar & Almanac'),
        subtitle: t('palette.open_calendar_sub', 'View seasons, holidays & daily events'),
        shortcut: 'K',
        icon: CalendarDays,
        keywords: ['calendar', 'almanac', 'season', 'spring', 'summer', 'autumn', 'winter', 'date', 'year'],
        onRun: () => onOpenCalendar?.(),
      },
      {
        id: 'nav-weather',
        title: t('palette.open_weather', 'Weather Forecast'),
        subtitle: t('palette.open_weather_sub', "Current sky, today's periods & 7-day outlook"),
        shortcut: 'W',
        icon: CloudSun,
        keywords: ['weather', 'forecast', 'rain', 'snow', 'storm', 'sun', 'climate'],
        onRun: () => onOpenWeather?.(),
      },
      ...(!inCombat
        ? [
            {
              id: 'nav-timeskip',
              title: t('palette.camp_rest', 'Camp / Rest / Skip Time'),
              subtitle: t('actions.open_chronos', 'Skip time or rest'),
              icon: Moon,
              disabled: choiceDisabled,
              keywords: ['camp', 'rest', 'sleep', 'time', 'wait', 'chronos'],
              onRun: () => onOpenTimeSkip?.(),
            },
          ]
        : []),
      {
        id: 'nav-settings',
        title: t('nav.settings', 'Settings'),
        subtitle: t('settings.title', 'Game Settings'),
        icon: Sliders,
        keywords: ['settings', 'preferences', 'options', 'fonts', 'language'],
        onRun: () => onOpenSettings?.(),
      },
      {
        id: 'nav-hotkeys',
        title: t('hotkeys.title', 'Keyboard Shortcuts'),
        subtitle: t('hotkeys.cheat_sheet', 'Show Keyboard Shortcuts'),
        shortcut: '?',
        icon: Keyboard,
        keywords: ['hotkeys', 'shortcuts', 'keys', 'help'],
        onRun: () => onOpenHotkeys?.(),
      },
    ];
    navActions.forEach((act) => {
      items.push({ ...act, section: 'navigation' });
    });

    // 3. Live Session Entities (NPCs, Locations, Items, Spells)
    const seenNpcKeys = new Set();
    const pushNpc = (rawEntry, isPresent) => {
      if (!rawEntry || (isPresent && isAnomalousNpc(rawEntry))) return;
      const name = normalizeActorName(rawEntry) || (typeof rawEntry === 'object' ? rawEntry.name : '');
      const cleanName = String(name || '').trim();
      const key = cleanName.toLowerCase();
      if (!key || seenNpcKeys.has(key)) return;
      seenNpcKeys.add(key);
      const role =
        typeof rawEntry === 'object'
          ? rawEntry.role || rawEntry.basic_info?.role || rawEntry.occupation || ''
          : '';
      items.push({
        id: `npc-${key}`,
        section: 'entities',
        title: cleanName,
        subtitle: isPresent
          ? `${t('scene.present', 'Present in Scene')}${role ? ` · ${role}` : ''}`
          : role || t('codex.known_characters', 'Known Characters'),
        badge: t('palette.badge_npc', 'NPC'),
        icon: User,
        keywords: ['npc', 'character', 'person', role, isPresent ? 'present' : 'roster'].filter(Boolean),
        onRun: () => onInspectNpc?.(cleanName, { isPresent }),
      });
    };

    (Array.isArray(session?.current_npcs) ? session.current_npcs : []).forEach((n) =>
      pushNpc(n, true)
    );
    (Array.isArray(codex?.contacts) ? codex.contacts : [])
      .filter((c) => c && !c.is_dispatch_channel)
      .forEach((c) => pushNpc(c, false));
    (Array.isArray(codex?.acquaintances) ? codex.acquaintances : []).forEach((a) =>
      pushNpc(a, false)
    );
    (Array.isArray(codex?.lorebook?.entities) ? codex.lorebook.entities : [])
      .filter((e) => e && e.entity_type === 'person' && e.is_discovered !== false)
      .forEach((p) => pushNpc(p, false));

    const seenLocs = new Set();
    const pushLoc = (rawLoc, detail = '') => {
      const cleanRaw = String(rawLoc || '').trim();
      if (!cleanRaw) return;
      const key = cleanRaw.toLowerCase();
      if (seenLocs.has(key)) return;
      seenLocs.add(key);
      const display = formatCleanLocation(cleanRaw, { includeZone: true, style: 'badge' }) || cleanRaw;
      items.push({
        id: `loc-${key}`,
        section: 'entities',
        title: display,
        subtitle: detail || t('codex.locations', 'Known Locations'),
        badge: t('palette.badge_location', 'Location'),
        icon: MapPin,
        keywords: ['location', 'place', 'map', 'travel', cleanRaw].filter(Boolean),
        onRun: () => onOpenLocation?.(cleanRaw),
      });
    };

    if (session?.current_location) {
      pushLoc(session.current_location, t('palette.current_location', 'Current Location'));
    }
    sceneChoices.forEach((ch) => {
      if (ch?.target_location) {
        pushLoc(ch.target_location, t('lens.travel', 'Travel'));
      }
    });
    (Array.isArray(codex?.lorebook?.entities) ? codex.lorebook.entities : [])
      .filter(
        (e) =>
          e &&
          ['place', 'location'].includes(String(e.entity_type || '').toLowerCase()) &&
          e.is_discovered !== false
      )
      .forEach((locEnt) => pushLoc(locEnt.name || locEnt.location, locEnt.description || ''));

    (Array.isArray(inventory?.items) ? inventory.items : []).forEach((it, idx) => {
      if (!it?.name) return;
      items.push({
        id: `item-${it.id ?? idx}-${it.name}`,
        section: 'entities',
        title: it.name,
        subtitle: it.equipped
          ? t('inventory.equipped_gear', 'Equipped Gear')
          : it.clean_effect || it.item_type || it.type || t('nav.inventory', 'Inventory'),
        badge: t('palette.badge_item', 'Item'),
        icon: Package,
        keywords: ['item', 'inventory', 'gear', it.item_type, it.type].filter(Boolean),
        onRun: () => onInspectItem?.(it),
      });
    });

    const spells = Array.isArray(character?.learned_spells)
      ? character.learned_spells
      : Array.isArray(character?.spells)
        ? character.spells
        : [];
    spells.forEach((sp, idx) => {
      const spName = typeof sp === 'string' ? sp : sp?.name;
      if (!spName) return;
      const mpCost = typeof sp === 'object' ? Number(sp.mp_cost || 0) : 0;
      items.push({
        id: `spell-${sp?.id ?? idx}-${spName}`,
        section: 'entities',
        title: spName,
        subtitle:
          (typeof sp === 'object' && sp.description) ||
          t('character.learned_spells', 'Learned Spells'),
        badge: mpCost > 0 ? `${mpCost} MP` : t('palette.badge_spell', 'Spell'),
        icon: Wand2,
        keywords: ['spell', 'magic', 'ability', 'grimoire', sp?.tier_name].filter(Boolean),
        onRun: () => onInspectSpell?.(spName),
      });
    });

    // 4. Quick Toggles
    items.push(
      {
        id: 'toggle-reading-mode',
        section: 'toggles',
        title:
          readingMode === 'scene'
            ? t('palette.switch_continuous', 'Switch to Continuous Reading Feed')
            : t('palette.switch_scene', 'Switch to Current Scene View'),
        subtitle: t('nav.reading_mode', 'Reading View'),
        badge:
          readingMode === 'scene'
            ? t('nav.reading_scene', 'Current Scene')
            : t('nav.reading_continuous', 'Continuous Feed'),
        icon: BookOpen,
        keywords: ['reading', 'mode', 'scene', 'continuous', 'feed'],
        onRun: () => onToggleReadingMode?.(),
      },
      {
        id: 'toggle-percentages',
        section: 'toggles',
        title: showPercentages
          ? t('palette.hide_percentages', 'Hide Skill Check Percentages')
          : t('palette.show_percentages', 'Show Skill Check Percentages'),
        subtitle: t('settings.percentages', 'Show Roll Probabilities'),
        badge: showPercentages ? 'ON' : 'OFF',
        icon: Percent,
        keywords: ['odds', 'percent', 'percentages', 'probability'],
        onRun: () => onToggleShowPercentages?.(),
      },
      {
        id: 'toggle-zen',
        section: 'toggles',
        title: zenFocus
          ? t('zen.exit_pill', 'Exit Focus Mode (F)')
          : t('palette.enter_zen', 'Enter Zen Reading Focus Mode'),
        subtitle: t('palette.zen_subtitle', 'Hide desktop side rails for distraction-free reading'),
        shortcut: 'F',
        badge: zenFocus ? 'ON' : 'OFF',
        icon: Focus,
        keywords: ['zen', 'focus', 'reading', 'minimal', 'hide'],
        onRun: () => onToggleZenFocus?.(),
      },
      {
        id: 'toggle-acrylic',
        section: 'toggles',
        title: t('palette.cycle_acrylic', 'Cycle Acrylic Glass Mode'),
        subtitle: t('settings.display_atmosphere', 'Display & Atmosphere'),
        badge: String(acrylicMode || 'full').toUpperCase(),
        icon: Sparkles,
        keywords: ['acrylic', 'glass', 'blur', 'solid', 'focused', 'full'],
        onRun: () => onCycleAcrylicMode?.(),
      },
      {
        id: 'toggle-audio-mute',
        section: 'toggles',
        title: sfxEnabled
          ? t('palette.mute_audio', 'Toggle Audio Mute (Mute SFX)')
          : t('palette.unmute_audio', 'Toggle Audio Mute (Unmute SFX)'),
        subtitle: t('audio.sfx_section', 'Audio & Sound Effects'),
        badge: sfxEnabled ? t('common.on', 'ON') : t('audio.muted', 'MUTED'),
        icon: sfxEnabled ? Volume2 : VolumeX,
        keywords: ['audio', 'sound', 'sfx', 'mute', 'unmute', 'volume'],
        onRun: () => onToggleAudioMute?.(),
      }
    );

    return items;
  }, [
    isOpen,
    waitingForParty,
    processingTurn,
    session,
    inCombat,
    showPercentages,
    isSmartphoneAvailable,
    codex,
    inventory,
    character,
    readingMode,
    zenFocus,
    acrylicMode,
    sfxEnabled,
    t,
    onSelectChoice,
    onOpenWorldMap,
    onOpenExamine,
    onOpenPhone,
    onOpenSaves,
    onOpenHistory,
    onOpenInventory,
    onOpenCodex,
    onOpenQuests,
    onOpenCalendar,
    onOpenWeather,
    onOpenTimeSkip,
    onOpenSettings,
    onOpenHotkeys,
    onInspectNpc,
    onOpenLocation,
    onInspectItem,
    onInspectSpell,
    onToggleReadingMode,
    onToggleShowPercentages,
    onToggleZenFocus,
    onCycleAcrylicMode,
    onToggleAudioMute,
  ]);

  const sectionsMeta = useMemo(
    () => [
      { id: 'choices', label: t('palette.section_choices', 'Current Choices') },
      { id: 'navigation', label: t('palette.section_navigation', 'Navigation & Actions') },
      { id: 'entities', label: t('palette.section_entities', 'Live Session Entities') },
      { id: 'toggles', label: t('palette.section_toggles', 'Quick Toggles') },
    ],
    [t]
  );

  const groupedSections = useMemo(() => {
    const trimmed = query.trim();
    const bySection = new Map(sectionsMeta.map((s) => [s.id, []]));

    rawItems.forEach((item) => {
      if (!trimmed) {
        bySection.get(item.section)?.push({ ...item, _score: 1 });
        return;
      }
      const score = fuzzyMatchItem(trimmed, item);
      if (score !== null) {
        bySection.get(item.section)?.push({ ...item, _score: score });
      }
    });

    const out = [];
    sectionsMeta.forEach((sec, secIdx) => {
      const list = bySection.get(sec.id) || [];
      if (list.length === 0) return;
      if (trimmed) {
        list.sort((a, b) => b._score - a._score);
      }
      out.push({ ...sec, _secIdx: secIdx, items: list });
    });
    if (trimmed) {
      out.sort((a, b) => {
        const diff = (b.items[0]?._score ?? 0) - (a.items[0]?._score ?? 0);
        return diff !== 0 ? diff : a._secIdx - b._secIdx;
      });
    }

    if (trimmed.length >= 2 && archiveState.results.length > 0) {
      const archiveItems = archiveState.results.map((hit) => {
        const meta = ARCHIVE_SOURCE_META[hit.source_type] || ARCHIVE_SOURCE_META.history;
        const turnBadge =
          hit.turn_number && Number(hit.turn_number) > 0
            ? t('palette.archive_turn_badge', {
                turn: hit.turn_number,
                defaultValue: `Turn ${hit.turn_number}`,
              })
            : null;
        const typeBadge = t(meta.badgeKey, meta.fallback);
        return {
          id: `archive-${hit.id}`,
          section: 'archive',
          icon: meta.icon,
          title: hit.title || hit.snippet,
          subtitle: hit.snippet || undefined,
          rawQuery: trimmed,
          badge: turnBadge ? `${typeBadge} • ${turnBadge}` : typeBadge,
          disabled: false,
          onRun: () => {
            const jt = hit.jump_target || {};
            if (jt.kind === 'history') {
              onOpenHistory?.(jt.turn_number ?? hit.turn_number ?? null, jt.query || trimmed);
            } else if (jt.kind === 'clue') {
              if (onOpenClues) onOpenClues(jt);
              else onOpenQuests?.();
            } else if (jt.kind === 'quest') {
              onOpenQuests?.();
            } else if (jt.kind === 'contact') {
              onInspectNpc?.(jt.name || hit.entity_name || hit.title, { isPresent: false });
            } else if (jt.kind === 'lore') {
              const targetName = jt.name || hit.entity_name || hit.title;
              if (
                jt.entity_type === 'person' ||
                jt.entity_type === 'npc' ||
                jt.entity_type === 'character'
              ) {
                onInspectNpc?.(targetName, { isPresent: false });
              } else if (onOpenLoreEntity) {
                onOpenLoreEntity(targetName);
              } else {
                onOpenCodex?.();
              }
            } else if (jt.kind === 'message') {
              if (onOpenMessageContact && jt.contact_npc_id) {
                onOpenMessageContact(jt.contact_npc_id);
              } else {
                onOpenPhone?.();
              }
            }
          },
        };
      });
      out.push({
        id: 'archive',
        label: t('palette.archive_section', 'Archive & Chronicle'),
        items: archiveItems,
      });
    }

    return out;
  }, [
    query,
    rawItems,
    sectionsMeta,
    archiveState.results,
    t,
    onOpenHistory,
    onOpenClues,
    onOpenQuests,
    onInspectNpc,
    onOpenLoreEntity,
    onOpenCodex,
    onOpenMessageContact,
    onOpenPhone,
  ]);

  const flatItems = useMemo(
    () => groupedSections.flatMap((sec) => sec.items),
    [groupedSections]
  );

  useEffect(() => {
    setActiveIndex(0);
  }, [query]);

  useEffect(() => {
    if (activeIndex >= flatItems.length && flatItems.length > 0) {
      setActiveIndex(flatItems.length - 1);
    }
  }, [activeIndex, flatItems.length]);

  useEffect(() => {
    const active = flatItems[activeIndex];
    if (active && optionRefs.current[active.id]) {
      optionRefs.current[active.id].scrollIntoView?.({ block: 'nearest' });
    }
  }, [activeIndex, flatItems]);

  const executeItem = useCallback(
    (item) => {
      if (!item || item.disabled) return;
      onClose?.();
      item.onRun?.();
    },
    [onClose]
  );

  const handleInputKeyDown = (e) => {
    if (
      e.isComposing ||
      e.nativeEvent?.isComposing ||
      e.keyCode === 229 ||
      e.nativeEvent?.keyCode === 229
    ) {
      return;
    }
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      if (flatItems.length > 0) {
        setActiveIndex((prev) => (prev + 1) % flatItems.length);
      }
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      if (flatItems.length > 0) {
        setActiveIndex((prev) => (prev - 1 + flatItems.length) % flatItems.length);
      }
    } else if (e.key === 'Home') {
      e.preventDefault();
      setActiveIndex(0);
    } else if (e.key === 'End') {
      e.preventDefault();
      if (flatItems.length > 0) {
        setActiveIndex(flatItems.length - 1);
      }
    } else if (e.key === 'Enter') {
      e.preventDefault();
      const target = flatItems[activeIndex];
      executeItem(target);
    }
  };

  const activeItem = flatItems[activeIndex] || null;
  let runningIdx = -1;

  return (
    <AcrylicModal
      isOpen={isOpen}
      onClose={onClose}
      label={t('palette.aria_label', 'Command Palette')}
      maxWidthClass="max-w-2xl"
      zIndexClass="z-[75]"
    >
      <div className="px-4 py-3 border-b border-fantasy-border/35 flex items-center gap-2.5 shrink-0">
        <Search size={17} className="text-fantasy-accent shrink-0" aria-hidden="true" />
        <input
          ref={inputRef}
          type="text"
          role="combobox"
          aria-expanded="true"
          aria-controls={listboxId}
          aria-activedescendant={activeItem ? `palette-opt-${activeItem.id}` : undefined}
          aria-label={t('palette.search_placeholder', 'Search choices, NPCs, locations, items, commands...')}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={handleInputKeyDown}
          placeholder={t(
            'palette.search_placeholder',
            'Search choices, NPCs, locations, items, commands...'
          )}
          className="flex-1 min-w-0 bg-transparent border-0 text-sm text-gray-100 placeholder-gray-500 focus:outline-none focus:ring-0 focus:shadow-none"
        />
        <kbd className="hidden sm:inline-flex items-center px-1.5 py-0.5 rounded bg-black/55 border border-fantasy-border/60 text-[10px] font-mono text-gray-400">
          Esc
        </kbd>
        <MotionButton
          onClick={onClose}
          aria-label={t('common.close', 'Close')}
          className="hk-icon-btn h-7 min-w-7 shrink-0"
        >
          <X size={15} />
        </MotionButton>
      </div>

      <div
        id={listboxId}
        role="listbox"
        aria-label={t('palette.aria_label', 'Command Palette')}
        className="max-h-[60dvh] overflow-y-auto custom-scrollbar p-2.5 space-y-3"
      >
        {groupedSections.length === 0 && archiveState.status !== 'loading' ? (
          <div className="py-10 text-center text-xs text-gray-400">
            {query.trim().length >= 2 && archiveState.status === 'done'
              ? t('palette.archive_no_results', 'No matching archive entries found.')
              : t('palette.no_matches', 'No matching choices, entities, or commands.')}
          </div>
        ) : (
          groupedSections.map((group) => (
            <div key={group.id} className="space-y-1">
              <div className="px-2.5 py-1 text-[10.5px] font-bold uppercase tracking-wider text-fantasy-accent/90">
                {group.label}
              </div>
              <div className="space-y-0.5">
                {group.items.map((item) => {
                  runningIdx += 1;
                  const itemFlatIdx = runningIdx;
                  const isActive = itemFlatIdx === activeIndex;
                  const Icon = item.icon || Sparkles;
                  return (
                    <button
                      key={item.id}
                      id={`palette-opt-${item.id}`}
                      ref={(el) => {
                        optionRefs.current[item.id] = el;
                      }}
                      type="button"
                      role="option"
                      aria-selected={isActive}
                      aria-disabled={item.disabled || undefined}
                      disabled={item.disabled}
                      onMouseEnter={() => setActiveIndex(itemFlatIdx)}
                      onClick={() => executeItem(item)}
                      className={`w-full flex items-center justify-between gap-2.5 px-3 py-2 rounded-xl text-left transition-colors disabled:opacity-45 disabled:cursor-not-allowed ${
                        isActive
                          ? 'bg-fantasy-accent/20 border border-fantasy-accent/60 text-white'
                          : 'border border-transparent text-gray-200 hover:bg-white/5'
                      }`}
                    >
                      <div className="flex items-center gap-2.5 min-w-0 flex-1">
                        <Icon
                          size={15}
                          className={
                            isActive ? 'text-fantasy-accent shrink-0' : 'text-gray-400 shrink-0'
                          }
                        />
                        <div className="min-w-0 flex-1">
                          <div className="text-xs sm:text-sm font-medium truncate">
                            {item.section === 'archive'
                              ? renderHighlightedText(item.title, item.rawQuery)
                              : item.title}
                          </div>
                          {item.subtitle && (
                            <div className="text-[10.5px] text-gray-400 truncate">
                              {item.section === 'archive'
                                ? renderHighlightedText(item.subtitle, item.rawQuery)
                                : item.subtitle}
                            </div>
                          )}
                        </div>
                      </div>
                      <div className="flex items-center gap-1.5 shrink-0">
                        {item.badge && (
                          <span className="px-1.5 py-0.5 rounded bg-black/55 border border-fantasy-border/50 text-[10px] font-mono text-gray-300">
                            {item.badge}
                          </span>
                        )}
                        {item.shortcut && (
                          <kbd className="inline-flex items-center justify-center min-w-[1.4rem] h-5 px-1.5 rounded bg-black/65 border border-fantasy-border/70 text-[10px] font-mono font-bold text-amber-200">
                            {item.shortcut}
                          </kbd>
                        )}
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>
          ))
        )}
        {query.trim().length >= 2 && archiveState.status === 'loading' && (
          <div className="px-3 py-2 flex items-center gap-2 text-xs text-gray-400">
            <Loader2 size={13} className="animate-spin text-fantasy-accent" />
            <span>{t('palette.archive_searching', 'Searching archive...')}</span>
          </div>
        )}
        {query.trim().length >= 2 && archiveState.status === 'error' && archiveState.error && (
          <div className="px-3 py-1.5 text-[11px] text-amber-300/90">
            {archiveState.error}
          </div>
        )}
      </div>

      <div className="px-4 py-2 border-t border-fantasy-border/30 flex items-center justify-between gap-2 text-[10.5px] text-gray-400 shrink-0">
        <span>{t('palette.footer_nav', '↑↓ Navigate • Enter Select • Esc Close')}</span>
        <span className="font-mono">{flatItems.length}</span>
      </div>
    </AcrylicModal>
  );
};

export default CommandPaletteModal;

import { useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  ArrowDown,
  BookOpen,
  Coins,
  Gift,
  Heart,
  History,
  MapPin,
  PlayCircle,
  ScrollText,
  Search,
  Square,
  X,
} from 'lucide-react';
import HistoryCard, { getOutcomeTierTheme } from '../StoryFeed/HistoryCard';
import { OutcomeDetailsBlock } from '../Sidebar/outcome/OutcomeDetailsBlock';
import { apiCall } from '../../api/client';
import { extractTurnOutcomes } from '../../utils/turnOutcomes';
import { AcrylicModal, MotionButton } from '../Common/MotionPrimitives';
import { formatScenarioCurrency } from '../../utils/currency';

const TurnHistoryModal = ({
  isOpen,
  onClose,
  session,
  scenario = null,
  onRerollImage = null,
  rerollingImage = false,
  showPercentages = true,
  entityIndex = null,
  proseEntityLinks = true,
  onEntityJump = null,
  speakingTurnId = null,
  speechSupported = false,
  onToggleReadAloudTurn = null,
  onPlayAllFromHistory = null,
  onStopSpeech = null,
  targetTurnNumber = null,
  targetTurnPulse = 0,
  initialQuery = '',
  initialView = 'narration',
  userId = null,
  onConsumeTargetTurn = null,
}) => {
  const { t } = useTranslation();
  const [activeView, setActiveView] = useState(
    initialView === 'outcomes' ? 'outcomes' : 'narration'
  );
  const [query, setQuery] = useState('');
  const [jumpHighlightQuery, setJumpHighlightQuery] = useState('');
  const [highlightedTurnNumber, setHighlightedTurnNumber] = useState(null);
  const [activeFilter, setActiveFilter] = useState('all'); // 'all' | 'checks' | 'crits' | 'failures' | 'combat'
  const [fetchedOutcomes, setFetchedOutcomes] = useState(null);
  const [outcomesLoading, setOutcomesLoading] = useState(false);
  const scrollRef = useRef(null);
  const turnCardRefs = useRef({});
  const skipAutoBottomRef = useRef(false);
  const effScenario = scenario || session?.scenario || 'fantasy';

  const stripRefMarkup = (val) => String(val || '').replace(/<\/?ref\b[^>]*>/gi, '');

  const rawHistory = session?.history;

  const historyRows = useMemo(() => {
    const entries = Array.isArray(rawHistory) ? rawHistory : [];
    const seenClues = new Set();
    const seenCompletedSubs = new Set();
    let actionCount = 0;

    return entries.map((entry, idx) => {
      const prevTitle =
        idx > 0
          ? rawHistory[idx - 1]?.scene_title ||
            rawHistory[idx - 1]?.outcome?.scene_title ||
            ''
          : '';
      let outcomeSummary = null;
      const isSceneEntry = Boolean(entry && typeof entry === 'object' && entry.type === 'scene');
      if (entry && typeof entry === 'object' && !isSceneEntry) {
        actionCount += 1;
        outcomeSummary = extractTurnOutcomes(
          entry,
          actionCount,
          seenClues,
          seenCompletedSubs
        );
      } else if (entry && typeof entry !== 'object') {
        actionCount += 1;
      }
      const actionTurn = isSceneEntry ? 0 : actionCount;
      const isLast = idx === rawHistory.length - 1;
      const imgUrl =
        entry?.scene_image_url ||
        (isLast ? session?.scene_image_url : null) ||
        null;

      const outcomeObj = entry && typeof entry.outcome === 'object' && entry.outcome ? entry.outcome : {};
      const rawCheck = (entry && (entry.check || outcomeObj.check || outcomeObj.skill_check)) || {};
      const cTier = entry?.tier || entry?.check_tier || outcomeObj.check_tier || rawCheck.check_tier || rawCheck.tier || null;
      const tLabel = entry?.tier_label || outcomeObj.tier_label || rawCheck.tier_label || cTier || null;
      const cStat = entry?.stat || outcomeObj.stat || rawCheck.stat || null;
      const rowTheme =
        entry && typeof entry === 'object' && entry.type !== 'scene'
          ? getOutcomeTierTheme(cTier, tLabel, cStat)
          : null;
      const isSkillCheck = Boolean(
        rowTheme && (rowTheme.key !== 'free' || entry?.check_breakdown || rawCheck?.breakdown)
      );
      const isCrit = Boolean(
        isSkillCheck && (rowTheme?.key === 'crit_success' || rowTheme?.key === 'crit_fail')
      );
      const isFailure = Boolean(
        isSkillCheck && (rowTheme?.key === 'fail' || rowTheme?.key === 'crit_fail')
      );

      return {
        idx,
        actionTurn,
        entry,
        prevTitle,
        isLast,
        imgUrl,
        outcomeSummary,
        isSkillCheck,
        isCrit,
        isFailure,
      };
    });
  }, [rawHistory, session?.scene_image_url]);

  const trimmedQuery = query.trim();
  const trimmedQueryLow = trimmedQuery.toLowerCase();

  const queryMatchedRows = useMemo(() => {
    if (!trimmedQueryLow) return historyRows;
    return historyRows.filter(({ entry, outcomeSummary }) => {
      if (typeof entry === 'string') {
        return stripRefMarkup(entry).toLowerCase().includes(trimmedQueryLow);
      }
      if (!entry || typeof entry !== 'object') return false;
      const hay = [
        entry.scene_title,
        entry.label,
        entry.summary,
        stripRefMarkup(entry.outcome_narrative),
        stripRefMarkup(entry.next_narrative),
        stripRefMarkup(entry.narrative),
        entry.outcome?.scene_title,
        stripRefMarkup(entry.outcome?.outcome_narrative),
        stripRefMarkup(entry.outcome?.next_narrative),
        outcomeSummary?.label,
        ...(Array.isArray(entry.witnessed_by) ? entry.witnessed_by : []),
      ]
        .filter(Boolean)
        .join(' ')
        .toLowerCase();
      return hay.includes(trimmedQueryLow);
    });
  }, [historyRows, trimmedQueryLow]);

  const outcomeRows = useMemo(() => {
    const histActionEntries = Array.isArray(rawHistory)
      ? rawHistory.filter(
          (entry) => entry && typeof entry === 'object' && entry.type !== 'scene'
        )
      : [];
    const fetchedList = Array.isArray(fetchedOutcomes) ? fetchedOutcomes : [];
    const mergedList = [];
    const byTurn = new Map();

    const pushEntry = (entry, fallbackNum, preferExisting = false) => {
      if (!entry || typeof entry !== 'object' || entry.type === 'scene') return;
      const explicitTurn = Number(entry.turn_number ?? entry.turn);
      const key =
        Number.isFinite(explicitTurn) && explicitTurn > 0
          ? `t:${explicitTurn}`
          : `idx:${fallbackNum}:${String(entry.label || '').slice(0, 40)}`;
      if (byTurn.has(key)) {
        if (!preferExisting) {
          const idxAt = byTurn.get(key);
          mergedList[idxAt] = entry;
        }
        return;
      }
      byTurn.set(key, mergedList.length);
      mergedList.push(entry);
    };

    // Oldest-first chronological merge so quest clue/sub-obj dedup runs chronologically
    const fetchedAsc = [...fetchedList].sort(
      (a, b) => Number(a?.turn_number || 0) - Number(b?.turn_number || 0)
    );
    fetchedAsc.forEach((entry, i) => pushEntry(entry, i + 1, false));
    histActionEntries.forEach((entry, i) =>
      pushEntry(entry, fetchedAsc.length + i + 1, false)
    );
    mergedList.sort((a, b) => {
      const ta = Number(a?.turn_number ?? a?.turn ?? 0);
      const tb = Number(b?.turn_number ?? b?.turn ?? 0);
      return ta - tb;
    });

    const seenClues = new Set();
    const seenCompletedSubs = new Set();
    const parsed = [];
    mergedList.forEach((entry, idx) => {
      const summary = extractTurnOutcomes(
        entry,
        idx + 1,
        seenClues,
        seenCompletedSubs
      );
      if (!summary) return;
      const outcomeObj =
        entry && typeof entry.outcome === 'object' && entry.outcome
          ? entry.outcome
          : {};
      const rawCheck =
        (entry && (entry.check || outcomeObj.check || outcomeObj.skill_check)) ||
        {};
      const rowTheme = getOutcomeTierTheme(
        summary.checkTier,
        summary.tierLabel,
        summary.checkStat
      );
      const isSkillCheck = Boolean(
        rowTheme &&
          (rowTheme.key !== 'free' ||
            entry?.check_breakdown ||
            rawCheck?.breakdown)
      );
      const isCrit = Boolean(
        isSkillCheck &&
          (rowTheme?.key === 'crit_success' || rowTheme?.key === 'crit_fail')
      );
      const isFailure = Boolean(
        isSkillCheck &&
          (rowTheme?.key === 'fail' || rowTheme?.key === 'crit_fail')
      );
      const hasCombat = Boolean(summary.combatLines && summary.combatLines.length > 0);
      parsed.push({
        entry,
        outcomeSummary: summary,
        isSkillCheck,
        isCrit,
        isFailure,
        hasCombat,
      });
    });

    parsed.reverse();
    return parsed;
  }, [rawHistory, fetchedOutcomes]);

  const queryMatchedOutcomeRows = useMemo(() => {
    if (!trimmedQueryLow) return outcomeRows;
    return outcomeRows.filter(({ entry, outcomeSummary }) => {
      const hay = [
        outcomeSummary.label,
        outcomeSummary.characterName,
        outcomeSummary.location,
        outcomeSummary.checkStat,
        outcomeSummary.tierLabel,
        ...(outcomeSummary.combatLines || []),
        ...(outcomeSummary.itemsGained || []),
        ...(outcomeSummary.itemsLost || []),
        ...(outcomeSummary.statusEffects || []),
        ...(outcomeSummary.relUpdates || []).map((r) => `${r.npc} ${r.reason || ''}`),
        ...(outcomeSummary.facUpdates || []).map((f) => `${f.faction} ${f.notes || ''}`),
        ...(outcomeSummary.questUpdates || []).map((q) => `${q.title} ${q.status || ''}`),
        entry?.scene_title,
      ]
        .filter(Boolean)
        .join(' ')
        .toLowerCase();
      return hay.includes(trimmedQueryLow);
    });
  }, [outcomeRows, trimmedQueryLow]);

  const activeBaseRows =
    activeView === 'outcomes' ? queryMatchedOutcomeRows : queryMatchedRows;

  const filterCounts = useMemo(() => {
    let checks = 0;
    let crits = 0;
    let failures = 0;
    let combat = 0;
    for (const row of activeBaseRows) {
      if (row.isSkillCheck) checks += 1;
      if (row.isCrit) crits += 1;
      if (row.isFailure) failures += 1;
      if (row.hasCombat || (row.outcomeSummary?.combatLines || []).length > 0) {
        combat += 1;
      }
    }
    return {
      all: activeBaseRows.length,
      checks,
      crits,
      failures,
      combat,
    };
  }, [activeBaseRows]);

  const filteredRows = useMemo(() => {
    if (activeFilter === 'checks') {
      return activeBaseRows.filter((r) => r.isSkillCheck);
    }
    if (activeFilter === 'crits') {
      return activeBaseRows.filter((r) => r.isCrit);
    }
    if (activeFilter === 'failures') {
      return activeBaseRows.filter((r) => r.isFailure);
    }
    if (activeFilter === 'combat') {
      return activeBaseRows.filter(
        (r) => r.hasCombat || (r.outcomeSummary?.combatLines || []).length > 0
      );
    }
    return activeBaseRows;
  }, [activeBaseRows, activeFilter]);

  const wrappedEntityJump = useMemo(() => {
    if (!onEntityJump) return null;
    const wrap = (fn) =>
      typeof fn === 'function'
        ? (...args) => {
            onClose?.();
            fn(...args);
          }
        : undefined;
    return {
      onJumpNpc: wrap(onEntityJump.onJumpNpc),
      onJumpLocation: wrap(onEntityJump.onJumpLocation),
      onJumpClue: wrap(onEntityJump.onJumpClue),
      onJumpItem: wrap(onEntityJump.onJumpItem),
      onJumpLore: wrap(onEntityJump.onJumpLore),
    };
  }, [onEntityJump, onClose]);

  const jumpToLatest = () => {
    const el = scrollRef.current;
    if (el) {
      el.scrollTo({ top: el.scrollHeight, behavior: 'smooth' });
    }
  };

  useEffect(() => {
    if (!isOpen) {
      setFetchedOutcomes(null);
      setOutcomesLoading(false);
      return undefined;
    }
    setActiveView(initialView === 'outcomes' ? 'outcomes' : 'narration');
    return undefined;
  }, [isOpen, initialView, targetTurnPulse]);

  useEffect(() => {
    if (!isOpen || activeView !== 'outcomes' || !session?.id) return undefined;
    let cancelled = false;
    setOutcomesLoading(true);
    const uQuery =
      userId !== null && userId !== undefined && userId !== ''
        ? `&user_id=${encodeURIComponent(userId)}`
        : '';
    apiCall(`/adventure/${session.id}/outcomes?limit=250${uQuery}`)
      .then((res) => {
        if (!cancelled && Array.isArray(res?.items)) {
          setFetchedOutcomes(res.items);
        }
      })
      .catch(() => {})
      .finally(() => {
        if (!cancelled) setOutcomesLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [isOpen, activeView, session?.id, session?.turn_count, userId]);

  useEffect(() => {
    if (!isOpen) {
      skipAutoBottomRef.current = false;
      setQuery('');
      setJumpHighlightQuery('');
      setHighlightedTurnNumber(null);
      setActiveFilter('all');
      return undefined;
    }
    const hasTargetTurn =
      targetTurnNumber !== null &&
      targetTurnNumber !== undefined &&
      targetTurnNumber !== '' &&
      Number.isFinite(Number(targetTurnNumber));
    if (hasTargetTurn) {
      const targetNum = Number(targetTurnNumber);
      skipAutoBottomRef.current = true;
      setActiveFilter('all');
      setQuery('');
      setHighlightedTurnNumber(targetNum);
      setJumpHighlightQuery(String(initialQuery || '').trim());
      const raf = requestAnimationFrame(() => {
        const node = turnCardRefs.current[targetNum];
        if (node && typeof node.scrollIntoView === 'function') {
          node.scrollIntoView({ behavior: 'smooth', block: 'center' });
        }
        onConsumeTargetTurn?.();
      });
      return () => cancelAnimationFrame(raf);
    }
    if (skipAutoBottomRef.current) {
      skipAutoBottomRef.current = false;
      return undefined;
    }
    const raf = requestAnimationFrame(() => {
      const el = scrollRef.current;
      if (el && activeView === 'narration' && !trimmedQueryLow && activeFilter === 'all') {
        el.scrollTop = el.scrollHeight;
      }
    });
    return () => cancelAnimationFrame(raf);
  }, [isOpen, activeView, targetTurnNumber, targetTurnPulse, initialQuery, onConsumeTargetTurn, trimmedQueryLow, activeFilter]);

  const totalActions =
    activeView === 'outcomes'
      ? outcomeRows.length
      : historyRows.filter((r) => r.outcomeSummary).length;

  const filterChips = useMemo(() => {
    const base = [
      { id: 'all', label: t('history.filter_all', 'All'), count: filterCounts.all },
      { id: 'checks', label: t('history.filter_checks', 'Skill Checks'), count: filterCounts.checks },
      { id: 'crits', label: t('history.filter_crits', 'Crits'), count: filterCounts.crits },
      { id: 'failures', label: t('history.filter_failures', 'Failures'), count: filterCounts.failures },
    ];
    if (activeView === 'outcomes') {
      base.push({
        id: 'combat',
        label: t('history.filter_combat', 'Combat'),
        count: filterCounts.combat,
      });
    }
    return base;
  }, [activeView, filterCounts, t]);

  return (
    <AcrylicModal
      isOpen={isOpen}
      onClose={onClose}
      label={t('history.title', 'Turn History')}
      maxWidthClass="max-w-3xl"
    >
      {/* Header */}
      <div className="px-5 py-3.5 border-b border-fantasy-border/35 flex flex-wrap items-center justify-between gap-2.5 shrink-0">
        <div className="flex flex-wrap items-center gap-2 min-w-0">
          <History size={18} className="text-fantasy-accent shrink-0" />
          <h2 className="hk-display font-bold text-base sm:text-lg text-gray-50">
            {t('history.title', 'Turn History')}
          </h2>
          <span className="hk-chip tabular-nums shrink-0">
            {totalActions === 1
              ? t('scene.turns_count_one', { count: 1, defaultValue: '1 Turn' })
              : t('scene.turns_count_other', {
                  count: totalActions,
                  defaultValue: `${totalActions} Turns`,
                })}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-1.5 shrink-0">
          <div
            role="tablist"
            aria-label={t('history.title', 'Turn History')}
            className="inline-flex flex-wrap items-center rounded-lg border border-fantasy-border/35 bg-black/25 p-0.5 gap-0.5"
          >
            <button
              type="button"
              role="tab"
              aria-selected={activeView === 'outcomes'}
              onClick={() => setActiveView('outcomes')}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-semibold transition-colors cursor-pointer ${
                activeView === 'outcomes'
                  ? 'bg-fantasy-accent/25 text-fantasy-accent'
                  : 'text-gray-300 hover:text-gray-100'
              }`}
            >
              <ScrollText size={13} />
              <span>{t('history.tab_outcomes', 'Outcome Logs')}</span>
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeView === 'narration'}
              onClick={() => {
                setActiveView('narration');
                if (activeFilter === 'combat') setActiveFilter('all');
              }}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-semibold transition-colors cursor-pointer ${
                activeView === 'narration'
                  ? 'bg-fantasy-accent/25 text-fantasy-accent'
                  : 'text-gray-300 hover:text-gray-100'
              }`}
            >
              <BookOpen size={13} />
              <span>{t('history.tab_narration', 'Narration')}</span>
            </button>
          </div>
          {activeView === 'narration' && speechSupported && filteredRows.length > 0 && onPlayAllFromHistory && (
            speakingTurnId ? (
              <MotionButton
                onClick={() => onStopSpeech?.()}
                className="hk-btn hk-btn-ghost h-8 px-2.5 text-xs text-fantasy-accent border border-fantasy-accent/50"
                title={t('tts.stop_reading', 'Stop Reading')}
              >
                <Square size={11} className="fill-current" />
                <span className="hidden sm:inline">
                  {t('tts.stop_reading', 'Stop Reading')}
                </span>
              </MotionButton>
            ) : (
              <MotionButton
                onClick={() => onPlayAllFromHistory(filteredRows, 0)}
                className="hk-btn hk-btn-ghost h-8 px-2.5 text-xs"
                title={t('tts.play_from_here', 'Play All from Here')}
              >
                <PlayCircle size={13} className="text-fantasy-accent" />
                <span className="hidden sm:inline">
                  {t('tts.play_from_here', 'Play All from Here')}
                </span>
              </MotionButton>
            )
          )}
          {activeView === 'narration' && filteredRows.length > 1 && (
            <MotionButton
              onClick={jumpToLatest}
              className="hk-btn hk-btn-ghost h-8 px-2.5 text-xs"
              title={t('history.jump_latest', 'Jump to Latest')}
            >
              <ArrowDown size={13} />
              <span className="hidden sm:inline">
                {t('history.jump_latest', 'Jump to Latest')}
              </span>
            </MotionButton>
          )}
          <MotionButton
            onClick={onClose}
            className="hk-icon-btn h-8 min-w-8"
            aria-label={t('common.close', 'Close')}
            title={t('common.close', 'Close')}
          >
            <X size={18} />
          </MotionButton>
        </div>
      </div>

      {/* Filter Bar */}
      {(activeView === 'outcomes' ? outcomeRows.length > 0 : historyRows.length > 0) && (
        <div className="px-5 py-2.5 border-b border-fantasy-border/25 shrink-0 space-y-2">
          <div className="relative">
            <Search
              size={13}
              className="absolute left-2.5 top-1/2 -translate-y-1/2 text-gray-400 pointer-events-none"
              aria-hidden="true"
            />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={t(
                'history.search_placeholder',
                'Search turns, actions, or scenes...'
              )}
              aria-label={t(
                'history.search_placeholder',
                'Search turns, actions, or scenes...'
              )}
              className="hk-search-input pr-8"
            />
            {query && (
              <MotionButton
                onClick={() => setQuery('')}
                aria-label={t('common.close', 'Close')}
                className="hk-icon-btn h-6 min-w-6 w-6 p-0 absolute right-1 top-1/2 -translate-y-1/2"
              >
                <X size={13} />
              </MotionButton>
            )}
          </div>

          <div
            role="group"
            aria-label={t('history.filter_label', 'Filter history turns')}
            className="flex flex-wrap items-center gap-1.5"
          >
            {filterChips.map((chip) => {
              const active = activeFilter === chip.id;
              return (
                <button
                  key={chip.id}
                  type="button"
                  aria-pressed={active}
                  onClick={() => setActiveFilter(chip.id)}
                  className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full border text-[11px] font-semibold transition-colors cursor-pointer ${
                    active
                      ? 'bg-fantasy-accent/20 text-fantasy-accent border-fantasy-accent/60'
                      : 'bg-white/5 text-gray-300 border-fantasy-border/35 hover:text-gray-100 hover:border-fantasy-border'
                  }`}
                >
                  <span>{chip.label}</span>
                  <span className="font-mono text-[10px] opacity-80 tabular-nums">
                    {chip.count}
                  </span>
                </button>
              );
            })}
          </div>
        </div>
      )}

      {/* Scrollable Chronicle Body */}
      <div
        ref={scrollRef}
        className="flex-1 min-h-0 overflow-y-auto overscroll-contain [scrollbar-gutter:stable] custom-scrollbar px-5 sm:px-7 py-5"
      >
        <div className="max-w-[68ch] mx-auto">
          {activeView === 'outcomes' ? (
            outcomesLoading && filteredRows.length === 0 ? (
              <div className="py-16 text-center text-sm text-gray-400">
                {t('history.loading_outcomes', 'Loading campaign outcome logs...')}
              </div>
            ) : filteredRows.length === 0 ? (
              <div className="py-16 text-center text-sm text-gray-400 space-y-2">
                <ScrollText size={28} className="mx-auto opacity-40" />
                <p>
                  {outcomeRows.length > 0
                    ? t('history.no_filter_matches', 'No turns match the active search or filter.')
                    : t('history.no_outcomes', 'No past outcome logs recorded yet.')}
                </p>
              </div>
            ) : (
              <div className="space-y-3">
                {filteredRows.map(({ outcomeSummary }, rowIdx) => (
                  <div
                    key={`outcome-log-${outcomeSummary.turnNumber}-${rowIdx}`}
                    data-testid={`outcome-log-turn-${outcomeSummary.turnNumber}`}
                    className="rounded-xl border border-fantasy-border/30 bg-black/25 px-4 py-3 space-y-2"
                  >
                    {outcomeSummary.location && (
                      <div className="flex items-center gap-1 text-[10.5px] text-gray-400">
                        <MapPin size={11} className="text-fantasy-accent shrink-0" />
                        <span>{outcomeSummary.location}</span>
                      </div>
                    )}
                    <OutcomeDetailsBlock item={outcomeSummary} session={session} />
                  </div>
                ))}
              </div>
            )
          ) : filteredRows.length === 0 ? (
            <div className="py-16 text-center text-sm text-gray-400 space-y-2">
              <History size={28} className="mx-auto opacity-40" />
              <p>
                {historyRows.length > 0
                  ? t('history.no_filter_matches', 'No turns match the active search or filter.')
                  : t('history.no_turns', 'No past turns recorded yet.')}
              </p>
            </div>
          ) : (
            filteredRows.map(
              ({ idx, actionTurn, entry, prevTitle, isLast, imgUrl, outcomeSummary }, rowPos) => {
                const hasMechanics =
                  outcomeSummary &&
                  (outcomeSummary.xpGained > 0 ||
                    outcomeSummary.hpDelta !== 0 ||
                    outcomeSummary.mpDelta !== 0 ||
                    outcomeSummary.goldDelta !== 0 ||
                    outcomeSummary.itemsGained.length > 0);
                const theme = outcomeSummary
                  ? getOutcomeTierTheme(
                      outcomeSummary.checkTier,
                      outcomeSummary.tierLabel,
                      outcomeSummary.checkStat
                    )
                  : null;
                const turnKey = `hist-${session?.id ?? 's'}:${idx}`;
                const explicitTurn = entry?.turn_number ?? entry?.turn;
                const hasExplicitTurn =
                  explicitTurn !== null && explicitTurn !== undefined && explicitTurn !== '';
                const rowTurnNum =
                  outcomeSummary?.turnNumber ??
                  (hasExplicitTurn && Number.isFinite(Number(explicitTurn))
                    ? Number(explicitTurn)
                    : actionTurn);
                const isTargetHighlighted =
                  highlightedTurnNumber !== null && rowTurnNum === highlightedTurnNumber;

                return (
                  <div
                    key={idx}
                    ref={(el) => {
                      if (el) {
                        turnCardRefs.current[rowTurnNum] = el;
                      } else {
                        delete turnCardRefs.current[rowTurnNum];
                      }
                    }}
                    data-testid={`history-turn-${rowTurnNum}`}
                    className={`pb-4 rounded-xl transition-all ${
                      isTargetHighlighted ? 'ring-2 ring-fantasy-accent bg-fantasy-accent/5 p-2 -mx-2' : ''
                    }`}
                  >
                    <HistoryCard
                      entry={entry}
                      prevSceneTitle={prevTitle}
                      sceneImageUrl={imgUrl}
                      isLatest={isLast}
                      imageGenMode={session?.image_gen_enabled ?? 1}
                      onRerollImage={onRerollImage}
                      isRerollingImage={rerollingImage}
                      showPercentages={showPercentages}
                      rollRevealAnimation={false}
                      entityIndex={entityIndex}
                      proseEntityLinks={proseEntityLinks}
                      onEntityJump={wrappedEntityJump}
                      highlightQuery={trimmedQuery || jumpHighlightQuery}
                      speechSupported={speechSupported}
                      isSpeakingThisTurn={Boolean(speakingTurnId && speakingTurnId === turnKey)}
                      onToggleReadAloud={
                        onToggleReadAloudTurn ? () => onToggleReadAloudTurn(entry, turnKey) : null
                      }
                      onPlayAllFromHere={
                        onPlayAllFromHistory ? () => onPlayAllFromHistory(filteredRows, rowPos) : null
                      }
                    />
                    {hasMechanics && (
                      <div className="flex flex-wrap items-center gap-1.5 -mt-3 mb-4 pl-3.5 text-[10.5px] font-mono">
                        {theme && (
                          <span className="text-gray-400 mr-1">
                            #{outcomeSummary.turnNumber}
                          </span>
                        )}
                        {outcomeSummary.xpGained > 0 && (
                          <span className="hk-chip bg-amber-500/20 text-amber-300">
                            ✨ +{outcomeSummary.xpGained} EXP
                          </span>
                        )}
                        {outcomeSummary.hpDelta !== 0 && (
                          <span
                            className={`hk-chip tabular-nums ${
                              outcomeSummary.hpDelta > 0
                                ? 'bg-emerald-500/20 text-emerald-300'
                                : 'bg-red-500/20 text-red-300'
                            }`}
                          >
                            <Heart size={9} />
                            {outcomeSummary.hpDelta > 0
                              ? `+${outcomeSummary.hpDelta}`
                              : outcomeSummary.hpDelta}{' '}
                            HP
                          </span>
                        )}
                        {outcomeSummary.mpDelta !== 0 && (
                          <span className="hk-chip tabular-nums bg-blue-500/20 text-blue-300">
                            💧{' '}
                            {outcomeSummary.mpDelta > 0
                              ? `+${outcomeSummary.mpDelta}`
                              : outcomeSummary.mpDelta}{' '}
                            MP
                          </span>
                        )}
                        {outcomeSummary.goldDelta !== 0 && (
                          <span className="hk-chip tabular-nums bg-amber-500/20 text-amber-300">
                            <Coins size={9} />
                            {outcomeSummary.goldDelta > 0
                              ? `+${formatScenarioCurrency(outcomeSummary.goldDelta, effScenario)}`
                              : `-${formatScenarioCurrency(Math.abs(outcomeSummary.goldDelta), effScenario)}`}
                          </span>
                        )}
                        {outcomeSummary.itemsGained.map((it, iIdx) => (
                          <span
                            key={`hist-gain-${iIdx}`}
                            className="hk-chip bg-cyan-500/20 text-cyan-200"
                          >
                            <Gift size={9} /> +{it}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                );
              }
            )
          )}
        </div>
      </div>
    </AcrylicModal>
  );
};

export default TurnHistoryModal;

import { useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useStreamingSelector } from '../../context/StreamingContext';
import CombatInitiativeRail from './CombatInitiativeRail';
import CombatModifiersStrip from './CombatModifiersStrip';
import CombatReportCard from './CombatReportCard';
import HistoryCard, { formatNarrative } from './HistoryCard';
import LiveStreamingSection from './LiveStreamingSection';
import SceneImageCard from './SceneImageCard';
import {
  FlaskConical,
  Heart,
  History,
  PlayCircle,
  Skull,
  Sparkles,
  Square,
  Swords,
  Volume2,
} from 'lucide-react';
import EnemyTacticalCard, { localizeConsumableCue } from '../ActionPanel/EnemyTacticalCard';
import { enrichPredictedInitiative } from '../../utils/combatOrder';
import { ChevronDown, ChevronRight } from 'lucide-react';

function LevelUpBanner({ summary }) {
  const { t } = useTranslation();
  if (!summary || typeof summary !== 'object') return null;

  const fromLvl = Number(summary.from_level || 1);
  const toLvl = Number(summary.to_level || fromLvl + 1);
  const hpGain = Number(summary.hp_gain || 0);
  const mpGain = Number(summary.mp_gain || 0);
  const pointsGained = Number(summary.points_gained || 0);
  const unlockedBps = Array.isArray(summary.unlocked_breakpoints)
    ? summary.unlocked_breakpoints
    : [];
  const apexNewlyEligible = Boolean(summary.apex_newly_eligible);

  return (
    <div
      data-testid="level-up-banner"
      role="status"
      className="my-3 rounded-xl border border-amber-400/55 bg-gradient-to-r from-amber-950/60 via-amber-900/35 to-amber-950/60 px-3.5 py-2.5 text-xs text-amber-100 shadow-sm space-y-1.5"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 font-rpg font-bold text-amber-300 uppercase tracking-wider leading-snug">
          <Sparkles size={14} className="text-amber-300 shrink-0" aria-hidden="true" />
          <span>{t('feed.level_up_banner_title', 'Level Up!')}</span>
        </div>
        <span className="font-mono font-bold text-amber-200 px-2 py-0.5 rounded border border-amber-400/40 leading-snug">
          {t('feed.level_up_range', {
            from: fromLvl,
            to: toLvl,
            defaultValue: `Lv.${fromLvl} → Lv.${toLvl}`,
          })}
        </span>
      </div>

      <div className="flex flex-wrap items-center gap-1.5 font-mono text-[11px]">
        {hpGain > 0 && (
          <span className="px-2 py-0.5 rounded bg-emerald-950/65 border border-emerald-600/50 text-emerald-200 leading-snug">
            {t('feed.level_up_hp_gain', { hp: hpGain, defaultValue: `+${hpGain} Max HP` })}
          </span>
        )}
        {mpGain > 0 && (
          <span className="px-2 py-0.5 rounded bg-sky-950/65 border border-sky-600/50 text-sky-200 leading-snug">
            {t('feed.level_up_mp_gain', { mp: mpGain, defaultValue: `+${mpGain} Max MP` })}
          </span>
        )}
        {pointsGained > 0 && (
          <span className="px-2 py-0.5 rounded bg-amber-500/20 border border-amber-400/55 text-amber-200 font-bold leading-snug">
            {pointsGained === 1
              ? t('feed.level_up_points_one', {
                  count: pointsGained,
                  defaultValue: `+${pointsGained} Attribute Point`,
                })
              : t('feed.level_up_points_other', {
                  count: pointsGained,
                  defaultValue: `+${pointsGained} Attribute Points`,
                })}
          </span>
        )}
        {apexNewlyEligible && (
          <span className="px-2 py-0.5 rounded bg-gradient-to-r from-amber-500/35 to-yellow-500/35 border border-amber-300 text-amber-100 font-extrabold leading-snug">
            {t('feed.level_up_apex_eligible', 'Tier-11 Apex Available!')}
          </span>
        )}
      </div>

      {unlockedBps.length > 0 && (
        <div className="flex flex-wrap gap-1.5 pt-0.5">
          {unlockedBps.map((bp, bIdx) => {
            const bpTitle = bp?.id
              ? t(`attr.breakpoint.${bp.id}.title`, bp.title || bp.id)
              : bp?.title || '';
            return (
              <span
                key={bp?.id || bIdx}
                className="px-2 py-0.5 rounded bg-indigo-950/65 border border-indigo-500/55 text-indigo-100 text-[11px] font-semibold leading-snug break-words"
              >
                {t('feed.level_up_breakpoint_unlocked', {
                  title: bpTitle,
                  defaultValue: `Unlocked: ${bpTitle}`,
                })}
              </span>
            );
          })}
        </div>
      )}
    </div>
  );
}

const StoryFeed = ({
  history,
  currentScene,
  isStreaming = undefined,
  isThinking = undefined,
  cancellingTurn = false,
  streamingNarrative = undefined,
  streamingState = undefined,
  selectedCombatTarget,
  onSelectCombatTarget,
  showEnemyHp = true,
  showEnemyIntent = true,
  readingMode = 'continuous',
  onOpenHistory = null,
  processing,
  pendingAction,
  onCancelTurn = null,
  onRerollImage = null,
  rerollingImage = false,
  showPercentages = true,
  rollRevealAnimation = true,
  entityIndex = null,
  proseEntityLinks = true,
  onEntityJump = null,
  speakingTurnId = null,
  speechSupported = false,
  onToggleReadAloudTurn = null,
  onPlayAllFromStory = null,
  onStopSpeech = null,
  combatPreviewPriority = 0,
  showCompactCombatStrip = true,
  compactCombatMode = false,
}) => {
  const { t } = useTranslation();
  const scrollContainerRef = useRef(null);
  const latestTurnRef = useRef(null);
  const shouldStickToBottomRef = useRef(true);
  const prevSessionIdRef = useRef(currentScene?.id);
  const prevProcessingRef = useRef(Boolean(processing));
  const hasInitialScrolledRef = useRef(false);
  const [compactInspectOpen, setCompactInspectOpen] = useState(false);

  const histList = Array.isArray(history) ? history : [];
  const seenHistCountRef = useRef(histList.length);
  const seenRollSessionIdRef = useRef(currentScene?.id);
  const [newlyArrivedIdx, setNewlyArrivedIdx] = useState(-1);

  useEffect(() => {
    if (seenRollSessionIdRef.current !== currentScene?.id) {
      seenRollSessionIdRef.current = currentScene?.id;
      seenHistCountRef.current = histList.length;
      setNewlyArrivedIdx(-1);
      return;
    }
    if (histList.length > seenHistCountRef.current) {
      setNewlyArrivedIdx(histList.length - 1);
    }
    seenHistCountRef.current = histList.length;
  }, [currentScene?.id, histList.length]);
  const lastHist = histList.length > 0 ? histList[histList.length - 1] : null;
  const lastHistNextNar = (
    lastHist?.next_narrative ||
    lastHist?.outcome_narrative ||
    (lastHist?.type === 'scene' ? lastHist?.narrative : '') ||
    ''
  ).trim();
  const currentNar = (currentScene?.narrative || '').trim();
  const isCurrentSceneAlreadyInHistory = Boolean(
    currentNar &&
      ((lastHistNextNar && lastHistNextNar === currentNar) ||
        (lastHist?.outcome_narrative &&
          String(lastHist.outcome_narrative).trim() === currentNar))
  );
  const isSceneOnly = readingMode === 'scene';
  const priorTurnCount = isSceneOnly ? Math.max(0, histList.length - 1) : 0;
  const visibleEntries =
    isSceneOnly && histList.length > 0
      ? [{ entry: histList[histList.length - 1], idx: histList.length - 1 }]
      : histList.map((entry, idx) => ({ entry, idx }));
  const storeIsStreaming = useStreamingSelector((s) => s.isStreaming);
  const effectiveIsStreaming =
    isStreaming !== undefined ? Boolean(isStreaming) : storeIsStreaming;
  const isProcessingOrStreaming = Boolean(processing || effectiveIsStreaming);

  const handleScroll = () => {
    const el = scrollContainerRef.current;
    if (!el) return;
    const distanceFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight;
    shouldStickToBottomRef.current = distanceFromBottom < 120;
  };

  // Scroll to the latest turn on mount, session switch, new turn arrival, or processing banner
  useEffect(() => {
    const isInstant =
      !hasInitialScrolledRef.current ||
      prevSessionIdRef.current !== currentScene?.id;
    const startedProcessing = Boolean(processing) && !prevProcessingRef.current;
    prevSessionIdRef.current = currentScene?.id;
    prevProcessingRef.current = Boolean(processing);
    hasInitialScrolledRef.current = true;

    if (isInstant || startedProcessing) {
      shouldStickToBottomRef.current = true;
    } else if (!shouldStickToBottomRef.current) {
      return undefined;
    }

    const rafId = requestAnimationFrame(() => {
      const el = scrollContainerRef.current;
      if (!el) return;
      let targetTop;
      if (processing || !latestTurnRef.current) {
        targetTop = el.scrollHeight;
      } else {
        const elRect = el.getBoundingClientRect();
        const latestRect = latestTurnRef.current.getBoundingClientRect();
        if (latestRect.height > el.clientHeight - 32) {
          targetTop = Math.max(0, el.scrollTop + (latestRect.top - elRect.top) - 20);
        } else {
          targetTop = el.scrollHeight;
        }
      }
      if (isInstant) {
        el.scrollTop = targetTop;
      } else {
        el.scrollTo({ top: targetTop, behavior: 'smooth' });
      }
    });

    return () => cancelAnimationFrame(rafId);
  }, [currentScene?.id, histList.length, currentNar, processing, readingMode]);

  const rawMonsters = useMemo(
    () => currentScene?.nearby_enemies || currentScene?.monsters || [],
    [currentScene?.nearby_enemies, currentScene?.monsters]
  );
  const activeMonsters = useMemo(
    () => (Array.isArray(rawMonsters) ? rawMonsters.filter((m) => m && m.name) : []),
    [rawMonsters]
  );
  const conversationLock = currentScene?.conversation_lock;

  const interludeContext = useMemo(() => {
    const compList = Array.isArray(currentScene?.party_npcs)
      ? currentScene.party_npcs
      : [];
    const firstComp = compList[0];
    const compName =
      typeof firstComp === 'string'
        ? firstComp
        : firstComp?.name || firstComp?.npc_name || '';
    const weatherRaw =
      currentScene?.weather?.active?.archetype ||
      currentScene?.weather?.active?.label ||
      currentScene?.weather?.active?.condition ||
      currentScene?.weather?.archetype ||
      currentScene?.weather?.label ||
      currentScene?.weather?.condition ||
      currentScene?.weather_condition ||
      '';
    return {
      inCombat: activeMonsters.some((m) => Number(m?.hp ?? 1) > 0),
      inStealth: Boolean(currentScene?.stealth_state?.is_hidden || currentScene?.stealth_state?.active),
      dialoguePartner: conversationLock || '',
      companionName: compName,
      weather: weatherRaw,
      location: currentScene?.current_location || '',
      scenario: currentScene?.scenario || '',
    };
  }, [
    activeMonsters,
    conversationLock,
    currentScene?.current_location,
    currentScene?.party_npcs,
    currentScene?.scenario,
    currentScene?.stealth_state?.active,
    currentScene?.stealth_state?.is_hidden,
    currentScene?.weather?.active?.archetype,
    currentScene?.weather?.active?.condition,
    currentScene?.weather?.active?.label,
    currentScene?.weather?.archetype,
    currentScene?.weather?.condition,
    currentScene?.weather?.label,
    currentScene?.weather_condition,
  ]);

  const enrichedPredictedOrder = useMemo(
    () => enrichPredictedInitiative(currentScene, rawMonsters),
    [currentScene, rawMonsters]
  );

  const activeModifierChips = currentScene?.combat_context?.modifier_chips || [];
  const hasModifierChips = Array.isArray(activeModifierChips) && activeModifierChips.length > 0;
  const compactActiveMonsters = activeMonsters.filter((m) => Number(m.hp ?? 1) > 0);
  const compactTargetObj =
    compactActiveMonsters.find((m) => m.name === selectedCombatTarget) ||
    compactActiveMonsters[0] ||
    null;

  return (
    <div className="flex flex-col flex-auto min-h-0 max-h-full w-full min-w-0 relative z-10">
      {/* Desktop Right-Rail Mode: keep StoryFeed pure prose (show only battlefield modifier chips if active) */}
      {!showCompactCombatStrip && activeMonsters.length > 0 && hasModifierChips && (
        <div className="shrink-0 border-b border-fantasy-border/25 px-5 py-1.5">
          <div className="max-w-[70ch] mx-auto">
            <CombatModifiersStrip
              modifierChips={activeModifierChips}
              showPercentages={showPercentages}
            />
          </div>
        </div>
      )}

      {/* Compact Zen / Mobile Single-Row Fallback Strip */}
      {showCompactCombatStrip && compactCombatMode && activeMonsters.length > 0 && (
        <div
          data-testid="compact-combat-strip"
          className="shrink-0 max-h-[min(14rem,36dvh)] overflow-y-auto overscroll-contain custom-scrollbar border-b border-fantasy-border/25 px-4 py-2 space-y-1.5"
        >
          <div className="max-w-[70ch] mx-auto space-y-1.5">
            <div className="flex flex-wrap items-center justify-between gap-1.5">
              <div className="flex flex-wrap items-center gap-1.5 min-w-0">
                {compactActiveMonsters.map((monster, idx) => {
                  const maxHp = Math.max(1, Number(monster.max_hp || monster.hp || 100));
                  const hp = Math.max(0, Number(monster.hp ?? maxHp));
                  const isSel = compactTargetObj?.name === monster.name;
                  return (
                    <button
                      key={`${monster.name}-${idx}`}
                      type="button"
                      aria-pressed={isSel}
                      onClick={() => onSelectCombatTarget?.(monster.name)}
                      className={`px-2 py-0.5 rounded-full border text-xs inline-flex items-center gap-1.5 transition-colors ${
                        isSel
                          ? 'border-amber-400/70 bg-amber-500/20 text-amber-100 font-semibold'
                          : 'border-fantasy-border/45 text-gray-200 hover:border-amber-400/50'
                      }`}
                    >
                      <span>{isSel ? `▶ #${idx + 1}` : `#${idx + 1}`} {monster.name}</span>
                      {showEnemyHp && (
                        <span className="font-mono text-[11px] tabular-nums text-gray-200">
                          {hp}/{maxHp}
                        </span>
                      )}
                    </button>
                  );
                })}
              </div>
              {compactTargetObj && (
                <button
                  type="button"
                  aria-expanded={compactInspectOpen}
                  onClick={() => setCompactInspectOpen((prev) => !prev)}
                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md border border-fantasy-border/45 hover:border-amber-400/60 text-xs text-gray-200 shrink-0"
                >
                  <span>
                    {compactInspectOpen
                      ? t('combat.hide_short', 'Hide')
                      : t('combat.inspect_short', 'Inspect')}
                  </span>
                  {compactInspectOpen ? <ChevronDown size={12} /> : <ChevronRight size={12} />}
                </button>
              )}
            </div>

            {compactInspectOpen && compactTargetObj && (
              <div className="pt-1.5 border-t border-fantasy-border/20 space-y-2">
                {(compactTargetObj.stability != null ||
                  compactTargetObj.is_breached ||
                  compactTargetObj.is_staggered) && (
                  <div className="flex flex-wrap items-center gap-1.5 text-[11px] font-mono">
                    {compactTargetObj.stability != null && (
                      <span className="hk-chip bg-amber-950/50 text-amber-200 border border-amber-500/40 tabular-nums">
                        {t('combat.stability_label', 'Poise')}: {Math.max(0, Number(compactTargetObj.stability))}
                        {compactTargetObj.max_stability != null
                          ? `/${Math.max(1, Number(compactTargetObj.max_stability))}`
                          : ''}
                      </span>
                    )}
                    {compactTargetObj.is_breached && (
                      <span className="hk-chip bg-red-950/60 text-red-200 border border-red-500/50 font-semibold uppercase">
                        {t('combat.breached_badge', 'Breached')}
                      </span>
                    )}
                    {compactTargetObj.is_staggered && (
                      <span className="hk-chip bg-amber-950/60 text-amber-200 border border-amber-400/50 font-semibold uppercase">
                        {t('combat.staggered_badge', 'Staggered')}
                      </span>
                    )}
                  </div>
                )}
                <EnemyTacticalCard
                  enemy={compactTargetObj}
                  scenario={currentScene?.scenario}
                  showEnemyIntent={showEnemyIntent}
                  flat
                  defaultExpanded
                  hideToggle
                />
                <CombatInitiativeRail
                  predictedOrder={enrichedPredictedOrder}
                  previewPriority={combatPreviewPriority}
                  showEnemyIntent={showEnemyIntent}
                  showPercentages={showPercentages}
                  showEnemyHp={showEnemyHp}
                />
              </div>
            )}

            {hasModifierChips && (
              <CombatModifiersStrip
                modifierChips={activeModifierChips}
                showPercentages={showPercentages}
              />
            )}
          </div>
        </div>
      )}

      {/* Standalone Combat Hostiles Strip (legacy default for isolated StoryFeed mounts) */}
      {showCompactCombatStrip && !compactCombatMode && activeMonsters.length > 0 && (
        <div className="shrink-0 border-b border-red-500/30 bg-red-950/20 px-4 sm:px-6 py-2.5 max-h-[34%] overflow-y-auto overscroll-contain custom-scrollbar">
          <div className="max-w-[70ch] mx-auto space-y-2">
            <div className="flex items-center justify-between gap-2 flex-wrap">
              <div className="flex items-center gap-2 text-red-300 font-rpg font-bold text-xs sm:text-sm uppercase tracking-wider">
                <Swords size={15} className="text-red-400 animate-pulse" />
                <span>
                  {activeMonsters.filter((m) => (m.hp ?? 1) > 0).length === 1
                    ? t('combat.enemy_singular', 'Enemy')
                    : t('combat.enemies_plural', 'Enemies')}
                </span>
              </div>
              <div className="flex items-center gap-1.5 flex-wrap">
                {currentScene?.construct_status && (
                  <span className="hk-chip bg-cyan-500/20 text-cyan-200 font-mono text-[11px]">
                    🤖{' '}
                    {t('awakened.construct_active', {
                      name: currentScene.construct_status.name,
                      hp: currentScene.construct_status.hp,
                      max_hp: currentScene.construct_status.max_hp,
                      defaultValue: `Construct: ${currentScene.construct_status.name} (${currentScene.construct_status.hp}/${currentScene.construct_status.max_hp} HP)`,
                    })}
                    {currentScene.construct_status.windup_skill
                      ? ` • ⚙️ ${currentScene.construct_status.windup_skill}`
                      : ''}
                  </span>
                )}
                <span className="hk-chip bg-red-500/25 text-red-200 font-mono text-[11px]">
                  {t('feed.hostiles_active', {
                    active: activeMonsters.filter((m) => (m.hp ?? 1) > 0)
                      .length,
                    total: activeMonsters.length,
                    defaultValue: `${
                      activeMonsters.filter((m) => (m.hp ?? 1) > 0).length
                    } / ${activeMonsters.length} Hostiles Active`,
                  })}
                </span>
              </div>
            </div>

            <CombatInitiativeRail
              predictedOrder={enrichedPredictedOrder}
              previewPriority={combatPreviewPriority}
              showEnemyIntent={showEnemyIntent}
              showPercentages={showPercentages}
              showEnemyHp={showEnemyHp}
            />
            <CombatModifiersStrip
              modifierChips={activeModifierChips}
              showPercentages={showPercentages}
            />

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-4 gap-y-2 divide-y sm:divide-y-0 divide-red-500/20">
              {activeMonsters.map((monster, mIdx) => {
                const maxHp = Math.max(
                  1,
                  Number(monster.max_hp || monster.hp || 100)
                );
                const hp = Math.max(
                  0,
                  Number(monster.hp !== undefined ? monster.hp : maxHp)
                );
                const pct = Math.min(100, Math.round((hp / maxHp) * 100));
                const isDefeated = hp <= 0;
                const isSelectedTarget =
                  !isDefeated && selectedCombatTarget === monster.name;
                const statuses = Array.isArray(monster.status_effects)
                  ? monster.status_effects
                  : [];
                const speciesLabel = String(monster.species_label || '').trim();
                const roleLabel = String(monster.role_label || '').trim();
                const affixesText = Array.isArray(monster.localized_affixes)
                  ? monster.localized_affixes
                      .map((a) => String(a || '').trim())
                      .filter(Boolean)
                      .join(', ')
                  : '';
                const compactSubtitle = [speciesLabel, roleLabel, affixesText]
                  .filter(Boolean)
                  .join(' · ');
                const consumableCues = Array.isArray(monster.carried_consumable_cues)
                  ? monster.carried_consumable_cues
                      .map((c) => localizeConsumableCue(t, c))
                      .filter(Boolean)
                  : [];

                return (
                  <div
                    key={`${monster.name}-${mIdx}`}
                    onClick={() => {
                      if (!isDefeated && onSelectCombatTarget) {
                        onSelectCombatTarget(monster.name);
                      }
                    }}
                    className={`py-2 px-2.5 rounded-lg transition-all ${
                      isDefeated
                        ? 'opacity-45'
                        : isSelectedTarget
                          ? 'bg-red-500/15 ring-1 ring-amber-400/70 cursor-pointer'
                          : 'hover:bg-red-500/10 cursor-pointer'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2 mb-1">
                      <div className="flex items-center gap-1.5 min-w-0 flex-wrap">
                        <Skull
                          size={13}
                          className={
                            isDefeated
                              ? 'text-gray-400 shrink-0'
                              : isSelectedTarget
                                ? 'text-amber-400 shrink-0'
                                : 'text-red-400 shrink-0'
                          }
                        />
                        <span
                          title={monster.name}
                          className={`text-xs font-bold truncate ${
                            isDefeated
                              ? 'line-through text-gray-400'
                              : 'text-gray-100'
                          }`}
                        >
                          {monster.name}
                        </span>
                        {isSelectedTarget && (
                          <span className="hk-chip bg-amber-500/25 text-amber-200 text-[11px] font-bold uppercase shrink-0">
                            🎯 {t('feed.target', 'Target')}
                          </span>
                        )}
                        {!isDefeated && monster.aggro_target_name && (
                          <span
                            className={`hk-chip text-[11px] font-bold shrink-0 ${
                              monster.aggro_mode === 'taunted'
                                ? 'bg-amber-500/20 text-amber-200'
                                : 'bg-rose-500/20 text-rose-200'
                            }`}
                          >
                            {monster.aggro_mode === 'taunted'
                              ? `🔒 ${t('combat.taunted_label', 'Taunted')}: ${monster.aggro_target_name}`
                              : `🎯 ${t('combat.aggro_label', 'Aggro')}: ${monster.aggro_target_name}`}
                          </span>
                        )}
                      </div>
                      <div className="flex items-center gap-1.5 shrink-0">
                        {!isDefeated && monster.threat_gap_tier && (
                          <span
                            data-testid="story-threat-gap-badge"
                            className={`px-1.5 py-0.5 rounded border text-[11px] font-bold uppercase tracking-wider leading-none ${
                              monster.threat_gap_tier === 'overwhelming'
                                ? 'bg-rose-950/85 border-rose-500/80 text-rose-200'
                                : 'bg-amber-950/85 border-amber-500/75 text-amber-200'
                            }`}
                          >
                            {monster.threat_gap_tier === 'overwhelming'
                              ? t('combat.threat_gap_overwhelming', 'Overwhelming')
                              : t('combat.threat_gap_formidable', 'Formidable')}
                          </span>
                        )}
                        <span className="text-[11px] font-mono tabular-nums text-red-300 shrink-0">
                          Lv.{monster.level || 1}
                        </span>
                      </div>
                    </div>

                    {(compactSubtitle || (!isDefeated && consumableCues.length > 0)) && (
                      <div className="flex flex-wrap items-center justify-between gap-1.5 mb-1">
                        {compactSubtitle && (
                          <span
                            data-testid="story-enemy-compact-subtitle"
                            className="text-[11px] text-gray-300 leading-snug break-words"
                          >
                            {compactSubtitle}
                          </span>
                        )}
                        {!isDefeated && consumableCues.length > 0 && (
                          <span
                            data-testid="story-enemy-consumable-pill"
                            title={consumableCues.join(', ')}
                            className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-emerald-950/65 border border-emerald-600/55 text-emerald-200 text-[11px] font-mono font-semibold leading-snug"
                          >
                            <FlaskConical size={10} className="text-emerald-300 shrink-0" aria-hidden="true" />
                            <span>
                              {t(
                                consumableCues.length === 1
                                  ? 'combat.tactical_card.consumable_pill'
                                  : 'combat.tactical_card.consumable_pill_plural',
                                {
                                  count: consumableCues.length,
                                  defaultValue: `${consumableCues.length} ${consumableCues.length === 1 ? 'Item' : 'Items'}`,
                                }
                              )}
                            </span>
                          </span>
                        )}
                      </div>
                    )}

                    {showEnemyHp && (
                      <div className="space-y-0.5">
                        <div className="flex justify-between items-center text-[11px] font-mono">
                          <span className="text-red-300 flex items-center gap-1">
                            <Heart size={10} className="text-red-400" /> HP
                          </span>
                          <span className="text-gray-300 font-semibold tabular-nums">
                            {hp} / {maxHp} ({pct}%)
                          </span>
                        </div>
                        <div className="h-1.5 w-full bg-gray-500/25 rounded-full overflow-hidden">
                          <div
                            className={`h-full transition-all duration-500 ${
                              pct > 50
                                ? 'bg-red-500'
                                : pct > 25
                                  ? 'bg-amber-500'
                                  : 'bg-rose-600'
                            }`}
                            style={{ width: `${pct}%` }}
                          />
                        </div>
                      </div>
                    )}

                    {showEnemyIntent &&
                      !isDefeated &&
                      monster.telegraphed_skill &&
                      typeof monster.telegraphed_skill === 'object' &&
                      (() => {
                        const skillLabel =
                          monster.telegraphed_skill.skill_name ||
                          monster.telegraphed_skill.telegraphed_label ||
                          monster.telegraphed_skill.name ||
                          'Signature Attack';
                        const staggerPct = Math.max(
                          0,
                          Math.min(100, Number(monster.stagger_pct || 0))
                        );
                        const isBreaking = staggerPct >= 65;
                        const staggerLabel = isBreaking
                          ? t('combat.stagger_breaking', 'Breaking!')
                          : t('combat.stagger_label', 'Stagger');
                        return (
                          <div className="mt-1.5 pl-2 border-l-2 border-amber-400/75 space-y-1">
                            <div className="flex flex-wrap items-center justify-between gap-x-2 gap-y-0.5 text-[11px] font-mono">
                              <span className="font-bold text-amber-200 min-w-0 break-words leading-snug">
                                ⚠️ {t('combat.charging_skill', 'CHARGING')}:{' '}
                                {skillLabel}
                              </span>
                              <span
                                className={`font-bold tabular-nums shrink-0 ${
                                  isBreaking
                                    ? 'text-rose-300 motion-safe:animate-pulse'
                                    : 'text-amber-300'
                                }`}
                              >
                                {staggerLabel} ({staggerPct}%)
                              </span>
                            </div>
                            <div
                              role="progressbar"
                              aria-label={`${t(
                                'combat.stagger_label',
                                'Stagger'
                              )} — ${skillLabel}`}
                              aria-valuemin={0}
                              aria-valuemax={100}
                              aria-valuenow={staggerPct}
                              className="h-1 w-full bg-gray-500/25 rounded-full overflow-hidden"
                            >
                              <div
                                className={`h-full transition-all duration-500 ${
                                  isBreaking ? 'bg-rose-500' : 'bg-amber-400'
                                }`}
                                style={{ width: `${staggerPct}%` }}
                              />
                            </div>
                          </div>
                        );
                      })()}

                    {Number(monster.max_stability || 0) > 0 &&
                      !isDefeated &&
                      (() => {
                        const maxStab = Math.max(
                          1,
                          Number(monster.max_stability)
                        );
                        const curStab = Math.max(
                          0,
                          Number(monster.stability ?? maxStab)
                        );
                        const stabPct = Math.min(
                          100,
                          Math.round((curStab / maxStab) * 100)
                        );
                        const isBreached = Boolean(monster.is_breached);
                        const breachTurns = Number(
                          monster.breached_turns_left || 1
                        );
                        const weakList = Array.isArray(
                          monster.display_weaknesses
                        )
                          ? monster.display_weaknesses
                          : Array.isArray(monster.revealed_weaknesses)
                            ? monster.revealed_weaknesses
                            : Array.isArray(monster.weaknesses)
                              ? monster.weaknesses
                              : [];
                        return (
                          <div className="mt-1.5 pt-1 border-t border-red-500/25 space-y-1">
                            {isBreached ? (
                              <div className="px-2 py-0.5 rounded bg-fuchsia-500/20 text-fuchsia-200 text-[11px] font-mono font-bold uppercase tracking-wider text-center animate-pulse">
                                💥{' '}
                                {t('awakened.breached_badge', {
                                  turns: breachTurns,
                                  defaultValue: `ANOMALY BREACHED! [${breachTurns}T]`,
                                })}
                              </div>
                            ) : (
                              <div className="space-y-0.5">
                                <div className="flex justify-between items-center text-[11px] font-mono">
                                  <span className="text-cyan-300">
                                    💠 {t('awakened.stability_label', 'Poise')}
                                  </span>
                                  <span className="text-cyan-100 font-semibold tabular-nums">
                                    {curStab} / {maxStab}
                                  </span>
                                </div>
                                <div className="h-1 w-full bg-gray-500/25 rounded-full overflow-hidden">
                                  <div
                                    className="h-full bg-cyan-400 transition-all duration-500"
                                    style={{ width: `${stabPct}%` }}
                                  />
                                </div>
                              </div>
                            )}
                            {weakList.length > 0 && (
                              <div className="flex items-center gap-1 flex-wrap">
                                <span className="text-[11px] font-mono uppercase text-gray-300">
                                  {t('awakened.weakness_label', 'Weak')}:
                                </span>
                                {weakList.map((wk, wIdx) => (
                                  <span
                                    key={`${wk}-${wIdx}`}
                                    className={`text-[11px] font-mono font-bold uppercase px-1.5 py-0.5 rounded ${
                                      wk === '?'
                                        ? 'bg-purple-500/25 text-purple-200'
                                        : 'bg-cyan-500/20 text-cyan-200'
                                    }`}
                                  >
                                    {wk}
                                  </span>
                                ))}
                              </div>
                            )}
                            {monster.tether_vessel_name && (
                              <div
                                className={`text-[11px] font-mono font-semibold ${
                                  monster.tether_sealed
                                    ? 'text-emerald-300'
                                    : 'text-amber-300'
                                }`}
                              >
                                {monster.tether_sealed
                                  ? `⛓️ ${t('codex.tether_sealed', 'Tether Sealed')}`
                                  : `🏺 ${t('codex.bound_vessel', 'Bound Vessel')}: ${monster.tether_vessel_name}`}
                              </div>
                            )}
                          </div>
                        );
                      })()}

                    {statuses.length > 0 && (
                      <div className="flex flex-wrap gap-1 mt-1.5">
                        {statuses.map((st, sIdx) => {
                          const isObj = typeof st === 'object' && st !== null;
                          const baseName = isObj
                            ? st.name || 'Condition'
                            : String(st || 'Condition');
                          const stacks = isObj
                            ? Math.max(
                                1,
                                Number(st.intensity_stacks || st.stacks || 1)
                              )
                            : 1;
                          const remDur = isObj
                            ? Number(st.remaining_duration ?? st.duration ?? 0)
                            : 0;
                          const durUnit =
                            isObj && st.duration_type === 'minutes' ? 'm' : 't';
                          return (
                            <span
                              key={sIdx}
                              className="hk-chip bg-amber-500/20 text-amber-200 font-mono text-[11px]"
                            >
                              {baseName}
                              {stacks > 1 ? ` x${stacks}` : ''}
                              {remDur > 0 ? ` (${remDur}${durUnit})` : ''}
                            </span>
                          );
                        })}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      )}

      {/* Scrollable Prose Region */}
      <div
        ref={scrollContainerRef}
        onScroll={handleScroll}
        className="flex-auto min-h-0 overflow-y-auto overscroll-contain [scrollbar-gutter:stable] custom-scrollbar px-5 sm:px-7 py-5"
      >
        <div className="max-w-[70ch] mx-auto relative">
          {((priorTurnCount > 0 && onOpenHistory) || (speechSupported && visibleEntries.length > 0 && onPlayAllFromStory)) && (
            <div className="mb-3 flex flex-wrap items-center justify-center gap-2">
              {priorTurnCount > 0 && onOpenHistory && (
                <button
                  type="button"
                  onClick={onOpenHistory}
                  className="hk-chip inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-gray-500/15 hover:bg-fantasy-accent/15 border border-fantasy-border/40 hover:border-fantasy-accent/50 text-xs text-gray-300 hover:text-fantasy-accent transition-colors cursor-pointer"
                >
                  <History size={12} />
                  <span>
                    {t('history.view_earlier', {
                      count: priorTurnCount,
                      defaultValue: `View Turn History (${priorTurnCount} earlier)`,
                    })}
                  </span>
                </button>
              )}
              {speechSupported && visibleEntries.length > 0 && onPlayAllFromStory && (
                speakingTurnId ? (
                  <button
                    type="button"
                    onClick={() => onStopSpeech?.()}
                    className="hk-chip inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-fantasy-accent/20 border border-fantasy-accent/60 text-xs text-fantasy-accent transition-colors cursor-pointer"
                  >
                    <Square size={10} className="fill-current" />
                    <span>{t('tts.stop_reading', 'Stop Reading')}</span>
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={() => onPlayAllFromStory(visibleEntries, 0)}
                    className="hk-chip inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-gray-500/15 hover:bg-fantasy-accent/15 border border-fantasy-border/40 hover:border-fantasy-accent/50 text-xs text-gray-300 hover:text-fantasy-accent transition-colors cursor-pointer"
                  >
                    <PlayCircle size={12} />
                    <span>{t('tts.play_from_here', 'Play All from Here')}</span>
                  </button>
                )
              )}
            </div>
          )}

          {/* Render visible history entry(s) */}
          {visibleEntries.map(({ entry, idx }) => {
            const prevTitle =
              idx > 0
                ? histList[idx - 1]?.scene_title ||
                  histList[idx - 1]?.outcome?.scene_title ||
                  ''
                : '';
            const isLast = idx === histList.length - 1;
            const imgUrl =
              entry?.scene_image_url ||
              (isLast && isCurrentSceneAlreadyInHistory
                ? currentScene?.scene_image_url
                : null);
            const isLatestBlock =
              isLast &&
              !isProcessingOrStreaming &&
              (!currentNar || isCurrentSceneAlreadyInHistory);
            const isOffscreenCandidate = idx < histList.length - 3;
            const turnKey = `feed-${currentScene?.id ?? 's'}:${idx}`;
            return (
              <div
                key={idx}
                ref={isLatestBlock ? latestTurnRef : undefined}
                className={isOffscreenCandidate ? 'hk-history-card-offscreen' : undefined}
              >
                <HistoryCard
                  entry={entry}
                  prevSceneTitle={prevTitle}
                  sceneImageUrl={imgUrl}
                  isLatest={isLast}
                  imageGenMode={currentScene?.image_gen_enabled ?? 1}
                  onRerollImage={onRerollImage}
                  isRerollingImage={rerollingImage}
                  showPercentages={showPercentages}
                  rollRevealAnimation={rollRevealAnimation}
                  animateRollReveal={idx === newlyArrivedIdx}
                  entityIndex={entityIndex}
                  proseEntityLinks={proseEntityLinks}
                  onEntityJump={onEntityJump}
                  speechSupported={speechSupported}
                  isSpeakingThisTurn={Boolean(speakingTurnId && speakingTurnId === turnKey)}
                  onToggleReadAloud={
                    onToggleReadAloudTurn ? () => onToggleReadAloudTurn(entry, turnKey) : null
                  }
                />
                {(entry?.level_up_summary || entry?.outcome?.level_up_summary) && (
                  <LevelUpBanner
                    summary={entry?.level_up_summary || entry?.outcome?.level_up_summary}
                  />
                )}
                {(entry?.combat_report || entry?.outcome?.combat_report) && (
                  <CombatReportCard
                    report={entry.combat_report || entry.outcome.combat_report}
                    isLatest={isLast}
                    scenario={currentScene?.scenario}
                    showPercentages={showPercentages}
                  />
                )}
              </div>
            );
          })}

          {/* Active opening/unsynced scene narrative */}
          {currentScene && currentNar && !isCurrentSceneAlreadyInHistory && (
            <div
              ref={!isProcessingOrStreaming ? latestTurnRef : undefined}
              className="mb-6 md:mb-8"
            >
              <div className="hk-scene-title flex items-center justify-between gap-2 mb-3 md:mb-4 pb-2">
                <h2 className="font-rpg text-xl md:text-2xl text-fantasy-accent min-w-0">
                  {currentScene.scene_title || 'Adventure'}
                </h2>
                {speechSupported && onToggleReadAloudTurn && (
                  <button
                    type="button"
                    onClick={() =>
                      onToggleReadAloudTurn(
                        { type: 'scene', narrative: currentNar },
                        `feed-open-${currentScene?.id ?? 's'}`
                      )
                    }
                    aria-label={
                      speakingTurnId === `feed-open-${currentScene?.id ?? 's'}`
                        ? t('tts.stop_turn', 'Stop Reading')
                        : t('tts.read_turn', 'Read Aloud')
                    }
                    aria-pressed={speakingTurnId === `feed-open-${currentScene?.id ?? 's'}`}
                    className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full border text-[11px] font-semibold transition-colors cursor-pointer shrink-0 ${
                      speakingTurnId === `feed-open-${currentScene?.id ?? 's'}`
                        ? 'bg-fantasy-accent/25 text-fantasy-accent border-fantasy-accent/60'
                        : 'bg-white/5 text-gray-300 border-white/10 hover:text-fantasy-accent hover:border-fantasy-accent/40'
                    }`}
                  >
                    {speakingTurnId === `feed-open-${currentScene?.id ?? 's'}` ? (
                      <Square size={10} className="fill-current" />
                    ) : (
                      <Volume2 size={11} />
                    )}
                    <span className="hidden sm:inline">
                      {speakingTurnId === `feed-open-${currentScene?.id ?? 's'}`
                        ? t('tts.stop_short', 'Stop')
                        : t('tts.listen_short', 'Listen')}
                    </span>
                  </button>
                )}
              </div>
              <SceneImageCard
                imageUrl={currentScene.scene_image_url}
                title={currentScene.scene_title}
                isLatest={true}
                imageGenMode={currentScene?.image_gen_enabled ?? 1}
                onReroll={onRerollImage}
                isRerolling={rerollingImage}
              />
              <div className="text-gray-100 font-serif text-[14px] sm:text-[0.96875rem] md:text-[1.0625rem] leading-[1.75] tracking-wide">
                {formatNarrative(currentNar, {
                  entityIndex,
                  proseEntityLinks,
                  onEntityJump,
                })}
              </div>
            </div>
          )}

          <LiveStreamingSection
            processing={processing}
            pendingAction={pendingAction}
            cancellingTurn={cancellingTurn}
            onCancelTurn={onCancelTurn}
            currentSceneId={currentScene?.id}
            showPercentages={showPercentages}
            interludeContext={interludeContext}
            scrollContainerRef={scrollContainerRef}
            shouldStickToBottomRef={shouldStickToBottomRef}
            isStreaming={isStreaming}
            isThinking={isThinking}
            streamingNarrative={streamingNarrative}
            streamingState={streamingState}
          />

          {/* Conversation Lock Indicator */}
          {conversationLock && (
            <div className="mt-5 mb-2 border-t border-b border-purple-500/35 py-2.5 px-1 flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 text-purple-300 font-rpg font-bold text-xs sm:text-sm uppercase tracking-wider">
                <Heart size={15} className="text-purple-400 shrink-0" />
                <span>
                  {t('feed.locked_in_conversation', {
                    npc: conversationLock,
                    defaultValue: `Locked in Conversation: ${conversationLock}`,
                  })}
                </span>
              </div>
              {currentScene?.active_dialogue_mood?.mood_key && (
                <span
                  className={`text-[11px] font-mono px-2 py-0.5 rounded font-semibold ${
                    currentScene.active_dialogue_mood.mood_key === 'Engaged'
                      ? 'bg-emerald-500/20 text-emerald-300'
                      : currentScene.active_dialogue_mood.mood_key === 'Guarded'
                        ? 'bg-amber-500/20 text-amber-300'
                        : currentScene.active_dialogue_mood.mood_key === 'Upset'
                          ? 'bg-rose-500/20 text-rose-300'
                          : 'bg-slate-500/20 text-slate-300'
                  }`}
                >
                  {t('social.mood_prefix', 'Mood')}:{' '}
                  {t(
                    `social.moods.${currentScene.active_dialogue_mood.mood_key}`,
                    currentScene.active_dialogue_mood.mood_label ||
                      currentScene.active_dialogue_mood.mood_key
                  )}
                </span>
              )}
            </div>
          )}

          <div className="h-2" />
        </div>
      </div>
    </div>
  );
};

export default StoryFeed;

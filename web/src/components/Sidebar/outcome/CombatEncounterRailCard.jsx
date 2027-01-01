import { memo, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ChevronDown, ChevronRight, Gauge, Skull, Swords } from 'lucide-react';
import { AcrylicPanel, MotionButton } from '../../Common/MotionPrimitives';
import EnemyTacticalCard from '../../ActionPanel/EnemyTacticalCard';
import { PresentNpcsCard } from './PresentNpcsCard';
import {
  buildEncounterRailEntries,
  enrichPredictedInitiative,
  getStatusLabel,
  resolveOvercastTelegraph,
} from '../../../utils/combatOrder';
import { getDiscoveredEnemyWeaknesses } from '../../ActionPanel/choiceHelpers';
import { resolveElementLabel } from '../../../utils/equipmentLabels';

const CombatEncounterRailCard = memo(({
  session,
  livingEnemies = [],
  activeTargetObj = null,
  selectedTargetName = null,
  onSelectTarget = null,
  previewPriority = null,
  showEnemyHp = true,
  showEnemyIntent = true,
  showPercentages = true,
  showSocialMeter = false,
  onSelectContact = null,
  selectedNpcName = null,
  onQuickAction = null,
  className = '',
}) => {
  const { t } = useTranslation();
  const [railTab, setRailTab] = useState('hostiles'); // 'hostiles' | 'scene'
  const [inspectedKey, setInspectedKey] = useState(null);

  const rawMonsters = useMemo(() => {
    const src = session?.nearby_enemies || session?.monsters || [];
    if (Array.isArray(src) && src.length > 0) {
      return src.filter((m) => m && m.name);
    }
    return Array.isArray(livingEnemies) ? livingEnemies.filter((m) => m && m.name) : [];
  }, [session?.nearby_enemies, session?.monsters, livingEnemies]);

  const activeCount = useMemo(
    () => rawMonsters.filter((m) => Number(m.hp ?? 1) > 0).length,
    [rawMonsters]
  );

  const predictedOrder = useMemo(
    () => enrichPredictedInitiative(session, rawMonsters),
    [session, rawMonsters]
  );

  const railEntries = useMemo(
    () => buildEncounterRailEntries(rawMonsters, predictedOrder, previewPriority),
    [rawMonsters, predictedOrder, previewPriority]
  );

  const sceneNpcCount = Array.isArray(session?.current_npcs) ? session.current_npcs.length : 0;
  const headingText =
    activeCount === 1
      ? t('combat.enemy_singular', 'Enemy')
      : t('combat.enemies_plural', 'Enemies');

  return (
    <AcrylicPanel
      variant="panel"
      origin="right"
      data-testid="combat-encounter-rail"
      className={`flex flex-col min-h-0 overflow-hidden ${className}`.trim()}
    >
      {/* Single-line Header: Dynamic Enemy / Enemies + Count + Hostiles/Scene Switch */}
      <div className="px-3 py-2 border-b border-fantasy-border/25 flex items-center justify-between gap-2 shrink-0 flex-nowrap">
        <div className="flex items-center gap-1.5 min-w-0 whitespace-nowrap">
          <Swords size={14} className="text-rose-300 shrink-0" aria-hidden="true" />
          <span
            data-testid="combat-encounter-heading"
            className="font-rpg text-xs font-bold uppercase tracking-wider text-gray-100 leading-none"
          >
            {headingText}
          </span>
          <span
            data-testid="combat-encounter-count"
            className="px-1.5 py-0.5 rounded-full border border-rose-400/45 bg-rose-950/45 text-rose-200 text-[11px] font-mono font-semibold tabular-nums leading-none"
          >
            {activeCount}
          </span>
        </div>

        <div
          role="tablist"
          aria-label={t('combat.rail_tabs_aria', 'Encounter Panel Tabs')}
          className="inline-flex items-center gap-1 shrink-0 whitespace-nowrap"
        >
          <MotionButton
            type="button"
            role="tab"
            aria-selected={railTab === 'hostiles'}
            onClick={() => setRailTab('hostiles')}
            className={`px-2 py-0.5 rounded-md border text-[11px] font-semibold leading-none transition-colors ${
              railTab === 'hostiles'
                ? 'border-amber-400/60 bg-amber-500/20 text-amber-100'
                : 'border-fantasy-border/40 text-gray-300 hover:text-gray-100'
            }`}
          >
            {t('combat.rail_hostiles_tab', 'Hostiles')}
          </MotionButton>
          <MotionButton
            type="button"
            role="tab"
            aria-selected={railTab === 'scene'}
            onClick={() => setRailTab('scene')}
            className={`px-2 py-0.5 rounded-md border text-[11px] font-semibold leading-none transition-colors ${
              railTab === 'scene'
                ? 'border-amber-400/60 bg-amber-500/20 text-amber-100'
                : 'border-fantasy-border/40 text-gray-300 hover:text-gray-100'
            }`}
          >
            {sceneNpcCount > 0
              ? `${t('combat.rail_scene_tab', 'Scene')} (${sceneNpcCount})`
              : t('combat.rail_scene_tab', 'Scene')}
          </MotionButton>
        </div>
      </div>

      {/* Body */}
      {railTab === 'scene' ? (
        <div className="flex-1 min-h-0 flex flex-col overflow-hidden">
          <PresentNpcsCard
            session={session}
            onSelectContact={onSelectContact}
            selectedNpcName={selectedNpcName}
            showSocialMeter={showSocialMeter}
            onQuickAction={onQuickAction}
            isSheet
            className="flex-1 min-h-0"
          />
        </div>
      ) : (
        <div className="flex-1 min-h-0 overflow-y-auto overscroll-contain [scrollbar-gutter:stable] custom-scrollbar divide-y divide-fantasy-border/20">
          {session?.construct_status && (
            <div className="px-3 py-1.5 text-[11px] font-mono text-cyan-200 border-b border-fantasy-border/20">
              <span>
                {t('awakened.construct_active', {
                  name: session.construct_status.name,
                  hp: session.construct_status.hp,
                  max_hp: session.construct_status.max_hp,
                  defaultValue: `Construct: ${session.construct_status.name} (${session.construct_status.hp}/${session.construct_status.max_hp} HP)`,
                })}
                {session.construct_status.windup_skill
                  ? ` · ${session.construct_status.windup_skill}`
                  : ''}
              </span>
            </div>
          )}

          {railEntries.map((entry) => {
            if (entry.kind === 'player_preview') {
              const deltaLabel =
                entry.delta === 0
                  ? t('combat.baseline_init', 'Base')
                  : entry.delta > 0
                    ? `+${entry.delta}`
                    : `${entry.delta}`;
              return (
                <div
                  key={entry.key}
                  data-testid="transient-player-preview"
                  className="px-3 py-1.5 flex items-center justify-between gap-2 text-xs bg-amber-500/15 border-l-2 border-amber-400 text-amber-100"
                >
                  <div className="flex items-center gap-1.5 min-w-0 whitespace-nowrap">
                    <span className="font-mono text-[11px] font-bold tabular-nums">
                      #{entry.rank}
                    </span>
                    <span className="font-semibold">
                      ▶ {t('combat.your_turn_preview', 'Your Turn')}
                    </span>
                    <span className="font-mono text-[11px] text-amber-200">
                      ({deltaLabel})
                    </span>
                  </div>
                  {showPercentages && entry.hasInit && (
                    <span className="font-mono text-[11px] font-bold tabular-nums shrink-0">
                      {Math.round(entry.effectiveScore)} INIT
                    </span>
                  )}
                </div>
              );
            }

            const { monster, curHp, maxHp, isDefeated, rank } = entry;
            const hpPct = Math.min(100, Math.round((curHp / maxHp) * 100));
            const isSelected = Boolean(
              !isDefeated &&
                (activeTargetObj
                  ? activeTargetObj.name === monster.name ||
                    (monster.id &&
                      activeTargetObj.id &&
                      String(monster.id) === String(activeTargetObj.id))
                  : selectedTargetName === monster.name)
            );
            const isInspected = inspectedKey === entry.key;
            const discWeak = getDiscoveredEnemyWeaknesses(monster);
            const overcastTelegraph = showEnemyIntent ? resolveOvercastTelegraph(monster) : null;
            const normalTelegraph =
              showEnemyIntent &&
              !overcastTelegraph &&
              monster.telegraphed_skill &&
              typeof monster.telegraphed_skill === 'object'
                ? monster.telegraphed_skill.skill_name ||
                  monster.telegraphed_skill.telegraphed_label ||
                  monster.telegraphed_skill.name ||
                  ''
                : '';
            const statuses = (Array.isArray(monster.status_effects) ? monster.status_effects : [])
              .map(getStatusLabel)
              .filter(Boolean);
            const maxStab = Number(monster.max_stability || 0);
            const curStab = Math.max(0, Number(monster.stability ?? maxStab));
            const stabPct = maxStab > 0 ? Math.min(100, Math.round((curStab / maxStab) * 100)) : 0;
            const isBreached = Boolean(monster.is_breached);
            const staggerPct = Math.max(0, Math.min(100, Number(monster.stagger_pct || 0)));

            const handleRowSelect = () => {
              if (!isDefeated && onSelectTarget) {
                onSelectTarget(monster.name);
              }
            };

            return (
              <div
                key={entry.key}
                data-encounter-enemy-row={monster.name}
                className={`transition-colors ${
                  isDefeated
                    ? 'opacity-60'
                    : isSelected
                      ? 'bg-amber-500/10'
                      : ''
                }`}
              >
                <div
                  className={`flex flex-col gap-1.5 px-3 py-2.5 border-l-2 transition-colors ${
                    isDefeated
                      ? 'border-transparent'
                      : isSelected
                        ? 'border-amber-400 hover:bg-white/[0.04]'
                        : 'border-transparent hover:bg-white/[0.04]'
                  }`}
                >
                  {/* Lines 1–2: Native button for target selection (no nested interactive controls) */}
                  <button
                    type="button"
                    disabled={isDefeated}
                    aria-pressed={isDefeated ? undefined : isSelected}
                    onClick={handleRowSelect}
                    className="w-full text-left space-y-1.5 disabled:cursor-default cursor-pointer"
                  >
                    {/* Line 1: Level + Name + Predicted Init */}
                    <div className="flex items-start justify-between gap-2">
                      <div className="flex items-start gap-1.5 min-w-0">
                        {rank !== null ? (
                          <span className="font-mono text-[11px] font-bold text-gray-300 tabular-nums mt-0.5 shrink-0 whitespace-nowrap">
                            Lv.{monster.level || 1}
                          </span>
                        ) : (
                          <Skull size={12} className="text-gray-400 mt-0.5 shrink-0" aria-hidden="true" />
                        )}
                        <span
                          className={`text-xs font-semibold leading-snug break-words min-w-0 ${
                            isDefeated ? 'line-through text-gray-300' : 'text-gray-100'
                          }`}
                        >
                          {isSelected && (
                            <span className="text-amber-300 mr-1" aria-label={t('feed.target', 'Target')}>
                              ▶
                            </span>
                          )}
                          {monster.name}
                        </span>
                      </div>
                      {showPercentages && entry.hasInit && !isDefeated && (
                        <div className="flex items-center gap-1 shrink-0 whitespace-nowrap">
                          <span
                            title={t('combat.initiative_rail_title', 'Predicted Turn Order')}
                            className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded border border-amber-400/40 bg-amber-500/10 text-[11px] font-mono font-bold text-amber-100 tabular-nums leading-none"
                          >
                            <Gauge size={10} className="text-amber-300 shrink-0" aria-hidden="true" />
                            <span>{Math.round(entry.effectiveScore)}</span>
                          </span>
                        </div>
                      )}
                    </div>

                    {/* Line 2: Vertically aligned HP & Poise bars */}
                    {showEnemyHp && (
                      <div className="flex items-center gap-2">
                        <span className="w-10 shrink-0 font-mono text-[11px] font-semibold text-rose-300 leading-none">
                          HP
                        </span>
                        <div className="flex-1 min-w-0 h-1.5 rounded-full bg-gray-500/25 overflow-hidden">
                          <div
                            className={`h-full transition-all duration-300 ${
                              hpPct > 50 ? 'bg-rose-500' : hpPct > 25 ? 'bg-amber-500' : 'bg-rose-600'
                            }`}
                            style={{ width: `${hpPct}%` }}
                          />
                        </div>
                        <span className="w-16 text-right font-mono text-[11px] text-gray-200 tabular-nums shrink-0 leading-none">
                          {curHp}/{maxHp}
                        </span>
                      </div>
                    )}

                    {/* Poise / Stability bar (Anomalous encounters only) */}
                    {!isDefeated && maxStab > 0 && (
                      isBreached ? (
                        <div className="text-[11px] font-mono font-bold text-fuchsia-200 leading-none">
                          {t('awakened.breached_badge', {
                            turns: Number(monster.breached_turns_left || 1),
                            defaultValue: `ANOMALY BREACHED! [${Number(monster.breached_turns_left || 1)}T]`,
                          })}
                        </div>
                      ) : (
                        <div className="flex items-center gap-2">
                          <span className="w-10 shrink-0 font-mono text-[11px] font-semibold text-cyan-300 leading-none">
                            {t('awakened.stability_label', 'Poise')}
                          </span>
                          <div className="flex-1 min-w-0 h-1 rounded-full bg-gray-500/25 overflow-hidden">
                            <div
                              className="h-full bg-cyan-400 transition-all duration-300"
                              style={{ width: `${stabPct}%` }}
                            />
                          </div>
                          <span className="w-16 text-right font-mono text-[11px] text-cyan-200 tabular-nums shrink-0 leading-none">
                            {curStab}/{maxStab}
                          </span>
                        </div>
                      )
                    )}
                  </button>

                  {/* Line 3: Critical Cues + Sibling Right-pinned Inspect Toggle */}
                  {!isDefeated && (
                    <div className="flex items-start justify-between gap-1.5">
                      <div className="flex flex-wrap items-center gap-1 min-w-0">
                        {discWeak.length > 0 && (
                          <div className="flex flex-wrap items-center gap-1 min-w-0">
                            <span className="text-[11px] font-mono text-gray-300 leading-none">
                              {t('combat.tactical_card.weaknesses_label', 'Weak')}:
                            </span>
                            {discWeak.map((w, wIdx) => (
                              <span
                                key={`${w}-${wIdx}`}
                                className="px-1.5 py-0.5 rounded border border-amber-400/50 bg-amber-500/15 text-amber-200 text-[11px] font-medium leading-none whitespace-nowrap"
                              >
                                {resolveElementLabel(t, w, session?.scenario)}
                              </span>
                            ))}
                          </div>
                        )}
                        {overcastTelegraph && (
                          <span className="px-1.5 py-0.5 rounded border border-fuchsia-400/60 bg-fuchsia-500/15 text-fuchsia-200 text-[11px] font-semibold leading-none">
                            ⚡ {overcastTelegraph.skill_name} ({overcastTelegraph.init_priority} INIT)
                          </span>
                        )}
                        {normalTelegraph && (
                          <span className="px-1.5 py-0.5 rounded border border-amber-400/55 bg-amber-500/15 text-amber-200 text-[11px] font-semibold leading-none">
                            {normalTelegraph}
                            {staggerPct > 0 ? ` · ${staggerPct}%` : ''}
                          </span>
                        )}
                        {monster.threat_gap_tier && (
                          <span
                            className={`px-1.5 py-0.5 rounded border text-[11px] font-semibold leading-none ${
                              monster.threat_gap_tier === 'overwhelming'
                                ? 'border-rose-400/60 bg-rose-500/15 text-rose-200'
                                : 'border-amber-400/55 bg-amber-500/15 text-amber-200'
                            }`}
                          >
                            {monster.threat_gap_tier === 'overwhelming'
                              ? t('combat.threat_gap_overwhelming', 'Overwhelming')
                              : t('combat.threat_gap_formidable', 'Formidable')}
                          </span>
                        )}
                        {monster.aggro_target_name && (
                          <span className="px-1.5 py-0.5 rounded border border-rose-400/45 bg-rose-500/15 text-rose-200 text-[11px] font-medium leading-none">
                            {monster.aggro_mode === 'taunted'
                              ? `${t('combat.taunted_label', 'Taunted')}: ${monster.aggro_target_name}`
                              : `${t('combat.aggro_label', 'Aggro')}: ${monster.aggro_target_name}`}
                          </span>
                        )}
                        {monster.tether_vessel_name && (
                          <span className="px-1.5 py-0.5 rounded border border-amber-400/50 bg-amber-500/15 text-amber-200 text-[11px] font-medium leading-none">
                            {monster.tether_sealed
                              ? t('codex.tether_sealed', 'Tether Sealed')
                              : monster.tether_vessel_name}
                          </span>
                        )}
                        {statuses.map((st, sIdx) => (
                          <span
                            key={`${st}-${sIdx}`}
                            className="px-1.5 py-0.5 rounded border border-fantasy-border/45 text-gray-200 text-[11px] leading-none"
                          >
                            {st}
                          </span>
                        ))}
                      </div>

                      <button
                        type="button"
                        aria-expanded={isInspected}
                        onClick={() => setInspectedKey((prev) => (prev === entry.key ? null : entry.key))}
                        className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded border border-fantasy-border/45 hover:border-amber-400/60 text-gray-200 hover:text-amber-200 text-[11px] font-medium leading-none shrink-0 whitespace-nowrap transition-colors"
                      >
                        <span>
                          {isInspected
                            ? t('combat.hide_short', 'Hide')
                            : t('combat.inspect_short', 'Inspect')}
                        </span>
                        {isInspected ? (
                          <ChevronDown size={11} className="shrink-0" aria-hidden="true" />
                        ) : (
                          <ChevronRight size={11} className="shrink-0" aria-hidden="true" />
                        )}
                      </button>
                    </div>
                  )}
                </div>

                {/* On-demand collapsible flat tactical intel drawer */}
                {isInspected && !isDefeated && (
                  <div className="px-3 pb-2.5 pt-1.5 border-t border-fantasy-border/20">
                    <EnemyTacticalCard
                      enemy={monster}
                      scenario={session?.scenario}
                      showEnemyIntent={showEnemyIntent}
                      flat
                      defaultExpanded
                      hideToggle
                    />
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </AcrylicPanel>
  );
});

CombatEncounterRailCard.displayName = 'CombatEncounterRailCard';

export default CombatEncounterRailCard;

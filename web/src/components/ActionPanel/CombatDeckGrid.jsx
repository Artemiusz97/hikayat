import { useRef } from 'react';
import { useTranslation } from 'react-i18next';
import { Loader2, RefreshCw, Zap } from 'lucide-react';
import { MotionButton } from '../Common/MotionPrimitives';
import { playSfx, unlockAudio } from '../../utils/audioEngine';
import OddsBreakdownBadge from './OddsBreakdownBadge';
import {
  STAT_EMOJI,
  cleanChoiceDisplayLabel,
  getChoiceEmoji,
  getChoiceQuestBadge,
  getChoiceQuestIcon,
  getChoiceSkillEmoji,
} from './choiceHelpers';

export default function CombatDeckGrid({
  session,
  activeTargetObj,
  selectedTargetName,
  onCycleTarget,
  combatTab,
  setCombatTab,
  choices,
  deckAttacks,
  deckSpells,
  deckTactics,
  fleeChoice,
  showPercentages,
  showEnemyHp,
  showEnemyIntent,
  processing,
  isBusy,
  isRetryBusy,
  isChoicePending,
  onAction,
  onRetry,
}) {
  const { t } = useTranslation();
  const combatTabRefs = useRef({});
  const isAnomDeck = Boolean(session?.max_ult_pips || String(session?.scenario || '').toLowerCase().includes('anomalous'));
  const rawPips = session?.ult_pips ?? (typeof session?.player_resonance_pips === 'object' ? Object.values(session?.player_resonance_pips || {})[0] : session?.player_resonance_pips);
  const ultPips = Math.max(0, Math.min(3, Number(rawPips) || 0));
  const pipDots = `${'●'.repeat(ultPips)}${'○'.repeat(3 - ultPips)}`;

  const deckItems = combatTab === 'attacks' ? deckAttacks : combatTab === 'spells' ? deckSpells : deckTactics;

  return (
    <div className="space-y-1.5">
      <div className="flex flex-wrap items-center justify-between gap-1.5 pb-1.5 border-b border-red-900/50">
        <div className="flex items-center gap-1.5 flex-wrap">
          {activeTargetObj && (
            <button
              type="button"
              onClick={onCycleTarget}
              title={t('actions.cycle_target', 'Click to cycle target enemy')}
              className="px-2.5 py-0.5 rounded-full bg-red-950/80 hover:bg-red-900/80 border border-amber-500/60 text-[11px] font-mono font-bold text-amber-200 flex items-center gap-1 transition-colors"
            >
              <span>
                🎯 {activeTargetObj.name}{showEnemyHp ? ` (${activeTargetObj.hp ?? activeTargetObj.max_hp ?? 100}/${activeTargetObj.max_hp ?? 100})` : ''}
              </span>
              {activeTargetObj.tether_vessel_name && (
                <span className="text-[9.5px] px-1 rounded bg-amber-950/80 border border-amber-600/50 text-amber-300">
                  {activeTargetObj.tether_sealed
                    ? `⛓️ ${t('codex.tether_sealed', 'Tether Sealed')}`
                    : `🏺 ${activeTargetObj.tether_vessel_name}`}
                </span>
              )}
              {showEnemyIntent && activeTargetObj.telegraphed_skill && typeof activeTargetObj.telegraphed_skill === 'object' && (
                <span className="text-[9.5px] px-1 rounded bg-amber-950/90 border border-amber-500/70 text-amber-200 font-bold">
                  ⚠️ {activeTargetObj.telegraphed_skill.skill_name || activeTargetObj.telegraphed_skill.telegraphed_label || activeTargetObj.telegraphed_skill.name}
                </span>
              )}
            </button>
          )}

          <div role="tablist" aria-label={t('actions.combat_categories_aria', 'Combat Action Categories')} className="flex items-center gap-1 bg-black/60 p-0.5 rounded-lg border border-fantasy-border">
            {[
              { id: 'attacks', label: `⚔️ ${t('combat.attack')}` },
              {
                id: 'spells',
                label: isAnomDeck
                  ? `🧬 ${t('awakened.abilities_tab', 'Abilities')}${deckSpells.length ? ` (${deckSpells.length})` : ''}`
                  : `🔮 ${t('combat.magic')}${deckSpells.length ? ` (${deckSpells.length})` : ''}`,
              },
              { id: 'tactics', label: `🧠 ${t('combat.tactics')}` },
              { id: 'choices', label: `📜 ${t('nav.quests')}` },
            ].map((tab, idx, arr) => {
              const active = combatTab === tab.id;
              return (
                <button
                  key={tab.id}
                  ref={(el) => {
                    combatTabRefs.current[tab.id] = el;
                  }}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  tabIndex={active ? 0 : -1}
                  onClick={() => setCombatTab(tab.id)}
                  onKeyDown={(e) => {
                    let nextIdx = null;
                    if (e.key === 'ArrowRight') nextIdx = (idx + 1) % arr.length;
                    else if (e.key === 'ArrowLeft') nextIdx = (idx - 1 + arr.length) % arr.length;
                    else if (e.key === 'Home') nextIdx = 0;
                    else if (e.key === 'End') nextIdx = arr.length - 1;
                    if (nextIdx !== null) {
                      e.preventDefault();
                      const nextId = arr[nextIdx].id;
                      setCombatTab(nextId);
                      combatTabRefs.current[nextId]?.focus();
                    }
                  }}
                  className={`px-2 py-0.5 rounded text-[11px] font-bold transition-colors ${
                    active
                      ? 'bg-red-900/60 text-amber-300 border border-amber-500/50'
                      : 'text-gray-400 hover:text-gray-200'
                  }`}
                >
                  {tab.label}
                </button>
              );
            })}
          </div>
          {isAnomDeck && (
            <span
              title={t('awakened.ult_pips_label', 'Resonance Pips')}
              className={`px-2 py-0.5 rounded-full text-[10.5px] font-mono font-bold border ${
                ultPips >= 3
                  ? 'bg-purple-950/80 border-purple-400 text-purple-200 animate-pulse'
                  : 'bg-black/70 border-cyan-800/60 text-cyan-300'
              }`}
            >
              {ultPips >= 3 ? `🌟 ${t('awakened.ult_ready', 'ULT READY')} [${pipDots}]` : `[${pipDots}] ${ultPips}/3`}
            </span>
          )}
        </div>

        <div className="flex items-center gap-1.5">
          {onRetry && (
            <button
              type="button"
              disabled={isRetryBusy}
              onClick={onRetry}
              title="Re-generate this turn's narration & tactical choices"
              className={`px-2 py-0.5 rounded text-[11px] font-bold flex items-center gap-1 transition-colors disabled:opacity-50 ${
                session?.is_fallback_generation || session?.is_truncated_generation
                  ? 'bg-amber-950/80 hover:bg-amber-900 text-amber-200 border border-amber-500/70 animate-pulse'
                  : 'bg-black/60 hover:bg-black/90 text-gray-300 hover:text-amber-200 border border-fantasy-border hover:border-amber-500/50'
              }`}
            >
              <RefreshCw size={11} className={processing ? 'animate-spin' : ''} />
              <span>{t('common.retry')}</span>
            </button>
          )}
          <button
            type="button"
            disabled={isBusy}
            onClick={() => {
              unlockAudio();
              playSfx('choiceClick');
              onAction({ direct_choice: fleeChoice, combat_target: selectedTargetName });
            }}
            className="px-2.5 py-0.5 rounded bg-neutral-900 hover:bg-red-950/70 text-gray-300 hover:text-red-200 border border-neutral-700 hover:border-red-700 text-[11px] font-bold transition-colors disabled:opacity-50"
          >
            🏃 {t('combat.flee')}
          </button>
        </div>
      </div>

      {combatTab === 'choices' ? (
        <div className="hk-choice-grid max-h-[28dvh] sm:max-h-[32dvh] lg:max-h-[36dvh] overflow-y-auto custom-scrollbar pr-0.5">
          {(choices || []).map((choice, idx) => {
            const pct = choice.success_pct !== undefined ? choice.success_pct : choice.chance;
            const mpCost = choice.mp_cost || 0;
            const questIcon = getChoiceQuestIcon(choice);
            const questBadge = getChoiceQuestBadge(questIcon, t);
            const cleanDisplayLabel = cleanChoiceDisplayLabel(choice, questIcon);
            const skillEmoji = getChoiceSkillEmoji(choice);
            const choiceEmoji = getChoiceEmoji(choice);
            const statName = String(choice.stat || 'FREE').toUpperCase();
            const displayStat = statName === 'NONE' ? 'FREE' : statName;
            const isPending = isChoicePending(choice, idx);
            return (
              <button
                key={idx}
                onClick={() => {
                  unlockAudio();
                  playSfx('choiceClick');
                  onAction({ choice_index: idx, direct_choice: choice, combat_target: selectedTargetName });
                }}
                disabled={isBusy}
                className={`group flex items-center justify-between gap-1.5 md:gap-2 px-2.5 md:px-3 py-1 md:py-1.5 rounded-md md:rounded-lg border transition-all disabled:opacity-50 text-left ${
                  isPending
                    ? 'bg-amber-950/70 border-amber-400 ring-2 ring-amber-400 shadow-[0_0_15px_rgba(245,158,11,0.35)] !opacity-100'
                    : 'bg-black/50 border-fantasy-border hover:border-fantasy-accent hover:bg-fantasy-accent/10'
                }`}
              >
                <div className="flex items-center gap-1 shrink-0">
                  {idx < 9 && (
                    <kbd
                      aria-hidden="true"
                      className="hidden xl:inline-flex items-center justify-center min-w-[1.2rem] h-5 px-1 rounded bg-black/45 border border-fantasy-border/50 text-[10px] font-mono font-bold text-gray-400 group-hover:text-fantasy-accent shrink-0"
                    >
                      {idx + 1}
                    </kbd>
                  )}
                  {questBadge && (
                    <span
                      title={questBadge.label}
                      className={`inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded text-[9.5px] md:text-[0.765rem] font-mono font-extrabold uppercase tracking-wider border ${questBadge.className}`}
                    >
                      <span className="text-xs leading-none">{questBadge.icon}</span>
                    </span>
                  )}
                  <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-white/5 border border-white/10 text-[9.5px] md:text-[0.765rem] font-mono font-bold uppercase text-fantasy-accent shrink-0">
                    <span className="text-xs leading-none">{questBadge ? (skillEmoji || '✨') : choiceEmoji}</span>
                    <span>{displayStat}</span>
                  </span>
                </div>
                <span className="flex-1 min-w-0 text-xs sm:text-[0.875rem] md:text-sm font-medium text-gray-100 group-hover:text-white leading-snug">
                  {cleanDisplayLabel}
                </span>
                <div className="flex items-center gap-1 shrink-0">
                  {isPending && (
                    <span className="inline-flex items-center gap-1 text-[10px] font-mono font-bold text-amber-300 px-1.5 py-0.5 rounded bg-amber-500/20 border border-amber-500/40">
                      <Loader2 size={11} className="animate-spin text-amber-300" />
                      <span>{t('actions.resolving', 'Resolving...')}</span>
                    </span>
                  )}
                  {mpCost > 0 && !isPending && (
                    <span className="text-blue-400 font-mono flex items-center gap-0.5 text-[10px] px-1.5 py-0.5 rounded bg-blue-950/50 border border-blue-800/40">
                      <Zap size={10} /> {mpCost}
                    </span>
                  )}
                  {showPercentages && pct !== undefined && pct !== null && !isPending && (
                    <OddsBreakdownBadge pct={pct} oddsBreakdown={choice.odds_breakdown} />
                  )}
                </div>
              </button>
            );
          })}
        </div>
      ) : (
        <div className="hk-choice-grid max-h-[28dvh] sm:max-h-[32dvh] lg:max-h-[36dvh] overflow-y-auto custom-scrollbar pr-0.5">
          {deckItems.length === 0 ? (
            <div className="col-span-full text-center py-2 text-xs text-gray-500 italic">
              No {combatTab} available right now. Study spellbooks or switch tabs!
            </div>
          ) : (
            deckItems.map((item, idx) => {
              const pct = item.success_pct !== undefined ? item.success_pct : item.chance;
              const mpCost = item.mp_cost || 0;
              const canAfford = item.can_afford !== false;
              const itemStat = String(item.stat || 'STR').toUpperCase();
              const itemEmoji = STAT_EMOJI[itemStat] || getChoiceEmoji(item);
              const isPending = isChoicePending(item);
              return (
                <MotionButton
                  key={idx}
                  disabled={isBusy || !canAfford}
                  onClick={() => {
                    unlockAudio();
                    playSfx('choiceClick');
                    onAction({ direct_choice: item, combat_target: selectedTargetName });
                  }}
                  className={`group flex items-center justify-between gap-1.5 md:gap-2 px-2.5 md:px-3 py-1.5 rounded-xl border transition-all disabled:opacity-40 text-left ${
                    isPending
                      ? 'bg-amber-950/70 border-amber-400 ring-2 ring-amber-400 shadow-[0_0_15px_rgba(245,158,11,0.35)] !opacity-100'
                      : item.subdue_highlighted
                        ? 'bg-emerald-950/70 border-emerald-400 ring-1 ring-emerald-400/50 hover:bg-emerald-900/60 text-emerald-100'
                        : item.is_pact_skill
                          ? (item.is_lethal_overdraw
                              ? 'bg-red-950/70 border-red-500 ring-1 ring-red-500/60 hover:bg-red-900/60'
                              : 'bg-rose-950/55 border-rose-500/80 hover:border-rose-300 hover:bg-rose-900/45')
                        : (item.is_ultimate && canAfford)
                          ? 'bg-purple-950/60 border-purple-400 ring-1 ring-purple-400/50 hover:bg-purple-900/50'
                          : 'bg-gray-500/10 border-red-500/35 hover:border-amber-400 hover:bg-red-500/15'
                  }`}
                >
                  {idx < 9 && (
                    <kbd
                      aria-hidden="true"
                      className="hidden xl:inline-flex items-center justify-center min-w-[1.2rem] h-5 px-1 rounded bg-black/45 border border-red-900/60 text-[10px] font-mono font-bold text-gray-400 group-hover:text-amber-300 shrink-0"
                    >
                      {idx + 1}
                    </kbd>
                  )}
                  <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-red-950/50 border border-red-800/40 text-[9.5px] md:text-[0.765rem] font-mono font-bold uppercase text-amber-300 shrink-0">
                    <span className="text-xs leading-none">{itemEmoji}</span>
                    <span>{itemStat}</span>
                  </span>
                  <div className="flex-1 min-w-0">
                    <div className="text-xs sm:text-[0.875rem] md:text-sm font-semibold text-gray-100 group-hover:text-white leading-snug truncate">
                      {item.label || item.name || item.text}
                    </div>
                    {item.description && (
                      <div
                        className="text-[10px] text-gray-400 line-clamp-2 leading-snug"
                        title={item.description}
                      >
                        {item.description}
                      </div>
                    )}
                  </div>
                  <div className="flex items-center gap-1 shrink-0">
                    {isPending && (
                      <span className="inline-flex items-center gap-1 text-[10px] font-mono font-bold text-amber-300 px-1.5 py-0.5 rounded bg-amber-500/20 border border-amber-500/40">
                        <Loader2 size={11} className="animate-spin text-amber-300" />
                        <span>{t('actions.resolving', 'Resolving...')}</span>
                      </span>
                    )}
                    {item.is_pact_skill && !isPending ? (
                      <span className={`font-mono flex items-center gap-0.5 text-[10px] px-1.5 py-0.5 rounded border ${
                        item.is_lethal_overdraw
                          ? 'bg-red-950/90 text-red-200 border-red-400 font-bold animate-pulse'
                          : 'bg-rose-950/80 text-rose-200 border-rose-500/70 font-bold'
                      }`} title={item.is_lethal_overdraw ? t('contracts.lethal_overdraw', 'Lethal Overdraw • Blood Debt') : undefined}>
                        {item.is_lethal_overdraw ? '⚠️ Debt' : `🩸 ${item.pact_hp_cost || 0} HP`} • 0 MP
                      </span>
                    ) : item.is_ultimate && !isPending ? (
                      <span className={`font-mono flex items-center gap-0.5 text-[10px] px-1.5 py-0.5 rounded border ${
                        canAfford
                          ? 'bg-purple-950/80 text-purple-200 border-purple-400/70 font-bold'
                          : 'bg-neutral-900/80 text-gray-400 border-neutral-700/60'
                      }`}>
                        🌟 {item.pip_cost || 3} Pips • 0 MP
                      </span>
                    ) : (
                      mpCost > 0 && !isPending && (
                        <span className="text-blue-400 font-mono flex items-center gap-0.5 text-[10px] px-1.5 py-0.5 rounded bg-blue-950/50 border border-blue-800/40">
                          <Zap size={10} aria-hidden="true" /> {mpCost}
                        </span>
                      )
                    )}
                    {showPercentages && pct !== undefined && pct !== null && !isPending && (
                      <OddsBreakdownBadge pct={pct} oddsBreakdown={item.odds_breakdown} />
                    )}
                  </div>
                </MotionButton>
              );
            })
          )}
        </div>
      )}
    </div>
  );
}

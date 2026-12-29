import { useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  History,
  ScrollText,
  Sparkles,
} from 'lucide-react';
import {
  AcrylicPanel,
  CollapsibleSection,
  MotionButton,
} from '../../Common/MotionPrimitives';
import { computeTurnOutcomesList } from './outcomeHelpers';
import { OutcomeDetailsBlock } from './OutcomeDetailsBlock';
import { getReportVariantMeta } from '../../StoryFeed/CombatReportCard';
import { formatScenarioCurrency } from '../../../utils/currency';

export const LatestOutcomeCard = ({
  session,
  collapsed = false,
  onToggleCollapse,
  onOpenHistory,
  isSheet = false,
  className = '',
}) => {
  const { t } = useTranslation();
  const turnOutcomes = useMemo(
    () => computeTurnOutcomesList(session),
    [session]
  );
  const [selectedIndex, setSelectedIndex] = useState(0);
  const newestTurnNumber = turnOutcomes[0]?.turnNumber ?? null;

  useEffect(() => {
    setSelectedIndex(0);
  }, [newestTurnNumber, turnOutcomes.length]);

  const safeIndex =
    turnOutcomes.length > 0
      ? Math.max(0, Math.min(selectedIndex, turnOutcomes.length - 1))
      : 0;
  const displayedOutcome = turnOutcomes[safeIndex] || null;
  const hasMultiple = turnOutcomes.length > 1;
  const canStepOlder = hasMultiple && safeIndex < turnOutcomes.length - 1;
  const canStepNewer = hasMultiple && safeIndex > 0;
  const latestCombatReport =
    session?.latest_combat_report &&
    typeof session.latest_combat_report === 'object' &&
    session.latest_combat_report.outcome
      ? session.latest_combat_report
      : null;

  const header = (
    <div
      className={`px-3.5 py-2.5 flex items-center justify-between gap-2 shrink-0 ${
        isSheet || !collapsed ? 'border-b border-fantasy-border/25' : ''
      }`}
    >
      <div className="flex items-center gap-1.5 min-w-0">
        <ScrollText size={14} className="text-fantasy-accent shrink-0" />
        <span className="text-xs font-semibold uppercase tracking-wider text-gray-200">
          {t('scene.outcomes_title', 'Outcomes')}
        </span>
      </div>
      <div className="flex items-center gap-1 shrink-0">
        {onOpenHistory && (
          <MotionButton
            onClick={onOpenHistory}
            className="hk-icon-btn h-7 min-w-7 text-gray-400 hover:text-fantasy-accent"
            title={t('history.view_turns', 'View Turns History')}
            aria-label={t('history.view_turns', 'View Turns History')}
          >
            <History size={14} />
          </MotionButton>
        )}
        {!isSheet && onToggleCollapse && (
          <MotionButton
            onClick={onToggleCollapse}
            className="hk-icon-btn h-7 min-w-7 text-gray-400 hover:text-gray-100"
            aria-expanded={!collapsed}
            aria-label={
              collapsed
                ? t('nav.expand', 'Expand')
                : t('nav.collapse', 'Collapse')
            }
            title={
              collapsed
                ? t('nav.expand', 'Expand')
                : t('nav.collapse', 'Collapse')
            }
          >
            <ChevronDown
              size={14}
              className={`transition-transform duration-200 ${collapsed ? '' : 'rotate-180'}`}
            />
          </MotionButton>
        )}
      </div>
    </div>
  );

  const stepper = hasMultiple && (
    <div className="px-3.5 py-1.5 border-b border-fantasy-border/20 flex flex-wrap items-center justify-between gap-1.5 bg-white/[0.02] shrink-0">
      <MotionButton
        onClick={() =>
          setSelectedIndex((prev) =>
            Math.min(turnOutcomes.length - 1, prev + 1)
          )
        }
        disabled={!canStepOlder}
        data-testid="outcome-prev-turn"
        className="hk-btn hk-btn-ghost h-6 px-2 text-[11px] disabled:opacity-40"
        title={t('scene.prev_turn', 'Prev')}
        aria-label={t('scene.prev_turn', 'Prev')}
      >
        <ChevronLeft size={12} />
        <span>{t('scene.prev_turn', 'Prev')}</span>
      </MotionButton>
      <span className="text-[10.5px] font-mono text-gray-400 tabular-nums">
        {t('history.showing_turn_x_of_y', {
          current: displayedOutcome?.turnNumber ?? turnOutcomes.length - safeIndex,
          total: turnOutcomes.length,
          defaultValue: `Turn #${displayedOutcome?.turnNumber ?? 1}`,
        })}
      </span>
      <MotionButton
        onClick={() => setSelectedIndex((prev) => Math.max(0, prev - 1))}
        disabled={!canStepNewer}
        data-testid="outcome-next-turn"
        className="hk-btn hk-btn-ghost h-6 px-2 text-[11px] disabled:opacity-40"
        title={t('scene.next_turn', 'Next')}
        aria-label={t('scene.next_turn', 'Next')}
      >
        <span>{t('scene.next_turn', 'Next')}</span>
        <ChevronRight size={12} />
      </MotionButton>
    </div>
  );

  const renderCombatReportBanner = () => {
    if (!latestCombatReport) return null;
    const meta = getReportVariantMeta(latestCombatReport.outcome, t);
    const VariantIcon = meta.Icon;
    const roundsElapsed = Math.max(1, Number(latestCombatReport.rounds_elapsed || 1));
    const turnNum = Number(latestCombatReport.turn || 0);
    const enemies = Array.isArray(latestCombatReport.enemies) ? latestCombatReport.enemies : [];
    const defeatedCount = enemies.filter((e) => e?.status === 'defeated').length;
    const yieldedCount = enemies.filter((e) => e?.status === 'yielded').length;
    const ext = latestCombatReport.extraction;
    const ret = latestCombatReport.retreat;
    const rewards = latestCombatReport.rewards || {};

    let summaryLine = '';
    if (latestCombatReport.outcome === 'defeat_extracted' && ext) {
      summaryLine = [
        ext.to_location || ext.from_location || '',
        Number(ext.time_skip_minutes || 0) > 0 ? `+${ext.time_skip_minutes}m` : '',
      ]
        .filter(Boolean)
        .join(' • ');
    } else if (latestCombatReport.outcome === 'retreat' && ret) {
      summaryLine = ret.lockdown_blocked
        ? t('combat.report.lockdown_blocked_short', 'Blocked by Lockdown')
        : ret.to_location || '';
    } else if (latestCombatReport.outcome === 'victory') {
      const parts = [];
      if (defeatedCount > 0) {
        parts.push(
          t('combat.report.pill_defeated', {
            count: defeatedCount,
            defaultValue: `${defeatedCount} defeated`,
          })
        );
      }
      if (Number(rewards.xp || 0) > 0) parts.push(`+${rewards.xp} XP`);
      if (Number(rewards.gold || 0) > 0) {
        parts.push(`+${formatScenarioCurrency(rewards.gold, session?.scenario)}`);
      }
      summaryLine = parts.join(' • ');
    } else if (latestCombatReport.outcome === 'parley_resolved') {
      summaryLine =
        yieldedCount > 0
          ? t('combat.report.pill_yielded', {
              count: yieldedCount,
              defaultValue: `${yieldedCount} stood down`,
            })
          : t('combat.report.parley_stood_down_short', 'Stood down');
    } else if (latestCombatReport.outcome === 'spar_end') {
      summaryLine = t('combat.report.spar_end_badge', 'Non-Lethal Spar');
    } else if (latestCombatReport.outcome === 'sim_end') {
      summaryLine = t('combat.report.sim_clean_reset_short', 'Clean Simulation Reset');
    }

    return (
      <div
        data-testid="latest-combat-report-banner"
        className={`mb-2.5 rounded-lg border px-2.5 py-2 text-[11px] space-y-1 ${meta.cardClass}`}
      >
        <div className="flex flex-wrap items-center justify-between gap-1.5">
          <span className={`inline-flex items-center gap-1.5 font-semibold ${meta.titleClass}`}>
            <VariantIcon size={13} className={`${meta.iconClass} shrink-0`} />
            <span className="leading-snug">{meta.title}</span>
          </span>
          <span className="font-mono text-[10px] text-gray-300 tabular-nums">
            {turnNum > 0 ? `T${turnNum} • ` : ''}
            {roundsElapsed}R
          </span>
        </div>
        {summaryLine && (
          <div className="text-[10.5px] text-gray-200/90 leading-snug">
            {summaryLine}
          </div>
        )}
      </div>
    );
  };

  const body = (
    <div className="overflow-y-auto overscroll-contain [scrollbar-gutter:stable] custom-scrollbar px-3.5 py-2.5 flex-1 min-h-0">
      {renderCombatReportBanner()}
      {!displayedOutcome ? (
        <div className="text-center py-4 px-2 text-xs text-gray-400 space-y-1">
          <Sparkles size={15} className="text-fantasy-accent mx-auto" />
          <p className="font-semibold text-gray-200">
            {t('scene.no_outcomes_title', 'No Turn Outcomes Yet')}
          </p>
          <p className="text-[11px] leading-relaxed">
            {t(
              'scene.no_outcomes_desc',
              'Skill check rolls, EXP gains, combat logs, loot, and newly discovered clues will appear here as your story unfolds.'
            )}
          </p>
        </div>
      ) : (
        <OutcomeDetailsBlock item={displayedOutcome} session={session} />
      )}
    </div>
  );

  if (isSheet) {
    return (
      <div className={`flex flex-col min-h-0 flex-1 ${className}`.trim()}>
        {header}
        {stepper}
        {body}
      </div>
    );
  }

  return (
    <AcrylicPanel
      variant="panel"
      origin="right"
      className={`flex flex-col min-h-0 overflow-clip isolate [backface-visibility:hidden] ${className}`.trim()}
    >
      {header}
      <CollapsibleSection
        isOpen={!collapsed}
        className="min-h-0 flex-1 flex flex-col"
      >
        {stepper}
        {body}
      </CollapsibleSection>
    </AcrylicPanel>
  );
};

export default LatestOutcomeCard;

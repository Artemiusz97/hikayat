import { useMemo } from 'react';
import { useTranslation } from 'react-i18next';
import { ChevronDown, History, ScrollText, Sparkles } from 'lucide-react';
import {
  AcrylicPanel,
  CollapsibleSection,
  MotionButton,
} from '../../Common/MotionPrimitives';
import { computeTurnOutcomesList } from './outcomeHelpers';
import { OutcomeDetailsBlock } from './OutcomeDetailsBlock';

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
  const latest = turnOutcomes[0] || null;

  const header = (
    <div
      className={`px-3.5 py-2.5 flex items-center justify-between gap-2 shrink-0 ${
        isSheet || !collapsed ? 'border-b border-fantasy-border/25' : ''
      }`}
    >
      <div className="flex items-center gap-1.5 min-w-0">
        <ScrollText size={14} className="text-fantasy-accent shrink-0" />
        <span className="text-xs font-semibold uppercase tracking-wider text-gray-200 truncate">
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

  const body = (
    <div className="overflow-y-auto overscroll-contain [scrollbar-gutter:stable] custom-scrollbar px-3.5 py-2.5 flex-1 min-h-0">
      {!latest ? (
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
        <OutcomeDetailsBlock item={latest} session={session} />
      )}
    </div>
  );

  if (isSheet) {
    return (
      <div className={`flex flex-col min-h-0 flex-1 ${className}`.trim()}>
        {header}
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
        {body}
      </CollapsibleSection>
    </AcrylicPanel>
  );
};

export default LatestOutcomeCard;

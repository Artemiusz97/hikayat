import { useTranslation } from 'react-i18next';
import { ChevronDown, RefreshCw } from 'lucide-react';
import { MotionButton } from '../Common/MotionPrimitives';
import CustomActionComposer from './CustomActionComposer';

export default function ActionPanelToolbar({
  isCollapsed,
  handleToggleCollapse,
  totalChoiceCount,
  onRetry,
  isRetryBusy,
  session,
  processing,
  composerProps,
}) {
  const { t } = useTranslation();

  return (
    <div className="flex items-center gap-1.5 sm:gap-2 min-w-0">
      <MotionButton
        onClick={handleToggleCollapse}
        title={isCollapsed ? 'Expand Action Choices' : 'Minimize Action Choices'}
        aria-expanded={!isCollapsed}
        className="shrink-0 inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-gray-500/10 hover:bg-gray-500/20 border border-fantasy-border/45 hover:border-fantasy-accent/60 text-[11px] font-mono text-gray-200 hover:text-fantasy-accent transition-colors"
      >
        <ChevronDown
          size={13}
          className={`transition-transform duration-200 ${isCollapsed ? '' : 'rotate-180'}`}
        />
        {isCollapsed ? (
          <span>{t('actions.choices')} ({totalChoiceCount})</span>
        ) : (
          <>
            <span className="hidden xs:inline">{t('actions.choices')}</span>
            <span className="xs:hidden">{t('common.hide')}</span>
          </>
        )}
      </MotionButton>

      {onRetry && (
        <MotionButton
          disabled={isRetryBusy}
          onClick={onRetry}
          title="Re-roll / Re-generate this turn's narrative & choices"
          className={`shrink-0 inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg font-mono text-[11px] font-bold transition-all border disabled:opacity-40 ${
            session?.is_fallback_generation || session?.is_truncated_generation
              ? 'bg-amber-950/80 border-amber-500 text-amber-200 hover:bg-amber-900 ring-1 ring-amber-500/50 animate-pulse'
              : 'bg-gray-500/10 hover:bg-gray-500/20 border-fantasy-border/45 hover:border-amber-500/60 text-gray-200 hover:text-amber-300'
          }`}
        >
          <RefreshCw size={11} className={processing ? 'animate-spin text-amber-400' : 'text-amber-400'} />
          <span className="hidden xs:inline">{t('actions.reroll')}</span>
        </MotionButton>
      )}

      <CustomActionComposer {...composerProps} />
    </div>
  );
}

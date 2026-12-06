import { extractTurnOutcomes } from '../../utils/turnOutcomes';
import { formatSocialFeedbackPill } from './outcome/outcomeHelpers';
import { EpistemicWatchStrip } from './outcome/EpistemicWatchStrip';
import { PresentNpcsCard } from './outcome/PresentNpcsCard';
import { OutcomeDetailsBlock } from './outcome/OutcomeDetailsBlock';
import { LatestOutcomeCard } from './outcome/LatestOutcomeCard';

export {
  extractTurnOutcomes,
  formatSocialFeedbackPill,
  EpistemicWatchStrip,
  PresentNpcsCard,
  OutcomeDetailsBlock,
  LatestOutcomeCard,
};

const WorldOutcomeSidebar = ({
  session,
  onSelectContact,
  onQuickAction,
  onOpenHistory,
  selectedNpcName = null,
  isMobileDrawer = false,
}) => {
  return (
    <div className="flex flex-col h-full min-h-0 gap-2.5 select-none">
      <EpistemicWatchStrip session={session} isSheet={isMobileDrawer} />
      <PresentNpcsCard
        session={session}
        onSelectContact={onSelectContact}
        onQuickAction={onQuickAction}
        selectedNpcName={selectedNpcName}
        isSheet={isMobileDrawer}
        className={isMobileDrawer ? 'flex-1' : 'min-h-0'}
      />
      <LatestOutcomeCard
        session={session}
        onOpenHistory={onOpenHistory}
        isSheet={isMobileDrawer}
        className={isMobileDrawer ? 'flex-1' : 'shrink-0 max-h-[42%]'}
      />
    </div>
  );
};

export default WorldOutcomeSidebar;

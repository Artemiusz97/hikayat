import { extractTurnOutcomes } from '../../utils/turnOutcomes';
import { formatSocialFeedbackPill } from './outcome/outcomeHelpers';
import { PresentNpcsCard } from './outcome/PresentNpcsCard';
import { SceneStatusCard } from './outcome/SceneStatusCard';
import { OutcomeDetailsBlock } from './outcome/OutcomeDetailsBlock';
import { LatestOutcomeCard } from './outcome/LatestOutcomeCard';

export {
  extractTurnOutcomes,
  formatSocialFeedbackPill,
  PresentNpcsCard,
  SceneStatusCard,
  OutcomeDetailsBlock,
  LatestOutcomeCard,
};

const WorldOutcomeSidebar = ({
  session,
  onSelectContact,
  onQuickAction,
  onOpenHistory,
  selectedNpcName = null,
  showSocialMeter = false,
  showStageCode = false,
  isMobileDrawer = false,
}) => {
  return (
    <div className="flex flex-col h-full min-h-0 gap-2.5 select-none">
      <PresentNpcsCard
        session={session}
        onSelectContact={onSelectContact}
        onQuickAction={onQuickAction}
        selectedNpcName={selectedNpcName}
        showSocialMeter={showSocialMeter}
        showStageCode={showStageCode}
        isSheet={isMobileDrawer}
        className={isMobileDrawer ? 'flex-initial min-h-0' : 'min-h-0 flex-initial'}
      />
      <SceneStatusCard
        session={session}
        showStageCode={showStageCode}
        isSheet={isMobileDrawer}
        className={isMobileDrawer ? 'flex-initial min-h-0' : 'min-h-0 flex-initial'}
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

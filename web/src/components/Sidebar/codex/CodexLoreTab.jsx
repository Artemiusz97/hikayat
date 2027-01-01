import WorldPulseLoreSubTab from './WorldPulseLoreSubTab';
import EncyclopediaSubTab from './EncyclopediaSubTab';

const CodexLoreTab = ({
  subTab,
  worldPulse,
  worldScars = [],
  filteredLore,
  searchQuery,
  busyRumorId,
  onTrackRumor,
  onOpenWorldMap = null,
  isStreaming = false,
  processingTurn = false,
  session,
  encyclopedia,
}) => {
  if (subTab === 'encyclopedia') {
    return (
      <EncyclopediaSubTab
        encyclopedia={encyclopedia}
        searchQuery={searchQuery}
        scenario={session?.scenario || 'anomalous_incursions'}
      />
    );
  }

  return (
    <WorldPulseLoreSubTab
      worldPulse={worldPulse || session?.world_pulse}
      worldScars={worldScars}
      filteredLore={filteredLore}
      searchQuery={searchQuery}
      busyRumorId={busyRumorId}
      onTrackRumor={onTrackRumor}
      onOpenWorldMap={onOpenWorldMap}
      isStreaming={isStreaming}
      processingTurn={processingTurn}
      session={session}
    />
  );
};

export default CodexLoreTab;

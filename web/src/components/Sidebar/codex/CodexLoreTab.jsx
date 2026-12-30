import WorldPulseLoreSubTab from './WorldPulseLoreSubTab';
import EncyclopediaSubTab from './EncyclopediaSubTab';

const CodexLoreTab = ({
  subTab,
  worldPulse,
  filteredLore,
  searchQuery,
  busyRumorId,
  onTrackRumor,
  isStreaming = false,
  processingTurn = false,
  session,
  encyclopedia,
  archiveMode = undefined,
  onChangeArchiveMode = null,
  bestiary = null,
  includeAllGenres = undefined,
  onToggleIncludeAllGenres = null,
  onOpenHostileFactions = null,
}) => {
  if (subTab === 'encyclopedia') {
    return (
      <EncyclopediaSubTab
        encyclopedia={encyclopedia}
        searchQuery={searchQuery}
        archiveMode={archiveMode}
        onChangeArchiveMode={onChangeArchiveMode}
        scenario={session?.scenario || 'anomalous_incursions'}
        bestiary={bestiary}
        includeAllGenres={includeAllGenres}
        onToggleIncludeAllGenres={onToggleIncludeAllGenres}
        onOpenHostileFactions={onOpenHostileFactions}
      />
    );
  }

  return (
    <WorldPulseLoreSubTab
      worldPulse={worldPulse || session?.world_pulse}
      filteredLore={filteredLore}
      searchQuery={searchQuery}
      busyRumorId={busyRumorId}
      onTrackRumor={onTrackRumor}
      isStreaming={isStreaming}
      processingTurn={processingTurn}
      session={session}
    />
  );
};

export default CodexLoreTab;

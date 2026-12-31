import { Suspense, lazy } from 'react';
import { X } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import CharacterSheet from '../components/Sidebar/character/CharacterSheet';
import InventoryPanel from '../components/Sidebar/character/InventoryPanel';
import PartyWidget from '../components/Sidebar/character/PartyWidget';
import ContactsPanel from '../components/Sidebar/contacts/ContactsPanel';
import QuestLogPanel from '../components/Sidebar/quests/QuestLogPanel';
import CodexPanel from '../components/Sidebar/codex/CodexPanel';
import { MotionButton } from '../components/Common/MotionPrimitives';

const WorldMapModal = lazy(() => import('../components/Modals/WorldMapModal'));
const EntityContractsModal = lazy(() => import('../components/Modals/EntityContractsModal'));
const AcademicsTab = lazy(() => import('../components/Sidebar/academics/AcademicsTab'));

const GameLeftDrawerContent = ({
  leftPanel,
  utilityTabs,
  activeUtilityTab,
  setActiveUtilityTab,
  setHudField,
  worldMapTargetLocation,
  setWorldMapTargetLocation,
  setWorldMapExpandedOpen,
  setContractsModalOpen,
  setMerchantModalOpen,
  onOpenBountyBoard = null,
  session,
  user,
  character,
  inventory,
  codex,
  inCombat,
  isStreaming,
  processingTurn,
  allocateStatPoint,
  respecAttributes = null,
  refreshCharacter,
  handleAction,
  handleFastTravel,
  handleCastSpell,
  handleSessionLoaded,
  handleMessageContact,
  openWorldMap,
  targetContactName,
  setTargetContactName,
  targetContactPulse,
  setTargetContactPulse,
  handleConsumeTargetContact,
  targetItemId = null,
  targetItemPulse = 0,
  onConsumeTargetItem = null,
  targetSpellName = null,
  targetSpellPulse = 0,
  onConsumeTargetSpell = null,
  targetQuestSubTab = null,
  targetQuestSubTabPulse = 0,
  onConsumeTargetQuestSubTab = null,
  targetLoreName = null,
  targetLorePulse = 0,
  onConsumeTargetLore = null,
}) => {
  const { t } = useTranslation();

  if (leftPanel === 'map') {
    return (
      <Suspense fallback={<div className="p-4 text-xs text-gray-400">{t('common.loading', 'Loading...')}</div>}>
        <WorldMapModal
          mode="drawer"
          isOpen={true}
          onClose={() => {
            setWorldMapTargetLocation(null);
            setHudField('leftPanel', null);
          }}
          onExpandModal={() => {
            setHudField('leftPanel', null);
            setWorldMapExpandedOpen(true);
          }}
          session={session}
          user={user}
          onTravel={handleFastTravel}
          initialTargetLocation={worldMapTargetLocation}
          processingTurn={processingTurn}
        />
      </Suspense>
    );
  }

  const activeTabMeta =
    utilityTabs.find((tb) => tb.id === activeUtilityTab) || utilityTabs[0];

  const renderUtilityContent = () => {
    switch (activeUtilityTab) {
      case 'academics':
        return (
          <Suspense fallback={<div className="p-4 text-xs text-gray-400">{t('common.loading', 'Loading...')}</div>}>
            <AcademicsTab
              sessionId={session?.id}
              userId={user?.user_id}
              session={session}
            />
          </Suspense>
        );
      case 'contracts':
        return (
          <Suspense fallback={<div className="p-4 text-xs text-gray-400">{t('common.loading', 'Loading...')}</div>}>
            <EntityContractsModal
              mode="drawer"
              isOpen={true}
              onClose={() => setHudField('leftPanel', null)}
              onExpandModal={() => {
                setHudField('leftPanel', null);
                setContractsModalOpen(true);
              }}
              session={session}
              user={user}
              inCombat={inCombat}
              processingTurn={processingTurn}
              onAction={handleAction}
              onOpenWorldMap={(targetLoc) => openWorldMap(targetLoc)}
              onSessionUpdated={handleSessionLoaded}
              onContractMutated={() => {
                refreshCharacter();
                inventory.refreshInventory();
                codex.refreshCodex();
              }}
            />
          </Suspense>
        );
      case 'inventory':
        return (
          <InventoryPanel
            inventoryHook={inventory}
            onRefreshCharacter={refreshCharacter}
            onRefreshCodex={codex.refreshCodex}
            sessionId={session?.id}
            session={session}
            onAction={handleAction}
            inCombat={inCombat}
            currentUserId={user?.user_id}
            targetItemId={targetItemId}
            targetItemPulse={targetItemPulse}
            onConsumeTargetItem={onConsumeTargetItem}
          />
        );
      case 'party':
        return (
          <PartyWidget
            session={session}
            currentUserId={user?.user_id}
            onSessionUpdated={handleSessionLoaded}
          />
        );
      case 'contacts':
        return (
          <ContactsPanel
            codexHook={codex}
            session={session}
            user={user}
            onSessionUpdated={handleSessionLoaded}
            onMessageContact={handleMessageContact}
            onJumpToCharacterInCodex={(npcName) => {
              setTargetContactName(npcName);
              setTargetContactPulse((prev) => prev + 1);
              setActiveUtilityTab('codex');
            }}
            targetContactName={targetContactName}
            targetContactPulse={targetContactPulse}
            onConsumeTargetContact={handleConsumeTargetContact}
          />
        );
      case 'quests':
        return (
          <QuestLogPanel
            codexHook={codex}
            onRefreshCharacter={refreshCharacter}
            character={character}
            session={session}
            playerProfile={session?.player_profile || null}
            scenario={session?.scenario || character?.scenario}
            onOpenWorldMap={(targetLoc) => openWorldMap(targetLoc)}
            targetSubTab={targetQuestSubTab}
            targetSubTabPulse={targetQuestSubTabPulse}
            onConsumeTargetSubTab={onConsumeTargetQuestSubTab}
          />
        );
      case 'codex':
        return (
          <CodexPanel
            codexHook={codex}
            session={session}
            user={user}
            onSessionUpdated={handleSessionLoaded}
            onRefreshCharacter={refreshCharacter}
            onOpenMerchant={() => setMerchantModalOpen(true)}
            onOpenBountyBoard={onOpenBountyBoard}
            onOpenWorldMap={(targetLoc) => openWorldMap(targetLoc)}
            onTriggerAction={handleAction}
            targetContactName={targetContactName}
            targetContactPulse={targetContactPulse}
            onConsumeTargetContact={handleConsumeTargetContact}
            targetLoreName={targetLoreName}
            targetLorePulse={targetLorePulse}
            onConsumeTargetLore={onConsumeTargetLore}
            isStreaming={isStreaming}
            processingTurn={processingTurn}
            onJumpToSavedContact={(npcName) => {
              setTargetContactName(npcName);
              setTargetContactPulse((prev) => prev + 1);
              setActiveUtilityTab('contacts');
            }}
          />
        );
      case 'hero':
      default:
        return (
          <CharacterSheet
            character={
              session?.player_clothing_status && character
                ? {
                    ...character,
                    clothing_status: session.player_clothing_status,
                  }
                : character
            }
            session={session}
            scenario={session?.scenario || character?.scenario}
            playerProfile={session?.player_profile || null}
            onAllocateStat={allocateStatPoint}
            onRespecAttributes={respecAttributes}
            onCastSpell={handleCastSpell}
            onRefreshCharacter={refreshCharacter}
            processingTurn={processingTurn}
            targetSpellName={targetSpellName}
            targetSpellPulse={targetSpellPulse}
            onConsumeTargetSpell={onConsumeTargetSpell}
          />
        );
    }
  };

  return (
    <div className="flex flex-1 min-h-0 min-w-0 overflow-hidden">
      {/* Vertical Icon Rail */}
      <nav
        aria-label={t('nav.utility', 'Utilities')}
        className="w-[3.25rem] shrink-0 border-r border-fantasy-border/30 py-2 flex flex-col items-center gap-1.5"
      >
        {utilityTabs.map((tab) => {
          const Icon = tab.icon;
          const isActive = activeUtilityTab === tab.id;
          return (
            <MotionButton
              key={tab.id}
              onClick={() => setActiveUtilityTab(tab.id)}
              title={tab.label}
              aria-label={tab.label}
              aria-current={isActive ? 'page' : undefined}
              className={`relative w-10 h-10 rounded-xl grid place-items-center transition-colors ${
                isActive
                  ? 'bg-fantasy-accent text-black shadow-sm'
                  : 'text-gray-300 hover:text-gray-50 hover:bg-gray-500/15'
              }`}
            >
              <Icon size={18} />
              {tab.badge != null && (
                <span
                  className={`absolute -top-1 -right-1 min-w-[1.125rem] h-[1.125rem] px-1 rounded-full text-[11px] font-bold leading-[1.125rem] text-center ${
                    tab.badge === '!' || tab.alert
                      ? 'bg-emerald-400 text-black animate-pulse'
                      : isActive
                        ? 'bg-black/80 text-white'
                        : 'bg-gray-600 text-gray-100'
                  }`}
                >
                  {tab.badge}
                </span>
              )}
            </MotionButton>
          );
        })}
      </nav>

      {/* Borderless Utility Content Pane */}
      <div className="flex-1 min-w-0 flex flex-col min-h-0 overflow-hidden">
        <div className="px-3.5 py-1.5 border-b border-fantasy-border/25 flex items-center justify-between gap-2 shrink-0">
          <div className="flex items-center flex-wrap gap-2 min-w-0">
            <span className="text-xs font-semibold uppercase tracking-wider leading-snug text-fantasy-accent">
              {activeTabMeta?.label}
            </span>
            {activeTabMeta?.headerBadge && (
              <span
                data-testid="drawer-header-badge"
                className="text-[11px] font-mono font-semibold text-gray-200 bg-gray-500/15 px-2 py-0.5 rounded-full border border-fantasy-border/40 leading-snug"
              >
                {activeTabMeta.headerBadge}
              </span>
            )}
          </div>
          <MotionButton
            onClick={() => setHudField('leftPanel', null)}
            className="hk-icon-btn h-6 min-w-6 w-6 p-0 shrink-0"
            aria-label={t('common.close', 'Close')}
            title={t('common.close', 'Close')}
          >
            <X size={15} />
          </MotionButton>
        </div>
        <div
          className={
            activeUtilityTab === 'contracts'
              ? 'hk-utility-pane flex-auto min-h-0 flex flex-col overflow-hidden'
              : 'hk-utility-pane flex-auto min-h-0 overflow-y-auto overscroll-contain [scrollbar-gutter:stable] custom-scrollbar px-3.5 pt-2 pb-3.5 flex flex-col'
          }
        >
          {renderUtilityContent()}
        </div>
      </div>
    </div>
  );
};

export default GameLeftDrawerContent;

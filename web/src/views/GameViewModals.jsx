import { lazy } from 'react';
import { useTranslation } from 'react-i18next';
import ConfirmDialog from '../components/Common/ConfirmDialog';
import { LazyMount } from '../components/Common/MotionPrimitives';
import { isAnomalousScenarioKey } from '../utils/session';

const PhoneModal = lazy(() => import('../components/Phone/PhoneModal'));
const MerchantModal = lazy(() => import('../components/Modals/MerchantModal'));
const BountyBoardModal = lazy(() => import('../components/Modals/BountyBoardModal'));
const SavesModal = lazy(() => import('../components/Modals/SavesModal'));
const SettingsModal = lazy(() => import('../components/Modals/SettingsModal'));
const WorldMapModal = lazy(() => import('../components/Modals/WorldMapModal'));
const TurnHistoryModal = lazy(() => import('../components/Modals/TurnHistoryModal'));
const TimeSkipModal = lazy(() => import('../components/Modals/TimeSkipModal'));
const CalendarModal = lazy(() => import('../components/Modals/CalendarModal'));
const WeatherForecastModal = lazy(() => import('../components/Modals/WeatherForecastModal'));
const QuickBeltPopover = lazy(() => import('../components/Modals/QuickBeltPopover'));
const GiveGiftModal = lazy(() => import('../components/Modals/GiveGiftModal'));
const ExamineModal = lazy(() => import('../components/Modals/ExamineModal'));
const EntityContractsModal = lazy(() => import('../components/Modals/EntityContractsModal'));
const CommandPaletteModal = lazy(() => import('../components/Modals/CommandPaletteModal'));
const HotkeysCheatSheetModal = lazy(() => import('../components/Modals/HotkeysCheatSheetModal'));

const GameViewModals = ({
  session,
  setSession,
  user,
  authActions = null,
  character,
  inventory,
  codex,
  phone,
  settings,
  inCombat,
  onPreviewPriority = null,
  isStealthActive,
  processingTurn,
  rerollImage,
  rerollingImage,
  handleFastTravel,
  handleAction,
  handlePrefillAction,
  handleSessionLoaded,
  handleCheckpointLoaded = null,
  refreshCharacter,
  onSessionPatch = null,
  onCharacterImported = null,
  onOpenOfflineReader = null,
  tapestry = null,
  historyModalOpen,
  setHistoryModalOpen,
  historyTargetTurn = null,
  historyTargetPulse = 0,
  historyInitialQuery = '',
  historyInitialView = 'narration',
  onConsumeHistoryTarget = null,
  worldMapExpandedOpen,
  setWorldMapExpandedOpen,
  worldMapTargetLocation,
  setWorldMapTargetLocation,
  merchantModalOpen,
  setMerchantModalOpen,
  bountyBoardModalOpen = false,
  setBountyBoardModalOpen = null,
  bountyBoardFactionId = null,
  setBountyBoardFactionId = null,
  phoneModalOpen,
  setPhoneModalOpen,
  phoneTurnBusy = false,
  onTogglePhoneDock = null,
  phoneActiveApp = undefined,
  onPhoneActiveAppChange = null,
  preservePhoneAppOnOpen = false,
  phoneInitialNpc,
  setPhoneInitialNpc,
  savesModalOpen,
  setSavesModalOpen,
  settingsModalOpen,
  setSettingsModalOpen,
  settingsInitialTab = 'gameplay',
  examineModalOpen,
  setExamineModalOpen,
  quickBeltModalOpen,
  setQuickBeltModalOpen,
  useItemInitialTarget,
  setUseItemInitialTarget,
  giveGiftModalOpen,
  setGiveGiftModalOpen,
  giveGiftInitialTarget,
  setGiveGiftInitialTarget,
  contractsModalOpen,
  setContractsModalOpen,
  timeSkipModalOpen,
  setTimeSkipModalOpen,
  calendarModalOpen = false,
  setCalendarModalOpen = null,
  weatherModalOpen = false,
  setWeatherModalOpen = null,
  clockFormat = '24h',
  endSessionConfirmOpen,
  setEndSessionConfirmOpen,
  endingSessionBusy,
  onConfirmEndSession,
  commandPaletteOpen = false,
  setCommandPaletteOpen = null,
  hotkeysModalOpen = false,
  setHotkeysModalOpen = null,
  retryConfirmOpen = false,
  setRetryConfirmOpen = null,
  retryingBusy = false,
  onConfirmRetry = null,
  commandPaletteProps = null,
  proseEntityIndex = null,
  proseEntityLinks = true,
  entityJumpHandlers = null,
  speakingTurnId = null,
  speechSupported = false,
  onToggleReadAloudTurn = null,
  onPlayAllFromHistory = null,
  onStopSpeech = null,
}) => {
  const { t } = useTranslation();

  return (
    <>
      {/* Full Turn History Chronicle Modal */}
      <LazyMount open={historyModalOpen}>
        <TurnHistoryModal
          isOpen={historyModalOpen}
          onClose={() => {
            onConsumeHistoryTarget?.();
            setHistoryModalOpen(false);
          }}
          session={session}
          scenario={session?.scenario || character?.scenario}
          onRerollImage={rerollImage}
          rerollingImage={rerollingImage}
          showPercentages={(settings?.settings?.show_percentages ?? 1) === 1}
          entityIndex={proseEntityIndex}
          proseEntityLinks={proseEntityLinks}
          onEntityJump={entityJumpHandlers}
          speakingTurnId={speakingTurnId}
          speechSupported={speechSupported}
          onToggleReadAloudTurn={onToggleReadAloudTurn}
          onPlayAllFromHistory={onPlayAllFromHistory}
          onStopSpeech={onStopSpeech}
          targetTurnNumber={historyTargetTurn}
          targetTurnPulse={historyTargetPulse}
          initialQuery={historyInitialQuery}
          initialView={historyInitialView}
          userId={user?.id ?? null}
          onConsumeTargetTurn={onConsumeHistoryTarget}
        />
      </LazyMount>

      {/* Expanded Full-Screen World Atlas Modal */}
      <LazyMount open={worldMapExpandedOpen}>
        <WorldMapModal
          mode="modal"
          isOpen={worldMapExpandedOpen}
          onClose={() => {
            setWorldMapExpandedOpen(false);
            setWorldMapTargetLocation(null);
          }}
          session={session}
          user={user}
          onTravel={handleFastTravel}
          initialTargetLocation={worldMapTargetLocation}
          processingTurn={processingTurn}
        />
      </LazyMount>

      {/* Merchant Emporium Modal */}
      <LazyMount open={merchantModalOpen}>
        <MerchantModal
          isOpen={merchantModalOpen}
          onClose={() => setMerchantModalOpen(false)}
          session={session}
          user={user}
          onRefreshCodex={codex.refreshCodex}
          onSessionPatch={onSessionPatch}
          onTalkToClerk={(clerkName) => {
            setMerchantModalOpen(false);
            handlePrefillAction?.(
              t('merchant.talk_to_clerk_prompt', {
                name: clerkName,
                defaultValue: `Talk to ${clerkName}`,
              })
            );
          }}
          onQuickEquip={(itemId, slot) =>
            Promise.resolve(inventory?.equipItem?.(itemId, slot)).catch(() => null)
          }
          onQuickBeltPin={(pinKey) =>
            Promise.resolve(inventory?.toggleQuickBeltPin?.(pinKey)).catch(() => null)
          }
          onTransactionComplete={() => {
            refreshCharacter();
            inventory.refreshInventory();
          }}
        />
      </LazyMount>

      {/* Location-Gated Physical Notice Board / Faction Contracts Modal */}
      <LazyMount open={bountyBoardModalOpen}>
        <BountyBoardModal
          isOpen={bountyBoardModalOpen}
          onClose={() => {
            setBountyBoardModalOpen?.(false);
            setBountyBoardFactionId?.(null);
          }}
          codexHook={codex}
          session={session}
          factionId={bountyBoardFactionId}
          onRefreshCharacter={refreshCharacter}
        />
      </LazyMount>

      {/* Smartphone OS Modal (Floating/Overlay Mode) */}
      <LazyMount open={phoneModalOpen}>
        <PhoneModal
          isOpen={phoneModalOpen}
          onClose={() => setPhoneModalOpen(false)}
          phoneHook={phone}
          codexHook={codex}
          session={session}
          user={user}
          inCombat={inCombat}
          docked={false}
          turnBusy={phoneTurnBusy}
          onToggleDock={onTogglePhoneDock}
          controlledActiveApp={phoneActiveApp}
          onActiveAppChange={onPhoneActiveAppChange}
          preserveActiveAppOnOpen={preservePhoneAppOnOpen}
          imageGenMode={settings.settings?.image_gen_enabled}
          initialChatNpc={phoneInitialNpc}
          onClearInitialChatNpc={() => setPhoneInitialNpc(null)}
          onRefreshInventory={inventory.refreshInventory}
          onRefreshCodex={codex.refreshCodex}
          onRefreshCharacter={refreshCharacter}
          onSessionPatch={onSessionPatch}
          inventoryItems={inventory.items}
          onEquipItem={inventory.equipItem}
          onToggleQuickBeltPin={inventory.toggleQuickBeltPin}
        />
      </LazyMount>

      {/* Save / Load Checkpoints Modal */}
      <LazyMount open={savesModalOpen}>
        <SavesModal
          isOpen={savesModalOpen}
          onClose={() => setSavesModalOpen(false)}
          user={user}
          session={session}
          character={character}
          tapestry={tapestry}
          onSessionLoaded={handleCheckpointLoaded || handleSessionLoaded}
          onCharacterImported={onCharacterImported}
          onOpenOfflineReader={onOpenOfflineReader}
        />
      </LazyMount>

      {/* Chronicle Preferences & Streaming Settings Modal */}
      <LazyMount open={settingsModalOpen}>
        <SettingsModal
          isOpen={settingsModalOpen}
          onClose={() => setSettingsModalOpen(false)}
          settingsHook={settings}
          user={user}
          session={session}
          character={character}
          tapestry={tapestry}
          onOpenSaves={() => {
            setSettingsModalOpen(false);
            setSavesModalOpen(true);
          }}
          initialTab={settingsInitialTab}
          authActions={authActions}
          onAction={handleAction}
          inCombat={inCombat}
          processingTurn={processingTurn}
          onSessionUpdated={handleCheckpointLoaded || handleSessionLoaded}
          onRefreshCharacter={refreshCharacter}
          onRefreshCodex={codex.refreshCodex}
          onImageModeSaved={(nextMode) => {
            if (session) {
              setSession((prev) => (prev ? { ...prev, image_gen_enabled: nextMode } : prev));
              phone.refreshPhone?.();
            }
          }}
        />
      </LazyMount>

      {/* Zero-Turn Async Examine / Intel Modal */}
      <LazyMount open={examineModalOpen}>
        <ExamineModal
          isOpen={examineModalOpen}
          onClose={() => setExamineModalOpen(false)}
          session={session}
          user={user}
          inCombat={inCombat}
          processing={processingTurn}
          onTargetUseItem={(target) => {
            setExamineModalOpen(false);
            setUseItemInitialTarget(target);
            setQuickBeltModalOpen(true);
          }}
          onTargetGiveGift={(target) => {
            setExamineModalOpen(false);
            setGiveGiftInitialTarget(target);
            setGiveGiftModalOpen(true);
          }}
          onPickupItem={(rawName, displayName) => {
            setExamineModalOpen(false);
            handleAction({
              choice_index: null,
              direct_choice: {
                label: t('examine.pickup_action_label', {
                  item: displayName || rawName,
                  defaultValue: `Pick up ${displayName || rawName}`,
                }),
                pickup_item_name: rawName,
                stat: 'FREE',
                requirement: 0,
              },
            });
          }}
          onPropAction={(payload) => {
            setExamineModalOpen(false);
            handleAction(payload);
          }}
          onPrefillAction={(txt) => {
            setExamineModalOpen(false);
            if (handlePrefillAction) {
              handlePrefillAction(txt);
            }
          }}
          onOpenWorldMap={(locName) => {
            setWorldMapTargetLocation(locName);
            setWorldMapExpandedOpen(true);
          }}
        />
      </LazyMount>

      {/* Contextual Use Item Modal */}
      <LazyMount open={quickBeltModalOpen}>
        <QuickBeltPopover
          isOpen={quickBeltModalOpen}
          onClose={() => {
            onPreviewPriority?.(null);
            setQuickBeltModalOpen(false);
          }}
          items={inventory?.items}
          inventoryHook={inventory}
          session={session}
          character={character}
          currentUserId={user?.user_id}
          presentNpcs={session?.current_npcs || []}
          inCombat={inCombat}
          onPreviewPriority={onPreviewPriority}
          isStealthActive={isStealthActive}
          initialTarget={useItemInitialTarget}
          onClearInitialTarget={() => setUseItemInitialTarget(null)}
          onAction={handleAction}
          onRefreshCharacter={refreshCharacter}
          processing={processingTurn}
        />
      </LazyMount>

      {/* Give Gift / Transfer Item Modal */}
      <LazyMount open={giveGiftModalOpen}>
        <GiveGiftModal
          isOpen={giveGiftModalOpen}
          onClose={() => setGiveGiftModalOpen(false)}
          items={inventory?.items}
          inventoryHook={inventory}
          session={session}
          presentNpcs={session?.current_npcs || []}
          currentUserId={user?.user_id}
          initialTarget={giveGiftInitialTarget}
          onClearInitialTarget={() => setGiveGiftInitialTarget(null)}
          onAction={handleAction}
          processing={processingTurn}
        />
      </LazyMount>

      {/* Entity Contracts & Devil Pacts Modal */}
      {isAnomalousScenarioKey(session?.scenario) && (
        <LazyMount open={contractsModalOpen}>
          <EntityContractsModal
            isOpen={contractsModalOpen}
            onClose={() => setContractsModalOpen(false)}
            session={session}
            user={user}
            inCombat={inCombat}
            processingTurn={processingTurn}
            onAction={handleAction}
            onOpenWorldMap={(targetLoc) => {
              setContractsModalOpen(false);
              setWorldMapTargetLocation?.(targetLoc);
              setWorldMapExpandedOpen?.(true);
            }}
            onSessionUpdated={handleSessionLoaded}
            onContractMutated={() => {
              refreshCharacter();
              inventory.refreshInventory();
              codex.refreshCodex();
            }}
          />
        </LazyMount>
      )}

      {/* Chronos Dial Time Skip Modal */}
      <LazyMount open={timeSkipModalOpen}>
        <TimeSkipModal
          isOpen={timeSkipModalOpen}
          onClose={() => setTimeSkipModalOpen(false)}
          session={session}
          character={character}
          phoneHook={phone}
          onAction={handleAction}
          processing={processingTurn}
          userId={user?.user_id}
          onSessionPatch={onSessionPatch}
        />
      </LazyMount>

      {/* Four-Season Almanac & Calendar Modal */}
      <LazyMount open={calendarModalOpen}>
        <CalendarModal
          isOpen={calendarModalOpen}
          onClose={() => setCalendarModalOpen?.(false)}
          session={session}
          userId={user?.user_id}
          character={character}
          clockFormat={clockFormat}
          onSessionPatch={onSessionPatch}
          onSessionUpdated={handleCheckpointLoaded || handleSessionLoaded}
          onRefreshCharacter={refreshCharacter}
          onSwitchToWeather={() => {
            setCalendarModalOpen?.(false);
            setWeatherModalOpen?.(true);
          }}
        />
      </LazyMount>

      {/* Weather & 7-Day Forecast Modal */}
      <LazyMount open={weatherModalOpen}>
        <WeatherForecastModal
          isOpen={weatherModalOpen}
          onClose={() => setWeatherModalOpen?.(false)}
          session={session}
          onSwitchToCalendar={() => {
            setWeatherModalOpen?.(false);
            setCalendarModalOpen?.(true);
          }}
        />
      </LazyMount>

      <ConfirmDialog
        isOpen={endSessionConfirmOpen}
        onClose={() => setEndSessionConfirmOpen(false)}
        onConfirm={onConfirmEndSession}
        busy={endingSessionBusy}
        tone="danger"
        title={t('dashboard.confirm_end_session_title', 'End Adventure Session?')}
        message={t('dashboard.confirm_end_session', 'End this adventure session?')}
        confirmLabel={t('dashboard.end', 'End')}
      />

      <ConfirmDialog
        isOpen={Boolean(retryConfirmOpen)}
        onClose={() => setRetryConfirmOpen?.(false)}
        onConfirm={onConfirmRetry}
        busy={retryingBusy}
        tone="warn"
        title={t('hotkeys.confirm_retry_title', 'Re-roll Current Turn?')}
        message={t(
          'hotkeys.confirm_retry_msg',
          'Discard the current turn narration and choices and generate a new version?'
        )}
        confirmLabel={t('actions.reroll', 'Re-roll')}
      />

      <LazyMount open={commandPaletteOpen}>
        <CommandPaletteModal
          isOpen={commandPaletteOpen}
          onClose={() => setCommandPaletteOpen?.(false)}
          session={session}
          character={character}
          inventory={inventory}
          codex={codex}
          inCombat={inCombat}
          processingTurn={processingTurn}
          {...(commandPaletteProps || {})}
        />
      </LazyMount>

      <LazyMount open={hotkeysModalOpen}>
        <HotkeysCheatSheetModal
          isOpen={hotkeysModalOpen}
          onClose={() => setHotkeysModalOpen?.(false)}
        />
      </LazyMount>
    </>
  );
};

export default GameViewModals;

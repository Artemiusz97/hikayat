import { forwardRef, useEffect, useImperativeHandle, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Lock, RefreshCw, Smartphone, Loader2 } from 'lucide-react';
import { apiCall } from '../../api/client';
import { AcrylicPanel, CollapsibleSection, MotionButton } from '../Common/MotionPrimitives';
import { resolveDialoguePartnerList } from '../../utils/npcProfile';
import { playSfx, unlockAudio } from '../../utils/audioEngine';
import { useCustomActionDraft } from '../../hooks/useCustomActionDraft';
import { resolveChoiceActionLens, resolveChoiceSocialCategory } from './actionLens';
import {
  DEFAULT_DECK_ATTACKS,
  DEFAULT_DECK_TACTICS,
  EMPTY_DECK_SPELLS,
  detectMerchantAvailableClient,
} from './choiceHelpers';
import CombatDeckGrid from './CombatDeckGrid';
import ChoiceList from './ChoiceList';
import SchoolClassBanner from './SchoolClassBanner';
import ActionPanelToolbar from './ActionPanelToolbar';

const ActionPanel = forwardRef(({
  choices,
  session,
  character = null,
  currentUserId = null,
  selectedCombatTarget,
  onSelectCombatTarget,
  onAction,
  onRetry,
  onOpenMerchant,
  bountyBoardAvailable = false,
  bountyBoardLabel = '',
  bountyBoardEmoji = '📋',
  bountyBoardLockedReason = null,
  onOpenBountyBoard = null,
  onClosePhone,
  phoneOpen,
  phoneDocked = false,
  phoneSendingChat = false,
  showPercentages = true,
  showEnemyHp = true,
  showEnemyIntent = true,
  showSocialMeter: _showSocialMeter = false,
  processing,
  pendingAction,
  isStreaming,
  actionError,
  clearActionError,
  onReloadSession = null,
  onSessionUpdate = null,
  onExitToDashboard = null,
  collapsed = undefined,
  onToggleCollapse = null,
  prefillActionText = '',
  prefillActionPulse = 0,
  onConsumePrefillAction = null,
  onPreviewPriority = null,
  previewClearValue = 0,
  showInlineTargetPills = true,
  showInlineEnemyCard = true,
  inventoryItems = null,
  pinnedQuickBeltKeys = [],
}, ref) => {
  const { t } = useTranslation();
  const {
    value: customAction,
    setValue: setCustomAction,
    commitSubmitted,
    handleKeyDown: handleCustomKeyDown,
  } = useCustomActionDraft(session?.id);
  const customInputRef = useRef(null);
  const prefillFocusFrameRef = useRef(null);
  const deckTriggerRef = useRef(null);
  const [combatTab, setCombatTab] = useState('attacks');
  const [activeLens, setActiveLens] = useState('all');
  const [activeSocialCategory, setActiveSocialCategory] = useState('all');
  const [isChoicesCollapsed, setIsChoicesCollapsed] = useState(false);
  const [isCustomCollapsed, setIsCustomCollapsed] = useState(false);
  const [reloading, setReloading] = useState(false);
  const [reloadError, setReloadError] = useState(null);

  useEffect(() => () => {
    if (prefillFocusFrameRef.current) {
      cancelAnimationFrame(prefillFocusFrameRef.current);
      prefillFocusFrameRef.current = null;
    }
  }, []);

  useEffect(() => {
    setActiveLens('all');
    setActiveSocialCategory('all');
  }, [session?.id, session?.turn_count]);

  useEffect(() => {
    if (prefillActionPulse > 0 && prefillActionText) {
      setIsCustomCollapsed(false);
      setCustomAction(prefillActionText);
      if (onConsumePrefillAction) onConsumePrefillAction();
      if (prefillFocusFrameRef.current) cancelAnimationFrame(prefillFocusFrameRef.current);
      prefillFocusFrameRef.current = requestAnimationFrame(() => {
        prefillFocusFrameRef.current = null;
        if (customInputRef.current) {
          customInputRef.current.focus();
        }
      });
    }
  }, [prefillActionPulse, prefillActionText, onConsumePrefillAction, setCustomAction]);

  const isCollapsed = collapsed !== undefined ? collapsed : isChoicesCollapsed;
  const handleToggleCollapse = () => {
    if (onToggleCollapse) onToggleCollapse();
    else setIsChoicesCollapsed((prev) => !prev);
  };
  const isPhoneBlocking = Boolean((phoneOpen && !phoneDocked) || phoneSendingChat);
  const isBusy = processing || isStreaming || isPhoneBlocking;
  const isRetryBusy = processing || isStreaming || isPhoneBlocking;

  const isChoicePending = (choice, idx) => {
    if (!processing || !pendingAction) return false;
    if (idx !== undefined && pendingAction.choice_index !== undefined && pendingAction.choice_index === idx) {
      return true;
    }
    const dc = pendingAction.direct_choice;
    if (!dc || !choice) return false;
    if (dc === choice) return true;
    if (dc.label && choice.label && dc.label === choice.label) return true;
    if (dc.name && choice.name && dc.name === choice.name) return true;
    if (dc.text && choice.text && dc.text === choice.text) return true;
    return false;
  };

  const livingEnemies = (session?.nearby_enemies || session?.monsters || []).filter(
    (e) => e && e.name && (e.hp ?? 1) > 0
  );
  const activeBarrier =
    session?.active_threshold_barrier &&
    typeof session.active_threshold_barrier === 'object' &&
    (session.active_threshold_barrier.barrier_node_id || session.active_threshold_barrier.label)
      ? session.active_threshold_barrier
      : null;
  const inCombat = Boolean(session?.is_in_combat || livingEnemies.length > 0);
  const activeDialoguePartners = !inCombat ? resolveDialoguePartnerList(session) : [];
  const activeTargetObj =
    livingEnemies.find((e) => e.name === selectedCombatTarget || (e.id && String(e.id) === String(selectedCombatTarget))) || livingEnemies[0] || null;
  const selectedTargetName = activeTargetObj?.name || selectedCombatTarget || null;

  const {
    available: merchantAvailable,
    label: merchantActionLabel,
    closedVisible: merchantClosedVisible,
    closedMessage: merchantClosedMessage,
  } = detectMerchantAvailableClient(session, inCombat);

  const combatDeck = useMemo(
    () => session?.combat_decks_by_target?.[selectedTargetName] || session?.combat_deck || {},
    [session?.combat_decks_by_target, session?.combat_deck, selectedTargetName]
  );
  const deckAttacks = useMemo(() => combatDeck.attacks || DEFAULT_DECK_ATTACKS, [combatDeck.attacks]);
  const deckSpells = useMemo(
    () => combatDeck.spells || combatDeck.magic || EMPTY_DECK_SPELLS,
    [combatDeck.spells, combatDeck.magic]
  );
  const deckTactics = useMemo(() => combatDeck.tactics || DEFAULT_DECK_TACTICS, [combatDeck.tactics]);
  const fleeChoice = combatDeck.flee || {
    label: '🏃 Flee Battle',
    text: 'Attempt to disengage and flee from combat!',
    stat: 'AGI',
    action_type: 'flee',
  };

  const handleCycleTarget = () => {
    if (livingEnemies.length <= 1 || !onSelectCombatTarget) return;
    const idx = livingEnemies.findIndex((e) => e.name === selectedTargetName);
    const next = livingEnemies[(idx + 1) % livingEnemies.length];
    if (next) onSelectCombatTarget(next.name);
  };

  const handleCustomSubmit = (e) => {
    e.preventDefault();
    if (customAction.trim() && !isBusy) {
      const text = customAction.trim();
      unlockAudio();
      playSfx('choiceClick');
      onAction({
        custom_action_text: text,
        custom_text: text,
        combat_target: inCombat ? selectedTargetName : null,
      });
      commitSubmitted(text);
    }
  };

  const isGameOver = Boolean(session?.status === 'finished' || session?.is_game_over);

  const indexedChoices = useMemo(
    () =>
      (Array.isArray(choices) ? choices : []).map((choice, originalIndex) => ({
        choice,
        originalIndex,
        lens: resolveChoiceActionLens(choice),
        socialCategory: resolveChoiceSocialCategory(choice),
      })),
    [choices]
  );

  const socialCategoryCounts = useMemo(() => {
    const counts = {
      all: indexedChoices.length,
      quest: 0,
      friendly: 0,
      funny: 0,
      deep: 0,
      flirty: 0,
      lewd: 0,
      bold: 0,
      utility: 0,
      exit: 0,
    };
    indexedChoices.forEach((entry) => {
      if (entry.socialCategory && entry.socialCategory in counts && entry.socialCategory !== 'all') {
        counts[entry.socialCategory] += 1;
      }
    });
    return counts;
  }, [indexedChoices]);

  const hasAnySocialCategory = useMemo(
    () => indexedChoices.some((entry) => Boolean(entry.socialCategory)),
    [indexedChoices]
  );
  const useDialogueCategoryFilters =
    activeDialoguePartners.length > 0 && indexedChoices.length >= 6 && hasAnySocialCategory;

  const lensCounts = useMemo(() => {
    const counts = { all: indexedChoices.length, quest: 0, social: 0, room: 0, travel: 0 };
    indexedChoices.forEach((entry) => {
      if (entry.lens in counts && entry.lens !== 'all') {
        counts[entry.lens] += 1;
      }
    });
    return counts;
  }, [indexedChoices]);

  const effectiveLens =
    activeLens !== 'all' && (lensCounts[activeLens] || 0) === 0 ? 'all' : activeLens;
  const effectiveSocialCategory =
    activeSocialCategory !== 'all' && (socialCategoryCounts[activeSocialCategory] || 0) === 0
      ? 'all'
      : activeSocialCategory;

  const visibleNonCombatChoices = useMemo(
    () =>
      useDialogueCategoryFilters
        ? effectiveSocialCategory === 'all'
          ? indexedChoices
          : indexedChoices.filter((entry) => entry.socialCategory === effectiveSocialCategory)
        : effectiveLens === 'all'
          ? indexedChoices
          : indexedChoices.filter((entry) => entry.lens === effectiveLens),
    [useDialogueCategoryFilters, effectiveSocialCategory, effectiveLens, indexedChoices]
  );

  useImperativeHandle(
    ref,
    () => ({
      triggerVisibleChoice: (visibleIdx) => {
        if (
          typeof visibleIdx !== 'number' ||
          visibleIdx < 0 ||
          visibleIdx >= 9 ||
          isBusy ||
          isGameOver ||
          isCollapsed
        ) {
          return false;
        }
        if (inCombat) {
          if (deckTriggerRef.current) {
            return Boolean(deckTriggerRef.current(visibleIdx));
          }
          if (combatTab === 'choices') {
            const targetChoice = (choices || [])[visibleIdx];
            if (!targetChoice) return false;
            unlockAudio();
            playSfx('choiceClick');
            onAction({
              choice_index: visibleIdx,
              direct_choice: targetChoice,
              combat_target: selectedTargetName,
            });
            return true;
          }
          const activeList =
            combatTab === 'attacks'
              ? deckAttacks
              : combatTab === 'spells'
                ? deckSpells
                : deckTactics;
          const targetItem = activeList[visibleIdx];
          if (!targetItem || targetItem.can_afford === false) return false;
          unlockAudio();
          playSfx('choiceClick');
          onAction({
            direct_choice: targetItem,
            combat_target: selectedTargetName,
          });
          return true;
        }
        const entry = visibleNonCombatChoices[visibleIdx];
        if (!entry) return false;
        unlockAudio();
        playSfx('choiceClick');
        onAction({
          choice_index: entry.originalIndex,
          direct_choice: entry.choice,
        });
        return true;
      },
      focusCustomAction: () => {
        if (isBusy || isGameOver) return;
        setIsCustomCollapsed(false);
        if (!isCustomCollapsed && customInputRef.current) {
          customInputRef.current.focus();
          return;
        }
        if (prefillFocusFrameRef.current) cancelAnimationFrame(prefillFocusFrameRef.current);
        prefillFocusFrameRef.current = requestAnimationFrame(() => {
          prefillFocusFrameRef.current = null;
          customInputRef.current?.focus();
        });
      },
    }),
    [
      isBusy,
      isGameOver,
      isCollapsed,
      inCombat,
      combatTab,
      choices,
      deckAttacks,
      deckSpells,
      deckTactics,
      selectedTargetName,
      visibleNonCombatChoices,
      onAction,
      isCustomCollapsed,
    ]
  );

  const totalChoiceCount =
    (choices?.length || 0) +
    (!inCombat && merchantAvailable && onOpenMerchant ? 1 : 0) +
    (!inCombat && bountyBoardAvailable && onOpenBountyBoard ? 1 : 0);

  const handleReloadCheckpoint = async () => {
    setReloading(true);
    setReloadError(null);
    try {
      const uid = session?.character?.user_id || session?.host_user_id || session?.user_id;
      if (!uid) {
        setReloadError(t('game_over.no_user', 'User ID not identified.'));
        return;
      }
      const savesRes = await apiCall(`/api/saves/${uid}`);
      const saves = savesRes?.saves || [];
      if (saves.length > 0) {
        saves.sort((a, b) => (b.saved_at || 0) - (a.saved_at || 0));
        const latestSlot = saves[0].slot_name;
        const loadRes = await apiCall('/api/saves/load', {
          method: 'POST',
          body: JSON.stringify({ user_id: uid, slot_name: latestSlot }),
        });
        if (onReloadSession) {
          onReloadSession(loadRes?.session || loadRes?.loaded || null);
        }
      } else {
        setReloadError(t('game_over.no_saves', 'No saved checkpoints found. Please return to dashboard.'));
      }
    } catch (err) {
      setReloadError(err?.message || 'Failed to reload save');
    } finally {
      setReloading(false);
    }
  };

  if (isGameOver) {
    return (
      <AcrylicPanel variant="panel" origin="bottom" className="shrink-0 w-full min-w-0 border-red-500/50 px-4 py-4 md:py-5 z-20 text-center">
        <div className="max-w-md mx-auto flex flex-col items-center gap-3">
          <div className="text-xl sm:text-2xl md:text-3xl font-rpg text-red-500 tracking-wider">
            💀 {t('game_over.title', 'DEFEAT & GAME OVER')}
          </div>
          <p className="text-xs md:text-sm text-gray-300 font-serif italic">
            {session?.epilogue || session?.extra?.epilogue || t('game_over.subtitle', 'The journey has met a grim end. Your courage remains etched in memory.')}
          </p>
          {reloadError && (
            <div className="text-xs text-red-400 bg-red-950/60 px-3 py-1 rounded border border-red-800">
              {reloadError}
            </div>
          )}
          <div className="flex items-center flex-wrap justify-center gap-3 mt-1">
            <MotionButton
              onClick={handleReloadCheckpoint}
              disabled={reloading}
              className="hk-btn bg-red-700 hover:bg-red-600 text-white text-xs md:text-sm disabled:opacity-50"
            >
              {reloading ? <Loader2 size={14} className="animate-spin" /> : <RefreshCw size={14} />}
              <span>{t('game_over.reload_checkpoint', 'Reload Latest Checkpoint')}</span>
            </MotionButton>
            <MotionButton
              onClick={() => {
                if (onExitToDashboard) onExitToDashboard();
              }}
              className="hk-btn hk-btn-ghost text-xs md:text-sm"
            >
              <span>{t('game_over.return_dashboard', 'Return to Dashboard')}</span>
            </MotionButton>
          </div>
        </div>
      </AcrylicPanel>
    );
  }

  return (
    <AcrylicPanel variant="panel" origin="bottom" className="shrink-0 w-full min-w-0 px-3 sm:px-4 py-2 sm:py-2.5 z-20">
      <div className="w-full min-w-0 flex flex-col gap-1.5 sm:gap-2">
        {isPhoneBlocking && (
          <div className="flex items-center justify-between bg-pink-500/15 border border-pink-500/45 px-3 py-1.5 rounded-lg text-xs text-pink-200">
            <span className="flex items-center gap-1.5 font-semibold">
              <Smartphone size={14} className="text-pink-400 animate-pulse" />
              <span>
                {phoneSendingChat
                  ? t('actions.phone_sending_dm', 'Sending phone message...')
                  : t('actions.phone_open')}
              </span>
            </span>
            {onClosePhone && phoneOpen && !phoneDocked && !phoneSendingChat && (
              <MotionButton
                onClick={onClosePhone}
                className="hk-chip bg-pink-500/25 hover:bg-pink-500/40 text-pink-100 text-[11px] font-bold cursor-pointer py-1 h-auto"
              >
                {t('actions.close_phone')}
              </MotionButton>
            )}
          </div>
        )}

        {actionError && (
          <div className="flex items-center justify-between bg-red-950/80 border border-red-700/80 px-3 py-1.5 rounded-lg text-xs text-red-200 shadow-md">
            <div className="flex items-center gap-2 min-w-0">
              <span className="text-red-400 font-bold shrink-0">⚠️ Error:</span>
              <span className="truncate">{actionError}</span>
            </div>
            {clearActionError && (
              <button
                type="button"
                onClick={clearActionError}
                className="text-gray-400 hover:text-white text-xs px-2 py-0.5 rounded hover:bg-white/10 shrink-0 ml-2"
              >
                ✕
              </button>
            )}
          </div>
        )}

        <CollapsibleSection isOpen={!isCollapsed}>
          {(!inCombat && activeBarrier) && (
            <div
              className="mb-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 px-2.5 py-1.5 rounded-lg border text-xs bg-amber-950/35 border-amber-500/40 text-amber-100"
              title={activeBarrier?.label || t('scene.threshold_barrier_badge', 'Locked Threshold')}
            >
              <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-amber-200 max-w-full min-w-0">
                <Lock size={11} className="shrink-0" aria-hidden="true" />
                <span className="whitespace-normal break-words">
                  {activeBarrier.label || activeBarrier.node_name || t('scene.threshold_barrier_badge', 'Locked Threshold')}
                </span>
              </span>
            </div>
          )}

          {inCombat ? (
            <CombatDeckGrid
              session={session}
              character={character || session?.character || null}
              currentUserId={currentUserId}
              livingEnemies={livingEnemies}
              activeTargetObj={activeTargetObj}
              selectedTargetName={selectedTargetName}
              onSelectTarget={onSelectCombatTarget}
              onCycleTarget={handleCycleTarget}
              combatTab={combatTab}
              setCombatTab={setCombatTab}
              equippedWeaponSummary={combatDeck.equipped_weapon_summary || null}
              stanceTags={combatDeck.stance_tags || null}
              showInlineTargetPills={showInlineTargetPills}
              showInlineEnemyCard={showInlineEnemyCard}
              clearPreviewValue={previewClearValue}
              choices={choices}
              deckAttacks={deckAttacks}
              deckSpells={deckSpells}
              deckTactics={deckTactics}
              inventoryItems={inventoryItems ?? session?.inventory ?? []}
              pinnedQuickBeltKeys={pinnedQuickBeltKeys}
              deckTriggerRef={deckTriggerRef}
              fleeChoice={fleeChoice}
              showPercentages={showPercentages}
              showEnemyHp={showEnemyHp}
              showEnemyIntent={showEnemyIntent}
              processing={processing}
              isBusy={isBusy}
              isRetryBusy={isRetryBusy}
              isChoicePending={isChoicePending}
              onAction={onAction}
              onRetry={onRetry}
              onSessionUpdate={onSessionUpdate}
              onPreviewPriority={onPreviewPriority}
            />
          ) : (
            <>
              {Boolean(session?.school_class_prompt) && (
                <SchoolClassBanner
                  prompt={session.school_class_prompt}
                  disabled={isBusy}
                  onSubmit={(choicePayload) => {
                    if (!onAction || isBusy) return;
                    unlockAudio();
                    playSfx('choiceClick');
                    onAction({
                      intent: choicePayload.intent,
                      sub_intent: choicePayload.sub_intent,
                      session_slot: choicePayload.session_slot,
                      label: choicePayload.label,
                      direct_choice: choicePayload,
                    });
                  }}
                />
              )}
              <ChoiceList
                session={session}
                choices={choices}
                indexedChoices={indexedChoices}
                visibleNonCombatChoices={visibleNonCombatChoices}
                lensCounts={lensCounts}
                effectiveLens={effectiveLens}
                setActiveLens={setActiveLens}
                useDialogueCategoryFilters={useDialogueCategoryFilters}
                socialCategoryCounts={socialCategoryCounts}
                effectiveSocialCategory={effectiveSocialCategory}
                setActiveSocialCategory={setActiveSocialCategory}
                processing={processing}
                isBusy={isBusy}
                isRetryBusy={isRetryBusy}
                isChoicePending={isChoicePending}
                showPercentages={showPercentages}
                merchantAvailable={merchantAvailable}
                merchantActionLabel={merchantActionLabel}
                merchantClosedVisible={merchantClosedVisible}
                merchantClosedMessage={merchantClosedMessage}
                onAction={onAction}
                onRetry={onRetry}
                onOpenMerchant={onOpenMerchant}
                bountyBoardAvailable={bountyBoardAvailable}
                bountyBoardLabel={bountyBoardLabel}
                bountyBoardEmoji={bountyBoardEmoji}
                bountyBoardLockedReason={bountyBoardLockedReason}
                onOpenBountyBoard={onOpenBountyBoard}
              />
            </>
          )}
        </CollapsibleSection>

        <ActionPanelToolbar
          isCollapsed={isCollapsed}
          handleToggleCollapse={handleToggleCollapse}
          totalChoiceCount={totalChoiceCount}
          onRetry={onRetry}
          isRetryBusy={isRetryBusy}
          session={session}
          processing={processing}
          composerProps={{
            customInputRef,
            customAction,
            setCustomAction,
            handleCustomKeyDown,
            handleCustomSubmit,
            isCustomCollapsed,
            setIsCustomCollapsed,
            isBusy,
            processing,
            isStreaming,
            phoneOpen,
            phoneDocked,
            phoneSendingChat,
            pendingAction,
          }}
        />
      </div>
    </AcrylicPanel>
  );
});

ActionPanel.displayName = 'ActionPanel';

export default ActionPanel;

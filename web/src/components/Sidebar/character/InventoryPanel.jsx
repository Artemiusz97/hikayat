import { useEffect, useId, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { X } from 'lucide-react';
import CurrencyBadge from '../../Common/CurrencyBadge';
import { getAllowedUseActions } from '../../../utils/consumables';
import BackpackTab from './BackpackTab';
import EquipmentExpandedModal from './EquipmentExpandedModal';
import EquipmentTab from './EquipmentTab';
import { getEffectiveVisibleSlots } from './equipmentHelpers';

const InventoryPanel = ({
  inventoryHook,
  onRefreshCharacter,
  onRefreshCodex,
  sessionId,
  session,
  onAction = null,
  inCombat = false,
  currentUserId = null,
  targetItemId = null,
  targetItemPulse = 0,
  onConsumeTargetItem = null,
}) => {
  const { t } = useTranslation();
  const {
    items = [],
    equipment = {},
    visibleSlots = [],
    slotStates = {},
    combatStance = null,
    combatSummary = null,
    capacity = 10,
    propertyBonusSlots = 0,
    usedSlots = 0,
    isOverCapacity = false,
    gold = 0,
    loading = false,
    equipItem,
    unequipSlot,
    swapHands,
    dropItem,
    useItem: applyUseItem,
  } = inventoryHook || {};

  const [activeTab, setActiveTab] = useState('backpack');
  const [selectedSlot, setSelectedSlot] = useState(null);
  const [expandedOpen, setExpandedOpen] = useState(false);
  const [actionInProgress, setActionInProgress] = useState(null);
  const [inspectedItemId, setInspectedItemId] = useState(null);
  const [useFeedback, setUseFeedback] = useState(null);
  const tabBaseId = useId();
  const backpackTabRef = useRef(null);
  const equipmentTabRef = useRef(null);

  const effectiveVisibleSlots = useMemo(
    () => getEffectiveVisibleSlots(visibleSlots, equipment),
    [visibleSlots, equipment]
  );

  useEffect(() => {
    if (
      selectedSlot &&
      effectiveVisibleSlots.length > 0 &&
      !effectiveVisibleSlots.includes(selectedSlot) &&
      !equipment?.[selectedSlot]
    ) {
      setSelectedSlot(null);
    }
  }, [selectedSlot, effectiveVisibleSlots, equipment]);

  useEffect(() => {
    if (!targetItemPulse || targetItemId === null || targetItemId === undefined) return;
    const match = (items || []).find((it) => it && String(it.id) === String(targetItemId));
    if (match?.equipped) {
      setActiveTab('equipment');
      const eqEntry = Object.entries(equipment || {}).find(
        ([, eq]) => eq && String(eq.id) === String(targetItemId)
      );
      const resolvedSlot = eqEntry?.[0] || match.slot || null;
      if (resolvedSlot) {
        setSelectedSlot(resolvedSlot);
      }
    } else {
      setActiveTab('backpack');
      setInspectedItemId(targetItemId);
    }
    onConsumeTargetItem?.();
  }, [targetItemPulse, targetItemId, items, equipment, onConsumeTargetItem]);

  const handleEquip = async (itemId, targetSlot) => {
    if (!equipItem) return;
    setActionInProgress(itemId);
    setUseFeedback(null);
    try {
      const res = await equipItem(itemId, targetSlot);
      const displaced =
        Array.isArray(res?.unequipped_items) && res.unequipped_items.length > 0
          ? res.unequipped_items
          : res?.unequipped_previous
            ? [res.unequipped_previous]
            : [];
      if (displaced.length > 0) {
        const names = displaced
          .map((it) => (typeof it === 'string' ? it : it?.name))
          .filter(Boolean)
          .join(', ');
        if (names) {
          setUseFeedback({
            type: 'swap',
            text: t('inventory.swapped_out_notice', {
              items: names,
              defaultValue: `Swapped out: ${names}`,
            }),
          });
        }
      }
      if (onRefreshCharacter) onRefreshCharacter();
    } catch (err) {
      setUseFeedback({ type: 'error', text: err.message || 'Failed to equip item' });
    } finally {
      setActionInProgress(null);
    }
  };

  const handleUnequip = async (slot) => {
    if (!unequipSlot) return;
    setActionInProgress(slot);
    setUseFeedback(null);
    try {
      await unequipSlot(slot);
      if (onRefreshCharacter) onRefreshCharacter();
    } catch (err) {
      setUseFeedback({ type: 'error', text: err.message || 'Failed to unequip slot' });
    } finally {
      setActionInProgress(null);
    }
  };

  const handleSwapHands = async () => {
    if (!swapHands) return;
    setActionInProgress('swap-hands');
    setUseFeedback(null);
    try {
      await swapHands();
      if (onRefreshCharacter) onRefreshCharacter();
    } catch (err) {
      setUseFeedback({ type: 'error', text: err.message || 'Failed to swap hands' });
    } finally {
      setActionInProgress(null);
    }
  };

  const handleUse = async (itemId, targetType = 'self', targetName = 'self', targetUserId = null) => {
    if (!applyUseItem) return;
    setActionInProgress(itemId);
    setUseFeedback(null);
    try {
      const res = await applyUseItem(itemId, sessionId, targetType, targetName, targetUserId);
      if (res?.message) {
        setUseFeedback({ type: 'success', text: res.message.replace(/\*\*/g, '') });
      }
      if (onRefreshCharacter) onRefreshCharacter();
      if (onRefreshCodex) onRefreshCodex();
    } catch (err) {
      setUseFeedback({ type: 'error', text: err.message || 'Could not use item' });
    } finally {
      setActionInProgress(null);
    }
  };

  const handleStoryUse = (item, targetType = 'self', targetName = 'self', targetUserId = null) => {
    if (!onAction) return;
    setUseFeedback(null);
    const storyText =
      targetType === 'self'
        ? `Use ${item.name} on myself.`
        : targetType === 'monster'
          ? `Use ${item.name} against ${targetName}.`
          : `Use ${item.name} on ${targetName}.`;
    const mode = getAllowedUseActions({ item, targetType, inCombat }).mode;
    onAction({
      choice_index: null,
      intent: 'use_item',
      item_id: item.id,
      target_type: targetType,
      target_name: targetName,
      target_npc: targetType === 'npc' || targetType === 'companion' ? targetName : null,
      target_user_id: targetUserId ?? null,
      use_mode: mode,
      combat_target: targetType === 'monster' ? targetName : null,
      custom_action_text: storyText,
    });
  };

  const handleShare = (item, targetType = 'npc', targetName = '', targetUserId = null) => {
    if (!onAction || !targetName || targetType === 'self') return;
    setUseFeedback(null);
    onAction({
      choice_index: null,
      intent: 'share_consumable',
      item_id: item.id,
      target_type: targetType,
      target_name: targetName,
      target_npc: targetType === 'npc' || targetType === 'companion' ? targetName : null,
      target_user_id: targetUserId ?? null,
      custom_action_text: `Share ${item.name} with ${targetName}.`,
    });
  };

  const handleGift = (item, targetType = 'npc', targetName = '', targetUserId = null) => {
    if (!onAction || !targetName || targetType === 'self') return;
    setUseFeedback(null);
    onAction({
      choice_index: null,
      intent: 'gift_offer',
      item_id: item.id,
      target_type: targetType,
      target_name: targetName,
      target_npc: targetType === 'npc' || targetType === 'companion' ? targetName : null,
      target_user_id: targetUserId ?? null,
      custom_action_text:
        targetType === 'player'
          ? `Give ${item.name} to ${targetName}.`
          : `Offer and give ${item.name} to ${targetName}.`,
    });
  };

  const handleDrop = async (itemId) => {
    if (!dropItem) return;
    setActionInProgress(itemId);
    setUseFeedback(null);
    try {
      await dropItem(itemId);
      if (onRefreshCharacter) onRefreshCharacter();
    } catch (err) {
      setUseFeedback({ type: 'error', text: err.message || 'Failed to drop item' });
    } finally {
      setActionInProgress(null);
    }
  };

  const handleTabKeyDown = (e) => {
    if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
      e.preventDefault();
      const next = activeTab === 'backpack' ? 'equipment' : 'backpack';
      setActiveTab(next);
      (next === 'backpack' ? backpackTabRef : equipmentTabRef).current?.focus();
    }
  };

  const backpackCount = useMemo(
    () => (items || []).filter((it) => !it?.equipped).length,
    [items]
  );
  const effectiveOverCapacity = Boolean(isOverCapacity || usedSlots > capacity);

  return (
    <div className="space-y-2 min-w-0">
      {/* Top Bar: Subtabs & Gold */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-fantasy-border/35 pb-2">
        <div
          role="tablist"
          aria-label={t('nav.inventory', 'Inventory')}
          onKeyDown={handleTabKeyDown}
          className="flex flex-wrap items-center gap-1"
        >
          <button
            ref={backpackTabRef}
            id={`${tabBaseId}-backpack-tab`}
            type="button"
            role="tab"
            aria-selected={activeTab === 'backpack'}
            tabIndex={activeTab === 'backpack' ? 0 : -1}
            onClick={() => setActiveTab('backpack')}
            className={`px-2.5 py-1 rounded text-[11px] font-semibold uppercase tracking-wider leading-snug transition-colors ${
              activeTab === 'backpack'
                ? 'bg-fantasy-accent/20 text-fantasy-accent border border-fantasy-accent/40'
                : 'text-gray-400 hover:text-gray-200'
            }`}
          >
            {t('inventory.backpack')} ({backpackCount})
          </button>
          <button
            ref={equipmentTabRef}
            id={`${tabBaseId}-equipment-tab`}
            type="button"
            role="tab"
            aria-selected={activeTab === 'equipment'}
            tabIndex={activeTab === 'equipment' ? 0 : -1}
            onClick={() => setActiveTab('equipment')}
            className={`px-2.5 py-1 rounded text-[11px] font-semibold uppercase tracking-wider leading-snug transition-colors ${
              activeTab === 'equipment'
                ? 'bg-fantasy-accent/20 text-fantasy-accent border border-fantasy-accent/40'
                : 'text-gray-400 hover:text-gray-200'
            }`}
          >
            {t('inventory.equipment', 'Equipment')}
          </button>
        </div>

        <CurrencyBadge amount={gold} scenario={session?.scenario} size="md" />
      </div>

      {/* Item Action / Swap Notice Feedback Banner */}
      {useFeedback && (
        <div
          role={useFeedback.type === 'error' ? 'alert' : 'status'}
          className={`p-2 rounded border text-xs flex items-start justify-between gap-2 ${
            useFeedback.type === 'error'
              ? 'bg-red-950/60 border-red-800/70 text-red-200'
              : useFeedback.type === 'swap'
                ? 'bg-amber-950/60 border-amber-700/70 text-amber-200'
                : 'bg-emerald-950/60 border-emerald-700/70 text-emerald-200'
          }`}
        >
          <span className="leading-relaxed whitespace-pre-line text-[11px]">{useFeedback.text}</span>
          <button
            type="button"
            onClick={() => setUseFeedback(null)}
            aria-label={t('common.close', 'Close')}
            className="text-gray-400 hover:text-white shrink-0"
          >
            <X size={12} aria-hidden="true" />
          </button>
        </div>
      )}

      {/* Backpack Tab */}
      {activeTab === 'backpack' && (
        <div role="tabpanel" aria-labelledby={`${tabBaseId}-backpack-tab`}>
          <BackpackTab
            items={items}
            equipment={equipment}
            slotStates={slotStates}
            visibleSlots={effectiveVisibleSlots}
            capacity={capacity}
            propertyBonusSlots={propertyBonusSlots}
            usedSlots={usedSlots}
            isOverCapacity={effectiveOverCapacity}
            loading={loading}
            session={session}
            inCombat={inCombat}
            currentUserId={currentUserId}
            onAction={onAction}
            actionInProgress={actionInProgress}
            inspectedItemId={inspectedItemId}
            onToggleInspect={setInspectedItemId}
            onEquip={handleEquip}
            onUse={handleUse}
            onStoryUse={handleStoryUse}
            onShare={handleShare}
            onGift={handleGift}
            onDrop={handleDrop}
          />
        </div>
      )}

      {/* Equipment Tab */}
      {activeTab === 'equipment' && (
        <div role="tabpanel" aria-labelledby={`${tabBaseId}-equipment-tab`}>
          <EquipmentTab
            mode="drawer"
            items={items}
            equipment={equipment}
            visibleSlots={effectiveVisibleSlots}
            slotStates={slotStates}
            combatStance={combatStance}
            selectedSlot={selectedSlot}
            onSelectSlot={setSelectedSlot}
            onEquip={handleEquip}
            onUnequip={handleUnequip}
            onSwapHands={handleSwapHands}
            onExpandModal={() => setExpandedOpen(true)}
            actionInProgress={actionInProgress}
            scenario={session?.scenario}
          />
        </div>
      )}

      {/* Expanded Equipment Modal */}
      <EquipmentExpandedModal
        isOpen={expandedOpen}
        onClose={() => setExpandedOpen(false)}
        items={items}
        equipment={equipment}
        visibleSlots={effectiveVisibleSlots}
        slotStates={slotStates}
        combatStance={combatStance}
        combatSummary={combatSummary}
        selectedSlot={selectedSlot}
        onSelectSlot={setSelectedSlot}
        onEquip={handleEquip}
        onUnequip={handleUnequip}
        onSwapHands={handleSwapHands}
        actionInProgress={actionInProgress}
        useFeedback={useFeedback}
        onDismissFeedback={() => setUseFeedback(null)}
        isOverCapacity={effectiveOverCapacity}
        scenario={session?.scenario}
      />
    </div>
  );
};

export default InventoryPanel;

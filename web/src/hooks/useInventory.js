import { useState, useCallback, useEffect, useRef } from 'react';
import { apiCall } from '../api/client';

export const useInventory = (user, sessionId = null, options = {}) => {
  const [items, setItems] = useState([]);
  const [equipment, setEquipment] = useState({});
  const [visibleSlots, setVisibleSlots] = useState([]);
  const [slotStates, setSlotStates] = useState({});
  const [combatStance, setCombatStance] = useState(null);
  const [combatSummary, setCombatSummary] = useState(null);
  const [capacity, setCapacity] = useState(10);
  const [propertyBonusSlots, setPropertyBonusSlots] = useState(0);
  const [usedSlots, setUsedSlots] = useState(0);
  const [gold, setGold] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const fetchSeqRef = useRef(0);
  const abortRef = useRef(null);
  const onSessionPatchRef = useRef(options?.onSessionPatch);
  onSessionPatchRef.current = options?.onSessionPatch;

  const applyComfortPatch = useCallback((res) => {
    if (res && (res.weather_comfort || res.active_conditions || res.player_clothing_status)) {
      onSessionPatchRef.current?.(res);
    }
  }, []);

  const fetchInventory = useCallback(async () => {
    if (!user) {
      fetchSeqRef.current += 1;
      if (abortRef.current) {
        try {
          abortRef.current.abort();
        } catch {}
        abortRef.current = null;
      }
      setItems([]);
      setEquipment({});
      setVisibleSlots([]);
      setSlotStates({});
      setCombatStance(null);
      setCombatSummary(null);
      setCapacity(10);
      setPropertyBonusSlots(0);
      setUsedSlots(0);
      setGold(0);
      setError(null);
      setLoading(false);
      return;
    }
    if (abortRef.current) {
      try {
        abortRef.current.abort();
      } catch {}
    }
    const seq = ++fetchSeqRef.current;
    const controller = new AbortController();
    abortRef.current = controller;
    try {
      setLoading(true);
      setError(null);
      const qs =
        sessionId !== null && sessionId !== undefined && sessionId !== ''
          ? `?session_id=${encodeURIComponent(sessionId)}`
          : '';
      const data = await apiCall(`/api/inventory/${user.user_id}${qs}`, {
        signal: controller.signal,
      });
      if (seq !== fetchSeqRef.current) return;
      setItems(data.items || []);
      setEquipment(data.equipment || {});
      setVisibleSlots(Array.isArray(data.visible_slots) ? data.visible_slots : []);
      setSlotStates(
        data.slot_states && typeof data.slot_states === 'object' && !Array.isArray(data.slot_states)
          ? data.slot_states
          : {}
      );
      setCombatStance(data.combat_stance ?? null);
      setCombatSummary(data.combat_summary ?? null);
      setCapacity(data.capacity || 10);
      setPropertyBonusSlots(data.property_bonus_slots || 0);
      setUsedSlots(data.used_slots || 0);
      setGold(data.gold || 0);
    } catch (err) {
      if (err?.isUserAbort || err?.name === 'AbortError' || seq !== fetchSeqRef.current) return;
      console.error("Failed to fetch inventory:", err);
      setError(err.message || "Failed to load inventory");
    } finally {
      if (seq === fetchSeqRef.current) {
        setLoading(false);
        if (abortRef.current === controller) {
          abortRef.current = null;
        }
      }
    }
  }, [user, sessionId]);

  useEffect(() => {
    fetchInventory();
    return () => {
      fetchSeqRef.current += 1;
      if (abortRef.current) {
        try {
          abortRef.current.abort();
        } catch {}
        abortRef.current = null;
      }
    };
  }, [fetchInventory]);

  const equipItem = async (itemId, slot) => {
    if (!user) return null;
    try {
      const res = await apiCall('/api/inventory/equip', {
        method: 'POST',
        body: JSON.stringify({
          user_id: user.user_id,
          item_id: itemId,
          slot: slot,
          session_id: sessionId || null,
        })
      });
      applyComfortPatch(res);
      await fetchInventory();
      return res;
    } catch (err) {
      console.error("Failed to equip item:", err);
      throw err;
    }
  };

  const unequipSlot = async (slot) => {
    if (!user) return null;
    try {
      const res = await apiCall('/api/inventory/unequip', {
        method: 'POST',
        body: JSON.stringify({
          user_id: user.user_id,
          slot: slot,
          session_id: sessionId || null,
        })
      });
      applyComfortPatch(res);
      await fetchInventory();
      return res;
    } catch (err) {
      console.error("Failed to unequip slot:", err);
      throw err;
    }
  };

  const swapHands = async () => {
    if (!user) return null;
    try {
      const res = await apiCall('/api/inventory/swap-hands', {
        method: 'POST',
        body: JSON.stringify({
          user_id: user.user_id,
          session_id: sessionId || null,
        })
      });
      applyComfortPatch(res);
      await fetchInventory();
      return res;
    } catch (err) {
      console.error("Failed to swap hands:", err);
      throw err;
    }
  };

  const dropItem = async (itemId) => {
    if (!user) return null;
    try {
      const res = await apiCall('/api/inventory/drop', {
        method: 'POST',
        body: JSON.stringify({
          user_id: user.user_id,
          item_id: itemId,
          session_id: sessionId || null,
        })
      });
      applyComfortPatch(res);
      await fetchInventory();
      return res;
    } catch (err) {
      console.error("Failed to drop item:", err);
      throw err;
    }
  };

  const useItem = async (
    itemId,
    itemSessionId = null,
    targetType = 'self',
    targetName = 'self',
    targetUserId = null
  ) => {
    if (!user) return null;
    const effSid = itemSessionId ?? sessionId ?? null;
    const res = await apiCall('/api/inventory/use', {
      method: 'POST',
      body: JSON.stringify({
        user_id: user.user_id,
        item_id: itemId,
        target_type: targetType,
        target_name: targetName,
        target_user_id: targetUserId,
        session_id: effSid
      })
    });
    applyComfortPatch(res);
    await fetchInventory();
    return res;
  };

  return {
    items,
    equipment,
    visibleSlots,
    slotStates,
    combatStance,
    combatSummary,
    capacity,
    propertyBonusSlots,
    usedSlots,
    gold,
    loading,
    error,
    refreshInventory: fetchInventory,
    equipItem,
    unequipSlot,
    swapHands,
    dropItem,
    useItem
  };
};

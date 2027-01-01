import { useState, useEffect, useRef, useCallback, useMemo } from 'react';
import { apiCall, createIdempotencyKey } from '../../api/client';
import {
  isSchoolBountyItem,
  isFactionBountyItem,
  resolveGeneralBoardMeta,
  matchesFactionFilter,
} from '../../utils/bountyScope';

export function usePhoneCommerceControllers({
  isOpen,
  activeApp,
  session,
  user,
  codexHook,
  onRefreshInventory,
  onRefreshCharacter,
  onRefreshCodex,
  onSessionPatch = null,
  commsOffline = false,
  bountyBoardLockedReason = null,
  t,
}) {
  // Online Shop state
  const [shopData, setShopData] = useState(null);
  const [loadingShop, setLoadingShop] = useState(false);
  const [buyingItem, setBuyingItem] = useState(null);
  const [shopFeedback, setShopFeedback] = useState(null);
  const [shopReloadNonce, setShopReloadNonce] = useState(0);

  // Requests / Bounties state
  const [bountySubTab, setBountySubTab] = useState('available'); // 'available' | 'active'
  const [bountySourceTab, setBountySourceTab] = useState('all'); // 'all' | 'generic' | 'faction'
  const [selectedFactionFilter, setSelectedFactionFilter] = useState('all');
  const [generatingBounties, setGeneratingBounties] = useState(false);
  const [busyBountyId, setBusyBountyId] = useState(null);
  const [bountyActionBanner, setBountyActionBanner] = useState(null);

  const isShopApp = activeApp === 'shop' || activeApp === 'school_shop';
  const storeMode = activeApp === 'school_shop' ? 'school_mart' : 'online_general';
  const storeModeRef = useRef(storeMode);
  storeModeRef.current = storeMode;
  const preserveFeedbackOnReloadRef = useRef(false);
  const boardMode = activeApp === 'school_bounties' ? 'school' : 'general';
  const seasonalShopRefreshKey = `${session?.current_day ?? ''}:${session?.calendar?.day_of_season ?? ''}:${session?.calendar?.season ?? ''}:${(
    Array.isArray(session?.calendar?.active_festivals) ? session.calendar.active_festivals : []
  )
    .map((f) => f?.id || '')
    .join(',')}:${session?.merchant?.festival_shop_sig || ''}:${session?.merchant?.shop_refresh_nonce ?? ''}`;

  // Realty & Safehouses state
  const [realtyData, setRealtyData] = useState(null);
  const [loadingRealty, setLoadingRealty] = useState(false);
  const [realtySubTab, setRealtySubTab] = useState('owned'); // 'owned' | 'market'
  const [realtyBusy, setRealtyBusy] = useState(false);
  const [realtyBanner, setRealtyBanner] = useState(null);
  const [selectedSpareKeyNpc, setSelectedSpareKeyNpc] = useState({});

  const prevSessionIdRef = useRef(session?.id ?? null);
  const sessionRef = useRef(session);
  sessionRef.current = session;
  const tRef = useRef(t);
  tRef.current = t;
  const onSessionPatchRef = useRef(onSessionPatch);
  onSessionPatchRef.current = onSessionPatch;
  const shopSeqRef = useRef(0);
  const shopAbortRef = useRef(null);
  const realtySeqRef = useRef(0);
  const realtyAbortRef = useRef(null);
  const autoBountiesAttemptedRef = useRef({ general: false, school: false });

  useEffect(() => {
    const nextSid = session?.id ?? null;
    if (prevSessionIdRef.current === nextSid) return;
    prevSessionIdRef.current = nextSid;
    setShopData(null);
    setShopFeedback(null);
    setBuyingItem(null);
    setGeneratingBounties(false);
    setBusyBountyId(null);
    setBountyActionBanner(null);
    setBountySourceTab('all');
    setSelectedFactionFilter('all');
    setRealtyData(sessionRef.current?.realty?.enabled ? sessionRef.current.realty : null);
    setRealtyBusy(false);
    setRealtyBanner(null);
    setSelectedSpareKeyNpc({});
    autoBountiesAttemptedRef.current = { general: false, school: false };
  }, [session?.id]);

  useEffect(() => {
    setBountySourceTab('all');
    setSelectedFactionFilter('all');
    setBountyActionBanner(null);
  }, [boardMode]);

  useEffect(() => {
    preserveFeedbackOnReloadRef.current = false;
  }, [session?.id, storeMode]);

  useEffect(() => {
    if (!isOpen || !isShopApp || commsOffline || !session?.id || !user?.user_id) {
      if (shopAbortRef.current) {
        try {
          shopAbortRef.current.abort();
        } catch {}
        shopAbortRef.current = null;
      }
      setLoadingShop(false);
      return;
    }
    if (shopAbortRef.current) {
      try {
        shopAbortRef.current.abort();
      } catch {}
    }
    const seq = ++shopSeqRef.current;
    const controller = new AbortController();
    shopAbortRef.current = controller;
    setLoadingShop(true);
    setShopData(null);
    if (preserveFeedbackOnReloadRef.current) {
      preserveFeedbackOnReloadRef.current = false;
    } else {
      setShopFeedback(null);
    }
    apiCall(
      `/api/merchant/${session.id}?user_id=${user.user_id}&is_phone_shop=true&store_mode=${encodeURIComponent(storeMode)}`,
      { signal: controller.signal }
    )
      .then((data) => {
        if (seq === shopSeqRef.current) {
          setShopData(data);
        }
      })
      .catch((err) => {
        if (err?.isUserAbort || err?.name === 'AbortError' || seq !== shopSeqRef.current) return;
        setShopFeedback({
          type: 'error',
          text: err?.message || tRef.current?.('phone.shop_load_failed', 'Failed to load shop catalogue.') || 'Failed to load shop catalogue.',
        });
      })
      .finally(() => {
        if (seq === shopSeqRef.current) {
          setLoadingShop(false);
          if (shopAbortRef.current === controller) {
            shopAbortRef.current = null;
          }
        }
      });
    return () => {
      try {
        controller.abort();
      } catch {}
    };
  }, [isOpen, isShopApp, commsOffline, storeMode, session?.id, user?.user_id, seasonalShopRefreshKey, shopReloadNonce]);

  const handleBuyDeliveryItem = async (item, quantity = 1) => {
    const reqSid = session?.id;
    const reqStoreMode = storeMode;
    const reqSeq = shopSeqRef.current;
    const qty = Math.max(1, Math.min(20, Number(quantity) || 1));
    if (!reqSid || !user?.user_id || buyingItem || !item) return;
    setBuyingItem(item.item_uid || item.name);
    setShopFeedback(null);
    try {
      const data = await apiCall('/api/merchant/buy', {
        method: 'POST',
        idempotencyKey: createIdempotencyKey(),
        body: JSON.stringify({
          user_id: user.user_id,
          session_id: reqSid,
          item_name: item.name,
          ...(item.item_uid ? { item_uid: item.item_uid } : {}),
          quantity: qty,
          is_phone_shop: true,
          store_mode: reqStoreMode,
        }),
      });
      if ((sessionRef.current?.id ?? null) !== reqSid) return;
      if (data && (data.weather_comfort || data.active_conditions)) {
        onSessionPatchRef.current?.(data);
      }
      if (storeModeRef.current === reqStoreMode) {
        const purchasedId = Array.isArray(data.purchased_item_ids)
          ? data.purchased_item_ids[0] ?? null
          : null;
        setShopFeedback({
          type: 'ok',
          text:
            data.message ||
            (qty > 1 ? `Ordered ${qty}× ${item.name}!` : `Ordered ${item.name}!`),
          ...(purchasedId != null ? { purchasedItemId: purchasedId } : {}),
          ...(data.quick_equip_eligible
            ? {
                quickEquipEligible: true,
                quickEquipSlot: data.quick_equip_slot || null,
                quickEquipIsSwap: Boolean(data.quick_equip_is_swap),
              }
            : {}),
          ...(data.quick_belt_eligible
            ? {
                quickBeltEligible: true,
                quickBeltPinKey: data.quick_belt_pin_key || null,
              }
            : {}),
        });
        if (shopSeqRef.current === reqSeq) {
          setShopData((prev) =>
            prev
              ? {
                  ...prev,
                  gold: data.gold ?? prev.gold,
                  inventory: Array.isArray(data.stock) ? data.stock : prev.inventory,
                  stock: Array.isArray(data.stock) ? data.stock : prev.stock,
                }
              : prev
          );
        } else {
          preserveFeedbackOnReloadRef.current = true;
          setShopReloadNonce((n) => n + 1);
        }
      }
      if (onRefreshInventory) onRefreshInventory();
      if (onRefreshCharacter) onRefreshCharacter();
      if (Array.isArray(data.quest_updates) && data.quest_updates.length > 0 && onRefreshCodex) {
        onRefreshCodex();
      }
    } catch (err) {
      if ((sessionRef.current?.id ?? null) !== reqSid) return;
      if (storeModeRef.current === reqStoreMode) {
        setShopFeedback({ type: 'error', text: err.message || 'Order failed.' });
        if (err?.status === 409 && shopSeqRef.current === reqSeq) {
          preserveFeedbackOnReloadRef.current = true;
          setShopReloadNonce((n) => n + 1);
        }
      }
    } finally {
      if ((sessionRef.current?.id ?? null) === reqSid) {
        setBuyingItem(null);
      }
    }
  };

  const handleRefreshBounties = async (factionId = undefined) => {
    const reqSid = session?.id;
    if (!reqSid || generatingBounties || !codexHook?.generateBounties) return;
    setGeneratingBounties(true);
    setBountyActionBanner(null);
    try {
      const targetFaction =
        factionId !== undefined
          ? factionId
          : bountySourceTab === 'faction'
            ? selectedFactionFilter !== 'all'
              ? selectedFactionFilter
              : boardMode === 'general'
                ? generalBoardMeta.defaultFactionTarget?.faction_id || null
                : null
            : null;
      let boardScope = 'general';
      if (boardMode === 'school') {
        boardScope = targetFaction || bountySourceTab === 'faction' ? 'faction' : 'school';
      } else if (targetFaction || bountySourceTab === 'faction') {
        boardScope = 'faction';
      } else if (bountySourceTab === 'generic') {
        boardScope = 'generic';
      }
      await codexHook.generateBounties(true, targetFaction, boardScope);
      if ((sessionRef.current?.id ?? null) !== reqSid) return;
      setBountyActionBanner({
        type: 'ok',
        text: t('phone.bounties.updated_ok', 'Requests updated from bulletin board!'),
      });
      if (onRefreshCodex) onRefreshCodex();
    } catch (err) {
      if ((sessionRef.current?.id ?? null) !== reqSid) return;
      setBountyActionBanner({
        type: 'error',
        text: err.message || t('phone.bounties.refresh_failed', 'Failed to refresh requests.'),
      });
    } finally {
      if ((sessionRef.current?.id ?? null) === reqSid) {
        setGeneratingBounties(false);
      }
    }
  };

  const handleAcceptBounty = async (questId, questTitle, haggleAdvance = false) => {
    const reqSid = session?.id;
    if (!reqSid || !codexHook?.bountyAction || busyBountyId) return;
    setBusyBountyId(questId);
    setBountyActionBanner(null);
    try {
      const res = await codexHook.bountyAction(questId, 'accept', Boolean(haggleAdvance));
      if ((sessionRef.current?.id ?? null) !== reqSid) return;
      setBountyActionBanner({
        type: res?.status === 'Failed' ? 'warn' : 'ok',
        text: res?.message || `✅ Accepted "${questTitle}" — Moved to Active Tasks!`,
      });
      if (onRefreshCodex) onRefreshCodex();
      if (onRefreshCharacter) onRefreshCharacter();
    } catch (err) {
      if ((sessionRef.current?.id ?? null) !== reqSid) return;
      setBountyActionBanner({ type: 'error', text: err.message || 'Could not accept request.' });
    } finally {
      if ((sessionRef.current?.id ?? null) === reqSid) {
        setBusyBountyId(null);
      }
    }
  };

  const handleAbandonBounty = async (questId, questTitle) => {
    const reqSid = session?.id;
    if (!reqSid || !codexHook?.bountyAction || busyBountyId) return;
    setBusyBountyId(questId);
    setBountyActionBanner(null);
    try {
      await codexHook.bountyAction(questId, 'abandon');
      if ((sessionRef.current?.id ?? null) !== reqSid) return;
      setBountyActionBanner({
        type: 'warn',
        text: `Dropped task "${questTitle}".`,
      });
      if (onRefreshCodex) onRefreshCodex();
      if (onRefreshCharacter) onRefreshCharacter();
    } catch (err) {
      if ((sessionRef.current?.id ?? null) !== reqSid) return;
      setBountyActionBanner({ type: 'error', text: err.message || 'Could not abandon request.' });
    } finally {
      if ((sessionRef.current?.id ?? null) === reqSid) {
        setBusyBountyId(null);
      }
    }
  };

  const rawAvailableBounties = codexHook?.availableBounties || [];
  const generalAvailableBounties = rawAvailableBounties.filter((b) => !isSchoolBountyItem(b));
  const schoolAvailableBounties = rawAvailableBounties.filter((b) => isSchoolBountyItem(b));
  const allAvailableBounties =
    boardMode === 'school' ? schoolAvailableBounties : generalAvailableBounties;

  const rawFactions = useMemo(() => codexHook?.factions || [], [codexHook?.factions]);
  const factionsList = useMemo(
    () =>
      rawFactions.filter((f) =>
        boardMode === 'school' ? Boolean(f?.is_school_club) : !f?.is_school_club
      ),
    [rawFactions, boardMode]
  );

  const generalBoardMeta = useMemo(
    () => resolveGeneralBoardMeta({ factions: factionsList, t }),
    [factionsList, t]
  );

  const eligibleFactionsList = useMemo(
    () =>
      boardMode === 'school'
        ? factionsList.filter((f) => f && f.bounty_board_eligible !== false)
        : generalBoardMeta.eligibleFactions,
    [boardMode, factionsList, generalBoardMeta.eligibleFactions]
  );

  useEffect(() => {
    if (selectedFactionFilter === 'all') return;
    const stillEligible = eligibleFactionsList.some(
      (f) => (f?.faction_id || f?.name) === selectedFactionFilter
    );
    if (!stillEligible) {
      setSelectedFactionFilter('all');
    }
  }, [eligibleFactionsList, selectedFactionFilter]);

  const availableBounties = allAvailableBounties.filter((b) => {
    if (bountySourceTab === 'generic' && isFactionBountyItem(b)) return false;
    if (bountySourceTab === 'faction' && !isFactionBountyItem(b)) return false;
    if (bountySourceTab !== 'faction' || selectedFactionFilter === 'all') return true;
    return matchesFactionFilter(b, selectedFactionFilter, eligibleFactionsList);
  });

  const activeBounties = (codexHook?.quests || []).filter(
    (q) =>
      q.status === 'Active' &&
      ((q.quest_id &&
        (q.quest_id.startsWith('BNT-') ||
          q.quest_id.startsWith('FBNT-') ||
          q.quest_id.startsWith('EVT-SPC-') ||
          q.quest_id.startsWith('SCAR-') ||
          q.quest_id.startsWith('MAND-'))) ||
        (q.quest_type &&
          (q.quest_type.includes('Bounty') ||
            q.quest_type.includes('Request') ||
            q.quest_type.includes('Commission') ||
            q.quest_type.includes('Gig')))) &&
      (boardMode === 'school' ? isSchoolBountyItem(q) : !isSchoolBountyItem(q))
  );

  const codexGenerateBountiesRef = useRef(codexHook?.generateBounties);
  codexGenerateBountiesRef.current = codexHook?.generateBounties;
  const isBountyApp = activeApp === 'bounties' || activeApp === 'school_bounties';
  const effectiveLockedReason = bountyBoardLockedReason || codexHook?.bountyBoardLockedReason || session?.bounty_board_locked_reason || null;
  const isPrologueLocked = effectiveLockedReason === 'prologue';

  useEffect(() => {
    if (!isOpen || !isBountyApp || commsOffline || isPrologueLocked) {
      autoBountiesAttemptedRef.current = { general: false, school: false };
      return;
    }
    if (
      allAvailableBounties.length === 0 &&
      !generatingBounties &&
      !autoBountiesAttemptedRef.current[boardMode] &&
      codexGenerateBountiesRef.current
    ) {
      autoBountiesAttemptedRef.current[boardMode] = true;
      const reqSid = sessionRef.current?.id ?? null;
      setGeneratingBounties(true);
      const initialScope = boardMode === 'school' ? 'school' : 'general';
      Promise.resolve(codexGenerateBountiesRef.current(false, null, initialScope))
        .catch(() => {})
        .finally(() => {
          if ((sessionRef.current?.id ?? null) === reqSid) {
            setGeneratingBounties(false);
          }
        });
    }
  }, [isOpen, isBountyApp, commsOffline, isPrologueLocked, boardMode, allAvailableBounties.length, generatingBounties]);

  const fetchRealty = useCallback(async () => {
    if (!session?.id) return;
    if (realtyAbortRef.current) {
      try {
        realtyAbortRef.current.abort();
      } catch {}
    }
    const seq = ++realtySeqRef.current;
    const controller = new AbortController();
    realtyAbortRef.current = controller;
    setLoadingRealty(true);
    setRealtyBanner(null);
    try {
      const uidQuery = user?.user_id ? `?user_id=${user.user_id}` : '';
      const data = await apiCall(`/api/realty/${session.id}${uidQuery}`, {
        signal: controller.signal,
      });
      if (seq === realtySeqRef.current) {
        setRealtyData(data);
      }
    } catch (err) {
      if (err?.isUserAbort || err?.name === 'AbortError' || seq !== realtySeqRef.current) return;
      setRealtyBanner({ type: 'error', text: err.message || 'Failed to load Realty listings.' });
    } finally {
      if (seq === realtySeqRef.current) {
        setLoadingRealty(false);
        if (realtyAbortRef.current === controller) {
          realtyAbortRef.current = null;
        }
      }
    }
  }, [session?.id, user?.user_id]);

  useEffect(() => {
    if (isOpen && activeApp === 'realty' && session?.id) {
      fetchRealty();
      return () => {
        if (realtyAbortRef.current) {
          try {
            realtyAbortRef.current.abort();
          } catch {}
        }
      };
    }
    if (realtyAbortRef.current) {
      try {
        realtyAbortRef.current.abort();
      } catch {}
      realtyAbortRef.current = null;
    }
    return undefined;
  }, [isOpen, activeApp, session?.id, fetchRealty]);

  useEffect(() => {
    if (session?.realty && session.realty.enabled) {
      setRealtyData(session.realty);
    }
  }, [session?.realty]);

  const handleBuyProperty = async (propertyId) => {
    const reqSid = session?.id;
    if (!reqSid || realtyBusy) return;
    setRealtyBusy(true);
    setRealtyBanner(null);
    try {
      const res = await apiCall(`/api/realty/${reqSid}/purchase`, {
        method: 'POST',
        idempotencyKey: createIdempotencyKey(),
        body: JSON.stringify({ user_id: user?.user_id, property_id: propertyId }),
      });
      if ((sessionRef.current?.id ?? null) !== reqSid) return;
      setRealtyData(res);
      setRealtyBanner({ type: 'success', text: res.message || t('realty.purchased_ok', 'Deed purchased!') });
      if (onRefreshInventory) onRefreshInventory();
      if (onRefreshCharacter) onRefreshCharacter();
      if (onRefreshCodex) onRefreshCodex();
    } catch (err) {
      if ((sessionRef.current?.id ?? null) !== reqSid) return;
      setRealtyBanner({ type: 'error', text: err.message || t('realty.purchase_failed', 'Purchase failed.') });
    } finally {
      if ((sessionRef.current?.id ?? null) === reqSid) setRealtyBusy(false);
    }
  };

  const handleSetPrimaryProperty = async (propertyId) => {
    const reqSid = session?.id;
    if (!reqSid || realtyBusy) return;
    setRealtyBusy(true);
    setRealtyBanner(null);
    try {
      const res = await apiCall(`/api/realty/${reqSid}/primary`, {
        method: 'POST',
        idempotencyKey: createIdempotencyKey(),
        body: JSON.stringify({ user_id: user?.user_id, property_id: propertyId }),
      });
      if ((sessionRef.current?.id ?? null) !== reqSid) return;
      setRealtyData(res);
      setRealtyBanner({ type: 'success', text: res.message || t('realty.primary_updated', 'Primary Home updated.') });
      if (onRefreshCodex) onRefreshCodex();
    } catch (err) {
      if ((sessionRef.current?.id ?? null) !== reqSid) return;
      setRealtyBanner({ type: 'error', text: err.message || 'Failed to update Primary Home.' });
    } finally {
      if ((sessionRef.current?.id ?? null) === reqSid) setRealtyBusy(false);
    }
  };

  const handleManageSpareKey = async (propertyId, npcId, revoke = false) => {
    const reqSid = session?.id;
    if (!reqSid || !npcId || realtyBusy) return;
    setRealtyBusy(true);
    setRealtyBanner(null);
    try {
      const res = await apiCall(`/api/realty/${reqSid}/spare-key`, {
        method: 'POST',
        idempotencyKey: createIdempotencyKey(),
        body: JSON.stringify({ user_id: user?.user_id, property_id: propertyId, npc_id: npcId, revoke }),
      });
      if ((sessionRef.current?.id ?? null) !== reqSid) return;
      setRealtyData(res);
      setRealtyBanner({
        type: 'success',
        text:
          res.message ||
          (revoke ? t('realty.key_revoked', 'Spare key revoked.') : t('realty.key_granted', 'Spare key granted!')),
      });
    } catch (err) {
      if ((sessionRef.current?.id ?? null) !== reqSid) return;
      setRealtyBanner({ type: 'error', text: err.message || 'Failed to update spare key.' });
    } finally {
      if ((sessionRef.current?.id ?? null) === reqSid) setRealtyBusy(false);
    }
  };

  return {
    storeMode,
    shopData,
    loadingShop,
    buyingItem,
    shopFeedback,
    setShopFeedback,
    handleBuyDeliveryItem,

    boardMode,
    bountySubTab,
    setBountySubTab,
    bountySourceTab,
    setBountySourceTab,
    selectedFactionFilter,
    setSelectedFactionFilter,
    generatingBounties,
    busyBountyId,
    bountyActionBanner,
    setBountyActionBanner,
    allAvailableBounties,
    generalAvailableBounties,
    schoolAvailableBounties,
    factionsList,
    eligibleFactionsList,
    generalBoardMeta,
    availableBounties,
    activeBounties,
    handleRefreshBounties,
    handleAcceptBounty,
    handleAbandonBounty,

    realtyData,
    loadingRealty,
    realtySubTab,
    setRealtySubTab,
    realtyBusy,
    realtyBanner,
    setRealtyBanner,
    selectedSpareKeyNpc,
    setSelectedSpareKeyNpc,
    fetchRealty,
    handleBuyProperty,
    handleSetPrimaryProperty,
    handleManageSpareKey,
  };
}

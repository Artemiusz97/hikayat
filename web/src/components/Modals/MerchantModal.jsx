import { useState, useEffect, useCallback, useRef } from 'react';
import { useTranslation } from 'react-i18next';
import { Clock, Hammer, Lock, Pin, Shield, X } from 'lucide-react';
import { apiCall, createIdempotencyKey } from '../../api/client';
import { formatScenarioCurrency } from '../../utils/currency';
import { AcrylicModal, MotionButton } from '../Common/MotionPrimitives';
import WorkshopPanel from './WorkshopPanel';
import MerchantHeader from './merchant/MerchantHeader';
import MerchantBuyTab from './merchant/MerchantBuyTab';
import MerchantSellTab from './merchant/MerchantSellTab';
import MerchantBuybackTab from './merchant/MerchantBuybackTab';
import NearbyDistrictFooter from './merchant/NearbyDistrictFooter';
import {
  isNonCombatShopContext,
  isSeasonalPinnedItem,
} from './merchant/merchantUtils';

const MerchantModal = ({
  isOpen,
  onClose,
  session,
  user,
  onTransactionComplete,
  onRefreshCodex: _onRefreshCodex,
  onSessionPatch = null,
  onTalkToClerk = null,
  onQuickEquip = null,
  onQuickBeltPin = null,
}) => {
  const { t } = useTranslation();
  const [shop, setShop] = useState(null);
  const [loading, setLoading] = useState(false);
  const [activeTab, setActiveTab] = useState('buy'); // 'buy' | 'sell' | 'buyback' | 'workshop'
  const [selectedVendorKey, setSelectedVendorKey] = useState('');
  const [selectedStoreType, setSelectedStoreType] = useState(null);
  const [selectedCategory, setSelectedCategory] = useState('all');
  const [searchQuery, setSearchQuery] = useState('');
  const [sortBy, setSortBy] = useState('featured');
  const [buyQtyMap, setBuyQtyMap] = useState({});
  const [selectedSellIds, setSelectedSellIds] = useState([]);
  const [busyKey, setBusyKey] = useState(null);
  const [feedback, setFeedback] = useState(null);

  const loadSeqRef = useRef(0);
  const contextSeqRef = useRef(0);
  const loadAbortRef = useRef(null);
  const sellTabStaleRef = useRef(false);
  const selectedVendorKeyRef = useRef(selectedVendorKey);
  const selectedStoreTypeRef = useRef(selectedStoreType);
  selectedVendorKeyRef.current = selectedVendorKey;
  selectedStoreTypeRef.current = selectedStoreType;

  const scenarioKey = session?.scenario || shop?.scenario || 'fantasy';
  const isNonCombatShop = isNonCombatShopContext(
    scenarioKey,
    Boolean(shop?.is_non_combat || session?.is_non_combat)
  );
  const seasonalRefreshKey = `${session?.current_day ?? ''}:${session?.calendar?.day_of_season ?? ''}:${session?.calendar?.season ?? ''}:${(
    Array.isArray(session?.calendar?.active_festivals) ? session.calendar.active_festivals : []
  )
    .map((f) => f?.id || '')
    .join(',')}:${session?.merchant?.festival_shop_sig || ''}:${session?.merchant?.shop_refresh_nonce ?? ''}`;
  const prevSeasonalRefreshRef = useRef(seasonalRefreshKey);
  const prevNodeRef = useRef(session?.current_node_id);
  const prevLocRef = useRef(session?.current_location);
  const prevOpenRef = useRef(isOpen);

  const resetLocalViewState = useCallback(() => {
    setSelectedVendorKey('');
    setSelectedStoreType(null);
    setSelectedCategory('all');
    setSearchQuery('');
    setSortBy('featured');
    setBuyQtyMap({});
    setSelectedSellIds([]);
    setBusyKey(null);
    setFeedback(null);
    setActiveTab('buy');
    sellTabStaleRef.current = false;
  }, []);

  const loadShop = useCallback(
    async ({ vendorKey = undefined, merchantType = undefined, clearOnError = false } = {}) => {
      if (!session?.id || !user?.user_id) return;
      const seq = ++loadSeqRef.current;
      loadAbortRef.current?.abort();
      const controller = new AbortController();
      loadAbortRef.current = controller;

      setLoading(true);
      try {
        const params = new URLSearchParams({ user_id: String(user.user_id) });
        const effVendorKey = vendorKey !== undefined ? vendorKey : selectedVendorKeyRef.current;
        const effType = merchantType !== undefined ? merchantType : selectedStoreTypeRef.current;
        if (effVendorKey) params.set('vendor_key', effVendorKey);
        if (effType) params.set('merchant_type', effType);
        const data = await apiCall(`/api/merchant/${session.id}?${params.toString()}`, {
          signal: controller.signal,
        });
        if (seq !== loadSeqRef.current) return;
        setShop(data);
        if (data?.vendor_key) setSelectedVendorKey(data.vendor_key);
        if (data?.merchant_type) setSelectedStoreType(data.merchant_type);
      } catch (err) {
        if (err?.name === 'AbortError' || err?.isUserAbort || seq !== loadSeqRef.current) return;
        if (clearOnError) {
          setShop(null);
        }
        setFeedback({
          type: 'error',
          text: err.message || t('merchant.load_wares_failed', 'Failed to load merchant wares'),
        });
      } finally {
        if (seq === loadSeqRef.current) {
          setLoading(false);
        }
      }
    },
    [session?.id, user?.user_id, t]
  );

  // Abort & reset cleanly on session/node/location change
  useEffect(() => {
    loadAbortRef.current?.abort();
    loadSeqRef.current += 1;
    contextSeqRef.current += 1;
    resetLocalViewState();
    setShop(null);
  }, [session?.id, session?.current_node_id, session?.current_location, resetLocalViewState]);

  useEffect(() => {
    if (isOpen) {
      resetLocalViewState();
      setShop(null);
      loadShop({ vendorKey: '', merchantType: '' });
    } else {
      loadAbortRef.current?.abort();
      loadSeqRef.current += 1;
      contextSeqRef.current += 1;
      setBusyKey(null);
    }
    return () => {
      loadAbortRef.current?.abort();
    };
  }, [isOpen, session?.id, session?.current_node_id, session?.current_location, loadShop, resetLocalViewState]);

  useEffect(() => {
    const wasOpen = prevOpenRef.current;
    const prevKey = prevSeasonalRefreshRef.current;
    const prevNode = prevNodeRef.current;
    const prevLoc = prevLocRef.current;
    prevOpenRef.current = isOpen;
    prevSeasonalRefreshRef.current = seasonalRefreshKey;
    prevNodeRef.current = session?.current_node_id;
    prevLocRef.current = session?.current_location;
    if (
      wasOpen &&
      isOpen &&
      prevNode === session?.current_node_id &&
      prevLoc === session?.current_location &&
      prevKey !== seasonalRefreshKey
    ) {
      loadShop({
        vendorKey: selectedVendorKeyRef.current || '',
        merchantType: selectedStoreTypeRef.current || '',
        clearOnError: true,
      });
    }
  }, [isOpen, seasonalRefreshKey, session?.current_node_id, session?.current_location, loadShop]);

  const isClosedMode = Boolean(shop && shop.available === false);
  const workshopTabVisible = Boolean(shop?.workshop_enabled) && !shop?.is_phone_shop && !isClosedMode;

  useEffect(() => {
    if (activeTab === 'workshop' && !workshopTabVisible) {
      setActiveTab('buy');
    }
  }, [activeTab, workshopTabVisible]);

  const buildVendorPayload = () => ({
    ...(shop?.vendor_key || selectedVendorKey
      ? { vendor_key: shop?.vendor_key || selectedVendorKey }
      : {}),
    ...(shop?.merchant_type || selectedStoreType
      ? { merchant_type: shop?.merchant_type || selectedStoreType }
      : {}),
  });

  const handleSwitchVendor = async (vendor) => {
    if (!vendor) return;
    contextSeqRef.current += 1;
    setSelectedVendorKey(vendor.vendor_key || '');
    setSelectedStoreType(vendor.primary_merchant_type || '');
    setSelectedCategory('all');
    setSearchQuery('');
    setBuyQtyMap({});
    setSelectedSellIds([]);
    setBusyKey(null);
    setFeedback(null);
    await loadShop({
      vendorKey: vendor.vendor_key || '',
      merchantType: vendor.primary_merchant_type || '',
    });
  };

  const handleBuy = async (item, qty = 1) => {
    if (busyKey || !session?.id || !user?.user_id || !item || isClosedMode) return;
    const ctxSeq = contextSeqRef.current;
    const itemName = item.name;
    setBusyKey(`buy:${item.item_uid || itemName}`);
    setFeedback(null);
    try {
      const res = await apiCall('/api/merchant/buy', {
        method: 'POST',
        idempotencyKey: createIdempotencyKey(),
        body: JSON.stringify({
          session_id: session.id,
          user_id: user.user_id,
          item_name: itemName,
          ...(item.item_uid ? { item_uid: item.item_uid } : {}),
          quantity: qty,
          ...buildVendorPayload(),
        }),
      });
      if (ctxSeq !== contextSeqRef.current) return;
      const formattedPaid = formatScenarioCurrency(res.price_paid, scenarioKey);
      const msg =
        Number(res.quantity || qty) > 1
          ? t('merchant.purchased_qty_feedback', {
              qty: res.quantity || qty,
              name: res.item_name,
              price: formattedPaid,
              defaultValue: `Purchased ${res.quantity || qty}× ${res.item_name} for ${formattedPaid}!`,
            })
          : t('merchant.purchased_feedback', {
              name: res.item_name,
              price: formattedPaid,
              defaultValue: `Purchased ${res.item_name} for ${formattedPaid}!`,
            });
      setFeedback({
        type: 'success',
        text: msg,
        quickEquip:
          res.quick_equip_eligible && res.quick_equip_slot && (res.purchased_item_ids?.[0] || res.item_id)
            ? {
                itemId: res.purchased_item_ids?.[0] ?? res.item_id,
                slot: res.quick_equip_slot,
                isSwap: Boolean(res.quick_equip_is_swap),
                res,
              }
            : null,
        quickBelt:
          res.quick_belt_eligible && res.quick_belt_pin_key
            ? { pinKey: res.quick_belt_pin_key, res }
            : null,
      });
      setShop((prev) =>
        prev
          ? {
              ...prev,
              gold: res.gold ?? prev.gold,
              patronage: res.patronage ?? prev.patronage,
              stock: Array.isArray(res.stock) ? res.stock : prev.stock,
              inventory: Array.isArray(res.stock) ? res.stock : prev.inventory,
              pinned_seasonal_items: Array.isArray(res.stock)
                ? res.stock.filter((it) => isSeasonalPinnedItem(it))
                : prev.pinned_seasonal_items,
            }
          : prev
      );
      if (res && (res.weather_comfort || res.active_conditions)) {
        onSessionPatch?.(res);
      }
      sellTabStaleRef.current = true;
      if (activeTab === 'sell') {
        await loadShop({
          vendorKey: shop?.vendor_key || selectedVendorKey,
          merchantType: shop?.merchant_type || selectedStoreType,
        });
        if (ctxSeq !== contextSeqRef.current) return;
        sellTabStaleRef.current = false;
      }
      onTransactionComplete?.();
    } catch (err) {
      if (ctxSeq !== contextSeqRef.current) return;
      if (err?.status === 409) {
        await loadShop({
          vendorKey: selectedVendorKeyRef.current || '',
          merchantType: selectedStoreTypeRef.current || '',
          clearOnError: true,
        });
        if (ctxSeq !== contextSeqRef.current) return;
      }
      setFeedback({
        type: 'error',
        text: err.message || t('merchant.purchase_failed', 'Purchase failed'),
      });
    } finally {
      if (ctxSeq === contextSeqRef.current) {
        setBusyKey(null);
      }
    }
  };

  const handleSellSingle = async (item) => {
    if (busyKey || !session?.id || !user?.user_id || isClosedMode) return;
    const ctxSeq = contextSeqRef.current;
    setBusyKey(`sell:${item.id}`);
    setFeedback(null);
    try {
      const res = await apiCall('/api/merchant/sell', {
        method: 'POST',
        idempotencyKey: createIdempotencyKey(),
        body: JSON.stringify({
          session_id: session.id,
          user_id: user.user_id,
          item_id: item.id,
          ...buildVendorPayload(),
        }),
      });
      if (ctxSeq !== contextSeqRef.current) return;
      const formattedEarned = formatScenarioCurrency(res.gold_earned, scenarioKey);
      setFeedback({
        type: 'success',
        text: t('merchant.sold_feedback', {
          name: res.item_name,
          gold: formattedEarned,
          defaultValue: `Sold ${res.item_name} for ${formattedEarned}!`,
        }),
      });
      setSelectedSellIds((prev) => prev.filter((id) => id !== item.id));
      setShop((prev) =>
        prev
          ? {
              ...prev,
              gold: res.gold ?? prev.gold,
              patronage: res.patronage ?? prev.patronage,
              sellable_items: (prev.sellable_items || []).filter((it) => it.id !== item.id),
              buyback_items: Array.isArray(res.buyback_items) ? res.buyback_items : prev.buyback_items,
            }
          : prev
      );
      if (res && (res.weather_comfort || res.active_conditions)) {
        onSessionPatch?.(res);
      }
      onTransactionComplete?.();
    } catch (err) {
      if (ctxSeq !== contextSeqRef.current) return;
      setFeedback({
        type: 'error',
        text: err.message || t('merchant.sale_failed', 'Sale failed'),
      });
    } finally {
      if (ctxSeq === contextSeqRef.current) {
        setBusyKey(null);
      }
    }
  };

  const handleSellBulk = async (itemIds) => {
    if (busyKey || !session?.id || !user?.user_id || !itemIds?.length || isClosedMode) return;
    const ctxSeq = contextSeqRef.current;
    setBusyKey('sell-bulk');
    setFeedback(null);
    try {
      const res = await apiCall('/api/merchant/sell-bulk', {
        method: 'POST',
        idempotencyKey: createIdempotencyKey(),
        body: JSON.stringify({
          session_id: session.id,
          user_id: user.user_id,
          item_ids: itemIds,
          ...buildVendorPayload(),
        }),
      });
      if (ctxSeq !== contextSeqRef.current) return;
      const idSet = new Set(itemIds);
      const formattedEarned = formatScenarioCurrency(res.gold_earned, scenarioKey);
      setFeedback({
        type: 'success',
        text: t('merchant.sold_bulk_feedback', {
          count: res.sold_count ?? itemIds.length,
          gold: formattedEarned,
          defaultValue: `Sold ${res.sold_count ?? itemIds.length} items for ${formattedEarned}!`,
        }),
      });
      setSelectedSellIds([]);
      setShop((prev) =>
        prev
          ? {
              ...prev,
              gold: res.gold ?? prev.gold,
              patronage: res.patronage ?? prev.patronage,
              sellable_items: (prev.sellable_items || []).filter((it) => !idSet.has(it.id)),
              buyback_items: Array.isArray(res.buyback_items) ? res.buyback_items : prev.buyback_items,
            }
          : prev
      );
      if (res && (res.weather_comfort || res.active_conditions)) {
        onSessionPatch?.(res);
      }
      onTransactionComplete?.();
    } catch (err) {
      if (ctxSeq !== contextSeqRef.current) return;
      setFeedback({
        type: 'error',
        text: err.message || t('merchant.bulk_sale_failed', 'Bulk sale failed'),
      });
    } finally {
      if (ctxSeq === contextSeqRef.current) {
        setBusyKey(null);
      }
    }
  };

  const handleBuyback = async (entry) => {
    if (busyKey || !session?.id || !user?.user_id || !entry?.buyback_id || isClosedMode) return;
    const ctxSeq = contextSeqRef.current;
    setBusyKey(`buyback:${entry.buyback_id}`);
    setFeedback(null);
    try {
      const res = await apiCall('/api/merchant/buyback', {
        method: 'POST',
        idempotencyKey: createIdempotencyKey(),
        body: JSON.stringify({
          session_id: session.id,
          user_id: user.user_id,
          buyback_id: entry.buyback_id,
          ...buildVendorPayload(),
        }),
      });
      if (ctxSeq !== contextSeqRef.current) return;
      const formattedPaid = formatScenarioCurrency(res.price_paid, scenarioKey);
      setFeedback({
        type: 'success',
        text: t('merchant.buyback_feedback', {
          name: res.item_name,
          price: formattedPaid,
          defaultValue: `Bought back ${res.item_name} for ${formattedPaid}!`,
        }),
      });
      setShop((prev) =>
        prev
          ? {
              ...prev,
              gold: res.gold ?? prev.gold,
              patronage: res.patronage ?? prev.patronage,
              buyback_items: Array.isArray(res.buyback_items) ? res.buyback_items : prev.buyback_items,
            }
          : prev
      );
      sellTabStaleRef.current = true;
      onTransactionComplete?.();
    } catch (err) {
      if (ctxSeq !== contextSeqRef.current) return;
      setFeedback({
        type: 'error',
        text: err.message || t('merchant.buyback_failed', 'Buyback failed'),
      });
    } finally {
      if (ctxSeq === contextSeqRef.current) {
        setBusyKey(null);
      }
    }
  };

  const handleHaggle = async () => {
    if (busyKey || !session?.id || !user?.user_id || isClosedMode) return;
    const ctxSeq = contextSeqRef.current;
    setBusyKey('haggle');
    setFeedback(null);
    try {
      const res = await apiCall('/api/merchant/haggle', {
        method: 'POST',
        body: JSON.stringify({
          session_id: session.id,
          user_id: user.user_id,
          ...buildVendorPayload(),
        }),
      });
      if (ctxSeq !== contextSeqRef.current) return;
      setFeedback({
        type: res.haggle_succeeded ? 'success' : 'error',
        text:
          res.message ||
          (res.haggle_succeeded
            ? t('merchant.haggle_success', 'Haggle succeeded!')
            : t('merchant.haggle_failed', 'Haggle failed.')),
      });
      setShop((prev) =>
        prev
          ? {
              ...prev,
              haggle_attempts: res.haggle_attempts ?? prev.haggle_attempts,
              haggle_attempts_left: res.haggle_attempts_left ?? prev.haggle_attempts_left,
              haggle_discount_pct: res.haggle_discount_pct ?? prev.haggle_discount_pct,
              haggle_locked_today: res.haggle_locked_today ?? prev.haggle_locked_today,
              discount_pct: res.discount_pct ?? prev.discount_pct,
              patronage: res.patronage ?? prev.patronage,
              stock: Array.isArray(res.stock) ? res.stock : prev.stock,
              inventory: Array.isArray(res.stock) ? res.stock : prev.inventory,
              pinned_seasonal_items: Array.isArray(res.stock)
                ? res.stock.filter((it) => isSeasonalPinnedItem(it))
                : prev.pinned_seasonal_items,
            }
          : prev
      );
      if (res.success || res.patronage !== undefined || res.haggle_discount_pct !== undefined) {
        sellTabStaleRef.current = true;
      }
    } catch (err) {
      if (ctxSeq !== contextSeqRef.current) return;
      setFeedback({
        type: 'error',
        text: err.message || t('merchant.haggle_attempt_failed', 'Haggle attempt failed'),
      });
    } finally {
      if (ctxSeq === contextSeqRef.current) {
        setBusyKey(null);
      }
    }
  };

  const tabs = [
    { id: 'buy', label: `${t('merchant.buy_wares', 'Buy Wares')} (${shop?.stock?.length || 0})` },
    {
      id: 'sell',
      label: `${t('merchant.sell_pack', 'Sell Pack')} (${shop?.sellable_items?.length || 0})`,
    },
    {
      id: 'buyback',
      label: `${t('merchant.tab_buyback', 'Buyback')} (${shop?.buyback_items?.length || 0})`,
    },
    ...(workshopTabVisible
      ? [{ id: 'workshop', label: t('workshop.tab', 'Workshop'), icon: Hammer }]
      : []),
  ];

  return (
    <AcrylicModal
      isOpen={isOpen}
      onClose={onClose}
      label={shop?.merchant_name || t('merchant.title_fallback', 'Merchant Emporium')}
      maxWidthClass="max-w-5xl"
      className="!overflow-visible"
    >
      <MerchantHeader
        shop={shop}
        scenarioKey={scenarioKey}
        loading={loading}
        busyKey={busyKey}
        isClosedMode={isClosedMode}
        inCombat={Boolean(session?.in_combat)}
        onClose={onClose}
        onSwitchVendor={handleSwitchVendor}
        onHaggle={handleHaggle}
        onTalkToClerk={onTalkToClerk}
      />

      {!isClosedMode && (
        <div
          role="tablist"
          className="px-4 py-1.5 border-b border-fantasy-border/35 flex flex-wrap items-center gap-1.5 shrink-0"
        >
          {tabs.map((tab) => {
            const TabIcon = tab.icon || null;
            const selected = activeTab === tab.id;
            return (
              <MotionButton
                key={tab.id}
                id={`merchant-tab-${tab.id}`}
                role="tab"
                aria-selected={selected}
                aria-controls="merchant-tabpanel"
                onClick={() => {
                  setActiveTab(tab.id);
                  if (tab.id === 'sell' && sellTabStaleRef.current) {
                    sellTabStaleRef.current = false;
                    loadShop({
                      vendorKey: shop?.vendor_key || selectedVendorKey,
                      merchantType: shop?.merchant_type || selectedStoreType,
                    });
                  }
                }}
                className={`px-3 py-1 rounded-lg text-xs font-semibold uppercase tracking-wider leading-snug inline-flex items-center gap-1 transition-colors cursor-pointer ${
                  selected
                    ? 'bg-fantasy-accent/20 text-fantasy-accent border border-fantasy-accent/45'
                    : 'text-gray-300 hover:text-gray-100 hover:bg-gray-500/10 border border-transparent'
                }`}
              >
                {TabIcon && <TabIcon size={12} aria-hidden="true" />}
                <span>{tab.label}</span>
              </MotionButton>
            );
          })}
        </div>
      )}

      {feedback && (
        <div
          className={`mx-4 mt-2 px-3 py-2 rounded-xl border text-xs flex flex-wrap items-center justify-between gap-2 shrink-0 ${
            feedback.type === 'error'
              ? 'bg-red-500/15 border-red-500/40 text-red-200'
              : 'bg-emerald-500/15 border-emerald-500/40 text-emerald-200'
          }`}
        >
          <span className="leading-snug">{feedback.text}</span>
          <div className="flex flex-wrap items-center gap-2 shrink-0">
            {feedback.quickEquip && (
              <MotionButton
                onClick={() => {
                  onQuickEquip?.(
                    feedback.quickEquip.itemId,
                    feedback.quickEquip.slot,
                    feedback.quickEquip.res
                  );
                }}
                className="px-2.5 py-1 rounded-lg bg-amber-500/20 hover:bg-amber-500/30 text-amber-100 border border-amber-400/50 text-xs font-semibold inline-flex items-center gap-1 leading-snug cursor-pointer"
              >
                <Shield size={12} aria-hidden="true" />
                <span>
                  {feedback.quickEquip.isSwap
                    ? t('merchant.swap_slot_cta', {
                        slot: feedback.quickEquip.slot,
                        defaultValue: `Swap ${feedback.quickEquip.slot}`,
                      })
                    : t('merchant.equip_slot_cta', {
                        slot: feedback.quickEquip.slot,
                        defaultValue: `Equip (${feedback.quickEquip.slot})`,
                      })}
                </span>
              </MotionButton>
            )}
            {feedback.quickBelt && (
              <MotionButton
                onClick={() => {
                  onQuickBeltPin?.(feedback.quickBelt.pinKey, feedback.quickBelt.res);
                }}
                className="px-2.5 py-1 rounded-lg bg-sky-500/20 hover:bg-sky-500/30 text-sky-100 border border-sky-400/50 text-xs font-semibold inline-flex items-center gap-1 leading-snug cursor-pointer"
              >
                <Pin size={12} aria-hidden="true" />
                <span>{t('merchant.pin_quick_belt_cta', 'Pin to Quick-Belt')}</span>
              </MotionButton>
            )}
            <button
              type="button"
              onClick={() => setFeedback(null)}
              aria-label={t('common.close', 'Close')}
              className="text-gray-300 hover:text-white cursor-pointer"
            >
              <X size={13} aria-hidden="true" />
            </button>
          </div>
        </div>
      )}

      <div
        id="merchant-tabpanel"
        role={!isClosedMode ? 'tabpanel' : undefined}
        aria-labelledby={!isClosedMode ? `merchant-tab-${activeTab}` : undefined}
        className="flex-1 min-h-0 overflow-y-auto overscroll-contain custom-scrollbar px-4 pt-2 pb-2"
      >
        {loading ? (
          <div className="text-center py-12 text-gray-300 text-xs animate-pulse">
            {t('merchant.appraising', 'Appraising merchant stock...')}
          </div>
        ) : isClosedMode ? (
          <div className="py-8 px-2 text-center space-y-2.5">
            <div className="w-10 h-10 mx-auto rounded-xl bg-rose-950/65 border border-rose-600/45 flex items-center justify-center text-rose-200">
              <Lock size={18} aria-hidden="true" />
            </div>
            <h3 className="text-sm font-bold text-gray-100">
              {t('merchant.closed_mode_title', 'Currently Closed')}
            </h3>
            <p className="text-xs text-gray-200 max-w-md mx-auto leading-snug">
              {shop?.closed_message ||
                shop?.shop_closed_reason ||
                t(
                  'merchant.closed_mode_disabled_hint',
                  'Trading is unavailable while this counter is closed.'
                )}
            </p>
            {shop?.hours_summary && (
              <div className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-gray-800/70 border border-fantasy-border/50 text-xs font-mono text-gray-200">
                <Clock size={12} aria-hidden="true" />
                <span>
                  {t('merchant.closed_mode_hours', {
                    hours: shop.hours_summary,
                    defaultValue: `Hours: ${shop.hours_summary}`,
                  })}
                </span>
              </div>
            )}
            <p className="text-xs text-gray-300">
              {t(
                'merchant.closed_mode_disabled_hint',
                'Trading is unavailable while this counter is closed.'
              )}
            </p>
          </div>
        ) : activeTab === 'buy' ? (
          <MerchantBuyTab
            shop={shop}
            scenarioKey={scenarioKey}
            isNonCombatShop={isNonCombatShop}
            busyKey={busyKey}
            selectedCategory={selectedCategory}
            onSelectCategory={setSelectedCategory}
            searchQuery={searchQuery}
            onSearchChange={setSearchQuery}
            sortBy={sortBy}
            onSortChange={setSortBy}
            buyQtyMap={buyQtyMap}
            onSetQty={(key, nextQty) => setBuyQtyMap((prev) => ({ ...prev, [key]: nextQty }))}
            onBuy={handleBuy}
          />
        ) : activeTab === 'sell' ? (
          <MerchantSellTab
            sellableItems={shop?.sellable_items}
            scenarioKey={scenarioKey}
            busyKey={busyKey}
            selectedIds={selectedSellIds}
            onSetSelectedIds={setSelectedSellIds}
            onSellSingle={handleSellSingle}
            onSellBulk={handleSellBulk}
          />
        ) : activeTab === 'buyback' ? (
          <MerchantBuybackTab
            buybackItems={shop?.buyback_items}
            gold={shop?.gold ?? 0}
            scenarioKey={scenarioKey}
            busyKey={busyKey}
            onBuyback={handleBuyback}
          />
        ) : activeTab === 'workshop' && workshopTabVisible ? (
          <WorkshopPanel
            session={session}
            user={user}
            vendorKey={shop?.vendor_key || selectedVendorKey || ''}
            merchantType={shop?.merchant_type || selectedStoreType || ''}
            scenarioKey={scenarioKey}
            gold={shop?.gold ?? 0}
            onSessionPatch={onSessionPatch}
            onWorkshopComplete={(res) => {
              setShop((prev) =>
                prev
                  ? {
                      ...prev,
                      gold: res?.gold ?? prev.gold,
                    }
                  : prev
              );
              sellTabStaleRef.current = true;
              onTransactionComplete?.();
            }}
          />
        ) : null}
      </div>

      <NearbyDistrictFooter
        nearbyShops={shop?.nearby_shops}
        defaultExpanded={isClosedMode}
      />
    </AcrylicModal>
  );
};

export default MerchantModal;

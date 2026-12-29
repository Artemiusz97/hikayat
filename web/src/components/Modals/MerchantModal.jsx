import { useState, useEffect, useCallback, useMemo, useRef } from 'react';
import { useTranslation } from 'react-i18next';
import { X, ShoppingBag, Tag, MessageCircle, Package, Handshake, Ear, CheckCircle2, Sparkles, Hammer } from 'lucide-react';
import { apiCall, createIdempotencyKey } from '../../api/client';
import CurrencyBadge from '../Common/CurrencyBadge';
import { formatScenarioCurrency } from '../../utils/currency';
import { stripEnvelopeTags } from '../../utils/consumables';
import { parseRawStatDeltas } from '../Sidebar/character/equipmentHelpers';
import { AcrylicModal, MotionButton } from '../Common/MotionPrimitives';
import WorkshopPanel from './WorkshopPanel';

const NON_COMBAT_SHOP_SCENARIOS = new Set([
  'high_school_drama',
  'high_school',
  'highschool',
  'highschool_drama',
  'high_school_romance',
  'slice_of_life',
]);

const SHOP_BADGE_KEY_MAP = {
  'ooc prep': 'consumables.badge_ooc_prep',
  focus: 'consumables.badge_focus',
  morale: 'consumables.badge_morale',
  warming: 'consumables.badge_warming',
  cooling: 'consumables.badge_cooling',
  drying: 'consumables.badge_drying',
  shareable: 'consumables.badge_shareable',
  cleanse: 'consumables.badge_cleanse',
  'study shield': 'consumables.badge_study_shield',
  '18+ drink': 'consumables.badge_alcohol',
  covert: 'consumables.badge_covert',
  intimate: 'consumables.badge_intimate',
};

const isNonCombatShopContext = (scenarioKey, explicitFlag) => {
  const norm = String(scenarioKey || '').trim().toLowerCase().replace(/[-\s]+/g, '_');
  if (norm.includes('anomalous')) return false;
  if (explicitFlag === true) return true;
  return NON_COMBAT_SHOP_SCENARIOS.has(norm) || norm.includes('slice_of_life');
};

const getShopBadgeToneClass = (rawLabel) => {
  const low = String(rawLabel || '').trim().toLowerCase();
  if (low === 'warming') {
    return 'bg-orange-950/60 text-orange-200 border-orange-600/45';
  }
  if (low === 'cooling' || low === 'drying') {
    return 'bg-sky-950/60 text-sky-200 border-sky-600/45';
  }
  if (low === 'focus' || low === 'morale' || low === 'shareable' || low === 'study shield') {
    return 'bg-emerald-950/55 text-emerald-200 border-emerald-700/50';
  }
  if (low.startsWith('duration:') || low.startsWith('taste:') || low === 'ooc prep') {
    return 'bg-gray-800/70 text-gray-200 border-fantasy-border/50';
  }
  return 'bg-cyan-950/60 text-cyan-200 border-cyan-700/45 font-mono';
};

const normalizeShopDisplayBadges = (item, { isNonCombat, skipLabels = new Set(), t }) => {
  const meta = item?.metadata && typeof item.metadata === 'object' ? item.metadata : {};
  const role = String(item?.consumable_role || meta?.consumable_role || '').trim().toLowerCase();
  const typeLow = String(item?.item_type || '').trim().toLowerCase();
  const isItemNonCombat =
    isNonCombat ||
    item?.combat_usable === false ||
    meta?.combat_usable === false ||
    role === 'food' ||
    role === 'drink' ||
    typeLow === 'food' ||
    typeLow === 'drink';

  const rawList = [
    ...(Array.isArray(item?.stat_badges) ? item.stat_badges : []),
    ...(Array.isArray(item?.badges) ? item.badges : []),
  ];
  const seen = new Set();
  const out = [];
  for (const raw of rawList) {
    const clean = String(raw || '').trim();
    if (!clean) continue;
    const low = clean.toLowerCase();
    if (skipLabels.has(low)) continue;
    if (isNonCombat && (/^(?:hp|mp):\s*max\(/i.test(clean) || /^(?:aoe\s*)?dmg/i.test(clean) || /^\d+\s*dmg$/i.test(clean))) {
      continue;
    }
    if (isItemNonCombat && /^\+100\s*init$/i.test(clean)) {
      continue;
    }
    const mappedKey = SHOP_BADGE_KEY_MAP[low];
    const displayLabel = mappedKey ? t(mappedKey, clean) : clean;
    const dedupeKey = displayLabel.toLowerCase();
    if (seen.has(dedupeKey)) continue;
    seen.add(dedupeKey);
    out.push({
      raw: clean,
      label: displayLabel,
      toneClass: getShopBadgeToneClass(clean),
    });
  }
  return out;
};

const isSeasonalPinnedItem = (item) => {
  if (!item || typeof item !== 'object') return false;
  const meta = item.metadata && typeof item.metadata === 'object' ? item.metadata : {};
  return Boolean(
    item.festival_limited ||
      item.seasonal_tag ||
      item.pinned_section ||
      item.requires_spirit_bazaar ||
      meta.festival_limited ||
      meta.seasonal_tag ||
      meta.requires_spirit_bazaar
  );
};

const MerchantModal = ({ isOpen, onClose, session, user, onTransactionComplete, onRefreshCodex, onSessionPatch = null }) => {
  const { t } = useTranslation();
  const [shop, setShop] = useState(null);
  const [loading, setLoading] = useState(false);
  const [activeTab, setActiveTab] = useState('buy'); // 'buy' | 'sell' | 'rumors' | 'workshop'
  const [selectedStoreType, setSelectedStoreType] = useState(null);
  const [busyKey, setBusyKey] = useState(null);
  const [feedback, setFeedback] = useState(null);
  const loadSeqRef = useRef(0);
  const loadAbortRef = useRef(null);
  const sellTabStaleRef = useRef(false);
  const selectedStoreTypeRef = useRef(selectedStoreType);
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
  const prevLocForSeasonalRef = useRef(session?.current_location);
  const prevOpenForSeasonalRef = useRef(isOpen);

  const loadShop = useCallback(async (overrideType = undefined, { clearOnError = false } = {}) => {
    if (!session?.id || !user?.user_id) return;
    const seq = ++loadSeqRef.current;
    loadAbortRef.current?.abort();
    const controller = new AbortController();
    loadAbortRef.current = controller;

    setLoading(true);
    try {
      const mType = overrideType !== undefined ? overrideType : selectedStoreTypeRef.current;
      const query = mType
        ? `/api/merchant/${session.id}?user_id=${user.user_id}&merchant_type=${encodeURIComponent(mType)}`
        : `/api/merchant/${session.id}?user_id=${user.user_id}`;
      const data = await apiCall(query, { signal: controller.signal });
      if (seq !== loadSeqRef.current) return;
      setShop(data);
      if (data?.merchant_type) {
        setSelectedStoreType(data.merchant_type);
      }
    } catch (err) {
      if (err?.name === 'AbortError' || err?.isUserAbort || seq !== loadSeqRef.current) return;
      if (clearOnError) {
        setShop(null);
      }
      setFeedback({ type: 'error', text: err.message || t('merchant.load_wares_failed', 'Failed to load merchant wares') });
    } finally {
      if (seq === loadSeqRef.current) {
        setLoading(false);
      }
    }
  }, [session?.id, user?.user_id, t]);

  useEffect(() => {
    setSelectedStoreType(null);
    setShop(null);
  }, [session?.id, session?.current_location]);

  useEffect(() => {
    if (isOpen) {
      setFeedback(null);
      setSelectedStoreType(null);
      setShop(null);
      loadShop('');
    } else {
      loadAbortRef.current?.abort();
      loadSeqRef.current += 1;
    }
    return () => {
      loadAbortRef.current?.abort();
    };
  }, [isOpen, session?.current_location, loadShop]);

  useEffect(() => {
    const wasOpen = prevOpenForSeasonalRef.current;
    const prevKey = prevSeasonalRefreshRef.current;
    const prevLoc = prevLocForSeasonalRef.current;
    prevOpenForSeasonalRef.current = isOpen;
    prevSeasonalRefreshRef.current = seasonalRefreshKey;
    prevLocForSeasonalRef.current = session?.current_location;
    if (
      wasOpen &&
      isOpen &&
      prevLoc === session?.current_location &&
      prevKey !== seasonalRefreshKey
    ) {
      loadShop(selectedStoreTypeRef.current || '', { clearOnError: true });
    }
  }, [isOpen, seasonalRefreshKey, session?.current_location, loadShop]);

  const handleSwitchStore = async (storeType) => {
    setSelectedStoreType(storeType);
    setFeedback(null);
    await loadShop(storeType);
  };

  const workshopTabVisible = Boolean(shop?.workshop_enabled) && !shop?.is_phone_shop;

  useEffect(() => {
    if (activeTab === 'workshop' && !workshopTabVisible) {
      setActiveTab('buy');
    }
  }, [activeTab, workshopTabVisible]);

  const handleBuy = async (itemName) => {
    if (busyKey || !session?.id || !user?.user_id) return;
    setBusyKey(`buy:${itemName}`);
    setFeedback(null);
    try {
      const res = await apiCall('/api/merchant/buy', {
        method: 'POST',
        idempotencyKey: createIdempotencyKey(),
        body: JSON.stringify({
          session_id: session.id,
          user_id: user.user_id,
          item_name: itemName,
          merchant_type: shop?.merchant_type || selectedStoreType
        })
      });
      const formattedPaid = formatScenarioCurrency(res.price_paid, scenarioKey);
      setFeedback({
        type: 'success',
        text: t('merchant.purchased_feedback', {
          name: res.item_name,
          price: formattedPaid,
          defaultValue: `Purchased ${res.item_name} for ${formattedPaid}!`,
        }),
      });
      setShop((prev) =>
        prev
          ? {
              ...prev,
              gold: res.gold ?? prev.gold,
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
        await loadShop(shop?.merchant_type || selectedStoreType);
        sellTabStaleRef.current = false;
      }
      if (onTransactionComplete) onTransactionComplete();
    } catch (err) {
      if (err?.status === 409) {
        await loadShop(selectedStoreTypeRef.current || '', { clearOnError: true });
      }
      setFeedback({ type: 'error', text: err.message || t('merchant.purchase_failed', 'Purchase failed') });
    } finally {
      setBusyKey(null);
    }
  };

  const handleSell = async (item) => {
    if (busyKey || !session?.id || !user?.user_id) return;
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
          merchant_type: shop?.merchant_type || selectedStoreType
        })
      });
      const formattedEarned = formatScenarioCurrency(res.gold_earned, scenarioKey);
      setFeedback({
        type: 'success',
        text: t('merchant.sold_feedback', {
          name: res.item_name,
          gold: formattedEarned,
          defaultValue: `Sold ${res.item_name} for ${formattedEarned}!`,
        }),
      });
      setShop((prev) =>
        prev
          ? {
              ...prev,
              gold: res.gold ?? prev.gold,
              sellable_items: (prev.sellable_items || []).filter((it) => it.id !== item.id),
            }
          : prev
      );
      if (res && (res.weather_comfort || res.active_conditions)) {
        onSessionPatch?.(res);
      }
      if (onTransactionComplete) onTransactionComplete();
    } catch (err) {
      setFeedback({ type: 'error', text: err.message || t('merchant.sale_failed', 'Sale failed') });
    } finally {
      setBusyKey(null);
    }
  };

  const handleHaggle = async () => {
    if (busyKey || !session?.id || !user?.user_id) return;
    setBusyKey('haggle');
    setFeedback(null);
    try {
      const res = await apiCall('/api/merchant/haggle', {
        method: 'POST',
        body: JSON.stringify({
          session_id: session.id,
          user_id: user.user_id,
          merchant_type: shop?.merchant_type || selectedStoreType
        })
      });
      setFeedback({
        type: res.haggle_succeeded ? 'success' : 'error',
        text: res.message || (res.haggle_succeeded ? t('merchant.haggle_success', 'Haggle succeeded!') : t('merchant.haggle_failed', 'Haggle failed.'))
      });
      setShop((prev) =>
        prev
          ? {
              ...prev,
              haggle_attempts: res.haggle_attempts ?? prev.haggle_attempts,
              haggle_attempts_left: res.haggle_attempts_left ?? prev.haggle_attempts_left,
              haggle_discount_pct: res.haggle_discount_pct ?? prev.haggle_discount_pct,
              discount_pct: res.discount_pct ?? prev.discount_pct,
              stock: Array.isArray(res.stock) ? res.stock : prev.stock,
              inventory: Array.isArray(res.stock) ? res.stock : prev.inventory,
              pinned_seasonal_items: Array.isArray(res.stock)
                ? res.stock.filter((it) => isSeasonalPinnedItem(it))
                : prev.pinned_seasonal_items,
            }
          : prev
      );
    } catch (err) {
      setFeedback({ type: 'error', text: err.message || t('merchant.haggle_attempt_failed', 'Haggle attempt failed') });
    } finally {
      setBusyKey(null);
    }
  };

  const handleRevealRumor = async (idx) => {
    if (busyKey || !session?.id || !user?.user_id) return;
    setBusyKey(`rumor:${idx}`);
    setFeedback(null);
    try {
      const res = await apiCall('/api/merchant/rumor', {
        method: 'POST',
        body: JSON.stringify({
          session_id: session.id,
          user_id: user.user_id,
          rumor_index: idx,
          merchant_type: shop?.merchant_type || selectedStoreType
        })
      });
      setFeedback({
        type: res.rumor_succeeded ? 'success' : 'error',
        text: res.message || t('merchant.rumor_investigated', 'Rumor investigated.')
      });
      setShop((prev) =>
        prev
          ? {
              ...prev,
              rumors: Array.isArray(res.rumors) ? res.rumors : prev.rumors,
            }
          : prev
      );
      if (res.rumor_succeeded && onRefreshCodex) {
        onRefreshCodex();
      }
    } catch (err) {
      setFeedback({ type: 'error', text: err.message || t('merchant.rumor_investigate_failed', 'Failed to investigate rumor') });
    } finally {
      setBusyKey(null);
    }
  };

  const haggleLeft = shop?.haggle_attempts_left ?? Math.max(0, 3 - (shop?.haggle_attempts || 0));
  const rawFestMult = Number(shop?.festival_discount_multiplier);
  const festivalDiscountPct =
    Number.isFinite(rawFestMult) && rawFestMult > 0 && rawFestMult < 1
      ? Math.round((1 - rawFestMult) * 100)
      : 0;

  const { pinnedSeasonalItems, regularStockItems } = useMemo(() => {
    const rawStock = Array.isArray(shop?.stock) ? shop.stock : [];
    const extraPinned = Array.isArray(shop?.pinned_seasonal_items)
      ? shop.pinned_seasonal_items
      : [];
    const seenNames = new Set(
      rawStock
        .filter((it) => it && it.name)
        .map((it) => String(it.name).trim().toLowerCase())
    );
    const merged = [...rawStock];
    for (const p of extraPinned) {
      if (!p || !p.name) continue;
      const key = String(p.name).trim().toLowerCase();
      if (!seenNames.has(key)) {
        seenNames.add(key);
        merged.unshift(p);
      }
    }
    const pinned = [];
    const regular = [];
    for (const item of merged) {
      if (!item || typeof item !== 'object') continue;
      if (isSeasonalPinnedItem(item)) pinned.push(item);
      else regular.push(item);
    }
    return { pinnedSeasonalItems: pinned, regularStockItems: regular };
  }, [shop?.stock, shop?.pinned_seasonal_items]);

  const renderBuyItemRow = (item, idx, keyPrefix = 'reg') => {
    const meta = item.metadata && typeof item.metadata === 'object' ? item.metadata : {};
    const isFestivalLimited = Boolean(item.festival_limited || meta.festival_limited);
    const hasSeasonalTag = Boolean(item.seasonal_tag || meta.seasonal_tag);
    const isSpiritBazaar = Boolean(item.requires_spirit_bazaar || meta.requires_spirit_bazaar);
    const price = item.final_price ?? item.price ?? 15;
    const basePrice = item.base_price ?? item.price ?? price;
    const canAfford = (shop?.gold ?? 0) >= price;
    const isBuying = busyKey === `buy:${item.name}`;
    const cleanDescription =
      item.clean_effect || stripEnvelopeTags(item.description || item.effect || '');
    const statDeltaRows = parseRawStatDeltas(
      item.vs_equipped || item.inspect_data?.vs_equipped
    );

    return (
      <div
        key={`${keyPrefix}-${item.name}-${idx}`}
        className="py-3 flex items-center justify-between gap-3"
      >
        <div className="min-w-0 flex-1">
          <div className="flex items-center flex-wrap gap-1.5">
            <span className="font-semibold text-sm text-gray-100 leading-snug">{item.name}</span>
            {item.tier && (
              <span className="text-[10px] px-1.5 py-0.5 rounded bg-indigo-950/70 text-indigo-300 border border-indigo-700/50 font-mono shrink-0">
                T{item.tier}
              </span>
            )}
            <span className="text-[10px] px-1.5 py-0.5 rounded-md bg-gray-500/15 text-gray-300 border border-fantasy-border/40 font-mono">
              {item.item_type || 'Item'}
            </span>
            {isFestivalLimited && (
              <span className="text-[10px] px-2 py-0.5 rounded-full bg-amber-500/20 text-amber-200 border border-amber-400/45 font-semibold leading-snug">
                {t('merchant.festival_limited_badge', 'Festival Limited')}
              </span>
            )}
            {!isFestivalLimited && hasSeasonalTag && (
              <span className="text-[10px] px-2 py-0.5 rounded-full bg-sky-500/15 text-sky-200 border border-sky-400/35 font-semibold leading-snug">
                {t('merchant.seasonal_essentials_badge', 'Seasonal')}
              </span>
            )}
            {isSpiritBazaar && (
              <span className="text-[10px] px-2 py-0.5 rounded-full bg-violet-500/20 text-violet-200 border border-violet-400/40 font-semibold leading-snug">
                {t('merchant.spirit_bazaar_badge', 'Spirit Bazaar')}
              </span>
            )}
            {item.quantity > 1 && (
              <span className="text-[10px] font-mono text-amber-400">x{item.quantity}</span>
            )}
          </div>
          {cleanDescription && (
            <p className="text-xs text-gray-400 mt-1 leading-snug">{cleanDescription}</p>
          )}
          {statDeltaRows.length > 0 && (
            <div className="space-y-1 mt-1.5">
              <span className="text-[10px] font-bold uppercase tracking-wider text-gray-400 block leading-snug">
                🔄 {t('inventory.vs_equipped', 'vs Equipped Comparison')}
              </span>
              <div className="flex flex-wrap gap-1">
                {statDeltaRows.map(({ key: statName, num, display }) => {
                  const isCategorical =
                    num === null || num === undefined || Number.isNaN(num);
                  const isUp = !isCategorical && num > 0;
                  return (
                    <span
                      key={statName}
                      className={`px-2 py-0.5 rounded border font-mono text-[10px] inline-flex items-center gap-1 leading-snug ${
                        isCategorical
                          ? 'bg-slate-900/60 border-slate-600/50 text-slate-200'
                          : isUp
                            ? 'bg-emerald-950/50 border-emerald-700/50 text-emerald-300'
                            : 'bg-red-950/50 border-red-800/50 text-red-300'
                      }`}
                      title={display || undefined}
                    >
                      <span className="uppercase">{statName}</span>
                      <span className="font-bold shrink-0">
                        {isCategorical
                          ? display || '—'
                          : isUp
                            ? `🔺 +${num}`
                            : `🔻 ${num}`}
                      </span>
                    </span>
                  );
                })}
              </div>
            </div>
          )}
          {(() => {
            const extraSeasonal = (Array.isArray(item.seasonal_badges) ? item.seasonal_badges : []).filter(
              (b) => b && b.key && b.key !== 'festival_limited' && b.key !== 'spirit_bazaar'
            );
            const skipLabels = new Set(
              extraSeasonal.map((b) => String(b.label || b.key).trim().toLowerCase())
            );
            if (isFestivalLimited) skipLabels.add('festival limited');
            if (hasSeasonalTag) skipLabels.add('seasonal');
            if (isSpiritBazaar) skipLabels.add('spirit bazaar');
            const displayBadges = normalizeShopDisplayBadges(item, {
              isNonCombat: isNonCombatShop,
              skipLabels,
              t,
            });
            if (extraSeasonal.length === 0 && displayBadges.length === 0) return null;
            return (
              <div className="flex flex-wrap gap-1 mt-1.5">
                {extraSeasonal.map((b) => (
                  <span
                    key={`${keyPrefix}-${item.name}-sb-${b.key}`}
                    className="text-[10px] px-1.5 py-0.5 rounded bg-sky-500/15 text-sky-200 border border-sky-400/35 font-semibold leading-snug"
                  >
                    {t(`inventory.seasonal_badge.${b.key}`, b.label || b.key)}
                  </span>
                ))}
                {displayBadges.map((bObj, sIdx) => (
                  <span
                    key={`${keyPrefix}-${item.name}-st-${sIdx}`}
                    className={`text-[10px] px-1.5 py-0.5 rounded border leading-snug ${bObj.toneClass}`}
                  >
                    {bObj.label}
                  </span>
                ))}
              </div>
            );
          })()}
        </div>

        <MotionButton
          onClick={() => handleBuy(item.name)}
          disabled={!canAfford || isBuying}
          className="px-3 py-1.5 rounded-lg bg-amber-500/20 hover:bg-amber-500/30 text-amber-300 border border-amber-500/50 text-xs font-bold font-mono tabular-nums flex items-center gap-1.5 shrink-0 disabled:opacity-40 transition-colors"
        >
          <span className="flex items-center gap-1">
            {basePrice > price && (
              <span className="text-[10px] opacity-60 line-through">
                {formatScenarioCurrency(basePrice, scenarioKey)}
              </span>
            )}
            <span>{isBuying ? '...' : formatScenarioCurrency(price, scenarioKey)}</span>
          </span>
        </MotionButton>
      </div>
    );
  };

  return (
    <AcrylicModal
      isOpen={isOpen}
      onClose={onClose}
      label={shop?.merchant_name || t('merchant.title_fallback', 'Merchant Emporium')}
      maxWidthClass="max-w-2xl"
    >
        {/* Header */}
        <div className="px-4 py-3.5 border-b border-fantasy-border/35 flex items-center justify-between gap-2 shrink-0">
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="p-2 rounded-xl bg-amber-500/15 border border-amber-500/40 text-amber-400 shrink-0">
              <ShoppingBag size={18} />
            </div>
            <div className="min-w-0">
              <h3
                className="font-rpg font-bold text-base text-fantasy-accent truncate"
                title={shop?.merchant_name || t('merchant.title_fallback', 'Merchant Emporium')}
              >
                {shop?.merchant_name || t('merchant.title_fallback', 'Merchant Emporium')}
              </h3>
              <p className="text-xs text-gray-400 line-clamp-1">
                {shop?.merchant_description || t('merchant.desc_fallback', 'Browse local wares, trade equipment, or listen for rumors.')}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            <CurrencyBadge amount={shop?.gold ?? 0} scenario={scenarioKey} size="sm" />
            <MotionButton onClick={onClose} aria-label={t('common.close', 'Close')} className="hk-icon-btn h-8 min-w-8">
              <X size={18} />
            </MotionButton>
          </div>
        </div>

        {/* Specialist Store Directory Switcher */}
        {((Array.isArray(shop?.available_stores) && shop.available_stores.length > 1) || shop?.is_night_market) && (
          <div className="px-4 py-2 border-b border-fantasy-border/35 flex flex-wrap items-center gap-1.5 shrink-0">
            <span className="text-[10px] uppercase tracking-wider font-bold text-gray-400 mr-1 shrink-0">
              {shop?.is_night_market
                ? t('spirit_realm.night_market_wings_title', '4-Wing Night Market Stalls')
                : t('merchant.bazaar_stalls', 'Bazaar Stalls:')}
            </span>
            {shop?.twin_moon_fair_active && (
              <span className="text-[9.5px] font-bold px-2 py-0.5 rounded-full bg-amber-950/70 text-amber-300 border border-amber-600/60">
                🌙 {t('spirit_realm.night_market_fair_discount', 'Twin-Moon Fair (-15%)')}
              </span>
            )}
            {shop?.drifting_lanterns_active && (
              <span className="text-[9.5px] font-bold px-2 py-0.5 rounded-full bg-indigo-950/70 text-indigo-200 border border-indigo-600/60">
                🏮 {t('spirit_realm.night_market_lantern_tide', 'Drifting Lanterns Tide — ferryman fee waived')}
              </span>
            )}
            {(shop?.available_stores || []).map((st) => {
              const isSelected = (shop?.merchant_type || selectedStoreType) === st.type;
              const isFestivalStall = st.type === 'festival_stall';
              const storeLabel = isFestivalStall
                ? t('merchant.festival_stall_label', st.title || 'Seasonal & Festival Stall')
                : st.title;
              return (
                <MotionButton
                  key={st.type}
                  data-testid={`merchant-store-${st.type}`}
                  onClick={() => handleSwitchStore(st.type)}
                  disabled={loading}
                  className={`px-2.5 py-1 rounded-lg text-[11px] font-semibold flex items-center gap-1 border leading-snug transition-colors ${
                    isSelected
                      ? isFestivalStall
                        ? 'bg-rose-500/20 border-rose-400/60 text-rose-200'
                        : 'bg-amber-500/20 border-amber-500/60 text-amber-300'
                      : isFestivalStall
                        ? 'bg-amber-500/10 border-amber-400/40 text-amber-200 hover:bg-amber-500/20'
                        : 'bg-gray-500/10 border-fantasy-border/40 text-gray-300 hover:text-gray-100 hover:border-fantasy-border'
                  }`}
                >
                  <span>{st.emoji || '🛍️'}</span>
                  <span>{storeLabel}</span>
                </MotionButton>
              );
            })}
          </div>
        )}

        {/* Sub-Tabs, Haggle Button & Charisma Discount Pill */}
        <div className="px-4 py-2 border-b border-fantasy-border/35 flex flex-wrap items-center justify-between gap-2 shrink-0">
          <div className="flex flex-wrap gap-1">
            {[
              { id: 'buy', label: `${t('merchant.buy_wares', 'Buy Wares')} (${shop?.stock?.length || 0})` },
              { id: 'sell', label: `${t('merchant.sell_pack', 'Sell Pack')} (${shop?.sellable_items?.length || 0})` },
              { id: 'rumors', label: `${t('merchant.rumors', 'Rumors')} (${shop?.rumors?.length || 0})` },
              ...(workshopTabVisible
                ? [{ id: 'workshop', label: t('workshop.tab', 'Workshop'), icon: Hammer }]
                : []),
            ].map(tab => {
              const TabIcon = tab.icon || null;
              return (
                <MotionButton
                  key={tab.id}
                  onClick={() => {
                    setActiveTab(tab.id);
                    if (tab.id === 'sell' && sellTabStaleRef.current) {
                      sellTabStaleRef.current = false;
                      loadShop(shop?.merchant_type || selectedStoreType);
                    }
                  }}
                  className={`px-3 py-1 rounded-lg text-xs font-semibold uppercase tracking-wider leading-snug inline-flex items-center gap-1 transition-colors ${
                    activeTab === tab.id
                      ? 'bg-fantasy-accent/20 text-fantasy-accent border border-fantasy-accent/40'
                      : 'text-gray-400 hover:text-gray-200 hover:bg-gray-500/10'
                  }`}
                >
                  {TabIcon && <TabIcon size={12} aria-hidden="true" />}
                  <span>{tab.label}</span>
                </MotionButton>
              );
            })}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {festivalDiscountPct > 0 && (
              <span
                data-testid="merchant-festival-discount-badge"
                className="text-[10px] font-semibold px-2 py-0.5 rounded-lg bg-amber-500/15 text-amber-200 border border-amber-400/40 flex items-center gap-1 leading-snug"
              >
                <Sparkles size={10} aria-hidden="true" />
                <span>
                  {t('merchant.festival_discount_badge', {
                    pct: festivalDiscountPct,
                    defaultValue: `Festival Fair -${festivalDiscountPct}%`,
                  })}
                </span>
              </span>
            )}
            {shop?.discount_pct > 0 && (
              <span className="text-[10px] font-mono px-2 py-0.5 rounded-lg bg-emerald-500/15 text-emerald-300 border border-emerald-500/40 flex items-center gap-1">
                <Tag size={10} /> {t('merchant.off_discount', { pct: shop.discount_pct, defaultValue: `-${shop.discount_pct}% Off` })}
              </span>
            )}

            <MotionButton
              onClick={handleHaggle}
              disabled={haggleLeft <= 0 || busyKey === 'haggle' || loading}
              title={t('merchant.haggle_title', 'Attempt a Charisma + Luck check for an extra -10% discount')}
              className="px-2.5 py-1 rounded-lg bg-purple-500/15 hover:bg-purple-500/25 text-purple-200 border border-purple-500/45 text-[11px] font-semibold flex items-center gap-1 disabled:opacity-40 transition-colors"
            >
              <Handshake size={12} className="text-purple-300" />
              <span>{busyKey === 'haggle' ? t('merchant.haggling', 'Haggling...') : t('merchant.haggle', { left: haggleLeft, defaultValue: `Haggle (${haggleLeft}/3)` })}</span>
            </MotionButton>
          </div>
        </div>

        {/* Feedback Banner */}
        {feedback && (
          <div className={`mx-4 mt-3 p-2.5 rounded-xl border text-xs flex items-center justify-between shrink-0 ${
            feedback.type === 'error'
              ? 'bg-red-500/15 border-red-500/40 text-red-200'
              : 'bg-emerald-500/15 border-emerald-500/40 text-emerald-200'
          }`}>
            <span>{feedback.text}</span>
            <button type="button" onClick={() => setFeedback(null)} className="text-gray-400 hover:text-white">
              <X size={13} />
            </button>
          </div>
        )}

        {/* Content Body */}
        <div className="flex-1 min-h-0 overflow-y-auto overscroll-contain custom-scrollbar px-4 py-2">
          {loading ? (
            <div className="text-center py-12 text-gray-400 text-xs animate-pulse">
              {t('merchant.appraising', 'Appraising merchant stock...')}
            </div>
          ) : activeTab === 'buy' ? (
            pinnedSeasonalItems.length === 0 && regularStockItems.length === 0 ? (
              <div className="text-center py-10 text-gray-400">
                <Package size={24} className="mx-auto mb-1.5 opacity-40" />
                <p className="text-xs">{t('merchant.sold_out', 'The merchant is currently sold out.')}</p>
              </div>
            ) : (
              <div className="space-y-3 py-1">
                {pinnedSeasonalItems.length > 0 && (
                  <div
                    data-testid="merchant-pinned-seasonal-section"
                    className="rounded-xl border border-amber-400/35 bg-amber-500/10 px-3 py-2 space-y-1"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2 pt-0.5 pb-1 border-b border-amber-400/20">
                      <span className="text-[11px] font-bold uppercase tracking-wider text-amber-200 flex items-center gap-1.5 leading-snug">
                        <Sparkles size={12} className="text-amber-300 shrink-0" aria-hidden="true" />
                        <span>
                          {t(
                            'merchant.festival_section_title',
                            'Festival Limited & Seasonal Wares'
                          )}
                        </span>
                      </span>
                    </div>
                    <div className="divide-y divide-amber-400/20">
                      {pinnedSeasonalItems.map((item, idx) =>
                        renderBuyItemRow(item, idx, 'pinned')
                      )}
                    </div>
                  </div>
                )}

                {regularStockItems.length > 0 && (
                  <div className="divide-y divide-fantasy-border/30">
                    {regularStockItems.map((item, idx) => renderBuyItemRow(item, idx, 'reg'))}
                  </div>
                )}
              </div>
            )
          ) : activeTab === 'sell' ? (
            (shop?.sellable_items || []).length === 0 ? (
              <div className="text-center py-10 text-gray-400">
                <Package size={24} className="mx-auto mb-1.5 opacity-40" />
                <p className="text-xs">{t('merchant.no_sellable', 'No unequipped sellable items in your pack.')}</p>
              </div>
            ) : (
              <div className="divide-y divide-fantasy-border/30">
                {(shop?.sellable_items || []).map(item => {
                  const isSelling = busyKey === `sell:${item.id}`;
                  const sellDesc =
                    item.clean_effect || stripEnvelopeTags(item.description || item.effect || '');
                  return (
                    <div
                      key={item.id}
                      className="py-3 flex items-center justify-between gap-3"
                    >
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center flex-wrap gap-2">
                          <span className="font-semibold text-sm text-gray-200 leading-snug">{item.name}</span>
                          <span className="text-[10px] px-1.5 py-0.5 rounded-md bg-gray-500/15 text-gray-300 border border-fantasy-border/40 font-mono">
                            {item.item_type || 'Item'}
                          </span>
                        </div>
                        {sellDesc && (
                          <p className="text-xs text-gray-400 mt-1 leading-snug">{sellDesc}</p>
                        )}
                      </div>

                      <MotionButton
                        onClick={() => handleSell(item)}
                        disabled={isSelling}
                        className="px-3 py-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 text-emerald-300 border border-emerald-500/45 text-xs font-bold font-mono tabular-nums flex items-center gap-1 shrink-0 disabled:opacity-40 transition-colors"
                      >
                        <span>
                          {isSelling
                            ? '...'
                            : t('merchant.sell_action', {
                                price: formatScenarioCurrency(item.sell_price, scenarioKey),
                                defaultValue: `Sell +${formatScenarioCurrency(item.sell_price, scenarioKey)}`,
                              })}
                        </span>
                      </MotionButton>
                    </div>
                  );
                })}
              </div>
            )
          ) : activeTab === 'workshop' && workshopTabVisible ? (
            <WorkshopPanel
              session={session}
              user={user}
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
                if (onTransactionComplete) onTransactionComplete();
              }}
            />
          ) : (
            (shop?.rumors || []).length === 0 ? (
              <p className="text-center py-10 text-xs text-gray-400 italic">{t('merchant.no_rumors', 'The merchant has no rumors to share right now.')}</p>
            ) : (
              <div className="divide-y divide-fantasy-border/30">
                {(shop?.rumors || []).map((r, idx) => {
                  const text = typeof r === 'string' ? r : r.text;
                  const revealed = typeof r === 'object' ? Boolean(r.revealed) : false;
                  const succeeded = typeof r === 'object' && r.succeeded !== undefined ? Boolean(r.succeeded) : true;
                  const isAsking = busyKey === `rumor:${idx}`;

                  return (
                    <div
                      key={idx}
                      className="py-3 flex items-center justify-between gap-3"
                    >
                      <div className="flex items-start gap-2.5 min-w-0 flex-1">
                        <MessageCircle size={15} className="text-fantasy-accent shrink-0 mt-0.5" />
                        {revealed ? (
                          <div className="min-w-0">
                            <p className="text-xs text-gray-200 italic leading-relaxed">
                              {succeeded ? `"${text}"` : t('merchant.rumor_inconclusive', 'The merchant mumbled something inconclusive.')}
                            </p>
                            {succeeded && (
                              <span className="inline-flex items-center gap-1 text-[10px] text-emerald-400 mt-1">
                                <CheckCircle2 size={11} /> {t('merchant.logged_to_caseboard', 'Logged to Clue Caseboard')}
                              </span>
                            )}
                          </div>
                        ) : (
                          <div className="min-w-0">
                            <p className="text-xs font-semibold text-gray-300">{t('merchant.rumor_topic', { num: idx + 1, defaultValue: `Rumor Topic #${idx + 1}` })}</p>
                            <p className="text-[11px] text-gray-400">
                              {t('merchant.ask_whispers_hint', 'Ask the merchant about local whispers (CHA skill check).')}
                            </p>
                          </div>
                        )}
                      </div>

                      {!revealed && (
                        <MotionButton
                          onClick={() => handleRevealRumor(idx)}
                          disabled={isAsking}
                          className="px-3 py-1.5 rounded-lg bg-fantasy-accent/20 hover:bg-fantasy-accent/30 text-fantasy-accent border border-fantasy-accent/50 text-xs font-bold flex items-center gap-1.5 shrink-0 disabled:opacity-40 transition-colors"
                        >
                          <Ear size={12} />
                          <span>{isAsking ? t('merchant.asking', 'Asking...') : t('merchant.ask_around', 'Ask Around')}</span>
                        </MotionButton>
                      )}
                    </div>
                  );
                })}
              </div>
            )
          )}
        </div>
    </AcrylicModal>
  );
};

export default MerchantModal;

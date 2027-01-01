import { useEffect, useMemo, useRef, useState } from 'react';
import {
  Check,
  ChevronDown,
  Crosshair,
  Heart,
  Minus,
  Plus,
  RefreshCw,
  Search,
  ShieldAlert,
  Shirt,
  ShoppingBag,
  X,
} from 'lucide-react';
import { CollapsibleSection } from '../Common/MotionPrimitives';
import { formatScenarioCurrency } from '../../utils/currency';
import { stripEnvelopeTags } from '../../utils/consumables';
import { parseRawStatDeltas } from '../Sidebar/character/equipmentHelpers';
import {
  extractItemListField,
  filterAndSortBuyItems,
  getEnchantBadgeLabel,
  getItemCategoryKey,
  getItemRowKey,
  getQualityBadgeLabel,
  isNonCombatShopContext,
  isSeasonalPinnedItem,
  normalizeShopDisplayBadges,
} from '../Modals/merchant/merchantUtils';

const FALLBACK_CATEGORY_LABELS = {
  all: { label: 'All' },
  seasonal: { label: 'Seasonal' },
  food: { label: 'Food' },
  drinks: { label: 'Drinks' },
  meds: { label: 'Meds' },
  gifts: { label: 'Gifts' },
  clothing: { label: 'Clothing' },
  accessories: { label: 'Accessories' },
  stationery: { label: 'Stationery' },
  apparel: { label: 'Apparel' },
  bags: { label: 'Bags' },
  consumables: { label: 'Consumables' },
  spellbooks: { label: 'Spellbooks' },
  weapons: { label: 'Weapons' },
  armor: { label: 'Armor' },
  arcane: { label: 'Arcane' },
  adult: { label: 'Adult' },
  misc: { label: 'Misc' },
};

const PhoneShopApp = ({
  branding,
  storeMode = 'online_general',
  shopData,
  loadingShop,
  buyingItem,
  shopFeedback,
  onClearFeedback,
  onBuyDeliveryItem,
  onEquipItem = null,
  onToggleQuickBeltPin = null,
  inCombat = false,
  commsOffline = false,
  scenario = 'fantasy',
  t,
}) => {
  const effScenario = scenario || shopData?.scenario || 'fantasy';
  const isNonCombatShop = isNonCombatShopContext(effScenario, Boolean(shopData?.is_non_combat));
  const isSchoolMart = storeMode === 'school_mart' || shopData?.store_mode === 'school_mart';
  const combatLocked = Boolean(inCombat || shopData?.in_combat || shopData?.combat_locked);

  const [selectedCategory, setSelectedCategory] = useState('all');
  const [searchQuery, setSearchQuery] = useState('');
  const [sortBy, setSortBy] = useState('featured');
  const [buyQtyMap, setBuyQtyMap] = useState({});
  const [expandedKeys, setExpandedKeys] = useState({});
  const [quickActionBusy, setQuickActionBusy] = useState(false);
  const tabRefs = useRef({});

  useEffect(() => {
    setSelectedCategory('all');
    setSearchQuery('');
    setSortBy('featured');
    setBuyQtyMap({});
    setExpandedKeys({});
  }, [storeMode]);

  const inventory = useMemo(() => shopData?.inventory || [], [shopData?.inventory]);

  const categories = useMemo(() => {
    const apiCats = Array.isArray(shopData?.categories) ? shopData.categories : [];
    const seen = new Set(['all']);
    const list = [{ id: 'all', label: t('phone.shop.cat_all', 'All') }];
    for (const c of apiCats) {
      const id = String(c?.id || c?.key || '').toLowerCase();
      if (!id || seen.has(id)) continue;
      seen.add(id);
      const fallback = FALLBACK_CATEGORY_LABELS[id] || { label: c?.label || id };
      list.push({ id, label: t(`phone.shop.cat_${id}`, c?.label || fallback.label) });
    }
    if (list.length === 1 && inventory.length > 0) {
      for (const item of inventory) {
        const id = String(item?.store_category || item?.category || '').toLowerCase();
        if (!id || seen.has(id)) continue;
        seen.add(id);
        const fallback = FALLBACK_CATEGORY_LABELS[id] || { label: id };
        list.push({ id, label: t(`phone.shop.cat_${id}`, fallback.label) });
      }
    }
    return list;
  }, [shopData?.categories, inventory, t]);

  useEffect(() => {
    if (!shopData || loadingShop) return;
    if (selectedCategory !== 'all' && !categories.some((c) => c.id === selectedCategory)) {
      setSelectedCategory('all');
    }
  }, [shopData, loadingShop, categories, selectedCategory]);

  const catFilteredInventory = useMemo(() => {
    if (selectedCategory === 'all') return inventory;
    if (selectedCategory === 'seasonal') {
      return inventory.filter((item) => {
        const cat = String(item?.store_category || item?.category || '').toLowerCase();
        return cat === 'seasonal' || isSeasonalPinnedItem(item);
      });
    }
    return inventory.filter((item) => {
      const explicitCat = String(item?.store_category || item?.category || '').toLowerCase();
      if (explicitCat) return explicitCat === selectedCategory;
      return getItemCategoryKey(item) === selectedCategory;
    });
  }, [inventory, selectedCategory]);

  const filteredInventory = useMemo(
    () =>
      filterAndSortBuyItems(catFilteredInventory, {
        category: 'all',
        query: searchQuery,
        sortBy,
      }),
    [catFilteredInventory, searchQuery, sortBy]
  );

  const rawFestMult = Number(shopData?.festival_discount_multiplier);
  const festivalDiscountPct =
    Number.isFinite(rawFestMult) && rawFestMult > 0 && rawFestMult < 1
      ? Math.round((1 - rawFestMult) * 100)
      : 0;

  const deliveryMarkupPct = !isSchoolMart
    ? Number(shopData?.delivery_markup_pct !== undefined ? shopData.delivery_markup_pct : 20)
    : 0;
  const studentDiscountPct = isSchoolMart
    ? Number(
        shopData?.discount_pct !== undefined
          ? shopData.discount_pct
          : shopData?.student_discount_pct !== undefined
            ? shopData.student_discount_pct
            : 20
      )
    : 0;

  const selectCategory = (catId, moveFocus = false) => {
    setSelectedCategory(catId);
    const el = tabRefs.current[catId];
    if (el && moveFocus) el.focus();
  };

  const handleTabKeyDown = (e, idx) => {
    if (!categories.length) return;
    let nextIdx = null;
    if (e.key === 'ArrowRight') nextIdx = (idx + 1) % categories.length;
    else if (e.key === 'ArrowLeft') nextIdx = (idx - 1 + categories.length) % categories.length;
    else if (e.key === 'Home') nextIdx = 0;
    else if (e.key === 'End') nextIdx = categories.length - 1;
    if (nextIdx !== null) {
      e.preventDefault();
      selectCategory(categories[nextIdx].id, true);
    }
  };

  const [quickActionError, setQuickActionError] = useState(null);

  const handleQuickEquip = async () => {
    if (!onEquipItem || !shopFeedback?.purchasedItemId || !shopFeedback?.quickEquipSlot || quickActionBusy) return;
    setQuickActionBusy(true);
    setQuickActionError(null);
    try {
      await onEquipItem(shopFeedback.purchasedItemId, shopFeedback.quickEquipSlot);
      onClearFeedback?.();
    } catch (err) {
      setQuickActionError(
        err?.message || t('phone.shop.quick_equip_failed', 'Could not equip item.')
      );
    } finally {
      setQuickActionBusy(false);
    }
  };

  const handleQuickPin = async () => {
    if (!onToggleQuickBeltPin || !shopFeedback?.quickBeltPinKey || quickActionBusy) return;
    setQuickActionBusy(true);
    setQuickActionError(null);
    try {
      const res = await onToggleQuickBeltPin(shopFeedback.quickBeltPinKey, { pinOnly: true });
      if (res?.limitReached) {
        setQuickActionError(
          t('quickbelt.pin_limit_reached', 'You can pin up to 4 Quick-Belt favorites.')
        );
        return;
      }
      onClearFeedback?.();
    } catch (err) {
      setQuickActionError(
        err?.message || t('phone.shop.quick_pin_failed', 'Could not pin item.')
      );
    } finally {
      setQuickActionBusy(false);
    }
  };

  const defaultStoreTitle = isSchoolMart
    ? branding.school_shop_app_name || t('phone.apps.school_mart', 'SchoolMart')
    : branding.shop_app_name || t('phone.apps.online_store', 'Online Store');

  return (
    <div className="flex flex-col h-full min-h-0">
      {/* Unified Flat Header */}
      <div className="flex flex-wrap items-center justify-between pb-2.5 gap-2 shrink-0">
        <h4 className="font-bold text-base text-gray-100 flex items-center gap-1.5 min-w-0 leading-snug">
          <ShoppingBag
            size={16}
            aria-hidden="true"
            className={isSchoolMart ? 'text-sky-300 shrink-0' : 'text-amber-300 shrink-0'}
          />
          <span>{shopData?.flavor_name || defaultStoreTitle}</span>
        </h4>
        {shopData && (
          <div className="flex flex-wrap items-center gap-1.5 shrink-0">
            {festivalDiscountPct > 0 && (
              <span className="text-[11px] font-semibold text-amber-200 bg-amber-950/60 px-2 py-0.5 rounded-full border border-amber-500/45 leading-snug">
                {t('merchant.festival_discount_badge', {
                  pct: festivalDiscountPct,
                  defaultValue: `Festival Fair -${festivalDiscountPct}%`,
                })}
              </span>
            )}
            {!isSchoolMart && deliveryMarkupPct > 0 && (
              <span
                data-testid="phone-shop-delivery-markup-badge"
                className="text-[11px] font-mono tabular-nums text-amber-200 bg-amber-950/55 px-2 py-0.5 rounded-full border border-amber-500/45 font-semibold leading-snug"
              >
                {t('phone.shop.delivery_markup_badge', {
                  pct: deliveryMarkupPct,
                  defaultValue: `Delivery +${deliveryMarkupPct}%`,
                })}
              </span>
            )}
            {isSchoolMart && studentDiscountPct > 0 && (
              <span
                data-testid="phone-shop-student-discount-badge"
                className="text-[11px] font-mono tabular-nums text-emerald-200 bg-emerald-950/55 px-2 py-0.5 rounded-full border border-emerald-500/45 font-semibold leading-snug"
              >
                {t('phone.shop.student_discount_badge', {
                  pct: studentDiscountPct,
                  defaultValue: `-${studentDiscountPct}% Student`,
                })}
              </span>
            )}
            {!isSchoolMart && shopData.discount_pct > 0 && (
              <span className="text-[11px] font-mono tabular-nums text-emerald-200 bg-emerald-950/55 px-2 py-0.5 rounded-full border border-emerald-500/45 font-semibold leading-snug">
                {t('phone.shop.discount_badge', {
                  pct: shopData.discount_pct,
                  defaultValue: `-${shopData.discount_pct}%`,
                })}
              </span>
            )}
            <span className="text-[11px] font-mono tabular-nums text-amber-200 bg-white/10 px-2 py-0.5 rounded-full font-bold leading-snug">
              {formatScenarioCurrency(shopData.gold ?? 0, effScenario)}
            </span>
          </div>
        )}
      </div>

      {combatLocked && (
        <div className="mb-2 px-3 py-2 rounded-xl text-xs border bg-rose-950/60 border-rose-500/45 text-rose-100 flex items-center gap-2 shrink-0">
          <ShieldAlert size={14} aria-hidden="true" className="text-rose-300 shrink-0" />
          <span>
            {shopData?.delivery_blocked_reason ||
              shopData?.combat_lock_reason ||
              t(
                'phone.shop.combat_locked_notice',
                'Courier deliveries suspended during active combat — catalog browsing only.'
              )}
          </span>
        </div>
      )}

      {quickActionError && (
        <div
          role="alert"
          className="mb-2 px-3 py-2 rounded-xl text-xs border bg-rose-950/60 border-rose-500/45 text-rose-100 flex items-center justify-between gap-2 shrink-0"
        >
          <span className="leading-snug flex-1 min-w-0">{quickActionError}</span>
          <button
            type="button"
            onClick={() => setQuickActionError(null)}
            aria-label={t('common.close', 'Close')}
            className="p-0.5 text-gray-200 hover:text-gray-100 cursor-pointer"
          >
            <X size={14} aria-hidden="true" />
          </button>
        </div>
      )}

      {shopFeedback && (
        <div
          className={`mb-2 px-3 py-2 rounded-xl text-xs border flex flex-wrap items-center justify-between gap-2 shrink-0 ${
            shopFeedback.type === 'error'
              ? 'bg-rose-950/60 border-rose-500/45 text-rose-100'
              : 'bg-emerald-950/60 border-emerald-500/45 text-emerald-100'
          }`}
        >
          <span className="leading-snug flex-1 min-w-0">{shopFeedback.text}</span>
          <div className="flex items-center gap-1.5 shrink-0">
            {shopFeedback.quickEquipEligible && shopFeedback.purchasedItemId && shopFeedback.quickEquipSlot && onEquipItem && (
              <button
                type="button"
                disabled={quickActionBusy || combatLocked}
                onClick={handleQuickEquip}
                className="px-2.5 py-1 rounded-lg bg-emerald-400 text-gray-950 font-bold text-xs cursor-pointer disabled:opacity-50"
              >
                {t('merchant.quick_equip_slot', {
                  slot: shopFeedback.quickEquipSlot,
                  defaultValue: `Equip (${shopFeedback.quickEquipSlot})`,
                })}
              </button>
            )}
            {shopFeedback.quickBeltEligible && shopFeedback.quickBeltPinKey && onToggleQuickBeltPin && (
              <button
                type="button"
                disabled={quickActionBusy}
                onClick={handleQuickPin}
                className="px-2.5 py-1 rounded-lg bg-cyan-400 text-gray-950 font-bold text-xs cursor-pointer disabled:opacity-50"
              >
                {t('merchant.quick_belt_pin', 'Pin to Quick-Belt')}
              </button>
            )}
            <button
              type="button"
              onClick={onClearFeedback}
              aria-label={t('common.close', 'Close')}
              className="p-0.5 text-gray-200 hover:text-gray-100 cursor-pointer"
            >
              <X size={14} aria-hidden="true" />
            </button>
          </div>
        </div>
      )}

      {!loadingShop && categories.length > 1 && (
        <div
          role="tablist"
          aria-label={t('phone.shop.categories_aria', 'Store categories')}
          className="flex flex-wrap items-center gap-1.5 pb-2.5 shrink-0"
        >
          {categories.map((cat, idx) => {
            const isSelected = selectedCategory === cat.id;
            return (
              <button
                key={cat.id}
                ref={(el) => {
                  tabRefs.current[cat.id] = el;
                }}
                type="button"
                role="tab"
                id={`phone-shop-tab-${cat.id}`}
                data-testid={`phone-shop-tab-${cat.id}`}
                aria-selected={isSelected}
                tabIndex={isSelected ? 0 : -1}
                onClick={() => selectCategory(cat.id, false)}
                onKeyDown={(e) => handleTabKeyDown(e, idx)}
                className={`px-2.5 py-1 rounded-full text-xs font-semibold border leading-snug transition-colors cursor-pointer ${
                  isSelected
                    ? cat.id === 'seasonal'
                      ? 'bg-amber-500/25 text-amber-100 border-amber-400/55'
                      : 'bg-fantasy-accent/25 text-gray-100 border-fantasy-accent/60'
                    : 'bg-white/[0.06] text-gray-300 border-white/10 hover:text-gray-100'
                }`}
              >
                {cat.label}
              </button>
            );
          })}
        </div>
      )}

      {!loadingShop && shopData && inventory.length > 0 && (
        <div className="flex flex-wrap items-center gap-2 pb-2.5 border-b border-fantasy-border/40 shrink-0">
          <div className="relative flex-1 min-w-[140px]">
            <Search
              size={13}
              aria-hidden="true"
              className="absolute left-2.5 top-1/2 -translate-y-1/2 text-gray-400 pointer-events-none"
            />
            <input
              type="search"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder={t('phone.shop.search_placeholder', 'Search catalog...')}
              aria-label={t('phone.shop.search_placeholder', 'Search catalog...')}
              className="hk-search-input"
            />
          </div>
          <select
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value)}
            aria-label={t('merchant.sort_label', 'Sort')}
            className="hk-input py-1 px-2.5 text-xs shrink-0"
          >
            <option value="featured">{t('phone.shop.sort_featured', 'Featured')}</option>
            <option value="price_asc">{t('phone.shop.sort_price_asc', 'Price: Low → High')}</option>
            <option value="price_desc">{t('phone.shop.sort_price_desc', 'Price: High → Low')}</option>
            <option value="quality">{t('phone.shop.sort_quality', 'Quality')}</option>
          </select>
        </div>
      )}

      {loadingShop ? (
        <div className="text-center py-14 text-gray-300 space-y-2">
          <RefreshCw
            size={20}
            aria-hidden="true"
            className={`animate-spin mx-auto ${isSchoolMart ? 'text-sky-300' : 'text-amber-300'}`}
          />
          <p className="text-xs">{t('phone.shop.connecting', 'Connecting to courier network...')}</p>
        </div>
      ) : !shopData || inventory.length === 0 ? (
        <div className="text-center py-12 px-4 text-gray-300 space-y-2">
          <ShoppingBag size={28} aria-hidden="true" className="mx-auto text-amber-300" />
          <p className="text-xs">
            {commsOffline
              ? t('phone.shop.offline_catalog', 'Courier network unavailable while offline.')
              : t('phone.shop.empty', 'No courier catalog available right now.')}
          </p>
        </div>
      ) : filteredInventory.length === 0 ? (
        <div className="text-center py-10 px-4 text-gray-300">
          <p className="text-xs">{t('phone.shop.no_filter_results', 'No items match your filter.')}</p>
        </div>
      ) : (
        <div
          id="phone-shop-tabpanel"
          role="tabpanel"
          aria-labelledby={`phone-shop-tab-${selectedCategory}`}
          className="overflow-y-auto pr-0.5 flex-1 custom-scrollbar min-h-0"
        >
          {filteredInventory.map((item, idx) => {
            const meta = item.metadata && typeof item.metadata === 'object' ? item.metadata : {};
            const rowKey = getItemRowKey(item, idx);
            const isExpanded = Boolean(expandedKeys[rowKey]);
            const isKnown = Boolean(item.already_learned);
            const isLocked = Boolean(item.locked);
            const stockQty =
              item.quantity !== undefined
                ? Math.max(0, Number(item.quantity || 0))
                : item.stock !== undefined
                  ? Math.max(0, Number(item.stock || 0))
                  : 1;
            const maxBuyQty = Math.max(1, Math.min(20, stockQty || 1));
            const qty = Math.max(1, Math.min(maxBuyQty, Number(buyQtyMap[rowKey] || 1)));

            const unitPrice = item.final_price ?? item.price ?? 0;
            const basePrice = item.base_price ?? item.price ?? unitPrice;
            const totalPrice = unitPrice * qty;
            const totalBasePrice = basePrice * qty;
            const canAfford = (shopData.gold ?? 0) >= totalPrice;
            const isBuying = buyingItem === (item.item_uid || item.name) || buyingItem === item.name;
            const orderDisabled =
              commsOffline || combatLocked || isLocked || !canAfford || Boolean(buyingItem) || stockQty <= 0;

            const appliedDiscPct = Number(item.applied_discount_pct || 0);
            const isFestivalLimited = Boolean(item.festival_limited || meta.festival_limited);
            const showInlineDiscount =
              appliedDiscPct > 0 && !item.is_protected_price && !isFestivalLimited;

            const qualityLabel = getQualityBadgeLabel(item);
            const enchantLabel = getEnchantBadgeLabel(item);
            const mods = extractItemListField(item, 'mods');
            const affixes = extractItemListField(item, 'affixes');
            const socialHints = Array.isArray(item.social_hints) ? item.social_hints : [];
            const tacticalHints = Array.isArray(item.tactical_hints) ? item.tactical_hints : [];

            const seasonalBadges = [];
            const skipLabels = new Set();
            if (isFestivalLimited) {
              const fl = t('phone.shop.festival_limited_badge', 'Festival Limited');
              seasonalBadges.push(fl);
              skipLabels.add(String(fl).trim().toLowerCase());
            } else if (item.seasonal_tag || meta.seasonal_tag) {
              const sl = t('phone.shop.seasonal_badge', 'Seasonal');
              seasonalBadges.push(sl);
              skipLabels.add(String(sl).trim().toLowerCase());
            }
            if (item.festival_gift || meta.festival_gift) {
              const fg = t('phone.shop.festival_gift_badge', 'Festival Gift');
              seasonalBadges.push(fg);
              skipLabels.add(String(fg).trim().toLowerCase());
            }
            const rawSeasonalList = Array.isArray(item.seasonal_badges)
              ? item.seasonal_badges
              : Array.isArray(meta.seasonal_badges)
                ? meta.seasonal_badges
                : [];
            for (const sb of rawSeasonalList) {
              if (typeof sb === 'string') {
                if (sb.trim()) skipLabels.add(sb.trim().toLowerCase());
              } else if (sb && typeof sb === 'object') {
                if (sb.label) skipLabels.add(String(sb.label).trim().toLowerCase());
                if (sb.key) skipLabels.add(String(sb.key).trim().toLowerCase());
              }
              const sbLabel =
                typeof sb === 'string'
                  ? sb
                  : sb?.key
                    ? t(`inventory.seasonal_badge.${sb.key}`, sb.label || sb.key)
                    : sb?.label || '';
              if (sbLabel) {
                const sbLow = String(sbLabel).trim().toLowerCase();
                skipLabels.add(sbLow);
                if (!seasonalBadges.some((x) => String(x).toLowerCase() === sbLow)) {
                  seasonalBadges.push(sbLabel);
                }
              }
            }

            const displayBadges = normalizeShopDisplayBadges(item, {
              isNonCombat: isNonCombatShop,
              skipLabels,
              t,
            });

            const bagBonusSlots = Number(
              item.bag_bonus_slots ?? meta.bag_bonus_slots ?? item.slot_bonus ?? meta.slot_bonus ?? 0
            );
            const rawDesc =
              item.clean_effect ||
              stripEnvelopeTags(item.description || item.effect || '') ||
              t('phone.shop.default_item_desc', 'Courier delivery item');
            const statDeltaRows = parseRawStatDeltas(item.vs_equipped || item.inspect_data?.vs_equipped);
            const hasDetails = mods.length > 0 || affixes.length > 0 || Boolean(item.flavor_text);

            return (
              <div
                key={rowKey}
                data-testid={`phone-shop-row-${rowKey}`}
                className="hk-phone-row py-3 space-y-2"
              >
                {/* Top Full-Width Header: Name & Tier | Price & Order */}
                <div className="flex items-start justify-between gap-2.5">
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="font-bold text-xs text-gray-100 leading-snug break-words">
                      {item.name}
                    </div>
                    <div className="flex items-center gap-1 flex-wrap">
                      {qualityLabel && (
                        <span className="text-[11px] px-1.5 py-0.5 rounded bg-amber-950/60 text-amber-200 border border-amber-500/45 font-mono leading-none">
                          {qualityLabel}
                        </span>
                      )}
                      {enchantLabel && (
                        <span className="text-[11px] px-1.5 py-0.5 rounded bg-violet-950/60 text-violet-200 border border-violet-500/45 font-mono leading-none">
                          {enchantLabel}
                        </span>
                      )}
                      {item.tier && (
                        <span className="text-[11px] px-1.5 py-0.5 rounded bg-indigo-950/65 text-indigo-200 border border-indigo-500/45 font-mono leading-none">
                          T{item.tier}
                        </span>
                      )}
                      {bagBonusSlots > 0 && (
                        <span className="text-[11px] px-1.5 py-0.5 rounded bg-amber-950/55 text-amber-200 border border-amber-500/45 font-mono leading-none">
                          {t('phone.shop.slots_bonus', { count: bagBonusSlots, defaultValue: `+${bagBonusSlots} Slots` })}
                        </span>
                      )}
                      {(item.quantity ?? item.stock) != null && (
                        <span className="text-[11px] px-1.5 py-0.5 rounded bg-white/10 text-gray-200 font-mono leading-none">
                          x{item.quantity ?? item.stock}
                        </span>
                      )}
                      {seasonalBadges.map((sl, sIdx) => (
                        <span
                          key={`${rowKey}-sb-${sIdx}`}
                          className="text-[11px] px-1.5 py-0.5 rounded bg-amber-950/60 text-amber-200 border border-amber-500/45 font-semibold leading-none"
                        >
                          {sl}
                        </span>
                      ))}
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center justify-end gap-1.5 shrink-0">
                    {isKnown ? (
                      <button
                        type="button"
                        data-testid={`phone-buy-btn-${rowKey}`}
                        disabled={true}
                        className="px-2.5 py-1 rounded-lg bg-emerald-950/50 text-emerald-200 border border-emerald-500/45 text-xs font-semibold inline-flex items-center gap-1 cursor-not-allowed"
                      >
                        <Check size={12} aria-hidden="true" />
                        <span>{t('phone.shop.known_badge', 'Known')}</span>
                      </button>
                    ) : isLocked ? (
                      <span className="px-2 py-1 rounded-lg bg-white/10 text-xs text-gray-300 font-semibold">
                        {t('phone.shop.back_room_in_person_hint', 'In-person only')}
                      </span>
                    ) : (
                      <>
                        {maxBuyQty > 1 && (
                          <div className="inline-flex items-center rounded-lg border border-fantasy-border/55 bg-white/[0.06]">
                            <button
                              type="button"
                              aria-label={t('phone.shop.qty_decrease', 'Decrease quantity')}
                              disabled={qty <= 1 || Boolean(buyingItem)}
                              onClick={() =>
                                setBuyQtyMap((prev) => ({ ...prev, [rowKey]: Math.max(1, qty - 1) }))
                              }
                              className="px-1.5 py-1 text-gray-200 hover:text-amber-200 disabled:text-gray-400 cursor-pointer"
                            >
                              <Minus size={11} aria-hidden="true" />
                            </button>
                            <span className="min-w-[1.25rem] text-center text-[11px] font-mono tabular-nums text-gray-100">
                              {qty}
                            </span>
                            <button
                              type="button"
                              aria-label={t('phone.shop.qty_increase', 'Increase quantity')}
                              disabled={qty >= maxBuyQty || Boolean(buyingItem)}
                              onClick={() =>
                                setBuyQtyMap((prev) => ({ ...prev, [rowKey]: Math.min(maxBuyQty, qty + 1) }))
                              }
                              className="px-1.5 py-1 text-gray-200 hover:text-amber-200 disabled:text-gray-400 cursor-pointer"
                            >
                              <Plus size={11} aria-hidden="true" />
                            </button>
                          </div>
                        )}

                        {showInlineDiscount && (
                          <span
                            data-testid="phone-item-discount-badge"
                            className="text-[11px] font-mono font-bold px-1.5 py-0.5 rounded bg-emerald-500/20 text-emerald-200 border border-emerald-400/45 leading-none"
                          >
                            {t('phone.shop.discount_badge', {
                              pct: appliedDiscPct,
                              defaultValue: `-${appliedDiscPct}%`,
                            })}
                          </span>
                        )}

                        <div className="text-right tabular-nums">
                          {totalBasePrice > totalPrice && (
                            <span className="text-[11px] font-mono text-gray-300 line-through block leading-none">
                              {formatScenarioCurrency(totalBasePrice, effScenario)}
                            </span>
                          )}
                          <span className="text-xs font-mono font-bold text-amber-200 leading-tight block">
                            {formatScenarioCurrency(totalPrice, effScenario)}
                          </span>
                        </div>

                        <button
                          type="button"
                          data-testid={`phone-buy-btn-${rowKey}`}
                          disabled={orderDisabled}
                          onClick={() => onBuyDeliveryItem(item, qty)}
                          title={
                            combatLocked
                              ? t('phone.shop.combat_locked_tip', 'Unavailable during active combat')
                              : undefined
                          }
                          className={`px-2.5 py-1 rounded-lg text-xs font-bold transition-colors shrink-0 ${
                            !orderDisabled
                              ? isSchoolMart
                                ? 'bg-sky-500/25 hover:bg-sky-500/40 text-sky-100 border border-sky-400/45 cursor-pointer'
                                : 'bg-amber-500/25 hover:bg-amber-500/40 text-amber-100 border border-amber-400/45 cursor-pointer'
                              : 'bg-white/[0.06] text-gray-300 border border-white/10 cursor-not-allowed'
                          }`}
                        >
                          {isBuying
                            ? '...'
                            : combatLocked
                              ? t('phone.shop.locked_btn', 'Combat')
                              : canAfford
                                ? t('phone.shop.order_btn', 'Order')
                                : t('phone.shop.funds_btn', 'Funds')}
                        </button>
                      </>
                    )}
                  </div>
                </div>

                {/* Full-Width Single Description */}
                <p className="text-xs text-gray-300 leading-snug">{rawDesc}</p>

                {/* Compact vs Equipped Delta Strip */}
                {statDeltaRows.length > 0 && (
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="text-[11px] font-bold uppercase tracking-wider text-gray-300">
                      {t('inventory.vs_equipped', 'vs Equipped')}:
                    </span>
                    {statDeltaRows.map(({ key: statName, num, display }) => {
                      const isCategorical = num === null || num === undefined || Number.isNaN(num);
                      const isUp = !isCategorical && num > 0;
                      return (
                        <span
                          key={statName}
                          className={`px-1.5 py-0.5 rounded border font-mono text-[11px] leading-snug ${
                            isCategorical
                              ? 'bg-white/[0.08] border-white/15 text-gray-200'
                              : isUp
                                ? 'bg-emerald-950/55 border-emerald-500/45 text-emerald-200'
                                : 'bg-rose-950/55 border-rose-500/45 text-rose-200'
                          }`}
                        >
                          {statName.toUpperCase()} {isCategorical ? display || '—' : isUp ? `🔺 +${num}` : `🔻 ${num}`}
                        </span>
                      );
                    })}
                  </div>
                )}

                {/* Concise Hints & Collapsible Details Trigger */}
                {(displayBadges.length > 0 || socialHints.length > 0 || tacticalHints.length > 0 || hasDetails) && (
                  <div className="flex flex-wrap items-center justify-between gap-1.5 pt-0.5">
                    <div className="flex flex-wrap items-center gap-1">
                      {displayBadges
                        .filter((b) => {
                          const low = String(b.label || '').trim().toLowerCase();
                          return !skipLabels.has(low) && !rawDesc.toLowerCase().includes(low);
                        })
                        .slice(0, 6)
                        .map((bObj, bIdx) => (
                          <span
                            key={`${rowKey}-b-${bIdx}`}
                            className={`text-[11px] px-1.5 py-0.5 rounded border leading-snug ${bObj.toneClass}`}
                          >
                            {bObj.label}
                          </span>
                        ))}
                      {socialHints.map((hint, hIdx) => (
                        <span
                          key={`${rowKey}-sh-${hIdx}`}
                          className="text-[11px] px-1.5 py-0.5 rounded bg-pink-950/55 text-pink-200 border border-pink-500/45 inline-flex items-center gap-1 leading-snug"
                        >
                          {hint.kind === 'outfit_match' ? (
                            <Shirt size={11} aria-hidden="true" />
                          ) : (
                            <Heart size={11} aria-hidden="true" />
                          )}
                          <span>{hint.label}</span>
                        </span>
                      ))}
                      {tacticalHints.map((th, tIdx) => (
                        <span
                          key={`${rowKey}-th-${tIdx}`}
                          className="text-[11px] px-1.5 py-0.5 rounded bg-emerald-950/55 text-emerald-200 border border-emerald-500/45 inline-flex items-center gap-1 leading-snug"
                        >
                          <Crosshair size={11} aria-hidden="true" />
                          <span>{th.label}</span>
                        </span>
                      ))}
                    </div>

                    {hasDetails && (
                      <button
                        type="button"
                        aria-expanded={isExpanded}
                        onClick={() =>
                          setExpandedKeys((prev) => ({ ...prev, [rowKey]: !prev[rowKey] }))
                        }
                        className="text-xs font-semibold text-gray-300 hover:text-fantasy-accent inline-flex items-center gap-1 cursor-pointer shrink-0"
                      >
                        <ChevronDown
                          size={13}
                          aria-hidden="true"
                          className={`transition-transform ${isExpanded ? 'rotate-180' : ''}`}
                        />
                        <span>
                          {isExpanded
                            ? t('merchant.collapse_details', 'Hide details')
                            : t('merchant.expand_details', 'Details')}
                        </span>
                      </button>
                    )}
                  </div>
                )}

                {hasDetails && (
                  <CollapsibleSection isOpen={isExpanded}>
                    <div className="pl-3 border-l-2 border-fantasy-accent/45 space-y-1 text-xs pt-1">
                      {item.flavor_text && (
                        <p className="text-gray-300 italic leading-snug">{item.flavor_text}</p>
                      )}
                      {affixes.map((line, aIdx) => (
                        <p key={`${rowKey}-af-${aIdx}`} className="text-violet-200 leading-snug">
                          • {line}
                        </p>
                      ))}
                      {mods.map((line, mIdx) => (
                        <p key={`${rowKey}-md-${mIdx}`} className="text-cyan-200 leading-snug">
                          • {line}
                        </p>
                      ))}
                    </div>
                  </CollapsibleSection>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};

export default PhoneShopApp;

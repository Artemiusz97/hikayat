import { useEffect, useMemo, useRef, useState } from 'react';
import {
  Check,
  Crosshair,
  Heart,
  Minus,
  Plus,
  RefreshCw,
  Search,
  ShieldAlert,
  Shirt,
  ShoppingBag,
  WifiOff,
} from 'lucide-react';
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
  isSeasonalPinnedItem,
} from '../Modals/merchant/merchantUtils';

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

const getPhoneBadgeToneClass = (rawLabel, isSeasonalBadge) => {
  if (isSeasonalBadge) {
    return 'bg-amber-950/70 text-amber-200 border border-amber-500/45 font-semibold';
  }
  const low = String(rawLabel || '').trim().toLowerCase();
  if (low === 'warming') {
    return 'bg-orange-950/60 text-orange-200 border border-orange-600/45';
  }
  if (low === 'cooling' || low === 'drying') {
    return 'bg-sky-950/60 text-sky-200 border border-sky-600/45';
  }
  if (low === 'focus' || low === 'morale' || low === 'shareable' || low === 'study shield') {
    return 'bg-emerald-950/55 text-emerald-200 border border-emerald-700/50';
  }
  if (low.startsWith('duration:') || low.startsWith('taste:') || low === 'ooc prep') {
    return 'bg-neutral-800/80 text-gray-200 border border-neutral-700/60';
  }
  return 'bg-cyan-950/60 text-cyan-200 border border-cyan-800/50 font-mono';
};

const FALLBACK_CATEGORY_LABELS = {
  all: { label: 'All', emoji: '🛒' },
  seasonal: { label: 'Seasonal', emoji: '🎉' },
  food: { label: 'Food', emoji: '🍱' },
  drinks: { label: 'Drinks', emoji: '🥤' },
  meds: { label: 'Meds', emoji: '💊' },
  gifts: { label: 'Gifts', emoji: '🎁' },
  clothing: { label: 'Clothing', emoji: '👕' },
  accessories: { label: 'Accessories', emoji: '💍' },
  stationery: { label: 'Stationery', emoji: '📓' },
  apparel: { label: 'Apparel', emoji: '🧥' },
  bags: { label: 'Bags', emoji: '🎒' },
  consumables: { label: 'Consumables', emoji: '🧪' },
  spellbooks: { label: 'Spellbooks', emoji: '📖' },
  weapons: { label: 'Weapons', emoji: '🗡️' },
  armor: { label: 'Armor', emoji: '🛡️' },
  arcane: { label: 'Arcane', emoji: '✨' },
  adult: { label: 'Adult', emoji: '🌶️' },
  misc: { label: 'Misc', emoji: '📦' },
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
  const tabRefs = useRef({});

  useEffect(() => {
    setSelectedCategory('all');
    setSearchQuery('');
    setSortBy('featured');
    setBuyQtyMap({});
  }, [storeMode]);

  const inventory = useMemo(() => shopData?.inventory || [], [shopData?.inventory]);

  const categories = useMemo(() => {
    const apiCats = Array.isArray(shopData?.categories) ? shopData.categories : [];
    const seen = new Set(['all']);
    const list = [
      {
        id: 'all',
        label: t('phone.shop.cat_all', 'All'),
        emoji: '🛒',
      },
    ];
    for (const c of apiCats) {
      const id = String(c?.id || c?.key || '').toLowerCase();
      if (!id || seen.has(id)) continue;
      seen.add(id);
      const fallback = FALLBACK_CATEGORY_LABELS[id] || { label: c?.label || id, emoji: '📦' };
      list.push({
        id,
        label: t(`phone.shop.cat_${id}`, c?.label || fallback.label),
        emoji: c?.emoji || fallback.emoji,
      });
    }
    if (list.length === 1 && inventory.length > 0) {
      for (const item of inventory) {
        const id = String(item?.store_category || item?.category || '').toLowerCase();
        if (!id || seen.has(id)) continue;
        seen.add(id);
        const fallback = FALLBACK_CATEGORY_LABELS[id] || { label: id, emoji: '📦' };
        list.push({
          id,
          label: t(`phone.shop.cat_${id}`, fallback.label),
          emoji: fallback.emoji,
        });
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
    ? Number(
        shopData?.delivery_markup_pct !== undefined
          ? shopData.delivery_markup_pct
          : 20
      )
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
    if (el) {
      if (moveFocus) el.focus();
      try {
        el.scrollIntoView({ block: 'nearest', inline: 'nearest', container: 'nearest' });
      } catch {
        el.scrollIntoView({ block: 'nearest', inline: 'nearest' });
      }
    }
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

  const defaultStoreTitle = isSchoolMart
    ? branding.school_shop_app_name || t('phone.apps.school_mart', 'SchoolMart')
    : branding.shop_app_name || t('phone.apps.online_store', 'Online Store');

  return (
    <div className="flex flex-col h-full space-y-2.5 min-h-0">
      <div className="flex flex-wrap items-center justify-between pb-1 border-b border-neutral-800/80 shrink-0 gap-2">
        <h4 className="font-bold text-sm text-gray-100 flex items-center gap-1.5 min-w-0 leading-snug break-words">
          <ShoppingBag
            size={15}
            aria-hidden="true"
            className={isSchoolMart ? 'text-sky-400 shrink-0' : 'text-amber-400 shrink-0'}
          />
          <span className="leading-snug break-words">
            {shopData?.flavor_name || defaultStoreTitle}
          </span>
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
                className="text-[11px] font-mono tabular-nums text-amber-200 bg-amber-950/55 px-2 py-0.5 rounded-full border border-amber-600/45 font-semibold leading-snug"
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
                className="text-[11px] font-mono tabular-nums text-emerald-300 bg-emerald-950/50 px-2 py-0.5 rounded-full border border-emerald-700/50 font-bold leading-snug"
              >
                {t('phone.shop.student_discount_badge', {
                  pct: studentDiscountPct,
                  defaultValue: `-${studentDiscountPct}% Student`,
                })}
              </span>
            )}
            {!isSchoolMart && shopData.discount_pct > 0 && (
              <span className="text-[11px] font-mono tabular-nums text-emerald-300 bg-emerald-950/50 px-2 py-0.5 rounded-full border border-emerald-700/50 font-bold leading-snug">
                {t('phone.shop.discount_badge', {
                  pct: shopData.discount_pct,
                  defaultValue: `-${shopData.discount_pct}%`,
                })}
              </span>
            )}
            <span className="text-[11px] font-mono tabular-nums text-amber-300 bg-amber-950/40 px-2 py-0.5 rounded-full border border-amber-700/40 font-semibold leading-snug">
              {formatScenarioCurrency(shopData.gold ?? 0, effScenario)}
            </span>
          </div>
        )}
      </div>

      {shopData?.greeting && (
        <p className="text-[11px] text-gray-300 italic bg-neutral-900/60 px-2.5 py-1.5 rounded-xl border border-neutral-800 shrink-0 leading-snug">
          "{shopData.greeting}"
        </p>
      )}

      {commsOffline && (
        <div className="px-2.5 py-1.5 rounded-xl text-[11px] border bg-rose-950/60 border-rose-700/60 text-rose-200 flex items-center gap-1.5 shrink-0">
          <WifiOff size={13} aria-hidden="true" className="text-rose-400 shrink-0" />
          <span>
            {t('phone.no_signal_banner', 'No Signal — Isolated Realm (cached logs remain readable)')}
          </span>
        </div>
      )}

      {combatLocked && (
        <div className="px-2.5 py-1.5 rounded-xl text-[11px] border bg-rose-950/60 border-rose-700/60 text-rose-200 flex items-center gap-1.5 shrink-0">
          <ShieldAlert size={13} aria-hidden="true" className="text-rose-400 shrink-0" />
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

      {shopFeedback && (
        <div
          className={`px-2.5 py-1.5 rounded-xl text-xs border flex items-center justify-between shrink-0 ${
            shopFeedback.type === 'error'
              ? 'bg-red-950/60 border-red-800/60 text-red-200'
              : 'bg-emerald-950/60 border-emerald-800/60 text-emerald-200'
          }`}
        >
          <span className="text-[11px] leading-snug">{shopFeedback.text}</span>
          <button
            type="button"
            onClick={onClearFeedback}
            aria-label={t('common.close', 'Close')}
            className="text-[11px] opacity-80 hover:opacity-100 ml-2 cursor-pointer"
          >
            ✕
          </button>
        </div>
      )}

      {!loadingShop && categories.length > 1 && (
        <div
          role="tablist"
          aria-label={t('phone.shop.categories_aria', 'Store categories')}
          className="flex flex-wrap items-center gap-1 pb-1.5 border-b border-neutral-800/80 shrink-0"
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
                aria-controls="phone-shop-tabpanel"
                tabIndex={isSelected ? 0 : -1}
                onClick={() => selectCategory(cat.id, false)}
                onKeyDown={(e) => handleTabKeyDown(e, idx)}
                className={`px-2 py-1 rounded-lg text-[11px] font-semibold inline-flex items-center gap-1 border leading-snug transition-colors cursor-pointer ${
                  isSelected
                    ? cat.id === 'seasonal'
                      ? 'bg-amber-500/20 text-amber-200 border-amber-400/55'
                      : 'bg-fantasy-accent/20 text-fantasy-accent border-fantasy-accent/55'
                    : 'bg-neutral-900/60 text-gray-300 border-neutral-800 hover:text-white hover:border-neutral-600'
                }`}
              >
                <span>{cat.emoji}</span>
                <span>{cat.label}</span>
              </button>
            );
          })}
        </div>
      )}

      {!loadingShop && shopData && inventory.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5 shrink-0">
          <div className="relative flex-1 min-w-[140px]">
            <Search
              size={12}
              aria-hidden="true"
              className="absolute left-2.5 top-1/2 -translate-y-1/2 text-gray-400 pointer-events-none"
            />
            <input
              type="search"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder={t('phone.shop.search_placeholder', 'Search catalog...')}
              aria-label={t('phone.shop.search_placeholder', 'Search catalog...')}
              className="w-full pl-7 pr-2.5 py-1 rounded-lg bg-neutral-900/75 border border-neutral-700/70 text-[11px] text-gray-100 placeholder:text-gray-400 focus:outline-none focus:border-fantasy-accent/60"
            />
          </div>
          <select
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value)}
            aria-label={t('merchant.sort_label', 'Sort')}
            className="px-2 py-1 rounded-lg bg-neutral-900/80 border border-neutral-700/70 text-[11px] text-gray-100 focus:outline-none focus:border-fantasy-accent/60 shrink-0"
          >
            <option value="featured">{t('phone.shop.sort_featured', 'Featured')}</option>
            <option value="price_asc">{t('phone.shop.sort_price_asc', 'Price: Low → High')}</option>
            <option value="price_desc">{t('phone.shop.sort_price_desc', 'Price: High → Low')}</option>
            <option value="quality">{t('phone.shop.sort_quality', 'Quality')}</option>
          </select>
        </div>
      )}

      {loadingShop ? (
        <div className="text-center py-16 text-gray-300 italic space-y-2">
          <RefreshCw
            size={20}
            aria-hidden="true"
            className={`animate-spin mx-auto ${isSchoolMart ? 'text-sky-400' : 'text-amber-400'}`}
          />
          <p className="text-xs">{t('phone.shop.connecting', 'Connecting to courier network...')}</p>
        </div>
      ) : !shopData || inventory.length === 0 ? (
        <div className="text-center py-14 px-4 text-gray-300 border border-dashed border-neutral-800 rounded-2xl">
          <ShoppingBag size={28} aria-hidden="true" className="mx-auto text-amber-400 mb-1" />
          <p className="text-xs">{t('phone.shop.empty', 'No courier catalog available right now.')}</p>
        </div>
      ) : filteredInventory.length === 0 ? (
        <div className="text-center py-10 px-4 text-gray-300 border border-dashed border-neutral-800 rounded-2xl">
          <p className="text-xs">{t('phone.shop.no_filter_results', 'No items match your filter.')}</p>
        </div>
      ) : (
        <div
          id="phone-shop-tabpanel"
          role="tabpanel"
          aria-labelledby={`phone-shop-tab-${selectedCategory}`}
          className="space-y-1.5 overflow-y-auto pr-0.5 flex-1 custom-scrollbar min-h-0"
        >
          {filteredInventory.map((item, idx) => {
            const meta = item.metadata && typeof item.metadata === 'object' ? item.metadata : {};
            const rowKey = getItemRowKey(item, idx);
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
            const isBuying =
              buyingItem === (item.item_uid || item.name) || buyingItem === item.name;
            const orderDisabled =
              commsOffline ||
              combatLocked ||
              isLocked ||
              !canAfford ||
              Boolean(buyingItem) ||
              stockQty <= 0;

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

            const rawBadges = [
              ...(Array.isArray(item.badges) ? item.badges : []),
              ...(Array.isArray(item.stat_badges) ? item.stat_badges : []),
            ];
            const seasonalBadges = [];
            if (isFestivalLimited) {
              seasonalBadges.push(t('phone.shop.festival_limited_badge', 'Festival Limited'));
            } else if (item.seasonal_tag || meta.seasonal_tag) {
              seasonalBadges.push(t('phone.shop.seasonal_badge', 'Seasonal'));
            }
            if (item.festival_gift || meta.festival_gift) {
              seasonalBadges.push(t('phone.shop.festival_gift_badge', 'Festival Gift'));
            }
            const structSeasonalLabels = (
              Array.isArray(item.seasonal_badges) ? item.seasonal_badges : []
            )
              .filter((b) => b && b.key && b.key !== 'festival_limited' && b.key !== 'festival_gift')
              .map((b) => t(`inventory.seasonal_badge.${b.key}`, b.label || b.key));
            const seasonalSet = new Set([...seasonalBadges, ...structSeasonalLabels]);
            const role = String(item?.consumable_role || meta?.consumable_role || '')
              .trim()
              .toLowerCase();
            const typeLow = String(item?.item_type || item?.category || '')
              .trim()
              .toLowerCase();
            const isItemNonCombat =
              isNonCombatShop ||
              item?.combat_usable === false ||
              meta?.combat_usable === false ||
              role === 'food' ||
              role === 'drink' ||
              typeLow === 'food' ||
              typeLow === 'drinks' ||
              typeLow === 'drink';
            const filteredRawBadges = [];
            for (const raw of rawBadges) {
              const clean = String(raw || '').trim();
              if (!clean) continue;
              if (
                isNonCombatShop &&
                (/^(?:hp|mp):\s*max\(/i.test(clean) ||
                  /^(?:aoe\s*)?dmg/i.test(clean) ||
                  /^\d+\s*dmg$/i.test(clean))
              ) {
                continue;
              }
              if (isItemNonCombat && /^\+100\s*init$/i.test(clean)) {
                continue;
              }
              const mappedKey = SHOP_BADGE_KEY_MAP[clean.toLowerCase()];
              filteredRawBadges.push({
                raw: clean,
                label: mappedKey ? t(mappedKey, clean) : clean,
              });
            }
            const seenBadges = new Set();
            const badges = [];
            for (const sLabel of [...seasonalBadges, ...structSeasonalLabels]) {
              const k = String(sLabel || '').toLowerCase();
              if (!k || seenBadges.has(k)) continue;
              seenBadges.add(k);
              badges.push({ raw: sLabel, label: sLabel, isSeasonal: true });
            }
            for (const entry of filteredRawBadges) {
              const k = entry.label.toLowerCase();
              if (!k || seenBadges.has(k)) continue;
              seenBadges.add(k);
              badges.push({
                raw: entry.raw,
                label: entry.label,
                isSeasonal: seasonalSet.has(entry.label),
              });
            }

            const bagBonusSlots = Number(
              item.bag_bonus_slots ?? meta.bag_bonus_slots ?? item.slot_bonus ?? meta.slot_bonus ?? 0
            );
            const hasSlotsBadge = badges.some((b) => /\+\d+\s*slots?/i.test(b.label));

            const cleanDesc =
              item.clean_effect ||
              stripEnvelopeTags(item.description || item.effect || '') ||
              'Courier delivery item';
            const statDeltaRows = parseRawStatDeltas(
              item.vs_equipped || item.inspect_data?.vs_equipped
            );

            return (
              <div
                key={rowKey}
                data-testid={`phone-shop-row-${rowKey}`}
                className="flex flex-wrap items-start justify-between gap-2 p-2.5 bg-neutral-900/80 hover:bg-neutral-900 border border-neutral-800 rounded-xl transition-all"
              >
                <div className="flex items-start gap-2.5 min-w-0 flex-1">
                  <div className="w-8 h-8 rounded-lg bg-neutral-800/80 border border-neutral-700/50 flex items-center justify-center text-base shrink-0">
                    {item.emoji || '📦'}
                  </div>
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex items-center gap-1 flex-wrap">
                      <span className="font-bold text-xs text-gray-100 leading-snug break-words">
                        {item.name}
                      </span>
                      {qualityLabel && (
                        <span className="text-[11px] px-1.5 py-0.5 rounded bg-amber-950/65 text-amber-200 border border-amber-600/45 font-mono shrink-0 leading-none">
                          {qualityLabel}
                        </span>
                      )}
                      {enchantLabel && (
                        <span className="text-[11px] px-1.5 py-0.5 rounded bg-violet-950/65 text-violet-200 border border-violet-600/45 font-mono shrink-0 leading-none">
                          {enchantLabel}
                        </span>
                      )}
                      {item.tier && (
                        <span className="text-[11px] px-1.5 py-0.5 rounded bg-indigo-950/70 text-indigo-200 border border-indigo-700/50 font-mono shrink-0 leading-none">
                          T{item.tier}
                        </span>
                      )}
                      {bagBonusSlots > 0 && !hasSlotsBadge && (
                        <span className="text-[11px] px-1.5 py-0.5 rounded bg-amber-950/55 text-amber-200 border border-amber-600/45 font-mono shrink-0 leading-none">
                          +{bagBonusSlots} Slots
                        </span>
                      )}
                      {(item.quantity ?? item.stock) != null && (
                        <span className="text-[11px] px-1.5 py-0.5 rounded bg-neutral-800 text-gray-200 font-mono shrink-0 leading-none">
                          x{item.quantity ?? item.stock}
                        </span>
                      )}
                      {item.category && (
                        <span className="text-[11px] px-1.5 py-0.5 rounded bg-neutral-800 text-gray-300 shrink-0 font-mono leading-none">
                          {item.category}
                        </span>
                      )}
                    </div>

                    <p className="text-[11px] text-gray-300 leading-snug">{cleanDesc}</p>

                    {statDeltaRows.length > 0 && (
                      <div className="space-y-0.5 pt-0.5">
                        <span className="text-[11px] font-bold uppercase tracking-wider text-gray-300 block leading-snug">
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
                                className={`px-1.5 py-0.5 rounded border font-mono text-[11px] inline-flex items-center gap-1 leading-snug ${
                                  isCategorical
                                    ? 'bg-slate-900/60 border-slate-600/50 text-slate-200'
                                    : isUp
                                      ? 'bg-emerald-950/50 border-emerald-700/50 text-emerald-200'
                                      : 'bg-red-950/50 border-red-800/50 text-red-200'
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

                    {(badges.length > 0 ||
                      mods.length > 0 ||
                      affixes.length > 0 ||
                      socialHints.length > 0 ||
                      tacticalHints.length > 0) && (
                      <div className="flex items-center gap-1 flex-wrap pt-0.5">
                        {badges.map((bObj, bIdx) => (
                          <span
                            key={`${rowKey}-b-${bIdx}`}
                            className={`text-[11px] px-1.5 py-0.5 rounded leading-snug ${getPhoneBadgeToneClass(
                              bObj.raw,
                              bObj.isSeasonal
                            )}`}
                          >
                            {bObj.label}
                          </span>
                        ))}
                        {mods.map((modLine, mIdx) => (
                          <span
                            key={`${rowKey}-mod-${mIdx}`}
                            className="text-[11px] px-1.5 py-0.5 rounded bg-cyan-950/60 text-cyan-200 border border-cyan-700/45 leading-snug"
                          >
                            {modLine}
                          </span>
                        ))}
                        {affixes.map((affixLine, aIdx) => (
                          <span
                            key={`${rowKey}-affix-${aIdx}`}
                            className="text-[11px] px-1.5 py-0.5 rounded bg-violet-950/60 text-violet-200 border border-violet-700/45 leading-snug"
                          >
                            {affixLine}
                          </span>
                        ))}
                        {socialHints.map((hint, hIdx) => {
                          const isOutfit = hint.kind === 'outfit_match';
                          return (
                            <span
                              key={`${rowKey}-sh-${hIdx}`}
                              className="text-[11px] px-1.5 py-0.5 rounded bg-pink-950/60 text-pink-200 border border-pink-600/45 inline-flex items-center gap-1 leading-snug"
                            >
                              {isOutfit ? (
                                <Shirt size={11} aria-hidden="true" />
                              ) : (
                                <Heart size={11} aria-hidden="true" />
                              )}
                              <span>{hint.label}</span>
                            </span>
                          );
                        })}
                        {tacticalHints.map((th, tIdx) => (
                          <span
                            key={`${rowKey}-th-${tIdx}`}
                            className="text-[11px] px-1.5 py-0.5 rounded bg-emerald-950/60 text-emerald-200 border border-emerald-600/45 inline-flex items-center gap-1 leading-snug"
                          >
                            <Crosshair size={11} aria-hidden="true" />
                            <span>{th.label}</span>
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                </div>

                <div className="flex flex-wrap items-center justify-end gap-1.5 shrink-0">
                  {isKnown ? (
                    <button
                      type="button"
                      data-testid={`phone-buy-btn-${rowKey}`}
                      disabled={true}
                      className="px-2.5 py-1 rounded-lg bg-emerald-950/45 text-emerald-200 border border-emerald-700/45 text-[11px] font-semibold inline-flex items-center gap-1 opacity-75 cursor-not-allowed leading-snug"
                    >
                      <Check size={12} aria-hidden="true" />
                      <span>{t('phone.shop.known_badge', 'Known')}</span>
                    </button>
                  ) : isLocked ? (
                    <span className="px-2 py-1 rounded-lg bg-neutral-800/80 border border-neutral-700 text-[11px] text-gray-300 font-semibold leading-snug">
                      {t('phone.shop.back_room_in_person_hint', 'In-person only')}
                    </span>
                  ) : (
                    <>
                      {maxBuyQty > 1 && (
                        <div className="inline-flex items-center rounded-lg border border-neutral-700/70 bg-neutral-950/60">
                          <button
                            type="button"
                            aria-label={t('phone.shop.qty_decrease', 'Decrease quantity')}
                            disabled={qty <= 1 || Boolean(buyingItem)}
                            onClick={() =>
                              setBuyQtyMap((prev) => ({
                                ...prev,
                                [rowKey]: Math.max(1, qty - 1),
                              }))
                            }
                            className="px-1.5 py-1 text-gray-200 hover:text-amber-300 disabled:opacity-40 cursor-pointer"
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
                              setBuyQtyMap((prev) => ({
                                ...prev,
                                [rowKey]: Math.min(maxBuyQty, qty + 1),
                              }))
                            }
                            className="px-1.5 py-1 text-gray-200 hover:text-amber-300 disabled:opacity-40 cursor-pointer"
                          >
                            <Plus size={11} aria-hidden="true" />
                          </button>
                        </div>
                      )}

                      {showInlineDiscount && (
                        <span
                          data-testid="phone-item-discount-badge"
                          className="text-[11px] font-mono font-bold px-1.5 py-0.5 rounded bg-emerald-500/15 text-emerald-200 border border-emerald-500/45 leading-none"
                        >
                          {t('phone.shop.discount_badge', {
                            pct: appliedDiscPct,
                            defaultValue: `-${appliedDiscPct}%`,
                          })}
                        </span>
                      )}

                      <div className="text-right tabular-nums">
                        {totalBasePrice > totalPrice && (
                          <span className="text-[11px] font-mono text-gray-400 line-through block leading-none">
                            {formatScenarioCurrency(totalBasePrice, effScenario)}
                          </span>
                        )}
                        <span className="text-[11px] font-mono font-bold text-amber-300 leading-tight block">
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
                        className={`px-2.5 py-1 rounded-lg text-[11px] font-bold transition-all shrink-0 leading-snug ${
                          !orderDisabled
                            ? isSchoolMart
                              ? 'bg-sky-500/20 hover:bg-sky-500/30 text-sky-200 border border-sky-500/40 active:scale-95 cursor-pointer'
                              : 'bg-amber-500/20 hover:bg-amber-500/30 text-amber-200 border border-amber-500/40 active:scale-95 cursor-pointer'
                            : 'bg-neutral-950 text-gray-400 border border-neutral-800 cursor-not-allowed'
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
            );
          })}
        </div>
      )}
    </div>
  );
};

export default PhoneShopApp;

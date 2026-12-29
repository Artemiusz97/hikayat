import { useEffect, useMemo, useRef, useState } from 'react';
import { RefreshCw, ShieldAlert, ShoppingBag, WifiOff } from 'lucide-react';
import { formatScenarioCurrency } from '../../utils/currency';
import { stripEnvelopeTags } from '../../utils/consumables';
import { parseRawStatDeltas } from '../Sidebar/character/equipmentHelpers';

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
  return 'bg-cyan-950/60 text-cyan-300 border border-cyan-800/50 font-mono';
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
  weapons: { label: 'Weapons', emoji: '🗡️' },
  armor: { label: 'Armor', emoji: '🛡️' },
  arcane: { label: 'Arcane', emoji: '✨' },
  adult: { label: 'Adult', emoji: '🌶️' },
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
  const tabRefs = useRef({});

  useEffect(() => {
    setSelectedCategory('all');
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

  const filteredInventory = useMemo(() => {
    if (selectedCategory === 'all') return inventory;
    if (selectedCategory === 'seasonal') {
      return inventory.filter((item) => {
        const cat = String(item?.store_category || item?.category || '').toLowerCase();
        const meta = item?.metadata && typeof item.metadata === 'object' ? item.metadata : {};
        return (
          cat === 'seasonal' ||
          Boolean(
            item?.festival_limited ||
              item?.seasonal_tag ||
              item?.pinned_section ||
              meta.festival_limited ||
              meta.seasonal_tag
          )
        );
      });
    }
    return inventory.filter(
      (item) =>
        String(item?.store_category || item?.category || '').toLowerCase() === selectedCategory
    );
  }, [inventory, selectedCategory]);

  const rawFestMult = Number(shopData?.festival_discount_multiplier);
  const festivalDiscountPct =
    Number.isFinite(rawFestMult) && rawFestMult > 0 && rawFestMult < 1
      ? Math.round((1 - rawFestMult) * 100)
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
      <div className="flex items-center justify-between pb-1 border-b border-neutral-800/80 shrink-0 gap-2">
        <h4 className="font-bold text-sm text-gray-100 flex items-center gap-1.5 min-w-0">
          <ShoppingBag
            size={15}
            className={isSchoolMart ? 'text-sky-400 shrink-0' : 'text-amber-400 shrink-0'}
          />
          <span className="truncate" title={shopData?.flavor_name || defaultStoreTitle}>
            {shopData?.flavor_name || defaultStoreTitle}
          </span>
        </h4>
        {shopData && (
          <div className="flex flex-wrap items-center gap-1.5 shrink-0">
            {festivalDiscountPct > 0 && (
              <span className="text-[10px] font-semibold text-amber-200 bg-amber-950/60 px-1.5 py-0.5 rounded-full border border-amber-500/45 leading-snug">
                {t('merchant.festival_discount_badge', {
                  pct: festivalDiscountPct,
                  defaultValue: `Festival Fair -${festivalDiscountPct}%`,
                })}
              </span>
            )}
            {shopData.discount_pct > 0 && (
              <span className="text-[10px] font-mono tabular-nums text-emerald-300 bg-emerald-950/50 px-1.5 py-0.5 rounded-full border border-emerald-700/50 font-bold">
                {isSchoolMart
                  ? t('phone.shop.student_discount_badge', '-{{pct}}% Student', {
                      pct: shopData.discount_pct,
                    })
                  : `-${shopData.discount_pct}% Off`}
              </span>
            )}
            <span className="text-[11px] font-mono tabular-nums text-amber-300 bg-amber-950/40 px-2 py-0.5 rounded-full border border-amber-700/40 font-semibold">
              {formatScenarioCurrency(shopData.gold ?? 0, effScenario)}
            </span>
          </div>
        )}
      </div>

      {shopData?.greeting && (
        <p className="text-[10px] text-gray-400 italic bg-neutral-900/60 px-2.5 py-1.5 rounded-xl border border-neutral-800 shrink-0 line-clamp-2">
          "{shopData.greeting}"
        </p>
      )}

      {commsOffline && (
        <div className="px-2.5 py-1.5 rounded-xl text-[11px] border bg-rose-950/60 border-rose-700/60 text-rose-200 flex items-center gap-1.5 shrink-0">
          <WifiOff size={13} className="text-rose-400 shrink-0" />
          <span>
            {t('phone.no_signal_banner', 'No Signal — Isolated Realm (cached logs remain readable)')}
          </span>
        </div>
      )}

      {combatLocked && (
        <div className="px-2.5 py-1.5 rounded-xl text-[11px] border bg-rose-950/60 border-rose-700/60 text-rose-200 flex items-center gap-1.5 shrink-0">
          <ShieldAlert size={13} className="text-rose-400 shrink-0" />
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
          <span className="text-[11px]">{shopFeedback.text}</span>
          <button
            type="button"
            onClick={onClearFeedback}
            className="text-[10px] opacity-70 hover:opacity-100 ml-2"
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
                className={`px-2 py-1 rounded-lg text-[11px] font-semibold inline-flex items-center gap-1 border leading-snug transition-colors ${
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

      {loadingShop ? (
        <div className="text-center py-16 text-gray-500 italic space-y-2">
          <RefreshCw
            size={20}
            className={`animate-spin mx-auto ${isSchoolMart ? 'text-sky-400' : 'text-amber-400'}`}
          />
          <p className="text-xs">{t('phone.shop.connecting', 'Connecting to courier network...')}</p>
        </div>
      ) : !shopData || filteredInventory.length === 0 ? (
        <div className="text-center py-14 px-4 text-gray-500 border border-dashed border-neutral-800 rounded-2xl">
          <ShoppingBag size={28} className="mx-auto opacity-30 text-amber-400 mb-1" />
          <p className="text-xs">{t('phone.shop.empty', 'No courier catalog available right now.')}</p>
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
            const finalPrice = item.final_price ?? item.price ?? 0;
            const basePrice = item.base_price ?? item.price ?? finalPrice;
            const canAfford = (shopData.gold ?? 0) >= finalPrice;
            const orderDisabled = commsOffline || combatLocked || !canAfford || Boolean(buyingItem);
            const rawBadges = [
              ...(Array.isArray(item.badges) ? item.badges : []),
              ...(Array.isArray(item.stat_badges) ? item.stat_badges : []),
            ];
            const seasonalBadges = [];
            if (item.festival_limited || meta.festival_limited) {
              seasonalBadges.push(t('phone.shop.festival_limited_badge', 'Festival Limited'));
            } else if (item.seasonal_tag || meta.seasonal_tag) {
              seasonalBadges.push(t('phone.shop.seasonal_badge', 'Seasonal'));
            }
            if (item.festival_gift || meta.festival_gift) {
              seasonalBadges.push(t('phone.shop.festival_gift_badge', 'Festival Gift'));
            }
            const structSeasonalLabels = (Array.isArray(item.seasonal_badges) ? item.seasonal_badges : [])
              .filter((b) => b && b.key && b.key !== 'festival_limited' && b.key !== 'festival_gift')
              .map((b) => t(`inventory.seasonal_badge.${b.key}`, b.label || b.key));
            const seasonalSet = new Set([...seasonalBadges, ...structSeasonalLabels]);
            const role = String(item?.consumable_role || meta?.consumable_role || '').trim().toLowerCase();
            const typeLow = String(item?.item_type || item?.category || '').trim().toLowerCase();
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
                (/^(?:hp|mp):\s*max\(/i.test(clean) || /^(?:aoe\s*)?dmg/i.test(clean) || /^\d+\s*dmg$/i.test(clean))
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
            const cleanDesc =
              item.clean_effect ||
              stripEnvelopeTags(item.description || item.effect || '') ||
              'Courier delivery item';
            const statDeltaRows = parseRawStatDeltas(
              item.vs_equipped || item.inspect_data?.vs_equipped
            );
            return (
              <div
                key={`${item.name || 'item'}-${idx}`}
                className="flex items-center justify-between gap-2 p-2 bg-neutral-900/80 hover:bg-neutral-900 border border-neutral-800 rounded-xl transition-all"
              >
                <div className="flex items-center gap-2.5 min-w-0 flex-1">
                  <div className="w-8 h-8 rounded-lg bg-neutral-800/80 border border-neutral-700/50 flex items-center justify-center text-base shrink-0">
                    {item.emoji || '📦'}
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-1 flex-wrap">
                      <span className="font-bold text-[11px] text-gray-200 truncate" title={item.name}>
                        {item.name}
                      </span>
                      {item.tier && (
                        <span className="text-[9px] px-1 py-0.5 rounded bg-indigo-950/70 text-indigo-300 border border-indigo-700/50 font-mono shrink-0">
                          T{item.tier}
                        </span>
                      )}
                      {(item.quantity ?? item.stock) != null && (
                        <span className="text-[9px] px-1 py-0.5 rounded bg-neutral-800 text-gray-300 font-mono shrink-0">
                          x{item.quantity ?? item.stock}
                        </span>
                      )}
                      {item.category && (
                        <span className="text-[9px] px-1 py-0.5 rounded bg-neutral-800 text-gray-400 shrink-0 font-mono">
                          {item.category}
                        </span>
                      )}
                    </div>
                    <p
                      className="text-[10px] text-gray-400 truncate leading-tight"
                      title={cleanDesc}
                    >
                      {cleanDesc}
                    </p>
                    {statDeltaRows.length > 0 && (
                      <div className="space-y-0.5 mt-1">
                        <span className="text-[9px] font-bold uppercase tracking-wider text-gray-400 block leading-snug">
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
                                className={`px-1.5 py-0.5 rounded border font-mono text-[9px] inline-flex items-center gap-1 leading-snug ${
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
                    {badges.length > 0 && (
                      <div className="flex items-center gap-1 flex-wrap mt-1">
                        {badges.map((bObj, bIdx) => (
                          <span
                            key={`${item.name}-b-${bIdx}`}
                            className={`text-[9px] px-1.5 py-0.5 rounded leading-snug ${getPhoneBadgeToneClass(
                              bObj.raw,
                              bObj.isSeasonal
                            )}`}
                          >
                            {bObj.label}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                </div>

                <div className="flex items-center gap-2 shrink-0">
                  <div className="text-right tabular-nums">
                    {basePrice > finalPrice && (
                      <span className="text-[9px] font-mono text-gray-500 line-through block leading-none">
                        {formatScenarioCurrency(basePrice, effScenario)}
                      </span>
                    )}
                    <span className="text-[11px] font-mono font-bold text-amber-300 leading-tight block">
                      {formatScenarioCurrency(finalPrice, effScenario)}
                    </span>
                  </div>
                  <button
                    type="button"
                    disabled={orderDisabled}
                    onClick={() => onBuyDeliveryItem(item)}
                    title={
                      combatLocked
                        ? t('phone.shop.combat_locked_tip', 'Unavailable during active combat')
                        : undefined
                    }
                    className={`px-2.5 py-1 rounded-lg text-[10px] font-bold transition-all shrink-0 ${
                      !orderDisabled
                        ? isSchoolMart
                          ? 'bg-sky-500/20 hover:bg-sky-500/30 text-sky-200 border border-sky-500/40 active:scale-95 cursor-pointer'
                          : 'bg-amber-500/20 hover:bg-amber-500/30 text-amber-200 border border-amber-500/40 active:scale-95 cursor-pointer'
                        : 'bg-neutral-950 text-gray-600 border border-neutral-800 cursor-not-allowed'
                    }`}
                  >
                    {buyingItem === item.name
                      ? '...'
                      : combatLocked
                        ? t('phone.shop.locked_btn', 'Combat')
                        : canAfford
                          ? t('phone.shop.order_btn', 'Order')
                          : t('phone.shop.funds_btn', 'Funds')}
                  </button>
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

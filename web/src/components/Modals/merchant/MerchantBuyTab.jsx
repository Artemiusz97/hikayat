import { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  Check,
  ChevronDown,
  Crosshair,
  Heart,
  Lock,
  Minus,
  Package,
  Plus,
  Search,
  Shirt,
  Sparkles,
} from 'lucide-react';
import { CollapsibleSection, MotionButton } from '../../Common/MotionPrimitives';
import { formatScenarioCurrency } from '../../../utils/currency';
import { stripEnvelopeTags } from '../../../utils/consumables';
import { parseRawStatDeltas } from '../../Sidebar/character/equipmentHelpers';
import {
  extractItemListField,
  filterAndSortBuyItems,
  formatDiscountBreakdownTooltip,
  getEnchantBadgeLabel,
  getItemCategoryKey,
  getItemRowKey,
  getLocalizedRankLabel,
  getQualityBadgeLabel,
  isSeasonalPinnedItem,
  normalizeShopDisplayBadges,
} from './merchantUtils';

const CATEGORY_ORDER = [
  'all',
  'featured',
  'back_room',
  'weapons',
  'armor',
  'apparel',
  'accessories',
  'bags',
  'consumables',
  'gifts',
  'spellbooks',
  'seasonal',
  'adult',
  'misc',
];

const MerchantBuyTab = ({
  shop,
  scenarioKey,
  isNonCombatShop,
  busyKey,
  selectedCategory,
  onSelectCategory,
  searchQuery,
  onSearchChange,
  sortBy,
  onSortChange,
  buyQtyMap,
  onSetQty,
  onBuy,
}) => {
  const { t } = useTranslation();
  const [expandedKeys, setExpandedKeys] = useState({});

  const mergedStock = useMemo(() => {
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
    return merged.filter((it) => it && typeof it === 'object');
  }, [shop?.stock, shop?.pinned_seasonal_items]);

  const availableCategories = useMemo(() => {
    const present = new Set(['all']);
    for (const item of mergedStock) {
      present.add(getItemCategoryKey(item));
      if (item.shelf === 'featured' || item.weather_featured) present.add('featured');
      if (item.shelf === 'back_room' || item.back_room_min_rank != null) present.add('back_room');
      if (isSeasonalPinnedItem(item)) present.add('seasonal');
    }
    return CATEGORY_ORDER.filter((cat) => present.has(cat));
  }, [mergedStock]);

  const visibleItems = useMemo(
    () =>
      filterAndSortBuyItems(mergedStock, {
        category: selectedCategory,
        query: searchQuery,
        sortBy,
      }),
    [mergedStock, selectedCategory, searchQuery, sortBy]
  );

  const { pinnedSeasonalItems, regularStockItems } = useMemo(() => {
    const pinned = [];
    const regular = [];
    for (const item of visibleItems) {
      if (isSeasonalPinnedItem(item)) pinned.push(item);
      else regular.push(item);
    }
    return { pinnedSeasonalItems: pinned, regularStockItems: regular };
  }, [visibleItems]);

  const toggleExpand = (rowKey) => {
    setExpandedKeys((prev) => ({ ...prev, [rowKey]: !prev[rowKey] }));
  };

  const renderBuyItemRow = (item, idx, keyPrefix = 'reg') => {
    const meta = item.metadata && typeof item.metadata === 'object' ? item.metadata : {};
    const rowKey = getItemRowKey(item, idx);
    const isExpanded = Boolean(expandedKeys[rowKey]);
    const isFestivalLimited = Boolean(item.festival_limited || meta.festival_limited);
    const hasSeasonalTag = Boolean(item.seasonal_tag || meta.seasonal_tag);
    const isSpiritBazaar = Boolean(item.requires_spirit_bazaar || meta.requires_spirit_bazaar);
    const isBackRoom = item.shelf === 'back_room' || item.back_room_min_rank != null;
    const isLocked = Boolean(item.locked);
    const isKnown = Boolean(item.already_learned);
    const stockQty = item.quantity === undefined ? 1 : Math.max(0, Number(item.quantity || 0));
    const maxBuyQty = Math.max(1, Math.min(20, stockQty || 1));
    const qty = Math.max(1, Math.min(maxBuyQty, Number(buyQtyMap[rowKey] || 1)));

    const unitPrice = item.final_price ?? item.price ?? 15;
    const basePrice = item.base_price ?? item.price ?? unitPrice;
    const totalPrice = unitPrice * qty;
    const totalBasePrice = basePrice * qty;
    const canAfford = (shop?.gold ?? 0) >= totalPrice;
    const isBuying = busyKey === `buy:${item.item_uid || item.name}`;
    const appliedDiscPct = Number(item.applied_discount_pct || 0);
    const showInlineDiscount =
      appliedDiscPct > 0 && !item.is_protected_price && !isFestivalLimited;
    const discountTooltip = showInlineDiscount
      ? formatDiscountBreakdownTooltip(item, t)
      : undefined;

    const qualityLabel = getQualityBadgeLabel(item);
    const enchantLabel = getEnchantBadgeLabel(item);
    const cleanDescription =
      item.clean_effect || stripEnvelopeTags(item.description || item.effect || '');
    const statDeltaRows = parseRawStatDeltas(
      item.vs_equipped || item.inspect_data?.vs_equipped
    );
    const socialHints = Array.isArray(item.social_hints) ? item.social_hints : [];
    const tacticalHints = Array.isArray(item.tactical_hints) ? item.tactical_hints : [];
    const affixes = extractItemListField(item, 'affixes');
    const mods = extractItemListField(item, 'mods');
    const flavorText = stripEnvelopeTags(item.flavor || meta.flavor || '');
    const hasDrawerContent = Boolean(
      affixes.length > 0 || mods.length > 0 || flavorText || cleanDescription
    );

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

    const lockText = item.lock_reason
      ? item.lock_reason
      : item.back_room_min_rank != null
        ? t('merchant.locked_rank_label', {
            rank: getLocalizedRankLabel(null, Number(item.back_room_min_rank), t),
            defaultValue: `Requires Rank ${item.back_room_min_rank}`,
          })
        : t('merchant.closed_short', 'Locked');

    return (
      <div
        key={`${keyPrefix}-${rowKey}`}
        data-testid={`buy-row-${rowKey}`}
        className={`py-2.5 space-y-2 ${isLocked ? 'opacity-80' : ''}`}
      >
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0 flex-1 space-y-1">
            <div className="flex items-center flex-wrap gap-1.5">
              <span className="font-semibold text-sm text-gray-100 leading-snug">
                {item.name}
              </span>
              {qualityLabel && (
                <span className="text-[11px] px-1.5 py-0.5 rounded bg-amber-950/65 text-amber-200 border border-amber-600/45 font-mono leading-none">
                  {qualityLabel}
                </span>
              )}
              {enchantLabel && (
                <span className="text-[11px] px-1.5 py-0.5 rounded bg-violet-950/65 text-violet-200 border border-violet-600/45 font-mono leading-none">
                  {enchantLabel}
                </span>
              )}
              {item.tier && (
                <span className="text-[11px] px-1.5 py-0.5 rounded bg-indigo-950/70 text-indigo-200 border border-indigo-700/50 font-mono leading-none">
                  T{item.tier}
                </span>
              )}
              <span className="text-[11px] px-1.5 py-0.5 rounded-md bg-gray-500/15 text-gray-200 border border-fantasy-border/45 font-mono leading-none">
                {item.item_type || 'Item'}
              </span>
              {item.weather_featured && (
                <span className="text-[11px] px-2 py-0.5 rounded-full bg-sky-500/15 text-sky-200 border border-sky-400/40 font-semibold leading-none">
                  {t('merchant.weather_featured_badge', 'Weather Pick')}
                </span>
              )}
              {isBackRoom && (
                <span className="text-[11px] px-2 py-0.5 rounded-full bg-purple-500/15 text-purple-200 border border-purple-400/40 font-semibold leading-none">
                  {t('merchant.back_room_badge', 'Back-Room')}
                </span>
              )}
              {isFestivalLimited && (
                <span className="text-[11px] px-2 py-0.5 rounded-full bg-amber-500/20 text-amber-200 border border-amber-400/45 font-semibold leading-none">
                  {t('merchant.festival_limited_badge', 'Festival Limited')}
                </span>
              )}
              {!isFestivalLimited && hasSeasonalTag && (
                <span className="text-[11px] px-2 py-0.5 rounded-full bg-sky-500/15 text-sky-200 border border-sky-400/35 font-semibold leading-none">
                  {t('merchant.seasonal_essentials_badge', 'Seasonal')}
                </span>
              )}
              {isSpiritBazaar && (
                <span className="text-[11px] px-2 py-0.5 rounded-full bg-violet-500/20 text-violet-200 border border-violet-400/40 font-semibold leading-none">
                  {t('merchant.spirit_bazaar_badge', 'Spirit Bazaar')}
                </span>
              )}
              {stockQty > 1 && (
                <span className="text-[11px] font-mono text-amber-300 leading-none">
                  x{stockQty}
                </span>
              )}
            </div>

            {cleanDescription && (
              <p className="text-xs text-gray-300 leading-snug">{cleanDescription}</p>
            )}

            {statDeltaRows.length > 0 && (
              <div className="space-y-1 pt-0.5">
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
                        className={`px-2 py-0.5 rounded border font-mono text-[11px] inline-flex items-center gap-1 leading-snug ${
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

            {(extraSeasonal.length > 0 ||
              displayBadges.length > 0 ||
              socialHints.length > 0 ||
              tacticalHints.length > 0) && (
              <div className="flex flex-wrap items-center gap-1 pt-0.5">
                {extraSeasonal.map((b) => (
                  <span
                    key={`${keyPrefix}-${rowKey}-sb-${b.key}`}
                    className="text-[11px] px-1.5 py-0.5 rounded bg-sky-500/15 text-sky-200 border border-sky-400/35 font-semibold leading-snug"
                  >
                    {t(`inventory.seasonal_badge.${b.key}`, b.label || b.key)}
                  </span>
                ))}
                {displayBadges.map((bObj, sIdx) => (
                  <span
                    key={`${keyPrefix}-${rowKey}-st-${sIdx}`}
                    className={`text-[11px] px-1.5 py-0.5 rounded border leading-snug ${bObj.toneClass}`}
                  >
                    {bObj.label}
                  </span>
                ))}
                {socialHints.map((hint, hIdx) => {
                  const isOutfit = hint.kind === 'outfit_match';
                  return (
                    <span
                      key={`${keyPrefix}-${rowKey}-sh-${hIdx}`}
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
                    key={`${keyPrefix}-${rowKey}-th-${tIdx}`}
                    className="text-[11px] px-1.5 py-0.5 rounded bg-emerald-950/60 text-emerald-200 border border-emerald-600/45 inline-flex items-center gap-1 leading-snug"
                  >
                    <Crosshair size={11} aria-hidden="true" />
                    <span>{th.label}</span>
                  </span>
                ))}
              </div>
            )}

            {hasDrawerContent && (
              <button
                type="button"
                aria-expanded={isExpanded}
                onClick={() => toggleExpand(rowKey)}
                className="text-xs font-medium text-gray-300 hover:text-fantasy-accent inline-flex items-center gap-1 pt-0.5 transition-colors cursor-pointer"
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

          <div className="flex flex-wrap items-center justify-end gap-1.5 shrink-0">
            {isLocked ? (
              <span className="px-2.5 py-1.5 rounded-lg bg-gray-800/75 border border-fantasy-border/50 text-xs text-gray-300 font-semibold inline-flex items-center gap-1.5 leading-snug">
                <Lock size={12} aria-hidden="true" />
                <span>{lockText}</span>
              </span>
            ) : isKnown ? (
              <MotionButton
                data-testid={`buy-btn-${rowKey}`}
                disabled={true}
                className="px-3 py-1.5 rounded-lg bg-emerald-950/45 text-emerald-200 border border-emerald-700/45 text-xs font-semibold inline-flex items-center gap-1.5 opacity-70 cursor-not-allowed leading-snug"
              >
                <Check size={12} aria-hidden="true" />
                <span>{t('merchant.known_badge', 'Known')}</span>
              </MotionButton>
            ) : (
              <>
                {maxBuyQty > 1 && (
                  <div className="inline-flex items-center rounded-lg border border-fantasy-border/55 bg-gray-900/50">
                    <button
                      type="button"
                      aria-label={t('merchant.qty_decrease', 'Decrease quantity')}
                      disabled={qty <= 1 || isBuying}
                      onClick={() => onSetQty(rowKey, Math.max(1, qty - 1))}
                      className="px-1.5 py-1 text-gray-200 hover:text-fantasy-accent disabled:opacity-40 cursor-pointer"
                    >
                      <Minus size={12} aria-hidden="true" />
                    </button>
                    <span className="min-w-[1.5rem] text-center text-xs font-mono tabular-nums text-gray-100">
                      {qty}
                    </span>
                    <button
                      type="button"
                      aria-label={t('merchant.qty_increase', 'Increase quantity')}
                      disabled={qty >= maxBuyQty || isBuying}
                      onClick={() => onSetQty(rowKey, Math.min(maxBuyQty, qty + 1))}
                      className="px-1.5 py-1 text-gray-200 hover:text-fantasy-accent disabled:opacity-40 cursor-pointer"
                    >
                      <Plus size={12} aria-hidden="true" />
                    </button>
                  </div>
                )}

                {showInlineDiscount && (
                  <span
                    data-testid="item-discount-badge"
                    title={discountTooltip}
                    className="text-[11px] font-mono font-bold px-1.5 py-0.5 rounded bg-emerald-500/15 text-emerald-200 border border-emerald-500/45 leading-none"
                  >
                    {t('merchant.discount_badge', {
                      pct: appliedDiscPct,
                      defaultValue: `-${appliedDiscPct}%`,
                    })}
                  </span>
                )}

                <MotionButton
                  data-testid={`buy-btn-${rowKey}`}
                  onClick={() => onBuy(item, qty)}
                  disabled={!canAfford || isBuying || stockQty <= 0}
                  className="px-3 py-1.5 rounded-lg bg-amber-500/20 hover:bg-amber-500/30 text-amber-200 border border-amber-500/50 text-xs font-bold font-mono tabular-nums inline-flex items-center gap-1.5 shrink-0 disabled:opacity-40 transition-colors cursor-pointer"
                >
                  {totalBasePrice > totalPrice && (
                    <span className="text-[11px] opacity-70 line-through">
                      {formatScenarioCurrency(totalBasePrice, scenarioKey)}
                    </span>
                  )}
                  <span>
                    {isBuying ? '...' : formatScenarioCurrency(totalPrice, scenarioKey)}
                  </span>
                </MotionButton>
              </>
            )}
          </div>
        </div>

        <CollapsibleSection isOpen={isExpanded}>
          <div className="rounded-xl border border-dashed border-fantasy-border/50 bg-gray-900/35 px-3 py-2.5 space-y-2 text-xs">
            {flavorText && <p className="text-gray-300 italic leading-snug">{flavorText}</p>}
            {affixes.length > 0 && (
              <div className="space-y-1">
                <span className="text-[11px] font-bold uppercase tracking-wider text-gray-300 block">
                  {t('merchant.affixes_label', 'Affixes & Passives')}
                </span>
                <ul className="space-y-0.5 list-disc list-inside text-gray-200">
                  {affixes.map((line, aIdx) => (
                    <li key={aIdx} className="leading-snug">
                      {line}
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {mods.length > 0 && (
              <div className="space-y-1">
                <span className="text-[11px] font-bold uppercase tracking-wider text-gray-300 block">
                  {t('merchant.mods_label', 'Installed Mods')}
                </span>
                <ul className="space-y-0.5 list-disc list-inside text-cyan-200">
                  {mods.map((line, mIdx) => (
                    <li key={mIdx} className="leading-snug">
                      {line}
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {stockQty > 0 && (
              <p className="text-gray-300">
                {t('merchant.in_stock_count', {
                  count: stockQty,
                  defaultValue: `${stockQty} in stock`,
                })}
              </p>
            )}
          </div>
        </CollapsibleSection>
      </div>
    );
  };

  if (mergedStock.length === 0) {
    return (
      <div className="text-center py-10 text-gray-300">
        <Package size={24} className="mx-auto mb-1.5 text-gray-400" aria-hidden="true" />
        <p className="text-xs">{t('merchant.sold_out', 'The merchant is currently sold out.')}</p>
      </div>
    );
  }

  return (
    <div className="space-y-2 pb-1">
      {/* Compact Category Pills, Search & Sort */}
      <div className="pb-2 border-b border-fantasy-border/35 space-y-2">
        <div className="flex flex-wrap items-center gap-1.5">
          {availableCategories.map((cat) => {
            const active = selectedCategory === cat;
            return (
              <button
                key={cat}
                type="button"
                aria-pressed={active}
                onClick={() => onSelectCategory(cat)}
                className={`px-2.5 py-1 rounded-lg text-xs font-semibold border leading-snug transition-colors cursor-pointer ${
                  active
                    ? 'bg-fantasy-accent/20 text-fantasy-accent border-fantasy-accent/55'
                    : 'bg-gray-500/10 text-gray-200 border-fantasy-border/40 hover:border-fantasy-border'
                }`}
              >
                {t(`merchant.cat_${cat}`, cat)}
              </button>
            );
          })}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="relative flex-1 min-w-[180px]">
            <Search
              size={13}
              aria-hidden="true"
              className="absolute left-2.5 top-1/2 -translate-y-1/2 text-gray-400 pointer-events-none"
            />
            <input
              type="search"
              value={searchQuery}
              onChange={(e) => onSearchChange(e.target.value)}
              placeholder={t('merchant.search_placeholder', 'Search wares, affixes, tags...')}
              aria-label={t('merchant.search_placeholder', 'Search wares, affixes, tags...')}
              className="w-full pl-8 pr-3 py-1.5 rounded-lg bg-gray-900/50 border border-fantasy-border/55 text-xs text-gray-100 placeholder:text-gray-400 focus:outline-none focus:border-fantasy-accent/60"
            />
          </div>

          <label className="inline-flex items-center gap-1.5 text-xs text-gray-300 shrink-0">
            <span>{t('merchant.sort_label', 'Sort')}</span>
            <select
              value={sortBy}
              onChange={(e) => onSortChange(e.target.value)}
              className="px-2 py-1.5 rounded-lg bg-gray-900/60 border border-fantasy-border/55 text-xs text-gray-100 focus:outline-none focus:border-fantasy-accent/60"
            >
              <option value="featured">{t('merchant.sort_featured', 'Featured')}</option>
              <option value="price_asc">{t('merchant.sort_price_asc', 'Price: Low → High')}</option>
              <option value="price_desc">{t('merchant.sort_price_desc', 'Price: High → Low')}</option>
              <option value="quality">{t('merchant.sort_quality', 'Quality')}</option>
            </select>
          </label>
        </div>
      </div>

      {visibleItems.length === 0 ? (
        <div className="text-center py-8 text-gray-300 text-xs">
          {t('merchant.no_filter_results', 'No wares match your filter.')}
        </div>
      ) : (
        <div className="space-y-3">
          {pinnedSeasonalItems.length > 0 && (
            <div
              data-testid="merchant-pinned-seasonal-section"
              className="rounded-xl border border-amber-400/35 bg-amber-500/10 px-3 py-2 space-y-1"
            >
              <div className="flex flex-wrap items-center justify-between gap-2 pt-0.5 pb-1 border-b border-amber-400/20">
                <span className="text-xs font-bold uppercase tracking-wider text-amber-200 inline-flex items-center gap-1.5 leading-snug">
                  <Sparkles size={12} className="text-amber-300 shrink-0" aria-hidden="true" />
                  <span>
                    {t('merchant.festival_section_title', 'Festival Limited & Seasonal Wares')}
                  </span>
                </span>
              </div>
              <div className="divide-y divide-amber-400/20">
                {pinnedSeasonalItems.map((item, idx) => renderBuyItemRow(item, idx, 'pinned'))}
              </div>
            </div>
          )}

          {regularStockItems.length > 0 && (
            <div className="divide-y divide-fantasy-border/30">
              {regularStockItems.map((item, idx) => renderBuyItemRow(item, idx, 'reg'))}
            </div>
          )}
        </div>
      )}
    </div>
  );
};

export default MerchantBuyTab;

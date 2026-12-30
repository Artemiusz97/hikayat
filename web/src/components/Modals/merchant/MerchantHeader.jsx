import { useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  ChevronDown,
  Crown,
  Handshake,
  Lock,
  MessageCircle,
  ShoppingBag,
  Sparkles,
  X,
} from 'lucide-react';
import CurrencyBadge from '../../Common/CurrencyBadge';
import { MotionButton } from '../../Common/MotionPrimitives';
import { useEscapeLayer } from '../../../hooks/useEscapeLayer';
import { getLocalizedRankLabel, normalizeVendorList } from './merchantUtils';

const TIER_BADGE_KEY = {
  local: 'merchant.tier_local',
  town: 'merchant.tier_town',
  master: 'merchant.tier_master',
};

const MerchantHeader = ({
  shop,
  scenarioKey,
  loading,
  busyKey,
  isClosedMode,
  inCombat,
  onClose,
  onSwitchVendor,
  onHaggle,
  onTalkToClerk,
}) => {
  const { t } = useTranslation();
  const [vendorMenuOpen, setVendorMenuOpen] = useState(false);
  const dropdownWrapRef = useRef(null);

  useEscapeLayer(
    vendorMenuOpen,
    () => setVendorMenuOpen(false),
    'merchant-vendor-dropdown'
  );

  const vendors = useMemo(() => normalizeVendorList(shop), [shop]);
  const isMultiVendor = vendors.length > 1;
  const activeVendorKey = shop?.vendor_key || '';
  const activeMerchantType = shop?.merchant_type || '';

  const activeVendorIdx = useMemo(() => {
    if (vendors.length === 0) return 0;
    const found = vendors.findIndex(
      (v) =>
        (activeVendorKey && v.vendor_key === activeVendorKey) ||
        (activeMerchantType && v.primary_merchant_type === activeMerchantType)
    );
    return found >= 0 ? found : 0;
  }, [vendors, activeVendorKey, activeMerchantType]);

  useEffect(() => {
    if (!vendorMenuOpen) return undefined;
    const handleOutside = (e) => {
      if (dropdownWrapRef.current && !dropdownWrapRef.current.contains(e.target)) {
        setVendorMenuOpen(false);
      }
    };
    document.addEventListener('mousedown', handleOutside);
    return () => document.removeEventListener('mousedown', handleOutside);
  }, [vendorMenuOpen]);

  useEffect(() => {
    if (!isMultiVendor && vendorMenuOpen) {
      setVendorMenuOpen(false);
    }
  }, [isMultiVendor, vendorMenuOpen]);

  const merchantTitle = shop?.merchant_name || t('merchant.title_fallback', 'Merchant Emporium');
  const subtitle =
    shop?.greeting ||
    shop?.merchant_description ||
    t('merchant.desc_fallback', 'Browse local wares and trade equipment.');
  const tierKey = String(shop?.commerce_tier || '').toLowerCase();
  const tierLabel = TIER_BADGE_KEY[tierKey] ? t(TIER_BADGE_KEY[tierKey], tierKey) : '';

  const clerk = shop?.clerk && typeof shop.clerk === 'object' ? shop.clerk : null;
  const canTalk = Boolean(
    clerk?.can_talk && clerk?.name && !inCombat && !shop?.in_combat && !isClosedMode
  );

  const caps = shop?.capabilities && typeof shop.capabilities === 'object' ? shop.capabilities : null;
  const vendorKind = String(shop?.vendor_kind || '').trim().toLowerCase();
  const patronage = shop?.patronage && typeof shop.patronage === 'object' ? shop.patronage : null;
  const showPatronage = Boolean(
    patronage &&
      !shop?.is_phone_shop &&
      (caps
        ? caps.has_patronage
        : vendorKind === 'primary' || vendorKind === 'stall' || vendorKind === 'roamer')
  );
  const rankLabel = patronage
    ? getLocalizedRankLabel(patronage.rank_label, patronage.rank, t)
    : '';
  const patronageTooltip = patronage
    ? patronage.next_rank_points == null
      ? t('merchant.patronage_tooltip_max', {
          rank: rankLabel,
          points: patronage.points ?? 0,
          affinity: patronage.affinity_bonus ?? 0,
          buy: patronage.buy_discount_pct ?? 0,
          sell: patronage.sell_bonus_pct ?? 0,
          defaultValue: `Max Rank: ${rankLabel}`,
        })
      : t('merchant.patronage_tooltip', {
          rank: rankLabel,
          points: patronage.points ?? 0,
          affinity: patronage.affinity_bonus ?? 0,
          buy: patronage.buy_discount_pct ?? 0,
          sell: patronage.sell_bonus_pct ?? 0,
          defaultValue: `Rank: ${rankLabel}`,
        })
    : undefined;

  const haggleLocked = Boolean(shop?.haggle_locked_today);
  const haggleLeft =
    shop?.haggle_attempts_left ?? Math.max(0, 3 - (shop?.haggle_attempts || 0));
  const showHaggle = Boolean(
    !isClosedMode &&
      !shop?.is_phone_shop &&
      (caps
        ? caps.can_haggle
        : !['festival', 'quartermaster', 'kiosk', 'monastic'].includes(vendorKind))
  );

  const rawFestMult = Number(shop?.festival_discount_multiplier);
  const festivalDiscountPct =
    Number.isFinite(rawFestMult) && rawFestMult > 0 && rawFestMult < 1
      ? Math.round((1 - rawFestMult) * 100)
      : 0;
  const hasEventPills =
    festivalDiscountPct > 0 ||
    Boolean(shop?.twin_moon_fair_active) ||
    Boolean(shop?.drifting_lanterns_active) ||
    Boolean(shop?.curio_auction_active);

  return (
    <div className="relative px-4 py-3 border-b border-fantasy-border/40 rounded-t-2xl shrink-0 space-y-2">
      <div className="flex flex-wrap items-start justify-between gap-2.5">
        <div className="flex items-start gap-2.5 min-w-0 flex-1">
          <div className="p-2 rounded-xl bg-amber-500/15 border border-amber-500/40 text-amber-300 shrink-0 mt-0.5">
            <ShoppingBag size={18} aria-hidden="true" />
          </div>

          <div className="min-w-0 flex-1 space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              {isMultiVendor ? (
                <div ref={dropdownWrapRef} className="relative inline-block">
                  <button
                    type="button"
                    data-testid="merchant-vendor-dropdown-trigger"
                    aria-haspopup="listbox"
                    aria-expanded={vendorMenuOpen}
                    aria-label={t('merchant.switch_vendor_aria', 'Switch vendor')}
                    onClick={() => setVendorMenuOpen((prev) => !prev)}
                    className="inline-flex flex-wrap items-center gap-1.5 px-2 py-0.5 -ml-2 rounded-lg border border-transparent hover:border-fantasy-accent/45 hover:bg-fantasy-accent/10 transition-colors cursor-pointer text-left"
                  >
                    <span className="font-rpg font-bold text-base text-fantasy-accent leading-snug">
                      {merchantTitle}
                    </span>
                    <span className="text-[11px] font-mono px-1.5 py-0.5 rounded bg-gray-800/70 border border-fantasy-border/50 text-gray-200 leading-none">
                      [{activeVendorIdx + 1}/{vendors.length}]
                    </span>
                    <ChevronDown
                      size={15}
                      aria-hidden="true"
                      className={`text-fantasy-accent transition-transform ${
                        vendorMenuOpen ? 'rotate-180' : ''
                      }`}
                    />
                  </button>

                  {vendorMenuOpen && (
                    <div
                      role="listbox"
                      aria-label={t('merchant.vendor_menu_header', 'Vendors Here')}
                      className="absolute left-0 top-full mt-1.5 z-50 min-w-[260px] w-max max-w-[min(420px,calc(100vw-3rem))] max-h-[60vh] overflow-y-auto rounded-xl bg-fantasy-panel border border-fantasy-border shadow-2xl p-1.5 space-y-1"
                    >
                      <div className="px-2 py-1 text-[11px] font-bold uppercase tracking-wider text-gray-300 border-b border-fantasy-border/40">
                        {t('merchant.vendor_menu_header', 'Vendors Here')}
                      </div>
                      {vendors.map((v, idx) => {
                        const isSelected = idx === activeVendorIdx;
                        const testIdSuffix = v.primary_merchant_type || v.vendor_key;
                        const closedText = v.hours_summary
                          ? t('merchant.closed_with_hours', {
                              hours: v.hours_summary,
                              defaultValue: `Closed (${v.hours_summary})`,
                            })
                          : t('merchant.closed_short', 'Closed');
                        return (
                          <button
                            key={v.vendor_key}
                            type="button"
                            role="option"
                            aria-selected={isSelected}
                            data-testid={`merchant-store-${testIdSuffix}`}
                            data-vendor-key={v.vendor_key}
                            disabled={loading}
                            onClick={() => {
                              setVendorMenuOpen(false);
                              onSwitchVendor?.(v);
                            }}
                            className={`w-full text-left px-2.5 py-2 rounded-lg border flex items-start gap-2 transition-colors cursor-pointer ${
                              isSelected
                                ? 'bg-fantasy-accent/15 border-fantasy-accent/55 text-gray-100'
                                : 'bg-transparent border-transparent hover:bg-gray-500/15 text-gray-200'
                            }`}
                          >
                            <span className="text-sm shrink-0 mt-0.5" aria-hidden="true">
                              {v.emoji || '🛍️'}
                            </span>
                            <span className="min-w-0 flex-1 space-y-0.5">
                              <span className="flex flex-wrap items-center gap-1.5">
                                <span className="text-xs font-semibold leading-snug">
                                  {v.display_name}
                                </span>
                                {!v.is_open && (
                                  <span className="text-[11px] px-1.5 py-0.5 rounded bg-rose-950/75 text-rose-200 border border-rose-600/50 leading-none">
                                    {closedText}
                                  </span>
                                )}
                              </span>
                              {(v.clerk_name || v.subtitle) && (
                                <span className="block text-xs text-gray-300 leading-snug">
                                  {v.clerk_name ? `${v.clerk_name}` : v.subtitle}
                                </span>
                              )}
                            </span>
                          </button>
                        );
                      })}
                    </div>
                  )}
                </div>
              ) : (
                <h2 className="font-rpg font-bold text-base text-fantasy-accent leading-snug">
                  {merchantTitle}
                </h2>
              )}

              {tierLabel && (
                <span className="text-[11px] px-2 py-0.5 rounded-full bg-indigo-950/65 text-indigo-200 border border-indigo-600/45 font-semibold leading-none">
                  {tierLabel}
                </span>
              )}

              {isClosedMode && (
                <span className="text-[11px] px-2 py-0.5 rounded-full bg-rose-950/75 text-rose-200 border border-rose-600/50 font-semibold leading-none inline-flex items-center gap-1">
                  <Lock size={11} aria-hidden="true" />
                  <span>{t('merchant.closed_short', 'Closed')}</span>
                </span>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1">
              <p className="text-xs text-gray-300 leading-snug">{subtitle}</p>
              {canTalk && (
                <MotionButton
                  data-testid="merchant-talk-to-clerk-btn"
                  aria-label={t('merchant.talk_to_clerk_aria', {
                    name: clerk.name,
                    defaultValue: `Speak directly with ${clerk.name}`,
                  })}
                  onClick={() => onTalkToClerk?.(clerk.name)}
                  className="px-2 py-0.5 rounded-lg bg-sky-500/15 hover:bg-sky-500/25 text-sky-200 border border-sky-500/45 text-xs font-semibold inline-flex items-center gap-1 leading-snug transition-colors cursor-pointer"
                >
                  <MessageCircle size={12} aria-hidden="true" />
                  <span>
                    {t('merchant.talk_to_clerk', {
                      name: clerk.name,
                      defaultValue: `Talk to ${clerk.name}`,
                    })}
                  </span>
                </MotionButton>
              )}
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-end gap-2 shrink-0">
          {showPatronage && (
            <div
              data-testid="merchant-patronage-pill"
              title={patronageTooltip}
              className="px-2.5 py-1 rounded-xl bg-amber-500/10 border border-amber-500/35 text-xs inline-flex items-center gap-2 leading-none"
            >
              <Crown size={12} className="text-amber-300 shrink-0" aria-hidden="true" />
              <span className="font-semibold text-amber-200 leading-snug">
                {rankLabel}
              </span>
              <span
                className="w-12 h-1.5 rounded-full bg-gray-800/90 overflow-hidden shrink-0"
                aria-hidden="true"
              >
                <span
                  className="block h-full bg-amber-400 transition-all"
                  style={{ width: `${Math.max(4, Math.min(100, Number(patronage.progress_pct || 0)))}%` }}
                />
              </span>
            </div>
          )}

          {showHaggle && (
            <MotionButton
              onClick={onHaggle}
              disabled={haggleLocked || haggleLeft <= 0 || busyKey === 'haggle' || loading}
              title={t('merchant.haggle_title_v2', 'Attempt a Charisma + Luck haggle check (5-tier outcome)')}
              className="px-2.5 py-1 rounded-xl bg-purple-500/15 hover:bg-purple-500/25 text-purple-200 border border-purple-500/45 text-xs font-semibold inline-flex items-center gap-1 disabled:opacity-45 leading-snug transition-colors cursor-pointer"
            >
              <Handshake size={12} className="text-purple-300 shrink-0" aria-hidden="true" />
              <span>
                {busyKey === 'haggle'
                  ? t('merchant.haggling', 'Haggling...')
                  : haggleLocked
                    ? t('merchant.haggle_locked_today', 'Final Offer')
                    : t('merchant.haggle', {
                        left: haggleLeft,
                        defaultValue: `Haggle (${haggleLeft}/3)`,
                      })}
              </span>
            </MotionButton>
          )}

          <CurrencyBadge amount={shop?.gold ?? 0} scenario={scenarioKey} size="sm" />

          <MotionButton
            onClick={onClose}
            aria-label={t('common.close', 'Close')}
            className="hk-icon-btn h-8 min-w-8"
          >
            <X size={18} aria-hidden="true" />
          </MotionButton>
        </div>
      </div>

      {hasEventPills && (
        <div className="flex flex-wrap items-center gap-1.5">
          {festivalDiscountPct > 0 && (
            <span
              data-testid="merchant-festival-discount-badge"
              className="text-[11px] font-semibold px-2 py-0.5 rounded-full bg-amber-500/15 text-amber-200 border border-amber-400/40 inline-flex items-center gap-1 leading-snug"
            >
              <Sparkles size={11} aria-hidden="true" />
              <span>
                {t('merchant.festival_discount_badge', {
                  pct: festivalDiscountPct,
                  defaultValue: `Festival Fair -${festivalDiscountPct}%`,
                })}
              </span>
            </span>
          )}
          {shop?.twin_moon_fair_active && (
            <span className="text-[11px] font-semibold px-2 py-0.5 rounded-full bg-amber-950/70 text-amber-200 border border-amber-600/55 leading-snug">
              {t('merchant.twin_moon_fair_badge', 'Twin-Moon Fair (-15%)')}
            </span>
          )}
          {shop?.drifting_lanterns_active && (
            <span className="text-[11px] font-semibold px-2 py-0.5 rounded-full bg-indigo-950/70 text-indigo-200 border border-indigo-600/55 leading-snug">
              {t('merchant.drifting_lanterns_badge', 'Drifting Lanterns Tide')}
            </span>
          )}
          {shop?.curio_auction_active && (
            <span className="text-[11px] font-semibold px-2 py-0.5 rounded-full bg-violet-950/70 text-violet-200 border border-violet-600/55 leading-snug">
              {t('merchant.curio_auction_badge', 'Curio Auction Active')}
            </span>
          )}
        </div>
      )}
    </div>
  );
};

export default MerchantHeader;

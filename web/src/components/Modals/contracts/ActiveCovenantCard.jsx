import { memo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Coins, Heart, MapPin, Package, ShieldAlert, Zap } from 'lucide-react';

const TIER_ROMAN = { 1: 'I', 2: 'II', 3: 'III' };

const ELEMENT_BADGE = {
  fire: 'text-orange-200 bg-orange-950/60 border-orange-500/50',
  solar: 'text-amber-200 bg-amber-950/60 border-amber-500/50',
  ice: 'text-cyan-200 bg-cyan-950/60 border-cyan-500/50',
  glacier: 'text-cyan-200 bg-cyan-950/60 border-cyan-500/50',
  electric: 'text-yellow-200 bg-yellow-950/60 border-yellow-500/50',
  voltaic: 'text-yellow-200 bg-yellow-950/60 border-yellow-500/50',
  wind: 'text-teal-200 bg-teal-950/60 border-teal-500/50',
  tempest: 'text-teal-200 bg-teal-950/60 border-teal-500/50',
  earth: 'text-amber-200 bg-amber-950/60 border-amber-600/50',
  seismic: 'text-amber-200 bg-amber-950/60 border-amber-600/50',
  water: 'text-sky-200 bg-sky-950/60 border-sky-500/50',
  bio: 'text-emerald-200 bg-emerald-950/60 border-emerald-500/50',
  verdant: 'text-emerald-200 bg-emerald-950/60 border-emerald-500/50',
  psychic: 'text-fuchsia-200 bg-fuchsia-950/60 border-fuchsia-500/50',
  holy: 'text-yellow-100 bg-amber-950/55 border-amber-400/50',
  shadow: 'text-purple-200 bg-purple-950/65 border-purple-500/55',
  abyssal: 'text-purple-200 bg-purple-950/65 border-purple-500/55',
  physical: 'text-rose-200 bg-rose-950/60 border-rose-500/50',
  kinetic: 'text-rose-200 bg-rose-950/60 border-rose-500/50',
  aether: 'text-indigo-200 bg-indigo-950/60 border-indigo-500/50',
};

const APPRAISAL_STYLES = {
  favored: 'bg-emerald-950/65 text-emerald-200 border-emerald-500/55',
  neutral: 'bg-amber-950/55 text-amber-200 border-amber-500/45',
  disdained: 'bg-rose-950/65 text-rose-200 border-rose-500/55',
};

const formatStatLocks = (statLocks, maxHpLockPct) => {
  const parts = [];
  if (maxHpLockPct && Number(maxHpLockPct) > 0) {
    parts.push(`-${Math.round(Number(maxHpLockPct) * 100)}% Max HP`);
  }
  if (statLocks && typeof statLocks === 'object') {
    for (const [stat, delta] of Object.entries(statLocks)) {
      const n = Number(delta);
      if (!Number.isNaN(n) && n !== 0) {
        parts.push(`${n > 0 ? '+' : ''}${n} ${stat.toUpperCase()}`);
      }
    }
  }
  return parts;
};

const ActiveCovenantCard = memo(function ActiveCovenantCard({
  pact,
  inCombat = false,
  processingTurn = false,
  onCommune,
  onLocateDwelling = null,
}) {
  const { t } = useTranslation();
  const titheStatus = pact.tithe_status || {};
  const hasItemAndCredits = Boolean(
    titheStatus.needs_tribute &&
      titheStatus.matching_inventory_item &&
      titheStatus.can_afford_credits
  );
  const [payMode, setPayMode] = useState(
    titheStatus.matching_inventory_item ? 'item' : 'credits'
  );
  const effectivePayMode = hasItemAndCredits
    ? payMode
    : titheStatus.matching_inventory_item
      ? 'item'
      : 'credits';

  const elemKey = String(pact.element || 'aether').toLowerCase();
  const elemCls = ELEMENT_BADGE[elemKey] || ELEMENT_BADGE.aether;
  const appCls = APPRAISAL_STYLES[pact.appraisal_state] || APPRAISAL_STYLES.neutral;
  const lockPills = formatStatLocks(pact.stat_locks, pact.max_hp_lock_pct);
  const castCosts = pact.cast_costs || {};
  const hpCost = Number(castCosts.hp_cost || 0);
  const credCost = Number(castCosts.credit_cost || 0);
  const chargesMax = Number(castCosts.charges_max ?? castCosts.daily_charges_max ?? 0);
  const chargesRem = Number(
    castCosts.charges_remaining ?? (chargesMax > 0 ? Math.max(0, chargesMax - Number(castCosts.daily_charges_used || 0)) : -1)
  );
  const isOverdraw = Boolean(castCosts.is_lethal_overdraw);
  const hasBreach = Number(pact.breach_stage || 0) > 0 || Number(pact.unpaid_blood_debt || 0) > 0;
  const xpPct =
    pact.tier >= 3
      ? 100
      : Math.min(
          100,
          Math.round((Number(pact.resonance_xp || 0) / Math.max(1, Number(pact.next_tier_xp_required || 3))) * 100)
        );

  const utilitySummary = pact.field_utility?.summary || pact.field_utility?.description || '';
  const dueInDays = titheStatus.due_in_days;
  const dueLabel = titheStatus.is_overdue
    ? t('contracts.tithe_overdue', 'Overdue')
    : dueInDays === 0
      ? t('contracts.tithe_due_today', 'Due today')
      : typeof dueInDays === 'number'
        ? t('contracts.tithe_due_in', { days: dueInDays, defaultValue: `Due in ${dueInDays}d` })
        : '';

  const blockedReason = inCombat
    ? t('contracts.commune_blocked_combat', 'Cannot commune during active combat.')
    : processingTurn
      ? t('contracts.commune_blocked_busy', 'Wait for the current turn to finish.')
      : !titheStatus.can_commune_now
        ? titheStatus.commune_blocked_reason || t('contracts.remote_blocked', 'Sanctuary or Patron dwelling required.')
        : '';
  const isDisabled = Boolean(blockedReason);
  const isNonTithe = Boolean(titheStatus.is_non_tithe && !titheStatus.needs_tribute);

  const buttonLabel = isNonTithe
    ? t('contracts.commune_only', 'Commune')
    : t('contracts.feed', 'Commune / Pay Tithe');

  return (
    <section
      className={`hk-flat-section py-3 space-y-2.5 ${hasBreach ? 'border-l-2 border-l-rose-500 pl-3' : ''}`}
      data-testid={`covenant-card-${pact.patron_id}`}
    >
      {/* Header Row */}
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="space-y-1 min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <h3 className="font-rpg font-bold text-sm text-gray-100 leading-snug">
              {pact.name}
            </h3>
            <span className="hk-chip text-[11px] font-mono text-rose-200 border-rose-500/50 bg-rose-950/60">
              {pact.tier >= 3
                ? t('contracts.max_tier', 'Tier III')
                : t('contracts.tier', { tier: TIER_ROMAN[pact.tier] || pact.tier, defaultValue: `Tier ${TIER_ROMAN[pact.tier] || pact.tier}` })}
            </span>
            <span className={`hk-chip text-[11px] font-mono uppercase ${elemCls}`}>
              {pact.element} • {pact.synergy_stat}
            </span>
            <span className={`hk-chip text-[11px] font-mono ${appCls}`}>
              {t(`contracts.appraisal.${pact.appraisal_state}`, pact.appraisal_state)}
            </span>
            {pact.bound_gear_slot && (
              <span className="hk-chip text-[11px] font-mono text-purple-200 border-purple-500/50 bg-purple-950/60">
                {t('contracts.pact_bound', 'Pact-Bound')} ({pact.bound_gear_slot})
              </span>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-xs">
            {pact.title && <span className="italic text-gray-300">{pact.title}</span>}
            {titheStatus.dwelling_location_value && onLocateDwelling && (
              <button
                type="button"
                onClick={() => onLocateDwelling(titheStatus.dwelling_location_value)}
                className="inline-flex items-center gap-1 text-xs text-rose-200 hover:text-rose-100 underline decoration-rose-500/60 underline-offset-2"
                title={t('contracts.locate_dwelling', 'Locate on World Map')}
              >
                <MapPin size={12} className="shrink-0" aria-hidden="true" />
                <span>{titheStatus.dwelling_label || t('contracts.dwelling', 'Dwelling')}</span>
              </button>
            )}
          </div>
        </div>

        {pact.tier < 3 && (
          <div className="w-28 shrink-0 space-y-1">
            <div className="flex justify-between text-[11px] font-mono tabular-nums text-gray-300">
              <span>{t('contracts.resonance_short', 'Resonance')}</span>
              <span>{pact.resonance_xp}/{pact.next_tier_xp_required}</span>
            </div>
            <div className="h-1.5 w-full rounded-full bg-gray-900/60 overflow-hidden">
              <div className="h-full bg-rose-400 rounded-full" style={{ width: `${xpPct}%` }} />
            </div>
          </div>
        )}
      </div>

      {hasBreach && (
        <div className="flex items-start gap-2 text-xs text-rose-200 leading-snug">
          <ShieldAlert size={14} className="text-rose-400 shrink-0 mt-0.5" aria-hidden="true" />
          <span>
            {t('contracts.breach_warning', 'Displeased — Settle Blood Debt within 24h or suffer Violent Severance.')}
            {pact.unpaid_blood_debt > 0 ? ` (${pact.unpaid_blood_debt} ${t('contracts.blood_debt', 'Blood Debt')})` : ''}
          </span>
        </div>
      )}

      {/* Skill & Field Utility Flat Rows */}
      <div className="space-y-1.5 text-xs">
        <div className="hk-flat-row items-start">
          <div className="min-w-0 flex-1 space-y-0.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-semibold text-gray-100">
                {pact.combat_skill?.emoji || '•'} {pact.combat_skill?.name || t('contracts.invocation', 'Invocation')}
              </span>
              <span className="flex flex-wrap items-center gap-1 font-mono text-[11px] tabular-nums">
                <span className="hk-chip text-emerald-200 border-emerald-600/50 bg-emerald-950/60">
                  {t('contracts.zero_mp', '0 MP')}
                </span>
                {hpCost > 0 && (
                  <span
                    className={`hk-chip ${
                      isOverdraw
                        ? 'text-red-100 border-red-400 bg-red-950/80 font-bold'
                        : 'text-rose-200 border-rose-600/50 bg-rose-950/60'
                    }`}
                  >
                    <Heart size={10} className="inline mr-0.5" aria-hidden="true" />
                    {hpCost} HP
                  </span>
                )}
                {credCost > 0 && (
                  <span className="hk-chip text-amber-200 border-amber-600/50 bg-amber-950/60">
                    <Coins size={10} className="inline mr-0.5" aria-hidden="true" />
                    {credCost}
                  </span>
                )}
                {chargesMax > 0 && (
                  <span className="hk-chip text-gray-200">
                    {chargesRem}/{chargesMax}
                  </span>
                )}
              </span>
            </div>
            {pact.combat_skill?.description && (
              <p className="text-xs text-gray-300 leading-snug">{pact.combat_skill.description}</p>
            )}
          </div>
        </div>

        {utilitySummary && (
          <div className="hk-flat-row items-start">
            <div className="min-w-0 flex-1 space-y-0.5">
              <span className="font-semibold text-cyan-200">
                {pact.field_utility?.name || t('contracts.passive_label', 'Field Utility')}
              </span>
              <p className="text-xs text-gray-300 leading-snug">{utilitySummary}</p>
            </div>
          </div>
        )}
      </div>

      {/* Locks, Taboo & Visual Mark */}
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-gray-300">
        {lockPills.map((lp) => (
          <span key={lp} className="hk-chip text-[11px] font-mono text-rose-200 border-rose-700/55 bg-rose-950/50">
            {lp}
          </span>
        ))}
        {pact.taboo_desc && (
          <span className="text-xs text-amber-200 leading-snug">
            <strong className="font-semibold">{t('contracts.taboo_label', 'Taboo')}:</strong> {pact.taboo_desc}
          </span>
        )}
        {pact.visual_tell && (
          <span className="text-xs text-gray-300 italic leading-snug">
            <strong className="not-italic font-semibold">{t('contracts.tell_label', 'Mark')}:</strong> {pact.visual_tell}
          </span>
        )}
      </div>

      {/* Tribute Clarity & Turn-Consuming Commune Footer */}
      <div className="border-t border-fantasy-border/35 pt-2.5 flex flex-col gap-2">
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="min-w-0 flex-1 space-y-0.5">
            {isNonTithe ? (
              <p className="text-xs text-gray-300 leading-snug">
                {titheStatus.can_gain_free_resonance_today
                  ? t('contracts.no_tithe_ready', 'No recurring tithe • Astral audience (+Resonance, 1/day)')
                  : t('contracts.no_tithe_claimed', 'No recurring tithe • Today’s Resonance claimed')}
              </p>
            ) : (
              <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-gray-200">
                <span className="font-semibold text-gray-100">
                  {titheStatus.required_label || t('contracts.tithe_label', 'Tithe')}:
                </span>
                {dueLabel && (
                  <span
                    className={`hk-chip text-[11px] font-mono ${
                      titheStatus.is_overdue
                        ? 'text-rose-100 border-rose-500 bg-rose-950/75 font-bold'
                        : dueInDays <= 1
                          ? 'text-amber-100 border-amber-500 bg-amber-950/70'
                          : 'text-gray-200'
                    }`}
                  >
                    {dueLabel}
                  </span>
                )}
                {titheStatus.matching_inventory_item ? (
                  <span className="inline-flex items-center gap-1 text-emerald-200">
                    <Package size={12} aria-hidden="true" />
                    <span>{titheStatus.matching_inventory_item.name}</span>
                  </span>
                ) : (
                  <span className="text-gray-300">
                    {titheStatus.credit_fallback_cost > 0
                      ? `${titheStatus.credit_fallback_cost} Cr`
                      : t('contracts.tithe_any_offering', 'Ritual offering')}
                    {titheStatus.cult_discount_applied ? ` (${t('contracts.cult_discount', 'Cult -50%')})` : ''}
                  </span>
                )}
              </div>
            )}

            {hasItemAndCredits && (
              <div className="flex items-center gap-1.5 pt-0.5">
                <button
                  type="button"
                  onClick={() => setPayMode('item')}
                  aria-pressed={payMode === 'item'}
                  className={`hk-chip text-[11px] ${payMode === 'item' ? 'hk-chip-accent' : 'text-gray-300'}`}
                >
                  {t('contracts.pay_item', 'Item')}
                </button>
                <button
                  type="button"
                  onClick={() => setPayMode('credits')}
                  aria-pressed={payMode === 'credits'}
                  className={`hk-chip text-[11px] ${payMode === 'credits' ? 'hk-chip-accent' : 'text-gray-300'}`}
                >
                  {t('contracts.pay_credits', { cost: titheStatus.credit_fallback_cost, defaultValue: `${titheStatus.credit_fallback_cost} Cr` })}
                </button>
              </div>
            )}

            {blockedReason && (
              <p className="text-xs text-amber-200 leading-snug" data-testid={`commune-blocked-${pact.patron_id}`}>
                {blockedReason}
              </p>
            )}
          </div>

          <button
            type="button"
            disabled={isDisabled}
            title={blockedReason || t('contracts.commune_turn_hint', 'Consumes 1 turn (15m) and opens an astral audience.')}
            onClick={() => onCommune?.(pact, effectivePayMode)}
            className="hk-btn hk-btn-primary shrink-0 disabled:opacity-45 disabled:cursor-not-allowed"
          >
            <Zap size={13} aria-hidden="true" />
            <span>{buttonLabel}</span>
            <span className="text-[11px] font-mono opacity-85">
              {t('contracts.one_turn', '1 Turn')}
            </span>
          </button>
        </div>
      </div>
    </section>
  );
});

export default ActiveCovenantCard;

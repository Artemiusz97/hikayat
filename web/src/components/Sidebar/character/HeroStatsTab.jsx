import { memo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  AlertTriangle,
  FlaskConical,
  Plus,
  RotateCcw,
  Shirt,
  Sparkles,
  Umbrella,
} from 'lucide-react';
import { formatAllocationDeltaSummary } from './CoreAttributeModals';
import {
  CONSUMABLE_BADGE_KEY_MAP,
  CONSUMABLE_SLOT_META,
  THERMAL_EFFECT_META,
  normalizeConsumableSlotKey,
  parseAndTranslateStatus,
  translateConsumableCondition,
} from './characterSheetUtils';

export const StatusEffectBadge = ({ effect }) => {
  const { t } = useTranslation();
  const { effName, displayLabel, duration, durationUnit, stacks } = parseAndTranslateStatus(effect, t);

  const lower = effName.toLowerCase();
  const isNegative = ['bleed', 'poison', 'burn', 'stun', 'prone', 'weaken', 'wound', 'curse', 'drain', 'freeze', 'misfortune', 'soaked', 'chilled', 'overheated', 'exposed'].some((k) => lower.includes(k));
  const isPositive = ['shield', 'buff', 'bless', 'haste', 'regen', 'focus', 'inspire', 'guard', 'satisfied', 'omikuji', 'fortune', 'warm', 'cooling', 'vigor', 'cozy', 'sheltered'].some((k) => lower.includes(k));

  const badgeColor = isNegative
    ? 'bg-red-950/65 text-red-200 border-red-700/65'
    : isPositive
      ? 'bg-emerald-950/65 text-emerald-200 border-emerald-700/65'
      : 'bg-amber-950/65 text-amber-200 border-amber-700/65';

  const stackLabel = stacks > 1 ? ` x${stacks}` : '';
  const tooltip = duration !== null && duration > 0
    ? `${displayLabel}${stackLabel} (${duration}${durationUnit === 'm' ? ' min' : ' turns'} remaining)`
    : `${displayLabel}${stackLabel}`;

  return (
    <span
      className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[11px] font-semibold border leading-snug ${badgeColor}`}
      title={tooltip}
    >
      <span className="w-1.5 h-1.5 rounded-full bg-current motion-safe:animate-pulse shrink-0" aria-hidden="true" />
      <span>{displayLabel}{stackLabel}</span>
      {duration !== null && duration > 0 && (
        <span className="text-[11px] font-mono font-semibold opacity-90">({duration}{durationUnit})</span>
      )}
    </span>
  );
};

const SPECIAL_STAT_ORDER = ['STR', 'PER', 'END', 'CHA', 'INT', 'AGI', 'LUK'];

const HeroStatsTab = memo(function HeroStatsTab({
  character,
  isNonCombat,
  statusList,
  comfort,
  comfortMeta,
  comfortTooltip,
  resolvedConsumableBuffs,
  pendingPoints,
  coreStatsByName,
  specialMods,
  activeBreakpoints,
  apexStat,
  allocationPreviewMap,
  charLevelNum,
  respecInfo,
  isOverCapacity,
  allocating,
  processingTurn,
  onAllocate,
  onOpenApexModal,
  onOpenRespecModal,
  onRespecAttributes,
}) {
  const { t } = useTranslation();
  const [hoveredAllocStat, setHoveredAllocStat] = useState(null);

  const ComfortIcon = comfortMeta?.Icon || null;
  const cleanedClothing = character.clothing_status
    ? String(character.clothing_status).replace(/👕/g, '').trim()
    : '';
  const hasAmbientRow =
    statusList.length > 0 ||
    Boolean(cleanedClothing) ||
    Boolean(comfort && comfortMeta && ComfortIcon);
  const hasConsumables = resolvedConsumableBuffs.length > 0;
  const showAmbientSection = hasAmbientRow || hasConsumables;

  const hoveredPreview = hoveredAllocStat ? allocationPreviewMap[hoveredAllocStat] : null;
  const hoveredPreviewLines = hoveredPreview
    ? formatAllocationDeltaSummary(hoveredPreview, isNonCombat, t)
    : [];

  const renderStatTile = (statCode) => {
    const st = coreStatsByName[statCode];
    if (!st) return null;
    const statDelta = Number(specialMods?.deltas?.[st.name] ?? 0);
    const effectiveVal =
      specialMods?.effective?.[st.name] ?? Math.max(1, Number(st.val ?? 1) + statDelta);
    const breakdownList = Array.isArray(specialMods?.breakdown?.[st.name])
      ? specialMods.breakdown[st.name]
      : [];
    const breakdownLines = breakdownList
      .filter((entry) => entry && Number(entry.delta || 0) !== 0)
      .map((entry) => {
        const srcLabel = t(`stats.modifier_source.${entry.source}`, entry.source);
        const dNum = Number(entry.delta);
        return `${srcLabel}: ${dNum > 0 ? `+${dNum}` : dNum}`;
      });
    const tileTooltip =
      statDelta !== 0
        ? [
            `${st.fullLabel}: ${st.val} -> ${effectiveVal} (${statDelta > 0 ? `+${statDelta}` : statDelta})`,
            ...breakdownLines,
          ].join(' | ')
        : `${st.fullLabel} — ${st.desc}`;

    const isApexStat = apexStat === st.name || Number(st.val || 1) >= 11;
    const effectiveTooltip = isApexStat
      ? `${tileTooltip} (${t('stats.apex_badge', 'APEX')})`
      : tileTooltip;
    const allocPreview = allocationPreviewMap[st.name] || null;
    const isApexStep = Boolean(
      allocPreview ? allocPreview.is_apex_step : Number(st.val || 1) === 10
    );
    const canAllocateThis = Boolean(
      pendingPoints > 0 &&
        Number(st.val || 1) < 11 &&
        (allocPreview
          ? allocPreview.eligible
          : isApexStep
            ? charLevelNum >= 15 && pendingPoints >= 2 && !apexStat
            : pendingPoints >= 1)
    );
    const blockedReason = allocPreview?.blocked_reason || null;
    const allocBlockedHint =
      blockedReason === 'apex_level_locked'
        ? t('stats.apex_blocked_level', 'Requires Level 15+')
        : blockedReason === 'apex_insufficient_points'
          ? t('stats.apex_blocked_points', 'Requires 2 unspent attribute points')
          : blockedReason === 'apex_already_claimed'
            ? t('stats.apex_blocked_claimed', 'Tier-11 Apex already claimed on another attribute')
            : `Add +1 to ${st.fullLabel}`;

    return (
      <div
        key={st.key}
        data-testid={`special-stat-${st.name.toLowerCase()}`}
        data-apex={isApexStat ? 'true' : undefined}
        title={effectiveTooltip}
        className={`min-w-0 rounded-lg border px-1 py-1.5 flex flex-col items-center gap-1 transition-colors ${
          isApexStat
            ? 'bg-amber-500/10 border-amber-400/70 ring-1 ring-amber-400/30'
            : 'bg-gray-500/10 border-fantasy-border/35 hover:border-fantasy-accent/55'
        }`}
      >
        <span
          className={`text-xs font-semibold uppercase tracking-wide leading-none text-center ${
            isApexStat ? 'text-amber-200' : 'text-gray-200'
          }`}
        >
          {st.label}
        </span>

        <div className="flex flex-wrap items-baseline justify-center gap-0.5 leading-none">
          <span className="font-mono tabular-nums text-base font-bold text-amber-300 leading-none">
            {st.val}
          </span>
          {statDelta !== 0 && (
            <span
              data-testid={`special-delta-${st.name.toLowerCase()}`}
              className={`font-mono tabular-nums text-[11px] font-semibold px-1 py-0.5 rounded-full border leading-none ${
                statDelta > 0
                  ? 'text-emerald-200 bg-emerald-950/65 border-emerald-600/55'
                  : 'text-rose-200 bg-rose-950/65 border-rose-600/55'
              }`}
            >
              {statDelta > 0 ? `+${statDelta}` : statDelta}
            </span>
          )}
        </div>

        {pendingPoints > 0 && Number(st.val || 1) < 11 && (
          <button
            type="button"
            aria-label={
              isApexStep
                ? `${t('stats.apex_badge', 'APEX')} ${st.fullLabel}`
                : `${t('stats.add', 'Add')} +1 ${st.fullLabel}`
            }
            onClick={() => {
              if (isApexStep) {
                onOpenApexModal(st.name);
              } else {
                onAllocate(st.name);
              }
            }}
            onMouseEnter={() => setHoveredAllocStat(st.name)}
            onMouseLeave={() => setHoveredAllocStat((cur) => (cur === st.name ? null : cur))}
            onFocus={() => setHoveredAllocStat(st.name)}
            onBlur={() => setHoveredAllocStat((cur) => (cur === st.name ? null : cur))}
            disabled={allocating !== null || !canAllocateThis}
            className={`mt-auto flex items-center justify-center gap-0.5 w-full min-h-[1.5rem] py-0.5 rounded-md text-[11px] font-semibold transition-colors disabled:opacity-45 disabled:cursor-not-allowed border ${
              isApexStep
                ? 'bg-amber-500/25 hover:bg-amber-500/40 text-amber-200 border-amber-400/65'
                : 'bg-amber-500/20 hover:bg-amber-500/35 text-amber-200 border-amber-500/45'
            }`}
            title={allocBlockedHint}
          >
            {isApexStep ? (
              <>
                <Sparkles size={11} aria-hidden="true" />
                <span>11</span>
              </>
            ) : (
              <Plus size={12} aria-hidden="true" />
            )}
          </button>
        )}
      </div>
    );
  };

  const blocked = respecInfo?.blocked_reason || null;
  const respecBlockedTooltipMap = {
    in_combat: t('stats.respec_blocked_in_combat', 'Cannot retrain attributes during combat.'),
    in_combat_sim: t('stats.respec_blocked_in_combat_sim', 'Cannot retrain attributes inside the Combat Simulation Room.'),
    in_desire_room: t('stats.respec_blocked_in_desire_room', 'Cannot retrain attributes inside the Room of Desires.'),
    not_in_safe_hub: t('stats.respec_blocked_not_safe_hub', 'Retraining is only available at a safe hub (home, clinic, shrine, dojo, or faction HQ).'),
    insufficient_gold: t('stats.respec_blocked_insufficient_gold', {
      gold: Number(respecInfo?.gold_cost || 0),
      defaultValue: `Insufficient gold (${Number(respecInfo?.gold_cost || 0)}G required).`,
    }),
  };
  const respecTooltip = blocked ? (respecBlockedTooltipMap[blocked] || blocked) : undefined;

  return (
    <div className="space-y-0">
      {isNonCombat && (
        <div className="mb-2 rounded-lg bg-cyan-950/35 border border-cyan-700/45 px-2.5 py-1.5 text-xs text-cyan-200 flex items-center gap-2">
          <Sparkles size={13} className="text-cyan-300 shrink-0" aria-hidden="true" />
          <span className="leading-snug">
            {t('stats.social_scenario_notice', 'Social / Roleplay Scenario: Attributes scale social influence and stamina.')}
          </span>
        </div>
      )}

      {/* Combined Ambient & Status Strip (hidden when empty) */}
      {showAmbientSection && (
        <section className="hk-flat-section pt-1 pb-2.5 space-y-2">
          {hasAmbientRow && (
            <div className="flex flex-wrap items-center gap-1.5 text-xs">
              {statusList.map((eff, idx) => (
                <StatusEffectBadge key={idx} effect={eff} />
              ))}

              {cleanedClothing && (
                <span className="hk-chip text-gray-100">
                  <Shirt size={12} className="text-sky-300 shrink-0" aria-hidden="true" />
                  <span>{cleanedClothing}</span>
                </span>
              )}

              {comfort && comfortMeta && ComfortIcon && (
                <div
                  data-testid="character-weather-comfort"
                  className="inline-flex flex-wrap items-center gap-1.5"
                >
                  <span
                    data-testid="character-comfort-pill"
                    title={comfortTooltip}
                    className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold leading-snug ${comfortMeta.badgeClass}`}
                  >
                    <ComfortIcon size={12} className={comfortMeta.colorClass} aria-hidden="true" />
                    <span>{comfortMeta.label}</span>
                  </span>

                  {comfort.festival_attire_active && (
                    <span
                      data-testid="character-festival-attire-pill"
                      title={t(
                        'character.festival_attire_tooltip',
                        'Festive attire grants a warm social impression bonus during active celebrations.'
                      )}
                      className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold leading-snug bg-amber-500/15 text-amber-200 border border-amber-400/35"
                    >
                      <Sparkles size={11} className="text-amber-300 shrink-0" aria-hidden="true" />
                      <span>{t('character.festival_attire_badge', 'Festival Attire')}</span>
                    </span>
                  )}

                  {comfort.umbrella_shared_with && (
                    <span
                      data-testid="character-umbrella-shared-pill"
                      title={
                        comfort.prose_summary ||
                        t('character.umbrella_shared_tooltip', {
                          name: comfort.umbrella_shared_with,
                          defaultValue: `Sharing outdoor cover with ${comfort.umbrella_shared_with}.`,
                        })
                      }
                      className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold leading-snug bg-sky-500/15 text-sky-200 border border-sky-400/35"
                    >
                      <Umbrella size={11} className="text-sky-300 shrink-0" aria-hidden="true" />
                      <span>
                        {t('character.umbrella_shared_badge', {
                          name: comfort.umbrella_shared_with,
                          defaultValue: `Sharing with ${comfort.umbrella_shared_with}`,
                        })}
                      </span>
                    </span>
                  )}
                </div>
              )}
            </div>
          )}

          {hasConsumables && (
            <div data-testid="active-consumable-buffs-section" className="space-y-1.5">
              <div className="flex items-center gap-1.5 text-xs font-semibold text-gray-300">
                <FlaskConical size={12} className="text-emerald-300 shrink-0" aria-hidden="true" />
                <span className="leading-snug break-words">
                  {t('consumables.active_buffs_title', 'Active Consumable Buffs')}
                </span>
              </div>
              <div data-testid="active-consumable-buffs-list" className="flex flex-wrap gap-1.5">
                {resolvedConsumableBuffs.map((buff, idx) => {
                  const slotKey = normalizeConsumableSlotKey(buff.slot || buff.category);
                  const slotMeta = CONSUMABLE_SLOT_META[slotKey] || CONSUMABLE_SLOT_META.elixir;
                  const SlotIcon = slotMeta.Icon;
                  const isNegative = Boolean(buff.is_negative);
                  const pillStyle = isNegative
                    ? 'bg-rose-950/55 border-rose-700/65 text-rose-100'
                    : slotMeta.pillClass;
                  const slotTextStyle = isNegative ? 'text-rose-300' : slotMeta.slotClass;

                  const remMinutes =
                    buff.remaining_minutes !== null && buff.remaining_minutes !== undefined
                      ? Number(buff.remaining_minutes)
                      : null;
                  const remTurns =
                    buff.remaining_turns !== null && buff.remaining_turns !== undefined
                      ? Number(buff.remaining_turns)
                      : null;
                  const durationText =
                    remMinutes !== null && Number.isFinite(remMinutes) && remMinutes > 0
                      ? t('consumables.remaining_minutes', {
                          minutes: remMinutes,
                          defaultValue: `${remMinutes}m`,
                        })
                      : remTurns !== null && Number.isFinite(remTurns) && remTurns > 0
                        ? t('consumables.remaining_turns', {
                            turns: remTurns,
                            defaultValue: `${remTurns}t`,
                          })
                        : null;

                  const thermalKey = String(buff.thermal_effect || '').trim().toLowerCase();
                  const thermalMeta = THERMAL_EFFECT_META[thermalKey] || null;
                  const ThermalIcon = thermalMeta?.Icon || null;

                  const rawSummaryBadges = Array.isArray(buff.summary_badges)
                    ? buff.summary_badges
                    : [];
                  const displayBadges = rawSummaryBadges
                    .map((b) => String(b || '').trim())
                    .filter((b) => {
                      if (!b) return false;
                      if (thermalMeta && b.toLowerCase() === thermalKey) return false;
                      return true;
                    })
                    .map((b) => {
                      const mappedKey = CONSUMABLE_BADGE_KEY_MAP[b.toLowerCase()];
                      return mappedKey ? t(mappedKey, b) : b;
                    });

                  return (
                    <div
                      key={`${slotKey}-${buff.name}-${idx}`}
                      data-testid={`consumable-buff-pill-${slotKey}`}
                      className={`flex flex-col gap-1 px-2.5 py-1.5 rounded-lg border text-[11px] leading-snug max-w-full min-w-0 ${pillStyle}`}
                    >
                      <div className="flex flex-wrap items-center gap-1.5">
                        <SlotIcon size={12} className={`${slotTextStyle} shrink-0`} aria-hidden="true" />
                        <span
                          data-testid={`consumable-buff-slot-${slotKey}`}
                          className={`text-[11px] font-bold uppercase tracking-wider leading-snug ${slotTextStyle}`}
                        >
                          {t(slotMeta.labelKey, slotMeta.fallback)}
                        </span>
                        <span className="font-semibold text-xs leading-snug break-words">
                          {translateConsumableCondition(buff.name, t)}
                        </span>
                        {durationText && (
                          <span
                            data-testid={`consumable-buff-duration-${slotKey}`}
                            className="font-mono tabular-nums text-[11px] px-1.5 py-0.5 rounded-full bg-gray-900/50 border border-current/25 font-semibold leading-none"
                          >
                            {durationText}
                          </span>
                        )}
                        {thermalMeta && ThermalIcon && (
                          <span
                            data-testid={`consumable-buff-thermal-${slotKey}`}
                            className={`inline-flex items-center gap-1 text-[11px] px-1.5 py-0.5 rounded-full border font-semibold leading-none ${thermalMeta.chipClass}`}
                          >
                            <ThermalIcon size={11} className="shrink-0" aria-hidden="true" />
                            <span>{t(thermalMeta.labelKey, thermalMeta.fallback)}</span>
                          </span>
                        )}
                      </div>
                      {displayBadges.length > 0 && (
                        <div className="flex flex-wrap gap-1">
                          {displayBadges.map((badgeLabel, bIdx) => (
                            <span
                              key={`${slotKey}-sb-${bIdx}`}
                              className="text-[11px] px-1.5 py-0.5 rounded-full bg-gray-900/45 border border-current/20 font-mono leading-snug break-words"
                            >
                              {badgeLabel}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </section>
      )}

      {/* Core Attributes (Compact Single-Row SPECIAL Strip, zero SLOTS tile) */}
      <section className="hk-flat-section space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-1.5 min-w-0">
            <Sparkles size={14} className="text-amber-300 shrink-0" aria-hidden="true" />
            <h3 className="text-xs font-semibold uppercase tracking-wider text-gray-100 leading-snug break-words">
              {t('stats.core_attributes', 'Core Attributes')}
            </h3>
            {pendingPoints > 0 && (
              <span
                className="hk-chip hk-chip-accent text-[11px]"
                title={
                  pendingPoints === 1
                    ? t('stats.unspent_points_one', { count: 1, defaultValue: '1 unspent point!' })
                    : t('stats.unspent_points_other', {
                        count: pendingPoints,
                        defaultValue: `${pendingPoints} unspent points!`,
                      })
                }
              >
                {t('stats.unspent_points_badge', {
                  count: pendingPoints,
                  defaultValue: `+${pendingPoints} pts`,
                })}
              </span>
            )}
          </div>
          {(onRespecAttributes || respecInfo) && (
            <button
              type="button"
              data-testid="respec-attributes-btn"
              disabled={Boolean(processingTurn || blocked)}
              title={respecTooltip}
              onClick={onOpenRespecModal}
              className="px-2 py-1 rounded-lg border border-fantasy-border/45 bg-gray-500/10 hover:bg-fantasy-accent/15 hover:border-fantasy-accent/55 text-[11px] font-semibold text-gray-200 inline-flex items-center gap-1 leading-snug transition-colors disabled:opacity-45 disabled:cursor-not-allowed shrink-0"
            >
              <RotateCcw size={11} aria-hidden="true" />
              <span>{t('stats.retrain_attributes', 'Retrain Attributes')}</span>
            </button>
          )}
        </div>

        {isOverCapacity && (
          <div
            data-testid="over-capacity-banner"
            role="alert"
            className="p-2 rounded-lg bg-rose-950/60 border border-rose-500/55 text-xs text-rose-100 flex items-start gap-1.5 leading-snug break-words"
          >
            <AlertTriangle size={13} className="text-rose-300 shrink-0 mt-0.5" aria-hidden="true" />
            <span>
              {t(
                'stats.over_capacity_banner',
                'Over Carry Capacity: Drop or store items to restore full mobility.'
              )}
            </span>
          </div>
        )}

        <div className="hk-special-strip-wrap">
          <div data-testid="core-attributes-row" className="hk-special-strip">
            {SPECIAL_STAT_ORDER.map(renderStatTile)}
          </div>
        </div>

        {hoveredAllocStat && hoveredPreviewLines.length > 0 && (
          <div
            data-testid={`allocation-delta-preview-${hoveredAllocStat.toLowerCase()}`}
            role="status"
            className="rounded-lg bg-gray-900/75 border border-amber-500/45 px-2.5 py-1.5 text-xs text-amber-100 leading-snug break-words space-y-0.5"
          >
            {hoveredPreviewLines.map((line, pIdx) => (
              <div key={pIdx}>{line}</div>
            ))}
          </div>
        )}
      </section>

      {/* Active Breakpoints */}
      {activeBreakpoints.length > 0 && (
        <section data-testid="active-breakpoints-list" className="hk-flat-section space-y-1.5">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-gray-300 leading-snug break-words">
            {t('stats.active_breakpoints', 'Active Breakpoints')}
          </h3>
          <div className="space-y-1">
            {activeBreakpoints.map((bp) => {
              const bpTitle = t(`attr.breakpoint.${bp.id}.title`, bp.title || bp.id);
              const summaryText = t(
                isNonCombat ? bp.non_combat_summary_key : bp.summary_key,
                ''
              );
              return (
                <div
                  key={bp.id}
                  data-testid={`breakpoint-pill-${bp.id}`}
                  title={summaryText}
                  className={`rounded-lg border px-2.5 py-1.5 text-xs leading-snug break-words space-y-0.5 ${
                    bp.is_apex
                      ? 'bg-amber-950/45 border-amber-400/60 text-amber-100'
                      : 'bg-gray-500/10 border-fantasy-border/30 text-gray-100'
                  }`}
                >
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="hk-chip text-[11px] font-mono bg-indigo-950/60 border border-indigo-600/45 text-indigo-200">
                      {bp.stat} {bp.tier}
                    </span>
                    <span className="font-semibold text-gray-100">{bpTitle}</span>
                  </div>
                  {summaryText && (
                    <p className="text-xs text-gray-200 leading-snug break-words">
                      {summaryText}
                    </p>
                  )}
                </div>
              );
            })}
          </div>
        </section>
      )}
    </div>
  );
});

export default HeroStatsTab;

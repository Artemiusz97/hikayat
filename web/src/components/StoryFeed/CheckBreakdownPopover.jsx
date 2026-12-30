import { useCallback, useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { motion, useReducedMotion } from 'motion/react';
import { useTranslation } from 'react-i18next';
import { Sparkles, X } from 'lucide-react';
import { useEscapeLayer } from '../../hooks/useEscapeLayer';

const POPOVER_MARGIN = 8;
const POPOVER_WIDTH = 288;

const clamp = (val, min, max) => Math.max(min, Math.min(max, val));

/**
 * Compute proportional 0-100% strip segments [Crit Fail | Fail | Pyrrhic | Success | Crit Success]
 * and exact needle placement matching skill_check.py / stealth / combat hit-chance resolution.
 */
export function computeStripSegments(data) {
  if (!data || typeof data !== 'object') {
    return {
      critFailWidth: 0,
      failWidth: 50,
      pyrrhicWidth: 0,
      successWidth: 50,
      critSuccessWidth: 0,
      needlePct: null,
    };
  }

  const cf = clamp(Number(data.crit_fail_pct) || 0, 0, 100);
  const cs = clamp(Number(data.crit_success_pct) || 0, 0, 100 - cf);
  const mid = Math.max(0, 100 - cf - cs);
  const hasChance = data.chance !== null && data.chance !== undefined && Number.isFinite(Number(data.chance));
  const cPct = hasChance ? clamp(Number(data.chance), 0, 100) : 50;

  const rawSpanNum = Number(data.pyrrhic_span);
  const hasExplicitSpan =
    data.pyrrhic_span !== null &&
    data.pyrrhic_span !== undefined &&
    Number.isFinite(rawSpanNum);
  const rawPctNum = Number(data.pyrrhic_pct);
  const pyrrhicPct =
    data.pyrrhic_pct !== null &&
    data.pyrrhic_pct !== undefined &&
    Number.isFinite(rawPctNum)
      ? Math.max(0, rawPctNum)
      : 0;

  let pyrrhicSpan = 0;
  if (hasExplicitSpan) {
    pyrrhicSpan = clamp(rawSpanNum, 0, 100);
  } else if (pyrrhicPct > 0) {
    pyrrhicSpan = mid > 0 ? clamp(pyrrhicPct / (mid / 100), 0, Math.max(0, 100 - cPct)) : 0;
  }

  const hasRoll = data.roll !== null && data.roll !== undefined && Number.isFinite(Number(data.roll));
  if (data.check_mode === 'always_pyrrhic_success' && pyrrhicSpan > 0) {
    const rollVal = hasRoll ? clamp(Number(data.roll), 0, 100) : null;
    return {
      critFailWidth: 0,
      failWidth: 0,
      pyrrhicWidth: 100,
      successWidth: 0,
      critSuccessWidth: 0,
      needlePct: rollVal !== null ? clamp(rollVal, 0.5, 99.5) : null,
    };
  }

  const clampedPyrrhicSpan = clamp(pyrrhicSpan, 0, Math.max(0, 100 - cPct));
  const successWidth = mid * (cPct / 100);
  const pyrrhicWidth = mid * (clampedPyrrhicSpan / 100);
  const failWidth = Math.max(0, mid - successWidth - pyrrhicWidth);

  if (!hasRoll) {
    return {
      critFailWidth: cf,
      failWidth,
      pyrrhicWidth,
      successWidth,
      critSuccessWidth: cs,
      needlePct: null,
    };
  }

  const rollVal = clamp(Number(data.roll), 0, 100);
  const rawTier = String(data.tier || '').toLowerCase();
  const isCritSucc = rawTier.includes('crit') && (rawTier.includes('succ') || rawTier.includes('pass'));
  const isCritFail = rawTier.includes('crit') && rawTier.includes('fail');
  const isFail = !isCritFail && rawTier.includes('fail');
  const isPyrrhic = !isCritSucc && !isCritFail && !isFail && (rawTier.includes('partial') || rawTier.includes('pyrrhic'));
  const isSucc = !isCritSucc && !isFail && !isPyrrhic && (rawTier.includes('succ') || rawTier.includes('pass'));
  const isHit = Boolean(data.is_hit_chance);

  let rawNeedle = 50;
  if (data.softened_by_luck === true) {
    rawNeedle = cf;
  } else if (isCritFail) {
    const t = isHit
      ? clamp((100 - rollVal) / 5, 0, 1)
      : cf > 0
        ? clamp(rollVal / cf, 0, 1)
        : 0.5;
    rawNeedle = t * cf;
  } else if (isCritSucc) {
    const t = isHit
      ? cs > 0
        ? clamp((cs - rollVal) / cs, 0, 1)
        : 0.5
      : cs > 0
        ? clamp((rollVal - (100 - cs)) / cs, 0, 1)
        : 0.5;
    rawNeedle = 100 - cs + t * cs;
  } else if (isFail) {
    let t = 0.5;
    if (isHit) {
      const span = 95 - cPct;
      t = span > 0 ? clamp((95 - rollVal) / span, 0, 1) : 0.5;
    } else {
      const rescaled = mid > 0 ? ((rollVal - cf) / mid) * 100 : 100;
      const failSpan = Math.max(0, 100 - cPct - clampedPyrrhicSpan);
      t = failSpan > 0 ? clamp((100 - rescaled) / failSpan, 0, 1) : 0.5;
    }
    rawNeedle = cf + t * failWidth;
  } else if (isPyrrhic) {
    const rescaled = mid > 0 ? ((rollVal - cf) / mid) * 100 : cPct;
    const t =
      clampedPyrrhicSpan > 0
        ? clamp((cPct + clampedPyrrhicSpan - rescaled) / clampedPyrrhicSpan, 0, 1)
        : 0.5;
    rawNeedle = cf + failWidth + t * pyrrhicWidth;
  } else if (isSucc || hasChance) {
    let t = 0.5;
    if (isHit) {
      const critS = Math.max(1, Math.floor(cPct / 5));
      const span = cPct - critS;
      t = span > 0 ? clamp((cPct - rollVal) / span, 0, 1) : 0.5;
    } else {
      const rescaled = mid > 0 ? ((rollVal - cf) / mid) * 100 : 0;
      t = cPct > 0 ? clamp((cPct - rescaled) / cPct, 0, 1) : 0.5;
    }
    rawNeedle = cf + failWidth + pyrrhicWidth + t * successWidth;
  }

  return {
    critFailWidth: cf,
    failWidth,
    pyrrhicWidth,
    successWidth,
    critSuccessWidth: cs,
    needlePct: clamp(rawNeedle, 0.5, 99.5),
  };
}

const SOURCE_KEY_MAP = {
  domain: ['check_breakdown.source_domain', 'Domain'],
  spirit_court: ['check_breakdown.source_spirit_court', 'Spirit Court'],
  stealth_gear: ['check_breakdown.source_stealth_gear', 'Stealth Gear'],
  cover: ['check_breakdown.source_cover', 'Cover'],
  armor_noise: ['check_breakdown.source_armor_noise', 'Armor Noise'],
  companions: ['check_breakdown.source_companions', 'Companions'],
  etiquette: ['check_breakdown.source_etiquette', 'Etiquette'],
  urgency: ['check_breakdown.source_urgency', 'Urgency'],
  creative_approach: ['check_breakdown.source_creative_approach', 'Creative Approach'],
};

const formatSignedDelta = (delta) => {
  const num = Number(delta) || 0;
  return num > 0 ? `+${num}` : String(num);
};

const CheckBreakdownPopover = ({
  breakdown = null,
  legacyCheck = null,
  theme,
  badgeContent,
  shouldAnimateSweep = false,
  showPercentages = true,
}) => {
  const { t } = useTranslation();
  const reducedMotion = useReducedMotion();
  const [open, setOpen] = useState(false);
  const [posStyle, setPosStyle] = useState({ visibility: 'hidden' });
  const triggerRef = useRef(null);
  const popoverRef = useRef(null);
  const popoverId = useId();

  const closePopover = useCallback(() => {
    setOpen(false);
  }, []);

  useEscapeLayer(
    open,
    () => {
      closePopover();
      triggerRef.current?.focus();
    },
    `check-breakdown-esc-${popoverId}`
  );

  const effectiveData = useMemo(() => {
    if (breakdown && typeof breakdown === 'object') {
      return breakdown;
    }
    if (legacyCheck && typeof legacyCheck === 'object') {
      return {
        stat: legacyCheck.stat || '',
        chance: legacyCheck.chance ?? null,
        requirement: legacyCheck.requirement ?? null,
        tier: legacyCheck.tier || '',
        tier_label: legacyCheck.tier_label || '',
        roll: legacyCheck.roll ?? null,
        crit_fail_pct: 0,
        crit_success_pct: 0,
        is_legacy: true,
      };
    }
    return null;
  }, [breakdown, legacyCheck]);

  const strip = useMemo(() => computeStripSegments(effectiveData), [effectiveData]);

  const placePopover = useCallback(() => {
    const anchor = triggerRef.current;
    if (!anchor) return;
    const vv = window.visualViewport;
    const vw = vv ? vv.width : window.innerWidth;
    const vh = vv ? vv.height : window.innerHeight;
    const r = anchor.getBoundingClientRect();
    const w = Math.min(POPOVER_WIDTH, Math.max(200, vw - POPOVER_MARGIN * 2));

    let left = r.right - w;
    left = Math.max(POPOVER_MARGIN, Math.min(left, vw - w - POPOVER_MARGIN));

    const spaceAbove = r.top - POPOVER_MARGIN * 2;
    const spaceBelow = vh - r.bottom - POPOVER_MARGIN * 2;
    const popHeight = popoverRef.current?.offsetHeight || 190;
    const showBelow = spaceBelow >= popHeight || spaceBelow >= spaceAbove;

    const nextStyle = {
      position: 'fixed',
      left,
      width: w,
      zIndex: 1300,
      visibility: 'visible',
    };
    if (showBelow) {
      nextStyle.top = Math.min(vh - popHeight - POPOVER_MARGIN, r.bottom + 6);
    } else {
      nextStyle.bottom = Math.max(POPOVER_MARGIN, vh - r.top + 6);
    }
    setPosStyle(nextStyle);
  }, []);

  useLayoutEffect(() => {
    if (!open) return undefined;
    placePopover();
    const frame = requestAnimationFrame(placePopover);
    return () => cancelAnimationFrame(frame);
  }, [open, placePopover]);

  useEffect(() => {
    if (!open) return undefined;
    const onReflow = () => placePopover();
    const onPointerDown = (e) => {
      const target = e.target;
      if (triggerRef.current?.contains(target) || popoverRef.current?.contains(target)) {
        return;
      }
      setOpen(false);
    };
    window.addEventListener('resize', onReflow);
    window.addEventListener('scroll', onReflow, true);
    document.addEventListener('pointerdown', onPointerDown, true);
    return () => {
      window.removeEventListener('resize', onReflow);
      window.removeEventListener('scroll', onReflow, true);
      document.removeEventListener('pointerdown', onPointerDown, true);
    };
  }, [open, placePopover]);

  const showRevealStrip = Boolean(shouldAnimateSweep && !reducedMotion && showPercentages && strip);

  const statName = String(effectiveData?.stat || '').toUpperCase();
  const chancePct =
    effectiveData?.chance !== null && effectiveData?.chance !== undefined
      ? Math.round(Number(effectiveData.chance))
      : null;
  const reqVal = effectiveData?.requirement;
  const baseStat = effectiveData?.base_stat;
  const effStat = effectiveData?.effective_stat;
  const bonuses = Array.isArray(effectiveData?.bonuses) ? effectiveData.bonuses : [];
  const dcModifiers = Array.isArray(effectiveData?.dc_modifiers) ? effectiveData.dc_modifiers : [];
  const luckVal = effectiveData?.luck;
  const rollVal =
    effectiveData?.roll !== null && effectiveData?.roll !== undefined
      ? Number(effectiveData.roll).toFixed(1)
      : null;
  const isLegacy = !breakdown;
  const isStealth = Boolean(effectiveData?.is_stealth);
  const isHit = Boolean(effectiveData?.is_hit_chance);
  const checkMode = effectiveData?.check_mode && effectiveData.check_mode !== 'off' ? effectiveData.check_mode : null;
  const pyrrhicDisplayPct =
    effectiveData?.pyrrhic_pct !== null &&
    effectiveData?.pyrrhic_pct !== undefined &&
    Number.isFinite(Number(effectiveData.pyrrhic_pct))
      ? Number(effectiveData.pyrrhic_pct)
      : Math.round(strip.pyrrhicWidth * 10) / 10;

  const translateSource = (src) => {
    const pair = SOURCE_KEY_MAP[String(src || '').toLowerCase()];
    return pair ? t(pair[0], pair[1]) : String(src || '');
  };

  const formulaSummary = (() => {
    if (!effectiveData) return '';
    if (isHit) {
      return `${t('check_breakdown.hit_chance_mode', 'Hit Chance')}: ${chancePct ?? 0}%`;
    }
    if (isStealth) {
      const left = effStat != null ? `AGI ${effStat}` : 'AGI';
      return reqVal > 0 ? `${left} vs DC ${reqVal}` : left;
    }
    if (baseStat != null && reqVal > 0 && statName) {
      const effSuffix = bonuses.length > 0 && effStat != null ? ` (= ${effStat})` : '';
      const modParts = bonuses.map((b) => `${formatSignedDelta(b.delta)} ${translateSource(b.source)}`).join(' ');
      return modParts
        ? `${statName} ${baseStat} ${modParts}${effSuffix} vs DC ${reqVal}`
        : `${statName} ${baseStat} vs DC ${reqVal}`;
    }
    if (statName && reqVal > 0) {
      return `${statName} vs DC ${reqVal}`;
    }
    return statName || t('check_breakdown.title', 'Skill Check Breakdown');
  })();

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        onClick={(e) => {
          e.stopPropagation();
          setOpen((prev) => !prev);
        }}
        aria-expanded={open}
        aria-controls={open ? popoverId : undefined}
        title={t('check_breakdown.inspect_hint', 'Inspect skill check breakdown')}
        className={`relative overflow-hidden inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full border text-[10px] font-mono font-bold uppercase tracking-wider shrink-0 cursor-pointer transition-all hover:brightness-110 focus:outline-none focus-visible:ring-2 focus-visible:ring-fantasy-accent ${theme.badgeClass}`}
      >
        {badgeContent}
        {showRevealStrip && (
          <span
            data-testid="roll-reveal-sweep"
            aria-hidden="true"
            className="pointer-events-none absolute inset-x-0 bottom-0 h-[3px] flex bg-black/50"
          >
            {strip.critFailWidth > 0 && (
              <span className="h-full bg-red-500" style={{ width: `${strip.critFailWidth}%` }} />
            )}
            {strip.failWidth > 0 && (
              <span className="h-full bg-rose-700/90" style={{ width: `${strip.failWidth}%` }} />
            )}
            {strip.pyrrhicWidth > 0 && (
              <span className="h-full bg-amber-500/90" style={{ width: `${strip.pyrrhicWidth}%` }} />
            )}
            {strip.successWidth > 0 && (
              <span className="h-full bg-emerald-600/90" style={{ width: `${strip.successWidth}%` }} />
            )}
            {strip.critSuccessWidth > 0 && (
              <span className="h-full bg-green-400" style={{ width: `${strip.critSuccessWidth}%` }} />
            )}
            {strip.needlePct != null && (
              <motion.span
                initial={{ left: '0%' }}
                animate={{ left: `${strip.needlePct}%` }}
                transition={{ duration: 0.55, ease: [0.22, 1, 0.36, 1] }}
                className="absolute top-[-1px] bottom-0 w-[2px] -translate-x-1/2 bg-white shadow-[0_0_6px_rgba(255,255,255,0.95)]"
              />
            )}
          </span>
        )}
      </button>

      {open &&
        typeof document !== 'undefined' &&
        createPortal(
          <div
            ref={popoverRef}
            id={popoverId}
            role="region"
            aria-label={t('check_breakdown.title', 'Skill Check Breakdown')}
            style={posStyle}
            onClick={(e) => e.stopPropagation()}
            className="hk-acrylic rounded-xl border border-fantasy-border/75 px-3.5 py-3 text-xs shadow-2xl pointer-events-auto"
          >
            {/* Header */}
            <div className="flex items-center justify-between gap-2 pb-2 mb-2 border-b border-fantasy-border/35">
              <div className="flex items-center gap-1.5 min-w-0">
                <Sparkles size={13} className="text-fantasy-accent shrink-0" />
                <span className="font-rpg font-bold text-[12px] text-gray-100 truncate">
                  {t('check_breakdown.title', 'Skill Check Breakdown')}
                </span>
              </div>
              <button
                type="button"
                onClick={closePopover}
                aria-label={t('common.close', 'Close')}
                className="hk-icon-btn h-6 min-w-6 text-gray-400 hover:text-gray-100 shrink-0"
              >
                <X size={13} />
              </button>
            </div>

            {/* Formula & Mode Badges */}
            <div className="space-y-1.5 mb-2.5">
              <div className="flex flex-wrap items-center gap-1.5">
                {isStealth && (
                  <span className="px-1.5 py-0.5 rounded bg-emerald-950/80 border border-emerald-600/50 text-[9.5px] font-bold text-emerald-200 font-mono uppercase">
                    🥷 {t('check_breakdown.stealth_mode', 'Stealth Roll')}
                  </span>
                )}
                {isHit && (
                  <span className="px-1.5 py-0.5 rounded bg-amber-950/75 border border-amber-500/50 text-[9.5px] font-bold text-amber-200 font-mono uppercase">
                    🎯 {t('check_breakdown.hit_chance_mode', 'Hit Chance')}
                  </span>
                )}
                {checkMode && (
                  <span className="px-1.5 py-0.5 rounded bg-purple-950/75 border border-purple-500/50 text-[9.5px] font-bold text-purple-200 font-mono uppercase">
                    {t('check_breakdown.debug_mode', 'Override')}: {checkMode}
                  </span>
                )}
                {effectiveData?.softened_by_luck === true && (
                  <span className="px-1.5 py-0.5 rounded bg-emerald-950/75 border border-emerald-500/50 text-[9.5px] font-bold text-emerald-200 font-mono uppercase">
                    🍀 {t('check_breakdown.softened_by_luck', 'Softened by Luck')}
                  </span>
                )}
              </div>

              <div className="font-mono text-[11px] font-semibold text-fantasy-accent break-words">
                {formulaSummary}
              </div>

              {dcModifiers.length > 0 && (
                <div className="flex flex-wrap items-center gap-1 text-[10px] font-mono text-gray-300">
                  <span className="text-gray-400">{t('check_breakdown.dc_modifiers', 'DC Shift')}:</span>
                  {dcModifiers.map((m, idx) => (
                    <span
                      key={`${m.source}-${idx}`}
                      className="px-1.5 py-0.5 rounded bg-white/5 border border-white/10"
                    >
                      {translateSource(m.source)} {formatSignedDelta(m.delta)}
                    </span>
                  ))}
                </div>
              )}

              <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] font-mono text-gray-300">
                <span>
                  {t('check_breakdown.chance', 'Success Chance')}:{' '}
                  <strong className="text-gray-100">{chancePct != null ? `${chancePct}%` : '—'}</strong>
                </span>
                {rollVal != null && (
                  <span>
                    {t('check_breakdown.roll', 'Roll')}:{' '}
                    <strong className={theme.textClass}>{rollVal}</strong>
                  </span>
                )}
              </div>

              {(luckVal != null || strip.pyrrhicWidth > 0) && (
                <div className="flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-[10.5px] font-mono text-gray-400">
                  {luckVal != null && (
                    <>
                      <span>
                        {t('check_breakdown.luck', 'Luck')}:{' '}
                        <span className="text-gray-200 font-semibold">{luckVal}</span>
                      </span>
                      <span aria-hidden="true">·</span>
                      <span className="text-emerald-300">
                        {t('check_breakdown.crit_success', 'Crit')} {effectiveData.crit_success_pct ?? 0}%
                      </span>
                      <span aria-hidden="true">·</span>
                      <span className="text-rose-300">
                        {t('check_breakdown.crit_fail', 'Fumble')} {effectiveData.crit_fail_pct ?? 0}%
                      </span>
                    </>
                  )}
                  {strip.pyrrhicWidth > 0 && (
                    <>
                      {luckVal != null && <span aria-hidden="true">·</span>}
                      <span className="text-amber-300">
                        {t('check_breakdown.pyrrhic_success', 'Pyrrhic')} {pyrrhicDisplayPct}%
                      </span>
                    </>
                  )}
                </div>
              )}
            </div>

            {/* 0-100% Probability Strip */}
            <div className="space-y-1.5">
              <div
                role="img"
                aria-label={t('check_breakdown.strip_aria', {
                  chance: chancePct ?? 0,
                  roll: rollVal ?? '—',
                  defaultValue: `0 to 100 probability strip, ${chancePct ?? 0}% success chance, roll ${rollVal ?? '—'}`,
                })}
                className="relative h-3 w-full rounded-full overflow-hidden flex border border-white/15 bg-black/40"
              >
                {strip.critFailWidth > 0 && (
                  <div
                    data-testid="strip-seg-crit-fail"
                    className="h-full bg-red-500"
                    style={{ width: `${strip.critFailWidth}%` }}
                  />
                )}
                {strip.failWidth > 0 && (
                  <div
                    data-testid="strip-seg-fail"
                    className="h-full bg-rose-800/90"
                    style={{ width: `${strip.failWidth}%` }}
                  />
                )}
                {strip.pyrrhicWidth > 0 && (
                  <div
                    data-testid="strip-seg-pyrrhic"
                    className="h-full bg-amber-500/90"
                    style={{ width: `${strip.pyrrhicWidth}%` }}
                  />
                )}
                {strip.successWidth > 0 && (
                  <div
                    data-testid="strip-seg-success"
                    className="h-full bg-emerald-700/90"
                    style={{ width: `${strip.successWidth}%` }}
                  />
                )}
                {strip.critSuccessWidth > 0 && (
                  <div
                    data-testid="strip-seg-crit-success"
                    className="h-full bg-green-400"
                    style={{ width: `${strip.critSuccessWidth}%` }}
                  />
                )}
                {strip.needlePct != null && (
                  <span
                    data-testid="check-strip-needle"
                    className="absolute top-0 bottom-0 w-[2.5px] -translate-x-1/2 bg-white shadow-[0_0_6px_rgba(255,255,255,0.95)]"
                    style={{ left: `${strip.needlePct}%` }}
                  />
                )}
              </div>

              <div className="flex flex-wrap justify-between gap-x-2 gap-y-0.5 text-[9px] font-mono text-gray-400">
                <span className="text-red-300">
                  {t('check_breakdown.crit_fail', 'Crit Fail')}
                </span>
                <span className="text-rose-300">
                  {t('check_breakdown.fail', 'Fail')}
                </span>
                {strip.pyrrhicWidth > 0 && (
                  <span className="text-amber-300">
                    {t('check_breakdown.pyrrhic_success', 'Pyrrhic')}
                  </span>
                )}
                <span className="text-emerald-300">
                  {t('check_breakdown.success', 'Success')}
                </span>
                <span className="text-green-300">
                  {t('check_breakdown.crit_success', 'Crit')}
                </span>
              </div>
            </div>

            {isLegacy && (
              <p className="mt-2 pt-2 border-t border-fantasy-border/25 text-[10px] text-gray-400 italic">
                {t('check_breakdown.legacy_notice', 'Legacy turn — detailed modifier breakdown unavailable.')}
              </p>
            )}
          </div>,
          document.body
        )}
    </>
  );
};

export default CheckBreakdownPopover;

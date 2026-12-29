import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';
import { getEdgeHintMeta } from './choiceHelpers';

const POPOVER_MARGIN = 8;
const POPOVER_WIDTH = 228;

export const getOddsBadgeClass = (pct) => {
  if (pct > 70) {
    return 'text-emerald-300 bg-emerald-950/60 border-emerald-700/50';
  }
  if (pct < 40) {
    return 'text-rose-300 bg-rose-950/60 border-rose-700/50';
  }
  return 'text-amber-300 bg-amber-950/60 border-amber-700/50';
};

export const getOddsCapsuleTheme = (pct) => {
  if (pct > 70) {
    return {
      outerBorder: 'border-emerald-600/50',
      bottomBand: 'bg-emerald-950/70 text-emerald-300 border-emerald-700/45',
    };
  }
  if (pct < 40) {
    return {
      outerBorder: 'border-rose-600/50',
      bottomBand: 'bg-rose-950/70 text-rose-300 border-rose-700/45',
    };
  }
  return {
    outerBorder: 'border-amber-600/50',
    bottomBand: 'bg-amber-950/70 text-amber-300 border-amber-700/45',
  };
};

const OddsBreakdownBadge = ({
  pct,
  oddsBreakdown = null,
  children = null,
  className = '',
  ...restProps
}) => {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const [posStyle, setPosStyle] = useState({ visibility: 'hidden' });
  const anchorRef = useRef(null);
  const tooltipRef = useRef(null);
  const closeTimerRef = useRef(null);
  const tooltipId = useId();

  const clearCloseTimer = useCallback(() => {
    if (closeTimerRef.current) {
      clearTimeout(closeTimerRef.current);
      closeTimerRef.current = null;
    }
  }, []);

  const scheduleClose = useCallback(() => {
    clearCloseTimer();
    closeTimerRef.current = setTimeout(() => {
      setOpen(false);
    }, 90);
  }, [clearCloseTimer]);

  const openImmediately = useCallback(() => {
    clearCloseTimer();
    setOpen(true);
  }, [clearCloseTimer]);

  const placePopover = useCallback(() => {
    const anchor = anchorRef.current;
    if (!anchor) return;
    const vv = window.visualViewport;
    const vw = vv ? vv.width : window.innerWidth;
    const vh = vv ? vv.height : window.innerHeight;
    const r = anchor.getBoundingClientRect();
    const w = Math.min(POPOVER_WIDTH, Math.max(160, vw - POPOVER_MARGIN * 2));

    let left = r.right - w;
    left = Math.max(POPOVER_MARGIN, Math.min(left, vw - w - POPOVER_MARGIN));

    const spaceAbove = r.top - POPOVER_MARGIN * 2;
    const spaceBelow = vh - r.bottom - POPOVER_MARGIN * 2;
    const tipHeight = tooltipRef.current?.offsetHeight || 112;
    const showAbove = spaceAbove >= tipHeight || spaceAbove >= spaceBelow;

    const nextStyle = {
      position: 'fixed',
      left,
      width: w,
      zIndex: 1200,
      visibility: 'visible',
    };
    if (showAbove) {
      nextStyle.bottom = Math.max(POPOVER_MARGIN, vh - r.top + 6);
    } else {
      nextStyle.top = Math.min(vh - tipHeight - POPOVER_MARGIN, r.bottom + 6);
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
    const onKeyDown = (e) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        e.stopPropagation();
        setOpen(false);
      }
    };
    window.addEventListener('resize', onReflow);
    window.addEventListener('scroll', onReflow, true);
    window.addEventListener('keydown', onKeyDown, true);
    return () => {
      window.removeEventListener('resize', onReflow);
      window.removeEventListener('scroll', onReflow, true);
      window.removeEventListener('keydown', onKeyDown, true);
    };
  }, [open, placePopover]);

  useEffect(() => () => clearCloseTimer(), [clearCloseTimer]);

  const hasChildren = children !== null && children !== undefined;
  const content = hasChildren ? children : `${pct}%`;
  const triggerCls = hasChildren
    ? className
    : `px-1.5 py-0.5 rounded border font-mono text-[9.5px] md:text-[0.765rem] font-bold ${getOddsBadgeClass(pct)}${className ? ` ${className}` : ''}`;

  if (!oddsBreakdown || typeof oddsBreakdown !== 'object') {
    return (
      <span className={triggerCls} {...restProps}>
        {content}
      </span>
    );
  }

  const statName = String(oddsBreakdown.stat || '').toUpperCase();
  const statValue = oddsBreakdown.stat_value ?? 0;
  const baseStat = oddsBreakdown.base_stat ?? statValue;
  const requirement = oddsBreakdown.requirement ?? 0;
  const chancePct = oddsBreakdown.chance ?? pct;
  const critSucc = oddsBreakdown.crit_success_pct ?? 0;
  const critFail = oddsBreakdown.crit_fail_pct ?? 0;
  const isStealth = Boolean(oddsBreakdown.is_stealth);
  const isHitChance = Boolean(oddsBreakdown.is_hit_chance);
  const bonuses = Array.isArray(oddsBreakdown.bonuses)
    ? oddsBreakdown.bonuses.filter((b) => b && Number(b.delta || 0) !== 0)
    : [];
  const edgeHintMeta = getEdgeHintMeta(oddsBreakdown.edge_hint, t);

  return (
    <>
      <span
        ref={anchorRef}
        tabIndex={0}
        aria-describedby={open ? tooltipId : undefined}
        onMouseEnter={openImmediately}
        onMouseLeave={scheduleClose}
        onFocus={openImmediately}
        onBlur={scheduleClose}
        className={`${triggerCls} cursor-help focus:outline-none focus-visible:ring-1 focus-visible:ring-fantasy-accent`}
        {...restProps}
      >
        {content}
      </span>

      {open &&
        typeof document !== 'undefined' &&
        createPortal(
          <div
            ref={tooltipRef}
            id={tooltipId}
            role="tooltip"
            style={posStyle}
            onMouseEnter={openImmediately}
            onMouseLeave={scheduleClose}
            className="hk-acrylic rounded-xl border border-fantasy-border/70 px-3 py-2.5 text-[11px] shadow-2xl pointer-events-auto"
          >
            <div className="flex items-center justify-between gap-2 pb-1.5 mb-1.5 border-b border-fantasy-border/35">
              <span className="font-mono font-bold text-fantasy-accent">
                {isHitChance
                  ? t('odds.stat_hit_chance', {
                      stat: statName,
                      val: statValue,
                      defaultValue: `${statName} ${statValue} • Hit Chance`,
                    })
                  : t('odds.stat_vs_dc', {
                      stat: statName,
                      val: statValue,
                      dc: requirement,
                      defaultValue: `${statName} ${statValue} vs DC ${requirement}`,
                    })}
              </span>
              {isStealth && (
                <span className="px-1.5 py-0.5 rounded bg-emerald-950/80 border border-emerald-600/50 text-[9.5px] font-bold text-emerald-200">
                  🥷 {t('odds.stealth_roll', 'Stealth')}
                </span>
              )}
            </div>

            {edgeHintMeta && (
              <div
                data-testid="odds-edge-hint"
                className={`mb-1.5 px-2 py-1 rounded-md border text-[10px] font-medium flex items-center gap-1.5 leading-snug ${edgeHintMeta.className}`}
              >
                <span aria-hidden="true">{edgeHintMeta.icon}</span>
                <span>{edgeHintMeta.tooltip}</span>
              </div>
            )}

            {bonuses.length > 0 && (
              <div
                data-testid="odds-modifier-breakdown"
                className="space-y-0.5 pb-1.5 mb-1.5 border-b border-fantasy-border/35 font-mono text-[10.5px]"
              >
                <div className="flex items-center justify-between text-gray-300">
                  <span>{t('odds.base_stat', { stat: statName, defaultValue: `Base ${statName}` })}</span>
                  <span className="font-semibold">{baseStat}</span>
                </div>
                {bonuses.map((entry, idx) => {
                  const deltaNum = Number(entry.delta || 0);
                  const srcKey = String(entry.source || '').trim();
                  const srcLabel = t(`stats.modifier_source.${srcKey}`, entry.label || srcKey);
                  return (
                    <div key={`${srcKey}-${idx}`} className="flex items-center justify-between text-gray-300">
                      <span className="text-gray-400">{srcLabel}</span>
                      <span className={`font-bold ${deltaNum > 0 ? 'text-emerald-300' : 'text-rose-300'}`}>
                        {deltaNum > 0 ? `+${deltaNum}` : deltaNum}
                      </span>
                    </div>
                  );
                })}
              </div>
            )}

            <div className="space-y-1 font-mono">
              <div className="flex items-center justify-between text-gray-200">
                <span>{t('odds.success_chance', 'Success')}</span>
                <span className="font-bold">{chancePct}%</span>
              </div>
              <div className="flex items-center justify-between text-emerald-300">
                <span>{t('odds.crit_success', 'Crit Success')}</span>
                <span className="font-bold">{critSucc}%</span>
              </div>
              <div className="flex items-center justify-between text-rose-300">
                <span>{t('odds.crit_fail', 'Crit Fail')}</span>
                <span className="font-bold">{critFail}%</span>
              </div>
            </div>
          </div>,
          document.body
        )}
    </>
  );
};

export default OddsBreakdownBadge;

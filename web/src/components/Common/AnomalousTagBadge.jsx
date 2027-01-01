import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';
import { isTopEscapeLayer, registerEscapeLayer } from './MotionPrimitives';

const POPOVER_MARGIN = 8;
const POPOVER_WIDTH = 264;

const normalizeTagKind = (rawTag) => {
  const clean = String(rawTag || '').trim().toLowerCase();
  if (clean === 'special_agent' || clean === 'awakened') return 'awakened';
  if (clean === 'civilian' || clean === 'unawakened') return 'unawakened';
  if (clean === 'folklore_local') return 'spirit_resident';
  return '';
};

const AnomalousTagBadge = ({
  tag,
  tier = null,
  className = '',
  testId = undefined,
  showTooltip = true,
  t: tProp = null,
}) => {
  const { t: i18nT } = useTranslation();
  const t = typeof tProp === 'function' ? tProp : i18nT;

  const [open, setOpen] = useState(false);
  const [posStyle, setPosStyle] = useState({ visibility: 'hidden' });
  const anchorRef = useRef(null);
  const tooltipRef = useRef(null);
  const tooltipId = useId();

  const kind = normalizeTagKind(tag);

  const placeTooltip = useCallback(() => {
    const anchor = anchorRef.current;
    if (!anchor) return;
    const vv = window.visualViewport;
    const vw = vv ? vv.width : window.innerWidth;
    const vh = vv ? vv.height : window.innerHeight;
    const r = anchor.getBoundingClientRect();
    const w = Math.min(POPOVER_WIDTH, Math.max(180, vw - POPOVER_MARGIN * 2));

    let left = r.left;
    left = Math.max(POPOVER_MARGIN, Math.min(left, vw - w - POPOVER_MARGIN));

    const spaceAbove = r.top - POPOVER_MARGIN * 2;
    const spaceBelow = vh - r.bottom - POPOVER_MARGIN * 2;
    const tipHeight = tooltipRef.current?.offsetHeight || 110;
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
    if (!open || !showTooltip) return undefined;
    placeTooltip();
    const frame = requestAnimationFrame(placeTooltip);
    return () => cancelAnimationFrame(frame);
  }, [open, showTooltip, placeTooltip]);

  useEffect(() => {
    if (!open || !showTooltip) return undefined;
    const token = Symbol('anomalous-tag-badge');
    const unregister = registerEscapeLayer(token);
    const onReflow = () => placeTooltip();
    const onKeyDown = (e) => {
      if (e.key === 'Escape' && !e.defaultPrevented && isTopEscapeLayer(token)) {
        e.preventDefault();
        e.stopPropagation();
        setOpen(false);
      }
    };
    window.addEventListener('resize', onReflow);
    window.addEventListener('scroll', onReflow, true);
    window.addEventListener('keydown', onKeyDown, true);
    return () => {
      unregister();
      window.removeEventListener('resize', onReflow);
      window.removeEventListener('scroll', onReflow, true);
      window.removeEventListener('keydown', onKeyDown, true);
    };
  }, [open, showTooltip, placeTooltip]);

  if (!kind) return null;

  const isAwakened = kind === 'awakened';
  const isUnawakened = kind === 'unawakened';
  const isSpirit = kind === 'spirit_resident';

  const defaultTestId = isAwakened
    ? 'awakened-tag-badge'
    : isUnawakened
      ? 'unawakened-tag-badge'
      : 'spirit-resident-tag-badge';

  const badgeLabel = isAwakened
    ? tier
      ? t('contacts.awakened_tier_badge', {
          tier,
          defaultValue: `Awakened · T${tier}`,
        })
      : t('codex.special_agent', 'Awakened')
    : isUnawakened
      ? t('codex.civilian', 'Unawakened')
      : t('codex.spirit_resident_tag', 'Spirit Resident');

  const badgeTone = isAwakened
    ? 'bg-cyan-950/70 text-cyan-200 border-cyan-700/50 font-semibold'
    : isUnawakened
      ? 'bg-slate-900/80 text-gray-200 border-slate-600/60 font-semibold'
      : 'bg-amber-950/70 text-amber-200 border-amber-700/50 font-semibold';

  const icon = isAwakened ? '⚡ ' : isSpirit ? '⛩️ ' : '';

  return (
    <>
      <span
        ref={anchorRef}
        data-testid={testId || defaultTestId}
        tabIndex={showTooltip ? 0 : undefined}
        aria-describedby={open && showTooltip ? tooltipId : undefined}
        onMouseEnter={showTooltip ? () => setOpen(true) : undefined}
        onMouseLeave={showTooltip ? () => setOpen(false) : undefined}
        onFocus={showTooltip ? () => setOpen(true) : undefined}
        onBlur={showTooltip ? () => setOpen(false) : undefined}
        className={`inline-flex items-center gap-0.5 text-[11px] px-2 py-0.5 rounded-full border leading-none shrink-0 ${
          showTooltip ? 'cursor-help focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-fantasy-accent' : ''
        } ${badgeTone}${className ? ` ${className}` : ''}`}
      >
        {icon}
        {badgeLabel}
      </span>

      {open &&
        showTooltip &&
        typeof document !== 'undefined' &&
        createPortal(
          <div
            ref={tooltipRef}
            id={tooltipId}
            role="tooltip"
            style={posStyle}
            className="hk-popover hk-acrylic pointer-events-none rounded-lg border border-fantasy-border/70 p-2.5 text-xs text-gray-200 leading-snug shadow-xl space-y-1.5"
          >
            {isAwakened && (
              <>
                <div className="font-semibold text-cyan-200">
                  ⚡ {t('codex.special_agent', 'Awakened')}
                </div>
                <p className="text-gray-200">
                  {t(
                    'codex.awakened_tooltip_desc',
                    'Rare individual with innate Resonance abilities who can fight anomalies—whether an agency operative, freelancer, civilian, or criminal.'
                  )}
                </p>
              </>
            )}

            {isUnawakened && (
              <>
                <div className="font-semibold text-gray-100">
                  {t('codex.unawakened_tag', 'Unawakened')}
                </div>
                <p className="text-gray-200">
                  {t(
                    'codex.unawakened_tooltip_desc',
                    'Ordinary person without innate abilities. Uses standard physical HP with MP disabled (0 MP).'
                  )}
                </p>
                <ul className="space-y-0.5 text-[11px] text-gray-300 border-t border-fantasy-border/40 pt-1">
                  <li>
                    •{' '}
                    {t(
                      'codex.unawakened_tooltip_offense',
                      'Mundane weapons vs. Anomalies: -50% DMG · Cannot harm Incorporeal (anomalous/elemental gear bypasses).'
                    )}
                  </li>
                  <li>
                    •{' '}
                    {t(
                      'codex.unawakened_tooltip_defense',
                      'Takes +50% DMG from Anomalies.'
                    )}
                  </li>
                  <li>
                    •{' '}
                    {t(
                      'codex.unawakened_tooltip_party',
                      'Eligible as a Contact; cannot join your field party.'
                    )}
                  </li>
                </ul>
              </>
            )}

            {isSpirit && (
              <>
                <div className="font-semibold text-amber-200">
                  ⛩️ {t('codex.spirit_resident_tag', 'Spirit Resident')}
                </div>
                <p className="text-gray-200">
                  {t(
                    'codex.spirit_resident_note',
                    'Spirit-realm resident. Eligible as a Contact, but cannot be recruited into your field party.'
                  )}
                </p>
              </>
            )}
          </div>,
          document.body
        )}
    </>
  );
};

export default AnomalousTagBadge;

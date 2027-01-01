import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { X } from 'lucide-react';
import { useEscapeLayer } from '../../../hooks/useEscapeLayer';

export const ATLAS_FEATURE_ICON_KEYS = [
  'shop',
  'hq',
  'board',
  'transit',
  'home',
  'patron',
  'discreet',
  'private',
  'restricted',
  'alcove',
  'unit',
];

export const ATLAS_LEGEND_KEYS = [
  ...ATLAS_FEATURE_ICON_KEYS,
  'memory',
  'npc_summary',
];

const ATLAS_ICON_SPECS = {
  shop: {
    icon: '🛍️',
    legendGlyph: '🛍️',
    labelKey: 'atlas.legend_shop_label',
    labelFallback: 'Shop',
    descKey: 'atlas.legend_shop_desc',
    descFallback: 'Merchant, kiosk, or quartermaster services available here.',
    chipCls: 'bg-purple-950/50 text-purple-200 border-purple-700/55 hover:border-purple-400/75',
  },
  hq: {
    icon: '🏛️',
    legendGlyph: '🏛️',
    labelKey: 'atlas.legend_hq_label',
    labelFallback: 'Faction HQ',
    descKey: 'atlas.legend_hq_desc',
    descFallback: 'Club, guild, or faction headquarters room.',
    chipCls: 'bg-blue-950/50 text-blue-200 border-blue-700/55 hover:border-blue-400/75',
  },
  board: {
    icon: '📋',
    legendGlyph: '📋',
    labelKey: 'atlas.legend_board_label',
    labelFallback: 'Notice Board',
    descKey: 'atlas.legend_board_desc',
    descFallback: 'Bounties, leads, or dispatch postings available here.',
    chipCls: 'bg-amber-950/50 text-amber-200 border-amber-700/55 hover:border-amber-400/75',
  },
  transit: {
    icon: '🚀',
    legendGlyph: '🚀',
    labelKey: 'atlas.legend_transit_label',
    labelFallback: 'Transit Hub',
    descKey: 'atlas.legend_transit_desc',
    descFallback: 'Fast-transit connection or gateway endpoint.',
    chipCls: 'bg-cyan-950/50 text-cyan-200 border-cyan-700/55 hover:border-cyan-400/75',
  },
  home: {
    icon: '🏠',
    legendGlyph: '🏠',
    labelKey: 'atlas.legend_home_label',
    labelFallback: 'Home / Quarters',
    descKey: 'atlas.legend_home_desc',
    descFallback: 'Owned residence, starter quarters, or residential space.',
    chipCls: 'bg-emerald-950/50 text-emerald-200 border-emerald-700/55 hover:border-emerald-400/75',
  },
  patron: {
    icon: '🩸',
    legendGlyph: '🩸',
    labelKey: 'atlas.legend_patron_label',
    labelFallback: 'Entity Dwelling',
    descKey: 'atlas.legend_patron_desc',
    descFallback: 'Isolated threshold or containment chamber housing an Entity Patron.',
    chipCls: 'bg-rose-950/65 text-rose-200 border-rose-500/70 hover:border-rose-400/85',
  },
  discreet: {
    icon: '🤫',
    legendGlyph: '🤫',
    labelKey: 'atlas.legend_discreet_label',
    labelFallback: 'Discreet',
    descKey: 'atlas.legend_discreet_desc',
    descFallback: 'Shielded from casual sightlines for private conversations or quiet moments.',
    chipCls: 'bg-violet-950/55 text-violet-200 border-violet-600/60 hover:border-violet-400/80',
  },
  private: {
    icon: '🔒',
    legendGlyph: '🔒',
    labelKey: 'atlas.legend_private_label',
    labelFallback: 'Private',
    descKey: 'atlas.legend_private_desc',
    descFallback: 'Closed or restricted-privacy interior space.',
    chipCls: 'bg-purple-950/60 text-purple-200 border-purple-600/60 hover:border-purple-400/80',
  },
  restricted: {
    icon: '⛔',
    legendGlyph: '⛔',
    labelKey: 'atlas.legend_restricted_label',
    labelFallback: 'Restricted',
    descKey: 'atlas.legend_restricted_desc',
    descFallback: 'Access limited by clearance, membership, or security rules.',
    chipCls: 'bg-orange-950/60 text-orange-200 border-orange-600/60 hover:border-orange-400/80',
  },
  alcove: {
    icon: '◌',
    legendGlyph: '◌',
    labelKey: 'atlas.legend_alcove_label',
    labelFallback: 'Open Alcove',
    descKey: 'atlas.legend_alcove_desc',
    descFallback: 'Unenclosed discreet nook inside a parent room; sound may still carry.',
    chipCls: 'bg-violet-950/45 text-violet-200 border-dashed border-violet-500/70 hover:border-violet-300',
  },
  unit: {
    icon: '🚪',
    legendGlyph: '🚪',
    labelKey: 'atlas.legend_unit_label',
    labelFallback: 'Unit / Wing',
    descKey: 'atlas.legend_unit_desc',
    descFallback: 'Multi-room container with its own entrance threshold and interior spaces.',
    chipCls: 'bg-sky-950/50 text-sky-200 border-sky-700/60 hover:border-sky-400/80',
  },
  memory: {
    icon: '💭',
    legendGlyph: '💭',
    labelKey: 'atlas.legend_memory_label',
    labelFallback: 'Memory',
    descKey: 'atlas.legend_memory_desc',
    descFallback: 'Persistent residue of notable events that happened here.',
    chipCls: 'bg-fuchsia-950/45 text-fuchsia-200 border-fuchsia-700/55 hover:border-fuchsia-400/75',
  },
  npc_summary: {
    icon: '👤',
    legendGlyph: '👤 N',
    labelKey: 'atlas.legend_npc_summary_label',
    labelFallback: 'Known Present',
    descKey: 'atlas.legend_npc_summary_desc',
    descFallback: 'Count of known characters currently at this location or visible inside.',
    chipCls: 'bg-white/[0.07] text-gray-100 border-fantasy-border/50 hover:border-fantasy-accent/65',
  },
};

export function getAtlasIconMeta(key, t) {
  const spec = ATLAS_ICON_SPECS[key] || ATLAS_ICON_SPECS.unit;
  return {
    key,
    icon: spec.icon,
    legendGlyph: spec.legendGlyph,
    label: t ? t(spec.labelKey, spec.labelFallback) : spec.labelFallback,
    description: t ? t(spec.descKey, spec.descFallback) : spec.descFallback,
    chipCls: spec.chipCls,
  };
}

const WorldMapIconTooltip = ({
  id,
  icon,
  label = null,
  ariaLabel,
  title,
  description,
  children = null,
  className = '',
  popoverClassName = '',
  activeTooltip,
  onOpen,
  onClose,
  stopPropagation = true,
  placement = 'bottom',
  align = 'start',
}) => {
  const { t } = useTranslation();
  const autoId = useId();
  const chipId = id || autoId;
  const popoverId = `${chipId}-popover`;
  const containerRef = useRef(null);
  const triggerRef = useRef(null);
  const popoverRef = useRef(null);
  const [internalOpen, setInternalOpen] = useState(false);
  const [isPinned, setIsPinned] = useState(false);
  const [popoverStyle, setPopoverStyle] = useState(null);

  const isControlled = activeTooltip !== undefined;
  const isOpen = isControlled
    ? activeTooltip === true || activeTooltip?.id === chipId
    : internalOpen;

  // Clear local pin if another tooltip replaces this one in controlled mode
  useEffect(() => {
    if (!isOpen && isPinned) {
      setIsPinned(false);
    }
  }, [isOpen, isPinned]);

  const showPopover = useCallback(() => {
    if (isControlled) {
      onOpen?.({ id: chipId, title: title || ariaLabel || '', description });
    } else {
      setInternalOpen(true);
    }
  }, [isControlled, onOpen, chipId, title, ariaLabel, description]);

  const dismissPopover = useCallback(() => {
    setIsPinned(false);
    if (isControlled) {
      onClose?.();
    } else {
      setInternalOpen(false);
    }
  }, [isControlled, onClose]);

  useEscapeLayer(isOpen, dismissPopover, 'world-map-icon-tooltip');

  useEffect(() => {
    if (!isOpen) return undefined;
    const onOutsidePointerDown = (e) => {
      if (containerRef.current && !containerRef.current.contains(e.target)) {
        dismissPopover();
      }
    };
    document.addEventListener('pointerdown', onOutsidePointerDown, true);
    return () => {
      document.removeEventListener('pointerdown', onOutsidePointerDown, true);
    };
  }, [isOpen, dismissPopover]);

  const recomputePopoverPosition = useCallback(() => {
    const triggerEl = triggerRef.current;
    if (!triggerEl || typeof window === 'undefined') {
      setPopoverStyle(null);
      return;
    }
    const tRect = triggerEl.getBoundingClientRect();
    const vw = window.innerWidth || document.documentElement?.clientWidth || 0;
    if (
      vw <= 0 ||
      (tRect.width === 0 && tRect.height === 0 && tRect.left === 0 && tRect.right === 0)
    ) {
      setPopoverStyle(null);
      return;
    }

    const pad = 8;
    let minLeft = pad;
    let maxRight = vw - pad;
    let parent = triggerEl.parentElement;
    while (parent && parent !== document.body && parent !== document.documentElement) {
      const style = window.getComputedStyle?.(parent);
      if (style && /(auto|scroll|hidden|clip)/.test(`${style.overflowX} ${style.overflowY}`)) {
        const pRect = parent.getBoundingClientRect();
        if (pRect.width > 0) {
          minLeft = Math.max(minLeft, pRect.left + pad);
          maxRight = Math.min(maxRight, pRect.right - pad);
        }
      }
      parent = parent.parentElement;
    }

    const maxPopWidth = Math.max(0, maxRight - minLeft);
    const measuredPopWidth = popoverRef.current?.getBoundingClientRect?.().width || 0;
    const fallbackWidth = Math.min(256, Math.max(0, vw - 32));
    const popWidth = Math.min(
      measuredPopWidth > 0 ? measuredPopWidth : fallbackWidth,
      maxPopWidth > 0 ? maxPopWidth : fallbackWidth
    );

    let desiredLeft = align === 'end' ? tRect.right - popWidth : tRect.left;
    if (desiredLeft + popWidth > maxRight) desiredLeft = maxRight - popWidth;
    if (desiredLeft < minLeft) desiredLeft = minLeft;

    setPopoverStyle({
      left: `${Math.round(desiredLeft - tRect.left)}px`,
      right: 'auto',
      maxWidth: maxPopWidth > 0 ? `${Math.floor(maxPopWidth)}px` : undefined,
    });
  }, [align]);

  useLayoutEffect(() => {
    if (!isOpen) {
      setPopoverStyle(null);
      return undefined;
    }
    recomputePopoverPosition();
    window.addEventListener('resize', recomputePopoverPosition);
    window.addEventListener('scroll', recomputePopoverPosition, true);
    return () => {
      window.removeEventListener('resize', recomputePopoverPosition);
      window.removeEventListener('scroll', recomputePopoverPosition, true);
    };
  }, [isOpen, recomputePopoverPosition]);

  const handleClick = (e) => {
    if (stopPropagation) {
      e.stopPropagation();
    }
    if (isOpen && isPinned) {
      dismissPopover();
      return;
    }
    setIsPinned(true);
    showPopover();
  };

  const handleMouseEnter = () => {
    if (!isOpen) {
      showPopover();
    }
  };

  const handleMouseLeave = () => {
    if (!isPinned && isOpen) {
      dismissPopover();
    }
  };

  const handleFocus = () => {
    if (!isOpen) {
      showPopover();
    }
  };

  const handleBlur = (e) => {
    if (isPinned) return;
    if (e.relatedTarget && containerRef.current?.contains(e.relatedTarget)) {
      return;
    }
    if (isOpen) {
      dismissPopover();
    }
  };

  const placementCls = placement === 'top' ? 'bottom-full mb-1.5' : 'top-full mt-1.5';
  const alignCls = align === 'end' ? 'right-0' : 'left-0';
  const accessibleName = ariaLabel || title || (typeof label === 'string' ? label : '');

  return (
    <span
      ref={containerRef}
      className="relative inline-flex items-center align-middle shrink-0"
      onMouseEnter={handleMouseEnter}
      onMouseLeave={handleMouseLeave}
    >
      <button
        ref={triggerRef}
        type="button"
        aria-label={accessibleName}
        aria-expanded={isOpen}
        aria-controls={isOpen ? popoverId : undefined}
        onClick={handleClick}
        onFocus={handleFocus}
        onBlur={handleBlur}
        className={`inline-flex items-center justify-center gap-1 rounded-md border text-[11px] leading-none px-1.5 py-1 min-h-[24px] min-w-[24px] transition-colors cursor-pointer focus:outline-none focus-visible:ring-1 focus-visible:ring-fantasy-accent ${
          className || 'bg-white/[0.06] text-gray-200 border-fantasy-border/50 hover:border-fantasy-accent/70'
        }`}
      >
        <span aria-hidden="true" className="leading-none">
          {icon}
        </span>
        {label !== null && label !== undefined && label !== '' && (
          <span className="font-semibold tabular-nums leading-none">{label}</span>
        )}
      </button>

      {isOpen && (
        <div
          ref={popoverRef}
          id={popoverId}
          role="tooltip"
          style={popoverStyle || undefined}
          onClick={(e) => {
            if (stopPropagation) e.stopPropagation();
          }}
          className={`hk-popover hk-card absolute ${placementCls} ${popoverStyle ? '' : alignCls} z-50 w-56 sm:w-64 max-w-[calc(100vw-2rem)] p-2.5 shadow-xl border border-fantasy-accent/55 rounded-lg text-left space-y-1 ${popoverClassName}`}
        >
          <div className="flex items-start justify-between gap-2 min-w-0">
            <div className="flex items-center gap-1.5 min-w-0">
              <span aria-hidden="true" className="text-sm leading-none shrink-0">
                {icon}
              </span>
              <span className="text-xs font-semibold text-gray-100 leading-snug break-words min-w-0">
                {title || accessibleName}
              </span>
            </div>
            <button
              type="button"
              onClick={(e) => {
                if (stopPropagation) e.stopPropagation();
                dismissPopover();
              }}
              aria-label={t('common.close', 'Close')}
              className="hk-icon-btn h-6 w-6 min-h-[24px] min-w-[24px] shrink-0 text-gray-400 hover:text-gray-100"
            >
              <X size={12} aria-hidden="true" />
            </button>
          </div>
          {description && (
            <div className="text-[11px] text-gray-300 leading-snug break-words hk-atlas-prose">
              {description}
            </div>
          )}
          {children && (
            <div className="text-[11px] text-gray-300 leading-snug break-words">
              {children}
            </div>
          )}
        </div>
      )}
    </span>
  );
};

export default WorldMapIconTooltip;

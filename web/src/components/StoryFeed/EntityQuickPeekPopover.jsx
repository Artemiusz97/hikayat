import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';
import {
  ArrowUpRight,
  BookOpen,
  Compass,
  MapPin,
  Package,
  Search,
  User,
  X,
} from 'lucide-react';
import { useEscapeLayer } from '../../hooks/useEscapeLayer';

const POPOVER_MARGIN = 8;
const POPOVER_WIDTH = 280;

const TYPE_STYLES = {
  npc: {
    icon: User,
    triggerClass:
      'border-b border-dotted border-fantasy-accent/65 text-fantasy-accent/95 hover:text-fantasy-accent hover:border-solid hover:bg-fantasy-accent/15',
    badgeClass: 'bg-fantasy-accent/15 text-fantasy-accent border-fantasy-accent/45',
  },
  location: {
    icon: MapPin,
    triggerClass:
      'border-b border-dotted border-sky-400/60 text-sky-200/95 hover:text-sky-100 hover:border-solid hover:bg-sky-500/15',
    badgeClass: 'bg-sky-500/15 text-sky-200 border-sky-400/45',
  },
  clue: {
    icon: Search,
    triggerClass:
      'border-b border-dotted border-purple-400/60 text-purple-200/95 hover:text-purple-100 hover:border-solid hover:bg-purple-500/15',
    badgeClass: 'bg-purple-500/15 text-purple-200 border-purple-400/45',
  },
  item: {
    icon: Package,
    triggerClass:
      'border-b border-dotted border-amber-400/60 text-amber-200/95 hover:text-amber-100 hover:border-solid hover:bg-amber-500/15',
    badgeClass: 'bg-amber-500/15 text-amber-200 border-amber-400/45',
  },
  lore: {
    icon: BookOpen,
    triggerClass:
      'border-b border-dotted border-emerald-400/60 text-emerald-200/95 hover:text-emerald-100 hover:border-solid hover:bg-emerald-500/15',
    badgeClass: 'bg-emerald-500/15 text-emerald-200 border-emerald-400/45',
  },
};

const PRESENCE_STYLES = {
  present: 'bg-emerald-500/20 text-emerald-300 border-emerald-500/45',
  elsewhere: 'bg-slate-500/20 text-slate-300 border-slate-500/45',
  deceased: 'bg-rose-500/20 text-rose-300 border-rose-500/45',
};

const EntityQuickPeekPopover = ({
  entity,
  isRefPronoun = false,
  refRole = '',
  children,
  onEntityJump = null,
}) => {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const [posStyle, setPosStyle] = useState({ visibility: 'hidden' });
  const [hoverPos, setHoverPos] = useState(null);
  const triggerRef = useRef(null);
  const popoverRef = useRef(null);
  const popoverId = useId();

  useEffect(() => {
    if (open) {
      setHoverPos(null);
    }
  }, [open]);

  useEffect(() => {
    if (!hoverPos) return undefined;
    const clearHover = () => setHoverPos(null);
    window.addEventListener('scroll', clearHover, true);
    return () => window.removeEventListener('scroll', clearHover, true);
  }, [hoverPos]);

  const closePopover = useCallback(() => {
    setOpen(false);
  }, []);

  useEscapeLayer(
    open,
    () => {
      closePopover();
      triggerRef.current?.focus();
    },
    `entity-peek-esc-${popoverId}`
  );

  const placePopover = useCallback(() => {
    const anchor = triggerRef.current;
    if (!anchor) return;
    const vv = window.visualViewport;
    const vw = vv ? vv.width : window.innerWidth;
    const vh = vv ? vv.height : window.innerHeight;
    const r = anchor.getBoundingClientRect();
    const w = Math.min(POPOVER_WIDTH, Math.max(200, vw - POPOVER_MARGIN * 2));

    let left = r.left + r.width / 2 - w / 2;
    left = Math.max(POPOVER_MARGIN, Math.min(left, vw - w - POPOVER_MARGIN));

    const spaceAbove = r.top - POPOVER_MARGIN * 2;
    const spaceBelow = vh - r.bottom - POPOVER_MARGIN * 2;
    const popHeight = popoverRef.current?.offsetHeight || 165;
    const showBelow = spaceBelow >= popHeight || spaceBelow >= spaceAbove;

    const nextStyle = {
      position: 'fixed',
      left,
      width: w,
      zIndex: 1300,
      visibility: 'visible',
    };
    if (showBelow) {
      nextStyle.top = Math.max(
        POPOVER_MARGIN,
        Math.min(vh - popHeight - POPOVER_MARGIN, r.bottom + 6)
      );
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

  const updateHoverPos = useCallback(() => {
    if (!isRefPronoun || open || !triggerRef.current) return;
    const r = triggerRef.current.getBoundingClientRect();
    setHoverPos({
      left: r.left + r.width / 2,
      top: r.top - POPOVER_MARGIN,
      bottom: r.bottom + POPOVER_MARGIN,
      flipped: r.top < 72,
    });
  }, [isRefPronoun, open]);

  if (!entity) {
    return <span>{children}</span>;
  }

  const entityType = TYPE_STYLES[entity.type] ? entity.type : 'lore';
  const styleMeta = TYPE_STYLES[entityType];
  const TypeIcon = styleMeta.icon || Compass;
  const displayName = entity.name || '';
  const displaySubtitle = entity.subtitle || refRole || '';
  const presence = entity.type === 'npc' ? entity.presence || 'elsewhere' : null;

  const typeLabel = (() => {
    switch (entityType) {
      case 'npc':
        return t('prose_peek.type_npc', 'Character');
      case 'location':
        return t('prose_peek.type_location', 'Location');
      case 'clue':
        return t('prose_peek.type_clue', 'Clue');
      case 'item':
        return t('prose_peek.type_item', 'Item');
      default:
        return t('prose_peek.type_lore', 'Lore');
    }
  })();

  const presenceLabel = (() => {
    if (!presence) return '';
    if (presence === 'present') return t('prose_peek.status_present', 'Present');
    if (presence === 'deceased') return t('prose_peek.status_deceased', 'Deceased');
    return t('prose_peek.status_elsewhere', 'Elsewhere');
  })();

  const jumpConfig = (() => {
    if (!onEntityJump) return null;
    if (entityType === 'npc' && typeof onEntityJump.onJumpNpc === 'function') {
      return {
        label:
          presence === 'present'
            ? t('prose_peek.jump_npc_profile', 'Open Profile')
            : t('prose_peek.jump_npc_roster', 'View in Roster'),
        onClick: () =>
          onEntityJump.onJumpNpc(displayName, {
            isPresent: presence === 'present',
            entity,
          }),
      };
    }
    if (entityType === 'location' && typeof onEntityJump.onJumpLocation === 'function') {
      return {
        label: t('prose_peek.jump_location', 'View on World Map'),
        onClick: () =>
          onEntityJump.onJumpLocation(entity.fullLocation || displayName, entity),
      };
    }
    if (entityType === 'clue' && typeof onEntityJump.onJumpClue === 'function') {
      return {
        label: t('prose_peek.jump_clue', 'Open Caseboard'),
        onClick: () => onEntityJump.onJumpClue(entity),
      };
    }
    if (entityType === 'item' && typeof onEntityJump.onJumpItem === 'function') {
      return {
        label: t('prose_peek.jump_item', 'Inspect in Inventory'),
        onClick: () => onEntityJump.onJumpItem(entity),
      };
    }
    if (entityType === 'lore' && typeof onEntityJump.onJumpLore === 'function') {
      return {
        label: t('prose_peek.jump_lore', 'Open in Codex'),
        onClick: () => onEntityJump.onJumpLore(entity),
      };
    }
    return null;
  })();

  return (
    <span className="inline">
      <span
        ref={triggerRef}
        role="button"
        tabIndex={0}
        aria-expanded={open}
        aria-controls={open ? popoverId : undefined}
        aria-label={isRefPronoun ? `Refers to ${displayName}` : `${typeLabel}: ${displayName}`}
        onMouseEnter={isRefPronoun ? updateHoverPos : undefined}
        onMouseLeave={isRefPronoun ? () => setHoverPos(null) : undefined}
        onClick={(e) => {
          e.stopPropagation();
          setHoverPos(null);
          setOpen((prev) => !prev);
        }}
        onKeyDown={(e) => {
          if (e.key === 'Enter' || e.key === ' ') {
            e.preventDefault();
            e.stopPropagation();
            setHoverPos(null);
            setOpen((prev) => !prev);
          }
        }}
        className={`${styleMeta.triggerClass} rounded px-0.5 cursor-pointer transition-all duration-150 font-medium focus:outline-none focus-visible:ring-1 focus-visible:ring-fantasy-accent`}
      >
        {children}
      </span>

      {/* Portaled hover preview on <ref> pronouns so content-visibility: auto never clips tooltips */}
      {isRefPronoun &&
        !open &&
        hoverPos &&
        typeof document !== 'undefined' &&
        createPortal(
          <span
            aria-hidden="true"
            style={{
              position: 'fixed',
              left: hoverPos.left,
              top: hoverPos.flipped ? hoverPos.bottom : hoverPos.top,
              transform: hoverPos.flipped ? 'translate(-50%, 0)' : 'translate(-50%, -100%)',
              zIndex: 60,
              pointerEvents: 'none',
            }}
            className="flex flex-col items-center px-2.5 py-1.5 rounded-lg bg-neutral-900/95 border border-fantasy-accent/50 text-xs shadow-2xl backdrop-blur-md whitespace-nowrap"
          >
            <span className="font-bold text-fantasy-accent text-[12px] leading-tight flex items-center gap-1.5 font-sans">
              <span className="text-[13px]">👤</span>
              <span>{displayName}</span>
            </span>
            {displaySubtitle && (
              <span className="text-[10px] text-gray-300/90 font-sans tracking-tight mt-0.5">
                {displaySubtitle}
              </span>
            )}
          </span>,
          document.body
        )}

      {open &&
        typeof document !== 'undefined' &&
        createPortal(
          <div
            ref={popoverRef}
            id={popoverId}
            role="region"
            aria-label={displayName}
            style={posStyle}
            onClick={(e) => e.stopPropagation()}
            className="hk-acrylic rounded-xl border border-fantasy-border/75 px-3.5 py-3 text-xs font-sans shadow-2xl pointer-events-auto"
          >
            {/* Header Badges + Close */}
            <div className="flex items-center justify-between gap-2 pb-2 mb-2 border-b border-fantasy-border/35">
              <div className="flex items-center gap-1.5 flex-wrap min-w-0">
                <span
                  className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded border text-[10px] font-mono font-bold uppercase ${styleMeta.badgeClass}`}
                >
                  <TypeIcon size={10} className="shrink-0" />
                  <span>{typeLabel}</span>
                </span>
                {presence && (
                  <span
                    data-testid="entity-presence-chip"
                    className={`inline-flex items-center px-1.5 py-0.5 rounded border text-[10px] font-mono font-semibold ${
                      PRESENCE_STYLES[presence] || PRESENCE_STYLES.elsewhere
                    }`}
                  >
                    {presenceLabel}
                  </span>
                )}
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

            {/* Identity & Discovery-only Metadata */}
            <div className="space-y-1">
              <div className="font-rpg font-bold text-sm text-gray-100 leading-snug">
                {displayName}
              </div>
              {displaySubtitle && (
                <div className="text-[11px] font-medium text-fantasy-accent/90 leading-snug">
                  {displaySubtitle}
                </div>
              )}
              {entity.snippet ? (
                <p className="text-[11px] text-gray-300 leading-relaxed pt-0.5">
                  {entity.snippet}
                </p>
              ) : (
                !displaySubtitle && (
                  <p className="text-[11px] text-gray-400 italic pt-0.5">
                    {t('prose_peek.no_details', 'No additional discovered notes yet.')}
                  </p>
                )
              )}
            </div>

            {/* Strictly Read-Only 1-Click Jump */}
            {jumpConfig && (
              <div className="mt-2.5 pt-2 border-t border-fantasy-border/30 flex justify-end">
                <button
                  type="button"
                  onClick={() => {
                    closePopover();
                    jumpConfig.onClick();
                  }}
                  className="hk-btn hk-btn-ghost h-7 px-2.5 text-[11px] font-semibold text-fantasy-accent hover:bg-fantasy-accent/15 border border-fantasy-accent/40 rounded-lg inline-flex items-center gap-1"
                >
                  <span>{jumpConfig.label}</span>
                  <ArrowUpRight size={12} className="shrink-0" />
                </button>
              </div>
            )}
          </div>,
          document.body
        )}
    </span>
  );
};

export default EntityQuickPeekPopover;

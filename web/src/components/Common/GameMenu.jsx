import { useRef, useState } from 'react';
import { MoreHorizontal } from 'lucide-react';
import AnchoredPopover from './AnchoredPopover';
import { MotionButton } from './MotionPrimitives';

/**
 * Overflow ("more") menu. `items` entries:
 *   { id, label, icon: Component, onClick, tone?: 'default'|'warn'|'danger', active?, checked?, title?, testId?, keepOpen?, hidden?, divider? }
 */
const GameMenu = ({
  items = [],
  label = 'Menu',
  icon: Icon = MoreHorizontal,
  width = 232,
  align = 'end',
  headerSlot = null,
  triggerClassName = 'hk-icon-btn',
}) => {
  const [open, setOpen] = useState(false);
  const btnRef = useRef(null);

  const toneClass = (tone, active) => {
    if (active) return 'text-emerald-400';
    if (tone === 'danger') return 'text-red-400 hover:bg-red-500/10';
    if (tone === 'warn') return 'text-amber-400 hover:bg-amber-500/10';
    return 'text-gray-200 hover:bg-gray-500/10';
  };

  return (
    <>
      <MotionButton
        ref={btnRef}
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        aria-haspopup="menu"
        aria-label={label}
        title={label}
        className={triggerClassName}
      >
        <Icon size={18} />
      </MotionButton>
      <AnchoredPopover
        anchorRef={btnRef}
        open={open}
        onClose={() => setOpen(false)}
        width={width}
        align={align}
        label={label}
        className="p-1.5"
      >
        {headerSlot && (
          <>
            <div className="px-1.5 py-1">{headerSlot}</div>
            <div className="hk-divider my-1" role="separator" />
          </>
        )}
        <div role="menu" className="flex flex-col">
          {items
            .filter((it) => it && !it.hidden)
            .map((it) =>
              it.divider ? (
                <div
                  key={it.id}
                  className="my-1 h-px bg-fantasy-border/40"
                  role="separator"
                />
              ) : (
                <MotionButton
                  key={it.id}
                  data-testid={it.testId}
                  role={typeof it.checked === 'boolean' ? 'menuitemcheckbox' : 'menuitem'}
                  aria-checked={typeof it.checked === 'boolean' ? it.checked : undefined}
                  title={it.title}
                  onClick={() => {
                    if (!it.keepOpen) setOpen(false);
                    it.onClick?.();
                  }}
                  className={`flex items-center gap-3 rounded-lg px-3 min-h-[2.5rem] py-2 text-sm font-medium text-left ${toneClass(
                    it.tone,
                    it.active
                  )}`}
                >
                  {it.icon && (
                    <it.icon size={16} className="shrink-0 opacity-80" />
                  )}
                  <span className="leading-snug">{it.label}</span>
                </MotionButton>
              )
            )}
        </div>
      </AnchoredPopover>
    </>
  );
};

export default GameMenu;

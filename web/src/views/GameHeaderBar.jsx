import { useTranslation } from 'react-i18next';
import { Compass, Menu, Smartphone } from 'lucide-react';
import GameMenu from '../components/Common/GameMenu';
import GameTopLeftControls from './GameTopLeftControls';

export function HeaderHamburgerMenu({ menuItems, menuHeaderSlot, align = 'end' }) {
  const { t } = useTranslation();

  return (
    <GameMenu
      items={menuItems}
      headerSlot={menuHeaderSlot}
      label={t('nav.menu', 'Menu')}
      icon={Menu}
      width={284}
      align={align}
      triggerClassName="hk-acrylic-pill h-10 w-10 grid place-items-center text-gray-100 hover:text-fantasy-accent shrink-0"
    />
  );
}

export default function GameHeaderBar({
  variant = 'desktop',
  hudLayoutStyle = 'style_1',
  isUltrawide = false,
  isPhoneDockedMode = false,
  rightRailTab = 'hud',
  setRightRailTab,
  menuItems,
  menuHeaderSlot,
  topLeftControlsProps,
}) {
  const { t } = useTranslation();

  if (variant === 'mobile') {
    return (
      <header className="flex items-center gap-1.5 shrink-0 min-w-0">
        <GameTopLeftControls {...topLeftControlsProps} compact />
        <HeaderHamburgerMenu
          menuItems={menuItems}
          menuHeaderSlot={menuHeaderSlot}
          align="end"
        />
      </header>
    );
  }

  const showRightTelemetry = hudLayoutStyle === 'style_1';
  const showDockedTabs = !isUltrawide && isPhoneDockedMode;

  if (!showRightTelemetry && !showDockedTabs) {
    return null;
  }

  const dockedTabs = showDockedTabs && (
    <div
      role="tablist"
      aria-label={t('phone.rail_switcher', 'Right Panel View')}
      className="hk-acrylic-pill p-0.5 flex items-center gap-0.5 w-full min-w-0"
    >
      <button
        type="button"
        role="tab"
        aria-selected={rightRailTab === 'phone'}
        onClick={() => setRightRailTab('phone')}
        className={`flex-1 flex items-center justify-center gap-1 px-2 py-1.5 rounded-full text-[11px] font-semibold transition-colors cursor-pointer min-w-0 ${
          rightRailTab === 'phone'
            ? 'bg-fantasy-accent/25 text-fantasy-accent border border-fantasy-accent/50'
            : 'text-gray-300 hover:text-white'
        }`}
      >
        <Smartphone size={12} className="shrink-0" />
        <span className="truncate">{t('nav.phone', 'Phone')}</span>
      </button>
      <button
        type="button"
        role="tab"
        aria-selected={rightRailTab === 'hud'}
        onClick={() => setRightRailTab('hud')}
        className={`flex-1 flex items-center justify-center gap-1 px-2 py-1.5 rounded-full text-[11px] font-semibold transition-colors cursor-pointer min-w-0 ${
          rightRailTab === 'hud'
            ? 'bg-fantasy-accent/25 text-fantasy-accent border border-fantasy-accent/50'
            : 'text-gray-300 hover:text-white'
        }`}
      >
        <Compass size={12} className="shrink-0" />
        <span className="truncate">{t('phone.scene_hud_tab', 'Scene HUD')}</span>
      </button>
    </div>
  );

  if (showRightTelemetry) {
    return (
      <div
        data-testid="desktop-right-header"
        className="flex flex-col items-end gap-2 shrink-0 pointer-events-auto relative z-20"
      >
        <div data-testid="hud-right-telemetry" className="flex justify-end w-full">
          <GameTopLeftControls
            {...topLeftControlsProps}
            group="telemetry"
            className={
              isUltrawide && isPhoneDockedMode
                ? 'justify-end max-w-full'
                : 'shrink-0 w-max justify-end max-w-[max(var(--hk-right-rail-w),calc(50vw_-_23rem_-_1.75rem))]'
            }
          />
        </div>
        {dockedTabs}
      </div>
    );
  }

  return (
    <div
      data-testid="desktop-right-header"
      className="flex items-center shrink-0 pointer-events-auto"
    >
      {dockedTabs}
    </div>
  );
}

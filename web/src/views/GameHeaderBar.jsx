import { useTranslation } from 'react-i18next';
import { Compass, Menu, Smartphone } from 'lucide-react';
import GameMenu from '../components/Common/GameMenu';
import GameTopLeftControls from './GameTopLeftControls';

function HeaderHamburgerMenu({ menuItems, menuHeaderSlot }) {
  const { t } = useTranslation();

  return (
    <GameMenu
      items={menuItems}
      headerSlot={menuHeaderSlot}
      label={t('nav.menu', 'Menu')}
      icon={Menu}
      width={284}
      triggerClassName="hk-acrylic-pill h-10 w-10 grid place-items-center text-gray-100 hover:text-fantasy-accent shrink-0"
    />
  );
}

export default function GameHeaderBar({
  variant = 'desktop',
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
        <HeaderHamburgerMenu menuItems={menuItems} menuHeaderSlot={menuHeaderSlot} />
      </header>
    );
  }

  return (
    <div className="flex items-center justify-end gap-1.5 shrink-0 pointer-events-auto">
      {!isUltrawide && isPhoneDockedMode && (
        <div
          role="tablist"
          aria-label={t('phone.rail_switcher', 'Right Panel View')}
          className="hk-acrylic-pill p-0.5 flex items-center gap-0.5 flex-1 min-w-0"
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
      )}
      <HeaderHamburgerMenu menuItems={menuItems} menuHeaderSlot={menuHeaderSlot} />
    </div>
  );
}

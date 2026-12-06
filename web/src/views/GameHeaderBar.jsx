import { useTranslation } from 'react-i18next';
import { Compass, Menu, Smartphone, Volume2, VolumeX } from 'lucide-react';
import GameMenu from '../components/Common/GameMenu';
import { MotionButton } from '../components/Common/MotionPrimitives';
import GameTopLeftControls from './GameTopLeftControls';

function MuteAudioButton({ sfxEnabled, toggleSfxEnabled }) {
  const { t } = useTranslation();

  return (
    <MotionButton
      type="button"
      data-testid="audio-mute-toggle"
      onClick={toggleSfxEnabled}
      aria-pressed={!sfxEnabled}
      aria-label={
        sfxEnabled
          ? t('audio.mute_btn', 'Mute Sound Effects')
          : t('audio.unmute_btn', 'Unmute Sound Effects')
      }
      title={
        sfxEnabled
          ? t('audio.mute_btn', 'Mute Sound Effects')
          : t('audio.unmute_btn', 'Unmute Sound Effects')
      }
      className={`hk-acrylic-pill h-10 w-10 grid place-items-center shrink-0 ${
        sfxEnabled
          ? 'text-gray-100 hover:text-fantasy-accent'
          : 'text-rose-300 ring-1 ring-rose-500/40'
      }`}
    >
      {sfxEnabled ? <Volume2 size={17} /> : <VolumeX size={17} />}
    </MotionButton>
  );
}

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
  sfxEnabled,
  toggleSfxEnabled,
  menuItems,
  menuHeaderSlot,
  topLeftControlsProps,
}) {
  const { t } = useTranslation();

  if (variant === 'mobile') {
    return (
      <header className="flex items-center gap-1.5 shrink-0 min-w-0">
        <GameTopLeftControls {...topLeftControlsProps} compact />
        <MuteAudioButton sfxEnabled={sfxEnabled} toggleSfxEnabled={toggleSfxEnabled} />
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
      <MuteAudioButton sfxEnabled={sfxEnabled} toggleSfxEnabled={toggleSfxEnabled} />
      <HeaderHamburgerMenu menuItems={menuItems} menuHeaderSlot={menuHeaderSlot} />
    </div>
  );
}

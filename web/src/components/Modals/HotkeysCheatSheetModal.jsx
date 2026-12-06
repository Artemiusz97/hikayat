import { Keyboard, X } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { AcrylicModal, MotionButton } from '../Common/MotionPrimitives';
import { useEscapeLayer } from '../../hooks/useEscapeLayer';
import { ShortcutsReferenceGrid } from './settings/SettingsShortcutsTab';

const HotkeysCheatSheetModal = ({ isOpen, onClose }) => {
  const { t } = useTranslation();

  useEscapeLayer(isOpen, onClose, 'hotkeys-cheatsheet-esc');

  return (
    <AcrylicModal
      isOpen={isOpen}
      onClose={onClose}
      label={t('hotkeys.title', 'Keyboard Shortcuts')}
      maxWidthClass="max-w-2xl"
      zIndexClass="z-[70]"
    >
      <div className="px-5 py-3.5 border-b border-fantasy-border/35 flex items-center justify-between gap-3 shrink-0">
        <div className="flex items-center gap-2.5 min-w-0">
          <Keyboard size={18} className="text-fantasy-accent shrink-0" />
          <div className="min-w-0">
            <h2 className="font-rpg font-bold text-base text-gray-100 leading-snug">
              {t('hotkeys.title', 'Keyboard Shortcuts')}
            </h2>
            <p className="text-[11px] text-gray-400 leading-snug">
              {t('hotkeys.subtitle', 'Fast keyboard ergonomics — automatically paused while typing')}
            </p>
          </div>
        </div>
        <MotionButton
          onClick={onClose}
          aria-label={t('common.close', 'Close')}
          className="hk-icon-btn h-8 min-w-8 shrink-0"
        >
          <X size={16} />
        </MotionButton>
      </div>

      <div className="p-5 overflow-y-auto custom-scrollbar space-y-5">
        <ShortcutsReferenceGrid columnsClass="grid-cols-1 md:grid-cols-2" />
      </div>
    </AcrylicModal>
  );
};

export default HotkeysCheatSheetModal;

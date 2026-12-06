import { Keyboard, X } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { AcrylicModal, MotionButton } from '../Common/MotionPrimitives';
import { useEscapeLayer } from '../../hooks/useEscapeLayer';

const HotkeysCheatSheetModal = ({ isOpen, onClose }) => {
  const { t } = useTranslation();

  useEscapeLayer(isOpen, onClose, 'hotkeys-cheatsheet-esc');

  const sections = [
    {
      title: t('hotkeys.section_choices', 'Choices & Turn Flow'),
      items: [
        {
          keys: ['1', '–', '9'],
          label: t('hotkeys.trigger_choice', 'Select visible choice 1–9'),
        },
        {
          keys: ['/'],
          label: t('hotkeys.focus_custom', 'Focus custom action input'),
        },
        {
          keys: ['↑', '↓'],
          label: t('hotkeys.recall_drafts', 'Recall submitted custom actions (when input empty)'),
        },
        {
          keys: ['Shift', 'R'],
          label: t('hotkeys.reroll_turn', 'Re-roll / retry current turn'),
        },
      ],
    },
    {
      title: t('hotkeys.section_panels', 'Panels & Navigation'),
      items: [
        {
          keys: ['Ctrl / Cmd', 'K'],
          label: t('hotkeys.command_palette', 'Open Command Palette Omnibar'),
        },
        {
          keys: ['M'],
          label: t('hotkeys.world_map', 'Toggle World Map drawer'),
        },
        {
          keys: ['E'],
          label: t('hotkeys.examine', 'Open Examine / Intel'),
        },
        {
          keys: ['P'],
          label: t('hotkeys.phone', 'Open Smartphone'),
        },
        {
          keys: ['I'],
          label: t('hotkeys.inventory', 'Toggle Inventory'),
        },
        {
          keys: ['C'],
          label: t('hotkeys.codex', 'Toggle Codex'),
        },
        {
          keys: ['H'],
          label: t('hotkeys.history', 'Open Turn History'),
        },
      ],
    },
    {
      title: t('hotkeys.section_interface', 'Reading & Interface'),
      items: [
        {
          keys: ['F'],
          label: t('hotkeys.zen_focus', 'Toggle Zen Reading Focus Mode'),
        },
        {
          keys: ['?'],
          label: t('hotkeys.cheat_sheet', 'Show Keyboard Shortcuts'),
        },
        {
          keys: ['Esc'],
          label: t('hotkeys.dismiss', 'Close top modal or overlay'),
        },
      ],
    },
  ];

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
            <h2 className="font-rpg font-bold text-base text-gray-100 truncate">
              {t('hotkeys.title', 'Keyboard Shortcuts')}
            </h2>
            <p className="text-[11px] text-gray-400 truncate">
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
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {sections.map((section) => (
            <div
              key={section.title}
              className="rounded-xl border border-fantasy-border/45 bg-black/30 p-3.5 space-y-2.5"
            >
              <h3 className="text-[11px] font-bold uppercase tracking-wider text-fantasy-accent border-b border-fantasy-border/30 pb-1.5">
                {section.title}
              </h3>
              <ul className="space-y-2">
                {section.items.map((item) => (
                  <li
                    key={item.label}
                    className="flex items-center justify-between gap-3 text-xs text-gray-200"
                  >
                    <span className="leading-snug">{item.label}</span>
                    <span className="inline-flex items-center gap-1 shrink-0">
                      {item.keys.map((k, idx) =>
                        k === '–' ? (
                          <span key={`${k}-${idx}`} className="text-gray-500 text-[11px]">
                            –
                          </span>
                        ) : (
                          <kbd
                            key={`${k}-${idx}`}
                            className="inline-flex items-center justify-center min-w-[1.5rem] h-6 px-1.5 rounded-md bg-black/65 border border-fantasy-border/70 text-[10.5px] font-mono font-bold text-amber-200 shadow-sm"
                          >
                            {k}
                          </kbd>
                        )
                      )}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      </div>
    </AcrylicModal>
  );
};

export default HotkeysCheatSheetModal;

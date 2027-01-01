import { Keyboard } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { useUiPreferences } from '../../../theme/UiPreferencesProvider';
import { SettingToggleRow, SettingsGroup } from './SettingsPrimitives';

export const ShortcutsReferenceGrid = ({
  disabled = false,
  columnsClass = 'grid-cols-1 md:grid-cols-2 lg:grid-cols-3',
}) => {
  const { t } = useTranslation();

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
        {
          keys: ['K'],
          label: t('hotkeys.calendar', 'Open Almanac & Calendar'),
        },
        {
          keys: ['W'],
          label: t('hotkeys.weather', 'Open Weather Forecast'),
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
    <div
      className={`grid ${columnsClass} gap-3 transition-opacity ${
        disabled ? 'opacity-65' : ''
      }`}
    >
      {sections.map((section) => (
        <div
          key={section.title}
          className="rounded-xl border border-fantasy-border/35 bg-gray-500/10 p-3 space-y-2 min-w-0"
        >
          <h4 className="text-[11px] font-bold uppercase tracking-wider text-fantasy-accent border-b border-fantasy-border/25 pb-1.5">
            {section.title}
          </h4>
          <ul className="space-y-1.5">
            {section.items.map((item) => (
              <li
                key={item.label}
                className="flex items-center justify-between gap-3 text-xs text-gray-200"
              >
                <span className="leading-snug min-w-0">{item.label}</span>
                <span className="inline-flex items-center gap-1 shrink-0">
                  {item.keys.map((k, idx) =>
                    k === '–' ? (
                      <span key={`${k}-${idx}`} className="text-gray-300 text-[11px]">
                        –
                      </span>
                    ) : (
                      <kbd
                        key={`${k}-${idx}`}
                        className="inline-flex items-center justify-center min-w-[1.5rem] h-6 px-1.5 rounded-md bg-fantasy-dark/70 border border-fantasy-border/60 text-[11px] font-mono font-bold text-fantasy-accent"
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
  );
};

const SettingsShortcutsTab = () => {
  const { t } = useTranslation();
  const { hotkeysEnabled, setHotkeysEnabled } = useUiPreferences();

  return (
    <div>
      <SettingsGroup
        title={t('hotkeys.title', 'Keyboard Shortcuts')}
        icon={Keyboard}
      >
        <SettingToggleRow
          title={t('hotkeys.enable_label', 'Enable In-Game Keyboard Shortcuts')}
          description={t('hotkeys.subtitle', 'Fast keyboard ergonomics — automatically paused while typing')}
          checked={hotkeysEnabled}
          onChange={() => setHotkeysEnabled(!hotkeysEnabled)}
        />

        <div className="pt-2 border-t border-fantasy-border/25">
          <ShortcutsReferenceGrid
            disabled={!hotkeysEnabled}
            columnsClass="grid-cols-1 sm:grid-cols-2"
          />
        </div>
      </SettingsGroup>
    </div>
  );
};

export default SettingsShortcutsTab;

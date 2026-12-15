import { useState, useRef } from 'react';
import { useTranslation } from 'react-i18next';
import { Globe, ChevronDown, Check, Monitor, Sparkles } from 'lucide-react';
import { AVAILABLE_LANGUAGES } from '../../i18n';
import AnchoredPopover from './AnchoredPopover';

export const LanguageSwitcher = ({ settingsHook, className = '' }) => {
  const { t, i18n } = useTranslation();
  const [open, setOpen] = useState(false);
  const [activeTab, setActiveTab] = useState('ui'); // 'ui' | 'narration'
  const btnRef = useRef(null);

  const currentUiLang = (i18n.language || 'en').split('-')[0].toLowerCase();
  const canEditNarration = Boolean(settingsHook?.updateSettings);
  const currentNarrLang = (settingsHook?.settings?.narration_language || settingsHook?.settings?.language || 'en').split('-')[0].toLowerCase();

  const activeUiOption = AVAILABLE_LANGUAGES.find(l => l.code === currentUiLang) || AVAILABLE_LANGUAGES[0];
  const activeNarrOption = AVAILABLE_LANGUAGES.find(l => l.code === currentNarrLang) || AVAILABLE_LANGUAGES[0];
  const effectiveTab = canEditNarration ? activeTab : 'ui';

  const handleSelectUi = (code) => {
    i18n.changeLanguage(code);
    localStorage.setItem('hikayat_ui_language', code);
    localStorage.setItem('hikayat_language', code);
    if (settingsHook?.updateSettings) {
      settingsHook.updateSettings({ ui_language: code }).catch(() => {});
    }
    setOpen(false);
  };

  const handleSelectNarr = (code) => {
    if (settingsHook?.updateSettings) {
      settingsHook.updateSettings({ narration_language: code, language: code }).catch(() => {});
    }
    setOpen(false);
  };

  const pillLabel = !canEditNarration || activeUiOption.short === activeNarrOption.short
    ? activeUiOption.short
    : `${activeUiOption.short} / ${activeNarrOption.short}`;

  return (
    <div className={`relative inline-block shrink-0 text-left ${className}`}>
      <button
        ref={btnRef}
        type="button"
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        className="hk-icon-btn text-xs font-medium"
        title={t('common.language_settings', 'Language Settings')}
      >
        <Globe size={13} className="text-fantasy-accent" />
        <span className="font-mono text-[11px] font-bold tracking-wider">{pillLabel}</span>
        <ChevronDown size={11} className={`text-gray-400 transition-transform duration-200 ${open ? 'rotate-180' : ''}`} />
      </button>

      <AnchoredPopover anchorRef={btnRef} open={open} onClose={() => setOpen(false)} width={288} label={t('common.language_settings', 'Language Settings')}>
        <div className="min-w-0">
          {/* Dual Toggle Tabs (only show Story tab when settings hook is active) */}
          {canEditNarration && (
            <div className="grid grid-cols-2 border-b border-neutral-800/80 bg-black/50 p-1 gap-1">
              <button
                type="button"
                onClick={() => setActiveTab('ui')}
                className={`min-w-0 px-1.5 py-1.5 rounded text-[10px] font-bold tracking-normal leading-tight transition-all flex flex-wrap items-center justify-center gap-x-1 gap-y-0.5 text-center ${
                  effectiveTab === 'ui'
                    ? 'bg-fantasy-accent/20 text-fantasy-accent border border-fantasy-accent/40 font-bold'
                    : 'text-gray-400 hover:text-gray-200 border border-transparent'
                }`}
              >
                <Monitor size={11} className="shrink-0" />
                <span className="min-w-0 break-words">{t('settings.ui_tab', 'UI')}</span>
                <span className="font-mono text-[9px] opacity-75 shrink-0">({activeUiOption.short})</span>
              </button>
              <button
                type="button"
                onClick={() => setActiveTab('narration')}
                className={`min-w-0 px-1.5 py-1.5 rounded text-[10px] font-bold tracking-normal leading-tight transition-all flex flex-wrap items-center justify-center gap-x-1 gap-y-0.5 text-center ${
                  effectiveTab === 'narration'
                    ? 'bg-amber-500/20 text-amber-300 border border-amber-500/40 font-bold'
                    : 'text-gray-400 hover:text-gray-200 border border-transparent'
                }`}
              >
                <Sparkles size={11} className="shrink-0" />
                <span className="min-w-0 break-words">{t('settings.narration_tab', 'Story')}</span>
                <span className="font-mono text-[9px] opacity-75 shrink-0">({activeNarrOption.short})</span>
              </button>
            </div>
          )}

          {/* Section Header (dynamically translated) */}
          <div className="px-2.5 py-1 text-[10px] font-semibold text-gray-400 border-b border-neutral-800/80 uppercase tracking-wider flex items-center justify-between gap-2">
            <span className="min-w-0 break-words">
              {effectiveTab === 'ui'
                ? t('settings.ui_language_short', 'UI Language')
                : t('settings.narration_language_short', 'Story Language')}
            </span>
            <span className="font-mono text-[9px] text-fantasy-accent shrink-0">
              {effectiveTab === 'ui' ? activeUiOption.short : activeNarrOption.short}
            </span>
          </div>

          {/* Options */}
          <div className="py-1">
            {AVAILABLE_LANGUAGES.map((lang) => {
              const isSelected = effectiveTab === 'ui'
                ? lang.code === currentUiLang
                : lang.code === currentNarrLang;

              return (
                <button
                  key={lang.code}
                  type="button"
                  onClick={() => effectiveTab === 'ui' ? handleSelectUi(lang.code) : handleSelectNarr(lang.code)}
                  className={`w-full flex items-center justify-between gap-2 px-2.5 py-1.5 text-xs text-left transition-colors ${
                    isSelected
                      ? effectiveTab === 'ui'
                        ? 'bg-fantasy-accent/15 text-fantasy-accent font-semibold'
                        : 'bg-amber-500/15 text-amber-300 font-semibold'
                      : 'text-gray-300 hover:bg-neutral-900 hover:text-white'
                  }`}
                >
                  <div className="flex items-center gap-2 min-w-0">
                    <span className="text-sm shrink-0">{lang.flag}</span>
                    <span className="min-w-0 break-words">{lang.label}</span>
                  </div>
                  {isSelected && <Check size={12} className={`shrink-0 ${effectiveTab === 'ui' ? 'text-fantasy-accent' : 'text-amber-400'}`} />}
                </button>
              );
            })}
          </div>
        </div>
      </AnchoredPopover>
    </div>
  );
};

export default LanguageSwitcher;

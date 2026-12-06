import { useTranslation } from 'react-i18next';
import { Monitor, Sparkles } from 'lucide-react';
import { AVAILABLE_LANGUAGES } from '../../../i18n';
import { MotionButton } from '../../Common/MotionPrimitives';

const SettingsLanguageTab = ({ settings, saving, updateSettings }) => {
  const { t, i18n } = useTranslation();

  return (
    <div>
      {/* Section 0A: Interface Language (UI & System) */}
      <div className="hk-flat-section space-y-3">
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <Monitor size={16} className="text-fantasy-accent" />
            <span className="font-semibold text-gray-200 text-sm">{t('settings.ui_language')}</span>
          </div>
          <p className="text-xs text-gray-400 leading-relaxed">{t('settings.ui_language_desc')}</p>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-5 gap-2">
          {AVAILABLE_LANGUAGES.map((lang) => {
            const activeCode = (settings.ui_language || i18n.language || 'en').split('-')[0].toLowerCase();
            const isSelected = activeCode === lang.code;
            return (
              <MotionButton
                key={lang.code}
                onClick={() => {
                  i18n.changeLanguage(lang.code);
                  localStorage.setItem('hikayat_ui_language', lang.code);
                  localStorage.setItem('hikayat_language', lang.code);
                  updateSettings({ ui_language: lang.code });
                }}
                disabled={saving}
                className={`px-3 py-2 rounded-xl text-xs font-medium border flex items-center justify-center gap-2 transition-all ${
                  isSelected
                    ? 'bg-fantasy-accent/20 border-fantasy-accent text-fantasy-accent font-bold'
                    : 'bg-gray-500/10 border-fantasy-border/40 text-gray-300 hover:border-fantasy-border hover:text-gray-100'
                }`}
              >
                <span className="text-sm">{lang.flag}</span>
                <span>{lang.label}</span>
              </MotionButton>
            );
          })}
        </div>
      </div>

      {/* Section 0B: Game & Story Language (Narration & Mechanics) */}
      <div className="hk-flat-section space-y-3">
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <Sparkles size={16} className="text-amber-400" />
            <span className="font-semibold text-gray-200 text-sm">{t('settings.narration_language')}</span>
          </div>
          <p className="text-xs text-gray-400 leading-relaxed">{t('settings.narration_language_desc')}</p>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-5 gap-2">
          {AVAILABLE_LANGUAGES.map((lang) => {
            const activeCode = (settings.narration_language || settings.language || 'en').split('-')[0].toLowerCase();
            const isSelected = activeCode === lang.code;
            return (
              <MotionButton
                key={lang.code}
                onClick={() => {
                  updateSettings({ narration_language: lang.code, language: lang.code });
                }}
                disabled={saving}
                className={`px-3 py-2 rounded-xl text-xs font-medium border flex items-center justify-center gap-2 transition-all ${
                  isSelected
                    ? 'bg-amber-500/20 border-amber-500/60 text-amber-300 font-bold'
                    : 'bg-gray-500/10 border-fantasy-border/40 text-gray-300 hover:border-fantasy-border hover:text-gray-100'
                }`}
              >
                <span className="text-sm">{lang.flag}</span>
                <span>{lang.label}</span>
              </MotionButton>
            );
          })}
        </div>
      </div>
    </div>
  );
};

export default SettingsLanguageTab;

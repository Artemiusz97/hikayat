import { useTranslation } from 'react-i18next';
import { BookOpen, Check, Sliders, Zap } from 'lucide-react';
import { MotionButton } from '../../Common/MotionPrimitives';
import { normalizeNarrationSettings } from '../../../hooks/useSettings';

const SettingsNarrationTab = ({ settings, updateSettings }) => {
  const { t } = useTranslation();

  const rawVerb = String(settings?.verbosity ?? 'normal').trim().toLowerCase();
  const normalized = normalizeNarrationSettings(settings);
  const activeStyle = normalized.verbosity || 'normal';
  const activePacing = normalized.narrative_pacing || 'adaptive';
  const activeDialogue = normalized.dialogue_mode || 'natural';

  const handleVerbosityChange = (val) => {
    if (!settings?.narrative_pacing && (rawVerb === 'concise' || rawVerb === 'direct')) {
      updateSettings({ verbosity: val, narrative_pacing: 'concise' });
    } else {
      updateSettings({ verbosity: val });
    }
  };

  const handlePacingChange = (val) => {
    updateSettings({ narrative_pacing: val });
  };

  const handleDialogueModeChange = (val) => {
    updateSettings({ dialogue_mode: val });
  };

  return (
    <div>
      {/* Section 1: Narrative Style (6 Options) */}
      <div className="hk-flat-section space-y-2.5">
        <label className="text-xs font-semibold text-gray-300 uppercase tracking-wider flex items-center gap-1.5">
          <BookOpen size={14} className="text-fantasy-accent" />
          {t('settings.narrative_style', 'Narrative Style')}
        </label>
        <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
          {[
            { id: 'normal', label: t('settings.style_normal_label', '⚖️ Standard'), desc: t('settings.style_normal_desc', 'Clean, direct modern prose') },
            { id: 'vivid', label: t('settings.style_vivid_label', '✨ Vivid'), desc: t('settings.style_vivid_desc', 'Deep sensory prose') },
            { id: 'noir', label: t('settings.style_noir_label', '🕵️ Noir'), desc: t('settings.style_noir_desc', 'Clipped, cynical pulp noir') },
            { id: 'witty', label: t('settings.style_witty_label', '🎩 Witty'), desc: t('settings.style_witty_desc', 'Bold deadpan satire & roasts') },
            { id: 'shakespearean', label: t('settings.style_shakespearean_label', '🎭 Shakespearean'), desc: t('settings.style_shakespearean_desc', 'Ornate dramatic flourish') },
            { id: 'brainrot', label: t('settings.style_brainrot_label', '🧠 Brainrot'), desc: t('settings.style_brainrot_desc', 'Gen Z / Alpha meme slang') },
          ].map((v) => {
            const isSelected = activeStyle === v.id;
            return (
              <MotionButton
                key={v.id}
                aria-pressed={isSelected}
                onClick={() => handleVerbosityChange(v.id)}
                className={`flex flex-col p-2.5 rounded-xl border text-left transition-all ${
                  isSelected
                    ? 'bg-fantasy-accent/15 border-fantasy-accent text-fantasy-accent'
                    : 'bg-gray-500/10 border-fantasy-border/40 text-gray-300 hover:border-fantasy-border hover:text-gray-100'
                }`}
              >
                <div className="flex items-center justify-between gap-1 text-xs font-bold mb-1 w-full">
                  <span className="leading-snug">{v.label}</span>
                  {isSelected && <Check size={12} className="shrink-0" />}
                </div>
                <span className="text-[10px] opacity-75 leading-snug">{v.desc}</span>
              </MotionButton>
            );
          })}
        </div>
      </div>

      {/* Section 2: Narrative Pacing (3 Options) */}
      <div className="hk-flat-section space-y-2.5">
        <label className="text-xs font-semibold text-gray-300 uppercase tracking-wider flex items-center gap-1.5">
          <Zap size={14} className="text-fantasy-accent" />
          {t('settings.narrative_pacing', 'Narrative Pacing')}
        </label>
        <div className="grid grid-cols-3 gap-2">
          {[
            { id: 'concise', label: t('settings.pacing_concise_label', '⚡ Concise'), desc: t('settings.pacing_concise_desc', 'Tight, fast-moving beats') },
            { id: 'adaptive', label: t('settings.pacing_adaptive_label', '🧠 Adaptive'), desc: t('settings.pacing_adaptive_desc', 'Flexes with each beat') },
            { id: 'novelistic', label: t('settings.pacing_novelistic_label', '📖 Novelistic'), desc: t('settings.pacing_novelistic_desc', 'Unhurried slow-burn depth') },
          ].map((p) => {
            const isSelected = activePacing === p.id;
            return (
              <MotionButton
                key={p.id}
                aria-pressed={isSelected}
                onClick={() => handlePacingChange(p.id)}
                className={`flex flex-col p-2.5 rounded-xl border text-left transition-all ${
                  isSelected
                    ? 'bg-fantasy-accent/15 border-fantasy-accent text-fantasy-accent'
                    : 'bg-gray-500/10 border-fantasy-border/40 text-gray-300 hover:border-fantasy-border hover:text-gray-100'
                }`}
              >
                <div className="flex items-center justify-between gap-1 text-xs font-bold mb-1 w-full">
                  <span className="leading-snug">{p.label}</span>
                  {isSelected && <Check size={12} className="shrink-0" />}
                </div>
                <span className="text-[10px] opacity-75 leading-snug">{p.desc}</span>
              </MotionButton>
            );
          })}
        </div>
      </div>

      {/* Section 3: Dialogue Style (4 Options) */}
      <div className="hk-flat-section space-y-2.5">
        <label className="text-xs font-semibold text-gray-300 uppercase tracking-wider flex items-center gap-1.5">
          <Sliders size={14} className="text-fantasy-accent" />
          {t('settings.dialogue_mode', 'Dialogue Style')}
        </label>
        <div className="grid grid-cols-2 gap-2">
          {[
            { id: 'off', label: t('settings.dialogue_off_label', '🔇 Off'), desc: t('settings.dialogue_off_desc', 'Pure narration only') },
            { id: 'natural', label: t('settings.dialogue_natural_label', '💬 Natural'), desc: t('settings.dialogue_natural_desc', 'Adapts to scene & pacing') },
            { id: 'rich', label: t('settings.dialogue_rich_label', '🎭 Rich'), desc: t('settings.dialogue_rich_desc', 'Banter-driven novel prose') },
            { id: 'script', label: t('settings.dialogue_script_label', '🎬 Script'), desc: t('settings.dialogue_script_desc', 'Stage-play formatted lines') },
          ].map((d) => {
            const isSelected = activeDialogue === d.id;
            return (
              <MotionButton
                key={d.id}
                aria-pressed={isSelected}
                onClick={() => handleDialogueModeChange(d.id)}
                className={`flex flex-col p-2.5 rounded-xl border text-left transition-all ${
                  isSelected
                    ? 'bg-fantasy-accent/15 border-fantasy-accent text-fantasy-accent'
                    : 'bg-gray-500/10 border-fantasy-border/40 text-gray-300 hover:border-fantasy-border hover:text-gray-100'
                }`}
              >
                <div className="flex items-center justify-between gap-1 text-xs font-bold mb-1 w-full">
                  <span className="leading-snug">{d.label}</span>
                  {isSelected && <Check size={12} className="shrink-0" />}
                </div>
                <span className="text-[10px] opacity-75 leading-snug">{d.desc}</span>
              </MotionButton>
            );
          })}
        </div>
      </div>
    </div>
  );
};

export default SettingsNarrationTab;

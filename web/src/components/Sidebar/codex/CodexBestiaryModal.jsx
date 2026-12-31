import { Award, Eye, Shield, X } from 'lucide-react';
import { AcrylicModal } from '../../Common/MotionPrimitives';
import { resolveElementLabel } from '../../../utils/equipmentLabels';

const formatToken = (val) => {
  if (!val) return '';
  return String(val)
    .replace(/[_-]+/g, ' ')
    .replace(/\b\w/g, (ch) => ch.toUpperCase());
};

const resolveMoveLabel = (move) => {
  if (!move) return '';
  if (typeof move === 'string') return move.trim();
  return String(move.name || move.label || move.id || '').trim();
};

const getRoleLabel = (t, roleId) => {
  const norm = String(roleId || '').trim().toLowerCase();
  if (!norm || norm === 'unknown') return '';
  return t(`bestiary.roles.${norm}`, { defaultValue: formatToken(norm) });
};

const getStageBadge = (stage, t) => {
  switch (stage) {
    case 'mastered':
      return {
        label: t('bestiary.stage_mastered', 'Mastered'),
        icon: Award,
        iconClass: 'text-amber-300',
        className: 'bg-amber-950/75 text-amber-200 border-amber-500/65',
      };
    case 'analyzed':
      return {
        label: t('bestiary.stage_analyzed', 'Analyzed'),
        icon: Shield,
        iconClass: 'text-cyan-300',
        className: 'bg-cyan-950/70 text-cyan-200 border-cyan-600/60',
      };
    default:
      return {
        label: t('bestiary.stage_sighted', 'Sighted'),
        icon: Eye,
        iconClass: 'text-emerald-300',
        className: 'bg-emerald-950/60 text-emerald-200 border-emerald-700/55',
      };
  }
};

const CodexBestiaryModal = ({
  isOpen,
  onClose,
  entry,
  scenario,
  defaultGenreFamily,
  includeAllGenres = false,
  t,
}) => {
  if (!isOpen || !entry) return null;

  const stage = entry.unlock_stage || 'sighted';
  const stageMeta = getStageBadge(stage, t);
  const StageIcon = stageMeta.icon;
  const isAnalyzed = stage === 'analyzed' || stage === 'mastered';
  const isMastered = stage === 'mastered';
  const showLiveMasteryPerk = isMastered && entry.mastery_perk_active !== false;
  const elemScenario = scenario || entry.genre_family || defaultGenreFamily;
  const habitats = Array.isArray(entry.biomes) ? entry.biomes.map(formatToken).filter(Boolean) : [];
  const weaknesses = Array.isArray(entry.weaknesses) ? entry.weaknesses.filter(Boolean) : [];
  const resistances = Array.isArray(entry.resistances) ? entry.resistances.filter(Boolean) : [];
  const immunities = Array.isArray(entry.immunities) ? entry.immunities.filter(Boolean) : [];
  const roles = Array.isArray(entry.allowed_roles) ? entry.allowed_roles.filter(Boolean) : [];
  const moves = Array.isArray(entry.observed_moves)
    ? entry.observed_moves.map(resolveMoveLabel).filter(Boolean)
    : [];
  const salvage = Array.isArray(entry.salvage_drops) ? entry.salvage_drops.filter(Boolean) : [];

  return (
    <AcrylicModal
      isOpen={isOpen}
      onClose={onClose}
      label={entry.name || t('bestiary.tab_bestiary', 'Bestiary')}
      maxWidthClass="max-w-2xl"
      zIndexClass="z-[60]"
    >
      {/* Header */}
      <div className="px-4 py-3 border-b border-fantasy-border/35 flex items-start justify-between gap-3 shrink-0">
        <div className="min-w-0 flex-1 space-y-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <StageIcon size={16} className={`${stageMeta.iconClass} shrink-0`} aria-hidden="true" />
            <h2 className="font-rpg font-bold text-sm sm:text-base text-gray-100 leading-snug break-words">
              {entry.name}
            </h2>
            <span className={`hk-chip text-[11px] font-mono uppercase border font-semibold ${stageMeta.className}`}>
              {stageMeta.label}
            </span>
            {includeAllGenres && entry.genre_family && (
              <span className="hk-chip text-[11px] font-mono text-gray-200 border border-fantasy-border/50">
                {formatToken(entry.genre_family)}
              </span>
            )}
          </div>
          <div className="flex flex-wrap gap-x-3 gap-y-0.5 text-xs font-mono text-gray-300">
            <span>{t('bestiary.sightings_label', 'Sighted')}: {entry.times_sighted || 0}</span>
            <span>{t('bestiary.defeats_label', 'Defeated')}: {entry.times_defeated || 0}</span>
            <span>{t('bestiary.pacified_label', 'Pacified')}: {entry.times_pacified || 0}</span>
          </div>
        </div>

        <button
          type="button"
          onClick={onClose}
          aria-label={t('common.close', 'Close')}
          title={t('common.close', 'Close')}
          className="hk-icon-btn h-8 min-w-8 shrink-0"
        >
          <X size={16} aria-hidden="true" />
        </button>
      </div>

      {/* Body */}
      <div className="flex-initial min-h-0 overflow-y-auto overscroll-contain p-4 space-y-1 text-xs">
        {showLiveMasteryPerk && (
          <div className="flex flex-wrap items-center gap-1.5 px-3 py-2 rounded-lg bg-emerald-950/55 text-emerald-100 border border-emerald-500/55 font-mono text-xs font-semibold mb-2">
            <Award size={14} className="text-amber-300 shrink-0" aria-hidden="true" />
            <span>
              {t('bestiary.mastery_perk_active', 'Round-1 Weakness Recognition · +5% Crit / +1 Parley Active')}
            </span>
          </div>
        )}

        {entry.lore && (
          <section className="hk-flat-section">
            <p className="text-xs text-gray-200 leading-relaxed">{entry.lore}</p>
          </section>
        )}

        <section className="hk-flat-section space-y-2">
          <div className="flex flex-wrap gap-1.5 font-mono">
            {entry.body_plan && entry.body_plan !== 'unknown' && (
              <span className="hk-chip text-[11px] text-gray-200 border border-fantasy-border/50">
                {t('bestiary.body_plan_label', 'Body Plan')}: {formatToken(entry.body_plan)}
              </span>
            )}
            {entry.gear_mode && entry.gear_mode !== 'unknown' && (
              <span className="hk-chip text-[11px] text-gray-200 border border-fantasy-border/50">
                {t('bestiary.gear_mode_label', 'Equipment')}: {formatToken(entry.gear_mode)}
              </span>
            )}
            {entry.size_class && entry.size_class !== 'unknown' && (
              <span className="hk-chip text-[11px] text-gray-200 border border-fantasy-border/50">
                {t('bestiary.size_label', 'Size')}: {formatToken(entry.size_class)}
              </span>
            )}
            {entry.locomotion && entry.locomotion !== 'unknown' && (
              <span className="hk-chip text-[11px] text-gray-200 border border-fantasy-border/50">
                {t('bestiary.locomotion_label', 'Movement')}: {formatToken(entry.locomotion)}
              </span>
            )}
          </div>
          <div className="text-xs text-gray-300">
            <span>{t('bestiary.habitat_label', 'Habitat')}: </span>
            <span className="text-gray-100">
              {habitats.length > 0 ? habitats.join(', ') : t('bestiary.unknown_habitat', 'Unknown territory')}
            </span>
          </div>
        </section>

        {!isAnalyzed ? (
          <section className="hk-flat-section">
            <p className="text-xs text-gray-200 leading-relaxed">
              {t('bestiary.analyze_hint', 'Analyze in combat, trigger elemental hits, or defeat specimens to reveal affinities, roles, and moves.')}
            </p>
          </section>
        ) : (
          <>
            <section className="hk-flat-section space-y-2 font-mono">
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="text-xs text-gray-300">{t('bestiary.weaknesses_label', 'Weaknesses')}:</span>
                {weaknesses.length > 0 ? (
                  weaknesses.map((elem) => (
                    <span
                      key={`w-${elem}`}
                      className="hk-chip text-[11px] bg-rose-950/65 text-rose-200 border border-rose-700/55 font-semibold"
                    >
                      {resolveElementLabel(t, elem, elemScenario)}
                    </span>
                  ))
                ) : (
                  <span className="text-xs text-gray-300">{t('bestiary.none_recorded', 'None')}</span>
                )}
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="text-xs text-gray-300">{t('bestiary.resistances_label', 'Resistances')}:</span>
                {resistances.length > 0 ? (
                  resistances.map((elem) => (
                    <span
                      key={`r-${elem}`}
                      className="hk-chip text-[11px] bg-sky-950/65 text-sky-200 border border-sky-700/55"
                    >
                      {resolveElementLabel(t, elem, elemScenario)}
                    </span>
                  ))
                ) : (
                  <span className="text-xs text-gray-300">{t('bestiary.none_recorded', 'None')}</span>
                )}
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="text-xs text-gray-300">{t('bestiary.immunities_label', 'Immunities')}:</span>
                {immunities.length > 0 ? (
                  immunities.map((elem) => (
                    <span
                      key={`i-${elem}`}
                      className="hk-chip text-[11px] bg-purple-950/65 text-purple-200 border border-purple-700/55"
                    >
                      {resolveElementLabel(t, elem, elemScenario)}
                    </span>
                  ))
                ) : (
                  <span className="text-xs text-gray-300">{t('bestiary.none_recorded', 'None')}</span>
                )}
              </div>
            </section>

            {roles.length > 0 && (
              <section className="hk-flat-section flex flex-wrap items-center gap-1.5 font-mono">
                <span className="text-xs text-gray-300">{t('bestiary.typical_roles_label', 'Combat Roles')}:</span>
                {roles.map((roleId) => (
                  <span
                    key={roleId}
                    className="hk-chip text-[11px] bg-cyan-950/60 text-cyan-200 border border-cyan-700/50"
                  >
                    {getRoleLabel(t, roleId)}
                  </span>
                ))}
              </section>
            )}

            {moves.length > 0 && (
              <section className="hk-flat-section flex flex-wrap items-center gap-1.5 font-mono">
                <span className="text-xs text-gray-300">{t('bestiary.observed_moves_label', 'Observed Moves')}:</span>
                {moves.map((mv) => (
                  <span
                    key={mv}
                    className="hk-chip text-[11px] bg-amber-950/55 text-amber-200 border border-amber-700/50"
                  >
                    {mv}
                  </span>
                ))}
              </section>
            )}

            {isMastered && (
              <section className="hk-flat-section space-y-2 font-mono">
                <div className="text-xs text-amber-200">
                  {t('bestiary.highest_tier_label', 'Highest Tier')}: T{entry.highest_tier_seen || 1}
                </div>
                {salvage.length > 0 && (
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="text-xs text-gray-300">
                      {t('bestiary.salvage_drops_label', 'Salvage & Loot Profile')}:
                    </span>
                    {salvage.map((drop) => (
                      <span
                        key={drop}
                        className="hk-chip text-[11px] bg-emerald-950/55 text-emerald-200 border border-emerald-700/50"
                      >
                        {drop}
                      </span>
                    ))}
                  </div>
                )}
              </section>
            )}
          </>
        )}
      </div>
    </AcrylicModal>
  );
};

export default CodexBestiaryModal;

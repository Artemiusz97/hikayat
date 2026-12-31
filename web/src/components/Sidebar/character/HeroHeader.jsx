import { memo } from 'react';
import { useTranslation } from 'react-i18next';
import { Crown, Heart, Pencil, Ruler, Sparkles, Zap } from 'lucide-react';
import CurrencyBadge from '../../Common/CurrencyBadge';
import {
  formatAgeCategory,
  formatGender,
  formatPhysique,
  formatRace,
  formatStature,
  normalizePlayerAgeGroupClient,
} from '../../../utils/npcDemographics';
import { formatFusedRear } from '../../../utils/anatomyOptions';
import { ADULT_AGE_GROUP_SET, formatFusedAsset } from './characterSheetUtils';

const StatBar = ({ label, current, max, color, icon: Icon, extraText, valueText = null }) => {
  const safeCurrent = Math.max(0, current || 0);
  const safeMax = Math.max(1, max || 1);
  const pct = Math.min(100, Math.round((safeCurrent / safeMax) * 100));

  return (
    <div className="space-y-1">
      <div className="flex flex-wrap justify-between items-center gap-x-2 gap-y-0.5 text-xs">
        <div className="flex items-center gap-1.5 font-semibold text-gray-200 uppercase tracking-wider">
          <Icon size={13} className={color.text} aria-hidden="true" />
          <span>{label}</span>
        </div>
        <div className="flex items-center gap-1.5">
          {extraText && (
            <span className="text-[11px] font-mono tabular-nums text-cyan-300 font-semibold">
              {extraText}
            </span>
          )}
          {valueText ? (
            <span className="font-mono tabular-nums text-gray-100 font-semibold text-xs">
              {valueText}
            </span>
          ) : (
            <>
              <span className="font-mono tabular-nums text-gray-100 font-semibold text-xs">
                {safeCurrent} / {safeMax}
              </span>
              <span className="text-[11px] font-mono tabular-nums text-gray-300 font-medium">
                ({pct}%)
              </span>
            </>
          )}
        </div>
      </div>
      <div className="h-2 w-full bg-gray-900/55 rounded-full overflow-hidden border border-fantasy-border/45 p-0.5">
        <div
          className={`h-full ${color.bg} rounded-full transition-all duration-500 ease-out`}
          style={{ width: `${pct}%` }}
        />
      </div>
    </div>
  );
};

const HeroHeader = memo(function HeroHeader({
  character,
  scenario,
  playerProfile,
  isAgeLocked,
  isAdultFieldAgent,
  isNsfw,
  isMale,
  isFemale,
  feralRearExcluded,
  charStature,
  charPhysique,
  aptitudeLabel,
  aptitudeIsApex,
  tempHp,
  charLevelNum,
  nextLevelXp,
  xpPct,
  onOpenAppearanceModal,
}) {
  const { t } = useTranslation();

  const genderInfo = character.gender ? formatGender(character.gender, t) : null;
  const agePill = (() => {
    const rawAgeForBadge = character?.age_group || character?.appearance?.age_group || '';
    const normRawForBadge = rawAgeForBadge ? normalizePlayerAgeGroupClient(rawAgeForBadge) : '';
    const displayAgeGroup = isAgeLocked
      ? (playerProfile?.age_group || playerProfile?.age_bracket || 'teen')
      : isAdultFieldAgent && !ADULT_AGE_GROUP_SET.has(normRawForBadge)
        ? (ADULT_AGE_GROUP_SET.has(normalizePlayerAgeGroupClient(playerProfile?.age_group))
            ? playerProfile?.age_group
            : 'young_adult')
        : (rawAgeForBadge || playerProfile?.age_group || playerProfile?.age_bracket || '');
    const ageBadgeInfo = formatAgeCategory(displayAgeGroup, t);
    if (!playerProfile?.badge_label && !ageBadgeInfo) return null;

    if (playerProfile?.is_student && playerProfile?.student_grade) {
      const baseAgeLabel = ageBadgeInfo?.label || playerProfile.badge_label || '';
      return {
        text: `${baseAgeLabel} • ${playerProfile.student_grade}`,
        style: 'bg-sky-950/60 border-sky-700/55 text-sky-200',
      };
    }

    const roleSuffix = playerProfile?.is_student
      ? ` • ${t('scene.student_tag', 'Student')}`
      : playerProfile?.is_adult_field_agent
        ? ` • ${t('character.role_field_agent', 'Field Agent')}`
        : '';
    const badgeText = ageBadgeInfo
      ? `${ageBadgeInfo.label}${roleSuffix}`
      : (playerProfile?.badge_label || '');
    const badgeStyle = playerProfile?.is_student
      ? 'bg-sky-950/60 border-sky-700/55 text-sky-200'
      : playerProfile?.is_adult_field_agent
        ? 'bg-emerald-950/60 border-emerald-700/55 text-emerald-200'
        : (ageBadgeInfo?.pillClass || 'bg-emerald-950/60 border-emerald-700/55 text-emerald-200');
    return { text: badgeText, style: badgeStyle };
  })();

  const buildText = [formatStature(charStature, t), formatPhysique(charPhysique, t)]
    .filter(Boolean)
    .join(' • ');

  return (
    <div className="space-y-2 pb-2 border-b border-fantasy-border/35">
      {/* Identity Row */}
      <div className="flex items-start gap-2.5">
        <div className="grid place-items-center w-9 h-9 rounded-full bg-fantasy-accent/15 border border-fantasy-accent/30 text-fantasy-accent font-bold text-sm shrink-0 mt-0.5">
          {(character.name || '?').charAt(0).toUpperCase()}
        </div>
        <div className="min-w-0 flex-1 space-y-0.5">
          <h2 className="hk-display font-bold text-base text-gray-100 leading-tight break-words">
            {character.name}
          </h2>
          <div className="flex flex-wrap items-center gap-1.5 text-xs text-gray-300 leading-snug">
            <span title={`Lv.${charLevelNum} ${character.char_class || character.class_name || 'Adventurer'}`}>
              <span className="text-fantasy-accent font-semibold">Lv.{charLevelNum}</span>{' '}
              {character.char_class || character.class_name || 'Adventurer'}
            </span>
            {aptitudeLabel && (
              <span
                data-testid="aptitude-crest-pill"
                className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full border text-[11px] font-semibold leading-snug ${
                  aptitudeIsApex
                    ? 'bg-amber-500/20 border-amber-400/70 text-amber-200'
                    : 'bg-indigo-950/60 border-indigo-600/50 text-indigo-200'
                }`}
              >
                {aptitudeIsApex ? (
                  <Crown size={11} className="text-amber-300 shrink-0" aria-hidden="true" />
                ) : (
                  <Sparkles size={11} className="text-indigo-300 shrink-0" aria-hidden="true" />
                )}
                <span>{aptitudeLabel}</span>
              </span>
            )}
          </div>
        </div>
        <CurrencyBadge
          amount={character.gold !== undefined ? character.gold : 0}
          scenario={scenario || character?.scenario}
          size="sm"
        />
      </div>

      {/* Compact Identity & Appearance Chip Strip */}
      <div className="flex flex-wrap items-center gap-1.5 text-xs">
        {character.race && (
          <span className="hk-chip text-gray-200">{formatRace(character.race, t)}</span>
        )}
        {genderInfo && (
          <span className="hk-chip text-gray-200">
            {`${genderInfo.symbol ? `${genderInfo.symbol} ` : ''}${genderInfo.label}`}
          </span>
        )}
        {agePill && (
          <span className={`px-2 py-0.5 rounded-full border font-semibold text-xs leading-snug ${agePill.style}`}>
            {agePill.text}
          </span>
        )}
        <button
          type="button"
          onClick={onOpenAppearanceModal}
          className="hk-chip cursor-pointer bg-fantasy-accent/12 hover:bg-fantasy-accent/22 border border-fantasy-accent/40 text-amber-200 font-semibold transition-colors"
          title={t('character.customize_build_tooltip', 'Click to customize height & physique')}
        >
          <Ruler size={11} className="text-amber-300 shrink-0" aria-hidden="true" />
          <span>{buildText}</span>
          <Pencil size={10} className="text-amber-300/90 shrink-0" aria-hidden="true" />
        </button>

        {isNsfw && (isFemale || Boolean(character.appearance?.breast_size || character.breast_size)) && (
          <button
            type="button"
            onClick={onOpenAppearanceModal}
            className="px-2 py-0.5 rounded-full bg-pink-950/60 hover:bg-pink-900/75 border border-pink-700/60 text-pink-200 font-semibold text-xs leading-snug transition-colors cursor-pointer"
            title={t('character.customize_breast_tooltip', 'Click to customize breast size & tactile flavor')}
          >
            {`${t('anatomy.breast_size', 'Breast Size')}: ${formatFusedAsset(
              character.appearance?.breast_size || character.breast_size || 'Modest B-Cup',
              character.appearance?.asset_texture || character.asset_texture || '',
              false,
              t
            )}`}
          </button>
        )}
        {isNsfw && isMale && (
          <button
            type="button"
            onClick={onOpenAppearanceModal}
            className="px-2 py-0.5 rounded-full bg-purple-950/60 hover:bg-purple-900/75 border border-purple-700/60 text-purple-200 font-semibold text-xs leading-snug transition-colors cursor-pointer"
            title={t('character.customize_penis_tooltip', 'Click to customize penis size & tactile flavor')}
          >
            {`${t('anatomy.penis_size', 'Penis Size')}: ${formatFusedAsset(
              character.appearance?.penis_size || character.penis_size || 'Average',
              character.appearance?.asset_texture || character.asset_texture || '',
              true,
              t
            )}`}
          </button>
        )}
        {isNsfw && !feralRearExcluded && (
          <button
            type="button"
            onClick={onOpenAppearanceModal}
            className="px-2 py-0.5 rounded-full bg-rose-950/60 hover:bg-rose-900/75 border border-rose-700/60 text-rose-200 font-semibold text-xs leading-snug transition-colors cursor-pointer"
            title={t('character.customize_rear_tooltip', 'Click to customize rear size & tactile flavor')}
          >
            {`${t('anatomy.rear_size', 'Rear')}: ${
              formatFusedRear(
                character.appearance?.rear_size || character.rear_size || 'average',
                character.appearance?.rear_texture || character.rear_texture || '',
                t
              ).label || (character.appearance?.rear_size || character.rear_size || 'average')
            }`}
          </button>
        )}
      </div>

      {/* Unified Vitals Strip */}
      <div className="space-y-1.5 pt-0.5">
        <StatBar
          label={t('stats.hp')}
          current={character.hp}
          max={character.max_hp}
          icon={Heart}
          color={{ text: 'text-health', bg: 'bg-health' }}
          extraText={tempHp > 0 ? `+${tempHp} ${t('inventory.shield', 'Shield')}` : null}
        />
        <StatBar
          label={t('stats.mp')}
          current={character.mp}
          max={character.max_mp}
          icon={Zap}
          color={{ text: 'text-mana', bg: 'bg-mana' }}
        />
        <StatBar
          label={t('stats.xp')}
          current={character.xp || 0}
          max={nextLevelXp}
          icon={Sparkles}
          color={{ text: 'text-purple-300', bg: 'bg-purple-500' }}
          valueText={`${character.xp || 0} / ${nextLevelXp} XP (${xpPct}%)`}
        />
      </div>
    </div>
  );
});

export default HeroHeader;

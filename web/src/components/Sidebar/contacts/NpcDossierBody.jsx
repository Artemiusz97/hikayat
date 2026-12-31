import { Fragment, useId, useRef, useState } from 'react';
import { HelpCircle, Scroll } from 'lucide-react';
import AnchoredPopover from '../../Common/AnchoredPopover';
import KnownRoutineCard from './KnownRoutineCard';
import KnownWardrobeCard from './KnownWardrobeCard';
import IntimateDossierPanel from './IntimateDossierPanel';
import OperativeCombatDossierCard from './OperativeCombatDossierCard';
import { formatAgeCategory, formatPhysique, formatRace, formatStature, formatTitle } from '../../../utils/npcDemographics';
import { resolveNpcSocialProfile } from '../../../utils/npcSocialSlots';
import {
  formatAssetTexture,
  isFemaleGender,
  isMaleGender,
  normalizeAssetTextureClient,
  stripTextureFromSizeClient,
} from '../../../utils/anatomyOptions';

export const DOSSIER_TABS = [
  { id: 'persona', icon: '👤', shortKey: 'contacts.tab_persona_short', shortLabel: 'Persona', fullKey: 'contacts.tab_persona', fullLabel: 'Persona' },
  { id: 'history', icon: '📜', shortKey: 'contacts.tab_history_short', shortLabel: 'History', fullKey: 'contacts.tab_history', fullLabel: 'Shared History' },
  { id: 'relations', icon: '🌳', shortKey: 'contacts.tab_relations_short', shortLabel: 'Relations', fullKey: 'contacts.tab_relations', fullLabel: 'Relations & Family' },
  { id: 'intimate', icon: '🔥', shortKey: 'contacts.tab_intimacy_short', shortLabel: 'Intimacy', fullKey: 'contacts.tab_intimacy', fullLabel: 'Intimate Dossier' },
];

const DOSSIER_SPECIAL_ATTRIBUTES = [
  { code: 'STR', group: 'body', labelKey: 'stats.str', fallback: 'Strength' },
  { code: 'PER', group: 'mind', labelKey: 'stats.per', fallback: 'Perception' },
  { code: 'END', group: 'body', labelKey: 'stats.end', fallback: 'Endurance' },
  { code: 'CHA', group: 'mind', labelKey: 'stats.cha', fallback: 'Charisma' },
  { code: 'INT', group: 'mind', labelKey: 'stats.int', fallback: 'Intelligence' },
  { code: 'AGI', group: 'body', labelKey: 'stats.agi', fallback: 'Agility' },
  { code: 'LUK', group: 'fate', labelKey: 'stats.luk', fallback: 'Luck' },
];

export const isStudentNpc = (npc, basic = {}) => {
  if (npc?.is_student !== undefined) return Boolean(npc.is_student);
  const gradeStr = String(basic?.grade || npc?.grade || '').trim().toLowerCase();
  const srtStr = String(npc?.social_role_type || basic?.social_role_type || '').trim().toLowerCase();
  if (['citizen', 'adult', 'faculty', 'staff', 'civilian'].includes(gradeStr)) return false;
  if (['adult_service', 'faculty_staff'].includes(srtStr)) return false;
  if (['freshman', 'sophomore', 'junior', 'senior', 'student', 'classmate'].some(k => gradeStr.includes(k))) return true;
  if (srtStr === 'student_peer') return true;
  return false;
};

export const formatPersonEntity = (item) => {
  if (!item) return '';
  if (typeof item === 'string') return item;
  const name = item.name || item.title || 'Unknown';
  const role = item.role || item.closeness || item.type || item.grade || item.relationship_type || '';
  return role ? `${name} (${role})` : name;
};

const isEmptyAffil = (v) =>
  !v || ['none', 'unaffiliated', 'unknown', 'general'].includes(String(v).trim().toLowerCase());

// Club (school-only) and faction/agency are separate axes: student agents carry both.
export const resolveAffiliations = (npc, basic = {}) => {
  const isStudent = isStudentNpc(npc, basic);
  const club = isStudent && !isEmptyAffil(basic.club || npc?.club) ? String(basic.club || npc.club) : '';
  const rawFaction =
    npc?.faction_affiliation ||
    npc?.faction_name ||
    basic.faction_name ||
    basic.faction ||
    basic.affiliation ||
    npc?.affiliation ||
    '';
  const faction =
    !isEmptyAffil(rawFaction) && String(rawFaction).trim().toLowerCase() !== club.trim().toLowerCase()
      ? String(rawFaction)
      : '';
  return { isStudent, club, faction };
};

// Age group badge label, e.g. "Teen · Student", "Teen", "Adult".
export const resolveAgeGroupLabel = (npc, basic = {}, isStudent = false, t = null) => {
  const agInfo = formatAgeCategory(npc?.age_group || basic.age_group, t);
  if (!agInfo) return '';
  if (agInfo.key === 'teen' && isStudent) {
    const studentText = typeof t === 'function' ? t('scene.student_tag', 'Student') : 'Student';
    return `${agInfo.label} · ${studentText}`;
  }
  return agInfo.label;
};

export const isRedundantAgentTierGrade = (gradeVal, isSpecialAgent, isNonAgentTag = false) => {
  if ((!isSpecialAgent && !isNonAgentTag) || !gradeVal) return false;
  return /\btier\b|\boperative\b|\bagent\b/i.test(String(gradeVal));
};

const formatTraitLikeText = (item) => {
  if (!item) return '';
  if (typeof item === 'string') return item;
  return item.trait || item.preference || item.dislike || item.name || item.label || '';
};

const ROMANTIC_KEYWORDS = [
  'kiss', 'confess', 'date', 'intercourse', 'oral', 'manual', 'anal', 'virgin',
  'intimate', 'bedroom', 'made love', 'make love', 'slept together',
  'affectionate', 'tender', 'romantic', 'romance', 'caress', 'embrace', 'cuddle',
  'passionate', 'passion',
];

export const defaultBulletRenderer = (lines, t = null) => {
  if (!lines || !lines.length) return null;
  const unknownLabel = typeof t === 'function' ? t('common.unknown', 'Unknown') : 'Unknown';
  return (
    <div className="space-y-1">
      {lines.map((line, idx) => {
        let clean = String(line).replace(/^[•\-*]\s*/, '').trim();
        clean = clean.replace(/\bNude\s*\/\s*Beige\b/gi, 'Beige / Skin-Tone');
        const match = clean.match(/^\*\*([^*]+)\*\*:\s*(.*)$/) || clean.match(/^([^:]+):\s*(.*)$/);
        if (match) {
          const [, label, val] = match;
          const isUnknown = /^\*?unknown\*?$/i.test(val.trim());
          return (
            <div key={idx} className="leading-relaxed text-gray-300 text-xs">
              • <strong className="text-gray-100">{label}</strong>:{' '}
              {isUnknown ? (
                <span className="text-gray-400 italic">{unknownLabel}</span>
              ) : (
                <span>{val}</span>
              )}
            </div>
          );
        }
        return (
          <div key={idx} className="leading-relaxed text-gray-300 text-xs">
            • {clean}
          </div>
        );
      })}
    </div>
  );
};

const NpcDossierBody = ({
  npc,
  npcKey,
  session,
  t,
  isBlocked = false,
  isDeceased = false,
  isInParty = false,
  isSpecialAgent = false,
  isCivilianTag = false,
  isFolkloreLocalTag = false,
  isDebugRevealed = false,
  hideDebugBadges = false,
  sourceKind: _sourceKind = 'contact',
  activeTab = 'persona',
  onTabChange,
  topSlot = null,
  headerRole = '',
  renderBulletPoints = defaultBulletRenderer,
  findLinkedPerson = null,
  renderLinkedPerson = null,
  onJumpToPerson = null,
}) => {
  const tabRefs = useRef({});
  const unlockHelpBtnRef = useRef(null);
  const [unlockHelpOpen, setUnlockHelpOpen] = useState(false);
  const tabIdPrefix = useId();
  const basic = npc?.basic_info || {};
  const appearance = npc?.appearance || {};
  const familyTree = npc?.family_tree || {};
  const relations = npc?.relations || {};
  const score = npc?.relationship_score ?? npc?.affinity_score ?? npc?.affinity ?? 0;
  const infoLevel = npc?.info_level ?? 0;
  const skillMod = npc?.skill_modifier ?? Math.floor(Math.max(0, score) / 20);
  const traits = npc?.unlocked_traits || npc?.traits || [];
  const maskedSlot = t('social.masked_slot', '???');

  const {
    hobbyEntries,
    preferences,
    dislikes,
    maskedTopicCount,
    maskedSeasonalCount,
    hasSocialProfileSlots,
  } = resolveNpcSocialProfile(npc, session, t);

  const rawGender = String(basic.gender || npc?.gender || appearance.gender || '').trim();
  const isMale = isMaleGender(rawGender);
  const isFemale = isFemaleGender(rawGender);
  const isNsfwScenario = Boolean(
    session?.is_nsfw ||
    npc?.is_nsfw ||
    (session?.scenario && String(session.scenario).toLowerCase().includes('nsfw')) ||
    (Array.isArray(session?.scenario_tags) && session.scenario_tags.includes('nsfw'))
  );
  const visibleTabs = isNsfwScenario ? DOSSIER_TABS : DOSSIER_TABS.filter((tb) => tb.id !== 'intimate');
  const effectiveActiveTab = visibleTabs.some((tb) => tb.id === activeTab) ? activeTab : visibleTabs[0].id;

  const handleDossierTabKeyDown = (e) => {
    const idx = visibleTabs.findIndex(tb => tb.id === effectiveActiveTab);
    if (idx === -1) return;
    let nextIdx = idx;
    if (e.key === 'ArrowRight') nextIdx = (idx + 1) % visibleTabs.length;
    else if (e.key === 'ArrowLeft') nextIdx = (idx - 1 + visibleTabs.length) % visibleTabs.length;
    else if (e.key === 'Home') nextIdx = 0;
    else if (e.key === 'End') nextIdx = visibleTabs.length - 1;
    else return;
    e.preventDefault();
    const nextTab = visibleTabs[nextIdx];
    onTabChange?.(nextTab.id);
    tabRefs.current[`${npcKey}:${nextTab.id}`]?.focus();
  };

  const fallbackRenderLinkedPerson = (item, textClassName = '') => {
    if (!item) return null;
    if (typeof item === 'object' && item.locked) {
      return <span className="text-gray-400 italic">{item.message}</span>;
    }
    const label = formatPersonEntity(item);
    const matchObj = findLinkedPerson ? findLinkedPerson(item) : null;
    if (!matchObj || !onJumpToPerson) {
      return <span className={textClassName}>{label}</span>;
    }
    const rawName = typeof item === 'string' ? label : (item.name || item.title || label);
    const roleSuffix =
      typeof item === 'object'
        ? (item.role || item.closeness || item.type || item.grade || item.relationship_type || '')
        : '';
    return (
      <span className={textClassName}>
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            onJumpToPerson(matchObj);
          }}
          className="underline decoration-dotted underline-offset-2 hover:text-fantasy-accent transition-colors cursor-pointer font-semibold focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-fantasy-accent rounded-xs"
        >
          {rawName}
        </button>
        {roleSuffix ? ` (${roleSuffix})` : ''}
      </span>
    );
  };

  const linkPerson = renderLinkedPerson || fallbackRenderLinkedPerson;

  const resolvedHeaderRole =
    headerRole ||
    npc?.public_role ||
    basic.public_role ||
    basic.role ||
    basic.occupation ||
    npc?.role ||
    '';

  return (
    <div className="space-y-1.5 pt-1.5 border-t border-fantasy-border/35 text-xs text-gray-200">
      {isBlocked && (
        <div className="p-2.5 rounded-lg border border-red-800/60 bg-red-950/35 text-red-200 text-xs leading-snug">
          🚫 {t('phone.blocked_notice', 'This contact has blocked your number due to hostility. Reconcile with them in person first.')}
        </div>
      )}

      {topSlot}

      {/* Dossier Folder Tabs */}
      <div className="hk-dossier-tabs-wrap">
        <div
          role="tablist"
          aria-label={`${npc?.name || 'NPC'} dossier sections`}
          onKeyDown={handleDossierTabKeyDown}
          className={`grid ${visibleTabs.length === 4 ? 'grid-cols-4' : 'grid-cols-3'} border-b border-fantasy-border/60 pt-0.5 px-0.5 gap-1 items-end select-none`}
        >
          {visibleTabs.map(tb => {
            const isActive = effectiveActiveTab === tb.id;
            const shortLbl = t(tb.shortKey, tb.shortLabel);
            const fullLbl = t(tb.fullKey, tb.fullLabel);
            return (
              <button
                key={tb.id}
                id={`${tabIdPrefix}-tab-${tb.id}`}
                ref={(el) => {
                  tabRefs.current[`${npcKey}:${tb.id}`] = el;
                }}
                type="button"
                role="tab"
                aria-selected={isActive}
                tabIndex={isActive ? 0 : -1}
                title={fullLbl}
                onClick={(e) => {
                  e.stopPropagation();
                  onTabChange?.(tb.id);
                }}
                className={`hk-dossier-tab min-w-0 py-1.5 px-1 text-xs font-bold transition-all flex items-center justify-center gap-1 rounded-t-md relative cursor-pointer border-t border-x ${
                  isActive
                    ? 'text-fantasy-accent border-fantasy-border/60 border-b-transparent -mb-px z-10'
                    : 'text-gray-300 hover:text-gray-100 border-transparent border-b border-b-fantasy-border/60'
                }`}
              >
                <span className="text-xs shrink-0">{tb.icon}</span>
                <span className="text-[11px] font-semibold leading-snug whitespace-normal text-center">
                  <span className="hk-dossier-tab-full">{fullLbl}</span>
                  <span className="hk-dossier-tab-short">{shortLbl}</span>
                </span>
              </button>
            );
          })}
        </div>

        {/* Folder Panel Content Body — strictly tab-isolated, flat frosted layout */}
        <div
          role="tabpanel"
          aria-labelledby={`${tabIdPrefix}-tab-${effectiveActiveTab}`}
          className="hk-dossier-compact pt-1.5 text-xs"
        >
          {/* SUBTAB 1: PERSONA */}
          {effectiveActiveTab === 'persona' && (() => {
            const eyeColor = appearance.eye_color || appearance.eyes;
            const hairColor = appearance.hair_color;
            const hairLength = appearance.hair_length;
            const hairStyle = appearance.hair_style;
            const coatColor =
              appearance.coat_color ||
              appearance.fur_color ||
              appearance.scale_color ||
              appearance.feather_color ||
              appearance.coat;
            const skinColor = appearance.skin_color || appearance.skin;
            const skinType = appearance.skin_type;
            const stature = appearance.stature || appearance.height;
            const physique = appearance.physique;
            const distinctiveFeatures = appearance.distinctive_features || appearance.features || appearance.marks;
            const outfitStyle = appearance.outfit_style || appearance.outfit || appearance.clothing;
            const mannerisms = basic.mannerisms || appearance.mannerisms || npc?.mannerisms;

            const hairParts = [hairLength ? formatTitle(hairLength) : null, hairStyle ? formatTitle(hairStyle) : null]
              .filter(Boolean)
              .join(', ');
            const hairDesc = hairParts
              ? (hairColor ? `${hairParts} • ${formatTitle(hairColor)}` : hairParts)
              : (hairColor ? formatTitle(hairColor) : '');

            let coatOrSkin = '';
            if (coatColor) {
              coatOrSkin = formatTitle(coatColor) + (skinType ? ` (${formatTitle(skinType)})` : '');
            } else if (skinColor) {
              coatOrSkin = formatTitle(skinColor) + (skinType ? ` (${formatTitle(skinType)})` : '');
            } else if (skinType) {
              coatOrSkin = formatTitle(skinType);
            }

            const buildParts = [stature ? formatStature(stature, t) : null, physique ? formatPhysique(physique, t) : null].filter(Boolean);
            const buildDesc = buildParts.join(' • ');
            const featuresDesc = distinctiveFeatures ? formatTitle(distinctiveFeatures) : '';
            const outfitDesc = !npc?.known_wardrobe && outfitStyle ? formatTitle(outfitStyle) : '';

            const canShowMaleSize =
              isMale &&
              Boolean(isDebugRevealed || npc.revealed_flags?.intimate_revealed || appearance.intimate_revealed) &&
              Boolean(appearance.penis_size) &&
              appearance.penis_size.toLowerCase() !== 'unknown';
            const hasPhysicalAttributes = Boolean(
              eyeColor ||
              hairDesc ||
              coatOrSkin ||
              buildDesc ||
              featuresDesc ||
              outfitDesc ||
              (isNsfwScenario && (isMale ? canShowMaleSize : (appearance.breast_size || !isMale)))
            );
            const hasIntrinsicCard = Boolean(npc?.intrinsic_dossier && typeof npc.intrinsic_dossier === 'object');

            return (
              <div>
                {skillMod > 0 && (
                  <div className="flex flex-wrap items-center gap-1.5 pb-1">
                    <span className="text-[11px] px-2 py-0.5 rounded bg-emerald-950/50 text-emerald-200 border border-emerald-700/40 font-mono font-medium">
                      {t('contacts.skill_modifier_badge', 'Skill Modifier: +{{mod}}', { mod: skillMod })}
                    </span>
                  </div>
                )}

                {hasIntrinsicCard && (() => {
                  const intr = npc.intrinsic_dossier;
                  const intrStage = Math.max(0, Math.min(2, Number(intr.stage ?? 0)));
                  const topTwo = intr.top_two_stats && typeof intr.top_two_stats === 'object' ? intr.top_two_stats : {};
                  const fullStats = intr.stats && typeof intr.stats === 'object' ? intr.stats : {};
                  const groupStats = intr.groups && typeof intr.groups === 'object' ? intr.groups : {};
                  const statureCueText =
                    intr.stature_cue || t('dossier.stature_cue_fallback', 'Composed figure of unreadable bearing.');
                  const unlockHintText =
                    intrStage === 0
                      ? t('dossier.stage_0_hint', 'Deepen rapport, examine carefully, or sharpen your perception to read their top strengths.')
                      : t('dossier.stage_1_hint', 'Top strengths read. Reach Affinity 50+, recruit, share a faction, or Combat Scan to reveal all 7 attributes.');

                  return (
                    <section
                      data-testid="npc-intrinsic-dossier-card"
                      data-dossier-stage={intrStage}
                      className="hk-flat-section text-xs space-y-1.5"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-1.5">
                        <span className="text-xs font-semibold text-gray-100 uppercase tracking-wider leading-snug">
                          {t('dossier.core_attributes_title', 'Core Attributes')}
                        </span>
                        <div className="flex flex-wrap items-center gap-1.5">
                          {intrStage >= 1 && intr.level !== null && intr.level !== undefined && (
                            <span
                              data-testid="dossier-level-badge"
                              className="text-[11px] font-mono font-bold px-2 py-0.5 rounded bg-fantasy-accent/15 text-fantasy-accent border border-fantasy-accent/40 leading-snug tabular-nums"
                            >
                              {t('dossier.level_badge', 'Lv. {{level}}', { level: intr.level })}
                            </span>
                          )}
                          {!hideDebugBadges && intr.debug_unmasked && (
                            <span
                              data-testid="dossier-debug-unmasked-badge"
                              className="text-[11px] font-mono font-bold px-1.5 py-0.5 rounded bg-purple-950/80 text-purple-200 border border-purple-600/60 leading-snug"
                            >
                              {t('dossier.debug_unmasked_badge', 'DEBUG · Unmasked')}
                            </span>
                          )}
                          {intrStage < 2 && (
                            <button
                              ref={unlockHelpBtnRef}
                              type="button"
                              onClick={() => setUnlockHelpOpen((prev) => !prev)}
                              aria-expanded={unlockHelpOpen}
                              aria-label={t('dossier.unlock_info_aria', 'Attribute reveal rules')}
                              className="hk-icon-btn h-6 min-w-6"
                            >
                              <HelpCircle size={14} className="text-gray-400" aria-hidden="true" />
                            </button>
                          )}
                        </div>
                      </div>

                      {intrStage < 2 && (
                        <AnchoredPopover
                          anchorRef={unlockHelpBtnRef}
                          open={unlockHelpOpen}
                          onClose={() => setUnlockHelpOpen(false)}
                          width={280}
                          label={t('dossier.unlock_info_aria', 'Attribute reveal rules')}
                        >
                          <p className="p-3 text-xs text-gray-200 leading-relaxed">{unlockHintText}</p>
                        </AnchoredPopover>
                      )}

                      <p
                        data-testid="dossier-stature-cue"
                        className="text-xs leading-snug text-gray-200"
                      >
                        {statureCueText}
                      </p>

                      <div
                        data-testid="dossier-special-row"
                        className="grid grid-cols-7 gap-1 items-stretch"
                      >
                        {DOSSIER_SPECIAL_ATTRIBUTES.map(({ code, group, labelKey, fallback }) => {
                          let rawVal = null;
                          if (intrStage >= 2) {
                            const fromGroup = groupStats?.[group]?.[code];
                            rawVal = fromGroup !== undefined && fromGroup !== null ? fromGroup : fullStats?.[code];
                          } else if (intrStage === 1 && Object.prototype.hasOwnProperty.call(topTwo, code)) {
                            rawVal = topTwo[code];
                          }
                          const isRevealed = rawVal !== null && rawVal !== undefined;
                          return (
                            <div
                              key={code}
                              data-testid={`dossier-stat-${code}`}
                              title={t(labelKey, fallback)}
                              className={`min-w-0 rounded-md border px-0.5 py-1 flex flex-col items-center justify-center gap-0.5 font-mono leading-none ${
                                isRevealed
                                  ? 'border-fantasy-accent/40 text-gray-100'
                                  : 'border-dashed border-fantasy-border/50 text-gray-400'
                              }`}
                            >
                              <span className="font-semibold text-[11px] uppercase tracking-tight leading-none">
                                {code}
                              </span>
                              <span
                                className={
                                  isRevealed
                                    ? 'text-xs font-bold text-fantasy-accent tabular-nums leading-none'
                                    : 'text-[11px] text-gray-400 leading-none'
                                }
                              >
                                {isRevealed ? rawVal : maskedSlot}
                              </span>
                            </div>
                          );
                        })}
                      </div>

                      {Boolean(intr?.hidden_stature_sensed) && (
                        <p
                          data-testid="dossier-hidden-stature-hint"
                          className="text-xs text-amber-200 italic leading-snug px-2 py-1 rounded bg-amber-950/35 border border-amber-500/35 break-words"
                        >
                          {t(
                            'dossier.hidden_stature_sensed',
                            'Deadeye intuition: their composure feels too practiced — there is more beneath the surface.'
                          )}
                        </p>
                      )}
                    </section>
                  );
                })()}

                {hasPhysicalAttributes && (() => {
                  const hasVitals = Boolean(
                    eyeColor || buildDesc || (isNsfwScenario && (isMale ? canShowMaleSize : (appearance.breast_size || !isMale)))
                  );
                  const hasDetails = Boolean(hairDesc || coatOrSkin || featuresDesc || outfitDesc);

                  return (
                    <section className="hk-flat-section text-xs space-y-1.5">
                      <span className="text-xs font-semibold text-gray-100 uppercase tracking-wider block">
                        {t('contacts.physical_appearance', '✨ Physical Appearance')}
                      </span>

                      {hasVitals && (
                        <div className="flex flex-wrap items-center gap-1">
                          {eyeColor && (
                            <span className="hk-chip text-[11px] text-gray-200">
                              <span className="text-gray-300">{t('contacts.eyes', '👁️ Eyes:')}</span>
                              <strong className="text-gray-100 font-medium">{formatTitle(eyeColor)}</strong>
                            </span>
                          )}
                          {buildDesc && (
                            <span className="hk-chip text-[11px] text-gray-200">
                              <span className="text-gray-300">{t('contacts.build', '📏 Build:')}</span>
                              <strong className="text-gray-100 font-medium">{buildDesc}</strong>
                            </span>
                          )}
                          {isNsfwScenario && (isFemale || Boolean(appearance.breast_size)) && (
                            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] bg-pink-950/40 border border-pink-800/50 text-pink-200">
                              <span className="text-pink-300 font-medium">{t('contacts.breast_size', '🔞 Breast Size:')}</span>
                              <strong className="text-pink-100 font-medium">
                                {formatTitle(appearance.breast_size || 'Modest B-Cup')}
                              </strong>
                              {(() => {
                                if (!(npc?.intimate_dossier_revealed || npc?.debug_revealed) || !appearance.asset_texture) return null;
                                const normT = normalizeAssetTextureClient(appearance.asset_texture, false);
                                const bStr = String(appearance.breast_size || '');
                                if (normT && stripTextureFromSizeClient(bStr, false) !== bStr) return null;
                                return (
                                  <span className="text-pink-200 text-[11px] italic font-normal">
                                    ({formatAssetTexture(appearance.asset_texture, false, t)})
                                  </span>
                                );
                              })()}
                            </span>
                          )}
                          {isNsfwScenario && canShowMaleSize && (
                            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] bg-purple-950/40 border border-purple-800/50 text-purple-200">
                              <span className="text-purple-300 font-medium">{t('contacts.penis_size', '🔞 Penis Size:')}</span>
                              <strong className="text-purple-100 font-medium">
                                {formatTitle(appearance.penis_size)}
                              </strong>
                              {(() => {
                                if (!(npc?.intimate_dossier_revealed || npc?.debug_revealed) || !appearance.asset_texture) return null;
                                const normT = normalizeAssetTextureClient(appearance.asset_texture, true);
                                const pStr = String(appearance.penis_size || '');
                                if (normT && stripTextureFromSizeClient(pStr, true) !== pStr) return null;
                                return (
                                  <span className="text-purple-200 text-[11px] italic font-normal">
                                    ({formatAssetTexture(appearance.asset_texture, true, t)})
                                  </span>
                                );
                              })()}
                            </span>
                          )}
                        </div>
                      )}

                      {hasDetails && (
                        <div className="space-y-0.5 text-gray-200">
                          {hairDesc && (
                            <div className="leading-snug">
                              <span className="text-gray-300 font-medium">{t('contacts.hair', '💇 Hair:')} </span>
                              <strong className="text-gray-100 font-medium">{hairDesc}</strong>
                            </div>
                          )}
                          {coatOrSkin && (
                            <div className="leading-snug">
                              <span className="text-gray-300 font-medium">{t('contacts.coat_skin', '🐾 Coat / Skin:')} </span>
                              <strong className="text-gray-100 font-medium">{coatOrSkin}</strong>
                            </div>
                          )}
                          {featuresDesc && (
                            <div className="leading-snug">
                              <span className="text-gray-300 font-medium">{t('contacts.features', '✨ Features:')} </span>
                              <strong className="text-gray-100 font-medium">{featuresDesc}</strong>
                            </div>
                          )}
                          {outfitDesc && (
                            <div className="leading-snug">
                              <span className="text-gray-300 font-medium">{t('contacts.outfit', '👔 Outfit:')} </span>
                              <span className="text-gray-200">{outfitDesc}</span>
                            </div>
                          )}
                        </div>
                      )}
                    </section>
                  );
                })()}

                {(npc?.archetype_trope || basic.archetype_trope) && (
                  <section className="hk-flat-section text-xs text-purple-200 leading-snug">
                    <strong className="text-gray-100">{t('codex.archetype_trope', 'Archetype / Trope:')}</strong>{' '}
                    {npc?.archetype_trope || basic.archetype_trope}
                  </section>
                )}

                {mannerisms && (
                  <section className="hk-flat-section text-xs text-gray-200 leading-relaxed">
                    <span className="text-xs font-semibold text-gray-100 uppercase tracking-wider block mb-1">
                      {t('contacts.mannerisms', '🎭 Mannerisms')}
                    </span>
                    {mannerisms}
                  </section>
                )}

                {(basic.description || appearance.summary || npc?.description) && (
                  <section className="hk-flat-section text-xs text-gray-200 leading-relaxed">
                    <span className="text-xs font-semibold text-gray-100 uppercase tracking-wider block mb-1">
                      {t('contacts.background_notes', '📖 Background & Notes')}
                    </span>
                    {basic.description || appearance.summary || npc?.description}
                  </section>
                )}

                {traits.length > 0 && (
                  <section className="hk-flat-section">
                    <span className="text-xs font-semibold text-gray-100 uppercase tracking-wider block mb-1">
                      {t('contacts.known_traits', 'Known Traits')}
                    </span>
                    <div className="flex flex-wrap gap-1">
                      {traits.map((tr, idx) => {
                        const text = formatTraitLikeText(tr) || maskedSlot;
                        const isMasked = text === maskedSlot || text.includes('???');
                        return (
                          <span
                            key={idx}
                            className={`text-xs px-2 py-0.5 rounded border ${
                              isMasked
                                ? 'text-gray-400 border-dashed border-fantasy-border/50 font-mono'
                                : 'bg-black/40 text-gray-200 border-fantasy-border/60'
                            }`}
                          >
                            {text}
                          </span>
                        );
                      })}
                    </div>
                  </section>
                )}

                {hobbyEntries.length > 0 && (
                  <section className="hk-flat-section">
                    <span className="text-xs font-semibold text-gray-100 uppercase tracking-wider block mb-1">
                      {t('social.hobbies_header', 'Hobbies')}
                    </span>
                    <div className="flex flex-wrap gap-1">
                      {hobbyEntries.map((h, idx) => (
                        <span
                          key={`hobby-${idx}`}
                          className={`text-xs px-2 py-0.5 rounded border ${
                            h.masked
                              ? 'text-gray-400 border-dashed border-fantasy-border/50 font-mono'
                              : 'bg-emerald-950/40 text-emerald-200 border-emerald-800/40'
                          }`}
                        >
                          {h.label}
                        </span>
                      ))}
                    </div>
                  </section>
                )}

                {preferences.length > 0 && (
                  <section className="hk-flat-section">
                    <span className="text-xs font-semibold text-gray-100 uppercase tracking-wider block mb-1">
                      {t('contacts.likes_preferences', 'Likes & Preferences')}
                    </span>
                    <div className="flex flex-wrap gap-1">
                      {preferences.map((p, idx) => {
                        const text = formatTraitLikeText(p) || maskedSlot;
                        const isMasked = text === maskedSlot || text.includes('???');
                        return (
                          <span
                            key={idx}
                            className={`text-xs px-2 py-0.5 rounded border ${
                              isMasked
                                ? 'text-gray-400 border-dashed border-fantasy-border/50 font-mono'
                                : 'bg-cyan-950/40 text-cyan-200 border-cyan-800/40'
                            }`}
                          >
                            {text}
                          </span>
                        );
                      })}
                    </div>
                  </section>
                )}

                {dislikes.length > 0 && (
                  <section className="hk-flat-section">
                    <span className="text-xs font-semibold text-gray-100 uppercase tracking-wider block mb-1">
                      {t('contacts.dislikes_pet_peeves', 'Dislikes & Pet Peeves')}
                    </span>
                    <div className="flex flex-wrap gap-1">
                      {dislikes.map((d, idx) => {
                        const text = formatTraitLikeText(d) || maskedSlot;
                        const isMasked = text === maskedSlot || text.includes('???');
                        return (
                          <span
                            key={idx}
                            className={`text-xs px-2 py-0.5 rounded border ${
                              isMasked
                                ? 'text-gray-400 border-dashed border-fantasy-border/50 font-mono'
                                : 'bg-red-950/40 text-red-200 border-red-800/40'
                            }`}
                          >
                            {text}
                          </span>
                        );
                      })}
                    </div>
                  </section>
                )}

                {hasSocialProfileSlots && maskedTopicCount > 0 && (
                  <section className="hk-flat-section">
                    <span className="text-xs font-semibold text-gray-100 uppercase tracking-wider block mb-1">
                      {t('social.topics_header', 'Topics')}
                    </span>
                    <div className="flex flex-wrap gap-1">
                      {Array.from({ length: maskedTopicCount }).map((_, idx) => (
                        <span
                          key={`masked-topic-${idx}`}
                          className="text-xs px-2 py-0.5 rounded border border-dashed border-fantasy-border/50 text-gray-400 font-mono"
                        >
                          {maskedSlot}
                        </span>
                      ))}
                    </div>
                  </section>
                )}

                {maskedSeasonalCount > 0 && (
                  <section className="hk-flat-section">
                    <span className="text-xs font-semibold text-gray-100 uppercase tracking-wider block mb-1">
                      {t('social.seasonal_tastes_header', 'Seasonal Tastes')}
                    </span>
                    <div className="flex flex-wrap gap-1">
                      {Array.from({ length: maskedSeasonalCount }).map((_, idx) => (
                        <span
                          key={`masked-season-${idx}`}
                          className="text-xs px-2 py-0.5 rounded border border-dashed border-fantasy-border/50 text-gray-400 font-mono"
                        >
                          {maskedSlot}
                        </span>
                      ))}
                    </div>
                  </section>
                )}

                <OperativeCombatDossierCard
                  npc={npc}
                  isSpecialAgent={isSpecialAgent}
                  isCivilianTag={isCivilianTag}
                  isFolkloreLocalTag={isFolkloreLocalTag || (npc?.anomalous_npc_tag || basic.anomalous_npc_tag) === 'folklore_local'}
                  isInParty={isInParty}
                  isDeceased={isDeceased}
                  isDebugRevealed={isDebugRevealed}
                  scenario={session?.scenario}
                  embeddedInPersona={true}
                  hasIntrinsicCard={hasIntrinsicCard}
                  headerRole={resolvedHeaderRole}
                  t={t}
                />

                <KnownWardrobeCard npc={npc} showDebug={isDebugRevealed} t={t} />

                <KnownRoutineCard npc={npc} t={t} />
              </div>
            );
          })()}

          {/* SUBTAB 2: SHARED HISTORY */}
          {effectiveActiveTab === 'history' && (() => {
            const recentMemories = Array.isArray(npc?.recent_memories)
              ? npc.recent_memories
              : (Array.isArray(npc?.rel_history) ? npc.rel_history : []);

            return (
              <div className="space-y-1.5">
                {(basic.primary_facility || basic.secondary_facility) && (
                  <section className="hk-flat-section space-y-0.5 text-xs text-gray-200">
                    {basic.primary_facility && (
                      <div>
                        • <strong className="text-gray-100">{t('codex.primary_facility', 'Primary Facility:')}</strong> {basic.primary_facility}
                      </div>
                    )}
                    {basic.secondary_facility && (
                      <div>
                        • <strong className="text-gray-100">{t('codex.secondary_hangout', 'Secondary Hangout:')}</strong> {basic.secondary_facility}
                      </div>
                    )}
                  </section>
                )}

                <div className="flex items-center justify-between border-b border-fantasy-border/30 pb-1">
                  <span className="text-xs font-semibold text-amber-300 uppercase tracking-wider flex items-center gap-1.5">
                    <Scroll size={13} />
                    <span>{t('contacts.recent_history', 'Recent Shared Interactions & History')}</span>
                  </span>
                  <span className="text-[11px] px-1.5 py-0.5 rounded text-gray-300 border border-fantasy-border/40 font-mono">
                    {recentMemories.length} {recentMemories.length === 1 ? t('contacts.event_singular', 'Event') : t('contacts.event_plural', 'Events')}
                  </span>
                </div>

                {recentMemories.length === 0 ? (
                  <div className="py-4 text-center text-gray-400 italic">
                    {t('contacts.no_shared_history', 'No shared interactions recorded yet. Spend time with {{name}} to build your shared history.', { name: npc?.name || t('contacts.this_character', 'this character') })}
                  </div>
                ) : (
                  <div className="space-y-0.5">
                    {recentMemories.map((mem, idx) => {
                      const text = typeof mem === 'string' ? mem : (mem?.memory_fact || mem?.summary || mem?.event || mem?.text || '');
                      if (!text) return null;
                      return (
                        <div key={idx} className="hk-flat-row items-start">
                          <span className="mt-0.5 text-amber-300 font-mono text-[11px] bg-amber-950/40 px-1.5 py-0.5 rounded border border-amber-800/40 shrink-0">
                            #{recentMemories.length - idx}
                          </span>
                          <div className="text-gray-200 leading-relaxed text-xs">
                            {text}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            );
          })()}

          {/* SUBTAB 3: RELATIONS & FAMILY */}
          {effectiveActiveTab === 'relations' && (() => {
            const disRel = npc?.disclosed_relations || {};
            const romData = disRel.romance || relations.romance || {};
            const famData = disRel.family || {};
            const friendsList = disRel.friends?.members || relations.friends || [];
            const rivalsList = disRel.rivals?.members || relations.rivals || [];

            return (
              <div>
                <section className="hk-flat-section">
                  <span className="text-xs font-semibold text-fantasy-accent uppercase tracking-wider block mb-1 flex items-center gap-1.5">
                    {t('contacts.immediate_family_tree', '👨‍👩‍👧‍👦 Immediate Family Tree')}
                  </span>
                  {famData.members && famData.members.length > 0 ? (
                    <div className="space-y-0.5">
                      {famData.members.map((mem, i) => {
                        const rel = mem.relation || 'Relative';
                        const rEmoji = rel.includes('Father') ? '👨' : rel.includes('Mother') ? '👩' : rel.includes('Brother') ? '👦' : rel.includes('Sister') ? '👧' : '👤';
                        const statusDot = (mem.status || 'Alive').toLowerCase() === 'alive' ? '🟢' : '💀';
                        const isParent = rel.includes('Father') || rel.includes('Mother') || rel.includes('Parent');
                        const matchedFam = findLinkedPerson ? findLinkedPerson(mem) : null;
                        return (
                          <div key={i} className="text-gray-200 leading-snug">
                            • {rEmoji} <strong>{rel}</strong>:{' '}
                            {matchedFam && onJumpToPerson ? (
                              <button
                                type="button"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  onJumpToPerson(matchedFam);
                                }}
                                className="underline decoration-dotted underline-offset-2 hover:text-fantasy-accent transition-colors cursor-pointer font-semibold focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-fantasy-accent rounded-xs"
                              >
                                {mem.name}
                              </button>
                            ) : (
                              <span>{mem.name}</span>
                            )}{' '}
                            {mem.race ? `(${formatRace(mem.race, t)})` : ''} — {statusDot}{' '}
                            {!isParent && (mem.occupation || mem.grade) ? (
                              <span className="italic text-gray-300">— {mem.occupation || mem.grade}</span>
                            ) : mem.occupation ? (
                              <span className="italic text-gray-300">— {mem.occupation}</span>
                            ) : (
                              ''
                            )}
                          </div>
                        );
                      })}
                    </div>
                  ) : famData.locked_message ? (
                    <p className="text-gray-400 italic text-xs leading-relaxed">{famData.locked_message}</p>
                  ) : familyTree.parents?.length > 0 || familyTree.siblings?.length > 0 || (Array.isArray(familyTree) && familyTree.length > 0) ? (
                    <div className="space-y-0.5">
                      {Array.isArray(familyTree) ? (
                        familyTree.map((mem, i) => (
                          <div key={i} className="text-gray-200 leading-snug">
                            • <strong>{linkPerson(mem.name || mem)}</strong> {mem.relation ? `(${mem.relation})` : ''} {mem.occupation ? `— ${mem.occupation}` : ''}
                          </div>
                        ))
                      ) : (
                        <>
                          {familyTree.parents?.map((p, i) => (
                            <div key={`p-${i}`} className="text-gray-200 leading-snug">
                              • Parent: <strong>{linkPerson(typeof p === 'string' ? p : p.name)}</strong> {p.occupation ? `(${p.occupation})` : ''} {p.status ? `[${p.status}]` : ''}
                            </div>
                          ))}
                          {familyTree.siblings?.map((s, i) => (
                            <div key={`s-${i}`} className="text-gray-200 leading-snug">
                              • Sibling: <strong>{linkPerson(typeof s === 'string' ? s : s.name)}</strong> {s.occupation || s.grade ? `(${s.occupation || s.grade})` : ''} {s.status ? `[${s.status}]` : ''}
                            </div>
                          ))}
                        </>
                      )}
                    </div>
                  ) : (
                    <p className="text-gray-400 italic text-xs">{t('contacts.no_family', 'No family records uncovered yet.')}</p>
                  )}
                </section>

                <section className="hk-flat-section space-y-1">
                  <span className="text-xs font-semibold text-pink-300 uppercase tracking-wider block">
                    {t('contacts.romantic_standing', '💖 Romantic Standing')}
                  </span>
                  <div className="space-y-0.5 leading-snug text-gray-200">
                    <div>
                      • <strong className="text-gray-100">{t('contacts.current_status', 'Current Status')}</strong>:{' '}
                      {romData.current_partner ? (
                        <span className="text-pink-300 font-semibold">
                          💖 {linkPerson(romData.current_partner, 'text-pink-300 font-semibold')}
                        </span>
                      ) : (
                        <span className="text-gray-200 font-medium">
                          {romData.status || (relations.current_partner ? t('contacts.in_relationship', 'In a Relationship') : t('contacts.single', 'Single'))}
                        </span>
                      )}
                    </div>

                    {romData.secret_partner && (
                      <div>
                        • <strong className="text-gray-100">{t('contacts.secret_affair', 'Secret Affair')}</strong>:{' '}
                        {romData.secret_partner.locked ? (
                          <span className="text-gray-400 italic">{romData.secret_partner.message}</span>
                        ) : (
                          <span className="text-rose-300 font-semibold">
                            🤫 {linkPerson(romData.secret_partner, 'text-rose-300 font-semibold')}
                          </span>
                        )}
                      </div>
                    )}

                    <div>
                      • <strong className="text-gray-100">{t('contacts.past_ex_partners', 'Past Ex-Partner(s)')}</strong>:{' '}
                      {romData.ex_partners && romData.ex_partners.length > 0 ? (
                        <span className="text-gray-200">
                          💔{' '}
                          {romData.ex_partners.map((p, idx) => (
                            <Fragment key={idx}>
                              {idx > 0 ? ', ' : ''}
                              {linkPerson(p)}
                            </Fragment>
                          ))}
                        </span>
                      ) : romData.revealed || isDebugRevealed ? (
                        <span className="text-gray-300 italic">{t('contacts.no_ex_partners', 'None (No prior romantic partners)')}</span>
                      ) : (
                        <span className="text-gray-400 italic">{t('contacts.locked_info_level', '🔒 Locked (Requires Info Level 2+)')}</span>
                      )}
                    </div>
                  </div>
                </section>

                {friendsList.length > 0 && (
                  <section className="hk-flat-section space-y-0.5">
                    <span className="text-xs font-semibold text-cyan-300 uppercase tracking-wider block">
                      {t('contacts.friends_header', '🤝 Friends')}
                    </span>
                    <div className="space-y-0.5">
                      {friendsList.map((f, i) => (
                        <div key={i} className="text-cyan-300 font-medium">
                          • 🤝 {linkPerson(f, 'text-cyan-300 font-medium')}
                        </div>
                      ))}
                    </div>
                  </section>
                )}

                {rivalsList.length > 0 && (
                  <section className="hk-flat-section space-y-0.5">
                    <span className="text-xs font-semibold text-amber-300 uppercase tracking-wider block">
                      {t('contacts.rivals_header', '⚔️ Rivals')}
                    </span>
                    <div className="space-y-0.5">
                      {rivalsList.map((r, i) => (
                        <div key={i} className="text-amber-300 font-medium">
                          • ⚔️ {linkPerson(r, 'text-amber-300 font-medium')}
                        </div>
                      ))}
                    </div>
                  </section>
                )}
              </div>
            );
          })()}

          {/* SUBTAB 4: INTIMATE & HISTORY */}
          {isNsfwScenario && effectiveActiveTab === 'intimate' && (
            <IntimateDossierPanel
              npc={npc}
              t={t}
              infoLevel={infoLevel}
              isDebugRevealed={isDebugRevealed}
              renderBulletPoints={renderBulletPoints}
              isNsfw={isNsfwScenario}
              romanticKeywords={ROMANTIC_KEYWORDS}
            />
          )}
        </div>
      </div>
    </div>
  );
};

export default NpcDossierBody;

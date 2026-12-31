import { useMemo, useState } from 'react';
import {
  Briefcase,
  ChevronDown,
  ChevronRight,
  Heart,
  MapPin,
  Maximize2,
  Smartphone,
  User,
  UserMinus,
  Users,
} from 'lucide-react';
import { StatusEffectBadge } from '../character/CharacterSheet';
import AnomalousTagBadge from '../../Common/AnomalousTagBadge';
import { defaultBulletRenderer, isRedundantAgentTierGrade } from '../contacts/NpcDossierBody';
import CodexCharacterModal from './CodexCharacterModal';
import { formatCleanLocation } from '../../../utils/locationFormat';
import { unwrapDebugProfile } from '../../../utils/npcProfile';
import {
  formatFusedRear,
  isFeralRearExcluded,
  isMaleGender,
  stripRearTextureFromSizeClient,
} from '../../../utils/anatomyOptions';
import {
  formatAgeCategory,
  formatGender,
  formatPhysique,
  formatRace,
  formatStature,
  formatTitle,
} from '../../../utils/npcDemographics';

export const getStandingBadgeClass = (standing) => {
  const s = String(standing || '').toLowerCase();
  if (['freshman', 'sophomore', 'junior', 'senior'].includes(s)) {
    return 'bg-purple-950/40 text-purple-200 border-purple-700/50';
  }
  if (s === 'faculty') {
    return 'bg-amber-950/40 text-amber-200 border-amber-700/50';
  }
  if (s === 'staff') {
    return 'bg-emerald-950/40 text-emerald-200 border-emerald-700/50';
  }
  if (s === 'citizen') {
    return 'bg-slate-900/60 text-gray-200 border-slate-700/60';
  }
  if (s === 'youth peer') {
    return 'bg-teal-950/40 text-teal-200 border-teal-700/50';
  }
  return 'bg-purple-950/40 text-purple-200 border-purple-700/50';
};

export const getRelationshipTier = (score, track = 'platonic', t = null) => {
  const isRom = String(track || '').toLowerCase() === 'romantic';
  let tierKey = 'stranger';
  let fallback = 'Stranger';
  let color = 'text-gray-300';
  let bg = 'bg-gray-400';

  if (score >= 250) {
    if (isRom) {
      tierKey = 'soulmate';
      fallback = 'Soulmate / Eternal Bond';
      color = 'text-pink-300';
      bg = 'bg-pink-400';
    } else {
      tierKey = 'sworn_lifelong_ally';
      fallback = 'Sworn Lifelong Ally';
      color = 'text-purple-300';
      bg = 'bg-purple-400';
    }
  } else if (score >= 200) {
    if (isRom) {
      tierKey = 'devoted_lovers';
      fallback = 'Devoted Lovers';
      color = 'text-pink-300';
      bg = 'bg-pink-400';
    } else {
      tierKey = 'confidant';
      fallback = 'Confidant';
      color = 'text-purple-300';
      bg = 'bg-purple-400';
    }
  } else if (score >= 150) {
    if (isRom) {
      tierKey = 'dating_partner';
      fallback = 'Dating / Confessed Partners';
      color = 'text-pink-300';
      bg = 'bg-pink-400';
    } else {
      tierKey = 'close_friend';
      fallback = 'Close Friend';
      color = 'text-blue-300';
      bg = 'bg-blue-400';
    }
  } else if (score >= 100) {
    if (isRom) {
      tierKey = 'mutual_attraction';
      fallback = 'Mutual Attraction / Crush';
      color = 'text-pink-300';
      bg = 'bg-pink-400';
    } else {
      tierKey = 'friend';
      fallback = 'Friend';
      color = 'text-emerald-300';
      bg = 'bg-emerald-400';
    }
  } else if (score >= 50) {
    tierKey = 'acquaintance';
    fallback = 'Acquaintance';
    color = 'text-cyan-300';
    bg = 'bg-cyan-400';
  } else if (score >= 0) {
    tierKey = 'stranger';
    fallback = 'Stranger';
    color = 'text-gray-300';
    bg = 'bg-gray-400';
  } else if (score >= -10) {
    tierKey = 'unfriendly';
    fallback = 'Unfriendly';
    color = 'text-amber-300';
    bg = 'bg-amber-400';
  } else if (score >= -30) {
    tierKey = 'distrusted';
    fallback = 'Distrusted';
    color = 'text-amber-300';
    bg = 'bg-amber-500';
  } else if (score >= -50) {
    tierKey = 'adversary';
    fallback = 'Adversary';
    color = 'text-orange-300';
    bg = 'bg-orange-500';
  } else if (score >= -70) {
    tierKey = 'hostile';
    fallback = 'Hostile';
    color = 'text-red-300';
    bg = 'bg-red-500';
  } else if (score >= -90) {
    tierKey = 'bitter_nemesis';
    fallback = 'Bitter Nemesis';
    color = 'text-red-300';
    bg = 'bg-red-600';
  } else {
    tierKey = 'mortal_foe';
    fallback = 'Mortal Foe';
    color = 'text-rose-300';
    bg = 'bg-rose-600';
  }

  const label = t ? t(`codex.tiers.${tierKey}`, fallback) : fallback;
  return { label, color, bg };
};

const buildCompactAppearanceLine = (npc, basic, appearance, t) => {
  const parts = [];
  const raceRaw = basic.race || npc.race;
  if (raceRaw) {
    parts.push(formatRace(raceRaw, t));
  }
  const genderRaw = basic.gender || npc.gender;
  if (genderRaw) {
    const gInfo = formatGender(genderRaw, t);
    parts.push(gInfo ? `${gInfo.symbol ? `${gInfo.symbol} ` : ''}${gInfo.label}` : formatTitle(genderRaw));
  }
  const stature = appearance.stature || appearance.height;
  const physique = appearance.physique;
  const buildBits = [
    stature ? formatStature(stature, t) : '',
    physique ? formatPhysique(physique, t) : '',
  ].filter(Boolean);
  if (buildBits.length > 0) {
    parts.push(buildBits.join(' '));
  }
  const hairColor = appearance.hair_color;
  if (hairColor) {
    parts.push(`${formatTitle(hairColor)} ${t('codex.hair', 'Hair').replace(/:$/, '').toLowerCase()}`);
  }
  const eyeColor = appearance.eye_color || appearance.eyes;
  if (eyeColor) {
    parts.push(`${formatTitle(eyeColor)} ${t('codex.eyes', 'Eyes').replace(/:$/, '').toLowerCase()}`);
  }
  const coatColor = appearance.coat_color || appearance.fur_color || appearance.scale_color || appearance.skin_color;
  if (!hairColor && !eyeColor && coatColor) {
    parts.push(formatTitle(coatColor));
  }
  return parts.filter(Boolean).join(' · ');
};

const CodexCharactersTab = ({
  filteredContacts = [],
  allContacts = null,
  session,
  partyNpcNames = new Set(),
  expandedNpc,
  onToggleNpc,
  highlightedNpcKey = null,
  cardRefs = { current: {} },
  companionBusy = null,
  onToggleCompanion = null,
  onJumpToSavedContact = null,
  findLinkedPerson = null,
  renderLinkedPerson,
  renderBulletPoints = defaultBulletRenderer,
  t,
}) => {
  const [fullViewNpcKey, setFullViewNpcKey] = useState(null);
  const lookupList = useMemo(
    () => (Array.isArray(allContacts) && allContacts.length > 0 ? allContacts : filteredContacts),
    [allContacts, filteredContacts]
  );

  const activeFullRawNpc = useMemo(() => {
    if (!fullViewNpcKey) return null;
    const needle = String(fullViewNpcKey).trim().toLowerCase();
    return (
      lookupList.find((c) => {
        const key = String(c?.id || c?.name || '').trim().toLowerCase();
        const nameLow = String(c?.name || '').trim().toLowerCase();
        const npcIdLow = String(c?.npc_id || '').trim().toLowerCase();
        return key === needle || nameLow === needle || (npcIdLow && npcIdLow === needle);
      }) || null
    );
  }, [fullViewNpcKey, lookupList]);

  if (filteredContacts.length === 0) {
    return (
      <div className="text-center py-8 text-gray-300 border border-dashed border-fantasy-border/50 rounded-lg">
        <Users size={24} className="mx-auto mb-1.5 text-gray-400" aria-hidden="true" />
        <p className="text-xs font-medium">{t('codex.no_characters', 'No characters discovered in the world yet.')}</p>
        <p className="text-xs text-gray-300 mt-1">
          {t('codex.empty_archives', 'Explore locations and meet characters in the story to reveal them here.')}
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-1.5">
      {filteredContacts.map((rawNpc) => {
        const npcToggleKey = rawNpc.id || rawNpc.name;
        const isDebugRevealed = Boolean(rawNpc.debug_revealed);
        const npc = unwrapDebugProfile(rawNpc);
        const score = npc.relationship_score ?? npc.affinity ?? 0;
        const isRomantic = npc.track === 'romantic' || npc.relations?.track === 'romantic';
        const tier = getRelationshipTier(score, isRomantic ? 'romantic' : 'platonic', t);
        const isExpanded = expandedNpc === npcToggleKey;
        const isInParty = partyNpcNames.has(String(npc.name || '').toLowerCase());
        const basic = npc.basic_info || {};
        const appearance = npc.appearance || {};
        const anomTag = npc.anomalous_npc_tag || basic.anomalous_npc_tag || null;
        const isSpecialAgent = anomTag === 'special_agent';
        const isFolkloreLocalTag = anomTag === 'folklore_local';
        const isCivilianTag = anomTag === 'civilian';
        const isDeceased = Boolean(
          npc.deceased ||
          basic.deceased ||
          String(npc.disposition || '').toLowerCase() === 'dead'
        );
        const isSavedContact = Boolean(rawNpc.is_contact || npc.is_contact);
        const rawGender = String(basic.gender || npc.gender || appearance.gender || '').trim();
        const isMale = isMaleGender(rawGender);
        const feralRearExcluded = isFeralRearExcluded(basic.race || npc.race || appearance.race);
        const isNsfwScenario = Boolean(
          session?.is_nsfw ||
          npc?.is_nsfw ||
          (session?.scenario && String(session.scenario).toLowerCase().includes('nsfw')) ||
          (Array.isArray(session?.scenario_tags) && session.scenario_tags.includes('nsfw'))
        );
        const hasWardrobe = Boolean(npc.known_wardrobe || (isDebugRevealed && rawNpc.debug_profile?.known_wardrobe));
        const hasIntimateAnatomyReveal = Boolean(
          isDebugRevealed || npc.revealed_flags?.intimate_revealed || appearance.intimate_revealed
        );

        const compactLine = buildCompactAppearanceLine(npc, basic, appearance, t);
        const standingVal = npc.standing || basic.standing || basic.grade || npc.grade;
        const showStanding = Boolean(
          standingVal &&
          !isRedundantAgentTierGrade(standingVal, isSpecialAgent, isCivilianTag || isFolkloreLocalTag)
        );
        const roleLabel =
          npc.public_role ||
          basic.public_role ||
          basic.role ||
          basic.occupation ||
          npc.standing ||
          basic.standing ||
          (basic.faction ? `${basic.faction} Member` : ((session?.scenario || '').toLowerCase().includes('school') ? 'Student' : ''));
        const statusEffects = (Array.isArray(npc.status_effects) ? npc.status_effects : []).filter((s) => {
          const str = typeof s === 'string' ? s.trim() : (s?.name || '').trim();
          return str && !['[]', '{}', '""', "''", 'none', 'null'].includes(str.toLowerCase());
        });
        const eyeColor = appearance.eye_color || appearance.eyes;
        const hairColor = appearance.hair_color;
        const stature = appearance.stature || appearance.height;
        const physique = appearance.physique;
        const coatColor = appearance.coat_color || appearance.fur_color || appearance.scale_color || appearance.skin_color;
        const outfitStyle = appearance.outfit_style || appearance.clothing;
        const showMaleSize = Boolean(
          isNsfwScenario &&
          isMale &&
          hasIntimateAnatomyReveal &&
          appearance.penis_size &&
          String(appearance.penis_size).toLowerCase() !== 'unknown'
        );
        const showFemaleBust = Boolean(isNsfwScenario && !isMale && appearance.breast_size);
        const showRear = Boolean(isNsfwScenario && !feralRearExcluded && appearance.rear_size);
        const hasAppearanceDetails = Boolean(
          stature || physique || eyeColor || hairColor || coatColor || (!hasWardrobe && outfitStyle) ||
          showMaleSize || showFemaleBust || showRear
        );
        const backgroundNote = basic.description || appearance.summary || npc.description;

        return (
          <div
            key={npcToggleKey}
            ref={(el) => {
              if (cardRefs?.current) {
                cardRefs.current[npcToggleKey] = el;
                if (npc.name) cardRefs.current[String(npc.name).toLowerCase()] = el;
              }
            }}
            className={`rounded-lg border transition-colors ${
              highlightedNpcKey === npcToggleKey
                ? 'border-fantasy-accent ring-2 ring-fantasy-accent/60'
                : 'border-fantasy-border/35 hover:border-fantasy-border/65'
            }`}
          >
            {/* Tier 1: Compact Row (Expand button + sibling Full View button) */}
            <div className="flex items-center gap-1.5 px-2.5 py-2">
              <button
                type="button"
                aria-expanded={isExpanded}
                onClick={() => onToggleNpc?.(isExpanded ? null : npcToggleKey)}
                className="flex-1 min-w-0 flex items-center gap-2 text-left cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-fantasy-accent rounded-md"
              >
                <div
                  className={`w-7 h-7 rounded-full flex items-center justify-center border shrink-0 ${
                    isRomantic
                      ? 'bg-pink-950/40 border-pink-700/60 text-pink-300'
                      : 'bg-fantasy-dark/70 border-fantasy-accent/40 text-fantasy-accent'
                  }`}
                >
                  {isRomantic ? <Heart size={13} aria-hidden="true" /> : <User size={13} aria-hidden="true" />}
                </div>

                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span
                      className={`font-semibold text-xs leading-snug break-words ${
                        isDeceased ? 'line-through text-gray-300' : 'text-gray-100'
                      }`}
                    >
                      {npc.name}
                    </span>
                    {isDeceased && (
                      <span className="hk-chip text-[11px] bg-rose-950/75 text-rose-200 border border-rose-700/50">
                        {t('codex.deceased', 'Deceased')}
                      </span>
                    )}
                    {isInParty && (
                      <span className="hk-chip text-[11px] bg-purple-950/60 text-purple-200 border border-purple-700/50">
                        {t('codex.in_party', 'In Party')}
                      </span>
                    )}
                  </div>
                  {compactLine && (
                    <div className="text-xs text-gray-300 leading-snug break-words">
                      {compactLine}
                    </div>
                  )}
                </div>

                <span className="text-gray-400 shrink-0" aria-hidden="true">
                  {isExpanded ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                </span>
              </button>

              <button
                type="button"
                aria-label={t('codex.open_full_view_aria', {
                  name: npc.name,
                  defaultValue: `Open full view for ${npc.name}`,
                })}
                title={t('codex.full_view', 'Full View')}
                onClick={() => setFullViewNpcKey(npcToggleKey)}
                className="hk-icon-btn h-7 min-w-7 shrink-0 text-gray-300 hover:text-fantasy-accent"
              >
                <Maximize2 size={14} aria-hidden="true" />
              </button>
            </div>

            {/* Tier 2: Inline Expanded View */}
            {isExpanded && (
              <div className="px-3 pb-3 pt-2 border-t border-fantasy-border/30 space-y-2.5 text-xs">
                {/* Affinity */}
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className={`font-bold ${tier.color}`}>{tier.label}</span>
                    <span className="font-mono font-semibold text-gray-200 tabular-nums">
                      {score > 0 ? `+${score}` : score}
                    </span>
                  </div>
                  <div className="h-1.5 w-full bg-gray-900/70 rounded-full overflow-hidden border border-fantasy-border/35">
                    <div
                      className={`h-full ${tier.bg} transition-all duration-300`}
                      style={{ width: `${Math.max(5, Math.min(100, ((score + 100) / 400) * 100))}%` }}
                    />
                  </div>
                </div>

                {/* Role, Workplace & Identity Chips */}
                {(roleLabel || npc.workplace_label || statusEffects.length > 0) && (
                  <div className="space-y-1.5">
                    {(roleLabel || npc.workplace_label) && (
                      <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-gray-200">
                        {roleLabel && <span>{roleLabel}</span>}
                        {npc.workplace_label && (
                          <span className="inline-flex items-center gap-1 text-emerald-300">
                            <Briefcase size={12} className="shrink-0" aria-hidden="true" />
                            <span>{npc.workplace_label}</span>
                          </span>
                        )}
                      </div>
                    )}
                    {statusEffects.length > 0 && (
                      <div className="flex flex-wrap gap-1">
                        {statusEffects.map((eff, i) => (
                          <StatusEffectBadge key={i} effect={eff} />
                        ))}
                      </div>
                    )}
                  </div>
                )}

                <div className="flex flex-wrap items-center gap-1.5">
                  {(isSpecialAgent || isFolkloreLocalTag || isCivilianTag) && (
                    <AnomalousTagBadge tag={anomTag} t={t} />
                  )}
                  {isRomantic && (
                    <span className="hk-chip text-[11px] bg-pink-950/60 text-pink-200 border border-pink-700/50 font-semibold">
                      {t('codex.romantic', 'Romantic')}
                    </span>
                  )}
                  {npc.clothing_status && (
                    <span className="hk-chip text-[11px] font-mono text-gray-200 border border-fantasy-border/45">
                      {npc.clothing_status}
                    </span>
                  )}
                  {showStanding && (
                    <span className={`hk-chip text-[11px] border ${getStandingBadgeClass(standingVal)}`}>
                      {formatTitle(standingVal)}
                    </span>
                  )}
                  {(basic.club || npc.club) && (
                    <span className="hk-chip text-[11px] bg-cyan-950/40 text-cyan-200 border border-cyan-700/50">
                      {formatTitle(basic.club || npc.club)}
                    </span>
                  )}
                  {npc.faction_affiliation && (
                    <span className="hk-chip text-[11px] bg-slate-900/60 text-gray-200 border border-slate-700/60">
                      {formatTitle(npc.faction_affiliation)}
                    </span>
                  )}
                  {(npc.age_group || basic.age_group) && (() => {
                    const agInfo = formatAgeCategory(npc.age_group || basic.age_group, t);
                    if (!agInfo) return null;
                    const label = agInfo.key === 'teen' && npc.is_student
                      ? `${agInfo.label} · ${t('scene.student_tag', 'Student')}`
                      : agInfo.label;
                    return (
                      <span className={`hk-chip text-[11px] border ${agInfo.pillClass}`}>
                        {label}
                      </span>
                    );
                  })()}
                  {(basic.age || npc.age) && (
                    <span className="hk-chip text-[11px] text-gray-200 border border-fantasy-border/40">
                      {t('codex.age_label', { age: basic.age || npc.age, defaultValue: `Age ${basic.age || npc.age}` })}
                    </span>
                  )}
                  {(basic.location || npc.location) && (
                    <span className="hk-chip text-[11px] text-gray-200 border border-fantasy-border/40 gap-1">
                      <MapPin size={11} className="text-fantasy-accent shrink-0" aria-hidden="true" />
                      <span>{formatCleanLocation(basic.location || npc.location)}</span>
                    </span>
                  )}
                </div>

                {/* Detailed Appearance */}
                {hasAppearanceDetails && (
                  <div className="hk-flat-section flex flex-wrap gap-x-3 gap-y-1 text-xs text-gray-200">
                    {(stature || physique) && (
                      <span>
                        <strong className="text-gray-300">{t('codex.build', 'Build:')}</strong>{' '}
                        {[formatStature(stature, t), formatPhysique(physique, t)].filter(Boolean).join(' • ')}
                      </span>
                    )}
                    {eyeColor && (
                      <span>
                        <strong className="text-gray-300">{t('codex.eyes', 'Eyes:')}</strong> {formatTitle(eyeColor)}
                      </span>
                    )}
                    {hairColor && (
                      <span>
                        <strong className="text-gray-300">{t('codex.hair', 'Hair:')}</strong> {formatTitle(hairColor)}
                      </span>
                    )}
                    {coatColor && (
                      <span>
                        <strong className="text-gray-300">{t('codex.skin_coat', 'Skin/Coat:')}</strong> {formatTitle(coatColor)}
                      </span>
                    )}
                    {!hasWardrobe && outfitStyle && (
                      <span>
                        <strong className="text-gray-300">{t('codex.outfit', 'Outfit:')}</strong> {formatTitle(outfitStyle)}
                      </span>
                    )}
                    {showMaleSize && (
                      <span className="text-pink-300 font-medium">
                        {t('contacts.size_plain', 'Size')}: {appearance.penis_size}
                      </span>
                    )}
                    {showFemaleBust && (
                      <span className="text-pink-300 font-medium">
                        {t('contacts.bust_plain', 'Bust')}: {appearance.breast_size}
                      </span>
                    )}
                    {showRear && (
                      <span className="text-pink-300 font-medium">
                        {t('contacts.rear_size_plain', 'Rear')}:{' '}
                        {hasIntimateAnatomyReveal
                          ? (formatFusedRear(appearance.rear_size, appearance.rear_texture, t).label || formatTitle(appearance.rear_size))
                          : (formatFusedRear(stripRearTextureFromSizeClient(appearance.rear_size), '', t).sizeOnly || stripRearTextureFromSizeClient(appearance.rear_size))}
                      </span>
                    )}
                  </div>
                )}

                {backgroundNote && (
                  <p className="text-xs text-gray-200 leading-relaxed">{backgroundNote}</p>
                )}

                {/* Footer Action Strip */}
                <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-fantasy-border/30">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => setFullViewNpcKey(npcToggleKey)}
                      className="hk-btn hk-btn-ghost text-xs border border-fantasy-accent/45 text-fantasy-accent gap-1.5 py-1 px-2.5"
                    >
                      <Maximize2 size={13} aria-hidden="true" />
                      <span>{t('codex.full_view', 'Full View')}</span>
                    </button>

                    {isSavedContact && onJumpToSavedContact && (
                      <button
                        type="button"
                        onClick={() => onJumpToSavedContact(npc.name)}
                        className="hk-btn hk-btn-ghost text-xs border border-emerald-700/50 text-emerald-300 gap-1.5 py-1 px-2.5"
                      >
                        <Smartphone size={13} aria-hidden="true" />
                        <span>{t('codex.open_in_contacts', 'Open in Contacts')}</span>
                      </button>
                    )}
                  </div>

                  {isInParty && onToggleCompanion && (
                    <button
                      type="button"
                      disabled={companionBusy === npc.name}
                      onClick={() => onToggleCompanion(npc.name, true)}
                      className="hk-btn text-xs border bg-red-950/50 border-red-700/60 text-red-200 hover:bg-red-900/60 gap-1.5 py-1 px-2.5"
                    >
                      <UserMinus size={13} aria-hidden="true" />
                      <span>{companionBusy === npc.name ? '...' : t('codex.dismiss', 'Dismiss')}</span>
                    </button>
                  )}
                </div>
              </div>
            )}
          </div>
        );
      })}

      {/* Tier 3: Full View Modal */}
      <CodexCharacterModal
        isOpen={Boolean(activeFullRawNpc)}
        onClose={() => setFullViewNpcKey(null)}
        rawNpc={activeFullRawNpc}
        session={session}
        partyNpcNames={partyNpcNames}
        companionBusy={companionBusy}
        onToggleCompanion={onToggleCompanion}
        onJumpToSavedContact={onJumpToSavedContact}
        findLinkedPerson={findLinkedPerson}
        onInspectLinkedNpc={(entry) => {
          const nextKey = entry?.id || entry?.npc_id || entry?.name;
          if (nextKey) setFullViewNpcKey(nextKey);
        }}
        renderLinkedPerson={renderLinkedPerson}
        renderBulletPoints={renderBulletPoints}
        getRelationshipTier={getRelationshipTier}
        getStandingBadgeClass={getStandingBadgeClass}
        t={t}
      />
    </div>
  );
};

export default CodexCharactersTab;

import { useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  ArrowLeft,
  BookOpen,
  BookUser,
  Briefcase,
  Heart,
  ShieldAlert,
  User,
  X,
} from 'lucide-react';
import { StatusEffectBadge } from '../character/CharacterSheet';
import AnomalousTagBadge from '../../Common/AnomalousTagBadge';
import { getRelationshipTier } from '../codex/CodexPanel';
import { getScandalPillMeta } from './scandalBadge';
import NpcDossierBody, {
  defaultBulletRenderer as renderBulletPoints,
  isRedundantAgentTierGrade,
  resolveAffiliations,
  resolveAgeGroupLabel,
} from './NpcDossierBody';
import {
  formatGender,
  formatRace,
  formatTitle,
} from '../../../utils/npcDemographics';
import { isAnomalousNpc, normalizeActorName } from '../../../utils/sceneTargets';
import { findLinkedPersonInRoster, matchesNpcIdentity } from '../../../utils/npcProfile';
import { MotionButton } from '../../Common/MotionPrimitives';

const NpcProfileSideCard = ({
  profile,
  session,
  codexHook,
  onClose,
  onBack = null,
  onOpenInRoster,
  onInspectLinkedNpc = null,
  isSheet = false,
}) => {
  const { t } = useTranslation();
  const [activeTab, setActiveTab] = useState('persona');
  const scrollRef = useRef(null);

  const npc = profile?.npc || null;
  const npcKey = npc?.id || npc?.npc_id || npc?.name || 'npc';

  useEffect(() => {
    setActiveTab('persona');
    if (scrollRef.current) {
      scrollRef.current.scrollTop = 0;
    }
  }, [npcKey]);

  const personalContacts = useMemo(
    () => (codexHook?.contacts || []).filter((c) => c && !c.is_dispatch_channel),
    [codexHook?.contacts]
  );

  const partyNpcNames = useMemo(
    () => new Set((session?.party_npcs || []).map((p) => String(p?.name || '').toLowerCase())),
    [session?.party_npcs]
  );

  if (!profile || !npc) return null;

  const { sourceKind, rosterTarget, isTalking } = profile;
  const basic = npc.basic_info || {};
  const score = npc.relationship_score ?? npc.affinity_score ?? npc.affinity ?? 0;
  const isBlocked = Boolean(npc.is_blocked_contact || score <= -50);
  const isRomantic = npc.track === 'romantic' || npc.relations?.track === 'romantic';
  const tier = getRelationshipTier(score, isRomantic ? 'romantic' : 'platonic', t);
  const isInParty = partyNpcNames.has(String(npc.name || '').toLowerCase());
  const anomTag = npc.anomalous_npc_tag || basic.anomalous_npc_tag || null;
  const isSpecialAgent = anomTag === 'special_agent';
  const isFolkloreLocalTag = anomTag === 'folklore_local';
  const isCivilianTag = anomTag === 'civilian';
  const isDeceased = Boolean(
    npc.deceased ||
      basic.deceased ||
      String(npc.disposition || '').toLowerCase() === 'dead'
  );
  const isDebugRevealed = Boolean(npc.debug_revealed);

  const activeStatusEffects = (Array.isArray(npc.status_effects) ? npc.status_effects : []).filter(
    (s) => {
      const str = typeof s === 'string' ? s.trim() : (s?.name || '').trim();
      const low = str.toLowerCase();
      return (
        str &&
        !['[]', '{}', '""', "''", 'none', 'null', 'present', 'absent', 'nearby'].includes(low)
      );
    }
  );

  const roleSubtitle =
    npc.public_role ||
    basic.public_role ||
    basic.role ||
    basic.occupation ||
    npc.role ||
    (basic.faction ? `${basic.faction} Member` : '');

  const findLinkedPerson = (itemOrName) =>
    findLinkedPersonInRoster(itemOrName, personalContacts, codexHook?.lorebook?.entities || [], {
      sceneNpcs: session?.current_npcs || [],
    });

  const handleJumpToPerson = (matchObj) => {
    if (!matchObj?.entry) return;
    const targetName = normalizeActorName(matchObj.entry) || matchObj.entry.name;
    if (!targetName) return;

    const presentInScene = (session?.current_npcs || []).some(
      (entry) => !isAnomalousNpc(entry) && matchesNpcIdentity(entry, targetName)
    );
    if (presentInScene && onInspectLinkedNpc) {
      onInspectLinkedNpc(targetName);
      return;
    }

    const nextRoster = matchObj.isSavedContact ? 'contacts' : 'codex';
    onOpenInRoster?.(targetName, nextRoster);
  };

  const rosterIsContacts = rosterTarget === 'contacts';
  const rosterLabel = rosterIsContacts
    ? t('scene.open_in_contacts', 'Open in Contacts')
    : t('scene.open_in_codex', 'Open in Codex');
  const RosterIcon = rosterIsContacts ? BookUser : BookOpen;

  const { isStudent, club, faction } = resolveAffiliations(npc, basic);
  const ageLabel = resolveAgeGroupLabel(npc, basic, isStudent, t);
  const genderInfo = formatGender(basic.gender || npc.gender, t);
  const raceLabel = formatRace(basic.race || npc.race, t);

  return (
    <div className="flex-initial min-h-0 max-h-full flex flex-col overflow-hidden">
      {/* Header */}
      <div className="px-3 py-1.5 border-b border-fantasy-border/25 space-y-1 shrink-0">
        <div className="flex items-center justify-between gap-1.5">
          <div className="flex items-center gap-1.5 min-w-0 flex-1">
            {isSheet && onBack && (
              <MotionButton
                onClick={onBack}
                className="hk-icon-btn h-6 min-w-6 shrink-0 text-gray-300 hover:text-white"
                aria-label={t('common.back', 'Back')}
                title={t('common.back', 'Back')}
              >
                <ArrowLeft size={14} />
              </MotionButton>
            )}
            <div
              className={`w-7 h-7 rounded-full flex items-center justify-center border font-bold text-xs shrink-0 ${
                isBlocked
                  ? 'bg-red-950/60 border-red-700/70 text-red-300'
                  : isRomantic
                    ? 'bg-pink-950/40 border-pink-700/60 text-pink-300'
                    : 'bg-fantasy-dark border-fantasy-accent/40 text-fantasy-accent'
              }`}
            >
              {isBlocked ? (
                <ShieldAlert size={13} />
              ) : isRomantic ? (
                <Heart size={13} />
              ) : (
                <User size={13} />
              )}
            </div>
            <div className="flex items-center gap-1 flex-wrap min-w-0 flex-1">
              <h2
                title={npc.name}
                className={`font-bold text-sm leading-tight truncate ${
                  isDeceased ? 'line-through text-gray-400' : 'text-gray-100'
                }`}
              >
                {npc.name}
              </h2>
              {sourceKind === 'scene' && (
                <span className="text-[11px] px-1.5 py-px rounded bg-emerald-950/70 text-emerald-300 border border-emerald-700/50 font-semibold">
                  {t('scene.scene_only_npc_badge', 'Just Met')}
                </span>
              )}
              {isBlocked && (
                <span className="text-[11px] px-1.5 py-px bg-red-950/80 text-red-300 rounded font-bold uppercase border border-red-700/60">
                  🚫 {t('contacts.blocked_badge', 'Blocked')}
                </span>
              )}
              {(isSpecialAgent || isFolkloreLocalTag || isCivilianTag) && (
                <AnomalousTagBadge tag={anomTag} t={t} />
              )}
              {isTalking && (
                <span className="text-[11px] font-mono uppercase px-1.5 py-px rounded bg-purple-500/25 text-purple-200 font-bold">
                  {t('scene.talking', 'Talking')}
                </span>
              )}
              {npc.dialogue_mood?.mood_key && (
                <span
                  className={`text-[11px] font-mono px-1.5 py-px rounded font-semibold ${
                    npc.dialogue_mood.mood_key === 'Engaged'
                      ? 'bg-emerald-500/20 text-emerald-300'
                      : npc.dialogue_mood.mood_key === 'Guarded'
                        ? 'bg-amber-500/20 text-amber-300'
                        : npc.dialogue_mood.mood_key === 'Upset'
                          ? 'bg-rose-500/20 text-rose-300'
                          : 'bg-slate-500/20 text-slate-300'
                  }`}
                >
                  {t(
                    `social.moods.${npc.dialogue_mood.mood_key}`,
                    npc.dialogue_mood.mood_label || npc.dialogue_mood.mood_key
                  )}
                </span>
              )}
              {isDeceased && (
                <span className="text-[11px] px-1.5 py-px bg-rose-950/80 text-rose-300 rounded font-bold uppercase border border-rose-700/60">
                  💀 {t('codex.deceased', 'Deceased')}
                </span>
              )}
              {isInParty && (
                <span className="text-[11px] px-1.5 py-px bg-purple-950/60 text-purple-300 rounded font-bold uppercase border border-purple-800/40">
                  {t('codex.in_party', 'In Party')}
                </span>
              )}
              {isRomantic && (
                <span className="text-[11px] px-1 py-px bg-pink-950/60 text-pink-300 rounded font-bold uppercase border border-pink-800/40">
                  {t('codex.romantic', 'Romantic')}
                </span>
              )}
            </div>
          </div>

          <div className="flex items-center gap-0.5 shrink-0">
            {onOpenInRoster && (
              <MotionButton
                onClick={() => onOpenInRoster(npc.name, rosterTarget)}
                className="hk-icon-btn h-6 px-1.5 text-[11px] font-semibold text-fantasy-accent hover:text-white gap-1"
                title={rosterLabel}
                aria-label={rosterLabel}
              >
                <RosterIcon size={12} className="shrink-0" />
                <span className="hidden sm:inline">{rosterLabel}</span>
              </MotionButton>
            )}
            {!isSheet && onClose && (
              <MotionButton
                onClick={onClose}
                className="hk-icon-btn h-6 min-w-6 text-gray-400 hover:text-white"
                aria-label={t('common.close', 'Close')}
                title={t('common.close', 'Close')}
              >
                <X size={14} />
              </MotionButton>
            )}
          </div>
        </div>

        {(roleSubtitle || npc.workplace_label || npc.clothing_status || npc.current_activity) && (
          <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-gray-300 leading-tight">
            {roleSubtitle && <span>{roleSubtitle}</span>}
            {npc.workplace_label && (
              <span className="inline-flex items-center gap-1 text-emerald-300">
                <Briefcase size={11} className="shrink-0" />
                <span>{npc.workplace_label}</span>
              </span>
            )}
            {npc.clothing_status && (
              <span className="text-[11px] font-mono px-1.5 py-px rounded bg-black/60 text-gray-200 border border-neutral-700/60 leading-tight">
                {npc.clothing_status}
              </span>
            )}
            {npc.current_activity && (
              <span className="hk-chip text-[11px] bg-amber-500/15 text-amber-200 py-px">
                🎯 {npc.current_activity}
              </span>
            )}
          </div>
        )}
      </div>

      {/* Scrollable Profile Body */}
      <div
        ref={scrollRef}
        className="flex-initial min-h-0 overflow-y-auto overscroll-contain [scrollbar-gutter:stable] custom-scrollbar px-3 pt-2 pb-2.5 space-y-1.5"
      >
        {/* Active Status Effects */}
        {activeStatusEffects.length > 0 && (
          <div className="flex flex-wrap gap-1">
            {activeStatusEffects.map((eff, i) => (
              <StatusEffectBadge key={i} effect={eff} />
            ))}
          </div>
        )}

        {/* Relationship Tier + Affinity Meter */}
        <div className="space-y-0.5">
          <div className="flex flex-wrap items-center justify-between gap-1.5 text-xs">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className={`font-bold ${tier.color}`}>{tier.label}</span>
              {(() => {
                const scandalPill = getScandalPillMeta(npc.scandal_status, t);
                if (!scandalPill) return null;
                return (
                  <span
                    title={scandalPill.tooltip}
                    data-testid="profile-scandal-pill"
                    data-scandal-state={scandalPill.key}
                    className={`text-[11px] px-1.5 py-0.5 rounded font-semibold uppercase leading-tight whitespace-normal ${scandalPill.className}`}
                  >
                    {scandalPill.label}
                  </span>
                );
              })()}
            </div>
            <span className="font-mono text-[11px] font-semibold text-gray-300 tabular-nums">
              {score > 0 ? `+${score}` : score}
            </span>
          </div>
          <div className="h-1.5 w-full bg-black/80 rounded-full overflow-hidden border border-fantasy-border/40">
            <div
              className={`h-full ${tier.bg} transition-all duration-300`}
              style={{
                width: `${Math.max(5, Math.min(100, ((score + 100) / 400) * 100))}%`,
              }}
            />
          </div>
        </div>

        {/* Summary Identity Chips */}
        {(() => {
          const rawGrade = basic.grade || npc.grade;
          const showGradeChip = Boolean(rawGrade) && !isRedundantAgentTierGrade(rawGrade, isSpecialAgent, isCivilianTag || isFolkloreLocalTag);
          const hasAnyChip = Boolean(
            showGradeChip ||
              ageLabel ||
              club ||
              faction ||
              raceLabel ||
              genderInfo ||
              basic.age ||
              npc.age ||
              isDebugRevealed
          );
          if (!hasAnyChip) return null;
          return (
            <div className="flex flex-wrap items-center gap-1 text-[11px]">
              {showGradeChip && (
                <span className="px-1.5 py-px rounded bg-purple-950/40 text-purple-200 border border-purple-800/40 text-[11px]">
                  {formatTitle(rawGrade)}
                </span>
              )}
              {ageLabel && (
                <span className="px-1.5 py-px rounded bg-amber-950/40 text-amber-200 border border-amber-800/40 text-[11px]">
                  {ageLabel}
                </span>
              )}
              {club && (
                <span className="px-1.5 py-px rounded bg-cyan-950/40 text-cyan-200 border border-cyan-800/40 text-[11px]">
                  Club: {formatTitle(club)}
                </span>
              )}
              {faction && (
                <span className="px-1.5 py-px rounded bg-slate-900/60 text-slate-200 border border-slate-700/50 text-[11px]">
                  Faction: {formatTitle(faction)}
                </span>
              )}
              {raceLabel && (
                <span className="px-1.5 py-px rounded bg-black/60 text-gray-200 border border-fantasy-border/40 text-[11px]">
                  {raceLabel}
                </span>
              )}
              {genderInfo && (
                <span className="px-1.5 py-px rounded bg-black/60 text-gray-200 border border-fantasy-border/40 text-[11px]">
                  {genderInfo.symbol ? `${genderInfo.symbol} ` : ''}
                  {genderInfo.label}
                </span>
              )}
              {(basic.age || npc.age) && (
                <span className="px-1.5 py-px rounded bg-black/60 text-gray-200 border border-fantasy-border/40 text-[11px]">
                  Age {basic.age || npc.age}
                </span>
              )}
              {isDebugRevealed && (
                <span className="text-[11px] px-1.5 py-px rounded bg-purple-950/80 text-purple-200 border border-purple-700/60 font-mono">
                  {t('codex.debug_revealed_badge', 'DEBUG: Full Profile Revealed')}
                </span>
              )}
            </div>
          );
        })()}

        {/* Full Read-Only 4-Tab Dossier */}
        <NpcDossierBody
          npc={npc}
          npcKey={npcKey}
          session={session}
          t={t}
          isBlocked={isBlocked}
          isDeceased={isDeceased}
          isInParty={isInParty}
          isSpecialAgent={isSpecialAgent}
          isCivilianTag={isCivilianTag}
          isFolkloreLocalTag={isFolkloreLocalTag}
          isDebugRevealed={isDebugRevealed}
          sourceKind={sourceKind}
          activeTab={activeTab}
          onTabChange={setActiveTab}
          topSlot={null}
          headerRole={roleSubtitle}
          renderBulletPoints={renderBulletPoints}
          findLinkedPerson={findLinkedPerson}
          onJumpToPerson={handleJumpToPerson}
        />
      </div>
    </div>
  );
};

export default NpcProfileSideCard;

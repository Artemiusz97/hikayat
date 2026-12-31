import { useEffect, useState } from 'react';
import {
  Briefcase,
  Heart,
  MapPin,
  Smartphone,
  User,
  UserMinus,
  X,
} from 'lucide-react';
import { AcrylicModal } from '../../Common/MotionPrimitives';
import AnomalousTagBadge from '../../Common/AnomalousTagBadge';
import { StatusEffectBadge } from '../character/CharacterSheet';
import NpcDossierBody, {
  defaultBulletRenderer,
  isRedundantAgentTierGrade,
  resolveAffiliations,
  resolveAgeGroupLabel,
} from '../contacts/NpcDossierBody';
import { formatCleanLocation } from '../../../utils/locationFormat';
import { formatGender, formatRace, formatTitle } from '../../../utils/npcDemographics';
import { unwrapDebugProfile } from '../../../utils/npcProfile';

const CodexCharacterModal = ({
  isOpen,
  onClose,
  rawNpc,
  session,
  partyNpcNames = new Set(),
  companionBusy = null,
  onToggleCompanion = null,
  onJumpToSavedContact = null,
  findLinkedPerson = null,
  onInspectLinkedNpc = null,
  renderLinkedPerson = null,
  renderBulletPoints = defaultBulletRenderer,
  getRelationshipTier,
  getStandingBadgeClass,
  t,
}) => {
  const [activeTab, setActiveTab] = useState('persona');
  const npc = rawNpc ? unwrapDebugProfile(rawNpc) : null;
  const npcKey = rawNpc?.id || rawNpc?.npc_id || rawNpc?.name || '';

  useEffect(() => {
    setActiveTab('persona');
  }, [npcKey]);

  if (!isOpen || !rawNpc || !npc) return null;

  const score = npc.relationship_score ?? npc.affinity ?? 0;
  const isRomantic = npc.track === 'romantic' || npc.relations?.track === 'romantic';
  const tier = getRelationshipTier(score, isRomantic ? 'romantic' : 'platonic', t);
  const basic = npc.basic_info || {};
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
  const isSavedContact = Boolean(rawNpc.is_contact || npc.is_contact);
  const roleSubtitle =
    npc.public_role ||
    basic.public_role ||
    basic.role ||
    basic.occupation ||
    npc.standing ||
    basic.standing ||
    (basic.faction ? `${basic.faction} Member` : '');
  const { isStudent, club, faction } = resolveAffiliations(npc, basic);
  const standingVal = npc.standing || basic.standing || basic.grade || npc.grade;
  const showStanding = Boolean(
    standingVal &&
    !isRedundantAgentTierGrade(standingVal, isSpecialAgent, isCivilianTag || isFolkloreLocalTag)
  );
  const ageLabel = resolveAgeGroupLabel(npc, basic, isStudent, t);
  const genderInfo = formatGender(basic.gender || npc.gender, t);
  const raceLabel = formatRace(basic.race || npc.race, t);
  const locText = basic.location || npc.location;

  const activeStatusEffects = (Array.isArray(npc.status_effects) ? npc.status_effects : []).filter((s) => {
    const str = typeof s === 'string' ? s.trim() : (s?.name || '').trim();
    return str && !['[]', '{}', '""', "''", 'none', 'null'].includes(str.toLowerCase());
  });

  const handleJumpToPerson = (matchObj) => {
    if (!matchObj?.entry) return;
    if (matchObj.isSavedContact && onJumpToSavedContact) {
      onClose?.();
      onJumpToSavedContact(matchObj.entry.name);
      return;
    }
    if (onInspectLinkedNpc) {
      onInspectLinkedNpc(matchObj.entry);
    }
  };

  return (
    <AcrylicModal
      isOpen={isOpen}
      onClose={onClose}
      label={npc.name || t('codex.character_profile', 'Character Dossier')}
      maxWidthClass="max-w-2xl"
      zIndexClass="z-[60]"
    >
      {/* Header */}
      <div className="px-4 py-3 border-b border-fantasy-border/35 flex items-start justify-between gap-3 shrink-0">
        <div className="flex items-start gap-2.5 min-w-0 flex-1">
          <div
            className={`w-9 h-9 rounded-full flex items-center justify-center border font-bold text-xs shrink-0 mt-0.5 ${
              isRomantic
                ? 'bg-pink-950/40 border-pink-700/60 text-pink-300'
                : 'bg-fantasy-dark border-fantasy-accent/40 text-fantasy-accent'
            }`}
          >
            {isRomantic ? <Heart size={16} aria-hidden="true" /> : <User size={16} aria-hidden="true" />}
          </div>

          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-1.5">
              <h2
                className={`font-bold text-sm sm:text-base leading-snug break-words ${
                  isDeceased ? 'line-through text-gray-300' : 'text-gray-100'
                }`}
              >
                {npc.name}
              </h2>
              {(isSpecialAgent || isFolkloreLocalTag || isCivilianTag) && (
                <AnomalousTagBadge tag={anomTag} t={t} />
              )}
              {isDeceased && (
                <span className="hk-chip text-[11px] bg-rose-950/80 text-rose-200 border border-rose-700/60 font-semibold">
                  {t('codex.deceased', 'Deceased')}
                </span>
              )}
              {isInParty && (
                <span className="hk-chip text-[11px] bg-purple-950/60 text-purple-200 border border-purple-700/50 font-semibold">
                  {t('codex.in_party', 'In Party')}
                </span>
              )}
              {isRomantic && (
                <span className="hk-chip text-[11px] bg-pink-950/60 text-pink-200 border border-pink-700/50 font-semibold">
                  {t('codex.romantic', 'Romantic')}
                </span>
              )}
              {npc.clothing_status && (
                <span className="hk-chip text-[11px] font-mono text-gray-200 border border-fantasy-border/50">
                  {npc.clothing_status}
                </span>
              )}
            </div>

            {(roleSubtitle || npc.workplace_label) && (
              <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 mt-0.5 text-xs text-gray-300 leading-snug">
                {roleSubtitle && <span>{roleSubtitle}</span>}
                {npc.workplace_label && (
                  <span className="inline-flex items-center gap-1 text-emerald-300">
                    <Briefcase size={12} className="shrink-0" aria-hidden="true" />
                    <span>{npc.workplace_label}</span>
                  </span>
                )}
              </div>
            )}
          </div>
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          {isSavedContact && onJumpToSavedContact && (
            <button
              type="button"
              onClick={() => {
                onClose?.();
                onJumpToSavedContact(npc.name);
              }}
              className="hk-btn hk-btn-ghost text-xs text-emerald-300 border border-emerald-700/50 gap-1.5 py-1 px-2.5"
            >
              <Smartphone size={13} aria-hidden="true" />
              <span>{t('codex.open_in_contacts', 'Open in Contacts')}</span>
            </button>
          )}
          <button
            type="button"
            onClick={onClose}
            aria-label={t('common.close', 'Close')}
            title={t('common.close', 'Close')}
            className="hk-icon-btn h-8 min-w-8"
          >
            <X size={16} aria-hidden="true" />
          </button>
        </div>
      </div>

      {/* Scrollable Body */}
      <div className="flex-initial min-h-0 overflow-y-auto overscroll-contain p-4 space-y-3">
        {activeStatusEffects.length > 0 && (
          <div className="flex flex-wrap gap-1.5">
            {activeStatusEffects.map((eff, i) => (
              <StatusEffectBadge key={i} effect={eff} />
            ))}
          </div>
        )}

        {/* Relationship Meter */}
        <div className="space-y-1">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className={`font-bold ${tier.color}`}>{tier.label}</span>
            <span className="font-mono font-semibold text-gray-200 tabular-nums">
              {score > 0 ? `+${score}` : score}
            </span>
          </div>
          <div className="h-1.5 w-full bg-gray-900/70 rounded-full overflow-hidden border border-fantasy-border/40">
            <div
              className={`h-full ${tier.bg} transition-all duration-300`}
              style={{ width: `${Math.max(5, Math.min(100, ((score + 100) / 400) * 100))}%` }}
            />
          </div>
        </div>

        {/* Identity Chips */}
        {(showStanding || ageLabel || club || faction || raceLabel || genderInfo || basic.age || npc.age || locText) && (
          <div className="flex flex-wrap items-center gap-1.5">
            {showStanding && (
              <span className={`hk-chip text-[11px] border ${getStandingBadgeClass(standingVal)}`}>
                {formatTitle(standingVal)}
              </span>
            )}
            {ageLabel && (
              <span className="hk-chip text-[11px] bg-amber-950/40 text-amber-200 border border-amber-700/50">
                {ageLabel}
              </span>
            )}
            {club && (
              <span className="hk-chip text-[11px] bg-cyan-950/40 text-cyan-200 border border-cyan-700/50">
                {formatTitle(club)}
              </span>
            )}
            {faction && (
              <span className="hk-chip text-[11px] bg-slate-900/60 text-gray-200 border border-slate-700/50">
                {formatTitle(faction)}
              </span>
            )}
            {raceLabel && (
              <span className="hk-chip text-[11px] text-gray-200 border border-fantasy-border/40">
                {raceLabel}
              </span>
            )}
            {genderInfo && (
              <span className="hk-chip text-[11px] text-gray-200 border border-fantasy-border/40">
                {genderInfo.symbol ? `${genderInfo.symbol} ` : ''}
                {genderInfo.label}
              </span>
            )}
            {(basic.age || npc.age) && (
              <span className="hk-chip text-[11px] text-gray-200 border border-fantasy-border/40">
                {t('codex.age_label', { age: basic.age || npc.age, defaultValue: `Age ${basic.age || npc.age}` })}
              </span>
            )}
            {locText && (
              <span className="hk-chip text-[11px] text-gray-200 border border-fantasy-border/40 gap-1">
                <MapPin size={11} className="text-fantasy-accent shrink-0" aria-hidden="true" />
                <span>{formatCleanLocation(locText)}</span>
              </span>
            )}
          </div>
        )}

        <NpcDossierBody
          npc={npc}
          npcKey={npcKey}
          session={session}
          t={t}
          isDeceased={isDeceased}
          isInParty={isInParty}
          isSpecialAgent={isSpecialAgent}
          isCivilianTag={isCivilianTag}
          isFolkloreLocalTag={isFolkloreLocalTag}
          isDebugRevealed={Boolean(rawNpc.debug_revealed)}
          hideDebugBadges={true}
          sourceKind="codex"
          activeTab={activeTab}
          onTabChange={setActiveTab}
          topSlot={
            isInParty && onToggleCompanion ? (
              <div className="hk-flat-row justify-between border border-fantasy-border/35">
                <span className="text-xs text-gray-200">
                  {t('codex.in_party_desc', 'Currently traveling in your party.')}
                </span>
                <button
                  type="button"
                  disabled={companionBusy === npc.name}
                  onClick={() => onToggleCompanion(npc.name, true)}
                  className="hk-btn text-xs border bg-red-950/50 border-red-700/60 text-red-200 hover:bg-red-900/60 gap-1.5 py-1 px-2.5 shrink-0"
                >
                  <UserMinus size={13} aria-hidden="true" />
                  <span>{companionBusy === npc.name ? '...' : t('codex.dismiss', 'Dismiss')}</span>
                </button>
              </div>
            ) : null
          }
          headerRole={roleSubtitle}
          renderBulletPoints={renderBulletPoints}
          findLinkedPerson={findLinkedPerson}
          renderLinkedPerson={renderLinkedPerson}
          onJumpToPerson={handleJumpToPerson}
        />
      </div>
    </AcrylicModal>
  );
};

export default CodexCharacterModal;

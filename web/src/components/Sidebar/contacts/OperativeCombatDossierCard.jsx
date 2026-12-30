import { useRef, useState } from 'react';
import { HelpCircle } from 'lucide-react';
import AnchoredPopover from '../../Common/AnchoredPopover';
import { formatTitle } from '../../../utils/npcDemographics';
import { isAnomalousScenarioKey } from '../../../utils/session';

const EMPTY_AFFIL_VALUES = new Set(['none', 'unaffiliated', 'unknown', 'general']);

const cleanDisplayText = (val) => {
  const s = String(val ?? '').trim();
  if (!s || EMPTY_AFFIL_VALUES.has(s.toLowerCase())) return '';
  return s;
};

/**
 * Shared Combat Dossier (Special Agents), Spirit Resident card, and Civilian
 * Classification card rendered inside the Persona tab (embeddedInPersona=true)
 * or standalone across Contacts / Codex cards.
 */
export default function OperativeCombatDossierCard({
  npc,
  isSpecialAgent = false,
  isCivilianTag = false,
  isFolkloreLocalTag = false,
  isInParty = false,
  isDeceased = false,
  isDebugRevealed = false,
  scenario = null,
  embeddedInPersona = false,
  hasIntrinsicCard = false,
  headerRole = '',
  t,
}) {
  const tr = typeof t === 'function' ? t : (_key, fallback) => fallback;
  const [helpOpen, setHelpOpen] = useState(false);
  const helpBtnRef = useRef(null);

  const basic = npc?.basic_info || {};
  const anomTag = npc?.anomalous_npc_tag || basic.anomalous_npc_tag || null;
  const resolvedSpecialAgent = Boolean(isSpecialAgent || anomTag === 'special_agent');
  const resolvedFolkloreLocal = Boolean(isFolkloreLocalTag || anomTag === 'folklore_local');
  const resolvedCivilian = Boolean(
    (isCivilianTag || anomTag === 'civilian') && !resolvedFolkloreLocal && !resolvedSpecialAgent
  );

  if (!npc || (!resolvedSpecialAgent && !resolvedFolkloreLocal && !resolvedCivilian)) {
    return null;
  }

  const normalizedHeaderRole = String(headerRole || '').trim().toLowerCase();
  const score = npc.relationship_score ?? npc.affinity_score ?? npc.affinity ?? 0;
  const isCombatDossierUnlocked = Boolean(
    (npc.dossier_stage ?? 1) >= 2 ||
      score >= 15 ||
      isInParty ||
      isDebugRevealed ||
      npc.same_faction_colleague
  );
  const intrDossier =
    npc.intrinsic_dossier && typeof npc.intrinsic_dossier === 'object'
      ? npc.intrinsic_dossier
      : null;
  const intrStage = intrDossier ? Math.max(0, Math.min(2, Number(intrDossier.stage ?? 0))) : null;

  const renderIntrinsicSummary = (accentClass = 'bg-black/45 border-fantasy-border/50 text-gray-200') => {
    if (!intrDossier || (embeddedInPersona && hasIntrinsicCard)) return null;
    const showLevel = intrStage >= 1 && intrDossier.level !== null && intrDossier.level !== undefined;
    const statureCue = intrDossier.stature_cue;
    if (!showLevel && !statureCue && !intrDossier.debug_unmasked) return null;
    return (
      <div
        data-testid="operative-intrinsic-summary"
        className={`flex flex-wrap items-center gap-1.5 text-xs px-2 py-1 rounded border leading-snug ${accentClass}`}
      >
        {showLevel && (
          <span className="font-mono font-bold px-1.5 py-0.5 rounded text-[11px] bg-fantasy-accent/15 text-fantasy-accent border border-fantasy-accent/40 leading-snug">
            {tr('dossier.level_badge', 'Lv. {{level}}', { level: intrDossier.level })}
          </span>
        )}
        {intrDossier.debug_unmasked && (
          <span className="font-mono font-bold px-1.5 py-0.5 rounded text-[11px] bg-purple-950/80 text-purple-200 border border-purple-600/60 leading-snug">
            {tr('dossier.debug_unmasked_badge', 'DEBUG · Unmasked')}
          </span>
        )}
        {statureCue && <span className="text-gray-200 leading-snug">{statureCue}</span>}
      </div>
    );
  };

  if (resolvedSpecialAgent) {
    const agentTier = npc.agent_tier || basic.agent_tier || 1;
    const rankTitle =
      npc.rank_title ||
      basic.rank_title ||
      tr('codex.tier_operative_fallback', 'Tier {{tier}} Operative', { tier: agentTier });
    const agentClass =
      npc.agent_class ||
      basic.agent_class ||
      basic.role ||
      tr('codex.special_agent_fallback', 'Special Agent');
    const cMaxHp = npc.combat_max_hp ?? 130;
    const cHp = npc.combat_hp ?? cMaxHp;
    const cMaxMp = npc.combat_max_mp ?? 60;
    const cMp = npc.combat_mp ?? cMaxMp;
    const wName = npc.weapon_profile?.name || '';
    const attr = npc.attribute || basic.attribute;
    const archetype = npc.combat_archetype || basic.combat_archetype;
    const medium = isDebugRevealed
      ? (npc.debug_ability_medium || npc.ability_medium)
      : npc.ability_medium;
    const abilities =
      (isDebugRevealed
        ? (npc.debug_innate_ability_details || npc.innate_ability_details)
        : npc.innate_ability_details) || [];

    return (
      <section
        className={
          embeddedInPersona
            ? 'hk-flat-section space-y-2'
            : 'bg-cyan-950/20 border border-cyan-800/50 rounded-lg p-2.5 space-y-2'
        }
      >
        <div className="flex items-center justify-between gap-2 flex-wrap">
          <span className="text-xs font-semibold text-cyan-300 uppercase tracking-wider flex items-center gap-1">
            <span>⚡</span>
            <span>{tr('codex.operative_dossier', 'Operative Combat Dossier')}</span>
          </span>
          <span className="text-[11px] font-mono px-1.5 py-0.5 rounded bg-cyan-950/70 text-cyan-200 border border-cyan-700/50 font-semibold">
            {tr('codex.tier_label', 'Tier')} {agentTier} • {rankTitle}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
          <span className="px-1.5 py-0.5 rounded bg-black/60 text-gray-200 border border-fantasy-border/50">
            {tr('codex.class_label', 'Class')}: <strong className="text-gray-100">{agentClass}</strong>
          </span>
          {attr && (
            <span className="px-1.5 py-0.5 rounded bg-cyan-950/60 text-cyan-200 border border-cyan-700/50 font-semibold">
              🧬 {tr(`awakened.attrs.${String(attr).toLowerCase()}`, formatTitle(attr))}
            </span>
          )}
          {archetype && (
            <span className="px-1.5 py-0.5 rounded bg-indigo-950/60 text-indigo-200 border border-indigo-700/50 font-semibold">
              🛡️ {formatTitle(archetype)}
            </span>
          )}
          {isCombatDossierUnlocked && medium && (
            <span className="px-1.5 py-0.5 rounded bg-purple-950/60 text-purple-200 border border-purple-700/50 font-semibold">
              ⚙️ {formatTitle(medium)}
            </span>
          )}
          <span className="px-1.5 py-0.5 rounded bg-red-950/40 text-red-300 border border-red-800/40 font-mono">
            ❤️ {cHp}/{cMaxHp} HP
          </span>
          <span className="px-1.5 py-0.5 rounded bg-blue-950/40 text-blue-300 border border-blue-800/40 font-mono">
            💧 {cMp}/{cMaxMp} MP
          </span>
          {wName && (
            <span className="px-1.5 py-0.5 rounded bg-amber-950/35 text-amber-200 border border-amber-800/40">
              ⚔️ {wName}
            </span>
          )}
        </div>

        {renderIntrinsicSummary('bg-cyan-950/30 border-cyan-800/45 text-cyan-100')}

        {isCombatDossierUnlocked && abilities.length > 0 ? (
          <div className="space-y-1.5 pt-1 border-t border-cyan-900/40">
            <span className="text-xs font-semibold uppercase tracking-wider text-gray-300 block">
              {tr('codex.innate_abilities', 'Innate Special Abilities')}
            </span>
            <div className="grid grid-cols-1 gap-1.5">
              {abilities.map((ab, abIdx) => (
                <div
                  key={ab.id || abIdx}
                  className={`p-2 rounded border text-xs leading-snug ${
                    ab.is_ultimate
                      ? 'bg-purple-950/35 border-purple-700/50 text-purple-100'
                      : 'bg-black/40 border-fantasy-border/40 text-gray-200'
                  }`}
                >
                  <div className="flex items-center justify-between gap-1.5">
                    <span className="font-semibold text-gray-100 flex flex-wrap items-center gap-1">
                      <span>{ab.emoji || '✨'}</span>
                      <span>{ab.name}</span>
                      {ab.is_ultimate && (
                        <span className="text-[11px] px-1.5 py-0.5 rounded bg-purple-900/80 text-purple-200 border border-purple-600/50 font-mono uppercase">
                          {tr('codex.ultimate_badge', 'Ultimate')}
                        </span>
                      )}
                    </span>
                    <span className="text-[11px] font-mono text-cyan-300 shrink-0">
                      {ab.is_ultimate ? tr('codex.ultimate_cost_badge', '3 Pips • 0 MP') : `${ab.mp_cost ?? 10} MP`}
                    </span>
                  </div>
                  {ab.desc && <p className="text-xs text-gray-300 mt-0.5">{ab.desc}</p>}
                </div>
              ))}
            </div>
          </div>
        ) : (
          <p className="text-xs text-gray-300 italic pt-1 border-t border-cyan-900/40">
            🔒 {tr('awakened.dossier_stage2_locked', 'Stage 2 Classified — Unlocks at Affinity 15+, Party Companion, or Same-Faction Colleague.')}
          </p>
        )}
      </section>
    );
  }

  if (resolvedFolkloreLocal) {
    const rawFolkloreRole = cleanDisplayText(
      basic.public_role || basic.role || npc.public_role || npc.role || basic.occupation || npc.occupation
    );
    const folkloreRole =
      rawFolkloreRole &&
      rawFolkloreRole.toLowerCase() !== 'folklore local' &&
      !(embeddedInPersona && normalizedHeaderRole && rawFolkloreRole.toLowerCase() === normalizedHeaderRole)
        ? rawFolkloreRole
        : '';
    const noteText = isDeceased
      ? tr('codex.civilian_deceased_note', 'Perished permanently during an anomalous incursion due to lacking innate mana protection.')
      : tr('codex.spirit_resident_note', 'Spirit-realm resident. Eligible as a Contact, but cannot be recruited into your field party.');
    const usePopoverNote = embeddedInPersona && !isDeceased;

    return (
      <section
        className={
          embeddedInPersona
            ? 'hk-flat-section space-y-1.5'
            : `p-2.5 rounded-lg border space-y-1.5 ${
                isDeceased
                  ? 'bg-rose-950/25 border-rose-800/50 text-rose-200'
                  : 'bg-amber-950/25 border-amber-700/50 text-amber-100'
              }`
        }
      >
        <div className="flex items-center justify-between gap-2 flex-wrap">
          <span className="text-xs font-semibold uppercase tracking-wider text-gray-100 flex items-center gap-1 leading-snug">
            <span>{isDeceased ? '💀' : '⛩️'}</span>
            <span>{tr('codex.spirit_resident_classification', 'Spirit Resident Classification')}</span>
          </span>
          <div className="flex items-center gap-1.5">
            <span className="text-[11px] font-mono px-1.5 py-0.5 rounded bg-black/50 text-amber-200 border border-amber-700/50 leading-snug">
              100 HP • 0 MP ({tr('codex.spirit_resident_tag', 'Spirit Resident')})
            </span>
            {usePopoverNote && (
              <button
                ref={helpBtnRef}
                type="button"
                onClick={() => setHelpOpen((prev) => !prev)}
                aria-expanded={helpOpen}
                aria-label={tr('codex.classification_rules_aria', 'Classification details')}
                className="hk-icon-btn h-7 min-w-7"
              >
                <HelpCircle size={14} className="text-gray-400" aria-hidden="true" />
              </button>
            )}
          </div>
        </div>
        {usePopoverNote && (
          <AnchoredPopover
            anchorRef={helpBtnRef}
            open={helpOpen}
            onClose={() => setHelpOpen(false)}
            width={280}
            label={tr('codex.classification_rules_aria', 'Classification details')}
          >
            <p className="p-3 text-xs text-gray-200 leading-relaxed">{noteText}</p>
          </AnchoredPopover>
        )}
        {folkloreRole && (
          <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
            <span className="px-1.5 py-0.5 rounded bg-black/45 text-amber-100 border border-amber-700/40 font-medium leading-snug">
              {folkloreRole}
            </span>
          </div>
        )}
        {renderIntrinsicSummary('bg-amber-950/30 border-amber-700/45 text-amber-100')}
        {!usePopoverNote && (
          <p className={`text-xs leading-snug ${isDeceased ? 'text-rose-200' : 'text-amber-200'}`}>
            {noteText}
          </p>
        )}
      </section>
    );
  }

  const rawCivilianRole = cleanDisplayText(
    basic.public_role || basic.role || npc.public_role || npc.role || basic.occupation || npc.occupation
  );
  const civilianRole =
    rawCivilianRole &&
    !(embeddedInPersona && normalizedHeaderRole && rawCivilianRole.toLowerCase() === normalizedHeaderRole)
      ? rawCivilianRole
      : '';
  const civilianEmployer = cleanDisplayText(
    basic.employer ||
      npc.employer ||
      basic.faction_name ||
      npc.faction_name ||
      npc.faction_affiliation ||
      basic.faction ||
      npc.faction
  );
  const resolvedScenario = scenario ?? npc?.scenario ?? null;
  const showUnawakenedPenalty =
    resolvedScenario !== null && resolvedScenario !== ''
      ? isAnomalousScenarioKey(resolvedScenario)
      : false;
  const civilianNoteText = isDeceased
    ? tr('codex.civilian_deceased_note', 'Perished permanently during an anomalous incursion due to lacking innate mana protection.')
    : tr('codex.civilian_party_note', 'Mundane citizen with no mana or special abilities. Eligible as a Contact, but cannot be recruited into your field party.');
  const usePopoverCivilianNote = embeddedInPersona && !isDeceased;

  return (
    <section
      className={
        embeddedInPersona
          ? 'hk-flat-section space-y-1.5'
          : `p-2.5 rounded-lg border space-y-1.5 ${
              isDeceased
                ? 'bg-rose-950/25 border-rose-800/50 text-rose-200'
                : 'bg-slate-950/60 border-slate-700/60 text-slate-300'
            }`
      }
    >
      <div className="flex items-center justify-between gap-2 flex-wrap">
        <span className="text-xs font-semibold uppercase tracking-wider text-gray-100 flex items-center gap-1 leading-snug">
          <span>{isDeceased ? '💀' : '👤'}</span>
          <span>{tr('codex.civilian_classification', 'Civilian Classification')}</span>
        </span>
        <div className="flex items-center gap-1.5">
          <span className="text-[11px] font-mono px-1.5 py-0.5 rounded bg-black/50 text-gray-200 border border-slate-700/50 leading-snug">
            100 HP • 0 MP ({tr('codex.unawakened_tag', 'Unawakened')})
          </span>
          {usePopoverCivilianNote && (
            <button
              ref={helpBtnRef}
              type="button"
              onClick={() => setHelpOpen((prev) => !prev)}
              aria-expanded={helpOpen}
              aria-label={tr('codex.classification_rules_aria', 'Classification details')}
              className="hk-icon-btn h-7 min-w-7"
            >
              <HelpCircle size={14} className="text-gray-400" aria-hidden="true" />
            </button>
          )}
        </div>
      </div>
      {usePopoverCivilianNote && (
        <AnchoredPopover
          anchorRef={helpBtnRef}
          open={helpOpen}
          onClose={() => setHelpOpen(false)}
          width={280}
          label={tr('codex.classification_rules_aria', 'Classification details')}
        >
          <p className="p-3 text-xs text-gray-200 leading-relaxed">{civilianNoteText}</p>
        </AnchoredPopover>
      )}
      {(civilianRole || civilianEmployer) && (
        <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
          {civilianRole && (
            <span className="px-1.5 py-0.5 rounded bg-black/50 text-gray-100 border border-slate-700/50 font-medium leading-snug">
              💼 {civilianRole}
            </span>
          )}
          {civilianEmployer && (
            <span className="px-1.5 py-0.5 rounded bg-black/50 text-gray-200 border border-slate-700/50 leading-snug">
              {tr('codex.employer_label', 'Employer')}: <strong className="text-gray-100">{civilianEmployer}</strong>
            </span>
          )}
        </div>
      )}
      {showUnawakenedPenalty && (
        <div
          data-testid="civilian-unawakened-penalty-badge"
          className="px-2 py-1 rounded border border-amber-600/55 bg-amber-950/45 text-amber-200 text-[11px] font-semibold leading-snug break-words"
        >
          {tr(
            'codex.unawakened_penalty_badge',
            'Unawakened (Mundane vs. Anomaly: -50% DMG · Cannot harm Incorporeal)'
          )}
        </div>
      )}
      {renderIntrinsicSummary('bg-slate-900/60 border-slate-700/55 text-gray-200')}
      {!usePopoverCivilianNote && (
        <p className={`text-xs leading-snug ${isDeceased ? 'text-rose-200' : 'text-gray-300'}`}>
          {civilianNoteText}
        </p>
      )}
    </section>
  );
}

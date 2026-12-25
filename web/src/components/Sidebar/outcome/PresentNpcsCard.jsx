import { useMemo } from 'react';
import { useTranslation } from 'react-i18next';
import { ChevronDown, MapPin, Users } from 'lucide-react';
import { StatusEffectBadge } from '../character/CharacterSheet';
import { getRelationshipTier } from '../codex/CodexPanel';
import { getLeafLocationLabel } from '../../../utils/locationFormat';
import { resolveNpcDemographics } from '../../../utils/npcDemographics';
import { isAnomalousNpc, normalizeActorName } from '../../../utils/sceneTargets';
import { resolveDialoguePartnerSet as resolveDialoguePartners } from '../../../utils/npcProfile';
import { useUiPreferences } from '../../../theme/UiPreferencesProvider';
import {
  deriveExcitementStatusKey,
  formatExcitementDelta,
  getExcitementDisplayText,
  getIntimacyStageLabel,
  resolveIntimacyStageKey,
} from '../../../utils/excitementMeter';

const DRIVE_TAG_META = {
  wants_romance: {
    fallback: 'Wants Romance',
    pillClass: 'bg-rose-500/15 text-rose-200 border border-rose-400/35',
  },
  lustful: {
    fallback: 'Lustful',
    pillClass: 'bg-amber-500/20 text-amber-200 border border-rose-400/40',
  },
  afterglow: {
    fallback: 'Afterglow',
    pillClass: 'bg-violet-500/20 text-violet-200 border border-violet-400/35',
  },
};
import {
  AcrylicPanel,
  CollapsibleSection,
  MotionButton,
} from '../../Common/MotionPrimitives';
import { computeTurnOutcomesList } from './outcomeHelpers';

export const PresentNpcsCard = ({
  session,
  onSelectContact,
  onQuickAction: _onQuickAction,
  selectedNpcName = null,
  collapsed = false,
  onToggleCollapse,
  isSheet = false,
  className = '',
}) => {
  const { t } = useTranslation();
  const { excitementMeterMode } = useUiPreferences();
  const isQualitative = excitementMeterMode === 'qualitative';
  const npcs = Array.isArray(session?.current_npcs) ? session.current_npcs : [];
  const locationLabel = getLeafLocationLabel(
    session,
    t('scene.present', 'Present in Scene')
  );
  const fullLocationTitle = session?.current_location || locationLabel;
  const dialoguePartners = useMemo(
    () => resolveDialoguePartners(session),
    [session]
  );
  const turnOutcomes = useMemo(
    () => computeTurnOutcomesList(session),
    [session]
  );

  const header = (
    <div
      className={`px-3.5 py-2.5 flex items-center justify-between gap-2 shrink-0 ${
        collapsed && !isSheet ? '' : 'border-b border-fantasy-border/25'
      }`.trim()}
    >
      <div
        className="flex items-center gap-1.5 min-w-0 flex-1"
        title={fullLocationTitle}
      >
        <MapPin size={14} className="text-fantasy-accent shrink-0" aria-hidden="true" />
        <span
          data-testid="scene-location-title"
          className="text-xs font-semibold text-gray-100 leading-snug break-words min-w-0"
        >
          {locationLabel}
        </span>
        {session?.crowd_state?.density &&
          session.crowd_state.density !== 'empty' && (
            <span
              className="hk-chip hk-chip-accent text-[10px] shrink-0"
              title={session.crowd_state.flavor || ''}
            >
              {t(
                `scene.crowd_density_${session.crowd_state.density}`,
                session.crowd_state.density
              )}
            </span>
          )}
      </div>
      <div className="flex items-center gap-1 shrink-0">
        <span
          data-testid="scene-present-count"
          className="hk-chip inline-flex items-center gap-1 tabular-nums"
          title={`${t('scene.present', 'Present in Scene')}: ${npcs.length}`}
          aria-label={`${t('scene.present', 'Present in Scene')}: ${npcs.length}`}
        >
          <Users size={11} className="shrink-0 opacity-80" aria-hidden="true" />
          <span>{npcs.length}</span>
        </span>
        {!isSheet && onToggleCollapse && (
          <MotionButton
            onClick={onToggleCollapse}
            className="hk-icon-btn h-7 min-w-7 text-gray-400 hover:text-gray-100"
            aria-expanded={!collapsed}
            aria-label={
              collapsed
                ? t('nav.expand', 'Expand')
                : t('nav.collapse', 'Collapse')
            }
            title={
              collapsed
                ? t('nav.expand', 'Expand')
                : t('nav.collapse', 'Collapse')
            }
          >
            <ChevronDown
              size={14}
              className={`transition-transform duration-200 ${collapsed ? '' : 'rotate-180'}`}
            />
          </MotionButton>
        )}
      </div>
    </div>
  );

  const phys = session?.player_physical_state;
  const excitementVisible = Boolean(session?.player_excitement?.visible);
  const showPhysicalStrip = Boolean(phys?.has_non_default && !excitementVisible);
  const removedAccLabels = {
    gloves: t('scene.removed_gloves', 'Gloves off'),
    head: t('scene.removed_head', 'Headgear off'),
    face: t('scene.removed_face', 'Mask off'),
    outerwear: t('scene.removed_outerwear', 'Coat off'),
    footwear: t('scene.removed_footwear', 'Barefoot'),
  };

  const listBody = (
    <div className="overflow-y-auto overscroll-contain [scrollbar-gutter:stable] custom-scrollbar px-3 py-1.5 flex-1 min-h-0">
      {showPhysicalStrip && (
        <div
          data-testid="player-physical-state-strip"
          className="mb-1.5 flex flex-wrap items-center gap-1 pb-1.5 border-b border-fantasy-border/25 text-[10px] leading-snug"
        >
          {phys.posture_is_non_default && phys.posture && (
            <span className="hk-chip bg-white/5 border border-fantasy-border/35 text-gray-200 leading-snug">
              {t('scene.posture_label', 'Posture')}: {phys.posture}
            </span>
          )}
          {phys.holding_is_active && phys.holding && (
            <span className="hk-chip bg-amber-500/10 border border-amber-400/30 text-amber-100 leading-snug">
              {t('scene.holding_label', 'Holding')}: {phys.holding}
            </span>
          )}
          {phys.in_cover && (
            <span className="hk-chip bg-emerald-500/15 border border-emerald-400/30 text-emerald-200 leading-snug">
              {t('scene.in_cover_badge', 'In Cover')}
            </span>
          )}
          {phys.is_wet && (
            <span className="hk-chip bg-sky-500/15 border border-sky-400/30 text-sky-200 leading-snug">
              {t('scene.wet_badge', 'Wet')}
            </span>
          )}
          {phys.is_bloodied && (
            <span className="hk-chip bg-red-500/15 border border-red-400/35 text-red-200 leading-snug">
              {t('scene.bloodied_badge', 'Bloodied')}
            </span>
          )}
          {Array.isArray(phys.removed_accessories) &&
            phys.removed_accessories.map((slot) => (
              <span
                key={slot}
                className="hk-chip bg-rose-500/10 border border-rose-400/25 text-rose-100 leading-snug"
              >
                {removedAccLabels[slot] || slot}
              </span>
            ))}
        </div>
      )}
      <div className="pt-1 pb-0.5 text-[10px] font-semibold uppercase tracking-wider text-gray-400">
        {t('scene.present', 'Present in Scene')}
      </div>
      {npcs.length === 0 ? (
        <p className="py-5 text-center text-xs text-gray-400 italic">
          {t('scene.no_npcs', 'No other characters in the immediate area.')}
        </p>
      ) : (
        <div className="divide-y divide-fantasy-border/25">
          {npcs.map((npc, idx) => {
            const name =
              typeof npc === 'string' ? npc : npc?.name || 'Unknown';
            const isPartner = dialoguePartners.has(name.toLowerCase().trim());
            const clothing =
              typeof npc === 'object' ? npc?.clothing_status : null;
            const anomTag =
              typeof npc === 'object'
                ? npc?.anomalous_npc_tag || npc?.basic_info?.anomalous_npc_tag
                : null;
            const isAnomaly = isAnomalousNpc(npc);
            const statusEffects = (
              typeof npc === 'object' && Array.isArray(npc?.status_effects)
                ? npc.status_effects
                : []
            ).filter((eff) => {
              const str = (
                typeof eff === 'string' ? eff : eff?.name || ''
              ).trim();
              const low = str.toLowerCase();
              return (
                str &&
                str !== '[]' &&
                str !== '{}' &&
                str !== '""' &&
                str !== "''" &&
                low !== 'none' &&
                low !== 'null' &&
                low !== 'present' &&
                low !== 'absent' &&
                low !== 'nearby'
              );
            });

            const score = npc?.relationship_score ?? npc?.affinity ?? 0;
            const isRomantic =
              npc?.track === 'romantic' || npc?.relations?.track === 'romantic';
            const tier = getRelationshipTier(
              score,
              isRomantic ? 'romantic' : 'platonic',
              t
            );

            const physExc = session?.physical_state?.excitement;
            const physActors =
              physExc?.actors && typeof physExc.actors === 'object'
                ? physExc.actors
                : {};
            const climaxMap =
              session?.physical_state?.climax_state?.partner_climaxes &&
              typeof session.physical_state.climax_state.partner_climaxes ===
                'object'
                ? session.physical_state.climax_state.partner_climaxes
                : {};
            const npcStageKey =
              typeof npc === 'object' && npc !== null
                ? resolveIntimacyStageKey(
                    npc?.excitement_stage_key || npc?.excitement_stage
                  )
                : '';
            const npcHasOwnExc =
              typeof npc === 'object' &&
              npc !== null &&
              ((npc?.excitement_meter !== undefined &&
                npc?.excitement_meter !== null) ||
                Boolean(npc?.excitement_bar_visible) ||
                Boolean(npc?.excitement_active) ||
                Boolean(npcStageKey));
            let actorExc = npcHasOwnExc
              ? {
                  meter:
                    npc?.excitement_meter !== undefined &&
                    npc?.excitement_meter !== null
                      ? Number(npc.excitement_meter)
                      : 0,
                  delta: npc?.excitement_delta,
                  status: npc?.excitement_status,
                  statusKey: npc?.excitement_status_key,
                  climaxed: Boolean(npc?.excitement_climaxed),
                  climaxesCount: Number(npc?.excitement_climaxes_count || 0),
                  satisfactionState: String(npc?.excitement_satisfaction || '').trim().toLowerCase(),
                  active: Boolean(npc?.excitement_active),
                  barVisible: Boolean(npc?.excitement_bar_visible),
                  stage: npc?.excitement_stage || '',
                  stageKey: npcStageKey,
                }
              : null;

            if (!actorExc && physActors) {
              const cleanN = name.toLowerCase().trim();
              let matchedClim = false;
              for (const [ck, cv] of Object.entries(climaxMap)) {
                const cleanCk = String(ck || '').toLowerCase().trim();
                if (
                  cleanCk &&
                  (cleanCk === cleanN ||
                    cleanN.includes(cleanCk) ||
                    cleanCk.includes(cleanN))
                ) {
                  matchedClim = Boolean(cv);
                  break;
                }
              }
              for (const [k, v] of Object.entries(physActors)) {
                const cleanK = String(k || '').toLowerCase().trim();
                if (
                  cleanK &&
                  (cleanK === cleanN ||
                    cleanN.includes(cleanK) ||
                    cleanK.includes(cleanN))
                ) {
                  actorExc = v
                    ? {
                        ...v,
                        climaxed: Boolean(
                          v.climaxed ||
                            matchedClim ||
                            Number(v.climaxes_count || 0) > 0
                        ),
                        climaxesCount: Number(v.climaxes_count || 0),
                        satisfactionState: String(v.satisfaction_state || '').trim().toLowerCase(),
                      }
                    : null;
                  break;
                }
              }
            }

            if (!actorExc) {
              const latestTurn = turnOutcomes[0];
              const intUp = latestTurn?.intimateUpdate;
              const intUpStageKey = resolveIntimacyStageKey(
                intUp?.stage_key || intUp?.stage
              );
              if (intUp?.active || intUp?.bar_visible || intUpStageKey) {
                const cleanN = name.toLowerCase().trim();
                const pMatch = (intUp.partner_meters || []).find((pm) => {
                  const pName = String(pm?.name || '').toLowerCase().trim();
                  return (
                    pName &&
                    (pName === cleanN ||
                      cleanN.includes(pName) ||
                      pName.includes(cleanN))
                  );
                });
                if (pMatch) {
                  actorExc = {
                    ...pMatch,
                    climaxesCount: Number(pMatch.climaxes_count || 0),
                    satisfactionState: String(pMatch.satisfaction_state || '').trim().toLowerCase(),
                    barVisible: Boolean(intUp.bar_visible || intUp.active),
                    stage: intUp.stage || '',
                    stageKey: intUpStageKey,
                  };
                } else if (
                  (intUp.partner_meter !== undefined || intUp.bar_visible) &&
                  isPartner
                ) {
                  actorExc = {
                    meter: Number(intUp.partner_meter ?? 0),
                    delta: intUp.partner_delta,
                    status: intUp.partner_status || '',
                    statusKey: intUp.partner_status_key || '',
                    climaxed: Boolean(intUp.partner_climaxed),
                    climaxesCount: Number(intUp.partner_climaxes_count || 0),
                    satisfactionState: String(
                      (intUp.partner_satisfaction && intUp.partner_satisfaction[name]) || ''
                    ).trim().toLowerCase(),
                    active: Boolean(intUp.active),
                    barVisible: Boolean(intUp.bar_visible || intUp.active),
                    stage: intUp.stage || '',
                    stageKey: intUpStageKey,
                  };
                }
              }
            }

            const hasExplicitBarFlag =
              typeof npc === 'object' &&
              npc !== null &&
              Object.prototype.hasOwnProperty.call(
                npc,
                'excitement_bar_visible'
              );
            const explicitNpcHidden = Boolean(
              hasExplicitBarFlag &&
                npc.excitement_bar_visible === false &&
                !npc.excitement_active &&
                !npcStageKey
            );
            const allowPhysFallback = !explicitNpcHidden;
            const resolvedStageKey = resolveIntimacyStageKey(
              actorExc?.stageKey ||
                actorExc?.stage ||
                npcStageKey ||
                (allowPhysFallback && (actorExc || isPartner)
                  ? physExc?.stage_key || physExc?.stage
                  : '')
            );
            const excMeter =
              actorExc?.meter !== undefined && actorExc?.meter !== null
                ? Number(actorExc.meter)
                : resolvedStageKey && (actorExc || (isPartner && allowPhysFallback))
                  ? 0
                  : null;
            const isExcActive = Boolean(
              actorExc?.active ||
                (typeof npc === 'object' && npc?.excitement_active) ||
                (allowPhysFallback && (actorExc || isPartner) && physExc?.active)
            );
            const isBarVisible = hasExplicitBarFlag
              ? Boolean(
                  npc.excitement_bar_visible ||
                    npc.excitement_active ||
                    npcStageKey ||
                    actorExc?.barVisible ||
                    actorExc?.active ||
                    (actorExc && Number(actorExc.meter || 0) > 0)
                )
              : Boolean(
                  actorExc?.barVisible ||
                    isExcActive ||
                    Boolean(resolvedStageKey) ||
                    (isPartner && physExc?.bar_visible) ||
                    (excMeter !== null && excMeter > 0)
                );
            const showExcitement =
              !isAnomaly && isBarVisible && excMeter !== null;
            const rawSatFromPhys = (() => {
              const satMap = physExc?.partner_satisfaction;
              if (!satMap || typeof satMap !== 'object') return '';
              const cleanN = name.toLowerCase().trim();
              for (const [sk, sv] of Object.entries(satMap)) {
                if (String(sk || '').toLowerCase().trim() === cleanN) {
                  return String(sv || '').trim().toLowerCase();
                }
              }
              return '';
            })();
            const rawSatState = String(
              actorExc?.satisfactionState ||
                (typeof npc === 'object' && npc !== null ? npc?.excitement_satisfaction : '') ||
                rawSatFromPhys ||
                ''
            ).trim().toLowerCase();
            const satisfactionState =
              rawSatState === 'satisfied' || rawSatState === 'not_satisfied' ? rawSatState : '';
            const rawClimCount = Number(
              actorExc?.climaxesCount ||
                (typeof npc === 'object' && npc !== null ? npc?.excitement_climaxes_count : 0) ||
                0
            );
            const climaxesCount = rawClimCount > 0 ? rawClimCount : (actorExc?.climaxed ? 1 : 0);
            const visibleStatusEffects =
              showExcitement && satisfactionState
                ? statusEffects.filter((eff) => {
                    const str = (typeof eff === 'string' ? eff : eff?.name || '').trim().toLowerCase();
                    return !str.startsWith('satisfied');
                  })
                : statusEffects;
            const visibleDriveKey =
              !isAnomaly && typeof npc === 'object' && npc !== null
                ? String(npc?.visible_drive_state || '')
                    .trim()
                    .toLowerCase()
                : '';
            const visibleDriveMeta = DRIVE_TAG_META[visibleDriveKey] || null;
            const demographics =
              !isAnomaly && typeof npc === 'object'
                ? resolveNpcDemographics(npc, t)
                : null;
            const isBystanderCompact =
              !isAnomaly &&
              !isPartner &&
              typeof npc === 'object' &&
              npc?.is_spotlight === false;

            if (isBystanderCompact) {
              const roleText = String(
                npc?.role || npc?.basic_info?.role || ''
              ).trim();
              return (
                <div
                  key={`${name}-${idx}`}
                  className="py-2 flex flex-col gap-1 text-[11px] text-gray-300"
                  title={roleText ? `${name} — ${roleText}` : name}
                >
                  <div className="flex items-center justify-between gap-1.5 min-w-0">
                    <div className="flex items-center gap-1.5 min-w-0 flex-1">
                      <span className="w-1.5 h-1.5 rounded-full bg-slate-400 shrink-0" />
                      <span className="font-semibold text-gray-200 truncate">
                        {name}
                      </span>
                      {roleText && (
                        <span className="text-[10px] text-gray-400 truncate">
                          ({roleText})
                        </span>
                      )}
                    </div>
                    <div className="flex items-center gap-1 shrink-0">
                      {npc?.activity_tag && (
                        <span className="hk-chip text-[9.5px]">
                          {npc.activity_tag}
                        </span>
                      )}
                      {npc?.telltale_revealed && npc?.visible_tell_text && (
                        <span
                          className="hk-chip bg-purple-500/20 text-purple-200 text-[9.5px]"
                          title={npc.visible_tell_text}
                        >
                          👁️
                        </span>
                      )}
                    </div>
                  </div>
                  {demographics?.hasAny && (
                    <div className="flex flex-wrap items-center gap-1 pl-3 text-[9.5px] leading-tight">
                      {demographics.ageCategory && (
                        <span
                          className={`px-1 py-0.5 rounded border font-medium ${demographics.ageCategory.pillClass}`}
                        >
                          {demographics.ageCategory.label}
                        </span>
                      )}
                      {demographics.genderInfo && (
                        <span
                          className={`inline-flex items-center gap-0.5 px-1 py-0.5 rounded border ${demographics.genderInfo.pillClass}`}
                        >
                          {demographics.genderInfo.symbol && (
                            <span aria-hidden="true">
                              {demographics.genderInfo.symbol}
                            </span>
                          )}
                          <span>{demographics.genderInfo.label}</span>
                        </span>
                      )}
                      {demographics.raceLabel && (
                        <span className="hk-chip text-[9.5px]">
                          {demographics.raceLabel}
                        </span>
                      )}
                    </div>
                  )}
                </div>
              );
            }

            const isSelected =
              !isAnomaly &&
              Boolean(selectedNpcName) &&
              normalizeActorName(name).toLowerCase() ===
                normalizeActorName(selectedNpcName).toLowerCase();

            return (
              <div
                key={`${name}-${idx}`}
                className={`py-2.5 flex flex-col gap-1.5 text-xs transition-colors ${
                  isSelected
                    ? 'bg-fantasy-accent/10 border-l-2 border-fantasy-accent pl-2.5 pr-1.5 -mx-1 rounded-r-md'
                    : isPartner
                      ? 'border-l-2 border-purple-400 pl-2.5'
                      : isAnomaly
                        ? 'border-l-2 border-amber-400/80 pl-2.5'
                        : ''
                }`}
              >
                {/* Row 1: Dot + Name + Badges + Clothing */}
                <div className="flex items-center justify-between gap-1.5 min-w-0 flex-wrap">
                  <button
                    type="button"
                    aria-pressed={!isAnomaly && onSelectContact ? isSelected : undefined}
                    onClick={() =>
                      !isAnomaly && onSelectContact && onSelectContact(name)
                    }
                    className={`inline-flex items-center gap-1.5 font-semibold text-left min-w-0 max-w-full transition-colors ${
                      isAnomaly
                        ? 'cursor-default text-amber-100'
                        : isSelected
                          ? 'text-fantasy-accent'
                          : isPartner
                            ? 'text-purple-200 hover:text-purple-100'
                            : 'text-gray-100 hover:text-fantasy-accent'
                    }`}
                    title={
                      isAnomaly
                        ? `${name}${npc?.role ? ` — ${npc.role}` : ''}`
                        : onSelectContact
                          ? isSelected
                            ? t('scene.close_npc_profile', {
                                name,
                                defaultValue: `Close ${name}'s profile`,
                              })
                            : t('scene.inspect_npc_profile', {
                                name,
                                defaultValue: `Inspect ${name}'s profile`,
                              })
                          : name
                    }
                  >
                    <span
                      className={`w-2 h-2 rounded-full shrink-0 ${
                        isPartner
                          ? 'bg-purple-400 animate-pulse'
                          : isAnomaly
                            ? 'bg-amber-400 animate-pulse'
                            : 'bg-emerald-400'
                      }`}
                    />
                    <span className="truncate">{name}</span>
                  </button>

                  <div className="flex flex-wrap items-center gap-1 min-w-0">
                    {isAnomaly && (npc?.is_disguised || npc?.uncanny_presence) && (
                      <span className="text-[9px] font-mono uppercase px-1.5 py-0.5 rounded bg-purple-500/20 text-purple-200 font-bold">
                        🎭 {t('scene.uncanny_presence', 'Uncanny Presence')}
                      </span>
                    )}
                    {isAnomaly && !(npc?.is_disguised || npc?.uncanny_presence) && (
                      <span className="text-[9px] font-mono uppercase px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-200 font-bold">
                        👁️ {t('codex.anomaly_entity', 'Anomaly')}
                      </span>
                    )}
                    {!isAnomaly && anomTag === 'special_agent' && (
                      <span className="text-[9px] font-mono uppercase px-1.5 py-0.5 rounded bg-cyan-500/20 text-cyan-200 font-bold">
                        ⚡ {t('codex.special_agent', 'Special Agent')}
                      </span>
                    )}
                    {!isAnomaly && anomTag === 'folklore_local' && (
                      <span className="text-[9px] font-mono uppercase px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-200 font-semibold">
                        ⛩️ {t('codex.spirit_resident_tag', 'Spirit Resident')}
                      </span>
                    )}
                    {!isAnomaly && anomTag === 'civilian' && (
                      <span className="hk-chip text-[9px] font-mono uppercase">
                        {t('codex.civilian', 'Civilian')}
                      </span>
                    )}
                    {isPartner && (
                      <span className="text-[9px] font-mono uppercase px-1.5 py-0.5 rounded bg-purple-500/25 text-purple-200 font-bold">
                        {isAnomaly &&
                        (npc?.sapience === 'compulsive' ||
                          npc?.pattern_observable)
                          ? t('scene.observing', 'Observing')
                          : t('scene.talking', 'Talking')}
                      </span>
                    )}
                    {isPartner && npc?.dialogue_mood?.mood_key && (
                      <span
                        className={`text-[9px] font-mono px-1.5 py-0.5 rounded font-semibold ${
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
                          npc.dialogue_mood.mood_label ||
                            npc.dialogue_mood.mood_key
                        )}
                      </span>
                    )}
                    {visibleDriveMeta && (
                      <span
                        data-testid={`npc-drive-pill-${visibleDriveKey}`}
                        className={`text-[9px] px-1.5 py-0.5 rounded font-semibold leading-snug ${visibleDriveMeta.pillClass}`}
                      >
                        {t(
                          `social.drives.${visibleDriveKey}`,
                          visibleDriveMeta.fallback
                        )}
                      </span>
                    )}
                    {!isAnomaly && clothing && (
                      <span className="hk-chip text-[9.5px] font-mono">
                        {clothing}
                      </span>
                    )}
                    {!isAnomaly &&
                      (npc?.physical_conditions?.is_wet ||
                        npc?.physical_conditions?.is_bloodied ||
                        npc?.physical_conditions?.holding) && (
                        <span
                          data-testid="npc-physical-chips"
                          className="inline-flex flex-wrap items-center gap-1"
                        >
                          {npc.physical_conditions.holding && (
                            <span className="hk-chip bg-amber-500/10 border border-amber-400/30 text-amber-100 text-[9.5px] leading-snug">
                              {t('scene.holding_label', 'Holding')}:{' '}
                              {npc.physical_conditions.holding}
                            </span>
                          )}
                          {npc.physical_conditions.is_wet && (
                            <span className="hk-chip bg-sky-500/15 border border-sky-400/30 text-sky-200 text-[9.5px] leading-snug">
                              {t('scene.wet_badge', 'Wet')}
                            </span>
                          )}
                          {npc.physical_conditions.is_bloodied && (
                            <span className="hk-chip bg-red-500/15 border border-red-400/35 text-red-200 text-[9.5px] leading-snug">
                              {t('scene.bloodied_badge', 'Bloodied')}
                            </span>
                          )}
                        </span>
                      )}
                  </div>
                </div>

                {/* Row 1.5: Demographics */}
                {!isAnomaly && demographics?.hasAny && (
                  <div className="flex flex-wrap items-center gap-1 text-[10px] leading-tight">
                    {demographics.ageCategory && (
                      <span
                        className={`px-1.5 py-0.5 rounded border font-medium ${demographics.ageCategory.pillClass}`}
                      >
                        {demographics.ageCategory.label}
                      </span>
                    )}
                    {demographics.genderInfo && (
                      <span
                        className={`inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded border ${demographics.genderInfo.pillClass}`}
                      >
                        {demographics.genderInfo.symbol && (
                          <span aria-hidden="true">
                            {demographics.genderInfo.symbol}
                          </span>
                        )}
                        <span>{demographics.genderInfo.label}</span>
                      </span>
                    )}
                    {demographics.raceLabel && (
                      <span className="hk-chip text-[10px]">
                        {demographics.raceLabel}
                      </span>
                    )}
                  </div>
                )}

                {/* Row 2: Anomaly Role OR Affinity Meter */}
                {isAnomaly ? (
                  <div className="flex items-center justify-between gap-1.5 text-[10px] text-amber-200/85">
                    <span className="truncate">
                      {npc?.is_disguised || npc?.uncanny_presence
                        ? npc?.role ||
                          t('scene.uncanny_stranger', 'Uncanny Stranger')
                        : npc?.role || 'Non-Hostile Anomaly'}
                    </span>
                    <span className="hk-chip font-mono text-amber-200 shrink-0">
                      {npc?.is_disguised || npc?.uncanny_presence
                        ? `🎭 ${t('scene.uncanny_presence', 'Uncanny Presence')}`
                        : npc?.dossier_revealed
                          ? `📜 ${t('codex.dossier_revealed', 'Dossier Known')}`
                          : npc?.temperament ||
                            (npc?.talkable
                              ? 'Sapient'
                              : npc?.sapience === 'compulsive'
                                ? 'Compulsive'
                                : 'Observed')}
                    </span>
                  </div>
                ) : (
                  <div className="space-y-1">
                    <div className="flex items-center justify-between text-[10px]">
                      <span className={`font-semibold ${tier.color}`}>
                        {tier.label}
                      </span>
                      <span className="font-mono font-bold text-gray-300 tabular-nums">
                        {score > 0 ? `+${score}` : score}
                      </span>
                    </div>
                    <div className="h-1 w-full bg-gray-500/20 rounded-full overflow-hidden">
                      <div
                        className={`h-full ${tier.bg} transition-all duration-300`}
                        style={{
                          width: `${Math.max(
                            5,
                            Math.min(100, ((score + 100) / 400) * 100)
                          )}%`,
                        }}
                      />
                    </div>
                  </div>
                )}

                {/* Row 3: Excitement Meter */}
                {showExcitement &&
                  (() => {
                    const resolvedStatusKey =
                      actorExc?.statusKey ||
                      actorExc?.status_key ||
                      deriveExcitementStatusKey(actorExc?.status, excMeter);
                    const statusLabel = getExcitementDisplayText({
                      statusKey: resolvedStatusKey,
                      rawStatus: actorExc?.status,
                      meter: excMeter,
                      climaxed: Boolean(actorExc?.climaxed),
                      mode: excitementMeterMode,
                      t,
                    });
                    const stageLabel = getIntimacyStageLabel(
                      resolvedStageKey,
                      t
                    );
                    const isWarmupStage =
                      resolvedStageKey === 'soft_romance' ||
                      resolvedStageKey === 'charged';
                    const isAftercareStage = resolvedStageKey === 'aftercare';
                    const deltaText = !isQualitative
                      ? formatExcitementDelta(actorExc?.delta)
                      : '';
                    const isTurnOff =
                      resolvedStatusKey === 'turned_off_recoiling';
                    const stageBadgeClass = isTurnOff
                      ? 'bg-amber-500/20 text-amber-200 border border-amber-400/35'
                      : isAftercareStage
                        ? 'bg-violet-500/20 text-violet-200 border border-violet-400/35'
                        : isWarmupStage
                          ? 'bg-rose-500/15 text-rose-200 border border-rose-400/30'
                          : 'bg-pink-500/20 text-pink-200 border border-pink-400/35';
                    const barGradient = isTurnOff
                      ? 'from-amber-500 to-red-500'
                      : isAftercareStage
                        ? 'from-violet-400 via-purple-400 to-rose-400'
                        : isWarmupStage
                          ? 'from-pink-400 via-rose-400 to-rose-500'
                          : 'from-rose-500 via-pink-500 to-red-500';
                    const titleTone = isAftercareStage
                      ? 'text-violet-300'
                      : 'text-rose-300';
                    return (
                      <div className="space-y-1">
                        <div className="flex flex-wrap items-center justify-between gap-1.5 text-[10px]">
                          <span
                            className={`font-semibold ${titleTone} flex flex-wrap items-center gap-1 min-w-0`}
                          >
                            <span>{isAftercareStage ? '🌙' : '💋'}</span>
                            <span>{t('scene.excitement', 'Excitement')}</span>
                            {stageLabel && (
                              <span
                                className={`text-[9px] px-1.5 py-0.5 rounded font-medium leading-snug ${stageBadgeClass}`}
                              >
                                {stageLabel}
                              </span>
                            )}
                            {climaxesCount >= 1 && (
                              <span
                                data-testid="npc-climax-count"
                                className="inline-flex items-center gap-0.5 text-[9px] px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-200 border border-amber-400/35 font-bold font-mono tabular-nums leading-snug"
                                title={t('scene.climax_count_title', 'Climaxes reached: {{count}}', {
                                  count: climaxesCount,
                                })}
                              >
                                <span aria-hidden="true">💥</span>
                                <span>×{climaxesCount}</span>
                              </span>
                            )}
                            {satisfactionState === 'satisfied' && (
                              <span
                                data-testid="npc-satisfaction-badge"
                                className="text-[9px] px-1.5 py-0.5 rounded font-semibold leading-snug bg-emerald-500/20 text-emerald-200 border border-emerald-400/35"
                              >
                                {t('scene.partner_satisfied', 'Satisfied')}
                              </span>
                            )}
                            {satisfactionState === 'not_satisfied' && (
                              <span
                                data-testid="npc-satisfaction-badge"
                                className="text-[9px] px-1.5 py-0.5 rounded font-semibold leading-snug bg-rose-500/20 text-rose-200 border border-rose-400/35"
                              >
                                {t('scene.partner_not_satisfied', 'Not Satisfied')}
                              </span>
                            )}
                            {statusLabel && (
                              <span
                                className={`text-[9px] font-mono font-normal leading-snug ${
                                  isTurnOff
                                    ? 'text-amber-300'
                                    : isAftercareStage
                                      ? 'text-violet-300/90'
                                      : 'text-rose-400'
                                }`}
                              >
                                ({statusLabel})
                              </span>
                            )}
                          </span>
                          {!isQualitative && (
                            <span className="flex items-center gap-1 shrink-0 font-mono font-bold tabular-nums">
                              {deltaText && (
                                <span
                                  className={`text-[9px] px-1 py-0.5 rounded ${
                                    Number(actorExc?.delta) > 0
                                      ? 'bg-emerald-500/20 text-emerald-300'
                                      : 'bg-amber-500/20 text-amber-300'
                                  }`}
                                >
                                  {deltaText}
                                </span>
                              )}
                              <span className={titleTone}>{excMeter}%</span>
                            </span>
                          )}
                        </div>
                        <div className="h-1 w-full bg-gray-500/20 rounded-full overflow-hidden">
                          <div
                            className={`h-full rounded-full transition-all duration-500 bg-gradient-to-r ${barGradient} ${excMeter >= 80 ? 'animate-pulse' : ''}`}
                            style={{
                              width: `${Math.min(100, Math.max(0, excMeter))}%`,
                            }}
                          />
                        </div>
                      </div>
                    );
                  })()}

                {/* Row 3.5: Activity & Visible Tell */}
                {(npc?.activity_tag ||
                  (npc?.telltale_revealed && npc?.visible_tell_text)) && (
                  <div className="flex flex-wrap items-center gap-1 text-[10px]">
                    {npc?.activity_tag &&
                      (() => {
                        const actMode = String(
                          npc?.activity_mode || ''
                        ).toLowerCase();
                        const actToneClass =
                          actMode === 'joined'
                            ? 'bg-emerald-500/20 text-emerald-200'
                            : actMode === 'waiting'
                              ? 'bg-sky-500/20 text-sky-200'
                              : actMode === 'packing_up'
                                ? 'bg-slate-500/20 text-slate-300'
                                : 'bg-amber-500/15 text-amber-200';
                        return (
                          <span
                            className={`hk-chip ${actToneClass}`}
                            title={t('scene.activity_prefix', 'Doing')}
                          >
                            <span aria-hidden="true">🎯</span>
                            <span>{npc.activity_tag}</span>
                          </span>
                        );
                      })()}
                    {npc?.telltale_revealed && npc?.visible_tell_text && (
                      <span
                        className="hk-chip bg-purple-500/20 text-purple-200"
                        title={t(
                          'scene.visible_tell_prefix',
                          'Noticeable Tell'
                        )}
                      >
                        <span aria-hidden="true">👁️</span>
                        <span>{npc.visible_tell_text}</span>
                      </span>
                    )}
                  </div>
                )}

                {/* Row 4: Status Effects */}
                {visibleStatusEffects && visibleStatusEffects.length > 0 && (
                  <div className="flex flex-wrap gap-1">
                    {visibleStatusEffects.map((eff, eIdx) => (
                      <StatusEffectBadge key={eIdx} effect={eff} />
                    ))}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );

  if (isSheet) {
    return (
      <div className={`flex flex-col min-h-0 flex-1 ${className}`.trim()}>
        {header}
        {listBody}
      </div>
    );
  }

  return (
    <AcrylicPanel
      variant="panel"
      origin="right"
      className={`flex flex-col min-h-0 overflow-hidden ${className}`.trim()}
    >
      {header}
      <CollapsibleSection
        isOpen={!collapsed}
        className="min-h-0 flex-1 flex flex-col"
      >
        {listBody}
      </CollapsibleSection>
    </AcrylicPanel>
  );
};

export default PresentNpcsCard;

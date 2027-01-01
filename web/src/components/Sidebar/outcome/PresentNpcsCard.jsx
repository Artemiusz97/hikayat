import { useMemo } from 'react';
import { useTranslation } from 'react-i18next';
import { ChevronDown, MapPin, Users } from 'lucide-react';
import { StatusEffectBadge } from '../character/CharacterSheet';
import AnomalousTagBadge from '../../Common/AnomalousTagBadge';
import { getRelationshipTier } from '../codex/CodexPanel';
import { getSceneLocationHeaderParts } from '../../../utils/locationFormat';
import { resolveNpcDemographics } from '../../../utils/npcDemographics';
import { isAnomalousNpc, normalizeActorName } from '../../../utils/sceneTargets';
import { resolveDialoguePartnerSet as resolveDialoguePartners } from '../../../utils/npcProfile';
import { useUiPreferences } from '../../../theme/UiPreferencesProvider';
import {
  deriveExcitementStatusKey,
  formatExcitementDelta,
  formatIntimacyStageBadge,
  getExcitementDisplayText,
  resolveIntimacyStageKey,
} from '../../../utils/excitementMeter';
import {
  formatLocalizedAction,
  formatLocalizedPosture,
} from '../../../utils/sceneActorFormat';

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
  showSocialMeter = false,
  showStageCode = false,
  collapsed = false,
  onToggleCollapse,
  isSheet = false,
  className = '',
}) => {
  const { t } = useTranslation();
  const { excitementMeterMode } = useUiPreferences();
  const isQualitative = excitementMeterMode === 'qualitative';
  const npcs = Array.isArray(session?.current_npcs) ? session.current_npcs : [];
  const { primary: locationPrimary, secondary: locationSecondary } = getSceneLocationHeaderParts(
    session,
    t('scene.present', 'Present in Scene')
  );
  const fullLocationTitle = session?.current_location || locationPrimary;
  const dialoguePartners = useMemo(
    () => resolveDialoguePartners(session),
    [session]
  );
  const turnOutcomes = useMemo(
    () => computeTurnOutcomesList(session),
    [session]
  );
  const activeDialogueSocialByName = useMemo(() => {
    const map = new Map();
    const entries = Array.isArray(session?.active_dialogue_social)
      ? session.active_dialogue_social
      : [];
    for (const entry of entries) {
      if (entry && entry.npc_name) {
        map.set(String(entry.npc_name).trim().toLowerCase(), entry);
      }
    }
    return map;
  }, [session?.active_dialogue_social]);

  const npcCountChip = (
    <span
      data-testid="scene-present-count"
      className="hk-chip inline-flex items-center gap-1 tabular-nums shrink-0"
      title={`${t('scene.present', 'Present in Scene')}: ${npcs.length}`}
      aria-label={`${t('scene.present', 'Present in Scene')}: ${npcs.length}`}
    >
      <Users size={11} className="shrink-0 opacity-80" aria-hidden="true" />
      <span>{npcs.length}</span>
    </span>
  );

  const header = (
    <div
      className={`px-3 py-1.5 space-y-0.5 shrink-0 ${
        collapsed && !isSheet ? '' : 'border-b border-fantasy-border/25'
      }`.trim()}
    >
      <div className="flex items-start justify-between gap-2 min-w-0">
        <div
          className="flex items-start gap-1.5 min-w-0 flex-1"
          title={fullLocationTitle}
        >
          <MapPin size={13} className="text-fantasy-accent shrink-0 mt-0.5" aria-hidden="true" />
          <div className="flex flex-wrap items-center gap-1.5 min-w-0 flex-1">
            <span
              data-testid="scene-location-title"
              className="text-[12.5px] font-semibold text-gray-100 leading-snug break-words min-w-0"
            >
              {locationPrimary}
            </span>
            {session?.crowd_state?.density &&
              session.crowd_state.density !== 'empty' && (
                <span
                  className="hk-chip hk-chip-accent text-[11px] shrink-0"
                  title={session.crowd_state.flavor || ''}
                >
                  {t(
                    `scene.crowd_density_${session.crowd_state.density}`,
                    session.crowd_state.density
                  )}
                </span>
              )}
          </div>
        </div>
        <div className="flex items-center gap-1 shrink-0">
          {!locationSecondary && npcCountChip}
          {!isSheet && onToggleCollapse && (
            <MotionButton
              onClick={onToggleCollapse}
              className="hk-icon-btn h-6 min-w-6 text-gray-400 hover:text-gray-100"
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

      {locationSecondary && (
        <div
          data-testid="scene-location-subrow"
          className="flex items-center justify-between gap-2 pl-[1.1875rem] min-w-0"
        >
          <span
            data-testid="scene-location-subroom"
            title={fullLocationTitle}
            className="text-xs font-medium text-gray-200 leading-snug break-words min-w-0 flex-1"
          >
            {locationSecondary}
          </span>
          {npcCountChip}
        </div>
      )}
    </div>
  );

  const listBody = (
    <div className="overflow-y-auto overscroll-contain custom-scrollbar px-3 py-1.5 flex-1 min-h-0">
      {npcs.length === 0 ? (
        <p className="py-3 text-center text-xs text-gray-400 italic">
          {t('scene.no_npcs', 'No other characters in the immediate area.')}
        </p>
      ) : (
        <div className="divide-y divide-fantasy-border/25">
          {npcs.map((npc, idx) => {
            const name =
              typeof npc === 'string' ? npc : npc?.name || 'Unknown';
            const isPartner = dialoguePartners.has(name.toLowerCase().trim());
            const isAnomaly = isAnomalousNpc(npc);
            const isActiveIntimatePartner =
              typeof npc === 'object' && Boolean(npc?.is_active_intimate_partner);
            const clothing =
              typeof npc === 'object' ? npc?.clothing_status : null;
            const isFullyClothed =
              (typeof npc === 'object' && npc?.is_fully_clothed === true) ||
              String(clothing || '').trim().toLowerCase().startsWith('fully clothed');
            const showClothingBadge = Boolean(!isAnomaly && clothing && !isFullyClothed);
            const localizedAction = formatLocalizedAction(
              (typeof npc === 'object' ? npc?.action : '') ||
                (isPartner
                  ? 'Talking with you'
                  : typeof npc === 'object'
                    ? npc?.activity_tag
                    : ''),
              t
            );
            const localizedPosture = formatLocalizedPosture(
              typeof npc === 'object' ? npc?.posture : '',
              t
            );
            const socialEntry = activeDialogueSocialByName.get(
              name.toLowerCase().trim()
            );
            const anomTag =
              typeof npc === 'object'
                ? npc?.anomalous_npc_tag || npc?.basic_info?.anomalous_npc_tag
                : null;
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
              !isAnomaly &&
              !isActiveIntimatePartner &&
              isBarVisible &&
              excMeter !== null &&
              (excMeter > 0 || Boolean(actorExc?.climaxed) || Boolean(actorExc?.in_refractory));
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
              !isActiveIntimatePartner &&
              typeof npc === 'object' &&
              npc?.is_spotlight === false;

            const isSelected =
              !isAnomaly &&
              Boolean(selectedNpcName) &&
              normalizeActorName(name).toLowerCase() ===
                normalizeActorName(selectedNpcName).toLowerCase();

            if (isActiveIntimatePartner) {
              return (
                <div
                  key={`${name}-${idx}`}
                  data-testid="npc-active-intimate-row"
                  className={`py-1.5 flex flex-col gap-1 text-xs transition-colors ${
                    isSelected
                      ? 'bg-fantasy-accent/10 border-l-2 border-fantasy-accent pl-2.5 pr-1.5 -mx-1 rounded-r-md'
                      : 'border-l-2 border-pink-400/70 pl-2.5'
                  }`}
                >
                  <div className="flex flex-wrap items-center gap-1 min-w-0">
                    <button
                      type="button"
                      aria-pressed={onSelectContact ? isSelected : undefined}
                      onClick={() => onSelectContact && onSelectContact(name)}
                      className={`inline-flex items-center gap-1.5 mr-0.5 font-semibold text-left min-w-0 max-w-full transition-colors ${
                        isSelected
                          ? 'text-fantasy-accent'
                          : 'text-pink-100 hover:text-fantasy-accent'
                      }`}
                      title={
                        onSelectContact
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
                      <span className="w-2 h-2 rounded-full shrink-0 bg-pink-400 animate-pulse" />
                      <span className="truncate">{name}</span>
                    </button>
                    {!isAnomaly && demographics?.genderInfo && (
                      <span
                        className={`inline-flex items-center gap-0.5 text-[11px] px-2 py-0.5 rounded-full border font-medium leading-none shrink-0 ${demographics.genderInfo.pillClass}`}
                      >
                        {demographics.genderInfo.symbol && (
                          <span aria-hidden="true">
                            {demographics.genderInfo.symbol}
                          </span>
                        )}
                        <span>{demographics.genderInfo.label}</span>
                      </span>
                    )}
                    {!isAnomaly && demographics?.raceLabel && (
                      <span className="inline-flex items-center text-[11px] px-2 py-0.5 rounded-full border border-slate-600/55 bg-slate-800/60 text-gray-200 font-medium leading-none shrink-0">
                        {demographics.raceLabel}
                      </span>
                    )}
                    {!isAnomaly && demographics?.ageCategory && (
                      <span
                        className={`inline-flex items-center text-[11px] px-2 py-0.5 rounded-full border font-medium leading-none shrink-0 ${demographics.ageCategory.pillClass}`}
                      >
                        {demographics.ageCategory.label}
                      </span>
                    )}
                    {!isAnomaly && (anomTag === 'special_agent' || anomTag === 'folklore_local' || anomTag === 'civilian') && (
                      <AnomalousTagBadge tag={anomTag} t={t} />
                    )}
                  </div>
                  <div className="space-y-1">
                    <div className="flex items-center justify-between text-[11px]">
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
                </div>
              );
            }

            if (isBystanderCompact) {
              const roleText = String(
                npc?.role || npc?.basic_info?.role || ''
              ).trim();
              return (
                <div
                  key={`${name}-${idx}`}
                  className="py-1.5 flex items-center justify-between gap-1.5 min-w-0 text-[11px] text-gray-300"
                  title={roleText ? `${name} — ${roleText}` : name}
                >
                  <div className="flex items-center gap-1.5 min-w-0 flex-1">
                    <span className="w-1.5 h-1.5 rounded-full bg-slate-400 shrink-0" />
                    <span className="font-semibold text-gray-200 truncate">
                      {name}
                    </span>
                    {roleText && (
                      <span className="text-[11px] text-gray-300 truncate">
                        ({roleText})
                      </span>
                    )}
                  </div>
                  <div className="flex items-center gap-1 shrink-0">
                    {localizedAction && (
                      <span className="hk-chip text-[11px] text-gray-200">
                        {localizedAction}
                      </span>
                    )}
                    {showClothingBadge && (
                      <span className="hk-chip text-[11px] font-mono text-gray-200">
                        {clothing}
                      </span>
                    )}
                    {npc?.telltale_revealed && npc?.visible_tell_text && (
                      <span
                        className="hk-chip bg-purple-500/20 text-purple-200 text-[11px]"
                        title={npc.visible_tell_text}
                      >
                        👁️
                      </span>
                    )}
                  </div>
                </div>
              );
            }

            return (
              <div
                key={`${name}-${idx}`}
                className={`py-1.5 flex flex-col gap-1 text-xs transition-colors ${
                  isSelected
                    ? 'bg-fantasy-accent/10 border-l-2 border-fantasy-accent pl-2.5 pr-1.5 -mx-1 rounded-r-md'
                    : isPartner
                      ? 'border-l-2 border-purple-400 pl-2.5'
                      : isAnomaly
                        ? 'border-l-2 border-amber-400/80 pl-2.5'
                        : ''
                }`}
              >
                {/* Row 1: Dot + Name + Standardized Badges (Gender, Race, Age, Awakening) */}
                <div className="flex flex-wrap items-center gap-1 min-w-0">
                  <button
                    type="button"
                    aria-pressed={!isAnomaly && onSelectContact ? isSelected : undefined}
                    onClick={() =>
                      !isAnomaly && onSelectContact && onSelectContact(name)
                    }
                    className={`inline-flex items-center gap-1.5 mr-0.5 font-semibold text-left min-w-0 max-w-full transition-colors ${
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

                  {isAnomaly && (npc?.is_disguised || npc?.uncanny_presence) && (
                      <span className="inline-flex items-center text-[11px] font-mono uppercase px-2 py-0.5 rounded-full border border-purple-400/35 bg-purple-500/20 text-purple-200 font-bold leading-none shrink-0">
                        🎭 {t('scene.uncanny_presence', 'Uncanny Presence')}
                      </span>
                    )}
                    {isAnomaly && !(npc?.is_disguised || npc?.uncanny_presence) && (
                      <span className="inline-flex items-center text-[11px] font-mono uppercase px-2 py-0.5 rounded-full border border-amber-400/35 bg-amber-500/20 text-amber-200 font-bold leading-none shrink-0">
                        👁️ {t('codex.anomaly_entity', 'Anomaly')}
                      </span>
                    )}
                    {!isAnomaly && demographics?.genderInfo && (
                      <span
                        className={`inline-flex items-center gap-0.5 text-[11px] px-2 py-0.5 rounded-full border font-medium leading-none shrink-0 ${demographics.genderInfo.pillClass}`}
                      >
                        {demographics.genderInfo.symbol && (
                          <span aria-hidden="true">
                            {demographics.genderInfo.symbol}
                          </span>
                        )}
                        <span>{demographics.genderInfo.label}</span>
                      </span>
                    )}
                    {!isAnomaly && demographics?.raceLabel && (
                      <span className="inline-flex items-center text-[11px] px-2 py-0.5 rounded-full border border-slate-600/55 bg-slate-800/60 text-gray-200 font-medium leading-none shrink-0">
                        {demographics.raceLabel}
                      </span>
                    )}
                    {!isAnomaly && demographics?.ageCategory && (
                      <span
                        className={`inline-flex items-center text-[11px] px-2 py-0.5 rounded-full border font-medium leading-none shrink-0 ${demographics.ageCategory.pillClass}`}
                      >
                        {demographics.ageCategory.label}
                      </span>
                    )}
                    {!isAnomaly && (anomTag === 'special_agent' || anomTag === 'folklore_local' || anomTag === 'civilian') && (
                      <AnomalousTagBadge tag={anomTag} t={t} />
                    )}
                    {isPartner &&
                      isAnomaly &&
                      (npc?.sapience === 'compulsive' ||
                        npc?.pattern_observable) && (
                        <span className="text-[11px] font-mono uppercase px-1.5 py-0.5 rounded bg-purple-500/25 text-purple-200 font-bold">
                          {t('scene.observing', 'Observing')}
                        </span>
                      )}
                    {isPartner && npc?.dialogue_mood?.mood_key && (
                      <span
                        className={`text-[11px] font-mono px-1.5 py-0.5 rounded font-semibold ${
                          npc.dialogue_mood.mood_key === 'Engaged'
                            ? 'bg-emerald-500/20 text-emerald-300'
                            : npc.dialogue_mood.mood_key === 'Guarded'
                              ? 'bg-amber-500/20 text-amber-300'
                              : npc.dialogue_mood.mood_key === 'Upset'
                                ? 'bg-rose-500/20 text-rose-300'
                                : 'bg-slate-500/20 text-slate-200'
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
                        className={`text-[11px] px-1.5 py-0.5 rounded font-semibold leading-snug ${visibleDriveMeta.pillClass}`}
                      >
                        {t(
                          `social.drives.${visibleDriveKey}`,
                          visibleDriveMeta.fallback
                        )}
                      </span>
                    )}
                    {showClothingBadge && (
                      <span className="hk-chip text-[11px] font-mono">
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
                            <span className="hk-chip bg-amber-500/10 border border-amber-400/30 text-amber-100 text-[11px] leading-snug">
                              {t('scene.holding_label', 'Holding')}:{' '}
                              {npc.physical_conditions.holding}
                            </span>
                          )}
                          {npc.physical_conditions.is_wet && (
                            <span className="hk-chip bg-sky-500/15 border border-sky-400/30 text-sky-200 text-[11px] leading-snug">
                              {t('scene.wet_badge', 'Wet')}
                            </span>
                          )}
                          {npc.physical_conditions.is_bloodied && (
                            <span className="hk-chip bg-red-500/15 border border-red-400/35 text-red-200 text-[11px] leading-snug">
                              {t('scene.bloodied_badge', 'Bloodied')}
                            </span>
                          )}
                        </span>
                      )}
                </div>

                {/* Row 2: Anomaly Role OR Affinity Meter */}
                {isAnomaly ? (
                  <div className="flex items-center justify-between gap-1.5 text-[11px] text-amber-200/85">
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
                    <div className="flex items-center justify-between text-[11px]">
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
                    const stageLabel = formatIntimacyStageBadge(
                      actorExc?.stage || npc?.excitement_stage || resolvedStageKey,
                      t,
                      {
                        showCode: showStageCode,
                        includeSocial: Boolean(session?.in_desire_room),
                      }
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
                        <div className="flex flex-wrap items-center justify-between gap-1.5 text-[11px]">
                          <span
                            className={`font-semibold ${titleTone} flex flex-wrap items-center gap-1 min-w-0`}
                          >
                            <span>{isAftercareStage ? '🌙' : '💋'}</span>
                            <span>{t('scene.excitement', 'Excitement')}</span>
                            {stageLabel && (
                              <span
                                className={`text-[11px] px-1.5 py-0.5 rounded font-medium leading-snug ${stageBadgeClass}`}
                              >
                                {stageLabel}
                              </span>
                            )}
                            {climaxesCount >= 1 && (
                              <span
                                data-testid="npc-climax-count"
                                className="inline-flex items-center gap-0.5 text-[11px] px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-200 border border-amber-400/35 font-bold font-mono tabular-nums leading-snug"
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
                                className="text-[11px] px-1.5 py-0.5 rounded font-semibold leading-snug bg-emerald-500/20 text-emerald-200 border border-emerald-400/35"
                              >
                                {t('scene.partner_satisfied', 'Satisfied')}
                              </span>
                            )}
                            {satisfactionState === 'not_satisfied' && (
                              <span
                                data-testid="npc-satisfaction-badge"
                                className="text-[11px] px-1.5 py-0.5 rounded font-semibold leading-snug bg-rose-500/20 text-rose-200 border border-rose-400/35"
                              >
                                {t('scene.partner_not_satisfied', 'Not Satisfied')}
                              </span>
                            )}
                            {statusLabel && (
                              <span
                                className={`text-[11px] font-mono font-normal leading-snug ${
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
                                  className={`text-[11px] px-1 py-0.5 rounded ${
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

                {/* Row 3.5: Action, Posture, Social Energy/Vibe & Visible Tell */}
                {(localizedAction || localizedPosture) && (
                  <div className="space-y-0.5 text-xs leading-snug">
                    {localizedAction && (
                      <div className="flex items-start gap-2">
                        <span className="w-14 shrink-0 text-gray-300 font-medium">
                          {t('scene.action_label', 'Action')}
                        </span>
                        <span className="min-w-0 flex-1 text-gray-100 break-words">
                          {localizedAction}
                        </span>
                      </div>
                    )}
                    {localizedPosture && (
                      <div className="flex items-start gap-2">
                        <span className="w-14 shrink-0 text-gray-300 font-medium">
                          {t('scene.posture_label', 'Posture')}
                        </span>
                        <span className="min-w-0 flex-1 text-gray-200 break-words">
                          {localizedPosture}
                        </span>
                      </div>
                    )}
                  </div>
                )}

                {isPartner && socialEntry && (() => {
                  const energyBand = String(socialEntry.energy_band || 'engaged').toLowerCase().replace(/\s+/g, '_');
                  const vibeTier = String(socialEntry.vibe_tier || 'casual').toLowerCase();
                  const energyPct = Math.max(
                    0,
                    Math.min(100, Number.isFinite(Number(socialEntry.energy_pct)) ? Math.round(Number(socialEntry.energy_pct)) : 0)
                  );
                  const energyLabel =
                    socialEntry.energy_band_label || t(`social.energy_bands.${energyBand}`, energyBand);
                  const vibeLabel =
                    socialEntry.vibe_label || t(`social.vibe_tiers.${vibeTier}`, vibeTier);
                  const energyBadgeClass =
                    energyBand === 'lively'
                      ? 'bg-emerald-500/20 border-emerald-400/45 text-emerald-200'
                      : energyBand === 'engaged'
                        ? 'bg-sky-500/20 border-sky-400/45 text-sky-200'
                        : energyBand === 'winding_down'
                          ? 'bg-amber-500/20 border-amber-400/45 text-amber-200'
                          : 'bg-rose-500/20 border-rose-400/45 text-rose-200';
                  const energyBarFillClass =
                    energyBand === 'lively'
                      ? 'bg-emerald-400'
                      : energyBand === 'engaged'
                        ? 'bg-sky-400'
                        : energyBand === 'winding_down'
                          ? 'bg-amber-400'
                          : 'bg-rose-400';
                  const vibeBadgeClass =
                    vibeTier === 'clicking'
                      ? 'bg-fuchsia-500/20 border-fuchsia-400/45 text-fuchsia-200'
                      : vibeTier === 'warm'
                        ? 'bg-amber-500/20 border-amber-400/45 text-amber-200'
                        : vibeTier === 'awkward'
                          ? 'bg-rose-500/20 border-rose-400/45 text-rose-200'
                          : 'bg-slate-500/20 border-slate-400/40 text-slate-200';
                  const hasBorrowedTurns =
                    socialEntry.borrowed_turns_remaining !== null &&
                    socialEntry.borrowed_turns_remaining !== undefined &&
                    Number.isFinite(Number(socialEntry.borrowed_turns_remaining));
                  const borrowedCount = hasBorrowedTurns
                    ? Math.max(0, Math.round(Number(socialEntry.borrowed_turns_remaining)))
                    : 0;

                  return (
                    <div
                      data-testid="dialogue-social-strip"
                      className="flex flex-wrap items-center gap-1.5 text-[11px]"
                    >
                      <span
                        className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded border font-semibold ${energyBadgeClass}`}
                      >
                        <span className="opacity-80">{t('social.energy_prefix', 'Energy')}:</span>
                        <span>{energyLabel}</span>
                      </span>
                      <span
                        className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded border font-semibold ${vibeBadgeClass}`}
                      >
                        <span className="opacity-80">{t('social.vibe_prefix', 'Vibe')}:</span>
                        <span>{vibeLabel}</span>
                      </span>
                      {showSocialMeter && (
                        <div
                          role="progressbar"
                          aria-label={`${socialEntry.npc_name} ${t('social.energy_prefix', 'Energy')}`}
                          aria-valuemin={0}
                          aria-valuemax={100}
                          aria-valuenow={energyPct}
                          className="w-20 h-1.5 rounded-full bg-white/10 border border-fantasy-border/40 overflow-hidden shrink-0"
                        >
                          <div
                            className={`h-full transition-all duration-300 ${energyBarFillClass}`}
                            style={{ width: `${energyPct}%` }}
                          />
                        </div>
                      )}
                      {showSocialMeter && hasBorrowedTurns && (
                        <span
                          data-testid="borrowed-turns-badge"
                          title={t('social.borrowed_turns_remaining', {
                            count: borrowedCount,
                            defaultValue: `${borrowedCount} turns left`,
                          })}
                          className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded bg-amber-500/20 border border-amber-400/50 text-[11px] font-mono font-bold text-amber-200 shrink-0"
                        >
                          <span aria-hidden="true">⏳</span>
                          <span>{borrowedCount}</span>
                        </span>
                      )}
                    </div>
                  );
                })()}

                {npc?.telltale_revealed && npc?.visible_tell_text && (
                  <div className="flex flex-wrap items-center gap-1 text-[11px]">
                    <span
                      className="hk-chip bg-purple-500/20 text-purple-200"
                      title={t('scene.visible_tell_prefix', 'Noticeable Tell')}
                    >
                      <span aria-hidden="true">👁️</span>
                      <span>{npc.visible_tell_text}</span>
                    </span>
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
    const hasFlexClass = /\bflex-(?:1|auto|initial|none)\b/.test(className);
    return (
      <div className={`flex flex-col min-h-0 ${hasFlexClass ? '' : 'flex-1'} ${className}`.trim()}>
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

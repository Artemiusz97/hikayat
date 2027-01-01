import {
  CheckCircle2,
  Circle,
  Flame,
  GitBranch,
  MapPin,
  Search,
  SkipForward,
  Snowflake,
  XCircle,
} from 'lucide-react';
import {
  cleanProseLocations,
  dedupeLocationStutter,
  formatCleanLocation,
  formatFullLocationPath,
} from '../../../utils/locationFormat';

export const HIDDEN_STATUSES = new Set(['undiscovered', 'hidden', 'locked']);
const TERMINAL_LEAD_STATUSES = new Set(['claimed', 'completed', 'burned', 'cold', 'closed']);

const normStatus = (val, fallback = 'active') => String(val || fallback).trim().toLowerCase();

const isVisibleItem = (item) => {
  if (!item || typeof item !== 'object') return false;
  if (item.is_discovered === false) return false;
  if (HIDDEN_STATUSES.has(normStatus(item.status, 'active'))) return false;
  return true;
};

export const extractQuestHeat = (questObj) => {
  const sitHeat = questObj?.situation?.heat;
  if (sitHeat && typeof sitHeat === 'object') {
    const maxSegments = Math.max(1, Number(sitHeat.max_segments) || 6);
    const filled = Math.max(0, Math.min(maxSegments, Math.round(Number(sitHeat.filled) || 0)));
    return {
      enabled: Boolean(sitHeat.enabled) && filled > 0,
      filled,
      max_segments: maxSegments,
      status_label: String(sitHeat.status_label || '').trim(),
    };
  }

  const fow = questObj?.fow_dossier;
  if (!fow || typeof fow !== 'object') {
    return { enabled: false, filled: 0, max_segments: 6, status_label: '' };
  }

  const maxAlert = Number(fow.max_alert) || 0;
  const alertLevel = Math.max(0, Number(fow.alert_level) || 0);
  const alertFold = maxAlert > 0 ? Math.round((alertLevel * 6) / maxAlert) : 0;

  const tc = fow.threat_clock;
  const tcEnabled = Boolean(tc && tc.enabled);
  const tcFilled = tcEnabled ? Math.max(0, Number(tc.filled) || 0) : 0;
  const maxSegments = Math.max(
    6,
    tcEnabled && Number(tc.max_segments) > 0 ? Number(tc.max_segments) : 6
  );

  const filled = Math.min(maxSegments, Math.max(alertFold, tcFilled));
  const enabled = Boolean((tcEnabled || maxAlert > 0 || alertLevel > 0) && filled > 0);
  return {
    enabled,
    filled,
    max_segments: maxSegments,
    status_label: String(tc?.status_label || '').trim(),
  };
};

const normalizeLead = (ld, idx) => {
  const rawLoc =
    ld.location && String(ld.location).trim() !== 'Hidden Lair' ? String(ld.location).trim() : '';
  const locDisplay = ld.location_display
    ? dedupeLocationStutter(String(ld.location_display).trim())
    : rawLoc
      ? formatCleanLocation(rawLoc)
      : '';
  const label = cleanProseLocations(ld.label || ld.approach_hint || ld.title || '');
  const npcName = String(ld.npc_name || ld.npc || '').trim();
  const status = normStatus(ld.status, 'open');

  return {
    anchor_id: ld.anchor_id ?? ld.source_id ?? ld.lead_id ?? idx,
    label,
    location: rawLoc,
    location_display: locDisplay,
    npc_name: npcName,
    status,
  };
};

const normalizeAlternate = (alt, idx, idPrefix = 'alt') => {
  const status = normStatus(alt.status, 'active');
  const rawId = alt.alt_id ?? alt.optional_id ?? alt.id ?? idx;
  return {
    alt_id: `${idPrefix}-${rawId}`,
    label: cleanProseLocations(alt.label || alt.title || alt.text || ''),
    tier: normStatus(alt.tier, 'option_b'),
    status,
    completed: Boolean(alt.completed || status === 'completed' || status === 'done'),
    failed: Boolean(alt.failed || status === 'failed'),
    bypassed: Boolean(alt.bypassed || status === 'bypassed'),
    locked_out: Boolean(alt.locked_out || status === 'locked_out'),
  };
};

const dedupeAlternates = (alternates) => {
  const seenLabels = new Set();
  const seenIds = new Set();
  const out = [];
  for (const alt of alternates) {
    const labelKey = alt.label.trim().toLowerCase();
    if (labelKey && seenLabels.has(labelKey)) continue;
    if (labelKey) seenLabels.add(labelKey);
    let uniqueId = alt.alt_id;
    let suffix = 1;
    while (seenIds.has(uniqueId)) {
      uniqueId = `${alt.alt_id}-${suffix}`;
      suffix += 1;
    }
    seenIds.add(uniqueId);
    out.push(uniqueId === alt.alt_id ? alt : { ...alt, alt_id: uniqueId });
  }
  return out;
};

export const hasSituationOrStructured = (questObj) => {
  if (!questObj || typeof questObj !== 'object') return false;
  const sit = questObj.situation;
  if (
    sit &&
    typeof sit === 'object' &&
    (sit.goal_summary ||
      (Array.isArray(sit.objectives) && sit.objectives.length > 0) ||
      sit.uncovered_twist?.summary)
  ) {
    return true;
  }
  const fow = questObj.fow_dossier;
  const mainObj = questObj.main_objective || fow?.main_objective;
  return Boolean((questObj.has_structured_objectives || fow?.has_structured_objectives) && mainObj);
};

const dedupeLeads = (leads, globalSeenKeys = null) => {
  const seen = globalSeenKeys || new Set();
  const out = [];
  for (const ld of leads) {
    if (!ld) continue;
    const labelKey = String(ld.label || '').trim().toLowerCase();
    const locKey = String(ld.location || ld.location_display || '').trim().toLowerCase();
    if (!labelKey && !locKey) continue;
    const sig = `${labelKey}||${locKey}`;
    if (seen.has(sig)) continue;
    seen.add(sig);
    out.push(ld);
  }
  return out;
};

export const normalizeQuestSituationView = (
  questObj,
  { includeObjectiveFallback = true } = {}
) => {
  const heat = extractQuestHeat(questObj);
  if (!questObj || typeof questObj !== 'object') {
    return { isV2: false, goalSummary: '', objectives: [], heat, uncoveredTwist: null };
  }

  const fow = questObj.fow_dossier || null;
  const sit = questObj.situation;
  const isV2 = Boolean(
    sit &&
      typeof sit === 'object' &&
      (sit.goal_summary ||
        (Array.isArray(sit.objectives) && sit.objectives.length > 0) ||
        sit.uncovered_twist?.summary)
  );

  if (isV2) {
    const goalSummary = cleanProseLocations(
      sit.goal_summary || (includeObjectiveFallback ? questObj.objective || '' : '')
    );
    const activeSeenLeadKeys = new Set();
    const objectives = (Array.isArray(sit.objectives) ? sit.objectives : [])
      .filter(isVisibleItem)
      .map((obj, idx) => {
        const status = normStatus(obj.status, 'active');
        const completed = Boolean(obj.completed || status === 'completed' || status === 'done');
        const failed = Boolean(obj.failed || status === 'failed');
        const bypassed = Boolean(obj.bypassed || status === 'bypassed');
        const isTerminal = completed || failed || bypassed;
        const rawLeads = (Array.isArray(obj.leads) ? obj.leads : []).filter(isVisibleItem).map(normalizeLead);
        return {
          obj_id: obj.obj_id ?? obj.id ?? idx,
          label: cleanProseLocations(obj.label || obj.title || obj.text || ''),
          status,
          completed,
          failed,
          bypassed,
          leads: dedupeLeads(rawLeads, isTerminal ? new Set() : activeSeenLeadKeys),
          alternates: dedupeAlternates(
            (Array.isArray(obj.alternates) ? obj.alternates : [])
              .filter(isVisibleItem)
              .map((alt, aIdx) => normalizeAlternate(alt, aIdx, 'sit-alt'))
          ),
        };
      });
    const twistRaw =
      sit.uncovered_twist?.summary || (fow?.twist?.is_discovered ? fow.twist.summary : '');
    const uncoveredTwist = twistRaw ? cleanProseLocations(twistRaw) : null;

    return { isV2: true, goalSummary, objectives, heat, uncoveredTwist };
  }

  // Legacy v1 fallback adapter
  const mainObj = questObj.main_objective || fow?.main_objective || null;
  const hasStructured = Boolean(
    (questObj.has_structured_objectives || fow?.has_structured_objectives) && mainObj
  );
  const twistRaw = fow?.twist?.is_discovered && fow?.twist?.summary ? fow.twist.summary : '';
  const uncoveredTwist = twistRaw ? cleanProseLocations(twistRaw) : null;

  if (hasStructured) {
    const isStory = Boolean(questObj.is_story_quest || questObj.quest_type === 'Story Quest');
    const rawMainTitle =
      mainObj.title && (isStory || mainObj.title !== questObj.objective)
        ? mainObj.title
        : mainObj.text && (isStory || mainObj.text !== questObj.objective)
          ? mainObj.text
          : '';
    const goalSummary = cleanProseLocations(rawMainTitle);
    const stages = Array.isArray(mainObj.stages) ? mainObj.stages : [];
    const isMainDone = Boolean(mainObj.completed);

    const visibleAlternates = dedupeAlternates(
      (questObj.optional_objectives || fow?.optional_objectives || [])
        .filter(isVisibleItem)
        .map((alt, aIdx) => normalizeAlternate(alt, aIdx, 'opt'))
    );

    const objectives = [];
    if (!isMainDone) {
      const completedStages = stages.filter((st) => {
        if (!st || typeof st !== 'object') return false;
        const stStat = normStatus(st.status, 'locked');
        return Boolean(st.completed || stStat === 'completed' || stStat === 'bypassed');
      });
      for (let i = 0; i < completedStages.length; i += 1) {
        const st = completedStages[i];
        const stStat = normStatus(st.status, 'completed');
        objectives.push({
          obj_id: `done-${st.stage_index ?? i}`,
          label: cleanProseLocations(st.stage_label || st.text || ''),
          status: stStat,
          completed: stStat === 'completed' || Boolean(st.completed),
          failed: false,
          bypassed: stStat === 'bypassed' || Boolean(st.bypassed),
          leads: [],
          alternates: [],
        });
      }

      const activeStage = stages.find((st) => {
        if (!st || typeof st !== 'object') return false;
        const stStat = normStatus(st.status, 'locked');
        return !st.completed && !st.bypassed && !HIDDEN_STATUSES.has(stStat) && stStat !== 'completed' && stStat !== 'bypassed';
      });

      if (activeStage) {
        const leads = (Array.isArray(activeStage.clue_sources) ? activeStage.clue_sources : [])
          .filter(isVisibleItem)
          .map(normalizeLead);

        const stLoc =
          activeStage.target_location && activeStage.target_location !== 'Hidden Lair'
            ? String(activeStage.target_location).trim()
            : '';
        if (stLoc) {
          const cleanStLoc = formatCleanLocation(stLoc).toLowerCase();
          const alreadyCovered = leads.some(
            (ld) =>
              (ld.location && ld.location.toLowerCase() === stLoc.toLowerCase()) ||
              (ld.location_display && ld.location_display.toLowerCase() === cleanStLoc)
          );
          if (!alreadyCovered) {
            leads.unshift(
              normalizeLead(
                {
                  anchor_id: `stage-loc-${activeStage.stage_index ?? 0}`,
                  label: '',
                  location: stLoc,
                  npc_name: activeStage.target_npc || '',
                  status: 'open',
                },
                'stage-loc'
              )
            );
          }
        }

        objectives.push({
          obj_id: `active-${activeStage.stage_index ?? 0}`,
          label: cleanProseLocations(activeStage.stage_label || activeStage.text || ''),
          status: 'active',
          completed: false,
          failed: false,
          bypassed: false,
          leads,
          alternates: visibleAlternates,
        });
      } else if (visibleAlternates.length > 0) {
        objectives.push({
          obj_id: 'alternates-only',
          label: '',
          status: 'active',
          completed: false,
          failed: false,
          bypassed: false,
          leads: [],
          alternates: visibleAlternates,
        });
      }
    }

    return { isV2: false, goalSummary, objectives, heat, uncoveredTwist, completed: isMainDone };
  }

  // Simple legacy v1 dossier fallback (no situation, no structured main_objective)
  const fowLeads = Array.isArray(fow?.leads) ? fow.leads.filter(isVisibleItem) : [];
  const mainLeads = fowLeads.filter((ld) => !ld.is_optional).map(normalizeLead);
  const optAlternates = dedupeAlternates([
    ...fowLeads
      .filter((ld) => ld.is_optional)
      .map((ld, idx) => normalizeAlternate(ld, idx, 'fow-opt')),
    ...(Array.isArray(questObj.optional_objectives || fow?.optional_objectives)
      ? (questObj.optional_objectives || fow.optional_objectives)
          .filter(isVisibleItem)
          .map((alt, idx) => normalizeAlternate(alt, idx, 'opt'))
      : []),
  ]);

  const objectives =
    mainLeads.length > 0 || optAlternates.length > 0
      ? [
          {
            obj_id: 'fow-leads',
            label: '',
            status: 'active',
            completed: false,
            failed: false,
            bypassed: false,
            leads: mainLeads,
            alternates: optAlternates,
          },
        ]
      : [];

  return {
    isV2: false,
    goalSummary: includeObjectiveFallback ? cleanProseLocations(questObj.objective || '') : '',
    objectives,
    heat,
    uncoveredTwist,
  };
};

const getHeatTone = (filled, maxSegments) => {
  const ratio = maxSegments > 0 ? filled / maxSegments : 0;
  if (ratio >= 0.8) {
    return { pip: 'bg-red-500 shadow-[0_0_4px_rgba(239,68,68,0.75)]', text: 'text-red-300' };
  }
  if (ratio >= 0.5) {
    return { pip: 'bg-orange-400 shadow-[0_0_4px_rgba(251,146,60,0.65)]', text: 'text-orange-300' };
  }
  return { pip: 'bg-amber-400', text: 'text-amber-300' };
};

export const HeatMeterPips = ({ heat, t }) => {
  if (!heat || !heat.enabled) return null;
  const maxSegments = Math.max(1, Number(heat.max_segments) || 6);
  const filled = Math.min(maxSegments, Math.max(0, Math.round(Number(heat.filled) || 0)));
  if (filled <= 0) return null;

  const heatLabel = t('quests.heat_label', 'Heat');
  const tooltip = heat.status_label
    ? `${heatLabel} ${filled}/${maxSegments} — ${heat.status_label}`
    : `${heatLabel} ${filled}/${maxSegments}`;
  const tone = getHeatTone(filled, maxSegments);

  return (
    <div
      data-testid="heat-meter-pips"
      title={tooltip}
      aria-label={tooltip}
      className="inline-flex items-center gap-1.5 text-[11px] font-mono shrink-0"
    >
      <span className={`uppercase tracking-wider font-bold ${tone.text}`}>{heatLabel}</span>
      <span className="inline-flex items-center gap-0.5" aria-hidden="true">
        {Array.from({ length: maxSegments }).map((_, i) => (
          <span
            key={i}
            data-filled={i < filled ? 'true' : 'false'}
            className={`w-2 h-2 rounded-sm ${i < filled ? tone.pip : 'bg-neutral-700/80'}`}
          />
        ))}
      </span>
      <span className={`tabular-nums ${tone.text}`}>
        {filled}/{maxSegments}
      </span>
    </div>
  );
};

const stripRedundantRoomFromLocation = (label, locationDisplay) => {
  const cleanLoc = String(locationDisplay || '').trim();
  if (!cleanLoc) return '';
  const cleanLabel = String(label || '').trim().toLowerCase();
  if (!cleanLabel) return cleanLoc;
  const parts = cleanLoc.split(/\s*·\s*/).map((p) => p.trim()).filter(Boolean);
  if (parts.length <= 1) {
    return cleanLabel.includes(cleanLoc.toLowerCase()) ? '' : cleanLoc;
  }
  const filtered = parts.filter((part) => {
    const pLow = part.toLowerCase();
    const shortRoom = pLow.split(':')[0].trim();
    if (cleanLabel.includes(pLow)) return false;
    if (shortRoom.length >= 6 && cleanLabel.includes(shortRoom)) return false;
    return true;
  });
  return filtered.length > 0 ? filtered.join(' · ') : '';
};

const renderLeadRow = (lead, onOpenWorldMap, t) => {
  const st = lead.status;
  const isClaimed = st === 'claimed' || st === 'completed';
  const isBurned = st === 'burned';
  const isCold = st === 'cold';
  const isTerminal = TERMINAL_LEAD_STATUSES.has(st);

  const labelLower = lead.label.toLowerCase();
  const compactLocDisplay = lead.label
    ? stripRedundantRoomFromLocation(lead.label, lead.location_display)
    : lead.location_display;
  const showLocSubline = Boolean(compactLocDisplay);
  const showNpcSubline = Boolean(
    lead.npc_name &&
      !labelLower.includes(lead.npc_name.toLowerCase()) &&
      (!compactLocDisplay || !compactLocDisplay.toLowerCase().includes(lead.npc_name.toLowerCase()))
  );
  const showMapBtn = Boolean(!isTerminal && lead.location && onOpenWorldMap);

  const StatusIcon = isClaimed
    ? CheckCircle2
    : isBurned
      ? Flame
      : isCold
        ? Snowflake
        : lead.label
          ? Search
          : MapPin;
  const iconColor = isClaimed
    ? 'text-emerald-300'
    : isBurned
      ? 'text-orange-300'
      : isCold
        ? 'text-sky-300'
        : 'text-amber-300';

  const primaryText = lead.label || compactLocDisplay || lead.location_display || lead.npc_name;
  if (!primaryText) return null;
  const subParts = [];
  if (lead.label) {
    if (showNpcSubline) subParts.push({ key: 'npc', text: lead.npc_name, className: 'text-cyan-200' });
    if (showLocSubline) {
      subParts.push({
        key: 'loc',
        text: compactLocDisplay,
        className: isBurned || isCold ? 'text-gray-300' : 'text-amber-200',
        title: lead.location ? formatFullLocationPath(lead.location) : undefined,
      });
    }
  } else if (showNpcSubline && lead.npc_name !== primaryText) {
    subParts.push({ key: 'npc', text: lead.npc_name, className: 'text-cyan-200' });
  }

  return (
    <div key={lead.anchor_id} className="flex items-start justify-between gap-2 text-xs leading-snug">
      <div className="min-w-0 flex-1 space-y-0.5">
        <div
          className={`flex items-start gap-1.5 min-w-0 hk-quest-prose ${
            isBurned || isCold
              ? 'text-gray-300 line-through'
              : isClaimed
                ? 'text-emerald-200'
                : 'text-gray-100'
          }`}
          title={!lead.label && lead.location ? formatFullLocationPath(lead.location) : undefined}
        >
          <StatusIcon size={12} className={`${iconColor} shrink-0 mt-0.5`} aria-hidden="true" />
          <span className="min-w-0 break-words">{primaryText}</span>
        </div>
        {subParts.length > 0 && (
          <div className="pl-4 flex items-start gap-1 text-[11px] leading-snug text-gray-300">
            <MapPin size={11} className="text-amber-300 shrink-0 mt-0.5" aria-hidden="true" />
            <span className="min-w-0 break-words">
              {subParts.map((part, idx) => (
                <span key={part.key} title={part.title} className={part.className}>
                  {idx > 0 ? ' · ' : ''}
                  {part.text}
                </span>
              ))}
            </span>
          </div>
        )}
      </div>
      {showMapBtn && (
        <button
          type="button"
          onClick={() => onOpenWorldMap(lead.location)}
          title={t('quests.view_on_atlas', 'View on World Atlas')}
          className="px-2 py-0.5 rounded bg-amber-500/20 hover:bg-amber-500/35 text-amber-200 border border-amber-500/50 text-[11px] font-bold shrink-0 transition-colors cursor-pointer"
        >
          {t('quests.locate_btn', 'Map')}
        </button>
      )}
    </div>
  );
};

const renderAlternateRow = (alt, t) => {
  if (!alt.label) return null;
  const isDone = alt.completed;
  const isFailed = alt.failed;
  const isBypassed = alt.bypassed;
  const isLockedOut = alt.locked_out;
  const optionalPrefix = t('quests.optional_prefix', 'Optional');

  const Icon = isDone
    ? CheckCircle2
    : isFailed
      ? XCircle
      : isBypassed
        ? SkipForward
        : GitBranch;
  const iconClass = isDone
    ? 'text-emerald-300'
    : isFailed
      ? 'text-rose-300'
      : isBypassed
        ? 'text-amber-300'
        : isLockedOut
          ? 'text-gray-400'
          : 'text-cyan-300';
  const textClass = isDone
    ? 'text-emerald-200 line-through'
    : isFailed
      ? 'text-rose-200 line-through'
      : isLockedOut
        ? 'text-gray-300 line-through'
        : 'text-cyan-100';

  return (
    <div key={alt.alt_id} className={`flex items-start gap-1.5 text-xs leading-snug ${textClass}`}>
      <Icon size={12} className={`${iconClass} shrink-0 mt-0.5`} aria-hidden="true" />
      <span className="min-w-0 break-words hk-quest-prose">
        {`${optionalPrefix}: ${alt.label}`}
      </span>
    </div>
  );
};

export const SituationObjectives = ({
  questObj,
  onOpenWorldMap,
  t,
  showHeat = true,
  includeObjectiveFallback = true,
}) => {
  const view = normalizeQuestSituationView(questObj, { includeObjectiveFallback });
  const visibleHeat = showHeat && view.heat.enabled && view.heat.filled > 0 ? view.heat : null;

  const firstObjLabel = view.objectives.length === 1 ? view.objectives[0].label : '';
  const showGoal = Boolean(
    view.goalSummary &&
      (!firstObjLabel || view.goalSummary.toLowerCase() !== firstObjLabel.toLowerCase())
  );
  const hasObjectives = view.objectives.length > 0;
  const hasContent = showGoal || hasObjectives || Boolean(view.uncoveredTwist) || Boolean(visibleHeat);

  if (!hasContent) return null;

  return (
    <div className="border-t border-white/[0.07] px-3 py-2.5 space-y-2.5">
      {showGoal && (
        <p
          className={`text-[12.5px] leading-[1.5] hk-quest-prose ${
            view.completed ? 'text-gray-400 line-through' : 'text-gray-100 font-medium'
          }`}
        >
          {view.goalSummary}
        </p>
      )}

      {hasObjectives && (
        <div className="space-y-2">
          {view.objectives.map((obj) => {
            const isTerminalObj = obj.completed || obj.failed || obj.bypassed;
            return (
              <div key={obj.obj_id} className="space-y-1.5">
                {obj.label && (
                  <div
                    className={`flex items-start gap-1.5 text-[12px] leading-snug hk-quest-prose ${
                      obj.completed
                        ? 'text-emerald-300/80 line-through'
                        : obj.failed
                          ? 'text-rose-300/75 line-through'
                          : obj.bypassed
                            ? 'text-amber-200/75 line-through'
                            : 'text-gray-50 font-semibold'
                    }`}
                  >
                    {obj.completed ? (
                      <CheckCircle2 size={13} className="text-emerald-400 shrink-0 mt-0.5" aria-hidden="true" />
                    ) : obj.bypassed ? (
                      <SkipForward size={13} className="text-amber-300 shrink-0 mt-0.5" aria-hidden="true" />
                    ) : obj.failed ? (
                      <XCircle size={13} className="text-rose-400 shrink-0 mt-0.5" aria-hidden="true" />
                    ) : (
                      <Circle size={13} className="text-fantasy-accent shrink-0 mt-0.5" aria-hidden="true" />
                    )}
                    <span className="min-w-0 break-words">{obj.label}</span>
                  </div>
                )}

                {!isTerminalObj && (obj.leads.length > 0 || obj.alternates.length > 0) && (
                  <div className={`space-y-1 ${obj.label ? 'pl-5' : ''}`}>
                    {obj.leads.map((ld) => renderLeadRow(ld, onOpenWorldMap, t))}
                    {obj.alternates.map((alt) => renderAlternateRow(alt, t))}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}

      {view.uncoveredTwist && (
        <div className="border-l-2 border-purple-400 bg-purple-950/25 rounded-r-lg px-2.5 py-2 text-xs text-purple-100 space-y-0.5">
          <strong className="text-[11px] uppercase tracking-wider text-purple-200 block">
            {t('quests.uncovered_twist', 'Uncovered Twist')}
          </strong>
          <p className="leading-snug hk-quest-prose">{view.uncoveredTwist}</p>
        </div>
      )}

      {visibleHeat && (
        <div className="pt-1.5 border-t border-white/[0.06] flex items-center justify-end">
          <HeatMeterPips heat={visibleHeat} t={t} />
        </div>
      )}
    </div>
  );
};

// Backward-compatible aliases
export const StructuredObjectives = ({ showHeat = true, ...props }) => (
  <SituationObjectives {...props} showHeat={showHeat} />
);

export const FogOfWarDossierSection = ({ questObj, onOpenWorldMap, t, showHeat = true }) => (
  <SituationObjectives
    questObj={questObj}
    onOpenWorldMap={onOpenWorldMap}
    t={t}
    showHeat={showHeat}
    includeObjectiveFallback={false}
  />
);

export const LegacySubObjectives = ({ subObjectives = [], onOpenWorldMap, t }) => {
  if (!Array.isArray(subObjectives) || subObjectives.length === 0) return null;
  const visible = subObjectives.filter((so) => {
    if (!so) return false;
    if (typeof so === 'string') return true;
    return !HIDDEN_STATUSES.has(normStatus(so.status, 'active'));
  });
  if (visible.length === 0) return null;

  return (
    <div className="border-t border-white/[0.07] px-3 py-2 space-y-1.5">
      {visible.map((so, idx) => {
        const isObj = typeof so === 'object' && so !== null;
        const isDone = isObj && Boolean(so.completed || so.done || normStatus(so.status, '') === 'completed');
        const soText = cleanProseLocations(
          isObj ? so.text || so.label || so.title || so.description || so.stage_label : so
        );
        const activeWp = isObj ? so.active_waypoint : null;
        const targetLoc = isObj
          ? String(so.target_location || activeWp?.target_location || '').trim()
          : '';
        const cleanLoc =
          targetLoc && targetLoc !== 'Hidden Lair' ? formatCleanLocation(targetLoc) : '';
        const targetNpc = isObj ? String(so.target_npc || activeWp?.target_npc || '').trim() : '';

        return (
          <div key={isObj && so.id != null ? so.id : idx} className="space-y-1">
            <div className="flex items-start gap-1.5 text-[12px] leading-snug">
              {isDone ? (
                <CheckCircle2 size={13} className="text-emerald-400 shrink-0 mt-0.5" aria-hidden="true" />
              ) : (
                <Circle size={13} className="text-amber-400 shrink-0 mt-0.5" aria-hidden="true" />
              )}
              <span
                className={`min-w-0 flex-1 break-words hk-quest-prose ${
                  isDone ? 'text-gray-300 line-through' : 'text-gray-100'
                }`}
              >
                {soText}
              </span>
            </div>
            {!isDone && cleanLoc && (
              <div className="pl-5">
                {renderLeadRow(
                  normalizeLead(
                    {
                      anchor_id: `sub-loc-${idx}`,
                      label: '',
                      location: targetLoc,
                      location_display: cleanLoc,
                      npc_name: targetNpc,
                      status: 'open',
                    },
                    idx
                  ),
                  onOpenWorldMap,
                  t
                )}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
};

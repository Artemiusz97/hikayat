import React, { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ChevronDown, Flame, MapPin, Shield, Sparkles } from 'lucide-react';
import { useUiPreferences } from '../../../theme/UiPreferencesProvider';
import {
  formatExcitementDelta,
  formatIntimacyStageBadge,
  getExcitementDisplayText,
} from '../../../utils/excitementMeter';
import {
  formatClothingSummary,
  formatGarmentDisplayName,
  formatGarmentStateLabel,
  formatLocalizedAction,
  formatLocalizedPosture,
  formatStatusEffectChip,
} from '../../../utils/sceneActorFormat';
import { parseAndTranslateStatus } from '../character/characterSheetUtils';
import { AcrylicPanel, MotionButton } from '../../Common/MotionPrimitives';

const STATUS_NEG_TOKENS = [
  'bloodied', 'exhausted', 'bleed', 'poison', 'burn', 'stun', 'prone', 'weaken',
  'wound', 'curse', 'drain', 'freeze', 'misfortune', 'soaked', 'chilled',
  'overheated', 'exposed', 'drunk', 'drowsy', 'shaken', 'confused', 'corroded',
  'put off',
];
const STATUS_POS_TOKENS = [
  'in cover', 'focus', 'shield', 'buff', 'bless', 'haste', 'regen', 'inspire',
  'guard', 'satisfied', 'omikuji', 'fortune', 'warm', 'cooling', 'vigor', 'cozy',
  'sheltered', 'well-fed', 'refreshed', 'relaxed', 'pheromone', 'lucidity',
  'iron skin', 'arcane surge', 'fury', 'reflex', 'precision', 'aegis',
];

const STATUS_MOOD_TOKENS = [
  'aroused', 'lustful', 'wants romance', 'flustered',
];

const STATUS_VIOLET_TOKENS = [
  'hypersensitive', 'afterglow',
];

const STATUS_WARNING_TOKENS = [
  'refractory',
];

const STATUS_POLARITY_CLASS = {
  positive: 'bg-emerald-950/60 text-emerald-200 border-emerald-600/50',
  negative: 'bg-red-950/60 text-red-200 border-red-600/55',
  neutral: 'bg-amber-950/50 text-amber-200 border-amber-600/50',
  warning: 'bg-amber-950/55 text-amber-200 border-amber-500/55',
  mood: 'bg-rose-950/55 text-rose-200 border-rose-500/50',
  violet: 'bg-fuchsia-950/55 text-fuchsia-200 border-fuchsia-500/50',
};

const AROUSED_SOURCE_FALLBACKS = {
  flirt_tease: 'Flirting & teasing',
  kissing: 'Kissing',
  caress_touch: 'Caressing & embrace',
  undressing: 'Undressing',
  sensitive_spot: 'Sensitive spot',
  kink_desire: 'Desire & kink',
  service_act: 'Giving pleasure',
  voyeur_watch: 'Watching',
};

const StatusChip = ({ item, t }) => {
  const isObj = item && typeof item === 'object';
  const rawName = isObj ? String(item.name || '').trim() : String(item || '').trim();
  if (!rawName) return null;

  const parsed = parseAndTranslateStatus(isObj ? rawName : item, t);
  let effBase = (parsed.effName || rawName).trim();
  let low = effBase.toLowerCase();
  if (low === 'disheveled') return null;
  if (low === 'refractory recovery') {
    effBase = 'Refractory';
    low = 'refractory';
  }
  const localizedPhysical = formatStatusEffectChip(effBase, t);
  const label = localizedPhysical !== effBase ? localizedPhysical : (parsed.displayLabel || effBase);

  let polarity = isObj && item.polarity ? String(item.polarity).toLowerCase() : '';
  if (!STATUS_POLARITY_CLASS[polarity]) {
    if (STATUS_NEG_TOKENS.some((tok) => low.includes(tok))) polarity = 'negative';
    else if (STATUS_VIOLET_TOKENS.some((tok) => low.includes(tok))) polarity = 'violet';
    else if (STATUS_WARNING_TOKENS.some((tok) => low.includes(tok))) polarity = 'warning';
    else if (STATUS_MOOD_TOKENS.some((tok) => low.includes(tok))) polarity = 'mood';
    else if (STATUS_POS_TOKENS.some((tok) => low.includes(tok))) polarity = 'positive';
    else polarity = 'neutral';
  }

  const arousedSources = isObj && Array.isArray(item.aroused_sources) ? item.aroused_sources : null;
  const hasArousedSources = Boolean(arousedSources && arousedSources.length > 0);
  const duration = isObj && Number(item.duration) > 0 ? Number(item.duration) : parsed.duration;
  const durationUnit = isObj && item.duration_unit ? String(item.duration_unit) : parsed.durationUnit;
  const stacks = hasArousedSources
    ? arousedSources.length
    : (isObj && Number(item.stacks) > 1 ? Number(item.stacks) : parsed.stacks);
  const detail = isObj ? String(item.detail || '').trim() : '';

  const stackText = hasArousedSources || stacks > 1 ? ` ×${stacks}` : '';
  const durShort = duration !== null && duration > 0 ? `(${duration}${durationUnit || 't'})` : '';
  const tooltipParts = [];
  if (hasArousedSources) {
    const bonusPct = Number(item.aroused_bonus_pct || stacks * 15);
    const dcRelief = Number(item.aroused_dc_relief || (stacks >= 4 ? 2 : stacks >= 2 ? 1 : 0));
    tooltipParts.push(
      t('scene.aroused_gain_hint', '+{{pct}}% excitement gain', { pct: bonusPct })
    );
    if (dcRelief > 0) {
      tooltipParts.push(
        t('scene.aroused_dc_hint', '-{{dc}} escalation DC', { dc: dcRelief })
      );
    }
    const srcText = arousedSources
      .map((s) => {
        const key = String(s?.source || '').trim().toLowerCase();
        const sLbl = t(`scene.aroused_source_${key}`, AROUSED_SOURCE_FALLBACKS[key] || key);
        const sTurns = Number(s?.turns || 0);
        return sTurns > 0 ? `${sLbl} (${sTurns}t)` : sLbl;
      })
      .join(', ');
    if (srcText) tooltipParts.push(srcText);
  } else {
    tooltipParts.push(`${label}${stackText}`);
    if (detail) tooltipParts.push(detail);
    if (duration !== null && duration > 0) {
      tooltipParts.push(
        durationUnit === 'm'
          ? t('scene.minutes_short', { count: duration, defaultValue: `${duration} min` })
          : duration === 1
            ? t('scene.turns_count_one', { count: 1, defaultValue: '1 Turn' })
            : t('scene.turns_count_other', { count: duration, defaultValue: `${duration} Turns` })
      );
    }
  }
  const hasRichTip = Boolean(hasArousedSources || detail || durShort);

  return (
    <span
      className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full border text-[11px] font-semibold leading-none ${STATUS_POLARITY_CLASS[polarity]} ${hasRichTip ? 'cursor-help' : ''}`}
      title={tooltipParts.join(' · ')}
    >
      <span className="w-1.5 h-1.5 rounded-full bg-current shrink-0" aria-hidden="true" />
      <span>{label}{stackText}</span>
      {durShort && <span className="font-mono font-medium opacity-90">{durShort}</span>}
    </span>
  );
};

const GARMENT_STATE_CLASS = {
  worn: 'text-gray-200',
  disheveled: 'text-amber-200',
  displaced: 'text-pink-200',
  removed: 'text-rose-200',
  none: 'text-gray-300',
};

const ExcitementBar = ({ exc, mode, t }) => {
  if (!exc) return null;
  const meter = Math.max(0, Math.min(100, Number(exc.meter || 0)));
  const climaxed = Boolean(exc.climaxed);
  if (meter <= 0 && !climaxed && !exc.in_refractory) return null;
  const climaxesCount = Number(exc.climaxes_count || 0) > 0 ? Number(exc.climaxes_count) : climaxed ? 1 : 0;
  const satState = String(exc.satisfaction_state || '').trim().toLowerCase();
  const deltaText = mode === 'numeric' ? formatExcitementDelta(exc.delta) : '';
  const statusText = getExcitementDisplayText({
    statusKey: exc.status_key,
    rawStatus: exc.status,
    meter,
    climaxed,
    mode,
    t,
  });

  return (
    <div className="space-y-1 pt-0.5">
      <div className="flex flex-wrap items-center justify-between gap-1.5 text-[11px]">
        <span className="inline-flex flex-wrap items-center gap-1 font-medium text-pink-200 min-w-0">
          <Flame className="w-3 h-3 text-pink-300 shrink-0" aria-hidden="true" />
          <span>{statusText}</span>
          {climaxesCount >= 1 && (
            <span
              className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-200 border border-amber-400/35 font-bold font-mono tabular-nums leading-snug"
              title={t('scene.climax_count_title', 'Climaxes reached: {{count}}', {
                count: climaxesCount,
              })}
            >
              <span aria-hidden="true">×</span>
              <span>{climaxesCount}</span>
            </span>
          )}
          {satState === 'satisfied' && (
            <span className="px-1.5 py-0.5 rounded font-semibold leading-snug bg-emerald-500/20 text-emerald-200 border border-emerald-400/35">
              {t('scene.partner_satisfied', 'Satisfied')}
            </span>
          )}
          {satState === 'not_satisfied' && (
            <span className="px-1.5 py-0.5 rounded font-semibold leading-snug bg-rose-500/20 text-rose-200 border border-rose-400/35">
              {t('scene.partner_not_satisfied', 'Not Satisfied')}
            </span>
          )}
        </span>
        <span className="inline-flex items-center gap-1.5 font-mono text-gray-100 shrink-0 tabular-nums">
          {deltaText && (
            <span className={Number(exc.delta) > 0 ? 'text-emerald-300' : 'text-rose-300'}>
              {deltaText}
            </span>
          )}
          {mode === 'numeric' && <span>{meter}%</span>}
        </span>
      </div>
      <div className="h-1.5 w-full rounded-full bg-white/10 overflow-hidden">
        <div
          className="h-full rounded-full bg-gradient-to-r from-pink-400 to-rose-400 transition-all duration-300"
          style={{ width: `${meter}%` }}
        />
      </div>
    </div>
  );
};

const ClothingItemsList = ({ items, commando, braless, t }) => {
  const resolvedItems = Array.isArray(items) ? [...items] : [];
  if (braless && !resolvedItems.some((it) => it?.slot === 'under_top')) {
    const topIdx = resolvedItems.findIndex((it) => it?.slot === 'top');
    const braEntry = { slot: 'under_top', name: 'Bra', state: 'none' };
    if (topIdx >= 0) resolvedItems.splice(topIdx + 1, 0, braEntry);
    else resolvedItems.unshift(braEntry);
  }
  if (commando && !resolvedItems.some((it) => it?.slot === 'under_bottom')) {
    resolvedItems.push({ slot: 'under_bottom', name: 'Underwear', state: 'none' });
  }
  if (resolvedItems.length === 0) {
    return null;
  }
  return (
    <div className="flex items-start gap-2 text-xs leading-snug" data-testid="scene-actor-attire-row">
      <span className="w-14 shrink-0 text-gray-300 font-medium">
        {t('scene.clothing_label', 'Attire')}
      </span>
      <ul className="min-w-0 flex-1 space-y-0.5">
        {resolvedItems.map((item) => {
          const stKey = String(item.state || 'worn').toLowerCase();
          return (
            <li
              key={`${item.slot}-${item.name}`}
              className="flex items-start justify-between gap-2"
            >
              <span className="text-gray-200 min-w-0 flex-1 break-words">
                {formatGarmentDisplayName(item.name, t)}
              </span>
              <span className={`shrink-0 font-medium ${GARMENT_STATE_CLASS[stKey] || 'text-gray-200'}`}>
                {formatGarmentStateLabel(stKey, t)}
              </span>
            </li>
          );
        })}
      </ul>
    </div>
  );
};

const ActorBlock = ({
  title,
  testId,
  actor,
  stageKey,
  stageCode = '',
  showStageCode = false,
  includeSocialStage = false,
  showIntimateDetails,
  excitementMode,
  focalPoint,
  t,
}) => {
  if (!actor) return null;
  const actionLabel = formatLocalizedAction(actor.action, t);
  const postureLabel = formatLocalizedPosture(actor.posture, t);
  const rawPostureLow = String(actor.posture || '').trim().toLowerCase();
  let postureLine = '';
  if (focalPoint && postureLabel) {
    const fpLow = focalPoint.toLowerCase();
    const plLow = postureLabel.toLowerCase();
    if (
      fpLow.startsWith(plLow) ||
      fpLow.includes(plLow) ||
      (rawPostureLow && (fpLow.startsWith(rawPostureLow) || fpLow.includes(rawPostureLow)))
    ) {
      postureLine = focalPoint;
    } else if (plLow.includes(fpLow) || (rawPostureLow && rawPostureLow.includes(fpLow))) {
      postureLine = postureLabel;
    } else {
      postureLine = `${postureLabel} · ${focalPoint}`;
    }
  } else {
    postureLine = postureLabel || focalPoint || '';
  }
  const stageLabel = formatIntimacyStageBadge(stageCode || stageKey, t, {
    showCode: showStageCode,
    includeSocial: includeSocialStage,
  });
  const showHeader = showIntimateDetails || Boolean(stageLabel);
  const statusItems = (
    Array.isArray(actor.status_details) && actor.status_details.length > 0
      ? actor.status_details
      : Array.isArray(actor.status_effects)
        ? actor.status_effects
        : []
  ).filter((entry) => {
    const nm = (entry && typeof entry === 'object' ? String(entry.name || '') : String(entry || '')).trim().toLowerCase();
    return Boolean(nm) && nm !== 'disheveled';
  });
  const hasHolding =
    Boolean(actor.holding) &&
    !['empty hands', 'none', 'dropped / empty hands'].includes(String(actor.holding).trim().toLowerCase());

  return (
    <section className="space-y-1" data-testid={`scene-actor-${testId}`}>
      {showHeader && (
        <div className="flex flex-wrap items-center justify-between gap-1.5">
          <span className="text-xs font-semibold text-gray-100">{title}</span>
          {stageLabel && (
            <span className="hk-chip hk-chip-accent text-[11px]">{stageLabel}</span>
          )}
        </div>
      )}

      {statusItems.length > 0 && (
        <div className="flex items-start gap-2 text-xs leading-snug" data-testid="scene-actor-status-row">
          <span className="w-14 shrink-0 text-gray-300 font-medium">
            {t('scene.status_label', 'Status')}
          </span>
          <div className="min-w-0 flex-1 flex flex-wrap items-center gap-1">
            {statusItems.map((item, idx) => (
              <StatusChip key={`${typeof item === 'string' ? item : item?.name}-${idx}`} item={item} t={t} />
            ))}
          </div>
        </div>
      )}

      {actionLabel && (
        <div className="flex items-start gap-2 text-xs leading-snug" data-testid="scene-actor-action-row">
          <span className="w-14 shrink-0 text-gray-300 font-medium">
            {t('scene.action_label', 'Action')}
          </span>
          <span className="min-w-0 flex-1 text-gray-100 break-words">
            {actionLabel}
          </span>
        </div>
      )}

      {postureLine && (
        <div className="flex items-start gap-2 text-xs leading-snug">
          <span className="w-14 shrink-0 text-gray-300 font-medium">
            {t('scene.posture_label', 'Posture')}
          </span>
          <span className="min-w-0 flex-1 text-gray-200 break-words">
            {postureLine}
          </span>
        </div>
      )}

      {hasHolding && !showIntimateDetails && (
        <div className="flex items-start gap-2 text-xs leading-snug">
          <span className="w-14 shrink-0 text-gray-300 font-medium">
            {t('scene.holding_label', 'Holding')}
          </span>
          <span className="min-w-0 flex-1 text-gray-200 break-words">
            {actor.holding}
          </span>
        </div>
      )}

      {actor.excitement &&
        (Number(actor.excitement.meter || 0) > 0 ||
          Boolean(actor.excitement.climaxed) ||
          Boolean(actor.excitement.in_refractory)) && (
          <ExcitementBar exc={actor.excitement} mode={excitementMode} t={t} />
        )}

      {(() => {
        const hasTrackedClothing =
          (Array.isArray(actor.clothing_items) && actor.clothing_items.length > 0) ||
          Boolean(actor.commando) ||
          Boolean(actor.braless);
        if (showIntimateDetails && hasTrackedClothing) {
          return (
            <ClothingItemsList
              items={actor.clothing_items}
              commando={actor.commando}
              braless={actor.braless}
              t={t}
            />
          );
        }
        if (actor.clothing_summary) {
          const removedAcc =
            !showIntimateDetails && Array.isArray(actor.removed_accessories)
              ? actor.removed_accessories.filter(Boolean)
              : [];
          return (
            <div className="flex items-start gap-2 text-xs leading-snug">
              <span className="w-14 shrink-0 text-gray-300 font-medium">
                {t('scene.clothing_label', 'Attire')}
              </span>
              <div className="min-w-0 flex-1 flex flex-wrap items-center gap-1.5">
                <span className="text-gray-200">
                  {formatClothingSummary(actor.clothing_summary, t)}
                </span>
                {removedAcc.map((slot) => (
                  <span
                    key={slot}
                    className="hk-chip text-[11px] bg-amber-950/50 text-amber-200 border border-amber-600/45"
                  >
                    {t(`scene.removed_${slot}`, slot)}
                  </span>
                ))}
              </div>
            </div>
          );
        }
        return null;
      })()}
    </section>
  );
};

export const SceneStatusCard = React.memo(({
  session,
  showStageCode = false,
  isSheet = false,
  className = '',
}) => {
  const { t } = useTranslation();
  const { excitementMeterMode } = useUiPreferences();
  const [collapsed, setCollapsed] = useState(false);
  const [selectedPartnerIdx, setSelectedPartnerIdx] = useState(0);

  const state = session?.scene_actor_state;
  const excitementMode = excitementMeterMode === 'qualitative' ? 'qualitative' : 'numeric';
  const includeSocialStage = Boolean(session?.in_desire_room);

  const mode = state?.mode || 'scene';
  const isIntimate = mode === 'intimate';
  const isCombat = mode === 'combat';
  const isSolo = Boolean(isIntimate && state?.solo_mode);
  const partners = useMemo(() => (Array.isArray(state?.partners) ? state.partners : []), [state?.partners]);
  const usePartnerTabs = isIntimate && partners.length >= 3;
  const safePartnerIdx = selectedPartnerIdx >= partners.length ? 0 : selectedPartnerIdx;
  const visiblePartners = usePartnerTabs ? (partners[safePartnerIdx] ? [partners[safePartnerIdx]] : []) : partners;

  if (!state || !state.player) {
    return null;
  }

  const headerTitle = isSolo
    ? t('scene.private_moment_title', 'Private Moment')
    : isCombat
      ? t('scene.combat_status_title', 'Combat Stance')
      : t('scene.status_title', 'Current State');

  const HeaderIcon = isIntimate ? Flame : isCombat ? Shield : Sparkles;

  const header = (
    <div
      className={`px-3 py-1.5 flex items-center justify-between gap-2 shrink-0 ${
        collapsed && !isSheet ? '' : 'border-b border-fantasy-border/25'
      }`.trim()}
    >
      <div className="flex items-center gap-1.5 min-w-0 flex-1 flex-wrap">
        <HeaderIcon
          className={`w-3.5 h-3.5 shrink-0 ${isIntimate ? 'text-pink-300' : isCombat ? 'text-amber-300' : 'text-sky-300'}`}
          aria-hidden="true"
        />
        <h3 className="text-xs font-semibold uppercase tracking-wider text-gray-100">
          {headerTitle}
        </h3>
        {isIntimate && state.surface && (
          <span className="inline-flex items-center gap-1 hk-chip text-[11px] text-gray-200">
            <MapPin className="w-3 h-3 text-pink-300 shrink-0" aria-hidden="true" />
            <span>{state.surface}</span>
          </span>
        )}
      </div>
      {!isSheet && (
        <MotionButton
          onClick={() => setCollapsed((v) => !v)}
          className="hk-icon-btn h-6 min-w-6 text-gray-300 hover:text-gray-100"
          aria-label={collapsed ? t('nav.expand', 'Expand') : t('nav.collapse', 'Collapse')}
          aria-expanded={!collapsed}
          title={collapsed ? t('nav.expand', 'Expand') : t('nav.collapse', 'Collapse')}
        >
          <ChevronDown
            size={14}
            className={`transition-transform duration-200 ${collapsed ? '' : 'rotate-180'}`}
          />
        </MotionButton>
      )}
    </div>
  );

  const body = (
    <div className="overflow-y-auto overscroll-contain custom-scrollbar px-3 py-1.5 space-y-1.5 min-h-0 flex-1">
      <ActorBlock
        title={t('scene.you_label', 'You')}
        testId="player"
        actor={state.player}
        stageKey={state.player?.stage_key || state.stage_key || ''}
        stageCode={state.player?.stage || state.stage || ''}
        showStageCode={showStageCode}
        includeSocialStage={includeSocialStage}
        showIntimateDetails={isIntimate}
        excitementMode={excitementMode}
        focalPoint={!isIntimate ? state.focal_point : ''}
        t={t}
      />

      {isIntimate && !isSolo && partners.length > 0 && (
        <>
          {usePartnerTabs && (
            <div className="flex flex-wrap gap-1.5" role="tablist" aria-label={t('scene.partners_label', 'Partners')}>
              {partners.map((p, idx) => {
                const pStageLbl = formatIntimacyStageBadge(p.stage || p.stage_key, t, {
                  showCode: showStageCode,
                  includeSocial: includeSocialStage,
                });
                const pPct = excitementMode === 'numeric' ? `${Math.round(Number(p.excitement?.meter || 0))}%` : '';
                const active = idx === safePartnerIdx;
                return (
                  <button
                    key={p.name}
                    type="button"
                    role="tab"
                    aria-selected={active}
                    onClick={() => setSelectedPartnerIdx(idx)}
                    className={`px-2 py-1 rounded-md text-[11px] font-medium border transition-colors ${
                      active
                        ? 'bg-pink-500/20 border-pink-400/50 text-gray-100'
                        : 'bg-white/5 border-white/10 text-gray-300 hover:text-gray-100'
                    }`}
                  >
                    {p.name}
                    {pStageLbl ? ` · ${pStageLbl}` : ''}
                    {pPct ? ` · ${pPct}` : ''}
                  </button>
                );
              })}
            </div>
          )}

          {visiblePartners.map((p, idx) => (
            <div key={p.name} className="border-t border-white/10 pt-1.5">
              <ActorBlock
                title={p.name}
                testId={`partner-${idx}`}
                actor={p}
                stageKey={p.stage_key || p.stage}
                stageCode={p.stage || p.stage_key}
                showStageCode={showStageCode}
                includeSocialStage={includeSocialStage}
                showIntimateDetails={true}
                excitementMode={excitementMode}
                focalPoint=""
                t={t}
              />
            </div>
          ))}
        </>
      )}
    </div>
  );

  if (isSheet) {
    return (
      <div className={`flex flex-col min-h-0 flex-initial border-t border-fantasy-border/25 ${className}`.trim()} data-testid="scene-status-card">
        {header}
        {body}
      </div>
    );
  }

  return (
    <AcrylicPanel
      variant="panel"
      origin="right"
      className={`flex flex-col min-h-0 overflow-hidden ${className}`.trim()}
      data-testid="scene-status-card"
    >
      {header}
      {!collapsed && body}
    </AcrylicPanel>
  );
});

SceneStatusCard.displayName = 'SceneStatusCard';
export default SceneStatusCard;

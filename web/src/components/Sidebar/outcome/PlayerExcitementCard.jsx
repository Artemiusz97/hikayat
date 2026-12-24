import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ChevronDown, Flame, Moon } from 'lucide-react';
import { useUiPreferences } from '../../../theme/UiPreferencesProvider';
import {
  deriveExcitementStatusKey,
  formatExcitementDelta,
  getExcitementDisplayText,
  getIntimacyStageLabel,
  resolveIntimacyStageKey,
} from '../../../utils/excitementMeter';
import {
  AcrylicPanel,
  CollapsibleSection,
  MotionButton,
} from '../../Common/MotionPrimitives';

export const PlayerExcitementCard = ({
  session,
  isSheet = false,
  className = '',
}) => {
  const { t } = useTranslation();
  const { excitementMeterMode } = useUiPreferences();
  const [collapsed, setCollapsed] = useState(false);

  const pe = session?.player_excitement;
  if (!pe?.visible) {
    return null;
  }

  const isQualitative = excitementMeterMode === 'qualitative';
  const rawMeter = Number(pe.meter || 0);
  const meter = Number.isFinite(rawMeter) ? Math.min(100, Math.max(0, Math.round(rawMeter))) : 0;
  const stageKey = resolveIntimacyStageKey(pe.stage_key || pe.stage);
  const stageLabel = stageKey ? getIntimacyStageLabel(stageKey, t) : '';
  const statusKey = pe.status_key || deriveExcitementStatusKey(pe.status, meter);
  const statusLabel = getExcitementDisplayText({
    statusKey,
    rawStatus: pe.status,
    meter,
    climaxed: Boolean(pe.climaxed),
    mode: isQualitative ? 'qualitative' : 'numeric',
    t,
  });
  const deltaText = !isQualitative ? formatExcitementDelta(pe.delta) : '';

  const isAftercare = stageKey === 'aftercare';
  const isTurnOff = statusKey === 'turned_off_recoiling';
  const isRefractory = Boolean(pe.in_refractory && Number(pe.refractory_remaining_minutes || 0) > 0);
  const isWarmup = stageKey === 'soft_romance' || stageKey === 'charged';
  const rawClimCount = Number(pe.climaxes_count || 0);
  const climaxesCount = rawClimCount > 0 ? rawClimCount : (pe.climaxed ? 1 : 0);

  const stageBadgeClass = isTurnOff || isRefractory
    ? 'bg-amber-500/20 text-amber-200 border border-amber-400/35'
    : isAftercare
      ? 'bg-violet-500/20 text-violet-200 border border-violet-400/35'
      : isWarmup
        ? 'bg-rose-500/15 text-rose-200 border border-rose-400/30'
        : 'bg-pink-500/20 text-pink-200 border border-pink-400/35';

  const barGradient = isTurnOff || isRefractory
    ? 'from-amber-500 to-orange-500'
    : isAftercare
      ? 'from-violet-400 via-purple-400 to-rose-400'
      : isWarmup
        ? 'from-pink-400 via-rose-400 to-rose-500'
        : 'from-rose-500 via-pink-500 to-red-500';

  const titleTone = isAftercare
    ? 'text-violet-300'
    : isTurnOff || isRefractory
      ? 'text-amber-200'
      : 'text-rose-300';

  const cardLabel = t('scene.player_excitement_title', 'Your Excitement');
  const IconComp = isAftercare ? Moon : Flame;

  const headerRow = (
    <div
      className={`px-3.5 py-2 flex flex-wrap items-center justify-between gap-1.5 ${
        collapsed && !isSheet ? '' : 'border-b border-fantasy-border/25'
      }`.trim()}
    >
      <div className="flex flex-wrap items-center gap-1.5 min-w-0">
        <IconComp size={14} className={`${titleTone} shrink-0`} aria-hidden="true" />
        <span className={`text-xs font-semibold leading-snug ${titleTone}`}>
          {cardLabel}
        </span>
        {stageLabel && (
          <span
            className={`text-[10px] px-1.5 py-0.5 rounded font-medium leading-snug ${stageBadgeClass}`}
          >
            {stageLabel}
          </span>
        )}
      </div>

      <div className="flex items-center gap-1.5 shrink-0">
        {!isQualitative && (
          <span className="flex items-center gap-1 font-mono text-xs font-bold tabular-nums">
            {deltaText && (
              <span
                className={`text-[10px] px-1 py-0.5 rounded ${
                  Number(pe.delta) > 0
                    ? 'bg-emerald-500/20 text-emerald-300'
                    : 'bg-amber-500/20 text-amber-300'
                }`}
              >
                {deltaText}
              </span>
            )}
            <span className={titleTone}>{meter}%</span>
          </span>
        )}
        {!isSheet && (
          <MotionButton
            type="button"
            onClick={() => setCollapsed((v) => !v)}
            className="hk-icon-btn h-7 min-w-7 text-gray-400 hover:text-gray-100"
            aria-expanded={!collapsed}
            aria-label={collapsed ? t('nav.expand', 'Expand') : t('nav.collapse', 'Collapse')}
            title={collapsed ? t('nav.expand', 'Expand') : t('nav.collapse', 'Collapse')}
          >
            <ChevronDown
              size={14}
              aria-hidden="true"
              className={`transition-transform duration-200 ${collapsed ? '' : 'rotate-180'}`}
            />
          </MotionButton>
        )}
      </div>
    </div>
  );

  const hasDetailChips = Boolean(
    isRefractory || pe.posture || pe.clothing_summary || pe.commando || pe.braless
  );

  const bodyContent = (
    <div className="px-3.5 py-2.5 space-y-2">
      <div
        role="progressbar"
        aria-label={cardLabel}
        aria-valuenow={meter}
        aria-valuemin={0}
        aria-valuemax={100}
        className="h-2 w-full bg-gray-500/20 rounded-full overflow-hidden"
      >
        <div
          className={`h-full rounded-full transition-all duration-500 bg-gradient-to-r ${barGradient} ${
            meter >= 80 && !isAftercare && !isRefractory ? 'animate-pulse' : ''
          }`}
          style={{ width: `${meter}%` }}
        />
      </div>

      <div className="flex flex-wrap items-center justify-between gap-1.5 text-[11px] leading-snug">
        <span className={`flex flex-wrap items-center gap-1 font-medium ${titleTone}`}>
          {climaxesCount >= 1 && (
            <span
              data-testid="player-climax-count"
              className="inline-flex items-center gap-0.5 text-[10px] px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-200 border border-amber-400/35 font-bold font-mono tabular-nums leading-snug"
              title={t('scene.climax_count_title', 'Climaxes reached: {{count}}', {
                count: climaxesCount,
              })}
            >
              <span aria-hidden="true">💥</span>
              <span>×{climaxesCount}</span>
            </span>
          )}
          <span>{statusLabel}</span>
        </span>
        {isRefractory && (
          <span className="text-[10px] px-1.5 py-0.5 rounded border border-amber-400/35 bg-amber-500/15 text-amber-200 font-mono tabular-nums leading-snug">
            {t('scene.refractory_remaining', 'Refractory: {{mins}}m', {
              mins: Number(pe.refractory_remaining_minutes),
            })}
          </span>
        )}
      </div>

      {hasDetailChips && (
        <div className="flex flex-wrap items-center gap-1 text-[10px] leading-snug">
          {pe.posture && (
            <span className="hk-chip bg-white/5 border border-fantasy-border/35 text-gray-200">
              {t('scene.posture_label', 'Posture')}: {pe.posture}
            </span>
          )}
          {pe.clothing_summary && (
            <span className="hk-chip bg-rose-500/10 border border-rose-400/25 text-rose-100">
              {t('scene.clothing_label', 'Attire')}: {pe.clothing_summary}
            </span>
          )}
          {pe.commando && (
            <span className="hk-chip bg-pink-500/15 border border-pink-400/30 text-pink-200">
              {t('scene.commando_badge', 'No underwear')}
            </span>
          )}
          {pe.braless && (
            <span className="hk-chip bg-pink-500/15 border border-pink-400/30 text-pink-200">
              {t('scene.braless_badge', 'No bra')}
            </span>
          )}
        </div>
      )}
    </div>
  );

  if (isSheet) {
    return (
      <section
        data-testid="player-excitement-card"
        aria-label={cardLabel}
        className={`rounded-xl border border-rose-400/25 bg-rose-950/20 ${className}`.trim()}
      >
        {headerRow}
        {bodyContent}
      </section>
    );
  }

  return (
    <section
      data-testid="player-excitement-card"
      aria-label={cardLabel}
      className={className}
    >
      <AcrylicPanel className="overflow-hidden border-rose-400/25">
        {headerRow}
        <CollapsibleSection isOpen={!collapsed}>{bodyContent}</CollapsibleSection>
      </AcrylicPanel>
    </section>
  );
};

export default PlayerExcitementCard;

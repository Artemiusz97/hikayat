import { useTranslation } from 'react-i18next';
import { Loader2, Zap } from 'lucide-react';
import { MotionButton } from '../Common/MotionPrimitives';
import OddsBreakdownBadge, { getOddsCapsuleTheme } from './OddsBreakdownBadge';

/**
 * Shared unwrapped tactical / story choice card grammar used by both
 * CombatDeckGrid and ChoiceList. Zero `truncate` and zero horizontal scroll.
 */
export default function ActionChoiceCard({
  hotkey = null,
  icon = '✨',
  iconChipClass = 'bg-white/5 border-white/10 text-gray-200',
  iconTitle = undefined,
  iconDataAttrs = null,
  secondaryRail = null,
  questEyebrow = null,
  title = '',
  titleClassName = 'font-medium text-gray-100 group-hover:text-white',
  subtitle = '',
  subtitleLineClamp = 2,
  hideIconRail = false,
  cardTitleTooltip = undefined,
  tacticalTags = [],
  matchupBadges = [],
  metadataChips = [],
  statLabel = '',
  statEmoji = '',
  hasCheck = false,
  pct = null,
  oddsBreakdown = null,
  showPercentages = true,
  mpCost = 0,
  autoHit = false,
  specialRight = null,
  isPending = false,
  disabled = false,
  className = '',
  onClick = undefined,
  onMouseEnter = undefined,
  onMouseLeave = undefined,
  onFocus = undefined,
  onBlur = undefined,
  dataSocialCategory = undefined,
}) {
  const { t } = useTranslation();

  const normalizedTitle = String(title || '').trim();
  const rawSubtitle = String(subtitle || '').trim();
  const showSubtitle = Boolean(rawSubtitle && rawSubtitle.toLowerCase() !== normalizedTitle.toLowerCase());
  const tags = Array.isArray(tacticalTags) ? tacticalTags.filter(Boolean) : [];
  const matchups = Array.isArray(matchupBadges) ? matchupBadges.filter(Boolean) : [];
  const metas = Array.isArray(metadataChips) ? metadataChips.filter(Boolean) : [];
  const hasSecondRow = showSubtitle || tags.length > 0 || matchups.length > 0 || metas.length > 0;

  const hasMp = Number(mpCost || 0) > 0;
  const hasOdds = Boolean(showPercentages && pct !== undefined && pct !== null && hasCheck && !autoHit);
  const oddsTheme = hasOdds ? getOddsCapsuleTheme(pct) : null;

  const capsuleOuterBorder = autoHit
    ? 'border-emerald-500/60'
    : hasOdds
      ? oddsTheme.outerBorder
      : !hasCheck && hasMp
        ? 'border-blue-700/50'
        : 'border-fantasy-accent/35';

  const capsuleClassName = `inline-flex flex-col items-stretch min-w-[3.1rem] rounded-lg border overflow-hidden shrink-0 font-mono leading-none ${capsuleOuterBorder}`;

  const capsuleInner = (
    <>
      {hasCheck && (
        <span className="flex items-center justify-center gap-1 px-1.5 py-[2px] text-[11px] font-bold uppercase tracking-wider whitespace-nowrap bg-black/25 text-fantasy-accent">
          {statEmoji && (
            <span aria-hidden="true" className="text-xs leading-none">
              {statEmoji}
            </span>
          )}
          <span>{statLabel}</span>
        </span>
      )}
      {autoHit ? (
        <span
          className={`flex items-center justify-center gap-1 px-1.5 py-[2px] text-[11px] font-extrabold uppercase tracking-wider whitespace-nowrap bg-emerald-950/75 text-emerald-300 ${
            hasCheck ? 'border-t border-emerald-700/50' : ''
          }`}
        >
          {hasMp && (
            <span className="inline-flex items-center gap-0.5 text-sky-300 mr-0.5">
              <Zap size={10} aria-hidden="true" />
              {mpCost}
            </span>
          )}
          <span>{t('combat.auto_capsule', 'AUTO')}</span>
        </span>
      ) : (
        (hasOdds || hasMp) && (
          <span
            className={`flex items-center justify-center gap-1 px-1.5 py-[2px] text-[11px] font-bold tabular-nums whitespace-nowrap ${
              hasCheck ? 'border-t ' : ''
            }${
              hasOdds
                ? oddsTheme.bottomBand
                : 'bg-blue-950/60 text-blue-300 border-blue-800/45'
            }`}
          >
            {hasMp && (
              <span className="inline-flex items-center gap-0.5 text-sky-300">
                <Zap size={10} aria-hidden="true" />
                {mpCost}
              </span>
            )}
            {hasOdds && <span>{pct}%</span>}
          </span>
        )
      )}
    </>
  );

  const renderRightStatus = () => {
    if (isPending) {
      return (
        <div className="flex items-center shrink-0 self-center">
          <span className="inline-flex items-center gap-1 text-[11px] font-mono font-bold text-amber-300 px-1.5 py-0.5 rounded bg-amber-500/20 border border-amber-500/40">
            <Loader2 size={11} className="animate-spin text-amber-300" />
            <span>{t('actions.resolving', 'Resolving...')}</span>
          </span>
        </div>
      );
    }

    if (specialRight) {
      return (
        <div className="flex items-center shrink-0 self-center">
          {specialRight}
        </div>
      );
    }

    if (!autoHit && !hasCheck && !hasMp) {
      return null;
    }

    return (
      <div className="flex items-center shrink-0 self-center">
        {hasOdds ? (
          <OddsBreakdownBadge
            pct={pct}
            oddsBreakdown={oddsBreakdown}
            className={capsuleClassName}
            data-check-capsule="true"
          >
            {capsuleInner}
          </OddsBreakdownBadge>
        ) : (
          <span data-check-capsule="true" className={capsuleClassName}>
            {capsuleInner}
          </span>
        )}
      </div>
    );
  };

  const hotkeyNode =
    hotkey !== null && hotkey !== undefined ? (
      <kbd
        aria-hidden="true"
        className="hidden xl:inline-flex items-center justify-center min-w-[1.2rem] h-5 px-1 rounded border border-fantasy-border/50 text-[11px] font-mono font-bold text-gray-300 group-hover:text-fantasy-accent group-hover:border-fantasy-accent/50 shrink-0"
      >
        {hotkey}
      </kbd>
    ) : null;

  const leftIconRail = hideIconRail ? null : (
    <div className="flex flex-col items-center justify-center gap-0.5 shrink-0">
      <span
        data-interaction-icon="true"
        title={iconTitle}
        className={`w-6 h-6 rounded-md border inline-flex items-center justify-center text-xs leading-none shrink-0 ${iconChipClass}`}
        {...(iconDataAttrs || {})}
      >
        <span aria-hidden="true">{icon}</span>
      </span>
      {secondaryRail}
    </div>
  );

  const centerBody = (
    <div className="flex-1 min-w-0 flex flex-col gap-0.5">
      <span className={`text-xs sm:text-[0.8125rem] leading-tight break-words ${titleClassName}`}>
        {normalizedTitle}
      </span>
      {hasSecondRow && (
        <div className="flex flex-col gap-0.5">
          {showSubtitle && (
            <span
              className={`text-[11px] text-gray-300 leading-snug break-words ${
                subtitleLineClamp === 1 ? 'line-clamp-1' : 'line-clamp-2'
              }`}
              title={rawSubtitle}
            >
              {rawSubtitle}
            </span>
          )}
          {(matchups.length > 0 || tags.length > 0 || metas.length > 0) && (
            <div className="flex flex-wrap items-center gap-1">
              {matchups.map((badge) => (
                <span
                  key={`${badge.kind}-${badge.element}`}
                  data-matchup-badge={badge.kind}
                  className={`inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded border text-[11px] font-mono font-bold uppercase tracking-wide leading-none ${badge.className}`}
                >
                  <span aria-hidden="true">{badge.icon}</span>
                  <span>{t(badge.labelKey, badge.fallbackLabel)}</span>
                </span>
              ))}
              {tags.map((tag, tagIdx) => (
                <span
                  key={`${tag}-${tagIdx}`}
                  className="inline-flex items-center px-1.5 py-0.5 rounded border border-fantasy-border/40 text-[11px] font-mono text-gray-200 leading-none"
                >
                  {tag}
                </span>
              ))}
              {metas.map((chip) => (
                <span
                  key={chip.id}
                  data-meta-chip={chip.id}
                  title={t(chip.titleKey, chip.fallbackTitle)}
                  className={`inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded border text-[11px] font-mono leading-snug ${chip.className}`}
                >
                  <span aria-hidden="true">{chip.icon}</span>
                  <span>{chip.label}</span>
                </span>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );

  return (
    <MotionButton
      type="button"
      title={cardTitleTooltip}
      data-social-category={dataSocialCategory}
      disabled={disabled}
      onClick={onClick}
      onMouseEnter={onMouseEnter}
      onMouseLeave={onMouseLeave}
      onFocus={onFocus}
      onBlur={onBlur}
      className={`group flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-xl text-left transition-all disabled:opacity-50 ${className}`}
    >
      {questEyebrow ? (
        <>
          <div className="flex-1 min-w-0 flex flex-col gap-1" data-quest-card-content="true">
            <div className="flex items-center flex-wrap gap-1.5" data-quest-eyebrow="true">
              {hotkeyNode}
              {questEyebrow}
            </div>
            <div className="flex items-start gap-2 min-w-0">
              {leftIconRail}
              {centerBody}
            </div>
          </div>
          {renderRightStatus()}
        </>
      ) : (
        <>
          {(hotkeyNode || leftIconRail) && (
            <div className="flex items-start gap-1.5 shrink-0">
              {hotkeyNode}
              {leftIconRail}
            </div>
          )}
          {centerBody}
          {renderRightStatus()}
        </>
      )}
    </MotionButton>
  );
}

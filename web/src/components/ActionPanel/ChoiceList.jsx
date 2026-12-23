import { useTranslation } from 'react-i18next';
import { Loader2, RefreshCw, Zap } from 'lucide-react';
import { MotionButton } from '../Common/MotionPrimitives';
import { playSfx, unlockAudio } from '../../utils/audioEngine';
import { ACTION_LENS_TABS, DIALOGUE_CATEGORY_TABS, resolveChoiceSocialCategory } from './actionLens';
import OddsBreakdownBadge, { getOddsCapsuleTheme } from './OddsBreakdownBadge';
import {
  cleanChoiceDisplayLabel,
  getChoiceInteractionIcon,
  getChoiceQuestBadge,
  getChoiceQuestIcon,
  getChoiceStatBadgeMeta,
  getDiscoveredResonanceMeta,
  getSocialCategoryMeta,
} from './choiceHelpers';

export default function ChoiceList({
  session,
  choices,
  indexedChoices,
  visibleNonCombatChoices,
  lensCounts,
  effectiveLens,
  setActiveLens,
  useDialogueCategoryFilters = false,
  socialCategoryCounts = null,
  effectiveSocialCategory = 'all',
  setActiveSocialCategory = null,
  processing,
  isBusy,
  isRetryBusy,
  isChoicePending,
  showPercentages,
  merchantAvailable,
  merchantActionLabel,
  merchantClosedVisible,
  merchantClosedMessage,
  onAction,
  onRetry,
  onOpenMerchant,
}) {
  const { t } = useTranslation();

  const renderConversationPauseNotice = () => {
    if (!Array.isArray(choices)) return null;
    const pausedExit = choices.find((c) => c && typeof c === 'object' && c._conversation_paused);
    if (!pausedExit) return null;
    const pauseName = String(pausedExit.pause_partner || '').trim();
    return (
      <div
        role="status"
        className="flex items-start gap-1.5 px-2.5 py-1 rounded-lg bg-slate-900/70 border border-slate-600/40 text-[11px] text-slate-300"
      >
        <span aria-hidden="true">⏸️</span>
        <span>
          {pauseName
            ? t('social.conversation_paused', {
                name: pauseName,
                defaultValue: pausedExit.pause_notice || `${pauseName} has run out of small talk for now.`,
              })
            : pausedExit.pause_notice}
        </span>
      </div>
    );
  };

  return (
    <div className="space-y-1.5">
      {session?.is_fallback_generation && onRetry && (
        <div className="flex items-center justify-between bg-amber-950/40 border border-amber-700/50 px-3 py-1 rounded text-xs text-amber-200">
          <span>⚠️ {t('actions.fallback_warning')}</span>
          <button
            type="button"
            disabled={isRetryBusy}
            onClick={onRetry}
            className="px-2 py-0.5 rounded bg-amber-600/30 hover:bg-amber-600/50 text-amber-200 border border-amber-500/50 font-bold text-[11px] flex items-center gap-1 transition-colors"
          >
            <RefreshCw size={11} className={processing ? 'animate-spin' : ''} />
            <span>🔄 {t('common.retry')}</span>
          </button>
        </div>
      )}

      {renderConversationPauseNotice()}

      {session?.is_truncated_generation && !session?.is_fallback_generation && onRetry && (
        <div className="flex items-center justify-between bg-amber-950/40 border border-amber-600/50 px-3 py-1 rounded text-xs text-amber-200">
          <span>⚠️ {t('actions.truncated_warning')}</span>
          <button
            type="button"
            disabled={isRetryBusy}
            onClick={onRetry}
            className="px-2 py-0.5 rounded bg-amber-600/30 hover:bg-amber-600/50 text-amber-200 border border-amber-500/50 font-bold text-[11px] flex items-center gap-1 transition-colors"
          >
            <RefreshCw size={11} className={processing ? 'animate-spin' : ''} />
            <span>🔄 {t('common.retry')}</span>
          </button>
        </div>
      )}

      {indexedChoices.length >= 6 && (
        <div
          role="group"
          aria-label={t('lens.bar_label', 'Action Filters')}
          className="flex items-center gap-1 flex-wrap"
        >
          {useDialogueCategoryFilters && socialCategoryCounts && setActiveSocialCategory
            ? DIALOGUE_CATEGORY_TABS.map((catId) => {
                const count = socialCategoryCounts[catId] || 0;
                if (catId !== 'all' && count === 0) return null;
                const isActive = effectiveSocialCategory === catId;
                const meta = catId === 'all' ? null : getSocialCategoryMeta(catId);
                const chipLabel =
                  catId === 'all'
                    ? t('social.filter_all', 'All')
                    : t(meta.labelKey, meta.fallbackLabel);
                return (
                  <button
                    key={catId}
                    type="button"
                    data-social-category-filter={catId}
                    aria-pressed={isActive}
                    onClick={() => setActiveSocialCategory(catId)}
                    className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium border transition-colors ${
                      catId === 'all'
                        ? isActive
                          ? 'bg-fantasy-accent/20 border-fantasy-accent/70 text-fantasy-accent font-semibold'
                          : 'bg-black/35 border-fantasy-border/45 text-gray-300 hover:text-white hover:border-fantasy-accent/40'
                        : isActive
                          ? meta.filterActiveClass
                          : meta.filterIdleClass
                    }`}
                  >
                    {meta && <span aria-hidden="true" className="text-[11px] leading-none">{meta.icon}</span>}
                    <span>{chipLabel}</span>
                    <span className="text-[10px] font-mono opacity-80 tabular-nums">{count}</span>
                  </button>
                );
              })
            : ACTION_LENS_TABS.map((lensId) => {
                const count = lensCounts[lensId] || 0;
                if (lensId !== 'all' && count === 0) return null;
                const isActive = effectiveLens === lensId;
                const lensLabel =
                  lensId === 'all'
                    ? t('lens.all', 'All')
                    : lensId === 'quest'
                      ? t('lens.quest', 'Quest')
                      : lensId === 'social'
                        ? t('lens.social', 'Social')
                        : lensId === 'room'
                          ? t('lens.room', 'Room & Props')
                          : t('lens.travel', 'Travel');
                return (
                  <button
                    key={lensId}
                    type="button"
                    aria-pressed={isActive}
                    onClick={() => setActiveLens(lensId)}
                    className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium border transition-colors ${
                      isActive
                        ? 'bg-fantasy-accent/20 border-fantasy-accent/70 text-fantasy-accent font-semibold'
                        : 'bg-black/35 border-fantasy-border/45 text-gray-300 hover:text-white hover:border-fantasy-accent/40'
                    }`}
                  >
                    <span>{lensLabel}</span>
                    <span className="text-[10px] font-mono opacity-80 tabular-nums">{count}</span>
                  </button>
                );
              })}
        </div>
      )}

      <div className="hk-choice-grid max-h-[28dvh] sm:max-h-[32dvh] lg:max-h-[36dvh] overflow-y-auto custom-scrollbar pr-0.5">
        {visibleNonCombatChoices.map(({ choice, originalIndex }, visibleIdx) => {
          const pct = choice.success_pct !== undefined ? choice.success_pct : choice.chance;
          const mpCost = choice.mp_cost || 0;
          const questIcon = getChoiceQuestIcon(choice);
          const socialCategory =
            useDialogueCategoryFilters || choice?.social_category
              ? resolveChoiceSocialCategory(choice)
              : null;
          const socialMeta = getSocialCategoryMeta(socialCategory);
          const resonanceMeta = getDiscoveredResonanceMeta(choice?.discovered_resonance);
          const isQuestHighlighted = Boolean(questIcon && ['⭐', '🎯', '⚡'].includes(questIcon));
          const inDialogue = Boolean(
            useDialogueCategoryFilters ||
              session?.dialogue_partner ||
              (Array.isArray(session?.dialogue_partners) && session.dialogue_partners.length > 0)
          );
          const statMeta = getChoiceStatBadgeMeta(choice);
          const interactionMeta = getChoiceInteractionIcon(choice, { inDialogue, socialMeta });

          const questBadge = getChoiceQuestBadge(questIcon, t);
          const cleanDisplayLabel = cleanChoiceDisplayLabel(choice, questIcon);
          const isPending = isChoicePending(choice, originalIndex);

          const hotkeyKbd =
            visibleIdx < 9 ? (
              <kbd
                aria-hidden="true"
                className="hidden xl:inline-flex items-center justify-center min-w-[1.2rem] h-5 px-1 rounded bg-black/45 border border-fantasy-border/50 text-[10px] font-mono font-bold text-gray-400 group-hover:text-fantasy-accent group-hover:border-fantasy-accent/50 shrink-0"
              >
                {visibleIdx + 1}
              </kbd>
            ) : null;

          const leftIconRail = (
            <div className="flex flex-col items-center justify-center gap-0.5 shrink-0">
              <span
                data-interaction-icon="true"
                data-social-category-chip={interactionMeta.socialCategoryId || undefined}
                title={
                  interactionMeta.titleKey
                    ? t(interactionMeta.titleKey, interactionMeta.fallbackTitle)
                    : undefined
                }
                className={`w-7 h-7 rounded-lg border inline-flex items-center justify-center text-sm leading-none shrink-0 ${interactionMeta.chipClass}`}
              >
                <span aria-hidden="true">{interactionMeta.icon}</span>
              </span>
              {resonanceMeta && !isPending && (
                <span
                  data-discovered-resonance={resonanceMeta.key}
                  title={t(resonanceMeta.labelKey, resonanceMeta.fallbackLabel)}
                  aria-label={t(resonanceMeta.labelKey, resonanceMeta.fallbackLabel)}
                  className={`w-7 py-0.5 rounded border inline-flex items-center justify-center text-[10px] leading-none ${resonanceMeta.className}`}
                >
                  <span aria-hidden="true">{resonanceMeta.icon}</span>
                </span>
              )}
            </div>
          );

          const hasCheck = !statMeta.isFree;
          const hasOdds = Boolean(showPercentages && pct !== undefined && pct !== null && hasCheck);
          const hasMp = mpCost > 0;
          const oddsTheme = hasOdds ? getOddsCapsuleTheme(pct) : null;
          const capsuleOuterBorder = hasOdds
            ? oddsTheme.outerBorder
            : !hasCheck && hasMp
              ? 'border-blue-700/50'
              : isQuestHighlighted
                ? 'border-amber-400/55'
                : 'border-fantasy-accent/35';
          const capsuleClassName = `inline-flex flex-col items-stretch min-w-[3.75rem] rounded-lg border overflow-hidden shrink-0 font-mono leading-none ${capsuleOuterBorder}`;

          const capsuleInner = (
            <>
              {hasCheck && (
                <span
                  className={`flex items-center justify-center gap-1 px-1.5 py-[3px] text-[9.5px] md:text-[0.72rem] font-bold uppercase tracking-wider whitespace-nowrap ${
                    isQuestHighlighted
                      ? 'bg-amber-500/15 text-amber-200'
                      : 'bg-black/35 text-fantasy-accent'
                  }`}
                >
                  <span aria-hidden="true" className="text-xs leading-none">
                    {statMeta.emoji}
                  </span>
                  <span>{statMeta.stat}</span>
                </span>
              )}
              {(hasOdds || hasMp) && (
                <span
                  className={`flex items-center justify-center gap-1 px-1.5 py-[3px] text-[9.5px] md:text-[0.74rem] font-bold tabular-nums whitespace-nowrap ${
                    hasCheck ? 'border-t ' : ''
                  }${
                    hasOdds
                      ? oddsTheme.bottomBand
                      : 'bg-blue-950/65 text-blue-300 border-blue-800/45'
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
              )}
            </>
          );

          const rightStatus = isPending ? (
            <div className="flex items-center shrink-0 self-center">
              <span className="inline-flex items-center gap-1 text-[10px] font-mono font-bold text-amber-300 px-1.5 py-0.5 rounded bg-amber-500/20 border border-amber-500/40">
                <Loader2 size={11} className="animate-spin text-amber-300" />
                <span>{t('actions.resolving', 'Resolving...')}</span>
              </span>
            </div>
          ) : !hasCheck && !hasMp ? null : (
            <div className="flex items-center shrink-0 self-center">
              {hasOdds ? (
                <OddsBreakdownBadge
                  pct={pct}
                  oddsBreakdown={choice.odds_breakdown}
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

          return (
            <MotionButton
              key={originalIndex}
              data-social-category={socialCategory || undefined}
              onClick={() => {
                unlockAudio();
                playSfx('choiceClick');
                onAction({ choice_index: originalIndex, direct_choice: choice });
              }}
              disabled={isBusy}
              className={`group flex items-center justify-between gap-2 px-2.5 md:px-3 py-1.5 rounded-xl text-left transition-all disabled:opacity-50 ${
                isPending
                  ? 'bg-amber-950/70 border border-amber-400 ring-2 ring-amber-400 shadow-[0_0_15px_oklch(var(--accent)/0.35)] !opacity-100'
                  : isQuestHighlighted
                    ? 'bg-amber-500/15 border border-amber-400/65 hover:border-amber-300 hover:bg-amber-500/25 shadow-[0_0_12px_oklch(var(--accent)/0.16)]'
                    : socialMeta
                      ? `hk-choice-btn border ${socialMeta.borderClass} ${socialMeta.cardTintClass}`
                      : 'hk-choice-btn bg-gray-500/10 border border-fantasy-border/40 hover:border-fantasy-accent hover:bg-fantasy-accent/15'
              }`}
            >
              {questBadge ? (
                <>
                  <div className="flex-1 min-w-0 flex flex-col gap-1" data-quest-card-content="true">
                    <div className="flex items-center flex-wrap gap-1.5" data-quest-eyebrow="true">
                      {hotkeyKbd}
                      <span
                        title={questBadge.label}
                        className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[9.5px] md:text-[0.765rem] font-mono font-extrabold uppercase tracking-wider leading-snug border ${questBadge.className}`}
                      >
                        <span aria-hidden="true" className="text-xs leading-none">{questBadge.icon}</span>
                        <span className="leading-snug">{questBadge.label}</span>
                      </span>
                    </div>
                    <div className="flex items-center gap-2 min-w-0">
                      {leftIconRail}
                      <span
                        className={`flex-1 min-w-0 text-xs sm:text-[0.875rem] md:text-sm leading-snug ${
                          isQuestHighlighted
                            ? 'font-semibold text-amber-50 group-hover:text-white'
                            : 'font-medium text-gray-100 group-hover:text-white'
                        }`}
                      >
                        {cleanDisplayLabel}
                      </span>
                    </div>
                  </div>
                  {rightStatus}
                </>
              ) : (
                <>
                  <div className="flex items-center gap-1.5 shrink-0">
                    {hotkeyKbd}
                    {leftIconRail}
                  </div>
                  <span
                    className={`flex-1 min-w-0 text-xs sm:text-[0.875rem] md:text-sm leading-snug ${
                      isQuestHighlighted
                        ? 'font-semibold text-amber-50 group-hover:text-white'
                        : 'font-medium text-gray-100 group-hover:text-white'
                    }`}
                  >
                    {cleanDisplayLabel}
                  </span>
                  {rightStatus}
                </>
              )}
            </MotionButton>
          );
        })}

        {merchantAvailable && onOpenMerchant && (
          <button
            type="button"
            onClick={onOpenMerchant}
            disabled={isBusy}
            className="group flex items-center justify-between gap-1.5 md:gap-2.5 px-2.5 md:px-3 py-1 md:py-1.5 rounded-md md:rounded-lg text-left bg-emerald-950/30 border border-emerald-500/50 hover:border-amber-400 hover:bg-emerald-900/40 transition-all disabled:opacity-50"
          >
            <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/40 text-[9.5px] md:text-[0.765rem] font-mono font-bold uppercase tracking-wider text-amber-300 shrink-0">
              <span className="text-xs leading-none">🛍️</span>
              <span>{t('actions.shop')}</span>
            </span>
            <span className="flex-1 min-w-0 text-xs sm:text-[0.875rem] md:text-sm font-semibold text-emerald-100 group-hover:text-white leading-snug">
              {merchantActionLabel}
            </span>
            <span className="px-1.5 py-0.5 rounded bg-emerald-950/70 border border-emerald-600/40 font-mono font-semibold text-emerald-300 uppercase text-[9.5px] md:text-[0.765rem] shrink-0">
              {t('actions.browse')}
            </span>
          </button>
        )}

        {!merchantAvailable && merchantClosedVisible && (
          <div
            role="status"
            aria-disabled="true"
            title={merchantClosedMessage || t('actions.shop_closed_default')}
            className="flex items-center justify-between gap-1.5 md:gap-2.5 px-2.5 md:px-3 py-1 md:py-1.5 rounded-md md:rounded-lg text-left bg-zinc-950/60 border border-zinc-700/50 opacity-75 cursor-not-allowed select-none"
          >
            <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-zinc-800/80 border border-zinc-600/50 text-[9.5px] md:text-[0.765rem] font-mono font-bold uppercase tracking-wider text-zinc-300 shrink-0">
              <span className="text-xs leading-none">🔒</span>
              <span>{t('actions.shop_closed_badge')}</span>
            </span>
            <span className="flex-1 min-w-0 text-xs sm:text-[0.875rem] md:text-sm font-medium text-zinc-400 leading-snug truncate">
              {merchantClosedMessage || t('actions.shop_closed_default')}
            </span>
            <span className="px-1.5 py-0.5 rounded bg-zinc-900/90 border border-zinc-700/60 font-mono font-semibold text-zinc-400 uppercase text-[9.5px] md:text-[0.765rem] shrink-0">
              {t('actions.closed_tag')}
            </span>
          </div>
        )}
      </div>
    </div>
  );
}

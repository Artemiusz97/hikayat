import { useTranslation } from 'react-i18next';
import { Loader2, RefreshCw, Zap } from 'lucide-react';
import { MotionButton } from '../Common/MotionPrimitives';
import { playSfx, unlockAudio } from '../../utils/audioEngine';
import { ACTION_LENS_TABS, DIALOGUE_CATEGORY_TABS, resolveChoiceSocialCategory } from './actionLens';
import OddsBreakdownBadge from './OddsBreakdownBadge';
import {
  cleanChoiceDisplayLabel,
  getChoiceEmoji,
  getChoiceQuestBadge,
  getChoiceQuestIcon,
  getChoiceSkillEmoji,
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
          const skillEmoji = getChoiceSkillEmoji(choice);
          const choiceEmoji = getChoiceEmoji(choice);
          const socialCategory =
            useDialogueCategoryFilters || choice?.social_category
              ? resolveChoiceSocialCategory(choice)
              : null;
          const socialMeta = getSocialCategoryMeta(socialCategory);
          const resonanceMeta = getDiscoveredResonanceMeta(choice?.discovered_resonance);
          const isQuestHighlighted = Boolean(questIcon && ['⭐', '🎯', '⚡'].includes(questIcon));
          const rawStat = String(choice.stat || 'NONE').toUpperCase();
          const isFreeAction = rawStat === 'NONE' || rawStat === 'FREE' || !rawStat;

          const questBadge = getChoiceQuestBadge(questIcon, t);
          const cleanDisplayLabel = cleanChoiceDisplayLabel(choice, questIcon);
          const isPending = isChoicePending(choice, originalIndex);

          const leftBadges = (
            <div className="flex items-center flex-wrap gap-1 shrink-0">
              {visibleIdx < 9 && (
                <kbd
                  aria-hidden="true"
                  className="hidden xl:inline-flex items-center justify-center min-w-[1.2rem] h-5 px-1 rounded bg-black/45 border border-fantasy-border/50 text-[10px] font-mono font-bold text-gray-400 group-hover:text-fantasy-accent group-hover:border-fantasy-accent/50 shrink-0"
                >
                  {visibleIdx + 1}
                </kbd>
              )}
              {questBadge && (
                <span
                  title={questBadge.label}
                  className={`inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded text-[9.5px] md:text-[0.765rem] font-mono font-extrabold uppercase tracking-wider border ${questBadge.className}`}
                >
                  <span className="text-xs leading-none">{questBadge.icon}</span>
                  <span className="hidden 2xl:inline">{questBadge.label}</span>
                </span>
              )}
              {socialMeta && !questBadge && (
                <span
                  data-social-category-chip={socialMeta.id}
                  title={t(socialMeta.labelKey, socialMeta.fallbackLabel)}
                  className={`inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded text-[9.5px] md:text-[0.765rem] font-mono font-bold border ${socialMeta.chipClass}`}
                >
                  <span aria-hidden="true" className="text-xs leading-none">{socialMeta.icon}</span>
                  {!isFreeAction && <span>{rawStat}</span>}
                </span>
              )}
              {!socialMeta && (!questBadge || !isFreeAction || skillEmoji === '🚶') && (
                <span
                  className={`inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded text-[9.5px] md:text-[0.765rem] font-mono font-bold uppercase tracking-wider border ${
                    isQuestHighlighted
                      ? 'bg-amber-500/15 border-amber-500/40 text-amber-300'
                      : isFreeAction
                        ? 'bg-white/5 border-white/10 text-gray-300'
                        : 'bg-fantasy-accent/10 border-fantasy-accent/30 text-fantasy-accent'
                  }`}
                >
                  <span className="text-xs leading-none">{questBadge ? skillEmoji : choiceEmoji}</span>
                  {!isFreeAction && <span>{rawStat}</span>}
                </span>
              )}
              {socialMeta && questBadge && (!isFreeAction || skillEmoji === '🚶') && (
                <span
                  data-social-category-chip={socialMeta.id}
                  className={`inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded text-[9.5px] md:text-[0.765rem] font-mono font-bold uppercase tracking-wider border ${socialMeta.chipClass}`}
                >
                  <span className="text-xs leading-none">{skillEmoji}</span>
                  {!isFreeAction && <span>{rawStat}</span>}
                </span>
              )}
            </div>
          );

          const rightStatus = (
            <div className="flex items-center gap-1 shrink-0">
              {resonanceMeta && !isPending && (
                <span
                  data-discovered-resonance={resonanceMeta.key}
                  title={t(resonanceMeta.labelKey, resonanceMeta.fallbackLabel)}
                  aria-label={t(resonanceMeta.labelKey, resonanceMeta.fallbackLabel)}
                  className={`inline-flex items-center justify-center px-1 py-0.5 rounded border text-[11px] leading-none ${resonanceMeta.className}`}
                >
                  <span aria-hidden="true">{resonanceMeta.icon}</span>
                </span>
              )}
              {isPending && (
                <span className="inline-flex items-center gap-1 text-[10px] font-mono font-bold text-amber-300 px-1.5 py-0.5 rounded bg-amber-500/20 border border-amber-500/40">
                  <Loader2 size={11} className="animate-spin text-amber-300" />
                  <span>{t('actions.resolving', 'Resolving...')}</span>
                </span>
              )}
              {mpCost > 0 && !isPending && (
                <span className="text-blue-400 font-mono flex items-center gap-0.5 text-[10px] px-1.5 py-0.5 rounded bg-blue-950/50 border border-blue-800/40">
                  <Zap size={10} /> {mpCost}
                </span>
              )}
              {showPercentages && pct !== undefined && pct !== null && !isFreeAction && !isPending && (
                <OddsBreakdownBadge pct={pct} oddsBreakdown={choice.odds_breakdown} />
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
              className={`group flex ${
                questBadge ? 'flex-col items-stretch gap-1' : 'items-center justify-between gap-1.5 md:gap-2'
              } px-2.5 md:px-3 py-1.5 rounded-xl text-left transition-all disabled:opacity-50 ${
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
                  <div className="flex items-center justify-between gap-1.5">
                    {leftBadges}
                    {rightStatus}
                  </div>
                  <span
                    className={`w-full text-xs sm:text-[0.875rem] md:text-sm leading-snug ${
                      isQuestHighlighted
                        ? 'font-semibold text-amber-50 group-hover:text-white'
                        : 'font-medium text-gray-100 group-hover:text-white'
                    }`}
                  >
                    {cleanDisplayLabel}
                  </span>
                </>
              ) : (
                <>
                  {leftBadges}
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

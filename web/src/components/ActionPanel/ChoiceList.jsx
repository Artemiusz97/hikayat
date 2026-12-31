import { useTranslation } from 'react-i18next';
import { RefreshCw } from 'lucide-react';
import { playSfx, unlockAudio } from '../../utils/audioEngine';
import { ACTION_LENS_TABS, DIALOGUE_CATEGORY_TABS, resolveChoiceSocialCategory } from './actionLens';
import ActionChoiceCard from './ActionChoiceCard';
import {
  cleanChoiceDisplayLabel,
  extractChoiceMetadataChips,
  getChoiceInteractionIcon,
  getChoiceQuestBadge,
  getChoiceQuestIcon,
  getChoiceStatBadgeMeta,
  getDiscoveredResonanceMeta,
  getEdgeHintMeta,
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
  bountyBoardAvailable = false,
  bountyBoardLabel = '',
  bountyBoardEmoji = '📋',
  bountyBoardLockedReason = null,
  onOpenBountyBoard = null,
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
          const baseMetaChips = extractChoiceMetadataChips(choice);
          const rawEdgeHint = choice?.edge_hint || choice?.odds_breakdown?.edge_hint || '';
          const edgeHintMeta = !statMeta.isFree ? getEdgeHintMeta(rawEdgeHint, t) : null;
          const metaChips = edgeHintMeta
            ? [
                ...baseMetaChips,
                {
                  id: 'edge_hint',
                  icon: edgeHintMeta.icon,
                  label: edgeHintMeta.label,
                  titleKey: edgeHintMeta.tooltipKey,
                  fallbackTitle: edgeHintMeta.fallbackTooltip,
                  className: edgeHintMeta.className,
                },
              ]
            : baseMetaChips;
          const isPending = isChoicePending(choice, originalIndex);

          const secondaryRail =
            resonanceMeta && !isPending ? (
              <span
                data-discovered-resonance={resonanceMeta.key}
                title={t(resonanceMeta.labelKey, resonanceMeta.fallbackLabel)}
                aria-label={t(resonanceMeta.labelKey, resonanceMeta.fallbackLabel)}
                className={`w-7 py-0.5 rounded border inline-flex items-center justify-center text-[10px] leading-none ${resonanceMeta.className}`}
              >
                <span aria-hidden="true">{resonanceMeta.icon}</span>
              </span>
            ) : null;

          const questEyebrow = questBadge ? (
            <span
              title={questBadge.label}
              className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[9.5px] md:text-[0.765rem] font-mono font-extrabold uppercase tracking-wider leading-snug border ${questBadge.className}`}
            >
              <span aria-hidden="true" className="text-xs leading-none">{questBadge.icon}</span>
              <span className="leading-snug">{questBadge.label}</span>
            </span>
          ) : null;

          const cardClassName = isPending
            ? 'bg-amber-950/70 border border-amber-400 ring-2 ring-amber-400 shadow-[0_0_15px_oklch(var(--accent)/0.35)] !opacity-100'
            : isQuestHighlighted
              ? 'bg-amber-500/15 border border-amber-400/65 hover:border-amber-300 hover:bg-amber-500/25 shadow-[0_0_12px_oklch(var(--accent)/0.16)]'
              : socialMeta
                ? `hk-choice-btn border ${socialMeta.borderClass} ${socialMeta.cardTintClass}`
                : 'hk-choice-btn bg-gray-500/10 border border-fantasy-border/40 hover:border-fantasy-accent hover:bg-fantasy-accent/15';

          return (
            <ActionChoiceCard
              key={originalIndex}
              hotkey={visibleIdx < 9 ? visibleIdx + 1 : null}
              icon={interactionMeta.icon}
              iconChipClass={interactionMeta.chipClass}
              iconTitle={
                interactionMeta.titleKey
                  ? t(interactionMeta.titleKey, interactionMeta.fallbackTitle)
                  : undefined
              }
              iconDataAttrs={
                interactionMeta.socialCategoryId
                  ? { 'data-social-category-chip': interactionMeta.socialCategoryId }
                  : undefined
              }
              secondaryRail={secondaryRail}
              questEyebrow={questEyebrow}
              title={cleanDisplayLabel}
              titleClassName={
                isQuestHighlighted
                  ? 'font-semibold text-amber-50 group-hover:text-white'
                  : 'font-medium text-gray-100 group-hover:text-white'
              }
              subtitle={choice.description || choice.label_detail || ''}
              metadataChips={metaChips}
              statLabel={statMeta.stat}
              statEmoji={statMeta.emoji}
              hasCheck={!statMeta.isFree}
              pct={pct}
              oddsBreakdown={choice.odds_breakdown}
              showPercentages={showPercentages}
              mpCost={mpCost}
              isPending={isPending}
              disabled={isBusy}
              dataSocialCategory={socialCategory || undefined}
              onClick={() => {
                unlockAudio();
                playSfx('choiceClick');
                onAction({ choice_index: originalIndex, direct_choice: choice });
              }}
              className={cardClassName}
            />
          );
        })}

        {merchantAvailable && onOpenMerchant && (
          <button
            type="button"
            onClick={onOpenMerchant}
            disabled={isBusy}
            className="group flex items-center justify-between gap-1.5 md:gap-2.5 px-2.5 md:px-3 py-1 md:py-1.5 rounded-md md:rounded-lg text-left bg-emerald-950/30 border border-emerald-500/50 hover:border-amber-400 hover:bg-emerald-900/40 transition-all disabled:opacity-50"
          >
            <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/40 text-[11px] md:text-[0.765rem] font-mono font-bold uppercase tracking-wider text-amber-300 shrink-0">
              <span className="text-xs leading-none">🛍️</span>
              <span>{t('actions.shop')}</span>
            </span>
            <span className="flex-1 min-w-0 text-xs sm:text-[0.875rem] md:text-sm font-semibold text-emerald-100 group-hover:text-white leading-snug">
              {merchantActionLabel}
            </span>
            <span className="px-1.5 py-0.5 rounded bg-emerald-950/70 border border-emerald-600/40 font-mono font-semibold text-emerald-300 uppercase text-[11px] md:text-[0.765rem] shrink-0">
              {t('actions.browse')}
            </span>
          </button>
        )}

        {!merchantAvailable && merchantClosedVisible && (
          <button
            type="button"
            onClick={onOpenMerchant}
            disabled={isBusy || !onOpenMerchant}
            title={merchantClosedMessage || t('actions.shop_closed_default')}
            className="group flex items-center justify-between gap-1.5 md:gap-2.5 px-2.5 md:px-3 py-1 md:py-1.5 rounded-md md:rounded-lg text-left bg-zinc-950/60 border border-zinc-700/50 hover:border-zinc-500/70 hover:bg-zinc-900/70 transition-all cursor-pointer disabled:opacity-50"
          >
            <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-zinc-800/80 border border-zinc-600/50 text-[11px] md:text-[0.765rem] font-mono font-bold uppercase tracking-wider text-zinc-300 shrink-0">
              <span className="text-xs leading-none">🔒</span>
              <span>{t('actions.shop_closed_badge')}</span>
            </span>
            <span className="flex-1 min-w-0 text-xs sm:text-[0.875rem] md:text-sm font-medium text-zinc-300 group-hover:text-zinc-100 leading-snug break-words">
              {merchantClosedMessage || t('actions.shop_closed_default')}
            </span>
            <span className="px-1.5 py-0.5 rounded bg-zinc-900/90 border border-zinc-700/60 font-mono font-semibold text-zinc-300 uppercase text-[11px] md:text-[0.765rem] shrink-0">
              {t('actions.closed_tag')}
            </span>
          </button>
        )}

        {bountyBoardAvailable && onOpenBountyBoard && (
          <button
            type="button"
            onClick={() => onOpenBountyBoard(null)}
            disabled={isBusy}
            data-testid="open-bounty-board-btn"
            className={`group flex items-center justify-between gap-1.5 md:gap-2.5 px-2.5 md:px-3 py-1 md:py-1.5 rounded-md md:rounded-lg text-left transition-all disabled:opacity-50 ${
              bountyBoardLockedReason === 'prologue'
                ? 'bg-zinc-950/60 border border-zinc-700/50 hover:border-amber-500/60'
                : 'bg-amber-950/30 border border-amber-500/50 hover:border-amber-300 hover:bg-amber-900/40'
            }`}
          >
            <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-amber-500/15 border border-amber-500/40 text-[11px] md:text-[0.765rem] font-mono font-bold uppercase tracking-wider text-amber-200 shrink-0">
              <span aria-hidden="true" className="text-xs leading-none">
                {bountyBoardLockedReason === 'prologue' ? '🔒' : bountyBoardEmoji}
              </span>
              <span>{t('quests.notice_board_badge', 'Board')}</span>
            </span>
            <span className="flex-1 min-w-0 text-xs sm:text-[0.875rem] md:text-sm font-semibold text-amber-100 group-hover:text-white leading-snug">
              {bountyBoardLabel || t('quests.notice_board', 'Notice Board')}
            </span>
            <span className="px-1.5 py-0.5 rounded bg-amber-950/70 border border-amber-600/40 font-mono font-semibold text-amber-200 uppercase text-[11px] md:text-[0.765rem] shrink-0">
              {bountyBoardLockedReason === 'prologue'
                ? t('actions.locked_tag', 'Locked')
                : t('actions.browse')}
            </span>
          </button>
        )}
      </div>
    </div>
  );
}

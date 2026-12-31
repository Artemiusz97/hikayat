import { useEffect, useMemo, useState } from 'react';
import { Feather, Sparkles, Square } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { useStreamingSelector } from '../../context/StreamingContext';
import { useOptionalUiPreferences } from '../../theme/UiPreferencesProvider';
import { selectLoadingInterludes } from '../../utils/loadingInterludes';
import { MotionButton } from '../Common/MotionPrimitives';
import CheckBreakdownPopover from './CheckBreakdownPopover';
import { formatNarrative, getOutcomeTierTheme } from './HistoryCard';

/**
 * Isolated live-streaming & resolving banner subscribing directly to `StreamingContext`
 * via `useSyncExternalStore` so 25ms `STREAM_CHUNK` ticks never re-render `StoryFeed` or `GameView`.
 */
const LiveStreamingSection = ({
  processing = false,
  pendingAction = null,
  cancellingTurn = false,
  onCancelTurn = null,
  currentSceneId = null,
  showPercentages = true,
  interludeContext = null,
  scrollContainerRef = null,
  shouldStickToBottomRef = null,
  isStreaming: isStreamingProp = undefined,
  isThinking: isThinkingProp = undefined,
  streamingNarrative: streamingNarrativeProp = undefined,
  streamingState: streamingStateProp = undefined,
}) => {
  const { t } = useTranslation();
  const uiPrefs = useOptionalUiPreferences();
  const reducedEffects = Boolean(uiPrefs?.reducedEffects);

  const storeIsStreaming = useStreamingSelector((s) => s.isStreaming);
  const storeIsThinking = useStreamingSelector((s) => s.isThinking);
  const storeStreamingNarrative = useStreamingSelector((s) => s.streamingNarrative);
  const storeStreamingState = useStreamingSelector((s) => s.streamingState);

  const isStreaming =
    isStreamingProp !== undefined ? Boolean(isStreamingProp) : storeIsStreaming;
  const isThinking =
    isThinkingProp !== undefined ? Boolean(isThinkingProp) : storeIsThinking;
  const streamingNarrative =
    streamingNarrativeProp !== undefined
      ? streamingNarrativeProp
      : storeStreamingNarrative;
  const streamingState =
    streamingStateProp !== undefined ? streamingStateProp : storeStreamingState;

  const interludes = useMemo(
    () => selectLoadingInterludes(interludeContext, t),
    [interludeContext, t]
  );
  const [interludeIdx, setInterludeIdx] = useState(0);

  useEffect(() => {
    setInterludeIdx(0);
    if (!processing || isStreaming || interludes.length <= 1) return undefined;
    const id = setInterval(() => {
      setInterludeIdx((prev) => (prev + 1) % interludes.length);
    }, 5500);
    return () => clearInterval(id);
  }, [processing, isStreaming, pendingAction, interludes.length]);

  const activeInterlude = interludes[interludeIdx % Math.max(1, interludes.length)] || '';

  // Follow live streamed prose chunks unless the user scrolled up to re-read earlier turns
  useEffect(() => {
    if (
      isStreaming &&
      shouldStickToBottomRef?.current &&
      scrollContainerRef?.current
    ) {
      scrollContainerRef.current.scrollTop =
        scrollContainerRef.current.scrollHeight;
    }
  }, [
    isStreaming,
    streamingNarrative,
    streamingState?.outcomeText,
    streamingState?.nextText,
    scrollContainerRef,
    shouldStickToBottomRef,
  ]);

  if (!isStreaming && !processing) {
    return null;
  }

  const streamAction = streamingState?.action || null;
  const streamOutcomeText = streamingState?.outcomeText || '';
  const streamNextText = streamingState?.nextText || '';
  const streamTheme = getOutcomeTierTheme(
    streamAction?.tier || streamAction?.check?.tier,
    streamAction?.check?.tier_label || streamAction?.tier_label,
    streamAction?.stat
  );
  const streamStat = streamAction?.stat;
  const streamStatPrefix =
    streamStat && streamStat !== 'NONE' && streamStat !== 'FREE'
      ? `${streamStat} • `
      : '';
  const streamTierLabel = (
    streamAction?.check?.tier_label ||
    streamAction?.tier_label ||
    streamTheme.defaultLabel
  ).toUpperCase();
  const streamChance =
    streamAction?.check?.chance ?? streamAction?.rate ?? null;
  const streamChanceSuffix =
    showPercentages &&
    streamChance !== null &&
    streamChance !== undefined &&
    streamStat !== 'NONE' &&
    streamStat !== 'FREE'
      ? ` (${Math.round(Number(streamChance))}%)`
      : '';
  const streamBreakdown =
    streamAction?.check_breakdown || streamAction?.check?.breakdown || null;

  return (
    <>
      {/* Turn Processing Banner */}
      {processing && !isStreaming && (
        <div className="mb-6 md:mb-8 animate-fadeIn">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-2.5 pt-2 border-t border-fantasy-border/30">
            <div className="flex items-center gap-2 min-w-0 text-xs text-amber-300 font-medium">
              <span className="text-fantasy-accent not-italic font-mono text-[11px]">
                ▸
              </span>
              <span className="truncate">
                {pendingAction?.label ||
                  pendingAction?.direct_choice?.label ||
                  pendingAction?.direct_choice?.text ||
                  pendingAction?.custom_action_text ||
                  t('feed.resolving_action', 'Resolving Action...')}
              </span>
              <span
                className={`hk-chip font-mono ${
                  isThinking
                    ? `text-violet-300 bg-violet-500/15 ${reducedEffects ? '' : 'animate-pulse'}`
                    : 'text-amber-300 bg-amber-500/15'
                }`}
              >
                <Sparkles size={10} className={reducedEffects ? '' : 'animate-spin'} />
                {isThinking
                  ? t('feed.thinking', 'Thinking...')
                  : t('feed.resolving', 'Resolving')}
              </span>
            </div>
            {onCancelTurn &&
              currentSceneId !== 'embarking' &&
              !pendingAction?.isSyncTurnZeroRetry && (
                <MotionButton
                  onClick={onCancelTurn}
                  disabled={cancellingTurn}
                  className="hk-chip bg-red-500/20 hover:bg-red-500/30 text-red-200 font-mono uppercase tracking-wider shrink-0 cursor-pointer disabled:opacity-50"
                  title={t('feed.cancel_turn', 'Stop')}
                >
                  <Square size={9} className="fill-current" />
                  <span>
                    {cancellingTurn
                      ? t('feed.cancelling_turn', 'Stopping...')
                      : t('feed.cancel_turn', 'Stop')}
                  </span>
                </MotionButton>
              )}
          </div>
          <div className="border-l-2 border-amber-500/60 pl-4 py-2.5 flex items-center gap-3 text-sm text-amber-200/90">
            <div className={`w-4 h-4 border-2 border-amber-400 border-t-transparent rounded-full shrink-0 ${reducedEffects ? '' : 'animate-spin'}`} />
            <div className="flex flex-col">
              <span className="font-semibold text-xs tracking-wider uppercase text-amber-300">
                {isThinking
                  ? t(
                      'feed.chronicler_thinking',
                      'The Chronicler is thinking through your move...'
                    )
                  : t(
                      'feed.chronicler_resolving',
                      'The Chronicler is resolving your choice...'
                    )}
              </span>
              <span
                data-testid="ttft-interlude-quip"
                className="text-[11px] text-gray-300 mt-0.5 leading-snug italic"
              >
                {activeInterlude}
              </span>
            </div>
          </div>
        </div>
      )}

      {/* Real-Time Streaming Turn */}
      {isStreaming && (
        <div className="mb-6 md:mb-8 animate-fadeIn">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-2.5 pt-2 border-t border-fantasy-border/30">
            <div className="flex items-center gap-2 min-w-0 text-xs text-gray-400 italic">
              <span className="text-fantasy-accent not-italic font-mono text-[11px]">
                ▸
              </span>
              <span className="truncate">
                {streamAction?.label ||
                  t('feed.resolving_action', 'Resolving Action...')}
              </span>
              <span
                className={`hk-chip font-mono not-italic ${
                  isThinking
                    ? `text-violet-300 bg-violet-500/15 ${reducedEffects ? '' : 'animate-pulse'}`
                    : 'text-amber-300 bg-amber-500/15'
                }`}
              >
                <Feather size={10} className={reducedEffects ? '' : 'animate-bounce'} />
                {isThinking
                  ? t('feed.thinking', 'Thinking...')
                  : t('feed.live', 'Live')}
              </span>
            </div>

            <div className="flex items-center gap-2 shrink-0">
              {streamAction &&
                (streamTheme.key === 'free' ? (
                  <span
                    className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full border text-[11px] font-mono font-bold uppercase tracking-wider shrink-0 ${streamTheme.badgeClass}`}
                  >
                    <span>{streamTheme.icon}</span>
                    <span>
                      {streamStatPrefix}
                      {streamTierLabel}
                      {streamChanceSuffix}
                    </span>
                  </span>
                ) : (
                  <CheckBreakdownPopover
                    breakdown={streamBreakdown}
                    legacyCheck={{
                      stat: streamStat,
                      chance: streamChance,
                      tier: streamAction?.tier || streamAction?.check?.tier || streamTheme.key,
                      tier_label: streamTierLabel,
                      requirement: streamAction?.requirement ?? streamAction?.check?.requirement,
                      roll: streamAction?.roll ?? streamAction?.check?.roll,
                    }}
                    theme={streamTheme}
                    showPercentages={showPercentages}
                    shouldAnimateSweep={false}
                    badgeContent={
                      <>
                        <span>{streamTheme.icon}</span>
                        <span>
                          {streamStatPrefix}
                          {streamTierLabel}
                          {streamChanceSuffix}
                        </span>
                      </>
                    }
                  />
                ))}
              {onCancelTurn &&
                currentSceneId !== 'embarking' &&
                !pendingAction?.isSyncTurnZeroRetry && (
                  <MotionButton
                    onClick={onCancelTurn}
                    disabled={cancellingTurn}
                    className="hk-chip bg-red-500/20 hover:bg-red-500/30 text-red-200 font-mono uppercase tracking-wider cursor-pointer disabled:opacity-50"
                    title={t('feed.cancel_turn', 'Stop')}
                  >
                    <Square size={9} className="fill-current" />
                    <span>
                      {cancellingTurn
                        ? t('feed.cancelling_turn', 'Stopping...')
                        : t('feed.cancel_turn', 'Stop')}
                    </span>
                  </MotionButton>
                )}
            </div>
          </div>

          {streamOutcomeText || streamNextText || streamingNarrative ? (
            <div>
              {(streamOutcomeText ||
                (!streamNextText && streamingNarrative)) && (
                <div
                  className={`border-l-2 ${streamTheme.accentBorderClass} pl-3.5 md:pl-4 py-0.5 font-serif text-[14px] sm:text-[0.96875rem] md:text-[1.0625rem] leading-[1.75] tracking-wide ${streamTheme.textClass}`}
                >
                  {formatNarrative(
                    streamOutcomeText || streamingNarrative
                  )}
                  {!streamNextText && (
                    <span className="inline-block w-2 h-4 ml-1 bg-fantasy-accent animate-pulse align-middle" />
                  )}
                </div>
              )}

              {streamNextText && (
                <div className="mt-4 md:mt-5 text-gray-100 font-serif text-[14px] sm:text-[0.96875rem] md:text-[1.0625rem] leading-[1.75] tracking-wide">
                  {formatNarrative(streamNextText)}
                  <span className="inline-block w-2 h-4 ml-1 bg-fantasy-accent animate-pulse align-middle" />
                </div>
              )}
            </div>
          ) : (
            <div
              className={`border-l-2 ${streamTheme.accentBorderClass} pl-4 py-2 flex items-center gap-2 text-sm italic ${
                isThinking ? 'text-violet-300' : 'text-gray-400'
              }`}
            >
              <Sparkles
                size={14}
                className={`${
                  isThinking ? 'text-violet-400' : 'text-amber-400'
                } animate-spin`}
              />
              <span>
                {isThinking
                  ? t(
                      'feed.chronicler_thinking',
                      'The Chronicler is thinking through your move...'
                    )
                  : t(
                      'feed.chronicler_weaving',
                      'The Chronicler is weaving your fate...'
                    )}
              </span>
            </div>
          )}
        </div>
      )}
    </>
  );
};

export default LiveStreamingSection;

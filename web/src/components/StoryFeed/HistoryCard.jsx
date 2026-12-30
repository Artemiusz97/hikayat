import { Fragment } from 'react';
import { useTranslation } from 'react-i18next';
import { PlayCircle, Square, Volume2 } from 'lucide-react';
import SceneImageCard from './SceneImageCard';
import ChapterDividerBanner from './ChapterDividerBanner';
import CheckBreakdownPopover from './CheckBreakdownPopover';
import EntityQuickPeekPopover from './EntityQuickPeekPopover';
import { splitHighlightedSegments, tokenizeProseParagraph } from '../../utils/proseEntityLinker';
import { extractSpeakableTurnText } from '../../utils/speechNarrator';

export const renderHighlightedText = (text, highlightQuery = '') => {
  const str = String(text ?? '');
  if (!str || !String(highlightQuery || '').trim()) {
    return str;
  }
  const segments = splitHighlightedSegments(str, highlightQuery);
  return segments.map((seg, idx) =>
    seg.matched ? (
      <mark key={idx} className="bg-fantasy-accent/35 text-amber-100 rounded px-0.5">
        {seg.text}
      </mark>
    ) : (
      <Fragment key={idx}>{seg.text}</Fragment>
    )
  );
};

export const PronounTooltip = ({ charName, charRole, children, entity = null, onEntityJump = null }) => {
  const resolvedEntity = entity || {
    type: 'npc',
    name: charName,
    key: String(charName || '').toLowerCase(),
    presence: 'elsewhere',
    subtitle: charRole || '',
    snippet: '',
  };
  return (
    <EntityQuickPeekPopover
      entity={resolvedEntity}
      isRefPronoun
      refRole={charRole}
      onEntityJump={onEntityJump}
    >
      {children}
    </EntityQuickPeekPopover>
  );
};

export const parseNarrativeWithPronounRefs = (paragraph, options = {}) => {
  if (!paragraph || typeof paragraph !== 'string') {
    return paragraph;
  }

  const {
    entityIndex = null,
    proseEntityLinks = true,
    onEntityJump = null,
    highlightQuery = '',
  } = options || {};

  const hasRef = paragraph.includes('<ref');
  const hasAutoIndex = Boolean(proseEntityLinks && entityIndex?.matcherRegex);
  const hasHighlight = Boolean(String(highlightQuery || '').trim());

  if (!hasRef && !hasAutoIndex && !hasHighlight) {
    return paragraph;
  }

  const tokens = tokenizeProseParagraph(paragraph, entityIndex, {
    enabled: Boolean(proseEntityLinks),
  });

  if (tokens.length === 1 && tokens[0].type === 'text' && !hasHighlight) {
    return paragraph;
  }

  return tokens.map((tok, idx) => {
    if (tok.type === 'ref') {
      return (
        <EntityQuickPeekPopover
          key={`ref-${idx}-${tok.charName}`}
          entity={tok.entity}
          isRefPronoun
          refRole={tok.charRole}
          onEntityJump={onEntityJump}
        >
          {renderHighlightedText(tok.text, highlightQuery)}
        </EntityQuickPeekPopover>
      );
    }
    if (tok.type === 'entity') {
      return (
        <EntityQuickPeekPopover
          key={`ent-${idx}-${tok.entity?.key || tok.text}`}
          entity={tok.entity}
          isRefPronoun={false}
          onEntityJump={onEntityJump}
        >
          {renderHighlightedText(tok.text, highlightQuery)}
        </EntityQuickPeekPopover>
      );
    }
    return (
      <Fragment key={`txt-${idx}`}>
        {renderHighlightedText(tok.text, highlightQuery)}
      </Fragment>
    );
  });
};

const LEGACY_BANNER_RE = /^([^\w\n]{0,6})\*\*\[([^\]]+)\]\*\*:\s*([\s\S]*)$/;

const cleanLegacyInlineMarkup = (s) =>
  String(s || '')
    .replace(/\*\*([^*]+)\*\*/g, '$1')
    .replace(/`([^`]+)`/g, '$1');

export const formatNarrative = (text, options = {}) => {
  if (!text) return null;
  return text.split('\n').map((para, idx) => {
    const trimmed = para.trim();
    if (!trimmed) return null;
    const bannerMatch = trimmed.match(LEGACY_BANNER_RE);
    if (bannerMatch) {
      return (
        <div
          key={`legacy-notice-${idx}`}
          className="mt-3 mb-2 last:mb-0 rounded-xl border border-amber-400/30 bg-amber-500/10 px-3 py-2 text-xs sm:text-sm font-sans text-amber-100/95 leading-relaxed"
        >
          <div className="flex flex-wrap items-baseline gap-x-1.5 gap-y-0.5">
            {bannerMatch[1]?.trim() && (
              <span aria-hidden="true" className="shrink-0">
                {bannerMatch[1].trim()}
              </span>
            )}
            <span className="font-semibold uppercase tracking-wide text-amber-200 text-[11px]">
              {bannerMatch[2]}
            </span>
          </div>
          {bannerMatch[3] && (
            <p className="mt-0.5 text-gray-100/90 leading-relaxed">
              {cleanLegacyInlineMarkup(bannerMatch[3]).replace(/\*([^*]+)\*/g, '$1')}
            </p>
          )}
        </div>
      );
    }
    return (
      <p key={idx} className="mb-2.5 last:mb-0 leading-relaxed">
        {parseNarrativeWithPronounRefs(para, options)}
      </p>
    );
  });
};

/**
 * Computes visual styling for skill check outcomes:
 * - Critical Success: bright green
 * - Success: dark green
 * - Pyrrhic / Partial Success: amber
 * - Failure: dark red
 * - Critical Failure: bright red
 * - Free Action (NONE/FREE): neutral warm stone
 */
export const getOutcomeTierTheme = (rawTier, rawTierLabel, rawStat) => {
  const stat = String(rawStat || '').toUpperCase();
  const combined = `${rawTier || ''} ${rawTierLabel || ''}`.toLowerCase();

  const isFree =
    (stat === 'NONE' || stat === 'FREE') &&
    !combined.includes('fail') &&
    !combined.includes('partial') &&
    !combined.includes('pyrrhic');
  const isCritSuccess = combined.includes('crit') && (combined.includes('success') || combined.includes('pass'));
  const isCritFail = combined.includes('crit') && combined.includes('fail');
  const isFail = !isCritFail && combined.includes('fail');
  const isPyrrhic = !isCritSuccess && !isCritFail && !isFail && (combined.includes('partial') || combined.includes('pyrrhic'));
  const isSuccess = !isCritSuccess && !isFail && !isPyrrhic && (combined.includes('success') || combined.includes('pass') || !combined.trim());

  if (isFree) {
    return {
      key: 'free',
      badgeClass: 'bg-neutral-900/80 text-stone-300 border-stone-600/50',
      textClass: 'text-stone-300',
      accentBorderClass: 'border-stone-600/50',
      icon: '✨',
      defaultLabel: 'FREE ACTION',
    };
  }
  if (isCritSuccess) {
    return {
      key: 'crit_success',
      badgeClass: 'bg-green-950/85 text-green-300 border-green-400/60 shadow-[0_0_8px_rgba(74,222,128,0.18)]',
      textClass: 'hk-outcome-crit-success',
      accentBorderClass: 'border-green-400/60',
      icon: '🎲',
      defaultLabel: 'CRITICAL SUCCESS',
    };
  }
  if (isCritFail) {
    return {
      key: 'crit_fail',
      badgeClass: 'bg-red-950/90 text-red-300 border-red-500/70 shadow-[0_0_8px_rgba(248,113,113,0.2)]',
      textClass: 'hk-outcome-crit-fail',
      accentBorderClass: 'border-red-500/70',
      icon: '🎲',
      defaultLabel: 'CRITICAL FAILURE',
    };
  }
  if (isFail) {
    return {
      key: 'fail',
      badgeClass: 'bg-red-950/85 text-red-200 border-red-700/70',
      textClass: 'hk-outcome-fail',
      accentBorderClass: 'border-red-900/70',
      icon: '🎲',
      defaultLabel: 'FAILURE',
    };
  }
  if (isPyrrhic) {
    return {
      key: 'partial_success',
      badgeClass: 'bg-amber-950/85 text-amber-200 border-amber-500/60 shadow-[0_0_8px_rgba(245,158,11,0.16)]',
      textClass: 'hk-outcome-partial-success',
      accentBorderClass: 'border-amber-500/60',
      icon: '🎲',
      defaultLabel: 'PYRRHIC SUCCESS',
    };
  }
  // Standard Success -> Dark green
  return {
    key: 'success',
    badgeClass: 'bg-emerald-950/85 text-emerald-200 border-emerald-700/70',
    textClass: 'hk-outcome-success',
    accentBorderClass: 'border-emerald-700/60',
    icon: '🎲',
    defaultLabel: isSuccess ? 'SUCCESS' : 'RESOLVED',
  };
};

const HistoryCard = ({
  entry,
  prevSceneTitle = '',
  sceneImageUrl = null,
  isLatest = false,
  imageGenMode = 1,
  onRerollImage = null,
  isRerollingImage = false,
  showPercentages = true,
  rollRevealAnimation = true,
  animateRollReveal = false,
  entityIndex = null,
  proseEntityLinks = true,
  onEntityJump = null,
  highlightQuery = '',
  speechSupported = false,
  isSpeakingThisTurn = false,
  onToggleReadAloud = null,
  onPlayAllFromHere = null,
}) => {
  const { t } = useTranslation();
  if (!entry) return null;

  const canSpeak = Boolean(
    speechSupported && onToggleReadAloud && extractSpeakableTurnText(entry)
  );
  const readAloudControls = canSpeak ? (
    <div className="inline-flex items-center gap-1 shrink-0">
      <button
        type="button"
        onClick={onToggleReadAloud}
        aria-label={
          isSpeakingThisTurn
            ? t('tts.stop_turn', 'Stop Reading')
            : t('tts.read_turn', 'Read Aloud')
        }
        aria-pressed={isSpeakingThisTurn}
        title={
          isSpeakingThisTurn
            ? t('tts.stop_turn', 'Stop Reading')
            : t('tts.read_turn', 'Read Aloud')
        }
        className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full border text-[10px] font-semibold transition-colors cursor-pointer shrink-0 ${
          isSpeakingThisTurn
            ? 'bg-fantasy-accent/25 text-fantasy-accent border-fantasy-accent/60'
            : 'bg-white/5 text-gray-300 border-white/10 hover:text-fantasy-accent hover:border-fantasy-accent/40'
        }`}
      >
        {isSpeakingThisTurn ? (
          <Square size={10} className="fill-current" />
        ) : (
          <Volume2 size={11} />
        )}
        <span className="hidden sm:inline">
          {isSpeakingThisTurn
            ? t('tts.stop_short', 'Stop')
            : t('tts.listen_short', 'Listen')}
        </span>
      </button>
      {onPlayAllFromHere && (
        <button
          type="button"
          onClick={onPlayAllFromHere}
          aria-label={t('tts.play_from_here', 'Play All from Here')}
          title={t('tts.play_from_here', 'Play All from Here')}
          className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full border border-white/10 bg-white/5 text-[10px] font-semibold text-gray-300 hover:text-fantasy-accent hover:border-fantasy-accent/40 transition-colors cursor-pointer shrink-0"
        >
          <PlayCircle size={10} />
          <span className="hidden md:inline">
            {t('tts.play_from_here_short', 'Play All')}
          </span>
        </button>
      )}
    </div>
  ) : null;

  const narrativeOptions = {
    entityIndex,
    proseEntityLinks,
    onEntityJump,
    highlightQuery,
  };

  if (typeof entry === 'string') {
    return (
      <div className="mb-5 text-gray-100 font-serif text-[13.5px] sm:text-sm md:text-lg tracking-wide">
        {readAloudControls && (
          <div className="flex justify-end mb-1.5">{readAloudControls}</div>
        )}
        {formatNarrative(entry, narrativeOptions)}
      </div>
    );
  }

  const renderStoryFeedBanners = (banners) => {
    if (!Array.isArray(banners) || banners.length === 0) return null;
    const concludedFallouts = new Set(
      banners
        .filter(
          (b) =>
            b &&
            (b.kind === 'chapter_concluded' || b.kind === 'prologue_concluded') &&
            b.fallout_summary
        )
        .map((b) => String(b.fallout_summary).trim())
    );
    return (
      <div className="mt-3 space-y-2">
        {banners.map((banner, bIdx) => {
          if (!banner || typeof banner !== 'object' || !banner.kind) return null;
          const dupFallout =
            banner.kind === 'chapter_opened' &&
            Boolean(banner.fallout_summary) &&
            concludedFallouts.has(String(banner.fallout_summary).trim());
          return (
            <ChapterDividerBanner
              key={`${banner.kind}-${banner.chapter ?? 'x'}-${bIdx}`}
              banner={banner}
              suppressFallout={dupFallout}
            />
          );
        })}
      </div>
    );
  };

  // Opening or pure scene block
  if (entry.type === 'scene') {
    const sceneText = entry.next_narrative || entry.narrative || '';
    const title = entry.scene_title || '';
    const showTitle = Boolean(title && title !== prevSceneTitle);
    const sceneBanners = Array.isArray(entry?.story_feed_banners) ? entry.story_feed_banners : [];
    return (
      <div className="mb-6">
        {(showTitle || readAloudControls) && (
          <div
            className={`flex items-center gap-2 ${
              showTitle ? 'hk-scene-title mb-3 pb-1.5 justify-between' : 'mb-2 justify-end'
            }`}
          >
            {showTitle && (
              <h2 className="font-rpg text-xl md:text-2xl text-fantasy-accent min-w-0">
                {renderHighlightedText(title, highlightQuery)}
              </h2>
            )}
            {readAloudControls}
          </div>
        )}
        <SceneImageCard
          imageUrl={sceneImageUrl}
          title={title}
          isLatest={isLatest}
          imageGenMode={imageGenMode}
          onReroll={onRerollImage}
          isRerolling={isRerollingImage}
        />
        <div className="text-gray-100 font-serif text-[13.5px] sm:text-sm md:text-lg tracking-wide">
          {formatNarrative(sceneText, narrativeOptions)}
        </div>
        {renderStoryFeedBanners(sceneBanners)}
      </div>
    );
  }

  let outcome = entry.outcome;
  if (typeof outcome === 'string') {
    outcome = { narrative: outcome };
  }

  const rawCheck = entry?.check || outcome?.check || outcome?.skill_check || {};
  const checkBreakdown =
    entry?.check_breakdown ||
    rawCheck?.breakdown ||
    outcome?.check_breakdown ||
    null;
  const checkTier = entry?.tier || entry?.check_tier || outcome?.check_tier || rawCheck.check_tier || rawCheck.tier || null;
  const tierLabel =
    entry?.tier_label ||
    outcome?.tier_label ||
    rawCheck.tier_label ||
    (checkTier === 'partial_success' ? null : checkTier) ||
    null;
  const checkChance = entry?.chance ?? outcome?.chance ?? rawCheck.chance ?? rawCheck.success_pct ?? null;
  const checkStat = entry?.stat || outcome?.stat || rawCheck.stat || null;
  const checkReq = entry?.requirement ?? outcome?.requirement ?? rawCheck.requirement ?? null;
  const checkRoll = entry?.roll ?? outcome?.roll ?? rawCheck.roll ?? null;
  const actionLabel = entry?.label || entry?.summary || null;

  const outcomeNarrative = (
    entry?.outcome_narrative ||
    outcome?.outcome_narrative ||
    (!entry?.next_narrative ? (outcome?.narrative || entry?.narrative || '') : '')
  ).trim();

  const nextNarrative = (
    entry?.next_narrative ||
    outcome?.next_narrative ||
    ''
  ).trim();

  const hasDistinctNextNarrative = Boolean(nextNarrative && nextNarrative !== outcomeNarrative);
  const entrySceneTitle = (entry?.scene_title || outcome?.scene_title || '').trim();
  const showSceneTitle = Boolean(entrySceneTitle && entrySceneTitle !== prevSceneTitle);

  const theme = getOutcomeTierTheme(checkTier, tierLabel, checkStat);
  const displayStatPrefix = checkStat && checkStat !== 'NONE' && checkStat !== 'FREE' ? `${checkStat} • ` : '';
  const getLocalizedTierText = () => {
    if (tierLabel) return tierLabel;
    switch (theme.key) {
      case 'free':
        return t('combat.free_action', theme.defaultLabel);
      case 'crit_success':
        return t('combat.critical_success', theme.defaultLabel);
      case 'crit_fail':
        return t('combat.critical_failure', theme.defaultLabel);
      case 'fail':
        return t('combat.failure', theme.defaultLabel);
      case 'partial_success':
        return t('story_feed.tier_pyrrhic_success', theme.defaultLabel);
      case 'success':
        return t(theme.defaultLabel === 'SUCCESS' ? 'combat.success' : 'combat.resolved', theme.defaultLabel);
      default:
        return theme.defaultLabel;
    }
  };
  const displayTierText = getLocalizedTierText().toUpperCase();
  const chanceSuffix =
    showPercentages &&
    checkChance !== null &&
    checkChance !== undefined &&
    checkStat !== 'NONE' &&
    checkStat !== 'FREE'
      ? ` (${Math.round(Number(checkChance))}%)`
      : '';

  const badgeInner = (
    <>
      <span>{theme.icon}</span>
      <span>{displayStatPrefix}{displayTierText}{chanceSuffix}</span>
    </>
  );

  const legacyCheck = {
    stat: checkStat,
    chance: checkChance,
    tier: checkTier || theme.key,
    tier_label: tierLabel || displayTierText,
    requirement: checkReq,
    roll: checkRoll,
  };

  return (
    <div className="mb-7 md:mb-8">
      {/* Subtle visual clue separating prior scene from the action's result narration */}
      <div className="flex flex-wrap items-center justify-between gap-2 mb-2.5 pt-2 border-t border-white/5">
        <div className="flex items-center gap-2 min-w-0 text-xs text-gray-400/90 italic">
          <span className="text-fantasy-accent/70 not-italic font-mono text-[11px]">▸</span>
          <span className="truncate pr-1">
            {renderHighlightedText(actionLabel || t('history.action_resolved'), highlightQuery)}
          </span>
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          {Boolean(entry?.is_combat_sim) && (
            <span
              data-testid="combat-sim-badge"
              className="inline-flex items-center px-2 py-0.5 rounded-full bg-cyan-500/15 border border-cyan-400/35 text-cyan-200 text-[10px] font-mono font-semibold uppercase tracking-wider shrink-0"
            >
              {t('combat_sim.badge', 'Simulation')}
            </span>
          )}
          {Boolean(entry?.is_desire_room) && (
            <span
              data-testid="desire-room-badge"
              className="inline-flex items-center px-2 py-0.5 rounded-full bg-rose-500/15 border border-rose-400/40 text-rose-200 text-[10px] font-mono font-semibold uppercase tracking-wider shrink-0"
            >
              {t('desire_room.badge', 'Desire')}
            </span>
          )}
          {readAloudControls}
          {theme.key === 'free' ? (
            <span className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full border text-[10px] font-mono font-bold uppercase tracking-wider shrink-0 ${theme.badgeClass}`}>
              {badgeInner}
            </span>
          ) : (
            <CheckBreakdownPopover
              breakdown={checkBreakdown}
              legacyCheck={legacyCheck}
              theme={theme}
              badgeContent={badgeInner}
              shouldAnimateSweep={Boolean(animateRollReveal && rollRevealAnimation && showPercentages)}
              showPercentages={showPercentages}
            />
          )}
        </div>
      </div>

      {/* Result Narration (colored by check outcome tier, seamless typography) */}
      {outcomeNarrative && (
        <div className={`border-l-2 ${theme.accentBorderClass} pl-3.5 md:pl-4 py-0.5 font-serif text-[13.5px] sm:text-sm md:text-lg tracking-wide ${theme.textClass}`}>
          {formatNarrative(outcomeNarrative, narrativeOptions)}
        </div>
      )}

      {/* Main Scene Narration (seamless continuation into the new scene state) */}
      {hasDistinctNextNarrative && (
        <div className="mt-4 md:mt-5">
          {showSceneTitle && (
            <h2 className="hk-scene-title font-rpg text-lg md:text-2xl text-fantasy-accent mb-3 md:mb-3.5 pb-1.5 md:pb-2">
              {renderHighlightedText(entrySceneTitle, highlightQuery)}
            </h2>
          )}
          <SceneImageCard
            imageUrl={sceneImageUrl}
            title={entrySceneTitle}
            isLatest={isLatest}
            imageGenMode={imageGenMode}
            onReroll={onRerollImage}
            isRerolling={isRerollingImage}
          />
          <div className="text-gray-100 font-serif text-[13.5px] sm:text-sm md:text-lg tracking-wide">
            {formatNarrative(nextNarrative, narrativeOptions)}
          </div>
        </div>
      )}

      {/* Inline Prologue / Chapter Transition Dividers */}
      {renderStoryFeedBanners(
        Array.isArray(entry?.story_feed_banners)
          ? entry.story_feed_banners
          : Array.isArray(outcome?.story_feed_banners)
            ? outcome.story_feed_banners
            : []
      )}

      {/* Structured Engine Notices (kept cleanly out of prose paragraphs) */}
      {(() => {
        const notices = Array.isArray(entry?.scene_notices)
          ? entry.scene_notices
          : Array.isArray(outcome?.scene_notices)
            ? outcome.scene_notices
            : [];
        if (notices.length === 0) return null;
        return (
          <div className="mt-3 space-y-2">
            {notices.map((notice, nIdx) => {
              if (!notice || (!notice.title && !notice.body)) return null;
              return (
                <div
                  key={`${notice.kind || 'notice'}-${nIdx}`}
                  className="rounded-xl border border-amber-400/30 bg-amber-500/10 px-3 py-2 text-xs sm:text-sm font-sans text-amber-100/95 leading-relaxed"
                >
                  {notice.title && (
                    <div className="flex flex-wrap items-baseline gap-x-1.5 gap-y-0.5 font-semibold uppercase tracking-wide text-amber-200 text-[11px]">
                      {notice.icon && (
                        <span aria-hidden="true" className="shrink-0">
                          {notice.icon}
                        </span>
                      )}
                      <span>{notice.title}</span>
                    </div>
                  )}
                  {notice.body && (
                    <p className="mt-0.5 text-gray-100/90 leading-relaxed">
                      {notice.body}
                    </p>
                  )}
                </div>
              );
            })}
          </div>
        );
      })()}
    </div>
  );
};

export default HistoryCard;

import { ScrollText } from 'lucide-react';
import { cleanProseLocations } from '../../../utils/locationFormat';

const isStoryArchivedQuest = (q) => {
  if (!q || typeof q !== 'object') return false;
  const qType = String(q.quest_type || '').trim().toLowerCase();
  const qId = String(q.quest_id || '').trim().toLowerCase();
  return Boolean(
    q.is_story_quest ||
      q.is_prologue ||
      qId.startsWith('acad_main_') ||
      qType === 'story' ||
      qType === 'story quest' ||
      qType === 'main quest' ||
      qType === 'academic main quest'
  );
};

const ArchiveTab = ({
  archivedQuests = [],
  chapterDigest = [],
  campaignSpine = null,
  historyFilter = 'all',
  onChangeFilter,
  onOpenTapestry = null,
  onChooseEpilogue = null,
  busyAction = null,
  t,
}) => {
  const filteredArchivedQuests = archivedQuests.filter((q) => {
    if (historyFilter === 'all') return true;
    if (historyFilter === 'story') return isStoryArchivedQuest(q);
    return q.status === historyFilter;
  });

  const hasTapestry = Boolean(
    Array.isArray(campaignSpine?.chronicle_tapestry?.slides) &&
      campaignSpine.chronicle_tapestry.slides.length > 0
  );

  return (
    <div className="space-y-3">
      {/* Chronicle Tapestry Access Card */}
      {hasTapestry && (
        <div className="hk-flat-section border border-fantasy-accent/55 rounded-xl p-3 space-y-2">
          <div className="flex items-center justify-between gap-2 flex-wrap">
            <span className="text-[11px] font-bold uppercase tracking-wider text-fantasy-accent flex items-center gap-1.5">
              <ScrollText size={13} aria-hidden="true" />
              <span>{t('quests.chronicle_tapestry', 'Chronicle Tapestry')}</span>
            </span>
            {campaignSpine.chronicle_tapestry.earned_title && (
              <span className="hk-chip text-[11px] font-mono text-amber-200 border border-amber-700/50">
                🏅 {cleanProseLocations(campaignSpine.chronicle_tapestry.earned_title)}
              </span>
            )}
          </div>
          {campaignSpine.chronicle_tapestry.ending_title && (
            <p className="text-xs font-semibold text-gray-100 leading-snug">
              {cleanProseLocations(campaignSpine.chronicle_tapestry.ending_title)}
            </p>
          )}
          {onOpenTapestry && (
            <button
              type="button"
              onClick={onOpenTapestry}
              className="w-full py-1.5 px-3 rounded-lg bg-fantasy-accent/20 hover:bg-fantasy-accent/35 text-fantasy-accent border border-fantasy-accent/50 text-xs font-bold flex items-center justify-center gap-1.5 transition-colors cursor-pointer"
            >
              <ScrollText size={13} aria-hidden="true" />
              <span>{t('quests.view_chronicle_tapestry', 'View 4-Slide Chronicle Tapestry')}</span>
            </button>
          )}
        </div>
      )}

      {/* Epilogue Controls when ready */}
      {campaignSpine?.epilogue_ready && onChooseEpilogue && (
        <div className="hk-flat-section border border-amber-500/55 rounded-xl p-3 space-y-2 text-xs text-amber-100">
          <strong className="uppercase tracking-wider text-amber-200 block">
            {t('quests.epilogue_ready', 'Chapter 11 Playable Epilogue Ready')}
          </strong>
          <div className="flex flex-wrap items-center gap-2 pt-1">
            <button
              type="button"
              disabled={Boolean(busyAction)}
              onClick={() => onChooseEpilogue('archive')}
              className="flex-1 min-w-[9rem] py-1.5 px-2.5 rounded-lg bg-fantasy-accent/25 hover:bg-fantasy-accent/40 text-amber-100 border border-fantasy-accent/60 text-xs font-bold transition-colors cursor-pointer"
            >
              {t('quests.epilogue_archive', 'Archive Campaign')}
            </button>
            <button
              type="button"
              disabled={Boolean(busyAction)}
              onClick={() => onChooseEpilogue('endless')}
              className="flex-1 min-w-[9rem] py-1.5 px-2.5 rounded-lg bg-emerald-950/60 hover:bg-emerald-900/70 text-emerald-200 border border-emerald-600/60 text-xs font-bold transition-colors cursor-pointer"
            >
              {t('quests.epilogue_endless', 'Continue in Endless World')}
            </button>
          </div>
        </div>
      )}

      {/* Filter Bar */}
      <div className="flex items-center gap-1.5 flex-wrap border-b border-white/[0.08] pb-2">
        {[
          { id: 'all', label: t('quests.filter_all', 'All') },
          { id: 'story', label: t('quests.filter_story', 'Story') },
          { id: 'Completed', label: t('quests.completed', 'Completed') },
          { id: 'Failed', label: t('quests.failed', 'Failed') },
          { id: 'Abandoned', label: t('quests.abandoned', 'Abandoned') },
        ].map((f) => (
          <button
            key={f.id}
            type="button"
            aria-pressed={historyFilter === f.id}
            onClick={() => onChangeFilter(f.id)}
            className={`px-2 py-0.5 rounded text-[11px] font-semibold border transition-colors cursor-pointer ${
              historyFilter === f.id
                ? 'bg-fantasy-accent/20 text-fantasy-accent border-fantasy-accent/50'
                : 'bg-gray-500/10 text-gray-300 border-fantasy-border/50 hover:text-gray-100'
            }`}
          >
            {f.label}
          </button>
        ))}
      </div>

      {filteredArchivedQuests.length > 0 && (
        <div className="divide-y divide-fantasy-border/30">
          {filteredArchivedQuests.map((aq, idx) => {
            const st = aq.status || 'Completed';
            const isStory = isStoryArchivedQuest(aq);
            const badgeStyle =
              st === 'Completed'
                ? 'text-emerald-200 bg-emerald-950/60 border-emerald-700/50'
                : st === 'Failed'
                  ? 'text-red-200 bg-red-950/60 border-red-700/50'
                  : 'text-gray-200 bg-neutral-900 border-neutral-700/60';
            const statusLabel =
              st === 'Completed'
                ? t('quests.completed', 'Completed')
                : st === 'Failed'
                  ? t('quests.failed', 'Failed')
                  : t('quests.abandoned', 'Abandoned');
            return (
              <div key={aq.quest_id || idx} className="py-2.5 space-y-1">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0 flex-1 space-y-1">
                    {isStory && (
                      <div className="flex items-center gap-1.5 flex-wrap">
                        <span className="hk-chip text-[11px] bg-fantasy-accent/20 text-fantasy-accent border border-fantasy-accent/40 font-bold uppercase">
                          {aq.is_prologue
                            ? t('quests.prologue_badge', 'Prologue')
                            : t('quests.main_story_badge', 'Main Story')}
                        </span>
                        {aq.chapter && !aq.is_prologue && (
                          <span className="text-[11px] font-mono text-gray-300">
                            {t('quests.chapter_n', {
                              chapter: aq.chapter,
                              defaultValue: `Chapter ${aq.chapter}`,
                            })}
                          </span>
                        )}
                      </div>
                    )}
                    <span className="text-xs font-semibold text-gray-100 leading-snug hk-quest-prose block">
                      {cleanProseLocations(aq.title)}
                    </span>
                  </div>
                  <span
                    className={`text-[11px] px-1.5 py-0.5 rounded border uppercase font-mono shrink-0 ${badgeStyle}`}
                  >
                    {statusLabel}
                  </span>
                </div>
                {aq.objective && (
                  <p className="text-xs text-gray-300 leading-snug hk-quest-prose">
                    {cleanProseLocations(aq.objective)}
                  </p>
                )}
              </div>
            );
          })}
        </div>
      )}

      {chapterDigest.length > 0 && (
        <div className="space-y-2 pt-2 border-t border-white/[0.08]">
          <span className="text-[11px] font-bold uppercase tracking-wider text-gray-300 block">
            {t('quests.chapter_digest_header', 'Chapter Digest')}
          </span>
          <div className="divide-y divide-white/[0.06] hk-flat-section border border-fantasy-border/45 rounded-xl px-3">
            {chapterDigest.map((digest, idx) => {
              const isStr = typeof digest === 'string';
              const turnMatch = isStr ? digest.match(/\[?Turn\s*(\d+)\]?/i) : null;
              const turnNum = !isStr && digest?.turn ? digest.turn : turnMatch ? turnMatch[1] : null;
              const digestText = isStr
                ? digest.replace(/^\[?Turn\s*\d+\]?:?\s*/i, '').trim() || digest
                : digest?.summary || digest?.narrative || '';
              return (
                <div key={idx} className="py-2.5 space-y-1">
                  <span className="text-[11px] font-mono text-gray-300 block">
                    {turnNum
                      ? t('quests.turn_n', { turn: turnNum, defaultValue: `Turn ${turnNum}` })
                      : `${t('quests.chapter_note', 'Chapter Note')} #${idx + 1}`}
                  </span>
                  <p className="text-xs text-gray-200 leading-snug hk-quest-prose">{digestText}</p>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {filteredArchivedQuests.length === 0 && chapterDigest.length === 0 && !hasTapestry && (
        <p className="text-xs text-gray-300 italic text-center py-6 border border-dashed border-fantasy-border/50 rounded-xl">
          {t('quests.no_history', 'No history recorded yet.')}
        </p>
      )}
    </div>
  );
};

export default ArchiveTab;

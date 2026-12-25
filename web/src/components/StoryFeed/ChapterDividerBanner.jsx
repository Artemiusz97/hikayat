import { useTranslation } from 'react-i18next';
import { Award, Compass, Flame, Sparkles } from 'lucide-react';
import { cleanProseLocations } from '../../utils/locationFormat';

const BANNER_THEMES = {
  prologue_concluded: {
    container: 'border-amber-400/50 bg-amber-950/35 text-amber-100',
    label: 'text-amber-300',
    rule: 'bg-amber-400/40',
    Icon: Sparkles,
  },
  chapter_concluded: {
    container: 'border-fantasy-accent/50 bg-fantasy-accent/10 text-gray-100',
    label: 'text-fantasy-accent',
    rule: 'bg-fantasy-accent/40',
    Icon: Award,
  },
  fallen_world: {
    container: 'border-rose-500/60 bg-rose-950/45 text-rose-100',
    label: 'text-rose-300',
    rule: 'bg-rose-500/45',
    Icon: Flame,
  },
  chapter_opened: {
    container: 'border-cyan-400/45 bg-cyan-950/30 text-cyan-50',
    label: 'text-cyan-300',
    rule: 'bg-cyan-400/40',
    Icon: Compass,
  },
};

const ChapterDividerBanner = ({ banner, suppressFallout = false }) => {
  const { t } = useTranslation();
  if (!banner || typeof banner !== 'object' || !banner.kind) return null;

  const isFallenWorld =
    banner.kind === 'chapter_concluded' && banner.outcome_kind === 'fallen_world';
  const effectiveKind = isFallenWorld ? 'fallen_world' : banner.kind;
  const theme = BANNER_THEMES[effectiveKind] || BANNER_THEMES.chapter_concluded;
  const Icon = theme.Icon;
  const chapterNum = Number(banner.chapter) || 1;

  let heading;
  if (effectiveKind === 'prologue_concluded') {
    heading = t('history.banner_prologue_concluded', 'Prologue Concluded');
  } else if (effectiveKind === 'fallen_world') {
    heading = t('history.banner_fallen_world', {
      chapter: chapterNum,
      defaultValue: `Fallen World — Chapter ${chapterNum}`,
    });
  } else if (effectiveKind === 'chapter_opened') {
    heading = t('history.banner_chapter_opened', {
      chapter: chapterNum,
      defaultValue: `Chapter ${chapterNum} Begins`,
    });
  } else {
    heading = t('history.banner_chapter_concluded', {
      chapter: chapterNum,
      defaultValue: `Chapter ${chapterNum} Concluded`,
    });
  }

  const titleText = banner.title ? cleanProseLocations(String(banner.title)) : '';
  const falloutText =
    !suppressFallout && banner.fallout_summary
      ? cleanProseLocations(String(banner.fallout_summary))
      : '';

  return (
    <div
      role="region"
      aria-label={heading}
      data-testid="chapter-divider-banner"
      data-banner-kind={effectiveKind}
      className={`my-3 rounded-xl border px-3.5 py-2.5 space-y-1.5 ${theme.container}`}
    >
      <div className="flex flex-wrap items-center gap-2">
        <span aria-hidden="true" className={`h-px flex-1 min-w-[16px] ${theme.rule}`} />
        <span
          className={`inline-flex flex-wrap items-center justify-center gap-1.5 text-[11px] font-bold uppercase tracking-wider leading-snug break-words ${theme.label}`}
        >
          <Icon size={13} className="shrink-0" aria-hidden="true" />
          <span>{heading}</span>
        </span>
        <span aria-hidden="true" className={`h-px flex-1 min-w-[16px] ${theme.rule}`} />
      </div>

      {titleText && (
        <div className="font-rpg text-sm sm:text-base font-bold text-center text-gray-50 leading-snug break-words">
          {titleText}
        </div>
      )}

      {falloutText && (
        <p className="text-xs sm:text-[13px] font-sans text-center text-gray-100/90 leading-relaxed break-words">
          {falloutText}
        </p>
      )}
    </div>
  );
};

export default ChapterDividerBanner;

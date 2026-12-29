import { useMemo } from 'react';
import { useTranslation } from 'react-i18next';
import {
  CalendarClock,
  Clock,
  Compass,
  Dices,
  Flame,
  MapPin,
  ShieldAlert,
  Smartphone,
  Sparkles,
  Swords,
  Users,
  Zap,
} from 'lucide-react';

const RANDOM_ARCHETYPE_FILTERS = new Set(['hub_launchpad', 'in_media_res', 'delve_threshold']);

const KNOWN_FEATURE_BADGES = new Set([
  'live_skirmish',
  'standoff',
  'appointment',
  'quick_belt',
  'phone_alert',
  'roster_cast',
  'mature',
]);

export function normalizeHookArchetype(raw) {
  const val = String(raw || '').trim().toLowerCase();
  if (val === 'hub_launchpad' || val === 'open_hub') return 'hub_launchpad';
  if (val === 'in_media_res' || val === 'high_stakes') return 'in_media_res';
  if (val === 'delve_threshold' || val === 'delve') return 'delve_threshold';
  return val || 'hub_launchpad';
}

export function formatStartingMinute(startingMinute) {
  const mins = Number(startingMinute);
  if (!Number.isFinite(mins) || mins < 0) return '';
  const total = Math.floor(mins) % 1440;
  const h24 = Math.floor(total / 60);
  const m = total % 60;
  const period = h24 >= 12 ? 'PM' : 'AM';
  const h12 = h24 % 12 === 0 ? 12 : h24 % 12;
  return `${h12}:${String(m).padStart(2, '0')} ${period}`;
}

export function selectDisplayFeatureBadges(rawBadges) {
  if (!Array.isArray(rawBadges) || rawBadges.length === 0) return [];
  const unique = [];
  for (const raw of rawBadges) {
    const key = String(raw || '').trim().toLowerCase();
    if (key && KNOWN_FEATURE_BADGES.has(key) && !unique.includes(key)) {
      unique.push(key);
    }
  }
  const hasMature = unique.includes('mature');
  const coreBadges = unique.filter((key) => key !== 'mature').slice(0, 3);
  return hasMature ? [...coreBadges, 'mature'] : coreBadges;
}

export default function StartingHookPicker({
  availableHooks = [],
  selectedHookId = 'random',
  setSelectedHookId,
  hookArchetypeFilter = 'all',
  setHookArchetypeFilter,
  hookQuickFilter = 'all',
  setHookQuickFilter,
  isCustomScenario = false,
  availableTags = [],
}) {
  const { t } = useTranslation();

  const filterOptions = useMemo(
    () => [
      { key: 'all', label: t('embark.hook_filter_all', 'All') },
      { key: 'hub_launchpad', label: t('embark.hook_filter_hub', 'Open Hub') },
      { key: 'in_media_res', label: t('embark.hook_filter_stakes', 'High-Stakes') },
      { key: 'delve_threshold', label: t('embark.hook_filter_delve', 'Delve') },
    ],
    [t]
  );

  const archetypeMeta = useMemo(
    () => ({
      hub_launchpad: {
        label: t('embark.hook_filter_hub', 'Open Hub'),
        badgeClass: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/35',
        Icon: Compass,
      },
      in_media_res: {
        label: t('embark.hook_filter_stakes', 'High-Stakes'),
        badgeClass: 'bg-rose-500/15 text-rose-300 border-rose-500/35',
        Icon: Flame,
      },
      delve_threshold: {
        label: t('embark.hook_filter_delve', 'Delve'),
        badgeClass: 'bg-indigo-500/15 text-indigo-300 border-indigo-500/35',
        Icon: Sparkles,
      },
    }),
    [t]
  );

  const featureBadgeMeta = useMemo(
    () => ({
      live_skirmish: {
        label: t('embark.hook_badge_live_skirmish', 'Live Skirmish'),
        className: 'bg-rose-500/15 text-rose-200 border-rose-500/35',
        Icon: Swords,
      },
      standoff: {
        label: t('embark.hook_badge_standoff', 'Standoff'),
        className: 'bg-orange-500/15 text-orange-200 border-orange-500/35',
        Icon: ShieldAlert,
      },
      roster_cast: {
        label: t('embark.hook_badge_roster_cast', 'Key Cast'),
        className: 'bg-sky-500/15 text-sky-200 border-sky-500/35',
        Icon: Users,
      },
      phone_alert: {
        label: t('embark.hook_badge_phone_alert', 'Phone Alert'),
        className: 'bg-violet-500/15 text-violet-200 border-violet-500/35',
        Icon: Smartphone,
      },
      quick_belt: {
        label: t('embark.hook_badge_quick_belt', 'Quick Belt'),
        className: 'bg-teal-500/15 text-teal-200 border-teal-500/35',
        Icon: Zap,
      },
      appointment: {
        label: t('embark.hook_badge_appointment', 'Appointment'),
        className: 'bg-blue-500/15 text-blue-200 border-blue-500/35',
        Icon: CalendarClock,
      },
      mature: {
        label: t('embark.hook_badge_mature', 'Mature'),
        className: 'bg-fuchsia-500/15 text-fuchsia-200 border-fuchsia-500/35',
        Icon: Flame,
      },
    }),
    [t]
  );

  const quickFilterOptions = useMemo(() => {
    const opts = [];
    const hasSkirmish = availableHooks.some(
      (hook) => Array.isArray(hook?.feature_badges) && hook.feature_badges.includes('live_skirmish')
    );
    const hasMature = availableHooks.some(
      (hook) => Array.isArray(hook?.feature_badges) && hook.feature_badges.includes('mature')
    );
    if (hasSkirmish) {
      opts.push({ key: 'live_skirmish', label: t('embark.hook_filter_skirmish', 'Live Skirmish') });
    }
    if (hasMature) {
      opts.push({ key: 'mature', label: t('embark.hook_filter_mature', 'Mature') });
    }
    return opts;
  }, [availableHooks, t]);

  const resolveGenreLabel = useMemo(
    () => (sourceGenre) => {
      if (!sourceGenre) return '';
      const match = availableTags.find((tag) => (tag.key || tag.id) === sourceGenre);
      if (match?.name) return match.name;
      return String(sourceGenre)
        .replace(/_/g, ' ')
        .replace(/\b\w/g, (ch) => ch.toUpperCase());
    },
    [availableTags]
  );

  const filteredHooks = useMemo(() => {
    const base = availableHooks.filter((hook) => {
      if (hookArchetypeFilter !== 'all' && normalizeHookArchetype(hook?.archetype) !== hookArchetypeFilter) {
        return false;
      }
      if (
        hookQuickFilter !== 'all'
        && (!Array.isArray(hook?.feature_badges) || !hook.feature_badges.includes(hookQuickFilter))
      ) {
        return false;
      }
      return true;
    });
    if (isCustomScenario && availableHooks.length > 10) {
      return [...base].sort((a, b) => {
        const la = resolveGenreLabel(a?.source_genre);
        const lb = resolveGenreLabel(b?.source_genre);
        if (!la && !lb) return 0;
        if (!la) return 1;
        if (!lb) return -1;
        return la.localeCompare(lb);
      });
    }
    return base;
  }, [availableHooks, hookArchetypeFilter, hookQuickFilter, isCustomScenario, resolveGenreLabel]);

  const activeArchetypeFilterLabel = useMemo(() => {
    if (!RANDOM_ARCHETYPE_FILTERS.has(hookArchetypeFilter)) return '';
    return archetypeMeta[hookArchetypeFilter]?.label || '';
  }, [hookArchetypeFilter, archetypeMeta]);

  const randomSubtitle = activeArchetypeFilterLabel
    ? t(
        'embark.hook_random_filtered_desc',
        'Let fate pick a random {{filter}} opening for your realm and faction.',
        { filter: activeArchetypeFilterLabel }
      )
    : t('embark.hook_random_desc', 'Let fate choose a fitting opening scene for your realm and faction.');

  return (
    <section className="hk-flat-section space-y-3 pt-3 border-t border-fantasy-border/50">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-xs uppercase tracking-wider font-bold text-gray-100">
          {t('embark.starting_hook_title', 'Starting Hook')}
        </h3>
        <div className="flex flex-wrap items-center gap-1.5">
          <div
            className="flex flex-wrap items-center gap-1.5"
            role="group"
            aria-label={t('embark.starting_hook_title', 'Starting Hook')}
          >
            {filterOptions.map((opt) => {
              const active = hookArchetypeFilter === opt.key;
              return (
                <button
                  key={opt.key}
                  type="button"
                  aria-pressed={active}
                  onClick={() => setHookArchetypeFilter(opt.key)}
                  className={`px-2.5 py-1 rounded-full text-[11px] font-semibold border transition-colors ${
                    active
                      ? 'bg-fantasy-accent/20 border-fantasy-accent text-fantasy-accent'
                      : 'bg-black/40 border-fantasy-border/60 text-gray-300 hover:border-gray-400'
                  }`}
                >
                  {opt.label}
                </button>
              );
            })}
          </div>
          {quickFilterOptions.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5" role="group">
              {quickFilterOptions.map((opt) => {
                const active = hookQuickFilter === opt.key;
                const activeClass = opt.key === 'mature'
                  ? 'bg-fuchsia-500/20 border-fuchsia-400 text-fuchsia-200'
                  : 'bg-rose-500/20 border-rose-400 text-rose-200';
                return (
                  <button
                    key={opt.key}
                    type="button"
                    aria-pressed={active}
                    onClick={() => setHookQuickFilter?.(active ? 'all' : opt.key)}
                    className={`px-2.5 py-1 rounded-full text-[11px] font-semibold border transition-colors ${
                      active
                        ? activeClass
                        : 'bg-black/40 border-fantasy-border/60 text-gray-300 hover:border-gray-400'
                    }`}
                  >
                    {opt.label}
                  </button>
                );
              })}
            </div>
          )}
        </div>
      </div>

      <div
        role="radiogroup"
        aria-label={t('embark.starting_hook_title', 'Starting Hook')}
        className="space-y-2.5"
      >
        <button
          type="button"
          role="radio"
          aria-checked={selectedHookId === 'random'}
          onClick={() => setSelectedHookId('random')}
          className={`w-full p-3 rounded-xl border text-left transition-all flex items-center gap-3 ${
            selectedHookId === 'random'
              ? 'bg-fantasy-accent/15 border-fantasy-accent text-white ring-1 ring-fantasy-accent/60'
              : 'bg-black/40 border-dashed border-fantasy-border/70 text-gray-200 hover:border-gray-400'
          }`}
        >
          <div className="p-2 rounded-lg bg-fantasy-accent/15 border border-fantasy-accent/35 text-fantasy-accent shrink-0">
            <Dices size={16} aria-hidden="true" />
          </div>
          <div className="min-w-0 flex-1">
            <div className="text-xs font-bold leading-snug">
              {t('embark.hook_random_title', 'Surprise Me (Random)')}
            </div>
            <div className="text-[11px] text-gray-400 leading-snug mt-0.5">
              {randomSubtitle}
            </div>
          </div>
        </button>

        {filteredHooks.length > 0 ? (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
            {filteredHooks.map((hook) => {
              const isSelected = selectedHookId === hook.id;
              const normArch = normalizeHookArchetype(hook.archetype);
              const meta = archetypeMeta[normArch] || archetypeMeta.hub_launchpad;
              const ArchIcon = meta.Icon;
              const timeText = hook.time_label || formatStartingMinute(hook.starting_minute);
              const genreText = isCustomScenario && hook.source_genre ? resolveGenreLabel(hook.source_genre) : '';
              const previewLocation = String(hook.preview_location || '').trim();
              const displayBadges = selectDisplayFeatureBadges(hook.feature_badges);

              return (
                <button
                  key={hook.id}
                  type="button"
                  role="radio"
                  aria-checked={isSelected}
                  onClick={() => setSelectedHookId(hook.id)}
                  className={`p-3 rounded-xl border text-left transition-all flex flex-col gap-1.5 ${
                    isSelected
                      ? 'bg-fantasy-accent/15 border-fantasy-accent text-white ring-1 ring-fantasy-accent/60'
                      : 'bg-black/40 border-fantasy-border/70 text-gray-200 hover:border-gray-400'
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-1.5">
                    <span
                      className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full border text-[10px] font-semibold leading-snug ${meta.badgeClass}`}
                    >
                      <ArchIcon size={10} aria-hidden="true" className="shrink-0" />
                      <span>{meta.label}</span>
                    </span>
                    <div className="flex flex-wrap items-center gap-1">
                      {genreText && (
                        <span className="px-1.5 py-0.5 rounded bg-amber-500/15 border border-amber-500/35 text-amber-200 text-[10px] font-medium leading-snug">
                          {genreText}
                        </span>
                      )}
                      {timeText && (
                        <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-white/5 border border-fantasy-border/50 text-gray-300 text-[10px] font-mono leading-snug">
                          <Clock size={10} aria-hidden="true" className="shrink-0" />
                          <span>{timeText}</span>
                        </span>
                      )}
                    </div>
                  </div>
                  <div className="text-xs font-bold leading-snug text-gray-100">
                    {hook.title}
                  </div>
                  {hook.teaser && (
                    <p className="text-[11px] text-gray-400 leading-relaxed">
                      {hook.teaser}
                    </p>
                  )}
                  {(previewLocation || displayBadges.length > 0) && (
                    <div className="flex flex-wrap items-center gap-1 pt-0.5">
                      {previewLocation && (
                        <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-white/5 border border-fantasy-border/50 text-gray-200 text-[10px] font-medium leading-snug break-words">
                          <MapPin size={10} aria-hidden="true" className="shrink-0 text-amber-300/90" />
                          <span>{previewLocation}</span>
                        </span>
                      )}
                      {displayBadges.map((badgeKey) => {
                        const bMeta = featureBadgeMeta[badgeKey];
                        if (!bMeta) return null;
                        const BadgeIcon = bMeta.Icon;
                        return (
                          <span
                            key={badgeKey}
                            className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded-full border text-[10px] font-medium leading-snug ${bMeta.className}`}
                          >
                            <BadgeIcon size={10} aria-hidden="true" className="shrink-0" />
                            <span>{bMeta.label}</span>
                          </span>
                        );
                      })}
                    </div>
                  )}
                </button>
              );
            })}
          </div>
        ) : (
          availableHooks.length > 0 && (
            <p className="text-[11px] text-gray-400 italic py-1">
              {t('embark.hook_empty_filter', 'No starting hooks match this filter. Try All or Surprise Me (Random).')}
            </p>
          )
        )}
      </div>
    </section>
  );
}

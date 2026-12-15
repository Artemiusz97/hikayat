import { useMemo } from 'react';
import { useTranslation } from 'react-i18next';
import { Clock, Compass, Dices, Flame, Sparkles } from 'lucide-react';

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

export default function StartingHookPicker({
  availableHooks = [],
  selectedHookId = 'random',
  setSelectedHookId,
  hookArchetypeFilter = 'all',
  setHookArchetypeFilter,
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

  const filteredHooks = useMemo(() => {
    if (hookArchetypeFilter === 'all') return availableHooks;
    return availableHooks.filter(
      (hook) => normalizeHookArchetype(hook?.archetype) === hookArchetypeFilter
    );
  }, [availableHooks, hookArchetypeFilter]);

  const resolveGenreLabel = (sourceGenre) => {
    if (!sourceGenre) return '';
    const match = availableTags.find((tag) => (tag.key || tag.id) === sourceGenre);
    if (match?.name) return match.name;
    return String(sourceGenre)
      .replace(/_/g, ' ')
      .replace(/\b\w/g, (ch) => ch.toUpperCase());
  };

  return (
    <section className="hk-flat-section space-y-3 pt-3 border-t border-fantasy-border/50">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-xs uppercase tracking-wider font-bold text-gray-100">
          {t('embark.starting_hook_title', 'Starting Hook')}
        </h3>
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
              {t('embark.hook_random_desc', 'Let fate choose a fitting opening scene for your realm and faction.')}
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
                      className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full border text-[10px] font-semibold ${meta.badgeClass}`}
                    >
                      <ArchIcon size={10} aria-hidden="true" />
                      <span>{meta.label}</span>
                    </span>
                    <div className="flex flex-wrap items-center gap-1">
                      {genreText && (
                        <span className="px-1.5 py-0.5 rounded bg-amber-500/15 border border-amber-500/35 text-amber-200 text-[10px] font-medium">
                          {genreText}
                        </span>
                      )}
                      {timeText && (
                        <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-white/5 border border-fantasy-border/50 text-gray-300 text-[10px] font-mono">
                          <Clock size={10} aria-hidden="true" />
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

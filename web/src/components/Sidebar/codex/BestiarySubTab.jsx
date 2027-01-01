import { useState, useMemo } from 'react';
import { useTranslation } from 'react-i18next';
import {
  Award,
  ChevronDown,
  ChevronRight,
  Eye,
  Lock,
  Maximize2,
  Search,
  Shield,
  Sparkles,
} from 'lucide-react';
import { resolveElementLabel } from '../../../utils/equipmentLabels';
import CodexBestiaryModal from './CodexBestiaryModal';

const STAGE_STYLES = {
  mastered: {
    badge: 'bg-amber-950/75 text-amber-200 border-amber-500/65',
    card: 'border-amber-600/50 hover:border-amber-400/75',
    icon: Award,
    iconClass: 'text-amber-300',
  },
  analyzed: {
    badge: 'bg-cyan-950/70 text-cyan-200 border-cyan-600/60',
    card: 'border-cyan-700/50 hover:border-cyan-500/70',
    icon: Shield,
    iconClass: 'text-cyan-300',
  },
  sighted: {
    badge: 'bg-emerald-950/60 text-emerald-200 border-emerald-700/55',
    card: 'border-emerald-800/50 hover:border-emerald-600/70',
    icon: Eye,
    iconClass: 'text-emerald-300',
  },
  undiscovered: {
    badge: 'text-gray-300 border-fantasy-border/50',
    card: 'border-fantasy-border/30',
    icon: Lock,
    iconClass: 'text-gray-400',
  },
};

const formatToken = (val) => {
  if (!val) return '';
  return String(val)
    .replace(/[_-]+/g, ' ')
    .replace(/\b\w/g, (ch) => ch.toUpperCase());
};

const getRoleLabel = (t, roleId) => {
  const norm = String(roleId || '').trim().toLowerCase();
  if (!norm || norm === 'unknown') return '';
  return t(`bestiary.roles.${norm}`, { defaultValue: formatToken(norm) });
};

const getStageLabel = (t, stage) => {
  switch (stage) {
    case 'mastered':
      return t('bestiary.stage_mastered', 'Mastered');
    case 'analyzed':
      return t('bestiary.stage_analyzed', 'Analyzed');
    case 'sighted':
      return t('bestiary.stage_sighted', 'Sighted');
    default:
      return t('bestiary.stage_undiscovered', 'Undiscovered');
  }
};

const resolveMoveLabel = (move) => {
  if (!move) return '';
  if (typeof move === 'string') return move.trim();
  return String(move.name || move.label || move.id || '').trim();
};

const BestiarySubTab = ({
  bestiary = null,
  includeAllGenres = undefined,
  onToggleIncludeAllGenres = null,
  scenario = null,
  searchQuery = undefined,
  onSearchQueryChange = null,
  showSearchInput = true,
}) => {
  const { t } = useTranslation();
  const [internalAllGenres, setInternalAllGenres] = useState(
    Boolean(bestiary?.include_all_genres)
  );
  const [internalSearch, setInternalSearch] = useState(
    searchQuery !== undefined && searchQuery !== null ? String(searchQuery) : ''
  );
  const [stageFilter, setStageFilter] = useState('all'); // 'all' | 'mastered' | 'analyzed' | 'sighted' | 'undiscovered'
  const [expandedSpeciesId, setExpandedSpeciesId] = useState(null);
  const [fullViewSpeciesId, setFullViewSpeciesId] = useState(null);

  const effIncludeAllGenres = includeAllGenres !== undefined && includeAllGenres !== null
    ? Boolean(includeAllGenres)
    : internalAllGenres;
  const isSearchControlled =
    searchQuery !== undefined &&
    searchQuery !== null &&
    typeof onSearchQueryChange === 'function';
  const effSearchQuery = isSearchControlled
    ? searchQuery
    : (showSearchInput ? internalSearch : String(searchQuery ?? ''));

  const handleGenreScope = (nextAll) => {
    const flag = Boolean(nextAll);
    if (includeAllGenres === undefined || includeAllGenres === null) {
      setInternalAllGenres(flag);
    }
    onToggleIncludeAllGenres?.(flag);
  };

  const handleSearchChange = (val) => {
    if (!isSearchControlled) {
      setInternalSearch(val);
    }
    onSearchQueryChange?.(val);
  };

  const entries = useMemo(
    () => (Array.isArray(bestiary?.entries) ? bestiary.entries : []),
    [bestiary?.entries]
  );

  const activeFullEntry = useMemo(() => {
    if (!fullViewSpeciesId) return null;
    return entries.find((e) => e.species_id === fullViewSpeciesId && e.unlock_stage !== 'undiscovered' && e.is_discovered !== false) || null;
  }, [entries, fullViewSpeciesId]);

  const totalCount = Number(bestiary?.total_count ?? entries.length);
  const discoveredCount = Number(
    bestiary?.discovered_count ?? entries.filter((e) => e.unlock_stage && e.unlock_stage !== 'undiscovered').length
  );
  const sightedCount = Number(
    bestiary?.sighted_count ?? entries.filter((e) => e.unlock_stage === 'sighted').length
  );
  const analyzedCount = Number(
    bestiary?.analyzed_count ?? entries.filter((e) => e.unlock_stage === 'analyzed').length
  );
  const masteredCount = Number(
    bestiary?.mastered_count ?? entries.filter((e) => e.unlock_stage === 'mastered').length
  );
  const pctDiscovered = totalCount > 0 ? Math.min(100, Math.round((discoveredCount / totalCount) * 100)) : 0;

  const qNorm = String(effSearchQuery || '').trim().toLowerCase();

  const filteredEntries = useMemo(() => {
    return entries.filter((entry) => {
      const stage = entry.unlock_stage || 'undiscovered';
      if (stageFilter !== 'all' && stage !== stageFilter) return false;
      if (!qNorm) return true;

      const isDiscovered = stage !== 'undiscovered' && entry.is_discovered !== false;
      const isAnalyzed = stage === 'analyzed' || stage === 'mastered';
      const habitatText = Array.isArray(entry.biomes) ? entry.biomes.map(formatToken).join(' ') : '';
      const roleText = isAnalyzed && Array.isArray(entry.allowed_roles)
        ? entry.allowed_roles.map((r) => getRoleLabel(t, r)).join(' ')
        : '';
      const moveText = isAnalyzed && Array.isArray(entry.observed_moves)
        ? entry.observed_moves.map(resolveMoveLabel).join(' ')
        : '';
      const hay = (
        isDiscovered
          ? [entry.name, entry.lore, entry.genre_family, entry.body_plan, entry.gear_mode, habitatText, roleText, moveText]
          : [habitatText, entry.genre_family]
      )
        .filter(Boolean)
        .join(' ')
        .toLowerCase();
      return hay.includes(qNorm);
    });
  }, [entries, stageFilter, qNorm, t]);

  if (!bestiary) {
    return (
      <div className="p-4 rounded-lg border border-fantasy-border/40 text-center text-xs text-gray-300">
        {t('bestiary.loading', 'Consulting field dossier...')}
      </div>
    );
  }

  const headerTitle = bestiary.tab_label || t('bestiary.tab_bestiary', 'Bestiary');

  return (
    <div className="space-y-2.5 min-w-0">
      {/* Genre scope filter */}
      <div className="flex flex-wrap items-center justify-end gap-1.5">
        <div
          role="group"
          aria-label={t('bestiary.genre_scope_aria', 'Genre filter')}
          className="flex flex-wrap gap-1"
        >
          <button
            type="button"
            aria-pressed={!effIncludeAllGenres}
            onClick={() => handleGenreScope(false)}
            className={`px-2.5 py-1 rounded text-[11px] font-mono border transition-colors cursor-pointer leading-snug ${
              !effIncludeAllGenres
                ? 'bg-fantasy-accent/20 text-fantasy-accent border-fantasy-accent/60 font-bold'
                : 'text-gray-300 border-fantasy-border/40 hover:text-gray-100'
            }`}
          >
            {t('bestiary.current_genre', 'Current Genre')}
          </button>
          <button
            type="button"
            aria-pressed={effIncludeAllGenres}
            onClick={() => handleGenreScope(true)}
            className={`px-2.5 py-1 rounded text-[11px] font-mono border transition-colors cursor-pointer leading-snug ${
              effIncludeAllGenres
                ? 'bg-cyan-950/70 text-cyan-200 border-cyan-500/60 font-bold'
                : 'text-gray-300 border-fantasy-border/40 hover:text-gray-100'
            }`}
          >
            {t('bestiary.all_genres', 'All Genres')}
          </button>
        </div>
      </div>

      {/* Progress summary */}
      <div className="p-2.5 rounded-lg border border-amber-700/40 space-y-1.5">
        <div className="flex flex-wrap items-center justify-between gap-1.5 text-xs">
          <span className="font-semibold text-amber-200 uppercase tracking-wider flex items-center gap-1.5 leading-snug">
            <Sparkles size={13} className="text-amber-300 shrink-0" aria-hidden="true" />
            <span>{headerTitle}</span>
          </span>
          <span className="font-mono text-gray-100 font-semibold tabular-nums">
            [{discoveredCount}/{totalCount}] ({pctDiscovered}%)
          </span>
        </div>
        <div className="h-1.5 w-full bg-gray-900/70 rounded-full overflow-hidden border border-amber-900/45">
          <div
            className="h-full bg-gradient-to-r from-emerald-500 via-cyan-400 to-amber-400 transition-all duration-500"
            style={{ width: `${Math.max(discoveredCount > 0 ? 3 : 0, pctDiscovered)}%` }}
          />
        </div>
        <div className="flex flex-wrap items-center justify-between gap-x-2 gap-y-0.5 text-[11px] font-mono text-gray-300">
          <span>{t('bestiary.stage_sighted', 'Sighted')}: {sightedCount}</span>
          <span>{t('bestiary.stage_analyzed', 'Analyzed')}: {analyzedCount}</span>
          <span className="text-amber-200">{t('bestiary.stage_mastered', 'Mastered')}: {masteredCount}</span>
        </div>
      </div>

      {/* Optional Search input */}
      {showSearchInput && (
        <div className="relative">
          <Search size={13} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-gray-400 pointer-events-none" aria-hidden="true" />
          <input
            type="text"
            aria-label={t('bestiary.search_placeholder', 'Search species, roles, habitats...')}
            placeholder={t('bestiary.search_placeholder', 'Search species, roles, habitats...')}
            value={effSearchQuery}
            onChange={(e) => handleSearchChange(e.target.value)}
            className="hk-search-input"
          />
        </div>
      )}

      {/* Stage filter pills */}
      <div className="flex flex-wrap gap-1 text-[11px] font-mono">
        {[
          { id: 'all', label: t('bestiary.filter_all', 'All') },
          { id: 'mastered', label: t('bestiary.stage_mastered', 'Mastered') },
          { id: 'analyzed', label: t('bestiary.stage_analyzed', 'Analyzed') },
          { id: 'sighted', label: t('bestiary.stage_sighted', 'Sighted') },
          { id: 'undiscovered', label: t('bestiary.stage_undiscovered', 'Undiscovered') },
        ].map((item) => (
          <button
            key={item.id}
            type="button"
            aria-pressed={stageFilter === item.id}
            onClick={() => setStageFilter(item.id)}
            className={`px-2 py-0.5 rounded border transition-colors cursor-pointer leading-snug ${
              stageFilter === item.id
                ? 'bg-cyan-950/65 text-cyan-200 border-cyan-500/65 font-bold'
                : 'text-gray-300 border-fantasy-border/40 hover:text-gray-100'
            }`}
          >
            {item.label}
          </button>
        ))}
      </div>

      {/* Species list (3-tier: Compact -> Expanded -> Full View Modal) */}
      <div className="space-y-1.5">
        {filteredEntries.length === 0 ? (
          <div className="p-4 rounded-lg border border-fantasy-border/40 text-center text-xs text-gray-300 italic">
            {t('bestiary.empty_matches', 'No entries match the current filter.')}
          </div>
        ) : (
          filteredEntries.map((entry) => {
            const stage = entry.unlock_stage || 'undiscovered';
            const style = STAGE_STYLES[stage] || STAGE_STYLES.undiscovered;
            const StageIcon = style.icon;
            const isUndiscovered = stage === 'undiscovered' || entry.is_discovered === false;
            const isAnalyzed = stage === 'analyzed' || stage === 'mastered';
            const isMastered = stage === 'mastered';
            const showLiveMasteryPerk = isMastered && entry.mastery_perk_active !== false;
            const isExpanded = expandedSpeciesId === entry.species_id;
            const elemScenario = scenario || entry.genre_family || bestiary.genre_family;
            const habitats = Array.isArray(entry.biomes) ? entry.biomes.map(formatToken).filter(Boolean) : [];
            const weaknesses = Array.isArray(entry.weaknesses) ? entry.weaknesses.filter(Boolean) : [];
            const roles = Array.isArray(entry.allowed_roles) ? entry.allowed_roles.filter(Boolean) : [];

            if (isUndiscovered) {
              return (
                <div key={entry.species_id} className={`rounded-lg border ${style.card}`}>
                  <button
                    type="button"
                    aria-expanded={isExpanded}
                    onClick={() => setExpandedSpeciesId(isExpanded ? null : entry.species_id)}
                    className="w-full px-2.5 py-2 text-left flex items-center justify-between gap-2 cursor-pointer"
                  >
                    <div className="min-w-0 flex-1 flex flex-wrap items-center gap-1.5">
                      <Lock size={12} className="text-gray-400 shrink-0" aria-hidden="true" />
                      <span className="font-mono font-semibold text-xs text-gray-200 tracking-widest">???</span>
                      {effIncludeAllGenres && entry.genre_family && (
                        <span className="hk-chip text-[11px] font-mono text-gray-200 border border-fantasy-border/45">
                          {formatToken(entry.genre_family)}
                        </span>
                      )}
                    </div>
                    <div className="flex items-center gap-1.5 shrink-0">
                      <span className={`hk-chip text-[11px] font-mono uppercase border leading-snug ${style.badge}`}>
                        {getStageLabel(t, 'undiscovered')}
                      </span>
                      <span className="text-gray-400" aria-hidden="true">
                        {isExpanded ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                      </span>
                    </div>
                  </button>

                  {isExpanded && (
                    <div className="px-3 pb-2.5 pt-2 border-t border-fantasy-border/25 space-y-1 text-xs">
                      <div className="text-gray-200 leading-snug">
                        {t('bestiary.habitat_label', 'Habitat')}:{' '}
                        {habitats.length > 0 ? habitats.join(', ') : t('bestiary.unknown_habitat', 'Unknown territory')}
                      </div>
                      <div className="text-gray-300 italic leading-snug">
                        {t('bestiary.undiscovered_hint', 'Encounter or investigate to record this species.')}
                      </div>
                    </div>
                  )}
                </div>
              );
            }

            return (
              <div key={entry.species_id} className={`rounded-lg border transition-colors ${style.card}`}>
                {/* Tier 1: Compact Row */}
                <div className="flex items-center gap-1.5 px-2.5 py-2">
                  <button
                    type="button"
                    aria-expanded={isExpanded}
                    onClick={() => setExpandedSpeciesId(isExpanded ? null : entry.species_id)}
                    className="flex-1 min-w-0 text-left flex items-center justify-between gap-2 cursor-pointer rounded-md focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-fantasy-accent"
                  >
                    <div className="min-w-0 flex-1 flex flex-wrap items-center gap-1.5">
                      <StageIcon size={13} className={`${style.iconClass} shrink-0`} aria-hidden="true" />
                      <span className="font-rpg font-semibold text-xs sm:text-sm text-gray-100 leading-snug break-words">
                        {entry.name}
                      </span>
                      <span className={`hk-chip text-[11px] font-mono uppercase border font-semibold leading-snug ${style.badge}`}>
                        {getStageLabel(t, stage)}
                      </span>
                      {effIncludeAllGenres && entry.genre_family && (
                        <span className="hk-chip text-[11px] font-mono text-gray-200 border border-fantasy-border/45 leading-snug">
                          {formatToken(entry.genre_family)}
                        </span>
                      )}
                    </div>
                    <span className="text-gray-400 shrink-0" aria-hidden="true">
                      {isExpanded ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                    </span>
                  </button>

                  <button
                    type="button"
                    aria-label={t('codex.open_full_view_aria', {
                      name: entry.name,
                      defaultValue: `Open full view for ${entry.name}`,
                    })}
                    title={t('codex.full_view', 'Full View')}
                    onClick={() => setFullViewSpeciesId(entry.species_id)}
                    className="hk-icon-btn h-7 min-w-7 shrink-0 text-gray-300 hover:text-fantasy-accent"
                  >
                    <Maximize2 size={14} aria-hidden="true" />
                  </button>
                </div>

                {/* Tier 2: Inline Expanded View */}
                {isExpanded && (
                  <div className="px-3 pb-3 pt-2 border-t border-fantasy-border/30 space-y-2 text-xs">
                    {showLiveMasteryPerk && (
                      <div className="inline-flex flex-wrap items-center gap-1.5 px-2 py-1 rounded bg-emerald-950/60 text-emerald-100 border border-emerald-500/55 text-[11px] font-mono font-semibold leading-snug">
                        <Award size={12} className="text-amber-300 shrink-0" aria-hidden="true" />
                        <span>
                          {t(
                            'bestiary.mastery_perk_active',
                            'Round-1 Weakness Recognition · +5% Crit / +1 Parley Active'
                          )}
                        </span>
                      </div>
                    )}

                    <div className="flex flex-wrap gap-x-3 gap-y-0.5 text-[11px] font-mono text-gray-300">
                      <span>{t('bestiary.sightings_label', 'Sighted')}: {entry.times_sighted || 0}</span>
                      <span>{t('bestiary.defeats_label', 'Defeated')}: {entry.times_defeated || 0}</span>
                      <span>{t('bestiary.pacified_label', 'Pacified')}: {entry.times_pacified || 0}</span>
                    </div>

                    <div className="text-xs text-gray-300 leading-snug">
                      {t('bestiary.habitat_label', 'Habitat')}:{' '}
                      <span className="text-gray-100">
                        {habitats.length > 0 ? habitats.join(', ') : t('bestiary.unknown_habitat', 'Unknown territory')}
                      </span>
                    </div>

                    {!isAnalyzed ? (
                      <p className="text-xs text-gray-200 leading-snug">
                        {t(
                          'bestiary.analyze_hint',
                          'Analyze in combat, trigger elemental hits, or defeat specimens to reveal affinities, roles, and moves.'
                        )}
                      </p>
                    ) : (
                      <div className="flex flex-wrap items-center gap-1.5 font-mono">
                        {weaknesses.map((elem) => (
                          <span
                            key={`w-${elem}`}
                            className="hk-chip text-[11px] bg-rose-950/65 text-rose-200 border border-rose-700/55 font-semibold"
                          >
                            {resolveElementLabel(t, elem, elemScenario)}
                          </span>
                        ))}
                        {roles.map((roleId) => (
                          <span
                            key={roleId}
                            className="hk-chip text-[11px] bg-cyan-950/60 text-cyan-200 border border-cyan-700/50"
                          >
                            {getRoleLabel(t, roleId)}
                          </span>
                        ))}
                      </div>
                    )}

                    <div className="pt-1.5 border-t border-fantasy-border/25">
                      <button
                        type="button"
                        onClick={() => setFullViewSpeciesId(entry.species_id)}
                        className="hk-btn hk-btn-ghost text-xs border border-fantasy-accent/45 text-fantasy-accent gap-1.5 py-1 px-2.5"
                      >
                        <Maximize2 size={13} aria-hidden="true" />
                        <span>{t('codex.full_view', 'Full View')}</span>
                      </button>
                    </div>
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>

      {/* Tier 3: Full View Modal */}
      <CodexBestiaryModal
        isOpen={Boolean(activeFullEntry)}
        onClose={() => setFullViewSpeciesId(null)}
        entry={activeFullEntry}
        scenario={scenario}
        defaultGenreFamily={bestiary.genre_family}
        includeAllGenres={effIncludeAllGenres}
        t={t}
      />
    </div>
  );
};

export default BestiarySubTab;

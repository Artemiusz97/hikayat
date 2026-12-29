import { useState, useMemo } from 'react';
import { useTranslation } from 'react-i18next';
import {
  Award,
  ChevronDown,
  ChevronRight,
  Eye,
  Lock,
  Search,
  Shield,
  Sparkles,
} from 'lucide-react';
import { resolveElementLabel } from '../../../utils/equipmentLabels';

const STAGE_STYLES = {
  mastered: {
    badge: 'bg-amber-950/75 text-amber-200 border-amber-500/70',
    card: 'bg-amber-950/15 border-amber-600/55 hover:border-amber-400/75',
    icon: Award,
    iconClass: 'text-amber-300',
  },
  analyzed: {
    badge: 'bg-cyan-950/70 text-cyan-300 border-cyan-600/60',
    card: 'bg-cyan-950/15 border-cyan-700/50 hover:border-cyan-500/70',
    icon: Shield,
    iconClass: 'text-cyan-300',
  },
  sighted: {
    badge: 'bg-emerald-950/60 text-emerald-300 border-emerald-700/55',
    card: 'bg-emerald-950/10 border-emerald-800/50 hover:border-emerald-600/70',
    icon: Eye,
    iconClass: 'text-emerald-300',
  },
  undiscovered: {
    badge: 'bg-neutral-900/80 text-gray-500 border-neutral-700/60',
    card: 'bg-black/40 border-neutral-800/80 opacity-85',
    icon: Lock,
    iconClass: 'text-gray-500',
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
  archiveMode = undefined,
  onChangeArchiveMode = null,
  includeAllGenres = undefined,
  onToggleIncludeAllGenres = null,
  scenario = null,
  searchQuery = undefined,
  onSearchQueryChange = null,
  showSearchInput = true,
}) => {
  const { t } = useTranslation();
  const [internalArchiveMode, setInternalArchiveMode] = useState(
    bestiary?.archive_mode === 'account' ? 'account' : 'session'
  );
  const [internalAllGenres, setInternalAllGenres] = useState(
    Boolean(bestiary?.include_all_genres)
  );
  const [internalSearch, setInternalSearch] = useState(
    searchQuery !== undefined && searchQuery !== null ? String(searchQuery) : ''
  );
  const [stageFilter, setStageFilter] = useState('all'); // 'all' | 'mastered' | 'analyzed' | 'sighted' | 'undiscovered'
  const [expandedSpeciesId, setExpandedSpeciesId] = useState(null);

  const effArchiveMode = archiveMode !== undefined && archiveMode !== null
    ? archiveMode
    : internalArchiveMode;
  const effIncludeAllGenres = includeAllGenres !== undefined && includeAllGenres !== null
    ? Boolean(includeAllGenres)
    : internalAllGenres;
  const isSearchControlled =
    searchQuery !== undefined &&
    searchQuery !== null &&
    typeof onSearchQueryChange === 'function';
  const effSearchQuery = isSearchControlled ? searchQuery : internalSearch;

  const handleArchiveMode = (nextMode) => {
    const normalized = nextMode === 'account' ? 'account' : 'session';
    if (archiveMode === undefined || archiveMode === null) {
      setInternalArchiveMode(normalized);
    }
    onChangeArchiveMode?.(normalized);
  };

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
      <div className="p-4 rounded-lg bg-black/40 border border-fantasy-border/50 text-center text-xs text-gray-400">
        {t('bestiary.loading', 'Consulting field dossier...')}
      </div>
    );
  }

  const headerTitle = bestiary.tab_label || t('bestiary.tab_bestiary', 'Bestiary');

  return (
    <div className="space-y-2.5 min-w-0">
      {/* Dual-layer archive toggle & genre scope */}
      <div className="flex flex-wrap items-center justify-between gap-1.5">
        <div
          role="group"
          aria-label={t('bestiary.archive_mode_aria', 'Archive scope')}
          className="flex flex-wrap gap-1"
        >
          <button
            type="button"
            aria-pressed={effArchiveMode === 'session'}
            onClick={() => handleArchiveMode('session')}
            className={`px-2 py-1 rounded text-[10px] font-mono uppercase tracking-wider border transition-colors cursor-pointer leading-snug ${
              effArchiveMode === 'session'
                ? 'bg-emerald-950/70 text-emerald-200 border-emerald-500/70 font-bold'
                : 'bg-black/45 text-gray-400 border-neutral-800 hover:text-gray-200'
            }`}
          >
            {t('bestiary.archive_session', 'This Campaign')}
          </button>
          <button
            type="button"
            aria-pressed={effArchiveMode === 'account'}
            onClick={() => handleArchiveMode('account')}
            className={`px-2 py-1 rounded text-[10px] font-mono uppercase tracking-wider border transition-colors cursor-pointer leading-snug ${
              effArchiveMode === 'account'
                ? 'bg-amber-950/70 text-amber-200 border-amber-500/70 font-bold'
                : 'bg-black/45 text-gray-400 border-neutral-800 hover:text-gray-200'
            }`}
          >
            {t('bestiary.archive_account', 'Account Archive')}
          </button>
        </div>

        <div
          role="group"
          aria-label={t('bestiary.genre_scope_aria', 'Genre filter')}
          className="flex flex-wrap gap-1"
        >
          <button
            type="button"
            aria-pressed={!effIncludeAllGenres}
            onClick={() => handleGenreScope(false)}
            className={`px-2 py-1 rounded text-[10px] font-mono border transition-colors cursor-pointer leading-snug ${
              !effIncludeAllGenres
                ? 'bg-fantasy-accent/20 text-fantasy-accent border-fantasy-accent/60 font-bold'
                : 'bg-black/45 text-gray-400 border-neutral-800 hover:text-gray-200'
            }`}
          >
            {t('bestiary.current_genre', 'Current Genre')}
          </button>
          <button
            type="button"
            aria-pressed={effIncludeAllGenres}
            onClick={() => handleGenreScope(true)}
            className={`px-2 py-1 rounded text-[10px] font-mono border transition-colors cursor-pointer leading-snug ${
              effIncludeAllGenres
                ? 'bg-cyan-950/70 text-cyan-200 border-cyan-500/60 font-bold'
                : 'bg-black/45 text-gray-400 border-neutral-800 hover:text-gray-200'
            }`}
          >
            {t('bestiary.all_genres', 'All Genres')}
          </button>
        </div>
      </div>

      {effArchiveMode === 'account' && (
        <div className="px-2.5 py-1.5 rounded bg-amber-950/25 border border-amber-700/45 text-[10.5px] text-amber-200/90 leading-snug">
          {t(
            'bestiary.account_readonly_hint',
            'Read-only lifetime archive — combat mastery perks apply only within the active campaign.'
          )}
        </div>
      )}

      {/* Progress summary card */}
      <div className="p-2.5 rounded-lg bg-gradient-to-r from-amber-950/25 via-black/60 to-emerald-950/20 border border-amber-700/40 space-y-1.5">
        <div className="flex flex-wrap items-center justify-between gap-1.5 text-[11px]">
          <span className="font-bold text-amber-200 uppercase tracking-wider flex items-center gap-1.5 leading-snug">
            <Sparkles size={12} className="text-amber-400 shrink-0" />
            <span>{headerTitle}</span>
          </span>
          <span className="font-mono text-gray-200 font-bold">
            [{discoveredCount}/{totalCount}] ({pctDiscovered}%)
          </span>
        </div>
        <div className="h-1.5 w-full bg-black/80 rounded-full overflow-hidden border border-amber-900/50">
          <div
            className="h-full bg-gradient-to-r from-emerald-500 via-cyan-400 to-amber-400 transition-all duration-500"
            style={{ width: `${Math.max(discoveredCount > 0 ? 3 : 0, pctDiscovered)}%` }}
          />
        </div>
        <div className="flex flex-wrap items-center justify-between gap-x-2 gap-y-0.5 text-[10px] font-mono text-gray-400">
          <span>{t('bestiary.stage_sighted', 'Sighted')}: {sightedCount}</span>
          <span>{t('bestiary.stage_analyzed', 'Analyzed')}: {analyzedCount}</span>
          <span className="text-amber-300/90">{t('bestiary.stage_mastered', 'Mastered')}: {masteredCount}</span>
        </div>
      </div>

      {/* Search input */}
      {showSearchInput && (
        <div className="relative">
          <Search size={12} className="absolute left-2.5 top-2 text-gray-500 pointer-events-none" />
          <input
            type="text"
            aria-label={t('bestiary.search_placeholder', 'Search species, roles, habitats...')}
            placeholder={t('bestiary.search_placeholder', 'Search species, roles, habitats...')}
            value={effSearchQuery}
            onChange={(e) => handleSearchChange(e.target.value)}
            className="w-full bg-black/60 border border-fantasy-border/60 pl-7 pr-2.5 py-1 rounded text-xs text-gray-200 placeholder-gray-500 focus:outline-none focus:border-fantasy-accent/50"
          />
        </div>
      )}

      {/* Stage filter pills */}
      <div className="flex flex-wrap gap-1 text-[10px] font-mono">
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
                : 'bg-black/40 text-gray-400 border-neutral-800 hover:text-gray-200'
            }`}
          >
            {item.label}
          </button>
        ))}
      </div>

      {/* Species cards */}
      <div className="space-y-2">
        {filteredEntries.length === 0 ? (
          <div className="p-4 rounded-lg bg-black/40 border border-neutral-800 text-center text-xs text-gray-400 italic">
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
            const showLiveMasteryPerk = isMastered && effArchiveMode === 'session' && entry.mastery_perk_active !== false;
            const isExpanded = !isUndiscovered && expandedSpeciesId === entry.species_id;
            const elemScenario = scenario || entry.genre_family || bestiary.genre_family;
            const habitats = Array.isArray(entry.biomes) ? entry.biomes.map(formatToken).filter(Boolean) : [];
            const weaknesses = Array.isArray(entry.weaknesses) ? entry.weaknesses.filter(Boolean) : [];
            const resistances = Array.isArray(entry.resistances) ? entry.resistances.filter(Boolean) : [];
            const immunities = Array.isArray(entry.immunities) ? entry.immunities.filter(Boolean) : [];
            const roles = Array.isArray(entry.allowed_roles) ? entry.allowed_roles.filter(Boolean) : [];
            const moves = Array.isArray(entry.observed_moves)
              ? entry.observed_moves.map(resolveMoveLabel).filter(Boolean)
              : [];
            const salvage = Array.isArray(entry.salvage_drops) ? entry.salvage_drops.filter(Boolean) : [];

            if (isUndiscovered) {
              return (
                <div
                  key={entry.species_id}
                  className={`p-2.5 rounded-lg border ${style.card} flex flex-wrap items-center justify-between gap-2`}
                >
                  <div className="min-w-0 flex-1 space-y-0.5">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <Lock size={11} className="text-gray-500 shrink-0" />
                      <span className="font-mono font-bold text-xs text-gray-400 tracking-widest">???</span>
                      {effIncludeAllGenres && entry.genre_family && (
                        <span className="text-[9.5px] font-mono px-1.5 py-0.5 rounded bg-neutral-900 text-gray-400 border border-neutral-800 leading-snug">
                          {formatToken(entry.genre_family)}
                        </span>
                      )}
                    </div>
                    <div className="text-[10.5px] text-gray-500 leading-snug">
                      {t('bestiary.habitat_label', 'Habitat')}:{' '}
                      {habitats.length > 0 ? habitats.join(', ') : t('bestiary.unknown_habitat', 'Unknown territory')}
                    </div>
                    <div className="text-[10px] text-gray-600 italic leading-snug">
                      {t('bestiary.undiscovered_hint', 'Encounter or investigate to record this species.')}
                    </div>
                  </div>
                  <span className={`text-[9px] font-mono uppercase px-1.5 py-0.5 rounded border shrink-0 leading-snug ${style.badge}`}>
                    {getStageLabel(t, 'undiscovered')}
                  </span>
                </div>
              );
            }

            return (
              <div key={entry.species_id} className={`rounded-lg border transition-all ${style.card}`}>
                <button
                  type="button"
                  aria-expanded={isExpanded}
                  onClick={() => setExpandedSpeciesId(isExpanded ? null : entry.species_id)}
                  className="w-full p-2.5 text-left flex items-start justify-between gap-2 cursor-pointer"
                >
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <StageIcon size={12} className={`${style.iconClass} shrink-0`} />
                      <span className="font-rpg font-bold text-xs sm:text-sm text-gray-100 leading-snug">
                        {entry.name}
                      </span>
                      <span className={`text-[9px] font-mono uppercase px-1.5 py-0.5 rounded border font-bold leading-snug ${style.badge}`}>
                        {getStageLabel(t, stage)}
                      </span>
                      {effIncludeAllGenres && entry.genre_family && (
                        <span className="text-[9px] font-mono px-1.5 py-0.5 rounded bg-neutral-900/90 text-gray-300 border border-neutral-700/70 leading-snug">
                          {formatToken(entry.genre_family)}
                        </span>
                      )}
                    </div>

                    {showLiveMasteryPerk && (
                      <div className="inline-flex flex-wrap items-center gap-1 px-1.5 py-0.5 rounded bg-emerald-950/65 text-emerald-200 border border-emerald-500/60 text-[9.5px] font-mono font-bold leading-snug">
                        <Award size={10} className="text-amber-300 shrink-0" />
                        <span>
                          {t(
                            'bestiary.mastery_perk_active',
                            'Round-1 Weakness Recognition · +5% Crit / +1 Parley Active'
                          )}
                        </span>
                      </div>
                    )}

                    {isMastered && !showLiveMasteryPerk && (
                      <div className="inline-flex flex-wrap items-center gap-1 px-1.5 py-0.5 rounded bg-amber-950/45 text-amber-200/90 border border-amber-700/50 text-[9.5px] font-mono leading-snug">
                        <Award size={10} className="text-amber-300 shrink-0" />
                        <span>
                          {t(
                            'bestiary.mastery_archive_note',
                            'Lifetime Mastery — active combat perks apply per campaign.'
                          )}
                        </span>
                      </div>
                    )}

                    <div className="flex flex-wrap gap-x-2 gap-y-0.5 text-[10px] font-mono text-gray-400 leading-snug">
                      <span>{t('bestiary.sightings_label', 'Sighted')}: {entry.times_sighted || 0}</span>
                      <span>{t('bestiary.defeats_label', 'Defeated')}: {entry.times_defeated || 0}</span>
                      <span>{t('bestiary.pacified_label', 'Pacified')}: {entry.times_pacified || 0}</span>
                    </div>
                  </div>
                  <div className="text-gray-400 shrink-0 mt-0.5">
                    {isExpanded ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                  </div>
                </button>

                {isExpanded && (
                  <div className="px-3 pb-3 pt-2 border-t border-white/10 space-y-2.5 text-xs bg-black/40 rounded-b-lg">
                    {entry.lore && (
                      <p className="text-gray-300 leading-relaxed text-[11.5px]">{entry.lore}</p>
                    )}

                    <div className="flex flex-wrap gap-1 text-[9.5px] font-mono">
                      {entry.body_plan && entry.body_plan !== 'unknown' && (
                        <span className="px-1.5 py-0.5 rounded bg-neutral-900/80 text-gray-300 border border-neutral-700/70 leading-snug">
                          {t('bestiary.body_plan_label', 'Body Plan')}: {formatToken(entry.body_plan)}
                        </span>
                      )}
                      {entry.gear_mode && entry.gear_mode !== 'unknown' && (
                        <span className="px-1.5 py-0.5 rounded bg-neutral-900/80 text-gray-300 border border-neutral-700/70 leading-snug">
                          {t('bestiary.gear_mode_label', 'Equipment')}: {formatToken(entry.gear_mode)}
                        </span>
                      )}
                      {entry.size_class && entry.size_class !== 'unknown' && (
                        <span className="px-1.5 py-0.5 rounded bg-neutral-900/80 text-gray-300 border border-neutral-700/70 leading-snug">
                          {t('bestiary.size_label', 'Size')}: {formatToken(entry.size_class)}
                        </span>
                      )}
                      {entry.locomotion && entry.locomotion !== 'unknown' && (
                        <span className="px-1.5 py-0.5 rounded bg-neutral-900/80 text-gray-300 border border-neutral-700/70 leading-snug">
                          {t('bestiary.locomotion_label', 'Movement')}: {formatToken(entry.locomotion)}
                        </span>
                      )}
                    </div>

                    <div className="text-[10.5px] font-mono text-gray-400 leading-snug">
                      {t('bestiary.habitat_label', 'Habitat')}:{' '}
                      <span className="text-gray-200">
                        {habitats.length > 0 ? habitats.join(', ') : t('bestiary.unknown_habitat', 'Unknown territory')}
                      </span>
                    </div>

                    {!isAnalyzed ? (
                      <div className="p-2 rounded bg-neutral-900/80 border border-neutral-700/60 text-[11px] text-gray-400 leading-snug">
                        {t(
                          'bestiary.analyze_hint',
                          'Analyze in combat, trigger elemental hits, or defeat specimens to reveal affinities, roles, and moves.'
                        )}
                      </div>
                    ) : (
                      <>
                        <div className="space-y-1.5 p-2 rounded bg-black/50 border border-neutral-800 text-[10.5px] font-mono">
                          <div className="flex flex-wrap items-center gap-1">
                            <span className="text-gray-400">{t('bestiary.weaknesses_label', 'Weaknesses')}:</span>
                            {weaknesses.length > 0 ? (
                              weaknesses.map((elem) => (
                                <span
                                  key={`w-${elem}`}
                                  className="px-1.5 py-0.5 rounded bg-rose-950/65 text-rose-200 border border-rose-700/55 font-bold leading-snug"
                                >
                                  {resolveElementLabel(t, elem, elemScenario)}
                                </span>
                              ))
                            ) : (
                              <span className="text-gray-500">{t('bestiary.none_recorded', 'None')}</span>
                            )}
                          </div>
                          <div className="flex flex-wrap items-center gap-1">
                            <span className="text-gray-400">{t('bestiary.resistances_label', 'Resistances')}:</span>
                            {resistances.length > 0 ? (
                              resistances.map((elem) => (
                                <span
                                  key={`r-${elem}`}
                                  className="px-1.5 py-0.5 rounded bg-sky-950/65 text-sky-200 border border-sky-700/55 leading-snug"
                                >
                                  {resolveElementLabel(t, elem, elemScenario)}
                                </span>
                              ))
                            ) : (
                              <span className="text-gray-500">{t('bestiary.none_recorded', 'None')}</span>
                            )}
                          </div>
                          <div className="flex flex-wrap items-center gap-1">
                            <span className="text-gray-400">{t('bestiary.immunities_label', 'Immunities')}:</span>
                            {immunities.length > 0 ? (
                              immunities.map((elem) => (
                                <span
                                  key={`i-${elem}`}
                                  className="px-1.5 py-0.5 rounded bg-purple-950/65 text-purple-200 border border-purple-700/55 leading-snug"
                                >
                                  {resolveElementLabel(t, elem, elemScenario)}
                                </span>
                              ))
                            ) : (
                              <span className="text-gray-500">{t('bestiary.none_recorded', 'None')}</span>
                            )}
                          </div>
                        </div>

                        {roles.length > 0 && (
                          <div className="flex flex-wrap items-center gap-1 text-[10px] font-mono">
                            <span className="text-gray-400">{t('bestiary.typical_roles_label', 'Combat Roles')}:</span>
                            {roles.map((roleId) => (
                              <span
                                key={roleId}
                                className="px-1.5 py-0.5 rounded bg-cyan-950/60 text-cyan-200 border border-cyan-700/50 leading-snug"
                              >
                                {getRoleLabel(t, roleId)}
                              </span>
                            ))}
                          </div>
                        )}

                        {moves.length > 0 && (
                          <div className="flex flex-wrap items-center gap-1 text-[10px] font-mono">
                            <span className="text-gray-400">{t('bestiary.observed_moves_label', 'Observed Moves')}:</span>
                            {moves.map((mv) => (
                              <span
                                key={mv}
                                className="px-1.5 py-0.5 rounded bg-amber-950/55 text-amber-200 border border-amber-700/50 leading-snug"
                              >
                                {mv}
                              </span>
                            ))}
                          </div>
                        )}

                        {isMastered && (
                          <div className="pt-1.5 border-t border-neutral-800 space-y-1 text-[10.5px] font-mono">
                            <div className="text-amber-300/90">
                              {t('bestiary.highest_tier_label', 'Highest Tier')}: T{entry.highest_tier_seen || 1}
                            </div>
                            {salvage.length > 0 && (
                              <div className="flex flex-wrap items-center gap-1">
                                <span className="text-gray-400">
                                  {t('bestiary.salvage_drops_label', 'Salvage & Loot Profile')}:
                                </span>
                                {salvage.map((drop) => (
                                  <span
                                    key={drop}
                                    className="px-1.5 py-0.5 rounded bg-emerald-950/55 text-emerald-200 border border-emerald-700/50 leading-snug"
                                  >
                                    {drop}
                                  </span>
                                ))}
                              </div>
                            )}
                          </div>
                        )}
                      </>
                    )}
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>
    </div>
  );
};

export default BestiarySubTab;

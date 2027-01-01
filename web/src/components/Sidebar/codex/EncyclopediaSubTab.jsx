import { useState, useMemo } from 'react';
import { useTranslation } from 'react-i18next';
import {
  AlertTriangle,
  Archive,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Compass,
  Eye,
  Lock,
  MapPin,
  Maximize2,
  Scroll,
  Shield,
  Sparkles,
} from 'lucide-react';
import { formatCleanLocation } from '../../../utils/locationFormat';
import { resolveElementLabel } from '../../../utils/equipmentLabels';
import CodexEncyclopediaModal from './CodexEncyclopediaModal';

const STAGE_STYLES = {
  contained: {
    badge: 'bg-emerald-950/70 text-emerald-200 border-emerald-600/60',
    card: 'border-emerald-700/50 hover:border-emerald-500/70',
    icon: CheckCircle2,
  },
  verified: {
    badge: 'bg-cyan-950/70 text-cyan-200 border-cyan-600/60',
    card: 'border-cyan-700/50 hover:border-cyan-500/70',
    icon: Shield,
  },
  sighted: {
    badge: 'bg-amber-950/70 text-amber-200 border-amber-600/60',
    card: 'border-amber-700/50 hover:border-amber-500/70',
    icon: Eye,
  },
  undiscovered: {
    badge: 'text-gray-300 border-fantasy-border/50',
    card: 'border-fantasy-border/30',
    icon: Lock,
  },
};

const formatTag = (val) => {
  if (!val) return '';
  return String(val).replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
};

const isDisguisedUnverifiedEntry = (entry) => {
  if (!entry) return false;
  const stage = entry.unlock_stage || 'undiscovered';
  const isFullUnlocked = stage === 'verified' || stage === 'contained' || Boolean(entry.debug_revealed);
  if (isFullUnlocked) return false;
  return Boolean(
    entry.is_disguised ||
    entry.has_disguise ||
    entry.tradition_key === 'unknown' ||
    entry.form === 'unknown'
  );
};

const EncyclopediaSubTab = ({
  encyclopedia,
  searchQuery = '',
  scenario = 'anomalous_incursions',
}) => {
  const { t } = useTranslation();
  const [viewMode, setViewMode] = useState('folklore'); // 'folklore' | 'sites' | 'field_log'
  const [traditionFilter, setTraditionFilter] = useState('all');
  const [stageFilter, setStageFilter] = useState('all'); // 'all' | 'discovered' | 'contained' | 'undiscovered'
  const [siteFilter, setSiteFilter] = useState('all'); // 'all' | 'stabilized' | 'uncontained' | 'unvisited'
  const [expandedId, setExpandedId] = useState(null);
  const [fullViewSelection, setFullViewSelection] = useState(null); // { kind, key }

  const codexEntries = useMemo(
    () => (
      Array.isArray(encyclopedia?.folklore_codex)
        ? encyclopedia.folklore_codex
        : (Array.isArray(encyclopedia?.codex_entries) ? encyclopedia.codex_entries : [])
    ),
    [encyclopedia?.folklore_codex, encyclopedia?.codex_entries]
  );
  const traditions = Array.isArray(encyclopedia?.traditions) ? encyclopedia.traditions : [];
  const fieldLog = useMemo(
    () => (Array.isArray(encyclopedia?.field_log) ? encyclopedia.field_log : []),
    [encyclopedia?.field_log]
  );
  const vaultLog = useMemo(
    () => (Array.isArray(encyclopedia?.vault_log) ? encyclopedia.vault_log : []),
    [encyclopedia?.vault_log]
  );
  const vaultReqs = Array.isArray(encyclopedia?.vault_requisitions) ? encyclopedia.vault_requisitions : [];
  const siteRegistry = encyclopedia?.site_registry || null;
  const siteCards = useMemo(
    () => (Array.isArray(siteRegistry?.sites) ? siteRegistry.sites : []),
    [siteRegistry?.sites]
  );
  const stabCount = Number(siteRegistry?.stabilized_count || 0);
  const totalSiteCount = Number(siteRegistry?.total_sites || 36);
  const chargesUsed = Number(siteRegistry?.resonator_charges_used || 0);
  const chargesMax = Number(siteRegistry?.resonator_charges_max || 3);
  const siteMilestones = Array.isArray(siteRegistry?.milestones) ? siteRegistry.milestones : [];

  const totalCount = encyclopedia?.total_folklore_count || codexEntries.length || 50;
  const discoveredCount = encyclopedia?.discovered_count ?? encyclopedia?.codex_discovered_count ?? 0;
  const verifiedCount = encyclopedia?.verified_count || 0;
  const containedCount = encyclopedia?.contained_count || 0;
  const pctDiscovered = totalCount > 0 ? Math.min(100, Math.round((discoveredCount / totalCount) * 100)) : 0;

  const qNorm = String(searchQuery || '').trim().toLowerCase();

  const filteredCodex = useMemo(() => {
    return codexEntries.filter((entry) => {
      const disguised = isDisguisedUnverifiedEntry(entry);
      if (traditionFilter !== 'all') {
        if (disguised) return false;
        if (entry.tradition_key !== traditionFilter && entry.tradition !== traditionFilter) {
          return false;
        }
      }
      const st = entry.unlock_stage || 'undiscovered';
      if (stageFilter === 'discovered' && st === 'undiscovered') return false;
      if (stageFilter === 'contained' && st !== 'contained') return false;
      if (stageFilter === 'undiscovered' && st !== 'undiscovered') return false;

      if (!qNorm) return true;
      const isFull = st === 'verified' || st === 'contained' || Boolean(entry.debug_revealed);
      const disguisedTitle =
        entry.public_name ||
        entry.disguise_alias ||
        (entry.is_disguised ? '' : entry.name);
      const hay = (
        disguised
          ? [disguisedTitle, entry.disguise_alias, entry.sensory_omen]
          : isFull
            ? [
                entry.name,
                entry.subtitle,
                entry.tradition_label,
                entry.hint,
                entry.lore_summary,
                entry.taboo_name,
                resolveElementLabel(t, entry.primary_element, scenario),
              ]
            : [entry.name, entry.subtitle, entry.tradition_label, entry.hint, entry.sensory_omen]
      )
        .filter(Boolean)
        .join(' ')
        .toLowerCase();
      return hay.includes(qNorm);
    });
  }, [codexEntries, traditionFilter, stageFilter, qNorm, scenario, t]);

  const filteredFieldLog = useMemo(() => {
    const indexed = fieldLog.map((item, idx) => ({
      ...item,
      _logKey: `${item.blueprint_id || item.name || idx}-${idx}`,
    }));
    if (!qNorm) return indexed;
    return indexed.filter((item) => {
      const hay = [item.name, item.public_name, item.location, item.status, item.codex_id]
        .filter(Boolean)
        .join(' ')
        .toLowerCase();
      return hay.includes(qNorm);
    });
  }, [fieldLog, qNorm]);

  const filteredVaultLog = useMemo(() => {
    const indexed = vaultLog.map((item, i) => ({
      ...item,
      _vaultKey: `${item.incursion_id || item.entity_name || i}-${i}`,
    }));
    if (!qNorm) return indexed;
    return indexed.filter((item) => {
      const hay = [
        item.entity_name,
        item.name,
        item.category_tag,
        item.captured_at,
        item.location,
        item.resolution_method,
        item.resolution_mode,
        item.vault_facility,
      ]
        .filter(Boolean)
        .join(' ')
        .toLowerCase();
      return hay.includes(qNorm);
    });
  }, [vaultLog, qNorm]);

  const filteredSites = useMemo(() => {
    return siteCards.filter((s) => {
      if (siteFilter === 'stabilized' && !s.pacified) return false;
      if (siteFilter === 'uncontained' && (s.pacified || !s.visited)) return false;
      if (siteFilter === 'unvisited' && s.visited) return false;
      if (!qNorm) return true;
      const hay = [s.name, s.horror_subgenre, s.domain_rule_name, s.element, s.badge]
        .filter(Boolean)
        .join(' ')
        .toLowerCase();
      return hay.includes(qNorm);
    });
  }, [siteCards, siteFilter, qNorm]);

  const resolvedModalSelection = useMemo(() => {
    if (!fullViewSelection?.kind || !fullViewSelection?.key) return null;
    const { kind, key } = fullViewSelection;
    if (kind === 'folklore') {
      const entry = codexEntries.find((e, idx) => (e.codex_id || `entry_${idx}`) === key);
      return entry ? { kind, entry } : null;
    }
    if (kind === 'site') {
      const entry = siteCards.find((s) => s.site_id === key);
      return entry ? { kind, entry } : null;
    }
    if (kind === 'vault') {
      const entry = vaultLog.find((v, i) => `${v.incursion_id || v.entity_name || i}-${i}` === key);
      return entry ? { kind, entry } : null;
    }
    if (kind === 'field_log') {
      const entry = fieldLog.find((l, i) => `${l.blueprint_id || l.name || i}-${i}` === key);
      return entry ? { kind, entry } : null;
    }
    return null;
  }, [fullViewSelection, codexEntries, siteCards, vaultLog, fieldLog]);

  if (!encyclopedia) {
    return (
      <div className="p-4 rounded-lg border border-fantasy-border/40 text-center text-xs text-gray-300">
        {t('codex.encyclopedia_loading', 'Synchronizing Anomaly & Folklore Archive...')}
      </div>
    );
  }

  return (
    <div className="space-y-3">
      {/* Sub-switcher: Folklore Codex | Field Log & Vault | Quarantine Sites */}
      <div className="flex flex-wrap gap-1 pb-2 border-b border-fantasy-border/30">
        <button
          type="button"
          onClick={() => setViewMode('folklore')}
          className={`flex-1 flex items-center justify-center gap-1.5 py-1.5 px-2 rounded text-[11px] font-semibold uppercase tracking-wider transition-colors cursor-pointer leading-snug ${
            viewMode === 'folklore'
              ? 'bg-amber-950/60 text-amber-200 border border-amber-600/50'
              : 'text-gray-300 hover:text-gray-100'
          }`}
        >
          <Scroll size={12} className="shrink-0" aria-hidden="true" />
          <span>
            {t('codex.folklore_codex', 'Folklore Codex')} [{discoveredCount}/{totalCount}]
          </span>
        </button>

        <button
          type="button"
          onClick={() => setViewMode('field_log')}
          className={`flex-1 flex items-center justify-center gap-1.5 py-1.5 px-2 rounded text-[11px] font-semibold uppercase tracking-wider transition-colors cursor-pointer leading-snug ${
            viewMode === 'field_log'
              ? 'bg-cyan-950/60 text-cyan-200 border border-cyan-600/50'
              : 'text-gray-300 hover:text-gray-100'
          }`}
        >
          <Archive size={12} className="shrink-0" aria-hidden="true" />
          <span>
            {t('codex.field_log_vault', 'Field Log & Vault')} [{fieldLog.length + vaultLog.length}]
          </span>
        </button>

        {siteCards.length > 0 && (
          <button
            type="button"
            onClick={() => setViewMode('sites')}
            className={`flex-1 flex items-center justify-center gap-1.5 py-1.5 px-2 rounded text-[11px] font-semibold uppercase tracking-wider transition-colors cursor-pointer leading-snug ${
              viewMode === 'sites'
                ? 'bg-emerald-950/60 text-emerald-200 border border-emerald-600/50'
                : 'text-gray-300 hover:text-gray-100'
            }`}
          >
            <AlertTriangle size={12} className="shrink-0" aria-hidden="true" />
            <span>
              {t('codex.quarantine_sites', 'Quarantine Sites')} [{stabCount}/{totalSiteCount}]
            </span>
          </button>
        )}
      </div>

      {viewMode === 'sites' ? (
        <div className="space-y-2.5">
          <div className="p-2.5 rounded-lg border border-emerald-700/40 space-y-1.5">
            <div className="flex flex-wrap items-center justify-between gap-1 text-xs">
              <span className="font-semibold text-emerald-200 uppercase tracking-wider flex items-center gap-1.5">
                <Shield size={13} className="text-emerald-300 shrink-0" aria-hidden="true" />
                <span>{t('codex.site_registry_title', 'Quarantine Site Reclamation Grid')}</span>
              </span>
              <span className="font-mono text-gray-200 tabular-nums">
                <span className="text-emerald-200 font-semibold">{stabCount}</span>/{totalSiteCount}
              </span>
            </div>
            <div className="h-1.5 w-full bg-gray-900/70 rounded-full overflow-hidden border border-emerald-900/45">
              <div
                className="h-full bg-gradient-to-r from-amber-500 to-emerald-400 transition-all duration-500"
                style={{ width: `${Math.min(100, Math.round((stabCount / Math.max(1, totalSiteCount)) * 100))}%` }}
              />
            </div>
            <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] font-mono text-gray-300">
              <span>{t('codex.resonator_charges', 'Field Resonator Charges')}: {Math.max(0, chargesMax - chargesUsed)}/{chargesMax}</span>
              <span>{stabCount}/{totalSiteCount}</span>
            </div>
            {siteMilestones.length > 0 && (
              <div className="flex flex-wrap gap-1 pt-0.5">
                {siteMilestones.map((m) => (
                  <span
                    key={m.threshold}
                    title={m.reward}
                    className={`hk-chip text-[11px] font-mono border ${
                      m.unlocked
                        ? 'bg-emerald-950/70 text-emerald-200 border-emerald-500/60 font-semibold'
                        : 'text-gray-300 border-fantasy-border/40'
                    }`}
                  >
                    {m.unlocked ? '✓ ' : ''}{m.threshold}/{totalSiteCount}
                  </span>
                ))}
              </div>
            )}
          </div>

          <div className="flex flex-wrap gap-1 text-[11px] font-mono">
            {[
              { id: 'all', label: t('codex.filter_all_sites', 'All Sites') },
              { id: 'stabilized', label: t('codex.filter_stabilized', 'Stabilized') },
              { id: 'uncontained', label: t('codex.filter_uncontained', 'Uncontained') },
              { id: 'unvisited', label: t('codex.filter_unvisited', 'Unreconnoitered') },
            ].map((f) => (
              <button
                key={f.id}
                type="button"
                aria-pressed={siteFilter === f.id}
                onClick={() => setSiteFilter(f.id)}
                className={`px-2 py-0.5 rounded border transition-colors cursor-pointer leading-snug ${
                  siteFilter === f.id
                    ? 'bg-emerald-950/60 text-emerald-200 border-emerald-600/60 font-bold'
                    : 'text-gray-300 border-fantasy-border/40 hover:text-gray-100'
                }`}
              >
                {f.label}
              </button>
            ))}
          </div>

          <div className="space-y-1.5">
            {filteredSites.map((s) => {
              const rowKey = `site:${s.site_id}`;
              const isExpanded = expandedId === rowKey;
              return (
                <div
                  key={s.site_id}
                  className={`rounded-lg border transition-colors ${
                    s.pacified
                      ? 'border-emerald-700/50'
                      : s.status === 'night_shift'
                        ? 'border-fuchsia-700/50'
                        : s.visited
                          ? 'border-amber-700/50'
                          : 'border-fantasy-border/35'
                  }`}
                >
                  <div className="flex items-center gap-1.5 px-2.5 py-2">
                    <button
                      type="button"
                      aria-expanded={isExpanded}
                      onClick={() => setExpandedId(isExpanded ? null : rowKey)}
                      className="flex-1 min-w-0 text-left flex items-center justify-between gap-2 cursor-pointer rounded-md focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-fantasy-accent"
                    >
                      <span className="font-semibold text-xs text-gray-100 leading-snug break-words min-w-0">
                        {s.name}
                      </span>
                      <div className="flex items-center gap-1.5 shrink-0">
                        {s.badge && (
                          <span className="hk-chip text-[11px] font-mono border border-fantasy-border/50 text-gray-200">
                            {s.badge}
                          </span>
                        )}
                        <span className="text-gray-400" aria-hidden="true">
                          {isExpanded ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                        </span>
                      </div>
                    </button>

                    <button
                      type="button"
                      aria-label={t('codex.open_full_view_aria', {
                        name: s.name,
                        defaultValue: `Open full view for ${s.name}`,
                      })}
                      title={t('codex.full_view', 'Full View')}
                      onClick={() => setFullViewSelection({ kind: 'site', key: s.site_id })}
                      className="hk-icon-btn h-7 min-w-7 shrink-0 text-gray-300 hover:text-fantasy-accent"
                    >
                      <Maximize2 size={14} aria-hidden="true" />
                    </button>
                  </div>

                  {isExpanded && (
                    <div className="px-3 pb-3 pt-2 border-t border-fantasy-border/25 space-y-2 text-xs">
                      {s.domain_rule_name && (
                        <div className="text-xs text-amber-200 font-mono">
                          {t('codex.domain_rule_label', 'Domain Rule')}: {s.domain_rule_name}
                        </div>
                      )}
                      {s.ambient_summary && (
                        <p className="text-xs text-gray-200 leading-snug">{s.ambient_summary}</p>
                      )}
                      <div className="pt-1 border-t border-fantasy-border/25">
                        <button
                          type="button"
                          onClick={() => setFullViewSelection({ kind: 'site', key: s.site_id })}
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
            })}
          </div>
        </div>
      ) : viewMode === 'folklore' ? (
        <div className="space-y-2.5">
          {/* Campaign-only progress card */}
          <div className="p-2.5 rounded-lg border border-amber-700/40 space-y-1.5">
            <div className="flex flex-wrap items-center justify-between gap-1 text-xs">
              <span className="font-semibold text-amber-200 uppercase tracking-wider flex items-center gap-1.5 leading-snug">
                <Sparkles size={13} className="text-amber-300 shrink-0" aria-hidden="true" />
                <span>{t('codex.campaign_folklore_progress', 'Campaign Folklore Progress')}</span>
              </span>
              <span className="font-mono text-gray-200 tabular-nums">
                <span className="text-amber-200 font-semibold">{discoveredCount}</span>/{totalCount} ({pctDiscovered}%)
              </span>
            </div>
            <div className="h-1.5 w-full bg-gray-900/70 rounded-full overflow-hidden border border-amber-900/45">
              <div
                className="h-full bg-gradient-to-r from-amber-500 via-cyan-400 to-emerald-400 transition-all duration-500"
                style={{ width: `${Math.max(discoveredCount > 0 ? 3 : 0, pctDiscovered)}%` }}
              />
            </div>
            <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] font-mono text-gray-300">
              <span>{t('codex.sighted', 'Sighted')}: {discoveredCount}</span>
              <span>{t('codex.verified', 'Verified')}: {verifiedCount}</span>
              <span>{t('codex.contained', 'Contained')}: {containedCount}</span>
            </div>
          </div>

          {/* Tradition Filter Pills */}
          <div className="flex flex-wrap gap-1">
            <button
              type="button"
              aria-pressed={traditionFilter === 'all'}
              onClick={() => setTraditionFilter('all')}
              className={`px-2 py-0.5 rounded text-[11px] font-mono border transition-colors cursor-pointer ${
                traditionFilter === 'all'
                  ? 'bg-fantasy-accent/25 text-fantasy-accent border-fantasy-accent/60 font-bold'
                  : 'text-gray-300 border-fantasy-border/40 hover:text-gray-100'
              }`}
            >
              {t('quests.filter_all', 'All')}
            </button>
            {traditions.map((tr) => (
              <button
                key={tr.key}
                type="button"
                aria-pressed={traditionFilter === tr.key}
                onClick={() => setTraditionFilter(tr.key)}
                className={`px-2 py-0.5 rounded text-[11px] font-mono border transition-colors cursor-pointer ${
                  traditionFilter === tr.key
                    ? 'bg-amber-950/60 text-amber-200 border-amber-600/60 font-bold'
                    : 'text-gray-300 border-fantasy-border/40 hover:text-gray-100'
                }`}
              >
                {tr.label} ({tr.discovered}/{tr.total})
              </button>
            ))}
          </div>

          {/* Unlock Stage Filter */}
          <div className="flex flex-wrap gap-1 text-[11px] font-mono">
            {[
              { id: 'all', label: t('quests.filter_all', 'All') },
              { id: 'discovered', label: t('codex.discovered', 'Discovered') },
              { id: 'contained', label: t('codex.contained', 'Contained') },
              { id: 'undiscovered', label: t('codex.undiscovered', 'Undiscovered') },
            ].map((f) => (
              <button
                key={f.id}
                type="button"
                aria-pressed={stageFilter === f.id}
                onClick={() => setStageFilter(f.id)}
                className={`px-2 py-0.5 rounded border transition-colors cursor-pointer leading-snug ${
                  stageFilter === f.id
                    ? 'bg-cyan-950/60 text-cyan-200 border-cyan-600/60 font-bold'
                    : 'text-gray-300 border-fantasy-border/40 hover:text-gray-100'
                }`}
              >
                {f.label}
              </button>
            ))}
          </div>

          {/* Codex Entries List (3-tier: Compact -> Expanded -> Full View Modal) */}
          <div className="space-y-1.5">
            {filteredCodex.length === 0 ? (
              <div className="p-4 rounded-lg border border-fantasy-border/40 text-center text-xs text-gray-300 italic">
                {t('codex.no_folklore_matches', 'No folklore codex entries match the current filter.')}
              </div>
            ) : (
              filteredCodex.map((entry, idx) => {
                const stage = entry.unlock_stage || 'undiscovered';
                const style = STAGE_STYLES[stage] || STAGE_STYLES.undiscovered;
                const StageIcon = style.icon;
                const isUndiscovered = stage === 'undiscovered' && !entry.debug_revealed;
                const isFullUnlocked = stage === 'verified' || stage === 'contained' || Boolean(entry.debug_revealed);
                const isDisguisedCard = isDisguisedUnverifiedEntry(entry);
                const entryKey = entry.codex_id || `entry_${idx}`;
                const rowKey = `folklore:${entryKey}`;
                const isExpanded = expandedId === rowKey;
                const displayName = isDisguisedCard
                  ? (
                      entry.public_name ||
                      entry.disguise_alias ||
                      (entry.is_disguised ? t('scene.uncanny_stranger', 'Uncanny Stranger') : entry.name)
                    )
                  : entry.name;
                const combatRoleKey = String(entry.combat_role || '').trim().toLowerCase();
                const combatRoleLabel = combatRoleKey && combatRoleKey !== 'unknown'
                  ? t(`bestiary.roles.${combatRoleKey}`, { defaultValue: formatTag(combatRoleKey) })
                  : '';
                const relicLabel = String(
                  entry.weapon_relic_profile?.display_name ||
                  entry.weapon_relic_profile?.name ||
                  entry.relic_gear_name ||
                  ''
                ).trim();

                if (isUndiscovered) {
                  return (
                    <div key={entryKey} className={`rounded-lg border ${style.card}`}>
                      <button
                        type="button"
                        aria-expanded={isExpanded}
                        onClick={() => setExpandedId(isExpanded ? null : rowKey)}
                        className="w-full px-2.5 py-2 text-left flex items-center justify-between gap-2 cursor-pointer"
                      >
                        <div className="min-w-0 flex-1 flex flex-wrap items-center gap-1.5">
                          <Lock size={12} className="text-gray-400 shrink-0" aria-hidden="true" />
                          <span className="font-mono font-semibold text-xs text-gray-200 tracking-widest">???</span>
                          <span className="hk-chip text-[11px] font-mono text-gray-200 border border-fantasy-border/45 leading-snug">
                            {entry.tradition_label}
                          </span>
                        </div>
                        <div className="flex items-center gap-1.5 shrink-0">
                          <span className={`hk-chip text-[11px] font-mono uppercase border leading-snug ${style.badge}`}>
                            {t('codex.undiscovered', 'Undiscovered')}
                          </span>
                          <span className="text-gray-400" aria-hidden="true">
                            {isExpanded ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                          </span>
                        </div>
                      </button>

                      {isExpanded && entry.hint && (
                        <div className="px-3 pb-2.5 pt-2 border-t border-fantasy-border/25 text-xs text-gray-200 flex items-start gap-1.5 leading-snug">
                          <Compass size={12} className="shrink-0 mt-0.5 text-amber-300" aria-hidden="true" />
                          <span>{entry.hint}</span>
                        </div>
                      )}
                    </div>
                  );
                }

                return (
                  <div key={entryKey} className={`rounded-lg border transition-colors ${style.card}`}>
                    {/* Tier 1: Compact Row */}
                    <div className="flex items-center gap-1.5 px-2.5 py-2">
                      <button
                        type="button"
                        aria-expanded={isExpanded}
                        onClick={() => setExpandedId(isExpanded ? null : rowKey)}
                        className="flex-1 min-w-0 text-left flex items-center justify-between gap-2 cursor-pointer rounded-md focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-fantasy-accent"
                      >
                        <div className="min-w-0 flex-1 space-y-0.5">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <StageIcon size={13} className="text-amber-300 shrink-0" aria-hidden="true" />
                            <span className="font-rpg font-semibold text-xs sm:text-sm text-gray-100 leading-snug break-words">
                              {displayName}
                            </span>
                            <span className={`hk-chip text-[11px] font-mono uppercase border font-semibold leading-snug ${style.badge}`}>
                              {t(`codex.${stage}`, formatTag(stage))}
                            </span>
                          </div>
                          {!isDisguisedCard && entry.tradition_label && (
                            <div className="text-xs font-mono text-gray-300 leading-snug">
                              {entry.tradition_label}
                            </div>
                          )}
                        </div>
                        <span className="text-gray-400 shrink-0" aria-hidden="true">
                          {isExpanded ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                        </span>
                      </button>

                      <button
                        type="button"
                        aria-label={t('codex.open_full_view_aria', {
                          name: displayName,
                          defaultValue: `Open full view for ${displayName}`,
                        })}
                        title={t('codex.full_view', 'Full View')}
                        onClick={() => setFullViewSelection({ kind: 'folklore', key: entryKey })}
                        className="hk-icon-btn h-7 min-w-7 shrink-0 text-gray-300 hover:text-fantasy-accent"
                      >
                        <Maximize2 size={14} aria-hidden="true" />
                      </button>
                    </div>

                    {/* Tier 2: Inline Expanded View */}
                    {isExpanded && (
                      <div className="px-3 pb-3 pt-2 border-t border-fantasy-border/30 space-y-2 text-xs">
                        {!isDisguisedCard && (
                          <div className="flex flex-wrap items-center gap-1.5">
                            {entry.subtitle && <span className="italic text-amber-200">{entry.subtitle}</span>}
                            {entry.uniqueness === 'singular' && (
                              <span className="hk-chip text-[11px] font-mono bg-rose-950/60 text-rose-200 border border-rose-700/55">
                                {t('codex.singular_legend', 'Singular Legend')}
                              </span>
                            )}
                            {(entry.is_currently_contracted || entry.contracted_ever) && (
                              <span
                                className={`hk-chip text-[11px] font-mono border font-semibold ${
                                  entry.is_currently_contracted
                                    ? 'bg-rose-950/85 text-rose-200 border-rose-500/65'
                                    : 'bg-emerald-950/75 text-emerald-200 border-emerald-600/60'
                                }`}
                              >
                                {entry.is_currently_contracted ? t('contracts.currently_bound', 'Active Pact') : t('contracts.contracted_badge', 'Contracted')}
                              </span>
                            )}
                            {entry.folklore_recognition_active && (
                              <span
                                className="hk-chip text-[11px] font-mono bg-purple-950/80 text-purple-200 border border-purple-600/60 font-semibold"
                                title={t('codex.verification_tooltip', 'Prior verification reduces Stage 1 clue requirement by 1 on future encounters')}
                              >
                                {t('codex.folklore_recognition', 'Recognition (-1 Clue)')}
                              </span>
                            )}
                          </div>
                        )}

                        {isFullUnlocked && (
                          <div className="flex flex-wrap gap-1">
                            {combatRoleLabel && (
                              <span className="hk-chip text-[11px] font-mono bg-cyan-950/65 text-cyan-200 border border-cyan-700/55">
                                {t('codex.combat_role_label', 'Combat Role')}: {combatRoleLabel}
                              </span>
                            )}
                            {relicLabel && (
                              <span className="hk-chip text-[11px] font-mono bg-purple-950/65 text-purple-200 border border-purple-700/55">
                                {relicLabel}
                              </span>
                            )}
                            {entry.has_disguise && (
                              <span className="hk-chip text-[11px] font-mono bg-purple-950/60 text-purple-200 border border-purple-700/50">
                                {t('codex.tag_disguise', 'Disguise')}
                              </span>
                            )}
                            {entry.has_tether && (
                              <span className="hk-chip text-[11px] font-mono bg-amber-950/60 text-amber-200 border border-amber-700/50">
                                {t('codex.tag_vessel_tether', 'Vessel Tether')}
                              </span>
                            )}
                            {entry.has_dialogue_trap && (
                              <span className="hk-chip text-[11px] font-mono bg-rose-950/60 text-rose-200 border border-rose-700/50">
                                {t('codex.tag_riddle_trap', 'Riddle Trap')}
                              </span>
                            )}
                            {entry.has_omen_paradox && (
                              <span className="hk-chip text-[11px] font-mono bg-cyan-950/60 text-cyan-200 border border-cyan-700/50">
                                {t('codex.tag_omen_paradox', 'Omen Paradox')}
                              </span>
                            )}
                            {Array.isArray(entry.appeasement_tags) && entry.appeasement_tags.length > 0 && (
                              <span className="hk-chip text-[11px] font-mono bg-emerald-950/60 text-emerald-200 border border-emerald-700/50">
                                {t('codex.tag_offerings', 'Offerings')}
                              </span>
                            )}
                          </div>
                        )}

                        {isDisguisedCard && (
                          <p className="text-xs text-gray-200 italic leading-snug">
                            {entry.appearance || t('codex.veiled_appearance_fallback', 'A mundane facade masking an unverified silhouette.')}
                          </p>
                        )}

                        {entry.sensory_omen && (
                          <p className="text-xs text-amber-100 leading-snug">
                            <span className="font-mono font-semibold text-amber-300 uppercase text-[11px]">
                              {t('codex.sensory_omen', 'Sensory Omen')}:{' '}
                            </span>
                            {entry.sensory_omen}
                          </p>
                        )}

                        <div className="flex flex-wrap items-center justify-between gap-2 pt-1.5 border-t border-fantasy-border/25">
                          <button
                            type="button"
                            onClick={() => setFullViewSelection({ kind: 'folklore', key: entryKey })}
                            className="hk-btn hk-btn-ghost text-xs border border-fantasy-accent/45 text-fantasy-accent gap-1.5 py-1 px-2.5"
                          >
                            <Maximize2 size={13} aria-hidden="true" />
                            <span>{t('codex.full_view', 'Full View')}</span>
                          </button>

                          <div className="flex items-center gap-3 text-[11px] font-mono text-gray-300">
                            <span>{t('codex.sightings_count', 'Sightings')}: {entry.sightings_count || 1}</span>
                            <span>{t('codex.contained', 'Contained')}: {entry.contained_count || 0}</span>
                          </div>
                        </div>
                      </div>
                    )}
                  </div>
                );
              })
            )}
          </div>
        </div>
      ) : (
        /* Field Log & Containment Vault View (3-tier) */
        <div className="space-y-3">
          <div className="space-y-1.5">
            <div className="text-xs font-mono uppercase tracking-wider text-emerald-200 font-semibold flex items-center justify-between">
              <span>{t('codex.vault_captures_title', 'Containment Vault Captures')}</span>
              <span>{filteredVaultLog.length}</span>
            </div>
            {filteredVaultLog.length === 0 ? (
              <div className="p-3 rounded-lg border border-fantasy-border/35 text-xs text-gray-300 italic">
                {t('codex.vault_captures_empty', 'No anomalies sealed into the Containment Vault in this campaign yet.')}
              </div>
            ) : (
              filteredVaultLog.map((v, i) => {
                const vKey = v._vaultKey || `${v.incursion_id || v.entity_name || i}-${i}`;
                const rowKey = `vault:${vKey}`;
                const isExpanded = expandedId === rowKey;
                const title = v.entity_name || v.name || t('codex.sealed_anomaly', 'Sealed Anomaly');
                return (
                  <div key={vKey} className="rounded-lg border border-emerald-700/45 text-xs">
                    <div className="flex items-center gap-1.5 px-2.5 py-2">
                      <button
                        type="button"
                        aria-expanded={isExpanded}
                        onClick={() => setExpandedId(isExpanded ? null : rowKey)}
                        className="flex-1 min-w-0 text-left flex items-center justify-between gap-2 cursor-pointer rounded-md"
                      >
                        <span className="font-semibold text-emerald-200 leading-snug break-words min-w-0">
                          {title}
                        </span>
                        <div className="flex items-center gap-1.5 shrink-0">
                          <span className="hk-chip text-[11px] font-mono uppercase bg-emerald-950/75 text-emerald-200 border border-emerald-600/50">
                            {formatTag(v.resolution_method || v.resolution_mode || 'Vaulted')}
                          </span>
                          <span className="text-gray-400" aria-hidden="true">
                            {isExpanded ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                          </span>
                        </div>
                      </button>
                      <button
                        type="button"
                        aria-label={t('codex.open_full_view_aria', {
                          name: title,
                          defaultValue: `Open full view for ${title}`,
                        })}
                        title={t('codex.full_view', 'Full View')}
                        onClick={() => setFullViewSelection({ kind: 'vault', key: vKey })}
                        className="hk-icon-btn h-7 min-w-7 shrink-0 text-gray-300 hover:text-fantasy-accent"
                      >
                        <Maximize2 size={14} aria-hidden="true" />
                      </button>
                    </div>
                    {isExpanded && (
                      <div className="px-3 pb-2.5 pt-2 border-t border-fantasy-border/25 space-y-2">
                        {(v.captured_at || v.location) && (
                          <div className="text-xs text-gray-200 font-mono flex items-center gap-1.5">
                            <MapPin size={12} className="text-emerald-300 shrink-0" aria-hidden="true" />
                            <span>{formatCleanLocation(v.captured_at || v.location)}</span>
                          </div>
                        )}
                        <button
                          type="button"
                          onClick={() => setFullViewSelection({ kind: 'vault', key: vKey })}
                          className="hk-btn hk-btn-ghost text-xs border border-fantasy-accent/45 text-fantasy-accent gap-1.5 py-1 px-2.5"
                        >
                          <Maximize2 size={13} aria-hidden="true" />
                          <span>{t('codex.full_view', 'Full View')}</span>
                        </button>
                      </div>
                    )}
                  </div>
                );
              })
            )}
          </div>

          {vaultReqs.length > 0 && (
            <div className="space-y-1.5">
              <div className="text-xs font-mono uppercase tracking-wider text-purple-200 font-semibold">
                {t('codex.vault_requisitions_title', 'Active Vault Relic Requisitions')} ({vaultReqs.length})
              </div>
              {vaultReqs.map((req, idx) => (
                <div
                  key={idx}
                  className="hk-flat-row justify-between border border-purple-700/40 text-xs text-purple-100"
                >
                  <span className="font-semibold">{req.item_name || req.name || t('codex.anomalous_relic', 'Anomalous Relic')}</span>
                  <span className="font-mono text-[11px] text-purple-200">
                    {req.source_entity || req.metadata?.source_anomaly || req.slot || 'Vault'}
                  </span>
                </div>
              ))}
            </div>
          )}

          <div className="space-y-1.5">
            <div className="text-xs font-mono uppercase tracking-wider text-amber-200 font-semibold flex items-center justify-between">
              <span>{t('codex.field_sightings_title', 'Session Field Sightings')}</span>
              <span>{filteredFieldLog.length}</span>
            </div>
            {filteredFieldLog.length === 0 ? (
              <div className="p-3 rounded-lg border border-fantasy-border/35 text-xs text-gray-300 italic">
                {t('codex.field_sightings_empty', 'No field anomaly sightings logged in this session yet.')}
              </div>
            ) : (
              filteredFieldLog.map((log, idx) => {
                const lKey = log._logKey || `${log.blueprint_id || log.name || idx}-${idx}`;
                const rowKey = `field_log:${lKey}`;
                const isExpanded = expandedId === rowKey;
                const title = log.is_disguised
                  ? (log.public_name || t('scene.uncanny_stranger', 'Uncanny Stranger'))
                  : (log.name || t('codex.unknown_anomaly', 'Unknown Anomaly'));
                return (
                  <div key={lKey} className="rounded-lg border border-fantasy-border/35 text-xs">
                    <div className="flex items-center gap-1.5 px-2.5 py-2">
                      <button
                        type="button"
                        aria-expanded={isExpanded}
                        onClick={() => setExpandedId(isExpanded ? null : rowKey)}
                        className="flex-1 min-w-0 text-left flex items-center justify-between gap-2 cursor-pointer rounded-md"
                      >
                        <div className="flex flex-wrap items-center gap-1.5 min-w-0">
                          <span className="font-semibold text-gray-100 leading-snug break-words">
                            {title}
                          </span>
                          {log.codex_id && !log.is_disguised && (
                            <span className="hk-chip text-[11px] font-mono bg-amber-950/70 text-amber-200 border border-amber-700/50 shrink-0">
                              {t('codex.folklore_badge', 'Folklore')}
                            </span>
                          )}
                        </div>
                        <div className="flex items-center gap-1.5 shrink-0">
                          <span className="hk-chip text-[11px] font-mono uppercase text-gray-200 border border-fantasy-border/50">
                            {formatTag(log.status || 'sighted')}
                          </span>
                          <span className="text-gray-400" aria-hidden="true">
                            {isExpanded ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                          </span>
                        </div>
                      </button>
                      <button
                        type="button"
                        aria-label={t('codex.open_full_view_aria', {
                          name: title,
                          defaultValue: `Open full view for ${title}`,
                        })}
                        title={t('codex.full_view', 'Full View')}
                        onClick={() => setFullViewSelection({ kind: 'field_log', key: lKey })}
                        className="hk-icon-btn h-7 min-w-7 shrink-0 text-gray-300 hover:text-fantasy-accent"
                      >
                        <Maximize2 size={14} aria-hidden="true" />
                      </button>
                    </div>
                    {isExpanded && (
                      <div className="px-3 pb-2.5 pt-2 border-t border-fantasy-border/25 space-y-2">
                        {log.location && (
                          <div className="text-xs text-gray-200 font-mono flex items-center gap-1.5">
                            <MapPin size={12} className="text-fantasy-accent shrink-0" aria-hidden="true" />
                            <span>{formatCleanLocation(log.location)}</span>
                          </div>
                        )}
                        <button
                          type="button"
                          onClick={() => setFullViewSelection({ kind: 'field_log', key: lKey })}
                          className="hk-btn hk-btn-ghost text-xs border border-fantasy-accent/45 text-fantasy-accent gap-1.5 py-1 px-2.5"
                        >
                          <Maximize2 size={13} aria-hidden="true" />
                          <span>{t('codex.full_view', 'Full View')}</span>
                        </button>
                      </div>
                    )}
                  </div>
                );
              })
            )}
          </div>
        </div>
      )}

      {/* Tier 3: Full View Modal */}
      <CodexEncyclopediaModal
        isOpen={Boolean(resolvedModalSelection)}
        onClose={() => setFullViewSelection(null)}
        selection={resolvedModalSelection}
        scenario={scenario}
        t={t}
      />
    </div>
  );
};

export default EncyclopediaSubTab;

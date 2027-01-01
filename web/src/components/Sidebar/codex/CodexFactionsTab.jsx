import { useMemo, useState } from 'react';
import {
  ChevronDown,
  ChevronRight,
  Flag,
  MapPin,
  Maximize2,
} from 'lucide-react';
import { formatCleanLocation } from '../../../utils/locationFormat';
import BestiarySubTab from './BestiarySubTab';
import CodexFactionModal from './CodexFactionModal';

export const formatRivalFactionName = (rawId, factionsList = []) => {
  const cleanRaw = String(rawId || '').trim();
  if (!cleanRaw) return '';
  const needle = cleanRaw.toLowerCase();
  const match = (Array.isArray(factionsList) ? factionsList : []).find((f) => {
    const fid = String(f?.faction_id || '').trim().toLowerCase();
    const fname = String(f?.name || '').trim().toLowerCase();
    return (fid && fid === needle) || (fname && fname === needle);
  });
  if (match?.name) return match.name;
  return cleanRaw
    .replace(/[_-]+/g, ' ')
    .replace(/\b\w/g, (ch) => ch.toUpperCase());
};

export const getFactionCategoryBadge = (faction, t) => {
  const tag = faction?.category_tag || {};
  const tagKey = tag.key || (faction?.is_school_club ? 'school_club' : (faction?.category || 'faction'));
  const isSchool = Boolean(faction?.is_school_club || tag.is_school_club || tag.domain === 'school');

  switch (tagKey) {
    case 'student_council':
      return {
        label: t('codex.tag_student_council', 'Student Council'),
        icon: '🏛️',
        style: 'bg-purple-950/70 text-purple-200 border-purple-700/50',
      };
    case 'athletics':
      return {
        label: t('codex.tag_athletics', 'Varsity Athletics'),
        icon: '🏆',
        style: 'bg-amber-950/70 text-amber-200 border-amber-700/50',
      };
    case 'delinquents':
      return {
        label: t('codex.tag_delinquents', 'Campus Rebels'),
        icon: '🔥',
        style: 'bg-red-950/70 text-red-200 border-red-700/50',
      };
    case 'campus_circle':
      return {
        label: t('codex.tag_campus_circle', 'Campus Circle'),
        icon: '✨',
        style: 'bg-pink-950/70 text-pink-200 border-pink-700/50',
      };
    case 'discipline':
      return {
        label: t('codex.tag_discipline', 'Disciplinary Committee'),
        icon: '⚖️',
        style: 'bg-blue-950/70 text-blue-200 border-blue-700/50',
      };
    case 'school_club':
      return {
        label: t('codex.tag_school_club', 'School Club'),
        icon: '🎓',
        style: 'bg-cyan-950/70 text-cyan-200 border-cyan-700/50',
      };
    case 'public_agency':
      return {
        label: t('codex.tag_public_agency', 'Public Agency'),
        icon: '🏢',
        style: 'bg-blue-950/70 text-blue-200 border-blue-700/50',
      };
    case 'private_agency':
      return {
        label: t('codex.tag_private_agency', 'Private Agency'),
        icon: '🛡️',
        style: 'bg-indigo-950/70 text-indigo-200 border-indigo-700/50',
      };
    case 'monastic_order':
      return {
        label: t('codex.tag_monastic_order', 'Monastic Order'),
        icon: '⛩️',
        style: 'bg-amber-950/70 text-amber-200 border-amber-700/50',
      };
    case 'spirit_court':
      return {
        label: t('spirit_realm.spirit_court_badge', 'Spirit Court'),
        icon: '⛩️',
        style: 'bg-amber-950/70 text-amber-200 border-amber-600/60',
      };
    case 'cult':
      return {
        label: t('codex.tag_cult', 'Occult Cult'),
        icon: '👁️',
        style: 'bg-purple-950/70 text-purple-200 border-purple-700/50',
      };
    case 'syndicate':
      return {
        label: t('codex.tag_syndicate', 'Syndicate'),
        icon: '🗡️',
        style: 'bg-slate-900/75 text-gray-200 border-slate-700/60',
      };
    case 'guild':
      return {
        label: t('codex.tag_guild', 'Guild'),
        icon: '⚔️',
        style: 'bg-emerald-950/70 text-emerald-200 border-emerald-700/50',
      };
    case 'order':
      return {
        label: t('codex.tag_order', 'Order'),
        icon: '🛡️',
        style: 'bg-blue-950/70 text-blue-200 border-blue-700/50',
      };
    default:
      if (isSchool) {
        return {
          label: t('codex.tag_school_club', 'School Club'),
          icon: '🎓',
          style: 'bg-cyan-950/70 text-cyan-200 border-cyan-700/50',
        };
      }
      return {
        label: t('codex.tag_faction', 'Faction'),
        icon: '🚩',
        style: 'bg-slate-900/70 text-gray-200 border-slate-700/50',
      };
  }
};

export const getReputationTier = (score, t = null) => {
  let tierKey = 'hostile_rival';
  let fallback = 'Hostile / Rival';
  let color = 'text-red-300';
  let bg = 'bg-red-500';

  if (score >= 81) {
    tierKey = 'exalted'; fallback = 'Exalted'; color = 'text-emerald-300'; bg = 'bg-emerald-400';
  } else if (score >= 51) {
    tierKey = 'honored'; fallback = 'Honored'; color = 'text-emerald-300'; bg = 'bg-emerald-500';
  } else if (score >= 21) {
    tierKey = 'friendly'; fallback = 'Friendly'; color = 'text-blue-300'; bg = 'bg-blue-400';
  } else if (score >= 1) {
    tierKey = 'liked'; fallback = 'Liked'; color = 'text-cyan-300'; bg = 'bg-cyan-400';
  } else if (score >= -10) {
    tierKey = 'neutral'; fallback = 'Neutral'; color = 'text-gray-300'; bg = 'bg-gray-400';
  } else if (score >= -40) {
    tierKey = 'unfavorable'; fallback = 'Unfavorable'; color = 'text-amber-300'; bg = 'bg-amber-400';
  }

  const label = t ? t(`codex.rep_tiers.${tierKey}`, fallback) : fallback;
  return { label, color, bg };
};

const CodexFactionsTab = ({
  factions = [],
  filteredFactions = [],
  hasSchoolFactions = false,
  hasRegularFactions = false,
  factionDomainFilter = 'all',
  onChangeFactionDomainFilter,
  expandedFaction = null,
  onToggleFaction,
  showHostileFactions = false,
  bestiary = null,
  includeAllGenres = false,
  onToggleIncludeAllGenres = null,
  searchQuery = '',
  session,
  agentDossier,
  factionBusy,
  companionFeedback = null,
  onFactionOp,
  calibId,
  calibCost,
  calAttr,
  setCalAttr,
  calArch,
  setCalArch,
  calMed,
  setCalMed,
  t,
}) => {
  const [factionView, setFactionView] = useState('factions'); // 'factions' | 'hostile'
  const [fullViewFactionId, setFullViewFactionId] = useState(null);

  const effectiveView = showHostileFactions ? factionView : 'factions';

  const activeFullFaction = useMemo(() => {
    if (!fullViewFactionId) return null;
    const pool = Array.isArray(factions) && factions.length > 0 ? factions : filteredFactions;
    return pool.find((f) => (f.faction_id || f.name) === fullViewFactionId) || null;
  }, [fullViewFactionId, factions, filteredFactions]);

  const hostileEntries = Array.isArray(bestiary?.entries) ? bestiary.entries : [];
  const hostileTotal = Number(bestiary?.total_count ?? hostileEntries.length);
  const hostileDiscovered = Number(
    bestiary?.discovered_count ?? hostileEntries.filter((e) => e.unlock_stage && e.unlock_stage !== 'undiscovered').length
  );
  const hostileLabel = t('codex.hostile_factions_view', bestiary?.tab_label || 'Hostile Factions');

  return (
    <div className="space-y-2.5">
      {/* Consolidated Factions | Hostile Factions switcher (anomalous / urban fantasy) */}
      {showHostileFactions && (
        <div
          role="group"
          aria-label={t('codex.factions', 'Factions')}
          className="hk-segmented"
        >
          <button
            type="button"
            aria-pressed={effectiveView === 'factions'}
            onClick={() => setFactionView('factions')}
            className="text-[11px] font-semibold leading-snug"
          >
            {t('codex.factions', 'Factions')} ({factions.length})
          </button>
          <button
            type="button"
            aria-pressed={effectiveView === 'hostile'}
            onClick={() => setFactionView('hostile')}
            className="text-[11px] font-semibold leading-snug"
          >
            {hostileLabel}{bestiary ? ` (${hostileDiscovered}/${hostileTotal})` : ''}
          </button>
        </div>
      )}

      {effectiveView === 'hostile' ? (
        <BestiarySubTab
          bestiary={bestiary}
          includeAllGenres={includeAllGenres}
          onToggleIncludeAllGenres={onToggleIncludeAllGenres}
          scenario={session?.scenario}
          searchQuery={searchQuery}
          showSearchInput={false}
        />
      ) : (
        <>
          {hasSchoolFactions && hasRegularFactions && (
            <div className="flex flex-wrap items-center gap-1.5 pb-0.5">
              <button
                type="button"
                aria-pressed={factionDomainFilter === 'all'}
                onClick={() => onChangeFactionDomainFilter?.('all')}
                className={`px-2.5 py-1 rounded text-[11px] font-medium border transition-colors cursor-pointer ${
                  factionDomainFilter === 'all'
                    ? 'bg-fantasy-accent text-black border-fantasy-accent font-semibold'
                    : 'text-gray-300 hover:text-gray-100 border-fantasy-border/40'
                }`}
              >
                {t('codex.filter_all_factions', 'All')} ({factions.length})
              </button>
              <button
                type="button"
                aria-pressed={factionDomainFilter === 'school'}
                onClick={() => onChangeFactionDomainFilter?.('school')}
                className={`px-2.5 py-1 rounded text-[11px] font-medium border transition-colors flex items-center gap-1 cursor-pointer ${
                  factionDomainFilter === 'school'
                    ? 'bg-cyan-500 text-black border-cyan-400 font-semibold'
                    : 'text-cyan-200 hover:text-cyan-100 border-cyan-700/45'
                }`}
              >
                <span aria-hidden="true">🎓</span>
                <span>{t('codex.filter_school_clubs', 'School Clubs')}</span>
              </button>
              <button
                type="button"
                aria-pressed={factionDomainFilter === 'regular'}
                onClick={() => onChangeFactionDomainFilter?.('regular')}
                className={`px-2.5 py-1 rounded text-[11px] font-medium border transition-colors flex items-center gap-1 cursor-pointer ${
                  factionDomainFilter === 'regular'
                    ? 'bg-indigo-500 text-white border-indigo-400 font-semibold'
                    : 'text-indigo-200 hover:text-indigo-100 border-indigo-700/45'
                }`}
              >
                <span aria-hidden="true">🏢</span>
                <span>{t('codex.filter_regular_factions', 'Agencies & Factions')}</span>
              </button>
            </div>
          )}

          {filteredFactions.length === 0 ? (
            <div className="text-center py-8 text-gray-300 border border-dashed border-fantasy-border/50 rounded-lg">
              <Flag size={24} className="mx-auto mb-1.5 text-gray-400" aria-hidden="true" />
              <p className="text-xs">{t('codex.factions_empty', 'No factions discovered yet.')}</p>
            </div>
          ) : (
            <div className="space-y-1.5">
              {filteredFactions.map((faction) => {
                const fid = faction.faction_id || faction.name;
                const factionCategoryTag = getFactionCategoryBadge(faction, t);
                const rep = faction.reputation ?? faction.reputation_score ?? 0;
                const repTier = getReputationTier(rep, t);
                const isExpanded = expandedFaction === fid;
                const isMember = Boolean(faction.is_member);
                const playerRank = Number(faction.player_rank || 0);
                const isOutlaw = Boolean(faction.is_outlaw || faction.diplomatic_stance === 'outlaw');
                const rivalFactions = Array.isArray(faction.rival_faction_ids) ? faction.rival_faction_ids : [];
                const hqName = faction.hq_display_name || (faction.hq_location_id ? formatCleanLocation(faction.hq_location_id) : '');

                return (
                  <div
                    key={fid}
                    className="rounded-lg border border-fantasy-border/35 hover:border-fantasy-border/65 transition-colors"
                  >
                    {/* Tier 1: Compact Row */}
                    <div className="flex items-center gap-1.5 px-2.5 py-2">
                      <button
                        type="button"
                        aria-expanded={isExpanded}
                        onClick={() => onToggleFaction?.(isExpanded ? null : fid)}
                        className="flex-1 min-w-0 flex items-center justify-between gap-2 text-left cursor-pointer rounded-md focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-fantasy-accent"
                      >
                        <div className="min-w-0 flex-1 flex flex-wrap items-center gap-1.5">
                          <Flag size={13} className="text-fantasy-accent shrink-0" aria-hidden="true" />
                          <span className="font-semibold text-xs text-gray-100 leading-snug break-words">
                            {faction.name || faction.faction_id}
                          </span>
                          {factionCategoryTag && (
                            <span className={`hk-chip text-[11px] border ${factionCategoryTag.style}`}>
                              <span aria-hidden="true">{factionCategoryTag.icon}</span>
                              <span>{factionCategoryTag.label}</span>
                            </span>
                          )}
                          {isOutlaw && (
                            <span className="hk-chip text-[11px] font-semibold border bg-rose-950/70 text-rose-200 border-rose-700/60 uppercase">
                              {t('codex.outlaw_badge', 'Outlaw')}
                            </span>
                          )}
                          {isMember && (
                            <span className="hk-chip text-[11px] bg-fantasy-accent/20 text-fantasy-accent border border-fantasy-accent/45 font-semibold uppercase">
                              R{playerRank || 1}
                            </span>
                          )}
                        </div>

                        <div className="flex items-center gap-1.5 shrink-0 text-right">
                          <div>
                            <span className={`text-[11px] font-semibold block leading-tight ${repTier.color}`}>
                              {faction.tier?.name || repTier.label}
                            </span>
                            <span className="font-mono text-xs font-semibold text-gray-200 tabular-nums">
                              {rep > 0 ? `+${rep}` : rep}
                            </span>
                          </div>
                          <span className="text-gray-400" aria-hidden="true">
                            {isExpanded ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                          </span>
                        </div>
                      </button>

                      <button
                        type="button"
                        aria-label={t('codex.open_full_view_aria', {
                          name: faction.name || faction.faction_id,
                          defaultValue: `Open full view for ${faction.name || faction.faction_id}`,
                        })}
                        title={t('codex.full_view', 'Full View')}
                        onClick={() => setFullViewFactionId(fid)}
                        className="hk-icon-btn h-7 min-w-7 shrink-0 text-gray-300 hover:text-fantasy-accent"
                      >
                        <Maximize2 size={14} aria-hidden="true" />
                      </button>
                    </div>

                    {/* Tier 2: Inline Expanded View */}
                    {isExpanded && (
                      <div className="px-3 pb-3 pt-2 border-t border-fantasy-border/30 space-y-2 text-xs">
                        <div className="h-1.5 w-full bg-gray-900/70 rounded-full overflow-hidden border border-fantasy-border/35">
                          <div
                            className={`h-full ${repTier.bg} transition-all duration-300`}
                            style={{ width: `${Math.max(5, Math.min(100, ((rep + 100) / 200) * 100))}%` }}
                          />
                        </div>

                        {hqName && (
                          <div className="text-xs text-gray-300 flex items-center gap-1.5">
                            <MapPin size={12} className="text-fantasy-accent shrink-0" aria-hidden="true" />
                            <span>{t('codex.hq_label', 'HQ')}: {hqName}</span>
                          </div>
                        )}

                        {(faction.description || faction.notes) && (
                          <p className="text-xs text-gray-200 leading-relaxed">{faction.description || faction.notes}</p>
                        )}

                        {rivalFactions.length > 0 && (
                          <div className="text-xs text-gray-300 leading-snug">
                            <strong className="text-rose-300">{t('codex.rival_factions', 'Rival Factions')}:</strong>{' '}
                            <span className="text-gray-200">
                              {rivalFactions.map((rid) => formatRivalFactionName(rid, factions)).filter(Boolean).join(', ')}
                            </span>
                          </div>
                        )}

                        <div className="pt-1.5 border-t border-fantasy-border/25">
                          <button
                            type="button"
                            onClick={() => setFullViewFactionId(fid)}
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
          )}

          {/* Tier 3: Full View Modal */}
          <CodexFactionModal
            isOpen={Boolean(activeFullFaction)}
            onClose={() => setFullViewFactionId(null)}
            faction={activeFullFaction}
            factions={factions}
            session={session}
            agentDossier={agentDossier}
            factionBusy={factionBusy}
            companionFeedback={companionFeedback}
            onFactionOp={onFactionOp}
            calibId={calibId}
            calibCost={calibCost}
            calAttr={calAttr}
            setCalAttr={setCalAttr}
            calArch={calArch}
            setCalArch={setCalArch}
            calMed={calMed}
            setCalMed={setCalMed}
            getFactionCategoryBadge={getFactionCategoryBadge}
            getReputationTier={getReputationTier}
            t={t}
          />
        </>
      )}
    </div>
  );
};

export default CodexFactionsTab;

import { useEffect, useMemo, useState } from 'react';
import {
  BedDouble,
  Crown,
  Flag,
  MapPin,
  ShoppingBag,
  Swords,
  X,
} from 'lucide-react';
import { AcrylicModal } from '../../Common/MotionPrimitives';
import { formatCleanLocation } from '../../../utils/locationFormat';

const parsePerkLine = (perk) => {
  const raw = typeof perk === 'string' ? perk.trim() : String(perk?.name || perk?.description || '').trim();
  if (!raw) return null;
  const colonIdx = raw.indexOf(':');
  if (colonIdx > 0 && colonIdx <= 48) {
    return {
      title: raw.slice(0, colonIdx).trim(),
      detail: raw.slice(colonIdx + 1).trim(),
    };
  }
  return { title: '', detail: raw };
};

const resolveRivalLabel = (rawId, factionsList = []) => {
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

const fallbackReqRep = (rank) => {
  if (rank >= 5) return 90;
  if (rank === 4) return 70;
  if (rank === 3) return 45;
  if (rank === 2) return 20;
  return 0;
};

const CodexFactionModal = ({
  isOpen,
  onClose,
  faction,
  factions = [],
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
  getFactionCategoryBadge,
  getReputationTier,
  t,
}) => {
  const [activeTab, setActiveTab] = useState('overview');
  const fid = faction?.faction_id || '';

  useEffect(() => {
    setActiveTab('overview');
  }, [fid]);

  const promoTiers = useMemo(
    () => (Array.isArray(faction?.promotion_tiers) ? faction.promotion_tiers : []),
    [faction?.promotion_tiers]
  );
  const roster = useMemo(
    () => (Array.isArray(faction?.leadership_roster) ? faction.leadership_roster : []),
    [faction?.leadership_roster]
  );
  const hierarchy = useMemo(
    () => (Array.isArray(faction?.hierarchy) ? faction.hierarchy : []),
    [faction?.hierarchy]
  );

  const unifiedRanks = useMemo(() => {
    const rankSet = new Set();
    for (const pt of promoTiers) {
      const r = Number(pt?.tier || 0);
      if (r > 0) rankSet.add(r);
    }
    for (const h of hierarchy) {
      const r = Number(h?.rank || 0);
      if (r > 0) rankSet.add(r);
    }
    for (const slot of roster) {
      const r = Number(slot?.rank || 0);
      if (r > 0) rankSet.add(r);
    }
    const sorted = Array.from(rankSet).sort((a, b) => b - a);
    return sorted.map((rank) => {
      const pt = promoTiers.find((x) => Number(x?.tier || 0) === rank) || null;
      const hTier = hierarchy.find((x) => Number(x?.rank || 0) === rank) || null;
      const holders = roster.filter((x) => Number(x?.rank || 0) === rank);
      const reqRep =
        pt?.min_rep ??
        pt?.rep_required ??
        hTier?.required_rep ??
        fallbackReqRep(rank);
      const title =
        pt?.title ||
        hTier?.title ||
        holders[0]?.title ||
        `Rank ${rank}`;
      const isLeader = Boolean(hTier?.is_leader || (sorted.length > 0 && rank === sorted[0] && rank >= 4));
      return { rank, title, reqRep: Number(reqRep || 0), holders, isLeader };
    });
  }, [promoTiers, hierarchy, roster]);

  if (!isOpen || !faction) return null;

  const factionCategoryTag = getFactionCategoryBadge(faction, t);
  const rep = faction.reputation ?? faction.reputation_score ?? 0;
  const repTier = getReputationTier(rep, t);
  const isMember = Boolean(faction.is_member);
  const playerRank = Number(faction.player_rank || 0);
  const eligibleRank = Number(faction.eligible_rank || 0);
  const isAnomScenario = String(session?.scenario || '').toLowerCase().includes('anomalous');
  const isSpiritCourt = Boolean(
    faction.category === 'spirit_court' ||
    faction.diplomatic_stance === 'spirit_court'
  );
  const isOutlaw = Boolean(faction.is_outlaw || faction.diplomatic_stance === 'outlaw');
  const isAnomMainFaction = isAnomScenario && !faction.is_school_club && !isSpiritCourt;
  const canPromote = !isSpiritCourt && isMember && eligibleRank > playerRank && playerRank < 4;
  const canRest = isSpiritCourt ? rep >= 1 : (isAnomMainFaction ? isMember : rep >= 1);
  const qmBlocked = faction.quartermaster_eligible === false;
  const bountyBlocked = faction.bounty_board_eligible === false;
  const parsedPerks = (Array.isArray(faction.active_perks) ? faction.active_perks : [])
    .map(parsePerkLine)
    .filter(Boolean);
  const rivalNames = (Array.isArray(faction.rival_faction_ids) ? faction.rival_faction_ids : [])
    .map((rid) => resolveRivalLabel(rid, factions))
    .filter(Boolean);
  const hqName = faction.hq_display_name || (faction.hq_location_id ? formatCleanLocation(faction.hq_location_id) : '');
  const curPromoTier = Number(agentDossier?.promotion_tier || playerRank || 1);
  const curPromoRep = Number(agentDossier?.promotion_rep || 0);
  const nextPromoObj = promoTiers
    .slice()
    .sort((a, b) => Number(a?.tier || 0) - Number(b?.tier || 0))
    .find((pt) => Number(pt?.tier || 0) > curPromoTier);
  const showTabs = unifiedRanks.length > 0;
  const maxRank = unifiedRanks.length > 0 ? unifiedRanks[0].rank : 4;

  return (
    <AcrylicModal
      isOpen={isOpen}
      onClose={onClose}
      label={faction.name || faction.faction_id || t('codex.faction_dossier', 'Faction Dossier')}
      maxWidthClass="max-w-2xl"
      zIndexClass="z-[60]"
    >
      {/* Compact Header */}
      <div className="px-4 pt-3 pb-2.5 border-b border-fantasy-border/30 space-y-2.5 shrink-0">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0 flex-1 space-y-1">
            <div className="flex flex-wrap items-center gap-1.5">
              <Flag size={16} className="text-fantasy-accent shrink-0" aria-hidden="true" />
              <h2 className="font-bold text-sm sm:text-base text-gray-100 leading-snug break-words">
                {faction.name || faction.faction_id}
              </h2>
              {factionCategoryTag && (
                <span className={`hk-chip text-[11px] border ${factionCategoryTag.style}`}>
                  <span aria-hidden="true">{factionCategoryTag.icon}</span>
                  <span>{factionCategoryTag.label}</span>
                </span>
              )}
              {isOutlaw && (
                <span className="hk-chip text-[11px] font-bold border bg-rose-950/70 text-rose-200 border-rose-700/60 uppercase">
                  {t('codex.outlaw_badge', 'Outlaw')}
                </span>
              )}
              {isMember && (
                <span className="hk-chip text-[11px] bg-fantasy-accent/20 text-fantasy-accent border border-fantasy-accent/45 font-semibold uppercase">
                  R{playerRank || 1}{faction.player_title ? ` • ${faction.player_title}` : ''}
                </span>
              )}
            </div>
            {hqName && (
              <div className="text-xs text-gray-300 flex items-center gap-1.5">
                <MapPin size={12} className="text-fantasy-accent shrink-0" aria-hidden="true" />
                <span>{hqName}</span>
              </div>
            )}
          </div>

          <div className="flex items-start gap-2.5 shrink-0">
            <div className="text-right">
              <span className={`text-xs font-bold block ${repTier.color}`}>
                {faction.tier?.name || repTier.label}
              </span>
              <span className="font-mono text-xs font-semibold text-gray-200 tabular-nums">
                {rep > 0 ? `+${rep}` : rep} Rep
              </span>
            </div>
            <button
              type="button"
              onClick={onClose}
              aria-label={t('common.close', 'Close')}
              title={t('common.close', 'Close')}
              className="hk-icon-btn h-8 min-w-8"
            >
              <X size={16} aria-hidden="true" />
            </button>
          </div>
        </div>

        {/* Rep Meter */}
        <div className="h-1.5 w-full bg-gray-900/70 rounded-full overflow-hidden">
          <div
            className={`h-full ${repTier.bg} transition-all duration-300`}
            style={{ width: `${Math.max(5, Math.min(100, ((rep + 100) / 200) * 100))}%` }}
          />
        </div>

        {companionFeedback && (
          <div
            role={companionFeedback.type === 'error' ? 'alert' : 'status'}
            className={`px-3 py-2 rounded-lg text-xs border ${
              companionFeedback.type === 'error'
                ? 'bg-red-950/60 border-red-700/60 text-red-200'
                : 'bg-emerald-950/60 border-emerald-700/60 text-emerald-200'
            }`}
          >
            {companionFeedback.text}
          </div>
        )}

        {/* Top HQ Actions Strip (zero scroll required) */}
        <div className="flex flex-wrap items-center gap-1.5">
          {!isSpiritCourt && (
            <button
              type="button"
              disabled={Boolean(factionBusy)}
              onClick={() => onFactionOp?.(faction.faction_id, isMember ? 'leave' : 'join')}
              className={`hk-btn text-xs border gap-1.5 py-1.5 px-2.5 ${
                isMember
                  ? 'bg-red-950/45 hover:bg-red-900/55 border-red-700/60 text-red-200'
                  : 'bg-emerald-950/45 hover:bg-emerald-900/55 border-emerald-700/60 text-emerald-200'
              }`}
            >
              <Flag size={12} aria-hidden="true" />
              <span>{isMember ? t('codex.leave_faction', 'Leave Faction') : t('codex.join_faction', 'Pledge / Join')}</span>
            </button>
          )}

          <button
            type="button"
            disabled={Boolean(factionBusy) || !canRest}
            onClick={() => onFactionOp?.(faction.faction_id, 'rest')}
            title={
              canRest
                ? t('codex.safehouse_rest_tip', 'Recover HP & MP at Faction Safehouse')
                : isAnomMainFaction
                  ? t('codex.rest_members_only', 'Restricted to enlisted operatives of this HQ')
                  : t('codex.rest_rep_hint', 'Requires Liked standing (+1 Rep)')
            }
            className={`hk-btn text-xs border gap-1.5 py-1.5 px-2.5 ${
              canRest
                ? 'bg-cyan-950/45 hover:bg-cyan-900/55 border-cyan-700/60 text-cyan-200'
                : 'border-fantasy-border/35 text-gray-300 cursor-not-allowed'
            }`}
          >
            <BedDouble size={12} aria-hidden="true" />
            <span>{t('codex.safehouse_rest', 'Safehouse Rest')}</span>
          </button>

          {!isSpiritCourt && (
            <button
              type="button"
              disabled={Boolean(factionBusy) || qmBlocked}
              onClick={async () => {
                const ok = await onFactionOp?.(faction.faction_id, 'quartermaster');
                if (ok) onClose?.();
              }}
              title={qmBlocked ? t('codex.qm_locked_tip', 'Locked: Outlaws are blacklisted at Bureau HQ; specialized faction armories are members-only.') : undefined}
              className={`hk-btn text-xs border gap-1.5 py-1.5 px-2.5 ${
                qmBlocked
                  ? 'border-fantasy-border/35 text-gray-300 cursor-not-allowed'
                  : 'bg-amber-950/45 hover:bg-amber-900/55 border-amber-700/60 text-amber-200'
              }`}
            >
              <ShoppingBag size={12} aria-hidden="true" />
              <span>{t('codex.quartermaster', 'Quartermaster')}</span>
            </button>
          )}

          {!isSpiritCourt && !isAnomMainFaction && (
            <button
              type="button"
              disabled={Boolean(factionBusy) || !canPromote}
              onClick={() => onFactionOp?.(faction.faction_id, 'promote')}
              title={
                !isMember
                  ? 'Join faction first'
                  : canPromote
                    ? `Challenge for Rank ${playerRank + 1}`
                    : 'Earn more Reputation to unlock promotion'
              }
              className={`hk-btn text-xs border gap-1.5 py-1.5 px-2.5 ${
                canPromote
                  ? 'bg-purple-950/50 hover:bg-purple-900/60 border-purple-500/60 text-purple-100'
                  : 'border-fantasy-border/35 text-gray-300 cursor-not-allowed'
              }`}
            >
              <Swords size={12} aria-hidden="true" />
              <span>{canPromote ? `Promote (R${playerRank + 1})` : 'Promotion Locked'}</span>
            </button>
          )}

          <button
            type="button"
            disabled={Boolean(factionBusy) || bountyBlocked}
            onClick={() => onFactionOp?.(faction.faction_id, 'bounty')}
            title={bountyBlocked ? t('codex.bounty_locked_tip', 'Locked: Outlaws are blacklisted at Bureau contracts; internal dispatches are members-only.') : undefined}
            className={`hk-btn text-xs border gap-1.5 py-1.5 px-2.5 ${
              bountyBlocked
                ? 'border-fantasy-border/35 text-gray-300 cursor-not-allowed'
                : 'bg-indigo-950/45 hover:bg-indigo-900/55 border-indigo-700/60 text-indigo-200'
            }`}
          >
            <span>{t('codex.faction_bounties', 'Faction Bounties')}</span>
          </button>

          {isAnomMainFaction && isMember && nextPromoObj && (
            <span className="hk-chip text-[11px] font-mono text-amber-200 border-amber-600/45 bg-amber-950/35 tabular-nums ml-auto">
              T{curPromoTier} → T{nextPromoObj.tier} ({curPromoRep}/{nextPromoObj.min_rep ?? nextPromoObj.rep_required ?? 0} Rep)
            </span>
          )}
        </div>

        {/* 2-Tab Bar (only when ranks/roster exist) */}
        {showTabs && (
          <div className="hk-segmented" role="tablist" aria-label={faction.name || faction.faction_id}>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === 'overview'}
              onClick={() => setActiveTab('overview')}
              className="text-xs px-3"
            >
              {t('codex.tab_overview', 'Overview')}
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === 'ranks'}
              onClick={() => setActiveTab('ranks')}
              className="text-xs px-3"
            >
              {t('codex.tab_ranks_roster', 'Ranks & Roster')}
            </button>
          </div>
        )}
      </div>

      {/* Tab Body */}
      <div role="tabpanel" className="flex-initial min-h-0 overflow-y-auto overscroll-contain p-4 space-y-3 text-xs">
        {(!showTabs || activeTab === 'overview') ? (
          <>
            {(faction.description || faction.notes) && (
              <p className="text-xs text-gray-200 leading-relaxed">
                {faction.description || faction.notes}
              </p>
            )}

            {parsedPerks.length > 0 && (
              <section className="hk-flat-section space-y-1.5">
                <h3 className="text-xs font-semibold text-emerald-300 uppercase tracking-wider">
                  {t('codex.active_faction_perks', 'Active Faction Perks')}
                </h3>
                <ul className="space-y-0.5">
                  {parsedPerks.map((perk, idx) => (
                    <li key={idx} className="hk-flat-row items-start text-xs leading-snug">
                      {perk.title ? (
                        <span className="min-w-0 flex-1 text-gray-200">
                          <strong className="font-semibold text-emerald-200">{perk.title}:</strong>{' '}
                          {perk.detail}
                        </span>
                      ) : (
                        <span className="min-w-0 flex-1 text-gray-200">{perk.detail}</span>
                      )}
                    </li>
                  ))}
                </ul>
              </section>
            )}

            {rivalNames.length > 0 && (
              <section className="hk-flat-section space-y-1">
                <h3 className="text-xs font-semibold text-rose-300 uppercase tracking-wider">
                  {t('codex.rival_factions', 'Rival Factions')}
                </h3>
                <p className="text-xs text-gray-200 leading-snug">{rivalNames.join(', ')}</p>
              </section>
            )}

            {isSpiritCourt && (
              <section className="hk-flat-section space-y-2">
                <p className="text-xs text-amber-200 leading-snug">
                  {t('spirit_realm.spirit_court_autonomous_note', 'Autonomous Spirit Court — earn standing via deeds, commissions & tokens instead of enlistment.')}
                </p>
                {faction.sworn_ally_summon && (
                  <div className="hk-flat-row flex-col items-start gap-1.5 text-xs">
                    <div className="w-full flex flex-wrap items-center justify-between gap-2">
                      <span className="font-semibold text-gray-100 uppercase tracking-wider flex items-center gap-1.5">
                        <span aria-hidden="true">{faction.sworn_ally_summon.emoji || '⛩️'}</span>
                        <span>{t('spirit_realm.sworn_ally_badge', 'Sworn Ally')} (90+)</span>
                      </span>
                      <span className="hk-chip text-[11px] font-mono text-emerald-200 border-emerald-600/45 bg-emerald-950/35">
                        {faction.sworn_ally_active ? t('codex.active_status', 'Active') : `${Math.max(0, rep)}/90 Rep`}
                      </span>
                    </div>
                    {faction.sworn_ally_active ? (
                      <>
                        <div className="text-xs text-gray-100">
                          {faction.sworn_ally_summon.name} ({faction.sworn_ally_summon.duration_turns}T • {faction.sworn_ally_summon.mp_cost} MP)
                        </div>
                        {faction.sworn_ally_stat_bonuses && Object.keys(faction.sworn_ally_stat_bonuses).length > 0 && (
                          <div className="flex flex-wrap gap-1.5">
                            {Object.entries(faction.sworn_ally_stat_bonuses).map(([statK, statV]) => (
                              <span key={statK} className="hk-chip text-[11px] font-mono text-emerald-100 border-emerald-700/45">
                                +{statV} {statK}
                              </span>
                            ))}
                          </div>
                        )}
                      </>
                    ) : (
                      <p className="text-xs text-gray-300 leading-snug">
                        {t('spirit_realm.sworn_ally_tier_hint', "Reach +90 standing to unlock this court's stackable Sovereign Blessing & 3-turn combat summon.")}
                      </p>
                    )}
                  </div>
                )}
              </section>
            )}

            {isMember && Number(agentDossier?.promotion_tier || playerRank || 0) >= 4 && isAnomScenario && (
              <section className="hk-flat-section space-y-2.5">
                <div>
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-cyan-200">
                    {t('awakened.calibration_title', 'HQ Telemetry Calibration')}
                  </h3>
                  <p id={`${calibId}-${faction.faction_id}-desc`} className="text-xs text-gray-300 leading-snug mt-0.5">
                    {t('awakened.calibration_desc', {
                      cost: calibCost,
                      defaultValue: `Tier 4+ Senior Operative privilege: Re-attune your 3-axis Resonance (${calibCost} + 1x Hume Core, max 1/arc).`,
                    })}
                  </p>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                  <div>
                    <label htmlFor={`${calibId}-${faction.faction_id}-attr`} className="block text-[11px] uppercase font-semibold text-gray-300 mb-1">
                      {t('awakened.attribute_label', 'Attribute')}
                    </label>
                    <select
                      id={`${calibId}-${faction.faction_id}-attr`}
                      aria-describedby={`${calibId}-${faction.faction_id}-desc`}
                      value={calAttr}
                      onChange={(e) => setCalAttr(e.target.value)}
                      className="hk-input w-full text-xs py-1.5 px-2"
                    >
                      {['fire', 'water', 'wind', 'earth', 'ice', 'electric', 'bio', 'physical', 'aether'].map((ak) => (
                        <option key={ak} value={ak}>{t(`awakened.attrs.${ak}`, ak.toUpperCase())}</option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label htmlFor={`${calibId}-${faction.faction_id}-arch`} className="block text-[11px] uppercase font-semibold text-gray-300 mb-1">
                      {t('awakened.archetype_label', 'Archetype')}
                    </label>
                    <select
                      id={`${calibId}-${faction.faction_id}-arch`}
                      aria-describedby={`${calibId}-${faction.faction_id}-desc`}
                      value={calArch}
                      onChange={(e) => setCalArch(e.target.value)}
                      className="hk-input w-full text-xs py-1.5 px-2"
                    >
                      {['vanguard', 'catalyst', 'breaker', 'warden'].map((rk) => (
                        <option key={rk} value={rk}>{t(`awakened.archetypes.${rk}`, rk.toUpperCase())}</option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label htmlFor={`${calibId}-${faction.faction_id}-med`} className="block text-[11px] uppercase font-semibold text-gray-300 mb-1">
                      {t('awakened.medium_label', 'Medium')}
                    </label>
                    <select
                      id={`${calibId}-${faction.faction_id}-med`}
                      aria-describedby={`${calibId}-${faction.faction_id}-desc`}
                      value={calMed}
                      onChange={(e) => setCalMed(e.target.value)}
                      className="hk-input w-full text-xs py-1.5 px-2"
                    >
                      {['direct_manifestation', 'ordnance_imbuement', 'somatic_overdrive', 'autonomous_construct'].map((mk) => (
                        <option key={mk} value={mk}>{t(`awakened.mediums.${mk}`, mk)}</option>
                      ))}
                    </select>
                  </div>
                </div>
                <button
                  type="button"
                  disabled={Boolean(factionBusy)}
                  onClick={() => onFactionOp?.(faction.faction_id, 'calibrate', {
                    attribute: calAttr,
                    combat_archetype: calArch,
                    ability_medium: calMed,
                  })}
                  className="w-full hk-btn text-xs border bg-cyan-950/60 hover:bg-cyan-900/70 border-cyan-500/60 text-cyan-100 py-2 px-3"
                >
                  {t('awakened.calibration_btn', {
                    cost: calibCost,
                    defaultValue: `Calibrate Resonance (${calibCost} + 1x Hume Core)`,
                  })}
                </button>
              </section>
            )}
          </>
        ) : (
          <section className="hk-flat-section space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-xs font-semibold text-gray-100 uppercase tracking-wider flex items-center gap-1.5">
                <Crown size={13} className="text-amber-300 shrink-0" aria-hidden="true" />
                <span>{t('codex.leadership_hierarchy', 'Leadership Hierarchy')}</span>
              </h3>
              <span className="font-mono text-[11px] text-gray-300 tabular-nums">
                1–{maxRank}
              </span>
            </div>

            <div className="space-y-1">
              {unifiedRanks.map((entry) => {
                const isCurTier = isMember && (isAnomMainFaction ? curPromoTier : playerRank) === entry.rank;
                return (
                  <div
                    key={entry.rank}
                    className={`hk-flat-row flex-col items-stretch gap-1 text-xs ${
                      isCurTier ? 'border-l-2 border-l-amber-400 pl-2.5' : ''
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-1.5 min-w-0">
                        <span className="hk-chip text-[11px] font-mono text-fantasy-accent border-fantasy-border/50">
                          R{entry.rank}
                        </span>
                        <span className="font-semibold text-gray-100 leading-snug">{entry.title}</span>
                        {entry.isLeader && <Crown size={12} className="text-amber-300 shrink-0" aria-hidden="true" />}
                        {isCurTier && (
                          <span className="hk-chip text-[11px] bg-amber-500/20 text-amber-200 border-amber-500/45 font-semibold uppercase">
                            {t('codex.you_badge', 'You')}
                          </span>
                        )}
                      </div>
                      <span className="font-mono text-[11px] text-gray-300 shrink-0 tabular-nums">
                        {entry.reqRep} Rep
                      </span>
                    </div>

                    {entry.holders.length > 0 && (
                      <ul className="pl-1 space-y-0.5 text-xs text-gray-300">
                        {entry.holders.map((holder, hIdx) => (
                          <li key={`${entry.rank}-${holder.name || hIdx}`} className="flex flex-wrap items-center gap-x-1.5">
                            <span className="text-gray-200 font-medium">
                              {holder.is_vacant ? t('codex.vacant', 'Vacant') : holder.name}
                            </span>
                            {holder.title && holder.title !== entry.title && (
                              <span className="text-gray-300">— {holder.title}</span>
                            )}
                            {holder.is_player && (
                              <span className="hk-chip text-[11px] bg-amber-500/20 text-amber-200 border-amber-500/45 font-semibold uppercase">
                                {t('codex.you_badge', 'You')}
                              </span>
                            )}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                );
              })}
            </div>
          </section>
        )}
      </div>
    </AcrylicModal>
  );
};

export default CodexFactionModal;

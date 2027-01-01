import { useRef } from 'react';
import { Coins, Lock, MapPin, RefreshCw, ShieldAlert, X } from 'lucide-react';
import { cleanProseLocations, formatCleanLocation } from '../../utils/locationFormat';
import { formatScenarioCurrency, getScenarioCurrency } from '../../utils/currency';
import {
  getFactionBoardPillLabel,
  isFactionBountyItem,
  resolveGeneralBoardMeta,
} from '../../utils/bountyScope';

const PhoneBountiesApp = ({
  branding,
  boardMode = 'general',
  generatingBounties,
  onRefreshBounties,
  bountySubTab,
  onChangeBountySubTab,
  bountySourceTab = 'all',
  onChangeBountySourceTab,
  allAvailableBounties = [],
  availableBounties = [],
  activeBounties = [],
  factionsList = [],
  boardMeta = null,
  selectedFactionFilter,
  onSelectFactionFilter,
  bountyActionBanner,
  onClearBanner,
  onAcceptBounty,
  onAbandonBounty,
  busyBountyId = null,
  bountyBoardLockedReason = null,
  commsOffline = false,
  scenario = 'fantasy',
  t,
}) => {
  const tabRefs = useRef({});
  const isBusy = Boolean(busyBountyId);
  const isPrologueLocked = bountyBoardLockedReason === 'prologue';
  const currencyMeta = getScenarioCurrency(scenario);
  const currencyLabel = t(`currency.${currencyMeta.key}`, currencyMeta.name);
  const isSchoolBoard = boardMode === 'school';
  const effectiveBoardMeta = boardMeta || resolveGeneralBoardMeta({ factions: factionsList, t });
  const eligibleFactions = isSchoolBoard
    ? (factionsList || []).filter((f) => f && f.bounty_board_eligible !== false)
    : effectiveBoardMeta.eligibleFactions;
  const allFactionCount = allAvailableBounties.filter(isFactionBountyItem).length;
  const appTitle = isSchoolBoard
    ? branding.school_bounty_app_name || t('phone.apps.campus_requests', 'Campus Requests')
    : branding.bounty_app_name ||
      branding.bounties_app_name ||
      t('phone.apps.bounty_board', 'Bounty Board');

  return (
    <div className="flex-1 flex flex-col h-full space-y-2.5 min-h-0">
      {/* Clean Single Header */}
      <div className="flex items-center justify-between pb-1.5 border-b border-white/10 shrink-0">
        <h4 className="font-bold text-base text-gray-100 flex items-center gap-1.5">
          <ShieldAlert
            size={16}
            className={isSchoolBoard ? 'text-fuchsia-300' : 'text-rose-300'}
            aria-hidden="true"
          />
          <span>{appTitle}</span>
        </h4>
        {!isPrologueLocked && (
          <button
            type="button"
            disabled={commsOffline || generatingBounties}
            onClick={() => onRefreshBounties()}
            aria-label={t('phone.bounties.refresh_title', 'Refresh Bulletin Requests')}
            title={t('phone.bounties.refresh_title', 'Refresh Bulletin Requests')}
            className="p-1.5 rounded-xl bg-white/[0.06] hover:bg-white/[0.12] text-gray-200 border border-white/15 transition-colors cursor-pointer disabled:text-gray-400 disabled:bg-white/[0.03] disabled:cursor-not-allowed"
          >
            <RefreshCw
              size={14}
              className={generatingBounties ? 'animate-spin text-rose-300' : ''}
              aria-hidden="true"
            />
          </button>
        )}
      </div>

      {/* Sub-tabs */}
      <div
        role="tablist"
        aria-label={t('phone.bounties.tabs_aria', 'Bounty board views')}
        onKeyDown={(e) => {
          if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
            e.preventDefault();
            const next = bountySubTab === 'available' ? 'active' : 'available';
            onChangeBountySubTab(next);
            tabRefs.current[next]?.focus();
          }
        }}
        className="flex bg-white/[0.06] p-1 rounded-xl gap-1 shrink-0"
      >
        <button
          ref={(el) => {
            tabRefs.current.available = el;
          }}
          type="button"
          role="tab"
          aria-selected={bountySubTab === 'available'}
          tabIndex={bountySubTab === 'available' ? 0 : -1}
          onClick={() => onChangeBountySubTab('available')}
          className={`flex-1 flex items-center justify-center gap-1 py-1.5 rounded-lg text-xs font-semibold transition-colors cursor-pointer ${
            bountySubTab === 'available'
              ? 'bg-rose-500/25 text-rose-100 border border-rose-400/50'
              : 'text-gray-300 hover:text-white border border-transparent'
          }`}
        >
          <span>
            {t('phone.bounties.tab_available', 'Available ({{count}})', {
              count: availableBounties.length,
            })}
          </span>
        </button>
        <button
          ref={(el) => {
            tabRefs.current.active = el;
          }}
          type="button"
          role="tab"
          aria-selected={bountySubTab === 'active'}
          tabIndex={bountySubTab === 'active' ? 0 : -1}
          onClick={() => onChangeBountySubTab('active')}
          className={`flex-1 flex items-center justify-center gap-1 py-1.5 rounded-lg text-xs font-semibold transition-colors cursor-pointer ${
            bountySubTab === 'active'
              ? 'bg-amber-500/25 text-amber-100 border border-amber-400/50'
              : 'text-gray-300 hover:text-white border border-transparent'
          }`}
        >
          <span>
            {t('phone.bounties.tab_active', 'Active ({{count}})', {
              count: activeBounties.length,
            })}
          </span>
        </button>
      </div>

      {/* Source Scope Filters (Available tab when unlocked) */}
      {!isPrologueLocked && bountySubTab === 'available' && onChangeBountySourceTab && (
        <div className="flex bg-white/[0.04] p-0.5 rounded-lg gap-1 shrink-0">
          {[
            { id: 'all', label: t('phone.bounties.tab_all', 'All') },
            {
              id: 'generic',
              label: isSchoolBoard
                ? t('phone.bounties.tab_campus_errands', 'Campus Errands')
                : t('phone.bounties.tab_generic', 'Commissions'),
            },
            {
              id: 'faction',
              label: isSchoolBoard
                ? t('phone.bounties.tab_club_commissions', 'Clubs')
                : effectiveBoardMeta.factionTabLabel,
              title: !isSchoolBoard ? effectiveBoardMeta.factionTabTitle : undefined,
            },
          ].map((tab) => (
            <button
              key={tab.id}
              type="button"
              title={tab.title}
              onClick={() => onChangeBountySourceTab(tab.id)}
              className={`flex-1 py-1 px-2 rounded-md text-xs font-semibold transition-colors cursor-pointer ${
                bountySourceTab === tab.id
                  ? isSchoolBoard
                    ? 'bg-fuchsia-500/25 text-fuchsia-100 border border-fuchsia-400/45'
                    : 'bg-rose-500/25 text-rose-100 border border-rose-400/45'
                  : 'text-gray-300 hover:text-white border border-transparent'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>
      )}

      {/* Eligible Faction Sub-Board Pills (shown only inside 3rd tab when multiple eligible boards exist) */}
      {!isPrologueLocked &&
        bountySubTab === 'available' &&
        bountySourceTab === 'faction' &&
        (isSchoolBoard ? eligibleFactions.length > 0 : eligibleFactions.length > 1) && (
          <div className="flex flex-wrap items-center gap-1.5 pb-0.5 shrink-0">
            <button
              type="button"
              onClick={() => onSelectFactionFilter('all')}
              className={`px-2.5 py-1 rounded-full text-xs font-semibold transition-colors shrink-0 border cursor-pointer ${
                selectedFactionFilter === 'all'
                  ? 'bg-rose-500/25 text-rose-100 border-rose-400/50'
                  : 'bg-white/[0.06] text-gray-300 border-white/10 hover:text-white'
              }`}
            >
              {t('phone.bounties.all_count', 'All ({{count}})', {
                count: allFactionCount,
              })}
            </button>
            {eligibleFactions.map((f) => {
              const fKey = f.faction_id || f.name;
              const pillLabel = getFactionBoardPillLabel(f, t);
              return (
                <button
                  key={fKey}
                  type="button"
                  onClick={() => onSelectFactionFilter(fKey)}
                  title={f.name}
                  className={`px-2.5 py-1 rounded-full text-xs font-semibold transition-colors shrink-0 border cursor-pointer ${
                    selectedFactionFilter === fKey
                      ? 'bg-purple-500/25 text-purple-100 border-purple-400/50'
                      : 'bg-white/[0.06] text-gray-300 border-white/10 hover:text-white'
                  }`}
                >
                  {pillLabel}
                </button>
              );
            })}
          </div>
        )}

      {/* Action Banner */}
      {bountyActionBanner && (
        <div
          role={bountyActionBanner.type === 'error' ? 'alert' : 'status'}
          className={`p-2.5 rounded-xl text-xs border flex items-center justify-between gap-2 shrink-0 ${
            bountyActionBanner.type === 'ok'
              ? 'bg-emerald-950/50 border-emerald-500/45 text-emerald-100'
              : bountyActionBanner.type === 'warn'
                ? 'bg-amber-950/45 border-amber-500/45 text-amber-100'
                : 'bg-rose-950/50 border-rose-500/45 text-rose-100'
          }`}
        >
          <p className="leading-snug">{bountyActionBanner.text}</p>
          <button
            type="button"
            onClick={onClearBanner}
            aria-label={t('common.dismiss', 'Dismiss')}
            className="text-gray-300 hover:text-white cursor-pointer shrink-0"
          >
            <X size={13} aria-hidden="true" />
          </button>
        </div>
      )}

      {/* Content */}
      <div className="flex-1 overflow-y-auto custom-scrollbar pr-0.5 min-h-0">
        {bountySubTab === 'available' ? (
          isPrologueLocked ? (
            <div
              data-testid="bounty-prologue-lock"
              className="text-center py-12 px-4 text-gray-300 space-y-2"
            >
              <Lock size={28} className="mx-auto text-amber-300" aria-hidden="true" />
              <p className="text-xs text-gray-100 font-semibold">
                {t('phone.bounties.prologue_locked_title', 'Board opens after the Prologue')}
              </p>
              <p className="text-xs text-gray-300 leading-snug">
                {t(
                  'phone.bounties.prologue_locked_desc',
                  'Complete your opening scene to unlock bulletin contracts and guild commissions.'
                )}
              </p>
            </div>
          ) : (
            (() => {
              const selectedFactionObj =
                selectedFactionFilter !== 'all'
                  ? eligibleFactions.find((f) => (f.faction_id || f.name) === selectedFactionFilter)
                  : null;
              const activeTargetFaction =
                selectedFactionObj ||
                (bountySourceTab === 'faction' && !isSchoolBoard
                  ? effectiveBoardMeta.defaultFactionTarget
                  : null);
              const isSelectedLocked = Boolean(
                activeTargetFaction && activeTargetFaction.bounty_board_eligible === false
              );
              const targetBoardLabel = activeTargetFaction
                ? getFactionBoardPillLabel(activeTargetFaction, t)
                : '';
              return availableBounties.length === 0 ? (
                <div className="text-center py-12 px-4 text-gray-300 space-y-3">
                  <ShieldAlert size={28} className="mx-auto text-rose-300" aria-hidden="true" />
                  <div className="space-y-1">
                    <p className="text-xs text-gray-100 font-semibold">
                      {isSelectedLocked
                        ? t(
                            'phone.bounties.locked_faction_title',
                            'Access restricted for this faction board'
                          )
                        : activeTargetFaction
                          ? t(
                              'phone.bounties.no_board_tasks',
                              'No {{board}} commissions posted yet',
                              { board: targetBoardLabel }
                            )
                          : selectedFactionFilter !== 'all'
                            ? t(
                                'phone.bounties.no_faction_tasks',
                                'No faction tasks currently posted'
                              )
                            : t('phone.bounties.quiet_title', 'Bulletin is quiet right now')}
                    </p>
                    <p className="text-xs text-gray-300 leading-snug">
                      {isSelectedLocked
                        ? t(
                            'phone.bounties.locked_faction_desc',
                            'Outlaw operatives are blacklisted from Bureau contracts; private internal boards are restricted to enlisted members.'
                          )
                        : activeTargetFaction || selectedFactionFilter !== 'all'
                          ? t(
                              'phone.bounties.request_faction_desc',
                              'Request contracts directly from this faction.'
                            )
                          : isSchoolBoard
                            ? t(
                                'phone.bounties.generate_campus_desc',
                                'Generate live campus requests and club tasks.'
                              )
                            : t(
                                'phone.bounties.generate_general_desc',
                                'Generate live contracts on the bulletin board.'
                              )}
                    </p>
                  </div>
                  <button
                    type="button"
                    disabled={commsOffline || generatingBounties || isSelectedLocked}
                    onClick={() =>
                      onRefreshBounties(
                        activeTargetFaction
                          ? activeTargetFaction.faction_id || activeTargetFaction.name
                          : selectedFactionFilter !== 'all'
                            ? selectedFactionFilter
                            : null
                      )
                    }
                    className={`px-3.5 py-2 rounded-xl text-xs font-semibold transition-colors border ${
                      commsOffline || isSelectedLocked || generatingBounties
                        ? 'bg-white/[0.03] text-gray-400 border-white/10 cursor-not-allowed'
                        : 'bg-rose-500/25 hover:bg-rose-500/35 text-rose-100 border-rose-400/50 cursor-pointer'
                    }`}
                  >
                    {isSelectedLocked
                      ? t('phone.bounties.locked_faction_btn', 'Board Restricted')
                      : generatingBounties
                        ? t('phone.bounties.generating', 'Generating...')
                        : activeTargetFaction
                          ? t(
                              'phone.bounties.request_board_tasks_btn',
                              'Request {{board}} Commissions',
                              { board: targetBoardLabel }
                            )
                          : selectedFactionFilter !== 'all'
                            ? t('phone.bounties.request_faction_btn', 'Request Faction Tasks')
                            : t('phone.bounties.generate_btn', 'Generate New Requests')}
                  </button>
                </div>
              ) : (
                availableBounties.map((bounty, idx) => {
                  const isLocked = bounty.anomalous_eligible === false;
                  const targetPerson = bounty.target_npc || bounty.target_name || '';
                  return (
                    <div key={bounty.quest_id || idx} className="hk-phone-row py-3 px-1 space-y-2">
                      <div className="flex justify-between items-start gap-2">
                        <div className="min-w-0">
                          <span className="font-semibold text-xs text-gray-100 block leading-snug">
                            {cleanProseLocations(bounty.title)}
                          </span>
                          <span className="text-[11px] font-mono text-rose-200 block mt-0.5">
                            {bounty.quest_type || t('phone.bounties.default_type', 'Request')}
                            {targetPerson ? ` • ${targetPerson}` : ''}
                          </span>
                        </div>
                        <div className="flex flex-wrap items-center gap-1 shrink-0 justify-end">
                          {bounty.is_festival_bounty && (
                            <span className="text-[11px] font-semibold px-1.5 py-0.5 rounded-full bg-amber-950/70 text-amber-200 border border-amber-400/45 leading-none">
                              {t('phone.bounties.festival_badge', 'Festival')}
                            </span>
                          )}
                          {bounty.is_apex_contract && (
                            <span className="text-[11px] font-semibold px-1.5 py-0.5 rounded-full bg-rose-950/80 text-rose-200 border border-rose-400/55 leading-none">
                              {t('phone.bounties.apex_badge', 'Apex')}
                            </span>
                          )}
                          {bounty.target_realm_id === 'realm_city_metro' && (
                            <span className="text-[11px] font-mono px-1.5 py-0.5 rounded-full bg-sky-950/70 text-sky-200 border border-sky-400/45 leading-none">
                              {t('spirit_realm.target_human_world', 'Human World')}
                            </span>
                          )}
                          {bounty.target_realm_id === 'realm_veiled_spirit_world' && (
                            <span className="text-[11px] font-mono px-1.5 py-0.5 rounded-full bg-indigo-950/70 text-indigo-200 border border-indigo-400/45 leading-none">
                              {t('spirit_realm.target_veiled_realm', 'Veiled Realm')}
                            </span>
                          )}
                          {bounty.ghoul_track === 'dark_crime' && (
                            <span className="text-[11px] font-mono px-1.5 py-0.5 rounded-full bg-rose-950/70 text-rose-200 border border-rose-400/45 leading-none">
                              {t('spirit_realm.ghoul_track_dark', 'Dark Track')}
                            </span>
                          )}
                          {bounty.ghoul_track === 'grey_neutral' && (
                            <span className="text-[11px] font-mono px-1.5 py-0.5 rounded-full bg-slate-900/75 text-gray-200 border border-white/20 leading-none">
                              {t('spirit_realm.ghoul_track_grey', 'Grey Track')}
                            </span>
                          )}
                          {bounty.is_crisis_commission && (
                            <span className="text-[11px] font-mono px-1.5 py-0.5 rounded-full bg-rose-950/80 text-rose-100 border border-rose-400/55 leading-none">
                              {t('spirit_realm.urgent_crisis_badge', 'Urgent Surge')}
                            </span>
                          )}
                          {isLocked && (
                            <span
                              className="text-[11px] px-1.5 py-0.5 rounded-full bg-rose-950/75 text-rose-200 border border-rose-400/45 leading-none"
                              title={
                                bounty.anomalous_lock_reason ||
                                t('phone.bounties.locked_faction_btn', 'Board Restricted')
                              }
                            >
                              🔒
                            </span>
                          )}
                        </div>
                      </div>

                      {bounty.target_location && (
                        <div className="flex items-center gap-1 text-xs text-gray-200">
                          <MapPin size={12} className="text-amber-300 shrink-0" aria-hidden="true" />
                          <span>{formatCleanLocation(bounty.target_location)}</span>
                        </div>
                      )}

                      <p className="text-xs text-gray-200 leading-snug">
                        {cleanProseLocations(bounty.objective || bounty.description)}
                      </p>

                      {isLocked && bounty.anomalous_lock_reason && (
                        <div className="border-l-2 border-rose-400/55 pl-2 text-xs text-rose-200 leading-snug">
                          {bounty.anomalous_lock_reason}
                        </div>
                      )}

                      <div className="flex flex-wrap items-center gap-1.5 text-[11px] font-mono tabular-nums">
                        {bounty.reward_gold > 0 && (
                          <span className="px-1.5 py-0.5 rounded-full bg-amber-950/50 text-amber-200 border border-amber-400/35 leading-none">
                            {formatScenarioCurrency(bounty.reward_gold, scenario)}
                          </span>
                        )}
                        {bounty.reward_xp > 0 && (
                          <span className="px-1.5 py-0.5 rounded-full bg-purple-950/50 text-purple-200 border border-purple-400/35 leading-none">
                            {bounty.reward_xp} XP
                          </span>
                        )}
                        {bounty.reward_item && (
                          <span
                            title={bounty.reward_item}
                            className="px-1.5 py-0.5 rounded-full bg-cyan-950/50 text-cyan-200 border border-cyan-400/35 truncate max-w-[165px] leading-none"
                          >
                            {bounty.reward_item}
                          </span>
                        )}
                        {bounty.faction_rep_reward > 0 && (
                          <span className="px-1.5 py-0.5 rounded-full bg-emerald-950/50 text-emerald-200 border border-emerald-400/35 leading-none">
                            +{bounty.faction_rep_reward} {t('phone.bounties.rep_short', 'Rep')}
                          </span>
                        )}
                      </div>

                      <div className="flex flex-wrap items-center justify-end gap-1.5 pt-0.5">
                        {!isLocked && (
                          <button
                            type="button"
                            disabled={commsOffline || isBusy}
                            onClick={() => onAcceptBounty(bounty.quest_id, bounty.title, true)}
                            title={t('quests.haggle_advance_tooltip', {
                              currency: currencyLabel,
                              defaultValue: `Attempt a CHA check to haggle an upfront ${currencyLabel} advance`,
                            })}
                            className={`inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-semibold border transition-colors ${
                              commsOffline || isBusy
                                ? 'bg-white/[0.03] text-gray-400 border-white/10 cursor-not-allowed'
                                : 'bg-amber-500/20 hover:bg-amber-500/30 text-amber-100 border-amber-400/45 cursor-pointer'
                            }`}
                          >
                            <Coins size={12} aria-hidden="true" />
                            <span>{t('quests.accept_advance', 'Accept + Advance')}</span>
                          </button>
                        )}
                        <button
                          type="button"
                          disabled={commsOffline || isLocked || isBusy}
                          onClick={() => onAcceptBounty(bounty.quest_id, bounty.title, false)}
                          title={
                            isLocked
                              ? bounty.anomalous_lock_reason ||
                                t('phone.bounties.locked_faction_btn', 'Board Restricted')
                              : undefined
                          }
                          className={`px-3 py-1.5 rounded-lg text-xs font-semibold border transition-colors ${
                            commsOffline || isLocked || isBusy
                              ? 'bg-white/[0.03] text-gray-400 border-white/10 cursor-not-allowed'
                              : 'bg-rose-500/25 hover:bg-rose-500/35 text-rose-100 border-rose-400/50 cursor-pointer'
                          }`}
                        >
                          {isLocked
                            ? t('phone.bounties.locked_faction_btn', 'Board Restricted')
                            : busyBountyId === bounty.quest_id
                              ? t('common.loading', 'Loading...')
                              : t('phone.bounties.accept_btn', 'Accept')}
                        </button>
                      </div>
                    </div>
                  );
                })
              );
            })()
          )
        ) : activeBounties.length === 0 ? (
          <div className="text-center py-12 px-4 text-gray-300 space-y-1.5">
            <ShieldAlert size={28} className="mx-auto text-gray-300" aria-hidden="true" />
            <p className="text-xs text-gray-100 font-semibold">
              {t('phone.planner.no_active_tasks', 'No active tasks in progress')}
            </p>
            <p className="text-xs text-gray-300">
              {t(
                'phone.bounties.empty_active_hint',
                'Switch to Available and accept requests to track them here.'
              )}
            </p>
          </div>
        ) : (
          activeBounties.map((quest, idx) => {
            const isMandatory = String(quest.quest_id || '').startsWith('MAND-');
            const targetPerson = quest.target_npc || quest.target_name || '';
            return (
              <div key={quest.quest_id || idx} className="hk-phone-row py-3 px-1 space-y-2">
                <div className="flex justify-between items-start gap-2">
                  <div className="min-w-0">
                    <span className="font-semibold text-xs text-amber-100 block leading-snug">
                      {cleanProseLocations(quest.title)}
                    </span>
                    <span className="text-[11px] font-mono text-gray-300 block mt-0.5">
                      {quest.quest_type}
                      {targetPerson ? ` • ${targetPerson}` : ''}
                    </span>
                  </div>
                  <div className="flex flex-wrap items-center gap-1 shrink-0 justify-end">
                    {isMandatory && (
                      <span className="text-[11px] font-semibold px-2 py-0.5 rounded-full bg-rose-950/75 text-rose-200 border border-rose-400/50 leading-none">
                        {t('phone.bounties.mandatory_badge', 'Mandatory')}
                      </span>
                    )}
                    {quest.is_festival_bounty && (
                      <span className="text-[11px] font-semibold px-1.5 py-0.5 rounded-full bg-amber-950/70 text-amber-200 border border-amber-400/45 leading-none">
                        {t('phone.bounties.festival_badge', 'Festival')}
                      </span>
                    )}
                    {quest.is_apex_contract && (
                      <span className="text-[11px] font-semibold px-1.5 py-0.5 rounded-full bg-rose-950/80 text-rose-200 border border-rose-400/55 leading-none">
                        {t('phone.bounties.apex_badge', 'Apex')}
                      </span>
                    )}
                  </div>
                </div>

                {quest.target_location && (
                  <div className="flex items-center gap-1 text-xs text-gray-200">
                    <MapPin size={12} className="text-amber-300 shrink-0" aria-hidden="true" />
                    <span>{formatCleanLocation(quest.target_location)}</span>
                  </div>
                )}

                <p className="text-xs text-gray-200 leading-snug">
                  {cleanProseLocations(quest.objective)}
                </p>

                {quest.progress && (
                  <div className="text-[11px] font-mono text-cyan-200">
                    {t('phone.bounties.progress_label', 'Progress: {{progress}}', {
                      progress: quest.progress,
                    })}
                  </div>
                )}

                <div className="flex items-center justify-between gap-2 pt-0.5">
                  <div className="flex items-center gap-2 text-[11px] font-mono tabular-nums text-gray-300">
                    {quest.reward_gold > 0 && (
                      <span>{formatScenarioCurrency(quest.reward_gold, scenario)}</span>
                    )}
                    {quest.reward_xp > 0 && <span>{quest.reward_xp} XP</span>}
                  </div>
                  {!isMandatory && (
                    <button
                      type="button"
                      disabled={commsOffline || isBusy}
                      onClick={() => onAbandonBounty(quest.quest_id, quest.title)}
                      className="px-2.5 py-1 rounded-lg text-xs font-semibold text-gray-200 hover:text-rose-100 hover:bg-rose-500/20 border border-white/15 hover:border-rose-400/45 transition-colors cursor-pointer disabled:text-gray-400 disabled:bg-white/[0.03] disabled:cursor-not-allowed"
                    >
                      {t('phone.bounties.abandon_btn', 'Abandon Task')}
                    </button>
                  )}
                </div>
              </div>
            );
          })
        )}
      </div>
    </div>
  );
};

export default PhoneBountiesApp;

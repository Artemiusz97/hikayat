import { useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  ChevronDown,
  ChevronRight,
  Coins,
  Lock,
  MapPin,
  PlusCircle,
  RefreshCw,
  ShieldAlert,
  X,
} from 'lucide-react';
import { AcrylicModal } from '../Common/MotionPrimitives';
import {
  cleanProseLocations,
  formatCleanLocation,
  formatFullLocationPath,
} from '../../utils/locationFormat';
import { formatScenarioCurrency, getScenarioCurrency } from '../../utils/currency';
import {
  getFactionBoardPillLabel,
  isFactionBountyItem,
  isSchoolBountyItem,
  matchesFactionFilter,
  resolveGeneralBoardMeta,
} from '../../utils/bountyScope';

const BountyBoardModal = ({
  isOpen,
  onClose,
  codexHook,
  session = null,
  factionId = null,
  onRefreshCharacter = null,
}) => {
  const { t } = useTranslation();
  const scenario = session?.scenario || 'fantasy';
  const currencyMeta = getScenarioCurrency(scenario);
  const currencyLabel = t(`currency.${currencyMeta.key}`, currencyMeta.name);

  const {
    availableBounties = [],
    factions = [],
    noticeBoardLabel = 'Notice Board',
    noticeBoardEmoji = '📋',
    bountyBoardLockedReason = null,
    playerProfile = null,
    generateBounties,
    bountyAction,
  } = codexHook || {};

  const isPrologueLocked =
    (bountyBoardLockedReason || session?.bounty_board_locked_reason) === 'prologue';
  const isStudentOrigin = Boolean(
    (playerProfile || session?.player_profile)?.is_student
  );

  const [scopeFilter, setScopeFilter] = useState('all'); // 'all' | 'generic' | 'faction' | 'school'
  const [selectedFactionId, setSelectedFactionId] = useState('all');
  const [expandedMap, setExpandedMap] = useState({});
  const [busyAction, setBusyAction] = useState(null);
  const [feedback, setFeedback] = useState(null);

  useEffect(() => {
    if (isOpen) {
      setScopeFilter('all');
      setSelectedFactionId('all');
      setFeedback(null);
    }
  }, [isOpen, factionId, session?.id]);

  const boardMeta = useMemo(
    () => resolveGeneralBoardMeta({ factions, t }),
    [factions, t]
  );

  useEffect(() => {
    if (selectedFactionId === 'all') return;
    const stillEligible = boardMeta.eligibleFactions.some(
      (f) => (f?.faction_id || f?.name) === selectedFactionId
    );
    if (!stillEligible) {
      setSelectedFactionId('all');
    }
  }, [boardMeta.eligibleFactions, selectedFactionId]);

  const targetFaction = useMemo(() => {
    if (!factionId) return null;
    const needle = String(factionId).trim().toLowerCase();
    return (
      (factions || []).find(
        (f) => String(f?.faction_id || '').trim().toLowerCase() === needle
      ) || null
    );
  }, [factions, factionId]);

  const boardTitle = targetFaction?.name
    ? `${targetFaction.name} — ${t('quests.bounties', 'Contracts')}`
    : noticeBoardLabel || session?.notice_board_label || t('quests.notice_board', 'Notice Board');
  const boardEmoji = noticeBoardEmoji || session?.notice_board_emoji || '📋';

  const filteredBounties = useMemo(() => {
    return (availableBounties || []).filter((b) => {
      if (!b) return false;
      const isSchoolB = isSchoolBountyItem(b);
      if (!isStudentOrigin && isSchoolB) return false;
      if (targetFaction) {
        const bFac = String(b?.faction_id || b?.faction_name || b?.faction || '').toLowerCase();
        const bSrc = String(b?.board_source || '').toLowerCase();
        const tId = String(targetFaction.faction_id || '').toLowerCase();
        const tName = String(targetFaction.name || '').toLowerCase();
        const tArch = String(targetFaction.archetype_key || '').toLowerCase();
        return Boolean(
          (tId && bFac === tId) ||
            (tName && bFac.includes(tName)) ||
            (tArch && bSrc === tArch)
        );
      }
      const isFactionB = isFactionBountyItem(b);
      if (scopeFilter === 'school') return isSchoolB;
      if (scopeFilter === 'generic') return !isSchoolB && !isFactionB;
      if (scopeFilter === 'faction') {
        if (isSchoolB || !isFactionB) return false;
        if (selectedFactionId !== 'all') {
          return matchesFactionFilter(b, selectedFactionId, boardMeta.eligibleFactions);
        }
        return true;
      }
      return true;
    });
  }, [availableBounties, isStudentOrigin, targetFaction, scopeFilter, selectedFactionId, boardMeta.eligibleFactions]);

  const scopePills = [
    { id: 'all', label: t('phone.bounties.tab_all', 'All') },
    { id: 'generic', label: t('phone.bounties.tab_generic', 'Commissions') },
    {
      id: 'faction',
      label: boardMeta.factionTabLabel,
      title: boardMeta.factionTabTitle,
    },
    ...(isStudentOrigin
      ? [{ id: 'school', label: t('phone.bounties.tab_campus', 'Campus') }]
      : []),
  ];

  const handleRefresh = async () => {
    if (!generateBounties || busyAction || isPrologueLocked) return;
    setBusyAction('generate');
    setFeedback(null);
    try {
      const resolvedFactionId = targetFaction
        ? targetFaction.faction_id || null
        : scopeFilter === 'faction'
          ? selectedFactionId !== 'all'
            ? selectedFactionId
            : boardMeta.defaultFactionTarget?.faction_id || null
          : null;
      const boardScope = targetFaction
        ? null
        : scopeFilter !== 'all'
          ? scopeFilter
          : null;
      await generateBounties(true, resolvedFactionId, boardScope);
      setFeedback({
        type: 'ok',
        text: t('quests.board_refreshed', {
          board: boardTitle,
          defaultValue: `Refreshed ${boardTitle} postings.`,
        }),
      });
    } catch (err) {
      setFeedback({
        type: 'error',
        text: err?.message || t('quests.board_refresh_failed', 'Could not generate bounties.'),
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleAccept = async (questId, haggleAdvance = false) => {
    if (!bountyAction || busyAction || isPrologueLocked) return;
    setBusyAction(`${haggleAdvance ? 'adv' : 'acc'}:${questId}`);
    setFeedback(null);
    try {
      const res = await bountyAction(questId, 'accept', haggleAdvance);
      if (onRefreshCharacter && (haggleAdvance || res?.status === 'Failed')) {
        onRefreshCharacter();
      }
      setFeedback({
        type: res?.status === 'Failed' ? 'warn' : 'ok',
        text: res?.message || t('quests.bounty_accepted', 'Contract accepted.'),
      });
    } catch (err) {
      setFeedback({
        type: 'error',
        text: err?.message || t('quests.bounty_accept_failed', 'Failed to accept contract.'),
      });
    } finally {
      setBusyAction(null);
    }
  };

  if (!isOpen) return null;

  return (
    <AcrylicModal
      isOpen={isOpen}
      onClose={onClose}
      label={boardTitle}
      maxWidthClass="max-w-2xl"
      zIndexClass="z-[60]"
    >
      {/* Header */}
      <div className="px-4 py-3 border-b border-fantasy-border/30 flex items-center justify-between gap-2 shrink-0">
        <div className="flex items-center gap-2 min-w-0">
          <span aria-hidden="true" className="text-base leading-none shrink-0">
            {boardEmoji}
          </span>
          <h2 className="font-rpg font-bold text-sm sm:text-base text-gray-100 leading-snug break-words">
            {boardTitle}
          </h2>
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          <button
            type="button"
            disabled={Boolean(busyAction) || isPrologueLocked}
            onClick={handleRefresh}
            className={`hk-btn text-xs border gap-1.5 py-1 px-2.5 ${
              isPrologueLocked
                ? 'border-fantasy-border/35 text-gray-300 cursor-not-allowed'
                : 'bg-fantasy-accent/20 hover:bg-fantasy-accent/30 text-fantasy-accent border-fantasy-accent/45'
            }`}
          >
            <RefreshCw
              size={12}
              className={busyAction === 'generate' ? 'animate-spin' : ''}
              aria-hidden="true"
            />
            <span>
              {isPrologueLocked || filteredBounties.length === 0
                ? t('quests.post_bounties', 'Post Bounties')
                : t('quests.refresh_board', 'Refresh Board')}
            </span>
          </button>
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

      {/* Body */}
      <div className="flex-initial min-h-0 overflow-y-auto overscroll-contain custom-scrollbar p-4 space-y-3">
        {!isPrologueLocked && !targetFaction && (
          <div className="space-y-2 pb-2 border-b border-white/[0.08]">
            <div className="flex flex-wrap items-center gap-1.5">
              {scopePills.map((pill) => {
                const active = scopeFilter === pill.id;
                return (
                  <button
                    key={pill.id}
                    type="button"
                    title={pill.title}
                    aria-pressed={active}
                    onClick={() => {
                      setScopeFilter(pill.id);
                      if (pill.id !== 'faction') setSelectedFactionId('all');
                    }}
                    className={`px-2.5 py-1 rounded-full text-xs font-semibold border transition-colors cursor-pointer ${
                      active
                        ? 'bg-fantasy-accent/20 text-fantasy-accent border-fantasy-accent/55'
                        : 'bg-gray-500/10 text-gray-300 border-white/[0.1] hover:text-gray-100'
                    }`}
                  >
                    {pill.label}
                  </button>
                );
              })}
            </div>
            {scopeFilter === 'faction' && boardMeta.eligibleFactions.length > 1 && (
              <div className="flex flex-wrap items-center gap-1.5">
                <button
                  type="button"
                  aria-pressed={selectedFactionId === 'all'}
                  onClick={() => setSelectedFactionId('all')}
                  className={`px-2.5 py-1 rounded-full text-xs font-semibold border transition-colors cursor-pointer ${
                    selectedFactionId === 'all'
                      ? 'bg-purple-500/25 text-purple-100 border-purple-400/50'
                      : 'bg-gray-500/10 text-gray-300 border-white/[0.1] hover:text-gray-100'
                  }`}
                >
                  {t('phone.bounties.tab_all', 'All')}
                </button>
                {boardMeta.eligibleFactions.map((fac) => {
                  const fKey = fac.faction_id || fac.name;
                  const active = selectedFactionId === fKey;
                  return (
                    <button
                      key={fKey}
                      type="button"
                      title={fac.name}
                      aria-pressed={active}
                      onClick={() => setSelectedFactionId(fKey)}
                      className={`px-2.5 py-1 rounded-full text-xs font-semibold border transition-colors cursor-pointer ${
                        active
                          ? 'bg-purple-500/25 text-purple-100 border-purple-400/50'
                          : 'bg-gray-500/10 text-gray-300 border-white/[0.1] hover:text-gray-100'
                      }`}
                    >
                      {getFactionBoardPillLabel(fac, t)}
                    </button>
                  );
                })}
              </div>
            )}
          </div>
        )}

        {feedback && (
          <div
            role={feedback.type === 'error' ? 'alert' : 'status'}
            className={`px-3 py-2 rounded-lg text-xs border flex items-start justify-between gap-2 ${
              feedback.type === 'error'
                ? 'bg-red-950/60 border-red-700/60 text-red-200'
                : feedback.type === 'warn'
                  ? 'bg-amber-950/60 border-amber-600/60 text-amber-200'
                  : 'bg-emerald-950/60 border-emerald-700/60 text-emerald-200'
            }`}
          >
            <span className="leading-snug hk-quest-prose">{feedback.text}</span>
            <button
              type="button"
              onClick={() => setFeedback(null)}
              aria-label={t('common.close', 'Close')}
              className="text-xs text-gray-200 hover:text-white shrink-0 px-1"
            >
              ✕
            </button>
          </div>
        )}

        {isPrologueLocked ? (
          <div
            data-testid="bounty-board-prologue-lock"
            className="hk-flat-section text-center py-8 px-4 space-y-2 border border-dashed border-amber-500/45 rounded-xl"
          >
            <Lock size={24} className="mx-auto text-amber-300" aria-hidden="true" />
            <p className="text-sm font-bold text-amber-200 leading-snug">
              {t('quests.bounty_unlocks_after_prologue', 'Unlocks after Prologue')}
            </p>
            <p className="text-xs text-gray-300 leading-snug">
              {t(
                'quests.bounty_unlocks_after_prologue_desc',
                'Complete the Prologue to unlock local bounties and side contracts.'
              )}
            </p>
          </div>
        ) : filteredBounties.length === 0 ? (
          <div className="hk-flat-section text-center py-8 px-4 space-y-2 border border-dashed border-fantasy-border/50 rounded-xl">
            <ShieldAlert size={24} className="mx-auto text-amber-300" aria-hidden="true" />
            <p className="text-xs text-gray-200">
              {t('quests.no_bounties', 'No unclaimed postings on the board right now.')}
            </p>
            <p className="text-xs text-gray-300">
              {t('quests.post_bounties_tip', 'Click "Post Bounties" above to generate fresh local contracts!')}
            </p>
          </div>
        ) : (
          <div className="space-y-2">
            {filteredBounties.map((b, idx) => {
              const bId = b.quest_id || `bounty-${idx}`;
              const isExpanded = expandedMap[bId] ?? false;
              const isLocked = b.anomalous_eligible === false;
              return (
                <div
                  key={bId}
                  className={`hk-flat-section border rounded-xl overflow-hidden transition-colors ${
                    isLocked
                      ? 'border-rose-500/40'
                      : 'border-fantasy-border/40 hover:border-amber-500/50'
                  }`}
                >
                  <button
                    type="button"
                    onClick={() =>
                      setExpandedMap((prev) => ({ ...prev, [bId]: !isExpanded }))
                    }
                    aria-expanded={isExpanded}
                    className="w-full px-3 py-2.5 flex justify-between items-center gap-2 text-left cursor-pointer group"
                  >
                    <h3 className="min-w-0 flex-1 font-semibold text-sm text-gray-100 leading-snug group-hover:text-amber-200 transition-colors">
                      {cleanProseLocations(b.title)}
                    </h3>
                    <div className="flex items-center gap-1.5 shrink-0">
                      <span className="hk-chip text-[11px] bg-amber-950/60 text-amber-200 border border-amber-700/50 uppercase font-semibold">
                        {b.quest_type || t('quests.contract_fallback', 'Contract')}
                      </span>
                      <span className="text-gray-400 group-hover:text-amber-200">
                        {isExpanded ? <ChevronDown size={15} /> : <ChevronRight size={15} />}
                      </span>
                    </div>
                  </button>

                  {isExpanded && (
                    <div className="px-3 py-2.5 border-t border-white/[0.08] space-y-2.5">
                      {(isLocked ||
                        b.target_realm_id === 'realm_city_metro' ||
                        b.target_realm_id === 'realm_veiled_spirit_world' ||
                        b.ghoul_track === 'dark_crime' ||
                        b.ghoul_track === 'grey_neutral' ||
                        b.is_crisis_commission) && (
                        <div className="flex flex-wrap items-center gap-1.5">
                          {b.target_realm_id === 'realm_city_metro' && (
                            <span className="hk-chip text-[11px] bg-sky-950/70 text-sky-200 border border-sky-700/60 uppercase font-semibold">
                              🏙️ {t('spirit_realm.target_human_world', 'Human World')}
                            </span>
                          )}
                          {b.target_realm_id === 'realm_veiled_spirit_world' && (
                            <span className="hk-chip text-[11px] bg-indigo-950/70 text-indigo-200 border border-indigo-700/60 uppercase font-semibold">
                              ⛩️ {t('spirit_realm.target_veiled_realm', 'Veiled Realm')}
                            </span>
                          )}
                          {b.ghoul_track === 'dark_crime' && (
                            <span className="hk-chip text-[11px] bg-rose-950/70 text-rose-200 border border-rose-700/60 uppercase font-semibold">
                              {t('spirit_realm.ghoul_track_dark', 'Dark Track')}
                            </span>
                          )}
                          {b.ghoul_track === 'grey_neutral' && (
                            <span className="hk-chip text-[11px] bg-slate-900/80 text-slate-200 border border-slate-600/60 uppercase font-semibold">
                              {t('spirit_realm.ghoul_track_grey', 'Grey Track')}
                            </span>
                          )}
                          {b.is_crisis_commission && (
                            <span className="hk-chip text-[11px] bg-red-950/80 text-red-200 border border-red-600/70 uppercase font-semibold">
                              ⚡ {t('spirit_realm.urgent_crisis_badge', 'Urgent Surge')}
                            </span>
                          )}
                        </div>
                      )}

                      <p className="text-xs text-gray-200 leading-relaxed hk-quest-prose">
                        {cleanProseLocations(b.objective || b.description)}
                      </p>

                      {b.target_location && (
                        <div
                          className="flex items-start gap-1.5 text-xs text-amber-200 leading-snug"
                          title={formatFullLocationPath(b.target_location)}
                        >
                          <MapPin size={13} className="text-amber-400 shrink-0 mt-0.5" aria-hidden="true" />
                          <span className="break-words">
                            <strong>{formatCleanLocation(b.target_location)}</strong>
                            {b.target_npc ? ` · ${b.target_npc}` : ''}
                          </span>
                        </div>
                      )}

                      {isLocked && b.anomalous_lock_reason && (
                        <div className="border-l-2 border-rose-500 bg-rose-950/30 rounded-r-lg px-2.5 py-1.5 text-xs text-rose-200 leading-snug">
                          🔒 {b.anomalous_lock_reason}
                        </div>
                      )}

                      <div className="flex items-center justify-between gap-2 flex-wrap pt-2 border-t border-white/[0.08]">
                        <div className="flex items-center gap-2.5 text-xs font-mono tabular-nums flex-wrap">
                          {b.reward_gold ? (
                            <span className="text-amber-300">
                              +{formatScenarioCurrency(b.reward_gold, scenario)}
                            </span>
                          ) : null}
                          {b.reward_xp ? (
                            <span className="text-purple-200">+{b.reward_xp} XP</span>
                          ) : null}
                          {b.reward_item ? (
                            <span className="text-cyan-200">🎁 {b.reward_item}</span>
                          ) : null}
                        </div>

                        <div className="flex items-center gap-1.5 flex-wrap">
                          <button
                            type="button"
                            disabled={Boolean(busyAction) || isLocked}
                            onClick={() => handleAccept(b.quest_id, false)}
                            title={
                              isLocked
                                ? b.anomalous_lock_reason ||
                                  t('phone.bounties.locked_faction_btn', '🔒 Board Restricted')
                                : undefined
                            }
                            className={`hk-btn text-xs border gap-1 py-1 px-2.5 ${
                              isLocked
                                ? 'border-fantasy-border/35 text-gray-300 cursor-not-allowed'
                                : 'bg-emerald-950/60 hover:bg-emerald-900/70 text-emerald-200 border-emerald-700/60 cursor-pointer'
                            }`}
                          >
                            <PlusCircle size={12} aria-hidden="true" />
                            <span>
                              {isLocked
                                ? t('phone.bounties.locked_faction_btn', '🔒 Board Restricted')
                                : t('quests.accept', 'Accept')}
                            </span>
                          </button>
                          {!isLocked && (
                            <button
                              type="button"
                              disabled={Boolean(busyAction)}
                              onClick={() => handleAccept(b.quest_id, true)}
                              className="hk-btn text-xs border gap-1 py-1 px-2.5 bg-amber-950/60 hover:bg-amber-900/70 text-amber-200 border-amber-700/60 cursor-pointer"
                              title={t('quests.haggle_advance_tooltip', {
                                currency: currencyLabel,
                                defaultValue: `Attempt a CHA check to haggle an upfront ${currencyLabel} advance`,
                              })}
                            >
                              <Coins size={12} aria-hidden="true" />
                              <span>{t('quests.accept_advance', 'Accept + Advance (CHA)')}</span>
                            </button>
                          )}
                        </div>
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>
    </AcrylicModal>
  );
};

export default BountyBoardModal;

import { useRef } from 'react';
import {
  ChevronLeft,
  Heart,
  Loader2,
  MessageSquare,
  RefreshCw,
  Rss,
  Search,
  Sparkles,
  UserPlus,
  Users,
  X,
} from 'lucide-react';
import { formatCleanLocation } from '../../utils/locationFormat';
import { getAvatarInitial } from './phoneHelpers';
import AnomalousTagBadge from '../Common/AnomalousTagBadge';

const formatFeedTag = (rawTag, t) => {
  const clean = String(rawTag || '').trim();
  const key = clean.toLowerCase();
  if (!key) return '';
  if (key === '#verifiedlead' || key === 'verified_lead') {
    return t('phone.feed.tag_verified_lead', 'Verified Lead');
  }
  if (key === '#campuschat' || key === 'campus_chat') {
    return t('phone.feed.tag_campus_chat', 'Campus Chat');
  }
  if (key === '#metrowatch' || key === 'metro_watch') {
    return t('phone.feed.tag_metro_watch', 'Metro Watch');
  }
  if (key === '#citychatter' || key === 'city_chatter') {
    return t('phone.feed.tag_city_chatter', 'City Chatter');
  }
  if (key === '#noise' || key === 'noise') {
    return t('phone.feed.tag_noise', 'Chatter');
  }
  if (key === 'rank_one') {
    return t('phone.feed.tag_rank_one', 'Top Rank');
  }
  if (key === 'bottom_three') {
    return t('phone.feed.tag_bottom_three', 'Probation Watch');
  }
  if (key === 'report_card') {
    return t('phone.feed.tag_report_card', 'Grades');
  }
  if (key === 'snow_closure') {
    return t('phone.feed.tag_snow_closure', 'Closure');
  }
  if (key === 'arc_scar') {
    return t('phone.feed.tag_arc_scar', 'Aftermath');
  }
  if (key === 'combat_notable') {
    return t('phone.feed.tag_combat_notable', 'Eyewitness');
  }
  if (key === 'combat_extraction') {
    return t('phone.feed.tag_combat_extraction', 'Extraction');
  }
  if (key === '#rumors' || key === 'rumor' || key === 'rumors') {
    return t('phone.feed.tag_rumor', 'Rumor');
  }
  if (key === '#campuslife' || key === 'campus_life') {
    return t('phone.feed.tag_campus_life', 'Campus Life');
  }
  if (key === '#breakupwatch' || key === 'breakup_watch') {
    return t('phone.feed.tag_breakup_watch', 'Breakup Watch');
  }
  if (key === '#birthdaytoast' || key === 'birthday_toast') {
    return t('phone.feed.tag_birthday_toast', 'Birthday');
  }
  if (key === '#festivalsighting' || key === 'festival_sighting') {
    return t('phone.feed.tag_festival_sighting', 'Festival');
  }
  if (key === '#snowedin' || key === 'snowed_in') {
    return t('phone.feed.tag_snowed_in', 'Snowed In');
  }
  if (key === '#gossip' || key === 'gossip') {
    return t('phone.feed.tag_gossip', 'Gossip');
  }
  if (key === '#scandal' || key === 'scandal') {
    return t('phone.feed.tag_scandal', 'Scandal');
  }
  return clean;
};

const PhoneFeedApp = ({
  branding,
  socialState,
  feedSubTab,
  onChangeFeedSubTab,
  feedBusy,
  feedBanner,
  onClearFeedBanner,
  onScourRumor,
  onRefreshFeed,
  gossipFeed = [],
  gossipHasMore = false,
  loadingOlderFeed = false,
  loadOlderFeedError = null,
  onLoadOlderGossip = null,
  peerQuery,
  onChangePeerQuery,
  peerBusy,
  peerFeedback,
  onClearPeerFeedback,
  peerProfile,
  onSelectPeerProfile,
  onDiscoverPeer,
  onSendFriendRequest,
  suggestedPeers = [],
  contacts = [],
  isStudentOrigin = false,
  onOpenChatWithContact,
  commsOffline = false,
  t,
}) => {
  const tabRefs = useRef({});
  const showSchoolCopy = Boolean(
    isStudentOrigin || branding?.show_school_bounties || branding?.show_school_shop
  );
  const peopleTabLabel =
    branding?.people_tab_label ||
    (showSchoolCopy
      ? t('phone.feed.peerpulse_graph', 'PeerPulse Graph')
      : t('phone.feed.network_graph', 'Network'));
  const rumorCharges = socialState?.charges ?? 3;

  const isPeerConnected = (peer) => {
    if (!peer) return false;
    if (peer.is_already_contact) return true;
    const peerNpcId = String(peer.npc_id || '').trim().toLowerCase();
    const peerName = String(peer.name || '').trim().toLowerCase();
    return (contacts || []).some((c) => {
      if (!c) return false;
      const cNpcId = String(c.npc_id || '').trim().toLowerCase();
      if (peerNpcId && cNpcId && cNpcId === peerNpcId) return true;
      const cName = String(c.name || '').trim().toLowerCase();
      return Boolean(peerName && cName && cName === peerName);
    });
  };

  return (
    <div className="space-y-2.5 flex-1 flex flex-col min-h-0">
      {/* Clean Single Header (rumor count lives inside Scour button only) */}
      <div className="flex items-center justify-between pb-1.5 border-b border-white/10 shrink-0">
        <h4 className="font-bold text-base text-gray-100 flex items-center gap-1.5">
          <Rss size={16} className="text-purple-300" aria-hidden="true" />
          <span>{branding.feed_app_name || t('phone.apps.feed', 'PeerPulse')}</span>
        </h4>
      </div>

      {/* Sub-view Switcher */}
      <div
        role="tablist"
        aria-label={t('phone.feed.tabs_aria', 'Feed sections')}
        onKeyDown={(e) => {
          if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
            e.preventDefault();
            const next = feedSubTab === 'timeline' ? 'peerpulse' : 'timeline';
            onChangeFeedSubTab(next);
            tabRefs.current[next]?.focus();
          }
        }}
        className="flex bg-white/[0.06] p-1 rounded-xl gap-1 shrink-0"
      >
        <button
          ref={(el) => {
            tabRefs.current.timeline = el;
          }}
          type="button"
          role="tab"
          aria-selected={feedSubTab === 'timeline'}
          tabIndex={feedSubTab === 'timeline' ? 0 : -1}
          onClick={() => onChangeFeedSubTab('timeline')}
          className={`flex-1 flex items-center justify-center gap-1 py-1.5 rounded-lg text-xs font-semibold transition-colors cursor-pointer ${
            feedSubTab === 'timeline'
              ? 'bg-purple-500/25 text-purple-100 border border-purple-400/50'
              : 'text-gray-300 hover:text-white border border-transparent'
          }`}
        >
          <Rss size={13} aria-hidden="true" />
          <span>{t('phone.feed.timeline_and_rumors', 'Timeline & Rumors')}</span>
        </button>
        <button
          ref={(el) => {
            tabRefs.current.peerpulse = el;
          }}
          type="button"
          role="tab"
          aria-selected={feedSubTab === 'peerpulse'}
          tabIndex={feedSubTab === 'peerpulse' ? 0 : -1}
          onClick={() => onChangeFeedSubTab('peerpulse')}
          className={`flex-1 flex items-center justify-center gap-1 py-1.5 rounded-lg text-xs font-semibold transition-colors cursor-pointer ${
            feedSubTab === 'peerpulse'
              ? 'bg-cyan-500/25 text-cyan-100 border border-cyan-400/50'
              : 'text-gray-300 hover:text-white border border-transparent'
          }`}
        >
          <Users size={13} aria-hidden="true" />
          <span>{peopleTabLabel}</span>
        </button>
      </div>

      {/* SUB-VIEW A: TIMELINE & SCOUR RUMORS */}
      {feedSubTab === 'timeline' && (
        <div className="space-y-2.5">
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              disabled={feedBusy || commsOffline || rumorCharges <= 0}
              onClick={onScourRumor}
              className={`flex-1 flex items-center justify-center gap-1.5 py-2 px-3 rounded-xl text-xs font-semibold border transition-colors ${
                rumorCharges > 0 && !commsOffline && !feedBusy
                  ? 'bg-purple-500/25 hover:bg-purple-500/35 text-purple-100 border-purple-400/50 cursor-pointer'
                  : 'bg-white/[0.03] text-gray-400 border-white/10 cursor-not-allowed'
              }`}
            >
              <Sparkles size={13} className="text-purple-300" aria-hidden="true" />
              <span>
                {feedBusy
                  ? t('phone.feed.investigating', 'Investigating...')
                  : t('phone.feed.scour_rumors_btn', 'Scour Rumors ({{count}}/3)', {
                      count: rumorCharges,
                    })}
              </span>
            </button>

            <button
              type="button"
              disabled={feedBusy || commsOffline}
              onClick={onRefreshFeed}
              aria-label={t('phone.feed.refresh_timeline', 'Refresh Timeline')}
              title={t('phone.feed.refresh_timeline', 'Refresh Timeline')}
              className="p-2 rounded-xl bg-white/[0.06] hover:bg-white/[0.12] text-gray-200 border border-white/15 transition-colors cursor-pointer disabled:text-gray-400 disabled:bg-white/[0.03] disabled:cursor-not-allowed"
            >
              <RefreshCw
                size={14}
                className={feedBusy ? 'animate-spin text-purple-300' : ''}
                aria-hidden="true"
              />
            </button>
          </div>

          {feedBanner && (
            <div
              role={feedBanner.type === 'error' ? 'alert' : 'status'}
              className={`p-2.5 rounded-xl text-xs border space-y-1 ${
                feedBanner.type === 'ok'
                  ? 'bg-emerald-950/50 border-emerald-500/45 text-emerald-100'
                  : feedBanner.type === 'error'
                    ? 'bg-rose-950/50 border-rose-500/45 text-rose-100'
                    : 'bg-amber-950/45 border-amber-500/45 text-amber-100'
              }`}
            >
              {feedBanner.title && (
                <div className="font-semibold flex justify-between items-center gap-2">
                  <span>{feedBanner.title}</span>
                  <button
                    type="button"
                    onClick={onClearFeedBanner}
                    aria-label={t('common.dismiss', 'Dismiss')}
                    className="text-gray-300 hover:text-white cursor-pointer"
                  >
                    <X size={13} aria-hidden="true" />
                  </button>
                </div>
              )}
              <p className="leading-snug">{feedBanner.text}</p>
            </div>
          )}

          {gossipFeed.length === 0 ? (
            <div className="text-center py-12 px-4 text-gray-300 space-y-1.5">
              <Rss size={28} className="mx-auto text-purple-300" aria-hidden="true" />
              <p className="text-xs font-medium text-gray-200">
                {t('phone.feed.quiet_title', 'Feed is quiet right now.')}
              </p>
              <p className="text-xs text-gray-300">
                {t('phone.feed.quiet_desc', 'Click Refresh or Scour Rumors to pull live whispers.')}
              </p>
            </div>
          ) : (
            <div>
              {gossipFeed.map((post, idx) => {
                const isLead = Boolean(post.is_lead || post.tag === '#VerifiedLead');
                const tagLabel = formatFeedTag(post.tag, t);
                const sightings = Array.isArray(post.bestiary_sightings)
                  ? post.bestiary_sightings
                  : [];

                return (
                  <article
                    key={post.id || idx}
                    className={`hk-phone-row py-3 px-1 space-y-1.5 ${
                      isLead ? 'bg-emerald-500/[0.06] rounded-lg px-2' : ''
                    }`}
                  >
                    <div className="flex justify-between items-start gap-2">
                      <div className="flex items-center gap-2 min-w-0">
                        <div
                          className={`w-7 h-7 rounded-full flex items-center justify-center font-bold text-xs shrink-0 border ${
                            isLead
                              ? 'bg-emerald-500/20 text-emerald-200 border-emerald-400/45'
                              : 'bg-purple-500/20 text-purple-200 border-purple-400/40'
                          }`}
                        >
                          {isLead ? '⚡' : getAvatarInitial(post.author_name)}
                        </div>
                        <div className="min-w-0">
                          <div className="flex items-center gap-1.5 flex-wrap">
                            <span
                              title={post.author_name}
                              className={`font-semibold text-xs truncate ${
                                isLead ? 'text-emerald-200' : 'text-gray-100'
                              }`}
                            >
                              {post.author_name}
                            </span>
                            {isLead && (
                              <span className="text-[11px] font-mono px-1.5 py-0.5 rounded-full bg-emerald-500/20 text-emerald-200 border border-emerald-400/45 font-semibold leading-none shrink-0">
                                {t('phone.feed.verified_lead', 'Verified Lead')}
                              </span>
                            )}
                          </div>
                          {post.author_handle && (() => {
                            const formattedHandle = post.author_handle.startsWith('@')
                              ? post.author_handle
                              : `@${post.author_handle}`;
                            return (
                              <span
                                title={formattedHandle}
                                className="text-[11px] text-purple-200 font-mono block truncate"
                              >
                                {formattedHandle}
                              </span>
                            );
                          })()}
                        </div>
                      </div>
                      <div className="flex items-center gap-1.5 shrink-0">
                        {tagLabel && !isLead && (
                          <span className="text-[11px] font-mono px-1.5 py-0.5 rounded-full bg-purple-950/60 text-purple-200 border border-purple-400/35 leading-none">
                            {tagLabel}
                          </span>
                        )}
                        {post.time_ago && (
                          <span className="text-[11px] font-mono text-gray-300">
                            {post.time_ago}
                          </span>
                        )}
                      </div>
                    </div>

                    <p
                      className={`text-xs leading-snug ${
                        isLead ? 'text-emerald-100 font-medium' : 'text-gray-200'
                      }`}
                    >
                      {post.content}
                    </p>

                    {(post.clue_hook || sightings.length > 0 || post.likes !== undefined) && (
                      <div className="flex flex-wrap items-center justify-between gap-1.5 pt-0.5">
                        <div className="flex flex-wrap items-center gap-1.5">
                          {post.clue_hook && (
                            <span className="text-[11px] text-cyan-200 inline-flex items-center gap-1 font-medium bg-cyan-950/50 px-2 py-0.5 rounded-full border border-cyan-500/35 leading-none">
                              <Sparkles size={11} className="text-cyan-300" aria-hidden="true" />
                              <span>
                                {t('phone.feed.lead_prefix', 'Lead: {{lead}}', {
                                  lead: post.clue_hook,
                                })}
                              </span>
                            </span>
                          )}
                          {sightings.map((st, sIdx) => (
                            <span
                              key={st.id || st.name || sIdx}
                              className="text-[11px] text-amber-200 inline-flex items-center gap-1 font-medium bg-amber-950/50 px-2 py-0.5 rounded-full border border-amber-500/35 leading-none"
                            >
                              {t('phone.feed.bestiary_chip', 'Bestiary Sighting: {{name}}', {
                                name: st.name || st,
                              })}
                            </span>
                          ))}
                        </div>
                        {post.likes !== undefined && (
                          <span className="text-[11px] font-mono tabular-nums text-pink-200 flex items-center gap-1 ml-auto">
                            <Heart size={11} aria-hidden="true" /> {post.likes}
                          </span>
                        )}
                      </div>
                    )}
                  </article>
                );
              })}

              {gossipHasMore && onLoadOlderGossip && (
                <div className="pt-2 space-y-1">
                  <button
                    type="button"
                    disabled={loadingOlderFeed}
                    onClick={() => {
                      if (!loadingOlderFeed) onLoadOlderGossip();
                    }}
                    className="w-full py-2 px-3 rounded-xl bg-white/[0.06] hover:bg-white/[0.12] border border-white/15 text-xs font-semibold text-purple-200 disabled:text-gray-400 flex items-center justify-center gap-1.5 whitespace-normal break-words leading-snug text-center cursor-pointer transition-colors"
                  >
                    {loadingOlderFeed && (
                      <Loader2 size={12} className="animate-spin shrink-0" aria-hidden="true" />
                    )}
                    <span>{t('phone.load_older_posts', 'Load older posts')}</span>
                  </button>
                  {loadOlderFeedError && (
                    <p role="alert" className="text-xs text-rose-200 text-center px-2 break-words">
                      {t('phone.load_older_failed', 'Could not load older items. Try again.')}
                    </p>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* SUB-VIEW B: PEERPULSE PEOPLE DISCOVERY */}
      {feedSubTab === 'peerpulse' && (
        <div className="space-y-3">
          <div className="flex gap-1.5">
            <div className="relative flex-1">
              <Search
                size={13}
                className="absolute left-2.5 top-1/2 -translate-y-1/2 text-gray-400 pointer-events-none"
                aria-hidden="true"
              />
              <input
                type="text"
                value={peerQuery}
                maxLength={120}
                disabled={commsOffline}
                onChange={(e) => onChangePeerQuery(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !commsOffline && !peerBusy) {
                    onDiscoverPeer(peerQuery);
                  }
                }}
                placeholder={t('phone.peers.search_placeholder', 'Search name or @handle...')}
                className="hk-search-input"
              />
            </div>
            <button
              type="button"
              disabled={peerBusy || commsOffline}
              onClick={() => onDiscoverPeer(peerQuery)}
              className="px-3 py-1.5 rounded-xl bg-cyan-500/25 hover:bg-cyan-500/35 text-cyan-100 border border-cyan-400/50 text-xs font-semibold transition-colors shrink-0 cursor-pointer disabled:text-gray-400 disabled:bg-white/[0.03] disabled:border-white/10 disabled:cursor-not-allowed"
            >
              {t('phone.peers.lookup', 'Lookup')}
            </button>
          </div>

          <button
            type="button"
            disabled={peerBusy || commsOffline}
            onClick={() => onDiscoverPeer('')}
            className="w-full py-2 px-3 rounded-xl bg-white/[0.06] hover:bg-white/[0.12] border border-white/15 text-xs font-semibold text-cyan-200 flex items-center justify-center gap-1.5 transition-colors cursor-pointer disabled:text-gray-400 disabled:bg-white/[0.03] disabled:cursor-not-allowed"
          >
            <Sparkles size={13} aria-hidden="true" />
            <span>
              {peerBusy
                ? t('phone.peers.scanning', 'Scanning Directory...')
                : showSchoolCopy
                  ? t('phone.peers.discover_peer', 'Discover Suggested Peer')
                  : t('phone.peers.discover_contact', 'Discover Local Contact')}
            </span>
          </button>

          {peerFeedback && (
            <div
              role={peerFeedback.type === 'error' ? 'alert' : 'status'}
              className={`p-2.5 rounded-xl text-xs border ${
                peerFeedback.type === 'ok'
                  ? 'bg-emerald-950/50 border-emerald-500/45 text-emerald-100'
                  : peerFeedback.type === 'error'
                    ? 'bg-rose-950/50 border-rose-500/45 text-rose-100'
                    : 'bg-amber-950/45 border-amber-500/45 text-amber-100'
              }`}
            >
              <p className="leading-snug">{peerFeedback.text}</p>
            </div>
          )}

          {peerProfile ? (
            <div className="space-y-2.5">
              <button
                type="button"
                onClick={() => {
                  onSelectPeerProfile(null);
                  onClearPeerFeedback();
                }}
                className="text-xs text-cyan-200 hover:text-white flex items-center gap-1 font-semibold cursor-pointer transition-colors"
              >
                <ChevronLeft size={14} aria-hidden="true" />
                <span>{t('phone.peers.back_to_suggestions', 'Back to Suggestions')}</span>
              </button>

              <div className="space-y-2.5 pt-2 border-t border-white/10">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="flex items-center gap-1.5 flex-wrap">
                      <h5 className="font-bold text-xs text-gray-100">{peerProfile.name}</h5>
                      {(peerProfile.anomalous_npc_tag === 'special_agent' ||
                        peerProfile.anomalous_npc_tag === 'folklore_local' ||
                        peerProfile.anomalous_npc_tag === 'civilian') && (
                        <AnomalousTagBadge
                          tag={peerProfile.anomalous_npc_tag}
                          tier={peerProfile.tier}
                          t={t}
                        />
                      )}
                    </div>
                    <span className="text-[11px] font-mono text-cyan-200 block">
                      {peerProfile.handle}
                    </span>
                  </div>
                  {(peerProfile.grade || peerProfile.role) && (
                    <span className="text-[11px] px-2 py-0.5 rounded-full bg-white/[0.08] text-gray-200 border border-white/15 font-semibold shrink-0 leading-none">
                      {peerProfile.grade || peerProfile.role}
                    </span>
                  )}
                </div>

                {peerProfile.personality && (
                  <p className="text-xs text-gray-200 leading-snug italic border-l-2 border-cyan-400/45 pl-2.5">
                    &ldquo;{peerProfile.personality}&rdquo;
                  </p>
                )}

                <div className="flex flex-wrap gap-1.5 text-[11px]">
                  {peerProfile.role && (
                    <span className="px-2 py-0.5 rounded-full bg-white/[0.06] text-gray-200 border border-white/10 leading-none">
                      {t('phone.peers.role_prefix', 'Role: {{role}}', { role: peerProfile.role })}
                    </span>
                  )}
                  {peerProfile.club && peerProfile.club !== 'None' && (
                    <span className="px-2 py-0.5 rounded-full bg-purple-950/55 text-purple-200 border border-purple-400/35 leading-none">
                      {t('phone.peers.club_prefix', 'Club: {{club}}', { club: peerProfile.club })}
                    </span>
                  )}
                  {peerProfile.facility && (
                    <span className="px-2 py-0.5 rounded-full bg-white/[0.06] text-gray-200 border border-white/10 leading-none">
                      {formatCleanLocation(peerProfile.facility, { includeZone: false })}
                    </span>
                  )}
                </div>

                {(peerProfile.is_sibling_friend ||
                  peerProfile.shared_club ||
                  (peerProfile.mutual_friends && peerProfile.mutual_friends.length > 0)) && (
                  <div className="pt-2 border-t border-white/10 space-y-1 text-xs">
                    <span className="text-[11px] font-semibold uppercase tracking-wider text-cyan-200 block">
                      {t('phone.peers.synergies_title', 'Social Connections')}
                    </span>
                    {peerProfile.is_sibling_friend && (
                      <p className="text-emerald-200">
                        {t('phone.peers.sibling_bonus', '+4 CHA: Sibling of {{name}}', {
                          name: peerProfile.sibling_name,
                        })}
                      </p>
                    )}
                    {peerProfile.shared_club && (
                      <p className="text-purple-200">
                        {t('phone.peers.club_bonus', '+2 CHA: Shared affiliation ({{club}})', {
                          club: peerProfile.shared_club,
                        })}
                      </p>
                    )}
                    {peerProfile.mutual_friends?.length > 0 && (
                      <p className="text-cyan-200">
                        {t('phone.peers.mutual_list', 'Mutual Friends: {{names}}', {
                          names: peerProfile.mutual_friends.join(', '),
                        })}
                      </p>
                    )}
                  </div>
                )}

                <div className="pt-1">
                  {isPeerConnected(peerProfile) ? (
                    <button
                      type="button"
                      onClick={() => onOpenChatWithContact(peerProfile.npc_id || peerProfile.name)}
                      className="w-full py-2 rounded-xl bg-emerald-500/20 hover:bg-emerald-500/30 text-emerald-100 border border-emerald-400/50 text-xs font-semibold flex items-center justify-center gap-1.5 transition-colors cursor-pointer"
                    >
                      <MessageSquare size={13} aria-hidden="true" />
                      <span>
                        {t('phone.peers.connected_open_dm', 'Connected — Open Direct Message')}
                      </span>
                    </button>
                  ) : peerProfile.is_faculty || peerProfile.is_blocked_or_deceased ? (
                    <div className="text-center py-2 px-3 rounded-xl bg-white/[0.04] border border-white/10 text-xs text-gray-300">
                      {peerProfile.is_blocked_or_deceased
                        ? t(
                            'phone.peers.unavailable_account',
                            'This contact is unavailable right now.'
                          )
                        : showSchoolCopy
                          ? t(
                              'phone.peers.faculty_restricted',
                              'Faculty accounts cannot be added to student circles.'
                            )
                          : t(
                              'phone.peers.restricted_account',
                              'This contact cannot be added via directory.'
                            )}
                    </div>
                  ) : (
                    <button
                      type="button"
                      disabled={
                        peerBusy || commsOffline || (peerProfile.cooldown_turns_left || 0) > 0
                      }
                      onClick={() => onSendFriendRequest(peerProfile)}
                      className={`w-full py-2 rounded-xl text-xs font-semibold flex items-center justify-center gap-1.5 border transition-colors ${
                        (peerProfile.cooldown_turns_left || 0) > 0 || commsOffline || peerBusy
                          ? 'bg-white/[0.03] text-gray-400 border-white/10 cursor-not-allowed'
                          : 'bg-cyan-500/25 hover:bg-cyan-500/35 text-cyan-100 border-cyan-400/55 cursor-pointer'
                      }`}
                    >
                      <UserPlus size={13} aria-hidden="true" />
                      <span>
                        {(peerProfile.cooldown_turns_left || 0) > 0
                          ? t('phone.peers.try_tomorrow', 'Try tomorrow')
                          : t('phone.peers.send_friend_request', 'Send Friend Request')}
                      </span>
                    </button>
                  )}
                </div>
              </div>
            </div>
          ) : (
            <div className="space-y-2">
              <div className="flex items-center justify-between pb-1 border-b border-white/10">
                <h5 className="font-bold text-xs text-gray-100 flex items-center gap-1.5">
                  <Users size={14} className="text-cyan-300" aria-hidden="true" />
                  <span>
                    {showSchoolCopy
                      ? t('phone.peers.suggested_peers', 'Suggested Peers')
                      : t('phone.peers.suggested_contacts', 'Suggested Contacts')}
                  </span>
                </h5>
                {suggestedPeers.length > 0 && (
                  <span className="text-[11px] font-mono tabular-nums px-2 py-0.5 rounded-full bg-cyan-950/60 text-cyan-200 border border-cyan-400/40 leading-none">
                    {suggestedPeers.length}
                  </span>
                )}
              </div>

              {suggestedPeers.length === 0 ? (
                <div className="text-center py-10 px-4 text-gray-300 space-y-1.5">
                  <Users size={26} className="mx-auto text-cyan-300" aria-hidden="true" />
                  <p className="text-xs text-gray-200 font-medium">
                    {showSchoolCopy
                      ? t('phone.peers.discover_peers', 'Discover Peers & Mutual Connections')
                      : t('phone.peers.discover_contacts', 'Discover Local Contacts & Operatives')}
                  </p>
                </div>
              ) : (
                <div>
                  {suggestedPeers.map((peer, idx) => {
                    const isConnected = isPeerConnected(peer);
                    const cooldownLeft = peer.cooldown_turns_left || 0;
                    const isRestricted = Boolean(
                      peer.is_faculty || peer.is_blocked_or_deceased
                    );
                    return (
                      <div
                        key={peer.handle || peer.name || idx}
                        className="hk-phone-row py-2.5 px-1 space-y-2"
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div className="flex items-center gap-2.5 min-w-0">
                            <div className="w-8 h-8 rounded-full bg-cyan-500/20 border border-cyan-400/40 flex items-center justify-center font-bold text-xs text-cyan-100 shrink-0">
                              {getAvatarInitial(peer.name)}
                            </div>
                            <div className="min-w-0">
                              <div className="flex items-center gap-1.5 flex-wrap">
                                <h6
                                  title={peer.name}
                                  className="font-semibold text-xs text-gray-100 truncate"
                                >
                                  {peer.name}
                                </h6>
                                {(peer.anomalous_npc_tag === 'special_agent' ||
                                  peer.anomalous_npc_tag === 'folklore_local' ||
                                  peer.anomalous_npc_tag === 'civilian') && (
                                  <AnomalousTagBadge
                                    tag={peer.anomalous_npc_tag}
                                    tier={peer.tier}
                                    t={t}
                                  />
                                )}
                              </div>
                              <span
                                title={peer.handle}
                                className="text-[11px] font-mono text-cyan-200 block truncate"
                              >
                                {peer.handle}
                              </span>
                            </div>
                          </div>
                          {(peer.grade || peer.role) && (
                            <span className="text-[11px] px-2 py-0.5 rounded-full bg-white/[0.08] text-gray-200 border border-white/15 font-semibold shrink-0 leading-none">
                              {peer.grade || peer.role}
                            </span>
                          )}
                        </div>

                        {peer.personality && (
                          <p className="text-xs text-gray-300 italic line-clamp-1">
                            &ldquo;{peer.personality}&rdquo;
                          </p>
                        )}

                        {(peer.shared_club ||
                          peer.is_sibling_friend ||
                          peer.mutual_friends?.length > 0) && (
                          <div className="flex flex-wrap gap-1 text-[11px]">
                            {peer.shared_club && (
                              <span className="px-1.5 py-0.5 rounded-full bg-purple-950/60 text-purple-200 border border-purple-400/35 leading-none">
                                {peer.shared_club} (+2 CHA)
                              </span>
                            )}
                            {peer.is_sibling_friend && (
                              <span className="px-1.5 py-0.5 rounded-full bg-emerald-950/60 text-emerald-200 border border-emerald-400/35 leading-none">
                                {t('phone.peers.sibling_chip', 'Sibling (+4 CHA)')}
                              </span>
                            )}
                            {peer.mutual_friends?.length > 0 && (
                              <span className="px-1.5 py-0.5 rounded-full bg-cyan-950/60 text-cyan-200 border border-cyan-400/35 leading-none">
                                {t('phone.peers.mutual_count', '{{count}} Mutual', {
                                  count: peer.mutual_friends.length,
                                })}
                              </span>
                            )}
                          </div>
                        )}

                        <div className="flex items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => {
                              onSelectPeerProfile(peer);
                              onClearPeerFeedback();
                            }}
                            className="flex-1 py-1.5 rounded-xl bg-white/[0.06] hover:bg-white/[0.12] text-gray-200 border border-white/15 text-xs font-medium transition-colors cursor-pointer"
                          >
                            {t('phone.peers.view_bio', 'View Bio')}
                          </button>
                          {isConnected ? (
                            <button
                              type="button"
                              onClick={() => onOpenChatWithContact(peer.npc_id || peer.name)}
                              className="flex-1 py-1.5 rounded-xl bg-emerald-500/20 hover:bg-emerald-500/30 text-emerald-100 border border-emerald-400/50 text-xs font-semibold flex items-center justify-center gap-1 transition-colors cursor-pointer"
                            >
                              <MessageSquare size={12} aria-hidden="true" />
                              <span>{t('phone.peers.message', 'Message')}</span>
                            </button>
                          ) : (
                            <button
                              type="button"
                              disabled={
                                peerBusy || commsOffline || cooldownLeft > 0 || isRestricted
                              }
                              onClick={() => onSendFriendRequest(peer)}
                              className={`flex-1 py-1.5 rounded-xl text-xs font-semibold flex items-center justify-center gap-1 border transition-colors ${
                                cooldownLeft > 0 || commsOffline || isRestricted || peerBusy
                                  ? 'bg-white/[0.03] text-gray-400 border-white/10 cursor-not-allowed'
                                  : 'bg-cyan-500/25 hover:bg-cyan-500/35 text-cyan-100 border-cyan-400/55 cursor-pointer'
                              }`}
                              title={
                                cooldownLeft > 0
                                  ? t('phone.peers.try_tomorrow', 'Try tomorrow')
                                  : commsOffline
                                    ? t('phone.no_signal_banner', 'No Signal')
                                    : undefined
                              }
                            >
                              <UserPlus size={12} aria-hidden="true" />
                              <span>
                                {cooldownLeft > 0
                                  ? t('phone.peers.try_tomorrow', 'Try tomorrow')
                                  : t('phone.peers.add_friend', 'Add Friend')}
                              </span>
                            </button>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
};

export default PhoneFeedApp;

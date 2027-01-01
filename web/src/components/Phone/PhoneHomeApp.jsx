import { useTranslation } from 'react-i18next';
import { Calendar, Camera, Flame, MessageSquare, ShieldAlert, Sparkles, X } from 'lucide-react';
import {
  formatSeasonDate,
  formatWeatherLabel,
  getFestivalBadgeMeta,
  getWeatherIconMeta,
  resolveTodayCalendarHighlights,
} from '../../utils/calendarFormat';

const DOCK_APP_IDS = ['dms', 'photos', 'feed', 'settings'];

const hasVisibleBadge = (badge) =>
  badge !== null &&
  badge !== undefined &&
  (typeof badge === 'number' ? badge > 0 : String(badge).trim() !== '');

const PhoneHomeApp = ({
  displayTime,
  session,
  appointments = [],
  unreadDmCounts = {},
  unreadGossipCount = 0,
  latestUnreadDmCursor = 0,
  latestUnreadGossipCursor = 0,
  notificationAcks = {},
  onAckNotification = null,
  availableBounties = [],
  mediaGallery = [],
  apps = [],
  onSelectApp,
  clockStyle = 'modern',
  t,
}) => {
  const { i18n } = useTranslation();
  const dockApps = DOCK_APP_IDS.map((id) => apps.find((a) => a.id === id)).filter(Boolean);
  const gridApps = apps.filter((a) => !DOCK_APP_IDS.includes(a.id));
  const uiLang =
    i18n?.resolvedLanguage || i18n?.language || session?.ui_language || session?.language || 'en';
  const {
    activeFestivals: todayFestivals,
    activeBirthdays: todayBirthdays,
    hasHighlight: hasCalendarHighlight,
    festivalTitleJoined,
    birthdayNamesJoined,
  } = resolveTodayCalendarHighlights(session, { lang: uiLang, t });
  const hasPlannerApp = apps.some((a) => a.id === 'planner');
  const highlightMeta =
    todayFestivals.length > 0
      ? getFestivalBadgeMeta(todayFestivals[0])
      : getFestivalBadgeMeta({ kind: 'birthday' });
  const HighlightIcon = highlightMeta.Icon;
  const highlightTitle =
    todayFestivals.length > 0
      ? festivalTitleJoined
      : t('phone.home.birthday_highlight_title', {
          names: birthdayNamesJoined,
          defaultValue: `Birthday: ${birthdayNamesJoined}`,
        });
  const highlightSub =
    todayFestivals.length > 0 && todayBirthdays.length > 0
      ? t('phone.home.birthday_highlight_title', {
          names: birthdayNamesJoined,
          defaultValue: `Birthday: ${birthdayNamesJoined}`,
        })
      : todayFestivals.length > 0
        ? t('phone.home.festival_active_sub', "Today's seasonal celebration")
        : t('phone.home.birthday_highlight_sub', 'Warm wishes are fondly remembered today');

  const unreadDmTotal = Object.values(unreadDmCounts || {}).reduce(
    (sum, n) => sum + (Number(n) || 0),
    0
  );
  const calSig = `cal:${session?.current_day ?? 1}:${highlightTitle}`;
  const showCalendarCard = hasCalendarHighlight && notificationAcks?.calendar_highlight !== calSig;

  const candidateNotifications = [];
  if (unreadDmTotal > 0) {
    const firstNpcKey = Object.keys(unreadDmCounts || {}).find((k) => Number(unreadDmCounts[k]) > 0) || null;
    const dmCursor = Number(latestUnreadDmCursor || 0);
    const dmCursorSeg = dmCursor > 0 ? `:${dmCursor}` : '';
    candidateNotifications.push({
      id: 'unread_dms',
      signature: `dm:${unreadDmTotal}${dmCursorSeg}:${firstNpcKey || ''}`,
      appId: 'dms',
      npcId: firstNpcKey,
      icon: MessageSquare,
      iconBg: 'bg-emerald-500/25 text-emerald-200',
      btnCls: 'bg-emerald-500/25 hover:bg-emerald-500/40 text-emerald-100 border-emerald-400/40',
      title: t('phone.home.unread_dms', '{{count}} Unread Messages', { count: unreadDmTotal }),
      sub: t('phone.home.check_messages', 'Check Messages for details'),
    });
  }
  if (appointments.length > 0) {
    const firstAppt = appointments[0] || {};
    candidateNotifications.push({
      id: 'rendezvous',
      signature: `appt:${appointments.map((a) => a?.commitment_id || a?.id || '').join(',')}`,
      appId: 'planner',
      icon: Calendar,
      iconBg: 'bg-sky-500/25 text-sky-200',
      btnCls: 'bg-sky-500/25 hover:bg-sky-500/40 text-sky-100 border-sky-400/40',
      title: t('phone.home.rendezvous_planned', '{{count}} Rendezvous Planned', {
        count: appointments.length,
      }),
      sub: firstAppt.npc_name || t('phone.home.open_planner_sub', 'Open Planner for schedule'),
    });
  }
  if (session?.contracts_hud?.has_breach || session?.contracts_hud?.tithe_due_soon) {
    candidateNotifications.push({
      id: 'tithe',
      signature: `tithe:${session?.contracts_hud?.has_breach ? 'breach' : 'soon'}:${session?.current_day ?? 1}`,
      appId: 'planner',
      icon: Flame,
      iconBg: 'bg-amber-500/25 text-amber-200',
      btnCls: 'bg-amber-500/25 hover:bg-amber-500/40 text-amber-100 border-amber-400/40',
      title: session?.contracts_hud?.has_breach
        ? t('phone.home.pact_breach', 'Pact Breach Alert')
        : t('phone.home.tithe_due_soon', 'Pact Tithe Due Soon'),
      sub: t('phone.home.open_planner_sub', 'Open Planner for schedule'),
    });
  }
  if (availableBounties.length > 0) {
    const bountyAppId = apps.some((a) => a.id === 'bounties')
      ? 'bounties'
      : apps.some((a) => a.id === 'school_bounties')
        ? 'school_bounties'
        : 'bounties';
    const bountyAppObj = apps.find((a) => a.id === bountyAppId);
    const bountyAppLabel = bountyAppObj?.name || t('phone.apps.bounty_board', 'Bounty Board');
    candidateNotifications.push({
      id: 'bounties',
      signature: `bnt:${availableBounties.map((b) => b?.quest_id || b?.title || '').join(',')}`,
      appId: bountyAppId,
      icon: ShieldAlert,
      iconBg: 'bg-rose-500/25 text-rose-200',
      btnCls: 'bg-rose-500/25 hover:bg-rose-500/40 text-rose-100 border-rose-400/40',
      title: t('phone.home.requests_posted', '{{count}} Requests Posted', {
        count: availableBounties.length,
      }),
      sub:
        bountyAppId === 'school_bounties'
          ? t('phone.home.visit_requests', 'Visit Campus Requests for active tasks')
          : t('phone.home.visit_bounty_app', 'Visit {{app}} for active contracts', {
              app: bountyAppLabel,
            }),
    });
  }
  if (unreadGossipCount > 0) {
    const gossipCursor = Number(latestUnreadGossipCursor || 0);
    const gossipCursorSeg = gossipCursor > 0 ? `:${gossipCursor}` : '';
    candidateNotifications.push({
      id: 'feed',
      signature: `gossip:${unreadGossipCount}${gossipCursorSeg}`,
      appId: 'feed',
      icon: Sparkles,
      iconBg: 'bg-purple-500/25 text-purple-200',
      btnCls: 'bg-purple-500/25 hover:bg-purple-500/40 text-purple-100 border-purple-400/40',
      title: t('phone.home.unread_feed', '{{count}} New Feed Posts', { count: unreadGossipCount }),
      sub: t('phone.home.open_feed_sub', 'Tap to view latest posts'),
    });
  }
  if (mediaGallery.length > 0) {
    const latestMedia = mediaGallery[mediaGallery.length - 1];
    candidateNotifications.push({
      id: 'vault',
      signature: `vault:${mediaGallery.length}:${latestMedia?.id ?? ''}`,
      appId: 'photos',
      icon: Camera,
      iconBg: 'bg-purple-500/25 text-purple-200',
      btnCls: 'bg-purple-500/25 hover:bg-purple-500/40 text-purple-100 border-purple-400/40',
      title: t('phone.home.vault_memories', '{{count}} Saved in Photo Vault', {
        count: mediaGallery.length,
      }),
      sub: latestMedia?.contact_name
        ? t('phone.home.latest_from', 'Latest from {{name}}', { name: latestMedia.contact_name })
        : t('phone.home.tap_to_view_photos', 'Tap to view photos & wallpapers'),
    });
  }

  const visibleNotifications = candidateNotifications
    .filter((n) => notificationAcks?.[n.id] !== n.signature)
    .slice(0, 2);

  return (
    <div className="flex flex-col h-full min-h-0 select-none gap-3.5 pt-2">
      {/* Lockscreen Clock & World Pill */}
      <div className="pt-2 pb-1 flex flex-col items-center shrink-0">
        <span
          className={`text-5xl leading-none hk-phone-home-text tabular-nums ${
            clockStyle === 'serif'
              ? 'font-rpg font-semibold tracking-wide'
              : 'font-sans font-light tracking-tight'
          }`}
        >
          {displayTime}
        </span>
        <span className="text-xs font-medium mt-2 px-3 py-1 rounded-full bg-black/30 border border-white/10 flex items-center justify-center flex-wrap gap-1.5 hk-phone-home-subtext text-center">
          <Sparkles size={12} className="text-pink-300 shrink-0" aria-hidden="true" />
          <span>{session?.scenario_display_name || session?.scenario || 'Connected OS'}</span>
          {session?.calendar?.season && session?.calendar?.day_of_season != null ? (
            <span className="font-mono tabular-nums">
              • {formatSeasonDate(session.calendar, t, { short: true })}
            </span>
          ) : (
            (session?.current_day ?? session?.day) && (
              <span className="font-mono tabular-nums">
                •{' '}
                {t('calendar.day_number', {
                  day: session?.current_day ?? session?.day,
                  defaultValue: `Day ${session?.current_day ?? session?.day}`,
                })}
              </span>
            )
          )}
          {session?.weather?.active ? (() => {
            const wMeta = getWeatherIconMeta(session.weather.active);
            const WIcon = wMeta.Icon;
            return (
              <span className="inline-flex items-center gap-1 hk-phone-home-accent font-semibold">
                <span>•</span>
                <WIcon size={12} className={`${wMeta.colorClass} shrink-0`} aria-hidden="true" />
                <span>{formatWeatherLabel(session.weather.active, t, { short: true })}</span>
              </span>
            );
          })() : (
            session?.time_of_day && (
              <span className="hk-phone-home-accent font-semibold">• {session.time_of_day}</span>
            )
          )}
        </span>
      </div>

      {/* Dismissible Calendar Highlight */}
      {showCalendarCard && (
        <div
          data-testid="phone-home-calendar-highlight"
          className="hk-phone-home-card rounded-2xl px-3 py-2 flex items-center justify-between gap-2 shrink-0"
        >
          <div className="flex items-center gap-2.5 min-w-0 flex-1">
            <div className={`w-7 h-7 rounded-full flex items-center justify-center shrink-0 ${highlightMeta.badgeClass}`}>
              <HighlightIcon size={13} className={highlightMeta.colorClass} aria-hidden="true" />
            </div>
            <div className="min-w-0">
              <p className="text-xs font-bold leading-snug text-gray-100">{highlightTitle}</p>
              <p className="text-xs leading-snug text-gray-300">{highlightSub}</p>
            </div>
          </div>
          <div className="flex items-center gap-1 shrink-0">
            {hasPlannerApp && (
              <button
                type="button"
                onClick={() => {
                  onAckNotification?.('calendar_highlight', calSig);
                  onSelectApp('planner');
                }}
                className={`px-2.5 py-1 rounded-full text-xs font-semibold transition-colors border cursor-pointer ${highlightMeta.pillClass}`}
              >
                {t('phone.home.open', 'Open')}
              </button>
            )}
            <button
              type="button"
              onClick={() => onAckNotification?.('calendar_highlight', calSig)}
              aria-label={t('phone.home.dismiss_notification', 'Dismiss notification')}
              className="p-1 rounded-full text-gray-300 hover:text-gray-100 hover:bg-white/15 cursor-pointer"
            >
              <X size={13} aria-hidden="true" />
            </button>
          </div>
        </div>
      )}

      {/* Dismissible Notification Stack */}
      {visibleNotifications.length > 0 && (
        <div className="space-y-2 shrink-0" data-testid="phone-home-notifications">
          {visibleNotifications.map((notif) => {
            const NIcon = notif.icon;
            return (
              <div
                key={notif.id}
                data-testid={`phone-home-notif-${notif.id}`}
                className="hk-phone-home-card rounded-2xl px-3 py-2 flex items-center justify-between gap-2"
              >
                <div className="flex items-center gap-2.5 min-w-0 flex-1">
                  <div className={`w-7 h-7 rounded-full flex items-center justify-center shrink-0 ${notif.iconBg}`}>
                    <NIcon size={13} aria-hidden="true" />
                  </div>
                  <div className="min-w-0">
                    <p className="text-xs font-bold text-gray-100 leading-snug">{notif.title}</p>
                    <p className="text-xs text-gray-300 leading-snug">{notif.sub}</p>
                  </div>
                </div>
                <div className="flex items-center gap-1 shrink-0">
                  <button
                    type="button"
                    onClick={() => {
                      onAckNotification?.(notif.id, notif.signature);
                      onSelectApp(notif.appId, notif.npcId ? { npcId: notif.npcId } : {});
                    }}
                    className={`px-2.5 py-1 rounded-full text-xs font-semibold transition-colors border cursor-pointer ${notif.btnCls}`}
                  >
                    {t('phone.home.open', 'Open')}
                  </button>
                  <button
                    type="button"
                    onClick={() => onAckNotification?.(notif.id, notif.signature)}
                    aria-label={t('phone.home.dismiss_notification', 'Dismiss notification')}
                    className="p-1 rounded-full text-gray-300 hover:text-gray-100 hover:bg-white/15 cursor-pointer"
                  >
                    <X size={13} aria-hidden="true" />
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Clean App Grid */}
      <div className="grid grid-cols-3 gap-y-4 gap-x-2 pt-2 px-1 shrink-0">
        {gridApps.map((app) => {
          const Icon = app.icon;
          return (
            <button
              key={app.id}
              type="button"
              onClick={() => onSelectApp(app.id)}
              className="flex flex-col items-center group cursor-pointer focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400/80 rounded-2xl transition-transform duration-150 active:scale-95"
            >
              <div
                className={`w-14 h-14 rounded-2xl bg-gradient-to-br ${app.gradient || 'from-slate-600 to-slate-700'} flex items-center justify-center shadow-lg shadow-black/45 group-hover:scale-105 transition-transform relative border border-white/25`}
              >
                {Icon && <Icon size={25} className="drop-shadow-md hk-phone-icon-glyph" />}
                {hasVisibleBadge(app.badge) && (
                  <span
                    className={`absolute -top-1.5 -right-1.5 min-w-5 h-5 px-1 rounded-full ${app.badgeColor} hk-phone-icon-glyph text-[11px] font-bold tabular-nums flex items-center justify-center border-2 border-white/80 shadow-md`}
                  >
                    {app.badge}
                  </span>
                )}
              </div>
              <span className="text-xs font-semibold hk-phone-home-text mt-1.5 text-center leading-tight max-w-[98px]">
                {app.name}
              </span>
            </button>
          );
        })}
      </div>

      {/* Wallpaper Breathing Spacer */}
      <div className="flex-1 min-h-[16px]" />

      {/* Translucent Floating Bottom Dock */}
      {dockApps.length > 0 && (
        <div className="pb-1 shrink-0">
          <div className="rounded-3xl p-2.5 hk-phone-dock grid grid-cols-4 gap-2">
            {dockApps.map((app) => {
              const Icon = app.icon;
              return (
                <button
                  key={app.id}
                  type="button"
                  onClick={() => onSelectApp(app.id)}
                  title={app.name}
                  aria-label={app.name}
                  className="flex flex-col items-center group cursor-pointer focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400/80 rounded-2xl transition-transform duration-150 active:scale-95"
                >
                  <div
                    className={`w-12 h-12 rounded-2xl bg-gradient-to-br ${app.gradient || 'from-slate-600 to-slate-700'} flex items-center justify-center shadow-md shadow-black/40 group-hover:scale-105 transition-transform relative border border-white/25`}
                  >
                    {Icon && <Icon size={22} className="drop-shadow-md hk-phone-icon-glyph" />}
                    {hasVisibleBadge(app.badge) && (
                      <span
                        className={`absolute -top-1.5 -right-1.5 min-w-5 h-5 px-1 rounded-full ${app.badgeColor} hk-phone-icon-glyph text-[11px] font-bold tabular-nums flex items-center justify-center border border-white/80 shadow`}
                      >
                        {app.badge}
                      </span>
                    )}
                  </div>
                  <span className="text-[11px] font-semibold mt-1 text-center leading-tight text-gray-100 max-w-[74px]">
                    {app.shortName || app.name}
                  </span>
                </button>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
};

export default PhoneHomeApp;

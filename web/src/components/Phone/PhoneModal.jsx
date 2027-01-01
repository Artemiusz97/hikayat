import { useState, useEffect, useRef, useMemo } from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';
import { AnimatePresence, motion, useReducedMotion } from 'motion/react';
import {
  X, Camera, MessageSquare, Rss, Signal, WifiOff,
  Calendar, ChevronLeft, ShoppingBag, ShieldAlert, Home,
  Settings, PanelRightClose, PanelRightOpen,
} from 'lucide-react';
import { formatClockTime } from '../../utils/timeFormat';
import { resolveLocalizedDeviceName } from '../../utils/phoneDevice';
import { useUiPreferences } from '../../theme/UiPreferencesProvider';
import { resolveTimeOfDayPhase, TIME_OF_DAY_GRADES } from '../../theme/backgrounds';
import { EASE_OUT, SPRING_PANEL, isTopEscapeLayer, registerEscapeLayer } from '../Common/MotionPrimitives';
import PhoneHomeApp from './PhoneHomeApp';
import PhoneRealtyApp from './PhoneRealtyApp';
import PhonePlannerApp from './PhonePlannerApp';
import PhonePhotosApp from './PhonePhotosApp';
import PhoneDmsApp from './PhoneDmsApp';
import PhoneFeedApp from './PhoneFeedApp';
import PhoneShopApp from './PhoneShopApp';
import PhoneBountiesApp from './PhoneBountiesApp';
import PhoneSettingsApp from './PhoneSettingsApp';
import PhonePhotoLightbox from './PhonePhotoLightbox';
import { isAutomatedDispatchChannel } from './phoneHelpers';
import {
  FOCAL_OBJECT_CLASS,
  isImageGenModeActive,
  resolveActivePhoneWallpaper,
} from './phoneWallpapers';
import { usePhoneSocialControllers } from './usePhoneSocialControllers';
import { usePhoneCommerceControllers } from './usePhoneCommerceControllers';

const PhoneModal = ({
  isOpen,
  onClose,
  phoneHook,
  codexHook,
  session,
  user,
  inCombat = false,
  docked = false,
  turnBusy = false,
  onToggleDock = null,
  controlledActiveApp = undefined,
  onActiveAppChange = null,
  preserveActiveAppOnOpen = false,
  imageGenMode = null,
  initialChatNpc = null,
  onClearInitialChatNpc = null,
  onRefreshInventory,
  onRefreshCodex,
  onRefreshCharacter,
  onSessionPatch = null,
  inventoryItems = [],
  onEquipItem = null,
  onToggleQuickBeltPin = null,
}) => {
  const { t } = useTranslation();
  const {
    clockFormat,
    setClockFormat,
    phonePrefs,
    setPhonePref,
    setSessionPhoneWallpaper,
  } = useUiPreferences();
  const reduced = useReducedMotion();
  const [internalActiveApp, setInternalActiveApp] = useState('home'); // 'home' | 'photos' | 'dms' | 'feed' | 'shop' | 'school_shop' | 'planner' | 'bounties' | 'school_bounties' | 'realty' | 'settings'
  const activeApp = controlledActiveApp !== undefined ? controlledActiveApp : internalActiveApp;
  const setActiveApp = (nextApp) => {
    if (onActiveAppChange) {
      onActiveAppChange(nextApp);
    } else {
      setInternalActiveApp(nextApp);
    }
  };
  const setActiveAppRef = useRef(setActiveApp);
  setActiveAppRef.current = setActiveApp;

  const {
    branding,
    playerProfile: phonePlayerProfile = null,
    appointments,
    gossipFeed,
    gossipHasMore = false,
    loadingOlderFeed = false,
    feedLoadOlderError = null,
    mediaGallery,
    contacts,
    suggestedPeers = [],
    socialState,
    activeChatNpc,
    chatMessages,
    hasMore: chatHasMore = false,
    loadingOlder: loadingOlderChat = false,
    dmLoadOlderError = null,
    dailyLimits,
    loadingChat,
    sendingChat,
    imageGenEnabled = 0,
    commsStatus = { available: true },
    spiritRelayStaticActive = false,
    spiritRelayStaticNote = '',
    unreadDmCounts = {},
    unreadGossipCount = 0,
    latestUnreadDmCursor = 0,
    latestUnreadGossipCursor = 0,
    notificationAcks = {},
    ackNotifications = null,
    sendGift = null,
    refreshPhone,
    loadChatMessages,
    loadOlderMessages = null,
    loadOlderGossip = null,
    closeChat,
  } = phoneHook;
  const hasLiveRealmHud =
    session?.realm_hud && typeof session.realm_hud.comms_isolated === 'boolean';
  const commsOffline = hasLiveRealmHud
    ? Boolean(session.realm_hud.comms_isolated)
    : Boolean(commsStatus?.available === false);
  const supportsSpiritRelay = Boolean(
    commsStatus?.supports_spirit_relay ||
      commsStatus?.spirit_relay_active ||
      session?.realm_hud?.supports_spirit_relay
  );
  const signalState =
    commsOffline && supportsSpiritRelay
      ? 'spirit_relay'
      : commsOffline
        ? 'no_signal'
        : 'connected';
  const signalReason =
    session?.realm_hud?.signal_reason ||
    commsStatus?.reason ||
    t('phone.no_signal_banner', 'No Signal — Isolated or jammed area (cached logs remain readable)');

  const resolvedProfile = phonePlayerProfile || codexHook?.playerProfile || session?.player_profile || null;
  const isStudentOrigin = Boolean(
    resolvedProfile?.is_student ?? branding?.show_school_shop ?? branding?.show_school_bounties
  );
  const showSchoolShop = Boolean(branding?.show_school_shop ?? isStudentOrigin);
  const showGeneralBounties = branding?.show_general_bounties !== false;
  const showSchoolBounties = Boolean(branding?.show_school_bounties ?? isStudentOrigin);
  const activeCombat = Boolean(inCombat || session?.is_in_combat || session?.in_combat);

  const effectiveImageGenMode =
    session?.image_gen_enabled ?? imageGenMode ?? imageGenEnabled ?? 0;
  const isImgGenActive = isImageGenModeActive(effectiveImageGenMode);

  const social = usePhoneSocialControllers({
    isOpen,
    activeApp,
    setActiveApp,
    session,
    user,
    phoneHook,
    phonePrefs,
    setPhonePref,
    setSessionPhoneWallpaper,
    onRefreshInventory,
    onRefreshCodex,
    commsOffline,
    turnBusy,
    t,
  });

  const commerce = usePhoneCommerceControllers({
    isOpen,
    activeApp,
    session,
    user,
    codexHook,
    onRefreshInventory,
    onRefreshCharacter,
    onRefreshCodex,
    onSessionPatch,
    commsOffline,
    bountyBoardLockedReason:
      codexHook?.bountyBoardLockedReason || session?.bounty_board_locked_reason || null,
    t,
  });

  useEffect(() => {
    if (isOpen && activeApp === 'feed' && unreadGossipCount > 0 && ackNotifications) {
      ackNotifications({ markFeedRead: true });
    }
  }, [isOpen, activeApp, unreadGossipCount, ackNotifications]);

  const playerAgeGroup = String(
    resolvedProfile?.age_group || session?.player_profile?.age_group || ''
  ).toLowerCase();
  const allowIntimateFilter = playerAgeGroup !== 'child' && session?.nsfw_enabled !== false;

  const wasOpenRef = useRef(false);
  const prevSessionIdRef = useRef(session?.id ?? null);
  const realmHudRefreshKey = `${session?.id ?? ''}:${session?.current_node_id ?? ''}:${session?.realm_hud?.realm_id ?? ''}:${String(session?.realm_hud?.comms_isolated ?? '')}`;
  const prevRealmHudKeyRef = useRef(realmHudRefreshKey);
  const refreshPhoneRef = useRef(refreshPhone);
  refreshPhoneRef.current = refreshPhone;
  const phoneDialogRef = useRef(null);
  const previousFocusRef = useRef(null);
  const onCloseRef = useRef(onClose);
  const phonePrefsRef = useRef(phonePrefs);
  phonePrefsRef.current = phonePrefs;

  useEffect(() => {
    const prevKey = prevRealmHudKeyRef.current;
    prevRealmHudKeyRef.current = realmHudRefreshKey;
    if (isOpen && prevKey !== realmHudRefreshKey && session?.id) {
      refreshPhoneRef.current?.();
    }
  }, [isOpen, realmHudRefreshKey, session?.id]);

  useEffect(() => {
    const nextSid = session?.id ?? null;
    if (prevSessionIdRef.current === nextSid) return;
    prevSessionIdRef.current = nextSid;
    setActiveAppRef.current?.('home');
  }, [session?.id]);

  useEffect(() => {
    if (
      (activeApp === 'school_shop' && !showSchoolShop) ||
      (activeApp === 'bounties' && !showGeneralBounties) ||
      (activeApp === 'school_bounties' && !showSchoolBounties)
    ) {
      setActiveAppRef.current?.('home');
    }
  }, [activeApp, showSchoolShop, showGeneralBounties, showSchoolBounties]);

  const dockedRef = useRef(docked);
  dockedRef.current = docked;
  const isOpenRef = useRef(isOpen);
  isOpenRef.current = isOpen;

  useEffect(() => {
    onCloseRef.current = onClose;
  }, [onClose]);

  useEffect(() => {
    if (!isOpen) return undefined;
    refreshPhoneRef.current?.();
    if (docked) return undefined;

    const token = Symbol('phone-modal');
    const unregister = registerEscapeLayer(token);

    previousFocusRef.current =
      document.activeElement instanceof HTMLElement
        ? document.activeElement
        : null;

    const frame = requestAnimationFrame(() => {
      const node = phoneDialogRef.current;
      if (node && !node.contains(document.activeElement)) {
        node.focus({ preventScroll: true });
      }
    });

    const handleKeyDown = (e) => {
      if (e.key === 'Escape' && !e.defaultPrevented && isTopEscapeLayer(token)) {
        e.preventDefault();
        e.stopPropagation();
        onCloseRef.current?.();
      }
    };
    window.addEventListener('keydown', handleKeyDown, true);

    return () => {
      unregister();
      cancelAnimationFrame(frame);
      window.removeEventListener('keydown', handleKeyDown, true);
      if (!(isOpenRef.current && dockedRef.current)) {
        const prev = previousFocusRef.current;
        if (prev && typeof prev.focus === 'function' && prev.isConnected) {
          prev.focus({ preventScroll: true });
        }
      }
    };
  }, [isOpen, docked]);

  const loadChatMessagesRef = useRef(loadChatMessages);
  loadChatMessagesRef.current = loadChatMessages;
  const onClearInitialChatNpcRef = useRef(onClearInitialChatNpc);
  onClearInitialChatNpcRef.current = onClearInitialChatNpc;
  const socialSettersRef = useRef(null);
  socialSettersRef.current = social;
  const ackNotificationsRef = useRef(ackNotifications);
  ackNotificationsRef.current = ackNotifications;

  // Open requested DM thread (or home screen on false -> true transition) when modal opens
  useEffect(() => {
    const justOpened = isOpen && !wasOpenRef.current;
    wasOpenRef.current = isOpen;
    if (!isOpen) return;

    const s = socialSettersRef.current;
    if (justOpened && phonePrefsRef.current?.carouselEnabled) {
      s.advanceCarousel();
    }

    if (initialChatNpc) {
      s.setSelectedPhoto(null);
      s.setPhotoActionError(null);
      setActiveAppRef.current?.('dms');
      s.setMessagesSubTab(isAutomatedDispatchChannel(initialChatNpc) ? 'dispatch' : 'contacts');
      s.setDmOutcomeBanner(null);
      ackNotificationsRef.current?.({ contactNpcId: initialChatNpc });
      if (loadChatMessagesRef.current) {
        loadChatMessagesRef.current(initialChatNpc);
      }
      if (onClearInitialChatNpcRef.current) {
        onClearInitialChatNpcRef.current();
      }
    } else if (justOpened && !preserveActiveAppOnOpen) {
      s.setSelectedPhoto(null);
      s.setPhotoActionError(null);
      setActiveAppRef.current?.('home');
    }
  }, [isOpen, initialChatNpc, preserveActiveAppOnOpen]);

  let displayTime = formatClockTime(581, clockFormat);
  if (session && session.current_minute !== undefined) {
    displayTime = formatClockTime(session.current_minute, clockFormat);
  }

    const unreadDmSum = Object.values(unreadDmCounts || {}).reduce((acc, n) => acc + (Number(n) || 0), 0);
    const apps = [
    {
      id: 'photos',
      name: branding.gallery_app_name || t('phone.apps.photos', 'Photo Vault'),
      shortName: t('phone.apps.photos_short', 'Photos'),
      icon: Camera,
      gradient: 'from-pink-500 via-rose-500 to-pink-600',
      badge: (mediaGallery || []).length > 0 ? mediaGallery.length : null,
      badgeColor: 'bg-pink-500',
    },
    {
      id: 'dms',
      name: branding.dm_app_name || t('phone.apps.dms', 'Messages'),
      shortName: t('phone.apps.dms_short', 'Messages'),
      icon: MessageSquare,
      gradient: 'from-emerald-500 via-teal-500 to-cyan-600',
      badge: unreadDmSum > 0 ? unreadDmSum : null,
      badgeColor: 'bg-emerald-500',
    },
    {
      id: 'feed',
      name: branding.feed_app_name || t('phone.apps.feed', 'PeerPulse'),
      shortName:
        branding.feed_app_name && branding.feed_app_name.length <= 10
          ? branding.feed_app_name
          : t('phone.apps.feed_short', 'Social'),
      icon: Rss,
      gradient: 'from-violet-500 via-purple-600 to-indigo-600',
      badge:
        unreadGossipCount > 0
          ? unreadGossipCount
          : (gossipFeed || []).length > 0
            ? gossipHasMore
              ? `${gossipFeed.length}+`
              : gossipFeed.length
            : null,
      badgeColor: 'bg-purple-500',
    },
    {
      id: 'shop',
      name: branding.shop_app_name || t('phone.apps.online_store', 'Online Store'),
      subtitle: branding.shop_subtitle || t('phone.apps.online_store_sub', 'Instant Delivery'),
      icon: ShoppingBag,
      gradient: 'from-amber-500 via-orange-500 to-amber-600',
      badge: null,
      badgeColor: 'bg-amber-500',
    },
    ...(showSchoolShop
      ? [
          {
            id: 'school_shop',
            name: branding.school_shop_app_name || t('phone.apps.school_mart', 'SchoolMart'),
            subtitle: branding.school_shop_subtitle || t('phone.apps.school_mart_sub', 'Student Discount'),
            icon: ShoppingBag,
            gradient: 'from-sky-500 via-indigo-500 to-violet-600',
            badge: null,
            badgeColor: 'bg-sky-500',
          },
        ]
      : []),
    ...(showGeneralBounties
      ? [
          {
            id: 'bounties',
            name: branding.bounty_app_name || branding.bounties_app_name || t('phone.apps.bounty_board', 'Bounty Board'),
            subtitle: branding.bounty_subtitle || t('phone.apps.bounty_board_sub', 'Contracts & Guilds'),
            icon: ShieldAlert,
            gradient: 'from-rose-500 via-red-600 to-rose-700',
            badge: commerce.generalAvailableBounties.length > 0 ? commerce.generalAvailableBounties.length : null,
            badgeColor: 'bg-rose-500',
          },
        ]
      : []),
    ...(showSchoolBounties
      ? [
          {
            id: 'school_bounties',
            name: branding.school_bounty_app_name || t('phone.apps.campus_requests', 'Campus Requests'),
            subtitle: branding.school_bounty_subtitle || t('phone.apps.campus_requests_sub', 'Student Bulletin'),
            icon: ShieldAlert,
            gradient: 'from-fuchsia-500 via-pink-600 to-rose-600',
            badge: commerce.schoolAvailableBounties.length > 0 ? commerce.schoolAvailableBounties.length : null,
            badgeColor: 'bg-fuchsia-500',
          },
        ]
      : []),
    {
      id: 'planner',
      name: branding.planner_app_name || t('phone.apps.planner', 'Planner & Agenda'),
      subtitle: t('phone.apps.planner_sub', 'Schedule & Rendezvous'),
      icon: Calendar,
      gradient: 'from-blue-500 via-indigo-500 to-sky-600',
      badge: social.plannerItems.length > 0 ? social.plannerItems.length : null,
      badgeColor: 'bg-blue-500',
    },
    {
      id: 'settings',
      name: t('phone.apps.settings', 'Settings'),
      shortName: t('phone.apps.settings', 'Settings'),
      subtitle: t('phone.apps.settings_sub', 'Wallpaper & Theme'),
      icon: Settings,
      gradient: 'from-slate-500 via-zinc-600 to-neutral-700',
      badge: null,
      badgeColor: 'bg-sky-500',
    },
  ];

  const scenLowForRealty = String(session?.scenario || '').toLowerCase();
  const isAnomalousRealtyScenario =
    Boolean(session?.realty?.enabled) ||
    Boolean(commerce.realtyData?.enabled) ||
    scenLowForRealty.includes('anomalous_incursion') ||
    scenLowForRealty.includes('anomalous_high_school') ||
    scenLowForRealty.includes('urban_anomalies');

  if (isAnomalousRealtyScenario) {
    apps.push({
      id: 'realty',
      name: t('realty.app_name', 'Realty & Deeds'),
      subtitle: t('realty.app_sub', 'Safehouses & Keys'),
      icon: Home,
      gradient: 'from-emerald-600 via-teal-600 to-cyan-700',
      badge: commerce.realtyData?.owned_properties?.length
        ? commerce.realtyData.owned_properties.length
        : null,
      badgeColor: 'bg-emerald-500',
    });
  }

  const scenarioKey = session?.scenario || 'fantasy';
  const uiStyle = 'glass';
  const phoneSize = phonePrefs?.phoneSize === 'compact' ? 'compact' : 'large';
  const focalCls = FOCAL_OBJECT_CLASS[phonePrefs?.wallpaperFocal || 'center'] || 'object-center';
  const dimAlpha = Math.max(0, Math.min(0.7, (phonePrefs?.wallpaperDim ?? 25) / 100));
  const timePhase = resolveTimeOfDayPhase(displayTime, session?.current_minute);
  const timeGrade = TIME_OF_DAY_GRADES[timePhase] || 'none';

  const activeWallpaper = useMemo(
    () =>
      resolveActivePhoneWallpaper({
        phonePrefs,
        session,
        mediaGallery,
        activeCarouselEntry: social.activeCarouselEntry,
      }),
    [phonePrefs, session, mediaGallery, social.activeCarouselEntry]
  );

  const blurWallpaperNow = activeApp !== 'home' && phonePrefs?.blurInApps !== false;

  const handleDockToggleClick = () => {
    if (onToggleDock) {
      onToggleDock();
    } else {
      setPhonePref('docked', !phonePrefs?.docked);
    }
  };

  const handleAckNotification = (notifKey, signature) => {
    if (!ackNotifications || !notifKey) return;
    ackNotifications({ acks: { [notifKey]: signature } });
  };

  const handleOpenChatWithAck = (npcId) => {
    if (!npcId) return;
    social.handleOpenChatWithContact(npcId);
    ackNotifications?.({ contactNpcId: npcId });
  };

  const phoneDeviceName = resolveLocalizedDeviceName(t, branding, session);
  const isDockedNow = Boolean(docked || phonePrefs?.docked);
  const sizeShellCls =
    phoneSize === 'compact'
      ? 'md:h-[min(860px,calc(var(--app-height,100dvh)-3rem))] md:aspect-[9/19.5] md:w-auto md:max-w-[calc(100vw-2rem)] md:rounded-[44px]'
      : 'md:h-[min(1120px,calc(var(--app-height,100dvh)-2rem))] md:aspect-[9/19.5] md:w-auto md:max-w-[calc(100vw-2rem)] md:rounded-[48px]';

  const phoneBody = (
    <>
            {/* Full-Bleed Edge-to-Edge Wallpaper Layer */}
            <div className="absolute inset-0 z-0 overflow-hidden pointer-events-none">
              <div
                className={`w-full h-full transition-all duration-300 ${
                  blurWallpaperNow ? 'scale-[1.06]' : 'scale-100'
                }`}
              >
                {activeWallpaper?.url ? (
                  <img
                    key={activeWallpaper.url}
                    src={activeWallpaper.url}
                    alt=""
                    className={`w-full h-full object-cover ${focalCls}`}
                  />
                ) : (
                  <div className="w-full h-full hk-phone-wp-iphone" />
                )}
              </div>

              {phonePrefs?.dynamicTimeTint && timeGrade !== 'none' && (
                <div
                  className="absolute inset-0 pointer-events-none"
                  style={{ backgroundImage: timeGrade }}
                />
              )}
              <div
                className="absolute inset-0 pointer-events-none transition-opacity duration-200"
                style={{ backgroundColor: `rgba(0, 0, 0, ${dimAlpha})` }}
              />
            </div>

            {/* Single Outer Frosted-Glass App Sheet (zero per-card blur stacking) */}
            {activeApp !== 'home' && (
              <div
                aria-hidden="true"
                className={`absolute inset-0 z-[1] pointer-events-none transition-opacity duration-200 ${
                  blurWallpaperNow ? 'hk-phone-app-surface' : 'hk-phone-app-surface-unblurred'
                }`}
              />
            )}

            {/* Borderless Dynamic Island Status Overlay (zero border-b) */}
            <div className={`${docked ? 'flex' : 'hidden md:flex'} relative px-6 pt-3 pb-2 justify-between items-center text-xs font-semibold z-20 shrink-0 hk-phone-home-text`}>
              <span className="font-mono tabular-nums text-xs tracking-tight select-none">{displayTime}</span>

              <div className="hk-phone-camera-island absolute left-1/2 -translate-x-1/2 top-2.5 w-[96px] h-[22px] rounded-full flex items-center justify-end pr-2.5 gap-1.5 pointer-events-none">
                <span className="w-1.5 h-1.5 rounded-full bg-neutral-800" />
                <span className="hk-phone-camera-lens w-2.5 h-2.5 rounded-full" />
              </div>

              <div className="flex items-center gap-1.5 select-none">
                <button
                  type="button"
                  data-testid="phone-dock-toggle"
                  onClick={handleDockToggleClick}
                  aria-pressed={isDockedNow}
                  title={
                    isDockedNow
                      ? t('phone.undock_title', 'Undock to Floating Modal')
                      : t('phone.dock_title', 'Dock Phone beside Story')
                  }
                  aria-label={
                    isDockedNow
                      ? t('phone.undock_title', 'Undock to Floating Modal')
                      : t('phone.dock_title', 'Dock Phone beside Story')
                  }
                  className="hidden xl:inline-flex items-center justify-center p-1 rounded-full bg-black/35 hover:bg-black/55 text-gray-100 hover:text-fantasy-accent border border-white/15 transition-colors cursor-pointer"
                >
                  {isDockedNow ? <PanelRightClose size={12} /> : <PanelRightOpen size={12} />}
                </button>
                <span
                  data-testid="phone-signal-status"
                  data-signal-state={signalState}
                  title={
                    signalState === 'spirit_relay'
                      ? t('phone.dms.spirit_relay_banner', 'Spirit Relay Active')
                      : signalState === 'no_signal'
                        ? signalReason
                        : t('phone.status_bar.connected_title', 'Connected — Full Signal')
                  }
                  className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded-full text-[11px] font-mono leading-none ${
                    signalState === 'no_signal'
                      ? 'bg-rose-950/75 text-rose-200 border border-rose-500/45 font-bold'
                      : signalState === 'spirit_relay'
                        ? 'bg-amber-950/75 text-amber-200 border border-amber-400/45 font-bold'
                        : 'text-gray-100'
                  }`}
                >
                  {signalState === 'no_signal' ? (
                    <>
                      <WifiOff size={11} aria-hidden="true" />
                      <span>{t('phone.status_bar.no_signal', 'No Signal')}</span>
                    </>
                  ) : signalState === 'spirit_relay' ? (
                    <>
                      <span aria-hidden="true">⛩</span>
                      <span>{t('phone.status_bar.relay', 'Relay')}</span>
                    </>
                  ) : (
                    <>
                      <Signal size={12} aria-hidden="true" />
                      <span>{t('phone.status_bar.network', '5G')}</span>
                    </>
                  )}
                </span>
                <div
                  className="flex items-center gap-[1px]"
                  title={t('phone.status_bar.battery_title', 'Battery: 88%', { percent: 88 })}
                >
                  <div className="w-[20px] h-[10.5px] rounded-[3px] border border-emerald-400/90 p-[1.5px] flex items-center bg-black/35">
                    <div className="h-full w-[88%] bg-emerald-400 rounded-[1.5px]" />
                  </div>
                  <div className="w-[1.5px] h-[4px] bg-emerald-400/90 rounded-r-[1px]" />
                </div>
              </div>
            </div>

            {/* Screen Canvas (zero redundant top Back/Close bar) */}
            <div
              data-phone-app={activeApp}
              className="hk-phone-canvas flex-1 overflow-y-auto custom-scrollbar px-4 pt-1 pb-3 relative z-10 flex flex-col min-h-0"
            >
              {signalState === 'spirit_relay' && activeApp === 'dms' ? (
                <div className="mb-2.5 px-3 py-2 rounded-xl bg-amber-950/60 border border-amber-500/45 text-amber-100 text-xs font-medium flex items-center gap-2 shrink-0">
                  <span aria-hidden="true">⛩</span>
                  <span>
                    {t(
                      'phone.dms.spirit_relay_banner',
                      'Spirit Relay Active — Only attuned Spirit Realm contacts can receive messages here'
                    )}
                  </span>
                </div>
              ) : commsOffline && activeApp !== 'home' && activeApp !== 'settings' ? (
                <div className="mb-2.5 px-3 py-2 rounded-xl bg-rose-950/65 border border-rose-500/45 text-rose-100 text-xs font-medium flex items-center gap-2 shrink-0">
                  <WifiOff size={13} aria-hidden="true" className="text-rose-300 shrink-0" />
                  <span>{signalReason}</span>
                </div>
              ) : null}
              {activeApp === 'home' && (
                <PhoneHomeApp
                  displayTime={displayTime}
                  session={session}
                  appointments={appointments}
                  unreadDmCounts={unreadDmCounts}
                  unreadGossipCount={unreadGossipCount}
                  latestUnreadDmCursor={latestUnreadDmCursor}
                  latestUnreadGossipCursor={latestUnreadGossipCursor}
                  notificationAcks={notificationAcks}
                  onAckNotification={handleAckNotification}
                  availableBounties={
                    (codexHook?.bountyBoardLockedReason || session?.bounty_board_locked_reason) === 'prologue'
                      ? []
                      : [
                          ...(showGeneralBounties ? commerce.generalAvailableBounties : []),
                          ...(showSchoolBounties ? commerce.schoolAvailableBounties : []),
                        ]
                  }
                  mediaGallery={mediaGallery}
                  apps={apps}
                  onSelectApp={(appId, opts = {}) => {
                    if (appId === 'feed') {
                      ackNotifications?.({ markFeedRead: true });
                    }
                    if (opts?.npcId) {
                      handleOpenChatWithAck(opts.npcId);
                    } else {
                      setActiveApp(appId);
                    }
                    social.setSelectedPhoto(null);
                  }}
                  clockStyle={phonePrefs?.clockStyle || 'modern'}
                  t={t}
                />
              )}

              {activeApp === 'settings' && (
                <PhoneSettingsApp
                  displayTime={displayTime}
                  session={session}
                  mediaGallery={mediaGallery}
                  phonePrefs={phonePrefs}
                  setPhonePref={setPhonePref}
                  setSessionPhoneWallpaper={setSessionPhoneWallpaper}
                  clockFormat={clockFormat}
                  setClockFormat={setClockFormat}
                  activeWallpaper={activeWallpaper}
                  onShuffleCarousel={social.advanceCarousel}
                  t={t}
                />
              )}

              {activeApp === 'realty' && (
                <PhoneRealtyApp
                  realtyData={commerce.realtyData}
                  loadingRealty={commerce.loadingRealty}
                  realtyBusy={commerce.realtyBusy}
                  realtyBanner={commerce.realtyBanner}
                  onClearBanner={() => commerce.setRealtyBanner(null)}
                  realtySubTab={commerce.realtySubTab}
                  onChangeSubTab={commerce.setRealtySubTab}
                  selectedSpareKeyNpc={commerce.selectedSpareKeyNpc}
                  onSelectSpareKeyNpc={(propId, npcId) =>
                    commerce.setSelectedSpareKeyNpc((prev) => ({ ...prev, [propId]: npcId }))
                  }
                  onRefreshRealty={commerce.fetchRealty}
                  onSetPrimaryProperty={commerce.handleSetPrimaryProperty}
                  onManageSpareKey={commerce.handleManageSpareKey}
                  onBuyProperty={commerce.handleBuyProperty}
                  commsOffline={commsOffline}
                  scenario={scenarioKey}
                  t={t}
                />
              )}

              {activeApp === 'planner' && (
                <PhonePlannerApp
                  branding={branding}
                  session={session}
                  plannerItems={social.plannerItems}
                  cancellingCommitmentId={social.cancellingCommitmentId}
                  onCancelPlannerItem={social.handleCancelPlannerItem}
                  plannerError={social.plannerError}
                  onClearPlannerError={() => social.setPlannerError(null)}
                  onOpenMessages={() => setActiveApp('dms')}
                  onOpenChatWithContact={handleOpenChatWithAck}
                  dmDirectory={social.dmDirectory}
                  commsOffline={commsOffline}
                  clockFormat={clockFormat}
                  t={t}
                />
              )}

              {activeApp === 'photos' && (
                <PhonePhotosApp
                  branding={branding}
                  mediaGallery={mediaGallery}
                  filteredGallery={social.filteredGallery}
                  galleryContacts={social.galleryContacts}
                  photoCategory={social.photoCategory}
                  onChangePhotoCategory={social.setPhotoCategory}
                  photoContactFilter={social.photoContactFilter}
                  onChangePhotoContactFilter={social.setPhotoContactFilter}
                  onSelectPhoto={(photo) => {
                    social.setPhotoActionError(null);
                    social.setSelectedPhoto(photo);
                  }}
                  allowIntimateFilter={allowIntimateFilter}
                  clockFormat={clockFormat}
                  t={t}
                />
              )}

              {activeApp === 'dms' && (
                <PhoneDmsApp
                  branding={branding}
                  activeChatNpc={activeChatNpc}
                  activeDisplayTitle={social.activeDisplayTitle}
                  isDispatchThread={social.isDispatchThread}
                  isBlockedContact={social.isBlockedContact}
                  dmOutcomeBanner={social.dmOutcomeBanner}
                  onClearOutcomeBanner={() => social.setDmOutcomeBanner(null)}
                  loadingChat={loadingChat}
                  chatMessages={chatMessages}
                  sendingChat={sendingChat}
                  hasMore={chatHasMore}
                  loadingOlder={loadingOlderChat}
                  loadOlderError={dmLoadOlderError}
                  onLoadOlderMessages={loadOlderMessages}
                  dailyLimits={dailyLimits}
                  activeContactEntry={social.activeContactEntry}
                  selectedIntent={social.selectedIntent}
                  onInstantIntentSend={social.handleInstantIntentSend}
                  dmInput={social.dmInput}
                  onChangeDmInput={social.setDmInput}
                  onSendDm={social.handleSendDm}
                  onCloseChat={closeChat}
                  showDispatchTab={social.showDispatchTab}
                  messagesSubTab={social.messagesSubTab}
                  onChangeMessagesSubTab={social.setMessagesSubTab}
                  dmDirectory={social.dmDirectory}
                  dispatchDirectory={social.dispatchDirectory}
                  onLoadChatMessages={(npcId) => {
                    ackNotifications?.({ contactNpcId: npcId });
                    loadChatMessages(npcId);
                  }}
                  mediaGallery={mediaGallery}
                  unreadDmCounts={unreadDmCounts}
                  inventoryItems={inventoryItems}
                  onSendGift={async (npcId, itemId, note) => {
                    if (!sendGift) return null;
                    const res = await sendGift(npcId, itemId, note);
                    if (onRefreshInventory) onRefreshInventory();
                    if (onRefreshCodex) onRefreshCodex();
                    return res;
                  }}
                  imageGenEnabled={effectiveImageGenMode}
                  onSelectPhoto={(photo) => {
                    social.setPhotoActionError(null);
                    social.setSelectedPhoto(photo);
                  }}
                  onGenerateMediaPhoto={(itemId) => social.handleGenerateMediaPhoto(itemId)}
                  commsOffline={commsOffline}
                  turnBusy={turnBusy}
                  supportsSpiritRelay={supportsSpiritRelay}
                  spiritRelayStaticActive={spiritRelayStaticActive}
                  spiritRelayStaticNote={spiritRelayStaticNote}
                  clockFormat={clockFormat}
                  t={t}
                />
              )}

              {activeApp === 'feed' && (
                <PhoneFeedApp
                  branding={branding}
                  socialState={socialState}
                  feedSubTab={social.feedSubTab}
                  onChangeFeedSubTab={social.setFeedSubTab}
                  feedBusy={social.feedBusy}
                  feedBanner={social.feedBanner}
                  onClearFeedBanner={() => social.setFeedBanner(null)}
                  onScourRumor={social.handleScourRumor}
                  onRefreshFeed={social.handleRefreshFeed}
                  gossipFeed={gossipFeed}
                  gossipHasMore={gossipHasMore}
                  loadingOlderFeed={loadingOlderFeed}
                  loadOlderFeedError={feedLoadOlderError}
                  onLoadOlderGossip={loadOlderGossip}
                  peerQuery={social.peerQuery}
                  onChangePeerQuery={social.setPeerQuery}
                  peerBusy={social.peerBusy}
                  peerFeedback={social.peerFeedback}
                  onClearPeerFeedback={() => social.setPeerFeedback(null)}
                  peerProfile={social.peerProfile}
                  onSelectPeerProfile={social.setPeerProfile}
                  onDiscoverPeer={social.handleDiscoverPeer}
                  onSendFriendRequest={social.handleSendFriendReq}
                  suggestedPeers={suggestedPeers}
                  contacts={contacts}
                  isStudentOrigin={isStudentOrigin}
                  onOpenChatWithContact={handleOpenChatWithAck}
                  commsOffline={commsOffline}
                  t={t}
                />
              )}

              {(activeApp === 'shop' || activeApp === 'school_shop') && (
                <PhoneShopApp
                  branding={branding}
                  storeMode={activeApp === 'school_shop' ? 'school_mart' : 'online_general'}
                  shopData={commerce.shopData}
                  loadingShop={commerce.loadingShop}
                  buyingItem={commerce.buyingItem}
                  shopFeedback={commerce.shopFeedback}
                  onClearFeedback={() => commerce.setShopFeedback(null)}
                  onBuyDeliveryItem={commerce.handleBuyDeliveryItem}
                  onEquipItem={onEquipItem}
                  onToggleQuickBeltPin={onToggleQuickBeltPin}
                  inCombat={activeCombat}
                  commsOffline={commsOffline}
                  scenario={scenarioKey}
                  t={t}
                />
              )}

              {(activeApp === 'bounties' || activeApp === 'school_bounties') && (
                <PhoneBountiesApp
                  branding={branding}
                  boardMode={activeApp === 'school_bounties' || !showGeneralBounties ? 'school' : 'general'}
                  generatingBounties={commerce.generatingBounties}
                  onRefreshBounties={commerce.handleRefreshBounties}
                  bountySubTab={commerce.bountySubTab}
                  onChangeBountySubTab={commerce.setBountySubTab}
                  bountySourceTab={commerce.bountySourceTab}
                  onChangeBountySourceTab={(tab) => {
                    commerce.setBountySourceTab(tab);
                    if (tab !== 'faction') commerce.setSelectedFactionFilter('all');
                  }}
                  allAvailableBounties={commerce.allAvailableBounties}
                  availableBounties={commerce.availableBounties}
                  activeBounties={commerce.activeBounties}
                  factionsList={commerce.eligibleFactionsList}
                  boardMeta={commerce.generalBoardMeta}
                  selectedFactionFilter={commerce.selectedFactionFilter}
                  onSelectFactionFilter={commerce.setSelectedFactionFilter}
                  bountyActionBanner={commerce.bountyActionBanner}
                  onClearBanner={() => commerce.setBountyActionBanner(null)}
                  onAcceptBounty={commerce.handleAcceptBounty}
                  onAbandonBounty={commerce.handleAbandonBounty}
                  busyBountyId={commerce.busyBountyId}
                  bountyBoardLockedReason={codexHook?.bountyBoardLockedReason || session?.bounty_board_locked_reason || null}
                  commsOffline={commsOffline}
                  scenario={scenarioKey}
                  t={t}
                />
              )}
            </div>

            {/* Expanded Photo Preview Overlay */}
            <PhonePhotoLightbox
              photo={social.liveSelectedPhoto}
              sessionId={session?.id}
              isImgGenActive={isImgGenActive}
              generatingPhotoId={social.generatingPhotoId}
              deletingPhoto={social.deletingPhoto}
              photoActionError={social.photoActionError}
              isSelectedPhotoActiveWallpaper={social.isSelectedPhotoActiveWallpaper}
              onClosePhoto={() => {
                social.setSelectedPhoto(null);
                social.setPhotoActionError(null);
              }}
              onGenerateMediaPhoto={social.handleGenerateMediaPhoto}
              onSetPhotoAsWallpaper={social.handleSetPhotoAsWallpaper}
              onDeleteMedia={social.handleDeleteMedia}
              t={t}
            />

            {/* Borderless Floating Bottom Gesture Area */}
            <div className="hk-phone-gesture-scrim relative z-20 px-4 pt-2.5 pb-3 flex items-center justify-between gap-2 shrink-0 select-none">
              <button
                type="button"
                onClick={() => {
                  if (social.selectedPhoto) {
                    social.setSelectedPhoto(null);
                    social.setPhotoActionError(null);
                  } else if (activeApp === 'dms' && activeChatNpc) {
                    social.setDmOutcomeBanner(null);
                    closeChat();
                  } else if (activeApp !== 'home') {
                    setActiveApp('home');
                  } else {
                    onClose();
                  }
                }}
                className={`min-h-[40px] px-3.5 py-2 rounded-full bg-white/[0.09] hover:bg-white/[0.17] border border-white/15 flex items-center gap-1.5 text-sm font-semibold text-gray-100 hover:text-white transition-colors active:scale-95 cursor-pointer shrink-0 ${
                  activeApp === 'home' && !social.selectedPhoto ? 'invisible pointer-events-none' : ''
                }`}
                title={t('phone.nav.back_tooltip', 'Back / Previous Screen')}
              >
                <ChevronLeft size={16} aria-hidden="true" />
                <span>
                  {activeApp === 'dms' && activeChatNpc
                    ? branding.dm_app_name || t('phone.apps.dms', 'Messages')
                    : t('phone.nav.home', 'Home')}
                </span>
              </button>

              <button
                type="button"
                onClick={() => {
                  if (activeApp !== 'home' || social.selectedPhoto || activeChatNpc) {
                    setActiveApp('home');
                    social.setSelectedPhoto(null);
                    social.setPhotoActionError(null);
                    social.setDmOutcomeBanner(null);
                    if (closeChat) closeChat();
                  } else {
                    onClose();
                  }
                }}
                className="group min-h-[40px] min-w-[88px] px-4 py-2.5 rounded-full hover:bg-white/[0.1] flex items-center justify-center cursor-pointer focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400/80 transition-colors"
                aria-label={activeApp !== 'home' ? t('phone.nav.tap_home', 'Tap for Home') : t('phone.nav.tap_lock', 'Tap to Lock Phone')}
                title={activeApp !== 'home' ? t('phone.nav.tap_home', 'Tap for Home') : t('phone.nav.tap_lock', 'Tap to Lock Phone')}
              >
                <div className="w-20 sm:w-24 h-2 bg-white/65 group-hover:bg-white rounded-full transition-all group-active:scale-95" />
              </button>

              <button
                type="button"
                onClick={onClose}
                className="min-h-[40px] px-3.5 py-2 rounded-full bg-white/[0.09] hover:bg-white/[0.17] border border-white/15 flex items-center gap-1.5 text-sm font-semibold text-gray-100 hover:text-white transition-colors active:scale-95 cursor-pointer shrink-0"
                title={t('phone.nav.lock_tooltip', 'Lock & Sleep Phone')}
              >
                <span>{t('phone.nav.lock', 'Lock')}</span>
                <X size={16} aria-hidden="true" />
              </button>
            </div>
    </>
  );

  if (docked) {
    if (!isOpen) return null;
    return (
      <div
        role="complementary"
        aria-label={phoneDeviceName}
        data-phone-docked="true"
        data-phone-style={uiStyle}
        className={`hk-phone-shell w-full h-full min-h-0 rounded-[24px] border-[3px] shadow-[0_12px_36px_rgba(0,0,0,0.65)] flex flex-col text-gray-100 select-none overflow-hidden relative focus:outline-none`}
      >
        {phoneBody}
      </div>
    );
  }

  const modalContent = (
    <AnimatePresence>
      {isOpen && (
        <motion.div
          data-motion="true"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: reduced ? 0.12 : 0.2, ease: EASE_OUT }}
          onClick={(e) => {
            if (e.target === e.currentTarget) onClose();
          }}
          className="fixed inset-0 z-50 flex flex-col md:items-center md:justify-center md:p-4 hk-phone-backdrop text-gray-100 select-none overflow-hidden"
        >
          {/* Phone Shell: Full-screen on mobile, centered phone shell on desktop */}
          <motion.div
            ref={phoneDialogRef}
            role="dialog"
            aria-modal="true"
            aria-label={phoneDeviceName}
            data-phone-style={uiStyle}
            tabIndex={-1}
            initial={reduced ? { opacity: 0 } : { opacity: 0, y: 18, scale: 0.96 }}
            animate={reduced ? { opacity: 1 } : { opacity: 1, y: 0, scale: 1 }}
            exit={reduced ? { opacity: 0 } : { opacity: 0, y: 14, scale: 0.96 }}
            transition={reduced ? { duration: 0.14 } : SPRING_PANEL}
            className={`hk-phone-shell w-full h-full ${sizeShellCls} md:border-[5px] md:shadow-[0_0_50px_rgba(0,0,0,0.85)] flex flex-col overflow-hidden relative pb-[max(0.6rem,env(safe-area-inset-bottom))] md:pb-0 focus:outline-none`}
          >
            {phoneBody}
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );

  return typeof document !== 'undefined'
    ? createPortal(modalContent, document.body)
    : modalContent;
};

export default PhoneModal;

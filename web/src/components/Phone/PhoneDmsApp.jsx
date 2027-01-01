import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import {
  Camera,
  ChevronLeft,
  Gift,
  Heart,
  Loader2,
  MessageSquare,
  Play,
  Send,
  ShieldAlert,
  Sparkles,
  User,
  Users,
  Video,
  X,
} from 'lucide-react';
import { formatCleanLocation } from '../../utils/locationFormat';
import {
  formatTimestamp,
  matchDmAttachmentToGallery,
  normalizePhoneChannelSlug,
  parseDmMediaAttachment,
} from './phoneHelpers';
import { isImageGenModeActive } from './phoneWallpapers';
import CharLimitHint from '../Common/CharLimitHint';
import AnomalousTagBadge from '../Common/AnomalousTagBadge';
import { INPUT_BOUNDS } from '../../constants/inputBounds';

const stripMd = (s) =>
  String(s || '')
    .replace(/\*\*(.*?)\*\*/g, '$1')
    .replace(/[*_`]/g, '')
    .trim();

const PhoneDmsApp = ({
  branding,
  activeChatNpc,
  activeDisplayTitle,
  isDispatchThread,
  isBlockedContact,
  dmOutcomeBanner,
  onClearOutcomeBanner,
  loadingChat,
  chatMessages = [],
  sendingChat,
  hasMore = false,
  loadingOlder = false,
  loadOlderError = null,
  onLoadOlderMessages = null,
  dailyLimits,
  activeContactEntry,
  selectedIntent,
  onInstantIntentSend,
  dmInput,
  onChangeDmInput,
  onSendDm,
  onCloseChat,
  showDispatchTab,
  messagesSubTab,
  onChangeMessagesSubTab,
  dmDirectory = [],
  dispatchDirectory = [],
  onLoadChatMessages,
  mediaGallery = [],
  unreadDmCounts = {},
  inventoryItems = [],
  onSendGift = null,
  imageGenEnabled = 0,
  onSelectPhoto,
  onGenerateMediaPhoto,
  commsOffline = false,
  turnBusy = false,
  supportsSpiritRelay = false,
  spiritRelayStaticActive = false,
  spiritRelayStaticNote = '',
  clockFormat = '12h',
  t,
}) => {
  const msgTabRefs = useRef({});
  const messagesContainerRef = useRef(null);
  const pendingScrollRef = useRef(null);
  const isImgGenActive = isImageGenModeActive(imageGenEnabled);

  const [giftTrayOpen, setGiftTrayOpen] = useState(false);
  const [selectedGiftId, setSelectedGiftId] = useState('');
  const [giftNote, setGiftNote] = useState('');
  const [sendingGift, setSendingGift] = useState(false);
  const [giftBanner, setGiftBanner] = useState(null);
  const giftReqIdRef = useRef(0);

  useEffect(() => {
    giftReqIdRef.current += 1;
    setSendingGift(false);
    setGiftTrayOpen(false);
    setSelectedGiftId('');
    setGiftNote('');
    setGiftBanner(null);
  }, [activeChatNpc]);

  const handleLoadOlderClick = async () => {
    if (!onLoadOlderMessages || !activeChatNpc || loadingOlder) return;
    const el = messagesContainerRef.current;
    if (el) {
      pendingScrollRef.current = {
        npcId: activeChatNpc,
        prevScrollHeight: el.scrollHeight,
        prevScrollTop: el.scrollTop,
      };
    }
    try {
      const res = await onLoadOlderMessages(activeChatNpc);
      const msgs = res?.messages;
      if (!msgs || msgs.length === 0) {
        pendingScrollRef.current = null;
      }
    } catch {
      pendingScrollRef.current = null;
    }
  };

  useLayoutEffect(() => {
    const snap = pendingScrollRef.current;
    if (!snap) return;
    if (snap.npcId !== activeChatNpc) {
      pendingScrollRef.current = null;
      return;
    }
    const el = messagesContainerRef.current;
    if (el) {
      const delta = el.scrollHeight - snap.prevScrollHeight;
      if (delta > 0) {
        el.scrollTop = snap.prevScrollTop + delta;
      }
    }
    pendingScrollRef.current = null;
  }, [chatMessages, activeChatNpc]);

  const activeHasSpiritRelay = Boolean(
    supportsSpiritRelay && !isDispatchThread && activeContactEntry?.spirit_relay_unlocked
  );
  const isDeceasedContact = Boolean(!isDispatchThread && activeContactEntry?.deceased);
  const realmOfflineBlocked = commsOffline && !activeHasSpiritRelay;
  const dmComposerDisabled = realmOfflineBlocked || Boolean(turnBusy) || isDeceasedContact;

  const giftableItems = (inventoryItems || []).filter((item) => {
    if (!item || item.id == null) return false;
    if (item.equipped || item.is_equipped) return false;
    if (item.is_pact_locked) return false;
    if (item.is_digital || item.is_digital_item || item.is_key_item || item.key_item) return false;
    const cat = String(item.category || item.item_type || '').trim().toLowerCase();
    const canonCat = String(item.canonical_category || '').trim().toLowerCase();
    if (cat === 'key' || cat === 'key_item' || cat === 'digital') return false;
    if (canonCat === 'digital' || canonCat === 'quest') return false;
    return true;
  });

  const giftButtonDisabled =
    !onSendGift ||
    commsOffline ||
    Boolean(turnBusy) ||
    sendingGift ||
    sendingChat ||
    isBlockedContact ||
    isDeceasedContact;

  const handleConfirmSendGift = async () => {
    if (giftButtonDisabled || !activeChatNpc) return;
    const targetId = selectedGiftId || String(giftableItems[0]?.id ?? '');
    if (!targetId) return;
    const reqId = ++giftReqIdRef.current;
    setSendingGift(true);
    setGiftBanner(null);
    try {
      const res = await onSendGift(activeChatNpc, Number(targetId), giftNote.trim());
      if (reqId !== giftReqIdRef.current) return;
      if (res?.success) {
        setGiftBanner({
          type: 'ok',
          itemName: res.item_name || '',
          reactionText: stripMd(res.reaction_text || ''),
          affinityDelta: Number(res.affinity_delta || 0),
        });
        setGiftNote('');
        setSelectedGiftId('');
        setGiftTrayOpen(false);
      }
    } catch (err) {
      if (reqId !== giftReqIdRef.current) return;
      setGiftBanner({
        type: 'error',
        text: stripMd(err?.message) || t('phone.dms.gift_failed', 'Could not send gift.'),
      });
    } finally {
      if (reqId === giftReqIdRef.current) {
        setSendingGift(false);
      }
    }
  };

  return (
    <div className="flex-1 flex flex-col h-full min-h-0">
      {activeChatNpc ? (
        <div className="flex-1 flex flex-col h-full min-h-0 space-y-2">
          {/* Active Thread Sub-Header */}
          <div className="flex items-center justify-between pb-2 border-b border-white/10 shrink-0 gap-2">
            <button
              type="button"
              onClick={() => {
                onClearOutcomeBanner();
                setGiftBanner(null);
                setGiftTrayOpen(false);
                onCloseChat();
              }}
              className="py-1 px-1.5 rounded-full text-cyan-200 hover:text-white hover:bg-white/10 transition-colors flex items-center gap-0.5 text-xs font-semibold cursor-pointer shrink-0"
            >
              <ChevronLeft size={16} aria-hidden="true" />
              <span>{branding.dm_app_name || t('phone.apps.dms', 'Messages')}</span>
            </button>
            <div className="flex items-center gap-1.5 min-w-0 justify-end">
              <div
                className={`w-6 h-6 rounded-full border flex items-center justify-center font-bold text-[11px] shrink-0 ${
                  isDispatchThread
                    ? 'bg-indigo-950/70 border-indigo-500/45 text-indigo-200'
                    : isBlockedContact || isDeceasedContact
                      ? 'bg-rose-950/70 border-rose-500/45 text-rose-200'
                      : 'bg-cyan-950/70 border-cyan-500/45 text-cyan-200'
                }`}
              >
                {isDispatchThread ? '📡' : <User size={12} aria-hidden="true" />}
              </div>
              <span
                title={activeDisplayTitle}
                className={`font-bold text-xs truncate ${
                  isDeceasedContact ? 'line-through text-gray-300' : 'text-gray-100'
                }`}
              >
                {activeDisplayTitle}
              </span>
              {activeHasSpiritRelay && (
                <span className="text-[11px] px-1.5 py-0.5 rounded-full bg-amber-950/70 text-amber-200 border border-amber-500/45 font-semibold shrink-0 leading-none">
                  ⛩ {t('phone.dms.spirit_relay_badge', 'Spirit Relay')}
                </span>
              )}
              {activeContactEntry?.folklore_village === 'ghoul' && (
                <span className="text-[11px] px-1.5 py-0.5 rounded-full bg-violet-950/70 text-violet-200 border border-violet-500/45 font-semibold shrink-0 leading-none">
                  🦴 {t('spirit_realm.spirit_relay_ghoul_badge', 'Ossuary Relay')}
                </span>
              )}
              {isBlockedContact && (
                <span className="text-[11px] px-1.5 py-0.5 rounded-full bg-rose-950/80 text-rose-200 border border-rose-500/45 font-semibold shrink-0 leading-none">
                  {t('contacts.blocked_badge', 'Blocked')}
                </span>
              )}
              {isDeceasedContact && (
                <span className="text-[11px] px-1.5 py-0.5 rounded-full bg-rose-950/80 text-rose-200 border border-rose-500/45 font-semibold shrink-0 leading-none">
                  {t('codex.deceased', 'Deceased')}
                </span>
              )}
            </div>
          </div>

          {spiritRelayStaticActive && (commsOffline || supportsSpiritRelay) && (
            <div className="bg-amber-950/45 border border-amber-500/40 rounded-xl px-2.5 py-1.5 text-xs text-amber-100 leading-snug shrink-0">
              {spiritRelayStaticNote ||
                t(
                  'spirit_realm.spirit_relay_static_banner',
                  'Neon-Static Leyline Surge: Spirit Relay crackling.'
                )}
            </div>
          )}

          {giftBanner && (
            <div
              role={giftBanner.type === 'error' ? 'alert' : 'status'}
              className={`border rounded-xl px-2.5 py-2 text-xs space-y-1 shrink-0 ${
                giftBanner.type === 'error'
                  ? 'bg-rose-950/55 border-rose-500/45 text-rose-100'
                  : 'bg-emerald-950/45 border-emerald-500/40 text-emerald-100'
              }`}
            >
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0 space-y-0.5">
                  {giftBanner.type === 'error' ? (
                    <p className="leading-snug">{giftBanner.text}</p>
                  ) : (
                    <>
                      <div className="flex flex-wrap items-center gap-1.5 font-semibold">
                        <span>
                          {t('phone.dms.gift_delivered', 'Delivered {{item}}', {
                            item: giftBanner.itemName,
                          })}
                        </span>
                        {giftBanner.affinityDelta !== 0 && (
                          <span
                            className={`text-[11px] font-mono tabular-nums px-1.5 py-0.5 rounded-full border leading-none ${
                              giftBanner.affinityDelta > 0
                                ? 'bg-pink-950/60 text-pink-200 border-pink-500/45'
                                : 'bg-rose-950/60 text-rose-200 border-rose-500/45'
                            }`}
                          >
                            {giftBanner.affinityDelta > 0
                              ? `+${giftBanner.affinityDelta}`
                              : giftBanner.affinityDelta}{' '}
                            {t('phone.dms.affinity_label', 'Affinity')}
                          </span>
                        )}
                      </div>
                      {giftBanner.reactionText && (
                        <p className="text-gray-200 leading-snug">{giftBanner.reactionText}</p>
                      )}
                    </>
                  )}
                </div>
                <button
                  type="button"
                  onClick={() => setGiftBanner(null)}
                  aria-label={t('common.dismiss', 'Dismiss')}
                  className="text-gray-300 hover:text-white cursor-pointer shrink-0"
                >
                  <X size={13} aria-hidden="true" />
                </button>
              </div>
            </div>
          )}

          {dmOutcomeBanner && (
            <div
              role={dmOutcomeBanner.error ? 'alert' : 'status'}
              className={`border rounded-xl px-2.5 py-2 text-xs space-y-1 shrink-0 ${
                dmOutcomeBanner.error
                  ? 'bg-rose-950/55 border-rose-500/45 text-rose-100'
                  : 'bg-cyan-950/45 border-cyan-500/40 text-gray-100'
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-1.5">
                  {dmOutcomeBanner.check && (
                    <span className="text-[11px] px-1.5 py-0.5 rounded-full bg-cyan-950/65 text-cyan-200 border border-cyan-500/45 font-mono font-semibold leading-none">
                      {dmOutcomeBanner.check.stat || 'CHA'}:{' '}
                      {dmOutcomeBanner.check.tier_label || dmOutcomeBanner.check.tier}
                    </span>
                  )}
                  {dmOutcomeBanner.affinity_delta !== undefined &&
                    dmOutcomeBanner.affinity_delta !== 0 && (
                      <span
                        className={`text-[11px] px-1.5 py-0.5 rounded-full font-mono tabular-nums font-semibold leading-none border ${
                          dmOutcomeBanner.affinity_delta > 0
                            ? 'bg-pink-950/65 text-pink-200 border-pink-500/45'
                            : 'bg-rose-950/65 text-rose-200 border-rose-500/45'
                        }`}
                      >
                        {dmOutcomeBanner.affinity_delta > 0
                          ? `+${dmOutcomeBanner.affinity_delta}`
                          : dmOutcomeBanner.affinity_delta}{' '}
                        {t('phone.dms.affinity_label', 'Affinity')}
                      </span>
                    )}
                </div>
                <button
                  type="button"
                  onClick={onClearOutcomeBanner}
                  aria-label={t('common.dismiss', 'Dismiss')}
                  className="text-gray-300 hover:text-white cursor-pointer shrink-0"
                >
                  <X size={13} aria-hidden="true" />
                </button>
              </div>
              {dmOutcomeBanner.error && (
                <div className="text-rose-200 font-medium">{stripMd(dmOutcomeBanner.error)}</div>
              )}
              {dmOutcomeBanner.daily_digestion_capped && (
                <div className="text-indigo-200 leading-snug">
                  {t(
                    'social.bond_settling_dm',
                    'Bond Settling Today — further chats unlock facts without forcing affinity.'
                  )}
                </div>
              )}
              {Array.isArray(dmOutcomeBanner.discovered_facts) &&
                dmOutcomeBanner.discovered_facts.length > 0 && (
                  <div className="flex flex-wrap gap-1 pt-0.5">
                    {dmOutcomeBanner.discovered_facts.map((df, dIdx) => (
                      <span
                        key={dIdx}
                        className="text-[11px] px-2 py-0.5 rounded-full bg-emerald-950/60 text-emerald-200 border border-emerald-500/40 font-medium leading-none"
                      >
                        {typeof df === 'string' ? df : df.fact_value || df.label || ''}
                      </span>
                    ))}
                  </div>
                )}
              {dmOutcomeBanner.rendezvous_location && (
                <div className="text-amber-200">
                  {t('phone.dms.scheduled_meetup', 'Meetup Scheduled:')}{' '}
                  <strong>{formatCleanLocation(dmOutcomeBanner.rendezvous_location)}</strong>
                </div>
              )}
              {dmOutcomeBanner.media_dropped && (
                <div className="text-pink-200">
                  {t('phone.dms.media_received', 'Media Received:')}{' '}
                  <strong>
                    {dmOutcomeBanner.media_dropped.name ||
                      t('phone.dms.saved_to_vault', 'Saved to Photo Vault!')}
                  </strong>
                </div>
              )}
            </div>
          )}

          {/* Messages Bubble Canvas */}
          <div
            ref={messagesContainerRef}
            onScroll={(e) => {
              const snap = pendingScrollRef.current;
              if (snap && snap.npcId === activeChatNpc) {
                snap.prevScrollTop = e.currentTarget.scrollTop;
                snap.prevScrollHeight = e.currentTarget.scrollHeight;
              }
            }}
            className="flex-1 overflow-y-auto custom-scrollbar space-y-2 py-1 pr-1 min-h-0"
          >
            {!loadingChat && hasMore && onLoadOlderMessages && (
              <div className="flex flex-col items-center pb-1">
                <button
                  type="button"
                  disabled={loadingOlder}
                  onClick={handleLoadOlderClick}
                  className="w-full py-1.5 px-3 rounded-xl bg-white/[0.06] hover:bg-white/[0.12] border border-white/15 text-xs font-semibold text-cyan-200 disabled:text-gray-400 flex items-center justify-center gap-1.5 whitespace-normal break-words leading-snug text-center cursor-pointer transition-colors"
                >
                  {loadingOlder && <Loader2 size={12} className="animate-spin shrink-0" aria-hidden="true" />}
                  <span>{t('phone.load_older_messages', 'Load older messages')}</span>
                </button>
                {loadOlderError && (
                  <p role="alert" className="text-xs text-rose-200 text-center px-2 pt-1 break-words">
                    {t('phone.load_older_failed', 'Could not load older items. Try again.')}
                  </p>
                )}
              </div>
            )}
            {loadingChat ? (
              <p className="text-xs text-gray-300 italic text-center py-8">
                {t('phone.dms.loading_history', 'Loading history...')}
              </p>
            ) : chatMessages.length === 0 ? (
              <p className="text-xs text-gray-300 italic text-center py-8">
                {isDispatchThread
                  ? t('phone.dms.no_dispatches', 'No official dispatch broadcasts yet.')
                  : t('phone.dms.empty_thread', 'Pick a topic below to text {{name}}.', {
                      name: activeDisplayTitle,
                    })}
              </p>
            ) : (
              chatMessages.map((msg, idx) => {
                const isPlayer =
                  msg.sender === 'player' || msg.sender === 'Player' || msg.sender === 'You';
                const { cleanText, attachments = [] } = parseDmMediaAttachment(msg.message);
                const resolvedNpcId = activeContactEntry?.npc_id || '';

                return (
                  <div
                    key={msg.id || idx}
                    className={`flex flex-col ${isPlayer ? 'items-end' : 'items-start'}`}
                  >
                    <div
                      className={`max-w-[85%] rounded-2xl px-3 py-2 text-xs space-y-1.5 ${
                        isPlayer
                          ? 'bg-cyan-600/85 text-white rounded-tr-none'
                          : isDispatchThread
                            ? 'bg-indigo-950/65 text-indigo-100 rounded-tl-none border border-indigo-400/35'
                            : 'bg-white/[0.1] text-gray-100 rounded-tl-none border border-white/15'
                      }`}
                    >
                      {cleanText && (
                        <p className="leading-snug whitespace-pre-line">{cleanText}</p>
                      )}

                      {attachments.map((attachment, aIdx) => {
                        const matchedMedia = !isPlayer
                          ? matchDmAttachmentToGallery(
                              attachment,
                              msg.timestamp,
                              activeDisplayTitle,
                              mediaGallery,
                              resolvedNpcId
                            )
                          : null;
                        const mediaImageUrl = matchedMedia?.image_url || '';
                        const mediaStatus =
                          matchedMedia?.image_status || (mediaImageUrl ? 'ready' : 'idle');
                        const inspectPayload = matchedMedia || {
                          id: null,
                          name: `${attachment.isVideo ? 'Video' : 'Photo'}: ${isPlayer ? 'You' : activeDisplayTitle}`,
                          contact_name: isPlayer ? 'You' : activeDisplayTitle,
                          media_type: attachment.mediaType,
                          caption: attachment.caption,
                          timestamp: msg.timestamp,
                          tags: ['misc', 'digital'],
                          image_url: '',
                          image_status: 'idle',
                        };

                        return (
                          <div
                            key={`${msg.id || idx}-att-${aIdx}`}
                            className="rounded-xl overflow-hidden border border-white/15 hk-phone-media-frame"
                          >
                            {mediaImageUrl ? (
                              <button
                                type="button"
                                onClick={() => onSelectPhoto?.(inspectPayload)}
                                className="block w-full text-left cursor-pointer group relative"
                              >
                                <div className="relative h-48 w-full overflow-hidden hk-phone-media-frame">
                                  <img
                                    src={mediaImageUrl}
                                    alt={attachment.caption || activeDisplayTitle}
                                    loading="lazy"
                                    className="w-full h-full object-cover object-top group-hover:scale-[1.02] transition-transform"
                                  />
                                  {attachment.isVideo && (
                                    <span className="absolute inset-0 m-auto w-9 h-9 rounded-full hk-phone-play-badge flex items-center justify-center hk-phone-icon-glyph">
                                      <Play size={15} className="ml-0.5" aria-hidden="true" />
                                    </span>
                                  )}
                                  {attachment.isBonus && (
                                    <span className="absolute top-1.5 left-1.5 text-[11px] px-1.5 py-0.5 bg-amber-950/85 text-amber-200 rounded border border-amber-500/50 font-semibold leading-none">
                                      {t('phone.dms.bonus_badge', '+Bonus')}
                                    </span>
                                  )}
                                  {attachment.isIntimate && (
                                    <span className="absolute top-1.5 right-1.5 text-[11px] px-1.5 py-0.5 bg-rose-950/85 text-rose-200 rounded border border-rose-500/50 font-semibold leading-none">
                                      18+
                                    </span>
                                  )}
                                </div>
                                {attachment.caption && (
                                  <p className="px-2.5 py-1.5 text-xs text-gray-200 italic leading-snug line-clamp-2">
                                    &ldquo;{attachment.caption}&rdquo;
                                  </p>
                                )}
                              </button>
                            ) : mediaStatus === 'generating' ? (
                              <div className="p-3 flex items-center gap-2 text-xs text-pink-200">
                                <Loader2 size={14} className="animate-spin shrink-0" aria-hidden="true" />
                                <span>{t('phone.dms.generating_photo', 'Developing photo...')}</span>
                              </div>
                            ) : (
                              <div className="p-2.5 space-y-1.5">
                                <div className="flex items-start gap-2">
                                  <button
                                    type="button"
                                    onClick={() => onSelectPhoto?.(inspectPayload)}
                                    className="w-7 h-7 rounded-lg bg-pink-950/60 border border-pink-500/40 text-pink-200 flex items-center justify-center shrink-0 cursor-pointer"
                                    aria-label={t('phone.dms.open_photo_vault', 'Open Preview')}
                                    title={t('phone.dms.open_photo_vault', 'Open Preview')}
                                  >
                                    {attachment.isVideo ? (
                                      <Video size={13} aria-hidden="true" />
                                    ) : (
                                      <Camera size={13} aria-hidden="true" />
                                    )}
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => onSelectPhoto?.(inspectPayload)}
                                    className="text-left min-w-0 flex-1 cursor-pointer"
                                  >
                                    <span className="text-xs font-semibold text-pink-200 flex items-center gap-1 flex-wrap">
                                      <span>
                                        {attachment.isIntimate
                                          ? t('phone.dms.attached_intimate', 'Intimate Attachment')
                                          : attachment.isVideo
                                            ? t('phone.dms.attached_video', 'Video Attachment')
                                            : t('phone.dms.attached_photo', 'Photo Attachment')}
                                      </span>
                                      {attachment.isBonus && (
                                        <span className="text-[11px] px-1.5 py-0.5 bg-amber-950/85 text-amber-200 rounded border border-amber-500/50 leading-none">
                                          {t('phone.dms.bonus_badge', '+Bonus')}
                                        </span>
                                      )}
                                    </span>
                                    {attachment.caption && (
                                      <span className="text-xs text-gray-200 italic line-clamp-2 block">
                                        &ldquo;{attachment.caption}&rdquo;
                                      </span>
                                    )}
                                  </button>
                                </div>
                                {mediaStatus === 'error' && (
                                  <p className="text-xs text-rose-200 bg-rose-950/50 border border-rose-500/40 rounded-md px-2 py-1">
                                    {t('phone.vault.generate_failed', 'Could not generate photo.')}
                                  </p>
                                )}
                                {!isPlayer &&
                                  isImgGenActive &&
                                  matchedMedia?.id &&
                                  onGenerateMediaPhoto && (
                                    <button
                                      type="button"
                                      onClick={() => onGenerateMediaPhoto(matchedMedia.id)}
                                      className="w-full py-1.5 px-2 rounded-lg bg-pink-500/20 hover:bg-pink-500/35 text-pink-100 border border-pink-400/45 text-xs font-semibold flex items-center justify-center gap-1 cursor-pointer transition-colors"
                                    >
                                      <Sparkles size={12} aria-hidden="true" />
                                      <span>{t('phone.vault.generate_photo', 'Generate Photo')}</span>
                                    </button>
                                  )}
                              </div>
                            )}
                          </div>
                        );
                      })}
                    </div>
                    <span className="text-[11px] font-mono tabular-nums text-gray-300 mt-0.5 px-1">
                      {formatTimestamp(msg.timestamp, clockFormat)}
                    </span>
                  </div>
                );
              })
            )}
            {sendingChat && (
              <div className="flex items-start">
                <div className="bg-white/[0.1] text-cyan-200 rounded-2xl rounded-tl-none px-3 py-1.5 text-xs border border-white/15">
                  {t('phone.dms.typing_reply', 'Typing reply...')}
                </div>
              </div>
            )}
          </div>

          {/* Footer Controls */}
          {isDispatchThread ? (
            <div className="py-2 px-3 rounded-xl bg-indigo-950/40 border border-indigo-400/35 text-center text-xs text-indigo-100 font-medium shrink-0">
              {t('phone.read_only_broadcast', 'Automated Official Broadcast Channel — Read-Only')}
            </div>
          ) : isDeceasedContact ? (
            <div className="py-2 px-3 rounded-xl bg-rose-950/45 border border-rose-400/35 text-center text-xs text-rose-100 leading-snug shrink-0">
              {t(
                'phone.dms.deceased_notice',
                'This contact has passed away. Past messages remain readable.'
              )}
            </div>
          ) : isBlockedContact ? (
            <div className="py-2 px-3 rounded-xl bg-rose-950/45 border border-rose-400/35 text-center text-xs text-rose-100 leading-snug shrink-0">
              {t(
                'phone.blocked_notice',
                'This contact has blocked your number due to hostility. Reconcile with them in person first.'
              )}
            </div>
          ) : (
            <>
              {/* Inline Courier Gift Tray */}
              {giftTrayOpen && (
                <div
                  data-testid="phone-gift-tray"
                  className="py-2 px-2.5 rounded-xl bg-white/[0.06] border border-amber-400/35 space-y-2 shrink-0"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-amber-200 flex items-center gap-1.5">
                      <Gift size={13} aria-hidden="true" />
                      <span>{t('phone.dms.courier_gift_title', 'Send Courier Gift')}</span>
                    </span>
                    <button
                      type="button"
                      onClick={() => setGiftTrayOpen(false)}
                      aria-label={t('common.close', 'Close')}
                      className="text-gray-300 hover:text-white cursor-pointer"
                    >
                      <X size={13} aria-hidden="true" />
                    </button>
                  </div>
                  {giftableItems.length === 0 ? (
                    <p className="text-xs text-gray-300">
                      {t('phone.dms.no_giftable_items', 'No unequipped items available to send.')}
                    </p>
                  ) : (
                    <>
                      <select
                        value={selectedGiftId || String(giftableItems[0]?.id ?? '')}
                        aria-label={t('phone.dms.select_gift_item', 'Choose item to send')}
                        onChange={(e) => setSelectedGiftId(e.target.value)}
                        className="hk-input w-full py-1.5 px-2.5 text-xs"
                      >
                        {giftableItems.map((it) => (
                          <option key={it.id} value={String(it.id)}>
                            {it.name}
                            {it.quantity && it.quantity > 1 ? ` ×${it.quantity}` : ''}
                          </option>
                        ))}
                      </select>
                      <div className="flex items-center gap-1.5">
                        <input
                          type="text"
                          value={giftNote}
                          maxLength={120}
                          onChange={(e) => setGiftNote(e.target.value)}
                          placeholder={t('phone.dms.gift_note_placeholder', 'Optional note...')}
                          className="hk-input flex-1 py-1.5 px-2.5 text-xs"
                        />
                        <button
                          type="button"
                          disabled={giftButtonDisabled}
                          onClick={handleConfirmSendGift}
                          className="px-3 py-1.5 rounded-lg bg-amber-500/25 hover:bg-amber-500/40 text-amber-100 border border-amber-400/50 text-xs font-semibold shrink-0 cursor-pointer disabled:text-gray-400 disabled:bg-white/[0.03] disabled:border-white/10 disabled:cursor-not-allowed"
                        >
                          {sendingGift ? (
                            <Loader2 size={13} className="animate-spin" aria-hidden="true" />
                          ) : (
                            t('phone.dms.send_gift_confirm', 'Send')
                          )}
                        </button>
                      </div>
                    </>
                  )}
                </div>
              )}

              {/* 1-Click Intent Action Grid */}
              {(() => {
                const chatMax =
                  dailyLimits?.chat?.max ?? ((activeContactEntry?.score ?? 0) >= 100 ? 5 : 3);
                const chatUsed = dailyLimits?.chat?.used ?? 0;
                const chatLeft = Math.max(0, chatMax - chatUsed);
                const isMeetupAccepted = dailyLimits?.meetup?.status === 'accepted';
                const flirtLocked = !!(dailyLimits?.flirt?.locked || dailyLimits?.flirt?.used >= 3);
                const meetupLocked = !!(
                  dailyLimits?.meetup?.locked ||
                  (isMeetupAccepted
                    ? (dailyLimits?.meetup?.relocations_left ?? 2) <= 0
                    : (dailyLimits?.meetup?.used ?? 0) >= 1)
                );
                const rumorLocked = !!(
                  dailyLimits?.rumor?.locked || (dailyLimits?.rumor?.used ?? 0) >= 1
                );
                const photoLocked = !!(
                  dailyLimits?.photo?.locked || (dailyLimits?.photo?.used ?? 0) >= 3
                );
                const spicyLocked = !!(
                  dailyLimits?.spicy?.locked || (dailyLimits?.spicy?.used ?? 0) >= 3
                );
                const isChildContact = Boolean(
                  activeContactEntry?.is_child_contact ||
                    String(activeContactEntry?.age_group || '').toLowerCase() === 'child'
                );

                const allIntentOptions = [
                  {
                    id: 'chat',
                    label: t('phone.dms.action_chat', 'Chat'),
                    icon: '💬',
                    badge: `${chatLeft}/${chatMax}`,
                    locked: chatLeft === 0,
                    disabled: sendingChat || dmComposerDisabled,
                    tone: 'hover:border-cyan-400/55 hover:bg-cyan-500/20 text-cyan-100',
                    title: t('phone.dms.action_chat_title', {
                      max: chatMax,
                      defaultValue: `Send a friendly chat message (${chatMax} affinity-granting chats/day)`,
                    }),
                  },
                  {
                    id: 'flirt',
                    label: t('phone.dms.action_flirt', 'Flirt'),
                    icon: '💕',
                    badge: dailyLimits
                      ? flirtLocked
                        ? '🔒'
                        : `${Math.max(0, 3 - (dailyLimits?.flirt?.used ?? 0))}/3`
                      : '3/3',
                    locked: flirtLocked,
                    disabled: sendingChat || dmComposerDisabled || flirtLocked,
                    tone: 'hover:border-pink-400/55 hover:bg-pink-500/20 text-pink-100',
                    title: t('phone.dms.action_flirt_title', 'Flirt with contact (3 attempts/day)'),
                  },
                  {
                    id: 'meetup',
                    label: isMeetupAccepted
                      ? t('phone.dms.action_move', 'Move')
                      : t('phone.dms.action_meetup', 'Meetup'),
                    icon: '📍',
                    badge: dailyLimits
                      ? isMeetupAccepted
                        ? meetupLocked
                          ? '🔒'
                          : `${dailyLimits?.meetup?.relocations_left ?? 2}`
                        : meetupLocked
                          ? '🔒'
                          : '1/1'
                      : '1/1',
                    locked: meetupLocked,
                    disabled: sendingChat || dmComposerDisabled || meetupLocked,
                    tone: 'hover:border-amber-400/55 hover:bg-amber-500/20 text-amber-100',
                    title: isMeetupAccepted
                      ? t('phone.dms.action_move_title', 'Relocate meetup spot (up to 2 times)')
                      : t('phone.dms.action_meetup_title', 'Propose to meet up (1 attempt/day)'),
                  },
                  {
                    id: 'rumor',
                    label: t('phone.dms.action_rumor', 'Rumor'),
                    icon: '🕵️',
                    badge: dailyLimits ? (rumorLocked ? '🔒' : '1/1') : '1/1',
                    locked: rumorLocked,
                    disabled: sendingChat || dmComposerDisabled || rumorLocked,
                    tone: 'hover:border-emerald-400/55 hover:bg-emerald-500/20 text-emerald-100',
                    title: t(
                      'phone.dms.action_rumor_title',
                      'Ask for rumors and gossip (1 attempt/day)'
                    ),
                  },
                  {
                    id: 'photo_ask',
                    label: t('phone.dms.action_ask_pic', 'Ask Pic'),
                    icon: '📸',
                    badge: dailyLimits
                      ? photoLocked
                        ? '🔒'
                        : `${Math.max(0, 3 - (dailyLimits?.photo?.used ?? 0))}/3`
                      : '3/3',
                    locked: photoLocked,
                    disabled: sendingChat || dmComposerDisabled || photoLocked,
                    tone: 'hover:border-purple-400/55 hover:bg-purple-500/20 text-purple-100',
                    title: t(
                      'phone.dms.action_ask_pic_title',
                      'Ask contact for a casual photo (shared 3/day)'
                    ),
                  },
                  {
                    id: 'photo_send',
                    label: t('phone.dms.action_send_pic', 'Send Pic'),
                    icon: '📤',
                    badge: dailyLimits
                      ? photoLocked
                        ? '🔒'
                        : `${Math.max(0, 3 - (dailyLimits?.photo?.used ?? 0))}/3`
                      : '3/3',
                    locked: photoLocked,
                    disabled: sendingChat || dmComposerDisabled || photoLocked,
                    tone: 'hover:border-teal-400/55 hover:bg-teal-500/20 text-teal-100',
                    title: t(
                      'phone.dms.action_send_pic_title',
                      'Send contact a casual photo (shared 3/day)'
                    ),
                  },
                  {
                    id: 'spicy_ask',
                    label: t('phone.dms.action_ask_spicy', 'Ask Spicy'),
                    icon: '🔥',
                    badge: dailyLimits
                      ? spicyLocked
                        ? '🔒'
                        : `${Math.max(0, 3 - (dailyLimits?.spicy?.used ?? 0))}/3`
                      : '3/3',
                    locked: spicyLocked,
                    disabled: sendingChat || dmComposerDisabled || spicyLocked,
                    tone: 'hover:border-rose-400/55 hover:bg-rose-500/20 text-rose-100',
                    title: t(
                      'phone.dms.action_ask_spicy_title',
                      'Ask contact for a spicy photo (shared 3/day)'
                    ),
                  },
                  {
                    id: 'spicy_send',
                    label: t('phone.dms.action_send_spicy', 'Send Spicy'),
                    icon: '💋',
                    badge: dailyLimits
                      ? spicyLocked
                        ? '🔒'
                        : `${Math.max(0, 3 - (dailyLimits?.spicy?.used ?? 0))}/3`
                      : '3/3',
                    locked: spicyLocked,
                    disabled: sendingChat || dmComposerDisabled || spicyLocked,
                    tone: 'hover:border-red-400/55 hover:bg-red-500/20 text-red-100',
                    title: t(
                      'phone.dms.action_send_spicy_title',
                      'Send contact a spicy photo of yourself (shared 3/day)'
                    ),
                  },
                ];

                const intentOptions = isChildContact
                  ? allIntentOptions.filter(
                      (opt) => !['flirt', 'spicy_ask', 'spicy_send'].includes(opt.id)
                    )
                  : allIntentOptions;

                return (
                  <div className="grid grid-cols-4 gap-1.5 pt-2 border-t border-white/10 shrink-0">
                    {intentOptions.map((opt) => (
                      <button
                        key={opt.id}
                        type="button"
                        disabled={opt.disabled}
                        onClick={() => {
                          if (dmComposerDisabled) return;
                          onInstantIntentSend(opt.id);
                        }}
                        className={`flex flex-col items-center justify-center py-1.5 px-1 rounded-xl transition-colors cursor-pointer select-none border ${
                          opt.disabled
                            ? 'cursor-not-allowed bg-white/[0.03] border-white/10 text-gray-400'
                            : selectedIntent === opt.id
                              ? 'bg-cyan-500/30 text-cyan-100 border-cyan-400/70'
                              : `bg-white/[0.06] border-white/10 ${opt.tone}`
                        }`}
                        title={opt.title}
                      >
                        <div className="flex flex-col items-center gap-0.5 leading-tight text-center">
                          <span className="text-xs leading-none" aria-hidden="true">
                            {opt.icon}
                          </span>
                          <span className="text-[11px] font-semibold leading-tight">{opt.label}</span>
                        </div>
                        {opt.badge && (
                          <span
                            className={`text-[11px] font-mono tabular-nums leading-none mt-0.5 ${
                              opt.locked ? 'text-amber-200' : 'text-gray-300'
                            }`}
                          >
                            {opt.badge}
                          </span>
                        )}
                      </button>
                    ))}
                  </div>
                );
              })()}

              {/* Custom Message Composer + Courier Gift Trigger */}
              <form
                onSubmit={(e) => {
                  if (dmComposerDisabled) {
                    e.preventDefault();
                    return;
                  }
                  onSendDm(e);
                }}
                className="flex items-center gap-1.5 pt-1.5 shrink-0"
              >
                {onSendGift && (
                  <button
                    type="button"
                    data-testid="phone-gift-toggle"
                    disabled={giftButtonDisabled}
                    onClick={() => setGiftTrayOpen((prev) => !prev)}
                    aria-expanded={giftTrayOpen}
                    aria-label={t('phone.dms.send_gift_btn', 'Send Gift')}
                    title={
                      commsOffline
                        ? t('phone.dms.gift_offline', 'Courier delivery requires signal')
                        : t('phone.dms.send_gift_btn', 'Send Gift')
                    }
                    className={`p-2 rounded-xl border transition-colors cursor-pointer shrink-0 disabled:text-gray-400 disabled:bg-white/[0.03] disabled:border-white/10 disabled:cursor-not-allowed ${
                      giftTrayOpen
                        ? 'bg-amber-500/25 border-amber-400/60 text-amber-100'
                        : 'bg-white/[0.06] border-white/15 hover:border-amber-400/50 text-amber-200'
                    }`}
                  >
                    <Gift size={16} aria-hidden="true" />
                  </button>
                )}
                <input
                  type="text"
                  value={dmInput}
                  onChange={(e) => onChangeDmInput(e.target.value)}
                  maxLength={INPUT_BOUNDS.PLAYER_DM_MAX}
                  disabled={sendingChat || dmComposerDisabled}
                  placeholder={
                    realmOfflineBlocked
                      ? t('phone.no_signal_banner', 'No Signal — Isolated Realm')
                      : turnBusy
                        ? t('phone.dms.turn_in_progress', 'Waiting for scene turn to finish...')
                        : t('phone.dms.composer_placeholder', 'Message {{name}}...', {
                            name: activeDisplayTitle,
                          })
                  }
                  className="hk-input flex-1 px-3 py-2 text-xs text-gray-100 placeholder:text-gray-400 disabled:text-gray-400"
                />
                <button
                  type="submit"
                  disabled={!dmInput.trim() || sendingChat || dmComposerDisabled}
                  aria-label={t('phone.dms.send_custom', 'Send Custom Message')}
                  title={t('phone.dms.send_custom', 'Send Custom Message')}
                  className="p-2 rounded-xl bg-cyan-600/85 hover:bg-cyan-500 text-white disabled:text-gray-400 disabled:bg-white/[0.04] disabled:cursor-not-allowed transition-colors cursor-pointer shrink-0"
                >
                  <Send size={16} aria-hidden="true" />
                </button>
              </form>
              <CharLimitHint
                length={(dmInput || '').length}
                max={INPUT_BOUNDS.PLAYER_DM_MAX}
                className="self-end pr-10 pt-0.5 shrink-0"
              />
            </>
          )}
        </div>
      ) : (
        <div className="space-y-2.5 flex-1 flex flex-col min-h-0">
          {/* Directory Header */}
          <div className="flex items-center justify-between pb-1.5 border-b border-white/10 shrink-0">
            <h4 className="font-bold text-base text-gray-100 flex items-center gap-1.5">
              <MessageSquare size={16} className="text-cyan-300" aria-hidden="true" />
              <span>{branding.dm_app_name || t('phone.apps.dms', 'Messages')}</span>
            </h4>
          </div>

          {spiritRelayStaticActive && (commsOffline || supportsSpiritRelay) && (
            <div className="bg-amber-950/45 border border-amber-500/40 rounded-xl px-2.5 py-1.5 text-xs text-amber-100 leading-snug shrink-0">
              {spiritRelayStaticNote ||
                t(
                  'spirit_realm.spirit_relay_static_banner',
                  'Neon-Static Leyline Surge: Spirit Relay crackling.'
                )}
            </div>
          )}

          {showDispatchTab && (
            <div
              role="tablist"
              aria-label={t('phone.dms.channels_aria', 'Message channels')}
              onKeyDown={(e) => {
                if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
                  e.preventDefault();
                  const next = messagesSubTab === 'contacts' ? 'dispatch' : 'contacts';
                  onChangeMessagesSubTab(next);
                  msgTabRefs.current[next]?.focus();
                }
              }}
              className="flex bg-white/[0.06] p-1 rounded-xl gap-1 shrink-0"
            >
              <button
                ref={(el) => {
                  msgTabRefs.current.contacts = el;
                }}
                type="button"
                role="tab"
                aria-selected={messagesSubTab === 'contacts'}
                tabIndex={messagesSubTab === 'contacts' ? 0 : -1}
                onClick={() => onChangeMessagesSubTab('contacts')}
                className={`flex-1 flex items-center justify-center gap-1 py-1.5 rounded-lg text-xs font-semibold transition-colors cursor-pointer ${
                  messagesSubTab === 'contacts'
                    ? 'bg-cyan-500/25 text-cyan-100 border border-cyan-400/50'
                    : 'text-gray-300 hover:text-white border border-transparent'
                }`}
              >
                <Users size={13} aria-hidden="true" />
                <span>
                  {t('contacts.title', 'Contacts')} ({dmDirectory.length})
                </span>
              </button>
              <button
                ref={(el) => {
                  msgTabRefs.current.dispatch = el;
                }}
                type="button"
                role="tab"
                aria-selected={messagesSubTab === 'dispatch'}
                tabIndex={messagesSubTab === 'dispatch' ? 0 : -1}
                onClick={() => onChangeMessagesSubTab('dispatch')}
                className={`flex-1 flex items-center justify-center gap-1 py-1.5 rounded-lg text-xs font-semibold transition-colors cursor-pointer ${
                  messagesSubTab === 'dispatch'
                    ? 'bg-indigo-500/25 text-indigo-100 border border-indigo-400/50'
                    : 'text-gray-300 hover:text-white border border-transparent'
                }`}
              >
                <ShieldAlert size={13} aria-hidden="true" />
                <span>
                  {t('phone.alerts_dispatch', 'Alerts / Dispatch')} ({dispatchDirectory.length})
                </span>
              </button>
            </div>
          )}

          {/* Directory Rows */}
          <div className="flex-1 overflow-y-auto custom-scrollbar pr-0.5 min-h-0">
            {showDispatchTab && messagesSubTab === 'dispatch' ? (
              dispatchDirectory.length === 0 ? (
                <div className="text-center py-10 px-4 text-gray-300 space-y-1.5">
                  <ShieldAlert size={24} className="mx-auto text-indigo-300" aria-hidden="true" />
                  <p className="text-xs">
                    {t('phone.dms.no_dispatches', 'No official dispatch broadcasts yet.')}
                  </p>
                </div>
              ) : (
                dispatchDirectory.map((ch) => {
                  const chSlug = normalizePhoneChannelSlug(ch.npc_id || ch.name);
                  const unreadCount = Number(
                    unreadDmCounts?.[chSlug] ||
                      unreadDmCounts?.[String(ch.npc_id || '').toLowerCase()] ||
                      0
                  );
                  return (
                    <button
                      key={ch.npc_id}
                      type="button"
                      onClick={() => {
                        onClearOutcomeBanner?.();
                        onLoadChatMessages(ch.npc_id);
                      }}
                      className="hk-phone-row w-full text-left py-2.5 px-1.5 hover:bg-white/[0.06] flex items-center justify-between gap-2 cursor-pointer transition-colors"
                    >
                      <div className="flex items-center gap-2.5 min-w-0">
                        <div className="relative w-8 h-8 rounded-full bg-indigo-950/75 border border-indigo-400/45 flex items-center justify-center text-indigo-200 font-bold text-xs shrink-0">
                          📡
                          {unreadCount > 0 && (
                            <span
                              data-testid="dispatch-unread-dot"
                              className="absolute -top-0.5 -right-0.5 w-2.5 h-2.5 rounded-full bg-indigo-400 border border-slate-950"
                              aria-label={t('phone.dms.unread_count', '{{count}} unread', {
                                count: unreadCount,
                              })}
                            />
                          )}
                        </div>
                        <div className="min-w-0">
                          <div className="flex items-center gap-1.5 flex-wrap">
                            <span
                              title={ch.name}
                              className="font-semibold text-xs text-indigo-100 block truncate"
                            >
                              {ch.name}
                            </span>
                            {unreadCount > 0 && (
                              <span className="text-[11px] font-mono tabular-nums px-1.5 py-0.5 rounded-full bg-indigo-500/25 text-indigo-100 border border-indigo-400/50 font-semibold leading-none shrink-0">
                                {unreadCount}
                              </span>
                            )}
                          </div>
                          <span title={ch.role} className="text-xs text-gray-300 block truncate">
                            {ch.role}
                          </span>
                        </div>
                      </div>
                      <ChevronLeft
                        size={14}
                        className="text-indigo-300 rotate-180 shrink-0"
                        aria-hidden="true"
                      />
                    </button>
                  );
                })
              )
            ) : dmDirectory.length === 0 ? (
              <div className="text-center py-10 px-4 text-gray-300 space-y-1.5">
                <MessageSquare size={24} className="mx-auto text-cyan-300" aria-hidden="true" />
                <p className="text-xs text-gray-200 font-medium">
                  {t('contacts.no_contacts', 'No personal contacts unlocked yet.')}
                </p>
                <p className="text-xs text-gray-300 leading-snug">
                  {t(
                    'contacts.unlock_hint',
                    "Ask for someone's number in conversation, add them on PeerPulse, or reach Friend standing (100+)."
                  )}
                </p>
              </div>
            ) : (
              dmDirectory.map((c) => {
                const slugKey = String(c.npc_id || c.name || '')
                  .trim()
                  .toLowerCase()
                  .replace(/\s+/g, '_');
                const unreadCount = Number(
                  c.unread_count ||
                    unreadDmCounts?.[slugKey] ||
                    unreadDmCounts?.[String(c.npc_id || '').toLowerCase()] ||
                    0
                );
                return (
                  <button
                    key={c.npc_id}
                    type="button"
                    onClick={() => {
                      onClearOutcomeBanner?.();
                      onLoadChatMessages(c.npc_id);
                    }}
                    className="hk-phone-row w-full text-left py-2.5 px-1.5 hover:bg-white/[0.06] flex items-center justify-between gap-2 cursor-pointer transition-colors"
                  >
                    <div className="flex items-center gap-2.5 min-w-0">
                      <div
                        className={`relative w-8 h-8 rounded-full border flex items-center justify-center font-bold text-xs shrink-0 ${
                          c.is_blocked_contact || c.deceased
                            ? 'bg-rose-950/65 border-rose-500/45 text-rose-200'
                            : 'bg-cyan-950/65 border-cyan-500/45 text-cyan-200'
                        }`}
                      >
                        <User size={14} aria-hidden="true" />
                        {unreadCount > 0 && (
                          <span
                            data-testid="dm-unread-dot"
                            className="absolute -top-0.5 -right-0.5 w-2.5 h-2.5 rounded-full bg-emerald-400 border border-slate-950"
                            aria-label={t('phone.dms.unread_count', '{{count}} unread', {
                              count: unreadCount,
                            })}
                          />
                        )}
                      </div>
                      <div className="min-w-0">
                        <div className="flex items-center gap-1.5 flex-wrap">
                          <span
                            title={c.name}
                            className={`font-semibold text-xs truncate ${
                              c.deceased ? 'line-through text-gray-300' : 'text-gray-100'
                            }`}
                          >
                            {c.name}
                          </span>
                          {unreadCount > 0 && (
                            <span className="text-[11px] font-mono tabular-nums px-1.5 py-0.5 rounded-full bg-emerald-500/25 text-emerald-100 border border-emerald-400/50 font-semibold leading-none shrink-0">
                              {unreadCount}
                            </span>
                          )}
                          {c.is_blocked_contact && (
                            <span className="text-[11px] px-1.5 py-0.5 rounded-full bg-rose-950/75 text-rose-200 border border-rose-500/45 font-semibold shrink-0 leading-none">
                              {t('contacts.blocked_badge', 'Blocked')}
                            </span>
                          )}
                          {supportsSpiritRelay && c.spirit_relay_unlocked && (
                            <span className="text-[11px] px-1.5 py-0.5 rounded-full bg-amber-950/70 text-amber-200 border border-amber-500/45 font-semibold shrink-0 leading-none">
                              ⛩ {t('phone.dms.spirit_relay_badge', 'Spirit Relay')}
                            </span>
                          )}
                          {c.folklore_village === 'ghoul' && (
                            <span className="text-[11px] px-1.5 py-0.5 rounded-full bg-violet-950/70 text-violet-200 border border-violet-500/45 font-semibold shrink-0 leading-none">
                              🦴 {t('spirit_realm.spirit_relay_ghoul_badge', 'Ossuary Relay')}
                            </span>
                          )}
                          {(c.anomalous_npc_tag === 'special_agent' ||
                            c.anomalous_npc_tag === 'folklore_local' ||
                            c.anomalous_npc_tag === 'civilian') && (
                            <AnomalousTagBadge
                              tag={c.anomalous_npc_tag}
                              tier={c.tier}
                              t={t}
                            />
                          )}
                          {c.deceased && (
                            <span className="text-[11px] px-1.5 py-0.5 rounded-full bg-rose-950/75 text-rose-200 border border-rose-500/45 font-semibold shrink-0 leading-none">
                              {t('codex.deceased', 'Deceased')}
                            </span>
                          )}
                        </div>
                        <span title={c.role} className="text-xs text-gray-300 block truncate">
                          {c.role}
                        </span>
                      </div>
                    </div>
                    <div className="flex items-center gap-1.5 shrink-0">
                      {c.score !== null && (
                        <span
                          className={`text-[11px] font-mono tabular-nums flex items-center gap-0.5 ${
                            c.is_blocked_contact ? 'text-rose-200' : 'text-pink-200'
                          }`}
                        >
                          <Heart size={11} aria-hidden="true" /> {c.score}
                        </span>
                      )}
                      <ChevronLeft
                        size={14}
                        className="text-gray-300 rotate-180"
                        aria-hidden="true"
                      />
                    </div>
                  </button>
                );
              })
            )}
          </div>
        </div>
      )}
    </div>
  );
};

export default PhoneDmsApp;

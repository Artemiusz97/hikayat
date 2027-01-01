import { MessageSquare, Rss, Smartphone, X } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { MotionButton } from '../Common/MotionPrimitives';

function truncateSnippet(rawText, maxLen = 96) {
  const clean = String(rawText || '')
    .replace(/\[(?:PHOTO_ATTACHED|VIDEO_ATTACHED|INTIMATE_PHOTO|BONUS_PHOTO)[^\]]*\]/gi, '')
    .replace(/\s+/g, ' ')
    .trim();
  if (!clean) return '';
  if (clean.length <= maxLen) return clean;
  return `${clean.slice(0, maxLen - 1).trimEnd()}…`;
}

function makeDmStableKey(dm) {
  if (!dm || typeof dm !== 'object') return '';
  if (dm.id != null) return `dm:${dm.id}`;
  const npc = String(dm.contact_npc_id || dm.npc_name || dm.sender || '').toLowerCase();
  const ts = String(dm.timestamp ?? '');
  const msg = String(dm.message || '').slice(0, 32);
  return npc ? `dm:${npc}:${ts}:${msg}` : '';
}

function makeGossipStableKey(post) {
  if (!post || typeof post !== 'object') return '';
  if (post.id != null) return `gossip:${post.id}`;
  const author = String(post.author_handle || post.author_name || '').toLowerCase();
  const content = String(post.content || '').slice(0, 32);
  return author || content ? `gossip:${author}:${content}` : '';
}

/**
 * Pure diff detector for newly arrived NPC DMs and PeerPulse gossip posts.
 * Initial load seeds known IDs cleanly without emitting spam toasts.
 */
export function detectNewPhoneNotifications({
  prevState,
  nextDms = [],
  nextGossip = [],
  activeChatNpc = null,
  isViewingDms = false,
  suppressDmForActiveNpc = false,
} = {}) {
  const baseState =
    prevState && typeof prevState === 'object'
      ? {
          initialized: Boolean(prevState.initialized),
          dmIds: new Set(prevState.dmIds || []),
          gossipIds: new Set(prevState.gossipIds || []),
        }
      : {
          initialized: false,
          dmIds: new Set(),
          gossipIds: new Set(),
        };

  const dmList = Array.isArray(nextDms) ? nextDms.filter(Boolean) : [];
  const gossipList = Array.isArray(nextGossip) ? nextGossip.filter(Boolean) : [];

  const nextDmIds = new Set(baseState.dmIds);
  const nextGossipIds = new Set(baseState.gossipIds);
  const notifications = [];

  const activeLow = String(activeChatNpc || '').trim().toLowerCase();
  const activeSlug = activeLow.replace(/\s+/g, '_');

  for (const dm of dmList) {
    const key = makeDmStableKey(dm);
    if (!key) continue;
    const isNew = baseState.initialized && !baseState.dmIds.has(key);
    nextDmIds.add(key);

    if (!isNew) continue;
    const cidLow = String(dm.contact_npc_id || '').trim().toLowerCase();
    const nameLow = String(dm.npc_name || '').trim().toLowerCase();
    const matchesActiveNpc =
      Boolean(activeLow) &&
      (cidLow === activeLow || cidLow === activeSlug || nameLow === activeLow);

    if (matchesActiveNpc && (isViewingDms || suppressDmForActiveNpc)) {
      continue;
    }

    notifications.push({
      id: key,
      kind: 'dm',
      npcId: dm.contact_npc_id || dm.npc_name || dm.sender,
      npcName: dm.npc_name || dm.sender || dm.contact_npc_id || 'Contact',
      snippet: truncateSnippet(dm.message),
      timestamp: dm.timestamp || Date.now(),
    });
  }

  for (const post of gossipList) {
    const key = makeGossipStableKey(post);
    if (!key) continue;
    const isNew = baseState.initialized && !baseState.gossipIds.has(key);
    nextGossipIds.add(key);

    if (!isNew) continue;
    notifications.push({
      id: key,
      kind: 'gossip',
      npcId: null,
      npcName: post.author_name || post.author_handle || 'PeerPulse',
      snippet: truncateSnippet(post.content),
      timestamp: post.created_at || Date.now(),
    });
  }

  return {
    nextState: {
      initialized: true,
      dmIds: nextDmIds,
      gossipIds: nextGossipIds,
    },
    notifications,
  };
}

const PhoneNotificationToast = ({
  toasts = [],
  onOpenChat,
  onOpenFeed = null,
  onDismiss,
}) => {
  const { t } = useTranslation();
  if (!Array.isArray(toasts) || toasts.length === 0) return null;

  return (
    <div
      data-testid="phone-toast-stack"
      role="status"
      aria-live="polite"
      className="fixed bottom-4 right-4 z-[45] flex flex-col gap-2 w-[min(21rem,calc(100dvw-2rem))] pointer-events-none"
    >
      {toasts.slice(-3).map((toast) => {
        const isDm = toast.kind === 'dm';
        return (
          <div
            key={toast.id}
            data-testid="phone-toast-item"
            className="pointer-events-auto hk-acrylic border border-fantasy-accent/45 rounded-2xl p-3 shadow-2xl flex flex-col gap-2 text-xs text-gray-100"
          >
            <div className="flex items-start justify-between gap-2">
              <div className="flex items-center gap-2 min-w-0">
                <span
                  className={`w-7 h-7 rounded-full flex items-center justify-center shrink-0 border ${
                    isDm
                      ? 'bg-cyan-500/20 border-cyan-400/50 text-cyan-200'
                      : 'bg-purple-500/20 border-purple-400/50 text-purple-200'
                  }`}
                >
                  {isDm ? <MessageSquare size={13} /> : <Rss size={13} />}
                </span>
                <div className="min-w-0">
                  <div className="text-[11px] uppercase tracking-wider font-bold text-fantasy-accent flex items-center gap-1">
                    <Smartphone size={11} aria-hidden="true" />
                    <span>
                      {isDm
                        ? t('phone.toast.new_dm', 'Incoming Message')
                        : t('phone.toast.new_gossip', 'New PeerPulse Post')}
                    </span>
                  </div>
                  <div className="font-bold text-gray-100 truncate">{toast.npcName}</div>
                </div>
              </div>
              <button
                type="button"
                onClick={() => onDismiss?.(toast.id)}
                aria-label={t('common.close', 'Close')}
                className="p-1 rounded-full text-gray-400 hover:text-white hover:bg-white/10 shrink-0 cursor-pointer"
              >
                <X size={13} />
              </button>
            </div>

            {toast.snippet && (
              <p className="text-[11px] text-gray-300 leading-snug line-clamp-2 pl-9">
                {toast.snippet}
              </p>
            )}

            <div className="flex items-center justify-end gap-1.5 pl-9">
              <MotionButton
                onClick={() => onDismiss?.(toast.id)}
                className="px-2.5 py-1 rounded-lg bg-white/5 hover:bg-white/10 text-gray-300 text-[11px] font-semibold"
              >
                {t('phone.toast.dismiss', 'Dismiss')}
              </MotionButton>
              <MotionButton
                onClick={() => {
                  onDismiss?.(toast.id);
                  if (isDm && toast.npcId) {
                    onOpenChat?.(toast.npcId);
                  } else if (onOpenFeed) {
                    onOpenFeed();
                  } else {
                    onOpenChat?.(null);
                  }
                }}
                className="px-2.5 py-1 rounded-lg bg-fantasy-accent text-fantasy-dark hover:bg-fantasy-accent-hover text-[11px] font-bold"
              >
                {isDm
                  ? t('phone.toast.open_chat', 'Open Chat')
                  : t('phone.toast.open_feed', 'Open Feed')}
              </MotionButton>
            </div>
          </div>
        );
      })}
    </div>
  );
};

export default PhoneNotificationToast;

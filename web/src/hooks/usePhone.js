import { useState, useCallback, useEffect, useRef } from 'react';
import { apiCall } from '../api/client';
import { isValidSessionId } from '../utils/session';

const DEFAULT_DM_PAGINATION = Object.freeze({
  hasMore: false,
  nextBeforeId: null,
  loadingOlder: false,
});

const normalizeNpcKey = (npcId) =>
  String(npcId || '').trim().toLowerCase().replace(/\s+/g, '_');

const dedupeById = (items = []) => {
  const seenIds = new Set();
  const out = [];
  for (const item of items || []) {
    if (item && item.id != null) {
      const idKey = String(item.id);
      if (seenIds.has(idKey)) continue;
      seenIds.add(idKey);
    }
    out.push(item);
  }
  return out;
};

const mergeDmHeadPage = (prevMsgs = [], freshMsgs = [], prevMeta = DEFAULT_DM_PAGINATION, freshMeta = DEFAULT_DM_PAGINATION, wasPaginated = false) => {
  const freshList = Array.isArray(freshMsgs) ? freshMsgs : [];
  const nextFreshMeta = {
    hasMore: Boolean(freshMeta?.hasMore),
    nextBeforeId: freshMeta?.nextBeforeId ?? null,
    loadingOlder: false,
  };
  if (!wasPaginated || !Array.isArray(prevMsgs) || prevMsgs.length === 0 || freshList.length === 0) {
    return { messages: freshList, meta: nextFreshMeta, keptPaginated: false };
  }
  const prevMin = Number(prevMsgs[0]?.id);
  const prevMax = Number(prevMsgs[prevMsgs.length - 1]?.id);
  const freshMin = Number(freshList[0]?.id);
  if (
    !Number.isFinite(prevMin) ||
    !Number.isFinite(prevMax) ||
    !Number.isFinite(freshMin) ||
    prevMin >= freshMin ||
    prevMax < freshMin
  ) {
    return { messages: freshList, meta: nextFreshMeta, keptPaginated: false };
  }
  const olderTail = prevMsgs.filter((m) => m?.id != null && Number(m.id) < freshMin);
  if (olderTail.length === 0) {
    return { messages: freshList, meta: nextFreshMeta, keptPaginated: false };
  }
  return {
    messages: dedupeById([...olderTail, ...freshList]),
    meta: {
      hasMore: Boolean(prevMeta?.hasMore),
      nextBeforeId: prevMeta?.nextBeforeId ?? null,
      loadingOlder: false,
    },
    keptPaginated: true,
  };
};

const mergeGossipHeadPage = (prevPosts = [], freshPosts = [], prevMeta = { hasMore: false, nextBeforeId: null }, freshMeta = { hasMore: false, nextBeforeId: null }, wasPaginated = false) => {
  const freshList = Array.isArray(freshPosts) ? freshPosts : [];
  const nextFreshMeta = {
    hasMore: Boolean(freshMeta?.hasMore),
    nextBeforeId: freshMeta?.nextBeforeId ?? null,
  };
  if (!wasPaginated || !Array.isArray(prevPosts) || prevPosts.length === 0 || freshList.length === 0) {
    return { posts: freshList, meta: nextFreshMeta, keptPaginated: false };
  }
  const prevNewest = Number(prevPosts[0]?.id);
  const prevOldest = Number(prevPosts[prevPosts.length - 1]?.id);
  const freshOldest = Number(freshList[freshList.length - 1]?.id);
  if (
    !Number.isFinite(prevNewest) ||
    !Number.isFinite(prevOldest) ||
    !Number.isFinite(freshOldest) ||
    prevNewest < freshOldest ||
    prevOldest >= freshOldest
  ) {
    return { posts: freshList, meta: nextFreshMeta, keptPaginated: false };
  }
  const olderTail = prevPosts.filter((p) => p?.id != null && Number(p.id) < freshOldest);
  if (olderTail.length === 0) {
    return { posts: freshList, meta: nextFreshMeta, keptPaginated: false };
  }
  return {
    posts: dedupeById([...freshList, ...olderTail]),
    meta: {
      hasMore: Boolean(prevMeta?.hasMore),
      nextBeforeId: prevMeta?.nextBeforeId ?? null,
    },
    keptPaginated: true,
  };
};

export const usePhone = (sessionId, user) => {
  const [phoneData, setPhoneData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [activeChatNpc, setActiveChatNpc] = useState(null);
  const [chatMessages, setChatMessages] = useState([]);
  const [chatReadOnly, setChatReadOnly] = useState(false);
  const [dailyLimits, setDailyLimits] = useState(null);
  const [loadingChat, setLoadingChat] = useState(false);
  const [sendingChat, setSendingChat] = useState(false);
  const [dmPaginationByNpc, setDmPaginationByNpc] = useState({});
  const [gossipHasMore, setGossipHasMore] = useState(false);
  const [gossipNextBeforeId, setGossipNextBeforeId] = useState(null);
  const [loadingOlderFeed, setLoadingOlderFeed] = useState(false);
  const [dmLoadOlderError, setDmLoadOlderError] = useState(null);
  const [feedLoadOlderError, setFeedLoadOlderError] = useState(null);
  const chatSeqRef = useRef(0);
  const chatAbortRef = useRef(null);
  const dmOlderAbortRef = useRef(null);
  const dmOlderTokenByNpcRef = useRef({});
  const dmHasPaginatedRef = useRef(new Set());
  const activeChatNpcRef = useRef(null);
  const chatMessagesRef = useRef([]);
  const feedSeqRef = useRef(0);
  const feedOlderAbortRef = useRef(null);
  const feedOlderTokenRef = useRef(null);
  const gossipHasPaginatedRef = useRef(false);
  const gossipFeedRef = useRef([]);
  const stateSeqRef = useRef(0);
  const stateAbortRef = useRef(null);
  const ackSeqRef = useRef(0);
  const ackKeySeqRef = useRef({});
  const activeSessionIdRef = useRef(sessionId);
  activeSessionIdRef.current = sessionId;
  const phoneDataRef = useRef(null);
  phoneDataRef.current = phoneData;
  const dmPaginationRef = useRef({});
  const gossipPaginationRef = useRef({
    hasMore: false,
    nextBeforeId: null,
    loadingOlder: false,
  });
  const pendingMediaEventsRef = useRef(new Map());
  const wsEventSeqRef = useRef(0);
  const mediaWsStateRef = useRef(new Map());

  const setNpcPagination = (npcKey, updater) => {
    if (!npcKey) return;
    const prevEntry = dmPaginationRef.current[npcKey] || DEFAULT_DM_PAGINATION;
    const nextEntry = typeof updater === 'function' ? updater(prevEntry) : updater;
    const nextMap = { ...dmPaginationRef.current, [npcKey]: nextEntry };
    dmPaginationRef.current = nextMap;
    setDmPaginationByNpc(nextMap);
  };

  const setGossipPagination = (hasMoreVal, nextBeforeIdVal, loadingVal) => {
    const nextHasMore = Boolean(hasMoreVal);
    const nextCursor = nextBeforeIdVal ?? null;
    const nextLoading = Boolean(loadingVal);
    gossipPaginationRef.current = {
      hasMore: nextHasMore,
      nextBeforeId: nextCursor,
      loadingOlder: nextLoading,
    };
    setGossipHasMore(nextHasMore);
    setGossipNextBeforeId(nextCursor);
    setLoadingOlderFeed(nextLoading);
  };

  const mergeGalleryMonotonic = (prevGallery = [], nextGallery = [], fetchStartWsSeq = 0) => {
    const pendingMap = pendingMediaEventsRef.current;
    const wsStateMap = mediaWsStateRef.current;
    const prevById = new Map();
    for (const pm of prevGallery || []) {
      if (pm?.id != null) prevById.set(String(pm.id), pm);
    }
    return (nextGallery || []).map((inc) => {
      if (!inc || inc.id == null) return inc;
      const key = String(inc.id);
      const prevItem = prevById.get(key);
      const pending = pendingMap.get(key);
      const wsSnap = wsStateMap.get(key);
      if (pending) {
        pendingMap.delete(key);
      }

      if (wsSnap && wsSnap.seq > fetchStartWsSeq) {
        if (wsSnap.image_status === 'ready' && wsSnap.image_url) {
          return {
            ...inc,
            image_url: wsSnap.image_url,
            image_status: 'ready',
          };
        }
        if (wsSnap.image_status === 'error') {
          return {
            ...inc,
            image_url: wsSnap.image_url || inc.image_url || '',
            image_status: 'error',
          };
        }
        if (wsSnap.image_status === 'generating' && inc.image_status !== 'ready') {
          return {
            ...inc,
            image_status: 'generating',
          };
        }
      }

      if (pending) {
        if (pending.image_status === 'ready' && pending.image_url) {
          return {
            ...inc,
            image_url: pending.image_url,
            image_status: 'ready',
          };
        }
        if (pending.image_url && !inc.image_url) {
          return {
            ...inc,
            image_url: pending.image_url,
            image_status: pending.image_status || 'ready',
          };
        }
        if (pending.image_status === 'error' && inc.image_status === 'generating') {
          return {
            ...inc,
            image_status: 'error',
          };
        }
      }

      if (prevItem?.image_url && !inc.image_url) {
        return {
          ...inc,
          image_url: prevItem.image_url,
          image_status: prevItem.image_status || 'ready',
        };
      }
      if (prevItem?.image_status === 'error' && inc.image_status === 'generating' && !inc.image_url) {
        return {
          ...inc,
          image_status: 'error',
        };
      }
      return inc;
    });
  };

  const fetchPhoneState = useCallback(async () => {
    if (!isValidSessionId(sessionId) || !user) {
      stateSeqRef.current += 1;
      feedSeqRef.current += 1;
      if (stateAbortRef.current) {
        try {
          stateAbortRef.current.abort();
        } catch {}
        stateAbortRef.current = null;
      }
      if (feedOlderAbortRef.current) {
        try {
          feedOlderAbortRef.current.abort();
        } catch {}
        feedOlderAbortRef.current = null;
      }
      feedOlderTokenRef.current = null;
      gossipHasPaginatedRef.current = false;
      gossipFeedRef.current = [];
      setPhoneData(null);
      setGossipPagination(false, null, false);
      setFeedLoadOlderError(null);
      setLoading(false);
      return;
    }
    if (stateAbortRef.current) {
      try {
        stateAbortRef.current.abort();
      } catch {}
    }
    const seq = ++stateSeqRef.current;
    const fetchStartWsSeq = wsEventSeqRef.current;
    const controller = new AbortController();
    stateAbortRef.current = controller;
    try {
      setLoading(true);
      const data = await apiCall(`/api/phone/${sessionId}?user_id=${user.user_id}`, {
        signal: controller.signal,
      });
      if (seq !== stateSeqRef.current) return;
      if (feedOlderAbortRef.current) {
        try {
          feedOlderAbortRef.current.abort();
        } catch {}
        feedOlderAbortRef.current = null;
      }
      feedOlderTokenRef.current = null;
      feedSeqRef.current += 1;
      const freshPosts = Array.isArray(data?.gossip_feed) ? data.gossip_feed : [];
      const mergedGossip = mergeGossipHeadPage(
        gossipFeedRef.current,
        freshPosts,
        gossipPaginationRef.current,
        {
          hasMore: Boolean(data?.gossip_has_more),
          nextBeforeId: data?.gossip_next_before_id ?? null,
        },
        gossipHasPaginatedRef.current
      );
      gossipHasPaginatedRef.current = mergedGossip.keptPaginated;
      gossipFeedRef.current = mergedGossip.posts;
      setPhoneData((prev) => ({
        ...data,
        gossip_feed: mergedGossip.posts,
        media_gallery: mergeGalleryMonotonic(prev?.media_gallery, data?.media_gallery, fetchStartWsSeq),
      }));
      setGossipPagination(
        mergedGossip.meta.hasMore,
        mergedGossip.meta.nextBeforeId,
        false
      );
    } catch (err) {
      if (err?.isUserAbort || err?.name === 'AbortError' || seq !== stateSeqRef.current) return;
      console.error("Failed to load phone state:", err);
    } finally {
      if (seq === stateSeqRef.current) {
        setLoading(false);
        if (stateAbortRef.current === controller) {
          stateAbortRef.current = null;
        }
      }
    }
  }, [sessionId, user]);

  useEffect(() => {
    fetchPhoneState();
    return () => {
      stateSeqRef.current += 1;
      if (stateAbortRef.current) {
        try {
          stateAbortRef.current.abort();
        } catch {}
        stateAbortRef.current = null;
      }
    };
  }, [fetchPhoneState]);

  useEffect(() => {
    chatSeqRef.current += 1;
    feedSeqRef.current += 1;
    if (chatAbortRef.current) {
      try {
        chatAbortRef.current.abort();
      } catch {}
      chatAbortRef.current = null;
    }
    if (dmOlderAbortRef.current) {
      try {
        dmOlderAbortRef.current.abort();
      } catch {}
      dmOlderAbortRef.current = null;
    }
    if (feedOlderAbortRef.current) {
      try {
        feedOlderAbortRef.current.abort();
      } catch {}
      feedOlderAbortRef.current = null;
    }
    pendingMediaEventsRef.current.clear();
    mediaWsStateRef.current.clear();
    dmOlderTokenByNpcRef.current = {};
    dmHasPaginatedRef.current.clear();
    activeChatNpcRef.current = null;
    chatMessagesRef.current = [];
    feedOlderTokenRef.current = null;
    gossipHasPaginatedRef.current = false;
    gossipFeedRef.current = [];
    dmPaginationRef.current = {};
    setDmPaginationByNpc({});
    setGossipPagination(false, null, false);
    setDmLoadOlderError(null);
    setFeedLoadOlderError(null);
    setPhoneData(null);
    setLoading(true);
    setActiveChatNpc(null);
    setChatMessages([]);
    setChatReadOnly(false);
    setDailyLimits(null);
    setLoadingChat(false);
    setSendingChat(false);
    return () => {
      if (chatAbortRef.current) {
        try {
          chatAbortRef.current.abort();
        } catch {}
      }
      if (dmOlderAbortRef.current) {
        try {
          dmOlderAbortRef.current.abort();
        } catch {}
      }
      if (feedOlderAbortRef.current) {
        try {
          feedOlderAbortRef.current.abort();
        } catch {}
      }
    };
  }, [sessionId]);

  useEffect(() => {
    const handleMediaImageEvent = (event) => {
      const detail = event?.detail;
      if (!detail || detail.item_id == null) return;
      if (detail.session_id != null && String(detail.session_id) !== String(sessionId)) return;
      const targetId = String(detail.item_id);
      const evSeq = ++wsEventSeqRef.current;
      const resolvedStatus = detail.image_status || (detail.image_url ? 'ready' : undefined);
      mediaWsStateRef.current.set(targetId, {
        seq: evSeq,
        image_url: detail.image_url || '',
        image_status: resolvedStatus,
      });
      setPhoneData((prev) => {
        if (!prev || !Array.isArray(prev.media_gallery)) {
          pendingMediaEventsRef.current.set(targetId, detail);
          return prev;
        }
        let touched = false;
        const nextGallery = prev.media_gallery.map((m) => {
          if (String(m?.id) !== targetId) return m;
          touched = true;
          if (m.image_url && detail.image_status === 'generating' && !detail.image_url) {
            return m;
          }
          return {
            ...m,
            image_url: detail.image_url !== undefined && detail.image_url !== ''
              ? detail.image_url
              : m.image_url,
            image_status:
              resolvedStatus || m.image_status,
          };
        });
        if (!touched) {
          pendingMediaEventsRef.current.set(targetId, detail);
          return prev;
        }
        return { ...prev, media_gallery: nextGallery };
      });
    };
    window.addEventListener('hikayat:phone-media-image', handleMediaImageEvent);
    return () => window.removeEventListener('hikayat:phone-media-image', handleMediaImageEvent);
  }, [sessionId]);

  const loadChatMessages = async (npcId) => {
    if (!isValidSessionId(sessionId) || !npcId) return;
    if (chatAbortRef.current) {
      try {
        chatAbortRef.current.abort();
      } catch {}
    }
    if (dmOlderAbortRef.current) {
      try {
        dmOlderAbortRef.current.abort();
      } catch {}
      dmOlderAbortRef.current = null;
    }
    const npcKey = normalizeNpcKey(npcId);
    const isSameThread = normalizeNpcKey(activeChatNpcRef.current) === npcKey;
    const reqSid = String(sessionId);
    const seq = ++chatSeqRef.current;
    const controller = new AbortController();
    chatAbortRef.current = controller;
    activeChatNpcRef.current = npcId;
    setActiveChatNpc(npcId);
    setChatReadOnly(false);
    if (!isSameThread) {
      setDmLoadOlderError(null);
    }
    setLoadingChat(true);
    try {
      const uidQuery = user?.user_id != null ? `?user_id=${encodeURIComponent(user.user_id)}` : '';
      const data = await apiCall(
        `/api/phone/${sessionId}/messages/${encodeURIComponent(npcId)}${uidQuery}`,
        { signal: controller.signal }
      );
      if (
        seq !== chatSeqRef.current ||
        String(activeSessionIdRef.current) !== reqSid ||
        normalizeNpcKey(activeChatNpcRef.current) !== npcKey
      ) {
        return;
      }
      const freshMsgs = Array.isArray(data?.messages) ? data.messages : [];
      const freshMeta = {
        hasMore: Boolean(data?.has_more),
        nextBeforeId: data?.next_before_id ?? null,
        loadingOlder: false,
      };
      if (isSameThread && dmHasPaginatedRef.current.has(npcKey)) {
        const prevMeta = dmPaginationRef.current[npcKey] || DEFAULT_DM_PAGINATION;
        const merged = mergeDmHeadPage(chatMessagesRef.current, freshMsgs, prevMeta, freshMeta, true);
        chatMessagesRef.current = merged.messages;
        setChatMessages(merged.messages);
        if (!merged.keptPaginated) {
          dmHasPaginatedRef.current.delete(npcKey);
        }
        setNpcPagination(npcKey, merged.meta);
      } else {
        dmHasPaginatedRef.current.delete(npcKey);
        chatMessagesRef.current = freshMsgs;
        setChatMessages(freshMsgs);
        setNpcPagination(npcKey, freshMeta);
      }
      if (data.daily_limits) {
        setDailyLimits(data.daily_limits);
      }
      setChatReadOnly(Boolean(data?.read_only || data?.is_dispatch_channel));
    } catch (err) {
      if (
        err?.isUserAbort ||
        err?.name === 'AbortError' ||
        seq !== chatSeqRef.current ||
        String(activeSessionIdRef.current) !== reqSid
      ) {
        return;
      }
      console.error("Failed to fetch NPC chat messages:", err);
      dmHasPaginatedRef.current.delete(npcKey);
      chatMessagesRef.current = [];
      setChatMessages([]);
      setNpcPagination(npcKey, DEFAULT_DM_PAGINATION);
    } finally {
      if (seq === chatSeqRef.current && String(activeSessionIdRef.current) === reqSid) {
        setLoadingChat(false);
        if (chatAbortRef.current === controller) {
          chatAbortRef.current = null;
        }
      }
    }
  };

  const loadOlderMessages = async (npcId) => {
    const targetNpc = npcId || activeChatNpcRef.current;
    const npcKey = normalizeNpcKey(targetNpc);
    const activeKey = normalizeNpcKey(activeChatNpcRef.current);
    const pageMeta = dmPaginationRef.current[npcKey];
    if (
      !isValidSessionId(sessionId) ||
      !npcKey ||
      !activeKey ||
      npcKey !== activeKey ||
      !pageMeta?.hasMore ||
      pageMeta?.nextBeforeId == null ||
      pageMeta?.loadingOlder
    ) {
      return null;
    }
    if (dmOlderAbortRef.current) {
      try {
        dmOlderAbortRef.current.abort();
      } catch {}
    }
    const reqSid = String(sessionId);
    const seq = chatSeqRef.current;
    const controller = new AbortController();
    const reqToken = Symbol('dm-older');
    dmOlderAbortRef.current = controller;
    dmOlderTokenByNpcRef.current[npcKey] = reqToken;
    setDmLoadOlderError(null);
    setNpcPagination(npcKey, { ...pageMeta, loadingOlder: true });
    try {
      const uidParam = user?.user_id != null ? `&user_id=${encodeURIComponent(user.user_id)}` : '';
      const data = await apiCall(
        `/api/phone/${sessionId}/messages/${encodeURIComponent(targetNpc)}?limit=30&before_id=${encodeURIComponent(pageMeta.nextBeforeId)}${uidParam}`,
        { signal: controller.signal }
      );
      if (
        seq !== chatSeqRef.current ||
        String(activeSessionIdRef.current) !== reqSid ||
        normalizeNpcKey(activeChatNpcRef.current) !== npcKey
      ) {
        return null;
      }
      const olderMsgs = Array.isArray(data?.messages) ? data.messages : [];
      dmHasPaginatedRef.current.add(npcKey);
      const nextMsgs = dedupeById([...olderMsgs, ...(chatMessagesRef.current || [])]);
      chatMessagesRef.current = nextMsgs;
      setChatMessages(nextMsgs);
      setNpcPagination(npcKey, {
        hasMore: Boolean(data?.has_more),
        nextBeforeId: data?.next_before_id ?? null,
        loadingOlder: false,
      });
      return data;
    } catch (err) {
      if (
        err?.isUserAbort ||
        err?.name === 'AbortError' ||
        seq !== chatSeqRef.current ||
        String(activeSessionIdRef.current) !== reqSid
      ) {
        return null;
      }
      console.error("Failed to fetch older NPC chat messages:", err);
      setDmLoadOlderError(err?.message || 'Failed to load older messages');
      return null;
    } finally {
      if (
        String(activeSessionIdRef.current) === reqSid &&
        dmOlderTokenByNpcRef.current[npcKey] === reqToken
      ) {
        setNpcPagination(npcKey, (cur) =>
          cur.loadingOlder ? { ...cur, loadingOlder: false } : cur
        );
      }
      if (dmOlderAbortRef.current === controller) {
        dmOlderAbortRef.current = null;
      }
    }
  };

  const sendMessage = async (npcId, messageText, intent = 'chat') => {
    const cleanText = (messageText || '__auto__').trim();
    if (!isValidSessionId(sessionId) || !npcId || !user || !cleanText || sendingChat) return null;
    const reqSid = String(sessionId);
    const npcKey = normalizeNpcKey(npcId);
    if (normalizeNpcKey(activeChatNpcRef.current) === npcKey) {
      if (dmOlderAbortRef.current) {
        try {
          dmOlderAbortRef.current.abort();
        } catch {}
        dmOlderAbortRef.current = null;
      }
      chatSeqRef.current += 1;
    }
    setSendingChat(true);
    try {
      const data = await apiCall(`/api/phone/${sessionId}/messages/${encodeURIComponent(npcId)}`, {
        method: 'POST',
        body: JSON.stringify({
          user_id: user.user_id,
          message: cleanText,
          intent: intent || 'chat'
        })
      });
      if (String(activeSessionIdRef.current) !== reqSid) return null;
      const sameThread = normalizeNpcKey(activeChatNpcRef.current) === npcKey;
      if (sameThread) {
        if (dmOlderAbortRef.current) {
          try {
            dmOlderAbortRef.current.abort();
          } catch {}
          dmOlderAbortRef.current = null;
        }
        chatSeqRef.current += 1;
      }
      if (data?.messages) {
        const freshMsgs = Array.isArray(data.messages) ? data.messages : [];
        const freshMeta = {
          hasMore: Boolean(data.has_more),
          nextBeforeId: data.next_before_id ?? null,
          loadingOlder: false,
        };
        if (sameThread) {
          const prevMeta = dmPaginationRef.current[npcKey] || DEFAULT_DM_PAGINATION;
          const merged = mergeDmHeadPage(
            chatMessagesRef.current,
            freshMsgs,
            prevMeta,
            freshMeta,
            dmHasPaginatedRef.current.has(npcKey)
          );
          chatMessagesRef.current = merged.messages;
          setChatMessages(merged.messages);
          if (!merged.keptPaginated) {
            dmHasPaginatedRef.current.delete(npcKey);
          }
          if (data.has_more !== undefined || data.next_before_id !== undefined || merged.keptPaginated) {
            setNpcPagination(npcKey, merged.meta);
          }
        } else {
          dmHasPaginatedRef.current.delete(npcKey);
          if (data.has_more !== undefined || data.next_before_id !== undefined) {
            setNpcPagination(npcKey, freshMeta);
          }
        }
      }
      if (sameThread) {
        if (data?.daily_limits) {
          setDailyLimits(data.daily_limits);
        } else if (data?.reply?.daily_limits) {
          setDailyLimits(data.reply.daily_limits);
        }
      }
      await fetchPhoneState();
      return data;
    } catch (err) {
      console.error("Failed to send NPC message:", err);
      throw err;
    } finally {
      if (String(activeSessionIdRef.current) === reqSid) {
        setSendingChat(false);
      }
    }
  };

  const refreshFeed = async () => {
    if (!isValidSessionId(sessionId) || !user) return null;
    const reqSid = String(sessionId);
    const data = await apiCall(`/api/phone/${sessionId}/feed/refresh`, {
      method: 'POST',
      body: JSON.stringify({
        user_id: user.user_id,
        force_refresh: true,
      }),
    });
    if (data && String(activeSessionIdRef.current) === reqSid) {
      if (feedOlderAbortRef.current) {
        try {
          feedOlderAbortRef.current.abort();
        } catch {}
        feedOlderAbortRef.current = null;
      }
      feedOlderTokenRef.current = null;
      feedSeqRef.current += 1;
      const incoming = data.gossip_feed || data.posts;
      if (Array.isArray(incoming)) {
        const mergedGossip = mergeGossipHeadPage(
          gossipFeedRef.current,
          incoming,
          gossipPaginationRef.current,
          {
            hasMore: Boolean(data?.gossip_has_more),
            nextBeforeId: data?.gossip_next_before_id ?? null,
          },
          gossipHasPaginatedRef.current
        );
        gossipHasPaginatedRef.current = mergedGossip.keptPaginated;
        gossipFeedRef.current = mergedGossip.posts;
        setPhoneData(prev => ({
          ...(prev || {}),
          gossip_feed: mergedGossip.posts,
          social_state: data.social_state || prev?.social_state,
        }));
        setGossipPagination(mergedGossip.meta.hasMore, mergedGossip.meta.nextBeforeId, false);
      } else {
        setPhoneData(prev => ({
          ...(prev || {}),
          social_state: data.social_state || prev?.social_state,
        }));
        setGossipPagination(
          Boolean(data?.gossip_has_more),
          data?.gossip_next_before_id ?? null,
          false
        );
      }
    }
    return data;
  };

  const scourFeed = async () => {
    if (!isValidSessionId(sessionId) || !user) return null;
    const reqSid = String(sessionId);
    const data = await apiCall(`/api/phone/${sessionId}/feed/scour`, {
      method: 'POST',
      body: JSON.stringify({
        user_id: user.user_id,
      }),
    });
    if (data && String(activeSessionIdRef.current) === reqSid) {
      if (feedOlderAbortRef.current) {
        try {
          feedOlderAbortRef.current.abort();
        } catch {}
        feedOlderAbortRef.current = null;
      }
      feedOlderTokenRef.current = null;
      feedSeqRef.current += 1;
      if (Array.isArray(data.gossip_feed)) {
        const mergedGossip = mergeGossipHeadPage(
          gossipFeedRef.current,
          data.gossip_feed,
          gossipPaginationRef.current,
          {
            hasMore: Boolean(data?.gossip_has_more),
            nextBeforeId: data?.gossip_next_before_id ?? null,
          },
          gossipHasPaginatedRef.current
        );
        gossipHasPaginatedRef.current = mergedGossip.keptPaginated;
        gossipFeedRef.current = mergedGossip.posts;
        setPhoneData(prev => ({
          ...(prev || {}),
          social_state: data.social_state || prev?.social_state,
          gossip_feed: mergedGossip.posts,
        }));
        setGossipPagination(mergedGossip.meta.hasMore, mergedGossip.meta.nextBeforeId, false);
      } else {
        setPhoneData(prev => ({
          ...(prev || {}),
          social_state: data.social_state || prev?.social_state,
        }));
        setGossipPagination(
          Boolean(data?.gossip_has_more),
          data?.gossip_next_before_id ?? null,
          false
        );
      }
    }
    return data;
  };

  const loadOlderGossip = async () => {
    const cur = gossipPaginationRef.current;
    if (
      !isValidSessionId(sessionId) ||
      !cur.hasMore ||
      cur.nextBeforeId == null ||
      cur.loadingOlder
    ) {
      return null;
    }
    if (feedOlderAbortRef.current) {
      try {
        feedOlderAbortRef.current.abort();
      } catch {}
    }
    const reqSid = String(sessionId);
    const reqFeedSeq = feedSeqRef.current;
    const controller = new AbortController();
    const reqToken = Symbol('feed-older');
    feedOlderAbortRef.current = controller;
    feedOlderTokenRef.current = reqToken;
    setFeedLoadOlderError(null);
    gossipPaginationRef.current = { ...cur, loadingOlder: true };
    setLoadingOlderFeed(true);
    try {
      const uidParam = user?.user_id != null ? `&user_id=${encodeURIComponent(user.user_id)}` : '';
      const data = await apiCall(
        `/api/phone/${sessionId}/feed?limit=30&before_id=${encodeURIComponent(cur.nextBeforeId)}${uidParam}`,
        { signal: controller.signal }
      );
      if (reqFeedSeq !== feedSeqRef.current || String(activeSessionIdRef.current) !== reqSid) {
        return null;
      }
      const olderPosts = Array.isArray(data?.gossip_feed) ? data.gossip_feed : [];
      gossipHasPaginatedRef.current = true;
      const nextFeed = dedupeById([...(gossipFeedRef.current || []), ...olderPosts]);
      gossipFeedRef.current = nextFeed;
      setPhoneData((prev) => ({
        ...(prev || {}),
        gossip_feed: nextFeed,
      }));
      setGossipPagination(
        Boolean(data?.has_more),
        data?.next_before_id ?? null,
        false
      );
      return data;
    } catch (err) {
      if (
        err?.isUserAbort ||
        err?.name === 'AbortError' ||
        reqFeedSeq !== feedSeqRef.current ||
        String(activeSessionIdRef.current) !== reqSid
      ) {
        return null;
      }
      console.error("Failed to fetch older gossip posts:", err);
      setFeedLoadOlderError(err?.message || 'Failed to load older posts');
      return null;
    } finally {
      if (
        String(activeSessionIdRef.current) === reqSid &&
        feedOlderTokenRef.current === reqToken
      ) {
        gossipPaginationRef.current = {
          ...gossipPaginationRef.current,
          loadingOlder: false,
        };
        setLoadingOlderFeed(false);
      }
      if (feedOlderAbortRef.current === controller) {
        feedOlderAbortRef.current = null;
      }
    }
  };

  const discoverPeer = async (queryName = '') => {
    if (!isValidSessionId(sessionId) || !user) return null;
    return await apiCall(`/api/phone/${sessionId}/peerpulse/discover`, {
      method: 'POST',
      body: JSON.stringify({
        user_id: user.user_id,
        query_name: queryName || null,
      }),
    });
  };

  const sendFriendRequest = async (profile) => {
    if (!isValidSessionId(sessionId) || !user || !profile) return null;
    const reqSid = String(sessionId);
    const data = await apiCall(`/api/phone/${sessionId}/peerpulse/friend-request`, {
      method: 'POST',
      body: JSON.stringify({
        user_id: user.user_id,
        profile,
      }),
    });
    if (String(activeSessionIdRef.current) !== reqSid) return data;
    const cooldownVal = data?.turns_cooldown ?? data?.cooldown_turns ?? 0;
    if (data?.accepted) {
      setPhoneData(prev => ({
        ...(prev || {}),
        contacts: data.contacts || prev?.contacts,
        suggested_peers: (prev?.suggested_peers || []).map(p =>
          (p.name === profile.name || p.handle === profile.handle)
            ? { ...p, is_already_contact: true }
            : p
        )
      }));
    } else if (cooldownVal > 0) {
      setPhoneData(prev => ({
        ...(prev || {}),
        suggested_peers: (prev?.suggested_peers || []).map(p =>
          (p.name === profile.name || p.handle === profile.handle)
            ? { ...p, cooldown_turns_left: cooldownVal }
            : p
        )
      }));
    } else if (data?.contacts) {
      setPhoneData(prev => ({
        ...(prev || {}),
        contacts: data.contacts,
      }));
    }
    return data;
  };

  const ackNotifications = useCallback(async ({ contactNpcId = null, markFeedRead = false, acks = null, upToDmId = null, upToGossipId = null } = {}) => {
    if (!isValidSessionId(sessionId) || !user?.user_id) return null;
    if (!contactNpcId && !markFeedRead && (!acks || Object.keys(acks).length === 0)) return null;
    const reqSid = String(sessionId);
    const ackSeq = ++ackSeqRef.current;
    const normContactKey = contactNpcId ? normalizeNpcKey(contactNpcId) : '';
    const rawContactKey = contactNpcId ? String(contactNpcId).trim().toLowerCase() : '';
    let resolvedDmCursor = 0;
    if (contactNpcId) {
      if (upToDmId != null && Number.isFinite(Number(upToDmId)) && Number(upToDmId) > 0) {
        resolvedDmCursor = Math.floor(Number(upToDmId));
      } else {
        resolvedDmCursor = Math.max(0, Number(phoneDataRef.current?.latest_unread_dm_cursor || 0));
        if (normalizeNpcKey(activeChatNpcRef.current) === normContactKey) {
          for (const m of (chatMessagesRef.current || [])) {
            const idNum = Number(m?.id);
            if (Number.isFinite(idNum) && idNum > resolvedDmCursor) resolvedDmCursor = idNum;
          }
        }
      }
    }
    let resolvedGossipCursor = 0;
    if (markFeedRead) {
      if (upToGossipId != null && Number.isFinite(Number(upToGossipId)) && Number(upToGossipId) > 0) {
        resolvedGossipCursor = Math.floor(Number(upToGossipId));
      } else {
        resolvedGossipCursor = Math.max(0, Number(phoneDataRef.current?.latest_unread_gossip_cursor || 0));
        for (const p of (gossipFeedRef.current || [])) {
          const idNum = Number(p?.id);
          if (Number.isFinite(idNum) && idNum > resolvedGossipCursor) resolvedGossipCursor = idNum;
        }
      }
    }
    const ackEntries = acks && typeof acks === 'object' ? Object.keys(acks) : [];
    const touchedTokens = [];
    if (normContactKey) touchedTokens.push(`dm:${normContactKey}`);
    if (rawContactKey && rawContactKey !== normContactKey) touchedTokens.push(`dm:${rawContactKey}`);
    if (markFeedRead) touchedTokens.push('feed');
    for (const k of ackEntries) touchedTokens.push(`ack:${k}`);
    for (const tk of touchedTokens) ackKeySeqRef.current[tk] = ackSeq;

    let snapshotUnreadNorm;
    let snapshotUnreadRaw;
    let snapshotFeedCount;
    const snapshotAcks = {};

    setPhoneData((prev) => {
      if (!prev) return prev;
      const nextUnreadDms = { ...(prev.unread_dm_counts || {}) };
      if (contactNpcId) {
        snapshotUnreadNorm = nextUnreadDms[normContactKey];
        snapshotUnreadRaw = nextUnreadDms[rawContactKey];
        delete nextUnreadDms[normContactKey];
        delete nextUnreadDms[rawContactKey];
      }
      if (markFeedRead) {
        snapshotFeedCount = prev.unread_gossip_count ?? 0;
      }
      const nextAcks = acks
        ? { ...(prev.notification_acks || {}) }
        : prev.notification_acks || {};
      for (const k of ackEntries) {
        snapshotAcks[k] = nextAcks[k];
        nextAcks[k] = acks[k];
      }
      return {
        ...prev,
        unread_dm_counts: nextUnreadDms,
        unread_gossip_count: markFeedRead ? 0 : (prev.unread_gossip_count ?? 0),
        notification_acks: nextAcks,
      };
    });
    try {
      const data = await apiCall(`/api/phone/${sessionId}/notifications/ack`, {
        method: 'POST',
        body: JSON.stringify({
          user_id: user.user_id,
          ...(contactNpcId ? { contact_npc_id: contactNpcId } : {}),
          ...(resolvedDmCursor > 0 ? { up_to_dm_id: resolvedDmCursor } : {}),
          ...(markFeedRead ? { mark_feed_read: true } : {}),
          ...(resolvedGossipCursor > 0 ? { up_to_gossip_id: resolvedGossipCursor } : {}),
          ...(acks ? { acks } : {}),
        }),
      });
      if (data && String(activeSessionIdRef.current) === reqSid && ackSeq === ackSeqRef.current) {
        setPhoneData((prev) => ({
          ...(prev || {}),
          unread_dm_counts: data.unread_dm_counts ?? prev?.unread_dm_counts ?? {},
          unread_gossip_count: data.unread_gossip_count ?? prev?.unread_gossip_count ?? 0,
          latest_unread_gossip_cursor:
            data.latest_unread_gossip_cursor ?? prev?.latest_unread_gossip_cursor ?? 0,
          latest_unread_dm_cursor:
            data.latest_unread_dm_cursor ?? prev?.latest_unread_dm_cursor ?? 0,
          notification_acks: data.notification_acks ?? prev?.notification_acks ?? {},
        }));
      }
      return data;
    } catch {
      if (String(activeSessionIdRef.current) === reqSid) {
        setPhoneData((prev) => {
          if (!prev) return prev;
          const nextUnreadDms = { ...(prev.unread_dm_counts || {}) };
          if (normContactKey && ackKeySeqRef.current[`dm:${normContactKey}`] === ackSeq) {
            if (snapshotUnreadNorm !== undefined) nextUnreadDms[normContactKey] = snapshotUnreadNorm;
            else delete nextUnreadDms[normContactKey];
          }
          if (
            rawContactKey &&
            rawContactKey !== normContactKey &&
            ackKeySeqRef.current[`dm:${rawContactKey}`] === ackSeq
          ) {
            if (snapshotUnreadRaw !== undefined) nextUnreadDms[rawContactKey] = snapshotUnreadRaw;
            else delete nextUnreadDms[rawContactKey];
          }
          const nextAcks = { ...(prev.notification_acks || {}) };
          for (const k of ackEntries) {
            if (ackKeySeqRef.current[`ack:${k}`] === ackSeq) {
              if (snapshotAcks[k] !== undefined) nextAcks[k] = snapshotAcks[k];
              else delete nextAcks[k];
            }
          }
          return {
            ...prev,
            unread_dm_counts: nextUnreadDms,
            unread_gossip_count:
              markFeedRead && ackKeySeqRef.current.feed === ackSeq
                ? snapshotFeedCount ?? prev.unread_gossip_count ?? 0
                : prev.unread_gossip_count ?? 0,
            notification_acks: nextAcks,
          };
        });
      }
      return null;
    }
  }, [sessionId, user?.user_id]);

  const sendGift = async (npcId, itemId, note = '') => {
    if (!isValidSessionId(sessionId) || !user?.user_id || !npcId || !itemId) return null;
    const reqSid = String(sessionId);
    const npcKey = normalizeNpcKey(npcId);
    const data = await apiCall(`/api/phone/${sessionId}/messages/${encodeURIComponent(npcId)}/gift`, {
      method: 'POST',
      body: JSON.stringify({
        user_id: user.user_id,
        item_id: Number(itemId),
        ...(note ? { note } : {}),
      }),
    });
    if (data && String(activeSessionIdRef.current) === reqSid) {
      const sameThread = normalizeNpcKey(activeChatNpcRef.current) === npcKey;
      if (sameThread) {
        if (dmOlderAbortRef.current) {
          try {
            dmOlderAbortRef.current.abort();
          } catch {}
          dmOlderAbortRef.current = null;
        }
        chatSeqRef.current += 1;
      }
      if (Array.isArray(data.messages)) {
        const freshMeta = {
          hasMore: Boolean(data.has_more),
          nextBeforeId: data.next_before_id ?? null,
          loadingOlder: false,
        };
        if (sameThread) {
          const prevMeta = dmPaginationRef.current[npcKey] || DEFAULT_DM_PAGINATION;
          const merged = mergeDmHeadPage(
            chatMessagesRef.current,
            data.messages,
            prevMeta,
            freshMeta,
            dmHasPaginatedRef.current.has(npcKey)
          );
          chatMessagesRef.current = merged.messages;
          setChatMessages(merged.messages);
          if (!merged.keptPaginated) {
            dmHasPaginatedRef.current.delete(npcKey);
          }
          if (npcKey) setNpcPagination(npcKey, merged.meta);
        } else if (npcKey) {
          dmHasPaginatedRef.current.delete(npcKey);
          setNpcPagination(npcKey, freshMeta);
        }
      }
      if (sameThread && data.daily_limits) setDailyLimits(data.daily_limits);
      if (data.unread_dm_counts) {
        setPhoneData((prev) => ({ ...(prev || {}), unread_dm_counts: data.unread_dm_counts }));
      }
    }
    return data;
  };

  const cancelCommitment = async (commitmentId, reason = 'player_cancelled') => {
    if (!isValidSessionId(sessionId) || !commitmentId) return null;
    const reqSid = String(sessionId);
    const data = await apiCall(`/api/commitments/${sessionId}/${commitmentId}/cancel`, {
      method: 'POST',
      body: JSON.stringify({
        user_id: user?.user_id,
        reason,
      }),
    });
    if (data && String(activeSessionIdRef.current) === reqSid) {
      setPhoneData(prev => ({
        ...(prev || {}),
        commitments: data.commitments || [],
        appointments: data.appointments || [],
      }));
    }
    return data;
  };

  const generateMediaPhoto = async (itemId, { forceRegenerate = false } = {}) => {
    if (!isValidSessionId(sessionId) || !itemId || !user?.user_id) return null;
    const reqSid = String(sessionId);
    const targetId = String(itemId);
    setPhoneData((prev) => {
      if (!prev || !Array.isArray(prev.media_gallery)) return prev;
      return {
        ...prev,
        media_gallery: prev.media_gallery.map((m) =>
          String(m?.id) === targetId ? { ...m, image_status: 'generating' } : m
        ),
      };
    });
    try {
      const data = await apiCall(`/api/phone/${sessionId}/media/${itemId}/generate`, {
        method: 'POST',
        body: JSON.stringify({
          user_id: user.user_id,
          force_regenerate: Boolean(forceRegenerate),
        }),
      });
      if (String(activeSessionIdRef.current) !== reqSid) return null;
      if (data?.media) {
        setPhoneData((prev) => {
          if (!prev || !Array.isArray(prev.media_gallery)) return prev;
          return {
            ...prev,
            media_gallery: prev.media_gallery.map((m) =>
              String(m?.id) === targetId ? { ...m, ...data.media } : m
            ),
          };
        });
      }
      return data?.media || null;
    } catch (err) {
      if (String(activeSessionIdRef.current) === reqSid) {
        setPhoneData((prev) => {
          if (!prev || !Array.isArray(prev.media_gallery)) return prev;
          return {
            ...prev,
            media_gallery: prev.media_gallery.map((m) =>
              String(m?.id) === targetId
                ? { ...m, image_status: 'error' }
                : m
            ),
          };
        });
      }
      throw err;
    }
  };

  const activeDmPage = dmPaginationByNpc[normalizeNpcKey(activeChatNpc)] || DEFAULT_DM_PAGINATION;

  return {
    phoneData,
    imageGenEnabled: phoneData?.image_gen_enabled ?? 0,
    playerProfile: phoneData?.player_profile || null,
    branding: phoneData?.branding || {
      device_name: '📱 Smartphone',
      gallery_app_name: 'Photos',
      dm_app_name: 'Messages',
      feed_app_name: 'Feed',
      shop_app_name: 'Online Store',
      shop_subtitle: 'Instant Delivery',
      bounty_app_name: 'Bounty Board',
      bounty_subtitle: 'Contracts & Guilds',
      people_tab_label: 'Network',
      show_general_bounties: true,
      emoji: '📱'
    },
    appointments: phoneData?.appointments || [],
    commitments: phoneData?.commitments || phoneData?.appointments || [],
    gossipFeed: phoneData?.gossip_feed || [],
    gossipHasMore,
    gossipNextBeforeId,
    loadingOlderFeed,
    feedLoadOlderError,
    recentIncomingDms: phoneData?.recent_incoming_dms || [],
    unreadDmCounts: phoneData?.unread_dm_counts || {},
    unreadGossipCount: Number(phoneData?.unread_gossip_count || 0),
    latestUnreadDmCursor: Number(phoneData?.latest_unread_dm_cursor || 0),
    latestUnreadGossipCursor: Number(phoneData?.latest_unread_gossip_cursor || 0),
    notificationAcks: phoneData?.notification_acks || {},
    mediaGallery: phoneData?.media_gallery || [],
    contacts: phoneData?.contacts || [],
    dispatchChannels: phoneData?.dispatch_channels || [],
    suggestedPeers: phoneData?.suggested_peers || [],
    socialState: phoneData?.social_state || { charges: 3, turn_count: 0 },
    commsStatus: phoneData?.comms_status || { available: true, reason: '' },
    spiritRelayStaticActive: Boolean(phoneData?.spirit_relay_static_active),
    spiritRelayStaticNote: phoneData?.spirit_relay_static_note || '',
    loading,
    refreshPhone: fetchPhoneState,
    refreshPhoneData: fetchPhoneState,
    refreshFeed,
    scourFeed,
    loadOlderGossip,
    discoverPeer,
    sendFriendRequest,
    cancelCommitment,
    ackNotifications,
    sendGift,
    generateMediaPhoto,
    activeChatNpc,
    chatMessages,
    chatReadOnly,
    dailyLimits,
    loadingChat,
    sendingChat,
    dmPaginationByNpc,
    hasMore: Boolean(activeDmPage.hasMore),
    nextBeforeId: activeDmPage.nextBeforeId ?? null,
    loadingOlder: Boolean(activeDmPage.loadingOlder),
    dmLoadOlderError,
    loadChatMessages,
    loadOlderMessages,
    sendMessage,
    closeChat: () => {
      chatSeqRef.current += 1;
      if (chatAbortRef.current) {
        try {
          chatAbortRef.current.abort();
        } catch {}
        chatAbortRef.current = null;
      }
      if (dmOlderAbortRef.current) {
        try {
          dmOlderAbortRef.current.abort();
        } catch {}
        dmOlderAbortRef.current = null;
      }
      const prevKey = normalizeNpcKey(activeChatNpcRef.current);
      if (prevKey && dmPaginationRef.current[prevKey]?.loadingOlder) {
        setNpcPagination(prevKey, (cur) => ({ ...cur, loadingOlder: false }));
      }
      activeChatNpcRef.current = null;
      chatMessagesRef.current = [];
      setLoadingChat(false);
      setActiveChatNpc(null);
      setChatMessages([]);
      setChatReadOnly(false);
      setDailyLimits(null);
      setDmLoadOlderError(null);
    }
  };
};

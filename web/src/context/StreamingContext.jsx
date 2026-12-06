import { createContext, useContext, useRef, useSyncExternalStore } from 'react';

/** @type {import('../api/types').StreamingSnapshot} */
export const INITIAL_STREAMING_SNAPSHOT = Object.freeze({
  isStreaming: false,
  isThinking: false,
  streamingNarrative: null,
  streamingState: null,
});

/**
 * Create an external store for high-frequency turn streaming ticks so subscribers
 * only re-render when their selected slice changes (`Object.is`).
 *
 * @param {Partial<import('../api/types').StreamingSnapshot> | null} [initialOverrides]
 * @returns {import('../api/types').StreamingStore}
 */
export function createStreamingStore(initialOverrides = null) {
  /** @type {import('../api/types').StreamingSnapshot} */
  let snapshot =
    initialOverrides && typeof initialOverrides === 'object'
      ? Object.freeze({
          ...INITIAL_STREAMING_SNAPSHOT,
          ...initialOverrides,
        })
      : INITIAL_STREAMING_SNAPSHOT;

  /** @type {Set<() => void>} */
  const listeners = new Set();

  const notify = () => {
    listeners.forEach((listener) => {
      try {
        listener();
      } catch {
        // Ignore subscriber listener errors so remaining listeners still update
      }
    });
  };

  /** @param {import('../api/types').StreamingSnapshot} nextSnapshot */
  const commit = (nextSnapshot) => {
    if (
      Object.is(snapshot.isStreaming, nextSnapshot.isStreaming) &&
      Object.is(snapshot.isThinking, nextSnapshot.isThinking) &&
      Object.is(snapshot.streamingNarrative, nextSnapshot.streamingNarrative) &&
      Object.is(snapshot.streamingState, nextSnapshot.streamingState)
    ) {
      return;
    }
    snapshot = Object.freeze(nextSnapshot);
    notify();
  };

  return {
    getSnapshot: () => snapshot,

    subscribe: (listener) => {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },

    setIsStreaming: (next) => {
      const val = Boolean(typeof next === 'function' ? next(snapshot.isStreaming) : next);
      if (Object.is(val, snapshot.isStreaming)) return;
      commit({ ...snapshot, isStreaming: val });
    },

    setIsThinking: (next) => {
      const val = Boolean(typeof next === 'function' ? next(snapshot.isThinking) : next);
      if (Object.is(val, snapshot.isThinking)) return;
      commit({ ...snapshot, isThinking: val });
    },

    setStreamingNarrative: (next) => {
      const val = typeof next === 'function' ? next(snapshot.streamingNarrative) : next;
      const normalized = val === undefined ? null : val;
      if (Object.is(normalized, snapshot.streamingNarrative)) return;
      commit({ ...snapshot, streamingNarrative: normalized });
    },

    setStreamingState: (next) => {
      const val = typeof next === 'function' ? next(snapshot.streamingState) : next;
      const normalized = val === undefined ? null : val;
      if (Object.is(normalized, snapshot.streamingState)) return;
      commit({ ...snapshot, streamingState: normalized });
    },

    startStream: (action = null) => {
      commit({
        isStreaming: true,
        isThinking: false,
        streamingNarrative: '',
        streamingState: {
          action: action || null,
          outcomeText: '',
          nextText: '',
        },
      });
    },

    appendChunk: (chunkText, field = 'outcome_narrative') => {
      const chunk = chunkText || '';
      const base = snapshot.streamingState || {
        action: null,
        outcomeText: '',
        nextText: '',
      };
      const nextStreamingState =
        field === 'next_narrative'
          ? { ...base, nextText: `${base.nextText || ''}${chunk}` }
          : { ...base, outcomeText: `${base.outcomeText || ''}${chunk}` };
      commit({
        ...snapshot,
        isThinking: false,
        isStreaming: true,
        streamingNarrative: `${snapshot.streamingNarrative || ''}${chunk}`,
        streamingState: nextStreamingState,
      });
    },

    resetStreamText: () => {
      commit({
        ...snapshot,
        isThinking: false,
        streamingNarrative: '',
        streamingState: snapshot.streamingState
          ? { ...snapshot.streamingState, outcomeText: '', nextText: '' }
          : null,
      });
    },

    clearStream: () => {
      commit(INITIAL_STREAMING_SNAPSHOT);
    },
  };
}

const _defaultStreamingStore = createStreamingStore();

/** @type {import('react').Context<import('../api/types').StreamingStore | null>} */
const StreamingStoreContext = createContext(null);

/**
 * Provides an isolated `StreamingStore` instance to child trees.
 *
 * @param {{
 *   store?: import('../api/types').StreamingStore | null,
 *   children: import('react').ReactNode,
 * }} props
 */
export const StreamingProvider = ({ store = null, children }) => {
  const storeRef = useRef(/** @type {import('../api/types').StreamingStore | null} */ (null));
  if (!storeRef.current) {
    storeRef.current = store || createStreamingStore();
  }
  const activeStore = store || storeRef.current;

  return (
    <StreamingStoreContext.Provider value={activeStore}>
      {children}
    </StreamingStoreContext.Provider>
  );
};

/**
 * Returns the nearest `StreamingStore` from context, falling back to a shared
 * singleton store when components/hooks are rendered standalone (e.g. unit tests).
 *
 * @returns {import('../api/types').StreamingStore}
 */
export function useStreamingStore() {
  return useContext(StreamingStoreContext) || _defaultStreamingStore;
}

/** @param {import('../api/types').StreamingSnapshot} s */
const identitySelector = (s) => s;

/**
 * Subscribe to a slice of `StreamingSnapshot` via React 18 `useSyncExternalStore`.
 *
 * @template T
 * @param {(snapshot: import('../api/types').StreamingSnapshot) => T} [selector]
 * @param {import('../api/types').StreamingStore | null} [storeOverride]
 * @returns {T}
 */
export function useStreamingSelector(selector = /** @type {any} */ (identitySelector), storeOverride = null) {
  const contextStore = useStreamingStore();
  const activeStore = storeOverride || contextStore;
  const cacheRef = useRef(
    /** @type {{ store: any, snapshot: any, selector: any, selection: any } | null} */ (null)
  );
  const getSelection = () => {
    const snap = activeStore.getSnapshot();
    const prev = cacheRef.current;
    if (prev && prev.store === activeStore && prev.snapshot === snap && prev.selector === selector) {
      return prev.selection;
    }
    const nextSelection = selector(snap);
    cacheRef.current = {
      store: activeStore,
      snapshot: snap,
      selector,
      selection: nextSelection,
    };
    return nextSelection;
  };
  return useSyncExternalStore(activeStore.subscribe, getSelection, getSelection);
}

export default StreamingStoreContext;

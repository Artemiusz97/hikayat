export const PATTERNED_THEMES = new Set(['sakura', 'sakura_night', 'christmas', 'midas', 'royal_purple', 'halloween', 'cny']);

export const PATTERN_SURFACE_SELECTOR =
  ".hk-acrylic, .hk-acrylic-reading, .hk-acrylic-pill, .bg-fantasy-panel, [class*='bg-fantasy-panel/'], .hk-popover";

const lastOffsetCache = new WeakMap();

const roundHalfPixel = (n) => Math.round(n * 2) / 2;

/**
 * Measure every visible patterned panel surface and update `--hk-pattern-x` /
 * `--hk-pattern-y` so the pattern locks to the global viewport coordinate grid.
 * Uses batched reads followed by batched writes to prevent layout thrashing.
 */
export function syncViewportPatternNow(rootDoc = typeof document !== 'undefined' ? document : null) {
  if (!rootDoc || typeof rootDoc.querySelectorAll !== 'function') return false;

  const nodes = rootDoc.querySelectorAll(PATTERN_SURFACE_SELECTOR);
  if (!nodes || nodes.length === 0) return false;

  const pendingWrites = [];
  for (let i = 0; i < nodes.length; i += 1) {
    const el = nodes[i];
    if (!el || typeof el.getBoundingClientRect !== 'function' || !el.style) continue;
    const rect = el.getBoundingClientRect();
    if (!rect || (rect.width === 0 && rect.height === 0)) continue;

    const x = -roundHalfPixel(rect.left) || 0;
    const y = -roundHalfPixel(rect.top) || 0;
    const cached = lastOffsetCache.get(el);
    if (cached && cached.x === x && cached.y === y) continue;

    pendingWrites.push({ el, x, y });
  }

  for (let i = 0; i < pendingWrites.length; i += 1) {
    const { el, x, y } = pendingWrites[i];
    el.style.setProperty('--hk-pattern-x', `${x}px`);
    el.style.setProperty('--hk-pattern-y', `${y}px`);
    lastOffsetCache.set(el, { x, y });
  }

  return pendingWrites.length > 0;
}

/**
 * Remove inline viewport pattern offset variables and reset the offset cache.
 */
export function clearViewportPatternOffsets(
  rootDoc = typeof document !== 'undefined' ? document : null
) {
  if (!rootDoc || typeof rootDoc.querySelectorAll !== 'function') return;

  const nodes = rootDoc.querySelectorAll(PATTERN_SURFACE_SELECTOR);
  for (let i = 0; i < nodes.length; i += 1) {
    const el = nodes[i];
    if (!el || !el.style) continue;
    el.style.removeProperty('--hk-pattern-x');
    el.style.removeProperty('--hk-pattern-y');
    lastOffsetCache.delete(el);
  }
}

/**
 * Start observing layout, DOM, scroll, and resize events to keep patterned
 * surfaces aligned to the global viewport pattern. Returns a stop() cleanup.
 */
export function startViewportPatternSync(
  rootDoc = typeof document !== 'undefined' ? document : null,
  rootWin = typeof window !== 'undefined' ? window : null
) {
  if (!rootDoc || !rootWin) {
    return () => {};
  }

  let stopped = false;
  let singleRafId = null;
  let settleRafId = null;
  let settleEndAt = 0;
  let settleStartedAt = 0;
  let unchangedFrames = 0;

  const observedResizeNodes = new WeakSet();
  let resizeObserver = null;

  const observeMatchingElements = () => {
    if (!resizeObserver || typeof rootDoc.querySelectorAll !== 'function') return;
    const nodes = rootDoc.querySelectorAll(PATTERN_SURFACE_SELECTOR);
    for (let i = 0; i < nodes.length; i += 1) {
      const el = nodes[i];
      if (el && !observedResizeNodes.has(el)) {
        observedResizeNodes.add(el);
        resizeObserver.observe(el);
      }
    }
  };

  const scheduleSync = () => {
    if (stopped || typeof rootWin.requestAnimationFrame !== 'function') {
      if (!stopped) syncViewportPatternNow(rootDoc);
      return;
    }
    if (singleRafId !== null) return;
    singleRafId = rootWin.requestAnimationFrame(() => {
      singleRafId = null;
      if (stopped) return;
      syncViewportPatternNow(rootDoc);
    });
  };

  const nowMs = () =>
    typeof performance !== 'undefined' && typeof performance.now === 'function'
      ? performance.now()
      : Date.now();

  const runSettleTick = () => {
    settleRafId = null;
    if (stopped) return;

    const changed = syncViewportPatternNow(rootDoc);
    unchangedFrames = changed ? 0 : unchangedFrames + 1;

    const current = nowMs();
    const minElapsed = current - settleStartedAt >= 120;
    if (current < settleEndAt && !(minElapsed && unchangedFrames >= 3)) {
      if (typeof rootWin.requestAnimationFrame === 'function') {
        settleRafId = rootWin.requestAnimationFrame(runSettleTick);
      }
    }
  };

  const scheduleSettlingPass = (durationMs = 450) => {
    if (stopped) return;
    const current = nowMs();
    if (settleRafId === null) {
      settleStartedAt = current;
      unchangedFrames = 0;
    }
    settleEndAt = Math.max(settleEndAt, current + durationMs);
    syncViewportPatternNow(rootDoc);
    if (settleRafId === null && typeof rootWin.requestAnimationFrame === 'function') {
      settleRafId = rootWin.requestAnimationFrame(runSettleTick);
    }
  };

  if (typeof rootWin.ResizeObserver === 'function') {
    resizeObserver = new rootWin.ResizeObserver(() => {
      scheduleSync();
    });
  }

  const isRelevantMutation = (records) => {
    if (!Array.isArray(records) || records.length === 0) return true;
    for (let i = 0; i < records.length; i += 1) {
      const rec = records[i];
      if (!rec) continue;
      if (rec.type === 'childList') {
        for (let j = 0; j < rec.addedNodes.length; j += 1) {
          if (rec.addedNodes[j]?.nodeType === 1) return true;
        }
        for (let j = 0; j < rec.removedNodes.length; j += 1) {
          if (rec.removedNodes[j]?.nodeType === 1) return true;
        }
      } else if (rec.type === 'attributes') {
        if (rec.attributeName === 'data-acrylic') return true;
        if (
          typeof rec.target?.matches === 'function' &&
          rec.target.matches(PATTERN_SURFACE_SELECTOR)
        ) {
          return true;
        }
      }
    }
    return false;
  };

  let mutationObserver = null;
  if (typeof rootWin.MutationObserver === 'function' && rootDoc.body) {
    mutationObserver = new rootWin.MutationObserver((records) => {
      if (!isRelevantMutation(records)) return;
      observeMatchingElements();
      scheduleSettlingPass(450);
    });
    mutationObserver.observe(rootDoc.body, {
      childList: true,
      subtree: true,
      attributes: true,
      attributeFilter: ['class', 'data-acrylic'],
    });
  }

  const onResize = () => scheduleSync();
  const onScroll = (event) => {
    const target = event?.target;
    if (
      target &&
      target !== rootDoc &&
      target !== rootWin &&
      typeof target.matches === 'function' &&
      !target.matches(PATTERN_SURFACE_SELECTOR) &&
      !target.querySelector?.(PATTERN_SURFACE_SELECTOR)
    ) {
      return;
    }
    scheduleSync();
  };
  const onTransitionEnd = () => scheduleSync();

  rootWin.addEventListener('resize', onResize, { passive: true });
  rootWin.visualViewport?.addEventListener('resize', onResize, { passive: true });
  rootDoc.addEventListener('scroll', onScroll, { capture: true, passive: true });
  rootDoc.addEventListener('transitionend', onTransitionEnd, { passive: true });

  observeMatchingElements();
  scheduleSettlingPass(450);

  return () => {
    stopped = true;
    if (singleRafId !== null && typeof rootWin.cancelAnimationFrame === 'function') {
      rootWin.cancelAnimationFrame(singleRafId);
      singleRafId = null;
    }
    if (settleRafId !== null && typeof rootWin.cancelAnimationFrame === 'function') {
      rootWin.cancelAnimationFrame(settleRafId);
      settleRafId = null;
    }
    mutationObserver?.disconnect();
    resizeObserver?.disconnect();
    rootWin.removeEventListener('resize', onResize);
    rootWin.visualViewport?.removeEventListener('resize', onResize);
    rootDoc.removeEventListener('scroll', onScroll, { capture: true });
    rootDoc.removeEventListener('transitionend', onTransitionEnd);
    clearViewportPatternOffsets(rootDoc);
  };
}

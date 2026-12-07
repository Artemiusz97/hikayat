import { useEffect, useRef } from 'react';
import { hasActiveEscapeLayer } from '../components/Common/MotionPrimitives';

const EDITABLE_TAGS = new Set(['INPUT', 'TEXTAREA', 'SELECT']);

export const isEditableTarget = (target) => {
  if (!target || typeof target !== 'object') return false;
  const tagName = String(target.tagName || '').toUpperCase();
  if (EDITABLE_TAGS.has(tagName)) return true;
  if (target.isContentEditable) return true;
  if (typeof target.closest === 'function') {
    const editableAncestor = target.closest(
      'input, textarea, select, [contenteditable=""], [contenteditable="true"], [contenteditable="plaintext-only"]'
    );
    if (editableAncestor) return true;
  }
  return false;
};

export function useGameHotkeys({
  enabled = true,
  isModalOpen = false,
  hasOverlayDrawerOpen = false,
  waitingForParty = false,
  isActionBusy = false,
  isRetryBusy = false,
  onToggleCommandPalette,
  onTriggerChoiceIndex,
  onFocusCustomAction,
  onRequestRetry,
  onToggleWorldMap,
  onOpenExamine,
  onOpenPhone,
  onToggleInventory,
  onToggleCodex,
  onToggleHistory,
  onOpenCalendar,
  onOpenWeather,
  onToggleZenFocus,
  onToggleHotkeysHelp,
} = {}) {
  const latestRef = useRef({
    enabled,
    isModalOpen,
    hasOverlayDrawerOpen,
    waitingForParty,
    isActionBusy,
    isRetryBusy,
    onToggleCommandPalette,
    onTriggerChoiceIndex,
    onFocusCustomAction,
    onRequestRetry,
    onToggleWorldMap,
    onOpenExamine,
    onOpenPhone,
    onToggleInventory,
    onToggleCodex,
    onToggleHistory,
    onOpenCalendar,
    onOpenWeather,
    onToggleZenFocus,
    onToggleHotkeysHelp,
  });

  latestRef.current = {
    enabled,
    isModalOpen,
    hasOverlayDrawerOpen,
    waitingForParty,
    isActionBusy,
    isRetryBusy,
    onToggleCommandPalette,
    onTriggerChoiceIndex,
    onFocusCustomAction,
    onRequestRetry,
    onToggleWorldMap,
    onOpenExamine,
    onOpenPhone,
    onToggleInventory,
    onToggleCodex,
    onToggleHistory,
    onOpenCalendar,
    onOpenWeather,
    onToggleZenFocus,
    onToggleHotkeysHelp,
  };

  useEffect(() => {
    const handleKeyDown = (e) => {
      const cfg = latestRef.current;
      if (!cfg.enabled) return;
      if (e.isComposing || e.keyCode === 229) return;
      if (e.key === 'Escape') return;

      const key = typeof e.key === 'string' ? e.key : '';
      const keyLower = key.toLowerCase();

      // Ctrl+K / Cmd+K toggles Command Palette even from inside inputs/modals
      if ((e.ctrlKey || e.metaKey) && !e.altKey && keyLower === 'k') {
        e.preventDefault();
        e.stopPropagation();
        cfg.onToggleCommandPalette?.();
        return;
      }

      if (e.defaultPrevented) return;
      if (e.ctrlKey || e.metaKey || e.altKey) return;

      const activeEl = typeof document !== 'undefined' ? document.activeElement : null;
      if (
        isEditableTarget(e.target) ||
        (typeof document !== 'undefined' && e.target === document.body && isEditableTarget(activeEl))
      ) {
        return;
      }

      if (cfg.isModalOpen || hasActiveEscapeLayer()) {
        return;
      }

      // 1-9: Immediately trigger visible choice 1..9
      if (!e.shiftKey && /^[1-9]$/.test(key)) {
        if (cfg.hasOverlayDrawerOpen || cfg.waitingForParty || cfg.isActionBusy) {
          return;
        }
        e.preventDefault();
        cfg.onTriggerChoiceIndex?.(Number(key) - 1);
        return;
      }

      // /: Expand and focus Custom Action input
      if (!e.shiftKey && key === '/') {
        e.preventDefault();
        cfg.onFocusCustomAction?.();
        return;
      }

      // Shift+R: Turn retry/re-roll
      if (e.shiftKey && keyLower === 'r') {
        if (cfg.waitingForParty || cfg.isRetryBusy) {
          return;
        }
        e.preventDefault();
        cfg.onRequestRetry?.();
        return;
      }

      // ?: Open Hotkeys Cheat-Sheet modal
      if (key === '?') {
        e.preventDefault();
        cfg.onToggleHotkeysHelp?.();
        return;
      }

      if (e.shiftKey) return;

      switch (keyLower) {
        case 'm':
          e.preventDefault();
          cfg.onToggleWorldMap?.();
          break;
        case 'e':
          e.preventDefault();
          cfg.onOpenExamine?.();
          break;
        case 'p':
          e.preventDefault();
          cfg.onOpenPhone?.();
          break;
        case 'i':
          e.preventDefault();
          cfg.onToggleInventory?.();
          break;
        case 'c':
          e.preventDefault();
          cfg.onToggleCodex?.();
          break;
        case 'h':
          e.preventDefault();
          cfg.onToggleHistory?.();
          break;
        case 'k':
          e.preventDefault();
          cfg.onOpenCalendar?.();
          break;
        case 'w':
          e.preventDefault();
          cfg.onOpenWeather?.();
          break;
        case 'f':
          e.preventDefault();
          cfg.onToggleZenFocus?.();
          break;
        default:
          break;
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, []);
}

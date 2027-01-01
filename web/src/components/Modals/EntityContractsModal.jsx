import { useState, useEffect, useRef, useId, useCallback } from 'react';
import { useTranslation } from 'react-i18next';
import { BookOpen, Flame, Maximize2, RefreshCw, Skull, X } from 'lucide-react';
import { apiCall } from '../../api/client';
import { isValidSessionId } from '../../utils/session';
import { isTopEscapeLayer, registerEscapeLayer } from '../Common/MotionPrimitives';
import ActiveCovenantCard from './contracts/ActiveCovenantCard';
import PatronArchiveList from './contracts/PatronArchiveList';

const EntityContractsModal = ({
  isOpen,
  onClose,
  session,
  user,
  inCombat = false,
  processingTurn = false,
  onAction = null,
  onOpenWorldMap = null,
  mode = 'modal',
  onExpandModal = null,
}) => {
  const { t, i18n } = useTranslation();
  const dialogRef = useRef(null);
  const titleId = useId();
  const isDrawer = mode === 'drawer';

  const [activeTab, setActiveTab] = useState('active'); // 'active' | 'archive'
  const [overview, setOverview] = useState(null);
  const [loading, setLoading] = useState(false);
  const [feedback, setFeedback] = useState(null);
  const fetchAbortRef = useRef(null);
  const fetchSeqRef = useRef(0);
  const wasOpenRef = useRef(false);

  const sessionId = session?.id;
  const userId = user?.user_id;
  const currentLang = String(i18n?.language || 'en').slice(0, 2);

  useEffect(() => {
    if (!isOpen) {
      wasOpenRef.current = false;
      if (fetchAbortRef.current) {
        try {
          fetchAbortRef.current.abort();
        } catch {}
        fetchAbortRef.current = null;
      }
    }
  }, [isOpen, sessionId]);

  const fetchOverview = useCallback(async () => {
    if (!isValidSessionId(sessionId) || !userId) return;
    if (fetchAbortRef.current) {
      try {
        fetchAbortRef.current.abort();
      } catch {}
    }
    const seq = ++fetchSeqRef.current;
    const controller = new AbortController();
    fetchAbortRef.current = controller;
    setLoading(true);
    try {
      const data = await apiCall(
        `/api/contracts/${sessionId}?user_id=${encodeURIComponent(userId)}&lang=${encodeURIComponent(currentLang)}`,
        { signal: controller.signal }
      );
      if (seq !== fetchSeqRef.current) return;
      setOverview(data);
    } catch (err) {
      if (err?.isUserAbort || err?.name === 'AbortError' || seq !== fetchSeqRef.current) return;
      setFeedback({ type: 'error', text: err.message || t('contracts.load_error', 'Failed to load contracts.') });
    } finally {
      if (seq === fetchSeqRef.current) {
        setLoading(false);
        if (fetchAbortRef.current === controller) {
          fetchAbortRef.current = null;
        }
      }
    }
  }, [sessionId, userId, currentLang, t]);

  useEffect(() => {
    const justOpened = isOpen && !wasOpenRef.current;
    wasOpenRef.current = isOpen;
    if (isDrawer) {
      if (isOpen) {
        if (justOpened) setFeedback(null);
        fetchOverview();
      }
      return () => {
        if (fetchAbortRef.current) {
          try {
            fetchAbortRef.current.abort();
          } catch {}
        }
      };
    }
    const dialog = dialogRef.current;
    if (!dialog) return undefined;

    if (isOpen) {
      if (!dialog.open) {
        setFeedback(null);
        dialog.showModal();
      }
      fetchOverview();
    } else if (dialog.open) {
      dialog.close();
    }
    return () => {
      if (fetchAbortRef.current) {
        try {
          fetchAbortRef.current.abort();
        } catch {}
      }
    };
  }, [isDrawer, isOpen, fetchOverview, session?.turn_count, session?.contracts_sync_ts]);

  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    if (isDrawer || !isOpen) return undefined;
    const token = Symbol('entity-contracts-esc');
    const unregister = registerEscapeLayer(token);
    const onKeyDown = (e) => {
      if (e.key === 'Escape' && !e.defaultPrevented && isTopEscapeLayer(token)) {
        e.preventDefault();
        e.stopPropagation();
        const dialog = dialogRef.current;
        if (dialog?.open) {
          dialog.close();
        } else if (onCloseRef.current) {
          onCloseRef.current();
        }
      }
    };
    window.addEventListener('keydown', onKeyDown, true);
    return () => {
      unregister();
      window.removeEventListener('keydown', onKeyDown, true);
    };
  }, [isDrawer, isOpen]);

  useEffect(() => {
    if (isDrawer) return undefined;
    const dialog = dialogRef.current;
    if (!dialog || typeof HTMLDialogElement === 'undefined') return undefined;
    if ('closedBy' in HTMLDialogElement.prototype) return undefined;

    const handleBackdropClick = (event) => {
      if (event.target !== dialog) return;
      const rect = dialog.getBoundingClientRect();
      const inside =
        rect.top <= event.clientY &&
        event.clientY <= rect.top + rect.height &&
        rect.left <= event.clientX &&
        event.clientX <= rect.left + rect.width;
      if (!inside) dialog.close();
    };

    dialog.addEventListener('click', handleBackdropClick);
    return () => dialog.removeEventListener('click', handleBackdropClick);
  }, [isDrawer]);

  const handleDialogClose = () => {
    if (dialogRef.current) {
      dialogRef.current.returnValue = '';
    }
    onClose?.();
  };

  const handleCommune = useCallback(
    (pact, payMode) => {
      if (!onAction || !pact?.patron_id) return;
      const titheStatus = pact.tithe_status || {};
      const isTithe = Boolean(titheStatus.needs_tribute);
      const itemLabel =
        isTithe && payMode === 'item' && titheStatus.matching_inventory_item?.name
          ? titheStatus.matching_inventory_item.name
          : null;
      const label = itemLabel
        ? t('contracts.action_offer_item', {
            item: itemLabel,
            name: pact.name,
            defaultValue: `Offer ${itemLabel} to ${pact.name} (Commune)`,
          })
        : isTithe
          ? t('contracts.action_pay_tithe', {
              name: pact.name,
              cost: titheStatus.credit_fallback_cost || 0,
              defaultValue: `Pay ${titheStatus.credit_fallback_cost || 0} Cr Tithe & Commune with ${pact.name}`,
            })
          : t('contracts.action_commune', {
              name: pact.name,
              defaultValue: `Commune with ${pact.name}`,
            });

      const directChoice = {
        label,
        intent: 'pact_commune',
        patron_id: pact.patron_id,
        payment_mode: isTithe ? payMode : 'auto',
        stat: 'NONE',
        requirement: 0,
        skip_minutes: 15,
      };
      onAction({
        label,
        intent: 'pact_commune',
        skip_minutes: 15,
        direct_choice: directChoice,
      });

      if (!isDrawer && dialogRef.current?.open) {
        dialogRef.current.close();
      }
    },
    [onAction, isDrawer, t]
  );

  const handleLocateDwelling = useCallback(
    (locValue) => {
      if (!onOpenWorldMap || !locValue) return;
      if (!isDrawer && dialogRef.current?.open) {
        dialogRef.current.close();
      }
      onOpenWorldMap(locValue);
    },
    [onOpenWorldMap, isDrawer]
  );

  const activePacts = Array.isArray(overview?.active_pacts) ? overview.active_pacts : [];
  const compendium = Array.isArray(overview?.compendium) ? overview.compendium : [];
  const activeGrudges = Array.isArray(overview?.active_grudges) ? overview.active_grudges : [];
  const slotUsed = Number(overview?.slot_used || 0);
  const slotCapacity = Number(overview?.slot_capacity || 2);

  const contractsContent = (
    <div
      className={
        isDrawer
          ? 'flex-auto min-h-0 flex flex-col overflow-hidden text-gray-100'
          : 'hk-acrylic hk-modal-surface border-rose-500/35 flex flex-col max-h-[calc(var(--app-height,100dvh)-1.5rem)] overflow-hidden text-gray-100'
      }
    >
      {/* Modal Header (drawer reuses GameLeftDrawerContent's single header bar) */}
      {!isDrawer && (
        <div className="px-4 py-3 border-b border-rose-500/25 flex items-center justify-between gap-3 shrink-0">
          <div className="flex items-center gap-2.5 min-w-0">
            <Flame size={18} className="text-rose-300 shrink-0" aria-hidden="true" />
            <h2 id={titleId} className="hk-display font-bold text-sm sm:text-base text-gray-100 leading-snug">
              {t('contracts.title', 'Entity Contracts')}
            </h2>
            <span className="hk-chip text-[11px] font-mono text-rose-200 border-rose-500/45 bg-rose-950/60 shrink-0">
              {slotUsed}/{slotCapacity} {t('contracts.slots_short', 'Slots')}
            </span>
          </div>

          <div className="flex items-center gap-1.5 shrink-0">
            <button
              type="button"
              onClick={fetchOverview}
              disabled={loading}
              className="hk-icon-btn"
              title={t('contracts.refresh', 'Refresh')}
              aria-label={t('contracts.refresh', 'Refresh')}
            >
              <RefreshCw size={15} className={loading ? 'animate-spin text-rose-300' : ''} aria-hidden="true" />
            </button>
            <form method="dialog">
              <button
                type="submit"
                value="close"
                autoFocus
                className="hk-icon-btn"
                aria-label={t('common.close', 'Close')}
                title={t('common.close', 'Close')}
              >
                <X size={18} aria-hidden="true" />
              </button>
            </form>
          </div>
        </div>
      )}

      {/* 2-Tab Bar + Inline Actions */}
      <div className={`${isDrawer ? 'px-3.5 py-2.5' : 'px-4 py-2.5'} border-b border-fantasy-border/30 flex items-center justify-between gap-2 shrink-0`}>
        <div className="hk-segmented flex-1 min-w-0" role="tablist" aria-label={t('contracts.title', 'Entity Contracts')}>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'active'}
            onClick={() => setActiveTab('active')}
            className="text-xs px-2.5"
          >
            <Flame size={13} className="shrink-0" aria-hidden="true" />
            <span>{t('contracts.tabs.active_short', 'Active')} ({activePacts.length})</span>
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'archive'}
            onClick={() => setActiveTab('archive')}
            className="text-xs px-2.5"
          >
            <BookOpen size={13} className="shrink-0" aria-hidden="true" />
            <span>{t('contracts.tabs.archive', 'Archive')} ({compendium.length})</span>
          </button>
        </div>

        {isDrawer && (
          <div className="flex items-center gap-1 shrink-0">
            <button
              type="button"
              onClick={fetchOverview}
              disabled={loading}
              className="hk-icon-btn h-7 min-w-7"
              title={t('contracts.refresh', 'Refresh')}
              aria-label={t('contracts.refresh', 'Refresh')}
            >
              <RefreshCw size={14} className={loading ? 'animate-spin text-rose-300' : ''} aria-hidden="true" />
            </button>
            {onExpandModal && (
              <button
                type="button"
                onClick={onExpandModal}
                className="hk-icon-btn h-7 min-w-7"
                title={t('contracts.expand_modal', 'Expand Contracts Window')}
                aria-label={t('contracts.expand_modal', 'Expand Contracts Window')}
              >
                <Maximize2 size={14} aria-hidden="true" />
              </button>
            )}
          </div>
        )}
      </div>

      {/* Feedback Banner */}
      {feedback && (
        <div
          className={`${isDrawer ? 'mx-3.5' : 'mx-4'} mt-2.5 px-3 py-2 rounded-lg border text-xs flex items-center justify-between gap-2 shrink-0 bg-red-950/75 border-red-700/70 text-red-200`}
        >
          <span>{feedback.text}</span>
          <button
            type="button"
            onClick={() => setFeedback(null)}
            aria-label={t('common.close', 'Close')}
            className="text-gray-300 hover:text-gray-100"
          >
            <X size={13} aria-hidden="true" />
          </button>
        </div>
      )}

      {/* Body */}
      <div
        role="tabpanel"
        className={`flex-auto min-h-0 overflow-y-auto overscroll-contain custom-scrollbar ${
          isDrawer ? '[scrollbar-gutter:stable] px-3.5 py-2' : 'px-4 py-2'
        }`}
      >
        {activeTab === 'active' ? (
          activePacts.length === 0 && activeGrudges.length === 0 ? (
            <div className="py-8 text-center space-y-2">
              <Flame size={24} className="mx-auto text-rose-300" aria-hidden="true" />
              <p className="text-xs text-gray-200 leading-relaxed max-w-sm mx-auto">
                {t(
                  'contracts.no_active_dwelling_hint',
                  'No active covenants. Visit isolated Patron dwellings marked with the crimson sigil on the World Map to converse and bargain.'
                )}
              </p>
            </div>
          ) : (
            <div>
              {activeGrudges.length > 0 && (
                <div className="hk-flat-section py-2 flex items-center gap-2 text-xs text-rose-200 font-semibold">
                  <Skull size={14} className="text-rose-400 shrink-0" aria-hidden="true" />
                  <span>
                    {t('contracts.grudge_warning', {
                      count: activeGrudges.length,
                      defaultValue: `Active Grudge Nemeses: ${activeGrudges.length}`,
                    })}
                  </span>
                </div>
              )}
              {activePacts.map((pact) => (
                <ActiveCovenantCard
                  key={pact.contract_key}
                  pact={pact}
                  inCombat={inCombat}
                  processingTurn={processingTurn}
                  onCommune={handleCommune}
                  onLocateDwelling={onOpenWorldMap ? handleLocateDwelling : null}
                />
              ))}
            </div>
          )
        ) : (
          <PatronArchiveList compendium={compendium} />
        )}
      </div>
    </div>
  );

  if (isDrawer) {
    return isOpen ? contractsContent : null;
  }

  return (
    <dialog
      ref={dialogRef}
      {...{ closedby: 'any' }}
      aria-labelledby={titleId}
      onClose={handleDialogClose}
      className="hk-contracts-dialog"
    >
      {contractsContent}
    </dialog>
  );
};

export default EntityContractsModal;

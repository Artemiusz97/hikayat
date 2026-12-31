import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ArrowLeftRight, DoorOpen, Shuffle, SlidersHorizontal, Sparkles, Users, Zap } from 'lucide-react';
import { apiCall } from '../../api/client';
import DesireRoomTunePopover from './DesireRoomTunePopover';

const STAGES = ['S0', 'S1', 'S2', 'S3', 'S4', 'S5', 'S6'];

export default function DesireRoomControlBar({
  session,
  currentUserId = null,
  processing = false,
  onAction = null,
  onSessionUpdate = null,
  embedded = false,
}) {
  const { t } = useTranslation();
  const [busy, setBusy] = useState(false);
  const [tuneOpen, setTuneOpen] = useState(false);
  const [statusMsg, setStatusMsg] = useState('');
  const [statusIsError, setStatusIsError] = useState(false);

  const dState = session?.desire_room_state && typeof session.desire_room_state === 'object' ? session.desire_room_state : {};
  const isActive = Boolean(session?.in_desire_room && dState.phase === 'active');
  if (!isActive) return null;

  const effectiveUserId = Number(currentUserId || session?.host_user_id || 1);
  const activeStage = String(
    session?.desire_room_stage || session?.physical_state?.intimacy_flow?.stage || 'S1'
  )
    .trim()
    .toUpperCase();
  const isLoungeTheme = String(dState.theme || '').trim().toLowerCase() === 'lounge';
  const activeVenue = String(dState.active_venue || 'lounge').trim().toLowerCase();
  const isInAlcove = activeVenue === 'alcove' || session?.current_node_id === 'room_debug_desire_alcove';
  const bystandersEnabled = dState.bystanders_enabled !== false;
  const bystanderCount = isInAlcove || !bystandersEnabled ? 0 : 2;
  const controlsDisabled = busy || processing;

  const setStatus = (msg, isErr = false) => {
    setStatusMsg(msg);
    setStatusIsError(Boolean(isErr));
  };

  const handleStageSwitch = async (stageCode) => {
    if (!session?.id || controlsDisabled) return;
    setBusy(true);
    setStatus(t('desire_room.status_updating'), false);
    try {
      const res = await apiCall(`/api/adventure/desire-room/${session.id}/stage`, {
        method: 'POST',
        body: JSON.stringify({ user_id: effectiveUserId, stage: stageCode }),
      });
      if (res?.session) {
        onSessionUpdate?.(res.session);
      }
      setStatus('', false);
    } catch (err) {
      setStatus(err?.message || t('desire_room.status_error'), true);
    } finally {
      setBusy(false);
    }
  };

  const handleVenueUpdate = async (patch) => {
    if (!session?.id || controlsDisabled || !isLoungeTheme) return;
    setBusy(true);
    setStatus(t('desire_room.status_updating'), false);
    try {
      const res = await apiCall(`/api/adventure/desire-room/${session.id}/venue`, {
        method: 'POST',
        body: JSON.stringify({ user_id: effectiveUserId, ...patch }),
      });
      if (res?.session) {
        onSessionUpdate?.(res.session);
      }
      setStatus('', false);
    } catch (err) {
      setStatus(err?.message || t('desire_room.status_error'), true);
    } finally {
      setBusy(false);
    }
  };

  const handleReroll = async () => {
    if (!session?.id || controlsDisabled) return;
    setTuneOpen(false);
    setBusy(true);
    setStatus(t('desire_room.status_updating'), false);
    try {
      const res = await apiCall(`/api/adventure/desire-room/${session.id}/reroll`, {
        method: 'POST',
        body: JSON.stringify({ user_id: effectiveUserId }),
      });
      if (res?.session) {
        onSessionUpdate?.(res.session);
      }
      setStatus('', false);
    } catch (err) {
      setStatus(err?.message || t('desire_room.status_error'), true);
    } finally {
      setBusy(false);
    }
  };

  const handleResetStamina = () => {
    if (controlsDisabled) return;
    onAction?.({
      intent: 'debug_desire_room',
      sub_intent: 'desire_room_reset_stamina',
      label: t('desire_room.reset_stamina'),
      stat: 'NONE',
      requirement: 0,
      mp_cost: 0,
    });
  };

  const handleExit = () => {
    if (controlsDisabled) return;
    setTuneOpen(false);
    onAction?.({
      intent: 'debug_desire_room',
      sub_intent: 'desire_room_exit',
      label: t('desire_room.exit_action_label'),
      stat: 'NONE',
      requirement: 0,
      mp_cost: 0,
    });
  };

  return (
    <div
      role="toolbar"
      aria-label={t('desire_room.toolbar_label')}
      className={
        embedded
          ? 'text-xs text-rose-100 pb-2 border-b border-fantasy-border/25'
          : 'mb-2 rounded-xl border border-rose-400/30 bg-rose-950/20 px-3 py-2 text-xs text-rose-100'
      }
    >
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="inline-flex items-center gap-1 font-semibold text-rose-200 mr-1">
          <Sparkles size={13} className="text-rose-300 shrink-0" aria-hidden="true" />
          <span>{t('desire_room.sandbox_label')}</span>
        </span>

        <div role="group" aria-label={t('desire_room.stage_group_label')} className="flex flex-wrap items-center gap-1">
          {STAGES.map((stageCode) => {
            const lower = stageCode.toLowerCase();
            const isCurrent = activeStage === stageCode;
            return (
              <button
                key={stageCode}
                type="button"
                aria-pressed={isCurrent}
                disabled={controlsDisabled}
                title={t(`desire_room.stage_${lower}_title`)}
                onClick={() => handleStageSwitch(stageCode)}
                className={`rounded-md border px-2 py-0.5 text-[11px] font-mono font-bold transition-colors disabled:opacity-50 ${
                  isCurrent
                    ? 'border-amber-400/80 bg-rose-500/40 text-amber-100 shadow-sm'
                    : 'border-rose-400/30 bg-black/25 text-rose-200/85 hover:bg-rose-900/40'
                }`}
              >
                {t(`desire_room.stage_${lower}_short`)}
              </button>
            );
          })}
        </div>

        {isLoungeTheme && (
          <div className="flex flex-wrap items-center gap-1 ml-1">
            <button
              type="button"
              aria-pressed={isInAlcove}
              disabled={controlsDisabled}
              title={t('desire_room.venue_switch_tooltip')}
              onClick={() => handleVenueUpdate({ target_venue: isInAlcove ? 'lounge' : 'alcove' })}
              className="inline-flex items-center gap-1 rounded-md border border-rose-400/35 bg-rose-900/35 px-2 py-0.5 text-[11px] font-medium text-rose-100 hover:bg-rose-800/45 disabled:opacity-50 transition-colors"
            >
              <ArrowLeftRight size={11} aria-hidden="true" />
              <span>
                {t('desire_room.venue_lounge')} ⇄ {t('desire_room.venue_alcove')}
              </span>
            </button>

            <button
              type="button"
              aria-pressed={!isInAlcove && bystandersEnabled}
              disabled={controlsDisabled || isInAlcove}
              title={isInAlcove ? t('desire_room.bystanders_alcove_tooltip') : t('desire_room.bystanders_toggle_tooltip')}
              onClick={() => handleVenueUpdate({ bystanders_enabled: !bystandersEnabled })}
              className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-[11px] font-medium transition-colors disabled:opacity-45 ${
                !isInAlcove && bystandersEnabled
                  ? 'border-amber-400/50 bg-rose-500/25 text-amber-100'
                  : 'border-rose-400/25 bg-black/25 text-rose-200/80 hover:bg-rose-900/35'
              }`}
            >
              <Users size={11} aria-hidden="true" />
              <span>{t('desire_room.bystanders_label', { count: bystanderCount })}</span>
            </button>
          </div>
        )}
      </div>

      <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
        <button
          type="button"
          aria-expanded={tuneOpen}
          aria-controls="desire-room-tune-popover"
          disabled={controlsDisabled}
          onClick={() => setTuneOpen((prev) => !prev)}
          className={`inline-flex items-center gap-1 rounded-md border px-2.5 py-1 text-[11px] font-semibold transition-colors disabled:opacity-50 ${
            tuneOpen
              ? 'border-amber-400/70 bg-rose-500/35 text-amber-100'
              : 'border-rose-400/35 bg-rose-900/35 text-rose-100 hover:bg-rose-800/45'
          }`}
        >
          <SlidersHorizontal size={11} aria-hidden="true" />
          <span>{t('desire_room.tune_partners')}</span>
        </button>

        <button
          type="button"
          disabled={controlsDisabled}
          onClick={handleReroll}
          className="inline-flex items-center gap-1 rounded-md border border-rose-400/30 bg-black/25 px-2.5 py-1 text-[11px] font-medium text-rose-100 hover:bg-rose-900/40 disabled:opacity-50 transition-colors"
        >
          <Shuffle size={11} aria-hidden="true" />
          <span>{t('desire_room.switch_room')}</span>
        </button>

        <button
          type="button"
          disabled={controlsDisabled}
          onClick={handleResetStamina}
          className="inline-flex items-center gap-1 rounded-md border border-rose-400/30 bg-black/25 px-2.5 py-1 text-[11px] font-medium text-rose-100 hover:bg-rose-900/40 disabled:opacity-50 transition-colors"
        >
          <Zap size={11} aria-hidden="true" />
          <span>{t('desire_room.reset_stamina')}</span>
        </button>

        {!embedded && (
          <button
            type="button"
            disabled={controlsDisabled}
            onClick={handleExit}
            className="inline-flex items-center gap-1 rounded-md border border-rose-400/35 bg-rose-950/50 px-2.5 py-1 text-[11px] font-medium text-rose-200 hover:bg-rose-800/50 disabled:opacity-50 transition-colors"
          >
            <DoorOpen size={11} aria-hidden="true" />
            <span>{t('desire_room.exit_short')}</span>
          </button>
        )}
      </div>

      <p role="status" className={statusIsError && statusMsg ? 'mt-1.5 text-[11px] text-rose-300' : 'sr-only'}>
        {statusMsg}
      </p>

      <DesireRoomTunePopover
        isOpen={tuneOpen}
        onClose={() => setTuneOpen(false)}
        session={session}
        effectiveUserId={effectiveUserId}
        disabled={controlsDisabled}
        onSessionUpdate={onSessionUpdate}
        onStatusMessage={setStatus}
      />
    </div>
  );
}

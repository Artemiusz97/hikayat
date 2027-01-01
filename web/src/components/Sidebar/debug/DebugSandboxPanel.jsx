import { useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ChevronDown, HeartPulse, Skull, Terminal } from 'lucide-react';
import { apiCall } from '../../../api/client';
import DesireRoomControlBar from '../../ActionPanel/DesireRoomControlBar';
import { AcrylicPanel, CollapsibleSection, MotionButton } from '../../Common/MotionPrimitives';

const CHECK_OVERRIDE_OPTIONS = [
  { value: 'off', key: 'debug_panel.roll_auto', fallback: 'Auto' },
  { value: 'always_crit_success', key: 'debug_panel.roll_crit_success', fallback: 'Crit ✓' },
  { value: 'always_success', key: 'debug_panel.roll_success', fallback: '✓' },
  { value: 'always_pyrrhic_success', key: 'debug_panel.roll_pyrrhic', fallback: 'Pyrrhic' },
  { value: 'always_fail', key: 'debug_panel.roll_fail', fallback: '✗' },
  { value: 'always_crit_fail', key: 'debug_panel.roll_crit_fail', fallback: 'Crit ✗' },
];

const STAT_OVERRIDE_OPTIONS = [
  { value: 'off', key: 'debug_panel.stat_normal', fallback: 'Normal' },
  { value: 'max', key: 'debug_panel.stat_max', fallback: 'God (10)' },
  { value: 'min', key: 'debug_panel.stat_min', fallback: 'Weak (1)' },
];

const QUICK_SPAWN_OPTIONS = [
  { action: 'combat_sim_spawn_weak_1', key: 'combat_sim.quick_weak_1', fallback: '1 Weak' },
  { action: 'combat_sim_spawn_elite_1', key: 'combat_sim.quick_elite_1', fallback: '1 Elite' },
  { action: 'combat_sim_spawn_boss_1', key: 'combat_sim.quick_boss_1', fallback: '1 Boss' },
  { action: 'combat_sim_spawn_random_multi', key: 'combat_sim.quick_random_multi', fallback: '3–4 Mix' },
  { action: 'combat_sim_spawn_elite_multi', key: 'combat_sim.quick_elite_multi', fallback: '2–3 Elite' },
];

const DebugSandboxPanel = ({
  user,
  session,
  processingTurn = false,
  collapsed = true,
  onToggleCollapse = null,
  isSheet = false,
  anchoredUp = false,
  onAction = null,
  onSessionUpdated = null,
  onRefreshCharacter = null,
  onRefreshCodex = null,
  onRefreshSettings = null,
  className = '',
}) => {
  const { t } = useTranslation();
  const [unauthorized, setUnauthorized] = useState(false);
  const [debugStatMode, setDebugStatMode] = useState('off');
  const [debugCheckMode, setDebugCheckMode] = useState('off');
  const [debugRevealAll, setDebugRevealAll] = useState(0);
  const [debugNotice, setDebugNotice] = useState(null);
  const [debugBusy, setDebugBusy] = useState(false);

  const debugBusyRef = useRef(false);
  const mountedRef = useRef(true);
  const debugTimerRef = useRef(null);
  const diagReqIdRef = useRef(0);
  const diagAbortRef = useRef(null);
  const sessionGenRef = useRef(0);
  const activeSessionIdRef = useRef(session?.id ?? null);

  const inCombatSim = Boolean(session?.in_combat_sim);
  const inDesireRoom = Boolean(session?.in_desire_room);
  const inSandboxRoom = inCombatSim || inDesireRoom;
  const isDesireActive = Boolean(inDesireRoom && session?.desire_room_state?.phase === 'active');

  useEffect(() => {
    setUnauthorized(false);
    sessionGenRef.current += 1;
    activeSessionIdRef.current = session?.id ?? null;
  }, [session?.id, user?.user_id]);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      if (debugTimerRef.current) clearTimeout(debugTimerRef.current);
      if (diagAbortRef.current) diagAbortRef.current.abort();
    };
  }, []);

  const loadDebugState = useCallback(async () => {
    if (!user?.user_id) return;
    if (diagAbortRef.current) diagAbortRef.current.abort();
    const controller = new AbortController();
    diagAbortRef.current = controller;
    const reqId = ++diagReqIdRef.current;

    try {
      const query = session?.id ? `?session_id=${encodeURIComponent(session.id)}` : '';
      const data = await apiCall(`/api/debug/${user.user_id}${query}`, {
        signal: controller.signal,
      });
      if (!mountedRef.current || reqId !== diagReqIdRef.current || controller.signal.aborted) return;
      setUnauthorized(false);
      setDebugStatMode(data?.debug_stat_mode || 'off');
      setDebugCheckMode(data?.debug_check_mode || 'off');
      setDebugRevealAll(data?.debug_reveal_all_info ? 1 : 0);
    } catch (err) {
      if (!mountedRef.current || reqId !== diagReqIdRef.current || controller.signal.aborted) return;
      if (err?.status === 403 || /\b403\b/.test(String(err?.message || ''))) {
        setUnauthorized(true);
      }
    }
  }, [user?.user_id, session?.id]);

  const prevLoadStateRef = useRef({ loadFn: null, collapsed: null, inSandboxRoom: false });

  useEffect(() => {
    if (!user?.user_id || unauthorized || !inSandboxRoom) {
      prevLoadStateRef.current = {
        loadFn: prevLoadStateRef.current.loadFn,
        collapsed,
        inSandboxRoom,
      };
      return;
    }
    const prev = prevLoadStateRef.current;
    const loadFnChanged = prev.loadFn !== loadDebugState;
    const expanded = prev.collapsed === true && collapsed === false;
    const enteredSandboxRoom = !prev.inSandboxRoom && inSandboxRoom;
    prevLoadStateRef.current = { loadFn: loadDebugState, collapsed, inSandboxRoom };
    if (loadFnChanged || expanded || enteredSandboxRoom) {
      loadDebugState();
    }
  }, [user?.user_id, collapsed, unauthorized, inSandboxRoom, loadDebugState]);

  const handleDebugUpdate = async (payload, label) => {
    if (!user?.user_id || debugBusyRef.current) return;
    debugBusyRef.current = true;
    setDebugBusy(true);
    if (diagAbortRef.current) diagAbortRef.current.abort();
    diagReqIdRef.current += 1;
    const reqSessionId = session?.id ?? null;
    const reqSessionGen = sessionGenRef.current;
    try {
      const bodyPayload =
        reqSessionId && payload.session_id === undefined
          ? { ...payload, session_id: reqSessionId }
          : payload;
      const res = await apiCall(`/api/debug/${user.user_id}`, {
        method: 'POST',
        body: JSON.stringify(bodyPayload),
      });
      if (!mountedRef.current) return;
      const sameSession =
        reqSessionGen === sessionGenRef.current &&
        (activeSessionIdRef.current ?? null) === reqSessionId;
      if (!sameSession) return;
      setDebugStatMode(res.debug_stat_mode || 'off');
      setDebugCheckMode(res.debug_check_mode || 'off');
      if (res.debug_reveal_all_info !== undefined) {
        setDebugRevealAll(res.debug_reveal_all_info ? 1 : 0);
      }
      setDebugNotice(label || 'Sandbox updated');
      if (
        (payload.action || payload.debug_stat_mode !== undefined) &&
        onRefreshCharacter
      ) {
        Promise.resolve(onRefreshCharacter()).catch(() => {});
      }
      if (res.session && onSessionUpdated) {
        onSessionUpdated(res.session);
      }
      if (
        (payload.debug_reveal_all_info !== undefined ||
          payload.debug_stat_mode !== undefined ||
          payload.debug_check_mode !== undefined ||
          payload.action === 'reset_all') &&
        onRefreshSettings
      ) {
        Promise.resolve(onRefreshSettings()).catch(() => {});
      }
      if (
        (payload.debug_reveal_all_info !== undefined || payload.action === 'reset_all') &&
        onRefreshCodex
      ) {
        Promise.resolve(onRefreshCodex()).catch(() => {});
      }
      if (debugTimerRef.current) clearTimeout(debugTimerRef.current);
      if (mountedRef.current) {
        debugTimerRef.current = setTimeout(() => {
          if (mountedRef.current) setDebugNotice(null);
        }, 2500);
      }
    } catch (err) {
      if (!mountedRef.current) return;
      const sameSession =
        reqSessionGen === sessionGenRef.current &&
        (activeSessionIdRef.current ?? null) === reqSessionId;
      if (!sameSession) return;
      if (err?.status === 403) {
        setUnauthorized(true);
        return;
      }
      setDebugNotice(err?.message || t('settings.debug_action_failed', 'Sandbox action failed.'));
      if (debugTimerRef.current) clearTimeout(debugTimerRef.current);
      debugTimerRef.current = setTimeout(() => {
        if (mountedRef.current) setDebugNotice(null);
      }, 3500);
    } finally {
      debugBusyRef.current = false;
      if (mountedRef.current) {
        setDebugBusy(false);
      }
    }
  };

  if (!user?.user_id || unauthorized || !inSandboxRoom) return null;

  const exitDisabled = !session?.id || debugBusy || Boolean(processingTurn);
  const activeCheckMeta = CHECK_OVERRIDE_OPTIONS.find((o) => o.value === debugCheckMode);
  const activeDesireStage = isDesireActive
    ? String(session?.desire_room_stage || session?.physical_state?.intimacy_flow?.stage || 'S1')
        .trim()
        .toUpperCase()
    : '';

  const header = !isSheet ? (
    <div
      className={`px-3 py-2 flex items-center justify-between gap-2 shrink-0 ${
        !collapsed ? 'border-b border-fantasy-border/25' : ''
      }`.trim()}
    >
      <div className="flex items-center gap-1.5 min-w-0 flex-1 flex-wrap">
        <Terminal size={13} className="text-amber-300 shrink-0" aria-hidden="true" />
        <span className="text-xs font-semibold uppercase tracking-wider text-gray-100">
          {t('debug_panel.title', 'Debug')}
        </span>
        {activeDesireStage && (
          <span className="hk-chip text-[11px] font-mono bg-rose-500/20 text-rose-200 border border-rose-400/40 shrink-0">
            {activeDesireStage}
          </span>
        )}
        {debugCheckMode !== 'off' && activeCheckMeta && (
          <span className="hk-chip text-[11px] bg-amber-500/20 text-amber-200 border border-amber-400/40 shrink-0">
            {t(activeCheckMeta.key, activeCheckMeta.fallback)}
          </span>
        )}
        {debugStatMode !== 'off' && (
          <span className="hk-chip text-[11px] bg-cyan-500/20 text-cyan-200 border border-cyan-400/40 shrink-0">
            {debugStatMode === 'max'
              ? t('debug_panel.stat_max', 'God (10)')
              : t('debug_panel.stat_min', 'Weak (1)')}
          </span>
        )}
        {inSandboxRoom && Boolean(debugRevealAll) && (
          <span
            className="hk-chip text-[11px] bg-purple-500/20 text-purple-200 border border-purple-400/40 shrink-0"
            title={
              inCombatSim
                ? t('combat_sim.enemy_info_revealed', '👁️ Info Revealed')
                : t('settings.npc_info_revealed', 'NPC Info: Revealed')
            }
          >
            👁️
          </span>
        )}
      </div>
      {onToggleCollapse && (
        <MotionButton
          type="button"
          onClick={onToggleCollapse}
          className="hk-icon-btn h-7 min-w-7 text-gray-300 hover:text-gray-100 shrink-0"
          aria-expanded={!collapsed}
          aria-label={collapsed ? t('nav.expand', 'Expand') : t('nav.collapse', 'Collapse')}
          title={collapsed ? t('nav.expand', 'Expand') : t('nav.collapse', 'Collapse')}
        >
          <ChevronDown
            size={14}
            className={`transition-transform duration-200 ${collapsed ? '' : 'rotate-180'}`}
          />
        </MotionButton>
      )}
    </div>
  ) : null;

  const body = (
    <div className="overflow-y-auto overscroll-contain custom-scrollbar p-2.5 space-y-2.5 min-h-0 flex-1 text-xs">
      {debugNotice && (
        <div role="status" className="text-[11px] font-mono text-emerald-300 px-1">
          {debugNotice}
        </div>
      )}

      {isDesireActive && (
        <DesireRoomControlBar
          embedded
          session={session}
          currentUserId={user?.user_id}
          processing={Boolean(processingTurn)}
          onAction={onAction}
          onSessionUpdate={onSessionUpdated}
        />
      )}

      {/* 1-Click Skill Check Override */}
      <div className="space-y-1">
        <span className="block text-[11px] font-semibold uppercase tracking-wider text-gray-300">
          {t('debug_panel.roll_override_label', 'Next Roll')}
        </span>
        <div className="flex flex-wrap gap-1" role="group" aria-label={t('debug_panel.roll_override_label', 'Next Roll')}>
          {CHECK_OVERRIDE_OPTIONS.map((opt) => {
            const active = debugCheckMode === opt.value;
            return (
              <button
                key={opt.value}
                type="button"
                data-testid={`debug-check-${opt.value}`}
                aria-pressed={active}
                disabled={debugBusy}
                onClick={() =>
                  handleDebugUpdate(
                    { debug_check_mode: opt.value },
                    t('settings.notice_check_updated', 'Skill check mode updated')
                  )
                }
                className={`rounded-md border px-2 py-0.5 text-[11px] font-semibold leading-snug transition-colors disabled:opacity-50 ${
                  active
                    ? 'border-amber-400/75 bg-amber-500/25 text-amber-100'
                    : 'border-fantasy-border/40 bg-white/5 text-gray-200 hover:bg-white/10'
                }`}
              >
                {t(opt.key, opt.fallback)}
              </button>
            );
          })}
        </div>
      </div>

      {/* Stat Override */}
      <div className="space-y-1">
        <span className="block text-[11px] font-semibold uppercase tracking-wider text-gray-300">
          {t('debug_panel.stat_override_label', 'Stats')}
        </span>
        <div className="flex flex-wrap gap-1" role="group" aria-label={t('debug_panel.stat_override_label', 'Stats')}>
          {STAT_OVERRIDE_OPTIONS.map((opt) => {
            const active = debugStatMode === opt.value;
            return (
              <button
                key={opt.value}
                type="button"
                data-testid={`debug-stat-${opt.value}`}
                aria-pressed={active}
                disabled={debugBusy}
                onClick={() =>
                  handleDebugUpdate(
                    { debug_stat_mode: opt.value },
                    t('settings.notice_stat_updated', 'Stat mode updated')
                  )
                }
                className={`rounded-md border px-2 py-0.5 text-[11px] font-semibold leading-snug transition-colors disabled:opacity-50 ${
                  active
                    ? 'border-cyan-400/70 bg-cyan-500/25 text-cyan-100'
                    : 'border-fantasy-border/40 bg-white/5 text-gray-200 hover:bg-white/10'
                }`}
              >
                {t(opt.key, opt.fallback)}
              </button>
            );
          })}
        </div>
      </div>

      {inCombatSim && (
        <div className="space-y-1">
          <span className="block text-[11px] font-semibold uppercase tracking-wider text-gray-300">
            {t('combat_sim.quick_spawn_label', 'Quick Spawn')}
          </span>
          <div
            className="flex flex-wrap gap-1"
            role="group"
            data-testid="combat-sim-quick-spawn"
            aria-label={t('combat_sim.quick_spawn_label', 'Quick Spawn')}
          >
            {QUICK_SPAWN_OPTIONS.map((opt) => (
              <button
                key={opt.action}
                type="button"
                data-testid={`combat-sim-spawn-${opt.action.replace('combat_sim_spawn_', '')}`}
                disabled={exitDisabled}
                onClick={() =>
                  handleDebugUpdate(
                    { action: opt.action },
                    t('combat_sim.notice_spawned', 'Enemies spawned!')
                  )
                }
                className="rounded-md border border-cyan-400/40 bg-cyan-500/10 px-2 py-0.5 text-[11px] font-semibold leading-snug text-cyan-100 hover:bg-cyan-500/25 transition-colors disabled:opacity-50"
              >
                {t(opt.key, opt.fallback)}
              </button>
            ))}
          </div>
        </div>
      )}

      {/* Room-Specific Actions */}
      <div className="grid grid-cols-2 gap-1.5 pt-1 border-t border-fantasy-border/25">
        {inCombatSim && (
          <>
            <MotionButton
              type="button"
              disabled={debugBusy}
              onClick={() =>
                handleDebugUpdate(
                  { action: 'full_heal' },
                  t('settings.notice_full_heal', 'Character fully restored!')
                )
              }
              className="py-1 px-2 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-emerald-200 text-xs font-semibold flex items-center justify-center gap-1 leading-snug transition-colors disabled:opacity-45 disabled:cursor-not-allowed"
            >
              <HeartPulse size={12} className="shrink-0" aria-hidden="true" />
              <span>{t('settings.full_heal', 'Full Heal HP/MP')}</span>
            </MotionButton>
            <MotionButton
              type="button"
              disabled={debugBusy}
              onClick={() =>
                handleDebugUpdate(
                  { action: 'hp_to_1' },
                  t('settings.notice_hp_to_1', 'HP set to 1!')
                )
              }
              className="py-1 px-2 rounded-lg bg-red-500/15 hover:bg-red-500/25 border border-red-500/40 text-red-200 text-xs font-semibold flex items-center justify-center gap-1 leading-snug transition-colors disabled:opacity-45 disabled:cursor-not-allowed"
            >
              <Skull size={12} className="shrink-0" aria-hidden="true" />
              <span>{t('settings.set_hp_one', 'Set HP to 1')}</span>
            </MotionButton>
            <MotionButton
              type="button"
              data-testid="combat-sim-clear-bout-btn"
              disabled={exitDisabled}
              onClick={() =>
                handleDebugUpdate(
                  { action: 'combat_sim_clear_bout' },
                  t('combat_sim.notice_bout_reset', 'Simulation bout cleared!')
                )
              }
              className="py-1 px-2 rounded-lg bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/40 text-amber-200 text-xs font-semibold leading-snug text-center transition-colors disabled:opacity-45 disabled:cursor-not-allowed"
            >
              <span>{t('combat_sim.reset_bout', 'Reset Bout')}</span>
            </MotionButton>
            <MotionButton
              type="button"
              data-testid="combat-sim-reveal-info-btn"
              aria-pressed={Boolean(debugRevealAll)}
              disabled={debugBusy}
              onClick={() =>
                handleDebugUpdate(
                  { debug_reveal_all_info: debugRevealAll ? 0 : 1 },
                  debugRevealAll
                    ? t('combat_sim.notice_enemy_locked', 'Enemy info lock restored')
                    : t('combat_sim.notice_enemy_revealed', 'Enemy info revealed!')
                )
              }
              className={`py-1 px-2 rounded-lg border text-xs font-semibold leading-snug text-center transition-colors disabled:opacity-45 disabled:cursor-not-allowed ${
                debugRevealAll
                  ? 'bg-purple-500/25 border-purple-400/70 text-purple-100'
                  : 'bg-purple-500/15 hover:bg-purple-500/25 border-purple-500/40 text-purple-200'
              }`}
            >
              <span>
                {debugRevealAll
                  ? t('combat_sim.enemy_info_revealed', '👁️ Info Revealed')
                  : t('combat_sim.reveal_enemy_info', '👁️ Enemy Info')}
              </span>
            </MotionButton>
            <MotionButton
              type="button"
              disabled={debugBusy}
              onClick={() =>
                handleDebugUpdate(
                  {
                    action: 'reset_all',
                    debug_stat_mode: 'off',
                    debug_check_mode: 'off',
                    debug_reveal_all_info: 0,
                  },
                  t('settings.notice_sandbox_reset', 'All sandbox overrides reset!')
                )
              }
              className="py-1 px-2 rounded-lg bg-white/5 hover:bg-white/10 border border-fantasy-border/40 text-gray-200 text-xs font-semibold leading-snug text-center transition-colors disabled:opacity-45 disabled:cursor-not-allowed"
            >
              <span>{t('settings.reset_overrides', '🔄 Reset All Overrides')}</span>
            </MotionButton>
            <MotionButton
              type="button"
              data-testid="combat-simulator-btn"
              disabled={exitDisabled}
              onClick={() =>
                onAction?.({
                  choice_index: null,
                  intent: 'debug_combat_sim',
                  sub_intent: 'combat_sim_exit',
                  direct_choice: {
                    label: t('combat_sim.exit_action_label', 'Leave Simulation Room'),
                    stat: 'NONE',
                    requirement: 0,
                    intent: 'debug_combat_sim',
                    sub_intent: 'combat_sim_exit',
                  },
                })
              }
              className="py-1 px-2 rounded-lg border bg-cyan-500/20 hover:bg-cyan-500/30 border-cyan-400/50 text-cyan-200 text-xs font-semibold leading-snug text-center transition-colors disabled:opacity-45 disabled:cursor-not-allowed"
            >
              <span>{t('settings.exit_combat_simulator', '🚪 Exit Combat Simulator')}</span>
            </MotionButton>
          </>
        )}

        {inDesireRoom && !inCombatSim && (
          <>
            <MotionButton
              type="button"
              disabled={debugBusy}
              onClick={() =>
                handleDebugUpdate(
                  { debug_reveal_all_info: debugRevealAll ? 0 : 1 },
                  debugRevealAll
                    ? t('settings.notice_npc_locked', 'NPC Info Lock Restored')
                    : t('settings.notice_npc_revealed', 'All NPC Info Revealed!')
                )
              }
              className={`py-1 px-2 rounded-lg border text-xs font-semibold leading-snug text-center transition-colors disabled:opacity-45 disabled:cursor-not-allowed ${
                debugRevealAll
                  ? 'bg-purple-500/25 border-purple-400/70 text-purple-100'
                  : 'bg-purple-500/15 hover:bg-purple-500/25 border-purple-500/40 text-purple-200'
              }`}
            >
              <span>
                {debugRevealAll
                  ? t('settings.npc_info_revealed', '👁️ NPC Info: Revealed')
                  : t('settings.reveal_all_npc_info', '👁️ Reveal All NPC Info')}
              </span>
            </MotionButton>
            <MotionButton
              type="button"
              disabled={debugBusy}
              onClick={() =>
                handleDebugUpdate(
                  {
                    action: 'reset_all',
                    debug_stat_mode: 'off',
                    debug_check_mode: 'off',
                    debug_reveal_all_info: 0,
                  },
                  t('settings.notice_sandbox_reset', 'All sandbox overrides reset!')
                )
              }
              className="py-1 px-2 rounded-lg bg-white/5 hover:bg-white/10 border border-fantasy-border/40 text-gray-200 text-xs font-semibold leading-snug text-center transition-colors disabled:opacity-45 disabled:cursor-not-allowed"
            >
              <span>{t('settings.reset_overrides', '🔄 Reset All Overrides')}</span>
            </MotionButton>
            <MotionButton
              type="button"
              data-testid="desire-room-btn"
              disabled={exitDisabled}
              onClick={() =>
                onAction?.({
                  choice_index: null,
                  intent: 'debug_desire_room',
                  sub_intent: 'desire_room_exit',
                  direct_choice: {
                    label: t('desire_room.exit_action_label', 'Wake Up & Leave Room of Desires'),
                    stat: 'NONE',
                    requirement: 0,
                    intent: 'debug_desire_room',
                    sub_intent: 'desire_room_exit',
                  },
                })
              }
              className="col-span-2 py-1 px-2 rounded-lg border bg-rose-500/25 hover:bg-rose-500/35 border-rose-400/60 text-rose-100 text-xs font-semibold leading-snug text-center transition-colors disabled:opacity-45 disabled:cursor-not-allowed"
            >
              <span>{t('settings.exit_room_of_desires', '🚪 Exit Room of Desires')}</span>
            </MotionButton>
          </>
        )}
      </div>
    </div>
  );

  if (isSheet) {
    return (
      <div className={`flex flex-col min-h-0 border-b border-fantasy-border/25 pb-2 mb-2 ${className}`.trim()} data-testid="debug-sandbox-panel">
        <div className="flex items-center gap-1.5 pb-1.5 text-xs font-semibold uppercase tracking-wider text-gray-100">
          <Terminal size={13} className="text-amber-300 shrink-0" aria-hidden="true" />
          <span>{t('debug_panel.title', 'Debug')}</span>
        </div>
        {body}
      </div>
    );
  }

  const panel = (
    <AcrylicPanel
      variant="panel"
      origin="bottom"
      data-testid="debug-sandbox-panel"
      className={`flex flex-col min-h-0 overflow-hidden ${
        anchoredUp ? 'absolute bottom-0 left-0 right-0 z-10 max-h-[min(68dvh,38rem)]' : ''
      } ${className}`.trim()}
    >
      {header}
      <CollapsibleSection isOpen={!collapsed} className="min-h-0 flex flex-col">
        {body}
      </CollapsibleSection>
    </AcrylicPanel>
  );

  if (anchoredUp) {
    return (
      <div className="relative w-full h-[2.875rem] shrink-0">
        {panel}
      </div>
    );
  }

  return panel;
};

export default DebugSandboxPanel;

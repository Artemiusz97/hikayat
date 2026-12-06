import { useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Activity, HeartPulse, RefreshCw, Skull, Terminal } from 'lucide-react';
import { apiCall } from '../../../api/client';
import { MotionButton } from '../../Common/MotionPrimitives';

const SettingsTelemetryTab = ({
  isOpen,
  user,
  session,
  onSessionUpdated,
  onRefreshCharacter,
  onRefreshCodex,
}) => {
  const { t } = useTranslation();
  const [telemetry, setTelemetry] = useState(null);
  const [debugStatMode, setDebugStatMode] = useState('off');
  const [debugCheckMode, setDebugCheckMode] = useState('off');
  const [debugRevealAll, setDebugRevealAll] = useState(0);
  const [loadingTelemetry, setLoadingTelemetry] = useState(false);
  const [debugNotice, setDebugNotice] = useState(null);
  const debugTimerRef = useRef(null);

  useEffect(() => () => {
    if (debugTimerRef.current) clearTimeout(debugTimerRef.current);
  }, []);

  const loadDiagnostics = useCallback(async () => {
    setLoadingTelemetry(true);
    try {
      if (user?.user_id) {
        const data = await apiCall(`/api/debug/${user.user_id}`);
        setTelemetry(
          data?.telemetry
            ? {
                ...data.telemetry,
                turn_waterfalls: data.telemetry.turn_waterfalls || data.turn_waterfalls || [],
              }
            : null
        );
        setDebugStatMode(data.debug_stat_mode || 'off');
        setDebugCheckMode(data.debug_check_mode || 'off');
        setDebugRevealAll(data.debug_reveal_all_info ? 1 : 0);
      } else {
        const data = await apiCall('/api/settings/debug/telemetry');
        setTelemetry(
          data?.telemetry
            ? {
                ...data.telemetry,
                turn_waterfalls: data.telemetry.turn_waterfalls || data.turn_waterfalls || [],
              }
            : null
        );
      }
    } catch {
      // ignore
    } finally {
      setLoadingTelemetry(false);
    }
  }, [user?.user_id]);

  useEffect(() => {
    if (isOpen) {
      loadDiagnostics();
    }
  }, [isOpen, loadDiagnostics]);

  const handleDebugUpdate = async (payload, label) => {
    if (!user?.user_id) return;
    try {
      const res = await apiCall(`/api/debug/${user.user_id}`, {
        method: 'POST',
        body: JSON.stringify(payload),
      });
      setDebugStatMode(res.debug_stat_mode || 'off');
      setDebugCheckMode(res.debug_check_mode || 'off');
      if (res.debug_reveal_all_info !== undefined) {
        setDebugRevealAll(res.debug_reveal_all_info ? 1 : 0);
      }
      setDebugNotice(label || 'Sandbox updated');
      if (payload.action && onRefreshCharacter) {
        onRefreshCharacter();
      }
      if (res.session && onSessionUpdated) {
        onSessionUpdated(res.session);
      }
      if (
        (payload.debug_reveal_all_info !== undefined || payload.action === 'reset_all') &&
        onRefreshCodex
      ) {
        onRefreshCodex();
      }
      if (debugTimerRef.current) clearTimeout(debugTimerRef.current);
      debugTimerRef.current = setTimeout(() => setDebugNotice(null), 2500);
    } catch {
      // ignore
    }
  };

  const circuitBreakers = Object.entries(telemetry?.circuit_breakers || {});
  const waterfalls = Array.isArray(telemetry?.turn_waterfalls) ? telemetry.turn_waterfalls : [];
  const latestWaterfall = waterfalls.length > 0 ? waterfalls[waterfalls.length - 1] : null;
  const wfNonLlmMs = latestWaterfall
    ? (Number(latestWaterfall.preload_ms) || 0) +
      (Number(latestWaterfall.classify_ms) || 0) +
      (Number(latestWaterfall.mechanics_ms) || 0) +
      (Number(latestWaterfall.prompt_build_ms) || 0)
    : 0;
  const wfTtftMs = latestWaterfall ? Number(latestWaterfall.llm_ttft_ms) || 0 : 0;
  const wfStreamMs = latestWaterfall ? Number(latestWaterfall.llm_stream_ms) || 0 : 0;
  const wfCommitMs = latestWaterfall
    ? (Number(latestWaterfall.post_process_ms) || 0) +
      (Number(latestWaterfall.db_commit_ms) || 0) +
      (Number(latestWaterfall.enrich_ms) || 0) +
      (Number(latestWaterfall.ws_broadcast_ms) || 0)
    : 0;
  const wfSegmentsSum = wfNonLlmMs + wfTtftMs + wfStreamMs + wfCommitMs;
  const wfDenominator = latestWaterfall
    ? Math.max(1, Number(latestWaterfall.total_ms) || 0, wfSegmentsSum)
    : 1;
  const wfSegments = [
    {
      id: 'non_llm',
      label: t('settings.telemetry_waterfall_non_llm', 'DB & Mechanics'),
      ms: wfNonLlmMs,
      barClass: 'bg-cyan-500/80',
      dotClass: 'bg-cyan-400',
    },
    {
      id: 'ttft',
      label: t('settings.telemetry_waterfall_ttft', 'LLM TTFT'),
      ms: wfTtftMs,
      barClass: 'bg-amber-500/80',
      dotClass: 'bg-amber-400',
    },
    {
      id: 'stream',
      label: t('settings.telemetry_waterfall_stream', 'LLM Stream'),
      ms: wfStreamMs,
      barClass: 'bg-emerald-500/80',
      dotClass: 'bg-emerald-400',
    },
    {
      id: 'commit',
      label: t('settings.telemetry_waterfall_commit', 'Commit & Sync'),
      ms: wfCommitMs,
      barClass: 'bg-purple-500/80',
      dotClass: 'bg-purple-400',
    },
  ];

  return (
    <div>
      {/* Live LLM Telemetry & Circuit Breakers */}
      <div className="hk-flat-section space-y-3">
        <div className="flex items-center justify-between">
          <h3 className="text-xs font-bold uppercase tracking-wider text-fantasy-accent flex items-center gap-1.5">
            <Activity size={14} />
            <span>{t('settings.telemetry_title', 'LLM Gateway Telemetry & Circuit Breakers')}</span>
          </h3>
          <button
            type="button"
            onClick={loadDiagnostics}
            disabled={loadingTelemetry}
            className="text-xs text-gray-400 hover:text-fantasy-accent flex items-center gap-1"
          >
            <RefreshCw size={12} className={loadingTelemetry ? 'animate-spin' : ''} />
            <span>{t('settings.refresh', 'Refresh')}</span>
          </button>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-center">
          <div className="bg-gray-500/10 border border-fantasy-border/40 rounded-xl p-2">
            <div className="text-[10px] text-gray-400 uppercase">{t('settings.total_calls', 'Total Calls')}</div>
            <div className="font-mono text-sm font-bold text-gray-100">{telemetry?.total_calls ?? 0}</div>
          </div>
          <div className="bg-emerald-500/10 border border-emerald-500/30 rounded-xl p-2">
            <div className="text-[10px] text-emerald-400 uppercase">{t('settings.succeeded', 'Succeeded')}</div>
            <div className="font-mono text-sm font-bold text-emerald-300">{telemetry?.successful_calls ?? 0}</div>
          </div>
          <div className="bg-red-500/10 border border-red-500/30 rounded-xl p-2">
            <div className="text-[10px] text-red-400 uppercase">{t('settings.failed', 'Failed')}</div>
            <div className="font-mono text-sm font-bold text-red-300">{telemetry?.failed_calls ?? 0}</div>
          </div>
          <div className="bg-amber-500/10 border border-amber-500/30 rounded-xl p-2">
            <div className="text-[10px] text-amber-400 uppercase">{t('settings.failovers', 'Failovers')}</div>
            <div className="font-mono text-sm font-bold text-amber-300">{telemetry?.fallback_activations ?? 0}</div>
          </div>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-center">
          <div className="bg-gray-500/10 border border-fantasy-border/40 rounded-xl p-2">
            <div className="text-[10px] text-gray-400 uppercase">
              {t('settings.telemetry_kv_cache_hit', 'KV-Cache Hit %')}
            </div>
            {telemetry?.cache_reporting === 'reported' ? (
              <div className="font-mono text-sm font-bold text-cyan-300 tabular-nums">
                {Math.round((Number(telemetry?.cache_hit_ratio) || 0) * 100)}%
              </div>
            ) : (
              <span className="inline-block mt-0.5 text-[10px] font-semibold px-1.5 py-0.5 rounded bg-gray-500/20 text-gray-300 border border-fantasy-border/50">
                {t('settings.telemetry_not_reported', 'Not Reported')}
              </span>
            )}
          </div>
          <div className="bg-gray-500/10 border border-fantasy-border/40 rounded-xl p-2">
            <div className="text-[10px] text-gray-400 uppercase">
              {t('settings.telemetry_avg_ttft', 'Avg TTFT')}
            </div>
            <div className="font-mono text-sm font-bold text-gray-100 tabular-nums">
              {(telemetry?.avg_ttft_ms ?? 0) > 0
                ? `${Math.round(Number(telemetry.avg_ttft_ms))}ms`
                : '—'}
            </div>
            {(telemetry?.p95_ttft_ms ?? 0) > 0 && (
              <div className="text-[9px] font-mono text-gray-400 tabular-nums">
                p95 {Math.round(Number(telemetry.p95_ttft_ms))}ms
              </div>
            )}
          </div>
          <div className="bg-gray-500/10 border border-fantasy-border/40 rounded-xl p-2">
            <div className="text-[10px] text-gray-400 uppercase">
              {t('settings.telemetry_tokens_per_sec', 'Tokens/sec')}
            </div>
            <div className="font-mono text-sm font-bold text-gray-100 tabular-nums">
              {(telemetry?.avg_tokens_per_sec ?? 0) > 0
                ? `${Number(telemetry.avg_tokens_per_sec).toFixed(1)} tok/s`
                : '—'}
            </div>
          </div>
          <div className="bg-gray-500/10 border border-fantasy-border/40 rounded-xl p-2">
            <div className="text-[10px] text-gray-400 uppercase">
              {t('settings.telemetry_avg_latency', 'Avg Latency')}
            </div>
            <div className="font-mono text-sm font-bold text-gray-100 tabular-nums">
              {(telemetry?.avg_latency_ms ?? 0) > 0
                ? `${Math.round(Number(telemetry.avg_latency_ms))}ms`
                : '—'}
            </div>
          </div>
        </div>

        {latestWaterfall && (
          <div
            data-testid="turn-latency-waterfall"
            className="space-y-1.5 pt-2 border-t border-fantasy-border/25"
          >
            <div className="flex items-center justify-between text-[10px] uppercase tracking-wider text-gray-400 font-semibold">
              <span>{t('settings.telemetry_waterfall_title', 'Latest Turn Latency Waterfall')}</span>
              <span className="font-mono text-gray-300 tabular-nums">
                {Math.round(Number(latestWaterfall.total_ms) || wfSegmentsSum)}ms
              </span>
            </div>
            <div
              data-testid="turn-latency-waterfall-bar"
              className="h-2.5 w-full rounded-full overflow-hidden bg-fantasy-dark/70 border border-fantasy-border/40 flex"
            >
              {wfSegments.map((seg) =>
                seg.ms > 0 ? (
                  <div
                    key={seg.id}
                    title={`${seg.label}: ${Math.round(seg.ms)}ms`}
                    style={{ width: `${Math.max(2, (seg.ms / wfDenominator) * 100)}%` }}
                    className={`${seg.barClass} h-full transition-all`}
                  />
                ) : null
              )}
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-1.5 text-[10px] text-gray-300">
              {wfSegments.map((seg) => (
                <div
                  key={seg.id}
                  className="flex items-center justify-between gap-1 bg-gray-500/10 rounded-lg px-2 py-1"
                >
                  <span className="flex items-center gap-1.5 min-w-0">
                    <span className={`w-2 h-2 rounded-full shrink-0 ${seg.dotClass}`} />
                    <span className="truncate">{seg.label}</span>
                  </span>
                  <span className="font-mono text-gray-200 tabular-nums shrink-0">
                    {Math.round(seg.ms)}ms
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}

        <div className="space-y-1.5 pt-2">
          <div className="text-[10px] uppercase tracking-wider text-gray-400 font-semibold">
            {t('settings.circuit_breakers', 'Endpoint Circuit Breakers')}
          </div>
          {circuitBreakers.length === 0 ? (
            <div className="text-xs text-emerald-400 font-mono bg-emerald-500/10 border border-emerald-500/30 rounded-xl p-2">
              {t('settings.circuit_all_healthy', '🟢 All LLM endpoints healthy (Circuit CLOSED)')}
            </div>
          ) : (
            circuitBreakers.map(([modelKey, cb]) => (
              <div
                key={modelKey}
                className="flex items-center justify-between gap-2 bg-gray-500/10 border border-fantasy-border/40 rounded-xl px-2.5 py-1.5 text-xs font-mono"
              >
                <span className="text-gray-300 truncate min-w-0">{modelKey}</span>
                {cb.is_open ? (
                  <span className="text-red-300 bg-red-950/70 border border-red-800 px-2 py-0.5 rounded text-[10px] shrink-0">
                    🔴 {t('settings.circuit_open', 'OPEN')} ({cb.cooldown_remaining_s}s)
                  </span>
                ) : (
                  <span className="text-emerald-300 bg-emerald-950/60 border border-emerald-800/60 px-2 py-0.5 rounded text-[10px] shrink-0">
                    🟢 {t('settings.circuit_closed', 'CLOSED')}
                  </span>
                )}
              </div>
            ))
          )}
        </div>
      </div>

      {/* Developer Sandbox Controls */}
      {user?.user_id && (
        <div className="hk-flat-section space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-xs font-bold uppercase tracking-wider text-amber-400 flex items-center gap-1.5">
              <Terminal size={14} />
              <span>{t('settings.sandbox_overrides', 'Developer Sandbox Overrides')}</span>
            </h3>
            {debugNotice && (
              <span className="text-[10px] font-mono text-emerald-400">{debugNotice}</span>
            )}
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-[10px] uppercase tracking-wider text-gray-400 mb-1">
                {t('settings.skill_check_override', 'Skill Check Override')}
              </label>
              <select
                value={debugCheckMode}
                onChange={(e) =>
                  handleDebugUpdate(
                    { debug_check_mode: e.target.value },
                    t('settings.notice_check_updated', 'Skill check mode updated')
                  )
                }
                className="w-full bg-fantasy-dark/70 border border-fantasy-border/60 p-2 rounded-lg text-xs text-gray-100"
              >
                <option value="off">{t('settings.odds_normal', 'Normal (Standard Odds)')}</option>
                <option value="always_success">{t('settings.odds_always_succeed', 'Always Succeed (100%)')}</option>
                <option value="always_fail">{t('settings.odds_always_fail', 'Always Fail (0%)')}</option>
                <option value="always_crit_success">{t('settings.odds_force_crit_success', 'Force Critical Success')}</option>
                <option value="always_crit_fail">{t('settings.odds_force_crit_failure', 'Force Critical Failure')}</option>
              </select>
            </div>

            <div>
              <label className="block text-[10px] uppercase tracking-wider text-gray-400 mb-1">
                {t('settings.stat_override', 'Stat Override')}
              </label>
              <select
                value={debugStatMode}
                onChange={(e) =>
                  handleDebugUpdate(
                    { debug_stat_mode: e.target.value },
                    t('settings.notice_stat_updated', 'Stat mode updated')
                  )
                }
                className="w-full bg-fantasy-dark/70 border border-fantasy-border/60 p-2 rounded-lg text-xs text-gray-100"
              >
                <option value="off">{t('settings.stats_normal', 'Normal Character Stats')}</option>
                <option value="max">{t('settings.stats_god_mode', 'God Mode (All Stats 10)')}</option>
                <option value="min">{t('settings.stats_weakened', 'Weakened (All Stats 1)')}</option>
              </select>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-2 pt-2">
            <MotionButton
              onClick={() =>
                handleDebugUpdate(
                  { action: 'full_heal' },
                  t('settings.notice_full_heal', 'Character fully restored!')
                )
              }
              className="py-1.5 px-3 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-emerald-300 text-xs font-semibold flex items-center justify-center gap-1.5 transition-colors"
            >
              <HeartPulse size={13} />
              <span>{t('settings.full_heal', 'Full Heal HP/MP')}</span>
            </MotionButton>
            <MotionButton
              onClick={() =>
                handleDebugUpdate(
                  { action: 'hp_to_1' },
                  t('settings.notice_hp_to_1', 'HP set to 1!')
                )
              }
              className="py-1.5 px-3 rounded-lg bg-red-500/15 hover:bg-red-500/25 border border-red-500/40 text-red-300 text-xs font-semibold flex items-center justify-center gap-1.5 transition-colors"
            >
              <Skull size={13} />
              <span>{t('settings.set_hp_one', 'Set HP to 1')}</span>
            </MotionButton>
            <MotionButton
              onClick={() =>
                handleDebugUpdate(
                  { debug_reveal_all_info: debugRevealAll ? 0 : 1 },
                  debugRevealAll
                    ? t('settings.notice_npc_locked', 'NPC Info Lock Restored')
                    : t('settings.notice_npc_revealed', 'All NPC Info Revealed!')
                )
              }
              className={`py-1.5 px-3 rounded-lg border text-xs font-semibold flex items-center justify-center gap-1.5 transition-colors ${
                debugRevealAll
                  ? 'bg-purple-500/25 border-purple-500 text-purple-200'
                  : 'bg-purple-500/15 hover:bg-purple-500/25 border-purple-500/40 text-purple-300'
              }`}
            >
              <span>
                {debugRevealAll
                  ? t('settings.npc_info_revealed', '👁️ NPC Info: Revealed')
                  : t('settings.reveal_all_npc_info', '👁️ Reveal All NPC Info')}
              </span>
            </MotionButton>
            <MotionButton
              onClick={() =>
                handleDebugUpdate(
                  { action: 'force_enemy', session_id: session?.id },
                  t('settings.notice_enemy_spawned', 'Dummy enemy spawned!')
                )
              }
              className="py-1.5 px-3 rounded-lg bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/40 text-amber-300 text-xs font-semibold flex items-center justify-center gap-1.5 transition-colors"
            >
              <span>{t('settings.force_enemy', '👹 Force Enemy (Spawn Dummy)')}</span>
            </MotionButton>
            <MotionButton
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
              className="col-span-2 py-1.5 px-3 rounded-lg bg-gray-500/15 hover:bg-gray-500/25 border border-fantasy-border/40 text-gray-200 text-xs font-semibold flex items-center justify-center gap-1.5 transition-colors"
            >
              <span>{t('settings.reset_overrides', '🔄 Reset All Overrides')}</span>
            </MotionButton>
          </div>
        </div>
      )}
    </div>
  );
};

export default SettingsTelemetryTab;

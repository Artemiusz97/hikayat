import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  AlertTriangle,
  ArrowRight,
  Hammer,
  Lock,
  Package,
  Pencil,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Tag,
  X,
} from 'lucide-react';
import { apiCall, createIdempotencyKey } from '../../api/client';
import { formatScenarioCurrency } from '../../utils/currency';
import {
  isMagicEnabledScenario,
  resolveEnchantmentLabel,
  resolveQualityLabel,
} from '../../utils/equipmentLabels';
import { MotionButton } from '../Common/MotionPrimitives';

const DELTA_LABELS = {
  base_dt: 'DT',
  multiplier: 'DMG Mult',
  projectile_damage: 'Projectile Base',
  magic_weapon_mult: 'Magic Mult',
  block_chance: 'Block %',
  social_affinity_bonus: 'Social',
  mp_discount: 'MP Discount',
  armor_penetration: 'AP',
  element: 'Element',
  enchantment_theme: 'Theme',
};

function formatDeltaEntries(deltas, item, scenario, t, magicEnabled) {
  if (!deltas || typeof deltas !== 'object') return [];
  const entries = [];
  for (const [key, rawVal] of Object.entries(deltas)) {
    if (key === 'enchantment_tier' && !magicEnabled) continue;
    if (key === 'is_cursed_relic') {
      if (rawVal === false) {
        entries.push({
          key,
          label: t('workshop.cleanse_curse', 'Cleanse Curse'),
          before: 'Cursed',
          after: 'Cleansed',
        });
      }
      continue;
    }
    if (key === 'quality_tier' && typeof rawVal === 'string' && rawVal.includes('->')) {
      const [oldQ, newQ] = rawVal.split('->').map((s) => s.trim());
      entries.push({
        key,
        label: t('workshop.upgrade_quality', 'Upgrade Quality'),
        before: resolveQualityLabel(t, { ...item, quality_tier: oldQ, quality_name: undefined }, scenario),
        after: resolveQualityLabel(t, { ...item, quality_tier: newQ, quality_name: undefined }, scenario),
      });
      continue;
    }
    if (key === 'enchantment_tier' && typeof rawVal === 'string' && rawVal.includes('->')) {
      const [oldE, newE] = rawVal.split('->').map((s) => s.trim());
      entries.push({
        key,
        label: t('workshop.upgrade_enchantment', 'Upgrade Enchantment'),
        before: resolveEnchantmentLabel(
          t,
          { ...item, enchantment_tier: oldE, enchantment_name: undefined },
          scenario
        ),
        after: resolveEnchantmentLabel(
          t,
          { ...item, enchantment_tier: newE, enchantment_name: undefined },
          scenario
        ),
      });
      continue;
    }
    if (key === 'element' || key === 'enchantment_theme') {
      const themeKey = String(rawVal || '').trim().toLowerCase();
      entries.push({
        key,
        label: DELTA_LABELS[key] || key,
        before: '',
        after: t(`workshop.themes.${themeKey}`, themeKey),
      });
      continue;
    }
    if (typeof rawVal === 'number' && rawVal !== 0) {
      let formatted = rawVal > 0 ? `+${rawVal}` : `${rawVal}`;
      if (key === 'multiplier' || key === 'magic_weapon_mult') {
        formatted = `${rawVal > 0 ? '+' : ''}${rawVal.toFixed(2)}x`;
      } else if (key === 'armor_penetration') {
        const pct = Math.round(rawVal * 100);
        formatted = `${pct > 0 ? '+' : ''}${pct}%`;
      } else if (key === 'block_chance') {
        formatted = `${rawVal > 0 ? '+' : ''}${rawVal}%`;
      }
      entries.push({
        key,
        label: DELTA_LABELS[key] || key.replace(/_/g, ' '),
        before: '',
        after: formatted,
      });
    }
  }
  return entries;
}

const WorkshopPanel = ({
  session,
  user,
  merchantType = '',
  scenarioKey = null,
  gold = 0,
  onWorkshopComplete = null,
  onSessionPatch = null,
}) => {
  const { t } = useTranslation();
  const [workshop, setWorkshop] = useState(null);
  const [loading, setLoading] = useState(false);
  const [filter, setFilter] = useState('all'); // 'all' | 'equipped' | 'backpack'
  const [selectedThemes, setSelectedThemes] = useState({});
  const [renameDrafts, setRenameDrafts] = useState({});
  const [busyKey, setBusyKey] = useState(null);
  const [feedback, setFeedback] = useState(null);
  const seqRef = useRef(0);
  const abortRef = useRef(null);

  const effectiveScenario = scenarioKey || session?.scenario || 'fantasy';

  const loadWorkshop = useCallback(async () => {
    if (!session?.id || !user?.user_id) return;
    const seq = ++seqRef.current;
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setLoading(true);
    try {
      const mParam = merchantType ? `&merchant_type=${encodeURIComponent(merchantType)}` : '';
      const data = await apiCall(
        `/api/merchant/${session.id}/workshop?user_id=${user.user_id}${mParam}`,
        { signal: controller.signal }
      );
      if (seq !== seqRef.current) return;
      setWorkshop(data);
    } catch (err) {
      if (err?.name === 'AbortError' || err?.isUserAbort || seq !== seqRef.current) return;
      setFeedback({
        type: 'error',
        text: err?.message || t('workshop.confirm_failed', 'Workshop upgrade failed.'),
      });
    } finally {
      if (seq === seqRef.current) {
        setLoading(false);
      }
    }
  }, [session?.id, user?.user_id, merchantType, t]);

  useEffect(() => {
    loadWorkshop();
    return () => {
      abortRef.current?.abort();
      seqRef.current += 1;
    };
  }, [loadWorkshop]);

  const magicEnabled =
    workshop?.magic_enabled !== undefined
      ? Boolean(workshop.magic_enabled)
      : isMagicEnabledScenario(effectiveScenario);
  const availableThemes = useMemo(
    () => (Array.isArray(workshop?.available_themes) ? workshop.available_themes : []),
    [workshop?.available_themes]
  );
  const currentGold = workshop?.gold ?? gold ?? 0;

  const visibleItems = useMemo(() => {
    const rawItems = Array.isArray(workshop?.items) ? workshop.items : [];
    const relevant = rawItems.filter(
      (it) => it && (it.eligible || (Array.isArray(it.locked_reasons) && it.locked_reasons.length > 0))
    );
    if (filter === 'equipped') return relevant.filter((it) => Boolean(it.equipped));
    if (filter === 'backpack') return relevant.filter((it) => !it.equipped);
    return relevant;
  }, [workshop?.items, filter]);

  const runAction = async (item, action, extra = {}) => {
    if (busyKey || !session?.id || !user?.user_id || !item?.item_id) return;
    const key = `${item.item_id}:${action}`;
    setBusyKey(key);
    setFeedback(null);
    try {
      const payload = {
        session_id: session.id,
        user_id: user.user_id,
        item_id: item.item_id,
        action,
        ...(workshop?.merchant_type || merchantType
          ? { merchant_type: workshop?.merchant_type || merchantType }
          : {}),
        ...extra,
      };
      const res = await apiCall('/api/merchant/workshop/upgrade', {
        method: 'POST',
        idempotencyKey: createIdempotencyKey(),
        body: JSON.stringify(payload),
      });
      const successText =
        action === 'cleanse_curse'
          ? t('workshop.curse_cleansed', 'Curse cleansed!')
          : t('workshop.success', 'Workshop upgrade applied!');
      setFeedback({ type: 'success', text: successText });
      setWorkshop((prev) =>
        prev
          ? {
              ...prev,
              gold: res?.gold ?? prev.gold,
            }
          : prev
      );
      if (action === 'rename') {
        setRenameDrafts((prev) => {
          const next = { ...prev };
          delete next[item.item_id];
          return next;
        });
      }
      if (res && (res.weather_comfort || res.active_conditions)) {
        onSessionPatch?.(res);
      }
      onWorkshopComplete?.(res);
      await loadWorkshop();
    } catch (err) {
      setFeedback({
        type: 'error',
        text: err?.message || t('workshop.confirm_failed', 'Workshop upgrade failed.'),
      });
    } finally {
      setBusyKey(null);
    }
  };

  const maxQualityCapLabel = workshop?.max_quality
    ? resolveQualityLabel(t, { quality_tier: workshop.max_quality }, effectiveScenario)
    : null;
  const maxEnchantCapLabel =
    magicEnabled && workshop?.max_enchantment && workshop.max_enchantment !== 'none'
      ? resolveEnchantmentLabel(t, { enchantment_tier: workshop.max_enchantment }, effectiveScenario)
      : null;

  return (
    <div data-testid="workshop-panel" className="space-y-3 py-1 min-w-0">
      {/* Header & Venue Caps */}
      <div className="rounded-xl bg-fantasy-panel/75 border border-fantasy-border/50 p-3 space-y-2">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="space-y-0.5 min-w-0">
            <h4 className="font-rpg font-bold text-sm text-fantasy-accent flex items-center gap-1.5 leading-snug">
              <Hammer size={15} className="shrink-0" aria-hidden="true" />
              <span>{t('workshop.title', 'Artisan Workshop')}</span>
            </h4>
            <p className="text-xs text-gray-400 leading-snug">
              {t('workshop.subtitle', 'Refine craftsmanship, attune enchantments, or cleanse curses.')}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            {maxQualityCapLabel && (
              <span className="text-[10px] font-semibold px-2 py-0.5 rounded-md bg-amber-500/15 text-amber-200 border border-amber-500/40 leading-snug">
                {t('workshop.capped', 'Venue Cap')}: {maxQualityCapLabel}
              </span>
            )}
            {maxEnchantCapLabel && (
              <span className="text-[10px] font-semibold px-2 py-0.5 rounded-md bg-violet-500/15 text-violet-200 border border-violet-500/40 leading-snug">
                {t('workshop.capped', 'Venue Cap')}: {maxEnchantCapLabel}
              </span>
            )}
            {Number(workshop?.discount_pct || 0) > 0 && (
              <span className="text-[10px] font-mono px-2 py-0.5 rounded-md bg-emerald-500/15 text-emerald-300 border border-emerald-500/40 flex items-center gap-1 leading-snug">
                <Tag size={10} aria-hidden="true" />
                <span>
                  {t('workshop.discount', 'Discount')}: -{workshop.discount_pct}%
                </span>
              </span>
            )}
          </div>
        </div>

        {!magicEnabled && (
          <p className="text-[11px] text-gray-300 bg-black/35 border border-fantasy-border/40 rounded-lg px-2.5 py-1.5 leading-snug">
            {t('workshop.magic_disabled_note', 'Magical enhancements are disabled in this scenario.')}
          </p>
        )}

        {/* Filter Chips */}
        <div className="flex flex-wrap gap-1.5 pt-0.5">
          {[
            { id: 'all', label: t('workshop.all_eligible', 'All Eligible') },
            { id: 'equipped', label: t('workshop.equipped', 'Equipped') },
            { id: 'backpack', label: t('workshop.backpack', 'Backpack') },
          ].map((chip) => (
            <button
              key={chip.id}
              type="button"
              onClick={() => setFilter(chip.id)}
              aria-pressed={filter === chip.id}
              className={`px-2.5 py-1 rounded-lg text-[11px] font-semibold border leading-snug transition-colors ${
                filter === chip.id
                  ? 'bg-fantasy-accent/20 text-fantasy-accent border-fantasy-accent/50'
                  : 'bg-black/35 text-gray-300 border-fantasy-border/40 hover:text-gray-100 hover:border-fantasy-border'
              }`}
            >
              {chip.label}
            </button>
          ))}
        </div>
      </div>

      {/* Feedback Banner */}
      {feedback && (
        <div
          role={feedback.type === 'error' ? 'alert' : 'status'}
          className={`p-2.5 rounded-xl border text-xs flex items-center justify-between gap-2 ${
            feedback.type === 'error'
              ? 'bg-red-500/15 border-red-500/40 text-red-200'
              : 'bg-emerald-500/15 border-emerald-500/40 text-emerald-200'
          }`}
        >
          <span className="leading-snug">{feedback.text}</span>
          <button
            type="button"
            onClick={() => setFeedback(null)}
            aria-label={t('common.close', 'Close')}
            className="text-gray-400 hover:text-white shrink-0"
          >
            <X size={13} aria-hidden="true" />
          </button>
        </div>
      )}

      {/* Body */}
      {loading && !workshop ? (
        <div className="text-center py-10 text-gray-400 text-xs animate-pulse">
          {t('merchant.appraising', 'Appraising merchant stock...')}
        </div>
      ) : visibleItems.length === 0 ? (
        <div className="text-center py-10 text-gray-400 rounded-xl border border-fantasy-border/35 bg-fantasy-panel/40">
          <Package size={24} className="mx-auto mb-1.5 opacity-40" aria-hidden="true" />
          <p className="text-xs leading-snug">
            {t('workshop.empty', 'No eligible equipment in your inventory.')}
          </p>
        </div>
      ) : (
        <div className="space-y-2.5">
          {visibleItems.map((item) => {
            const actions = item.actions || {};
            const qAct = actions.upgrade_quality || null;
            const eAct = actions.upgrade_enchantment || null;
            const rAct = actions.reattune || null;
            const cAct = actions.cleanse_curse || null;
            const canShowEnchant = magicEnabled && Boolean(eAct?.available);
            const canShowReattune = magicEnabled && Boolean(rAct?.available);
            const canShowCleanse = magicEnabled && (Boolean(item.is_cursed) || Boolean(cAct?.available));
            const showThemePicker =
              magicEnabled &&
              availableThemes.length > 0 &&
              (canShowEnchant || canShowReattune);
            const selectedTheme = selectedThemes[item.item_id] ?? availableThemes[0] ?? '';

            const qLabel = resolveQualityLabel(t, item, effectiveScenario);
            const eLabel =
              magicEnabled && item.enchantment_tier
                ? resolveEnchantmentLabel(t, item, effectiveScenario)
                : null;

            const combinedPreview =
              qAct?.available && qAct?.preview_deltas && Object.keys(qAct.preview_deltas).length > 0
                ? qAct.preview_deltas
                : item.preview_deltas && Object.keys(item.preview_deltas).length > 0
                  ? item.preview_deltas
                  : eAct?.available
                    ? eAct.preview_deltas
                    : {};
            const deltaRows = formatDeltaEntries(
              combinedPreview,
              item,
              effectiveScenario,
              t,
              magicEnabled
            );

            const renameDraft = renameDrafts[item.item_id] ?? '';
            const lockedReasons = Array.isArray(item.locked_reasons) ? item.locked_reasons : [];
            const isBusy = Boolean(busyKey);

            return (
              <div
                key={item.item_id}
                data-testid={`workshop-item-${item.item_id}`}
                className="rounded-xl bg-fantasy-panel/70 border border-fantasy-border/50 p-3 space-y-2.5 min-w-0"
              >
                {/* Item header */}
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span
                        className="font-semibold text-sm text-gray-100 leading-snug break-words"
                        title={item.name}
                      >
                        {item.name}
                      </span>
                      <span className="text-[10px] px-1.5 py-0.5 rounded-md bg-black/40 text-gray-300 border border-fantasy-border/40 font-mono leading-snug">
                        {item.slot || item.item_type}
                      </span>
                      <span className="text-[10px] px-1.5 py-0.5 rounded-md bg-gray-500/15 text-gray-300 border border-fantasy-border/40 font-semibold leading-snug">
                        {item.equipped
                          ? t('workshop.equipped', 'Equipped')
                          : t('workshop.backpack', 'Backpack')}
                      </span>
                    </div>

                    <div className="flex flex-wrap items-center gap-1">
                      <span className="text-[10px] px-2 py-0.5 rounded-md bg-amber-500/15 text-amber-200 border border-amber-500/40 font-semibold leading-snug">
                        {qLabel}
                      </span>
                      {eLabel && (
                        <span className="text-[10px] px-2 py-0.5 rounded-md bg-violet-500/15 text-violet-200 border border-violet-500/40 font-semibold leading-snug">
                          {eLabel}
                        </span>
                      )}
                      {item.is_folklore_relic && (
                        <span className="text-[10px] px-2 py-0.5 rounded-md bg-sky-500/15 text-sky-200 border border-sky-400/40 font-semibold leading-snug">
                          {t('workshop.locked', 'Locked')}
                        </span>
                      )}
                      {magicEnabled && item.is_cursed && (
                        <span className="inline-flex items-center gap-1 text-[10px] px-2 py-0.5 rounded-md bg-red-500/15 text-red-200 border border-red-500/40 font-semibold leading-snug">
                          <AlertTriangle size={10} aria-hidden="true" />
                          <span>{t('workshop.cleanse_curse', 'Cleanse Curse')}</span>
                        </span>
                      )}
                    </div>
                  </div>
                </div>

                {/* Locked reasons */}
                {lockedReasons.length > 0 && (
                  <div className="space-y-1">
                    {lockedReasons.map((reason, idx) => (
                      <div
                        key={idx}
                        className="flex items-start gap-1.5 text-[11px] text-amber-200/90 bg-amber-950/35 border border-amber-700/40 rounded-lg px-2 py-1 leading-snug"
                      >
                        <Lock size={11} className="shrink-0 mt-0.5" aria-hidden="true" />
                        <span>{reason}</span>
                      </div>
                    ))}
                  </div>
                )}

                {/* Before -> After preview */}
                {deltaRows.length > 0 && (
                  <div className="rounded-lg bg-black/35 border border-fantasy-border/40 p-2 space-y-1">
                    <div className="flex flex-wrap items-center gap-1.5 text-[10px] uppercase tracking-wider font-bold text-gray-400 leading-snug">
                      <span>{t('workshop.before', 'Before')}</span>
                      <ArrowRight size={10} aria-hidden="true" />
                      <span className="text-emerald-300">{t('workshop.after', 'After')}</span>
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {deltaRows.map((row) => (
                        <span
                          key={row.key}
                          className="inline-flex flex-wrap items-center gap-1 text-[11px] font-mono px-2 py-0.5 rounded bg-emerald-950/40 text-emerald-200 border border-emerald-700/45 leading-snug"
                        >
                          <span className="text-gray-300">{row.label}:</span>
                          {row.before ? (
                            <>
                              <span className="text-gray-400">{row.before}</span>
                              <ArrowRight size={10} aria-hidden="true" />
                              <span className="font-bold text-emerald-300">{row.after}</span>
                            </>
                          ) : (
                            <span className="font-bold text-emerald-300">{row.after}</span>
                          )}
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                {/* Theme / Element selector (magic-enabled only) */}
                {showThemePicker && (
                  <div className="flex flex-wrap items-center gap-2">
                    <label
                      htmlFor={`workshop-theme-${item.item_id}`}
                      className="text-[11px] font-semibold text-gray-300 leading-snug"
                    >
                      {t('workshop.upgrade_enchantment', 'Upgrade Enchantment')}:
                    </label>
                    <select
                      id={`workshop-theme-${item.item_id}`}
                      value={selectedTheme}
                      onChange={(e) =>
                        setSelectedThemes((prev) => ({
                          ...prev,
                          [item.item_id]: e.target.value,
                        }))
                      }
                      className="bg-black/60 border border-fantasy-border/60 rounded-lg px-2 py-1 text-xs text-gray-100 focus:border-fantasy-accent focus:outline-none"
                    >
                      {availableThemes.map((th) => (
                        <option key={th} value={th}>
                          {t(`workshop.themes.${th}`, th)}
                        </option>
                      ))}
                    </select>
                  </div>
                )}

                {/* Action buttons */}
                <div className="flex flex-wrap items-center gap-2">
                  {qAct && qAct.available && (
                    <MotionButton
                      disabled={isBusy || currentGold < Number(qAct.cost || 0)}
                      onClick={() => runAction(item, 'upgrade_quality')}
                      className="px-2.5 py-1.5 rounded-lg bg-amber-500/20 hover:bg-amber-500/30 text-amber-200 border border-amber-500/50 text-xs font-bold flex items-center gap-1.5 leading-snug disabled:opacity-40 transition-colors"
                    >
                      <Hammer size={12} aria-hidden="true" />
                      <span>
                        {t('workshop.upgrade_quality', 'Upgrade Quality')} (
                        {formatScenarioCurrency(qAct.cost || 0, effectiveScenario)})
                      </span>
                    </MotionButton>
                  )}

                  {canShowEnchant && (
                    <MotionButton
                      disabled={isBusy || currentGold < Number(eAct.cost || 0)}
                      onClick={() =>
                        runAction(
                          item,
                          'upgrade_enchantment',
                          selectedTheme ? { theme: selectedTheme } : {}
                        )
                      }
                      className="px-2.5 py-1.5 rounded-lg bg-violet-500/20 hover:bg-violet-500/30 text-violet-200 border border-violet-500/50 text-xs font-bold flex items-center gap-1.5 leading-snug disabled:opacity-40 transition-colors"
                    >
                      <Sparkles size={12} aria-hidden="true" />
                      <span>
                        {t('workshop.upgrade_enchantment', 'Upgrade Enchantment')} (
                        {formatScenarioCurrency(eAct.cost || 0, effectiveScenario)})
                      </span>
                    </MotionButton>
                  )}

                  {canShowReattune && (
                    <MotionButton
                      disabled={isBusy || currentGold < Number(rAct.cost || 0)}
                      onClick={() =>
                        runAction(
                          item,
                          'reattune',
                          selectedTheme ? { theme: selectedTheme } : {}
                        )
                      }
                      className="px-2.5 py-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 text-cyan-200 border border-cyan-500/45 text-xs font-bold flex items-center gap-1.5 leading-snug disabled:opacity-40 transition-colors"
                    >
                      <RefreshCw size={12} aria-hidden="true" />
                      <span>
                        {t('workshop.reattune', 'Re-Attune')} (
                        {formatScenarioCurrency(rAct.cost || 0, effectiveScenario)})
                      </span>
                    </MotionButton>
                  )}

                  {canShowCleanse && cAct?.available && (
                    <MotionButton
                      disabled={isBusy || currentGold < Number(cAct.cost || 0)}
                      onClick={() => runAction(item, 'cleanse_curse')}
                      className="px-2.5 py-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 text-emerald-200 border border-emerald-500/45 text-xs font-bold flex items-center gap-1.5 leading-snug disabled:opacity-40 transition-colors"
                    >
                      <ShieldCheck size={12} aria-hidden="true" />
                      <span>
                        {t('workshop.cleanse_curse', 'Cleanse Curse')} (
                        {formatScenarioCurrency(cAct.cost || 0, effectiveScenario)})
                      </span>
                    </MotionButton>
                  )}

                  {qAct && !qAct.available && !qAct.target_quality_tier && (
                    <span className="text-[10px] font-semibold px-2 py-0.5 rounded bg-black/40 border border-fantasy-border/40 text-gray-400 leading-snug">
                      {t('workshop.max_reached', 'Max Reached')}
                    </span>
                  )}
                </div>

                {/* Optional Rename (Q4 Masterwork or E3 Mythic only) */}
                {item.can_rename && (
                  <div className="pt-2 border-t border-fantasy-border/35 flex flex-wrap items-center gap-2">
                    <input
                      type="text"
                      value={renameDraft}
                      maxLength={80}
                      onChange={(e) =>
                        setRenameDrafts((prev) => ({
                          ...prev,
                          [item.item_id]: e.target.value,
                        }))
                      }
                      placeholder={t('workshop.rename_placeholder', 'Enter custom name...')}
                      aria-label={t('workshop.rename', 'Rename')}
                      className="flex-1 min-w-[10rem] bg-black/60 border border-fantasy-border/60 rounded-lg px-2.5 py-1 text-xs text-gray-100 placeholder:text-gray-500 focus:border-fantasy-accent focus:outline-none"
                    />
                    <MotionButton
                      disabled={isBusy || !renameDraft.trim()}
                      onClick={() =>
                        runAction(item, 'rename', { custom_name: renameDraft.trim() })
                      }
                      className="px-2.5 py-1 rounded-lg bg-fantasy-accent/20 hover:bg-fantasy-accent/30 text-fantasy-accent border border-fantasy-accent/50 text-xs font-bold flex items-center gap-1 leading-snug disabled:opacity-40 transition-colors"
                    >
                      <Pencil size={11} aria-hidden="true" />
                      <span>{t('workshop.rename_save', 'Save Name')}</span>
                    </MotionButton>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};

export default WorkshopPanel;

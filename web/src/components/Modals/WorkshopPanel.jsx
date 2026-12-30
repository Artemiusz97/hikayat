import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  AlertTriangle,
  ArrowRight,
  Hammer,
  Lock,
  Package,
  Pencil,
  ShieldCheck,
  Sparkles,
  Tag,
  Trash2,
  Wrench,
  X,
} from 'lucide-react';
import { apiCall, createIdempotencyKey } from '../../api/client';
import { formatScenarioCurrency } from '../../utils/currency';
import {
  INT_PCT_STAT_KEYS,
  RATIO_PCT_STAT_KEYS,
  formatModDeltaSummary,
  formatSignaturePassiveSummary,
  formatStatKeyHumanLabel,
  isMagicEnabledScenario,
  resolveElementLabel,
  resolveEnchantmentLabel,
  resolveModLabel,
  resolveMountGroupLabel,
  resolveQualityLabel,
} from '../../utils/equipmentLabels';
import { MotionButton } from '../Common/MotionPrimitives';
import WorkshopEnchantSection from './workshop/WorkshopEnchantSection';
import WorkshopReforgePanel from './workshop/WorkshopReforgePanel';
import WorkshopSpellcraftSection from './workshop/WorkshopSpellcraftSection';
import {
  formatAffixChip,
  formatWarningMessage,
  resolveLiveActionFeeAndWarnings,
} from './workshop/workshopUtils';

const DELTA_LABELS = {
  base_dt: 'Physical DT',
  base_magic_dt: 'Magic DT',
  multiplier: 'DMG Mult',
  projectile_damage: 'Projectile Base',
  magic_weapon_mult: 'Magic Mult',
  block_chance: 'Block %',
  social_affinity_bonus: 'Social',
  mp_discount: 'MP Discount',
  armor_penetration: 'Armor Penetration',
  element: 'Element',
  enchantment_theme: 'Theme',
};

function formatDeltaEntries(deltas, item, scenario, t, magicEnabled) {
  if (!deltas || typeof deltas !== 'object') return [];
  const entries = [];
  for (const [key, rawVal] of Object.entries(deltas)) {
    const keyLow = String(key || '').trim().toLowerCase();
    if (keyLow === 'enchantment_tier' && !magicEnabled) continue;
    if (keyLow === 'is_cursed_relic') {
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
    if (keyLow === 'is_purified_relic') {
      if (rawVal === true) {
        entries.push({
          key,
          label: '',
          before: '',
          after: t('equipment.purified_relic', 'Purified Relic'),
        });
      }
      continue;
    }
    if (keyLow === 'quality_tier' && typeof rawVal === 'string' && rawVal.includes('->')) {
      const [oldQ, newQ] = rawVal.split('->').map((s) => s.trim());
      entries.push({
        key,
        label: t('workshop.upgrade_quality', 'Upgrade Quality'),
        before: resolveQualityLabel(t, { ...item, quality_tier: oldQ, quality_name: undefined }, scenario),
        after: resolveQualityLabel(t, { ...item, quality_tier: newQ, quality_name: undefined }, scenario),
      });
      continue;
    }
    if (keyLow === 'enchantment_tier' && typeof rawVal === 'string' && rawVal.includes('->')) {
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
    if (keyLow === 'element' || keyLow === 'enchantment_theme') {
      entries.push({
        key,
        label: DELTA_LABELS[keyLow] || formatStatKeyHumanLabel(keyLow, t, scenario),
        before: '',
        after: resolveElementLabel(t, rawVal, scenario),
      });
      continue;
    }
    if (keyLow.endsWith('_convert') && typeof rawVal === 'number' && rawVal !== 0) {
      const elem = keyLow.slice(0, -'_convert'.length);
      const pct = Math.abs(rawVal) <= 1 ? Math.round(rawVal * 100) : Math.round(rawVal);
      entries.push({
        key,
        label: resolveElementLabel(t, elem, scenario),
        before: '',
        after: `${pct}%`,
      });
      continue;
    }
    if (typeof rawVal === 'number' && rawVal !== 0) {
      let formatted = rawVal > 0 ? `+${rawVal}` : `${rawVal}`;
      if (keyLow === 'multiplier' || keyLow === 'magic_weapon_mult') {
        formatted = `${rawVal > 0 ? '+' : ''}${rawVal.toFixed(2)}x`;
      } else if (RATIO_PCT_STAT_KEYS.has(keyLow)) {
        const pct = Math.abs(rawVal) <= 1 ? Math.round(rawVal * 100) : Math.round(rawVal);
        formatted = `${pct > 0 ? '+' : ''}${pct}%`;
      } else if (
        INT_PCT_STAT_KEYS.has(keyLow) ||
        keyLow.endsWith('_ward') ||
        keyLow.endsWith('_res')
      ) {
        formatted = `${rawVal > 0 ? '+' : ''}${rawVal}%`;
      } else if (keyLow === 'status_duration') {
        formatted = `${rawVal > 0 ? '+' : ''}${rawVal}t`;
      }
      entries.push({
        key,
        label: DELTA_LABELS[keyLow] || formatStatKeyHumanLabel(keyLow, t, scenario),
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
  vendorKey = '',
  merchantType = '',
  scenarioKey = null,
  gold = 0,
  onWorkshopComplete = null,
  onSessionPatch = null,
}) => {
  const { t } = useTranslation();
  const [workshop, setWorkshop] = useState(null);
  const [workshopTab, setWorkshopTab] = useState('gear'); // 'gear' | 'spellcraft'
  const [loading, setLoading] = useState(false);
  const [filter, setFilter] = useState('all'); // 'all' | 'equipped' | 'backpack'
  const [selectedThemes, setSelectedThemes] = useState({});
  const [selectedAffixChoices, setSelectedAffixChoices] = useState({});
  const [selectedCurrentPassives, setSelectedCurrentPassives] = useState({});
  const [selectedReattunePassives, setSelectedReattunePassives] = useState({});
  const [renameDrafts, setRenameDrafts] = useState({});
  const [busyKey, setBusyKey] = useState(null);
  const [feedback, setFeedback] = useState(null);
  const seqRef = useRef(0);
  const abortRef = useRef(null);

  const effectiveScenario = scenarioKey || session?.scenario || 'fantasy';

  const loadWorkshop = useCallback(async (previewOverride = null) => {
    if (!session?.id || !user?.user_id) return;
    const seq = ++seqRef.current;
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setLoading(true);
    try {
      const params = new URLSearchParams({ user_id: String(user.user_id) });
      if (vendorKey) params.set('vendor_key', vendorKey);
      if (merchantType) params.set('merchant_type', merchantType);
      if (previewOverride?.preview_theme) {
        params.set('preview_theme', previewOverride.preview_theme);
      }
      if (previewOverride?.preview_item_id) {
        params.set('preview_item_id', String(previewOverride.preview_item_id));
      }
      if (previewOverride?.preview_affix_key) {
        params.set('preview_affix_key', previewOverride.preview_affix_key);
      }
      if (previewOverride?.spell_action) {
        params.set('spell_action', previewOverride.spell_action);
      }
      if (previewOverride?.spell_id) {
        params.set('spell_id', previewOverride.spell_id);
      }
      if (previewOverride?.spell_tier !== undefined && previewOverride?.spell_tier !== null) {
        params.set('spell_tier', String(previewOverride.spell_tier));
      }
      if (previewOverride?.spell_art) {
        params.set('spell_art', previewOverride.spell_art);
      }
      if (previewOverride?.spell_element) {
        params.set('spell_element', previewOverride.spell_element);
      }
      const data = await apiCall(
        `/api/merchant/${session.id}/workshop?${params.toString()}`,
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
  }, [session?.id, user?.user_id, vendorKey, merchantType, t]);

  useEffect(() => {
    loadWorkshop();
    return () => {
      abortRef.current?.abort();
      seqRef.current += 1;
    };
  }, [loadWorkshop]);

  const spellcraftEnabled = Boolean(
    workshop?.capabilities?.spellcraft_enabled ??
      workshop?.spellcraft?.capabilities?.spellcraft_enabled
  );

  useEffect(() => {
    if (!spellcraftEnabled && workshopTab === 'spellcraft') {
      setWorkshopTab('gear');
    }
  }, [spellcraftEnabled, workshopTab]);

  const effectiveWorkshopTab = spellcraftEnabled ? workshopTab : 'gear';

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
        vendor_key: vendorKey || undefined,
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
          : action === 'install_mod'
            ? t('workshop.mod_installed', 'Mod installed!')
            : action === 'remove_mod'
              ? t('workshop.mod_removed', 'Mod removed!')
              : action === 'reforge_affix'
                ? t('workshop.affix_reforged', 'Affix reforged!')
                : action === 'switch_passive'
                  ? t('workshop.passive_switched', 'Signature passive switched!')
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

        {/* Gear | Spellcraft Tabs */}
        {spellcraftEnabled && (
          <div
            role="tablist"
            aria-label={t('workshop.title', 'Artisan Workshop')}
            className="flex flex-wrap items-center gap-1.5 pt-0.5"
          >
            <button
              type="button"
              role="tab"
              aria-selected={effectiveWorkshopTab === 'gear'}
              onClick={() => setWorkshopTab('gear')}
              className={`px-3 py-1 rounded-lg text-xs font-bold border leading-snug transition-colors ${
                effectiveWorkshopTab === 'gear'
                  ? 'bg-fantasy-accent/25 text-fantasy-accent border-fantasy-accent/60'
                  : 'bg-black/35 text-gray-300 border-fantasy-border/40 hover:text-white'
              }`}
            >
              {t('workshop.tab_gear', 'Gear')}
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={effectiveWorkshopTab === 'spellcraft'}
              onClick={() => setWorkshopTab('spellcraft')}
              className={`px-3 py-1 rounded-lg text-xs font-bold border leading-snug transition-colors ${
                effectiveWorkshopTab === 'spellcraft'
                  ? 'bg-violet-500/25 text-violet-100 border-violet-400/70'
                  : 'bg-black/35 text-gray-300 border-fantasy-border/40 hover:text-white'
              }`}
            >
              {t('workshop.tab_spellcraft', 'Spellcraft')}
            </button>
          </div>
        )}

        {/* Filter Chips */}
        {effectiveWorkshopTab === 'gear' && (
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
        )}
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
      ) : effectiveWorkshopTab === 'spellcraft' ? (
        <WorkshopSpellcraftSection
          session={session}
          user={user}
          vendorKey={vendorKey}
          merchantType={workshop?.merchant_type || merchantType}
          scenarioKey={effectiveScenario}
          currentGold={currentGold}
          isBusy={Boolean(busyKey)}
          setBusyKey={setBusyKey}
          workshop={workshop}
          onRefreshPreview={(previewOpts) => loadWorkshop(previewOpts)}
          onSpellcraftComplete={async (res, previewOpts) => {
            setWorkshop((prev) =>
              prev
                ? {
                    ...prev,
                    gold: res?.gold ?? prev.gold,
                    ...(res?.spellcraft ? { spellcraft: res.spellcraft } : {}),
                  }
                : prev
            );
            onWorkshopComplete?.(res);
            await loadWorkshop(previewOpts);
          }}
          onFeedback={setFeedback}
        />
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
            const spAct = actions.switch_passive || null;
            const cAct = actions.cleanse_curse || null;
            const canShowEnchant = magicEnabled && Boolean(eAct?.available);
            const canShowReattune = magicEnabled && Boolean(rAct?.available);
            const canShowSwitchPassive = magicEnabled && Boolean(spAct?.available);
            const canShowCleanse = magicEnabled && (Boolean(item.is_cursed) || Boolean(cAct?.available));
            const inferredItemTheme = String(
              item.enchantment_theme ||
                item.element ||
                item.signature_passive?.theme ||
                item.signature_passive?.element ||
                ''
            )
              .trim()
              .toLowerCase();
            const defaultItemTheme =
              inferredItemTheme && availableThemes.includes(inferredItemTheme)
                ? inferredItemTheme
                : availableThemes[0] ?? '';
            const selectedTheme = selectedThemes[item.item_id] ?? defaultItemTheme;

            const affixChoices = Array.isArray(item.affix_choices) ? item.affix_choices : [];
            const rawSelectedAffix = selectedAffixChoices[item.item_id];
            const selectedAffixObj =
              affixChoices.find((c) => String(c.key || '') === rawSelectedAffix) ||
              affixChoices[0] ||
              null;
            const selectedAffixKey = selectedAffixObj ? String(selectedAffixObj.key || '') : '';
            const liveEnchant = resolveLiveActionFeeAndWarnings(
              eAct,
              selectedAffixObj,
              item,
              workshop?.discount_pct || 0
            );

            const passiveChoicesByTheme =
              item.passive_choices_by_theme && typeof item.passive_choices_by_theme === 'object'
                ? item.passive_choices_by_theme
                : {};
            const currentPassiveChoices = Array.isArray(item.passive_choices) ? item.passive_choices : [];
            const reattunePassiveChoices =
              selectedTheme && Array.isArray(passiveChoicesByTheme[selectedTheme])
                ? passiveChoicesByTheme[selectedTheme]
                : currentPassiveChoices;
            const rawCurrentPassive = selectedCurrentPassives[item.item_id];
            const selectedCurrentPassiveId = currentPassiveChoices.some(
              (b) => String(b.id || '') === rawCurrentPassive
            )
              ? rawCurrentPassive
              : String(currentPassiveChoices[0]?.id || '');
            const rawReattunePassive = selectedReattunePassives[item.item_id];
            const selectedReattunePassiveId = reattunePassiveChoices.some(
              (b) => String(b.id || '') === rawReattunePassive
            )
              ? rawReattunePassive
              : String(reattunePassiveChoices[0]?.id || '');

            const qLabel = resolveQualityLabel(t, item, effectiveScenario);
            const eLabel =
              magicEnabled && item.enchantment_tier
                ? resolveEnchantmentLabel(t, item, effectiveScenario)
                : null;

            const buildActionPreview = (
              actionKey,
              title,
              actObj,
              { isEnchant = false, isReattune = false, liveOverrides = null } = {}
            ) => {
              if (!actObj || !actObj.available) return null;
              const up =
                actObj.upgrade_preview && typeof actObj.upgrade_preview === 'object'
                  ? actObj.upgrade_preview
                  : {};
              const rawDeltas =
                up.stat_deltas && Object.keys(up.stat_deltas).length > 0
                  ? up.stat_deltas
                  : actObj.preview_deltas && typeof actObj.preview_deltas === 'object'
                    ? actObj.preview_deltas
                    : {};
              const deltaRows = formatDeltaEntries(
                rawDeltas,
                item,
                effectiveScenario,
                t,
                magicEnabled
              );
              const addedAffixes = Array.isArray(up.added_affixes) ? up.added_affixes : [];
              const removedAffixes = Array.isArray(up.removed_affixes) ? up.removed_affixes : [];
              const sigPreview = up.signature_passive_preview || null;
              const modsToStrip = liveOverrides
                ? liveOverrides.modsToStrip
                : isEnchant || isReattune
                  ? (Array.isArray(actObj.mods_to_strip) && actObj.mods_to_strip.length > 0
                      ? actObj.mods_to_strip
                      : Array.isArray(up.mods_to_strip)
                        ? up.mods_to_strip
                        : [])
                  : [];
              const modRefundCredit = liveOverrides
                ? liveOverrides.modRefundCredit
                : isEnchant || isReattune
                  ? Number(actObj.mod_refund_credit ?? up.mod_refund_credit ?? 0)
                  : 0;
              const warnings = liveOverrides
                ? liveOverrides.warnings
                : Array.from(
                    new Set([
                      ...(Array.isArray(actObj.warnings) ? actObj.warnings : []),
                      ...(Array.isArray(up.warnings) ? up.warnings : []),
                    ])
                  );
              if (
                deltaRows.length === 0 &&
                addedAffixes.length === 0 &&
                removedAffixes.length === 0 &&
                !sigPreview &&
                warnings.length === 0
              ) {
                return null;
              }
              return {
                key: actionKey,
                title,
                isReattune,
                deltaRows,
                addedAffixes,
                removedAffixes,
                sigPreview,
                modsToStrip,
                modRefundCredit,
                warnings,
              };
            };

            const actionPreviewSections = [
              buildActionPreview(
                'upgrade_quality',
                t('workshop.actions.upgrade_quality', 'Upgrade Quality'),
                qAct
              ),
              canShowEnchant
                ? buildActionPreview(
                    'upgrade_enchantment',
                    t('workshop.actions.upgrade_enchantment', 'Upgrade Enchantment'),
                    eAct,
                    { isEnchant: true, liveOverrides: liveEnchant }
                  )
                : null,
              canShowReattune
                ? buildActionPreview(
                    'reattune',
                    t('workshop.actions.reattune', 'Re-Attune'),
                    rAct,
                    { isReattune: true }
                  )
                : null,
              canShowCleanse && cAct?.available
                ? buildActionPreview(
                    'cleanse_curse',
                    t('workshop.actions.cleanse_curse', 'Cleanse Curse'),
                    cAct
                  )
                : null,
            ].filter(Boolean);

            const modSlots =
              item.mod_slots && typeof item.mod_slots === 'object'
                ? {
                    used: Number(item.mod_slots.used || 0),
                    max: Number(item.mod_slots.max || 0),
                    eligible: Boolean(item.mod_slots.eligible),
                    installed: Array.isArray(item.mod_slots.installed)
                      ? item.mod_slots.installed
                      : [],
                  }
                : { used: 0, max: 0, eligible: false, installed: [] };
            const availableMods = Array.isArray(item.available_mods) ? item.available_mods : [];
            const showModsSection =
              (modSlots.eligible && modSlots.max > 0) ||
              modSlots.installed.length > 0 ||
              availableMods.length > 0;
            const groupedAvailableMods = availableMods.reduce((acc, mod) => {
              const grp = String(mod?.mount_group || 'system');
              if (!acc[grp]) acc[grp] = [];
              acc[grp].push(mod);
              return acc;
            }, {});
            const venueModsEnabled = workshop?.capabilities?.mods_enabled !== false;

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
                      {((modSlots.eligible && modSlots.max > 0) || modSlots.used > 0) && (
                        <span className="text-[10px] px-2 py-0.5 rounded-md bg-cyan-950/70 text-cyan-200 border border-cyan-700/55 font-semibold leading-snug">
                          {t('equipment.mod_slots', {
                            used: modSlots.used,
                            max: modSlots.max,
                            defaultValue: `Mods ${modSlots.used}/${modSlots.max}`,
                          })}
                        </span>
                      )}
                      {item.is_folklore_relic && (
                        <span className="text-[10px] px-2 py-0.5 rounded-md bg-sky-500/15 text-sky-200 border border-sky-400/40 font-semibold leading-snug">
                          {t('workshop.locked', 'Locked')}
                        </span>
                      )}
                      {item.is_purified_relic && (
                        <span className="inline-flex items-center gap-1 text-[10px] px-2 py-0.5 rounded-md bg-emerald-500/15 text-emerald-200 border border-emerald-500/40 font-semibold leading-snug">
                          <ShieldCheck size={10} aria-hidden="true" />
                          <span>{t('equipment.purified_relic', 'Purified Relic')}</span>
                        </span>
                      )}
                      {magicEnabled && item.is_cursed && (
                        <span className="inline-flex items-center gap-1 text-[10px] px-2 py-0.5 rounded-md bg-red-500/15 text-red-200 border border-red-500/40 font-semibold leading-snug">
                          <AlertTriangle size={10} aria-hidden="true" />
                          <span>
                            {item.cursed_drawback?.label ||
                              t('workshop.cleanse_curse', 'Cleanse Curse')}
                          </span>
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

                {/* Per-action Before -> After previews */}
                {actionPreviewSections.length > 0 && (
                  <div className="rounded-lg bg-black/35 border border-fantasy-border/40 p-2 space-y-2">
                    {actionPreviewSections.some((sec) => sec.deltaRows.length > 0) && (
                      <div className="flex flex-wrap items-center gap-1.5 text-[10px] uppercase tracking-wider font-bold text-gray-400 leading-snug">
                        <span>{t('workshop.before', 'Before')}</span>
                        <ArrowRight size={10} aria-hidden="true" />
                        <span className="text-emerald-300">{t('workshop.after', 'After')}</span>
                      </div>
                    )}
                    {actionPreviewSections.map((sec) => (
                      <div
                        key={sec.key}
                        data-testid={`workshop-preview-${sec.key}`}
                        className="rounded-md bg-black/30 border border-fantasy-border/35 p-2 space-y-1.5"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-1.5">
                          <span className="text-[10.5px] font-bold uppercase tracking-wider text-fantasy-accent leading-snug">
                            {sec.title}
                          </span>
                        </div>

                        {sec.deltaRows.length > 0 && (
                          <div className="flex flex-wrap gap-1.5">
                            {sec.deltaRows.map((row) => (
                              <span
                                key={`${sec.key}-${row.key}`}
                                className="inline-flex flex-wrap items-center gap-1 text-[11px] font-mono px-2 py-0.5 rounded bg-emerald-950/40 text-emerald-200 border border-emerald-700/45 leading-snug"
                              >
                                {row.label && <span className="text-gray-300">{row.label}:</span>}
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
                        )}

                        {sec.addedAffixes.length > 0 && (
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="text-[10px] font-bold uppercase tracking-wider text-emerald-300 leading-snug">
                              {t('workshop.added_affixes', 'Added Affixes')}:
                            </span>
                            {sec.addedAffixes.map((aff, idx) => (
                              <span
                                key={`${sec.key}-add-aff-${idx}`}
                                className="text-[10.5px] font-semibold px-2 py-0.5 rounded bg-emerald-950/55 text-emerald-200 border border-emerald-700/50 leading-snug"
                              >
                                {formatAffixChip(aff, t, effectiveScenario)}
                              </span>
                            ))}
                          </div>
                        )}

                        {sec.removedAffixes.length > 0 && (
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="text-[10px] font-bold uppercase tracking-wider text-rose-300 leading-snug">
                              {t('workshop.removed_affixes', 'Removed Affixes')}:
                            </span>
                            {sec.removedAffixes.map((aff, idx) => (
                              <span
                                key={`${sec.key}-rem-aff-${idx}`}
                                className="text-[10.5px] font-semibold px-2 py-0.5 rounded bg-rose-950/50 text-rose-200 border border-rose-700/50 leading-snug"
                              >
                                {formatAffixChip(aff, t, effectiveScenario)}
                              </span>
                            ))}
                          </div>
                        )}

                        {sec.sigPreview && (
                          <div className="rounded border border-violet-700/50 bg-violet-950/35 px-2 py-1 space-y-0.5">
                            <div className="flex flex-wrap items-center gap-1 text-[10px] font-bold uppercase tracking-wider text-violet-300 leading-snug">
                              <Sparkles size={10} aria-hidden="true" />
                              <span>
                                {t('workshop.signature_passive_preview', 'Signature Passive Preview')}:{' '}
                                {sec.sigPreview.name}
                              </span>
                            </div>
                            {formatSignaturePassiveSummary(sec.sigPreview, t, effectiveScenario) && (
                              <p className="text-[10.5px] text-violet-100 leading-snug break-words">
                                {formatSignaturePassiveSummary(sec.sigPreview, t, effectiveScenario)}
                              </p>
                            )}
                          </div>
                        )}

                        {sec.warnings.length > 0 && (
                          <div className="space-y-1">
                            {sec.warnings.map((code) => (
                              <div
                                key={`${sec.key}-${code}`}
                                data-testid={`workshop-warning-${code}`}
                                className="flex items-start gap-1.5 text-[11px] text-amber-200 bg-amber-950/45 border border-amber-700/55 rounded-lg px-2.5 py-1.5 leading-snug"
                              >
                                <AlertTriangle size={12} className="shrink-0 mt-0.5" aria-hidden="true" />
                                <span className="break-words">
                                  {formatWarningMessage(
                                    code,
                                    t,
                                    sec.modsToStrip,
                                    sec.modRefundCredit,
                                    effectiveScenario
                                  )}
                                </span>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}

                {/* Quality Action */}
                {(qAct?.available || (qAct && !qAct.available && !qAct.target_quality_tier)) && (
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

                    {qAct && !qAct.available && !qAct.target_quality_tier && (
                      <span className="text-[10px] font-semibold px-2 py-0.5 rounded bg-black/40 border border-fantasy-border/40 text-gray-400 leading-snug">
                        {t('workshop.max_reached', 'Max Reached')}
                      </span>
                    )}
                  </div>
                )}

                {/* Modular Enchantment, Pick-1-of-3 Affix, & Branch A/B Passive Controls */}
                <WorkshopEnchantSection
                  item={item}
                  scenario={effectiveScenario}
                  currentGold={currentGold}
                  isBusy={isBusy}
                  magicEnabled={magicEnabled}
                  availableThemes={availableThemes}
                  selectedTheme={selectedTheme}
                  onSelectTheme={(nextTheme) => {
                    setSelectedThemes((prev) => ({
                      ...prev,
                      [item.item_id]: nextTheme,
                    }));
                    setSelectedAffixChoices((prev) => {
                      const next = { ...prev };
                      delete next[item.item_id];
                      return next;
                    });
                    loadWorkshop({
                      preview_theme: nextTheme,
                      preview_item_id: item.item_id,
                    });
                  }}
                  affixChoices={affixChoices}
                  selectedAffixKey={selectedAffixKey}
                  onSelectAffixKey={(nextAffixKey) => {
                    setSelectedAffixChoices((prev) => ({
                      ...prev,
                      [item.item_id]: nextAffixKey,
                    }));
                    loadWorkshop({
                      preview_theme: selectedTheme,
                      preview_item_id: item.item_id,
                      preview_affix_key: nextAffixKey,
                    });
                  }}
                  passiveChoices={currentPassiveChoices}
                  selectedPassiveId={selectedCurrentPassiveId}
                  onSelectPassiveId={(nextPassiveId) =>
                    setSelectedCurrentPassives((prev) => ({
                      ...prev,
                      [item.item_id]: nextPassiveId,
                    }))
                  }
                  reattunePassiveChoices={reattunePassiveChoices}
                  selectedReattunePassiveId={selectedReattunePassiveId}
                  onSelectReattunePassiveId={(nextPassiveId) =>
                    setSelectedReattunePassives((prev) => ({
                      ...prev,
                      [item.item_id]: nextPassiveId,
                    }))
                  }
                  canShowEnchant={canShowEnchant}
                  canShowReattune={canShowReattune}
                  canShowSwitchPassive={canShowSwitchPassive}
                  canShowCleanse={canShowCleanse}
                  eAct={eAct}
                  effectiveEnchantCost={liveEnchant.cost}
                  rAct={rAct}
                  spAct={spAct}
                  cAct={cAct}
                  onRunAction={runAction}
                />

                {/* Reforge Affix Sub-Panel */}
                <WorkshopReforgePanel
                  item={item}
                  scenario={effectiveScenario}
                  currentGold={currentGold}
                  isBusy={isBusy}
                  magicEnabled={magicEnabled}
                  discountPct={workshop?.discount_pct || 0}
                  onRunAction={runAction}
                />

                {/* Mods & Attachments */}
                {showModsSection && (
                  <div
                    data-testid={`workshop-mods-${item.item_id}`}
                    className="pt-2 border-t border-fantasy-border/35 space-y-2 min-w-0"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="inline-flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-cyan-300 leading-snug">
                        <Wrench size={12} aria-hidden="true" />
                        <span>{t('workshop.mods_title', 'Mods & Attachments')}</span>
                      </span>
                      <span className="inline-flex items-center gap-1.5 text-[10.5px] font-semibold px-2 py-0.5 rounded bg-cyan-950/70 text-cyan-200 border border-cyan-700/55 leading-snug">
                        <span className="inline-flex items-center gap-1" aria-hidden="true">
                          {Array.from({ length: Math.max(modSlots.max, modSlots.installed.length) }).map(
                            (_, idx) => (
                              <span
                                key={idx}
                                className={`w-2 h-2 rounded-full border ${
                                  idx < modSlots.used
                                    ? 'bg-cyan-300 border-cyan-200'
                                    : 'bg-transparent border-cyan-500/60'
                                }`}
                              />
                            )
                          )}
                        </span>
                        <span>
                          {t('equipment.mod_slots', {
                            used: modSlots.used,
                            max: modSlots.max,
                            defaultValue: `Mods ${modSlots.used}/${modSlots.max}`,
                          })}
                        </span>
                      </span>
                    </div>

                    {magicEnabled && (modSlots.eligible || modSlots.used > 0) && (
                      <p className="text-[10.5px] text-cyan-200/80 leading-snug">
                        {t(
                          'workshop.coexists_note',
                          'Mods and enchantments coexist on this item (max 1 elemental conversion source).'
                        )}
                      </p>
                    )}

                    {/* Installed Mods */}
                    {modSlots.installed.length === 0 ? (
                      <p className="text-[11px] text-gray-400 italic leading-snug">
                        {t('workshop.no_mods_installed', 'No mods installed.')}
                      </p>
                    ) : (
                      <div className="space-y-1.5">
                        {modSlots.installed.map((mod) => {
                          const refundAmt =
                            mod.refund_on_remove !== undefined && mod.refund_on_remove !== null
                              ? Math.max(0, Number(mod.refund_on_remove) || 0)
                              : Math.round(Math.max(0, Number(mod.installed_cost || 0)) * 0.5);
                          const modDeltas = formatModDeltaSummary(mod.deltas, t, effectiveScenario);
                          return (
                            <div
                              key={`inst-${mod.mod_id}`}
                              data-testid={`workshop-installed-mod-${mod.mod_id}`}
                              className="rounded-lg bg-slate-950/55 border border-cyan-800/55 p-2 flex flex-wrap items-start justify-between gap-2"
                            >
                              <div className="min-w-0 flex-1 space-y-1">
                                <div className="flex flex-wrap items-center gap-1.5">
                                  <span className="text-xs font-semibold text-gray-100 leading-snug">
                                    {resolveModLabel(t, mod)}
                                  </span>
                                  {mod.mount_group && (
                                    <span className="text-[9.5px] px-1.5 py-0.5 rounded bg-cyan-950/70 text-cyan-200 border border-cyan-800/55 leading-snug">
                                      {resolveMountGroupLabel(t, mod.mount_group)}
                                    </span>
                                  )}
                                  <span className="text-[9.5px] font-mono px-1.5 py-0.5 rounded bg-black/50 text-gray-300 border border-fantasy-border/45 leading-snug">
                                    T{mod.tier || 1}
                                  </span>
                                </div>
                                {modDeltas.length > 0 && (
                                  <div className="flex flex-wrap gap-1">
                                    {modDeltas.map((chip, idx) => (
                                      <span
                                        key={idx}
                                        className="text-[10px] px-1.5 py-0.5 rounded bg-black/45 border border-fantasy-border/45 text-gray-200 leading-snug"
                                      >
                                        {chip}
                                      </span>
                                    ))}
                                  </div>
                                )}
                                <p className="text-[10.5px] font-mono text-emerald-300 leading-snug">
                                  {t('workshop.mod_refund_preview', {
                                    amount: formatScenarioCurrency(refundAmt, effectiveScenario),
                                    defaultValue: `Refund: +${formatScenarioCurrency(refundAmt, effectiveScenario)}`,
                                  })}
                                </p>
                              </div>

                              <MotionButton
                                disabled={isBusy || !venueModsEnabled}
                                onClick={() => runAction(item, 'remove_mod', { mod_id: mod.mod_id })}
                                className="px-2 py-1 rounded-lg bg-rose-500/15 hover:bg-rose-500/25 text-rose-200 border border-rose-500/45 text-[11px] font-bold flex items-center gap-1 leading-snug disabled:opacity-40 transition-colors shrink-0"
                              >
                                <Trash2 size={11} aria-hidden="true" />
                                <span>{t('workshop.remove_mod', 'Remove Mod')}</span>
                              </MotionButton>
                            </div>
                          );
                        })}
                      </div>
                    )}

                    {/* Compatible Mods grouped by mount_group */}
                    {availableMods.length === 0 ? (
                      <p className="text-[11px] text-gray-400 italic leading-snug">
                        {t('workshop.no_compatible_mods', 'No compatible mods available.')}
                      </p>
                    ) : (
                      <div className="space-y-2">
                        {Object.entries(groupedAvailableMods).map(([mountGroup, groupMods]) => (
                          <div key={mountGroup} className="space-y-1">
                            <h5 className="text-[10px] font-bold uppercase tracking-wider text-gray-400 leading-snug">
                              {resolveMountGroupLabel(t, mountGroup)}
                            </h5>
                            <div className="space-y-1">
                              {groupMods.map((mod) => {
                                const modPrice = Number(mod.price ?? mod.cost ?? mod.base_cost ?? 0);
                                const isGroupBlocked =
                                  Boolean(mod.already_occupied_group) ||
                                  mod.block_reason === 'mount_group_occupied';
                                const isConvBlocked =
                                  Boolean(mod.conversion_conflict) ||
                                  mod.block_reason === 'conversion_mod_conflict';
                                const isInstalled = Boolean(mod.already_installed);
                                const canInstall =
                                  venueModsEnabled &&
                                  mod.installable !== false &&
                                  !isInstalled &&
                                  !isGroupBlocked &&
                                  !isConvBlocked &&
                                  modSlots.used < modSlots.max;
                                const modDeltas = formatModDeltaSummary(
                                  mod.deltas,
                                  t,
                                  effectiveScenario
                                );
                                return (
                                  <div
                                    key={mod.mod_id}
                                    data-testid={`workshop-mod-option-${mod.mod_id}`}
                                    className={`rounded-lg border p-2 flex flex-wrap items-start justify-between gap-2 ${
                                      canInstall
                                        ? 'bg-black/35 border-fantasy-border/45'
                                        : 'bg-black/20 border-fantasy-border/30 opacity-80'
                                    }`}
                                  >
                                    <div className="min-w-0 flex-1 space-y-1">
                                      <div className="flex flex-wrap items-center gap-1.5">
                                        <span className="text-xs font-semibold text-gray-100 leading-snug">
                                          {resolveModLabel(t, mod)}
                                        </span>
                                        <span className="text-[9.5px] font-mono px-1.5 py-0.5 rounded bg-black/50 text-gray-300 border border-fantasy-border/45 leading-snug">
                                          T{mod.tier || 1}
                                        </span>
                                        {isInstalled && (
                                          <span className="text-[9.5px] font-semibold px-1.5 py-0.5 rounded bg-emerald-950/60 text-emerald-200 border border-emerald-700/55 leading-snug">
                                            {t('workshop.mod_already_installed', 'Installed')}
                                          </span>
                                        )}
                                        {!isInstalled && isConvBlocked && (
                                          <span className="text-[9.5px] font-semibold px-1.5 py-0.5 rounded bg-amber-950/60 text-amber-200 border border-amber-700/55 leading-snug">
                                            {t(
                                              'workshop.conversion_mod_conflict',
                                              'Only one elemental conversion mod allowed'
                                            )}
                                          </span>
                                        )}
                                        {!isInstalled && !isConvBlocked && isGroupBlocked && (
                                          <span className="text-[9.5px] font-semibold px-1.5 py-0.5 rounded bg-slate-900/75 text-gray-300 border border-fantasy-border/55 leading-snug">
                                            {t('workshop.mod_group_occupied', 'Mount group occupied')}
                                          </span>
                                        )}
                                      </div>
                                      {modDeltas.length > 0 && (
                                        <div className="flex flex-wrap gap-1">
                                          {modDeltas.map((chip, idx) => (
                                            <span
                                              key={idx}
                                              className="text-[10px] px-1.5 py-0.5 rounded bg-black/45 border border-fantasy-border/40 text-gray-300 leading-snug"
                                            >
                                              {chip}
                                            </span>
                                          ))}
                                        </div>
                                      )}
                                    </div>

                                    <MotionButton
                                      disabled={isBusy || !canInstall || currentGold < modPrice}
                                      onClick={() =>
                                        runAction(item, 'install_mod', { mod_id: mod.mod_id })
                                      }
                                      className="px-2 py-1 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/30 text-cyan-200 border border-cyan-500/50 text-[11px] font-bold flex items-center gap-1 leading-snug disabled:opacity-40 transition-colors shrink-0"
                                    >
                                      <Wrench size={11} aria-hidden="true" />
                                      <span>
                                        {t('workshop.install_mod', 'Install Mod')} (
                                        {formatScenarioCurrency(modPrice, effectiveScenario)})
                                      </span>
                                    </MotionButton>
                                  </div>
                                );
                              })}
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )}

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

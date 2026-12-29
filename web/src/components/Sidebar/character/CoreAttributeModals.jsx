import { useEffect, useId, useRef } from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';
import { AlertTriangle, Crown, RotateCcw, Shield, Sparkles, X } from 'lucide-react';
import { useEscapeLayer } from '../../../hooks/useEscapeLayer';
import { MotionButton } from '../../Common/MotionPrimitives';

export const APEX_TITLES = {
  STR: 'Titan',
  AGI: 'Phantom',
  END: 'Unbreakable',
  INT: 'Archmind',
  PER: 'Deadeye',
  CHA: 'Sovereign',
  LUK: 'Fate-Touched',
};

export function formatAllocationDeltaSummary(preview, isNonCombat, t) {
  if (!preview || typeof preview !== 'object') return [];
  const lines = [];
  const deltas = preview.deltas && typeof preview.deltas === 'object' ? preview.deltas : {};

  const hpDelta = Number(deltas.hp_delta || 0);
  if (hpDelta > 0) {
    lines.push(t('stats.delta_hp', { val: hpDelta, defaultValue: `+${hpDelta} HP` }));
  }
  const mpDelta = Number(deltas.mp_delta || 0);
  if (mpDelta > 0) {
    lines.push(t('stats.delta_mp', { val: mpDelta, defaultValue: `+${mpDelta} MP` }));
  }
  const hpRegenDelta = Number(deltas.hp_regen_delta || 0);
  if (hpRegenDelta > 0) {
    lines.push(t('stats.delta_hp_regen', { val: hpRegenDelta, defaultValue: `+${hpRegenDelta} HP/t` }));
  }
  const mpRegenDelta = Number(deltas.mp_regen_delta || 0);
  if (mpRegenDelta > 0) {
    lines.push(t('stats.delta_mp_regen', { val: mpRegenDelta, defaultValue: `+${mpRegenDelta} MP/t` }));
  }
  const dtDelta = Number(deltas.dt_flat_delta || 0);
  if (dtDelta > 0) {
    lines.push(t('stats.delta_dt', { val: dtDelta, defaultValue: `+${dtDelta} Phys DT` }));
  }
  const hazardDelta = Number(deltas.hazard_res_pct_delta || 0);
  if (hazardDelta > 0) {
    lines.push(
      t('stats.delta_hazard_res', {
        val: Math.round(hazardDelta * 100),
        defaultValue: `+${Math.round(hazardDelta * 100)}% Hazard Res`,
      })
    );
  }
  const evaDelta = Number(deltas.eva_delta || 0);
  if (evaDelta > 0) {
    lines.push(t('stats.delta_eva', { val: evaDelta, defaultValue: `+${evaDelta} EVA` }));
  }
  const accDelta = Number(deltas.acc_delta || 0);
  if (accDelta > 0) {
    lines.push(t('stats.delta_acc', { val: accDelta, defaultValue: `+${accDelta} ACC` }));
  }
  const initDelta = Number(deltas.init_flat_delta || 0);
  if (initDelta > 0) {
    lines.push(t('stats.delta_init', { val: initDelta, defaultValue: `+${initDelta} INIT` }));
  }
  const critDelta = Number(deltas.crit_chance_delta || 0);
  if (critDelta > 0) {
    lines.push(
      t('stats.delta_crit', {
        val: Math.round(critDelta * 100),
        defaultValue: `+${Math.round(critDelta * 100)}% Crit`,
      })
    );
  }
  const critDmgDelta = Number(deltas.crit_damage_delta || 0);
  if (critDmgDelta > 0) {
    lines.push(
      t('stats.delta_crit_dmg', {
        val: Math.round(critDmgDelta * 100),
        defaultValue: `+${Math.round(critDmgDelta * 100)}% Crit DMG`,
      })
    );
  }
  const spellPotDelta = Number(deltas.spell_potency_pct_delta || 0);
  if (spellPotDelta > 0) {
    lines.push(
      t('stats.delta_spell_potency', {
        val: Math.round(spellPotDelta * 100),
        defaultValue: `+${Math.round(spellPotDelta * 100)}% Spell Power`,
      })
    );
  }
  const carryDelta = Number(deltas.carry_slots_bonus_delta || 0);
  if (carryDelta > 0) {
    lines.push(t('stats.delta_carry', { val: carryDelta, defaultValue: `+${carryDelta} Slots` }));
  }
  const acadDelta = Number(deltas.academic_gain_mult_delta || 0);
  if (acadDelta > 0) {
    lines.push(
      t('stats.delta_academic', {
        val: Math.round(acadDelta * 100),
        defaultValue: `+${Math.round(acadDelta * 100)}% Study Gain`,
      })
    );
  }
  const discountDelta = Number(deltas.store_discount_pct_delta || 0);
  if (discountDelta > 0) {
    lines.push(t('stats.delta_discount', { val: discountDelta, defaultValue: `+${discountDelta}% Shop Discount` }));
  }
  const checkDelta = Number(deltas.check_chance_delta || 0);
  if (checkDelta > 0) {
    lines.push(t('stats.delta_check', { val: checkDelta, defaultValue: `+${checkDelta}% Check` }));
  }

  const bp = preview.unlocks_breakpoint;
  if (bp && bp.id) {
    const bpTitle = t(`attr.breakpoint.${bp.id}.title`, bp.title || bp.id);
    lines.push(
      t('stats.unlocks_breakpoint', {
        tier: bp.tier,
        title: bpTitle,
        defaultValue: `Unlocks Tier-${bp.tier} Breakpoint: ${bpTitle}`,
      })
    );
    const descKey = isNonCombat ? bp.non_combat_summary_key : bp.summary_key;
    if (descKey) {
      const desc = t(descKey, '');
      if (desc) lines.push(desc);
    }
  }
  return lines;
}

function EscapeDialogShell({ isOpen, onClose, titleId, maxWidthClass = 'max-w-md', escapeName, children }) {
  const panelRef = useRef(null);
  const prevFocusRef = useRef(null);

  useEscapeLayer(Boolean(isOpen), onClose, escapeName);

  useEffect(() => {
    if (!isOpen) return undefined;
    prevFocusRef.current =
      document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const raf = requestAnimationFrame(() => {
      if (panelRef.current && !panelRef.current.contains(document.activeElement)) {
        panelRef.current.focus({ preventScroll: true });
      }
    });
    return () => {
      cancelAnimationFrame(raf);
      const prev = prevFocusRef.current;
      if (prev && typeof prev.focus === 'function' && prev.isConnected) {
        prev.focus({ preventScroll: true });
      }
    };
  }, [isOpen]);

  if (!isOpen || typeof document === 'undefined') return null;

  return createPortal(
    <div className="fixed inset-0 z-[110] flex items-center justify-center p-3 sm:p-4 overscroll-contain">
      <div
        aria-hidden="true"
        className="fixed inset-0 hk-modal-backdrop-blur pointer-events-none"
      />
      <div
        className="fixed inset-0"
        onClick={(e) => {
          if (e.target === e.currentTarget) onClose?.();
        }}
      />
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
        className={`relative z-10 w-full ${maxWidthClass} max-h-[90dvh] flex flex-col overflow-hidden rounded-2xl hk-acrylic hk-modal-surface hk-modal-scrim-frame p-5 space-y-4 text-xs outline-none`}
      >
        {children}
      </div>
    </div>,
    document.body
  );
}

export function ApexConfirmModal({
  isOpen,
  stat,
  statLabel,
  submitting = false,
  error = null,
  onClose,
  onConfirm,
}) {
  const { t } = useTranslation();
  const titleId = useId();
  const safeStat = String(stat || 'STR').toUpperCase();
  const specId = `${safeStat.toLowerCase()}_11`;
  const apexTitle = t(`attr.aptitude.apex_${safeStat.toLowerCase()}`, APEX_TITLES[safeStat] || 'Apex');

  return (
    <EscapeDialogShell
      isOpen={isOpen}
      onClose={onClose}
      titleId={titleId}
      escapeName="apex-confirm-modal"
    >
      <div className="flex items-start justify-between gap-2 border-b border-amber-500/30 pb-3">
        <div className="flex items-center gap-2 min-w-0">
          <div className="p-1.5 rounded-lg bg-amber-500/20 border border-amber-400/50 text-amber-300 shrink-0">
            <Crown size={16} aria-hidden="true" />
          </div>
          <div className="min-w-0">
            <h3 id={titleId} className="font-rpg font-bold text-sm text-amber-300 leading-snug break-words">
              {t('stats.apex_modal_title', 'Tier-11 Apex Ascension')}
            </h3>
            <p className="text-[11px] text-amber-100/90 leading-snug break-words">
              {t('stats.apex_modal_subtitle', {
                stat: statLabel || safeStat,
                title: apexTitle,
                defaultValue: `${statLabel || safeStat} → 11 (${apexTitle})`,
              })}
            </p>
          </div>
        </div>
        <MotionButton
          onClick={onClose}
          aria-label={t('common.close', 'Close')}
          className="hk-icon-btn h-7 min-w-7 shrink-0"
        >
          <X size={15} />
        </MotionButton>
      </div>

      <div className="space-y-2.5 overflow-y-auto custom-scrollbar pr-0.5">
        <div className="flex flex-wrap items-center gap-2">
          <span className="px-2.5 py-1 rounded-lg bg-amber-500/20 border border-amber-400/60 text-amber-200 font-bold leading-snug">
            {t('stats.apex_cost_label', 'Cost: 2 Attribute Points')}
          </span>
        </div>

        <div className="p-2.5 rounded-lg bg-rose-950/45 border border-rose-500/50 text-rose-100 flex items-start gap-2 leading-snug break-words">
          <AlertTriangle size={14} className="text-rose-300 shrink-0 mt-0.5" aria-hidden="true" />
          <span>
            {t(
              'stats.apex_permanent_warning',
              'Permanent capstone: Each character may claim only one Tier-11 Apex attribute, and it remains locked across attribute retraining.'
            )}
          </span>
        </div>

        <div className="space-y-2">
          <div className="p-2.5 rounded-lg bg-black/45 border border-amber-500/35 space-y-1">
            <div className="text-[10.5px] font-bold uppercase tracking-wider text-amber-300 flex items-center gap-1 leading-snug break-words">
              <Shield size={12} aria-hidden="true" />
              <span>{t('stats.apex_combat_passive', 'Combat Passive')}</span>
            </div>
            <p className="text-gray-100 leading-snug break-words">
              {t(`attr.breakpoint.${specId}.combat`, '')}
            </p>
          </div>

          <div className="p-2.5 rounded-lg bg-black/45 border border-cyan-500/35 space-y-1">
            <div className="text-[10.5px] font-bold uppercase tracking-wider text-cyan-300 flex items-center gap-1 leading-snug break-words">
              <Sparkles size={12} aria-hidden="true" />
              <span>{t('stats.apex_world_passive', 'World & Social Passive')}</span>
            </div>
            <p className="text-gray-100 leading-snug break-words">
              {t(`attr.breakpoint.${specId}.non_combat`, '')}
            </p>
          </div>
        </div>

        {error && (
          <div role="alert" className="p-2 rounded-lg bg-red-950/70 border border-red-500/60 text-red-200 leading-snug break-words">
            {error}
          </div>
        )}
      </div>

      <div className="flex flex-wrap items-center justify-end gap-2 pt-3 border-t border-fantasy-border/35">
        <MotionButton
          onClick={onClose}
          disabled={submitting}
          className="px-3 py-1.5 rounded-lg border border-fantasy-border/60 text-xs text-gray-300 hover:text-white hover:bg-gray-500/15"
        >
          {t('common.cancel', 'Cancel')}
        </MotionButton>
        <MotionButton
          onClick={onConfirm}
          disabled={submitting}
          className="px-4 py-1.5 rounded-lg bg-gradient-to-r from-amber-400 to-yellow-500 hover:from-amber-300 hover:to-yellow-400 text-black font-bold text-xs uppercase disabled:opacity-50"
        >
          {submitting
            ? t('common.saving', 'Saving...')
            : t('stats.apex_confirm_btn', 'Ascend to Apex (-2 pts)')}
        </MotionButton>
      </div>
    </EscapeDialogShell>
  );
}

export function RespecConfirmModal({
  isOpen,
  respecInfo,
  apexStat,
  submitting = false,
  error = null,
  onClose,
  onConfirm,
}) {
  const { t } = useTranslation();
  const titleId = useId();
  const isFree = Boolean(respecInfo?.is_free);
  const goldCost = Number(respecInfo?.gold_cost || 0);
  const timeMins = Number(respecInfo?.time_minutes || 60);

  return (
    <EscapeDialogShell
      isOpen={isOpen}
      onClose={onClose}
      titleId={titleId}
      escapeName="respec-confirm-modal"
    >
      <div className="flex items-start justify-between gap-2 border-b border-fantasy-border/35 pb-3">
        <div className="flex items-center gap-2 min-w-0">
          <div className="p-1.5 rounded-lg bg-fantasy-accent/15 border border-fantasy-accent/40 text-fantasy-accent shrink-0">
            <RotateCcw size={16} aria-hidden="true" />
          </div>
          <h3 id={titleId} className="font-rpg font-bold text-sm text-fantasy-accent leading-snug break-words">
            {t('stats.respec_modal_title', 'Retrain Core Attributes')}
          </h3>
        </div>
        <MotionButton
          onClick={onClose}
          aria-label={t('common.close', 'Close')}
          className="hk-icon-btn h-7 min-w-7 shrink-0"
        >
          <X size={15} />
        </MotionButton>
      </div>

      <div className="space-y-2.5 overflow-y-auto custom-scrollbar pr-0.5">
        <p className="text-gray-200 leading-snug break-words">
          {t(
            'stats.respec_desc',
            'Reset all non-Apex attributes back to 1 and refund spent points to your unspent pool.'
          )}
        </p>

        <div className="flex flex-wrap items-center gap-2">
          <span
            className={`px-2.5 py-1 rounded-lg border font-bold leading-snug ${
              isFree
                ? 'bg-emerald-950/60 border-emerald-500/50 text-emerald-200'
                : 'bg-amber-950/60 border-amber-500/50 text-amber-200'
            }`}
          >
            {isFree
              ? t('stats.respec_free_badge', 'Free (First Retrain)')
              : t('stats.respec_gold_cost', { gold: goldCost, defaultValue: `Cost: ${goldCost}G` })}
          </span>
          <span className="px-2.5 py-1 rounded-lg bg-sky-950/60 border border-sky-500/50 text-sky-200 font-bold leading-snug">
            {t('stats.respec_time_cost', { minutes: timeMins, defaultValue: `Time: +${timeMins}m` })}
          </span>
        </div>

        {apexStat && (
          <div className="p-2.5 rounded-lg bg-amber-950/45 border border-amber-500/45 text-amber-100 leading-snug break-words">
            {t('stats.respec_apex_locked_note', {
              stat: apexStat,
              defaultValue: `Your Tier-11 Apex attribute (${apexStat}) stays permanently locked.`,
            })}
          </div>
        )}

        {error && (
          <div role="alert" className="p-2 rounded-lg bg-red-950/70 border border-red-500/60 text-red-200 leading-snug break-words">
            {error}
          </div>
        )}
      </div>

      <div className="flex flex-wrap items-center justify-end gap-2 pt-3 border-t border-fantasy-border/35">
        <MotionButton
          onClick={onClose}
          disabled={submitting}
          className="px-3 py-1.5 rounded-lg border border-fantasy-border/60 text-xs text-gray-300 hover:text-white hover:bg-gray-500/15"
        >
          {t('common.cancel', 'Cancel')}
        </MotionButton>
        <MotionButton
          onClick={onConfirm}
          disabled={submitting}
          className="px-4 py-1.5 rounded-lg bg-fantasy-accent hover:bg-amber-400 text-black font-bold text-xs uppercase disabled:opacity-50"
        >
          {submitting
            ? t('common.saving', 'Saving...')
            : t('stats.respec_confirm_btn', 'Confirm Retrain')}
        </MotionButton>
      </div>
    </EscapeDialogShell>
  );
}

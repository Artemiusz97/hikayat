import { useTranslation } from 'react-i18next';
import { RefreshCw, ShieldCheck, Sparkles } from 'lucide-react';
import { formatScenarioCurrency } from '../../../utils/currency';
import {
  formatSignaturePassiveSummary,
  resolveSignaturePassivePayload,
} from '../../../utils/equipmentLabels';
import { MotionButton } from '../../Common/MotionPrimitives';
import { formatAffixChip } from './workshopUtils';

const WorkshopEnchantSection = ({
  item,
  scenario,
  currentGold,
  isBusy,
  magicEnabled,
  availableThemes,
  selectedTheme,
  onSelectTheme,
  affixChoices,
  selectedAffixKey,
  onSelectAffixKey,
  passiveChoices,
  selectedPassiveId,
  onSelectPassiveId,
  reattunePassiveChoices = [],
  selectedReattunePassiveId = '',
  onSelectReattunePassiveId = null,
  canShowEnchant,
  canShowReattune,
  canShowSwitchPassive,
  canShowCleanse,
  eAct,
  effectiveEnchantCost,
  rAct,
  spAct,
  cAct,
  onRunAction,
}) => {
  const { t } = useTranslation();

  if (!magicEnabled) return null;

  const showThemePicker =
    availableThemes.length > 0 && (canShowEnchant || canShowReattune);
  const showAffixChoices = canShowEnchant && Array.isArray(affixChoices) && affixChoices.length > 0;
  const currentPassiveId = item?.signature_passive?.id || '';
  const activeAffixKey = selectedAffixKey || affixChoices?.[0]?.key || '';
  const activePassiveId = selectedPassiveId || passiveChoices?.[0]?.id || '';
  const activeReattunePassiveId =
    selectedReattunePassiveId || reattunePassiveChoices?.[0]?.id || '';

  const showCurrentPassivePicker =
    Array.isArray(passiveChoices) &&
    passiveChoices.length > 0 &&
    ((canShowEnchant && eAct?.target_enchantment_tier === 'mythic') || canShowSwitchPassive);

  const currentIds = new Set((passiveChoices || []).map((b) => String(b?.id || '')));
  const sameBranches =
    showCurrentPassivePicker &&
    Array.isArray(reattunePassiveChoices) &&
    reattunePassiveChoices.length === passiveChoices.length &&
    reattunePassiveChoices.every((b) => currentIds.has(String(b?.id || '')));

  const showReattunePassivePicker =
    Array.isArray(reattunePassiveChoices) &&
    reattunePassiveChoices.length > 0 &&
    canShowReattune &&
    item?.enchantment_tier === 'mythic' &&
    (!showCurrentPassivePicker || !sameBranches);

  const effectiveReattunePassiveId = sameBranches ? activePassiveId : activeReattunePassiveId;

  const renderBranchGrid = (branches, activeId, onPick, testId) => (
    <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5" data-testid={testId}>
      {branches.map((branch, idx) => {
        const branchId = String(branch.id || '');
        const isSelected = branchId === activeId;
        const isCurrent = Boolean(currentPassiveId && branchId === currentPassiveId);
        const resolvedPayload = resolveSignaturePassivePayload(branch, item);
        const summary = formatSignaturePassiveSummary(resolvedPayload, t, scenario);
        const branchLabel =
          idx === 0
            ? t('workshop.branch_a', 'Branch A')
            : t('workshop.branch_b', 'Branch B');
        return (
          <button
            key={branchId}
            type="button"
            aria-pressed={isSelected}
            data-testid={`workshop-passive-branch-${branchId}`}
            onClick={() => onPick?.(branchId)}
            className={`text-left rounded-lg border p-2 space-y-1 transition-colors ${
              isSelected
                ? 'bg-indigo-500/20 text-indigo-100 border-indigo-400/70'
                : 'bg-black/45 text-gray-300 border-fantasy-border/45 hover:text-gray-100 hover:border-indigo-500/45'
            }`}
          >
            <div className="flex flex-wrap items-center justify-between gap-1">
              <span className="text-xs font-bold leading-snug">{branch.name}</span>
              <div className="flex flex-wrap items-center gap-1">
                <span className="text-[9.5px] font-semibold px-1.5 py-0.5 rounded bg-black/50 border border-fantasy-border/45 text-indigo-200 leading-snug">
                  {branchLabel}
                </span>
                {isCurrent && (
                  <span className="text-[9.5px] font-semibold px-1.5 py-0.5 rounded bg-emerald-950/65 border border-emerald-600/55 text-emerald-200 leading-snug">
                    {t('workshop.current_branch', 'Current Branch')}
                  </span>
                )}
              </div>
            </div>
            {summary && (
              <p className="text-[10.5px] text-gray-300 leading-snug break-words">
                {summary}
              </p>
            )}
          </button>
        );
      })}
    </div>
  );

  return (
    <div className="space-y-2 min-w-0">
      {/* Theme / Element selector */}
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
            onChange={(e) => onSelectTheme(e.target.value)}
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

      {/* Pick-1-of-3 Affix selector */}
      {showAffixChoices && (
        <div
          data-testid={`workshop-affix-picker-${item.item_id}`}
          className="rounded-lg bg-black/30 border border-violet-700/40 p-2 space-y-1.5"
        >
          <div className="text-[10.5px] font-bold uppercase tracking-wider text-violet-300 leading-snug">
            {t('workshop.choose_affix', 'Choose Affix')}
          </div>
          <div className="flex flex-wrap gap-1.5" role="radiogroup" aria-label={t('workshop.choose_affix', 'Choose Affix')}>
            {affixChoices.map((cand) => {
              const candKey = String(cand.key || '');
              const isSelected = candKey === activeAffixKey;
              return (
                <button
                  key={candKey}
                  type="button"
                  role="radio"
                  aria-checked={isSelected}
                  data-testid={`workshop-affix-choice-${candKey}`}
                  onClick={() => onSelectAffixKey(candKey)}
                  className={`px-2.5 py-1 rounded-lg border text-[11px] font-semibold leading-snug transition-colors ${
                    isSelected
                      ? 'bg-violet-500/25 text-violet-100 border-violet-400/70'
                      : 'bg-black/45 text-gray-300 border-fantasy-border/45 hover:text-gray-100 hover:border-violet-500/45'
                  }`}
                >
                  <span>{formatAffixChip(cand, t, scenario)}</span>
                </button>
              );
            })}
          </div>
        </div>
      )}

      {/* Branch A / Branch B Passive selector (current item theme: Upgrade E2->E3 & Switch Passive) */}
      {showCurrentPassivePicker && (
        <div
          data-testid={`workshop-passive-picker-${item.item_id}`}
          className="rounded-lg bg-black/30 border border-indigo-700/40 p-2 space-y-1.5"
        >
          <div className="text-[10.5px] font-bold uppercase tracking-wider text-indigo-300 leading-snug">
            {t('workshop.choose_passive', 'Choose Passive Branch')}
          </div>
          {renderBranchGrid(
            passiveChoices,
            activePassiveId,
            onSelectPassiveId,
            `workshop-passive-grid-${item.item_id}`
          )}
        </div>
      )}

      {/* Branch A / Branch B Re-Attune Target Theme selector (E3 Re-Attune) */}
      {showReattunePassivePicker && (
        <div
          data-testid={`workshop-reattune-passive-picker-${item.item_id}`}
          className="rounded-lg bg-black/30 border border-cyan-700/40 p-2 space-y-1.5"
        >
          <div className="text-[10.5px] font-bold uppercase tracking-wider text-cyan-300 leading-snug">
            {t('workshop.actions.reattune', 'Re-Attune')} • {t('workshop.choose_passive', 'Choose Passive Branch')}
          </div>
          {renderBranchGrid(
            reattunePassiveChoices,
            effectiveReattunePassiveId,
            onSelectReattunePassiveId,
            `workshop-reattune-passive-grid-${item.item_id}`
          )}
        </div>
      )}

      {/* Enchantment, Re-Attune, Switch Passive & Cleanse Action Buttons */}
      {(canShowEnchant || canShowReattune || canShowSwitchPassive || (canShowCleanse && cAct?.available)) && (
        <div className="flex flex-wrap items-center gap-2">
          {canShowEnchant && (
            <MotionButton
              disabled={isBusy || currentGold < Number(effectiveEnchantCost || 0)}
              onClick={() =>
                onRunAction(item, 'upgrade_enchantment', {
                  ...(selectedTheme ? { theme: selectedTheme } : {}),
                  ...(activeAffixKey ? { affix_choice_key: activeAffixKey } : {}),
                  ...(eAct?.target_enchantment_tier === 'mythic' && activePassiveId
                    ? { passive_id: activePassiveId }
                    : {}),
                })
              }
              className="px-2.5 py-1.5 rounded-lg bg-violet-500/20 hover:bg-violet-500/30 text-violet-200 border border-violet-500/50 text-xs font-bold flex items-center gap-1.5 leading-snug disabled:opacity-40 transition-colors"
            >
              <Sparkles size={12} aria-hidden="true" />
              <span>
                {t('workshop.upgrade_enchantment', 'Upgrade Enchantment')} (
                {formatScenarioCurrency(effectiveEnchantCost || 0, scenario)})
              </span>
            </MotionButton>
          )}

          {canShowReattune && (
            <MotionButton
              disabled={isBusy || currentGold < Number(rAct?.cost || 0)}
              onClick={() =>
                onRunAction(item, 'reattune', {
                  ...(selectedTheme ? { theme: selectedTheme } : {}),
                  ...(item?.enchantment_tier === 'mythic' && effectiveReattunePassiveId
                    ? { passive_id: effectiveReattunePassiveId }
                    : {}),
                })
              }
              className="px-2.5 py-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 text-cyan-200 border border-cyan-500/45 text-xs font-bold flex items-center gap-1.5 leading-snug disabled:opacity-40 transition-colors"
            >
              <RefreshCw size={12} aria-hidden="true" />
              <span>
                {t('workshop.reattune', 'Re-Attune')} (
                {formatScenarioCurrency(rAct?.cost || 0, scenario)})
              </span>
            </MotionButton>
          )}

          {canShowSwitchPassive && spAct?.available && (
            <MotionButton
              disabled={
                isBusy ||
                !activePassiveId ||
                activePassiveId === currentPassiveId ||
                currentGold < Number(spAct.cost || 0)
              }
              onClick={() =>
                onRunAction(item, 'switch_passive', { passive_id: activePassiveId })
              }
              className="px-2.5 py-1.5 rounded-lg bg-indigo-500/20 hover:bg-indigo-500/30 text-indigo-200 border border-indigo-500/50 text-xs font-bold flex items-center gap-1.5 leading-snug disabled:opacity-40 transition-colors"
            >
              <Sparkles size={12} aria-hidden="true" />
              <span>
                {t('workshop.actions.switch_passive', 'Switch Passive')} (
                {formatScenarioCurrency(spAct.cost || 0, scenario)})
              </span>
            </MotionButton>
          )}

          {canShowCleanse && cAct?.available && (
            <MotionButton
              disabled={isBusy || currentGold < Number(cAct.cost || 0)}
              onClick={() => onRunAction(item, 'cleanse_curse')}
              className="px-2.5 py-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 text-emerald-200 border border-emerald-500/45 text-xs font-bold flex items-center gap-1.5 leading-snug disabled:opacity-40 transition-colors"
            >
              <ShieldCheck size={12} aria-hidden="true" />
              <span>
                {t('workshop.cleanse_curse', 'Cleanse Curse')} (
                {formatScenarioCurrency(cAct.cost || 0, scenario)})
              </span>
            </MotionButton>
          )}
        </div>
      )}
    </div>
  );
};

export default WorkshopEnchantSection;

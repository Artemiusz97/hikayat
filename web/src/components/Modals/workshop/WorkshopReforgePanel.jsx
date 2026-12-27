import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { AlertTriangle, RefreshCw } from 'lucide-react';
import { formatScenarioCurrency } from '../../../utils/currency';
import { resolveAffixLabel } from '../../../utils/equipmentLabels';
import { MotionButton } from '../../Common/MotionPrimitives';
import {
  formatAffixChip,
  formatWarningMessage,
  resolveLiveActionFeeAndWarnings,
} from './workshopUtils';

function resolveSourceAffixLabel(key, item, t, scenario) {
  const affixes = Array.isArray(item?.enchantment_affixes) ? item.enchantment_affixes : [];
  const match = affixes.find((a) => String(a?.key || '').trim().toLowerCase() === key.toLowerCase());
  if (match) return formatAffixChip(match, t, scenario);

  const passives = Array.isArray(item?.anomalous_passives) ? item.anomalous_passives : [];
  const pMatch = passives.find((p) => {
    const pKey =
      p?.category === 'combat_buff'
        ? `combat_buff:${String(p?.stat_target || 'ACC').trim().toUpperCase()}`
        : String(p?.category || '');
    return pKey.toLowerCase() === key.toLowerCase();
  });
  if (pMatch?.label) return pMatch.label;

  return resolveAffixLabel(t, key, scenario);
}

const WorkshopReforgePanel = ({
  item,
  scenario,
  currentGold,
  isBusy,
  magicEnabled,
  discountPct = 0,
  onRunAction,
}) => {
  const { t } = useTranslation();
  const rfAct = item?.actions?.reforge_affix || null;
  const reforgeMap =
    item?.reforge_choices_by_affix && typeof item.reforge_choices_by_affix === 'object'
      ? item.reforge_choices_by_affix
      : {};
  const sourceKeys = Object.keys(reforgeMap);

  const [selectedSourceKey, setSelectedSourceKey] = useState('');
  const [selectedCandidateKey, setSelectedCandidateKey] = useState('');

  if (!magicEnabled) return null;

  const isEnchanted = Boolean(item?.enchantment_tier && item.enchantment_tier !== 'none');
  if (!rfAct?.available) {
    if (isEnchanted && rfAct?.reason && /legacy|re-attune/i.test(rfAct.reason)) {
      return (
        <div
          data-testid="workshop-legacy-reforge-hint"
          className="rounded-lg bg-amber-950/35 border border-amber-700/45 px-2.5 py-1.5 text-[11px] text-amber-200 leading-snug"
        >
          {t('workshop.legacy_reforge_hint', rfAct.reason)}
        </div>
      );
    }
    return null;
  }

  if (sourceKeys.length === 0) return null;

  const activeSourceKey = sourceKeys.includes(selectedSourceKey)
    ? selectedSourceKey
    : sourceKeys[0];
  const candidateList = Array.isArray(reforgeMap[activeSourceKey])
    ? reforgeMap[activeSourceKey]
    : [];
  const activeCandidate =
    candidateList.find((c) => String(c.key || '') === selectedCandidateKey) ||
    candidateList[0] ||
    null;
  const activeCandidateKey = activeCandidate ? String(activeCandidate.key || '') : '';

  const liveRf = resolveLiveActionFeeAndWarnings(rfAct, activeCandidate, item, discountPct);

  return (
    <div
      data-testid="workshop-reforge-section"
      className="pt-2 border-t border-fantasy-border/35 space-y-2 min-w-0"
    >
      <div className="text-[11px] font-bold uppercase tracking-wider text-sky-300 leading-snug">
        {t('workshop.actions.reforge_affix', 'Reforge Affix')}
      </div>

      <div className="space-y-1">
        <div className="text-[10.5px] font-semibold text-gray-300 leading-snug">
          {t('workshop.replace_affix', 'Affix to Replace')}
        </div>
        <div className="flex flex-wrap gap-1.5">
          {sourceKeys.map((srcKey) => {
            const isSelected = srcKey === activeSourceKey;
            return (
              <button
                key={srcKey}
                type="button"
                aria-pressed={isSelected}
                data-testid={`workshop-reforge-source-${srcKey}`}
                onClick={() => {
                  setSelectedSourceKey(srcKey);
                  setSelectedCandidateKey('');
                }}
                className={`px-2 py-1 rounded-lg border text-[11px] font-semibold leading-snug transition-colors ${
                  isSelected
                    ? 'bg-sky-500/20 text-sky-100 border-sky-400/70'
                    : 'bg-black/45 text-gray-300 border-fantasy-border/45 hover:text-gray-100'
                }`}
              >
                {resolveSourceAffixLabel(srcKey, item, t, scenario)}
              </button>
            );
          })}
        </div>
      </div>

      {candidateList.length > 0 && (
        <div className="space-y-1">
          <div className="text-[10.5px] font-semibold text-gray-300 leading-snug">
            {t('workshop.choose_affix', 'Choose Affix')}
          </div>
          <div className="flex flex-wrap gap-1.5">
            {candidateList.map((cand) => {
              const candKey = String(cand.key || '');
              const isSelected = candKey === activeCandidateKey;
              return (
                <button
                  key={candKey}
                  type="button"
                  aria-pressed={isSelected}
                  data-testid={`workshop-reforge-candidate-${candKey}`}
                  onClick={() => setSelectedCandidateKey(candKey)}
                  className={`px-2 py-1 rounded-lg border text-[11px] font-semibold leading-snug transition-colors ${
                    isSelected
                      ? 'bg-emerald-500/20 text-emerald-100 border-emerald-400/70'
                      : 'bg-black/45 text-gray-300 border-fantasy-border/45 hover:text-gray-100'
                  }`}
                >
                  {formatAffixChip(cand, t, scenario)}
                </button>
              );
            })}
          </div>
        </div>
      )}

      {liveRf.warnings.length > 0 && (
        <div className="space-y-1">
          {liveRf.warnings.map((code) => (
            <div
              key={`rf-warn-${code}`}
              data-testid={`workshop-warning-${code}`}
              className="flex items-start gap-1.5 text-[11px] text-amber-200 bg-amber-950/45 border border-amber-700/55 rounded-lg px-2.5 py-1.5 leading-snug"
            >
              <AlertTriangle size={12} className="shrink-0 mt-0.5" aria-hidden="true" />
              <span className="break-words">
                {formatWarningMessage(code, t, liveRf.modsToStrip, liveRf.modRefundCredit, scenario)}
              </span>
            </div>
          ))}
        </div>
      )}

      <div className="flex flex-wrap items-center gap-2">
        <MotionButton
          disabled={isBusy || !activeCandidateKey || currentGold < Number(liveRf.cost || 0)}
          onClick={() =>
            onRunAction(item, 'reforge_affix', {
              replace_affix_key: activeSourceKey,
              affix_choice_key: activeCandidateKey,
            })
          }
          className="px-2.5 py-1.5 rounded-lg bg-sky-500/20 hover:bg-sky-500/30 text-sky-200 border border-sky-500/50 text-xs font-bold flex items-center gap-1.5 leading-snug disabled:opacity-40 transition-colors"
        >
          <RefreshCw size={12} aria-hidden="true" />
          <span>
            {t('workshop.actions.reforge_affix', 'Reforge Affix')} (
            {formatScenarioCurrency(liveRf.cost || 0, scenario)})
          </span>
        </MotionButton>
      </div>
    </div>
  );
};

export default WorkshopReforgePanel;

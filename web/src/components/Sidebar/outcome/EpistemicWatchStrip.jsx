import { useTranslation } from 'react-i18next';
import { ChevronDown } from 'lucide-react';
import {
  AcrylicPanel,
  CollapsibleSection,
  MotionButton,
} from '../../Common/MotionPrimitives';

export const EpistemicWatchStrip = ({
  session,
  collapsed = false,
  onToggleCollapse,
  isSheet = false,
  className = '',
}) => {
  const { t } = useTranslation();
  const ep = session?.epistemic_hud;
  if (!ep || typeof ep !== 'object') return null;

  const risk = String(ep.leak_risk || 'none').toLowerCase();
  const spotted = Array.isArray(ep.spotted_witnesses) ? ep.spotted_witnesses : [];
  const knownW = Array.isArray(ep.known_witnesses) ? ep.known_witnesses : [];
  const alibis = Array.isArray(ep.active_alibis) ? ep.active_alibis : [];
  const secrets = Array.isArray(ep.held_npc_secrets) ? ep.held_npc_secrets : [];
  if (
    risk === 'none' &&
    spotted.length === 0 &&
    knownW.length === 0 &&
    alibis.length === 0 &&
    secrets.length === 0
  ) {
    return null;
  }

  const riskClass =
    risk === 'critical'
      ? 'bg-red-950/90 border-red-400/70 text-red-100 font-semibold'
      : risk === 'high'
        ? 'bg-red-950/80 border-red-500/50 text-red-200'
        : risk === 'moderate' || risk === 'medium'
          ? 'bg-amber-950/80 border-amber-500/50 text-amber-200'
          : 'bg-yellow-950/70 border-yellow-600/40 text-yellow-200';

  const riskLabel =
    risk === 'critical'
      ? t('scene.leak_risk_critical', 'Leak Risk: Critical')
      : risk === 'high'
        ? t('scene.leak_risk_high', 'Leak Risk: High')
        : risk === 'moderate'
          ? t('scene.leak_risk_moderate', 'Leak Risk: Moderate')
          : risk === 'medium'
            ? t('scene.leak_risk_medium', 'Leak Risk: Medium')
            : t('scene.leak_risk_low', 'Leak Risk: Low');

  const content = (
    <div className="px-3 py-2 text-[11px] space-y-1.5">
      <div className="flex items-center justify-between gap-2">
        <span className="font-semibold uppercase tracking-wider text-gray-200 flex items-center gap-1.5 min-w-0 truncate">
          <span aria-hidden="true">🕵️</span>
          <span className="truncate">
            {t('scene.epistemic_watch', 'Epistemic Watch')}
          </span>
        </span>
        <div className="flex items-center gap-1 shrink-0">
          {risk !== 'none' && (
            <span
              className={`px-1.5 py-0.5 rounded border font-mono text-[10px] ${riskClass}`}
            >
              {riskLabel}
            </span>
          )}
          {!isSheet && onToggleCollapse && (
            <MotionButton
              onClick={onToggleCollapse}
              className="hk-icon-btn h-6 min-w-6 text-gray-400 hover:text-gray-100"
              aria-expanded={!collapsed}
              aria-label={
                collapsed
                  ? t('nav.expand', 'Expand')
                  : t('nav.collapse', 'Collapse')
              }
              title={
                collapsed
                  ? t('nav.expand', 'Expand')
                  : t('nav.collapse', 'Collapse')
              }
            >
              <ChevronDown
                size={13}
                className={`transition-transform duration-200 ${collapsed ? '' : 'rotate-180'}`}
              />
            </MotionButton>
          )}
        </div>
      </div>

      <CollapsibleSection isOpen={isSheet || !collapsed}>
        <div className="flex flex-wrap gap-1 pt-0.5 text-[10px] text-gray-300">
          {spotted.length > 0 && (
            <span className="hk-chip bg-rose-500/20 text-rose-200">
              {t('scene.spotted_witnesses', 'Spotted Witnesses')}:{' '}
              {spotted.length}
            </span>
          )}
          {knownW.length > 0 && (
            <span className="hk-chip">
              {t('scene.known_witnesses', 'Known Witnesses')}: {knownW.length}
            </span>
          )}
          {alibis.length > 0 && (
            <span className="hk-chip">
              {t('scene.active_alibis', 'Active Alibis')}: {alibis.length}
            </span>
          )}
          {secrets.length > 0 && (
            <span className="hk-chip bg-purple-500/20 text-purple-200">
              {t('scene.held_secrets', 'Secrets Held')}: {secrets.length}
            </span>
          )}
        </div>
      </CollapsibleSection>
    </div>
  );

  if (isSheet) {
    return (
      <div className={`hk-flat-section border-b border-fantasy-border/35 ${className}`.trim()}>
        {content}
      </div>
    );
  }

  return (
    <AcrylicPanel
      variant="pill"
      origin="right"
      className={`shrink-0 ${className}`.trim()}
    >
      {content}
    </AcrylicPanel>
  );
};

export default EpistemicWatchStrip;

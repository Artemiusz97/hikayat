import { memo } from 'react';
import { useTranslation } from 'react-i18next';
import { BookOpen, CheckCircle2 } from 'lucide-react';

const TIER_ROMAN = { 1: 'I', 2: 'II', 3: 'III' };

const PatronArchiveList = memo(function PatronArchiveList({ compendium = [] }) {
  const { t } = useTranslation();

  if (!Array.isArray(compendium) || compendium.length === 0) {
    return (
      <div className="py-8 text-center space-y-2">
        <BookOpen size={24} className="mx-auto text-gray-400" aria-hidden="true" />
        <p className="text-xs text-gray-300">
          {t('contracts.no_compendium', 'No Entity Patrons recorded in your archive yet.')}
        </p>
      </div>
    );
  }

  return (
    <ul className="space-y-0">
      {compendium.map((entry) => {
        const maxTier = Number(entry.max_tier_reached || 1);
        return (
          <li key={entry.patron_id} className="hk-flat-section py-2.5 space-y-1">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="min-w-0 flex-1">
                <h3 className="font-rpg font-bold text-sm text-gray-100 leading-snug">
                  {entry.display_name}
                </h3>
                {entry.display_title && (
                  <p className="text-xs italic text-gray-300 leading-snug">{entry.display_title}</p>
                )}
              </div>
              {entry.is_currently_contracted ? (
                <span className="hk-chip text-[11px] font-mono text-rose-200 border-rose-500/55 bg-rose-950/65 shrink-0">
                  {t('contracts.currently_bound', 'Active Pact')}
                </span>
              ) : (
                <span className="hk-chip text-[11px] font-mono text-emerald-200 border-emerald-600/55 bg-emerald-950/60 shrink-0">
                  <CheckCircle2 size={11} className="inline mr-1" aria-hidden="true" />
                  {t('contracts.contracted_badge', 'Contracted')}
                </span>
              )}
            </div>
            <div className="flex flex-wrap items-center gap-1.5 text-[11px] font-mono text-gray-300">
              <span className="hk-chip uppercase">{entry.element}</span>
              <span className="hk-chip">
                {t('contracts.max_short', { tier: TIER_ROMAN[maxTier] || maxTier, defaultValue: `Max ${TIER_ROMAN[maxTier] || maxTier}` })}
              </span>
              <span className="hk-chip">
                {t('contracts.times_signed', { count: entry.times_signed || 1, defaultValue: `Signed: ${entry.times_signed || 1}x` })}
              </span>
              <span className="hk-chip">
                {t('contracts.times_invoked', { count: entry.times_invoked || 0, defaultValue: `Invoked: ${entry.times_invoked || 0}x` })}
              </span>
            </div>
          </li>
        );
      })}
    </ul>
  );
});

export default PatronArchiveList;

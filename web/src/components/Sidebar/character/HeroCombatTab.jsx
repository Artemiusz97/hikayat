import { memo } from 'react';
import { useTranslation } from 'react-i18next';
import { AlertTriangle, ChevronDown, ShieldCheck, Sparkles, Swords } from 'lucide-react';
import { CollapsibleSection } from '../../Common/MotionPrimitives';

const HeroCombatTab = memo(function HeroCombatTab({
  combatGrid,
  isMixedDualWield,
  mixedMeleePower,
  mixedRangedPower,
  buildcraftStatsRows,
  wardsModel,
  wardsOpen,
  setWardsOpen,
}) {
  const { t } = useTranslation();

  return (
    <div className="space-y-0">
      {/* Combat & Tactical Stats */}
      <section className="hk-flat-section pt-1 space-y-2">
        <div className="flex items-center gap-1.5">
          <Swords size={14} className="text-rose-300 shrink-0" aria-hidden="true" />
          <h3 className="text-xs font-semibold uppercase tracking-wider text-gray-100 leading-snug break-words">
            {t('stats.combat_tactical_stats', 'Combat & Tactical Stats')}
          </h3>
        </div>

        <div className="grid grid-cols-4 gap-1.5 items-stretch text-center">
          {combatGrid.map((cg) => (
            <div
              key={cg.label}
              className="bg-gray-500/10 border border-fantasy-border/35 hover:border-fantasy-border/60 rounded-lg px-1.5 py-2 flex flex-col justify-between items-center transition-colors"
            >
              <div className="text-[11px] font-semibold text-gray-300 uppercase leading-snug break-words">
                {cg.label}
              </div>
              <div className="text-sm font-mono tabular-nums font-bold text-gray-100 mt-0.5 leading-none">
                {cg.val}
              </div>
            </div>
          ))}
        </div>

        {isMixedDualWield && (
          <div className="grid grid-cols-2 gap-1.5 text-center">
            <div
              data-testid="combat-mixed-melee-power"
              className="bg-amber-950/35 border border-amber-600/45 rounded-lg p-2"
            >
              <div className="text-[11px] font-semibold text-amber-300 uppercase leading-snug break-words">
                {t('equipment.melee_power', 'Melee Power')}
              </div>
              <div className="text-sm font-mono tabular-nums font-bold text-amber-100 mt-0.5">
                {mixedMeleePower}
              </div>
            </div>
            <div
              data-testid="combat-mixed-ranged-power"
              className="bg-cyan-950/35 border border-cyan-600/45 rounded-lg p-2"
            >
              <div className="text-[11px] font-semibold text-cyan-300 uppercase leading-snug break-words">
                {t('equipment.ranged_power', 'Ranged Power')}
              </div>
              <div className="text-sm font-mono tabular-nums font-bold text-cyan-100 mt-0.5">
                {mixedRangedPower}
              </div>
            </div>
          </div>
        )}

        {buildcraftStatsRows.length > 0 && (
          <div
            data-testid="character-buildcraft-stats"
            className="hk-flat-row items-start flex-wrap sm:flex-nowrap px-0 py-1"
          >
            <span className="text-xs font-medium text-gray-300 sm:w-32 shrink-0 leading-snug break-words">
              {t('character.buildcraft_stats_label', 'Buildcraft Combat Stats')}
            </span>
            <div className="flex flex-wrap gap-1.5 min-w-0 flex-1">
              {buildcraftStatsRows.map((row) => (
                <span
                  key={row.key}
                  className="inline-flex flex-wrap max-w-full min-w-0 items-center gap-1 px-2 py-0.5 rounded-full border text-[11px] font-semibold leading-snug break-words bg-amber-950/40 text-amber-100 border-amber-700/50"
                >
                  <span>{row.label}</span>
                  <span className="font-mono tabular-nums text-amber-300">{row.display}</span>
                </span>
              ))}
            </div>
          </div>
        )}
      </section>

      {/* Wards, Resistances & Gear Passives */}
      <section className="hk-flat-section space-y-2">
        <button
          type="button"
          data-testid="character-wards-toggle"
          onClick={() => setWardsOpen((v) => !v)}
          aria-expanded={wardsOpen}
          className="w-full py-0.5 text-xs uppercase font-semibold text-gray-100 hover:text-fantasy-accent tracking-wider flex justify-between items-center gap-2 transition-colors"
        >
          <span className="flex items-center gap-1.5 min-w-0 text-left">
            <ShieldCheck size={14} className="text-cyan-300 shrink-0" aria-hidden="true" />
            <span className="leading-snug break-words">
              {t('character.wards_passives_title', 'Wards, Resistances & Gear Passives')}
            </span>
          </span>
          <ChevronDown
            size={14}
            className={`text-gray-300 shrink-0 transition-transform duration-200 ${wardsOpen ? 'rotate-180' : ''}`}
            aria-hidden="true"
          />
        </button>

        <CollapsibleSection isOpen={wardsOpen}>
          <div data-testid="character-wards-section" className="space-y-1.5 pt-0.5 text-xs">
            {!wardsModel.hasAny ? (
              <p
                data-testid="character-wards-empty"
                className="text-xs text-gray-300 leading-snug break-words py-1"
              >
                {t('character.no_wards_or_passives', 'No active wards, resistances, or gear passives.')}
              </p>
            ) : (
              <>
                {wardsModel.groupedWardRows.length > 0 && (
                  <div
                    data-testid="character-grouped-wards"
                    className="hk-flat-row items-start flex-wrap sm:flex-nowrap px-0 py-1"
                  >
                    <span className="text-xs font-medium text-gray-300 sm:w-32 shrink-0 leading-snug break-words">
                      {t('character.grouped_wards_label', 'Grouped Wards')}
                    </span>
                    <div className="flex flex-wrap gap-1.5 min-w-0 flex-1">
                      {wardsModel.groupedWardRows.map((row) => (
                        <span
                          key={row.key}
                          className={`inline-flex flex-wrap max-w-full min-w-0 items-center gap-1 px-2 py-0.5 rounded-full border text-[11px] font-semibold leading-snug break-words ${row.chipClass}`}
                        >
                          <span>{row.label}</span>
                          <span className="font-mono tabular-nums">
                            {row.pct > 0 ? `+${row.pct}%` : `${row.pct}%`}
                          </span>
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                {wardsModel.resistanceRows.length > 0 && (
                  <div
                    data-testid="character-elemental-resistances"
                    className="hk-flat-row items-start flex-wrap sm:flex-nowrap px-0 py-1"
                  >
                    <span className="text-xs font-medium text-gray-300 sm:w-32 shrink-0 leading-snug break-words">
                      {t('character.elemental_resistances_label', 'Elemental Resistances')}
                    </span>
                    <div className="flex flex-wrap gap-1.5 min-w-0 flex-1">
                      {wardsModel.resistanceRows.map((row) => (
                        <span
                          key={row.key}
                          className={`inline-flex flex-wrap max-w-full min-w-0 items-center gap-1 px-2 py-0.5 rounded-full border text-[11px] font-semibold leading-snug break-words ${
                            row.pct < 0
                              ? 'bg-rose-950/70 text-rose-200 border-rose-700/60'
                              : 'bg-teal-950/60 text-teal-200 border-teal-700/55'
                          }`}
                        >
                          <span>{row.label}</span>
                          <span className="font-mono tabular-nums">
                            {row.pct > 0 ? `+${row.pct}%` : `${row.pct}%`}
                          </span>
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                {wardsModel.regenRows.length > 0 && (
                  <div
                    data-testid="character-regen-strip"
                    className="hk-flat-row items-start flex-wrap sm:flex-nowrap px-0 py-1"
                  >
                    <span className="text-xs font-medium text-gray-300 sm:w-32 shrink-0 leading-snug break-words">
                      {t('character.regen_label', 'Regeneration')}
                    </span>
                    <div className="flex flex-wrap gap-1.5 min-w-0 flex-1">
                      {wardsModel.regenRows.map((row) => (
                        <span
                          key={row.key}
                          className="inline-flex flex-wrap max-w-full min-w-0 items-center gap-1 px-2 py-0.5 rounded-full border text-[11px] font-semibold leading-snug break-words bg-emerald-950/55 text-emerald-200 border-emerald-700/55"
                        >
                          <span className="font-mono tabular-nums">{row.display}</span>
                          <span>{row.label}</span>
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                {wardsModel.statusResRows.length > 0 && (
                  <div
                    data-testid="character-status-resistances"
                    className="hk-flat-row items-start flex-wrap sm:flex-nowrap px-0 py-1"
                  >
                    <span className="text-xs font-medium text-gray-300 sm:w-32 shrink-0 leading-snug break-words">
                      {t('character.status_resistances_label', 'Status Resistances')}
                    </span>
                    <div className="flex flex-wrap gap-1.5 min-w-0 flex-1">
                      {wardsModel.statusResRows.map((row) => (
                        <span
                          key={row.key}
                          className="inline-flex flex-wrap max-w-full min-w-0 items-center gap-1 px-2 py-0.5 rounded-full border text-[11px] font-semibold leading-snug break-words bg-sky-950/55 text-sky-200 border-sky-700/55"
                        >
                          <span>{row.label}</span>
                          <span className="font-mono tabular-nums">
                            {row.pct > 0 ? `+${row.pct}%` : `${row.pct}%`}
                          </span>
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                {(wardsModel.signaturePassiveRows.length > 0 ||
                  wardsModel.anomalousPassiveRows.length > 0) && (
                  <div
                    data-testid="character-active-passives"
                    className="hk-flat-row items-start flex-wrap sm:flex-nowrap px-0 py-1"
                  >
                    <span className="text-xs font-medium text-gray-300 sm:w-32 shrink-0 leading-snug break-words">
                      {t('character.active_passives_label', 'Active Gear Passives')}
                    </span>
                    <div className="space-y-1.5 min-w-0 flex-1">
                      {wardsModel.signaturePassiveRows.map((row) => (
                        <div
                          key={row.key}
                          className="px-2.5 py-1.5 rounded-lg bg-violet-950/40 border border-violet-700/45 text-xs leading-snug break-words"
                        >
                          <div className="font-semibold text-violet-200 flex items-center gap-1 flex-wrap">
                            <Sparkles size={11} className="text-violet-300 shrink-0" aria-hidden="true" />
                            <span>{row.name}</span>
                          </div>
                          {row.summary && (
                            <p className="text-violet-100/90 mt-0.5 leading-snug break-words">
                              {row.summary}
                            </p>
                          )}
                        </div>
                      ))}
                      {wardsModel.anomalousPassiveRows.length > 0 && (
                        <div className="flex flex-wrap gap-1.5">
                          {wardsModel.anomalousPassiveRows.map((row) => (
                            <span
                              key={row.key}
                              className="inline-flex items-center px-2 py-0.5 rounded-full border text-[11px] font-semibold leading-snug break-words bg-purple-950/55 text-purple-200 border-purple-700/50"
                            >
                              {row.label}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  </div>
                )}

                {wardsModel.purifiedRows.length > 0 && (
                  <div data-testid="character-purified-relics" className="flex flex-wrap gap-1.5 pt-1">
                    {wardsModel.purifiedRows.map((row) => (
                      <span
                        key={row.key}
                        className="inline-flex items-center gap-1 flex-wrap px-2 py-0.5 rounded-full border text-[11px] font-semibold leading-snug break-words bg-emerald-950/60 text-emerald-200 border-emerald-600/55"
                      >
                        <ShieldCheck size={11} className="text-emerald-300 shrink-0" aria-hidden="true" />
                        <span>{t('equipment.purified_relic', 'Purified Relic')}</span>
                        {row.itemName && (
                          <span className="text-emerald-100/90 font-normal">
                            ({row.itemName}{row.elementLabel ? ` • ${row.elementLabel}` : ''})
                          </span>
                        )}
                      </span>
                    ))}
                  </div>
                )}

                {wardsModel.cursedRows.length > 0 && (
                  <div
                    data-testid="character-cursed-warnings"
                    className="space-y-1 p-2.5 rounded-lg bg-rose-950/45 border border-rose-700/60 mt-1"
                  >
                    <div className="text-[11px] font-semibold uppercase tracking-wider text-rose-200 flex items-center gap-1 leading-snug break-words">
                      <AlertTriangle size={12} className="text-rose-300 shrink-0" aria-hidden="true" />
                      <span>{t('character.cursed_warnings_label', 'Cursed Relic Warnings')}</span>
                    </div>
                    <div className="space-y-1">
                      {wardsModel.cursedRows.map((row) => (
                        <div
                          key={row.key}
                          className="text-xs text-rose-100 leading-snug break-words"
                        >
                          <div className="flex flex-wrap items-center gap-x-1.5 gap-y-0.5">
                            {row.itemName && (
                              <span className="font-semibold text-rose-200">{row.itemName}</span>
                            )}
                            {row.detail && <span>{row.detail}</span>}
                            {row.penalties.map((pen, pIdx) => (
                              <span
                                key={pIdx}
                                className="font-mono tabular-nums px-1.5 py-0.5 rounded-full bg-rose-900/55 border border-rose-700/55 text-rose-100 text-[11px]"
                              >
                                {pen}
                              </span>
                            ))}
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </>
            )}
          </div>
        </CollapsibleSection>
      </section>
    </div>
  );
});

export default HeroCombatTab;

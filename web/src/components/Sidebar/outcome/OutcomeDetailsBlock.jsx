import { useTranslation } from 'react-i18next';
import { Coins, Gift, Heart, ShieldAlert, Swords } from 'lucide-react';
import { getOutcomeTierTheme } from '../../StoryFeed/HistoryCard';
import { formatScenarioCurrency } from '../../../utils/currency';
import { useUiPreferences } from '../../../theme/UiPreferencesProvider';
import {
  deriveExcitementStatusKey,
  formatExcitementDelta,
  getExcitementDisplayText,
  getIntimacyStageLabel,
  getLocalizedActTypeLabel,
  resolveIntimacyStageKey,
} from '../../../utils/excitementMeter';
import { formatSocialFeedbackPill } from './outcomeHelpers';

export const OutcomeDetailsBlock = ({ item, session }) => {
  const { t } = useTranslation();
  const { excitementMeterMode } = useUiPreferences();
  const isQualitative = excitementMeterMode === 'qualitative';
  const theme = getOutcomeTierTheme(
    item.checkTier,
    item.tierLabel,
    item.checkStat
  );
  const statPrefix =
    item.checkStat && item.checkStat !== 'NONE' && item.checkStat !== 'FREE'
      ? `${item.checkStat} • `
      : '';
  const tierText = (item.tierLabel || theme.defaultLabel).toUpperCase();
  const chanceText =
    item.checkChance !== null &&
    item.checkChance !== undefined &&
    item.checkStat !== 'NONE' &&
    item.checkStat !== 'FREE'
      ? ` (${Math.round(Number(item.checkChance))}%)`
      : '';

  return (
    <div className="space-y-2.5 text-xs">
      <div className="flex items-center justify-between gap-2 flex-wrap">
        <span className="text-[10.5px] font-mono uppercase tracking-wider text-fantasy-accent font-bold">
          {t('scene.turn_number', {
            number: item.turnNumber,
            defaultValue: `Turn #${item.turnNumber}`,
          })}
        </span>
        <span
          className={`inline-flex items-center gap-1 rounded-full border font-mono font-bold uppercase px-2 py-0.5 text-[10px] ${theme.badgeClass}`}
        >
          <span>{theme.icon}</span>
          <span>
            {statPrefix}
            {tierText}
            {chanceText}
          </span>
        </span>
      </div>

      <div className="font-semibold text-gray-100 leading-snug pl-2.5 border-l-2 border-fantasy-accent">
        {item.label}
      </div>

      {/* Mechanical Delta Pills */}
      <div className="flex flex-wrap gap-1">
        {item.xpGained > 0 && (
          <span className="hk-chip bg-amber-500/20 text-amber-300 font-mono">
            ✨ +{item.xpGained} EXP
          </span>
        )}
        {item.levelsGained.length > 0 && (
          <span className="hk-chip bg-yellow-500/25 text-yellow-200 font-mono font-bold animate-pulse">
            🎉 {t('outcomes.level_up', 'LEVEL UP')} (Lv.
            {item.levelsGained[item.levelsGained.length - 1]})
          </span>
        )}
        {item.hpDelta !== 0 && (
          <span
            className={`hk-chip font-mono ${
              item.hpDelta > 0
                ? 'bg-emerald-500/20 text-emerald-300'
                : 'bg-red-500/25 text-red-300'
            }`}
          >
            <Heart size={10} />
            {item.hpDelta > 0 ? `+${item.hpDelta}` : item.hpDelta} HP
          </span>
        )}
        {item.mpDelta !== 0 && (
          <span
            className={`hk-chip font-mono ${
              item.mpDelta > 0
                ? 'bg-blue-500/20 text-blue-300'
                : 'bg-indigo-500/20 text-indigo-300'
            }`}
          >
            💧 {item.mpDelta > 0 ? `+${item.mpDelta}` : item.mpDelta} MP
          </span>
        )}
        {item.goldDelta !== 0 && (
          <span
            className={`hk-chip font-mono tabular-nums ${
              item.goldDelta > 0
                ? 'bg-amber-500/20 text-amber-300'
                : 'bg-orange-500/20 text-orange-300'
            }`}
          >
            <Coins size={10} />
            {item.goldDelta > 0
              ? `+${formatScenarioCurrency(item.goldDelta, session?.scenario)}`
              : `-${formatScenarioCurrency(Math.abs(item.goldDelta), session?.scenario)}`}
          </span>
        )}
        {item.itemsGained.map((it, iIdx) => (
          <span
            key={`gain-${iIdx}`}
            className="hk-chip bg-cyan-500/20 text-cyan-200"
          >
            <Gift size={10} /> +{it}
          </span>
        ))}
        {item.itemsLost.map((it, iIdx) => (
          <span
            key={`lost-${iIdx}`}
            className="hk-chip line-through text-gray-400"
          >
            -{it}
          </span>
        ))}
        {item.statusEffects.map((st, sIdx) => (
          <span
            key={`st-${sIdx}`}
            className="hk-chip bg-rose-500/20 text-rose-200"
          >
            <ShieldAlert size={10} /> {st}
          </span>
        ))}
        {item.relUpdates.map((ru, rIdx) => {
          const label =
            typeof ru === 'string'
              ? ru
              : `${ru.npc_name || ru.npc || ru.name || 'NPC'}: ${
                  (ru.delta_score ?? ru.delta ?? 0) > 0
                    ? `+${ru.delta_score ?? ru.delta}`
                    : (ru.delta_score ?? ru.delta ?? '')
                }`;
          return (
            <span
              key={`rel-${rIdx}`}
              className="hk-chip bg-pink-500/20 text-pink-200"
            >
              💕 {label}
            </span>
          );
        })}
        {(item.socialFeedbackPills || []).map((pill, pIdx) => {
          const pillText = formatSocialFeedbackPill(pill, t);
          if (!pillText) return null;
          return (
            <span
              key={`soc-pill-${pIdx}`}
              className="hk-chip bg-indigo-500/20 text-indigo-200"
            >
              💬 {pillText}
            </span>
          );
        })}
        {item.facUpdates.map((fu, fIdx) => {
          const label =
            typeof fu === 'string'
              ? fu
              : `${fu.faction_name || fu.faction || fu.name || 'Faction'}: ${
                  (fu.delta_score ?? fu.delta ?? 0) > 0
                    ? `+${fu.delta_score ?? fu.delta}`
                    : (fu.delta_score ?? fu.delta ?? 0)
                } Rep`;
          return (
            <span
              key={`fac-${fIdx}`}
              className="hk-chip bg-purple-500/20 text-purple-200"
            >
              🚩 {label}
            </span>
          );
        })}
      </div>

      {item.refractoryNotice && (
        <div className="pt-2 border-t border-fantasy-border/25 text-emerald-300 flex items-center gap-1.5 font-semibold">
          <span>⚡</span>
          <span>{item.refractoryNotice}</span>
        </div>
      )}

      {item.intimateUpdate &&
        (() => {
          const intUp = item.intimateUpdate;
          const stageKey = resolveIntimacyStageKey(
            intUp.stage_key || intUp.stage
          );
          const isWarmupOrAftercare =
            stageKey === 'soft_romance' ||
            stageKey === 'charged' ||
            stageKey === 'aftercare';
          const hasTurnOffEvent = Boolean(
            intUp.turn_off_triggered || intUp.turn_off_terminated
          );
          if (!hasTurnOffEvent && (!intUp.active || isWarmupOrAftercare)) {
            return null;
          }
          const stageLabel = getIntimacyStageLabel(stageKey, t);
          const playerMeter = Number(intUp.player_meter ?? 0);
          const playerDelta = formatExcitementDelta(intUp.player_delta);
          const playerRawStatus = intUp.player_status || '';
          const playerStatusKey =
            intUp.player_status_key ||
            deriveExcitementStatusKey(playerRawStatus, playerMeter);
          const playerStatusLabel = getExcitementDisplayText({
            statusKey: playerStatusKey,
            rawStatus: playerRawStatus,
            meter: playerMeter,
            climaxed: Boolean(intUp.player_climaxed),
            mode: excitementMeterMode,
            t,
          });
          const partnerList =
            intUp.partner_meters?.length > 0
              ? intUp.partner_meters
              : [
                  {
                    name:
                      session?.dialogue_partner ||
                      intUp.partner_name ||
                      'Partner',
                    meter: Number(intUp.partner_meter ?? 0),
                    delta: intUp.partner_delta,
                    status: intUp.partner_status || '',
                    status_key: intUp.partner_status_key || '',
                    climaxed: Boolean(intUp.partner_climaxed),
                  },
                ];
          const turnOffDetected =
            Boolean(intUp.turn_off_triggered) ||
            partnerList.some(
              (p) =>
                (p.status_key ||
                  deriveExcitementStatusKey(p.status, p.meter)) ===
                'turned_off_recoiling'
            );
          const unsatisfiedNames = Array.isArray(intUp.unsatisfied_partners)
            ? intUp.unsatisfied_partners.filter(Boolean)
            : partnerList
                .filter(
                  (p) =>
                    p.name && !p.climaxed && Number(p.meter ?? 0) < 100
                )
                .map((p) => p.name);
          const showSharedClimax =
            !intUp.mutual_group_climax &&
            !intUp.simultaneous_partner_climax &&
            Boolean(intUp.player_climaxed) &&
            Boolean(intUp.partner_climaxed) &&
            !intUp.premature_finish;
          const showHypersensitive =
            Boolean(intUp.hypersensitive_recoil) ||
            Boolean(intUp.female_multiorgasmic) ||
            playerStatusKey === 'climaxed_hypersensitive';

          return (
            <div className="pt-2 border-t border-fantasy-border/25 space-y-1.5">
              <div className="flex flex-wrap items-center justify-between gap-1.5 font-semibold text-pink-300 text-[11px]">
                <span className="flex items-center gap-1">
                  <span>💋</span>
                  <span>
                    {t(
                      'outcomes.intimate_excitement',
                      'Intimate Excitement & Arousal'
                    )}
                  </span>
                </span>
                <div className="flex flex-wrap items-center gap-1">
                  {stageLabel && (
                    <span className="hk-chip bg-rose-500/20 text-rose-200 text-[9px] uppercase font-mono">
                      {stageLabel}
                    </span>
                  )}
                  {intUp.act_type && (
                    <span className="hk-chip bg-pink-500/20 text-pink-200 text-[9px] uppercase font-mono">
                      {getLocalizedActTypeLabel(intUp.act_type, t)}
                    </span>
                  )}
                </div>
              </div>

              <div className="space-y-0.5 text-[10px]">
                <div className="flex items-center justify-between gap-1.5 text-pink-100">
                  <span className="truncate">
                    {item.characterName} (You){' '}
                    {intUp.player_climaxed ? '💥' : ''}
                  </span>
                  <span className="flex items-center gap-1 shrink-0">
                    <span className="text-pink-200/90 font-medium">
                      {playerStatusLabel}
                    </span>
                    {!isQualitative && playerDelta && (
                      <span
                        className={`font-mono text-[9px] px-1 rounded ${
                          Number(intUp.player_delta) < 0
                            ? 'bg-red-500/20 text-red-200'
                            : 'bg-pink-500/20 text-pink-200'
                        }`}
                      >
                        {playerDelta}
                      </span>
                    )}
                    {!isQualitative && (
                      <span className="font-mono text-pink-300 font-bold">
                        {playerMeter}%
                      </span>
                    )}
                  </span>
                </div>
                <div className="w-full bg-gray-500/20 rounded-full h-1.5 overflow-hidden">
                  <div
                    className="h-full rounded-full bg-gradient-to-r from-pink-500 via-rose-500 to-red-500"
                    style={{
                      width: `${Math.max(0, Math.min(100, playerMeter))}%`,
                    }}
                  />
                </div>
              </div>

              {partnerList.map((p, pIdx) => {
                const pMeter = Number(p.meter ?? 0);
                const pDelta = formatExcitementDelta(p.delta);
                const pRawStatus = p.status || '';
                const pStatusKey =
                  p.status_key ||
                  deriveExcitementStatusKey(pRawStatus, pMeter);
                const pStatusLabel = getExcitementDisplayText({
                  statusKey: pStatusKey,
                  rawStatus: pRawStatus,
                  meter: pMeter,
                  climaxed: Boolean(p.climaxed),
                  mode: excitementMeterMode,
                  t,
                });

                return (
                  <div key={`pm-${pIdx}`} className="space-y-0.5 text-[10px]">
                    <div className="flex items-center justify-between gap-1.5 text-pink-100">
                      <span className="truncate">
                        {p.name || 'Partner'} {p.climaxed ? '💥' : ''}
                      </span>
                      <span className="flex items-center gap-1 shrink-0">
                        <span className="text-rose-200/90 font-medium">
                          {pStatusLabel}
                        </span>
                        {!isQualitative && pDelta && (
                          <span
                            className={`font-mono text-[9px] px-1 rounded ${
                              Number(p.delta) < 0
                                ? 'bg-red-500/20 text-red-200'
                                : 'bg-rose-500/20 text-rose-200'
                            }`}
                          >
                            {pDelta}
                          </span>
                        )}
                        {!isQualitative && (
                          <span className="font-mono text-rose-300 font-bold">
                            {pMeter}%
                          </span>
                        )}
                      </span>
                    </div>
                    <div className="w-full bg-gray-500/20 rounded-full h-1.5 overflow-hidden">
                      <div
                        className="h-full rounded-full bg-gradient-to-r from-rose-500 via-pink-500 to-red-500"
                        style={{ width: `${Math.max(0, Math.min(100, pMeter))}%` }}
                      />
                    </div>
                  </div>
                );
              })}

              {intUp.sensitive_spot_matched && intUp.matched_spot && (
                <div className="text-[10px] px-2 py-1 rounded bg-pink-500/15 border border-pink-400/30 text-pink-200">
                  ✨ {t('outcomes.sensitive_spot', 'Sensitive Spot')}:{' '}
                  <span className="font-semibold">{intUp.matched_spot}</span>{' '}
                  {!isQualitative
                    ? `(+6% ${t('outcomes.bonus', 'Bonus')})`
                    : `(${t('outcomes.bonus', 'Bonus')})`}
                </div>
              )}

              {intUp.mutual_group_climax && (
                <div className="text-[10px] px-2 py-1 rounded bg-rose-500/20 border border-rose-400/40 text-rose-100 font-medium">
                  💞{' '}
                  {t(
                    'outcomes.mutual_climax',
                    'Mutual Group Climax! Peak euphoria shared across partners.'
                  )}
                </div>
              )}

              {intUp.simultaneous_partner_climax && (
                <div className="text-[10px] px-2 py-1 rounded bg-rose-500/20 border border-rose-400/40 text-rose-100 font-medium">
                  💘{' '}
                  {t(
                    'outcomes.partner_climax',
                    'Partner Climax! Heightened intimacy & loyalty resonance.'
                  )}
                </div>
              )}

              {showSharedClimax && (
                <div className="text-[10px] px-2 py-1 rounded bg-rose-500/20 border border-rose-400/40 text-rose-100 font-medium">
                  💞{' '}
                  {t(
                    'outcomes.shared_climax',
                    'Shared Climax! Both reached peak ecstasy together.'
                  )}
                </div>
              )}

              {intUp.turn_off_terminated ? (
                <div className="text-[10px] px-2 py-1 rounded bg-red-500/20 border border-red-400/40 text-red-200">
                  🚫{' '}
                  {t(
                    'outcomes.turn_off_terminated',
                    'Turn-Off Boundary: Partner recoiled and stopped the encounter.'
                  )}
                </div>
              ) : (
                turnOffDetected && (
                  <div className="text-[10px] px-2 py-1 rounded bg-amber-500/15 border border-amber-400/35 text-amber-200">
                    ⚠️{' '}
                    {t(
                      'outcomes.turn_off_recoil',
                      'Turn-Off Recoil: Partner pulled back from the act.'
                    )}
                  </div>
                )
              )}

              {intUp.premature_finish && !isWarmupOrAftercare && (
                <div className="text-[10px] px-2 py-1 rounded bg-amber-500/15 border border-amber-400/35 text-amber-200 space-y-0.5">
                  <div className="font-semibold">
                    ⚡{' '}
                    {t(
                      'outcomes.premature_exhaustion',
                      'Premature Finish (Exhaustion)'
                    )}
                  </div>
                  {unsatisfiedNames.length > 0 && (
                    <div>
                      {t('outcomes.partner_unsatisfied_named', {
                        names: unsatisfiedNames.join(', '),
                        defaultValue: '{{names}} left unsatisfied',
                      })}
                    </div>
                  )}
                  {intUp.partner_demanded && (
                    <div className="text-amber-100">
                      🔥{' '}
                      {t(
                        'outcomes.partner_demand_warning',
                        'Partner expects you to keep going and finish them!'
                      )}
                    </div>
                  )}
                </div>
              )}

              {showHypersensitive && (
                <div className="text-[10px] px-2 py-1 rounded bg-pink-500/10 border border-pink-400/25 text-pink-200/90">
                  💫{' '}
                  {t(
                    'outcomes.hypersensitive_recoil',
                    'Hypersensitive aftershock — overstimulation slows the next peak.'
                  )}
                </div>
              )}
            </div>
          );
        })()}

      {item.questUpdates.length > 0 && (
        <div className="pt-2 border-t border-fantasy-border/25 space-y-1.5">
          {item.questUpdates.map((q, qIdx) => (
            <div key={`q-${qIdx}`} className="space-y-1">
              <div className="flex items-center justify-between gap-1.5 font-semibold text-emerald-300">
                <span className="truncate">
                  📜 {q.title || q.quest_id || t('outcomes.quest_updated', 'Quest Updated')}
                </span>
                {q.status && (
                  <span className="hk-chip bg-emerald-500/20 text-emerald-200 text-[9px] font-mono uppercase">
                    {q.status}
                  </span>
                )}
              </div>
              {Array.isArray(q.completed_sub_quest_ids) &&
                q.completed_sub_quest_ids.length > 0 && (
                  <div className="text-emerald-200 text-[11px]">
                    ✅ #{q.completed_sub_quest_ids.join(', #')}
                  </div>
                )}
              {Array.isArray(q.new_clues) &&
                q.new_clues.map((clue, cIdx) => (
                  <div
                    key={`clue-${cIdx}`}
                    className="pl-2 border-l-2 border-amber-400/70 text-amber-100 text-[11px] italic"
                  >
                    {clue}
                  </div>
                ))}
            </div>
          ))}
        </div>
      )}

      {item.combatLines.length > 0 && (
        <div className="pt-2 border-t border-fantasy-border/25 space-y-0.5 font-mono text-[11px] text-red-200">
          <div className="flex items-center gap-1.5 text-red-300 font-bold uppercase tracking-wider">
            <Swords size={11} />
            <span>{t('outcomes.combat_log', 'Combat Log')}</span>
          </div>
          {item.combatLines.map((line, lIdx) => (
            <div key={`c-${lIdx}`} className="leading-relaxed text-gray-200">
              • {line}
            </div>
          ))}
        </div>
      )}
    </div>
  );
};

export default OutcomeDetailsBlock;

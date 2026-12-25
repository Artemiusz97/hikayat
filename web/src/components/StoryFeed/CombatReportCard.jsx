import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  Activity,
  ChevronDown,
  Clock,
  Coins,
  FileCheck2,
  Footprints,
  Gift,
  Handshake,
  MapPin,
  ScrollText,
  Search,
  ShieldAlert,
  Sparkles,
  Swords,
  Target,
  Trophy,
} from 'lucide-react';
import { formatScenarioCurrency } from '../../utils/currency';

export function getReportVariantMeta(outcome, t) {
  switch (outcome) {
    case 'defeat_extracted':
      return {
        key: 'defeat_extracted',
        Icon: ShieldAlert,
        badge: t('combat.report.defeat_extracted_badge', 'Extracted'),
        title: t('combat.report.defeat_extracted_title', 'Defeated & Extracted'),
        cardClass: 'border-rose-500/45 bg-rose-950/25',
        pillClass: 'border-rose-500/45 bg-rose-950/35 text-rose-200 hover:bg-rose-950/55',
        badgeClass: 'bg-rose-500/20 text-rose-200 border-rose-400/40',
        titleClass: 'text-rose-200',
        iconClass: 'text-rose-400',
      };
    case 'retreat':
      return {
        key: 'retreat',
        Icon: Footprints,
        badge: t('combat.report.retreat_badge', 'Retreat'),
        title: t('combat.report.retreat_title', 'Tactical Retreat'),
        cardClass: 'border-amber-500/45 bg-amber-950/20',
        pillClass: 'border-amber-500/45 bg-amber-950/30 text-amber-200 hover:bg-amber-950/50',
        badgeClass: 'bg-amber-500/20 text-amber-200 border-amber-400/40',
        titleClass: 'text-amber-200',
        iconClass: 'text-amber-400',
      };
    case 'parley_resolved':
      return {
        key: 'parley_resolved',
        Icon: Handshake,
        badge: t('combat.report.parley_resolved_badge', 'Parley'),
        title: t('combat.report.parley_resolved_title', 'Parley Resolved'),
        cardClass: 'border-violet-400/45 bg-violet-950/20',
        pillClass: 'border-violet-400/45 bg-violet-950/30 text-violet-200 hover:bg-violet-950/50',
        badgeClass: 'bg-violet-500/20 text-violet-200 border-violet-400/40',
        titleClass: 'text-violet-200',
        iconClass: 'text-violet-300',
      };
    case 'spar_end':
      return {
        key: 'spar_end',
        Icon: Swords,
        badge: t('combat.report.spar_end_badge', 'Non-Lethal Spar'),
        title: t('combat.report.spar_end_title', 'Sparring Match Concluded'),
        cardClass: 'border-indigo-400/45 bg-indigo-950/25',
        pillClass: 'border-indigo-400/45 bg-indigo-950/35 text-indigo-200 hover:bg-indigo-950/55',
        badgeClass: 'bg-indigo-500/20 text-indigo-200 border-indigo-400/40',
        titleClass: 'text-indigo-200',
        iconClass: 'text-indigo-300',
      };
    case 'sim_end':
      return {
        key: 'sim_end',
        Icon: Activity,
        badge: t('combat.report.sim_end_badge', 'Simulation'),
        title: t('combat.report.sim_end_title', 'Simulation Complete'),
        cardClass: 'border-cyan-400/45 bg-cyan-950/20',
        pillClass: 'border-cyan-400/45 bg-cyan-950/30 text-cyan-200 hover:bg-cyan-950/50',
        badgeClass: 'bg-cyan-500/20 text-cyan-200 border-cyan-400/40',
        titleClass: 'text-cyan-200',
        iconClass: 'text-cyan-300',
      };
    case 'victory':
    default:
      return {
        key: 'victory',
        Icon: Trophy,
        badge: t('combat.report.victory_badge', 'Victory'),
        title: t('combat.report.victory_title', 'Combat Victory'),
        cardClass: 'border-emerald-500/45 bg-emerald-950/20',
        pillClass: 'border-emerald-500/45 bg-emerald-950/30 text-emerald-200 hover:bg-emerald-950/50',
        badgeClass: 'bg-emerald-500/20 text-emerald-200 border-emerald-400/40',
        titleClass: 'text-emerald-200',
        iconClass: 'text-emerald-400',
      };
  }
}

function formatWorldImpactLabel(impact) {
  if (!impact) return '';
  if (typeof impact === 'string') return impact;
  if (typeof impact === 'object') {
    const label = impact.label || impact.title || impact.summary || impact.text || impact.kind || '';
    const detail = impact.detail ? String(impact.detail).trim() : '';
    if (label && detail && !String(label).includes(detail)) {
      return `${label} — ${detail}`;
    }
    return String(label || detail || '');
  }
  return '';
}

const CombatReportCard = ({
  report,
  isLatest = false,
  scenario = '',
  showPercentages = true,
}) => {
  const { t } = useTranslation();
  const [expanded, setExpanded] = useState(Boolean(isLatest));
  const [roundLogOpen, setRoundLogOpen] = useState(false);

  useEffect(() => {
    setExpanded(Boolean(isLatest));
  }, [isLatest, report?.report_id]);

  if (!report || typeof report !== 'object' || !report.outcome) {
    return null;
  }

  const meta = getReportVariantMeta(report.outcome, t);
  const VariantIcon = meta.Icon;
  const enemies = Array.isArray(report.enemies) ? report.enemies : [];
  const partySummary = Array.isArray(report.party_summary) ? report.party_summary : [];
  const rewards = report.rewards && typeof report.rewards === 'object' ? report.rewards : {};
  const extraction = report.extraction && typeof report.extraction === 'object' ? report.extraction : null;
  const retreat = report.retreat && typeof report.retreat === 'object' ? report.retreat : null;
  const worldImpacts = Array.isArray(report.world_impacts) ? report.world_impacts : [];
  const modifiersApplied = Array.isArray(report.modifiers_applied) ? report.modifiers_applied : [];
  const roundLog = Array.isArray(report.round_log) ? report.round_log : [];

  const roundsElapsed = Math.max(1, Number(report.rounds_elapsed || 1));
  const turnNum = Number(report.turn || 0);
  const defeatedCount = enemies.filter((e) => e?.status === 'defeated').length;
  const yieldedCount = enemies.filter((e) => e?.status === 'yielded').length;

  const hasRewards =
    Number(rewards.xp || 0) > 0 ||
    Number(rewards.gold || 0) > 0 ||
    (Array.isArray(rewards.items) && rewards.items.length > 0) ||
    (Array.isArray(rewards.clues_recovered) && rewards.clues_recovered.length > 0) ||
    (Array.isArray(rewards.bounties_progressed) && rewards.bounties_progressed.length > 0);

  if (!expanded) {
    const pillSubtext =
      report.outcome === 'victory' && defeatedCount > 0
        ? t('combat.report.pill_defeated', {
            count: defeatedCount,
            defaultValue: `${defeatedCount} defeated`,
          })
        : report.outcome === 'parley_resolved' && yieldedCount > 0
          ? t('combat.report.pill_yielded', {
              count: yieldedCount,
              defaultValue: `${yieldedCount} stood down`,
            })
          : report.outcome === 'defeat_extracted' && extraction?.to_location
            ? extraction.to_location
            : report.outcome === 'retreat' && retreat?.to_location
              ? retreat.to_location
              : '';

    return (
      <div className="mt-3 mb-4">
        <button
          type="button"
          onClick={() => setExpanded(true)}
          aria-expanded="false"
          data-testid={`combat-report-pill-${report.report_id || report.outcome}`}
          className={`w-full sm:w-auto inline-flex flex-wrap items-center gap-2 px-3 py-1.5 rounded-xl border text-xs font-sans transition-colors cursor-pointer ${meta.pillClass}`}
        >
          <VariantIcon size={14} className={meta.iconClass} />
          <span className="font-rpg font-bold tracking-wide">{meta.title}</span>
          <span className="font-mono text-[10.5px] opacity-80">
            {t('combat.report.rounds_short', {
              rounds: roundsElapsed,
              defaultValue: `${roundsElapsed}R`,
            })}
            {turnNum > 0 ? ` • T${turnNum}` : ''}
          </span>
          {pillSubtext && (
            <span className="text-[11px] opacity-90">• {pillSubtext}</span>
          )}
          <ChevronDown size={13} className="opacity-75 shrink-0" />
        </button>
      </div>
    );
  }

  return (
    <div
      data-testid={`combat-report-card-${report.report_id || report.outcome}`}
      data-report-outcome={report.outcome}
      className={`mt-3 mb-5 rounded-xl border px-3.5 py-3 text-xs font-sans space-y-2.5 ${meta.cardClass}`}
    >
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-white/10">
        <div className="flex flex-wrap items-center gap-2 min-w-0">
          <VariantIcon size={16} className={`${meta.iconClass} shrink-0`} />
          <span className={`font-rpg font-bold text-sm tracking-wide leading-snug ${meta.titleClass}`}>
            {meta.title}
          </span>
          <span className={`px-2 py-0.5 rounded-full border text-[10px] font-mono font-bold uppercase ${meta.badgeClass}`}>
            {meta.badge}
          </span>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          <span className="text-[10.5px] font-mono text-gray-300 tabular-nums">
            {turnNum > 0
              ? t('combat.report.turn_and_rounds', {
                  turn: turnNum,
                  rounds: roundsElapsed,
                  defaultValue: `Turn #${turnNum} • ${roundsElapsed}R`,
                })
              : t('combat.report.rounds_only', {
                  rounds: roundsElapsed,
                  defaultValue: `${roundsElapsed} Rounds`,
                })}
          </span>
          <button
            type="button"
            onClick={() => setExpanded(false)}
            aria-expanded="true"
            aria-label={t('combat.report.collapse', 'Collapse Combat Report')}
            className="hk-icon-btn h-6 min-w-6 text-gray-300 hover:text-white"
          >
            <ChevronDown size={14} className="rotate-180" />
          </button>
        </div>
      </div>

      {/* Outcome-Specific Summary Blocks */}
      {report.outcome === 'defeat_extracted' && extraction && (
        <div className="rounded-lg border border-rose-400/35 bg-black/30 px-3 py-2 space-y-1.5 text-[11.5px]">
          {(extraction.from_location || extraction.to_location) && (
            <div className="flex flex-wrap items-center gap-1.5 text-rose-100">
              <MapPin size={12} className="text-rose-300 shrink-0" />
              <span className="font-semibold">
                {t('combat.report.extraction_route', 'Extraction Route')}:
              </span>
              <span>
                {extraction.from_location || '—'} → {extraction.to_location || '—'}
              </span>
            </div>
          )}
          <div className="flex flex-wrap items-center gap-1.5">
            {extraction.rescuer && (
              <span className="hk-chip bg-rose-500/20 text-rose-100">
                {t('combat.report.rescuer_label', 'Rescuer')}: {extraction.rescuer}
              </span>
            )}
            {Number(extraction.time_skip_minutes || 0) > 0 && (
              <span className="hk-chip bg-amber-500/20 text-amber-200 font-mono">
                <Clock size={10} /> +{extraction.time_skip_minutes}m
              </span>
            )}
            {Number(extraction.fee_gold || 0) > 0 && (
              <span className="hk-chip bg-amber-500/20 text-amber-200 font-mono">
                <Coins size={10} /> {t('combat.report.extraction_fee', 'Fee')}:{' '}
                {formatScenarioCurrency(extraction.fee_gold, scenario)}
              </span>
            )}
            <span className="hk-chip bg-emerald-500/20 text-emerald-200">
              {showPercentages
                ? t('combat.report.triage_recovery', {
                    pct: Number(extraction.recovery_pct ?? 50),
                    defaultValue: `Triage Recovery: ${Number(extraction.recovery_pct ?? 50)}% HP`,
                  })
                : t('combat.report.triage_recovery_qual', 'Triage Recovery Applied')}
            </span>
            {Number(extraction.threat_clock_delta || 0) !== 0 && (
              <span className="hk-chip bg-red-500/25 text-red-200 font-mono">
                {t('combat.report.threat_clock', 'Threat Clock')}{' '}
                {extraction.threat_clock_delta > 0
                  ? `+${extraction.threat_clock_delta}`
                  : extraction.threat_clock_delta}
              </span>
            )}
            {extraction.medical_excuse_filed && (
              <span className="hk-chip bg-sky-500/20 text-sky-200">
                <FileCheck2 size={10} />{' '}
                {t('combat.report.medical_excuse_filed', 'Medical Excuse Filed')}
              </span>
            )}
            {extraction.site_collapsed && (
              <span className="hk-chip bg-purple-500/20 text-purple-200">
                {t('combat.report.site_collapsed', 'Site Collapsed')}
              </span>
            )}
          </div>
        </div>
      )}

      {report.outcome === 'retreat' && retreat && (
        <div className="rounded-lg border border-amber-400/35 bg-black/30 px-3 py-2 space-y-1.5 text-[11.5px]">
          <div className="flex flex-wrap items-center gap-1.5 text-amber-100">
            <MapPin size={12} className="text-amber-300 shrink-0" />
            <span className="font-semibold">
              {t('combat.report.retreat_route', 'Disengagement Route')}:
            </span>
            <span>
              {retreat.from_location || '—'} → {retreat.to_location || '—'}
            </span>
          </div>
          {retreat.lockdown_blocked && (
            <div className="text-rose-200 font-semibold">
              ⚠️{' '}
              {t(
                'combat.report.lockdown_blocked',
                'Retreat Blocked by Area Lockdown — Hostiles Remain Alert'
              )}
            </div>
          )}
        </div>
      )}

      {report.outcome === 'parley_resolved' && (
        <div className="rounded-lg border border-violet-400/30 bg-black/25 px-3 py-1.5 text-violet-100 text-[11.5px]">
          {t(
            'combat.report.parley_stood_down_note',
            'Hostiles stood down and ceased aggression through parley.'
          )}
        </div>
      )}

      {report.outcome === 'spar_end' && (
        <div className="rounded-lg border border-indigo-400/35 bg-black/25 px-3 py-1.5 text-indigo-100 text-[11.5px]">
          {t(
            'combat.report.spar_non_lethal_note',
            'Non-Lethal Sparring Conclusion — Friendly duel ended safely without injury triage.'
          )}
        </div>
      )}

      {report.outcome === 'sim_end' && (
        <div className="rounded-lg border border-cyan-400/35 bg-black/25 px-3 py-1.5 text-cyan-100 text-[11.5px]">
          {t(
            'combat.report.sim_clean_reset_note',
            'Clean Reset — Simulation Room training metrics recorded; vitals and consumables restored.'
          )}
        </div>
      )}

      {/* Enemies & Party Summary */}
      {(enemies.length > 0 || partySummary.length > 0) && (
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
          {partySummary.length > 0 && (
            <div className="rounded-lg bg-black/25 border border-white/10 p-2 space-y-1">
              <div className="text-[10px] font-mono uppercase tracking-wider text-gray-400 font-semibold">
                {t('combat.report.party_summary', 'Party Summary')}
              </div>
              {partySummary.map((member, mIdx) => (
                <div
                  key={`${member.name}-${mIdx}`}
                  className="flex flex-wrap items-center justify-between gap-1 text-[11px]"
                >
                  <span className="font-semibold text-gray-100">
                    {member.name}
                    {member.downed && (
                      <span className="ml-1 text-[10px] text-rose-300 font-mono">
                        ({t('combat.report.downed', 'Downed')})
                      </span>
                    )}
                  </span>
                  <span className="font-mono tabular-nums text-[10.5px] text-gray-300">
                    {member.end_hp}/{member.max_hp} HP • {member.damage_dealt} DMG
                  </span>
                </div>
              ))}
            </div>
          )}

          {enemies.length > 0 && (
            <div className="rounded-lg bg-black/25 border border-white/10 p-2 space-y-1">
              <div className="text-[10px] font-mono uppercase tracking-wider text-gray-400 font-semibold">
                {t('combat.report.enemies_summary', 'Opponents')}
              </div>
              {enemies.map((enemy, eIdx) => (
                <div
                  key={`${enemy.name}-${eIdx}`}
                  className="flex flex-wrap items-center justify-between gap-1 text-[11px]"
                >
                  <span className="font-semibold text-gray-100">
                    {enemy.name}
                    {enemy.tier && enemy.tier !== 'standard' && (
                      <span className="ml-1 text-[9.5px] uppercase font-mono text-amber-300">
                        [{enemy.tier}]
                      </span>
                    )}
                  </span>
                  <span className="font-mono text-[10px] uppercase text-gray-300">
                    {enemy.status}
                    {Number(enemy.damage_taken || 0) > 0
                      ? ` • ${enemy.damage_taken} DMG`
                      : ''}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Rewards */}
      {hasRewards && (
        <div className="flex flex-wrap items-center gap-1.5">
          {Number(rewards.xp || 0) > 0 && (
            <span className="hk-chip bg-amber-500/20 text-amber-200 font-mono">
              <Sparkles size={10} /> +{rewards.xp} XP
            </span>
          )}
          {Number(rewards.gold || 0) > 0 && (
            <span className="hk-chip bg-amber-500/20 text-amber-200 font-mono">
              <Coins size={10} /> +{formatScenarioCurrency(rewards.gold, scenario)}
            </span>
          )}
          {(rewards.items || []).map((it, idx) => (
            <span key={`it-${idx}`} className="hk-chip bg-cyan-500/20 text-cyan-200">
              <Gift size={10} /> {it.name}
              {Number(it.qty || 1) > 1 ? ` ×${it.qty}` : ''}
            </span>
          ))}
          {(rewards.clues_recovered || []).map((cl, idx) => (
            <span key={`cl-${idx}`} className="hk-chip bg-indigo-500/20 text-indigo-200">
              <Search size={10} /> {cl.title}
            </span>
          ))}
          {(rewards.bounties_progressed || []).map((b, idx) => (
            <span key={`bn-${idx}`} className="hk-chip bg-emerald-500/20 text-emerald-200">
              <Target size={10} /> {b.title || b.quest_id}
            </span>
          ))}
        </div>
      )}

      {/* World Impacts & Applied Modifiers */}
      {(worldImpacts.length > 0 || modifiersApplied.length > 0) && (
        <div className="flex flex-wrap items-center gap-1.5">
          {worldImpacts.map((imp, idx) => {
            const text = formatWorldImpactLabel(imp);
            if (!text) return null;
            return (
              <span
                key={`imp-${idx}`}
                className="hk-chip bg-purple-500/20 text-purple-200 border border-purple-400/30"
              >
                {text}
              </span>
            );
          })}
          {modifiersApplied.map((mod, idx) => {
            const label = mod?.label_key
              ? t(mod.label_key, mod.label_fallback || mod.id || 'Modifier')
              : String(mod?.label_fallback || mod?.label || mod?.id || '');
            if (!label) return null;
            return (
              <span
                key={`mod-${idx}`}
                className="hk-chip bg-white/10 text-gray-200 border border-white/15"
              >
                {label}
              </span>
            );
          })}
        </div>
      )}

      {/* Collapsed-by-default Round-by-Round Combat Log Accordion */}
      {roundLog.length > 0 && (
        <div className="pt-1.5 border-t border-white/10">
          <button
            type="button"
            onClick={() => setRoundLogOpen((prev) => !prev)}
            aria-expanded={roundLogOpen}
            className="w-full flex items-center justify-between gap-2 py-1 text-[11px] font-mono uppercase tracking-wider text-gray-300 hover:text-fantasy-accent transition-colors cursor-pointer"
          >
            <span className="flex items-center gap-1.5">
              <ScrollText size={12} />
              <span>
                {t('combat.report.round_log_title', 'Round-by-Round Combat Log')} ({roundLog.length})
              </span>
            </span>
            <ChevronDown
              size={13}
              className={`transition-transform duration-200 ${roundLogOpen ? 'rotate-180' : ''}`}
            />
          </button>

          {roundLogOpen && (
            <div className="mt-1.5 space-y-1 pl-2 border-l border-white/15 font-mono text-[11px] text-gray-200">
              {roundLog.map((entry, idx) => (
                <div key={`rl-${idx}`} className="leading-relaxed">
                  <span className="text-amber-300 font-semibold">
                    R{entry.round || 1}.{entry.order || idx + 1}
                  </span>{' '}
                  {entry.text ||
                    `${entry.actor || '?'} → ${entry.action || '?'} (${entry.target || '?'}) [${entry.result || ''}]`}
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
};

export default CombatReportCard;

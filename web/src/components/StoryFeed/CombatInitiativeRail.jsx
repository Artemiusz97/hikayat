import { useMemo } from 'react';
import { useTranslation } from 'react-i18next';
import { Gauge, Shield, Skull, Sparkles, Users } from 'lucide-react';

const SIDE_RANK = {
  player: 0,
  ally: 1,
  enemy: 2,
};

const SIDE_STYLES = {
  player: {
    chip: 'border-emerald-400/50 bg-emerald-950/45 text-emerald-100',
    bar: 'bg-emerald-400',
    icon: Shield,
    iconClass: 'text-emerald-300',
  },
  ally: {
    chip: 'border-sky-400/50 bg-sky-950/45 text-sky-100',
    bar: 'bg-sky-400',
    icon: Users,
    iconClass: 'text-sky-300',
  },
  enemy: {
    chip: 'border-rose-400/45 bg-rose-950/45 text-rose-100',
    bar: 'bg-rose-400',
    icon: Skull,
    iconClass: 'text-rose-300',
  },
};

function compareQueueEntries(a, b) {
  if (b.effectiveScore !== a.effectiveScore) {
    return b.effectiveScore - a.effectiveScore;
  }
  if (b.effectiveAgi !== a.effectiveAgi) {
    return b.effectiveAgi - a.effectiveAgi;
  }
  if (a.sideRank !== b.sideRank) {
    return a.sideRank - b.sideRank;
  }
  if (a.cid !== b.cid) {
    return a.cid < b.cid ? -1 : 1;
  }
  return a.idx - b.idx;
}

function getStatusLabel(st) {
  if (typeof st === 'string') return st.trim();
  if (st && typeof st === 'object') return String(st.name || st.label || '').trim();
  return '';
}

function resolveOvercastTelegraph(entry) {
  if (!entry || typeof entry !== 'object') return null;
  if (entry.boss_overcast_telegraph && typeof entry.boss_overcast_telegraph === 'object') {
    return {
      skill_name: entry.boss_overcast_telegraph.skill_name || 'Arcane Overcast',
      init_priority: Number(entry.boss_overcast_telegraph.init_priority ?? -25),
    };
  }
  if (entry.telegraphed_overcast && typeof entry.telegraphed_overcast === 'object') {
    return {
      skill_name: entry.telegraphed_overcast.skill_name || 'Arcane Overcast',
      init_priority: Number(entry.telegraphed_overcast.init_priority ?? -25),
    };
  }
  const telSk = entry.telegraphed_skill;
  if (telSk && typeof telSk === 'object' && (telSk.is_overcast || telSk.cast_mode === 'overcast')) {
    return {
      skill_name: telSk.skill_name || telSk.name || 'Arcane Overcast',
      init_priority: Number(telSk.init_priority ?? -25),
    };
  }
  return null;
}

const CombatInitiativeRail = ({
  predictedOrder = [],
  previewPriority = 0,
  showEnemyIntent = true,
  showPercentages = true,
  showEnemyHp = true,
}) => {
  const { t } = useTranslation();
  const numericPreview = Number(previewPriority || 0);

  const orderedEntries = useMemo(() => {
    if (!Array.isArray(predictedOrder) || predictedOrder.length === 0) {
      return [];
    }

    const normalized = predictedOrder
      .filter((entry) => entry && typeof entry === 'object')
      .map((entry, idx) => {
        const side = entry.side === 'player' || entry.side === 'ally' ? entry.side : 'enemy';
        const sideRank =
          entry.side_rank !== undefined && entry.side_rank !== null
            ? Number(entry.side_rank)
            : SIDE_RANK[side] ?? 2;
        const cid = String(
          entry.combatant_id ?? entry.id ?? entry.name ?? `${side}_${idx}`
        );
        const baseScore = Number(entry.init_score ?? entry.initiative ?? 0);
        const baseActionPrio = Number(entry.action_priority ?? 0);
        const effectiveAgi = Number(entry.effective_agi ?? 0);
        return {
          ...entry,
          idx,
          side,
          sideRank,
          cid,
          baseScore,
          baseActionPrio,
          effectiveAgi,
          effectiveScore: baseScore,
        };
      });

    const baseSorted = [...normalized].sort(compareQueueEntries);
    const baseIndexByCid = new Map();
    baseSorted.forEach((item, index) => {
      baseIndexByCid.set(`${item.cid}#${item.idx}`, index);
    });

    const previewed = normalized.map((item) => {
      const isPlayerShift = item.side === 'player' && numericPreview !== 0;
      const effectiveScore = isPlayerShift
        ? item.baseScore - item.baseActionPrio + numericPreview
        : item.baseScore;
      return {
        ...item,
        effectiveScore,
        isPreviewShifted: isPlayerShift,
      };
    });

    const finalSorted = [...previewed].sort(compareQueueEntries);
    return finalSorted.map((item, newIdx) => {
      const baseIdx = baseIndexByCid.get(`${item.cid}#${item.idx}`) ?? newIdx;
      return {
        ...item,
        rankDelta: baseIdx - newIdx,
      };
    });
  }, [predictedOrder, numericPreview]);

  if (!showEnemyIntent || orderedEntries.length === 0) {
    return null;
  }

  return (
    <div
      data-testid="combat-initiative-rail"
      className="rounded-lg border border-fantasy-border/40 bg-black/30 px-2.5 py-2 space-y-1.5"
    >
      <div className="flex flex-wrap items-center justify-between gap-1.5">
        <div className="flex items-center gap-1.5 text-[10.5px] font-mono uppercase tracking-wider text-amber-200/90 font-semibold">
          <Gauge size={12} className="text-amber-400 shrink-0" />
          <span className="leading-snug">
            {t('combat.initiative_rail_title', 'Predicted Turn Order')}
          </span>
        </div>
        {numericPreview !== 0 && (
          <span className="hk-chip bg-amber-500/20 border border-amber-400/50 text-amber-200 text-[10px] font-mono font-semibold">
            {showPercentages
              ? t('combat.initiative_preview_delta', {
                  delta: numericPreview > 0 ? `+${numericPreview}` : `${numericPreview}`,
                  defaultValue: `Preview ${numericPreview > 0 ? `+${numericPreview}` : numericPreview} INIT`,
                })
              : numericPreview > 0
                ? t('combat.initiative_preview_faster', 'Preview: Faster')
                : t('combat.initiative_preview_slower', 'Preview: Slower')}
          </span>
        )}
      </div>

      <div className="flex flex-wrap gap-1.5 items-stretch">
        {orderedEntries.map((entry, idx) => {
          const style = SIDE_STYLES[entry.side] || SIDE_STYLES.enemy;
          const SideIcon = style.icon;
          const statuses = (Array.isArray(entry.status_effects) ? entry.status_effects : [])
            .map(getStatusLabel)
            .filter(Boolean);
          const maxHp = Number(entry.max_hp || 0);
          const curHp = Math.max(0, Number(entry.hp ?? maxHp));
          const showHpBar = maxHp > 0 && (entry.side !== 'enemy' || showEnemyHp);
          const hpPct = maxHp > 0 ? Math.max(0, Math.min(100, Math.round((curHp / maxHp) * 100))) : 0;
          const overcastTelegraph = entry.side === 'enemy' ? resolveOvercastTelegraph(entry) : null;

          return (
            <div
              key={`${entry.cid}-${idx}`}
              data-combatant-chip="true"
              data-combatant-side={entry.side}
              data-preview-shifted={entry.isPreviewShifted ? 'true' : 'false'}
              className={`rounded-md border px-2 py-1 text-[11px] transition-all flex flex-col justify-between gap-1 min-w-[6.25rem] ${
                entry.isPreviewShifted
                  ? 'border-amber-300 bg-amber-950/50 text-amber-100 ring-2 ring-amber-400/75 shadow-[0_0_10px_rgba(251,191,36,0.25)]'
                  : overcastTelegraph
                    ? 'border-fuchsia-400/70 bg-fuchsia-950/45 text-fuchsia-100'
                    : style.chip
              }`}
            >
              <div className="flex items-center justify-between gap-1.5">
                <div className="flex items-center gap-1 min-w-0">
                  <span className="font-mono text-[9.5px] opacity-75 shrink-0">
                    #{idx + 1}
                  </span>
                  <SideIcon
                    size={11}
                    className={`${entry.isPreviewShifted ? 'text-amber-300' : style.iconClass} shrink-0`}
                  />
                  <span className="font-semibold leading-snug break-words">
                    {entry.name || entry.cid}
                  </span>
                </div>

                <div className="flex items-center gap-1 shrink-0">
                  {entry.isPreviewShifted && entry.rankDelta !== 0 && (
                    <span
                      className="text-[10px] font-mono font-bold text-amber-300"
                      aria-label={
                        entry.rankDelta > 0
                          ? t('combat.initiative_moved_up', 'Moved earlier in turn order')
                          : t('combat.initiative_moved_down', 'Moved later in turn order')
                      }
                    >
                      {entry.rankDelta > 0 ? '▲' : '▼'}
                    </span>
                  )}
                  {statuses.length > 0 && (
                    <span
                      title={statuses.join(', ')}
                      className="inline-flex items-center gap-0.5 text-[9.5px] font-mono text-amber-200 bg-amber-500/20 px-1 rounded"
                    >
                      <Sparkles size={9} />
                      <span>{statuses.length}</span>
                    </span>
                  )}
                  {showPercentages && (
                    <span className="font-mono tabular-nums text-[10px] font-bold px-1 py-0.5 rounded bg-black/40">
                      {Math.round(entry.effectiveScore)}
                    </span>
                  )}
                </div>
              </div>

              {overcastTelegraph && (
                <div
                  data-testid={`overcast-telegraph-${entry.cid}`}
                  title={t('combat.boss_overcast_hint', {
                    skill: overcastTelegraph.skill_name,
                    defaultValue: `Gathering heavy Overcast power (${overcastTelegraph.skill_name}) — counter with Snap or interrupt via Disrupted, Break, or Hard CC!`,
                  })}
                  className="inline-flex flex-wrap items-center gap-1 px-1.5 py-0.5 rounded bg-fuchsia-900/55 border border-fuchsia-400/60 text-[9.5px] font-mono font-bold text-fuchsia-100 leading-snug"
                >
                  <span>⚡ {t('combat.boss_overcast_telegraph', 'Telegraphed Overcast')}</span>
                  <span>({overcastTelegraph.skill_name} • {overcastTelegraph.init_priority} INIT)</span>
                </div>
              )}

              {showHpBar && (
                <div
                  className="h-1 w-full rounded-full bg-black/45 overflow-hidden"
                  aria-label={`${entry.name || entry.cid} HP ${curHp}/${maxHp}`}
                >
                  <div
                    className={`h-full transition-all duration-300 ${style.bar}`}
                    style={{ width: `${hpPct}%` }}
                  />
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
};

export default CombatInitiativeRail;

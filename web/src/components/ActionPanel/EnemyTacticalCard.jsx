import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  AlertTriangle,
  Award,
  ChevronDown,
  ChevronRight,
  Eye,
  FlaskConical,
  Lock,
  MessageCircle,
  Shield,
  Sparkles,
  Sword,
} from 'lucide-react';
import { resolveElementLabel } from '../../utils/equipmentLabels';

const CONSUMABLE_CUE_KEYS = {
  'carrying flask': 'combat.tactical_card.consumable_cues.carrying_flask',
  'carrying remedy': 'combat.tactical_card.consumable_cues.carrying_remedy',
  'carrying tonic': 'combat.tactical_card.consumable_cues.carrying_tonic',
  'carrying stim': 'combat.tactical_card.consumable_cues.carrying_stim',
  'carrying vial': 'combat.tactical_card.consumable_cues.carrying_vial',
  'carrying ration': 'combat.tactical_card.consumable_cues.carrying_ration',
  'carrying drink': 'combat.tactical_card.consumable_cues.carrying_drink',
  'carrying supply': 'combat.tactical_card.consumable_cues.carrying_supply',
};

const BESTIARY_STAGE_META = {
  mastered: {
    key: 'bestiary.stage_mastered',
    fallback: 'Mastered',
    className: 'bg-amber-950/75 text-amber-200 border-amber-500/70',
    Icon: Award,
  },
  analyzed: {
    key: 'bestiary.stage_analyzed',
    fallback: 'Analyzed',
    className: 'bg-cyan-950/70 text-cyan-200 border-cyan-500/60',
    Icon: Shield,
  },
  sighted: {
    key: 'bestiary.stage_sighted',
    fallback: 'Sighted',
    className: 'bg-emerald-950/65 text-emerald-200 border-emerald-600/60',
    Icon: Eye,
  },
  undiscovered: {
    key: 'bestiary.stage_undiscovered',
    fallback: 'Undiscovered',
    className: 'bg-neutral-900/80 text-gray-300 border-neutral-600/60',
    Icon: Lock,
  },
};

const humanizeToken = (val) =>
  String(val || '')
    .trim()
    .replace(/[_-]+/g, ' ')
    .replace(/\b\w/g, (ch) => ch.toUpperCase());

export function localizeConsumableCue(t, cue) {
  const clean = String(cue || '').trim();
  if (!clean) return '';
  const key = CONSUMABLE_CUE_KEYS[clean.toLowerCase()];
  if (key && typeof t === 'function') {
    return t(key, { defaultValue: clean });
  }
  return clean;
}

function localizeSizeClass(t, sizeClass) {
  const key = String(sizeClass || '').trim().toLowerCase();
  if (!key) return '';
  return t(`combat.tactical_card.sizes.${key}`, { defaultValue: humanizeToken(key) });
}

function localizeLocomotion(t, locomotion) {
  const key = String(locomotion || '').trim().toLowerCase();
  if (!key) return '';
  return t(`combat.tactical_card.locomotions.${key}`, { defaultValue: humanizeToken(key) });
}

function AffinityGroup({ label, items, chipClass, scenario, t, testId }) {
  if (!Array.isArray(items) || items.length === 0) return null;
  const cleaned = items
    .map((entry) => String(entry || '').trim())
    .filter(Boolean);
  if (cleaned.length === 0) return null;

  return (
    <div data-testid={testId} className="flex flex-wrap items-center gap-1">
      <span className="text-[10px] font-mono uppercase tracking-wider text-gray-400 leading-snug mr-0.5">
        {label}:
      </span>
      {cleaned.map((entry, idx) =>
        entry === '?' ? (
          <span
            key={`mystery-${idx}`}
            data-testid="affinity-mystery-pip"
            title={t(
              'combat.tactical_card.unrevealed_tooltip',
              'Unrevealed trait — analyze or exploit in combat'
            )}
            className="px-1.5 py-0.5 rounded border border-purple-500/50 bg-purple-950/60 text-purple-200 text-[10px] font-mono font-bold leading-snug"
          >
            ?
          </span>
        ) : (
          <span
            key={`${entry}-${idx}`}
            className={`px-1.5 py-0.5 rounded border text-[10px] font-semibold leading-snug ${chipClass}`}
          >
            {resolveElementLabel(t, entry, scenario)}
          </span>
        )
      )}
    </div>
  );
}

/**
 * In-combat tactical dossier card for the active target enemy.
 * Strictly reads Fog-of-War sanitized `display_*` affinity fields and qualitative cues.
 */
export default function EnemyTacticalCard({
  enemy,
  scenario = null,
  showEnemyIntent = true,
  defaultExpanded = true,
}) {
  const { t } = useTranslation();
  const [expanded, setExpanded] = useState(defaultExpanded);

  if (!enemy || typeof enemy !== 'object') return null;

  const speciesLabel = String(enemy.species_label || '').trim();
  const roleLabel = String(enemy.role_label || '').trim();
  const sizeLabel = localizeSizeClass(t, enemy.size_class);
  const locoLabel = localizeLocomotion(t, enemy.locomotion);
  const affixes = Array.isArray(enemy.localized_affixes)
    ? enemy.localized_affixes.map((a) => String(a || '').trim()).filter(Boolean)
    : [];
  const threatGap =
    enemy.threat_gap_tier === 'overwhelming' || enemy.threat_gap_tier === 'formidable'
      ? enemy.threat_gap_tier
      : null;
  const npcCapable = Boolean(enemy.npc_capable);
  const appearanceCue = String(enemy.appearance_cue || '').trim();
  const gearMode = String(enemy.gear_mode || 'armed').trim().toLowerCase();
  const visibleGear =
    enemy.visible_gear && typeof enemy.visible_gear === 'object' ? enemy.visible_gear : {};
  const weaponName = visibleGear.weapon ? String(visibleGear.weapon).trim() : '';
  const offhandName = visibleGear.offhand ? String(visibleGear.offhand).trim() : '';
  const armorName = visibleGear.armor ? String(visibleGear.armor).trim() : '';
  const consumableCues = Array.isArray(enemy.carried_consumable_cues)
    ? enemy.carried_consumable_cues.map((c) => localizeConsumableCue(t, c)).filter(Boolean)
    : [];

  // Fog-of-War safe: NEVER read raw enemy.weaknesses / resistances / immunities
  const displayWeaknesses = Array.isArray(enemy.display_weaknesses) ? enemy.display_weaknesses : [];
  const displayResistances = Array.isArray(enemy.display_resistances) ? enemy.display_resistances : [];
  const displayImmunities = Array.isArray(enemy.display_immunities) ? enemy.display_immunities : [];
  const hasAffinities =
    displayWeaknesses.length > 0 ||
    displayResistances.length > 0 ||
    displayImmunities.length > 0;

  const telegraphMove =
    showEnemyIntent && enemy.telegraphed_move_name
      ? String(enemy.telegraphed_move_name).trim()
      : '';

  const stageKey = String(enemy.bestiary_stage || '').trim().toLowerCase();
  const stageMeta = BESTIARY_STAGE_META[stageKey] || null;
  const showStageBadge = Boolean(
    stageMeta && (stageKey !== 'undiscovered' || speciesLabel || enemy.species_id)
  );

  const hasGear = Boolean(weaponName || offhandName || armorName);
  const hasHeaderChips = Boolean(
    speciesLabel || roleLabel || sizeLabel || locoLabel || affixes.length > 0 || threatGap || npcCapable || showStageBadge
  );
  const hasDetails = Boolean(
    appearanceCue || telegraphMove || hasGear || consumableCues.length > 0 || hasAffinities
  );

  if (!hasHeaderChips && !hasDetails) return null;

  const StageIcon = stageMeta?.Icon || Lock;

  return (
    <div
      data-testid="enemy-tactical-card"
      className="rounded-lg border border-red-900/55 bg-black/50 px-2.5 py-2 space-y-1.5"
    >
      {/* Compact Header Row */}
      <div className="flex flex-wrap items-center justify-between gap-1.5">
        <div className="flex flex-wrap items-center gap-1 min-w-0">
          {speciesLabel && (
            <span
              data-testid="enemy-species-pill"
              className="px-1.5 py-0.5 rounded bg-red-950/70 border border-red-700/55 text-red-100 text-[10px] font-bold leading-snug"
            >
              {speciesLabel}
            </span>
          )}
          {roleLabel && (
            <span
              data-testid="enemy-role-pill"
              className="px-1.5 py-0.5 rounded bg-indigo-950/70 border border-indigo-600/55 text-indigo-100 text-[10px] font-semibold leading-snug"
            >
              {roleLabel}
            </span>
          )}
          {sizeLabel && (
            <span
              data-testid="enemy-size-pill"
              className="px-1.5 py-0.5 rounded bg-slate-900/80 border border-slate-600/60 text-slate-200 text-[10px] font-medium leading-snug"
            >
              {sizeLabel}
            </span>
          )}
          {locoLabel && (
            <span
              data-testid="enemy-locomotion-pill"
              className="px-1.5 py-0.5 rounded bg-slate-900/80 border border-slate-600/60 text-slate-200 text-[10px] font-medium leading-snug"
            >
              {locoLabel}
            </span>
          )}
          {affixes.map((affix, idx) => (
            <span
              key={`${affix}-${idx}`}
              data-testid="enemy-affix-badge"
              className="px-1.5 py-0.5 rounded bg-amber-950/65 border border-amber-500/55 text-amber-200 text-[10px] font-semibold leading-snug"
            >
              {affix}
            </span>
          ))}
          {threatGap && (
            <span
              data-testid="enemy-threat-gap-badge"
              className={`px-1.5 py-0.5 rounded border text-[10px] font-bold uppercase tracking-wider leading-snug ${
                threatGap === 'overwhelming'
                  ? 'bg-rose-950/85 border-rose-500/80 text-rose-200'
                  : 'bg-amber-950/85 border-amber-500/75 text-amber-200'
              }`}
            >
              {threatGap === 'overwhelming'
                ? t('combat.threat_gap_overwhelming', 'Overwhelming')
                : t('combat.threat_gap_formidable', 'Formidable')}
            </span>
          )}
          {npcCapable && (
            <span
              data-testid="enemy-sapient-pill"
              className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-emerald-950/75 border border-emerald-500/65 text-emerald-200 text-[10px] font-semibold leading-snug"
            >
              <MessageCircle size={10} className="shrink-0" aria-hidden="true" />
              <span>{t('combat.tactical_card.sapient_negotiable', 'Sapient · Negotiable')}</span>
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {showStageBadge && stageMeta && (
            <span
              data-testid="enemy-bestiary-stage-badge"
              className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded border text-[10px] font-mono font-semibold leading-snug ${stageMeta.className}`}
            >
              <StageIcon size={10} className="shrink-0" aria-hidden="true" />
              <span>{t(stageMeta.key, stageMeta.fallback)}</span>
            </span>
          )}
          {hasDetails && (
            <button
              type="button"
              aria-expanded={expanded}
              onClick={() => setExpanded((prev) => !prev)}
              className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded border border-fantasy-border/60 bg-black/50 hover:border-amber-500/60 text-gray-300 hover:text-amber-200 text-[10px] font-semibold leading-snug transition-colors"
            >
              {expanded ? (
                <ChevronDown size={11} className="shrink-0" aria-hidden="true" />
              ) : (
                <ChevronRight size={11} className="shrink-0" aria-hidden="true" />
              )}
              <span>
                {expanded
                  ? t('combat.tactical_card.toggle_collapse', 'Hide Intel')
                  : t('combat.tactical_card.toggle_expand', 'Inspect')}
              </span>
            </button>
          )}
        </div>
      </div>

      {/* Expanded Tactical Intel Body */}
      {expanded && hasDetails && (
        <div className="space-y-1.5 pt-1 border-t border-red-900/40">
          {appearanceCue && (
            <p
              data-testid="enemy-appearance-cue"
              className="text-[11px] italic text-gray-300/95 leading-snug break-words"
            >
              {appearanceCue}
            </p>
          )}

          {telegraphMove && (
            <div
              data-testid="enemy-telegraph-cue"
              className="inline-flex flex-wrap items-center gap-1 px-2 py-0.5 rounded border border-amber-500/70 bg-amber-950/75 text-amber-100 text-[10.5px] font-semibold leading-snug"
            >
              <AlertTriangle size={11} className="text-amber-300 shrink-0" aria-hidden="true" />
              <span className="text-amber-300 font-mono uppercase text-[9.5px]">
                {t('combat.tactical_card.telegraph_label', 'Next Move')}:
              </span>
              <span>{telegraphMove}</span>
            </div>
          )}

          {(hasGear || consumableCues.length > 0) && (
            <div className="flex flex-wrap items-center gap-1.5">
              {weaponName && (
                <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded border border-fantasy-border/55 bg-white/5 text-gray-200 text-[10px] leading-snug">
                  <Sword size={10} className="text-amber-300 shrink-0" aria-hidden="true" />
                  <span className="text-gray-400">
                    {t('combat.tactical_card.weapon_label', 'Weapon')}:
                  </span>
                  <span className="font-semibold text-gray-100">{weaponName}</span>
                </span>
              )}
              {offhandName && (
                <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded border border-fantasy-border/55 bg-white/5 text-gray-200 text-[10px] leading-snug">
                  <Shield size={10} className="text-sky-300 shrink-0" aria-hidden="true" />
                  <span className="text-gray-400">
                    {t('combat.tactical_card.offhand_label', 'Off-Hand')}:
                  </span>
                  <span className="font-semibold text-gray-100">{offhandName}</span>
                </span>
              )}
              {armorName && (
                <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded border border-fantasy-border/55 bg-white/5 text-gray-200 text-[10px] leading-snug">
                  {gearMode === 'anatomical' ? (
                    <Sparkles size={10} className="text-cyan-300 shrink-0" aria-hidden="true" />
                  ) : (
                    <Shield size={10} className="text-slate-300 shrink-0" aria-hidden="true" />
                  )}
                  <span className="text-gray-400">
                    {gearMode === 'anatomical'
                      ? t('combat.tactical_card.hide_label', 'Hide')
                      : t('combat.tactical_card.armor_label', 'Armor')}
                    :
                  </span>
                  <span className="font-semibold text-gray-100">{armorName}</span>
                </span>
              )}
              {consumableCues.map((cue, idx) => (
                <span
                  key={`${cue}-${idx}`}
                  data-testid="enemy-consumable-cue"
                  className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded border border-emerald-600/55 bg-emerald-950/60 text-emerald-200 text-[10px] font-semibold leading-snug"
                >
                  <FlaskConical size={10} className="text-emerald-300 shrink-0" aria-hidden="true" />
                  <span>{cue}</span>
                </span>
              ))}
            </div>
          )}

          {hasAffinities && (
            <div className="flex flex-wrap items-start gap-x-3 gap-y-1">
              <AffinityGroup
                testId="enemy-weaknesses-group"
                label={t('combat.tactical_card.weaknesses_label', 'Weak')}
                items={displayWeaknesses}
                chipClass="bg-amber-950/60 border-amber-500/55 text-amber-200"
                scenario={scenario}
                t={t}
              />
              <AffinityGroup
                testId="enemy-resistances-group"
                label={t('combat.tactical_card.resistances_label', 'Resist')}
                items={displayResistances}
                chipClass="bg-sky-950/60 border-sky-500/55 text-sky-200"
                scenario={scenario}
                t={t}
              />
              <AffinityGroup
                testId="enemy-immunities-group"
                label={t('combat.tactical_card.immunities_label', 'Immune')}
                items={displayImmunities}
                chipClass="bg-purple-950/60 border-purple-500/55 text-purple-200"
                scenario={scenario}
                t={t}
              />
            </div>
          )}
        </div>
      )}
    </div>
  );
}

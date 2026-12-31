import {
  AlertTriangle,
  CheckCircle2,
  Eye,
  HelpCircle,
  MapPin,
  Shield,
  X,
} from 'lucide-react';
import { AcrylicModal } from '../../Common/MotionPrimitives';
import { formatCleanLocation } from '../../../utils/locationFormat';
import { resolveElementLabel } from '../../../utils/equipmentLabels';

const formatTag = (val) => {
  if (!val) return '';
  return String(val).replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
};

const resolveMoveLabel = (move) => {
  if (!move) return '';
  if (typeof move === 'string') return move.trim();
  return String(move.name || move.label || move.id || '').trim();
};

const isDisguisedUnverifiedEntry = (entry) => {
  if (!entry) return false;
  const stage = entry.unlock_stage || 'undiscovered';
  const isFullUnlocked = stage === 'verified' || stage === 'contained' || Boolean(entry.debug_revealed);
  if (isFullUnlocked) return false;
  return Boolean(
    entry.is_disguised ||
    entry.has_disguise ||
    entry.tradition_key === 'unknown' ||
    entry.form === 'unknown'
  );
};

const getStageBadge = (stage, t) => {
  switch (stage) {
    case 'contained':
      return {
        label: t('codex.contained', 'Contained'),
        icon: CheckCircle2,
        className: 'bg-emerald-950/70 text-emerald-200 border-emerald-600/60',
      };
    case 'verified':
      return {
        label: t('codex.verified', 'Verified'),
        icon: Shield,
        className: 'bg-cyan-950/70 text-cyan-200 border-cyan-600/60',
      };
    default:
      return {
        label: t('codex.sighted', 'Sighted'),
        icon: Eye,
        className: 'bg-amber-950/70 text-amber-200 border-amber-600/60',
      };
  }
};

const CodexEncyclopediaModal = ({
  isOpen,
  onClose,
  selection,
  scenario = 'anomalous_incursions',
  t,
}) => {
  if (!isOpen || !selection?.entry) return null;

  const { kind, entry } = selection;

  if (kind === 'site') {
    return (
      <AcrylicModal
        isOpen={isOpen}
        onClose={onClose}
        label={entry.name || t('codex.quarantine_sites', 'Quarantine Sites')}
        maxWidthClass="max-w-xl"
        zIndexClass="z-[60]"
      >
        <div className="px-4 py-3 border-b border-fantasy-border/35 flex items-start justify-between gap-3 shrink-0">
          <div className="min-w-0 flex-1 space-y-1">
            <div className="flex flex-wrap items-center gap-1.5">
              <AlertTriangle size={15} className="text-amber-300 shrink-0" aria-hidden="true" />
              <h2 className="font-bold text-sm sm:text-base text-gray-100 leading-snug break-words">
                {entry.name}
              </h2>
              {entry.badge && (
                <span className="hk-chip text-[11px] font-mono border border-fantasy-border/55 text-gray-200">
                  {entry.badge}
                </span>
              )}
            </div>
            {(entry.horror_subgenre || entry.element) && (
              <div className="flex flex-wrap items-center gap-1.5 text-xs text-gray-300 font-mono">
                {entry.horror_subgenre && <span>{formatTag(entry.horror_subgenre)}</span>}
                {entry.element && (
                  <span className="hk-chip text-[11px] bg-amber-950/50 text-amber-200 border border-amber-700/50">
                    {resolveElementLabel(t, entry.element, scenario)}
                  </span>
                )}
              </div>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label={t('common.close', 'Close')}
            title={t('common.close', 'Close')}
            className="hk-icon-btn h-8 min-w-8 shrink-0"
          >
            <X size={16} aria-hidden="true" />
          </button>
        </div>

        <div className="flex-initial min-h-0 overflow-y-auto overscroll-contain p-4 space-y-1 text-xs">
          {entry.domain_rule_name && (
            <section className="hk-flat-section">
              <span className="text-[11px] font-mono uppercase text-amber-300 font-semibold block mb-1">
                {t('codex.domain_rule_label', 'Domain Rule')}
              </span>
              <p className="text-xs text-gray-100 font-medium leading-snug">{entry.domain_rule_name}</p>
            </section>
          )}
          {entry.ambient_summary && (
            <section className="hk-flat-section">
              <p className="text-xs text-gray-200 leading-relaxed">{entry.ambient_summary}</p>
            </section>
          )}
        </div>
      </AcrylicModal>
    );
  }

  if (kind === 'vault' || kind === 'field_log') {
    const isVault = kind === 'vault';
    const title = isVault
      ? (entry.entity_name || entry.name || t('codex.sealed_anomaly', 'Sealed Anomaly'))
      : (entry.is_disguised
          ? (entry.public_name || t('scene.uncanny_stranger', 'Uncanny Stranger'))
          : (entry.name || t('codex.unknown_anomaly', 'Unknown Anomaly')));
    const statusBadge = isVault
      ? formatTag(entry.resolution_method || entry.resolution_mode || 'Vaulted')
      : formatTag(entry.status || 'sighted');
    const loc = isVault ? (entry.captured_at || entry.location) : entry.location;

    return (
      <AcrylicModal
        isOpen={isOpen}
        onClose={onClose}
        label={title}
        maxWidthClass="max-w-xl"
        zIndexClass="z-[60]"
      >
        <div className="px-4 py-3 border-b border-fantasy-border/35 flex items-start justify-between gap-3 shrink-0">
          <div className="min-w-0 flex-1 space-y-1">
            <div className="flex flex-wrap items-center gap-1.5">
              <h2 className="font-bold text-sm sm:text-base text-gray-100 leading-snug break-words">
                {title}
              </h2>
              <span
                className={`hk-chip text-[11px] font-mono uppercase border ${
                  isVault
                    ? 'bg-emerald-950/75 text-emerald-200 border-emerald-600/55'
                    : 'text-gray-200 border-fantasy-border/55'
                }`}
              >
                {statusBadge}
              </span>
              {!isVault && entry.codex_id && !entry.is_disguised && (
                <span className="hk-chip text-[11px] font-mono bg-amber-950/70 text-amber-200 border border-amber-700/50">
                  {t('codex.folklore_badge', 'Folklore')}
                </span>
              )}
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label={t('common.close', 'Close')}
            title={t('common.close', 'Close')}
            className="hk-icon-btn h-8 min-w-8 shrink-0"
          >
            <X size={16} aria-hidden="true" />
          </button>
        </div>

        <div className="flex-initial min-h-0 overflow-y-auto overscroll-contain p-4 space-y-1 text-xs">
          {loc && (
            <section className="hk-flat-section flex items-center gap-1.5 text-xs text-gray-200">
              <MapPin size={13} className="text-fantasy-accent shrink-0" aria-hidden="true" />
              <span>{formatCleanLocation(loc)}</span>
            </section>
          )}
          {entry.vault_facility && (
            <section className="hk-flat-section text-xs text-gray-200">
              <strong className="text-gray-300">{t('codex.vault_facility_label', 'Vault Facility')}:</strong>{' '}
              {entry.vault_facility}
            </section>
          )}
          {entry.category_tag && (
            <section className="hk-flat-section text-xs text-gray-200">
              <strong className="text-gray-300">{t('codex.category_label', 'Category')}:</strong>{' '}
              {formatTag(entry.category_tag)}
            </section>
          )}
        </div>
      </AcrylicModal>
    );
  }

  // Folklore Codex Entry Full View
  const stage = entry.unlock_stage || 'undiscovered';
  const stageMeta = getStageBadge(stage, t);
  const StageIcon = stageMeta.icon;
  const isFullUnlocked = stage === 'verified' || stage === 'contained' || Boolean(entry.debug_revealed);
  const isDisguisedCard = isDisguisedUnverifiedEntry(entry);
  const displayName = isDisguisedCard
    ? (
        entry.public_name ||
        entry.disguise_alias ||
        (entry.is_disguised ? t('scene.uncanny_stranger', 'Uncanny Stranger') : entry.name)
      )
    : entry.name;
  const combatRoleKey = String(entry.combat_role || '').trim().toLowerCase();
  const combatRoleLabel = combatRoleKey && combatRoleKey !== 'unknown'
    ? t(`bestiary.roles.${combatRoleKey}`, { defaultValue: formatTag(combatRoleKey) })
    : '';
  const relicLabel = String(
    entry.weapon_relic_profile?.display_name ||
    entry.weapon_relic_profile?.name ||
    entry.relic_gear_name ||
    ''
  ).trim();
  const observedMoves = isFullUnlocked && Array.isArray(entry.observed_moves)
    ? entry.observed_moves.map(resolveMoveLabel).filter(Boolean)
    : [];
  const resistances = isFullUnlocked && Array.isArray(entry.resistances) ? entry.resistances.filter(Boolean) : [];
  const immunities = isFullUnlocked && Array.isArray(entry.immunities) ? entry.immunities.filter(Boolean) : [];
  const weaknesses = isFullUnlocked && Array.isArray(entry.weaknesses) ? entry.weaknesses.filter(Boolean) : [];

  return (
    <AcrylicModal
      isOpen={isOpen}
      onClose={onClose}
      label={displayName || t('codex.encyclopedia_entry', 'Archive Entry')}
      maxWidthClass="max-w-2xl"
      zIndexClass="z-[60]"
    >
      {/* Header */}
      <div className="px-4 py-3 border-b border-fantasy-border/35 flex items-start justify-between gap-3 shrink-0">
        <div className="min-w-0 flex-1 space-y-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <StageIcon size={16} className="text-amber-300 shrink-0" aria-hidden="true" />
            <h2 className="font-rpg font-bold text-sm sm:text-base text-gray-100 leading-snug break-words">
              {displayName}
            </h2>
            <span className={`hk-chip text-[11px] font-mono uppercase border font-semibold ${stageMeta.className}`}>
              {stageMeta.label}
            </span>
            {(entry.is_currently_contracted || entry.contracted_ever) && !isDisguisedCard && (
              <span
                className={`hk-chip text-[11px] font-mono border font-semibold ${
                  entry.is_currently_contracted
                    ? 'bg-rose-950/85 text-rose-200 border-rose-500/65'
                    : 'bg-emerald-950/75 text-emerald-200 border-emerald-600/60'
                }`}
              >
                {entry.is_currently_contracted ? t('contracts.currently_bound', 'Active Pact') : t('contracts.contracted_badge', 'Contracted')}
              </span>
            )}
            {entry.folklore_recognition_active && !isDisguisedCard && (
              <span
                className="hk-chip text-[11px] font-mono bg-purple-950/80 text-purple-200 border border-purple-600/60 font-semibold"
                title={t('codex.verification_tooltip', 'Prior verification reduces Stage 1 clue requirement by 1 on future encounters')}
              >
                {t('codex.folklore_recognition', 'Recognition (-1 Clue)')}
              </span>
            )}
          </div>

          {!isDisguisedCard && (
            <div className="text-xs text-gray-300 flex flex-wrap items-center gap-1.5">
              {entry.subtitle && <span className="italic text-amber-200">{entry.subtitle}</span>}
              {entry.subtitle && entry.tradition_label && <span aria-hidden="true">•</span>}
              {entry.tradition_label && <span className="font-mono">{entry.tradition_label}</span>}
              {entry.uniqueness === 'singular' && (
                <span className="hk-chip text-[11px] font-mono bg-rose-950/60 text-rose-200 border border-rose-700/55">
                  {t('codex.singular_legend', 'Singular Legend')}
                </span>
              )}
            </div>
          )}
        </div>

        <button
          type="button"
          onClick={onClose}
          aria-label={t('common.close', 'Close')}
          title={t('common.close', 'Close')}
          className="hk-icon-btn h-8 min-w-8 shrink-0"
        >
          <X size={16} aria-hidden="true" />
        </button>
      </div>

      {/* Body */}
      <div className="flex-initial min-h-0 overflow-y-auto overscroll-contain p-4 space-y-1 text-xs">
        {isFullUnlocked && (
          <div className="flex flex-wrap gap-1.5 pb-2">
            {combatRoleLabel && (
              <span className="hk-chip text-[11px] font-mono bg-cyan-950/65 text-cyan-200 border border-cyan-700/55">
                {t('codex.combat_role_label', 'Combat Role')}: {combatRoleLabel}
              </span>
            )}
            {relicLabel && (
              <span className="hk-chip text-[11px] font-mono bg-purple-950/65 text-purple-200 border border-purple-700/55">
                {relicLabel}
              </span>
            )}
            {entry.has_disguise && (
              <span className="hk-chip text-[11px] font-mono bg-purple-950/60 text-purple-200 border border-purple-700/50">
                {t('codex.tag_disguise', 'Disguise')}
              </span>
            )}
            {entry.has_tether && (
              <span className="hk-chip text-[11px] font-mono bg-amber-950/60 text-amber-200 border border-amber-700/50">
                {t('codex.tag_vessel_tether', 'Vessel Tether')}
              </span>
            )}
            {entry.has_dialogue_trap && (
              <span className="hk-chip text-[11px] font-mono bg-rose-950/60 text-rose-200 border border-rose-700/50">
                {t('codex.tag_riddle_trap', 'Riddle Trap')}
              </span>
            )}
            {entry.has_omen_paradox && (
              <span className="hk-chip text-[11px] font-mono bg-cyan-950/60 text-cyan-200 border border-cyan-700/50">
                {t('codex.tag_omen_paradox', 'Omen Paradox')}
              </span>
            )}
            {Array.isArray(entry.appeasement_tags) && entry.appeasement_tags.length > 0 && (
              <span className="hk-chip text-[11px] font-mono bg-emerald-950/60 text-emerald-200 border border-emerald-700/50">
                {t('codex.tag_offerings', 'Offerings')}
              </span>
            )}
          </div>
        )}

        {isDisguisedCard ? (
          <section className="hk-flat-section">
            <p className="text-xs text-gray-200 leading-relaxed italic">
              {entry.appearance || t('codex.veiled_appearance_fallback', 'A mundane facade masking an unverified silhouette.')}
            </p>
          </section>
        ) : (
          entry.appearance && (
            <section className="hk-flat-section space-y-1">
              <h3 className="text-[11px] font-mono uppercase text-amber-300 font-semibold">
                {t('codex.manifestation_form', 'Manifestation & Form')} ({formatTag(entry.type)} • {entry.form_label || formatTag(entry.form)})
              </h3>
              <p className="text-xs text-gray-200 leading-relaxed">{entry.appearance}</p>
            </section>
          )
        )}

        {entry.sensory_omen && (
          <section className="hk-flat-section space-y-1">
            <h3 className="text-[11px] font-mono uppercase text-amber-300 font-semibold">
              {t('codex.sensory_omen', 'Sensory Omen')}
            </h3>
            <p className="text-xs text-amber-100 leading-relaxed">{entry.sensory_omen}</p>
          </section>
        )}

        {!isFullUnlocked ? (
          <section className="hk-flat-section flex items-start gap-2 text-xs text-gray-200 leading-relaxed">
            <HelpCircle size={15} className="text-amber-300 shrink-0 mt-0.5" aria-hidden="true" />
            <span>
              {isDisguisedCard
                ? t(
                    'codex.veiled_sighted_hint',
                    'Identity obscured. Scan in combat, verify clues, or contain this anomaly to uncover its true name, origin, and elemental chart.'
                  )
                : t(
                    'codex.verify_hint',
                    'Scan in combat, deduce Stage 1 clues, or contain this entity to verify its full folklore classification, elemental chart, and taboo protocol.'
                  )}
            </span>
          </section>
        ) : (
          <>
            {entry.lore_summary && (
              <section className="hk-flat-section space-y-1">
                <h3 className="text-[11px] font-mono uppercase text-cyan-300 font-semibold">
                  {t('codex.folklore_archive_dossier', 'Folklore Archive Dossier')}
                </h3>
                <p className="text-xs text-gray-200 leading-relaxed">{entry.lore_summary}</p>
              </section>
            )}

            <section className="hk-flat-section space-y-2 font-mono">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5 text-xs">
                <div>
                  <span className="text-gray-300">{t('codex.behavior_label', 'Behavior')}: </span>
                  <span className="text-gray-100">
                    {formatTag(entry.disposition)}
                    {entry.temperament && entry.temperament !== 'unknown' ? ` (${formatTag(entry.temperament)})` : ''}
                  </span>
                </div>
                <div>
                  <span className="text-gray-300">{t('codex.mind_body_label', 'Mind / Body')}: </span>
                  <span className="text-gray-100">
                    {formatTag(entry.sapience)} • {formatTag(entry.physicality)}
                  </span>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-1.5">
                <span className="text-xs text-gray-300">{t('codex.element_label', 'Element')}:</span>
                <span className="hk-chip text-[11px] bg-amber-950/60 text-amber-200 border border-amber-700/50 font-semibold">
                  {entry.primary_element && entry.primary_element !== 'unknown'
                    ? resolveElementLabel(t, entry.primary_element, scenario)
                    : t('common.none', 'None')}
                </span>
              </div>

              <div className="flex flex-wrap items-center gap-1.5">
                <span className="text-xs text-gray-300">{t('codex.weaknesses_label', 'Weaknesses')}:</span>
                {weaknesses.length > 0 ? (
                  weaknesses.map((elem) => (
                    <span
                      key={`fw-${elem}`}
                      className="hk-chip text-[11px] bg-rose-950/65 text-rose-200 border border-rose-700/55 font-semibold"
                    >
                      {resolveElementLabel(t, elem, scenario)}
                    </span>
                  ))
                ) : (
                  <span className="text-xs text-gray-200">{t('common.none', 'None')}</span>
                )}
              </div>

              {resistances.length > 0 && (
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="text-xs text-gray-300">{t('codex.resistances_label', 'Resistances')}:</span>
                  {resistances.map((elem) => (
                    <span
                      key={`fr-${elem}`}
                      className="hk-chip text-[11px] bg-sky-950/65 text-sky-200 border border-sky-700/55"
                    >
                      {resolveElementLabel(t, elem, scenario)}
                    </span>
                  ))}
                </div>
              )}

              {immunities.length > 0 && (
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="text-xs text-gray-300">{t('codex.immunities_label', 'Immunities')}:</span>
                  {immunities.map((elem) => (
                    <span
                      key={`fi-${elem}`}
                      className="hk-chip text-[11px] bg-purple-950/65 text-purple-200 border border-purple-700/55"
                    >
                      {resolveElementLabel(t, elem, scenario)}
                    </span>
                  ))}
                </div>
              )}
            </section>

            {observedMoves.length > 0 && (
              <section className="hk-flat-section flex flex-wrap items-center gap-1.5 font-mono">
                <span className="text-xs text-amber-300 font-semibold">
                  {t('codex.observed_moves_label', 'Observed Signature Moves')}:
                </span>
                {observedMoves.map((mv) => (
                  <span
                    key={mv}
                    className="hk-chip text-[11px] bg-amber-950/55 text-amber-200 border border-amber-700/50"
                  >
                    {mv}
                  </span>
                ))}
              </section>
            )}

            {(entry.taboo_name || entry.containment_protocol) && (
              <section className="hk-flat-section space-y-1.5">
                <div className="font-mono font-semibold text-rose-200 flex items-center gap-1.5 uppercase text-[11px]">
                  <AlertTriangle size={12} className="shrink-0" aria-hidden="true" />
                  <span>{t('codex.taboo_label', 'Taboo')}: {entry.taboo_name || t('codex.classified_rule', 'Classified Rule')}</span>
                </div>
                {entry.taboo_rule && <p className="text-xs text-rose-100 leading-relaxed">{entry.taboo_rule}</p>}
                {entry.containment_protocol && (
                  <p className="text-xs text-emerald-100 leading-relaxed">
                    <span className="font-mono font-semibold text-emerald-300 uppercase text-[11px]">
                      {t('codex.protocol_label', 'Protocol')}:{' '}
                    </span>
                    {entry.containment_protocol}
                  </p>
                )}
              </section>
            )}

            {entry.tether_vessel && (
              <section className="hk-flat-section text-xs text-amber-100 leading-relaxed">
                <span className="font-mono font-semibold uppercase text-[11px] text-amber-300">
                  {t('codex.bound_vessel', 'Bound Vessel')}:{' '}
                </span>
                {entry.tether_vessel}
              </section>
            )}

            {entry.omen_paradox_rule && (
              <section className="hk-flat-section text-xs text-cyan-100 leading-relaxed">
                <span className="font-mono font-semibold uppercase text-[11px] text-cyan-300">
                  {t('codex.paradoxical_omen', 'Paradoxical Omen')}:{' '}
                </span>
                {entry.omen_paradox_rule}
              </section>
            )}

            {Array.isArray(entry.appeasement_tags) && entry.appeasement_tags.length > 0 && (
              <section className="hk-flat-section flex flex-wrap items-center gap-1.5 font-mono">
                <span className="text-xs text-emerald-300 font-semibold">{t('codex.offerings_wards', 'Offerings / Wards')}:</span>
                {entry.appeasement_tags.map((tag) => (
                  <span
                    key={tag}
                    className="hk-chip text-[11px] bg-emerald-950/60 text-emerald-200 border border-emerald-700/50"
                  >
                    {formatTag(tag)}
                  </span>
                ))}
              </section>
            )}

            {relicLabel && (
              <section className="hk-flat-section text-xs font-mono text-purple-200">
                {t('codex.relic_conversion', 'Canonical Relic Conversion')}:{' '}
                <strong className="text-purple-100">{relicLabel}</strong>
              </section>
            )}
          </>
        )}

        <section className="hk-flat-section flex items-center justify-between text-xs font-mono text-gray-300">
          <span>{t('codex.sightings_count', 'Sightings')}: {entry.sightings_count || 1}</span>
          <span>{t('codex.contained', 'Contained')}: {entry.contained_count || 0}</span>
        </section>
      </div>
    </AcrylicModal>
  );
};

export default CodexEncyclopediaModal;

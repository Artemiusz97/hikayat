import { useMemo } from 'react';
import { useTranslation } from 'react-i18next';
import { Briefcase, Building2, Eye, KeyRound, Landmark, Shield, Smartphone, Sparkles } from 'lucide-react';

export default function ScenarioStep({
  scenario,
  setScenario,
  activeFamily,
  familyRoots,
  familyVariants,
  familyRootOf,
  scenarios,
  availableTags,
  customTags,
  toggleCustomTag,
  isAnomalousHighSchool,
  isAnomalousIncursions,
  originMode,
  setOriginMode,
  studentGrade,
  setStudentGrade,
  startingFaction,
  setStartingFaction,
  factionFieldId,
  templates,
  attribute,
  setAttribute,
  combatArchetype,
  setCombatArchetype,
  abilityMedium,
  setAbilityMedium,
}) {
  const { t } = useTranslation();

  const anomalousFactionOptions = useMemo(() => [
    {
      id: 'public_agency',
      Icon: Landmark,
      isDefault: true,
      name: t('embark.faction_public_name', 'Public Containment Agency'),
      desc: t('embark.faction_public_desc', 'Daily Salary (₵50–₵300) • 50% HQ Shop Discount • Mandatory Daily Bounty • ₵0/0 Loot on Agency Bounties • Starts at Bureau HQ'),
    },
    {
      id: 'private_agency_1',
      Icon: Building2,
      isDefault: false,
      name: t('embark.faction_private_name', 'Corporate Containment Conglomerate'),
      desc: t('embark.faction_private_desc', 'Keep 100% Bounty Credits & Loot • Special Ordnance Vault (+35% Price) • Public Contracts Allowed • Mandatory Daily Bounty • Starts at Tower HQ'),
    },
    {
      id: 'private_agency_2',
      Icon: Briefcase,
      isDefault: false,
      name: t('embark.faction_private_2_name', 'Independent Private Agency'),
      desc: t('embark.faction_private_2_desc', 'Keep 100% Bounty Credits & Loot • Custom Gunsmith & Broker Armory (+35% Price) • Public Contracts Allowed • Mandatory Daily Bounty • Starts at Field Office HQ'),
    },
    {
      id: 'monastic_order',
      Icon: Sparkles,
      isDefault: false,
      name: t('embark.faction_monastic_name', 'Monastic Shrine Order'),
      desc: t('embark.faction_monastic_desc', '2–3 Free Sacred Items Daily • Keep Combat Loot (₵0 Order Fee) • Free Temple Healing • Mandatory Daily Bounty • Starts at Grand Temple'),
    },
    {
      id: 'cult_faction',
      Icon: Eye,
      isDefault: false,
      name: t('embark.faction_cult_name', 'Occult Cult Sanctum'),
      desc: t('embark.faction_cult_desc', '0.85x Reliquary Tithe • -50% Pact Offering Costs • +1 Daily Resonator Charge • Free Apotheca Extraction • Blacklisted from Licensed Agencies • Starts at Sanctum Threshold'),
    },
    {
      id: 'clandestine_faction',
      Icon: KeyRound,
      isDefault: false,
      name: t('embark.faction_clandestine_name', 'Clandestine Relic Syndicate'),
      desc: t('embark.faction_clandestine_desc', '+35% Syndicate Bounty Cash • +40% Fence Loot Resale • Auto-Revealed Anomaly Dossiers • +25% Harvest Credits • Blacklisted from Licensed Agencies • Starts at Vault Threshold'),
    },
    {
      id: 'freelancer',
      Icon: Smartphone,
      isDefault: false,
      name: t('embark.faction_freelancer_name', 'Independent Freelancer'),
      desc: t('embark.faction_freelancer_desc', 'No Mandatory Daily Quotas • Full Payouts on Public Contracts & Freelance App • Starts at Suburb Home'),
    },
  ], [t]);

  return (
    <section className="hk-flat-section space-y-3">
      <h3 className="text-xs uppercase tracking-wider font-bold text-gray-100 mb-2">{t('embark.origin_realm', '1. Origin Realm')}</h3>
      <select
        value={activeFamily}
        onChange={(e) => setScenario(e.target.value)}
        aria-label={t('embark.origin_realm', '1. Origin Realm')}
        className="w-full bg-fantasy-dark border border-fantasy-border p-2.5 rounded text-sm text-gray-100"
      >
        {familyRoots.map((s) => {
          const count = scenarios.filter((v) => familyRootOf(v) === s.key).length;
          return (
            <option key={s.key} value={s.key}>
              {s.emoji} {s.dropdown_label || s.display_name || s.name}
              {count > 1 ? ` · ${t('embark.variant_count', '{{count}} variants', { count })}` : ''}
            </option>
          );
        })}
        <option value="custom">{t('embark.custom_scenario_builder', '✨ Custom Scenario (Multi-Tag Builder)')}</option>
      </select>

      {familyVariants.length > 1 && (
        <div className="space-y-1.5">
          <div className="text-[11px] uppercase tracking-wider font-bold text-gray-300">
            {t('embark.scenario_variant', 'Variant')}
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2" role="radiogroup" aria-label={t('embark.scenario_variant', 'Variant')}>
            {familyVariants.map((v) => {
              const active = v.key === scenario;
              const extraTags = (v.variant_tags || []).map((tag) => availableTags.find((at) => (at.key || at.id) === tag)?.name || tag.replace(/_/g, ' '));
              return (
                <button
                  key={v.key}
                  type="button"
                  role="radio"
                  aria-checked={active}
                  onClick={() => setScenario(v.key)}
                  className={`p-2.5 rounded-lg border text-left transition-all ${
                    active
                      ? 'bg-indigo-600/30 border-indigo-400 text-white shadow-sm ring-1 ring-indigo-400'
                      : 'bg-black/40 border-fantasy-border/70 text-gray-300 hover:border-gray-500'
                  }`}
                >
                  <div className="text-xs font-bold flex items-center gap-1.5">
                    <span aria-hidden="true">{v.emoji}</span>
                    <span>{v.variant_label || v.display_name || v.name}</span>
                  </div>
                  <div className="text-[10px] text-gray-400 leading-tight mt-0.5">
                    {extraTags.length > 0 ? extraTags.join(' • ') : t('embark.variant_base_hint', 'Base experience')}
                  </div>
                </button>
              );
            })}
          </div>
        </div>
      )}

      {scenario !== 'custom' && scenarios.find((s) => s.key === scenario)?.description && (
        <p className="text-[11px] text-gray-400 leading-relaxed pt-0.5">
          {scenarios.find((s) => s.key === scenario)?.description}
        </p>
      )}

      {scenario === 'custom' && (
        <div className="space-y-3 pt-2">
          <div>
            <div className="text-[11px] uppercase tracking-wider font-bold text-gray-300 mb-1.5 flex items-center gap-1.5">
              <span>{t('embark.genres', 'Genres')}</span>
              <span className="text-[10px] text-gray-400 font-normal">{t('embark.select_genres_sub', '(select one or more)')}</span>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {availableTags
                .filter((tag) => tag.category === 'genre' || (!tag.category && !['grimdark', 'furry', 'nsfw', 'gore', 'non_combat'].includes(tag.key || tag.id)))
                .map((tag) => {
                  const tKey = tag.key || tag.id;
                  const active = customTags.includes(tKey);
                  return (
                    <button
                      key={tKey}
                      type="button"
                      onClick={() => toggleCustomTag(tKey)}
                      className={`px-2.5 py-1 rounded-full text-xs font-medium border transition-colors ${
                        active
                          ? 'bg-fantasy-accent/25 border-fantasy-accent text-fantasy-accent shadow-sm'
                          : 'bg-black/50 border-fantasy-border/60 text-gray-400 hover:text-gray-200'
                      }`}
                    >
                      {tag.name || tKey}
                    </button>
                  );
                })}
            </div>
          </div>

          <div>
            <div className="text-[11px] uppercase tracking-wider font-bold text-gray-300 mb-1.5 flex items-center gap-1.5">
              <span>{t('embark.tone_and_modifiers', 'Tone & Modifiers')}</span>
              <span className="text-[10px] text-gray-400 font-normal">{t('embark.tone_modifiers_sub', '(optional tone & rule toggles)')}</span>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {availableTags
                .filter((tag) => tag.category === 'modifier' || ['grimdark', 'furry', 'nsfw', 'gore', 'non_combat'].includes(tag.key || tag.id))
                .map((tag) => {
                  const tKey = tag.key || tag.id;
                  const active = customTags.includes(tKey);
                  const icon = tKey === 'nsfw' ? '🔞 ' : (tKey === 'gore' ? '🩸 ' : (tKey === 'furry' ? '🐾 ' : (tKey === 'non_combat' ? '🕊️ ' : (tKey === 'grimdark' ? '💀 ' : '✨ '))));
                  return (
                    <button
                      key={tKey}
                      type="button"
                      onClick={() => toggleCustomTag(tKey)}
                      className={`px-2.5 py-1 rounded-full text-xs font-medium border transition-colors ${
                        active
                          ? 'bg-amber-500/25 border-amber-500 text-amber-300 shadow-sm'
                          : 'bg-black/50 border-fantasy-border/60 text-gray-400 hover:text-gray-200'
                      }`}
                    >
                      {icon}{tag.name || tKey}
                    </button>
                  );
                })}
            </div>
          </div>
        </div>
      )}

      {isAnomalousHighSchool && (
        <div className="pt-3 mt-2 border-t border-indigo-800/40 bg-indigo-950/20 rounded-lg p-3 space-y-2">
          <div className="flex items-center justify-between">
            <span className="text-[11px] uppercase tracking-wider font-bold text-indigo-300 flex items-center gap-1.5">
              <span aria-hidden="true">🎒</span>
              <span>{t('embark.origin_mode_title', 'Operative Protocol & Background')}</span>
            </span>
            <span className="text-[10px] text-indigo-200/80">
              {originMode === 'student' ? t('embark.origin_student_tag', 'Student Special Agent (Campus & Freelance)') : t('embark.origin_adult_tag', 'Adult Agency Agent (Full Agency Operative)')}
            </span>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <button
              type="button"
              onClick={() => setOriginMode('student')}
              className={`p-2.5 rounded-lg border text-left flex items-center gap-2 transition-all ${
                originMode === 'student'
                  ? 'bg-indigo-600/30 border-indigo-400 text-white shadow-sm ring-1 ring-indigo-400'
                  : 'bg-black/40 border-fantasy-border/70 text-gray-300 hover:border-gray-500'
              }`}
            >
              <span className="text-base" aria-hidden="true">🎒</span>
              <div>
                <div className="text-xs font-bold">{t('embark.origin_student_label', 'Student Operative')}</div>
                <div className="text-[10px] text-gray-400 leading-tight">{t('embark.origin_student_hint', 'School classes & clubs by day, anomaly hunting by night')}</div>
              </div>
            </button>
            <button
              type="button"
              onClick={() => setOriginMode('adult')}
              className={`p-2.5 rounded-lg border text-left flex items-center gap-2 transition-all ${
                originMode === 'adult'
                  ? 'bg-amber-600/30 border-amber-400 text-white shadow-sm ring-1 ring-amber-400'
                  : 'bg-black/40 border-fantasy-border/70 text-gray-300 hover:border-gray-500'
              }`}
            >
              <span className="text-base" aria-hidden="true">🪪</span>
              <div>
                <div className="text-xs font-bold">{t('embark.origin_adult_label', 'Adult Field Agent')}</div>
                <div className="text-[10px] text-gray-400 leading-tight">{t('embark.origin_adult_hint', 'Full agency enlistment with adult protocols & clearance')}</div>
              </div>
            </button>
          </div>

          {originMode === 'student' && (
            <div className="pt-2 border-t border-indigo-800/30">
              <label className="block text-[10px] uppercase tracking-wider font-bold text-indigo-300 mb-1">
                {t('embark.student_grade_label', 'Academic Grade Year')}
              </label>
              <div className="grid grid-cols-4 gap-1.5">
                {['Freshman', 'Sophomore', 'Junior', 'Senior'].map((gr) => (
                  <button
                    key={gr}
                    type="button"
                    onClick={() => setStudentGrade(gr)}
                    className={`py-1.5 px-2 rounded text-xs font-bold text-center border transition-all ${
                      studentGrade === gr
                        ? 'bg-indigo-500/40 border-indigo-300 text-indigo-100 ring-1 ring-indigo-400'
                        : 'bg-black/30 border-fantasy-border/60 text-gray-300 hover:border-gray-400'
                    }`}
                  >
                    {gr}
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {isAnomalousIncursions && (
        <fieldset className="pt-3 mt-2 border-t border-fantasy-border/60 space-y-2">
          {(!isAnomalousHighSchool || originMode === 'adult') && (
            <>
              <legend className="text-[11px] uppercase tracking-wider font-bold text-fantasy-accent mb-0.5 flex items-center gap-1.5">
                <Shield size={13} aria-hidden="true" />
                <span>{t('embark.starting_faction_legend', 'Starting Faction Affiliation')}</span>
              </legend>
              <p className="text-[11px] text-gray-400 leading-snug">
                {t('embark.starting_faction_hint', 'Shapes your starting HQ, uniform loadout, daily mandates, merchant perks, and agent clearance.')}
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 pt-1">
                {anomalousFactionOptions.map((fac) => {
                  const optId = `${factionFieldId}-${fac.id}`;
                  const descId = `${factionFieldId}-${fac.id}-desc`;
                  const isSelected = startingFaction === fac.id;
                  const FacIcon = fac.Icon;
                  return (
                    <label
                      key={fac.id}
                      htmlFor={optId}
                      className={`min-h-[52px] p-3 rounded-lg border cursor-pointer flex items-start gap-2.5 transition-all has-[:focus-visible]:outline has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-fantasy-accent ${
                        isSelected
                          ? 'bg-fantasy-accent/15 border-fantasy-accent shadow-sm'
                          : 'bg-black/40 border-fantasy-border/70 hover:border-gray-500'
                      }`}
                    >
                      <input
                        type="radio"
                        id={optId}
                        name="starting_faction"
                        value={fac.id}
                        checked={isSelected}
                        onChange={() => setStartingFaction(fac.id)}
                        aria-describedby={descId}
                        className="mt-1 accent-amber-500 shrink-0"
                      />
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-1.5 flex-wrap">
                          <FacIcon size={13} aria-hidden="true" className={isSelected ? 'text-fantasy-accent shrink-0' : 'text-gray-400 shrink-0'} />
                          <span className={`text-xs font-bold ${isSelected ? 'text-amber-200' : 'text-gray-200'}`}>
                            {fac.name}
                          </span>
                          {fac.isDefault && (
                            <span className="px-1.5 py-0.5 rounded bg-fantasy-accent/20 border border-fantasy-accent/40 text-fantasy-accent text-[9px] uppercase font-mono">
                              {t('embark.default_badge', 'Default')}
                            </span>
                          )}
                        </div>
                        <p id={descId} className="text-[10px] text-gray-400 leading-relaxed mt-1">
                          {fac.desc}
                        </p>
                      </div>
                    </label>
                  );
                })}
              </div>
            </>
          )}

          <div className="pt-3 mt-2 border-t border-cyan-800/40 bg-cyan-950/15 rounded-lg p-3 space-y-2.5">
            <div className="flex items-center justify-between flex-wrap gap-1">
              <span className="text-[11px] uppercase tracking-wider font-bold text-cyan-300 flex items-center gap-1.5">
                <span aria-hidden="true">🧬</span>
                <span>{t('awakened.section_title', 'Awakened Resonance Attunement')}</span>
              </span>
              <span id={`${factionFieldId}-res-sub`} className="text-[10px] text-cyan-200/80">
                {t('awakened.section_subtitle', 'Lock your innate Attribute, Combat Archetype, and Ability Medium (5-Skill Kit)')}
              </span>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
              <div>
                <label htmlFor={`${factionFieldId}-attr`} className="block text-[10px] uppercase tracking-wider font-bold text-gray-300 mb-1">
                  {t('awakened.attribute_label', 'Resonance Attribute (9)')}
                </label>
                <select
                  id={`${factionFieldId}-attr`}
                  aria-describedby={`${factionFieldId}-res-sub`}
                  value={attribute}
                  onChange={(e) => setAttribute(e.target.value)}
                  className="w-full bg-fantasy-dark border border-cyan-800/60 p-2 rounded text-xs text-gray-100 focus:outline-none focus:border-cyan-400"
                >
                  {(templates?.anomalous_attributes?.length ? templates.anomalous_attributes : ['fire', 'water', 'wind', 'earth', 'ice', 'electric', 'bio', 'physical', 'aether']).map((attrKey) => (
                    <option key={attrKey} value={attrKey}>
                      {t(`awakened.attrs.${attrKey}`, attrKey.toUpperCase())}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label htmlFor={`${factionFieldId}-arch`} className="block text-[10px] uppercase tracking-wider font-bold text-gray-300 mb-1">
                  {t('awakened.archetype_label', 'Combat Archetype (4)')}
                </label>
                <select
                  id={`${factionFieldId}-arch`}
                  aria-describedby={`${factionFieldId}-res-sub`}
                  value={combatArchetype}
                  onChange={(e) => setCombatArchetype(e.target.value)}
                  className="w-full bg-fantasy-dark border border-cyan-800/60 p-2 rounded text-xs text-gray-100 focus:outline-none focus:border-cyan-400"
                >
                  {(templates?.combat_archetypes?.length ? templates.combat_archetypes : ['vanguard', 'catalyst', 'breaker', 'warden']).map((archKey) => (
                    <option key={archKey} value={archKey}>
                      {t(`awakened.archetypes.${archKey}`, archKey.toUpperCase())}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label htmlFor={`${factionFieldId}-med`} className="block text-[10px] uppercase tracking-wider font-bold text-gray-300 mb-1">
                  {t('awakened.medium_label', 'Ability Medium (4)')}
                </label>
                <select
                  id={`${factionFieldId}-med`}
                  aria-describedby={`${factionFieldId}-res-sub`}
                  value={abilityMedium}
                  onChange={(e) => setAbilityMedium(e.target.value)}
                  className="w-full bg-fantasy-dark border border-cyan-800/60 p-2 rounded text-xs text-gray-100 focus:outline-none focus:border-cyan-400"
                >
                  {(templates?.ability_mediums?.length ? templates.ability_mediums : ['direct_manifestation', 'ordnance_imbuement', 'somatic_overdrive', 'autonomous_construct']).map((medKey) => (
                    <option key={medKey} value={medKey}>
                      {t(`awakened.mediums.${medKey}`, medKey)}
                    </option>
                  ))}
                </select>
              </div>
            </div>
          </div>
        </fieldset>
      )}
    </section>
  );
}

import { useId, useMemo } from 'react';
import { useTranslation } from 'react-i18next';
import { RefreshCw, Sparkles, Wand2 } from 'lucide-react';
import {
  REAR_SIZE_OPTIONS,
  classifyAssetSizeTierClient,
  classifyRearSizeTierClient,
  formatAssetTexture,
  formatRearSizeLabel,
  formatRearTexture,
  getAllowedRearTextureOptions,
  getAllowedTextureOptions,
  getSpeciesSurfaceClient,
  healRearTextureForSelection,
  healTextureForSelection,
  isMaleGender,
  rollClientAssetTexture,
  rollClientRearTexture,
} from '../../../utils/anatomyOptions';
import { BREAST_SIZE_LABELS, PENIS_SIZE_LABELS, STAT_KEYS, isChildAgeGroup } from './useEmbarkationState';

const CANONICAL_EQUIPMENT_SLOTS = [
  'Main Weapon',
  'Off-Hand Weapon',
  'Shield',
  'Armor',
  'Head',
  'Face',
  'Outer Top',
  'Inner Top',
  'Bottom',
  'Gloves',
  'Shoes',
  'Bra',
  'Underwear',
  'Accessory 1',
  'Accessory 2',
  'Accessory 3',
  'Accessory 4',
  'Accessory 5',
];

const CANONICAL_SLOT_INDEX = Object.fromEntries(
  CANONICAL_EQUIPMENT_SLOTS.map((slotName, idx) => [slotName, idx])
);

export default function StartingGearStep({
  character,
  classMode,
  setClassMode,
  charClass,
  setCharClass,
  customClassName,
  setCustomClassName,
  customClassDesc,
  setCustomClassDesc,
  activeClassesMap,
  activeClassInfo,
  isNonCombat,
  weaponMode,
  setWeaponMode,
  startingWeapon,
  setStartingWeapon,
  customWeaponName,
  setCustomWeaponName,
  customWeaponDesc,
  setCustomWeaponDesc,
  weaponArchetypeOverride,
  setWeaponArchetypeOverride,
  weaponArchetypeOptions = [],
  weaponProfile,
  previewingWeapon,
  weaponsList,
  weaponsDisplayMap,
  displayedOutfitLoadout,
  regeneratingGear,
  handleRegenerateEquipment,
  stats,
  pointsRemaining,
  handleApplyPreset,
  adjustStat,
  templates,
  isAnomalousIncursions,
  attribute,
  setAttribute,
  combatArchetype,
  setCombatArchetype,
  abilityMedium,
  setAbilityMedium,
  isNsfw,
  isMale,
  feralRearExcluded,
  breastSize,
  setBreastSize,
  penisSize,
  setPenisSize,
  assetTexture,
  setAssetTexture,
  rearSize,
  setRearSize,
  rearTexture,
  setRearTexture,
  anatomyExpanded,
  setAnatomyExpanded,
}) {
  const { t } = useTranslation();
  const fieldId = useId();

  const isChild = useMemo(() => {
    const topAge = character?.age_group != null ? String(character.age_group).trim() : '';
    const appAge = character?.appearance?.age_group != null ? String(character.appearance.age_group).trim() : '';
    return isChildAgeGroup(topAge || appAge);
  }, [character?.age_group, character?.appearance?.age_group]);

  const effMale = typeof isMale === 'boolean' ? isMale : isMaleGender(character?.gender);

  const orderedLoadoutEntries = useMemo(() => {
    const entries = Object.entries(displayedOutfitLoadout || {}).filter(([slot, item]) => {
      if (!item || !(item.display_name || item.name)) return false;
      if (isNonCombat && ['Weapon', 'Main Weapon', 'Off-Hand Weapon', 'Shield', 'Armor'].includes(slot)) {
        return false;
      }
      if (slot === 'Bra' || slot === 'Underwear') {
        if (isChild || !isNsfw) return false;
        if (slot === 'Bra' && effMale) return false;
      }
      return true;
    });
    return entries.sort(([slotA], [slotB]) => {
      const idxA = Object.prototype.hasOwnProperty.call(CANONICAL_SLOT_INDEX, slotA)
        ? CANONICAL_SLOT_INDEX[slotA]
        : Number.MAX_SAFE_INTEGER;
      const idxB = Object.prototype.hasOwnProperty.call(CANONICAL_SLOT_INDEX, slotB)
        ? CANONICAL_SLOT_INDEX[slotB]
        : Number.MAX_SAFE_INTEGER;
      if (idxA !== idxB) return idxA - idxB;
      return slotA.localeCompare(slotB);
    });
  }, [displayedOutfitLoadout, isNonCombat, isChild, isNsfw, effMale]);

  const formatSlotLabel = (slotName) => {
    const key = String(slotName || '').trim().toLowerCase().replace(/[\s-]+/g, '_');
    return key ? t(`inventory.${key}`, slotName) : slotName;
  };

  const embarkSizeTier = isMale
    ? classifyAssetSizeTierClient(penisSize, true)
    : classifyAssetSizeTierClient(breastSize, false);
  const allowedEmbarkTextures = getAllowedTextureOptions(isMale, embarkSizeTier);
  const embarkRearTier = classifyRearSizeTierClient(rearSize);
  const allowedEmbarkRearTextures = getAllowedRearTextureOptions(embarkRearTier);
  const embarkSpeciesSurface = getSpeciesSurfaceClient(character?.race, character?.appearance?.skin_type);

  const weaponProfileParts = useMemo(() => {
    if (!weaponProfile || typeof weaponProfile !== 'object') return [];
    const parts = [];
    const arch = weaponProfile.archetype_label || weaponProfile.archetype;
    if (arch) parts.push(String(arch));
    if (weaponProfile.handedness) parts.push(String(weaponProfile.handedness));
    const rawDmg = weaponProfile.damage_types;
    let dmgText = '';
    if (Array.isArray(rawDmg)) {
      dmgText = rawDmg.filter(Boolean).join('/');
    } else if (rawDmg && typeof rawDmg === 'object') {
      const entries = Object.entries(rawDmg)
        .filter(([, weight]) => Number(weight) > 0)
        .sort((a, b) => Number(b[1]) - Number(a[1]));
      dmgText = entries
        .map(([k, w]) => (entries.length > 1 && Number(w) < 1 ? `${Math.round(Number(w) * 100)}% ${k}` : k))
        .join(' / ');
    } else if (typeof rawDmg === 'string' && rawDmg.trim()) {
      dmgText = rawDmg.trim();
    }
    if (dmgText) parts.push(dmgText);
    if (weaponProfile.multiplier !== undefined && weaponProfile.multiplier !== null && weaponProfile.multiplier !== '') {
      parts.push(`${weaponProfile.multiplier}x`);
    }
    const traits = Array.isArray(weaponProfile.special_traits)
      ? weaponProfile.special_traits.filter(Boolean)
      : [];
    const extraTags = Array.isArray(weaponProfile.tags)
      ? weaponProfile.tags.filter((tg) => tg && !traits.includes(tg))
      : [];
    const combinedTraits = [...traits, ...extraTags].slice(0, 3);
    if (combinedTraits.length > 0) parts.push(combinedTraits.join(', '));
    return parts;
  }, [weaponProfile]);

  const primaryAnatomyLabel = isMale
    ? t(PENIS_SIZE_LABELS[penisSize]?.[0] || 'character.penis_average', PENIS_SIZE_LABELS[penisSize]?.[1] || penisSize)
    : t(BREAST_SIZE_LABELS[breastSize]?.[0] || 'character.breast_proportional', BREAST_SIZE_LABELS[breastSize]?.[1] || breastSize);

  const primaryTextureLabel = assetTexture
    ? formatAssetTexture(assetTexture, isMale, t)
    : t('embark.anatomy_texture_auto', 'Texture auto-assigned');

  const rearSummaryLabel = !feralRearExcluded
    ? `${t('anatomy.rear_size', 'Rear')}: ${formatRearSizeLabel(rearSize, t) || rearSize} (${rearTexture ? formatRearTexture(rearTexture, t) : t('embark.anatomy_texture_auto', 'Texture auto-assigned')})`
    : '';

  return (
    <div className="space-y-4">
      {isAnomalousIncursions && (
        <section className="rounded-xl border border-cyan-800/45 bg-cyan-950/15 p-3 space-y-2.5">
          <div className="text-[11px] uppercase tracking-wider font-bold text-cyan-300 flex items-center gap-1.5">
            <span aria-hidden="true">🧬</span>
            <span>{t('embark.awakened_resonance_title', 'Awakened Resonance')}</span>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
            <div>
              <label htmlFor={`${fieldId}-attr`} className="block text-[10px] uppercase tracking-wider font-bold text-gray-300 mb-1">
                {t('embark.resonance_attribute', 'Attribute')}
              </label>
              <select
                id={`${fieldId}-attr`}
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
              <label htmlFor={`${fieldId}-arch`} className="block text-[10px] uppercase tracking-wider font-bold text-gray-300 mb-1">
                {t('embark.resonance_archetype', 'Archetype')}
              </label>
              <select
                id={`${fieldId}-arch`}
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
              <label htmlFor={`${fieldId}-med`} className="block text-[10px] uppercase tracking-wider font-bold text-gray-300 mb-1">
                {t('embark.resonance_medium', 'Medium')}
              </label>
              <select
                id={`${fieldId}-med`}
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
        </section>
      )}

      <section className="hk-flat-section grid grid-cols-1 md:grid-cols-2 gap-5">
        <div className="space-y-4 min-w-0">
          {/* Class / Profession */}
          <div className="space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-xs uppercase tracking-wider font-bold text-gray-100">
                {t('embark.class_and_loadout', 'Class & Profession')}
              </h3>
              <div
                role="group"
                aria-label={t('embark.class_and_loadout', 'Class & Profession')}
                className="inline-flex rounded-lg border border-fantasy-border/60 bg-black/50 p-0.5"
              >
                <button
                  type="button"
                  aria-pressed={classMode === 'preset'}
                  onClick={() => setClassMode('preset')}
                  className={`px-2.5 py-0.5 rounded-md text-[11px] font-semibold transition-colors ${
                    classMode === 'preset'
                      ? 'bg-fantasy-accent text-black'
                      : 'text-gray-300 hover:text-white'
                  }`}
                >
                  {t('embark.mode_preset', 'Preset')}
                </button>
                <button
                  type="button"
                  aria-pressed={classMode === 'custom'}
                  onClick={() => setClassMode('custom')}
                  className={`px-2.5 py-0.5 rounded-md text-[11px] font-semibold transition-colors ${
                    classMode === 'custom'
                      ? 'bg-fantasy-accent text-black'
                      : 'text-gray-300 hover:text-white'
                  }`}
                >
                  {t('embark.mode_custom', 'Custom')}
                </button>
              </div>
            </div>

            {classMode === 'preset' ? (
              <>
                <select
                  aria-label={t('embark.class_and_loadout', 'Class & Profession')}
                  value={charClass}
                  onChange={(e) => setCharClass(e.target.value)}
                  className="w-full bg-fantasy-dark border border-fantasy-border p-2 rounded text-sm text-gray-100"
                >
                  {Object.keys(activeClassesMap).map((cls) => (
                    <option key={cls} value={cls}>{activeClassesMap[cls]?.display_name || cls}</option>
                  ))}
                </select>
                {activeClassInfo?.description && (
                  <p className="text-[11px] text-gray-400 leading-relaxed">
                    {activeClassInfo.description}
                  </p>
                )}
              </>
            ) : (
              <div className="space-y-2">
                <input
                  type="text"
                  value={customClassName}
                  onChange={(e) => setCustomClassName(e.target.value)}
                  aria-label={t('embark.custom_class_name', 'Profession Name')}
                  placeholder={t('embark.custom_class_placeholder', 'e.g. Rune Cartographer, Relic Broker...')}
                  maxLength={60}
                  className="w-full bg-fantasy-dark border border-fantasy-border p-2 rounded text-sm text-gray-100 focus:outline-none focus:border-fantasy-accent"
                />
                <textarea
                  rows={2}
                  value={customClassDesc}
                  onChange={(e) => setCustomClassDesc(e.target.value)}
                  aria-label={t('embark.custom_class_desc', 'Specialty / Background')}
                  placeholder={t('embark.custom_class_desc_placeholder', 'Optional specialty, training, or background...')}
                  maxLength={240}
                  className="w-full bg-fantasy-dark border border-fantasy-border p-2 rounded text-xs text-gray-100 focus:outline-none focus:border-fantasy-accent resize-y"
                />
              </div>
            )}
          </div>

          {/* Starting Weapon */}
          {!isNonCombat && (
            <div className="space-y-2 pt-2 border-t border-fantasy-border/40">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <label className="text-[11px] uppercase tracking-wider font-bold text-gray-300">
                  {t('embark.starting_weapon', 'Starting Weapon')}
                </label>
                <div
                  role="group"
                  aria-label={t('embark.starting_weapon', 'Starting Weapon')}
                  className="inline-flex rounded-lg border border-fantasy-border/60 bg-black/50 p-0.5"
                >
                  <button
                    type="button"
                    aria-pressed={weaponMode === 'preset'}
                    onClick={() => setWeaponMode('preset')}
                    className={`px-2.5 py-0.5 rounded-md text-[11px] font-semibold transition-colors ${
                      weaponMode === 'preset'
                        ? 'bg-fantasy-accent text-black'
                        : 'text-gray-300 hover:text-white'
                    }`}
                  >
                    {t('embark.mode_preset', 'Preset')}
                  </button>
                  <button
                    type="button"
                    aria-pressed={weaponMode === 'custom'}
                    onClick={() => setWeaponMode('custom')}
                    className={`px-2.5 py-0.5 rounded-md text-[11px] font-semibold transition-colors ${
                      weaponMode === 'custom'
                        ? 'bg-fantasy-accent text-black'
                        : 'text-gray-300 hover:text-white'
                    }`}
                  >
                    {t('embark.mode_custom', 'Custom')}
                  </button>
                </div>
              </div>

              {weaponMode === 'preset' ? (
                <select
                  aria-label={t('embark.starting_weapon', 'Starting Weapon')}
                  value={startingWeapon}
                  onChange={(e) => setStartingWeapon(e.target.value)}
                  className="w-full bg-fantasy-dark border border-fantasy-border p-2 rounded text-xs text-gray-100"
                >
                  {weaponsList.map((w) => <option key={w} value={w}>{weaponsDisplayMap[w] || w}</option>)}
                </select>
              ) : (
                <div className="space-y-2">
                  <input
                    type="text"
                    value={customWeaponName}
                    onChange={(e) => setCustomWeaponName(e.target.value)}
                    aria-label={t('embark.custom_weapon_name', 'Weapon Name')}
                    placeholder={t('embark.custom_weapon_placeholder', 'e.g. Obsidian Halberd, Silver Pendulum...')}
                    maxLength={60}
                    className="w-full bg-fantasy-dark border border-fantasy-border p-2 rounded text-xs text-gray-100 focus:outline-none focus:border-fantasy-accent"
                  />
                  <input
                    type="text"
                    value={customWeaponDesc}
                    onChange={(e) => setCustomWeaponDesc(e.target.value)}
                    aria-label={t('embark.custom_weapon_desc', 'Appearance / Traits')}
                    placeholder={t('embark.custom_weapon_desc_placeholder', 'Optional appearance, material, or traits...')}
                    maxLength={180}
                    className="w-full bg-fantasy-dark border border-fantasy-border p-2 rounded text-xs text-gray-100 focus:outline-none focus:border-fantasy-accent"
                  />
                  <select
                    aria-label={t('embark.weapon_base_type', 'Base Type')}
                    value={weaponArchetypeOverride}
                    onChange={(e) => setWeaponArchetypeOverride(e.target.value)}
                    className="w-full bg-fantasy-dark border border-fantasy-border p-2 rounded text-xs text-gray-100"
                  >
                    <option value="">{t('embark.weapon_auto_detect', 'Base Type: Auto-detect')}</option>
                    {weaponArchetypeOptions.map((opt) => (
                      <option key={opt.key} value={opt.key}>
                        {opt.label}{opt.handedness ? ` (${opt.handedness})` : ''}
                      </option>
                    ))}
                  </select>
                </div>
              )}

              {(previewingWeapon || weaponProfileParts.length > 0) && (
                <div
                  data-testid="weapon-profile-strip"
                  className="px-2.5 py-1.5 rounded-lg bg-black/45 border border-fantasy-border/50 text-[11px] text-amber-200/90 flex flex-wrap items-center gap-x-2 gap-y-0.5 leading-snug"
                >
                  {previewingWeapon && weaponProfileParts.length === 0 ? (
                    <span className="text-gray-400 italic">
                      {t('embark.weapon_profile_loading', 'Analyzing weapon profile...')}
                    </span>
                  ) : (
                    weaponProfileParts.map((part, idx) => (
                      <span key={`${part}-${idx}`} className="inline-flex items-center gap-2">
                        {idx > 0 && <span aria-hidden="true" className="text-gray-500">•</span>}
                        <span>{part}</span>
                      </span>
                    ))
                  )}
                </div>
              )}
            </div>
          )}
        </div>

        {/* Right Column: Stats */}
        <div className="min-w-0 md:border-l md:border-fantasy-border/35 md:pl-5">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
            <h3 className="text-xs uppercase tracking-wider font-bold text-gray-100">
              {t('embark.free_stats', 'Stats')}
            </h3>
            <span className="px-2 py-0.5 bg-gray-500/15 text-fantasy-accent border border-fantasy-border/40 text-[10px] font-mono rounded-lg">
              {t('embark.pts_left', '{{count}} pts left', { count: pointsRemaining })}
            </span>
          </div>

          <button
            type="button"
            onClick={handleApplyPreset}
            className="w-full mb-3 py-1.5 px-2 rounded border border-fantasy-accent/50 text-fantasy-accent text-[11px] font-semibold bg-fantasy-accent/10 hover:bg-fantasy-accent/20 transition-colors"
          >
            {t('embark.apply_class_rec', 'Apply Class Rec')}
          </button>

          <div className="space-y-1.5">
            {STAT_KEYS.map((s) => {
              const medMap = templates?.medium_stat_synergy || {
                direct_manifestation: ['INT', 'CHA'],
                ordnance_imbuement: ['PER', 'STR', 'AGI'],
                somatic_overdrive: ['STR', 'AGI', 'END'],
                autonomous_construct: ['INT', 'PER', 'END'],
              };
              const isSynergyStat = isAnomalousIncursions && (medMap[abilityMedium] || []).includes(s.code);
              return (
                <div key={s.key} className={`flex items-center justify-between bg-black/40 border p-1.5 rounded ${isSynergyStat ? 'border-cyan-500/60 bg-cyan-950/20' : 'border-fantasy-border/50'}`}>
                  <div className="flex flex-wrap items-center gap-1.5 min-w-0">
                    <span className="text-xs font-bold text-gray-300 w-10 shrink-0">{s.code}</span>
                    {isSynergyStat && (
                      <span className="text-[9px] px-1.5 py-0.5 rounded bg-cyan-500/20 text-cyan-300 border border-cyan-500/40 font-mono uppercase">
                        ⚡ {t('embark.synergy_short', 'Synergy')}
                      </span>
                    )}
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <button type="button" onClick={() => adjustStat(s.key, -1)} disabled={stats[s.key] <= 1} className="w-6 h-6 bg-black border border-fantasy-border rounded text-gray-300">-</button>
                    <span className="w-4 text-center font-mono text-sm text-fantasy-accent">{stats[s.key]}</span>
                    <button type="button" onClick={() => adjustStat(s.key, 1)} disabled={pointsRemaining <= 0 || stats[s.key] >= 10} className="w-6 h-6 bg-black border border-fantasy-border rounded text-gray-300">+</button>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      </section>

      {/* Starting Outfit & Gear (NO duplicate Weapon card) */}
      <section className="pt-3 border-t border-fantasy-border/50 space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-[11px] uppercase tracking-wider font-bold text-gray-300">
            {t('embark.starting_outfit_gear', 'Starting Outfit & Gear')}
          </span>
          <div className="flex flex-wrap items-center gap-2">
            {classMode === 'custom' && (
              <button
                type="button"
                onClick={() => handleRegenerateEquipment({ useAiCustomGear: true })}
                disabled={regeneratingGear}
                className="px-2.5 py-1 rounded bg-indigo-500/15 hover:bg-indigo-500/25 border border-indigo-400/50 text-indigo-200 text-[11px] font-semibold flex items-center gap-1 transition-colors disabled:opacity-50"
              >
                <Wand2 size={11} aria-hidden="true" />
                <span>{t('embark.ai_theme_gear', 'AI Theme Gear')}</span>
              </button>
            )}
            <button
              type="button"
              onClick={() => handleRegenerateEquipment({ useAiCustomGear: false })}
              disabled={regeneratingGear}
              className="px-2.5 py-1 rounded bg-fantasy-accent/15 hover:bg-fantasy-accent/25 border border-fantasy-accent/50 text-fantasy-accent text-[11px] font-semibold flex items-center gap-1 transition-colors disabled:opacity-50"
            >
              <RefreshCw size={11} className={regeneratingGear ? 'animate-spin' : ''} aria-hidden="true" />
              <span>{regeneratingGear ? t('embark.rolling_gear', 'Rolling...') : t('embark.regenerate_gear', 'Regenerate')}</span>
            </button>
          </div>
        </div>

        <div data-testid="starting-gear-grid" className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2">
          {orderedLoadoutEntries.map(([slot, item]) => {
            const isAnomItem = String(item?.name || '').includes('[Anomalous]');
            const grantMatch = String(item?.description || '').match(/✨ Grants Ability[^•]*/);
            return (
              <div
                key={slot}
                className={`p-2 rounded-lg border flex flex-col justify-center ${
                  isAnomItem
                    ? 'bg-purple-950/30 border-purple-500/60'
                    : 'bg-black/40 border-fantasy-border/60'
                }`}
              >
                <span className="text-[9px] uppercase tracking-wider text-gray-400 font-semibold leading-snug">
                  {formatSlotLabel(slot)}
                </span>
                <span
                  className={`text-xs font-bold leading-snug break-words ${isAnomItem ? 'text-purple-200' : 'text-gray-200'}`}
                  title={item.display_description || item.description || item.display_name || item.name}
                >
                  {item.display_name || item.name}
                </span>
                {grantMatch && (
                  <span className="text-[10px] text-amber-300 font-medium leading-tight mt-0.5">
                    {grantMatch[0].trim()}
                  </span>
                )}
              </div>
            );
          })}
          {orderedLoadoutEntries.length === 0 && (
            <div className="col-span-full text-center text-[11px] text-gray-500 py-2 italic">
              {t('embark.default_gear_hint', 'Default gear will be forged upon embarkation.')}
            </div>
          )}
        </div>
      </section>

      {isNsfw && (
        <section className="pt-3 border-t border-pink-900/40 space-y-2.5">
          {!anatomyExpanded ? (
            <div className="flex flex-wrap items-center justify-between gap-2.5 p-2.5 rounded-lg bg-black/40 border border-pink-900/50">
              <div className="text-xs text-gray-200 min-w-0 flex-1 leading-snug">
                <span aria-hidden="true" className="mr-1.5">🔞</span>
                <span className="text-[11px] font-bold text-pink-300 mr-1.5">
                  {t('embark.anatomy_saved_prefix', 'Saved:')}
                </span>
                <span>
                  {primaryAnatomyLabel} • {primaryTextureLabel}
                  {rearSummaryLabel ? ` • ${rearSummaryLabel}` : ''}
                  {embarkSpeciesSurface ? ` • ${t(embarkSpeciesSurface.i18nKey, embarkSpeciesSurface.fallback)}` : ''}
                </span>
              </div>
              <button
                type="button"
                onClick={() => setAnatomyExpanded(true)}
                className="shrink-0 px-3 py-1 rounded border border-pink-700/70 text-[11px] font-semibold text-pink-200 hover:bg-pink-900/30"
              >
                {t('embark.anatomy_customize', 'Customize')}
              </button>
            </div>
          ) : (
            <div className="space-y-3 p-3 rounded-lg bg-black/35 border border-pink-900/50">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-pink-900/40 pb-2">
                <div className="flex items-center gap-2">
                  <span className="text-base" aria-hidden="true">🔞</span>
                  <h3 className="text-xs uppercase tracking-wider font-bold text-pink-300">
                    {t('embark.anatomy_section_title', 'Intimate Anatomy')}
                  </h3>
                </div>
                <button
                  type="button"
                  onClick={() => setAnatomyExpanded(false)}
                  className="px-2.5 py-1 rounded border border-pink-700/70 text-[11px] font-semibold text-pink-200 hover:bg-pink-900/30"
                >
                  {t('embark.anatomy_done', 'Done')}
                </button>
              </div>

              <div>
                {isMale ? (
                  <div>
                    <label className="block text-[11px] uppercase tracking-wider font-bold text-purple-300 mb-1">
                      {t('character.penis_size_tier', 'Penis Size Tier')}
                    </label>
                    <select
                      value={penisSize}
                      onChange={(e) => {
                        const nextSz = e.target.value;
                        setPenisSize(nextSz);
                        if (assetTexture) {
                          setAssetTexture(healTextureForSelection(assetTexture, true, classifyAssetSizeTierClient(nextSz, true)));
                        }
                      }}
                      className="w-full bg-fantasy-dark border border-purple-900/60 p-2 rounded text-xs text-gray-100 focus:outline-none focus:border-purple-500"
                    >
                      <option value="small">{t('character.penis_compact', 'Petite / Modest (Compact)')}</option>
                      <option value="average">{t('character.penis_average', 'Proportional (Average)')}</option>
                      <option value="large">{t('character.penis_large', 'Well-Endowed / Formidable (Large)')}</option>
                      <option value="huge">{t('character.penis_huge', 'Massive / Heavy (Huge)')}</option>
                    </select>
                  </div>
                ) : (
                  <div>
                    <label className="block text-[11px] uppercase tracking-wider font-bold text-pink-300 mb-1">
                      {t('character.breast_size_tier', 'Breast Size Tier')}
                    </label>
                    <select
                      value={breastSize}
                      onChange={(e) => {
                        const nextSz = e.target.value;
                        setBreastSize(nextSz);
                        if (assetTexture) {
                          setAssetTexture(healTextureForSelection(assetTexture, false, classifyAssetSizeTierClient(nextSz, false)));
                        }
                      }}
                      className="w-full bg-fantasy-dark border border-pink-900/60 p-2 rounded text-xs text-gray-100 focus:outline-none focus:border-pink-500"
                    >
                      <option value="flat">{t('character.breast_flat', 'Flat (AA-Cup / Barely There)')}</option>
                      <option value="small">{t('character.breast_petite', 'Petite / Modest (A-B Cup)')}</option>
                      <option value="average">{t('character.breast_proportional', 'Proportional (C-Cup)')}</option>
                      <option value="large">{t('character.breast_voluptuous', 'Voluptuous / Full (D-DD Cup)')}</option>
                      <option value="huge">{t('character.breast_bountiful', 'Bountiful / Massive (E+ Cup)')}</option>
                    </select>
                  </div>
                )}
              </div>

              <div>
                <div className="flex items-center justify-between mb-1">
                  <label className="block text-[11px] uppercase tracking-wider font-bold text-gray-300">
                    {t('embark.anatomy_tactile_feature', 'Tactile Feature & Texture')} ({isMale ? t('embark.anatomy_phallus', 'Phallus') : t('embark.anatomy_breasts', 'Breasts')})
                  </label>
                  <button
                    type="button"
                    onClick={() => {
                      setAssetTexture(rollClientAssetTexture(isMale, embarkSizeTier, character?.race, character?.appearance?.physique));
                    }}
                    className="text-[10px] text-pink-400 hover:text-pink-300 flex items-center gap-1 font-semibold"
                  >
                    <Sparkles size={11} aria-hidden="true" /> {t('embark.anatomy_roll_feature', 'Roll Feature')}
                  </button>
                </div>
                <select
                  value={assetTexture}
                  onChange={(e) => setAssetTexture(e.target.value)}
                  className="w-full bg-fantasy-dark border border-fantasy-border/80 p-2 rounded text-xs text-gray-100"
                >
                  <option value="">{t('character.auto_assign_anatomy', 'Auto-Assign from Race & Build (Dynamic Roll)')}</option>
                  {allowedEmbarkTextures.map((opt) => (
                    <option key={opt.value} value={opt.value}>{t(opt.i18nKey, opt.fallback)}</option>
                  ))}
                </select>
              </div>

              {!feralRearExcluded && (
                <div className="pt-2.5 border-t border-pink-900/35 space-y-3">
                  <div>
                    <label className="block text-[11px] uppercase tracking-wider font-bold text-rose-300 mb-1">
                      {t('character.rear_size_tier', 'Rear / Ass Size Tier')}
                    </label>
                    <select
                      value={rearSize}
                      onChange={(e) => {
                        const nextSz = e.target.value;
                        setRearSize(nextSz);
                        if (rearTexture) {
                          setRearTexture(healRearTextureForSelection(rearTexture, classifyRearSizeTierClient(nextSz)));
                        }
                      }}
                      className="w-full bg-fantasy-dark border border-rose-900/60 p-2 rounded text-xs text-gray-100 focus:outline-none focus:border-rose-500"
                    >
                      {REAR_SIZE_OPTIONS.map((opt) => (
                        <option key={opt.value} value={opt.value}>{t(opt.selectKey, opt.selectFallback)}</option>
                      ))}
                    </select>
                  </div>

                  <div>
                    <div className="flex items-center justify-between mb-1">
                      <label className="block text-[11px] uppercase tracking-wider font-bold text-gray-300">
                        {t('character.rear_texture', 'Rear Tactile Texture')}
                      </label>
                      <button
                        type="button"
                        onClick={() => {
                          setRearTexture(rollClientRearTexture(embarkRearTier, character?.race, character?.appearance?.physique));
                        }}
                        className="text-[10px] text-rose-300 hover:text-rose-200 flex items-center gap-1 font-semibold"
                      >
                        <Sparkles size={11} aria-hidden="true" /> {t('character.roll_rear_feature', 'Roll Rear Feature')}
                      </button>
                    </div>
                    <select
                      value={rearTexture}
                      onChange={(e) => setRearTexture(e.target.value)}
                      className="w-full bg-fantasy-dark border border-fantasy-border/80 p-2 rounded text-xs text-gray-100"
                    >
                      <option value="">{t('character.auto_assign_anatomy', 'Auto-Assign from Race & Build (Dynamic Roll)')}</option>
                      {allowedEmbarkRearTextures.map((opt) => (
                        <option key={opt.value} value={opt.value}>{t(opt.i18nKey, opt.label)}</option>
                      ))}
                    </select>
                  </div>

                  {embarkSpeciesSurface && (
                    <p className="mt-1.5 text-[10px] text-amber-300/90 flex items-center gap-1">
                      ✨ {t('anatomy.species_surface.label', 'Auto species surface')}:{' '}
                      <strong className="font-semibold">{t(embarkSpeciesSurface.i18nKey, embarkSpeciesSurface.fallback)}</strong>
                    </p>
                  )}
                </div>
              )}
              {feralRearExcluded && embarkSpeciesSurface && (
                <p className="mt-1.5 text-[10px] text-amber-300/90 flex items-center gap-1">
                  ✨ {t('anatomy.species_surface.label', 'Auto species surface')}:{' '}
                  <strong className="font-semibold">{t(embarkSpeciesSurface.i18nKey, embarkSpeciesSurface.fallback)}</strong>
                </p>
              )}
            </div>
          )}
        </section>
      )}
    </div>
  );
}

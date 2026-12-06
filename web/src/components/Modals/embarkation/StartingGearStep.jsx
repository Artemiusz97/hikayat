import { useTranslation } from 'react-i18next';
import { RefreshCw, Sparkles } from 'lucide-react';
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
  rollClientAssetTexture,
  rollClientRearTexture,
} from '../../../utils/anatomyOptions';
import { BREAST_SIZE_LABELS, PENIS_SIZE_LABELS, STAT_KEYS } from './useEmbarkationState';

export default function StartingGearStep({
  character,
  charClass,
  setCharClass,
  activeClassesMap,
  activeClassInfo,
  isNonCombat,
  startingWeapon,
  setStartingWeapon,
  weaponsList,
  weaponsDisplayMap,
  displayedLoadout,
  regeneratingGear,
  handleRegenerateEquipment,
  stats,
  pointsRemaining,
  handleApplyPreset,
  adjustStat,
  templates,
  isAnomalousIncursions,
  abilityMedium,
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

  const embarkSizeTier = isMale
    ? classifyAssetSizeTierClient(penisSize, true)
    : classifyAssetSizeTierClient(breastSize, false);
  const allowedEmbarkTextures = getAllowedTextureOptions(isMale, embarkSizeTier);
  const embarkRearTier = classifyRearSizeTierClient(rearSize);
  const allowedEmbarkRearTextures = getAllowedRearTextureOptions(embarkRearTier);
  const embarkSpeciesSurface = getSpeciesSurfaceClient(character?.race, character?.appearance?.skin_type);

  return (
    <>
      <section className="hk-flat-section grid grid-cols-1 md:grid-cols-2 gap-5">
        <div className="space-y-3 min-w-0">
          <h3 className="text-xs uppercase tracking-wider font-bold text-gray-100 mb-2">{t('embark.class_and_loadout', '2. Class & Loadout')}</h3>
          <select value={charClass} onChange={(e) => setCharClass(e.target.value)} className="w-full bg-fantasy-dark border border-fantasy-border p-2 rounded text-sm text-gray-100">
            {Object.keys(activeClassesMap).map((cls) => (
              <option key={cls} value={cls}>{activeClassesMap[cls]?.display_name || cls}</option>
            ))}
          </select>
          {activeClassInfo?.description && (
            <p className="text-[11px] text-gray-400 leading-relaxed">
              {activeClassInfo.description}
            </p>
          )}

          {!isNonCombat && (
            <>
              <label className="block text-[11px] uppercase tracking-wider font-bold text-gray-400 mt-2">{t('embark.starting_weapon', 'Starting Weapon')}</label>
              <select value={startingWeapon} onChange={(e) => setStartingWeapon(e.target.value)} className="w-full bg-fantasy-dark border border-fantasy-border p-2 rounded text-xs text-gray-100">
                {weaponsList.map((w) => <option key={w} value={w}>{weaponsDisplayMap[w] || w}</option>)}
              </select>
            </>
          )}

          <div className="mt-3 pt-3 border-t border-fantasy-border/50 space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-[11px] uppercase tracking-wider font-bold text-gray-400">
                Starting Equipment
              </span>
              <button
                type="button"
                onClick={handleRegenerateEquipment}
                disabled={regeneratingGear}
                className="px-2 py-0.5 rounded bg-fantasy-accent/15 hover:bg-fantasy-accent/25 border border-fantasy-accent/50 text-fantasy-accent text-[11px] font-semibold flex items-center gap-1 transition-colors disabled:opacity-50"
              >
                <RefreshCw size={11} className={regeneratingGear ? 'animate-spin' : ''} />
                <span>{regeneratingGear ? 'Rolling...' : 'Regenerate'}</span>
              </button>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5 max-h-48 overflow-y-auto custom-scrollbar pr-1">
              {Object.entries(displayedLoadout).map(([slot, item]) => {
                const isAnomItem = String(item?.name || '').includes('[Anomalous]');
                const grantMatch = String(item?.description || '').match(/✨ Grants Ability[^•]*/);
                return (
                  <div
                    key={slot}
                    className={`p-2 rounded border flex flex-col justify-center ${
                      isAnomItem
                        ? 'bg-purple-950/30 border-purple-500/60'
                        : 'bg-black/40 border-fantasy-border/60'
                    }`}
                  >
                    <span className="text-[9px] uppercase tracking-wider text-gray-400 font-semibold">{slot}</span>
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
              {Object.keys(displayedLoadout).length === 0 && (
                <div className="col-span-1 sm:col-span-2 text-center text-[10px] text-gray-500 py-2 italic">
                  Default gear will be forged upon embarkation.
                </div>
              )}
            </div>
          </div>
        </div>

        <div className="min-w-0 md:border-l md:border-fantasy-border/35 md:pl-5">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-xs uppercase tracking-wider font-bold text-gray-100">{t('embark.free_stats', '3. Free Stats Allocation')}</h3>
            <span className="px-2 py-0.5 bg-gray-500/15 text-fantasy-accent border border-fantasy-border/40 text-[10px] font-mono rounded-lg">{pointsRemaining} pts left</span>
          </div>

          <button onClick={handleApplyPreset} className="w-full mb-3 py-1.5 rounded border border-fantasy-accent/50 text-fantasy-accent text-[11px] bg-fantasy-accent/10 hover:bg-fantasy-accent/20 transition-colors">
            {t('embark.switch_to_class_rec', { className: activeClassInfo?.display_name || charClass, defaultValue: `Switch to ${activeClassInfo?.display_name || charClass} Rec` })}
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
                  <div className="flex items-center gap-1.5">
                    <span className="text-xs font-bold text-gray-300 w-10">{s.code}</span>
                    {isSynergyStat && (
                      <span className="text-[9px] px-1.5 py-0.5 rounded bg-cyan-500/20 text-cyan-300 border border-cyan-500/40 font-mono uppercase">
                        ⚡ {t('awakened.synergy_badge', 'Medium Synergy')}
                      </span>
                    )}
                  </div>
                  <div className="flex items-center gap-2">
                    <button onClick={() => adjustStat(s.key, -1)} disabled={stats[s.key] <= 1} className="w-6 h-6 bg-black border border-fantasy-border rounded text-gray-300">-</button>
                    <span className="w-4 text-center font-mono text-sm text-fantasy-accent">{stats[s.key]}</span>
                    <button onClick={() => adjustStat(s.key, 1)} disabled={pointsRemaining <= 0 || stats[s.key] >= 10} className="w-6 h-6 bg-black border border-fantasy-border rounded text-gray-300">+</button>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      </section>

      {isNsfw && (
        <section className="hk-flat-section space-y-3">
          <div className="flex items-center justify-between border-b border-pink-900/50 pb-2">
            <div className="flex items-center gap-2">
              <span className="text-base">🔞</span>
              <h3 className="text-xs uppercase tracking-wider font-bold text-pink-300">
                4. Intimate Anatomy &amp; Dynamic Flavor
              </h3>
            </div>
            <span className="text-[10px] text-pink-400 font-medium">
              Shapes Narrative Voice &amp; Reactions
            </span>
          </div>
          <p className="text-[11px] text-gray-300 leading-relaxed">
            Assets influence psychological vulnerability or confidence, tactile sensations, lingerie fit, and partner reactions across romantic encounters.
          </p>

          {!anatomyExpanded ? (
            <div className="flex items-center justify-between gap-3 p-3 rounded-lg bg-black/40 border border-pink-900/50">
              <div className="text-xs text-gray-200 min-w-0">
                <div className="text-[10px] uppercase tracking-wider font-bold text-pink-300 mb-0.5">
                  {t('embark.anatomy_saved_title', 'Using your saved anatomy')}
                </div>
                <div className="truncate">
                  {isMale
                    ? t(PENIS_SIZE_LABELS[penisSize]?.[0] || 'character.penis_average', PENIS_SIZE_LABELS[penisSize]?.[1] || penisSize)
                    : t(BREAST_SIZE_LABELS[breastSize]?.[0] || 'character.breast_proportional', BREAST_SIZE_LABELS[breastSize]?.[1] || breastSize)}
                  {' • '}
                  {assetTexture ? formatAssetTexture(assetTexture, isMale, t) : t('embark.anatomy_texture_auto', 'Texture auto-assigned')}
                </div>
                {!feralRearExcluded && (
                  <div className="truncate text-amber-200/90 mt-0.5">
                    {t('anatomy.rear_size', 'Rear')}:{' '}
                    {formatRearSizeLabel(rearSize, t) || rearSize}
                    {' • '}
                    {rearTexture ? formatRearTexture(rearTexture, t) : t('embark.anatomy_texture_auto', 'Texture auto-assigned')}
                  </div>
                )}
                {embarkSpeciesSurface && (
                  <div className="mt-1 text-[10px] text-amber-300/90 truncate">
                    ✨ {t('anatomy.species_surface.label', 'Auto species surface')}: {t(embarkSpeciesSurface.i18nKey, embarkSpeciesSurface.fallback)}
                  </div>
                )}
              </div>
              <button
                type="button"
                onClick={() => setAnatomyExpanded(true)}
                className="shrink-0 px-3 py-1.5 rounded border border-pink-700/70 text-[11px] font-semibold text-pink-200 hover:bg-pink-900/30"
              >
                {t('embark.anatomy_customize', 'Customize')}
              </button>
            </div>
          ) : (
            <>
              <div>
                {isMale ? (
                  <div>
                    <label className="block text-[11px] uppercase tracking-wider font-bold text-purple-300 mb-1">
                      Penis Size Tier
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
                      Breast Size Tier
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
                    Tactile Feature &amp; Texture ({isMale ? 'Phallus' : 'Breasts'})
                  </label>
                  <button
                    type="button"
                    onClick={() => {
                      setAssetTexture(rollClientAssetTexture(isMale, embarkSizeTier, character?.race, character?.appearance?.physique));
                    }}
                    className="text-[10px] text-pink-400 hover:text-pink-300 flex items-center gap-1 font-semibold"
                  >
                    <Sparkles size={11} /> Roll Feature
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
                        <Sparkles size={11} /> {t('character.roll_rear_feature', 'Roll Rear Feature')}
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
            </>
          )}
        </section>
      )}
    </>
  );
}

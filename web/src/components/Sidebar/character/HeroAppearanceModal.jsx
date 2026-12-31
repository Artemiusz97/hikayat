import { memo } from 'react';
import { useTranslation } from 'react-i18next';
import { Dices, Lock, Ruler, Sparkles, X } from 'lucide-react';
import { AcrylicModal, MotionButton } from '../../Common/MotionPrimitives';
import { PLAYER_AGE_GROUP_OPTIONS } from '../../../utils/npcDemographics';
import {
  REAR_SIZE_OPTIONS,
  STATURE_OPTIONS,
  classifyAssetSizeTierClient,
  classifyRearSizeTierClient,
  healPhysiqueForSelection,
  healRearTextureForSelection,
  healTextureForSelection,
  rollClientAssetTexture,
  rollClientBuild,
  rollClientRearTexture,
} from '../../../utils/anatomyOptions';
import { ADULT_AGE_GROUP_SET } from './characterSheetUtils';

const HeroAppearanceModal = memo(function HeroAppearanceModal({
  isOpen,
  onClose,
  character,
  isAgeLocked,
  isAdultFieldAgent,
  isNsfw,
  isMale,
  feralRearExcluded,
  editAgeGroup,
  setEditAgeGroup,
  editStature,
  setEditStature,
  editPhysique,
  setEditPhysique,
  editBSize,
  setEditBSize,
  editPSize,
  setEditPSize,
  editTexture,
  setEditTexture,
  editRSize,
  setEditRSize,
  editRTexture,
  setEditRTexture,
  allowedEditPhysiques,
  editSizeTier,
  allowedEditTextures,
  editRearTier,
  allowedEditRearTextures,
  editSpeciesSurface,
  savingApp,
  onSave,
}) {
  const { t } = useTranslation();

  return (
    <AcrylicModal
      isOpen={isOpen}
      onClose={onClose}
      label={t('character.customize_appearance', 'Customize Appearance')}
      maxWidthClass="max-w-md"
      zIndexClass="z-[100]"
      className="p-5 space-y-4"
    >
      <div className="flex items-center justify-between border-b border-fantasy-border/35 pb-3">
        <div className="flex items-center gap-2 min-w-0">
          <Ruler size={16} className="text-fantasy-accent shrink-0" aria-hidden="true" />
          <div className="min-w-0">
            <h3 className="font-rpg font-bold text-sm text-fantasy-accent leading-snug break-words">
              {t('character.customize_appearance', 'Customize Appearance')}
            </h3>
            <p className="text-[11px] text-gray-300 leading-snug break-words">
              {t('character.appearance_desc', "Live update your character's build and appearance")}
            </p>
          </div>
        </div>
        <MotionButton
          onClick={onClose}
          aria-label={t('common.close', 'Close')}
          className="hk-icon-btn h-7 min-w-7 shrink-0"
        >
          <X size={16} aria-hidden="true" />
        </MotionButton>
      </div>

      <div className="space-y-4 text-xs">
        {/* Section 1: Physical Build */}
        <div className="space-y-2.5">
          <div className="flex items-center justify-between gap-2">
            <h4 className="text-[11px] uppercase tracking-wider font-semibold text-amber-300 flex items-center gap-1.5">
              <Ruler size={12} aria-hidden="true" />
              <span>{t('character.physical_build_section', 'Physical Build')}</span>
            </h4>
            <button
              type="button"
              onClick={() => {
                const rolled = rollClientBuild(character?.race, character?.gender);
                setEditStature(rolled.stature);
                setEditPhysique(rolled.physique);
              }}
              className="text-[11px] text-fantasy-accent hover:text-amber-300 flex items-center gap-1 font-semibold"
            >
              <Dices size={12} aria-hidden="true" />
              <span>{t('build.roll_build', 'Roll Build')}</span>
            </button>
          </div>
          <div>
            <label className="block text-[11px] uppercase tracking-wider font-semibold text-gray-300 mb-1">
              {t('character.age_group_label', 'Age Group')}
            </label>
            <select
              value={isAgeLocked ? 'teen' : editAgeGroup}
              disabled={isAgeLocked}
              onChange={(e) => setEditAgeGroup(e.target.value)}
              className="w-full bg-fantasy-dark/70 border border-fantasy-border/60 p-2 rounded-lg text-xs text-gray-100 disabled:opacity-60 disabled:cursor-not-allowed"
            >
              {isAgeLocked ? (
                <option value="teen">{t('scene.age_teen', 'Teen')}</option>
              ) : (
                (isAdultFieldAgent
                  ? PLAYER_AGE_GROUP_OPTIONS.filter((opt) => ADULT_AGE_GROUP_SET.has(opt.value))
                  : PLAYER_AGE_GROUP_OPTIONS
                ).map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {t(opt.i18nKey, opt.fallback)}{opt.rangeHint ? ` ${opt.rangeHint}` : ''}
                  </option>
                ))
              )}
            </select>
            {isAgeLocked && (
              <p className="mt-1 text-[11px] text-sky-300 flex items-center gap-1">
                <Lock size={11} className="shrink-0" aria-hidden="true" />
                <span>{t('character.age_group_locked_note', 'Locked to Teen by the active school scenario.')}</span>
              </p>
            )}
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-[11px] uppercase tracking-wider font-semibold text-gray-300 mb-1">
                {t('build.height_label', 'Height')}
              </label>
              <select
                value={editStature}
                onChange={(e) => {
                  const nextStature = e.target.value;
                  setEditStature(nextStature);
                  setEditPhysique(
                    healPhysiqueForSelection(editPhysique, character?.gender, nextStature, character?.race) || 'Average'
                  );
                }}
                className="w-full bg-fantasy-dark/70 border border-fantasy-border/60 p-2 rounded-lg text-xs text-gray-100"
              >
                {STATURE_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {t(opt.i18nKey, opt.fallback)}{opt.rangeHint ? ` ${opt.rangeHint}` : ''}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-[11px] uppercase tracking-wider font-semibold text-gray-300 mb-1">
                {t('build.physique_label', 'Physique')}
              </label>
              <select
                value={editPhysique}
                onChange={(e) => setEditPhysique(e.target.value)}
                className="w-full bg-fantasy-dark/70 border border-fantasy-border/60 p-2 rounded-lg text-xs text-gray-100"
              >
                {allowedEditPhysiques.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {t(opt.i18nKey, opt.fallback)}
                  </option>
                ))}
              </select>
            </div>
          </div>
        </div>

        {/* Section 2: Intimate Anatomy (NSFW scenarios only) */}
        {isNsfw && (
          <div className="space-y-3.5 pt-3 border-t border-fantasy-border/35">
            <h4 className="text-[11px] uppercase tracking-wider font-semibold text-pink-300">
              {t('character.intimate_anatomy_section', 'Intimate Anatomy')}
            </h4>
            {isMale ? (
              <div>
                <label className="block text-[11px] uppercase tracking-wider font-semibold text-purple-300 mb-1">
                  {t('character.penis_size_tier', 'Penis Size Tier')}
                </label>
                <select
                  value={editPSize}
                  onChange={(e) => {
                    const nextSz = e.target.value;
                    setEditPSize(nextSz);
                    if (editTexture) {
                      setEditTexture(healTextureForSelection(editTexture, true, classifyAssetSizeTierClient(nextSz, true)));
                    }
                  }}
                  className="w-full bg-fantasy-dark/70 border border-fantasy-border/60 p-2 rounded-lg text-xs text-gray-100"
                >
                  <option value="small">{t('character.penis_compact', 'Petite / Modest (Compact)')}</option>
                  <option value="average">{t('character.penis_average', 'Proportional (Average)')}</option>
                  <option value="large">{t('character.penis_large', 'Well-Endowed / Formidable (Large)')}</option>
                  <option value="huge">{t('character.penis_huge', 'Massive / Heavy (Huge)')}</option>
                </select>
              </div>
            ) : (
              <div>
                <label className="block text-[11px] uppercase tracking-wider font-semibold text-pink-300 mb-1">
                  {t('character.breast_size_tier', 'Breast Size Tier')}
                </label>
                <select
                  value={editBSize}
                  onChange={(e) => {
                    const nextSz = e.target.value;
                    setEditBSize(nextSz);
                    if (editTexture) {
                      setEditTexture(healTextureForSelection(editTexture, false, classifyAssetSizeTierClient(nextSz, false)));
                    }
                  }}
                  className="w-full bg-fantasy-dark/70 border border-fantasy-border/60 p-2 rounded-lg text-xs text-gray-100"
                >
                  <option value="flat">{t('character.breast_flat', 'Flat (AA-Cup / Barely There)')}</option>
                  <option value="small">{t('character.breast_petite', 'Petite / Modest (A-B Cup)')}</option>
                  <option value="average">{t('character.breast_proportional', 'Proportional (C-Cup)')}</option>
                  <option value="large">{t('character.breast_voluptuous', 'Voluptuous / Full (D-DD Cup)')}</option>
                  <option value="huge">{t('character.breast_bountiful', 'Bountiful / Massive (E+ Cup)')}</option>
                </select>
              </div>
            )}

            <div>
              <div className="flex items-center justify-between mb-1 gap-2">
                <label className="block text-[11px] uppercase tracking-wider font-semibold text-gray-300">
                  {t('character.tactile_texture', 'Tactile Texture / Feature')} ({isMale ? 'Phallus' : 'Breasts'})
                </label>
                <button
                  type="button"
                  onClick={() => {
                    setEditTexture(rollClientAssetTexture(isMale, editSizeTier, character?.race, editPhysique));
                  }}
                  className="text-[11px] text-pink-300 hover:text-pink-200 flex items-center gap-1 font-semibold"
                >
                  <Sparkles size={11} aria-hidden="true" />
                  <span>{t('character.roll_feature', 'Roll Feature')}</span>
                </button>
              </div>
              <select
                value={editTexture}
                onChange={(e) => setEditTexture(e.target.value)}
                className="w-full bg-fantasy-dark/70 border border-fantasy-border/60 p-2 rounded-lg text-xs text-gray-100"
              >
                <option value="">{t('character.auto_assign_anatomy', 'Auto-Assign from Race & Build (Dynamic Roll)')}</option>
                {allowedEditTextures.map((opt) => (
                  <option key={opt.value} value={opt.value}>{t(opt.i18nKey, opt.fallback)}</option>
                ))}
              </select>
            </div>

            {!feralRearExcluded && (
              <div className="pt-2.5 border-t border-fantasy-border/25 space-y-3">
                <div>
                  <label className="block text-[11px] uppercase tracking-wider font-semibold text-rose-300 mb-1">
                    {t('character.rear_size_tier', 'Rear / Ass Size Tier')}
                  </label>
                  <select
                    value={editRSize}
                    onChange={(e) => {
                      const nextSz = e.target.value;
                      setEditRSize(nextSz);
                      if (editRTexture) {
                        setEditRTexture(healRearTextureForSelection(editRTexture, classifyRearSizeTierClient(nextSz)));
                      }
                    }}
                    className="w-full bg-fantasy-dark/70 border border-fantasy-border/60 p-2 rounded-lg text-xs text-gray-100"
                  >
                    {REAR_SIZE_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value}>{t(opt.selectKey, opt.selectFallback)}</option>
                    ))}
                  </select>
                </div>

                <div>
                  <div className="flex items-center justify-between mb-1 gap-2">
                    <label className="block text-[11px] uppercase tracking-wider font-semibold text-gray-300">
                      {t('character.rear_texture', 'Rear Tactile Texture')}
                    </label>
                    <button
                      type="button"
                      onClick={() => {
                        setEditRTexture(rollClientRearTexture(editRearTier, character?.race, editPhysique));
                      }}
                      className="text-[11px] text-rose-300 hover:text-rose-200 flex items-center gap-1 font-semibold"
                    >
                      <Sparkles size={11} aria-hidden="true" />
                      <span>{t('character.roll_rear_feature', 'Roll Rear Feature')}</span>
                    </button>
                  </div>
                  <select
                    value={editRTexture}
                    onChange={(e) => setEditRTexture(e.target.value)}
                    className="w-full bg-fantasy-dark/70 border border-fantasy-border/60 p-2 rounded-lg text-xs text-gray-100"
                  >
                    <option value="">{t('character.auto_assign_anatomy', 'Auto-Assign from Race & Build (Dynamic Roll)')}</option>
                    {allowedEditRearTextures.map((opt) => (
                      <option key={opt.value} value={opt.value}>{t(opt.i18nKey, opt.label)}</option>
                    ))}
                  </select>
                </div>

                {editSpeciesSurface && (
                  <p className="mt-1.5 text-[11px] text-amber-300 flex items-center gap-1">
                    <Sparkles size={11} className="shrink-0" aria-hidden="true" />
                    <span>
                      {t('anatomy.species_surface.label', 'Auto species surface')}:{' '}
                      <strong className="font-semibold">{t(editSpeciesSurface.i18nKey, editSpeciesSurface.fallback)}</strong>
                    </span>
                  </p>
                )}
              </div>
            )}
            {feralRearExcluded && editSpeciesSurface && (
              <p className="mt-1.5 text-[11px] text-amber-300 flex items-center gap-1">
                <Sparkles size={11} className="shrink-0" aria-hidden="true" />
                <span>
                  {t('anatomy.species_surface.label', 'Auto species surface')}:{' '}
                  <strong className="font-semibold">{t(editSpeciesSurface.i18nKey, editSpeciesSurface.fallback)}</strong>
                </span>
              </p>
            )}
          </div>
        )}
      </div>

      <div className="flex items-center justify-end gap-2 pt-3 border-t border-fantasy-border/35">
        <MotionButton
          onClick={onClose}
          className="px-3 py-1.5 rounded-lg border border-fantasy-border/60 text-xs text-gray-300 hover:text-white hover:bg-gray-500/15"
        >
          {t('common.cancel', 'Cancel')}
        </MotionButton>
        <MotionButton
          onClick={onSave}
          disabled={savingApp}
          className="px-4 py-1.5 rounded-lg bg-fantasy-accent hover:bg-amber-400 text-black font-bold text-xs uppercase disabled:opacity-50 transition-colors"
        >
          {savingApp ? t('common.saving', 'Saving...') : t('common.save_changes', 'Save Changes')}
        </MotionButton>
      </div>
    </AcrylicModal>
  );
});

export default HeroAppearanceModal;

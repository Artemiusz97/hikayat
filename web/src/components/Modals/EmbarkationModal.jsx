import { useId } from 'react';
import { X, Compass, Play } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { AcrylicModal, MotionButton } from '../Common/MotionPrimitives';
import { useEmbarkationState } from './embarkation/useEmbarkationState';
import ScenarioStep from './embarkation/ScenarioStep';
import StartingGearStep from './embarkation/StartingGearStep';
import ToneAndRulesStep from './embarkation/ToneAndRulesStep';

const EmbarkationModal = ({ isOpen, onClose, character, onEmbark, scenarios = [], availableTags = [], targetSlot = 1 }) => {
  const { t, i18n } = useTranslation();
  const activeUiLang = (i18n.resolvedLanguage || i18n.language || 'en').slice(0, 2);
  const factionFieldId = useId();
  const state = useEmbarkationState({
    isOpen,
    onClose,
    character,
    onEmbark,
    scenarios,
    availableTags,
    targetSlot,
    activeUiLang,
    t,
  });

  return (
    <AcrylicModal
      isOpen={isOpen}
      onClose={onClose}
      label={t('embark.wizard_title', 'Embarkation Wizard')}
      maxWidthClass="max-w-4xl"
      zIndexClass="z-[60]"
    >
      <div className="px-4 py-3.5 border-b border-fantasy-border/35 flex items-center justify-between shrink-0">
        <div className="flex items-center gap-2.5 min-w-0">
          <div className="p-2 rounded-xl bg-fantasy-accent/15 border border-fantasy-accent/40 text-fantasy-accent shrink-0">
            <Compass size={18} />
          </div>
          <div className="min-w-0">
            <h2 className="font-rpg font-bold text-lg text-fantasy-accent truncate">{t('embark.wizard_title', 'Embarkation Wizard')}</h2>
            <p className="text-xs text-gray-400">Step {state.step} of 2 • Configure Your Journey</p>
          </div>
        </div>
        <MotionButton onClick={onClose} aria-label={t('common.close', 'Close')} className="hk-icon-btn h-8 min-w-8 shrink-0">
          <X size={18} />
        </MotionButton>
      </div>

      {state.error && (
        <div className="mx-4 mt-3 p-2.5 bg-red-500/15 text-red-200 border border-red-500/40 text-xs rounded-xl shrink-0">{state.error}</div>
      )}

      <div className="flex-1 min-h-0 overflow-y-auto overscroll-contain custom-scrollbar px-5 py-2">
        {state.step === 1 && (
          <div>
            <ScenarioStep
              scenario={state.scenario}
              setScenario={state.setScenario}
              activeFamily={state.activeFamily}
              familyRoots={state.familyRoots}
              familyVariants={state.familyVariants}
              familyRootOf={state.familyRootOf}
              scenarios={scenarios}
              availableTags={availableTags}
              customTags={state.customTags}
              toggleCustomTag={state.toggleCustomTag}
              isAnomalousHighSchool={state.isAnomalousHighSchool}
              isAnomalousIncursions={state.isAnomalousIncursions}
              originMode={state.originMode}
              setOriginMode={state.setOriginMode}
              studentGrade={state.studentGrade}
              setStudentGrade={state.setStudentGrade}
              startingFaction={state.startingFaction}
              setStartingFaction={state.setStartingFaction}
              factionFieldId={factionFieldId}
              templates={state.templates}
              attribute={state.attribute}
              setAttribute={state.setAttribute}
              combatArchetype={state.combatArchetype}
              setCombatArchetype={state.setCombatArchetype}
              abilityMedium={state.abilityMedium}
              setAbilityMedium={state.setAbilityMedium}
            />
            <StartingGearStep
              character={character}
              charClass={state.charClass}
              setCharClass={state.setCharClass}
              activeClassesMap={state.activeClassesMap}
              activeClassInfo={state.activeClassInfo}
              isNonCombat={state.isNonCombat}
              startingWeapon={state.startingWeapon}
              setStartingWeapon={state.setStartingWeapon}
              weaponsList={state.weaponsList}
              weaponsDisplayMap={state.weaponsDisplayMap}
              displayedLoadout={state.displayedLoadout}
              regeneratingGear={state.regeneratingGear}
              handleRegenerateEquipment={state.handleRegenerateEquipment}
              stats={state.stats}
              pointsRemaining={state.pointsRemaining}
              handleApplyPreset={state.handleApplyPreset}
              adjustStat={state.adjustStat}
              templates={state.templates}
              isAnomalousIncursions={state.isAnomalousIncursions}
              abilityMedium={state.abilityMedium}
              isNsfw={state.isNsfw}
              isMale={state.isMale}
              feralRearExcluded={state.feralRearExcluded}
              breastSize={state.breastSize}
              setBreastSize={state.setBreastSize}
              penisSize={state.penisSize}
              setPenisSize={state.setPenisSize}
              assetTexture={state.assetTexture}
              setAssetTexture={state.setAssetTexture}
              rearSize={state.rearSize}
              setRearSize={state.setRearSize}
              rearTexture={state.rearTexture}
              setRearTexture={state.setRearTexture}
              anatomyExpanded={state.anatomyExpanded}
              setAnatomyExpanded={state.setAnatomyExpanded}
            />
          </div>
        )}

        {state.step === 2 && (
          <ToneAndRulesStep
            mode={state.mode}
            setMode={state.setMode}
            isPublic={state.isPublic}
            setIsPublic={state.setIsPublic}
            shareLink={state.shareLink}
            copied={state.copied}
            copyLink={state.copyLink}
          />
        )}
      </div>

      <div className="px-4 py-3 border-t border-fantasy-border/35 flex justify-between shrink-0">
        {state.step === 2 ? (
          <MotionButton onClick={() => state.setStep(1)} className="px-4 py-2 border border-fantasy-border/60 text-xs rounded-lg text-gray-300 hover:bg-gray-500/10">{t('common.back', 'Back')}</MotionButton>
        ) : (
          <MotionButton onClick={onClose} className="px-4 py-2 border border-fantasy-border/60 text-xs rounded-lg text-gray-300 hover:bg-gray-500/10">{t('common.cancel', 'Cancel')}</MotionButton>
        )}

        {state.step === 1 ? (
          <MotionButton onClick={() => state.setStep(2)} className="px-5 py-2 bg-fantasy-accent text-black font-bold text-xs uppercase rounded-lg hover:bg-amber-400 transition-colors">{t('embark.next_step', 'Next Step')}</MotionButton>
        ) : (
          <MotionButton onClick={state.submitEmbark} disabled={state.submitting} className="px-5 py-2 bg-fantasy-accent text-black font-bold text-xs uppercase rounded-lg flex items-center gap-2 hover:bg-amber-400 transition-colors">
            <Play size={14} />
            {state.submitting ? 'Embarking...' : 'Start Adventure'}
          </MotionButton>
        )}
      </div>
    </AcrylicModal>
  );
};

export default EmbarkationModal;

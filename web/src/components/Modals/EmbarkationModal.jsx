import { useId } from 'react';
import { X, Compass, Play } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { AcrylicModal, MotionButton } from '../Common/MotionPrimitives';
import { useEmbarkationState } from './embarkation/useEmbarkationState';
import ScenarioStep from './embarkation/ScenarioStep';
import StartingHookPicker from './embarkation/StartingHookPicker';
import StartingGearStep from './embarkation/StartingGearStep';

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

  const stepPills = [
    { num: 1, label: t('embark.step_1_pill', '1. Realm & Hook') },
    { num: 2, label: t('embark.step_2_pill', '2. Build & Launch') },
  ];

  return (
    <AcrylicModal
      isOpen={isOpen}
      onClose={onClose}
      label={t('embark.wizard_title', 'Embarkation Wizard')}
      maxWidthClass="max-w-4xl"
      zIndexClass="z-[60]"
    >
      <div className="px-4 py-3 border-b border-fantasy-border/35 flex flex-col gap-2.5 shrink-0">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="p-2 rounded-xl bg-fantasy-accent/15 border border-fantasy-accent/40 text-fantasy-accent shrink-0">
              <Compass size={18} aria-hidden="true" />
            </div>
            <h2 className="font-rpg font-bold text-lg text-fantasy-accent leading-snug">
              {t('embark.wizard_title', 'Embarkation Wizard')}
            </h2>
          </div>
          <MotionButton onClick={onClose} aria-label={t('common.close', 'Close')} className="hk-icon-btn h-8 min-w-8 shrink-0">
            <X size={18} />
          </MotionButton>
        </div>

        <nav
          aria-label={t('embark.step_nav_aria', 'Embarkation steps')}
          className="flex flex-wrap items-center gap-1.5"
        >
          {stepPills.map((pill) => {
            const isActive = state.step === pill.num;
            const isVisited = state.step > pill.num;
            return (
              <button
                key={pill.num}
                type="button"
                onClick={() => state.setStep(pill.num)}
                aria-current={isActive ? 'step' : undefined}
                className={`px-3 py-1.5 rounded-lg text-xs font-semibold border transition-colors leading-snug ${
                  isActive
                    ? 'bg-fantasy-accent text-black border-fantasy-accent shadow-sm'
                    : isVisited
                      ? 'bg-fantasy-accent/15 text-amber-200 border-fantasy-accent/45 hover:bg-fantasy-accent/25'
                      : 'bg-black/40 text-gray-300 border-fantasy-border/60 hover:border-gray-400 hover:text-white'
                }`}
              >
                {pill.label}
              </button>
            );
          })}
        </nav>
      </div>

      {state.error && (
        <div className="mx-4 mt-3 p-2.5 bg-red-500/15 text-red-200 border border-red-500/40 text-xs rounded-xl shrink-0">{state.error}</div>
      )}

      <div className="flex-1 min-h-0 overflow-y-auto overscroll-contain custom-scrollbar px-5 py-3">
        {state.step === 1 && (
          <div className="space-y-4">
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
            />
            <StartingHookPicker
              availableHooks={state.availableHooks}
              selectedHookId={state.selectedHookId}
              setSelectedHookId={state.setSelectedHookId}
              hookArchetypeFilter={state.hookArchetypeFilter}
              setHookArchetypeFilter={state.setHookArchetypeFilter}
              hookQuickFilter={state.hookQuickFilter}
              setHookQuickFilter={state.setHookQuickFilter}
              isCustomScenario={state.scenario === 'custom'}
              availableTags={availableTags}
            />
          </div>
        )}

        {state.step === 2 && (
          <div className="space-y-4">
            <StartingGearStep
              character={character}
              classMode={state.classMode}
              setClassMode={state.setClassMode}
              charClass={state.charClass}
              setCharClass={state.setCharClass}
              customClassName={state.customClassName}
              setCustomClassName={state.setCustomClassName}
              customClassDesc={state.customClassDesc}
              setCustomClassDesc={state.setCustomClassDesc}
              activeClassesMap={state.activeClassesMap}
              activeClassInfo={state.activeClassInfo}
              isNonCombat={state.isNonCombat}
              weaponMode={state.weaponMode}
              setWeaponMode={state.setWeaponMode}
              startingWeapon={state.startingWeapon}
              setStartingWeapon={state.setStartingWeapon}
              customWeaponName={state.customWeaponName}
              setCustomWeaponName={state.setCustomWeaponName}
              customWeaponDesc={state.customWeaponDesc}
              setCustomWeaponDesc={state.setCustomWeaponDesc}
              weaponArchetypeOverride={state.weaponArchetypeOverride}
              setWeaponArchetypeOverride={state.setWeaponArchetypeOverride}
              weaponArchetypeOptions={state.weaponArchetypeOptions}
              weaponProfile={state.weaponProfile}
              previewingWeapon={state.previewingWeapon}
              weaponsList={state.weaponsList}
              weaponsDisplayMap={state.weaponsDisplayMap}
              displayedOutfitLoadout={state.displayedOutfitLoadout}
              regeneratingGear={state.regeneratingGear}
              handleRegenerateEquipment={state.handleRegenerateEquipment}
              stats={state.stats}
              pointsRemaining={state.pointsRemaining}
              handleApplyPreset={state.handleApplyPreset}
              adjustStat={state.adjustStat}
              templates={state.templates}
              isAnomalousIncursions={state.isAnomalousIncursions}
              attribute={state.attribute}
              setAttribute={state.setAttribute}
              combatArchetype={state.combatArchetype}
              setCombatArchetype={state.setCombatArchetype}
              abilityMedium={state.abilityMedium}
              setAbilityMedium={state.setAbilityMedium}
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

            <section className="hk-flat-section">
              <label className="flex items-start gap-2.5 cursor-pointer select-none">
                <input
                  type="checkbox"
                  checked={Boolean(state.skipPrologue)}
                  onChange={(e) => state.setSkipPrologue?.(e.target.checked)}
                  className="mt-0.5 h-4 w-4 shrink-0 rounded border-fantasy-border/70 bg-black/50 accent-fantasy-accent cursor-pointer"
                />
                <span className="min-w-0 space-y-0.5">
                  <span className="block text-xs font-bold text-gray-100 leading-snug break-words">
                    {t('embark.skip_prologue_label', 'Skip Prologue (Start at Chapter 1)')}
                  </span>
                  <span className="block text-xs text-gray-300 leading-snug break-words">
                    {t('embark.skip_prologue_hint', 'Jump straight into Chapter 1 and unlock the Bounty Board immediately.')}
                  </span>
                </span>
              </label>
            </section>

            <section
              aria-label={t('embark.summary_aria', 'Embark Summary')}
              data-testid="embark-summary"
              className="hk-flat-section flex flex-wrap items-center gap-x-2 gap-y-1 text-xs"
            >
              <span className="text-[11px] uppercase tracking-wider font-bold text-fantasy-accent mr-1">
                {t('embark.summary_label', 'Summary')}
              </span>
              {[
                state.realmSummaryLabel,
                state.hookSummaryLabel,
                state.classSummaryLabel,
                state.weaponSummaryLabel,
              ]
                .filter(Boolean)
                .map((item, idx) => (
                  <span key={`${item}-${idx}`} className="inline-flex items-center gap-2 text-gray-200 leading-snug">
                    {idx > 0 && <span aria-hidden="true" className="text-gray-400">·</span>}
                    <span className={idx === 0 ? 'font-semibold text-gray-100' : ''}>{item}</span>
                  </span>
                ))}
            </section>
          </div>
        )}
      </div>

      <div className="px-4 py-3 border-t border-fantasy-border/35 flex justify-between shrink-0">
        {state.step > 1 ? (
          <MotionButton onClick={() => state.setStep(state.step - 1)} className="px-4 py-2 border border-fantasy-border/60 text-xs rounded-lg text-gray-300 hover:bg-gray-500/10">
            {t('common.back', 'Back')}
          </MotionButton>
        ) : (
          <MotionButton onClick={onClose} className="px-4 py-2 border border-fantasy-border/60 text-xs rounded-lg text-gray-300 hover:bg-gray-500/10">
            {t('common.cancel', 'Cancel')}
          </MotionButton>
        )}

        {state.step < 2 ? (
          <MotionButton onClick={() => state.setStep(state.step + 1)} className="px-5 py-2 bg-fantasy-accent text-black font-bold text-xs uppercase rounded-lg hover:bg-amber-400 transition-colors">
            {t('embark.next_step', 'Next Step')}
          </MotionButton>
        ) : (
          <MotionButton onClick={state.submitEmbark} disabled={state.submitting} className="px-5 py-2 bg-fantasy-accent text-black font-bold text-xs uppercase rounded-lg flex items-center gap-2 hover:bg-amber-400 transition-colors">
            <Play size={14} aria-hidden="true" />
            <span>{state.submitting ? t('embark.embarking_btn', 'Embarking...') : t('embark.start_adventure_btn', 'Start Adventure')}</span>
          </MotionButton>
        )}
      </div>
    </AcrylicModal>
  );
};

export default EmbarkationModal;

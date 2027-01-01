import { memo, useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ChevronDown, Lock, Pin, Sparkles, Zap } from 'lucide-react';
import { apiCall } from '../../../api/client';
import { resolveElementLabel } from '../../../utils/equipmentLabels';
import {
  ANOMALOUS_REATTUNE_ATTRIBUTES,
  CANONICAL_MAGIC_ELEMENTS,
  buildMediumLoopBadges,
  canonicalizeArt,
  computeCastModeMp,
  getAllyTargetOptions,
  isCastModeEligible,
  isCastModeLockedStandard,
  resolveArtLabel,
  resolveRuneDescription,
  resolveRuneLabel,
  resolveSpellSystemMode,
  supportsAllyTargetPicker,
} from '../../../utils/magicLabels';
import { CollapsibleSection, MotionButton } from '../../Common/MotionPrimitives';
import {
  canCharacterReattuneLegacyAether,
  parseSkillProgressObj,
} from './characterSheetUtils';

const CharacterGrimoireSection = memo(function CharacterGrimoireSection({
  character,
  session = null,
  scenarioKey = 'fantasy',
  skillsMeta,
  skillsOpen = true,
  setSkillsOpen = null,
  embedded = false,
  onCastSpell = null,
  onRefreshCharacter = null,
  processingTurn = false,
  highlightedSpellKey = null,
  spellCardRefs = null,
  pinnedIdsOverride = null,
  pinBusyIdOverride = null,
  onTogglePinOverride = null,
}) {
  const { t } = useTranslation();
  const SkillsIcon = skillsMeta?.icon || Zap;
  const spellMode = resolveSpellSystemMode(session || scenarioKey);
  const isAnomalous = spellMode === 'anomalous';

  const learnedSpells = useMemo(
    () => (Array.isArray(character?.learned_spells) ? character.learned_spells : []),
    [character?.learned_spells]
  );

  const serverPinnedIds = useMemo(() => {
    const out = [];
    const seen = new Set();
    const pushId = (val) => {
      const clean = String(val || '').trim().toLowerCase();
      if (clean && !seen.has(clean)) {
        seen.add(clean);
        out.push(clean);
      }
    };
    const prog = parseSkillProgressObj(character);
    if (Array.isArray(character?.pinned_spells)) character.pinned_spells.forEach(pushId);
    if (Array.isArray(prog.pinned_spells)) prog.pinned_spells.forEach(pushId);
    learnedSpells.forEach((sp) => {
      if (sp?.is_pinned) pushId(sp.id || sp.spell_id);
    });
    return out;
  }, [character, learnedSpells]);

  const [localPinnedIds, setLocalPinnedIds] = useState(serverPinnedIds);
  const [localPinBusyId, setLocalPinBusyId] = useState(null);
  const pinnedIds = Array.isArray(pinnedIdsOverride) ? pinnedIdsOverride : localPinnedIds;
  const pinBusyId = onTogglePinOverride ? pinBusyIdOverride : localPinBusyId;
  const setPinnedIds = setLocalPinnedIds;
  const setPinBusyId = setLocalPinBusyId;
  const [artFilter, setArtFilter] = useState('all');
  const [elementFilter, setElementFilter] = useState('all');
  const [pinnedOnly, setPinnedOnly] = useState(false);
  const [sharedCastMode, setSharedCastMode] = useState('standard');
  const [allyTargets, setAllyTargets] = useState({});
  const [imbueElements, setImbueElements] = useState({});

  const [reattuneAttr, setReattuneAttr] = useState('holy');
  const [reattuneBusy, setReattuneBusy] = useState(false);
  const [reattuneFeedback, setReattuneFeedback] = useState(null);
  const [reattuneDoneLocal, setReattuneDoneLocal] = useState(false);

  useEffect(() => {
    setLocalPinnedIds(serverPinnedIds);
  }, [serverPinnedIds]);

  const pinnedSet = useMemo(() => new Set(pinnedIds), [pinnedIds]);

  const activeKeystones = useMemo(
    () => (Array.isArray(character?.active_keystones) ? character.active_keystones : []),
    [character?.active_keystones]
  );

  const mediumLoopBadges = useMemo(() => {
    if (!isAnomalous) return [];
    const mlState = character?.medium_loop_state || session?.medium_loop_state || null;
    return buildMediumLoopBadges(mlState, session?.construct_status, t);
  }, [isAnomalous, character?.medium_loop_state, session?.medium_loop_state, session?.construct_status, t]);

  const canReattune = useMemo(
    () => canCharacterReattuneLegacyAether(character, isAnomalous, reattuneDoneLocal),
    [character, isAnomalous, reattuneDoneLocal]
  );

  const availableArts = useMemo(() => {
    const seen = new Set();
    const out = [];
    for (const sp of learnedSpells) {
      const art = canonicalizeArt(sp?.art || sp?.school);
      if (art && !seen.has(art)) {
        seen.add(art);
        out.push(art);
      }
    }
    return out;
  }, [learnedSpells]);

  const availableElements = useMemo(() => {
    const seen = new Set();
    const out = [];
    for (const sp of learnedSpells) {
      const el = String(sp?.element || sp?.damage_type || '').trim().toLowerCase();
      if (el && !seen.has(el)) {
        seen.add(el);
        out.push(el);
      }
    }
    return out;
  }, [learnedSpells]);

  const sharedArtId = learnedSpells.length > 0 && availableArts.length === 1 ? availableArts[0] : null;
  const sharedElementId = learnedSpells.length > 0 && availableElements.length === 1 ? availableElements[0] : null;

  const hasAnyCastModeToggle = useMemo(
    () =>
      Boolean(onCastSpell) &&
      learnedSpells.some((sp) => isCastModeEligible(sp) && !isCastModeLockedStandard(sp)),
    [onCastSpell, learnedSpells]
  );

  const showFilterStrip =
    learnedSpells.length > 0 &&
    (pinnedIds.length > 0 || pinnedOnly || availableArts.length > 1 || availableElements.length > 1);

  const allyTargetOptions = useMemo(
    () => getAllyTargetOptions(session, character, character?.user_id, t),
    [session, character, t]
  );

  const displayedSpells = useMemo(() => {
    const filtered = learnedSpells.filter((sp) => {
      const sid = String(sp?.id || sp?.spell_id || '').trim().toLowerCase();
      if (pinnedOnly && !pinnedSet.has(sid)) return false;
      if (artFilter !== 'all') {
        const spArt = canonicalizeArt(sp?.art || sp?.school);
        if (spArt !== artFilter) return false;
      }
      if (elementFilter !== 'all') {
        const spEl = String(sp?.element || sp?.damage_type || '').trim().toLowerCase();
        if (spEl !== elementFilter) return false;
      }
      return true;
    });
    return filtered.sort((a, b) => {
      const aId = String(a?.id || a?.spell_id || '').trim().toLowerCase();
      const bId = String(b?.id || b?.spell_id || '').trim().toLowerCase();
      const aPin = pinnedSet.has(aId) ? 0 : 1;
      const bPin = pinnedSet.has(bId) ? 0 : 1;
      return aPin - bPin;
    });
  }, [learnedSpells, pinnedOnly, pinnedSet, artFilter, elementFilter]);

  const handleTogglePin = async (spellId) => {
    if (onTogglePinOverride) {
      return onTogglePinOverride(spellId);
    }
    const cleanId = String(spellId || '').trim().toLowerCase();
    if (!cleanId || pinBusyId || !character?.user_id) return;
    const prevPins = pinnedIds;
    const nextPins = pinnedSet.has(cleanId)
      ? prevPins.filter((id) => id !== cleanId)
      : [cleanId, ...prevPins];
    setPinnedIds(nextPins);
    setPinBusyId(cleanId);
    try {
      const res = await apiCall(`/api/character/${character.user_id}/spells/pin`, {
        method: 'POST',
        body: JSON.stringify({
          pinned_spells: nextPins,
          session_id: session?.id ?? null,
          character_id: character?.id ?? null,
        }),
      });
      if (Array.isArray(res?.pinned_spells)) {
        setPinnedIds(res.pinned_spells.map((s) => String(s || '').trim().toLowerCase()).filter(Boolean));
      }
      await onRefreshCharacter?.();
    } catch {
      setPinnedIds(prevPins);
    } finally {
      setPinBusyId(null);
    }
  };

  const handleReattune = async () => {
    if (reattuneBusy || !character?.user_id) return;
    setReattuneBusy(true);
    setReattuneFeedback(null);
    try {
      await apiCall(`/api/character/${character.user_id}/awakening/reattune`, {
        method: 'POST',
        body: JSON.stringify({
          attribute: reattuneAttr,
          session_id: session?.id ?? null,
          character_id: character?.id ?? null,
        }),
      });
      setReattuneDoneLocal(true);
      const attrLabel = t(`awakened.attrs.${reattuneAttr}`, reattuneAttr);
      setReattuneFeedback({
        type: 'success',
        text: t('awakened.reattune.success', {
          attribute: attrLabel,
          defaultValue: `Awakening re-attuned to ${attrLabel}.`,
        }),
      });
      await onRefreshCharacter?.();
    } catch (err) {
      setReattuneFeedback({
        type: 'error',
        text: err?.message || t('awakened.reattune.already_used', 'Legacy Awakening Re-Attunement has already been used.'),
      });
    } finally {
      setReattuneBusy(false);
    }
  };

  const showSection =
    learnedSpells.length > 0 ||
    activeKeystones.length > 0 ||
    mediumLoopBadges.length > 0 ||
    canReattune ||
    Boolean(reattuneFeedback);

  if (!showSection) return null;

  const modeButtons = isAnomalous
    ? [
        { id: 'snap', label: t('awakened.resonance_tempo.snap', 'Quick Pulse') },
        { id: 'standard', label: t('awakened.resonance_tempo.standard', 'Standard') },
        { id: 'overcast', label: t('awakened.resonance_tempo.overcast', 'Overdrive') },
      ]
    : [
        { id: 'snap', label: t('combat.cast_modes.snap', 'Snap') },
        { id: 'standard', label: t('combat.cast_modes.standard', 'Standard') },
        { id: 'overcast', label: t('combat.cast_modes.overcast', 'Overcast') },
      ];

  const hasTopStatusCard =
    activeKeystones.length > 0 ||
    mediumLoopBadges.length > 0 ||
    Boolean(sharedArtId || sharedElementId);

  const bodyContent = (
    <div className="space-y-2.5 pt-0.5">
      {/* Anomalous Keystones, Medium Loop Status & Shared Single Art/Element */}
      {hasTopStatusCard && (
        <div className="rounded-lg bg-gray-500/10 border border-fantasy-border/35 p-2.5 space-y-1.5">
          {(mediumLoopBadges.length > 0 || sharedArtId || sharedElementId) && (
            <div className="flex flex-wrap items-center gap-1.5">
              {mediumLoopBadges.map((badge) => (
                <span
                  key={badge.key}
                  title={badge.tooltip || undefined}
                  className={`px-2 py-0.5 rounded-full border text-[11px] font-mono font-semibold leading-snug ${badge.className}`}
                >
                  {badge.label}
                </span>
              ))}
              {sharedArtId && (
                <span className="px-2 py-0.5 rounded-full bg-indigo-950/65 border border-indigo-700/50 text-indigo-200 text-[11px] font-semibold leading-snug">
                  {resolveArtLabel(t, sharedArtId, session || scenarioKey)}
                </span>
              )}
              {sharedElementId && (
                <span className="px-2 py-0.5 rounded-full bg-cyan-950/65 border border-cyan-700/50 text-cyan-200 text-[11px] font-semibold leading-snug">
                  {resolveElementLabel(t, sharedElementId, scenarioKey)}
                </span>
              )}
            </div>
          )}
          {activeKeystones.length > 0 && (
            <div className="space-y-1">
              <div className="text-xs font-semibold uppercase tracking-wider text-cyan-300 leading-snug">
                {t('awakened.keystones.keystones_label', 'Active Keystones')}
              </div>
              <div className="flex flex-wrap gap-1.5">
                {activeKeystones.map((ks) => (
                  <span
                    key={ks.id || ks.name}
                    className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-violet-950/55 border border-violet-600/45 text-violet-200 text-[11px] font-semibold leading-snug"
                  >
                    <Sparkles size={11} className="text-violet-300 shrink-0" aria-hidden="true" />
                    <span>{t(`awakened.keystones.${ks.id}`, { defaultValue: ks.name })}</span>
                  </span>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {/* One-time Legacy Aether Awakening Re-Attunement Banner */}
      {canReattune && (
        <div
          data-testid="legacy-reattune-banner"
          className="rounded-lg bg-amber-950/35 border border-amber-500/50 p-2.5 space-y-2"
        >
          <div className="space-y-0.5">
            <div className="text-xs font-semibold text-amber-200 flex items-center gap-1.5 leading-snug">
              <Sparkles size={13} className="text-amber-300 shrink-0" aria-hidden="true" />
              <span>{t('awakened.reattune.title', 'Legacy Awakening Re-Attunement')}</span>
            </div>
            <p className="text-xs text-amber-100/90 leading-snug">
              {t(
                'awakened.reattune.desc',
                'One-time re-attunement for legacy Aether operatives: keep Aether or shift to Sacred, Abyssal, or Cognito.'
              )}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label={t('awakened.reattune.select_attribute', 'Choose Awakening Attribute')}
              value={reattuneAttr}
              disabled={reattuneBusy}
              onChange={(e) => setReattuneAttr(e.target.value)}
              className="bg-gray-900/70 border border-amber-500/50 rounded-lg px-2 py-1 text-xs text-gray-100 focus:border-amber-400 focus:outline-none"
            >
              {ANOMALOUS_REATTUNE_ATTRIBUTES.map((attr) => (
                <option key={attr} value={attr}>
                  {t(`awakened.attrs.${attr}`, attr)}
                </option>
              ))}
            </select>
            <MotionButton
              disabled={reattuneBusy}
              onClick={handleReattune}
              className="px-2.5 py-1 rounded-lg bg-amber-500/25 hover:bg-amber-500/35 text-amber-100 border border-amber-400/60 text-xs font-semibold leading-snug disabled:opacity-45"
            >
              {t('awakened.reattune.confirm', 'Confirm Re-Attunement')}
            </MotionButton>
          </div>
        </div>
      )}

      {reattuneFeedback && (
        <div
          role={reattuneFeedback.type === 'error' ? 'alert' : 'status'}
          className={`rounded-lg px-2.5 py-1.5 text-xs border leading-snug ${
            reattuneFeedback.type === 'error'
              ? 'bg-rose-950/60 border-rose-500/60 text-rose-200'
              : 'bg-emerald-950/60 border-emerald-500/60 text-emerald-200'
          }`}
        >
          {reattuneFeedback.text}
        </div>
      )}

      {/* Hoisted Shared Cast Tempo / Cast Mode Selector */}
      {hasAnyCastModeToggle && (
        <div
          data-testid="grimoire-shared-cast-mode"
          role="group"
          aria-label={
            isAnomalous
              ? t('awakened.resonance_tempo.label', 'Resonance Tempo')
              : t('combat.cast_modes.label', 'Cast Mode')
          }
          className="hk-segmented"
        >
          {modeButtons.map((mBtn) => {
            const active = sharedCastMode === mBtn.id;
            return (
              <button
                key={mBtn.id}
                type="button"
                aria-pressed={active}
                disabled={processingTurn}
                onClick={() => setSharedCastMode(mBtn.id)}
                className={`text-[11px] leading-snug text-center transition-colors disabled:opacity-45 ${
                  active ? 'text-gray-100' : 'text-gray-300 hover:text-gray-100'
                }`}
              >
                {mBtn.label}
              </button>
            );
          })}
        </div>
      )}

      {/* Conditional Filter Strip (only shown when pins or multiple Arts/Elements exist) */}
      {showFilterStrip && (
        <div className="flex flex-wrap items-center gap-1.5">
          {(pinnedIds.length > 0 || pinnedOnly) && (
            <>
              <button
                type="button"
                aria-pressed={!pinnedOnly}
                onClick={() => setPinnedOnly(false)}
                className={`hk-chip text-[11px] border cursor-pointer transition-colors ${
                  !pinnedOnly
                    ? 'bg-indigo-600/35 border-indigo-400/70 text-indigo-100'
                    : 'bg-gray-500/10 border-fantasy-border/40 text-gray-300 hover:text-gray-100'
                }`}
              >
                {t('character.all_spells', 'All')}
              </button>
              <button
                type="button"
                aria-pressed={pinnedOnly}
                onClick={() => setPinnedOnly(true)}
                className={`hk-chip text-[11px] border cursor-pointer transition-colors ${
                  pinnedOnly
                    ? 'bg-amber-500/25 border-amber-400/70 text-amber-100'
                    : 'bg-gray-500/10 border-fantasy-border/40 text-gray-300 hover:text-gray-100'
                }`}
              >
                <Pin size={11} aria-hidden="true" />
                <span>{t('character.pinned_spells', 'Pinned')}</span>
              </button>
            </>
          )}

          {availableArts.length > 1 && (
            <>
              <button
                type="button"
                aria-pressed={artFilter === 'all'}
                onClick={() => setArtFilter('all')}
                className={`hk-chip text-[11px] border cursor-pointer transition-colors ${
                  artFilter === 'all'
                    ? 'bg-indigo-500/25 border-indigo-400/70 text-indigo-100'
                    : 'bg-gray-500/10 border-fantasy-border/40 text-gray-300 hover:text-gray-100'
                }`}
              >
                {t('character.filter_all_arts', 'All Arts')}
              </button>
              {availableArts.map((artId) => (
                <button
                  key={artId}
                  type="button"
                  aria-pressed={artFilter === artId}
                  onClick={() => setArtFilter(artId)}
                  className={`hk-chip text-[11px] border cursor-pointer transition-colors ${
                    artFilter === artId
                      ? 'bg-indigo-500/25 border-indigo-400/70 text-indigo-100'
                      : 'bg-gray-500/10 border-fantasy-border/40 text-gray-300 hover:text-gray-100'
                  }`}
                >
                  {resolveArtLabel(t, artId, session || scenarioKey)}
                </button>
              ))}
            </>
          )}

          {availableElements.length > 1 && (
            <>
              <button
                type="button"
                aria-pressed={elementFilter === 'all'}
                onClick={() => setElementFilter('all')}
                className={`hk-chip text-[11px] border cursor-pointer transition-colors ${
                  elementFilter === 'all'
                    ? 'bg-cyan-500/25 border-cyan-400/70 text-cyan-100'
                    : 'bg-gray-500/10 border-fantasy-border/40 text-gray-300 hover:text-gray-100'
                }`}
              >
                {t('character.filter_all_elements', 'All Elements')}
              </button>
              {availableElements.map((el) => (
                <button
                  key={el}
                  type="button"
                  aria-pressed={elementFilter === el}
                  onClick={() => setElementFilter(el)}
                  className={`hk-chip text-[11px] border cursor-pointer transition-colors ${
                    elementFilter === el
                      ? 'bg-cyan-500/25 border-cyan-400/70 text-cyan-100'
                      : 'bg-gray-500/10 border-fantasy-border/40 text-gray-300 hover:text-gray-100'
                  }`}
                >
                  {resolveElementLabel(t, el, scenarioKey)}
                </button>
              ))}
            </>
          )}
        </div>
      )}

      {/* Streamlined Spell List */}
      {displayedSpells.length === 0 && learnedSpells.length > 0 ? (
        <p className="text-xs text-gray-300 italic py-2 text-center">
          {t('character.no_matching_spells', 'No spells match the selected filters.')}
        </p>
      ) : (
        <div className="space-y-1.5">
          {displayedSpells.map((sp, idx) => {
            const rawSid = String(sp?.id || sp?.spell_id || `spell_${idx}`);
            const canonId = rawSid.trim().toLowerCase();
            const isPinned = pinnedSet.has(canonId);
            const isCastEligible = isCastModeEligible(sp);
            const isLockedStd = isCastModeLockedStandard(sp);
            const selectedMode =
              !isCastEligible || isLockedStd ? 'standard' : sharedCastMode;
            const baseMp = Number(sp.mp_cost || 0);
            const mpCost = isCastEligible ? computeCastModeMp(baseMp, selectedMode) : baseMp;
            const canAffordMp = (character?.mp ?? 0) >= mpCost;
            const spKey = String(sp.name || '').trim().toLowerCase();
            const isSpellHighlighted = highlightedSpellKey && highlightedSpellKey === spKey;
            const runes = Array.isArray(sp.runes) ? sp.runes : [];
            const showAllyPicker = supportsAllyTargetPicker(sp);
            const selectedAlly = showAllyPicker
              ? (allyTargets[canonId] ?? allyTargetOptions[0]?.value ?? 'self')
              : null;
            const showImbuePicker = canonId === 'elemental_imbue_t3_st';
            const selectedImbue = showImbuePicker
              ? (imbueElements[canonId] || sp.element || 'fire')
              : null;

            const showArtChip = !sharedArtId && Boolean(sp.art || sp.school);
            const showElementChip = !sharedElementId && Boolean(sp.element || sp.damage_type);
            const hasMetaChips =
              showArtChip ||
              showElementChip ||
              Boolean(sp.relic_harmony) ||
              Boolean(sp.resonance_active) ||
              runes.length > 0 ||
              isLockedStd;

            const pinLabel = isPinned
              ? t('character.unpin_spell', 'Unpin')
              : t('character.pin_spell', 'Pin to Top');

            return (
              <div
                key={rawSid || idx}
                data-testid={`grimoire-spell-${canonId}`}
                ref={(el) => {
                  if (spKey && spellCardRefs?.current) spellCardRefs.current[spKey] = el;
                }}
                className={`rounded-lg p-2.5 flex flex-col gap-1.5 border transition-colors ${
                  isSpellHighlighted
                    ? 'bg-indigo-950/60 border-fantasy-accent ring-1 ring-fantasy-accent/60'
                    : 'bg-gray-500/10 border-fantasy-border/35 hover:border-fantasy-border/55'
                }`}
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="min-w-0 flex-1 flex flex-wrap items-center gap-1.5">
                    <span className="text-[13px] font-bold text-gray-100 leading-snug break-words">
                      {sp.name}
                    </span>
                    {sp.tier_name && (
                      <span className="px-1.5 py-0.5 rounded-full text-[11px] uppercase bg-indigo-950/75 text-indigo-200 border border-indigo-700/50 font-semibold leading-none">
                        {sp.tier_name}
                      </span>
                    )}
                  </div>

                  <div className="flex items-center gap-1 shrink-0">
                    {character?.user_id && (
                      <button
                        type="button"
                        disabled={pinBusyId === canonId}
                        onClick={() => handleTogglePin(rawSid)}
                        aria-label={pinLabel}
                        title={pinLabel}
                        aria-pressed={isPinned}
                        className={`p-1 rounded-full border inline-flex items-center justify-center transition-colors ${
                          isPinned
                            ? 'bg-amber-500/20 border-amber-400/60 text-amber-200 hover:bg-amber-500/30'
                            : 'bg-gray-500/10 border-fantasy-border/40 text-gray-300 hover:text-gray-100 hover:bg-gray-500/20'
                        }`}
                      >
                        <Pin size={12} aria-hidden="true" />
                      </button>
                    )}
                    {onCastSpell ? (
                      <button
                        type="button"
                        disabled={!canAffordMp || processingTurn}
                        onClick={() =>
                          onCastSpell(sp, {
                            cast_mode: selectedMode,
                            ...(selectedAlly ? { ally_target: selectedAlly } : {}),
                            ...(selectedImbue ? { imbue_element: selectedImbue } : {}),
                          })
                        }
                        title={canAffordMp ? `Cast ${sp.name} (${mpCost} MP)` : `Requires ${mpCost} MP`}
                        className="px-2.5 py-0.5 rounded-full bg-indigo-600/30 hover:bg-indigo-500/45 text-indigo-100 border border-indigo-400/55 text-[11px] font-mono font-semibold flex items-center gap-1 disabled:opacity-45 transition-colors leading-snug"
                      >
                        <Zap size={11} className="text-blue-300 shrink-0" aria-hidden="true" />
                        <span>
                          {t('character.ooc_cast_btn', 'Cast')} ({mpCost} MP)
                        </span>
                      </button>
                    ) : (
                      <span className="text-[11px] font-mono text-blue-300 flex items-center gap-0.5 font-semibold">
                        <Zap size={11} aria-hidden="true" /> {mpCost} MP
                      </span>
                    )}
                  </div>
                </div>

                {sp.description && (
                  <p className="text-xs text-gray-200 leading-snug break-words">{sp.description}</p>
                )}

                {hasMetaChips && (
                  <div className="flex flex-wrap items-center gap-1.5">
                    {showArtChip && (
                      <span className="px-2 py-0.5 rounded-full bg-indigo-950/65 border border-indigo-700/50 text-indigo-200 text-[11px] font-semibold leading-snug">
                        {resolveArtLabel(t, sp.art || sp.school, session || scenarioKey)}
                      </span>
                    )}
                    {showElementChip && (
                      <span className="px-2 py-0.5 rounded-full bg-cyan-950/65 border border-cyan-700/50 text-cyan-200 text-[11px] font-semibold leading-snug">
                        {resolveElementLabel(t, sp.element || sp.damage_type, scenarioKey)}
                      </span>
                    )}
                    {sp.relic_harmony ? (
                      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-violet-950/70 border border-violet-500/55 text-violet-200 text-[11px] font-semibold leading-snug">
                        <Sparkles size={11} className="text-violet-300 shrink-0" aria-hidden="true" />
                        <span>{t('combat.relic_harmony', 'Relic Harmony')}</span>
                      </span>
                    ) : (
                      sp.resonance_active && (
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-emerald-950/70 border border-emerald-500/55 text-emerald-200 text-[11px] font-semibold leading-snug">
                          <Sparkles size={11} className="text-emerald-300 shrink-0" aria-hidden="true" />
                          <span>{t('combat.catalyst_resonance', 'Catalyst Resonance')}</span>
                        </span>
                      )
                    )}
                    {runes.map((runeId) => (
                      <span
                        key={runeId}
                        title={resolveRuneDescription(t, runeId) || undefined}
                        className="px-2 py-0.5 rounded-full bg-purple-950/60 border border-purple-700/50 text-purple-200 text-[11px] font-semibold leading-snug"
                      >
                        ◈ {resolveRuneLabel(t, runeId)}
                      </span>
                    ))}
                    {isLockedStd && (
                      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-amber-950/55 border border-amber-500/50 text-amber-200 text-[11px] font-semibold leading-snug">
                        <Lock size={11} className="text-amber-300 shrink-0" aria-hidden="true" />
                        <span>{t('combat.cast_modes.locked_standard', 'Locked to Standard')}</span>
                      </span>
                    )}
                  </div>
                )}

                {onCastSpell && (showAllyPicker || showImbuePicker) && (
                  <div className="flex flex-wrap items-center gap-2 pt-1 border-t border-fantasy-border/25 text-xs">
                    {showAllyPicker && (
                      <label className="inline-flex flex-wrap items-center gap-1.5 text-gray-300">
                        <span className="text-[11px] font-semibold">{t('combat.select_ally', 'Target Ally')}:</span>
                        <select
                          aria-label={t('combat.select_ally', 'Target Ally')}
                          value={selectedAlly}
                          disabled={processingTurn}
                          onChange={(e) =>
                            setAllyTargets((prev) => ({ ...prev, [canonId]: e.target.value }))
                          }
                          className="bg-gray-900/70 border border-fantasy-border/55 rounded-md px-1.5 py-0.5 text-xs text-gray-100 focus:border-fantasy-accent focus:outline-none"
                        >
                          {allyTargetOptions.map((opt) => (
                            <option key={opt.key} value={opt.value}>
                              {opt.label}
                            </option>
                          ))}
                        </select>
                      </label>
                    )}

                    {showImbuePicker && (
                      <label className="inline-flex flex-wrap items-center gap-1.5 text-gray-300">
                        <span className="text-[11px] font-semibold">{t('combat.select_element', 'Imbue Element')}:</span>
                        <select
                          aria-label={t('combat.select_element', 'Imbue Element')}
                          value={selectedImbue}
                          disabled={processingTurn}
                          onChange={(e) =>
                            setImbueElements((prev) => ({ ...prev, [canonId]: e.target.value }))
                          }
                          className="bg-gray-900/70 border border-fantasy-border/55 rounded-md px-1.5 py-0.5 text-xs text-gray-100 focus:border-fantasy-accent focus:outline-none"
                        >
                          {CANONICAL_MAGIC_ELEMENTS.map((el) => (
                            <option key={el} value={el}>
                              {resolveElementLabel(t, el, scenarioKey)}
                            </option>
                          ))}
                        </select>
                      </label>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );

  if (embedded) {
    return <section className="hk-flat-section pt-1">{bodyContent}</section>;
  }

  return (
    <div className="pt-1.5 border-t border-fantasy-border/40 space-y-1.5">
      <button
        type="button"
        onClick={() => setSkillsOpen?.((v) => !v)}
        aria-expanded={skillsOpen}
        className="w-full py-1 text-xs uppercase font-semibold text-gray-100 hover:text-fantasy-accent tracking-wider flex items-center justify-between transition-colors"
      >
        <span className="flex items-center gap-1.5 min-w-0 text-left">
          <SkillsIcon size={14} className="text-indigo-300 shrink-0" aria-hidden="true" />
          <span className="leading-snug break-words">
            {t(skillsMeta?.labelKey || 'character.grimoire', skillsMeta?.defaultLabel || 'Grimoire')} ({learnedSpells.length})
          </span>
        </span>
        <ChevronDown
          size={14}
          className={`text-gray-300 shrink-0 transition-transform duration-200 ${skillsOpen ? 'rotate-180' : ''}`}
          aria-hidden="true"
        />
      </button>

      <CollapsibleSection isOpen={skillsOpen}>
        {bodyContent}
      </CollapsibleSection>
    </div>
  );
});

export default CharacterGrimoireSection;

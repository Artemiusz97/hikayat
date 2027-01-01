import { useState, useEffect, useId, useMemo, useRef, useCallback } from 'react';
import { useTranslation } from 'react-i18next';
import { apiCall } from '../../../api/client';
import { getComfortBadgeMeta, resolveWeatherComfortState } from '../../../utils/calendarFormat';
import { buildMediumLoopBadges, resolveSpellSystemMode } from '../../../utils/magicLabels';
import CharacterGrimoireSection from './CharacterGrimoireSection';
import HeroAppearanceModal from './HeroAppearanceModal';
import HeroCombatTab from './HeroCombatTab';
import HeroHeader from './HeroHeader';
import HeroStatsTab, { StatusEffectBadge } from './HeroStatsTab';
import { ApexConfirmModal, RespecConfirmModal } from './CoreAttributeModals';
import {
  ADULT_AGE_GROUP_SET,
  buildBuildcraftStatsRows,
  buildWardsAndPassivesModel,
  canCharacterReattuneLegacyAether,
  deriveFallbackConsumableBuffs,
  getScenarioSkillsMeta,
  parseAndTranslateStatus,
  parseStatusEffectsList,
} from './characterSheetUtils';
import {
  normalizePhysiqueClient,
  normalizePlayerAgeGroupClient,
  normalizeStatureClient,
} from '../../../utils/npcDemographics';
import {
  classifyAssetSizeTierClient,
  classifyRearSizeTierClient,
  getAllowedPhysiqueOptions,
  getAllowedRearTextureOptions,
  getAllowedTextureOptions,
  getSpeciesSurfaceClient,
  healPhysiqueForSelection,
  healRearTextureForSelection,
  healTextureForSelection,
  isFemaleGender,
  isFeralRearExcluded,
  isMaleGender,
  stripRearTextureFromSizeClient,
  stripTextureFromSizeClient,
} from '../../../utils/anatomyOptions';

export { parseAndTranslateStatus, StatusEffectBadge };

const CharacterSheet = ({
  character,
  session = null,
  weatherComfort = null,
  activeConsumableBuffs = null,
  scenario = null,
  playerProfile = null,
  onAllocateStat,
  onRespecAttributes = null,
  onCastSpell,
  onRefreshCharacter = null,
  processingTurn,
  targetSpellName = null,
  targetSpellPulse = 0,
  onConsumeTargetSpell = null,
}) => {
  const { t } = useTranslation();
  const tabBaseId = useId();
  const tabRefs = useRef({});
  const spellCardRefs = useRef({});

  const [activeHeroTab, setActiveHeroTab] = useState('stats');
  const [allocating, setAllocating] = useState(null);
  const [apexModalStat, setApexModalStat] = useState(null);
  const [apexError, setApexError] = useState(null);
  const [showRespecModal, setShowRespecModal] = useState(false);
  const [respecSubmitting, setRespecSubmitting] = useState(false);
  const [respecError, setRespecError] = useState(null);
  const [showAppearanceModal, setShowAppearanceModal] = useState(false);
  const [editBSize, setEditBSize] = useState(character?.appearance?.breast_size || character?.breast_size || 'average');
  const [editPSize, setEditPSize] = useState(character?.appearance?.penis_size || character?.penis_size || 'average');
  const [editTexture, setEditTexture] = useState(character?.appearance?.asset_texture || character?.asset_texture || '');
  const [editRSize, setEditRSize] = useState(character?.appearance?.rear_size || character?.rear_size || 'average');
  const [editRTexture, setEditRTexture] = useState(character?.appearance?.rear_texture || character?.rear_texture || '');
  const [savingApp, setSavingApp] = useState(false);
  const [wardsOpen, setWardsOpen] = useState(true);
  const [highlightedSpellKey, setHighlightedSpellKey] = useState(null);
  const pinQueueRef = useRef(Promise.resolve());
  const pinPendingCountRef = useRef(0);
  const [pinBusyId, setPinBusyId] = useState(null);

  const serverPinnedSpellIds = useMemo(() => {
    const out = [];
    const seen = new Set();
    const pushId = (val) => {
      const clean = String(val || '').trim().toLowerCase();
      if (clean && !seen.has(clean)) {
        seen.add(clean);
        out.push(clean);
      }
    };
    const rawProg = character?.skill_progress || character?.extra?.skill_progress;
    let prog = {};
    if (rawProg && typeof rawProg === 'object') prog = rawProg;
    else if (typeof rawProg === 'string') {
      try { prog = JSON.parse(rawProg) || {}; } catch { prog = {}; }
    }
    if (Array.isArray(character?.pinned_spells)) character.pinned_spells.forEach(pushId);
    if (Array.isArray(prog.pinned_spells)) prog.pinned_spells.forEach(pushId);
    (Array.isArray(character?.learned_spells) ? character.learned_spells : []).forEach((sp) => {
      if (sp?.is_pinned) pushId(sp.id || sp.spell_id);
    });
    return out;
  }, [character]);

  const [pinnedSpellIds, setPinnedSpellIds] = useState(serverPinnedSpellIds);
  const pinnedSpellIdsRef = useRef(serverPinnedSpellIds);
  const confirmedPinnedSpellIdsRef = useRef(serverPinnedSpellIds);
  pinnedSpellIdsRef.current = pinnedSpellIds;

  useEffect(() => {
    if (pinPendingCountRef.current === 0) {
      confirmedPinnedSpellIdsRef.current = serverPinnedSpellIds;
      setPinnedSpellIds(serverPinnedSpellIds);
    }
  }, [serverPinnedSpellIds]);

  const handleToggleSpellPin = useCallback((spellId) => {
    const cleanId = String(spellId || '').trim().toLowerCase();
    if (!cleanId || !character?.user_id) return Promise.resolve();
    const prevPins = pinnedSpellIdsRef.current;
    const nextPins = prevPins.includes(cleanId)
      ? prevPins.filter((id) => id !== cleanId)
      : [cleanId, ...prevPins];
    pinnedSpellIdsRef.current = nextPins;
    setPinnedSpellIds(nextPins);
    setPinBusyId(cleanId);
    pinPendingCountRef.current += 1;

    const uid = character.user_id;
    const sid = session?.id ?? null;
    const cid = character?.id ?? null;

    pinQueueRef.current = pinQueueRef.current
      .then(async () => {
        try {
          const res = await apiCall(`/api/character/${uid}/spells/pin`, {
            method: 'POST',
            body: JSON.stringify({
              pinned_spells: nextPins,
              session_id: sid,
              character_id: cid,
            }),
          });
          const synced = Array.isArray(res?.pinned_spells)
            ? res.pinned_spells.map((s) => String(s || '').trim().toLowerCase()).filter(Boolean)
            : nextPins;
          confirmedPinnedSpellIdsRef.current = synced;
          if (Array.isArray(res?.pinned_spells) && pinPendingCountRef.current === 1) {
            pinnedSpellIdsRef.current = synced;
            setPinnedSpellIds(synced);
          }
          await onRefreshCharacter?.();
        } catch {
          if (pinPendingCountRef.current === 1) {
            const rollback = confirmedPinnedSpellIdsRef.current;
            pinnedSpellIdsRef.current = rollback;
            setPinnedSpellIds(rollback);
          }
        } finally {
          pinPendingCountRef.current = Math.max(0, pinPendingCountRef.current - 1);
          if (pinPendingCountRef.current === 0) setPinBusyId(null);
        }
      });
    return pinQueueRef.current;
  }, [character?.user_id, character?.id, session?.id, onRefreshCharacter]);

  const isMale = isMaleGender(character?.gender);
  const isFemale = isFemaleGender(character?.gender);
  const feralRearExcluded = isFeralRearExcluded(character?.race);
  const charPresent = Boolean(character);
  const charStature = normalizeStatureClient(character?.appearance?.stature || character?.stature) || 'average';
  const charPhysique = healPhysiqueForSelection(
    normalizePhysiqueClient(character?.appearance?.physique || character?.physique) || 'Average',
    character?.gender,
    charStature,
    character?.race
  ) || 'Average';
  const charBSizeRaw = character?.appearance?.breast_size || character?.breast_size || 'average';
  const charPSizeRaw = character?.appearance?.penis_size || character?.penis_size || 'average';
  const charRSizeRaw = character?.appearance?.rear_size || character?.rear_size || 'average';
  const charBSize = classifyAssetSizeTierClient(charBSizeRaw, false);
  const charPSize = classifyAssetSizeTierClient(charPSizeRaw, true);
  const charRSize = classifyRearSizeTierClient(charRSizeRaw);
  const charAssetTex = healTextureForSelection(
    character?.appearance?.asset_texture || character?.asset_texture || '',
    isMale,
    isMale ? charPSize : charBSize
  );
  const charRearTex = healRearTextureForSelection(
    character?.appearance?.rear_texture || character?.rear_texture || '',
    charRSize
  );

  const isAgeLocked = Boolean(
    playerProfile?.age_locked_by_scenario || character?.age_locked_by_scenario
  );
  const isAdultFieldAgent = Boolean(playerProfile?.is_adult_field_agent);
  const rawCharAgeForUi = character?.age_group || character?.appearance?.age_group || '';
  const normRawCharAge = normalizePlayerAgeGroupClient(rawCharAgeForUi);
  const charAgeGroup =
    isAdultFieldAgent && !ADULT_AGE_GROUP_SET.has(normRawCharAge)
      ? normalizePlayerAgeGroupClient(
          ADULT_AGE_GROUP_SET.has(normalizePlayerAgeGroupClient(playerProfile?.age_group))
            ? playerProfile?.age_group
            : 'young_adult'
        )
      : normalizePlayerAgeGroupClient(
          rawCharAgeForUi || (!isAgeLocked ? playerProfile?.age_group : '')
        );

  const [editAgeGroup, setEditAgeGroup] = useState(charAgeGroup);
  const [editStature, setEditStature] = useState(charStature);
  const [editPhysique, setEditPhysique] = useState(charPhysique);
  const prevModalOpenRef = useRef(false);

  useEffect(() => {
    const opening = showAppearanceModal && !prevModalOpenRef.current;
    prevModalOpenRef.current = showAppearanceModal;
    if (charPresent && opening) {
      setEditAgeGroup(charAgeGroup);
      setEditStature(charStature);
      setEditPhysique(charPhysique);
      setEditBSize(charBSize);
      setEditPSize(charPSize);
      setEditTexture(charAssetTex);
      setEditRSize(charRSize);
      setEditRTexture(charRearTex);
    }
  }, [charPresent, charAgeGroup, charStature, charPhysique, charBSize, charPSize, charAssetTex, charRSize, charRearTex, showAppearanceModal]);

  useEffect(() => {
    if (!targetSpellPulse || !targetSpellName) return;
    setActiveHeroTab('abilities');
    const needle = String(targetSpellName).trim().toLowerCase();
    setHighlightedSpellKey(needle);
    onConsumeTargetSpell?.();
  }, [targetSpellPulse, targetSpellName, onConsumeTargetSpell]);

  const scenarioKey = scenario || character?.scenario;
  const effScenario = String(scenario?.scenario || (typeof scenario === 'string' ? scenario : '') || character?.scenario || '').toLowerCase();
  const isNsfw = Boolean(
    scenario?.is_nsfw ||
    (Array.isArray(scenario?.tags) && scenario.tags.includes('nsfw')) ||
    effScenario.includes('nsfw')
  );
  const skillsMeta = useMemo(() => getScenarioSkillsMeta(scenarioKey), [scenarioKey]);
  const learnedSpells = useMemo(
    () => (Array.isArray(character?.learned_spells) ? character.learned_spells : []),
    [character?.learned_spells]
  );
  const activeKeystones = useMemo(
    () => (Array.isArray(character?.active_keystones) ? character.active_keystones : []),
    [character?.active_keystones]
  );
  const spellMode = resolveSpellSystemMode(session || scenarioKey);
  const isAnomalous = spellMode === 'anomalous';
  const mediumLoopBadges = useMemo(() => {
    if (!isAnomalous) return [];
    const mlState = character?.medium_loop_state || session?.medium_loop_state || null;
    return buildMediumLoopBadges(mlState, session?.construct_status, t);
  }, [isAnomalous, character?.medium_loop_state, session?.medium_loop_state, session?.construct_status, t]);
  const canReattune = useMemo(
    () => canCharacterReattuneLegacyAether(character, isAnomalous, false),
    [character, isAnomalous]
  );
  const hasAbilitiesTab =
    learnedSpells.length > 0 ||
    activeKeystones.length > 0 ||
    mediumLoopBadges.length > 0 ||
    canReattune;

  const effectiveHeroTab = activeHeroTab === 'abilities' && !hasAbilitiesTab ? 'stats' : activeHeroTab;

  useEffect(() => {
    if (effectiveHeroTab !== 'abilities' || !highlightedSpellKey) return undefined;
    const frame = requestAnimationFrame(() => {
      spellCardRefs.current[highlightedSpellKey]?.scrollIntoView?.({ block: 'nearest' });
    });
    return () => cancelAnimationFrame(frame);
  }, [effectiveHeroTab, highlightedSpellKey]);

  const handleOpenAppearanceModal = useCallback(() => setShowAppearanceModal(true), []);
  const handleOpenApexModal = useCallback((statName) => {
    setApexError(null);
    setApexModalStat(statName);
  }, []);
  const handleOpenRespecModal = useCallback(() => {
    setRespecError(null);
    setShowRespecModal(true);
  }, []);

  const handleAllocate = useCallback(async (stat, { confirmApex = false } = {}) => {
    if (!onAllocateStat || allocating) return;
    setAllocating(stat);
    try {
      if (confirmApex) {
        await onAllocateStat(stat, { confirmApex: true });
        setApexModalStat(null);
        setApexError(null);
      } else {
        await onAllocateStat(stat);
      }
    } catch (err) {
      console.error('Allocation failed:', err);
      if (confirmApex) {
        setApexError(err?.message || t('common.error', 'Error'));
      }
    } finally {
      setAllocating(null);
    }
  }, [onAllocateStat, allocating, t]);

  const handleConfirmRespec = async () => {
    if (!onRespecAttributes || respecSubmitting) return;
    setRespecSubmitting(true);
    setRespecError(null);
    try {
      await onRespecAttributes(session?.id ?? null, character?.id ?? null);
      setShowRespecModal(false);
    } catch (err) {
      console.error('Respec failed:', err);
      setRespecError(err?.message || t('common.error', 'Error'));
    } finally {
      setRespecSubmitting(false);
    }
  };

  const handleSaveAppearance = async () => {
    setSavingApp(true);
    try {
      const payload = {
        user_id: character.user_id,
        character_id: character.id,
        stature: editStature || 'average',
        physique: healPhysiqueForSelection(editPhysique, character?.gender, editStature, character?.race) || 'Average',
        ...(!isAgeLocked ? { age_group: editAgeGroup } : {}),
      };
      if (isNsfw) {
        const editTier = isMale
          ? classifyAssetSizeTierClient(editPSize, true)
          : classifyAssetSizeTierClient(editBSize, false);
        const editRearTierVal = classifyRearSizeTierClient(editRSize);
        if (isMale) {
          payload.penis_size = editPSize !== charPSize ? editPSize : (stripTextureFromSizeClient(charPSizeRaw, true) || editPSize);
        } else {
          payload.breast_size = editBSize !== charBSize ? editBSize : (stripTextureFromSizeClient(charBSizeRaw, false) || editBSize);
        }
        payload.asset_texture = editTexture ? healTextureForSelection(editTexture, isMale, editTier) : '';
        if (!feralRearExcluded) {
          payload.rear_size = editRSize !== charRSize ? editRSize : (stripRearTextureFromSizeClient(charRSizeRaw) || editRSize);
          payload.rear_texture = editRTexture ? healRearTextureForSelection(editRTexture, editRearTierVal) : '';
        }
      }
      const res = await apiCall('/api/character/appearance', {
        method: 'POST',
        body: JSON.stringify(payload),
      });
      if (res?.character) {
        await onRefreshCharacter?.();
      }
      setShowAppearanceModal(false);
    } catch (err) {
      console.error('Failed to update appearance:', err);
    } finally {
      setSavingApp(false);
    }
  };

  const statusList = useMemo(
    () => parseStatusEffectsList(character?.status_effects),
    [character?.status_effects]
  );

  const ca = useMemo(
    () => (character?.combat_attributes && typeof character.combat_attributes === 'object' ? character.combat_attributes : {}),
    [character?.combat_attributes]
  );

  const wardsModel = useMemo(
    () => buildWardsAndPassivesModel(character, ca, t, scenarioKey),
    [character, ca, t, scenarioKey]
  );
  const buildcraftStatsRows = useMemo(
    () => buildBuildcraftStatsRows(ca, t),
    [ca, t]
  );

  const comfort = useMemo(
    () => resolveWeatherComfortState(weatherComfort ? { weather_comfort: weatherComfort } : session, character),
    [weatherComfort, session, character]
  );
  const comfortMeta = comfort ? getComfortBadgeMeta(comfort.comfort_state, t) : null;
  const comfortTooltip = comfort && comfortMeta
    ? [
        comfortMeta.label,
        comfort.protection_sources?.length
          ? t('character.comfort_protected_hint', {
              sources: comfort.protection_sources.join(', '),
              defaultValue: `Protected by: ${comfort.protection_sources.join(', ')}`,
            })
          : '',
        comfort.comfort_state === 'cozy' || comfort.cozy_indoor_recovery_bonus > 0
          ? t(
              'character.comfort_cozy_recovery_hint',
              '+10% recovery boost when resting or enjoying warm treats indoors'
            )
          : '',
        comfort.prose_summary || '',
      ]
        .filter(Boolean)
        .join(' — ')
    : '';

  const resolvedConsumableBuffs = useMemo(() => {
    const explicitBuffsList = Array.isArray(activeConsumableBuffs)
      ? activeConsumableBuffs
      : Array.isArray(character?.active_consumable_buffs)
        ? character.active_consumable_buffs
        : Array.isArray(character?.data?.active_consumable_buffs)
          ? character.data.active_consumable_buffs
          : Array.isArray(session?.active_consumable_buffs)
            ? session.active_consumable_buffs
            : null;
    return (
      explicitBuffsList !== null ? explicitBuffsList : deriveFallbackConsumableBuffs(statusList)
    ).filter((b) => b && typeof b === 'object' && String(b.name || '').trim());
  }, [activeConsumableBuffs, character, session, statusList]);

  if (!character) return null;

  const allowedEditPhysiques = getAllowedPhysiqueOptions(character?.gender, editStature, character?.race);
  const editSizeTier = isMale ? classifyAssetSizeTierClient(editPSize, true) : classifyAssetSizeTierClient(editBSize, false);
  const allowedEditTextures = getAllowedTextureOptions(isMale, editSizeTier);
  const editRearTier = classifyRearSizeTierClient(editRSize);
  const allowedEditRearTextures = getAllowedRearTextureOptions(editRearTier);
  const editSpeciesSurface = getSpeciesSurfaceClient(character?.race, character?.appearance?.skin_type);

  const pendingPoints = character.pending_stat_points || 0;
  const tempHp = Number(character.temp_hp || ca.temp_hp || 0);
  const isNonCombat = Boolean(character.is_non_combat || ca.is_non_combat);
  const specialMods = character.special_modifiers || ca.special_modifiers || null;

  const coreStats = [
    { key: 'str_', label: 'STR', name: 'STR', val: character.str_ ?? character.str ?? 1, fullLabel: t('stats.str', 'Strength'), desc: t('stats.str_desc', 'Melee damage multiplier & inventory capacity') },
    { key: 'per_', label: 'PER', name: 'PER', val: character.per_ ?? character.per ?? 1, fullLabel: t('stats.per', 'Perception'), desc: t('stats.per_desc', 'Ranged accuracy & discovering hidden clues') },
    { key: 'end_', label: 'END', name: 'END', val: character.end_ ?? character.end ?? 1, fullLabel: t('stats.end', 'Endurance'), desc: t('stats.end_desc', 'Max HP, minor MP & damage threshold') },
    { key: 'cha', label: 'CHA', name: 'CHA', val: character.cha ?? 1, fullLabel: t('stats.cha', 'Charisma'), desc: t('stats.cha_desc', 'Social checks, discounts & persuasion') },
    { key: 'int_', label: 'INT', name: 'INT', val: character.int_ ?? character.int ?? 1, fullLabel: t('stats.int', 'Intelligence'), desc: t('stats.int_desc', 'Max MP (primary), magic power & mental acuity') },
    { key: 'agi', label: 'AGI', name: 'AGI', val: character.agi ?? 1, fullLabel: t('stats.agi', 'Agility'), desc: t('stats.agi_desc', 'Evasion, attack speed & turn initiative') },
    { key: 'luk', label: 'LUK', name: 'LUK', val: character.luk ?? 1, fullLabel: t('stats.luk', 'Luck'), desc: t('stats.luk_desc', 'Critical strike chance & rare loot') },
  ];
  const coreStatsByName = Object.fromEntries(coreStats.map((s) => [s.name, s]));
  const activeBreakpoints = Array.isArray(character.breakpoints)
    ? character.breakpoints
    : Array.isArray(ca.breakpoints)
      ? ca.breakpoints
      : [];
  const apexStat = character.apex_stat || ca.apex_stat || null;
  const aptitudeInfo = character.aptitude_title || ca.aptitude_title || null;
  const aptitudeLabel =
    aptitudeInfo && typeof aptitudeInfo === 'object'
      ? t(`attr.aptitude.${aptitudeInfo.key}`, aptitudeInfo.label || '')
      : typeof aptitudeInfo === 'string'
        ? aptitudeInfo
        : '';
  const aptitudeIsApex = Boolean(aptitudeInfo && typeof aptitudeInfo === 'object' && aptitudeInfo.is_apex);
  const allocationPreviewMap =
    character.allocation_preview && typeof character.allocation_preview === 'object'
      ? character.allocation_preview
      : {};
  const respecInfo =
    character.respec_info && typeof character.respec_info === 'object' ? character.respec_info : null;
  const isOverCapacity = Boolean(character.is_over_capacity);

  const rawMagicDr = ca.magic_dr ?? 0;
  const magicDrPct =
    Math.abs(Number(rawMagicDr)) <= 1 && Number(rawMagicDr) !== 0
      ? Number((Number(rawMagicDr) * 100).toFixed(1))
      : Number(rawMagicDr || 0);

  const combatGrid = [
    { label: 'ATK', val: ca.attack_power ?? ca.atk ?? 0 },
    { label: 'MATK', val: ca.magic_attack ?? ca.matk ?? ca.spell_power ?? 0 },
    { label: 'DEF', val: ca.phys_dt ?? ca.defense ?? ca.def ?? 0 },
    { label: 'MDEF', val: ca.magic_dt ?? ca.magic_defense ?? ca.mdef ?? ca.magic_resist ?? 0 },
    { label: 'MDR%', val: `${magicDrPct}%` },
    { label: 'ACC%', val: `${ca.acc ?? ca.accuracy ?? 0}%` },
    { label: t('character.macc_pct', 'MACC%'), val: `${character.macc_pct ?? ca.macc ?? 66}%` },
    { label: 'Crit%', val: `${ca.crit_chance ?? ca.crit_success ?? ca.crit_pct ?? ca.crit ?? 0}%` },
    { label: t('character.spell_crit_pct', 'Spell Crit%'), val: `${character.spell_crit_pct ?? ca.spell_crit_chance ?? 0}%` },
    { label: 'EVA%', val: `${ca.evasion_chance ?? ca.evasion_pct ?? ca.evasion ?? ca.eva ?? 0}%` },
    { label: 'Block%', val: `${ca.block_chance ?? ca.block_pct ?? ca.block ?? 0}%` },
    { label: 'INIT', val: ca.initiative ?? ca.init ?? 0 },
  ];

  const isRangedModel = (m) => m === 'projectile_flat' || m === 'draw_hybrid';
  const isMeleeModel = (m) => m === 'melee_mult' || m === 'unarmed';
  const isMixedDualWield = Boolean(
    (isRangedModel(ca.main_hand_model) && isMeleeModel(ca.off_hand_model)) ||
    (isRangedModel(ca.off_hand_model) && isMeleeModel(ca.main_hand_model))
  );
  const mixedMeleePower = isMixedDualWield
    ? isRangedModel(ca.main_hand_model)
      ? (ca.off_hand_power ?? ca.attack_power ?? ca.atk ?? 0)
      : (ca.main_hand_power ?? ca.attack_power ?? ca.atk ?? 0)
    : 0;
  const mixedRangedPower = isMixedDualWield
    ? (ca.ranged_atk ??
        (isRangedModel(ca.main_hand_model) ? ca.main_hand_power : ca.off_hand_power) ??
        0)
    : 0;

  const charLevelNum = Math.max(1, Number(character.level || 1));
  const nextLevelXp = Math.max(
    1,
    Number(character.xp_for_next_level ?? (75 + (charLevelNum - 1) * 35))
  );
  const xpPct = Math.min(100, Math.round(((character.xp || 0) / nextLevelXp) * 100));

  const heroTabs = [
    {
      id: 'stats',
      label: t('character.tab_stats', 'Stats'),
      hasDot: pendingPoints > 0,
    },
    {
      id: 'combat',
      label: t('character.tab_combat', 'Combat'),
      hasDot: false,
    },
    ...(hasAbilitiesTab
      ? [
          {
            id: 'abilities',
            label: learnedSpells.length > 0
              ? `${t(skillsMeta.shortLabelKey, skillsMeta.shortDefaultLabel)} (${learnedSpells.length})`
              : t(skillsMeta.shortLabelKey, skillsMeta.shortDefaultLabel),
            hasDot: false,
          },
        ]
      : []),
  ];

  const handleTabKeyDown = (e) => {
    if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
    e.preventDefault();
    const ids = heroTabs.map((tb) => tb.id);
    const curIdx = Math.max(0, ids.indexOf(effectiveHeroTab));
    const nextIdx = e.key === 'ArrowRight'
      ? (curIdx + 1) % ids.length
      : (curIdx - 1 + ids.length) % ids.length;
    const nextId = ids[nextIdx];
    setActiveHeroTab(nextId);
    tabRefs.current[nextId]?.focus();
  };

  return (
    <div className="space-y-2 select-none">
      <HeroHeader
        character={character}
        scenario={scenario}
        playerProfile={playerProfile}
        isAgeLocked={isAgeLocked}
        isAdultFieldAgent={isAdultFieldAgent}
        isNsfw={isNsfw}
        isMale={isMale}
        isFemale={isFemale}
        feralRearExcluded={feralRearExcluded}
        charStature={charStature}
        charPhysique={charPhysique}
        aptitudeLabel={aptitudeLabel}
        aptitudeIsApex={aptitudeIsApex}
        tempHp={tempHp}
        charLevelNum={charLevelNum}
        nextLevelXp={nextLevelXp}
        xpPct={xpPct}
        onOpenAppearanceModal={handleOpenAppearanceModal}
      />

      {/* 3-Tab Segmented Navigation */}
      <div
        role="tablist"
        aria-label={t('nav.hero', 'Hero')}
        onKeyDown={handleTabKeyDown}
        className="hk-segmented"
      >
        {heroTabs.map((tab) => {
          const isSelected = effectiveHeroTab === tab.id;
          return (
            <button
              key={tab.id}
              ref={(el) => {
                tabRefs.current[tab.id] = el;
              }}
              id={`${tabBaseId}-${tab.id}-tab`}
              type="button"
              role="tab"
              data-testid={`hero-tab-${tab.id}`}
              aria-selected={isSelected}
              aria-controls={`${tabBaseId}-${tab.id}-panel`}
              tabIndex={isSelected ? 0 : -1}
              onClick={() => setActiveHeroTab(tab.id)}
              className={`min-w-0 flex-wrap leading-snug text-center transition-colors ${
                isSelected ? 'text-gray-100' : 'text-gray-300 hover:text-gray-100'
              }`}
            >
              <span>{tab.label}</span>
              {tab.hasDot && (
                <span
                  aria-hidden="true"
                  className="w-1.5 h-1.5 rounded-full bg-amber-400 shrink-0"
                />
              )}
            </button>
          );
        })}
      </div>

      {/* Active Tab Panel */}
      <div
        role="tabpanel"
        id={`${tabBaseId}-${effectiveHeroTab}-panel`}
        aria-labelledby={`${tabBaseId}-${effectiveHeroTab}-tab`}
      >
        {effectiveHeroTab === 'stats' && (
          <HeroStatsTab
            character={character}
            isNonCombat={isNonCombat}
            statusList={statusList}
            comfort={comfort}
            comfortMeta={comfortMeta}
            comfortTooltip={comfortTooltip}
            resolvedConsumableBuffs={resolvedConsumableBuffs}
            pendingPoints={pendingPoints}
            coreStatsByName={coreStatsByName}
            specialMods={specialMods}
            activeBreakpoints={activeBreakpoints}
            apexStat={apexStat}
            allocationPreviewMap={allocationPreviewMap}
            charLevelNum={charLevelNum}
            respecInfo={respecInfo}
            isOverCapacity={isOverCapacity}
            allocating={allocating}
            processingTurn={processingTurn}
            onAllocate={handleAllocate}
            onOpenApexModal={handleOpenApexModal}
            onOpenRespecModal={handleOpenRespecModal}
            onRespecAttributes={onRespecAttributes}
          />
        )}

        {effectiveHeroTab === 'combat' && (
          <HeroCombatTab
            combatGrid={combatGrid}
            isMixedDualWield={isMixedDualWield}
            mixedMeleePower={mixedMeleePower}
            mixedRangedPower={mixedRangedPower}
            buildcraftStatsRows={buildcraftStatsRows}
            wardsModel={wardsModel}
            wardsOpen={wardsOpen}
            setWardsOpen={setWardsOpen}
          />
        )}

        {effectiveHeroTab === 'abilities' && hasAbilitiesTab && (
          <CharacterGrimoireSection
            character={character}
            session={session}
            scenarioKey={scenarioKey}
            skillsMeta={skillsMeta}
            embedded={true}
            onCastSpell={onCastSpell}
            onRefreshCharacter={onRefreshCharacter}
            processingTurn={processingTurn}
            highlightedSpellKey={highlightedSpellKey}
            spellCardRefs={spellCardRefs}
            pinnedIdsOverride={pinnedSpellIds}
            pinBusyIdOverride={pinBusyId}
            onTogglePinOverride={handleToggleSpellPin}
          />
        )}
      </div>

      <HeroAppearanceModal
        isOpen={showAppearanceModal}
        onClose={() => setShowAppearanceModal(false)}
        character={character}
        isAgeLocked={isAgeLocked}
        isAdultFieldAgent={isAdultFieldAgent}
        isNsfw={isNsfw}
        isMale={isMale}
        feralRearExcluded={feralRearExcluded}
        editAgeGroup={editAgeGroup}
        setEditAgeGroup={setEditAgeGroup}
        editStature={editStature}
        setEditStature={setEditStature}
        editPhysique={editPhysique}
        setEditPhysique={setEditPhysique}
        editBSize={editBSize}
        setEditBSize={setEditBSize}
        editPSize={editPSize}
        setEditPSize={setEditPSize}
        editTexture={editTexture}
        setEditTexture={setEditTexture}
        editRSize={editRSize}
        setEditRSize={setEditRSize}
        editRTexture={editRTexture}
        setEditRTexture={setEditRTexture}
        allowedEditPhysiques={allowedEditPhysiques}
        editSizeTier={editSizeTier}
        allowedEditTextures={allowedEditTextures}
        editRearTier={editRearTier}
        allowedEditRearTextures={allowedEditRearTextures}
        editSpeciesSurface={editSpeciesSurface}
        savingApp={savingApp}
        onSave={handleSaveAppearance}
      />

      <ApexConfirmModal
        isOpen={Boolean(apexModalStat)}
        stat={apexModalStat}
        statLabel={apexModalStat ? coreStatsByName[apexModalStat]?.fullLabel : ''}
        submitting={allocating !== null}
        error={apexError}
        onClose={() => {
          setApexModalStat(null);
          setApexError(null);
        }}
        onConfirm={() => {
          if (apexModalStat) {
            handleAllocate(apexModalStat, { confirmApex: true });
          }
        }}
      />

      <RespecConfirmModal
        isOpen={showRespecModal}
        respecInfo={respecInfo}
        apexStat={apexStat}
        submitting={respecSubmitting}
        error={respecError}
        onClose={() => {
          setShowRespecModal(false);
          setRespecError(null);
        }}
        onConfirm={handleConfirmRespec}
      />
    </div>
  );
};

export default CharacterSheet;

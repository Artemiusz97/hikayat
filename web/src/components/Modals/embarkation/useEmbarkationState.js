import { useState, useEffect, useMemo, useRef } from 'react';
import { copyToClipboard } from '../../../utils/clipboard';
import { apiCall } from '../../../api/client';
import {
  classifyAssetSizeTierClient,
  classifyRearSizeTierClient,
  healRearTextureForSelection,
  healTextureForSelection,
  isFeralRearExcluded,
  isMaleGender,
} from '../../../utils/anatomyOptions';

export const STAT_KEYS = [
  { key: 'str', code: 'STR', label: 'Strength' },
  { key: 'per', code: 'PER', label: 'Perception' },
  { key: 'end', code: 'END', label: 'Endurance' },
  { key: 'cha', code: 'CHA', label: 'Charisma' },
  { key: 'int', code: 'INT', label: 'Intelligence' },
  { key: 'agi', code: 'AGI', label: 'Agility' },
  { key: 'luk', code: 'LUK', label: 'Luck' },
];

const CHILD_AGE_GROUPS = new Set(['child', 'kid', 'juvenile', 'preteen', 'pre_teen', 'toddler']);

export function isChildAgeGroup(rawAgeGroup) {
  return CHILD_AGE_GROUPS.has(String(rawAgeGroup || '').trim().toLowerCase().replace(/[\s-]+/g, '_'));
}

export const BREAST_SIZE_LABELS = {
  flat: ['character.breast_flat', 'Flat (AA-Cup / Barely There)'],
  small: ['character.breast_petite', 'Petite / Modest (A-B Cup)'],
  average: ['character.breast_proportional', 'Proportional (C-Cup)'],
  large: ['character.breast_voluptuous', 'Voluptuous / Full (D-DD Cup)'],
  huge: ['character.breast_bountiful', 'Bountiful / Massive (E+ Cup)'],
};

export const PENIS_SIZE_LABELS = {
  small: ['character.penis_compact', 'Petite / Modest (Compact)'],
  average: ['character.penis_average', 'Proportional (Average)'],
  large: ['character.penis_large', 'Well-Endowed / Formidable (Large)'],
  huge: ['character.penis_huge', 'Massive / Heavy (Huge)'],
};

function computeClassPreset(className = '', classDesc = '') {
  const text = `${className} ${classDesc}`.toLowerCase();
  if (/mage|wizard|sorcerer|warlock|arcan|scholar|psion|netrunner|alchemist|hacker|technolog|esper|scribe|investigator|ordnance specialist|countermeasure tech|tester|tinkerer|cartographer|occultist|mystic|shaman/.test(text)) {
    return { str: 1, per: 2, end: 2, cha: 1, int: 4, agi: 1, luk: 1 };
  }
  if (/rogue|thief|assassin|ranger|scout|sniper|infiltrator|smuggler|delinquent|marksman|overwatch|telemetry specialist|licensed field specialist|wetwork|stalker|runner|trouble-shooter|courier|ninja|spy/.test(text)) {
    return { str: 1, per: 3, end: 1, cha: 1, int: 1, agi: 3, luk: 2 };
  }
  if (/paladin|knight|templar|guardian|vanguard|enforcer|juggernaut|breacher|entry specialist|recovery operator|engineer|warden|strike operator|perimeter guard|brawler|mercenary|soldier/.test(text)) {
    return { str: 3, per: 1, end: 3, cha: 2, int: 1, agi: 1, luk: 1 };
  }
  if (/bard|diplomat|idol|president|noble|social|merchant|cleric|healer|priest|ritualist|broker|exorcist|escort|containment agent|containment specialist|counselor|negotiator/.test(text)) {
    return { str: 1, per: 1, end: 2, cha: 4, int: 2, agi: 1, luk: 1 };
  }
  return { str: 3, per: 1, end: 3, cha: 1, int: 1, agi: 2, luk: 1 };
}

export function useEmbarkationState({ isOpen, onClose, character, onEmbark, scenarios, targetSlot, activeUiLang, t }) {
  const [step, setStep] = useState(1);
  const [scenario, setScenario] = useState(() => {
    const cScen = character?.scenario;
    return (cScen && !['none', 'null', 'undefined'].includes(String(cScen).trim().toLowerCase())) ? cScen : 'fantasy';
  });
  const [customTags, setCustomTags] = useState(['fantasy']);
  const [selectedHookId, setSelectedHookId] = useState('random');
  const [hookArchetypeFilter, setHookArchetypeFilter] = useState('all');
  const [hookQuickFilter, setHookQuickFilter] = useState('all');

  const [classMode, setClassMode] = useState('preset');
  const [charClass, setCharClass] = useState(character?.char_class || 'Warrior');
  const [customClassName, setCustomClassName] = useState('');
  const [customClassDesc, setCustomClassDesc] = useState('');

  const [weaponMode, setWeaponMode] = useState('preset');
  const [startingWeapon, setStartingWeapon] = useState('Rusty Sword');
  const [customWeaponName, setCustomWeaponName] = useState('');
  const [customWeaponDesc, setCustomWeaponDesc] = useState('');
  const [weaponArchetypeOverride, setWeaponArchetypeOverride] = useState('');
  const [weaponProfile, setWeaponProfile] = useState(null);
  const [previewingWeapon, setPreviewingWeapon] = useState(false);

  const [startingFaction, setStartingFaction] = useState('public_agency');
  const [originMode, setOriginMode] = useState('student');
  const [studentGrade, setStudentGrade] = useState('Sophomore');
  const [attribute, setAttribute] = useState(character?.attribute || 'fire');
  const [combatArchetype, setCombatArchetype] = useState(character?.combat_archetype || 'vanguard');
  const [abilityMedium, setAbilityMedium] = useState(character?.ability_medium || 'direct_manifestation');
  const [previewStartingItems, setPreviewStartingItems] = useState(null);

  const [templates, setTemplates] = useState(null);
  const [_loading, setLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState(null);
  const [stats, setStats] = useState({ str: 1, per: 1, end: 1, cha: 1, int: 1, agi: 1, luk: 1 });
  const [regeneratedLoadout, setRegeneratedLoadout] = useState(null);
  const [regeneratingGear, setRegeneratingGear] = useState(false);

  const [breastSize, setBreastSize] = useState('average');
  const [penisSize, setPenisSize] = useState('average');
  const [assetTexture, setAssetTexture] = useState('');
  const [rearSize, setRearSize] = useState('average');
  const [rearTexture, setRearTexture] = useState('');
  const [anatomyExpanded, setAnatomyExpanded] = useState(false);

  const [mode, setMode] = useState('solo');
  const [isPublic, setIsPublic] = useState(false);
  const [skipPrologue, setSkipPrologue] = useState(false);
  const [shareLink, setShareLink] = useState('');
  const [copied, setCopied] = useState(false);
  const copyTimerRef = useRef(null);
  const isMountedRef = useRef(true);
  const gearAbortRef = useRef(null);

  useEffect(() => {
    isMountedRef.current = true;
    return () => {
      isMountedRef.current = false;
      if (copyTimerRef.current) clearTimeout(copyTimerRef.current);
      if (gearAbortRef.current) {
        try {
          gearAbortRef.current.abort();
        } catch {}
      }
    };
  }, []);

  const isNsfw = useMemo(() => {
    if (scenario === 'nsfw_high_school_drama' || String(scenario).toLowerCase().includes('nsfw')) return true;
    if (scenario === 'custom' && customTags.includes('nsfw')) return true;
    const scenObj = scenarios.find((s) => s.key === scenario);
    if (scenObj?.tags?.includes('nsfw')) return true;
    return false;
  }, [scenario, customTags, scenarios]);

  const familyRootOf = (s) => s?.family_root || s?.key;
  const familyRoots = useMemo(() => scenarios.filter((s) => familyRootOf(s) === s.key), [scenarios]);
  const activeFamily = useMemo(() => {
    if (scenario === 'custom') return 'custom';
    const scenObj = scenarios.find((s) => s.key === scenario);
    return scenObj ? familyRootOf(scenObj) : scenario;
  }, [scenario, scenarios]);
  const familyVariants = useMemo(
    () => (activeFamily === 'custom' ? [] : scenarios.filter((s) => familyRootOf(s) === activeFamily)),
    [activeFamily, scenarios]
  );

  const isMale = useMemo(() => isMaleGender(character?.gender), [character?.gender]);
  const feralRearExcluded = useMemo(() => isFeralRearExcluded(character?.race), [character?.race]);
  const charAgeGroup = useMemo(() => {
    const topAge = character?.age_group != null ? String(character.age_group).trim() : '';
    const appAge = character?.appearance?.age_group != null ? String(character.appearance.age_group).trim() : '';
    return topAge || appAge || undefined;
  }, [character?.age_group, character?.appearance?.age_group]);
  const isChild = useMemo(() => isChildAgeGroup(charAgeGroup), [charAgeGroup]);

  useEffect(() => {
    let cancelled = false;
    const publicUrlController = new AbortController();
    if (isOpen && character) {
      setStats({
        str: character.str_ ?? character.str ?? 1,
        per: character.per_ ?? character.per ?? 1,
        end: character.end_ ?? character.end ?? 1,
        cha: character.cha ?? 1,
        int: character.int_ ?? character.int ?? 1,
        agi: character.agi ?? 1,
        luk: character.luk ?? 1,
      });
      const appObj = character.appearance || {};
      const rawBSize = appObj.breast_size || character.breast_size || 'average';
      const rawPSize = appObj.penis_size || character.penis_size || 'average';
      const bTier = classifyAssetSizeTierClient(rawBSize, false);
      const pTier = classifyAssetSizeTierClient(rawPSize, true);
      setBreastSize(bTier);
      setPenisSize(pTier);
      const rawTex = appObj.asset_texture || character.asset_texture || '';
      const activeTier = isMale ? pTier : bTier;
      setAssetTexture(healTextureForSelection(rawTex, isMale, activeTier));
      const rawRSize = appObj.rear_size || character.rear_size || 'average';
      const rTier = classifyRearSizeTierClient(rawRSize);
      setRearSize(rTier);
      const rawRTex = appObj.rear_texture || character.rear_texture || '';
      setRearTexture(healRearTextureForSelection(rawRTex, rTier));
      setAnatomyExpanded(!(appObj.breast_size || appObj.penis_size || appObj.rear_size || character.breast_size || character.penis_size || character.rear_size));
      setAttribute(character.attribute || 'fire');
      setCombatArchetype(character.combat_archetype || 'vanguard');
      setAbilityMedium(character.ability_medium || 'direct_manifestation');
      if (character.scenario && !['none', 'null', 'undefined'].includes(String(character.scenario).trim().toLowerCase())) {
        setScenario(character.scenario);
      }
      setStep(1);
      setSelectedHookId('random');
      setHookArchetypeFilter('all');
      setHookQuickFilter('all');
      setClassMode('preset');
      setCustomClassName('');
      setCustomClassDesc('');
      setWeaponMode('preset');
      setCustomWeaponName('');
      setCustomWeaponDesc('');
      setWeaponArchetypeOverride('');
      setWeaponProfile(null);
      setPreviewingWeapon(false);
      setRegeneratedLoadout(null);
      setPreviewStartingItems(null);
      setError(null);
      setMode('solo');
      setIsPublic(false);
      setSkipPrologue(false);

      apiCall('/api/server/public-url', { signal: publicUrlController.signal }).then((res) => {
        const publicUrl = res?.public_url || res?.url || '';
        if (!cancelled && publicUrl) setShareLink(publicUrl);
      }).catch((err) => {
        if (err?.name === 'AbortError' || err?.isUserAbort || cancelled) return;
      });
    }
    return () => {
      cancelled = true;
      publicUrlController.abort();
    };
  }, [isOpen, character, isMale]);

  const tagsParam = useMemo(() => (scenario === 'custom' ? customTags.join(',') : ''), [scenario, customTags]);
  const charClassRef = useRef(charClass);
  charClassRef.current = charClass;

  useEffect(() => {
    if (!isOpen) return;
    let cancelled = false;
    const controller = new AbortController();
    setLoading(true);
    const params = new URLSearchParams();
    if (scenario === 'custom') {
      params.set('scenario', 'custom');
      params.set('tags', tagsParam || 'fantasy');
    } else {
      params.set('scenario', scenario || 'fantasy');
    }
    params.set('lang', activeUiLang);
    if (character?.id != null && character.id !== '') {
      params.set('character_id', String(character.id));
    }
    params.set('is_child', isChild ? 'true' : 'false');
    const query = `/api/class-templates?${params.toString()}`;

    apiCall(query, { signal: controller.signal })
      .then((data) => {
        if (cancelled) return;
        setTemplates(data);
        const activeClassesObj = data?.classes || {};
        const classNames = Object.keys(activeClassesObj);
        if (classNames.length > 0 && !classNames.includes(charClassRef.current)) {
          setCharClass(classNames[0]);
        }
        setRegeneratedLoadout(null);
        setWeaponProfile(null);
      })
      .catch((err) => {
        if (err?.name === 'AbortError' || err?.isUserAbort || cancelled) return;
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
      controller.abort();
    };
  }, [isOpen, scenario, tagsParam, activeUiLang, character?.id, isChild]);

  const isAnomalousHighSchool = useMemo(() => {
    if (templates?.is_anomalous_high_school) return true;
    const scenStr = String(scenario || '').toLowerCase();
    return [
      'anomalous_high_school',
      'nsfw_gore_anomalous_high_school',
      'furry_anomalous_high_school',
      'nsfw_furry_gore_anomalous_high_school',
    ].includes(scenStr);
  }, [templates, scenario]);

  const isAnomalousIncursions = useMemo(() => {
    if (templates?.is_anomalous_incursions) return true;
    const scenStr = String(scenario || '').toLowerCase();
    return [
      'anomalous_incursions',
      'nsfw_gore_anomalous_incursions',
      'furry_anomalous_incursions',
      'nsfw_furry_gore_anomalous_incursions',
      'urban_anomalies',
      'anomalous_high_school',
      'nsfw_gore_anomalous_high_school',
      'furry_anomalous_high_school',
      'nsfw_furry_gore_anomalous_high_school',
    ].includes(scenStr);
  }, [templates, scenario]);

  const isNonCombat = useMemo(() => {
    if (isAnomalousIncursions) return false;
    if (templates?.is_non_combat) return true;
    if (scenario === 'custom' && (customTags.includes('non_combat') || customTags.includes('non-combat'))) return true;
    const scenStr = String(scenario || '').toLowerCase();
    if (scenStr.includes('high_school') || scenStr.includes('school')) return true;
    const scenObj = scenarios.find((s) => s.key === scenario);
    if (scenObj?.tags?.some((tag) => tag === 'non_combat' || tag === 'non-combat')) return true;
    return false;
  }, [isAnomalousIncursions, templates, scenario, customTags, scenarios]);

  const effectiveFaction = useMemo(() => {
    if (isAnomalousHighSchool && originMode === 'student') {
      return 'student_freelancer';
    }
    return startingFaction || 'public_agency';
  }, [isAnomalousHighSchool, originMode, startingFaction]);

  const availableHooks = useMemo(() => {
    if (isAnomalousIncursions && templates?.faction_starting_hooks) {
      const facHooks = templates.faction_starting_hooks[effectiveFaction];
      if (Array.isArray(facHooks)) return facHooks;
    }
    return Array.isArray(templates?.starting_hooks) ? templates.starting_hooks : [];
  }, [isAnomalousIncursions, templates, effectiveFaction]);

  useEffect(() => {
    if (selectedHookId === 'random') return;
    if (!availableHooks.some((h) => h.id === selectedHookId)) {
      setSelectedHookId('random');
    }
  }, [availableHooks, selectedHookId]);

  useEffect(() => {
    setHookArchetypeFilter('all');
    setHookQuickFilter('all');
  }, [scenario, effectiveFaction, originMode, isChild]);

  useEffect(() => {
    if (hookQuickFilter === 'all') return;
    const hasMatch = availableHooks.some(
      (h) => Array.isArray(h?.feature_badges) && h.feature_badges.includes(hookQuickFilter)
    );
    if (!hasMatch) {
      setHookQuickFilter('all');
    }
  }, [availableHooks, hookQuickFilter]);

  const selectedHook = useMemo(
    () => (selectedHookId === 'random' ? null : availableHooks.find((h) => h.id === selectedHookId) || null),
    [availableHooks, selectedHookId]
  );

  const activeClassesMap = useMemo(() => {
    if (isAnomalousIncursions && templates?.faction_classes?.[effectiveFaction]) {
      return templates.faction_classes[effectiveFaction];
    }
    return templates?.classes || {};
  }, [isAnomalousIncursions, templates, effectiveFaction]);

  const activeClassInfo = useMemo(
    () => activeClassesMap[charClass] || {},
    [activeClassesMap, charClass]
  );

  const weaponsList = useMemo(() => {
    if (isAnomalousIncursions && templates?.faction_starting_weapons?.[effectiveFaction]) {
      return templates.faction_starting_weapons[effectiveFaction];
    }
    const rawList = (templates?.starting_weapons || []).map((w) => (typeof w === 'object' ? w.name : w));
    return rawList.length > 0 ? rawList : ['Rusty Sword', 'Oak Staff', 'Hunting Bow', 'Iron Dagger'];
  }, [isAnomalousIncursions, templates, effectiveFaction]);

  const weaponArchetypeOptions = useMemo(
    () => (Array.isArray(templates?.weapon_archetype_options) ? templates.weapon_archetype_options : []),
    [templates?.weapon_archetype_options]
  );

  useEffect(() => {
    const classNames = Object.keys(activeClassesMap);
    if (classNames.length > 0 && !classNames.includes(charClass)) {
      setCharClass(classNames[0]);
    }
  }, [activeClassesMap, charClass]);

  useEffect(() => {
    if (weaponsList.length > 0 && !weaponsList.includes(startingWeapon)) {
      setStartingWeapon(weaponsList[0]);
    }
  }, [weaponsList, startingWeapon]);

  const weaponsDisplayMap = useMemo(
    () => templates?.starting_weapons_localized || {},
    [templates?.starting_weapons_localized]
  );

  const effectiveCharClass = useMemo(() => {
    if (classMode === 'custom') {
      return customClassName.trim() || charClass || 'Adventurer';
    }
    return charClass;
  }, [classMode, customClassName, charClass]);

  const effectiveClassDesc = useMemo(() => {
    if (classMode === 'custom') {
      return customClassDesc.trim();
    }
    return activeClassInfo?.canonical_description || activeClassInfo?.description || '';
  }, [classMode, customClassDesc, activeClassInfo]);

  const effectiveWeaponName = useMemo(() => {
    if (isNonCombat) return '';
    if (weaponMode === 'custom') return customWeaponName.trim();
    return startingWeapon;
  }, [isNonCombat, weaponMode, customWeaponName, startingWeapon]);

  const effectiveWeaponDesc = useMemo(() => {
    if (isNonCombat || weaponMode !== 'custom') return '';
    return customWeaponDesc.trim();
  }, [isNonCombat, weaponMode, customWeaponDesc]);

  const effectiveWeaponArchetype = useMemo(() => {
    if (isNonCombat || weaponMode !== 'custom') return '';
    return weaponArchetypeOverride || '';
  }, [isNonCombat, weaponMode, weaponArchetypeOverride]);

  const displayedLoadout = useMemo(() => {
    const resolveGenderSlashLabel = (labelStr) => {
      if (!labelStr || !String(labelStr).includes(' / ')) return labelStr;
      const parts = String(labelStr).split(' / ').map((s) => s.trim());
      if (parts.length === 2) return isMale ? parts[1] : parts[0];
      return labelStr;
    };
    let loadout = {};
    const locGear = activeClassInfo?.starter_gear_localized || {};
    if (regeneratedLoadout) {
      loadout = { ...regeneratedLoadout };
    } else if (classMode === 'preset') {
      const rawGear = activeClassInfo?.starter_gear || {};
      Object.entries(rawGear).forEach(([slot, entry]) => {
        if (slot === 'Weapon' || slot === 'Main Weapon' || !entry) return;
        if (isNonCombat && ['Main Weapon', 'Off-Hand Weapon', 'Shield', 'Armor'].includes(slot)) return;
        if ((slot === 'Bra' || slot === 'Underwear') && (!isNsfw || isChild)) return;
        if (slot === 'Bra' && isMale) return;
        if (Array.isArray(entry) && entry.length >= 1) {
          const locSlot = locGear[slot];
          const dispName = Array.isArray(locSlot) && locSlot[0] ? resolveGenderSlashLabel(locSlot[0]) : resolveGenderSlashLabel(entry[0]);
          const dispDesc = Array.isArray(locSlot) && locSlot[1] ? String(locSlot[1]) : (entry[1] ? String(entry[1]) : 'Starter equipment');
          loadout[slot] = {
            name: entry[0],
            display_name: dispName,
            description: entry[1] ? String(entry[1]) : 'Starter equipment',
            display_description: dispDesc,
          };
        } else if (typeof entry === 'object' && entry.name) {
          loadout[slot] = entry;
        }
      });
    }

    if (isNonCombat) {
      delete loadout['Weapon'];
      delete loadout['Main Weapon'];
      delete loadout['Off-Hand Weapon'];
      delete loadout['Shield'];
      delete loadout['Armor'];
    } else if (effectiveWeaponName) {
      const existingMain = loadout['Main Weapon'];
      const existingMainName = String(existingMain?.name || '').trim();
      delete loadout['Weapon'];
      if (
        !existingMain
        || !isAnomalousIncursions
        || weaponMode === 'custom'
        || (existingMainName && existingMainName !== effectiveWeaponName)
      ) {
        loadout['Main Weapon'] = {
          name: effectiveWeaponName,
          display_name: weaponMode === 'custom' ? effectiveWeaponName : (weaponsDisplayMap[effectiveWeaponName] || effectiveWeaponName),
          description: effectiveWeaponDesc || 'Starter weapon',
        };
      }
    } else {
      if (loadout['Weapon'] && !loadout['Main Weapon']) {
        loadout['Main Weapon'] = loadout['Weapon'];
      }
      delete loadout['Weapon'];
    }
    if (!isNsfw || isChild) {
      delete loadout['Bra'];
      delete loadout['Underwear'];
    } else if (isMale) {
      delete loadout['Bra'];
    }
    return loadout;
  }, [
    regeneratedLoadout,
    activeClassInfo,
    classMode,
    isNonCombat,
    isAnomalousIncursions,
    effectiveWeaponName,
    effectiveWeaponDesc,
    weaponMode,
    isMale,
    isNsfw,
    isChild,
    weaponsDisplayMap,
  ]);

  const displayedOutfitLoadout = useMemo(() => {
    const out = {};
    Object.entries(displayedLoadout || {}).forEach(([slot, item]) => {
      const low = String(slot).trim().toLowerCase();
      if (low === 'weapon' || low === 'main weapon') return;
      out[slot] = item;
    });
    return out;
  }, [displayedLoadout]);

  const latestWeaponRef = useRef({
    weaponMode,
    startingWeapon,
  });
  latestWeaponRef.current = {
    weaponMode,
    startingWeapon,
  };

  useEffect(() => {
    if (!isOpen || !isAnomalousIncursions || !charClass || classMode !== 'preset') {
      if (!isAnomalousIncursions) setPreviewStartingItems(null);
      return;
    }
    let cancelled = false;
    const controller = new AbortController();
    const snapWeapon = latestWeaponRef.current;
    setRegeneratingGear(true);
    apiCall('/api/character/preview-gear', {
      method: 'POST',
      signal: controller.signal,
      body: JSON.stringify({
        char_class: charClass,
        scenario,
        tags: scenario === 'custom' ? customTags : undefined,
        gender: character?.gender || 'Male',
        race: character?.race || 'Human',
        age_group: charAgeGroup,
        starting_weapon: isNonCombat ? '' : (snapWeapon.weaponMode === 'preset' ? snapWeapon.startingWeapon : ''),
        force_dynamic: true,
        starting_faction: effectiveFaction,
        origin_mode: isAnomalousHighSchool ? originMode : undefined,
      }),
    })
      .then((res) => {
        if (cancelled) return;
        if (res?.loadout && Object.keys(res.loadout).length > 0) {
          setRegeneratedLoadout(res.loadout);
        }
        if (res?.starting_items) setPreviewStartingItems(res.starting_items);
        if (res?.weapon_profile && latestWeaponRef.current.weaponMode === 'preset') {
          setWeaponProfile(res.weapon_profile);
        }
      })
      .catch((err) => {
        if (err?.name === 'AbortError' || err?.isUserAbort || cancelled) return;
        console.error(err);
      })
      .finally(() => {
        if (!cancelled) setRegeneratingGear(false);
      });
    return () => {
      cancelled = true;
      controller.abort();
    };
  }, [
    isOpen,
    isAnomalousIncursions,
    isAnomalousHighSchool,
    originMode,
    effectiveFaction,
    charClass,
    classMode,
    scenario,
    character?.gender,
    character?.race,
    charAgeGroup,
    isNonCombat,
    customTags,
  ]);

  // Debounced live weapon profile preview when customizing weapon or viewing Step 2
  useEffect(() => {
    if (!isOpen || isNonCombat || step !== 2) {
      return;
    }
    if (weaponMode === 'preset') {
      if (!startingWeapon) {
        setWeaponProfile(null);
        return;
      }
    } else if (!customWeaponName.trim()) {
      setWeaponProfile(null);
      setPreviewingWeapon(false);
      return;
    }

    let cancelled = false;
    const controller = new AbortController();
    const delayMs = weaponMode === 'custom' ? 280 : 120;
    setPreviewingWeapon(true);

    const timer = setTimeout(() => {
      apiCall('/api/character/preview-gear', {
        method: 'POST',
        signal: controller.signal,
        body: JSON.stringify({
          char_class: effectiveCharClass,
          class_description: classMode === 'custom' && customClassDesc.trim() ? customClassDesc.trim() : undefined,
          scenario,
          tags: scenario === 'custom' ? customTags : undefined,
          gender: character?.gender || 'Male',
          race: character?.race || 'Human',
          age_group: charAgeGroup,
          starting_weapon: effectiveWeaponName,
          weapon_description: effectiveWeaponDesc || undefined,
          weapon_archetype_override: effectiveWeaponArchetype || undefined,
          force_dynamic: false,
          starting_faction: isAnomalousIncursions ? effectiveFaction : undefined,
          origin_mode: isAnomalousHighSchool ? originMode : undefined,
        }),
      })
        .then((res) => {
          if (cancelled) return;
          setWeaponProfile(res?.weapon_profile || null);
        })
        .catch((err) => {
          if (err?.name === 'AbortError' || err?.isUserAbort || cancelled) return;
        })
        .finally(() => {
          if (!cancelled) setPreviewingWeapon(false);
        });
    }, delayMs);

    return () => {
      cancelled = true;
      clearTimeout(timer);
      controller.abort();
      setPreviewingWeapon(false);
    };
  }, [
    isOpen,
    isNonCombat,
    step,
    weaponMode,
    startingWeapon,
    customWeaponName,
    customWeaponDesc,
    weaponArchetypeOverride,
    effectiveCharClass,
    classMode,
    customClassDesc,
    effectiveWeaponName,
    effectiveWeaponDesc,
    effectiveWeaponArchetype,
    scenario,
    customTags,
    character?.gender,
    character?.race,
    charAgeGroup,
    isAnomalousIncursions,
    isAnomalousHighSchool,
    effectiveFaction,
    originMode,
  ]);

  const maxTotalPoints = 12;
  const totalAllocated = Object.values(stats).reduce((acc, v) => acc + Number(v || 1), 0);
  const pointsRemaining = maxTotalPoints - totalAllocated;

  const handleApplyPreset = () => {
    setStats(computeClassPreset(effectiveCharClass, effectiveClassDesc));
  };

  const adjustStat = (key, delta) => {
    setStats((prev) => {
      const next = (prev[key] ?? 1) + delta;
      if (next < 1 || next > 10) return prev;
      if (delta > 0 && pointsRemaining <= 0) return prev;
      return { ...prev, [key]: next };
    });
  };

  const handleRegenerateEquipment = async ({ useAiCustomGear = false } = {}) => {
    if (regeneratingGear) return;
    if (gearAbortRef.current) {
      try {
        gearAbortRef.current.abort();
      } catch {}
    }
    const controller = new AbortController();
    gearAbortRef.current = controller;
    setRegeneratingGear(true);
    try {
      const res = await apiCall('/api/character/preview-gear', {
        method: 'POST',
        signal: controller.signal,
        body: JSON.stringify({
          char_class: effectiveCharClass,
          class_description: classMode === 'custom' && customClassDesc.trim() ? customClassDesc.trim() : undefined,
          scenario,
          tags: scenario === 'custom' ? customTags : undefined,
          gender: character?.gender || 'Male',
          race: character?.race || 'Human',
          age_group: charAgeGroup,
          starting_weapon: isNonCombat ? '' : effectiveWeaponName,
          weapon_description: effectiveWeaponDesc || undefined,
          weapon_archetype_override: effectiveWeaponArchetype || undefined,
          force_dynamic: true,
          use_ai_custom_gear: Boolean(useAiCustomGear),
          starting_faction: isAnomalousIncursions ? effectiveFaction : undefined,
          origin_mode: isAnomalousHighSchool ? originMode : undefined,
        }),
      });
      if (!isMountedRef.current || gearAbortRef.current !== controller) return;
      if (res?.loadout && Object.keys(res.loadout).length > 0) setRegeneratedLoadout(res.loadout);
      if (res?.starting_items) setPreviewStartingItems(res.starting_items);
      if (res?.weapon_profile) setWeaponProfile(res.weapon_profile);
    } catch (err) {
      if (err?.name === 'AbortError' || err?.isUserAbort) return;
      console.error(err);
    } finally {
      if (gearAbortRef.current === controller) {
        gearAbortRef.current = null;
      }
      if (isMountedRef.current) setRegeneratingGear(false);
    }
  };

  const toggleCustomTag = (tagKey) => {
    setCustomTags((prev) => (prev.includes(tagKey) ? prev.filter((tag) => tag !== tagKey) : [...prev, tagKey]));
  };

  const copyLink = async () => {
    if (!shareLink) return;
    if (await copyToClipboard(shareLink)) {
      setCopied(true);
      if (copyTimerRef.current) clearTimeout(copyTimerRef.current);
      copyTimerRef.current = setTimeout(() => setCopied(false), 2000);
    }
  };

  const buildEmbarkPayload = () => {
    const finalBSize = isNsfw && !isMale ? breastSize : undefined;
    const finalPSize = isNsfw && isMale ? penisSize : undefined;
    const finalTexture = isNsfw ? assetTexture : undefined;
    const finalRSize = isNsfw && !feralRearExcluded ? rearSize : undefined;
    const finalRTexture = isNsfw && !feralRearExcluded ? rearTexture : undefined;

    const finalWeaponName = isNonCombat ? '' : effectiveWeaponName;
    const finalStarterLoadout = { ...(displayedLoadout || {}) };
    delete finalStarterLoadout['Weapon'];
    if (!isNonCombat && finalWeaponName) {
      const curMain = finalStarterLoadout['Main Weapon'];
      if (!curMain?.effect || String(curMain?.name || '').trim() !== finalWeaponName) {
        finalStarterLoadout['Main Weapon'] = {
          name: finalWeaponName,
          description: effectiveWeaponDesc || 'Starter weapon',
        };
      }
    }

    return {
      finalBSize,
      finalPSize,
      finalTexture,
      finalRSize,
      finalRTexture,
      embarkArgs: {
        slot: targetSlot || 1,
        scenario,
        mode,
        is_public: mode !== 'solo' ? isPublic : false,
        skip_prologue: Boolean(skipPrologue),
        tags: scenario === 'custom' ? customTags : undefined,
        starting_hook_id:
          selectedHookId && selectedHookId !== 'random'
            ? selectedHookId
            : hookArchetypeFilter !== 'all'
              && ['hub_launchpad', 'in_media_res', 'delve_threshold'].includes(hookArchetypeFilter)
              ? `random:${hookArchetypeFilter}`
              : 'random',
        char_class: effectiveCharClass,
        class_description: classMode === 'custom' && customClassDesc.trim() ? customClassDesc.trim() : undefined,
        weapon_name: finalWeaponName,
        weapon_description: !isNonCombat && weaponMode === 'custom' && customWeaponDesc.trim() ? customWeaponDesc.trim() : undefined,
        weapon_archetype_override: !isNonCombat && weaponMode === 'custom' && weaponArchetypeOverride ? weaponArchetypeOverride : undefined,
        starter_loadout: finalStarterLoadout,
        starting_items: isAnomalousIncursions && previewStartingItems ? previewStartingItems : undefined,
        starting_faction: isAnomalousIncursions ? effectiveFaction : undefined,
        origin_mode: isAnomalousHighSchool ? originMode : undefined,
        student_grade: isAnomalousHighSchool && originMode === 'student' ? studentGrade : undefined,
        attribute: isAnomalousIncursions ? attribute : undefined,
        combat_archetype: isAnomalousIncursions ? combatArchetype : undefined,
        ability_medium: isAnomalousIncursions ? abilityMedium : undefined,
        str_val: stats.str,
        per: stats.per,
        end: stats.end,
        cha: stats.cha,
        int_val: stats.int,
        agi: stats.agi,
        luk: stats.luk,
        breast_size: finalBSize,
        penis_size: finalPSize,
        asset_texture: finalTexture,
        rear_size: finalRSize,
        rear_texture: finalRTexture,
      },
    };
  };

  const submitEmbark = async () => {
    if (submitting) return;
    setSubmitting(true);
    setError(null);
    try {
      const { finalBSize, finalPSize, finalTexture, finalRSize, finalRTexture, embarkArgs } = buildEmbarkPayload();

      if (isNsfw && character?.user_id) {
        try {
          await apiCall('/api/character/appearance', {
            method: 'POST',
            body: JSON.stringify({
              user_id: character.user_id,
              character_id: character.id,
              breast_size: finalBSize,
              penis_size: finalPSize,
              asset_texture: finalTexture,
              rear_size: finalRSize,
              rear_texture: finalRTexture,
            }),
          });
        } catch (syncErr) {
          console.warn('Character appearance background sync failed:', syncErr);
          setError(syncErr?.message || t('embark.anatomy_sync_warn', 'Failed to sync anatomy customization.'));
          return;
        }
      }

      await onEmbark(embarkArgs);
      if (isMountedRef.current) onClose();
    } catch (err) {
      if (isMountedRef.current) setError(err.message || 'Embarkation failed');
    } finally {
      if (isMountedRef.current) setSubmitting(false);
    }
  };

  const realmSummaryLabel = useMemo(() => {
    if (scenario === 'custom') {
      return t('embark.custom_realm_short', 'Custom Realm');
    }
    const found = scenarios.find((s) => s.key === scenario);
    return found?.display_name || found?.name || scenario;
  }, [scenario, scenarios, t]);

  const hookSummaryLabel = useMemo(() => {
    if (selectedHook?.title) return selectedHook.title;
    return t('embark.hook_random_title', 'Surprise Me (Random)');
  }, [selectedHook, t]);

  const classSummaryLabel = useMemo(() => {
    if (classMode === 'custom') {
      return customClassName.trim() || effectiveCharClass;
    }
    return activeClassInfo?.display_name || charClass;
  }, [classMode, customClassName, effectiveCharClass, activeClassInfo, charClass]);

  const weaponSummaryLabel = useMemo(() => {
    if (isNonCombat) return '';
    if (weaponMode === 'custom') {
      return customWeaponName.trim() || t('embark.custom_weapon_unset', 'Custom Weapon');
    }
    return weaponsDisplayMap[startingWeapon] || startingWeapon;
  }, [isNonCombat, weaponMode, customWeaponName, startingWeapon, weaponsDisplayMap, t]);

  const modeSummaryLabel = useMemo(() => {
    if (mode === 'turn') return t('embark.mode_turn', 'Multiplayer (Turn-Based)');
    if (mode === 'sync') return t('embark.mode_sync', 'Multiplayer (Sync)');
    return t('embark.mode_solo', 'Solo Adventure');
  }, [mode, t]);

  return {
    step,
    setStep,
    scenario,
    setScenario,
    customTags,
    toggleCustomTag,
    selectedHookId,
    setSelectedHookId,
    hookArchetypeFilter,
    setHookArchetypeFilter,
    hookQuickFilter,
    setHookQuickFilter,
    availableHooks,
    selectedHook,
    classMode,
    setClassMode,
    charClass,
    setCharClass,
    customClassName,
    setCustomClassName,
    customClassDesc,
    setCustomClassDesc,
    effectiveCharClass,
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
    weaponArchetypeOptions,
    weaponProfile,
    previewingWeapon,
    startingFaction,
    setStartingFaction,
    effectiveFaction,
    originMode,
    setOriginMode,
    studentGrade,
    setStudentGrade,
    attribute,
    setAttribute,
    combatArchetype,
    setCombatArchetype,
    abilityMedium,
    setAbilityMedium,
    templates,
    submitting,
    error,
    stats,
    pointsRemaining,
    handleApplyPreset,
    adjustStat,
    regeneratingGear,
    handleRegenerateEquipment,
    displayedLoadout,
    displayedOutfitLoadout,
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
    mode,
    setMode,
    isPublic,
    setIsPublic,
    skipPrologue,
    setSkipPrologue,
    shareLink,
    copied,
    copyLink,
    isNsfw,
    isMale,
    isChild,
    feralRearExcluded,
    isAnomalousHighSchool,
    isAnomalousIncursions,
    isNonCombat,
    familyRootOf,
    familyRoots,
    activeFamily,
    familyVariants,
    activeClassesMap,
    activeClassInfo,
    weaponsList,
    weaponsDisplayMap,
    realmSummaryLabel,
    hookSummaryLabel,
    classSummaryLabel,
    weaponSummaryLabel,
    modeSummaryLabel,
    submitEmbark,
  };
}

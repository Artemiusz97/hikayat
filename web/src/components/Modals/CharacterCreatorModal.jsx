import { useState, useEffect, useId, useCallback } from 'react';
import { useTranslation } from 'react-i18next';
import { X, Sparkles, Heart, Zap, Package, RotateCcw, Swords, Wand2, Crosshair, Wind, Dices, BookOpen } from 'lucide-react';
import { AcrylicModal, MotionButton } from '../Common/MotionPrimitives';
import CharLimitHint from '../Common/CharLimitHint';
import { INPUT_BOUNDS } from '../../constants/inputBounds';
import { PLAYER_AGE_GROUP_OPTIONS } from '../../utils/npcDemographics';
import {
  STATURE_OPTIONS,
  getAllowedPhysiqueOptions,
  healPhysiqueForSelection,
  rollClientBuild,
} from '../../utils/anatomyOptions';
import {
  SEASONS_ORDER,
  formatSeasonLabel,
  normalizeSeasonLength,
} from '../../utils/calendarFormat';

const STAT_KEYS_BY_CODE = {
  STR: { key: 'str', code: 'STR', label: 'Strength', emoji: '💪' },
  AGI: { key: 'agi', code: 'AGI', label: 'Agility', emoji: '🏹' },
  END: { key: 'end', code: 'END', label: 'Endurance', emoji: '🛡️' },
  INT: { key: 'int', code: 'INT', label: 'Intelligence', emoji: '🧠' },
  PER: { key: 'per', code: 'PER', label: 'Perception', emoji: '👁️' },
  CHA: { key: 'cha', code: 'CHA', label: 'Charisma', emoji: '🗣️' },
  LUK: { key: 'luk', code: 'LUK', label: 'Luck', emoji: '🍀' },
};

const CREATOR_STAT_GROUPS = [
  { id: 'body', labelKey: 'stats.group_body', fallback: 'Body', codes: ['STR', 'AGI', 'END'] },
  { id: 'mind', labelKey: 'stats.group_mind', fallback: 'Mind', codes: ['INT', 'PER', 'CHA'] },
  { id: 'fate', labelKey: 'stats.group_fate', fallback: 'Fate', codes: ['LUK'] },
];

const SUGGESTED_SPREAD_PRESETS = [
  { id: 'vanguard', labelKey: 'creator.spread_vanguard', fallback: 'Vanguard', stats: { str: 3, agi: 2, end: 3, int: 1, per: 1, cha: 1, luk: 1 } },
  { id: 'scholar', labelKey: 'creator.spread_scholar', fallback: 'Scholar', stats: { str: 1, agi: 1, end: 1, int: 3, per: 3, cha: 2, luk: 1 } },
  { id: 'trickster', labelKey: 'creator.spread_trickster', fallback: 'Trickster', stats: { str: 1, agi: 3, end: 1, int: 1, per: 2, cha: 1, luk: 3 } },
  { id: 'diplomat', labelKey: 'creator.spread_diplomat', fallback: 'Diplomat', stats: { str: 1, agi: 1, end: 2, int: 2, per: 2, cha: 3, luk: 1 } },
  { id: 'balanced', labelKey: 'creator.spread_balanced', fallback: 'Balanced', stats: { str: 2, agi: 1, end: 2, int: 2, per: 2, cha: 2, luk: 1 } },
];

const GENDER_OPTIONS = [
  { value: 'Male', labelKey: 'creator.gender_male', fallback: 'Male' },
  { value: 'Female', labelKey: 'creator.gender_female', fallback: 'Female' },
];

const RACE_OPTIONS = [
  { value: 'Human', labelKey: 'creator.race_human', fallback: 'Human' },
  { value: 'Elf', labelKey: 'creator.race_elf', fallback: 'Elf' },
  { value: 'Dwarf', labelKey: 'creator.race_dwarf', fallback: 'Dwarf' },
  { value: 'Beastfolk / Anthro', labelKey: 'creator.race_beastfolk', fallback: 'Beastfolk / Anthro' },
  { value: 'Cyborg', labelKey: 'creator.race_cyborg', fallback: 'Cyborg' },
];

const DEFAULT_STATS = { str: 1, per: 1, end: 1, cha: 1, int: 1, agi: 1, luk: 1 };

const CharacterCreatorModal = ({ isOpen, onClose, onCreateCharacter, seasonLength = 21 }) => {
  const safeSeasonLength = normalizeSeasonLength(seasonLength);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState(null);

  const [name, setName] = useState('');
  const [gender, setGender] = useState('Male');
  const [customGender, setCustomGender] = useState('');
  const [race, setRace] = useState('Human');
  const [customRace, setCustomRace] = useState('');
  const [raceDescription, setRaceDescription] = useState('');
  const [ageGroup, setAgeGroup] = useState('young_adult');
  const [stature, setStature] = useState('');
  const [physique, setPhysique] = useState('');
  const [birthdaySeason, setBirthdaySeason] = useState('');
  const [birthdayDay, setBirthdayDay] = useState('');

  const { t } = useTranslation();
  const creatorResId = useId();

  const [stats, setStats] = useState({ ...DEFAULT_STATS });
  const [spreadPreset, setSpreadPreset] = useState('vanguard');

  const resetForm = useCallback(() => {
    setSubmitting(false);
    setError(null);
    setName('');
    setGender('Male');
    setCustomGender('');
    setRace('Human');
    setCustomRace('');
    setRaceDescription('');
    setAgeGroup('young_adult');
    setStature('');
    setPhysique('');
    setBirthdaySeason('');
    setBirthdayDay('');
    setStats({ ...DEFAULT_STATS });
    setSpreadPreset('vanguard');
  }, []);

  useEffect(() => {
    if (!isOpen) {
      resetForm();
    }
  }, [isOpen, resetForm]);

  const maxTotalPoints = 12;
  const totalAllocated = Object.values(stats).reduce((acc, v) => acc + Number(v || 1), 0);
  const pointsRemaining = maxTotalPoints - totalAllocated;

  const derivedHp = 200 + stats.end * 45;
  const derivedMp = 45 + stats.int * 18 + stats.end * 5;
  const derivedCap = 30 + stats.str * 3 + (stats.str >= 4 ? 5 : 0);
  // Level-1, gear-free mirrors of mechanics/attributes/vitals.py + mechanics/combat/attributes.py.
  const derivedAtk = 10 + stats.str * 10 + stats.agi * 2;
  const derivedMatk = 10 + stats.int * 10 + stats.per * 2;
  const derivedAcc = 60 + stats.per * 4 + stats.agi * 2;
  const derivedEva = 5 + stats.agi * 4 + stats.luk * 2;
  const derivedCrit = Math.min(15, 3 + stats.luk * 0.6).toFixed(1);
  const derivedXp = '1.00';

  const effectiveGender = gender === '__custom__' ? customGender.trim() || 'Non-binary' : gender;
  const effectiveRace = race === '__custom__' ? customRace.trim() || 'Human' : race;
  const allowedPhysiques = getAllowedPhysiqueOptions(effectiveGender, stature, effectiveRace);

  useEffect(() => {
    if (!physique) return;
    const healed = healPhysiqueForSelection(physique, effectiveGender, stature, effectiveRace);
    if (healed !== physique) {
      setPhysique(healed);
    }
  }, [physique, effectiveGender, stature, effectiveRace]);

  const handleResetStats = () => setStats({ ...DEFAULT_STATS });

  const handleApplySuggestedSpread = (presetId = spreadPreset) => {
    const preset =
      SUGGESTED_SPREAD_PRESETS.find((p) => p.id === presetId) || SUGGESTED_SPREAD_PRESETS[0];
    setStats({ ...preset.stats });
  };

  const adjustStat = (key, delta) => {
    setStats((prev) => {
      const curr = prev[key] ?? 1;
      const next = curr + delta;
      if (next < 1 || next > 10) return prev;
      if (delta > 0 && pointsRemaining <= 0) return prev;
      return { ...prev, [key]: next };
    });
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!name.trim()) {
      setError(t('creator.err_name_required', 'Please enter a character name.'));
      return;
    }
    if (submitting) return;
    setSubmitting(true);
    setError(null);
    try {
      await onCreateCharacter({
        name: name.trim(),
        gender: effectiveGender,
        race: effectiveRace,
        race_description: raceDescription.trim(),
        age_group: ageGroup,
        ...(stature ? { stature } : {}),
        ...(physique ? { physique } : {}),
        ...(birthdaySeason && birthdayDay
          ? {
              birthday_season: birthdaySeason,
              birthday_day: Number(birthdayDay),
              birthday_origin_season_length: safeSeasonLength,
            }
          : {}),
        str: stats.str,
        per: stats.per,
        end: stats.end,
        cha: stats.cha,
        int: stats.int,
        agi: stats.agi,
        luk: stats.luk,
      });

      resetForm();
      onClose();
    } catch (err) {
      setError(err.message || t('creator.err_create_failed', 'Character creation failed'));
    } finally {
      setSubmitting(false);
    }
  };


  const statEffects = {
    STR: t('creator.stat_effects.STR', 'Strength determines physical power, carry capacity, and melee damage.'),
    PER: t('creator.stat_effects.PER', 'Perception affects accuracy, observation skills, and detecting hidden objects.'),
    END: t('creator.stat_effects.END', 'Endurance governs health points (HP), minor MP, stamina, and resistance to damage/poison.'),
    CHA: t('creator.stat_effects.CHA', 'Charisma improves social interactions, persuasion, and trading prices.'),
    INT: t('creator.stat_effects.INT', 'Intelligence increases Max MP, magical ability, hacking, learning speed, and skill points.'),
    AGI: t('creator.stat_effects.AGI', 'Agility improves evasion, stealth, initiative in combat, and movement speed.'),
    LUK: t('creator.stat_effects.LUK', 'Luck influences critical hit chance, finding rare loot, and random encounters.'),
  };

  const vitals = [
    { key: 'hp', icon: Heart, tone: 'text-red-300', label: t('creator.max_hp', 'Max HP'), value: derivedHp },
    { key: 'mp', icon: Zap, tone: 'text-blue-300', label: t('creator.max_mp', 'Max MP'), value: derivedMp },
    { key: 'atk', icon: Swords, tone: 'text-orange-300', label: t('creator.vital_atk', 'Attack'), value: derivedAtk },
    { key: 'matk', icon: Wand2, tone: 'text-violet-300', label: t('creator.vital_matk', 'Magic'), value: derivedMatk },
    { key: 'acc', icon: Crosshair, tone: 'text-emerald-300', label: t('creator.vital_acc', 'Accuracy'), value: derivedAcc },
    { key: 'eva', icon: Wind, tone: 'text-sky-300', label: t('creator.vital_eva', 'Evasion'), value: derivedEva },
    { key: 'crit', icon: Dices, tone: 'text-yellow-300', label: t('creator.vital_crit', 'Crit'), value: `${derivedCrit}%` },
    { key: 'xp', icon: BookOpen, tone: 'text-teal-300', label: t('creator.vital_xp', 'XP Gain'), value: `×${derivedXp}` },
    { key: 'pack', icon: Package, tone: 'text-amber-300', label: t('creator.pack_slots', 'Pack Slots'), value: derivedCap },
  ];

  const labelCls = 'block text-[10px] uppercase tracking-[0.14em] font-semibold text-gray-500 mb-1.5';
  const fieldCls =
    'w-full bg-black/30 border border-white/10 px-3 py-2 rounded-lg text-sm text-gray-100 focus:outline-none focus:border-fantasy-accent/70 focus:bg-black/40 transition-colors';

  return (
    <AcrylicModal
      isOpen={isOpen}
      onClose={onClose}
      label={t('creator.title', 'Character Creation')}
      maxWidthClass="max-w-4xl"
      zIndexClass="z-[60]"
    >
        {/* Header */}
        <div className="px-5 py-3.5 border-b border-white/5 flex items-center justify-between shrink-0">
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="p-1.5 rounded-lg bg-fantasy-accent/15 text-fantasy-accent shrink-0">
              <Sparkles size={16} />
            </div>
            <h2 className="font-rpg font-bold text-lg text-fantasy-accent leading-snug break-words">
              {t('creator.title', 'Character Creation')}
            </h2>
          </div>
          <MotionButton onClick={onClose} aria-label={t('common.close', 'Close')} className="hk-icon-btn h-8 min-w-8 shrink-0">
            <X size={18} />
          </MotionButton>
        </div>

        {/* Live derived vitals strip */}
        <div className="px-5 py-3 border-b border-white/5 bg-black/20 shrink-0">
          <div className="grid grid-cols-3 sm:grid-cols-5 lg:grid-cols-9 gap-1.5" aria-live="polite">
            {vitals.map(({ key, icon: Icon, tone, label, value }) => (
              <div key={key} className="rounded-lg bg-white/[0.03] border border-white/5 px-2 py-1.5 text-center">
                <div className="text-[9px] uppercase tracking-wider text-gray-500 flex items-center justify-center gap-1 leading-snug break-words">
                  <Icon size={10} className={tone} /> {label}
                </div>
                <div className={`text-sm font-bold font-mono tabular-nums ${tone}`}>{value}</div>
              </div>
            ))}
          </div>
        </div>

        {error && (
          <div className="mx-5 mt-3 p-2.5 rounded-lg bg-red-500/15 border border-red-500/40 text-red-200 text-xs flex items-center justify-between shrink-0">
            <span>{error}</span>
            <button type="button" onClick={() => setError(null)} className="text-gray-400 hover:text-white">
              <X size={13} />
            </button>
          </div>
        )}

        <form onSubmit={handleSubmit} className="flex-1 min-h-0 overflow-y-auto overscroll-contain custom-scrollbar px-5 py-4">
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
            {/* Identity */}
            <div className="lg:col-span-5 space-y-4">
              <div>
                <label htmlFor={`${creatorResId}-name`} className={labelCls}>
                  {t('creator.hero_name', 'Hero Name')}
                </label>
                <input
                  id={`${creatorResId}-name`}
                  type="text"
                  placeholder={t('creator.name_placeholder', 'e.g. Alistair, Lyra, Kael...')}
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  maxLength={INPUT_BOUNDS.HERO_NAME_MAX}
                  className={`${fieldCls} py-2.5`}
                />
                <CharLimitHint
                  length={name.length}
                  max={INPUT_BOUNDS.HERO_NAME_MAX}
                  className="block text-right mt-1"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label htmlFor={`${creatorResId}-gender`} className={labelCls}>
                    {t('creator.gender', 'Gender')}
                  </label>
                  <select id={`${creatorResId}-gender`} value={gender} onChange={(e) => setGender(e.target.value)} className={fieldCls}>
                    {GENDER_OPTIONS.map((g) => (
                      <option key={g.value} value={g.value}>
                        {t(g.labelKey, g.fallback)}
                      </option>
                    ))}
                    <option value="__custom__">{t('creator.custom_option', 'Custom...')}</option>
                  </select>
                </div>
                <div>
                  <label htmlFor={`${creatorResId}-race`} className={labelCls}>
                    {t('creator.race_label', 'Race / Species')}
                  </label>
                  <select id={`${creatorResId}-race`} value={race} onChange={(e) => setRace(e.target.value)} className={fieldCls}>
                    {RACE_OPTIONS.map((r) => (
                      <option key={r.value} value={r.value}>
                        {t(r.labelKey, r.fallback)}
                      </option>
                    ))}
                    <option value="__custom__">{t('creator.custom_race_option', 'Custom Race...')}</option>
                  </select>
                </div>
              </div>

              {(gender === '__custom__' || race === '__custom__') && (
                <div className="space-y-2">
                  {gender === '__custom__' && (
                    <div>
                      <input
                        type="text"
                        placeholder={t('creator.custom_gender_placeholder', 'Custom gender identity...')}
                        value={customGender}
                        onChange={(e) => setCustomGender(e.target.value)}
                        maxLength={INPUT_BOUNDS.CUSTOM_GENDER_MAX}
                        className={fieldCls}
                      />
                      <CharLimitHint
                        length={customGender.length}
                        max={INPUT_BOUNDS.CUSTOM_GENDER_MAX}
                        className="block text-right mt-1"
                      />
                    </div>
                  )}
                  {race === '__custom__' && (
                    <>
                      <div>
                        <input
                          type="text"
                          placeholder={t('creator.custom_race_placeholder', 'Custom race/species name...')}
                          value={customRace}
                          onChange={(e) => setCustomRace(e.target.value)}
                          maxLength={INPUT_BOUNDS.CUSTOM_RACE_MAX}
                          className={fieldCls}
                        />
                        <CharLimitHint
                          length={customRace.length}
                          max={INPUT_BOUNDS.CUSTOM_RACE_MAX}
                          className="block text-right mt-1"
                        />
                      </div>
                      <div>
                        <input
                          type="text"
                          placeholder={t('creator.custom_traits_placeholder', 'Optional physical/species traits...')}
                          value={raceDescription}
                          onChange={(e) => setRaceDescription(e.target.value)}
                          maxLength={INPUT_BOUNDS.RACE_DESC_MAX}
                          className={fieldCls}
                        />
                        <CharLimitHint
                          length={raceDescription.length}
                          max={INPUT_BOUNDS.RACE_DESC_MAX}
                          className="block text-right mt-1"
                        />
                      </div>
                    </>
                  )}
                </div>
              )}

              <div>
                <label htmlFor={`${creatorResId}-age-group`} className={labelCls}>
                  {t('creator.age_group_label', 'Age Group')}
                </label>
                <select
                  id={`${creatorResId}-age-group`}
                  value={ageGroup}
                  onChange={(e) => setAgeGroup(e.target.value)}
                  className={fieldCls}
                >
                  {PLAYER_AGE_GROUP_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {t(opt.i18nKey, opt.fallback)}
                    </option>
                  ))}
                </select>
              </div>

              <div data-testid="creator-birthday-section" className="pt-1 space-y-2">
                <span className="block text-[10px] uppercase tracking-[0.14em] font-semibold text-gray-500">
                  {t('creator.birthday_heading', 'Birthday (Optional)')}
                </span>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label htmlFor={`${creatorResId}-bday-season`} className={labelCls}>
                      {t('creator.birthday_season_label', 'Birthday Season')}
                    </label>
                    <select
                      id={`${creatorResId}-bday-season`}
                      name="birthday_season"
                      value={birthdaySeason}
                      onChange={(e) => {
                        const nextSeason = e.target.value;
                        setBirthdaySeason(nextSeason);
                        if (!nextSeason) setBirthdayDay('');
                        else if (!birthdayDay) setBirthdayDay('1');
                      }}
                      className={fieldCls}
                    >
                      <option value="">{t('creator.birthday_unset', 'Unset (Optional)')}</option>
                      {SEASONS_ORDER.map((s) => (
                        <option key={s} value={s}>
                          {formatSeasonLabel(s, t)}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label htmlFor={`${creatorResId}-bday-day`} className={labelCls}>
                      {t('creator.birthday_day_label', 'Birthday Day')}
                    </label>
                    <select
                      id={`${creatorResId}-bday-day`}
                      name="birthday_day"
                      value={birthdayDay}
                      disabled={!birthdaySeason}
                      onChange={(e) => setBirthdayDay(e.target.value)}
                      className={`${fieldCls} disabled:opacity-50`}
                    >
                      <option value="">{t('creator.birthday_day_unset', 'Day')}</option>
                      {Array.from({ length: safeSeasonLength }, (_, idx) => idx + 1).map((d) => (
                        <option key={d} value={String(d)}>
                          {d}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>
              </div>

              <div className="pt-1 space-y-2">
                <div className="flex items-center justify-between">
                  <span className="text-[10px] uppercase tracking-[0.14em] font-semibold text-gray-500">
                    {t('build.build_label', 'Physical Build')}
                  </span>
                  <button
                    type="button"
                    onClick={() => {
                      const rolled = rollClientBuild(effectiveRace, effectiveGender);
                      setStature(rolled.stature);
                      setPhysique(rolled.physique);
                    }}
                    className="text-[11px] text-fantasy-accent hover:text-amber-300 font-semibold transition-colors"
                  >
                    🎲 {t('build.roll_build', 'Roll Build')}
                  </button>
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label htmlFor={`${creatorResId}-height`} className={labelCls}>
                      {t('build.height_label', 'Height')}
                    </label>
                    <select
                      id={`${creatorResId}-height`}
                      value={stature}
                      onChange={(e) => {
                        const nextStature = e.target.value;
                        setStature(nextStature);
                        if (physique) {
                          setPhysique(healPhysiqueForSelection(physique, effectiveGender, nextStature, effectiveRace));
                        }
                      }}
                      className={fieldCls}
                    >
                      <option value="">{t('build.auto_roll', 'Auto-Roll')}</option>
                      {STATURE_OPTIONS.map((opt) => (
                        <option key={opt.value} value={opt.value}>
                          {t(opt.i18nKey, opt.fallback)}{opt.rangeHint ? ` ${opt.rangeHint}` : ''}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label htmlFor={`${creatorResId}-physique`} className={labelCls}>
                      {t('build.physique_label', 'Physique')}
                    </label>
                    <select
                      id={`${creatorResId}-physique`}
                      value={physique}
                      onChange={(e) => setPhysique(e.target.value)}
                      className={fieldCls}
                    >
                      <option value="">{t('build.auto_roll', 'Auto-Roll')}</option>
                      {allowedPhysiques.map((opt) => (
                        <option key={opt.value} value={opt.value}>
                          {t(opt.i18nKey, opt.fallback)}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>
              </div>
            </div>

            {/* Attributes */}
            <div className="lg:col-span-7 lg:border-l lg:border-white/5 lg:pl-6">
              <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
                <h3 className="text-[10px] uppercase tracking-[0.14em] font-semibold text-gray-500 leading-snug">
                  {t('creator.attributes_title', 'Attributes')}
                </h3>
                <div className="flex flex-wrap items-center gap-2">
                  <select
                    aria-label={t('creator.suggested_spread_btn', 'Suggested Class Spread')}
                    value={spreadPreset}
                    onChange={(e) => {
                      const nextId = e.target.value;
                      setSpreadPreset(nextId);
                      handleApplySuggestedSpread(nextId);
                    }}
                    className="h-7 rounded-lg bg-black/40 border border-white/10 px-2 text-[11px] text-gray-200 focus:outline-none focus:border-fantasy-accent/70"
                  >
                    {SUGGESTED_SPREAD_PRESETS.map((preset) => (
                      <option key={preset.id} value={preset.id}>
                        {t(preset.labelKey, preset.fallback)}
                      </option>
                    ))}
                  </select>
                  <button
                    type="button"
                    onClick={() => handleApplySuggestedSpread(spreadPreset)}
                    className="h-7 px-2.5 rounded-lg bg-fantasy-accent/15 hover:bg-fantasy-accent/25 border border-fantasy-accent/45 text-[11px] font-bold text-amber-200 transition-colors leading-snug"
                  >
                    {t('creator.suggested_spread_btn', 'Suggested Class Spread')}
                  </button>
                  <button
                    type="button"
                    onClick={handleResetStats}
                    aria-label={t('creator.reset', 'Reset')}
                    title={t('creator.reset', 'Reset')}
                    className="h-7 w-7 rounded-lg bg-white/[0.03] hover:bg-white/10 border border-white/10 text-gray-300 flex items-center justify-center transition-colors"
                  >
                    <RotateCcw size={12} />
                  </button>
                  <span
                    className={`px-2.5 py-1 rounded-lg text-xs font-mono tabular-nums font-bold border ${
                      pointsRemaining > 0
                        ? 'bg-amber-500/15 border-amber-500/40 text-amber-300'
                        : 'bg-emerald-950/50 border-emerald-700/40 text-emerald-300'
                    }`}
                  >
                    {t('creator.pts_left', { count: pointsRemaining, defaultValue: `${pointsRemaining} pts left` })}
                  </span>
                </div>
              </div>

              <div className="space-y-3">
                {CREATOR_STAT_GROUPS.map((group) => (
                  <div key={group.id} className="space-y-1.5">
                    <div className="text-[10px] uppercase tracking-[0.14em] font-semibold text-gray-400 leading-snug">
                      {t(group.labelKey, group.fallback)}
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                      {group.codes.map((code) => {
                        const s = STAT_KEYS_BY_CODE[code];
                        const val = stats[s.key] ?? 1;
                        const tipId = `${creatorResId}-tip-${s.key}`;
                        return (
                          <div
                            key={s.key}
                            className="group relative flex items-center justify-between gap-2 px-3 py-2 rounded-lg bg-white/[0.03] border border-white/5 hover:border-fantasy-accent/40 focus-within:border-fantasy-accent/40 transition-colors"
                          >
                            <div tabIndex={0} aria-describedby={tipId} className="flex items-center gap-2 min-w-0 cursor-help outline-none">
                              <span className="text-sm shrink-0">{s.emoji}</span>
                              <div className="min-w-0 leading-snug break-words">
                                <span className="text-xs font-bold text-gray-100">{s.code}</span>
                                <span className="text-[11px] text-gray-500 ml-1.5">{t(`creator.stat_labels.${s.key}`, s.label)}</span>
                              </div>
                            </div>
                            <div
                              id={tipId}
                              role="tooltip"
                              className="pointer-events-none absolute left-2 right-2 bottom-full mb-1.5 z-20 rounded-lg bg-black/95 border border-white/10 px-2.5 py-1.5 text-[11px] leading-snug text-gray-300 shadow-xl opacity-0 translate-y-1 transition-all group-hover:opacity-100 group-hover:translate-y-0 group-focus-within:opacity-100 group-focus-within:translate-y-0"
                            >
                              {statEffects[s.code]}
                            </div>

                            <div className="flex items-center gap-1.5 shrink-0">
                              <button
                                type="button"
                                onClick={() => adjustStat(s.key, -1)}
                                disabled={val <= 1}
                                aria-label={`- ${s.code}`}
                                className="w-6 h-6 rounded-md bg-black/40 border border-white/10 text-gray-200 hover:border-fantasy-accent disabled:opacity-30 text-xs font-bold flex items-center justify-center"
                              >
                                −
                              </button>
                              <span className="w-5 text-center font-mono tabular-nums text-sm font-bold text-fantasy-accent">{val}</span>
                              <button
                                type="button"
                                onClick={() => adjustStat(s.key, 1)}
                                disabled={pointsRemaining <= 0 || val >= 10}
                                aria-label={`+ ${s.code}`}
                                className="w-6 h-6 rounded-md bg-black/40 border border-white/10 text-gray-200 hover:border-fantasy-accent disabled:opacity-30 text-xs font-bold flex items-center justify-center"
                              >
                                +
                              </button>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </form>

        {/* Footer */}
        <div className="px-5 py-3 border-t border-white/5 flex items-center justify-end gap-2.5 shrink-0">
          <MotionButton
            onClick={onClose}
            className="px-4 py-2 rounded-lg border border-white/10 text-xs text-gray-300 hover:text-white hover:bg-white/5"
          >
            {t('common.cancel', 'Cancel')}
          </MotionButton>
          <MotionButton
            type="submit"
            onClick={handleSubmit}
            disabled={submitting || !name.trim()}
            title={
              pointsRemaining > 0
                ? t('creator.unspent_points_hint', {
                    count: pointsRemaining,
                    defaultValue: `${pointsRemaining} unspent point(s) will be saved for later allocation.`,
                  })
                : undefined
            }
            className={`px-5 py-2 rounded-lg bg-fantasy-accent hover:bg-amber-400 text-black font-bold text-xs uppercase tracking-wider disabled:opacity-40 transition-all ${
              name.trim() && !submitting ? 'shadow-[0_0_18px_rgba(251,191,36,0.35)]' : ''
            }`}
          >
            {submitting ? t('creator.forging_hero', 'Forging Hero...') : t('creator.forge_hero', 'Forge Hero')}
          </MotionButton>
        </div>
    </AcrylicModal>
  );
};

export default CharacterCreatorModal;

import { useEffect, useId, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { BookOpen, Cake, CalendarDays, Check, Clock, Gauge, Image as ImageIcon, ShieldAlert, Zap } from 'lucide-react';
import { apiCall } from '../../../api/client';
import { useUiPreferences } from '../../../theme/UiPreferencesProvider';
import {
  SEASONS_ORDER,
  VALID_SEASONAL_INTENSITIES,
  VALID_SEASON_LENGTHS,
  extractClientCharacterBirthday,
  formatSeasonLabel,
  hasPlayerBirthdayClaimedThisYear,
  isSessionTemporalStasis,
  mapPlayerBirthdayToSeasonLength,
  normalizeSeasonLength,
  normalizeSeasonalIntensity,
} from '../../../utils/calendarFormat';
import { MotionButton } from '../../Common/MotionPrimitives';

const SettingsPreferencesTab = ({
  settings,
  saving,
  updateSettings,
  user = null,
  session = null,
  character = null,
  onSessionUpdated = null,
  onRefreshCharacter = null,
  onImageModeSaved = null,
}) => {
  const { t } = useTranslation();
  const bdayFieldId = useId();
  const {
    readingMode,
    setReadingMode,
    clockFormat,
    setClockFormat,
    timeSkipControl,
    setTimeSkipControl,
    excitementMeterMode,
    setExcitementMeterMode,
    autosavePeriodic,
    setAutosavePeriodic,
  } = useUiPreferences();

  const effSeasonLen = normalizeSeasonLength(
    session?.season_length ?? session?.calendar?.season_length ?? settings.season_length ?? 21
  );
  const existingBirthday = extractClientCharacterBirthday(character);
  const [bdaySeason, setBdaySeason] = useState(existingBirthday?.birthday_season || '');
  const [bdayDay, setBdayDay] = useState(
    existingBirthday?.birthday_day ? String(Math.min(effSeasonLen, existingBirthday.birthday_day)) : ''
  );
  const [bdaySaving, setBdaySaving] = useState(false);
  const [bdayError, setBdayError] = useState('');
  const [bdayStatus, setBdayStatus] = useState('');
  const [serverClaimedFlag, setServerClaimedFlag] = useState(false);

  const charId = character?.id ?? null;
  const charBdayKey = existingBirthday
    ? `${existingBirthday.birthday_season}:${existingBirthday.birthday_day}:${existingBirthday.birthday_origin_season_length}`
    : '';
  useEffect(() => {
    const parsed = extractClientCharacterBirthday(character);
    setBdaySeason(parsed?.birthday_season || '');
    setBdayDay(
      parsed?.birthday_day ? String(Math.min(effSeasonLen, parsed.birthday_day)) : ''
    );
    setBdayError('');
    setBdayStatus('');
    setServerClaimedFlag(false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [charId, charBdayKey, effSeasonLen]);

  const effUid = user?.user_id ?? session?.user_id ?? character?.user_id ?? null;
  const isStasis = isSessionTemporalStasis(session);
  const isSelectedToday = Boolean(
    !isStasis &&
      bdaySeason &&
      bdayDay &&
      session?.calendar?.season &&
      session?.calendar?.day_of_season != null &&
      (() => {
        const mapped = mapPlayerBirthdayToSeasonLength(
          bdaySeason,
          Number(bdayDay),
          effSeasonLen,
          normalizeSeasonLength(session.calendar.season_length ?? effSeasonLen)
        );
        return (
          mapped.season === session.calendar.season &&
          mapped.day_of_season === Number(session.calendar.day_of_season)
        );
      })()
  );
  const showClaimedTodayNote = Boolean(
    isSelectedToday && (serverClaimedFlag || hasPlayerBirthdayClaimedThisYear(session, effUid))
  );

  const handleSaveBirthday = async (e) => {
    e.preventDefault();
    if (!character?.id || !effUid || bdaySaving) return;
    if ((bdaySeason && !bdayDay) || (!bdaySeason && bdayDay)) {
      setBdayError(
        t('calendar.birthday_both_required', 'Select both a season and a day, or leave both unset.')
      );
      return;
    }
    setBdaySaving(true);
    setBdayError('');
    setBdayStatus('');
    try {
      const payload =
        !bdaySeason && !bdayDay
          ? { user_id: Number(effUid), character_id: character.id, clear_birthday: true }
          : {
              user_id: Number(effUid),
              character_id: character.id,
              birthday_season: bdaySeason,
              birthday_day: Number(bdayDay),
              birthday_origin_season_length: effSeasonLen,
            };
      const res = await apiCall('/api/character/appearance', {
        method: 'POST',
        body: JSON.stringify(payload),
      });
      if (typeof res?.birthday_perks_claimed_this_year === 'boolean') {
        setServerClaimedFlag(res.birthday_perks_claimed_this_year);
      }
      if (res?.session && typeof onSessionUpdated === 'function') {
        onSessionUpdated(res.session);
      }
      if (typeof onRefreshCharacter === 'function') {
        await onRefreshCharacter();
      }
      setBdayStatus(t('calendar.birthday_saved', 'Birthday updated.'));
    } catch (err) {
      setBdayError(err?.message || t('calendar.birthday_save_failed', 'Could not update birthday.'));
    } finally {
      setBdaySaving(false);
    }
  };

  const handleClearBirthday = async () => {
    if (!character?.id || !effUid || bdaySaving) return;
    setBdaySaving(true);
    setBdayError('');
    setBdayStatus('');
    try {
      const res = await apiCall('/api/character/appearance', {
        method: 'POST',
        body: JSON.stringify({
          user_id: Number(effUid),
          character_id: character.id,
          clear_birthday: true,
        }),
      });
      setBdaySeason('');
      setBdayDay('');
      setServerClaimedFlag(false);
      if (res?.session && typeof onSessionUpdated === 'function') {
        onSessionUpdated(res.session);
      }
      if (typeof onRefreshCharacter === 'function') {
        await onRefreshCharacter();
      }
      setBdayStatus(t('calendar.birthday_cleared', 'Birthday cleared.'));
    } catch (err) {
      setBdayError(err?.message || t('calendar.birthday_save_failed', 'Could not update birthday.'));
    } finally {
      setBdaySaving(false);
    }
  };

  const isStreamingOn = (settings.stream_narrative ?? 1) === 1;
  const isShowPercentagesOn = (settings.show_percentages ?? 1) === 1;
  const isShowSocialMeterOn = (settings.show_social_meter ?? 0) === 1;

  const handleToggleStreaming = () => {
    const currentVal = settings.stream_narrative ?? 1;
    Promise.resolve(updateSettings({ stream_narrative: currentVal === 1 ? 0 : 1 })).catch(() => {});
  };

  const handleTogglePercentages = () => {
    const currentVal = settings.show_percentages ?? 1;
    Promise.resolve(updateSettings({ show_percentages: currentVal === 1 ? 0 : 1 })).catch(() => {});
  };

  const handleToggleSocialMeter = () => {
    const currentVal = settings.show_social_meter ?? 0;
    Promise.resolve(updateSettings({ show_social_meter: currentVal === 1 ? 0 : 1 })).catch(() => {});
  };

  return (
    <div>
      {/* Section 1: Real-Time Narrative Streaming */}
      <div className="hk-flat-section">
        <div className="flex items-start justify-between gap-4">
          <div className="space-y-1">
            <div className="flex items-center gap-2">
              <Zap size={16} className={isStreamingOn ? 'text-amber-400' : 'text-gray-500'} />
              <span className="font-semibold text-gray-200 text-sm">
                {t('settings.streaming', 'Real-Time Narrative Streaming')}
              </span>
              {isStreamingOn && (
                <span className="text-[10px] uppercase font-bold tracking-wider px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-300 border border-amber-500/40">
                  {t('settings.live', 'Live')}
                </span>
              )}
            </div>
            <p className="text-xs text-gray-400 leading-relaxed">
              {t(
                'settings.streaming_desc',
                "Stream the Chronicler's narrative token-by-token in real time over WebSockets as it is conceived."
              )}
            </p>
          </div>

          <button
            type="button"
            role="switch"
            aria-checked={isStreamingOn}
            aria-label={t('settings.streaming', 'Real-Time Narrative Streaming')}
            onClick={handleToggleStreaming}
            disabled={saving}
            className={`hk-toggle ${isStreamingOn ? 'is-on' : ''}`}
          />
        </div>

        <div className="mt-2.5 flex items-center gap-2 text-[11px] text-gray-400">
          <span className="w-1.5 h-1.5 rounded-full bg-gray-500 shrink-0" />
          <span>
            {isStreamingOn
              ? t('settings.streaming_live_hint', 'Tokens will flow smoothly in typewriter cadence.')
              : t('settings.streaming_batch_hint', 'Batch mode: full scene is delivered all at once.')}
          </span>
        </div>
      </div>

      {/* Section 1B: AI Scene Illustrations (3 Modes: Auto, On-Demand, Disabled) */}
      <div className="hk-flat-section space-y-2">
        <div className="flex items-center gap-2">
          <ImageIcon
            size={16}
            className={(settings.image_gen_enabled ?? 0) > 0 ? 'text-purple-400' : 'text-gray-500'}
          />
          <span className="font-semibold text-gray-200 text-sm">
            {t('settings.image_gen', 'AI Scene Illustrations')}
          </span>
          {(settings.image_gen_enabled ?? 0) === 1 && (
            <span className="text-[10px] uppercase font-bold tracking-wider px-1.5 py-0.5 rounded bg-purple-500/20 text-purple-300 border border-purple-500/40">
              {t('settings.image_mode_auto_badge', 'Auto')}
            </span>
          )}
          {(settings.image_gen_enabled ?? 0) === 2 && (
            <span className="text-[10px] uppercase font-bold tracking-wider px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-300 border border-amber-500/40">
              {t('settings.image_mode_on_demand_badge', 'On-Demand')}
            </span>
          )}
        </div>
        <p className="text-xs text-gray-400 leading-relaxed">
          {t('settings.image_gen_desc', 'Generate high-fidelity visual novel illustrations for active scenes.')}
        </p>
        <div className="grid grid-cols-3 gap-2 pt-1">
          {[
            { id: 1, label: t('settings.image_mode_auto_label', '⚡ Auto'), desc: t('settings.image_mode_auto_desc', 'Every turn') },
            { id: 2, label: t('settings.image_mode_on_demand_label', '✨ On-Demand'), desc: t('settings.image_mode_on_demand_desc', 'Manual click') },
            { id: 0, label: t('settings.image_mode_disabled_label', '🚫 Disabled'), desc: t('settings.image_mode_disabled_desc', 'Off') },
          ].map((mode) => {
            const isSelected = (settings.image_gen_enabled ?? 0) === mode.id;
            return (
              <MotionButton
                key={mode.id}
                onClick={async () => {
                  try {
                    await updateSettings({ image_gen_enabled: mode.id });
                    onImageModeSaved?.(mode.id);
                  } catch {}
                }}
                disabled={saving}
                className={`p-2 rounded-xl text-left transition-all border ${
                  isSelected
                    ? 'bg-purple-500/20 border-purple-500/80 text-purple-200'
                    : 'bg-gray-500/10 border-fantasy-border/40 text-gray-300 hover:text-gray-100 hover:border-fantasy-border'
                }`}
              >
                <div className="text-xs font-semibold">{mode.label}</div>
                <div className="text-[10px] text-gray-400 mt-0.5">{mode.desc}</div>
              </MotionButton>
            );
          })}
        </div>

        {(settings.image_gen_enabled ?? 0) > 0 && (
          <div className="pt-2.5 mt-2 border-t border-fantasy-border/30 space-y-3">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-purple-300/90">
              {t('settings.sdxl_intimate_heading', 'Intimate Scene Illustration Style')}
            </div>

            <div className="space-y-1.5">
              <div>
                <div className="text-xs font-semibold text-gray-200">
                  {t('settings.sdxl_explicitness_label', 'Explicitness Level')}
                </div>
                <p className="text-[11px] text-gray-400">
                  {t(
                    'settings.sdxl_explicitness_desc',
                    'Applies only to adult intimate scenes in NSFW scenarios and Room of Desires.'
                  )}
                </p>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                {[
                  {
                    id: 'explicit',
                    label: t('settings.sdxl_explicitness_explicit', 'Explicit'),
                    desc: t('settings.sdxl_explicitness_explicit_desc', 'Direct Danbooru act & clothing tags'),
                  },
                  {
                    id: 'suggestive',
                    label: t('settings.sdxl_explicitness_suggestive', 'Suggestive'),
                    desc: t('settings.sdxl_explicitness_suggestive_desc', 'Tasteful, shadowed romantic framing'),
                  },
                ].map((opt) => {
                  const isSelected = (settings.sdxl_intimate_explicitness || 'explicit') === opt.id;
                  return (
                    <MotionButton
                      key={opt.id}
                      type="button"
                      aria-pressed={isSelected}
                      onClick={async () => {
                        try {
                          await updateSettings({ sdxl_intimate_explicitness: opt.id });
                        } catch {}
                      }}
                      disabled={saving}
                      className={`p-2 rounded-xl text-left transition-all border ${
                        isSelected
                          ? 'bg-purple-500/20 border-purple-500/80 text-purple-200'
                          : 'bg-gray-500/10 border-fantasy-border/40 text-gray-300 hover:text-gray-100 hover:border-fantasy-border'
                      }`}
                    >
                      <div className="text-xs font-semibold leading-snug">{opt.label}</div>
                      <div className="text-[10px] text-gray-400 mt-0.5 leading-snug">{opt.desc}</div>
                    </MotionButton>
                  );
                })}
              </div>
            </div>

            <div className="space-y-1.5">
              <div>
                <div className="text-xs font-semibold text-gray-200">
                  {t('settings.sdxl_framing_label', '1-on-1 Intimate Framing')}
                </div>
                <p className="text-[11px] text-gray-400">
                  {t(
                    'settings.sdxl_framing_desc',
                    'Choose first-person partner focus or wide framing showing both characters.'
                  )}
                </p>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                {[
                  {
                    id: 'pov',
                    label: t('settings.sdxl_framing_pov', 'POV Focus'),
                    desc: t('settings.sdxl_framing_pov_desc', 'First-person portrait centered on partner'),
                  },
                  {
                    id: 'duo',
                    label: t('settings.sdxl_framing_duo', 'Duo Framing'),
                    desc: t('settings.sdxl_framing_duo_desc', 'Wide shot showing you and partner together'),
                  },
                ].map((opt) => {
                  const isSelected = (settings.sdxl_intimate_framing || 'pov') === opt.id;
                  return (
                    <MotionButton
                      key={opt.id}
                      type="button"
                      aria-pressed={isSelected}
                      onClick={async () => {
                        try {
                          await updateSettings({ sdxl_intimate_framing: opt.id });
                        } catch {}
                      }}
                      disabled={saving}
                      className={`p-2 rounded-xl text-left transition-all border ${
                        isSelected
                          ? 'bg-purple-500/20 border-purple-500/80 text-purple-200'
                          : 'bg-gray-500/10 border-fantasy-border/40 text-gray-300 hover:text-gray-100 hover:border-fantasy-border'
                      }`}
                    >
                      <div className="text-xs font-semibold leading-snug">{opt.label}</div>
                      <div className="text-[10px] text-gray-400 mt-0.5 leading-snug">{opt.desc}</div>
                    </MotionButton>
                  );
                })}
              </div>
            </div>
          </div>
        )}
      </div>

      {/* Section 2: Reading Mode & Time Display */}
      <div className="hk-flat-section space-y-4">
        {/* Narration Reading Mode */}
        <div className="space-y-2.5">
          <div>
            <label className="text-xs font-semibold text-gray-300 uppercase tracking-wider flex items-center gap-1.5">
              <BookOpen size={14} className="text-fantasy-accent shrink-0" />
              <span>{t('settings.reading_mode_label', 'Narration Reading Mode')}</span>
            </label>
            <p className="text-[11px] text-gray-400 mt-1">
              {t('settings.reading_mode_desc', 'Show only the current scene with a Turn History button, or a continuous scrolling log.')}
            </p>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            {[
              {
                id: 'continuous',
                label: t('settings.reading_mode_continuous', 'Continuous Feed'),
                desc: t('settings.reading_mode_continuous_desc', 'Classic scrolling chronicle'),
              },
              {
                id: 'scene',
                label: t('settings.reading_mode_scene', 'Current Scene'),
                desc: t('settings.reading_mode_scene_desc', 'Clean focus + Turn History'),
              },
            ].map((opt) => {
              const isSelected = readingMode === opt.id;
              return (
                <MotionButton
                  key={opt.id}
                  onClick={() => setReadingMode(opt.id)}
                  aria-pressed={isSelected}
                  className={`flex flex-col p-2.5 rounded-xl border text-left transition-all ${
                    isSelected
                      ? 'bg-fantasy-accent/15 border-fantasy-accent text-fantasy-accent'
                      : 'bg-gray-500/10 border-fantasy-border/40 text-gray-300 hover:border-fantasy-border hover:text-gray-100'
                  }`}
                >
                  <div className="flex items-center justify-between text-xs font-bold mb-1 w-full gap-2">
                    <span>{opt.label}</span>
                    {isSelected && <Check size={12} className="shrink-0" />}
                  </div>
                  <span className="text-[10px] opacity-75 leading-tight">{opt.desc}</span>
                </MotionButton>
              );
            })}
          </div>
        </div>

        {/* 12-Hour / 24-Hour Clock Format */}
        <div className="space-y-2.5 pt-3 border-t border-fantasy-border/25">
          <div>
            <label className="text-xs font-semibold text-gray-300 uppercase tracking-wider flex items-center gap-1.5">
              <Clock size={14} className="text-fantasy-accent shrink-0" />
              <span>{t('settings.clock_format', 'Clock Format')}</span>
            </label>
            <p className="text-[11px] text-gray-400 mt-1">
              {t('settings.clock_format_desc', 'Switch between 12-hour (AM/PM) and 24-hour time display.')}
            </p>
          </div>
          <div className="grid grid-cols-2 gap-2">
            {[
              { id: '12h', label: t('settings.clock_format_12h', '12-Hour (AM/PM)'), sample: '7:45 AM' },
              { id: '24h', label: t('settings.clock_format_24h', '24-Hour'), sample: '07:45' },
            ].map((opt) => {
              const isSelected = clockFormat === opt.id;
              return (
                <MotionButton
                  key={opt.id}
                  onClick={() => setClockFormat(opt.id)}
                  aria-pressed={isSelected}
                  className={`flex flex-col p-2.5 rounded-xl border text-left transition-all ${
                    isSelected
                      ? 'bg-fantasy-accent/15 border-fantasy-accent text-fantasy-accent'
                      : 'bg-gray-500/10 border-fantasy-border/40 text-gray-300 hover:border-fantasy-border hover:text-gray-100'
                  }`}
                >
                  <div className="flex items-center justify-between text-xs font-bold mb-1 w-full gap-2">
                    <span>{opt.label}</span>
                    {isSelected && <Check size={12} className="shrink-0" />}
                  </div>
                  <span className="text-[10px] font-mono opacity-75 tabular-nums leading-tight">{opt.sample}</span>
                </MotionButton>
              );
            })}
          </div>
        </div>

        {/* Season Length Selector (14 / 21 / 28 Days per Season) */}
        <div className="pt-3 border-t border-fantasy-border/25">
          <div className="flex items-center justify-between gap-2 mb-2">
            <div>
              <span className="text-xs font-semibold text-gray-200 flex items-center gap-1.5">
                <CalendarDays size={13} className="text-fantasy-accent shrink-0" aria-hidden="true" />
                <span>{t('settings.season_length_title', 'Season Length')}</span>
              </span>
              <span className="text-[11px] text-gray-400 block mt-0.5">
                {t(
                  'settings.season_length_desc',
                  'Choose how many days make up each of the four seasons in a full year cycle.'
                )}
              </span>
            </div>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
            {VALID_SEASON_LENGTHS.map((len) => {
              const currentLen = Number(settings.season_length ?? 21);
              const isSelected = currentLen === len;
              return (
                <MotionButton
                  key={len}
                  type="button"
                  disabled={saving}
                  data-testid={`settings-season-length-${len}`}
                  onClick={async () => {
                    if (isSelected || saving) return;
                    try {
                      const res = await updateSettings({ season_length: len });
                      if (res?.session && typeof onSessionUpdated === 'function') {
                        onSessionUpdated(res.session);
                      }
                    } catch {}
                  }}
                  aria-pressed={isSelected}
                  className={`flex flex-col p-2.5 rounded-xl border text-left transition-all disabled:opacity-60 ${
                    isSelected
                      ? 'bg-fantasy-accent/15 border-fantasy-accent text-fantasy-accent'
                      : 'bg-gray-500/10 border-fantasy-border/40 text-gray-300 hover:border-fantasy-border hover:text-gray-100'
                  }`}
                >
                  <div className="flex items-center justify-between text-xs font-bold mb-1 w-full gap-2">
                    <span>
                      {t('settings.season_length_opt', {
                        days: len,
                        defaultValue: `${len} days / season`,
                      })}
                    </span>
                    {isSelected && <Check size={12} className="shrink-0" />}
                  </div>
                  <span className="text-[10px] font-mono opacity-75 tabular-nums leading-tight">
                    {t('settings.season_length_year_hint', {
                      days: len * 4,
                      defaultValue: `${len * 4} days per year`,
                    })}
                  </span>
                </MotionButton>
              );
            })}
          </div>
        </div>

        {/* Seasonal Mechanics Intensity Selector (Cozy / Balanced / Harsh) */}
        <div className="pt-3 border-t border-fantasy-border/25">
          <div className="flex items-center justify-between gap-2 mb-2">
            <div>
              <span className="text-xs font-semibold text-gray-200 flex items-center gap-1.5">
                <Gauge size={13} className="text-fantasy-accent shrink-0" aria-hidden="true" />
                <span>{t('settings.seasonal_intensity_title', 'Seasonal Mechanics Intensity')}</span>
              </span>
              <span className="text-[11px] text-gray-400 block mt-0.5 leading-relaxed">
                {t(
                  'settings.seasonal_intensity_desc',
                  'Tune how strongly weather elements, stealth acoustics, and thermal exposure affect gameplay.'
                )}
              </span>
            </div>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
            {[
              {
                id: 'cozy',
                label: t('settings.seasonal_intensity_cozy_title', 'Cozy (Narrative Only)'),
                desc: t(
                  'settings.seasonal_intensity_cozy_desc',
                  'Disables combat and exposure penalties while keeping wardrobes, festival shops, and cozy shelter bonuses.'
                ),
              },
              {
                id: 'balanced',
                label: t('settings.seasonal_intensity_balanced_title', 'Balanced (Default)'),
                desc: t(
                  'settings.seasonal_intensity_balanced_desc',
                  'Bounded elemental shifts, tactical stealth masking, and gentle thermal comfort nudges.'
                ),
              },
              {
                id: 'harsh',
                label: t('settings.seasonal_intensity_harsh_title', 'Harsh'),
                desc: t(
                  'settings.seasonal_intensity_harsh_desc',
                  'Stronger elemental stakes, sharper visibility pressure, and outdoor storm travel fatigue.'
                ),
              },
            ]
              .filter((opt) => VALID_SEASONAL_INTENSITIES.includes(opt.id))
              .map((opt) => {
                const currentTier = normalizeSeasonalIntensity(settings.seasonal_mechanics_intensity);
                const isSelected = currentTier === opt.id;
                return (
                  <MotionButton
                    key={opt.id}
                    type="button"
                    disabled={saving}
                    data-testid={`settings-seasonal-intensity-${opt.id}`}
                    onClick={async () => {
                      if (isSelected || saving) return;
                      try {
                        const res = await updateSettings({ seasonal_mechanics_intensity: opt.id });
                        if (res?.session && typeof onSessionUpdated === 'function') {
                          onSessionUpdated(res.session);
                        }
                      } catch {}
                    }}
                    aria-pressed={isSelected}
                    className={`flex flex-col p-2.5 rounded-xl border text-left transition-all disabled:opacity-60 ${
                      isSelected
                        ? 'bg-fantasy-accent/15 border-fantasy-accent text-fantasy-accent'
                        : 'bg-gray-500/10 border-fantasy-border/40 text-gray-300 hover:border-fantasy-border hover:text-gray-100'
                    }`}
                  >
                    <div className="flex items-center justify-between text-xs font-bold mb-1 w-full gap-2">
                      <span className="leading-snug">{opt.label}</span>
                      {isSelected && <Check size={12} className="shrink-0" />}
                    </div>
                    <span className="text-[10px] opacity-75 leading-snug">{opt.desc}</span>
                  </MotionButton>
                );
              })}
          </div>
        </div>

        {/* Active Character's Birthday Editor */}
        {character && character.id && (
          <form
            data-testid="settings-character-birthday"
            onSubmit={handleSaveBirthday}
            className="pt-3 border-t border-fantasy-border/25 space-y-2.5"
          >
            <div>
              <span className="text-xs font-semibold text-gray-200 flex items-center gap-1.5">
                <Cake size={13} className="text-amber-300 shrink-0" aria-hidden="true" />
                <span>
                  {t('settings.character_birthday_title', {
                    charName: character.name || t('common.character', 'Character'),
                    defaultValue: `${character.name || 'Character'}'s Birthday`,
                  })}
                </span>
              </span>
              <span className="text-[11px] text-gray-400 block mt-0.5 leading-relaxed">
                {t(
                  'settings.character_birthday_desc',
                  'Set an optional annual birthday for close-friend wishes, café treats, and calendar milestones.'
                )}
              </span>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              <div className="space-y-1">
                <label htmlFor={`${bdayFieldId}-season`} className="block text-[11px] font-semibold text-gray-300">
                  {t('creator.birthday_season_label', 'Birthday Season')}
                </label>
                <select
                  id={`${bdayFieldId}-season`}
                  name="birthday_season"
                  value={bdaySeason}
                  disabled={bdaySaving}
                  onChange={(e) => {
                    const nextSeason = e.target.value;
                    setBdaySeason(nextSeason);
                    if (!nextSeason) setBdayDay('');
                    else if (!bdayDay) setBdayDay('1');
                    setBdayError('');
                    setBdayStatus('');
                  }}
                  className="w-full rounded-xl border border-fantasy-border/45 bg-black/35 px-3 py-2 text-xs text-gray-100 focus:outline-none focus:border-fantasy-accent"
                >
                  <option value="">{t('creator.birthday_unset', 'Unset (Optional)')}</option>
                  {SEASONS_ORDER.map((s) => (
                    <option key={s} value={s}>
                      {formatSeasonLabel(s, t)}
                    </option>
                  ))}
                </select>
              </div>
              <div className="space-y-1">
                <label htmlFor={`${bdayFieldId}-day`} className="block text-[11px] font-semibold text-gray-300">
                  {t('creator.birthday_day_label', 'Birthday Day')}
                </label>
                <select
                  id={`${bdayFieldId}-day`}
                  name="birthday_day"
                  value={bdayDay}
                  disabled={!bdaySeason || bdaySaving}
                  onChange={(e) => {
                    setBdayDay(e.target.value);
                    setBdayError('');
                    setBdayStatus('');
                  }}
                  className="w-full rounded-xl border border-fantasy-border/45 bg-black/35 px-3 py-2 text-xs text-gray-100 focus:outline-none focus:border-fantasy-accent disabled:opacity-50"
                >
                  <option value="">{t('creator.birthday_day_unset', 'Day')}</option>
                  {Array.from({ length: effSeasonLen }, (_, idx) => idx + 1).map((d) => (
                    <option key={d} value={String(d)}>
                      {d}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            {showClaimedTodayNote && (
              <p
                data-testid="settings-birthday-claimed-note"
                className="text-[11px] text-amber-200/90 bg-amber-500/10 border border-amber-400/35 rounded-xl px-3 py-1.5 leading-snug"
              >
                {t(
                  'settings.birthday_already_claimed_note',
                  "This year's birthday perks have already been claimed, so changing the date to today will apply starting next year."
                )}
              </p>
            )}

            {bdayError && (
              <p role="alert" className="text-[11px] text-rose-300">
                {bdayError}
              </p>
            )}

            <div className="flex flex-wrap items-center gap-2">
              <button
                type="submit"
                disabled={bdaySaving}
                data-testid="settings-birthday-save-btn"
                className="px-3 py-1.5 rounded-xl bg-fantasy-accent hover:bg-fantasy-accent-hover text-fantasy-dark text-xs font-bold disabled:opacity-50 transition-colors"
              >
                {bdaySaving
                  ? t('common.saving', 'Saving...')
                  : t('calendar.birthday_save', 'Save Birthday')}
              </button>
              {(existingBirthday || bdaySeason) && (
                <button
                  type="button"
                  disabled={bdaySaving}
                  data-testid="settings-birthday-clear-btn"
                  onClick={handleClearBirthday}
                  className="px-3 py-1.5 rounded-xl border border-fantasy-border/50 text-xs text-gray-200 hover:bg-white/10 disabled:opacity-50 transition-colors"
                >
                  {t('calendar.birthday_clear', 'Clear')}
                </button>
              )}
              {bdayStatus && (
                <span role="status" className="text-[11px] text-emerald-300">
                  {bdayStatus}
                </span>
              )}
            </div>
          </form>
        )}

        {/* Time Skip Control Style (Analog Clock Dial vs Slider) */}
        <div className="flex items-center justify-between gap-4 pt-3 border-t border-fantasy-border/25">
          <div>
            <span className="text-xs font-semibold text-gray-200 flex items-center gap-1.5">
              <Clock size={13} className="text-fantasy-accent shrink-0" aria-hidden="true" />
              <span>{t('settings.timeskip_analog_clock', 'Analog Clock Dial')}</span>
            </span>
            <span className="text-[11px] text-gray-400 block mt-0.5">
              {t(
                'settings.timeskip_analog_clock_desc',
                'Use an interactive 24-hour clock dial in Time Skip instead of the horizontal slider.'
              )}
            </span>
          </div>
          <button
            type="button"
            role="switch"
            aria-checked={timeSkipControl === 'dial'}
            aria-label={t('settings.timeskip_analog_clock', 'Analog Clock Dial')}
            onClick={() =>
              setTimeSkipControl(timeSkipControl === 'dial' ? 'slider' : 'dial')
            }
            className={`hk-toggle ${timeSkipControl === 'dial' ? 'is-on' : ''}`}
          />
        </div>

        {/* Periodic Milestone Auto-Checkpoints (Every 10 Turns) */}
        <div className="flex items-center justify-between gap-4 pt-3 border-t border-fantasy-border/25">
          <div>
            <span className="text-xs font-semibold text-gray-200 block">
              {t('settings.autosave_periodic', 'Periodic Auto-Checkpoints (Every 10 Turns)')}
            </span>
            <span className="text-[11px] text-gray-400 block mt-0.5">
              {t(
                'settings.autosave_periodic_desc',
                'Automatically keep rolling safety checkpoints every 10 turns alongside chapter, boss, and realm milestones.'
              )}
            </span>
          </div>
          <button
            type="button"
            role="switch"
            aria-checked={autosavePeriodic}
            aria-label={t('settings.autosave_periodic', 'Periodic Auto-Checkpoints (Every 10 Turns)')}
            onClick={() => setAutosavePeriodic(!autosavePeriodic)}
            className={`hk-toggle ${autosavePeriodic ? 'is-on' : ''}`}
          />
        </div>
      </div>

      {/* Section 3: Odds & Meter Display */}
      <div className="hk-flat-section space-y-3">
        <label className="text-xs font-semibold text-gray-300 uppercase tracking-wider flex items-center gap-1.5">
          <ShieldAlert size={14} className="text-fantasy-accent" />
          {t('settings.outcome_format', 'Odds & Meter Display')}
        </label>

        <div className="flex items-center justify-between gap-4 pt-1">
          <div>
            <span className="text-xs font-semibold text-gray-200 block">
              {t('settings.show_percentages', 'Show Skill Check Percentages')}
            </span>
            <span className="text-[11px] text-gray-400">
              {t('settings.show_percentages_desc', 'Display exact success chance (%) on action choices and check outcomes')}
            </span>
          </div>
          <button
            type="button"
            role="switch"
            aria-checked={isShowPercentagesOn}
            aria-label={t('settings.show_percentages', 'Show Skill Check Percentages')}
            onClick={handleTogglePercentages}
            disabled={saving}
            className={`hk-toggle ${isShowPercentagesOn ? 'is-on' : ''}`}
          />
        </div>

        {/* Show Social Meter & Stay Timer (default OFF) */}
        <div className="flex items-center justify-between gap-4 pt-3 border-t border-fantasy-border/25">
          <div>
            <span className="text-xs font-semibold text-gray-200 block">
              {t('settings.show_social_meter', 'Show Social Meter & Stay Timer')}
            </span>
            <span className="text-[11px] text-gray-400">
              {t(
                'settings.show_social_meter_desc',
                'Display the visual Social Energy bar and borrowed-time countdown during conversations'
              )}
            </span>
          </div>
          <button
            type="button"
            role="switch"
            aria-checked={isShowSocialMeterOn}
            aria-label={t('settings.show_social_meter', 'Show Social Meter & Stay Timer')}
            onClick={handleToggleSocialMeter}
            disabled={saving}
            className={`hk-toggle ${isShowSocialMeterOn ? 'is-on' : ''}`}
          />
        </div>

        {/* Excitement Meter Display (Numeric + Label vs Qualitative Only) */}
        <div className="space-y-2 pt-3 border-t border-fantasy-border/25">
          <div>
            <span className="text-xs font-semibold text-gray-200 block">
              {t('settings.excitement_display_label', 'Excitement Meter Display')}
            </span>
            <span className="text-[11px] text-gray-400">
              {t(
                'settings.excitement_display_desc',
                'Show exact percentages alongside status labels, or hide numbers for immersive qualitative bands.'
              )}
            </span>
          </div>
          <div className="grid grid-cols-2 gap-2">
            {[
              {
                id: 'numeric',
                label: t('settings.excitement_display_numeric', 'Numeric + Label'),
                desc: t('settings.excitement_display_numeric_desc', 'e.g. On the Brink 82%'),
              },
              {
                id: 'qualitative',
                label: t('settings.excitement_display_qualitative', 'Qualitative Only'),
                desc: t('settings.excitement_display_qualitative_desc', 'Tension bar + evocative band only'),
              },
            ].map((opt) => {
              const isSelected = excitementMeterMode === opt.id;
              return (
                <MotionButton
                  key={opt.id}
                  onClick={() => setExcitementMeterMode(opt.id)}
                  aria-pressed={isSelected}
                  className={`flex flex-col p-2.5 rounded-xl border text-left transition-all ${
                    isSelected
                      ? 'bg-fantasy-accent/15 border-fantasy-accent text-fantasy-accent'
                      : 'bg-gray-500/10 border-fantasy-border/40 text-gray-300 hover:border-fantasy-border hover:text-gray-100'
                  }`}
                >
                  <div className="flex items-center justify-between text-xs font-bold mb-1 w-full gap-2">
                    <span>{opt.label}</span>
                    {isSelected && <Check size={12} className="shrink-0" />}
                  </div>
                  <span className="text-[10px] opacity-75 leading-tight">{opt.desc}</span>
                </MotionButton>
              );
            })}
          </div>
        </div>
      </div>
    </div>
  );
};

export default SettingsPreferencesTab;

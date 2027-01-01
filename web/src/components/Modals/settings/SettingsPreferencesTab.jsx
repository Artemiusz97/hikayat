import { useEffect, useId, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Bookmark, Cake, CalendarDays, ShieldAlert } from 'lucide-react';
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
import {
  SettingChoiceGrid,
  SettingRow,
  SettingSegmented,
  SettingToggleRow,
  SettingsGroup,
} from './SettingsPrimitives';

const SettingsPreferencesTab = ({
  settings,
  saving,
  updateSettings,
  user = null,
  session = null,
  character = null,
  onSessionUpdated = null,
  onRefreshCharacter = null,
}) => {
  const { t } = useTranslation();
  const bdayFieldId = useId();
  const {
    clockFormat,
    setClockFormat,
    timeSkipControl,
    setTimeSkipControl,
    excitementMeterMode,
    setExcitementMeterMode,
    autosavePeriodic,
    setAutosavePeriodic,
    rollRevealAnimation,
    setRollRevealAnimation,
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

  const isShowPercentagesOn = (settings.show_percentages ?? 1) === 1;
  const isShowEnemyHpOn = (settings.show_enemy_hp ?? 1) === 1;
  const isShowEnemyIntentOn = (settings.show_enemy_intent ?? 1) === 1;
  const isShowSocialMeterOn = (settings.show_social_meter ?? 0) === 1;
  const currentSeasonLen = Number(settings.season_length ?? 21);
  const currentIntensity = normalizeSeasonalIntensity(settings.seasonal_mechanics_intensity);

  const handleTogglePercentages = () => {
    Promise.resolve(updateSettings({ show_percentages: isShowPercentagesOn ? 0 : 1 })).catch(() => {});
  };

  const handleToggleEnemyHp = () => {
    Promise.resolve(updateSettings({ show_enemy_hp: isShowEnemyHpOn ? 0 : 1 })).catch(() => {});
  };

  const handleToggleEnemyIntent = () => {
    Promise.resolve(updateSettings({ show_enemy_intent: isShowEnemyIntentOn ? 0 : 1 })).catch(() => {});
  };

  const handleToggleSocialMeter = () => {
    Promise.resolve(updateSettings({ show_social_meter: isShowSocialMeterOn ? 0 : 1 })).catch(() => {});
  };

  const handleSeasonLengthChange = async (len) => {
    if (currentSeasonLen === len || saving) return;
    try {
      const res = await updateSettings({ season_length: len });
      if (res?.session && typeof onSessionUpdated === 'function') {
        onSessionUpdated(res.session);
      }
    } catch {}
  };

  const handleIntensityChange = async (tier) => {
    if (currentIntensity === tier || saving) return;
    try {
      const res = await updateSettings({ seasonal_mechanics_intensity: tier });
      if (res?.session && typeof onSessionUpdated === 'function') {
        onSessionUpdated(res.session);
      }
    } catch {}
  };

  return (
    <div>
      {/* World & Time */}
      <SettingsGroup
        title={t('settings.group_world_time', 'World & Time')}
        icon={CalendarDays}
      >
        <SettingRow
          title={t('settings.season_length_title', 'Season Length')}
          control={
            <SettingSegmented
              ariaLabel={t('settings.season_length_title', 'Season Length')}
              value={currentSeasonLen}
              disabled={saving}
              onChange={handleSeasonLengthChange}
              options={VALID_SEASON_LENGTHS.map((len) => ({
                id: len,
                testId: `settings-season-length-${len}`,
                label: t('settings.season_days_short', {
                  days: len,
                  defaultValue: `${len}d`,
                }),
              }))}
            />
          }
        />

        <SettingRow
          title={t('settings.clock_format', 'Clock Format')}
          control={
            <SettingSegmented
              ariaLabel={t('settings.clock_format', 'Clock Format')}
              value={clockFormat}
              onChange={setClockFormat}
              options={[
                { id: '12h', label: t('settings.clock_format_12h', '12-Hour (AM/PM)'), sublabel: '7:45 AM' },
                { id: '24h', label: t('settings.clock_format_24h', '24-Hour'), sublabel: '07:45' },
              ]}
            />
          }
        />

        <SettingRow
          title={t('settings.timeskip_control', 'Time Skip Control')}
          control={
            <SettingSegmented
              ariaLabel={t('settings.timeskip_control', 'Time Skip Control')}
              value={timeSkipControl}
              onChange={setTimeSkipControl}
              options={[
                { id: 'slider', label: t('settings.timeskip_slider', 'Slider') },
                { id: 'dial', label: t('settings.timeskip_dial', 'Clock Dial') },
              ]}
            />
          }
        />

        {character && character.id && (
          <form
            data-testid="settings-character-birthday"
            onSubmit={handleSaveBirthday}
            className="pt-3 border-t border-fantasy-border/25 space-y-2"
          >
            <div className="flex items-center gap-1.5 text-xs font-semibold text-gray-100">
              <Cake size={13} className="text-amber-300 shrink-0" aria-hidden="true" />
              <span>
                {t('settings.character_birthday_title', {
                  charName: character.name || t('common.character', 'Character'),
                  defaultValue: `${character.name || 'Character'}'s Birthday`,
                })}
              </span>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-[minmax(0,1fr)_minmax(0,7.5rem)_auto] gap-2 items-end">
              <div className="space-y-1 min-w-0">
                <label htmlFor={`${bdayFieldId}-season`} className="block text-xs font-medium text-gray-300">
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
                  className="hk-input h-9 text-xs bg-fantasy-panel text-gray-100"
                >
                  <option value="">{t('creator.birthday_unset', 'Unset (Optional)')}</option>
                  {SEASONS_ORDER.map((s) => (
                    <option key={s} value={s}>
                      {formatSeasonLabel(s, t)}
                    </option>
                  ))}
                </select>
              </div>

              <div className="space-y-1 min-w-0">
                <label htmlFor={`${bdayFieldId}-day`} className="block text-xs font-medium text-gray-300">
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
                  className="hk-input h-9 text-xs bg-fantasy-panel text-gray-100 disabled:opacity-60"
                >
                  <option value="">{t('creator.birthday_day_unset', 'Day')}</option>
                  {Array.from({ length: effSeasonLen }, (_, idx) => idx + 1).map((d) => (
                    <option key={d} value={String(d)}>
                      {d}
                    </option>
                  ))}
                </select>
              </div>

              <div className="flex items-center gap-1.5">
                <button
                  type="submit"
                  disabled={bdaySaving}
                  data-testid="settings-birthday-save-btn"
                  className="hk-btn hk-btn-primary h-9 px-3 text-xs disabled:opacity-60"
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
                    className="hk-btn hk-btn-ghost h-9 px-3 text-xs border border-fantasy-border/50 disabled:opacity-60"
                  >
                    {t('calendar.birthday_clear', 'Clear')}
                  </button>
                )}
              </div>
            </div>

            {showClaimedTodayNote && (
              <p
                data-testid="settings-birthday-claimed-note"
                className="text-xs text-amber-200 bg-amber-500/10 border border-amber-400/35 rounded-xl px-3 py-1.5 leading-snug"
              >
                {t(
                  'settings.birthday_already_claimed_note',
                  "This year's birthday perks have already been claimed, so changing the date to today will apply starting next year."
                )}
              </p>
            )}

            {bdayError && (
              <p role="alert" className="text-xs text-rose-300">
                {bdayError}
              </p>
            )}

            {bdayStatus && (
              <p role="status" className="text-xs text-emerald-300">
                {bdayStatus}
              </p>
            )}
          </form>
        )}

        <div className="pt-3 border-t border-fantasy-border/25">
          <SettingRow
            stacked
            title={t('settings.seasonal_intensity_title', 'Seasonal Mechanics Intensity')}
            description={t(
              'settings.seasonal_intensity_desc',
              'Tune how strongly weather elements, stealth acoustics, and thermal exposure affect gameplay.'
            )}
            control={
              <SettingChoiceGrid
                value={currentIntensity}
                disabled={saving}
                onChange={handleIntensityChange}
                columnsClass="grid-cols-1 sm:grid-cols-3"
                options={[
                  {
                    id: 'cozy',
                    testId: 'settings-seasonal-intensity-cozy',
                    label: t('settings.seasonal_intensity_cozy_title', 'Cozy (Narrative Only)'),
                    desc: t(
                      'settings.seasonal_intensity_cozy_desc',
                      'Disables combat and exposure penalties while keeping wardrobes, festival shops, and cozy shelter bonuses.'
                    ),
                  },
                  {
                    id: 'balanced',
                    testId: 'settings-seasonal-intensity-balanced',
                    label: t('settings.seasonal_intensity_balanced_title', 'Balanced (Default)'),
                    desc: t(
                      'settings.seasonal_intensity_balanced_desc',
                      'Bounded elemental shifts, tactical stealth masking, and gentle thermal comfort nudges.'
                    ),
                  },
                  {
                    id: 'harsh',
                    testId: 'settings-seasonal-intensity-harsh',
                    label: t('settings.seasonal_intensity_harsh_title', 'Harsh'),
                    desc: t(
                      'settings.seasonal_intensity_harsh_desc',
                      'Stronger elemental stakes, sharper visibility pressure, and outdoor storm travel fatigue.'
                    ),
                  },
                ].filter((opt) => VALID_SEASONAL_INTENSITIES.includes(opt.id))}
              />
            }
          />
        </div>
      </SettingsGroup>

      {/* HUD & Combat */}
      <SettingsGroup
        title={t('settings.group_hud_combat', 'HUD & Combat')}
        icon={ShieldAlert}
      >
        <SettingToggleRow
          title={t('settings.show_percentages', 'Show Skill Check Percentages')}
          description={t('settings.show_percentages_desc', 'Display exact success chance (%) on action choices and check outcomes')}
          checked={isShowPercentagesOn}
          disabled={saving}
          onChange={handleTogglePercentages}
        />

        <SettingToggleRow
          title={t('settings.roll_reveal_animation', 'Roll Reveal Sweep Animation')}
          description={t(
            'settings.roll_reveal_animation_desc',
            'Show a brief probability sweep inside the newest turn check badge when percentages are enabled.'
          )}
          checked={rollRevealAnimation}
          dimmed={!isShowPercentagesOn}
          onChange={() => setRollRevealAnimation(!rollRevealAnimation)}
        />

        <SettingToggleRow
          title={t('settings.show_enemy_hp', 'Show Enemy Health Bars')}
          checked={isShowEnemyHpOn}
          disabled={saving}
          onChange={handleToggleEnemyHp}
        />

        <SettingToggleRow
          title={t('settings.show_enemy_intent', 'Show Combat Intent')}
          checked={isShowEnemyIntentOn}
          disabled={saving}
          onChange={handleToggleEnemyIntent}
        />

        <SettingToggleRow
          title={t('settings.show_social_meter', 'Show Social Meter & Stay Timer')}
          description={t(
            'settings.show_social_meter_desc',
            'Display the visual Social Energy bar and borrowed-time countdown during conversations'
          )}
          checked={isShowSocialMeterOn}
          disabled={saving}
          onChange={handleToggleSocialMeter}
        />

        <SettingRow
          title={t('settings.excitement_display_label', 'Excitement Meter Display')}
          control={
            <SettingSegmented
              ariaLabel={t('settings.excitement_display_label', 'Excitement Meter Display')}
              value={excitementMeterMode}
              onChange={setExcitementMeterMode}
              options={[
                { id: 'numeric', label: t('settings.excitement_display_numeric', 'Numeric + Label') },
                { id: 'qualitative', label: t('settings.excitement_display_qualitative', 'Qualitative Only') },
              ]}
            />
          }
        />
      </SettingsGroup>

      {/* Checkpoints */}
      <SettingsGroup
        title={t('settings.group_checkpoints', 'Checkpoints')}
        icon={Bookmark}
      >
        <SettingToggleRow
          title={t('settings.autosave_periodic', 'Periodic Auto-Checkpoints (Every 10 Turns)')}
          description={t(
            'settings.autosave_periodic_desc',
            'Automatically keep rolling safety checkpoints every 10 turns alongside chapter, boss, and realm milestones.'
          )}
          checked={autosavePeriodic}
          onChange={() => setAutosavePeriodic(!autosavePeriodic)}
        />
      </SettingsGroup>
    </div>
  );
};

export default SettingsPreferencesTab;

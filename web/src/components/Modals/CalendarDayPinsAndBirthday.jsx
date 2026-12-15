import { useEffect, useId, useState } from 'react';
import { Pencil, Pin, Plus, Repeat, Star, Trash2 } from 'lucide-react';
import CharLimitHint from '../Common/CharLimitHint';
import {
  CALENDAR_MAX_PINS_PER_USER,
  CALENDAR_PIN_TEXT_MAX,
} from '../../constants/inputBounds';
import {
  SEASONS_ORDER,
  extractClientCharacterBirthday,
  formatSeasonLabel,
  mapPlayerBirthdayToSeasonLength,
  normalizeSeasonLength,
} from '../../utils/calendarFormat';

export const CalendarBirthdayInlineEditor = ({
  character,
  seasonLength = 21,
  todayDate = null,
  playerBirthdayClaimedThisYear = false,
  onSaveBirthday,
  t,
}) => {
  const formId = useId();
  const safeLen = normalizeSeasonLength(seasonLength);
  const existing = extractClientCharacterBirthday(character);
  const [open, setOpen] = useState(false);
  const [season, setSeason] = useState(existing?.birthday_season || '');
  const [day, setDay] = useState(existing?.birthday_day ? String(existing.birthday_day) : '');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [statusMsg, setStatusMsg] = useState('');

  useEffect(() => {
    if (!open) return;
    const cur = extractClientCharacterBirthday(character);
    setSeason(cur?.birthday_season || '');
    setDay(cur?.birthday_day ? String(Math.min(safeLen, cur.birthday_day)) : '');
    setError('');
    setStatusMsg('');
  }, [open, character, safeLen]);

  if (!character || typeof onSaveBirthday !== 'function') return null;

  const isTargetToday = Boolean(
    season &&
      day &&
      todayDate?.season &&
      todayDate?.day_of_season != null &&
      (() => {
        const mapped = mapPlayerBirthdayToSeasonLength(
          season,
          Number(day),
          safeLen,
          normalizeSeasonLength(todayDate.season_length ?? safeLen)
        );
        return (
          mapped.season === todayDate.season &&
          mapped.day_of_season === Number(todayDate.day_of_season)
        );
      })()
  );

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (saving) return;
    if ((season && !day) || (!season && day)) {
      setError(
        t('calendar.birthday_both_required', 'Select both a season and a day, or leave both unset.')
      );
      return;
    }
    setSaving(true);
    setError('');
    setStatusMsg('');
    try {
      const payload =
        !season && !day
          ? { clear_birthday: true }
          : {
              birthday_season: season,
              birthday_day: Number(day),
              birthday_origin_season_length: safeLen,
            };
      await onSaveBirthday(payload);
      setStatusMsg(t('calendar.birthday_saved', 'Birthday updated.'));
      setOpen(false);
    } catch (err) {
      setError(err?.message || t('calendar.birthday_save_failed', 'Could not update birthday.'));
    } finally {
      setSaving(false);
    }
  };

  const handleClear = async () => {
    if (saving) return;
    setSaving(true);
    setError('');
    setStatusMsg('');
    try {
      await onSaveBirthday({ clear_birthday: true });
      setSeason('');
      setDay('');
      setStatusMsg(t('calendar.birthday_cleared', 'Birthday cleared.'));
      setOpen(false);
    } catch (err) {
      setError(err?.message || t('calendar.birthday_save_failed', 'Could not update birthday.'));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          data-testid="calendar-birthday-edit-trigger"
          aria-expanded={open}
          aria-controls={`${formId}-panel`}
          onClick={() => setOpen((prev) => !prev)}
          className="px-2.5 py-1 rounded-full text-[11px] font-semibold border border-amber-300/45 bg-amber-500/10 hover:bg-amber-500/20 text-amber-100 inline-flex items-center gap-1.5 leading-snug transition-colors"
        >
          <Star size={11} className="text-amber-300 shrink-0" aria-hidden="true" />
          <span>{t('calendar.set_edit_birthday', 'Set / Edit Birthday')}</span>
        </button>
        {statusMsg && (
          <span role="status" className="text-[11px] text-emerald-300">
            {statusMsg}
          </span>
        )}
      </div>

      {open && (
        <form
          id={`${formId}-panel`}
          data-testid="calendar-birthday-inline-form"
          onSubmit={handleSubmit}
          className="rounded-xl border border-amber-300/35 bg-black/30 p-3 space-y-2.5"
        >
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            <div className="space-y-1">
              <label htmlFor={`${formId}-season`} className="block text-[11px] font-semibold text-gray-300">
                {t('creator.birthday_season_label', 'Birthday Season')}
              </label>
              <select
                id={`${formId}-season`}
                name="birthday_season"
                value={season}
                onChange={(e) => {
                  const nextSeason = e.target.value;
                  setSeason(nextSeason);
                  if (!nextSeason) setDay('');
                  else if (!day) setDay('1');
                  setError('');
                }}
                className="w-full rounded-lg border border-white/15 bg-black/40 px-2.5 py-1.5 text-xs text-gray-100 focus:outline-none focus:border-amber-300/65"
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
              <label htmlFor={`${formId}-day`} className="block text-[11px] font-semibold text-gray-300">
                {t('creator.birthday_day_label', 'Birthday Day')}
              </label>
              <select
                id={`${formId}-day`}
                name="birthday_day"
                value={day}
                disabled={!season}
                onChange={(e) => {
                  setDay(e.target.value);
                  setError('');
                }}
                className="w-full rounded-lg border border-white/15 bg-black/40 px-2.5 py-1.5 text-xs text-gray-100 focus:outline-none focus:border-amber-300/65 disabled:opacity-50"
              >
                <option value="">{t('creator.birthday_day_unset', 'Day')}</option>
                {Array.from({ length: safeLen }, (_, idx) => idx + 1).map((d) => (
                  <option key={d} value={String(d)}>
                    {d}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {isTargetToday && playerBirthdayClaimedThisYear && (
            <p
              data-testid="calendar-birthday-claimed-note"
              className="text-[11px] text-amber-200/90 bg-amber-500/10 border border-amber-400/30 rounded-lg px-2.5 py-1.5 leading-snug"
            >
              {t(
                'settings.birthday_already_claimed_note',
                "This year's birthday perks have already been claimed, so changing the date to today will apply starting next year."
              )}
            </p>
          )}

          {error && (
            <p role="alert" className="text-[11px] text-rose-300">
              {error}
            </p>
          )}

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="submit"
              disabled={saving}
              className="px-3 py-1 rounded-lg bg-amber-400 hover:bg-amber-300 text-black text-xs font-bold disabled:opacity-50"
            >
              {saving ? t('common.saving', 'Saving...') : t('calendar.birthday_save', 'Save Birthday')}
            </button>
            {existing && (
              <button
                type="button"
                disabled={saving}
                onClick={handleClear}
                className="px-2.5 py-1 rounded-lg border border-white/20 text-xs text-gray-200 hover:bg-white/10 disabled:opacity-50"
              >
                {t('calendar.birthday_clear', 'Clear')}
              </button>
            )}
            <button
              type="button"
              onClick={() => setOpen(false)}
              className="px-2.5 py-1 rounded-lg text-xs text-gray-400 hover:text-gray-200"
            >
              {t('common.cancel', 'Cancel')}
            </button>
          </div>
        </form>
      )}
    </div>
  );
};

export const CalendarDayPinsSection = ({
  selectedDay,
  selPins = [],
  totalUserPinsCount = 0,
  canEditPins = false,
  onCreatePin = null,
  onUpdatePin = null,
  onDeletePin = null,
  t,
}) => {
  const formId = useId();
  const isPast = Boolean(selectedDay?.is_past);
  const atCap = totalUserPinsCount >= CALENDAR_MAX_PINS_PER_USER;
  const [formMode, setFormMode] = useState(null); // null | 'create' | 'edit'
  const [editingPinId, setEditingPinId] = useState(null);
  const [text, setText] = useState('');
  const [recurring, setRecurring] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  const dayKey = `${selectedDay?.year ?? 1}-${selectedDay?.season ?? 'spring'}-${selectedDay?.day_of_season ?? 1}`;
  useEffect(() => {
    setFormMode(null);
    setEditingPinId(null);
    setText('');
    setRecurring(false);
    setError('');
  }, [dayKey]);

  const startCreate = () => {
    if (atCap) return;
    setFormMode('create');
    setEditingPinId(null);
    setText('');
    setRecurring(false);
    setError('');
  };

  const startEdit = (pin) => {
    setFormMode('edit');
    setEditingPinId(String(pin.id));
    setText(String(pin.text || ''));
    setRecurring(Boolean(pin.recurring));
    setError('');
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (saving) return;
    const cleaned = text.trim();
    if (!cleaned) {
      setError(t('calendar.pin_err_required', 'Enter a short reminder note first.'));
      return;
    }
    if (cleaned.length > CALENDAR_PIN_TEXT_MAX) {
      setError(
        t('calendar.pin_err_too_long', {
          max: CALENDAR_PIN_TEXT_MAX,
          defaultValue: `Reminders must be ${CALENDAR_PIN_TEXT_MAX} characters or fewer.`,
        })
      );
      return;
    }
    setSaving(true);
    setError('');
    try {
      if (formMode === 'edit' && editingPinId && typeof onUpdatePin === 'function') {
        await onUpdatePin(editingPinId, {
          text: cleaned,
          recurring: Boolean(recurring),
        });
      } else if (typeof onCreatePin === 'function') {
        await onCreatePin({
          year: Number(selectedDay?.year || 1),
          season: String(selectedDay?.season || 'spring'),
          day_of_season: Number(selectedDay?.day_of_season || 1),
          text: cleaned,
          recurring: Boolean(recurring),
        });
      }
      setFormMode(null);
      setEditingPinId(null);
      setText('');
      setRecurring(false);
    } catch (err) {
      setError(err?.message || t('calendar.pin_err_save_failed', 'Could not save reminder pin.'));
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (pinId) => {
    if (saving || typeof onDeletePin !== 'function') return;
    setSaving(true);
    setError('');
    try {
      await onDeletePin(pinId);
      if (editingPinId === String(pinId)) {
        setFormMode(null);
        setEditingPinId(null);
        setText('');
        setRecurring(false);
      }
    } catch (err) {
      setError(err?.message || t('calendar.pin_err_delete_failed', 'Could not delete reminder pin.'));
    } finally {
      setSaving(false);
    }
  };

  const showSection = selPins.length > 0 || canEditPins;
  if (!showSection) return null;

  return (
    <div
      data-testid="calendar-detail-pins"
      className="rounded-xl border border-cyan-400/35 bg-cyan-500/10 p-3 space-y-2.5"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="w-6 h-6 rounded-lg grid place-items-center bg-cyan-500/20 border border-cyan-400/40 shrink-0">
            <Pin size={13} className="text-cyan-300" aria-hidden="true" />
          </span>
          <span className="text-xs font-bold uppercase tracking-wider text-cyan-200">
            {t('calendar.pins_heading', 'Personal Reminders')}
          </span>
          <span className="text-[10px] font-mono tabular-nums text-cyan-200/80 px-1.5 py-0.5 rounded bg-black/25 border border-cyan-400/25">
            {totalUserPinsCount}/{CALENDAR_MAX_PINS_PER_USER}
          </span>
        </div>

        {canEditPins && !isPast && formMode !== 'create' && (
          <button
            type="button"
            data-testid="calendar-pin-add-btn"
            disabled={atCap || saving}
            onClick={startCreate}
            className="px-2.5 py-1 rounded-lg border border-cyan-400/45 bg-cyan-500/15 hover:bg-cyan-500/25 text-xs font-semibold text-cyan-100 inline-flex items-center gap-1 leading-snug disabled:opacity-45 disabled:cursor-not-allowed transition-colors"
          >
            <Plus size={12} aria-hidden="true" />
            <span>{t('calendar.pin_add_button', 'Add Pin')}</span>
          </button>
        )}
      </div>

      {isPast && (
        <p data-testid="calendar-pins-readonly-note" className="text-[11px] text-cyan-200/75 leading-snug">
          {t('calendar.pins_past_readonly', 'Past date — reminders are read-only.')}
        </p>
      )}

      {canEditPins && !isPast && atCap && (
        <p
          data-testid="calendar-pins-cap-notice"
          className="text-[11px] text-amber-200 bg-amber-500/10 border border-amber-400/35 rounded-lg px-2.5 py-1.5 leading-snug"
        >
          {t('calendar.pin_cap_reached', {
            max: CALENDAR_MAX_PINS_PER_USER,
            defaultValue: `Maximum of ${CALENDAR_MAX_PINS_PER_USER} personal reminders reached. Delete one to add another.`,
          })}
        </p>
      )}

      {selPins.length > 0 && (
        <ul className="space-y-1.5">
          {selPins.map((pin) => (
            <li
              key={pin.id}
              data-testid={`calendar-pin-item-${pin.id}`}
              className="rounded-lg border border-cyan-400/25 bg-black/25 px-2.5 py-2 flex flex-wrap items-start justify-between gap-2"
            >
              <div className="min-w-0 flex-1 space-y-1">
                <p className="text-xs text-gray-100 leading-snug break-words">{pin.text}</p>
                {pin.recurring && (
                  <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-full text-[10px] font-semibold bg-cyan-500/15 text-cyan-200 border border-cyan-400/30 leading-snug">
                    <Repeat size={10} aria-hidden="true" />
                    <span>{t('calendar.pin_recurring_badge', 'Repeats yearly')}</span>
                  </span>
                )}
              </div>
              {canEditPins && !isPast && (
                <div className="flex items-center gap-1 shrink-0">
                  <button
                    type="button"
                    data-testid={`calendar-pin-edit-${pin.id}`}
                    aria-label={t('calendar.pin_edit_aria', 'Edit reminder')}
                    onClick={() => startEdit(pin)}
                    className="p-1.5 rounded-lg border border-white/15 bg-white/5 hover:bg-white/15 text-gray-200"
                  >
                    <Pencil size={12} aria-hidden="true" />
                  </button>
                  <button
                    type="button"
                    data-testid={`calendar-pin-delete-${pin.id}`}
                    aria-label={t('calendar.pin_delete_aria', 'Delete reminder')}
                    disabled={saving}
                    onClick={() => handleDelete(pin.id)}
                    className="p-1.5 rounded-lg border border-rose-400/30 bg-rose-500/10 hover:bg-rose-500/25 text-rose-200 disabled:opacity-50"
                  >
                    <Trash2 size={12} aria-hidden="true" />
                  </button>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}

      {canEditPins && !isPast && formMode && (
        <form
          data-testid="calendar-pin-form"
          onSubmit={handleSubmit}
          className="rounded-lg border border-cyan-400/35 bg-black/35 p-2.5 space-y-2"
        >
          <div className="space-y-1">
            <label htmlFor={`${formId}-text`} className="block text-[11px] font-semibold text-gray-200">
              {formMode === 'edit'
                ? t('calendar.pin_edit_label', 'Edit reminder')
                : t('calendar.pin_text_label', 'Reminder note')}
            </label>
            <input
              id={`${formId}-text`}
              name="pin_text"
              type="text"
              value={text}
              onChange={(e) => {
                setText(e.target.value);
                if (error) setError('');
              }}
              maxLength={CALENDAR_PIN_TEXT_MAX}
              placeholder={t('calendar.pin_text_placeholder', 'e.g., Visit the lantern market...')}
              aria-describedby={`${formId}-hint`}
              className="w-full rounded-lg border border-white/15 bg-black/45 px-2.5 py-1.5 text-xs text-gray-100 focus:outline-none focus:border-cyan-300/70"
            />
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span id={`${formId}-hint`} className="text-[10px] text-gray-400 leading-snug">
                {t('calendar.pin_private_hint', 'Private UI note — never sent to the Chronicler.')}
              </span>
              <CharLimitHint length={text.length} max={CALENDAR_PIN_TEXT_MAX} />
            </div>
          </div>

          <div className="flex items-center gap-2">
            <input
              id={`${formId}-recurring`}
              data-testid="calendar-pin-recurring-checkbox"
              type="checkbox"
              checked={recurring}
              onChange={(e) => setRecurring(e.target.checked)}
              className="rounded border-white/30 bg-black/40 accent-cyan-400"
            />
            <label htmlFor={`${formId}-recurring`} className="text-xs text-gray-200 cursor-pointer">
              {t('calendar.pin_repeat_yearly', 'Repeat every year')}
            </label>
          </div>

          {error && (
            <p role="alert" className="text-[11px] text-rose-300">
              {error}
            </p>
          )}

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="submit"
              disabled={saving}
              data-testid="calendar-pin-save-btn"
              className="px-3 py-1 rounded-lg bg-cyan-400 hover:bg-cyan-300 text-black text-xs font-bold disabled:opacity-50"
            >
              {saving
                ? t('common.saving', 'Saving...')
                : formMode === 'edit'
                  ? t('calendar.pin_save_edit', 'Save Changes')
                  : t('calendar.pin_save_new', 'Save Pin')}
            </button>
            <button
              type="button"
              onClick={() => {
                setFormMode(null);
                setEditingPinId(null);
                setError('');
              }}
              className="px-2.5 py-1 rounded-lg text-xs text-gray-400 hover:text-gray-200"
            >
              {t('common.cancel', 'Cancel')}
            </button>
          </div>
        </form>
      )}
    </div>
  );
};

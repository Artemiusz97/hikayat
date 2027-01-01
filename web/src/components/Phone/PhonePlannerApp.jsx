import { useTranslation } from 'react-i18next';
import {
  AlertTriangle,
  Cake,
  Calendar,
  GraduationCap,
  MapPin,
  Pin,
  X,
} from 'lucide-react';
import { formatCleanLocation } from '../../utils/locationFormat';
import { formatClockTime } from '../../utils/timeFormat';
import { normalizePhoneChannelSlug } from './phoneHelpers';
import {
  formatSeasonDate,
  getCalendarWeekdayLabel,
  getFestivalBadgeMeta,
  getFestivalScheduleFlags,
  offsetCalendarDate,
  resolveClientCalendarDate,
  resolveLocalizedFestivalTitle,
  resolveTodayCalendarHighlights,
} from '../../utils/calendarFormat';

const PhonePlannerApp = ({
  branding,
  session,
  plannerItems = [],
  cancellingCommitmentId,
  onCancelPlannerItem,
  plannerError = null,
  onClearPlannerError = null,
  onOpenMessages,
  onOpenChatWithContact,
  dmDirectory = null,
  commsOffline = false,
  clockFormat = '12h',
  t,
}) => {
  const { i18n } = useTranslation();
  const uiLang =
    i18n?.resolvedLanguage || i18n?.language || session?.ui_language || session?.language || 'en';
  const {
    activeFestivals: todayFestivals,
    activeBirthdays: todayBirthdays,
    hasHighlight: hasCalendarBanner,
  } = resolveTodayCalendarHighlights(session, { lang: uiLang, t });

  const academicsHud = session?.academics_hud;
  const showAcademicsRow = Boolean(academicsHud?.is_active);
  const contractsHud = session?.contracts_hud;
  const showContractsRow = Boolean(contractsHud?.has_breach || contractsHud?.tithe_due_soon);
  const todayPins = Array.isArray(session?.calendar?.today_pins)
    ? session.calendar.today_pins
    : [];
  const upcomingPins = Array.isArray(session?.calendar?.upcoming_7d_pins)
    ? session.calendar.upcoming_7d_pins
    : [];
  const hasPins = todayPins.length > 0 || upcomingPins.length > 0;

  return (
    <div className="flex-1 flex flex-col min-h-0 text-gray-100 overflow-hidden space-y-2.5">
      {/* Unified Flat Header */}
      <div className="flex items-center justify-between pb-1.5 border-b border-white/10 shrink-0 gap-2">
        <div className="min-w-0">
          <h4 className="font-bold text-base text-gray-100 flex items-center gap-1.5">
            <Calendar size={16} className="text-sky-300 shrink-0" aria-hidden="true" />
            <span>{branding.planner_app_name || t('phone.apps.planner', 'Planner & Agenda')}</span>
          </h4>
          <p className="text-xs text-gray-300 font-mono mt-0.5">
            {session?.calendar?.season && session?.calendar?.day_of_season != null
              ? `${getCalendarWeekdayLabel(session.calendar, t)} · ${formatSeasonDate(session.calendar, t, { short: true })}`
              : getCalendarWeekdayLabel(session?.calendar || session?.current_day || 1, t)}
          </p>
        </div>
        {plannerItems.length > 0 && (
          <span className="px-2 py-0.5 rounded-full bg-sky-500/20 text-sky-100 border border-sky-400/45 text-[11px] font-mono tabular-nums leading-none shrink-0">
            {t('phone.planner.active_count', '{{count}} Active', { count: plannerItems.length })}
          </span>
        )}
      </div>

      {/* Inline Error Alert */}
      {plannerError && (
        <div
          role="alert"
          className="px-3 py-2 rounded-xl bg-rose-950/55 border border-rose-500/45 text-rose-100 text-xs flex items-center justify-between gap-2 shrink-0"
        >
          <span className="leading-snug">{plannerError}</span>
          {onClearPlannerError && (
            <button
              type="button"
              onClick={onClearPlannerError}
              aria-label={t('common.dismiss', 'Dismiss')}
              className="text-gray-300 hover:text-white cursor-pointer shrink-0"
            >
              <X size={13} aria-hidden="true" />
            </button>
          )}
        </div>
      )}

      {/* Unified Scroll Body */}
      <div className="flex-1 overflow-y-auto custom-scrollbar pr-0.5 space-y-2.5 min-h-0">
        {/* Festivals & Birthdays */}
        {hasCalendarBanner && (
          <div
            data-testid="phone-planner-calendar-banner"
            className="pb-2 border-b border-white/10 space-y-2"
          >
            {todayFestivals.map((ev, idx) => {
              const meta = getFestivalBadgeMeta(ev);
              const FIcon = meta.Icon;
              const title = resolveLocalizedFestivalTitle(ev, uiLang, t);
              const schedFlags = getFestivalScheduleFlags(ev);
              const extTimeStr =
                schedFlags.extendedUntilMinute !== null
                  ? formatClockTime(schedFlags.extendedUntilMinute, clockFormat)
                  : '';

              return (
                <div key={`pcal-${ev.id || idx}`} className="space-y-1">
                  <div className="flex items-center gap-2">
                    <span
                      className={`w-6 h-6 rounded-lg grid place-items-center shrink-0 ${meta.badgeClass}`}
                    >
                      <FIcon size={13} className={meta.colorClass} aria-hidden="true" />
                    </span>
                    <span className="text-xs font-semibold text-gray-100 leading-snug">
                      {title}
                    </span>
                  </div>
                  {(schedFlags.hasNoClasses ||
                    schedFlags.hasVisitorCampus ||
                    schedFlags.hasExtendedHours) && (
                    <div className="flex flex-wrap items-center gap-1 pl-8">
                      {schedFlags.hasNoClasses && (
                        <span className="px-2 py-0.5 rounded-full bg-sky-950/60 text-sky-200 border border-sky-400/40 text-[11px] font-medium leading-none">
                          {t('calendar.override_no_classes', 'No School Classes')}
                        </span>
                      )}
                      {schedFlags.hasVisitorCampus && (
                        <span className="px-2 py-0.5 rounded-full bg-amber-950/60 text-amber-200 border border-amber-400/40 text-[11px] font-medium leading-none">
                          {t('calendar.override_visitor_campus', 'Campus Open to Visitors')}
                        </span>
                      )}
                      {schedFlags.hasExtendedHours && (
                        <span className="px-2 py-0.5 rounded-full bg-indigo-950/60 text-indigo-200 border border-indigo-400/40 text-[11px] font-medium leading-none">
                          {t('calendar.override_open_late', {
                            time: extTimeStr,
                            defaultValue: `Open Until ${extTimeStr}`,
                          })}
                        </span>
                      )}
                    </div>
                  )}
                </div>
              );
            })}

            {todayBirthdays.length > 0 && (
              <div className="flex items-center gap-2 text-xs text-pink-200">
                <span className="w-6 h-6 rounded-lg grid place-items-center shrink-0 bg-pink-500/20 border border-pink-400/40">
                  <Cake size={13} className="text-pink-200" aria-hidden="true" />
                </span>
                <span className="leading-snug">
                  <span className="font-semibold">
                    {t('calendar.birthdays_heading', "Today's Birthdays")}:
                  </span>{' '}
                  {todayBirthdays.map((b) => b.name || b.npc_key).join(', ')}
                </span>
              </div>
            )}
          </div>
        )}

        {/* Holistic Optional Schedule Rows */}
        {showAcademicsRow && (
          <div
            data-testid="phone-planner-academics"
            className="hk-phone-row py-2 flex items-center justify-between gap-2 text-xs"
          >
            <div className="flex items-center gap-2 min-w-0">
              <GraduationCap size={14} className="text-sky-300 shrink-0" aria-hidden="true" />
              <span className="font-semibold text-gray-100">
                {academicsHud.is_exam_day
                  ? t('phone.planner.exam_day', 'Exam Day')
                  : t('phone.planner.academics_label', 'Academics')}
              </span>
            </div>
            <span
              className={`text-[11px] font-mono px-2 py-0.5 rounded-full border leading-none shrink-0 ${
                academicsHud.is_exam_day
                  ? 'bg-rose-950/70 text-rose-200 border-rose-400/45'
                  : 'bg-sky-950/60 text-sky-200 border-sky-400/40'
              }`}
            >
              {academicsHud.player_letter
                ? t('phone.planner.grade_chip', 'Grade {{grade}}', {
                    grade: academicsHud.player_letter,
                  })
                : t('phone.planner.enrolled_chip', 'Enrolled')}
            </span>
          </div>
        )}

        {showContractsRow && (
          <div
            data-testid="phone-planner-tithe"
            className="hk-phone-row py-2 flex items-center justify-between gap-2 text-xs"
          >
            <div className="flex items-center gap-2 min-w-0">
              <AlertTriangle
                size={14}
                className={contractsHud.has_breach ? 'text-rose-300 shrink-0' : 'text-amber-300 shrink-0'}
                aria-hidden="true"
              />
              <span className="font-semibold text-gray-100">
                {t('phone.planner.pact_reminder', 'Entity Pact')}
              </span>
            </div>
            <span
              className={`text-[11px] font-semibold px-2 py-0.5 rounded-full border leading-none shrink-0 ${
                contractsHud.has_breach
                  ? 'bg-rose-950/75 text-rose-200 border-rose-400/50'
                  : 'bg-amber-950/70 text-amber-200 border-amber-400/45'
              }`}
            >
              {contractsHud.has_breach
                ? t('phone.planner.pact_breach', 'Breach Active')
                : t('phone.planner.tithe_due', 'Tithe Due')}
            </span>
          </div>
        )}

        {hasPins && (
          <div
            data-testid="phone-planner-pins"
            className="pb-2 border-b border-white/10 space-y-1.5"
          >
            <span className="text-[11px] uppercase font-semibold text-gray-300 tracking-wider flex items-center gap-1">
              <Pin size={12} className="text-sky-300" aria-hidden="true" />
              <span>{t('phone.planner.calendar_pins', 'Calendar Pins')}</span>
            </span>
            {[
              ...todayPins.map((pin) => ({ pin, isToday: true })),
              ...upcomingPins.map((pin) => ({ pin, isToday: false })),
            ].map(({ pin, isToday }, idx) => {
              const pinDay = pin.resolved_day_of_season ?? pin.day_of_season;
              const pinDateLabel = isToday
                ? t('calendar.today', 'Today')
                : pin.date_label ||
                  (pin.season && pinDay != null
                    ? formatSeasonDate({ ...pin, day_of_season: pinDay }, t, { short: true })
                    : '');
              return (
                <div
                  key={pin.id || `pin-${idx}`}
                  className="flex items-center justify-between gap-2 text-xs text-gray-200"
                >
                  <span className="leading-snug min-w-0">
                    {pin.text || pin.title || pin.label || pin.note}
                  </span>
                  {pinDateLabel && (
                    <span className="text-[11px] font-mono text-gray-300 shrink-0">
                      {pinDateLabel}
                    </span>
                  )}
                </div>
              );
            })}
          </div>
        )}

        {/* Commitments & Rendezvous */}
        {plannerItems.length === 0 ? (
          <div className="flex flex-col items-center justify-center py-12 text-center text-gray-300 space-y-2">
            <Calendar size={26} className="text-sky-300" aria-hidden="true" />
            <div className="text-xs font-semibold text-gray-100">
              {t('phone.home.no_active_meetups', 'No Active Meetups or Promises')}
            </div>
            <p className="text-xs max-w-[240px] text-gray-300 leading-snug">
              {t(
                'phone.planner.empty_hint',
                'Message a contact or agree on plans in conversation to track them here.'
              )}
            </p>
            <button
              type="button"
              onClick={onOpenMessages}
              className="mt-1 px-3 py-1.5 rounded-xl bg-sky-500/20 hover:bg-sky-500/30 text-sky-100 border border-sky-400/45 text-xs font-semibold transition-colors cursor-pointer"
            >
              {t('phone.planner.open_messages', 'Open Messages')}
            </button>
          </div>
        ) : (
          plannerItems.map((appt, i) => {
            const cId = appt.commitment_id || appt.id;
            const cType = (
              appt.commitment_type ||
              (appt.rendezvous_location || appt.target_location ? 'rendezvous' : 'promise')
            ).toLowerCase();
            const isRendezvous = cType === 'rendezvous';
            const isArrived = appt.status === 'arrived';
            const isConfidential = Boolean(appt.is_confidential);
            const shortLoc = formatCleanLocation(
              appt.rendezvous_location || appt.target_location || '',
              { includeZone: false }
            );
            const npcName =
              appt.target_display_name ||
              appt.npc_name ||
              appt.target_entity ||
              t('phone.planner.default_contact', 'Contact');
            const subtypeLabel = (appt.subtype || cType).replace(/_/g, ' ');
            const canCancel = Boolean(
              cId && ['active', 'pending', 'arrived'].includes((appt.status || 'pending').toLowerCase())
            );
            const apptNpcSlug = normalizePhoneChannelSlug(appt.npc_id || npcName);
            const apptNpcNameLow = String(npcName || '').trim().toLowerCase();
            const canMessageContact =
              dmDirectory === null
                ? true
                : Array.isArray(dmDirectory) &&
                  dmDirectory.some(
                    (c) =>
                      normalizePhoneChannelSlug(c.npc_id || c.name) === apptNpcSlug ||
                      String(c.name || '').trim().toLowerCase() === apptNpcNameLow
                  );

            const hasOverlapConflict =
              isRendezvous &&
              plannerItems.some((other) => {
                if (!other || (other.commitment_id || other.id) === cId) return false;
                const oType = (
                  other.commitment_type ||
                  (other.rendezvous_location || other.target_location ? 'rendezvous' : 'promise')
                ).toLowerCase();
                if (oType !== 'rendezvous') return false;
                if ((other.scheduled_day || 1) !== (appt.scheduled_day || 1)) return false;
                const oStart = other.start_minute ?? 0;
                const oEnd = other.end_minute ?? 1439;
                const aStart = appt.start_minute ?? 0;
                const aEnd = appt.end_minute ?? 1439;
                return Math.max(oStart, aStart) < Math.min(oEnd, aEnd);
              });

            const startMinVal = appt.start_minute ?? appt.created_minute;
            const endMinVal = appt.end_minute ?? appt.expiry_minute;
            const hasNumericWindow =
              isRendezvous &&
              startMinVal !== undefined &&
              startMinVal !== null &&
              Number.isFinite(Number(startMinVal));
            const schedDayLabel = (() => {
              const sDay = appt.scheduled_day || 1;
              if (session?.calendar?.season && session?.calendar?.day_of_season != null) {
                const offset = Number(sDay) - Number(session?.current_day || 1);
                const baseCal = resolveClientCalendarDate(session);
                const targetCal = offsetCalendarDate(baseCal, offset);
                return formatSeasonDate(targetCal, t, { short: true });
              }
              return t('calendar.day_number', {
                day: sDay,
                defaultValue: `Day ${sDay}`,
              });
            })();
            const timeWindowLabel = hasNumericWindow
              ? `${schedDayLabel} · ${formatClockTime(startMinVal, clockFormat)}${
                  endMinVal !== undefined &&
                  endMinVal !== null &&
                  Number.isFinite(Number(endMinVal))
                    ? `–${formatClockTime(endMinVal, clockFormat)}`
                    : ''
                }`
              : appt.time_window_label || appt.due_label
                ? appt.time_window_label || appt.due_label
                : appt.scheduled_day
                  ? schedDayLabel
                  : t('phone.planner.open_obligation', 'Open Obligation');

            return (
              <div key={cId || i} className="hk-phone-row py-3 px-1 space-y-2">
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-center gap-2 min-w-0">
                    <div
                      className={`w-8 h-8 rounded-full flex items-center justify-center text-xs font-bold shrink-0 border ${
                        isArrived
                          ? 'bg-emerald-500/20 text-emerald-200 border-emerald-400/45'
                          : 'bg-white/[0.08] text-gray-200 border-white/15'
                      }`}
                    >
                      {npcName.slice(0, 2).toUpperCase()}
                    </div>
                    <div className="min-w-0">
                      <div className="text-xs font-semibold text-gray-100 flex items-center gap-1.5 flex-wrap">
                        <span>{appt.title || npcName}</span>
                        <span className="text-[11px] px-1.5 py-0.5 rounded-full bg-sky-950/60 text-sky-200 border border-sky-400/35 uppercase font-mono leading-none">
                          {subtypeLabel}
                        </span>
                        {isConfidential && (
                          <span className="text-[11px] px-1.5 py-0.5 rounded-full bg-purple-950/60 text-purple-200 border border-purple-400/35 leading-none">
                            {t('phone.planner.private_badge', 'Private')}
                          </span>
                        )}
                        {hasOverlapConflict && (
                          <span className="text-[11px] px-1.5 py-0.5 rounded-full bg-amber-950/60 text-amber-200 border border-amber-400/40 leading-none">
                            {t('phone.planner.overlap_badge', 'Overlap')}
                          </span>
                        )}
                      </div>
                      <div className="text-xs text-gray-300 flex items-center gap-1 mt-0.5">
                        {shortLoc ? (
                          <>
                            <MapPin size={12} className="text-gray-300 shrink-0" aria-hidden="true" />
                            <span title={shortLoc} className="truncate">
                              {shortLoc}
                            </span>
                          </>
                        ) : (
                          <span title={npcName} className="truncate">
                            {npcName}
                          </span>
                        )}
                      </div>
                    </div>
                  </div>

                  <span
                    className={`text-[11px] px-2 py-0.5 rounded-full font-mono font-semibold shrink-0 border leading-none ${
                      isArrived
                        ? 'bg-emerald-500/20 text-emerald-200 border-emerald-400/45'
                        : 'bg-amber-500/15 text-amber-200 border-amber-400/40'
                    }`}
                  >
                    {isArrived
                      ? t('phone.planner.status_arrived', 'Arrived')
                      : isRendezvous
                        ? t('phone.planner.status_scheduled', 'Scheduled')
                        : t('phone.planner.status_active', 'Active')}
                  </span>
                </div>

                {(appt.description || appt.topic) && (
                  <p className="text-xs text-gray-200 italic border-l-2 border-white/20 pl-2.5 leading-snug">
                    &ldquo;{appt.description || appt.topic}&rdquo;
                  </p>
                )}

                <div className="flex items-center justify-between gap-2 text-xs">
                  <span className="text-gray-300 font-mono tabular-nums">
                    {timeWindowLabel}
                  </span>
                  <div className="flex items-center gap-1.5 shrink-0">
                    {canCancel && (
                      <button
                        type="button"
                        disabled={commsOffline || cancellingCommitmentId === cId}
                        onClick={() => onCancelPlannerItem(cId)}
                        className="px-2.5 py-1 rounded-lg bg-rose-500/20 hover:bg-rose-500/30 text-rose-100 border border-rose-400/45 text-xs font-semibold transition-colors cursor-pointer disabled:text-gray-400 disabled:bg-white/[0.03] disabled:border-white/10 disabled:cursor-not-allowed"
                      >
                        {cancellingCommitmentId === cId
                          ? '...'
                          : t('phone.planner.cancel_btn', 'Cancel')}
                        <span className="sr-only"> {appt.title || npcName}</span>
                      </button>
                    )}
                    {canMessageContact && (
                      <button
                        type="button"
                        onClick={() => onOpenChatWithContact(appt.npc_id || npcName)}
                        className="px-2.5 py-1 rounded-lg bg-white/[0.08] hover:bg-white/[0.14] text-gray-100 border border-white/15 text-xs font-semibold transition-colors cursor-pointer"
                      >
                        {t('phone.planner.message_btn', 'Message')}
                        <span className="sr-only"> {npcName}</span>
                      </button>
                    )}
                  </div>
                </div>
              </div>
            );
          })
        )}
      </div>
    </div>
  );
};

export default PhonePlannerApp;

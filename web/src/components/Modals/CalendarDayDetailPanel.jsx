import { BookOpen, Cake, Clock, Gift, GraduationCap, Moon, Skull, Sparkles, Star, Store, Tag, Trophy } from 'lucide-react';
import { formatClockTime } from '../../utils/timeFormat';
import {
  buildOperationalSchedulePills,
  formatFestivalMemoryStamp,
  formatPlayerBirthdayDisplay,
  formatSeasonDate,
  getCalendarWeekdayLabel,
  getFestivalBadgeMeta,
  getFestivalScheduleFlags,
  getSeasonMeta,
  resolveLocalizedFestivalSummary,
  resolveLocalizedFestivalTitle,
} from '../../utils/calendarFormat';
import {
  CalendarBirthdayInlineEditor,
  CalendarDayPinsSection,
} from './CalendarDayPinsAndBirthday';

const CalendarDayDetailPanel = ({
  selectedDay,
  selEvents = [],
  selFestivals = [],
  selWindows = [],
  selBirthdays = [],
  selPlayerBirthdays = [],
  selMemories = [],
  selPins = [],
  selOperationalFlags = null,
  totalUserPinsCount = 0,
  canEditPins = false,
  onCreatePin = null,
  onUpdatePin = null,
  onDeletePin = null,
  character = null,
  todayDate = null,
  seasonLength = 21,
  playerBirthdayClaimedThisYear = false,
  onSaveCharacterBirthday = null,
  activeConditions = null,
  isStasis = false,
  hasOccultLayer = false,
  activeApexContract = null,
  festivalDiscountPct = 0,
  nextEvent = null,
  onJumpNextEvent = null,
  onJumpToday = null,
  currentYear = 1,
  viewYear = null,
  maxViewYear = null,
  clockFormat = '24h',
  loading = false,
  lang = 'en',
  t,
}) => {
  const selSeasonMeta = getSeasonMeta(selectedDay?.season);
  const SelSeasonIcon = selSeasonMeta.Icon;
  const isSelectedToday = Boolean(selectedDay?.is_today);
  const effViewYear = Number(viewYear ?? currentYear);
  const effMaxYear = Number(maxViewYear ?? (Number(currentYear) + 1));
  const nextEventYear = Number(nextEvent?.year || currentYear);
  const isNextEventSameYear = Boolean(nextEvent && nextEventYear === effViewYear);
  const canJumpToNextEvent = Boolean(
    nextEvent &&
      typeof onJumpNextEvent === 'function' &&
      nextEventYear >= 1 &&
      nextEventYear <= effMaxYear
  );
  const hasAnyDayEntry =
    selFestivals.length > 0 ||
    selWindows.length > 0 ||
    selBirthdays.length > 0 ||
    selPlayerBirthdays.length > 0 ||
    selMemories.length > 0 ||
    selPins.length > 0;

  // Strict Phase 2 spoiler safety: never inspect masked omens (`is_masked_omen === true`) for seasonal hints.
  const visibleFestivals = (Array.isArray(selFestivals) ? selFestivals : []).filter(
    (ev) => ev && typeof ev === 'object' && !ev.is_masked_omen
  );
  const operationalPills = buildOperationalSchedulePills(selOperationalFlags, {
    t,
    clockFormat,
    dedupeFestivalCardFlags: true,
    activeFestivals: visibleFestivals,
    activeWindows: selWindows,
    isStasis,
  });
  const condChips = Array.isArray(activeConditions?.chips) ? activeConditions.chips : [];

  const showFestivalStallsChip =
    !isStasis &&
    (visibleFestivals.some((ev) => !ev.is_occult && ev.kind !== 'occult') ||
      (isSelectedToday && condChips.some((c) => c?.category === 'festival_shop')));

  let effectiveDiscountPct = 0;
  for (const ev of visibleFestivals) {
    const evPct = Number(ev.discount_pct || ev.shop_discount_pct || 0);
    if (Number.isFinite(evPct) && evPct > 0) {
      effectiveDiscountPct = Math.max(effectiveDiscountPct, Math.round(evPct));
    } else if (
      Number(ev.festival_discount_multiplier) > 0 &&
      Number(ev.festival_discount_multiplier) < 1
    ) {
      effectiveDiscountPct = Math.max(
        effectiveDiscountPct,
        Math.round((1 - Number(ev.festival_discount_multiplier)) * 100)
      );
    }
  }
  if (isSelectedToday && Number(festivalDiscountPct) > 0) {
    effectiveDiscountPct = Math.max(effectiveDiscountPct, Math.round(Number(festivalDiscountPct)));
  }

  const showDiscountChip =
    !isStasis &&
    (effectiveDiscountPct > 0 ||
      visibleFestivals.some((ev) => Boolean(ev.has_shop_discount)));

  const apexEventMatch = (Array.isArray(selEvents) ? selEvents : []).find(
    (ev) =>
      ev &&
      (ev.event_subtype === 'seasonal_apex' ||
        String(ev.event_key || '').toUpperCase().startsWith('APEX-'))
  );
  const resolvedApex = isSelectedToday ? activeApexContract || apexEventMatch : apexEventMatch;
  const showApexChip =
    !isStasis &&
    (Boolean(resolvedApex) ||
      (isSelectedToday && condChips.some((c) => c?.category === 'apex')));

  const showFolkloreSurgeChip =
    !isStasis &&
    (visibleFestivals.some((ev) => Boolean(ev.is_occult || ev.kind === 'occult')) ||
      (isSelectedToday &&
        hasOccultLayer &&
        condChips.some(
          (c) => c?.category === 'folklore' || String(c?.id || '').startsWith('convergence_')
        )));

  const hasSeasonalHighlights =
    showFestivalStallsChip || showDiscountChip || showApexChip || showFolkloreSurgeChip;

  return (
    <section
      data-testid="calendar-day-detail"
      className="rounded-2xl border border-fantasy-border/40 bg-fantasy-panel/70 p-4 space-y-3.5"
    >
      {/* Selected Day Header */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-fantasy-border/25 pb-2.5">
        <div className="flex flex-wrap items-center gap-2">
          <span className={`w-7 h-7 rounded-lg grid place-items-center ${selSeasonMeta.badgeClass}`}>
            <SelSeasonIcon size={15} className={selSeasonMeta.colorClass} aria-hidden="true" />
          </span>
          <div>
            <h3 className="text-sm font-bold text-gray-100 leading-snug">
              {formatSeasonDate(selectedDay, t)} · {getCalendarWeekdayLabel(selectedDay, t)}
            </h3>
            <p className="text-[11px] text-gray-400 tabular-nums">
              {t('calendar.world_day_counter', {
                day: selectedDay?.total_day || 1,
                defaultValue: `World Day ${selectedDay?.total_day || 1}`,
              })}
            </p>
          </div>
          {isSelectedToday ? (
            <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-fantasy-accent/20 text-fantasy-accent border border-fantasy-accent/45">
              {t('calendar.today_badge', 'Today')}
            </span>
          ) : (
            typeof onJumpToday === 'function' && (
              <button
                type="button"
                onClick={onJumpToday}
                data-testid="calendar-jump-today-btn"
                className="px-2 py-0.5 rounded-full text-[11px] font-semibold border border-fantasy-border/45 bg-fantasy-panel/75 hover:border-fantasy-accent/55 text-gray-200 hover:text-fantasy-accent transition-colors leading-snug"
              >
                {t('calendar.jump_today', 'Today')}
              </button>
            )
          )}
        </div>

        {/* Inline Seasonal Highlights (Spoiler-Safe: Never Exposed for Masked Omens) */}
        {hasSeasonalHighlights && (
          <div
            data-testid="calendar-detail-seasonal-highlights"
            aria-label={t('calendar.seasonal_highlights_heading', 'Seasonal Highlights')}
            className="flex flex-wrap items-center gap-1.5"
          >
            {showFestivalStallsChip && (
              <span
                data-testid="calendar-chip-festival-stalls"
                className="px-2.5 py-1 rounded-full text-[11px] font-semibold bg-amber-500/15 text-amber-200 border border-amber-400/35 inline-flex items-center gap-1.5 leading-snug"
              >
                <Store size={12} aria-hidden="true" />
                <span>{t('calendar.festival_stalls_open', 'Festival Stalls Open')}</span>
              </span>
            )}
            {showDiscountChip && (
              <span
                data-testid="calendar-chip-festival-discount"
                className="px-2.5 py-1 rounded-full text-[11px] font-semibold bg-emerald-500/15 text-emerald-200 border border-emerald-400/35 inline-flex items-center gap-1.5 leading-snug"
              >
                <Tag size={12} aria-hidden="true" />
                <span>
                  {effectiveDiscountPct > 0
                    ? t('calendar.festival_discount_pct', {
                        pct: effectiveDiscountPct,
                        defaultValue: `Festival Market (-${effectiveDiscountPct}%)`,
                      })
                    : t('calendar.festival_discount_active', 'Harvest & Bazaar Discount Active')}
                </span>
              </span>
            )}
            {showApexChip && (
              <span
                data-testid="calendar-chip-apex-contract"
                className="px-2.5 py-1 rounded-full text-[11px] font-semibold bg-rose-500/15 text-rose-200 border border-rose-400/35 inline-flex items-center gap-1.5 leading-snug"
              >
                <Skull size={12} aria-hidden="true" />
                <span>
                  {resolvedApex?.title
                    ? t('calendar.apex_contract_named', {
                        title: resolvedApex.title,
                        defaultValue: `Apex Contract: ${resolvedApex.title}`,
                      })
                    : t('calendar.apex_contract_badge', 'Seasonal Apex Contract Active')}
                </span>
              </span>
            )}
            {showFolkloreSurgeChip && (
              <span
                data-testid="calendar-chip-folklore-surge"
                className="px-2.5 py-1 rounded-full text-[11px] font-semibold bg-violet-500/15 text-violet-200 border border-violet-400/35 inline-flex items-center gap-1.5 leading-snug"
              >
                <Moon size={12} aria-hidden="true" />
                <span>{t('calendar.folklore_surge_hint', 'Folklore Anomaly Surge')}</span>
              </span>
            )}
          </div>
        )}

        <div className="flex flex-wrap items-center gap-2">
          {loading && (
            <span className="text-[11px] text-gray-400">
              {t('calendar.syncing', 'Syncing almanac...')}
            </span>
          )}
          {!isStasis &&
            nextEvent &&
            (canJumpToNextEvent ? (
              <button
                type="button"
                onClick={onJumpNextEvent}
                data-testid="calendar-next-event-btn"
                className="inline-flex flex-wrap items-center gap-1.5 px-2.5 py-1 rounded-xl border border-fantasy-border/45 bg-black/25 hover:border-fantasy-accent/55 text-xs text-gray-200 transition-colors leading-snug"
              >
                <span className="text-[11px] font-semibold uppercase tracking-wider text-gray-400">
                  {t('calendar.next_festival_label', 'Next Event')}:
                </span>
                <span className="font-bold text-amber-200 tabular-nums">
                  {Number(nextEvent.days_until) === 1
                    ? t('calendar.countdown_tomorrow', 'Tomorrow')
                    : t('calendar.countdown_in_days', {
                        count: nextEvent.days_until,
                        defaultValue: `In ${nextEvent.days_until} days`,
                      })}
                </span>
                <span aria-hidden="true" className="opacity-45">·</span>
                <span className="font-semibold text-gray-100">
                  {resolveLocalizedFestivalTitle(nextEvent, lang, t)}
                </span>
                {!isNextEventSameYear && (
                  <span className="text-[11px] text-amber-200/80 tabular-nums">
                    ({t('calendar.year_label', { year: nextEventYear, defaultValue: `Year ${nextEventYear}` })})
                  </span>
                )}
              </button>
            ) : (
              <div
                data-testid="calendar-next-event-btn"
                className="inline-flex flex-wrap items-center gap-1.5 px-2.5 py-1 rounded-xl border border-fantasy-border/35 bg-black/20 text-xs text-gray-300 leading-snug"
              >
                <span className="text-[11px] font-semibold uppercase tracking-wider text-gray-400">
                  {t('calendar.next_festival_label', 'Next Event')}:
                </span>
                <span className="font-bold text-amber-200 tabular-nums">
                  {Number(nextEvent.days_until) === 1
                    ? t('calendar.countdown_tomorrow', 'Tomorrow')
                    : t('calendar.countdown_in_days', {
                        count: nextEvent.days_until,
                        defaultValue: `In ${nextEvent.days_until} days`,
                      })}
                </span>
                <span aria-hidden="true" className="opacity-45">·</span>
                <span className="font-semibold text-gray-100">
                  {resolveLocalizedFestivalTitle(nextEvent, lang, t)}
                </span>
                {!isNextEventSameYear && (
                  <span className="text-[11px] text-gray-400 tabular-nums">
                    ({t('calendar.year_label', { year: nextEventYear, defaultValue: `Year ${nextEventYear}` })})
                  </span>
                )}
              </div>
            ))}
        </div>
      </div>

      {/* Exception-Only Operational Schedule Pills */}
      {operationalPills.length > 0 && (
        <div
          data-testid="calendar-operational-pills"
          className="flex flex-wrap items-center gap-1.5"
        >
          {operationalPills.map((pill) => {
            const PIcon = pill.Icon;
            return (
              <span
                key={pill.id}
                data-testid={`calendar-op-pill-${pill.id}`}
                className={`px-2.5 py-1 rounded-full text-[11px] font-semibold inline-flex items-center gap-1.5 leading-snug ${pill.pillClass}`}
              >
                <PIcon size={12} className={pill.colorClass} aria-hidden="true" />
                <span>{pill.label}</span>
              </span>
            );
          })}
        </div>
      )}

      {!hasAnyDayEntry && (
        <p data-testid="calendar-detail-empty" className="text-xs text-gray-400 py-1">
          {t('calendar.no_events_day', 'No special events scheduled for this day.')}
        </p>
      )}

      {/* Selected Day Player Birthdays */}
      {selPlayerBirthdays.length > 0 && (
        <div
          data-testid="calendar-detail-player-birthdays"
          className="rounded-xl border border-amber-300/50 bg-amber-500/15 p-3 space-y-2"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <span className="w-6 h-6 rounded-lg grid place-items-center bg-amber-400/25 border border-amber-300/55 shrink-0">
                <Star size={14} className="text-amber-200" aria-hidden="true" />
              </span>
              <span className="text-xs font-bold uppercase tracking-wider text-amber-100">
                {isSelectedToday
                  ? t('calendar.player_birthday_heading_today', 'Your Birthday Today!')
                  : t('calendar.player_birthday_heading', 'Player Birthday')}
              </span>
            </div>
            <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-amber-400/25 text-amber-100 border border-amber-300/45 tabular-nums">
              {selPlayerBirthdays.length}
            </span>
          </div>
          <ul className="space-y-1 text-xs text-amber-50">
            {selPlayerBirthdays.map((pb, idx) => {
              const disp = formatPlayerBirthdayDisplay(pb, seasonLength, t);
              return (
                <li key={`pbday-${pb.user_id || pb.name || idx}`} className="flex flex-wrap items-center gap-2">
                  <span aria-hidden="true" className="w-1.5 h-1.5 rounded-full bg-amber-300 shrink-0" />
                  <span className="font-semibold">{pb.name || 'Traveler'}</span>
                  {disp?.isMapped && (
                    <span className="text-[11px] text-amber-200/80">
                      {t('calendar.player_birthday_mapped_hint', {
                        origin: disp.originLabel,
                        originLen: disp.originSeasonLength,
                        defaultValue: `(mapped from ${disp.originLabel} / ${disp.originSeasonLength}d)`,
                      })}
                    </span>
                  )}
                </li>
              );
            })}
          </ul>
          <p className="text-[11px] text-amber-100/85 leading-snug">
            {isSelectedToday
              ? t(
                  'calendar.player_birthday_perks_today',
                  'Stop by an open café or tavern for a complimentary treat, and watch for warm wishes.'
                )
              : t(
                  'calendar.player_birthday_perks_day',
                  'Close friends, cafés, and taverns mark this special annual date.'
                )}
          </p>
        </div>
      )}

      {/* Inline Set / Edit Birthday Control */}
      {character && typeof onSaveCharacterBirthday === 'function' && (
        <CalendarBirthdayInlineEditor
          character={character}
          seasonLength={seasonLength}
          todayDate={todayDate}
          playerBirthdayClaimedThisYear={playerBirthdayClaimedThisYear}
          onSaveBirthday={onSaveCharacterBirthday}
          t={t}
        />
      )}

      {/* Selected Day Events */}
      {selFestivals.length > 0 && (
        <div data-testid="calendar-detail-festivals" className="space-y-2">
          <div className="text-[11px] font-bold uppercase tracking-wider text-gray-400">
            {t('calendar.festivals_heading', 'Events')}
          </div>
          <div className="space-y-2">
            {selFestivals.map((ev, idx) => {
              const meta = getFestivalBadgeMeta(ev);
              const FIcon = meta.Icon;
              const isMasked = Boolean(ev.is_masked_omen);
              const isOccult = Boolean(ev.is_occult) || ev.kind === 'occult';
              const isTwist = !isMasked && (Boolean(ev.twists_id) || ev.conflict_mode === 'twist');
              const schedFlags = getFestivalScheduleFlags(ev);
              const hasExtendedHours = schedFlags.hasExtendedHours;
              const hasVisitorCampus = schedFlags.hasVisitorCampus;
              const hasNoClasses = schedFlags.hasNoClasses;
              const activities = !isMasked && Array.isArray(ev.activities) ? ev.activities : [];
              const hasBounty = Boolean(
                !isMasked &&
                  (ev.has_bounties ||
                    (Array.isArray(ev.bounty_templates) && ev.bounty_templates.length > 0))
              );
              const evTitle = resolveLocalizedFestivalTitle(ev, lang, t);
              const evSummary = resolveLocalizedFestivalSummary(ev, lang, t);
              const extTimeStr =
                schedFlags.extendedUntilMinute !== null
                  ? formatClockTime(schedFlags.extendedUntilMinute, clockFormat)
                  : '';
              const festDomId = isMasked ? `masked-${idx}` : (ev.id || idx);

              return (
                <div
                  key={`dfest-${festDomId}`}
                  data-testid={`calendar-detail-festival-${festDomId}`}
                  className={`rounded-xl border p-3 space-y-2 ${meta.cardClass}`}
                >
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="flex items-center gap-2 min-w-0">
                      <span className={`w-7 h-7 rounded-lg grid place-items-center shrink-0 ${meta.badgeClass}`}>
                        <FIcon size={15} className={meta.colorClass} aria-hidden="true" />
                      </span>
                      <div className="text-sm font-bold text-gray-100 leading-snug">
                        {evTitle}
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className={`px-2 py-0.5 rounded-full text-[11px] font-semibold leading-snug ${meta.pillClass}`}>
                        {isMasked
                          ? t('calendar.badge_uncharted_omen', 'Uncharted Omen')
                          : isOccult
                            ? t('calendar.badge_occult_omen', 'Occult Omen')
                            : meta.category === 'nsfw'
                              ? t('calendar.badge_special_event', 'Velvet Event')
                              : ev.layer === 'high_school'
                                ? t('calendar.badge_school_event', 'School Event')
                                : t('calendar.badge_landmark_festival', 'Landmark Festival')}
                      </span>
                      {isTwist && (
                        <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold leading-snug bg-violet-500/20 text-violet-200 border border-violet-400/40">
                          {t('calendar.badge_occult_twist', 'Occult Convergence')}
                        </span>
                      )}
                      {hasBounty && (
                        <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold leading-snug bg-emerald-500/15 text-emerald-200 border border-emerald-400/35 inline-flex items-center gap-1">
                          <Sparkles size={11} aria-hidden="true" />
                          <span>{t('calendar.badge_festival_exclusive', 'Festival Exclusive')}</span>
                        </span>
                      )}
                    </div>
                  </div>

                  {evSummary && (
                    <p className="text-xs text-gray-200/90 leading-relaxed">
                      {evSummary}
                    </p>
                  )}

                  {(hasNoClasses || hasVisitorCampus || hasExtendedHours) && (
                    <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                      {hasNoClasses && (
                        <span className="px-2 py-0.5 rounded-lg text-[11px] font-medium bg-sky-500/15 text-sky-200 border border-sky-400/35 inline-flex items-center gap-1 leading-snug">
                          <GraduationCap size={12} aria-hidden="true" />
                          <span>{t('calendar.override_no_classes', 'No School Classes')}</span>
                        </span>
                      )}
                      {hasVisitorCampus && (
                        <span className="px-2 py-0.5 rounded-lg text-[11px] font-medium bg-amber-500/15 text-amber-200 border border-amber-400/35 leading-snug">
                          {t('calendar.override_visitor_campus', 'Campus Open to Visitors')}
                        </span>
                      )}
                      {hasExtendedHours && (
                        <span className="px-2 py-0.5 rounded-lg text-[11px] font-medium bg-indigo-500/15 text-indigo-200 border border-indigo-400/35 inline-flex items-center gap-1 leading-snug">
                          <Clock size={12} aria-hidden="true" />
                          <span>
                            {t('calendar.override_open_late', {
                              time: extTimeStr,
                              defaultValue: `Open Until ${extTimeStr}`,
                            })}
                          </span>
                        </span>
                      )}
                    </div>
                  )}

                  {!isMasked && Number(ev.gift_bonus || 0) > 0 && (
                    <div className="text-[11px] text-rose-200 flex items-center gap-1.5 leading-snug">
                      <Gift size={12} className="text-rose-300 shrink-0" aria-hidden="true" />
                      <span>
                        {isSelectedToday
                          ? t(
                              'calendar.festival_gift_hint',
                              'Exchangeable gifts carry deeper seasonal meaning today.'
                            )
                          : t(
                              'calendar.festival_gift_hint_day',
                              'Exchangeable gifts carry deeper seasonal meaning on this day.'
                            )}
                      </span>
                    </div>
                  )}

                  {activities.length > 0 && (
                    <div className="pt-1 border-t border-white/10 space-y-1">
                      <div className="text-[10px] font-bold uppercase tracking-wider text-gray-400">
                        {t('calendar.suggested_activities', 'Suggested Activities')}
                      </div>
                      <ul className="space-y-1 text-xs text-gray-200">
                        {activities.map((act, aIdx) => (
                          <li key={`act-${aIdx}`} className="flex items-start gap-1.5 leading-snug">
                            <span aria-hidden="true" className={`w-1.5 h-1.5 rounded-full mt-1.5 shrink-0 ${meta.dotClass}`} />
                            <span>{act}</span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Selected Day Active Seasonal Windows */}
      {selWindows.length > 0 && (
        <div data-testid="calendar-detail-windows" className="space-y-2">
          <div className="text-[11px] font-bold uppercase tracking-wider text-gray-400">
            {t('calendar.windows_heading', 'Seasonal Activity Windows')}
          </div>
          <div className="space-y-2">
            {selWindows.map((win, idx) => {
              const wMeta = getFestivalBadgeMeta(win);
              const WIcon = wMeta.Icon;
              const winTitle = resolveLocalizedFestivalTitle(win, lang, t);
              const winSummary = resolveLocalizedFestivalSummary(win, lang, t);
              const hasBreak = Boolean(win.schedule_overrides?.suspend_school_classes);
              return (
                <div
                  key={`dwin-${win.id || idx}`}
                  data-testid={`calendar-detail-window-${win.id || idx}`}
                  className={`rounded-xl border px-3 py-2.5 space-y-1.5 ${wMeta.cardClass}`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className={`w-6 h-6 rounded-lg grid place-items-center shrink-0 ${wMeta.badgeClass}`}>
                        <WIcon size={13} className={wMeta.colorClass} aria-hidden="true" />
                      </span>
                      <span className="text-xs font-bold text-gray-100 leading-snug">{winTitle}</span>
                    </div>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className={`px-2 py-0.5 rounded-full text-[10px] font-semibold leading-snug ${wMeta.pillClass}`}>
                        {t('calendar.badge_seasonal_window', 'Seasonal Window')}
                      </span>
                      {hasBreak && (
                        <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-sky-500/15 text-sky-200 border border-sky-400/35 leading-snug">
                          {t('calendar.override_no_classes', 'No School Classes')}
                        </span>
                      )}
                    </div>
                  </div>
                  {winSummary && (
                    <p className="text-xs text-gray-300 leading-relaxed">{winSummary}</p>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Selected Day NPC Birthdays */}
      {selBirthdays.length > 0 && (
        <div
          data-testid="calendar-detail-birthdays"
          className="rounded-xl border border-pink-400/35 bg-pink-500/10 p-3 space-y-2"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <span className="w-6 h-6 rounded-lg grid place-items-center bg-pink-500/20 border border-pink-400/40">
                <Cake size={14} className="text-pink-300" aria-hidden="true" />
              </span>
              <span className="text-xs font-bold uppercase tracking-wider text-pink-200">
                {isSelectedToday
                  ? t('calendar.birthdays_heading', "Today's Birthdays")
                  : t('calendar.birthdays_heading_day', 'Birthdays')}
              </span>
            </div>
            <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-pink-500/20 text-pink-200 border border-pink-400/35">
              {selBirthdays.length}
            </span>
          </div>
          <ul className="space-y-1 text-xs text-pink-100">
            {selBirthdays.map((b, idx) => (
              <li key={`bday-${b.npc_key || b.name || idx}`} className="flex flex-wrap items-center gap-2">
                <span aria-hidden="true" className="w-1.5 h-1.5 rounded-full bg-pink-400 shrink-0" />
                <span className="font-semibold">{b.name || b.npc_key}</span>
                {b.role && <span className="text-[11px] text-pink-200/75">({b.role})</span>}
              </li>
            ))}
          </ul>
          <p className="text-[11px] text-pink-200/85 leading-snug flex items-center gap-1.5">
            <Gift size={12} className="text-pink-300 shrink-0" aria-hidden="true" />
            <span>
              {isSelectedToday
                ? t(
                    'calendar.birthday_gift_hint',
                    'Warm wishes or a thoughtful gift will be especially remembered today.'
                  )
                : t(
                    'calendar.birthday_gift_hint_day',
                    'Warm wishes or a thoughtful gift will be especially remembered on this day.'
                  )}
            </span>
          </p>
        </div>
      )}
      {/* Past Festival Memories / Scrapbook Stamps */}
      {selMemories.length > 0 && (
        <div
          data-testid="calendar-detail-memories"
          className="rounded-xl border border-amber-400/35 bg-amber-950/25 p-3 space-y-2"
        >
          <div className="flex items-center gap-2">
            <span className="w-6 h-6 rounded-lg grid place-items-center bg-amber-500/20 border border-amber-400/40 shrink-0">
              <BookOpen size={13} className="text-amber-300" aria-hidden="true" />
            </span>
            <span className="text-xs font-bold uppercase tracking-wider text-amber-200">
              {t('calendar.memories_heading', 'Festival Scrapbook')}
            </span>
          </div>
          <div className="space-y-2">
            {selMemories.map((mem, idx) => {
              const stamp = formatFestivalMemoryStamp(mem, lang, t);
              if (!stamp) return null;
              return (
                <div
                  key={`mem-${stamp.year}-${stamp.festivalId || idx}`}
                  data-testid={`calendar-memory-stamp-${stamp.festivalId || idx}`}
                  className="rounded-lg border border-amber-400/25 bg-black/25 px-3 py-2 space-y-1"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                    <span className="font-bold text-amber-100 leading-snug">
                      <span aria-hidden="true" className="mr-1.5">{stamp.emoji}</span>
                      {stamp.title}
                    </span>
                    <span className="text-[10px] font-mono text-amber-200/80 tabular-nums">
                      {t('calendar.year_label', { year: stamp.year, defaultValue: `Year ${stamp.year}` })}
                    </span>
                  </div>
                  <p className="text-xs text-gray-200 leading-snug">{stamp.companionsLine}</p>
                  {stamp.bountiesLine && (
                    <div className="inline-flex items-center gap-1.5 text-[11px] font-semibold text-emerald-200 leading-snug">
                      <Trophy size={11} className="text-emerald-300 shrink-0" aria-hidden="true" />
                      <span>{stamp.bountiesLine}</span>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Personal Calendar Pins */}
      <CalendarDayPinsSection
        selectedDay={selectedDay}
        selPins={selPins}
        totalUserPinsCount={totalUserPinsCount}
        canEditPins={canEditPins}
        onCreatePin={onCreatePin}
        onUpdatePin={onUpdatePin}
        onDeletePin={onDeletePin}
        t={t}
      />
    </section>
  );
};

export default CalendarDayDetailPanel;

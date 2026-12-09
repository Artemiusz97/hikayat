import { Cake, Clock, Gift, GraduationCap, Moon, Skull, Sparkles, Store, Tag } from 'lucide-react';
import { formatClockTime } from '../../utils/timeFormat';
import {
  formatForecastTempRange,
  formatWeatherLabel,
  formatWeatherTemp,
  formatSeasonDate,
  getCalendarWeekdayLabel,
  getFestivalBadgeMeta,
  getFestivalScheduleFlags,
  getSeasonMeta,
  getWeatherIconMeta,
  resolveLocalizedFestivalSummary,
  resolveLocalizedFestivalTitle,
} from '../../utils/calendarFormat';

const CalendarDayDetailPanel = ({
  selectedDay,
  selWeather = null,
  selCommitments = [],
  selEvents = [],
  selFestivals = [],
  selWindows = [],
  selBirthdays = [],
  activeConditions = null,
  isStasis = false,
  hasOccultLayer = false,
  activeApexContract = null,
  festivalDiscountPct = 0,
  clockFormat = '24h',
  loading = false,
  lang = 'en',
  t,
}) => {
  const selWeatherMeta = selWeather ? getWeatherIconMeta(selWeather) : null;
  const SelWeatherIcon = selWeatherMeta?.Icon || null;
  const selSeasonMeta = getSeasonMeta(selectedDay?.season);
  const SelSeasonIcon = selSeasonMeta.Icon;
  const isSelectedToday = Boolean(selectedDay?.is_today);

  // Strict Phase 2 spoiler safety: never inspect masked omens (`is_masked_omen === true`) for seasonal hints.
  const visibleFestivals = (Array.isArray(selFestivals) ? selFestivals : []).filter(
    (ev) => ev && typeof ev === 'object' && !ev.is_masked_omen
  );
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
          {selectedDay?.is_today && (
            <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-fantasy-accent/20 text-fantasy-accent border border-fantasy-accent/45">
              {t('calendar.today_badge', 'Today')}
            </span>
          )}
        </div>

        {loading && (
          <span className="text-[11px] text-gray-400">
            {t('calendar.syncing', 'Syncing almanac...')}
          </span>
        )}
      </div>

      {/* Phase 3 Seasonal Highlights (Spoiler-Safe: Never Exposed for Masked Omens) */}
      {hasSeasonalHighlights && (
        <div className="space-y-1.5">
          <div className="text-[11px] font-bold uppercase tracking-wider text-gray-400">
            {t('calendar.seasonal_highlights_heading', 'Seasonal Highlights')}
          </div>
          <div
            data-testid="calendar-detail-seasonal-highlights"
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
        </div>
      )}

      {/* Selected Day Landmark Festivals & Occult Convergences */}
      {selFestivals.length > 0 && (
        <div data-testid="calendar-detail-festivals" className="space-y-2">
          <div className="text-[11px] font-bold uppercase tracking-wider text-gray-400">
            {t('calendar.festivals_heading', 'Festivals & Occult Omens')}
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

      {/* Existing Forecast + Scheduled Commitments & World Events Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        <div className="rounded-xl border border-fantasy-border/30 bg-black/25 p-3 space-y-1.5">
          <div className="text-[11px] font-bold uppercase tracking-wider text-gray-400">
            {t('calendar.weather_forecast_badge', 'Forecast')}
          </div>
          {selWeather && SelWeatherIcon ? (
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className={`w-7 h-7 rounded-lg grid place-items-center ${selWeatherMeta.badgeClass}`}>
                  <SelWeatherIcon size={15} className={selWeatherMeta.colorClass} aria-hidden="true" />
                </span>
                <span className="text-sm font-semibold text-gray-100">
                  {formatWeatherLabel(selWeather, t)}
                </span>
              </div>
              <span className="text-xs font-semibold text-gray-300 tabular-nums">
                {selWeather.temp_min_c != null || selWeather.temp_max_c != null || selWeather.feel_min
                  ? formatForecastTempRange(selWeather, t)
                  : formatWeatherTemp(selWeather, t)}
              </span>
            </div>
          ) : (
            <p className="text-xs text-gray-400">
              {t('calendar.no_weather_far_day', 'Atmospheric outlook extends 7 days ahead from the current date.')}
            </p>
          )}
        </div>

        <div className="rounded-xl border border-fantasy-border/30 bg-black/25 p-3 space-y-2">
          <div className="text-[11px] font-bold uppercase tracking-wider text-gray-400">
            {t('calendar.commitments_heading', 'Scheduled Commitments')}
          </div>
          {selCommitments.length === 0 && selEvents.length === 0 ? (
            <p className="text-xs text-gray-400">
              {t('calendar.no_commitments', 'No scheduled commitments on this day.')}
            </p>
          ) : (
            <ul className="space-y-1.5 text-xs">
              {selCommitments.map((cm, idx) => (
                <li key={`cm-${cm.id || cm.commitment_key || idx}`} className="flex items-start gap-2 text-amber-200">
                  <span aria-hidden="true" className="w-1.5 h-1.5 rounded-full bg-amber-400 mt-1.5 shrink-0" />
                  <span>
                    {cm.title || cm.target_entity || cm.commitment_key}
                    {cm.target_location ? ` · ${cm.target_location}` : ''}
                  </span>
                </li>
              ))}
              {selEvents.map((ev, idx) => (
                <li key={`ev-${ev.event_key || idx}`} className="flex items-start gap-2 text-violet-200">
                  <span aria-hidden="true" className="w-1.5 h-1.5 rounded-full bg-violet-400 mt-1.5 shrink-0" />
                  <span>
                    {ev.title || ev.event_key}
                    {ev.location_name ? ` · ${ev.location_name}` : ''}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </section>
  );
};

export default CalendarDayDetailPanel;

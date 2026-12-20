import { useCallback, useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  Award,
  BookOpen,
  Calendar,
  ChevronDown,
  ChevronRight,
  Clock,
  GraduationCap,
  MapPin,
  Minus,
  RefreshCw,
  ShieldAlert,
  Sparkles,
  Trophy,
  UserCheck,
} from 'lucide-react';
import { apiCall } from '../../../api/client';

const TERM_SEASONS = [
  { term: 1, key: 'autumn', defaultLabel: 'Autumn' },
  { term: 2, key: 'winter', defaultLabel: 'Winter' },
  { term: 3, key: 'spring', defaultLabel: 'Spring' },
  { term: 4, key: 'summer', defaultLabel: 'Summer' },
];

const SCORE_TO_LETTER = (score) => {
  const num = Number(score);
  if (!Number.isFinite(num)) return '—';
  if (num >= 95) return 'S';
  if (num >= 85) return 'A';
  if (num >= 75) return 'B';
  if (num >= 60) return 'C';
  if (num >= 50) return 'D';
  return 'F';
};

const getGradeToneClass = (letter) => {
  const l = String(letter || '').trim().toUpperCase();
  if (l === 'S' || l === 'A') return 'text-emerald-300 border-emerald-400/45 bg-emerald-500/15';
  if (l === 'B') return 'text-cyan-300 border-cyan-400/45 bg-cyan-500/15';
  if (l === 'C') return 'text-amber-300 border-amber-400/45 bg-amber-500/15';
  if (l === 'D' || l === 'F') return 'text-rose-300 border-rose-400/45 bg-rose-500/15';
  return 'text-gray-300 border-white/15 bg-white/5';
};

const getSlotStatusMeta = (status, t) => {
  const st = String(status || 'pending').trim().toLowerCase();
  if (st === 'attended_extra') {
    return {
      label: t('academics.slot_extra', 'Extra Effort'),
      cls: 'text-emerald-200 bg-emerald-500/20 border-emerald-400/45',
    };
  }
  if (st === 'attended_regular') {
    return {
      label: t('academics.slot_attended', 'Attended'),
      cls: 'text-cyan-200 bg-cyan-500/20 border-cyan-400/45',
    };
  }
  if (st === 'attended_daydream') {
    return {
      label: t('academics.slot_daydream', 'Daydreamed'),
      cls: 'text-amber-200 bg-amber-500/15 border-amber-400/40',
    };
  }
  if (st === 'excused') {
    return {
      label: t('academics.slot_excused', 'Excused'),
      cls: 'text-indigo-200 bg-indigo-500/20 border-indigo-400/45',
    };
  }
  if (st === 'skipped') {
    return {
      label: t('academics.slot_skipped', 'Skipped'),
      cls: 'text-rose-200 bg-rose-500/20 border-rose-400/45',
    };
  }
  if (st === 'waived') {
    return {
      label: t('academics.slot_waived', 'Waived'),
      cls: 'text-gray-300 bg-white/10 border-white/20',
    };
  }
  return {
    label: t('academics.slot_pending', 'Pending'),
    cls: 'text-amber-100 bg-amber-500/15 border-amber-400/35',
  };
};

const AcademicsTab = ({
  sessionId = null,
  userId = null,
  session = null,
  initialData = null,
}) => {
  const { t } = useTranslation();
  const effSessionId = sessionId ?? session?.id ?? null;
  const effUserId = userId ?? session?.user_id ?? null;

  const [fetchedData, setFetchedData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [pastYearsExpanded, setPastYearsExpanded] = useState(false);

  const loadAcademics = useCallback(
    async (signal) => {
      if (!effSessionId) return;
      setLoading(true);
      setError(null);
      try {
        const qs = effUserId ? `?user_id=${encodeURIComponent(effUserId)}` : '';
        const res = await apiCall(`/api/adventure/academics/${effSessionId}${qs}`, {
          signal,
        });
        if (!signal?.aborted) {
          setFetchedData(res || null);
        }
      } catch (err) {
        if (err?.isUserAbort || err?.name === 'AbortError') return;
        if (!signal?.aborted) {
          setError(err?.message || t('academics.load_error', 'Could not load academics dossier.'));
        }
      } finally {
        if (!signal?.aborted) {
          setLoading(false);
        }
      }
    },
    [effSessionId, effUserId, t]
  );

  useEffect(() => {
    if (initialData !== null) return undefined;
    if (!effSessionId) return undefined;
    const controller = new AbortController();
    void loadAcademics(controller.signal);
    return () => controller.abort();
  }, [initialData, effSessionId, loadAcademics]);

  const data = initialData !== null ? initialData : fetchedData;
  const hud = session?.academics_hud || null;

  const leaderboard = useMemo(() => {
    const raw = Array.isArray(data?.leaderboard) ? data.leaderboard : [];
    return raw.map((row, idx) => {
      const rank = Number(row.current_rank ?? row.rank ?? idx + 1);
      const prevRank = Number(row.prev_rank ?? 0);
      const delta =
        row.delta !== undefined && row.delta !== null
          ? Number(row.delta)
          : prevRank > 0 && rank > 0
            ? prevRank - rank
            : 0;
      const score = Number(row.current_score ?? row.score ?? 0);
      const letter = String(row.grade_letter ?? row.letter ?? SCORE_TO_LETTER(score));
      return {
        ...row,
        _rank: rank,
        _prevRank: prevRank,
        _delta: Number.isFinite(delta) ? delta : 0,
        _score: Number.isFinite(score) ? score : 0,
        _letter: letter,
        _isSuspended: String(row.status || '').trim().toLowerCase() === 'suspended',
      };
    });
  }, [data?.leaderboard]);

  if (loading && !data) {
    return (
      <div className="py-8 text-center text-xs text-gray-400">
        {t('academics.loading', 'Loading academic records...')}
      </div>
    );
  }

  if (error && !data) {
    return (
      <div className="rounded-xl border border-rose-500/35 bg-rose-950/25 p-3.5 text-xs text-rose-200 space-y-2">
        <div className="flex items-center gap-2">
          <AlertTriangle size={14} className="text-rose-400 shrink-0" aria-hidden="true" />
          <span>{error}</span>
        </div>
        {effSessionId && (
          <button
            type="button"
            onClick={() => void loadAcademics()}
            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-rose-500/20 hover:bg-rose-500/30 border border-rose-400/45 text-rose-100 font-semibold text-[11px] transition-colors"
          >
            <RefreshCw size={11} aria-hidden="true" />
            <span>{t('common.retry', 'Retry')}</span>
          </button>
        )}
      </div>
    );
  }

  if (!data) {
    return (
      <div className="py-8 text-center text-xs text-gray-400">
        {t('academics.unavailable', 'Academic records are unavailable for this session.')}
      </div>
    );
  }

  const today = data.today || {};
  const study = data.study || {};
  const attendanceStats = data.attendance_stats || {};
  const termScores = data.term_scores && typeof data.term_scores === 'object' ? data.term_scores : {};
  const pastYears = Array.isArray(data.past_years) ? data.past_years : [];
  const scars = Array.isArray(data.scars) ? data.scars : [];
  const activeArc = data.active_arc && typeof data.active_arc === 'object' ? data.active_arc : null;

  const schoolYearNumber = Number(data.school_year_number ?? hud?.school_year_number ?? 1);
  const currentTerm = Number(data.current_term ?? today.term ?? hud?.term ?? 1);
  const daysUntilExam = Number(today.days_until_exam ?? hud?.days_until_exam ?? 0);
  const isExamDay = Boolean(today.is_exam_day ?? hud?.is_exam_day);
  const permanentBreak = Boolean(today.permanent_school_break ?? hud?.permanent_school_break);

  const playerEntry = leaderboard.find((r) => r.is_player) || null;
  const playerScore = Number(
    today.player_score ?? hud?.player_score ?? playerEntry?._score ?? 0
  );
  const playerLetter = String(
    today.player_letter ?? hud?.player_letter ?? playerEntry?._letter ?? SCORE_TO_LETTER(playerScore)
  );
  const playerRank = Number(today.player_rank ?? hud?.player_rank ?? playerEntry?._rank ?? 0);
  const totalStudents = Number(
    today.total_students ?? hud?.total_students ?? leaderboard.length ?? 0
  );

  const studiedToday = Boolean(study.studied_today ?? today.studied_today ?? hud?.studied_today);
  const excusedPassesLeft = Number(
    study.excused_passes_left ?? today.excused_passes_left ?? hud?.excused_passes_left ?? 0
  );
  const excusedPassesUsed = Number(study.excused_passes_used_term ?? 0);
  const showExcusedPasses =
    excusedPassesLeft > 0 ||
    excusedPassesUsed > 0 ||
    String(session?.scenario || '').toLowerCase().includes('anomalous');

  const rawTimetable = Array.isArray(today.timetable) ? today.timetable : [];
  const timetableSlots = [1, 2].map((slotNum) => {
    const matched = rawTimetable.find((item) => Number(item?.session_slot) === slotNum) || null;
    const status =
      slotNum === 1
        ? today.session1_status || hud?.session1_status || 'pending'
        : today.session2_status || hud?.session2_status || 'pending';
    return {
      session_slot: slotNum,
      time: slotNum === 1 ? '08:00' : '13:00',
      slotLabel:
        slotNum === 1
          ? t('academics.morning_slot', 'Morning Class')
          : t('academics.afternoon_slot', 'Afternoon Class'),
      subject: matched?.subject || (isExamDay ? t('academics.exam_paper_n', { number: slotNum, defaultValue: `Paper ${slotNum}` }) : null),
      teacher_name: matched?.teacher_name || '',
      room_name: matched?.room_name || '',
      status,
    };
  });

  const attLate = Number(attendanceStats.late ?? 0);
  const attOnTime = Number(
    attendanceStats.on_time ??
      Math.max(
        0,
        Number(attendanceStats.attend_extra ?? 0) +
          Number(attendanceStats.attend_regular ?? 0) +
          Number(attendanceStats.attend_daydream ?? 0) -
          attLate
      )
  );
  const attSkipped = Number(
    attendanceStats.skipped_total ??
      Number(attendanceStats.skipped ?? 0) + Number(attendanceStats.skipped_crackdown ?? 0)
  );
  const attExcused = Number(attendanceStats.excused ?? 0);
  const hasAttStats =
    attOnTime +
      attLate +
      attSkipped +
      attExcused +
      Number(attendanceStats.attend_extra ?? 0) +
      Number(attendanceStats.attend_regular ?? 0) +
      Number(attendanceStats.attend_daydream ?? 0) +
      Number(attendanceStats.skipped_crackdown ?? 0) >
    0;

  return (
    <div className="space-y-3.5 text-xs text-gray-200 min-w-0">
      {/* Standing Summary Card */}
      <section
        data-testid="academics-standing-card"
        className="rounded-xl border border-cyan-500/35 bg-cyan-950/20 p-3 space-y-2.5"
      >
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="space-y-0.5 min-w-0">
            <div className="flex flex-wrap items-center gap-1.5">
              <GraduationCap size={15} className="text-cyan-300 shrink-0" aria-hidden="true" />
              <span className="font-rpg font-bold text-sm text-gray-50 leading-snug">
                {t('academics.year_n', { year: schoolYearNumber, defaultValue: `Year ${schoolYearNumber}` })}
              </span>
              <span className="px-1.5 py-0.5 rounded bg-cyan-500/20 border border-cyan-400/40 text-[10.5px] font-semibold text-cyan-200 leading-snug">
                {t('academics.term_n', { term: currentTerm, defaultValue: `Term ${currentTerm}` })}
              </span>
              {today.season && (
                <span className="text-[11px] text-gray-300 capitalize leading-snug">
                  {t(`calendar.season_${String(today.season).toLowerCase()}`, String(today.season))}
                </span>
              )}
            </div>
            <div className="flex flex-wrap items-center gap-2 text-[11px] text-gray-300">
              <span className="inline-flex items-center gap-1">
                <Calendar size={11} className="text-cyan-300 shrink-0" aria-hidden="true" />
                {permanentBreak ? (
                  <span>{t('academics.school_break', 'School Break')}</span>
                ) : isExamDay ? (
                  <span className="font-semibold text-amber-300">
                    {t('academics.exam_day_now', 'Exam Day')}
                  </span>
                ) : (
                  <span className="tabular-nums">
                    {t('academics.days_to_exam', {
                      days: daysUntilExam,
                      defaultValue: `Exam in ${daysUntilExam}d`,
                    })}
                  </span>
                )}
              </span>
              {playerRank > 0 && totalStudents > 0 && (
                <span className="inline-flex items-center gap-1 font-mono text-amber-200 tabular-nums">
                  <Trophy size={11} className="text-amber-300 shrink-0" aria-hidden="true" />
                  <span>
                    #{playerRank}/{totalStudents}
                  </span>
                </span>
              )}
            </div>
          </div>

          <div className="flex items-center gap-1.5 shrink-0">
            <div
              className={`px-2.5 py-1 rounded-lg border text-center leading-tight ${getGradeToneClass(playerLetter)}`}
            >
              <div className="text-sm font-bold tabular-nums">{playerLetter}</div>
              <div className="text-[10px] opacity-90 tabular-nums">
                {Number.isFinite(playerScore) ? playerScore.toFixed(1) : '0.0'}
              </div>
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
          <span
            className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full border text-[10.5px] font-medium leading-snug ${
              studiedToday
                ? 'bg-emerald-500/15 border-emerald-400/40 text-emerald-200'
                : 'bg-white/5 border-white/15 text-gray-300'
            }`}
          >
            <BookOpen size={11} className="shrink-0" aria-hidden="true" />
            <span>
              {studiedToday
                ? t('academics.studied_today', 'Studied Today')
                : t('academics.not_studied_today', 'Not Studied Today')}
            </span>
          </span>

          {showExcusedPasses && (
            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full border border-indigo-400/40 bg-indigo-500/15 text-indigo-200 text-[10.5px] font-medium leading-snug tabular-nums">
              <UserCheck size={11} className="shrink-0" aria-hidden="true" />
              <span>
                {t('academics.excused_passes', {
                  count: excusedPassesLeft,
                  defaultValue: `Excused Passes: ${excusedPassesLeft}`,
                })}
              </span>
            </span>
          )}
        </div>

        {hasAttStats && (
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-1.5 pt-1 border-t border-white/10 text-[10.5px] text-gray-300 tabular-nums">
            <div className="flex items-center justify-between gap-1 px-2 py-1 rounded bg-black/25">
              <span>{t('academics.att_on_time', 'On Time')}</span>
              <span className="font-semibold text-emerald-300">{attOnTime}</span>
            </div>
            <div className="flex items-center justify-between gap-1 px-2 py-1 rounded bg-black/25">
              <span>{t('academics.att_late', 'Late')}</span>
              <span className="font-semibold text-amber-300">{attLate}</span>
            </div>
            <div className="flex items-center justify-between gap-1 px-2 py-1 rounded bg-black/25">
              <span>{t('academics.att_excused', 'Excused')}</span>
              <span className="font-semibold text-indigo-300">{attExcused}</span>
            </div>
            <div className="flex items-center justify-between gap-1 px-2 py-1 rounded bg-black/25">
              <span>{t('academics.att_skipped', 'Skipped')}</span>
              <span className="font-semibold text-rose-300">{attSkipped}</span>
            </div>
          </div>
        )}
      </section>

      {/* Today's Timetable Strip */}
      <section data-testid="academics-timetable-strip" className="space-y-1.5">
        <div className="flex flex-wrap items-center justify-between gap-1.5">
          <h3 className="text-[11px] font-bold uppercase tracking-wider text-gray-400">
            {t('academics.timetable_heading', "Today's Timetable")}
          </h3>
          {isExamDay && (
            <span className="px-1.5 py-0.5 rounded bg-amber-500/20 border border-amber-400/45 text-[10px] font-bold uppercase text-amber-200">
              {t('academics.exam_schedule_badge', 'Exam Schedule')}
            </span>
          )}
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
          {timetableSlots.map((slot) => {
            const stMeta = getSlotStatusMeta(slot.status, t);
            return (
              <div
                key={slot.session_slot}
                className="rounded-xl border border-fantasy-border/35 bg-gray-500/[0.07] p-2.5 space-y-1"
              >
                <div className="flex flex-wrap items-center justify-between gap-1.5">
                  <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-gray-300 tabular-nums">
                    <Clock size={11} className="text-fantasy-accent shrink-0" aria-hidden="true" />
                    <span>{slot.time}</span>
                    <span className="text-gray-400 font-normal">· {slot.slotLabel}</span>
                  </span>
                  <span
                    className={`px-1.5 py-0.5 rounded-full border text-[10px] font-semibold leading-snug ${stMeta.cls}`}
                  >
                    {stMeta.label}
                  </span>
                </div>
                {slot.subject && (
                  <div className="font-semibold text-gray-100 leading-snug break-words">
                    {slot.subject}
                  </div>
                )}
                {(slot.teacher_name || slot.room_name) && (
                  <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[10.5px] text-gray-400 leading-snug">
                    {slot.teacher_name && <span>{slot.teacher_name}</span>}
                    {slot.room_name && (
                      <span className="inline-flex items-center gap-0.5">
                        <MapPin size={10} className="shrink-0" aria-hidden="true" />
                        <span>{slot.room_name}</span>
                      </span>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </section>

      {/* 4-Term Breakdown */}
      <section data-testid="academics-terms-breakdown" className="space-y-1.5">
        <h3 className="text-[11px] font-bold uppercase tracking-wider text-gray-400">
          {t('academics.terms_heading', 'Academic Terms')}
        </h3>
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-1.5">
          {TERM_SEASONS.map((tm) => {
            const bucket = termScores[String(tm.term)] ?? termScores[tm.term] ?? null;
            const rawScore =
              bucket && typeof bucket === 'object'
                ? bucket.final_term_score ?? bucket.score ?? null
                : null;
            const hasScore = rawScore !== null && rawScore !== undefined && Number.isFinite(Number(rawScore));
            const scoreVal = hasScore ? Number(rawScore) : null;
            const letter =
              bucket && typeof bucket === 'object' && (bucket.letter || bucket.grade_letter)
                ? String(bucket.letter || bucket.grade_letter)
                : hasScore
                  ? SCORE_TO_LETTER(scoreVal)
                  : '—';
            const isCurrent = tm.term === currentTerm;

            return (
              <div
                key={tm.term}
                className={`rounded-xl border p-2 space-y-0.5 ${
                  isCurrent
                    ? 'border-cyan-400/50 bg-cyan-950/25'
                    : 'border-fantasy-border/30 bg-gray-500/[0.06]'
                }`}
              >
                <div className="flex items-center justify-between gap-1 text-[10.5px]">
                  <span className={isCurrent ? 'font-bold text-cyan-200' : 'text-gray-300 font-medium'}>
                    {t('academics.term_short', { term: tm.term, defaultValue: `T${tm.term}` })} ·{' '}
                    {t(`calendar.season_${tm.key}`, tm.defaultLabel)}
                  </span>
                </div>
                <div className="flex items-baseline justify-between gap-1 pt-0.5">
                  <span className="text-sm font-bold text-gray-100 tabular-nums">{letter}</span>
                  <span className="text-[10.5px] text-gray-400 tabular-nums">
                    {hasScore ? scoreVal.toFixed(1) : '—'}
                  </span>
                </div>
              </div>
            );
          })}
        </div>
      </section>

      {/* Active Semester Arc & Campus Scars */}
      {(activeArc || scars.length > 0) && (
        <section data-testid="academics-arc-scars" className="space-y-2">
          {activeArc && (
            <div className="rounded-xl border border-amber-400/35 bg-amber-950/20 p-2.5 space-y-1">
              <div className="flex flex-wrap items-center justify-between gap-1.5">
                <span className="inline-flex items-center gap-1 text-[10.5px] font-bold uppercase tracking-wider text-amber-300">
                  <Sparkles size={11} className="shrink-0" aria-hidden="true" />
                  <span>{t('academics.active_arc', 'Active Semester Arc')}</span>
                </span>
                {activeArc.term != null && (
                  <span className="text-[10px] px-1.5 py-0.5 rounded bg-amber-500/20 border border-amber-400/40 text-amber-200 font-mono">
                    {t('academics.term_n', { term: activeArc.term, defaultValue: `Term ${activeArc.term}` })}
                  </span>
                )}
              </div>
              <div className="font-semibold text-gray-100 leading-snug break-words">
                {activeArc.title}
              </div>
              {activeArc.description && (
                <p className="text-[11px] text-gray-300 leading-snug">{activeArc.description}</p>
              )}
            </div>
          )}

          {scars.length > 0 && (
            <div className="space-y-1.5">
              <h3 className="text-[11px] font-bold uppercase tracking-wider text-rose-300/90">
                {t('academics.campus_scars', 'Campus Scars')}
              </h3>
              <div className="space-y-1.5">
                {scars.map((scar, idx) => (
                  <div
                    key={scar.scar_key || scar.event_key || idx}
                    className="rounded-xl border border-rose-500/35 bg-rose-950/20 p-2.5 space-y-0.5"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-1.5">
                      <span className="inline-flex items-center gap-1 font-semibold text-rose-200 leading-snug">
                        <ShieldAlert size={12} className="text-rose-400 shrink-0" aria-hidden="true" />
                        <span>{scar.title || scar.scar_key}</span>
                      </span>
                      {scar.status && (
                        <span className="text-[10px] uppercase font-semibold px-1.5 py-0.5 rounded bg-rose-500/20 border border-rose-400/40 text-rose-200">
                          {String(scar.status).toLowerCase() === 'active'
                            ? t('academics.scar_status_active', 'Active')
                            : scar.status}
                        </span>
                      )}
                    </div>
                    {scar.description && (
                      <p className="text-[11px] text-gray-300 leading-snug">{scar.description}</p>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}
        </section>
      )}

      {/* Collapsible Past Years Transcripts */}
      {pastYears.length > 0 && (
        <section
          data-testid="academics-past-years"
          className="rounded-xl border border-fantasy-border/35 bg-gray-500/[0.06] overflow-hidden"
        >
          <button
            type="button"
            onClick={() => setPastYearsExpanded((prev) => !prev)}
            aria-expanded={pastYearsExpanded}
            className="w-full px-3 py-2 flex items-center justify-between gap-2 text-left hover:bg-white/[0.04] transition-colors cursor-pointer"
          >
            <span className="inline-flex items-center gap-1.5 font-semibold text-gray-200 leading-snug">
              <Award size={13} className="text-amber-300 shrink-0" aria-hidden="true" />
              <span>{t('academics.past_years', 'Past Years Transcripts')}</span>
              <span className="px-1.5 py-0.5 rounded-full bg-white/10 text-[10px] text-gray-300 tabular-nums">
                {pastYears.length}
              </span>
            </span>
            {pastYearsExpanded ? (
              <ChevronDown size={14} className="text-gray-400 shrink-0" aria-hidden="true" />
            ) : (
              <ChevronRight size={14} className="text-gray-400 shrink-0" aria-hidden="true" />
            )}
          </button>

          {pastYearsExpanded && (
            <div className="px-3 pb-2.5 pt-1 border-t border-white/10 space-y-1.5">
              {pastYears.map((py, idx) => {
                const yr = py.school_year_number ?? py.year ?? idx + 1;
                const score = py.final_grade_score;
                const numScore = score != null ? Number(score) : NaN;
                const hasNumScore = Number.isFinite(numScore);
                const letter = py.final_grade_letter || (hasNumScore ? SCORE_TO_LETTER(numScore) : '—');
                return (
                  <div
                    key={`past-year-${yr}-${idx}`}
                    className="flex flex-wrap items-center justify-between gap-2 py-1 border-b border-white/[0.06] last:border-b-0 text-[11px]"
                  >
                    <span className="font-semibold text-gray-200">
                      {t('academics.year_n', { year: yr, defaultValue: `Year ${yr}` })}
                    </span>
                    <div className="flex flex-wrap items-center gap-2 tabular-nums">
                      <span
                        className={`px-1.5 py-0.5 rounded border text-[10px] font-bold ${getGradeToneClass(letter)}`}
                      >
                        {letter}
                      </span>
                      {hasNumScore && (
                        <span className="text-gray-200 font-medium">{numScore.toFixed(1)}</span>
                      )}
                      {py.final_rank != null && (
                        <span className="text-amber-300 font-mono">#{py.final_rank}</span>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </section>
      )}

      {/* Homeroom Leaderboard (All 17+ Students) */}
      <section data-testid="academics-leaderboard" className="space-y-1.5">
        <div className="flex flex-wrap items-center justify-between gap-1.5">
          <h3 className="text-[11px] font-bold uppercase tracking-wider text-gray-400">
            {t('academics.leaderboard_heading', 'Homeroom Leaderboard')}
          </h3>
          <span className="text-[10.5px] text-gray-400 tabular-nums">
            {t('academics.student_count', {
              count: leaderboard.length,
              defaultValue: `${leaderboard.length} students`,
            })}
          </span>
        </div>

        <ul className="space-y-1">
          {leaderboard.map((row, idx) => {
            const isPlayer = Boolean(row.is_player);
            const displayLow = String(row.display_name || '').trim().toLowerCase();
            const showSeparateYouBadge =
              isPlayer && displayLow !== 'you' && displayLow !== String(t('academics.you', 'You')).trim().toLowerCase();

            return (
              <li
                key={row.actor_key || `${row.display_name}-${idx}`}
                data-testid="academics-leaderboard-row"
                className={`rounded-xl border px-2.5 py-1.5 transition-colors ${
                  isPlayer
                    ? 'border-cyan-400/55 bg-cyan-500/15'
                    : row._isSuspended
                      ? 'border-rose-500/30 bg-rose-950/15 opacity-85'
                      : 'border-fantasy-border/25 bg-gray-500/[0.05]'
                }`}
              >
                <div
                  data-testid={isPlayer ? 'academics-leaderboard-player' : undefined}
                  className="flex flex-wrap items-center justify-between gap-x-2 gap-y-1"
                >
                  <div className="flex flex-wrap items-center gap-1.5 min-w-0">
                    <span className="font-mono text-[11px] font-bold text-gray-300 tabular-nums min-w-[1.6rem]">
                      #{row._rank}
                    </span>

                    {row._delta > 0 ? (
                      <span
                        className="inline-flex items-center text-[10px] font-semibold text-emerald-300 tabular-nums"
                        aria-label={t('academics.rank_up', 'Rank up')}
                      >
                        <ArrowUp size={11} aria-hidden="true" />
                        <span>{row._delta}</span>
                      </span>
                    ) : row._delta < 0 ? (
                      <span
                        className="inline-flex items-center text-[10px] font-semibold text-rose-300 tabular-nums"
                        aria-label={t('academics.rank_down', 'Rank down')}
                      >
                        <ArrowDown size={11} aria-hidden="true" />
                        <span>{Math.abs(row._delta)}</span>
                      </span>
                    ) : (
                      <span
                        className="inline-flex items-center text-[10px] text-gray-500"
                        aria-label={t('academics.rank_steady', 'Rank unchanged')}
                      >
                        <Minus size={10} aria-hidden="true" />
                      </span>
                    )}

                    <span
                      className={`font-medium leading-snug break-words ${
                        isPlayer ? 'text-cyan-100 font-semibold' : 'text-gray-100'
                      }`}
                    >
                      {row.display_name || (isPlayer ? t('academics.you', 'You') : t('academics.student_fallback', 'Student'))}
                    </span>

                    {showSeparateYouBadge && (
                      <span className="px-1.5 py-0.5 rounded bg-cyan-500/25 border border-cyan-400/50 text-[10px] font-bold text-cyan-100 leading-snug">
                        {t('academics.you', 'You')}
                      </span>
                    )}

                    {row.role_label && (
                      <span className="px-1.5 py-0.5 rounded bg-white/10 text-[10px] text-gray-300 leading-snug">
                        {row.role_label}
                      </span>
                    )}

                    {row.club_name && (
                      <span className="px-1.5 py-0.5 rounded bg-purple-500/15 border border-purple-400/30 text-[10px] text-purple-200 leading-snug">
                        {row.club_name}
                      </span>
                    )}

                    {row._isSuspended && (
                      <span className="px-1.5 py-0.5 rounded bg-rose-500/20 border border-rose-400/45 text-[10px] font-semibold text-rose-200 leading-snug">
                        {t('academics.status_suspended', 'Suspended')}
                      </span>
                    )}
                  </div>

                  <div className="flex items-center gap-1.5 shrink-0 tabular-nums">
                    <span className="text-[11px] font-semibold text-gray-200">
                      {row._score.toFixed(1)}
                    </span>
                    <span
                      className={`px-1.5 py-0.5 rounded border text-[10px] font-bold leading-snug ${getGradeToneClass(row._letter)}`}
                    >
                      {row._letter}
                    </span>
                  </div>
                </div>
              </li>
            );
          })}
        </ul>
      </section>
    </div>
  );
};

export default AcademicsTab;

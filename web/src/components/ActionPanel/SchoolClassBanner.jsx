import { useTranslation } from 'react-i18next';
import {
  AlertTriangle,
  BookOpen,
  Clock,
  GraduationCap,
  MapPin,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';

function formatConflictBadge(conflict, t) {
  if (!conflict || typeof conflict !== 'object') return '';
  const name = String(conflict.npc_name || '').trim() || t('school_banner.someone', 'Someone');
  let hhmm = '';
  const rawMin = conflict.minute;
  if (rawMin !== undefined && rawMin !== null && Number.isFinite(Number(rawMin))) {
    const m = ((Math.floor(Number(rawMin)) % 1440) + 1440) % 1440;
    const hh = String(Math.floor(m / 60)).padStart(2, '0');
    const mm = String(m % 60).padStart(2, '0');
    hhmm = `${hh}:${mm}`;
  } else if (conflict.label) {
    const matched = String(conflict.label).match(/\b(\d{1,2}:\d{2})\b/);
    hhmm = matched ? matched[1] : String(conflict.label).trim();
  }
  return t('school_banner.conflict_warning', {
    name,
    time: hhmm,
    defaultValue: hhmm ? `Conflicts with ${name} at ${hhmm}` : `Conflicts with ${name}`,
  });
}

export default function SchoolClassBanner({ prompt, onSubmit, disabled = false }) {
  const { t } = useTranslation();

  if (!prompt || typeof prompt !== 'object') return null;

  const kind = String(prompt.kind || '').toLowerCase();
  const isStudyPrompt =
    kind === 'study' || (Boolean(prompt.study_prompt?.eligible) && kind !== 'class' && kind !== 'exam');

  if (isStudyPrompt) {
    if (prompt.study_prompt && prompt.study_prompt.eligible === false) return null;
    const minutesCost = Number(prompt.study_prompt?.minutes_cost || 60);
    const locationName = String(prompt.study_prompt?.location_name || '').trim();
    const studyLabel = t('school_banner.study_button', {
      minutes: minutesCost,
      defaultValue: `Study for Term (${minutesCost}m)`,
    });

    return (
      <div
        data-testid="school-class-banner"
        className="mb-1.5 px-2.5 py-2 rounded-xl border border-cyan-500/40 bg-cyan-950/25 flex flex-wrap items-center justify-between gap-2 text-xs"
      >
        <div className="flex flex-wrap items-center gap-1.5 min-w-0">
          <BookOpen size={14} className="text-cyan-300 shrink-0" aria-hidden="true" />
          <span className="font-semibold text-cyan-100 leading-snug">
            {t('school_banner.study_header', 'Independent Study')}
          </span>
          {locationName && (
            <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-black/35 border border-cyan-500/30 text-[11px] text-cyan-200 leading-snug">
              <MapPin size={10} className="shrink-0" aria-hidden="true" />
              <span>{locationName}</span>
            </span>
          )}
        </div>
        <button
          type="button"
          disabled={disabled}
          onClick={() =>
            onSubmit?.({
              intent: 'general_action',
              sub_intent: 'academic_study',
              label: studyLabel,
              stat: 'NONE',
              requirement: 0,
              mp_cost: 0,
            })
          }
          className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/35 border border-cyan-400/55 text-cyan-100 font-semibold text-xs leading-snug transition-colors disabled:opacity-50"
        >
          <Sparkles size={12} className="shrink-0" aria-hidden="true" />
          <span>{studyLabel}</span>
        </button>
      </div>
    );
  }

  const isExam = kind === 'exam';
  const sessionSlot = prompt.session_slot ?? 1;
  const isLate = Boolean(prompt.is_late);
  const needsTravel = Boolean(prompt.needs_travel);
  const excusedPassesLeft = Number(prompt.excused_passes_left || 0);
  const conflictLabel = formatConflictBadge(prompt.appointment_conflict, t);
  const minutesRemaining = Number(prompt.minutes_remaining);
  const hasMinutesRemaining = Number.isFinite(minutesRemaining) && minutesRemaining >= 0;

  if (isExam) {
    const paperNumber = Number(prompt.exam_stage?.paper_number || sessionSlot || 1);
    const paperTitle =
      prompt.exam_stage?.paper_title ||
      (paperNumber === 1
        ? t('school_banner.paper_morning', 'Morning Core Paper')
        : t('school_banner.paper_afternoon', 'Afternoon Practical Paper'));
    const approaches =
      Array.isArray(prompt.exam_stage?.approaches) && prompt.exam_stage.approaches.length > 0
        ? prompt.exam_stage.approaches
        : ['exam_focus', 'exam_steady', 'exam_gamble'];

    const approachMeta = {
      exam_focus: {
        label: t('school_banner.exam_focus', 'Focus'),
        cls: 'bg-amber-500/20 hover:bg-amber-500/35 border-amber-400/60 text-amber-100',
      },
      exam_steady: {
        label: t('school_banner.exam_steady', 'Steady'),
        cls: 'bg-emerald-500/20 hover:bg-emerald-500/35 border-emerald-400/60 text-emerald-100',
      },
      exam_gamble: {
        label: t('school_banner.exam_gamble', 'Gamble'),
        cls: 'bg-rose-500/20 hover:bg-rose-500/35 border-rose-400/60 text-rose-100',
      },
    };

    return (
      <div
        data-testid="school-class-banner"
        className="mb-1.5 px-3 py-2 rounded-xl border border-amber-500/45 bg-amber-950/25 space-y-2 text-xs"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-1.5 min-w-0">
            <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-amber-500/25 border border-amber-400/55 text-[10.5px] font-bold uppercase tracking-wider text-amber-200 leading-snug">
              <GraduationCap size={12} className="shrink-0" aria-hidden="true" />
              <span>
                {t('school_banner.paper_n', {
                  number: paperNumber,
                  defaultValue: `Paper ${paperNumber}`,
                })}
              </span>
            </span>
            {prompt.exam_stage?.is_final_exam && (
              <span className="px-1.5 py-0.5 rounded bg-rose-500/25 border border-rose-400/55 text-[10.5px] font-bold uppercase tracking-wider text-rose-200 leading-snug">
                {t('school_banner.final_exam', 'Final Exam')}
              </span>
            )}
            <span className="font-semibold text-gray-100 leading-snug break-words">
              {paperTitle}
            </span>
            {prompt.subject && (
              <span className="text-gray-300 leading-snug">· {prompt.subject}</span>
            )}
            {prompt.room_name && (
              <span className="text-gray-400 leading-snug">· {prompt.room_name}</span>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-1.5 shrink-0">
            <span
              className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded border text-[10.5px] font-bold leading-snug ${
                isLate
                  ? 'bg-red-950/80 border-red-500/60 text-red-200'
                  : 'bg-emerald-950/70 border-emerald-500/50 text-emerald-200'
              }`}
            >
              <Clock size={11} className="shrink-0" aria-hidden="true" />
              <span>
                {isLate
                  ? t('school_banner.late_penalty', 'Late (-1 pt)')
                  : t('school_banner.on_time', 'On Time')}
              </span>
            </span>
            {hasMinutesRemaining && (
              <span className="text-[10.5px] font-mono text-gray-300 tabular-nums">
                {t('school_banner.minutes_left', {
                  minutes: minutesRemaining,
                  defaultValue: `${minutesRemaining}m left`,
                })}
              </span>
            )}
          </div>
        </div>

        {(needsTravel || conflictLabel) && (
          <div className="flex flex-wrap items-center gap-1.5">
            {needsTravel && (
              <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-sky-950/70 border border-sky-400/50 text-sky-200 text-[11px] font-semibold leading-snug">
                <MapPin size={11} className="shrink-0" aria-hidden="true" />
                <span>{t('school_banner.off_campus_rush', 'Off campus — Rush to Campus')}</span>
              </span>
            )}
            {conflictLabel && (
              <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-amber-950/75 border border-amber-500/60 text-amber-200 text-[11px] font-semibold leading-snug">
                <AlertTriangle size={11} className="shrink-0" aria-hidden="true" />
                <span>{conflictLabel}</span>
              </span>
            )}
          </div>
        )}

        <div className="flex flex-wrap items-center gap-1.5">
          {approaches.map((approachId) => {
            const meta = approachMeta[approachId] || {
              label: approachId,
              cls: 'bg-white/10 hover:bg-white/20 border-white/25 text-gray-100',
            };
            return (
              <button
                key={approachId}
                type="button"
                disabled={disabled}
                onClick={() =>
                  onSubmit?.({
                    intent: 'take_term_exam',
                    sub_intent: approachId,
                    session_slot: sessionSlot,
                    label: meta.label,
                    stat: 'NONE',
                    requirement: 0,
                    mp_cost: 0,
                  })
                }
                className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border font-semibold text-xs leading-snug transition-colors disabled:opacity-50 ${meta.cls}`}
              >
                <span>{meta.label}</span>
              </button>
            );
          })}
        </div>
      </div>
    );
  }

  const classActions = [
    {
      sub_intent: 'class_extra_effort',
      label: t('school_banner.extra_effort', 'Extra Effort'),
      cls: 'bg-fantasy-accent/20 hover:bg-fantasy-accent/35 border-fantasy-accent/60 text-amber-100',
    },
    {
      sub_intent: 'class_regular',
      label: t('school_banner.regular_effort', 'Regular Effort'),
      cls: 'bg-emerald-500/20 hover:bg-emerald-500/35 border-emerald-400/55 text-emerald-100',
    },
    {
      sub_intent: 'class_daydream',
      label: t('school_banner.daydream', 'Daydream'),
      cls: 'bg-slate-500/20 hover:bg-slate-500/35 border-slate-400/50 text-slate-100',
    },
  ];

  return (
    <div
      data-testid="school-class-banner"
      className="mb-1.5 px-3 py-2 rounded-xl border border-fantasy-accent/45 bg-fantasy-accent/[0.08] space-y-2 text-xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5 min-w-0">
          <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-fantasy-accent/20 border border-fantasy-accent/45 text-[10.5px] font-bold uppercase tracking-wider text-fantasy-accent leading-snug">
            <GraduationCap size={12} className="shrink-0" aria-hidden="true" />
            <span>
              {t('school_banner.period_n', {
                slot: sessionSlot,
                defaultValue: `Period ${sessionSlot}`,
              })}
            </span>
          </span>
          {prompt.subject && (
            <span className="font-semibold text-gray-100 leading-snug break-words">
              {prompt.subject}
            </span>
          )}
          {prompt.teacher_name && (
            <span className="text-gray-300 leading-snug">· {prompt.teacher_name}</span>
          )}
          {prompt.room_name && (
            <span className="text-gray-400 leading-snug">· {prompt.room_name}</span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-1.5 shrink-0">
          <span
            className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded border text-[10.5px] font-bold leading-snug ${
              isLate
                ? 'bg-red-950/80 border-red-500/60 text-red-200'
                : 'bg-emerald-950/70 border-emerald-500/50 text-emerald-200'
            }`}
          >
            <Clock size={11} className="shrink-0" aria-hidden="true" />
            <span>
              {isLate
                ? t('school_banner.late_penalty', 'Late (-1 pt)')
                : t('school_banner.on_time', 'On Time')}
            </span>
          </span>
          {hasMinutesRemaining && (
            <span className="text-[10.5px] font-mono text-gray-300 tabular-nums">
              {t('school_banner.minutes_left', {
                minutes: minutesRemaining,
                defaultValue: `${minutesRemaining}m left`,
              })}
            </span>
          )}
        </div>
      </div>

      {(needsTravel || conflictLabel || prompt.conduct_crackdown) && (
        <div className="flex flex-wrap items-center gap-1.5">
          {needsTravel && (
            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-sky-950/70 border border-sky-400/50 text-sky-200 text-[11px] font-semibold leading-snug">
              <MapPin size={11} className="shrink-0" aria-hidden="true" />
              <span>{t('school_banner.off_campus_rush', 'Off campus — Rush to Campus')}</span>
            </span>
          )}
          {conflictLabel && (
            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-amber-950/75 border border-amber-500/60 text-amber-200 text-[11px] font-semibold leading-snug">
              <AlertTriangle size={11} className="shrink-0" aria-hidden="true" />
              <span>{conflictLabel}</span>
            </span>
          )}
          {prompt.conduct_crackdown && (
            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-rose-950/70 border border-rose-500/55 text-rose-200 text-[11px] font-semibold leading-snug">
              <AlertTriangle size={11} className="shrink-0" aria-hidden="true" />
              <span>{t('school_banner.conduct_crackdown', 'Conduct Crackdown')}</span>
            </span>
          )}
        </div>
      )}

      <div className="flex flex-wrap items-center gap-1.5">
        {classActions.map((act) => (
          <button
            key={act.sub_intent}
            type="button"
            disabled={disabled}
            onClick={() =>
              onSubmit?.({
                intent: 'attend_class',
                sub_intent: act.sub_intent,
                session_slot: sessionSlot,
                label: act.label,
                stat: 'NONE',
                requirement: 0,
                mp_cost: 0,
              })
            }
            className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border font-semibold text-xs leading-snug transition-colors disabled:opacity-50 ${act.cls}`}
          >
            <span>{act.label}</span>
          </button>
        ))}

        {excusedPassesLeft > 0 && (
          <button
            type="button"
            disabled={disabled}
            onClick={() =>
              onSubmit?.({
                intent: 'attend_class',
                sub_intent: 'class_excused_pass',
                session_slot: sessionSlot,
                label: t('school_banner.excused_pass', 'Use Excused Pass'),
                stat: 'NONE',
                requirement: 0,
                mp_cost: 0,
              })
            }
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-purple-400/55 bg-purple-500/20 hover:bg-purple-500/35 text-purple-100 font-semibold text-xs leading-snug transition-colors disabled:opacity-50"
          >
            <ShieldCheck size={12} className="shrink-0" aria-hidden="true" />
            <span>{t('school_banner.excused_pass', 'Use Excused Pass')}</span>
            <span className="text-[10.5px] font-mono opacity-85 tabular-nums">
              ({excusedPassesLeft})
            </span>
          </button>
        )}
      </div>
    </div>
  );
}

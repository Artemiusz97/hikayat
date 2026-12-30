import { useRef, useState } from 'react';
import { Clock, HelpCircle, Lock, MapPin } from 'lucide-react';
import AnchoredPopover from '../../Common/AnchoredPopover';

const BLOCK_ORDER = [
  { key: 'morning', fallback: 'Morning', icon: '🌅' },
  { key: 'lunch', fallback: 'Lunch', icon: '☀️' },
  { key: 'afternoon', fallback: 'Afternoon', icon: '🌤️' },
  { key: 'evening', fallback: 'Evening', icon: '🌆' },
  { key: 'night', fallback: 'Night', icon: '🌙' },
];

const PUBLIC_SLOT_TAGS = new Set([
  'school_break',
  'festival_hub',
  'festival_eve_prep',
  'morning_after_rest',
  'seasonal_pivot',
  'storm_shelter',
  'birthday',
  'crisis_redirect',
]);

const RESIDENTIAL_FOG_STRINGS = new Set([
  'Residential Area (Unknown)',
  'Dzielnica Mieszkalna (Nieznana)',
  'Kawasan Kediaman (Tidak Diketahui)',
  '住宅区（未知）',
  'Wohnviertel (Unbekannt)',
]);

const isMaskedSlotValue = (val, maskedPlaceholder) => {
  const s = String(val ?? '').trim();
  if (!s) return true;
  if (s === maskedPlaceholder || s === '???') return true;
  return /^\?+$/.test(s);
};

const isResidentialFogValue = (val) => {
  const s = String(val ?? '').trim();
  if (!s) return false;
  if (RESIDENTIAL_FOG_STRINGS.has(s)) return true;
  const low = s.toLowerCase();
  return low.includes('residential area (unknown)') || low.includes('unknown address');
};

const KnownRoutineCard = ({ npc, t }) => {
  const [dayTab, setDayTab] = useState('weekday');
  const [helpOpen, setHelpOpen] = useState(false);
  const helpBtnRef = useRef(null);
  const routine = npc?.known_routine;
  const legacyText = npc?.known_schedule || npc?.schedule_summary;

  if (!routine && !legacyText) {
    return null;
  }

  if (!routine) {
    const legacyStr = String(legacyText || '');
    const isLegacyMasked = npc?.schedule_revealed === false || legacyStr.includes('???');
    return (
      <section className="hk-flat-section text-xs text-gray-200 leading-relaxed">
        <span className="text-xs font-semibold text-gray-100 uppercase tracking-wider flex items-center gap-1.5 mb-1">
          <Clock size={12} className="text-fantasy-accent" />
          {t('social.schedule_header', 'Schedule & Routine')}
        </span>
        <span className={isLegacyMasked ? 'font-mono text-gray-400 italic' : 'text-gray-200'}>
          {legacyText}
        </span>
      </section>
    );
  }

  const maskedPlaceholder = t('social.masked_slot', '???');
  const slotsMap = (dayTab === 'weekend' ? routine.weekend : routine.weekday) || {};
  const daySlotTags = routine?.slot_tags?.[dayTab];
  const fullUnlocked = Boolean(routine.full_schedule_unlocked);
  const resUnlocked = Boolean(routine.residence_unlocked);
  const showOverrideBanner = Boolean(
    routine?.current_day_override?.label
      && (fullUnlocked || Number(routine?.discovered_count || 0) > 0 || Boolean(routine?.current_day_override?.public_visible))
  );
  const showBirthdayChip = Boolean(
    routine?.is_birthday_today && routine?.current_day_override?.reason !== 'birthday'
  );
  const birthdayBadgeText = routine?.birthday_label || t('social.routine_birthday_badge', 'Birthday Today');
  const unlockHelpText = !fullUnlocked
    ? t(
        'social.routine_unlock_hint',
        'Full weekly routine unlocks at Affinity 40+ or by observing or asking about their schedule.'
      )
    : !resUnlocked
      ? t(
          'social.residence_fog_hint',
          'Private residence unlocks at Friend standing (100+) or when invited home.'
        )
      : '';

  return (
    <section className="hk-flat-section text-xs text-gray-200 space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-1">
          <span className="text-xs font-semibold text-gray-100 uppercase tracking-wider flex items-center gap-1.5">
            <Clock size={12} className="text-fantasy-accent" />
            {t('social.schedule_header', 'Schedule & Routine')}
          </span>
          {unlockHelpText && (
            <button
              ref={helpBtnRef}
              type="button"
              onClick={() => setHelpOpen((prev) => !prev)}
              aria-expanded={helpOpen}
              aria-label={t('social.routine_help_aria', 'Schedule unlock rules')}
              className="hk-icon-btn h-7 min-w-7"
            >
              <HelpCircle size={14} className="text-gray-400" aria-hidden="true" />
            </button>
          )}
        </div>
        <div
          role="tablist"
          aria-label={t('social.schedule_header', 'Schedule & Routine')}
          className="inline-flex rounded border border-fantasy-border/60 bg-black/50 p-0.5 text-[11px] font-semibold"
        >
          <button
            type="button"
            role="tab"
            aria-selected={dayTab === 'weekday'}
            onClick={(e) => {
              e.stopPropagation();
              setDayTab('weekday');
            }}
            className={`px-2 py-0.5 rounded transition-colors cursor-pointer ${
              dayTab === 'weekday'
                ? 'bg-fantasy-accent/20 text-fantasy-accent border border-fantasy-accent/40'
                : 'text-gray-300 hover:text-gray-100 border border-transparent'
            }`}
          >
            {t('social.routine_weekday', 'Weekday')}
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={dayTab === 'weekend'}
            onClick={(e) => {
              e.stopPropagation();
              setDayTab('weekend');
            }}
            className={`px-2 py-0.5 rounded transition-colors cursor-pointer ${
              dayTab === 'weekend'
                ? 'bg-fantasy-accent/20 text-fantasy-accent border border-fantasy-accent/40'
                : 'text-gray-300 hover:text-gray-100 border border-transparent'
            }`}
          >
            {t('social.routine_weekend', 'Weekend')}
          </button>
        </div>
      </div>

      {unlockHelpText && (
        <AnchoredPopover
          anchorRef={helpBtnRef}
          open={helpOpen}
          onClose={() => setHelpOpen(false)}
          width={280}
          label={t('social.routine_help_aria', 'Schedule unlock rules')}
        >
          <p className="p-3 text-xs text-gray-200 leading-relaxed">{unlockHelpText}</p>
        </AnchoredPopover>
      )}

      {(showOverrideBanner || showBirthdayChip) && (
        <div className="space-y-1">
          {showOverrideBanner && (
            <div className="px-2 py-1 rounded bg-amber-950/40 border border-amber-600/35 text-[11px] text-amber-200 flex flex-wrap items-center gap-1.5 min-w-0">
              <span aria-hidden="true">{routine.current_day_override.reason === 'birthday' ? '🎂' : '📌'}</span>
              <span className="font-semibold shrink-0">{t('social.routine_override_today', "Today's Override")}:</span>
              <span className="leading-snug break-words min-w-0">{routine.current_day_override.label}</span>
              {routine.current_day_override.slot_tag && (
                <span className="ml-auto px-1.5 py-0.5 rounded bg-amber-900/50 border border-amber-500/40 text-[11px] uppercase font-mono shrink-0">
                  {t(`social.routine_slot_tags.${routine.current_day_override.slot_tag}`, routine.current_day_override.slot_tag)}
                </span>
              )}
            </div>
          )}
          {showBirthdayChip && (
            <div className="px-2 py-0.5 rounded bg-pink-950/40 border border-pink-500/35 text-[11px] text-pink-200 inline-flex items-center gap-1.5 leading-snug break-words">
              <span aria-hidden="true">🎂</span>
              <span className="font-semibold">{birthdayBadgeText}</span>
            </div>
          )}
        </div>
      )}

      <div className="space-y-0.5">
        {BLOCK_ORDER.map(({ key, fallback, icon }) => {
          const rawVal = slotsMap[key] || maskedPlaceholder;
          const masked = isMaskedSlotValue(rawVal, maskedPlaceholder);
          const resFog = !masked && isResidentialFogValue(rawVal);
          const rawTag = daySlotTags && typeof daySlotTags === 'object' ? daySlotTags[key] : routine?.slot_tags?.[key];
          const slotTag = rawTag && (!masked || PUBLIC_SLOT_TAGS.has(rawTag)) ? rawTag : null;
          return (
            <div
              key={key}
              className="hk-flat-row items-start text-xs"
            >
              <span className="w-24 shrink-0 text-gray-300 font-medium flex flex-wrap items-center gap-1 min-w-0 leading-snug">
                <span aria-hidden="true">{icon}</span>
                <span>{t(`social.routine_blocks.${key}`, fallback)}</span>
                {slotTag && (
                  <span className="px-1 py-0.5 rounded border border-fantasy-border/40 text-[11px] uppercase font-mono text-amber-300">
                    {t(`social.routine_slot_tags.${slotTag}`, slotTag)}
                  </span>
                )}
              </span>
              {masked ? (
                <span className="min-w-0 flex-1 font-mono text-xs text-gray-400 italic leading-snug break-words">
                  {maskedPlaceholder}
                </span>
              ) : resFog ? (
                <span className="min-w-0 flex-1 inline-flex items-center gap-1 text-xs text-amber-200 italic leading-snug break-words">
                  <Lock size={11} className="shrink-0" />
                  <span>{rawVal}</span>
                </span>
              ) : (
                <span className="min-w-0 flex-1 inline-flex items-center gap-1 text-xs text-gray-200 leading-snug break-words">
                  <MapPin size={11} className="text-emerald-300 shrink-0" />
                  <span>{rawVal}</span>
                </span>
              )}
            </div>
          );
        })}
      </div>
    </section>
  );
};

export default KnownRoutineCard;

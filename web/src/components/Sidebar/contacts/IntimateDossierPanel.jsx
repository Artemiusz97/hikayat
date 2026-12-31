import { Flame, Heart, Sparkles, User } from 'lucide-react';
import {
  INTIMATE_BODY_PREFERENCE_KEYS,
  formatAssetTexture,
  formatBodyPreferenceLabel,
  formatFusedRear,
  isFemaleGender,
  isFeralRearExcluded,
  isMaleGender,
  stripRearTextureFromSizeClient,
} from '../../../utils/anatomyOptions';

const INTIMATE_BODY_PREF_SET = new Set(INTIMATE_BODY_PREFERENCE_KEYS);
import { formatTitle } from '../../../utils/npcDemographics';

const stripItemTags = (val) =>
  String(val || '')
    .replace(/\s*\((?:Physical|Action)\)\s*/gi, ' ')
    .replace(/\s+,/g, ',')
    .replace(/\s{2,}/g, ' ')
    .trim()
    .replace(/^,+|,+$/g, '')
    .trim();

const DEFAULT_ROMANTIC_KEYWORDS = [
  'kiss', 'confess', 'date', 'intercourse', 'oral', 'manual', 'anal', 'virgin',
  'intimate', 'bedroom', 'made love', 'make love', 'slept together',
  'affectionate', 'tender', 'romantic', 'romance', 'caress', 'embrace', 'cuddle',
  'passionate', 'passion',
];

const FIRST_TRACK_LABELS = {
  intercourse: { key: 'contacts.track_intercourse_short', fallback: 'Intercourse' },
  oral: { key: 'contacts.track_oral_short', fallback: 'Oral' },
  manual: { key: 'contacts.track_manual_short', fallback: 'Manual' },
  anal: { key: 'contacts.track_anal_short', fallback: 'Anal' },
};

const OPENNESS_AXIS_FALLBACKS = {
  modest: 'Modest — High modesty barrier; strictly romance-focused until deep private trust is earned',
  reserved: 'Reserved — Values private timing; naturally comfortable once mutual romance builds',
  bold: 'Bold — Openly flirtatious and uninhibited in attitude, regardless of past experience',
  shameless: 'Shameless — Zero verbal filter around desire; candidly provocative and eager',
};

const DEMEANOR_AXIS_FALLBACKS = {
  witty: 'Witty — Lighthearted banter, quick smiles, and warm humor between touches',
  tender: 'Tender — Soft whispers, lingering warmth, and deep emotional closeness',
  composed: 'Composed — Calm, poised restraint with deliberate, low-voiced delivery',
  ardent: 'Ardent — Breathless, expressive fervor and unguarded vocal passion',
  candid: 'Candid — Direct, plainspoken honesty that names what they feel and want',
  bashful: 'Bashful — Earnest, easily flustered pauses and endearing shyness',
  sultry: 'Sultry — Slow, husky allure with heavy-lidded, magnetic poise',
};

const DYNAMIC_AXIS_FALLBACKS = {
  commanding: 'Commanding — Takes physical initiative, claims control, and sets the rhythm',
  provocateur: 'Provocateur — Challenges boundaries, stirs tension, and tests whether you keep up',
  surrendering: 'Surrendering — Craves yielding control to a confident partner who leads the pace',
  voracious: 'Voracious — Relentless private hunger seeking deep stamina and repeat closeness',
  unhurried: 'Unhurried — Savors slow, unforced buildup, lingering affection, and gentle pacing',
  devoted: "Devoted — Thrives on attentive giving and centering their partner's pleasure",
  reciprocal: 'Reciprocal — Balanced give-and-take that fluidly alternates leading and yielding',
};

const AXIS_FALLBACK_TABLES = {
  openness: OPENNESS_AXIS_FALLBACKS,
  demeanor: DEMEANOR_AXIS_FALLBACKS,
  dynamic: DYNAMIC_AXIS_FALLBACKS,
};

const isMaskedAxisValue = (val) => {
  const s = String(val || '').trim().toLowerCase();
  return !s || s === '???' || s === '*unknown*' || s === 'unknown' || s === 'none' || s === 'null' || s.includes('???');
};

const extractSectionAxisValue = (lines, header) => {
  if (!Array.isArray(lines)) return '';
  const needle = `**${header}**`;
  for (const rawLine of lines) {
    const line = String(rawLine || '');
    if (line.includes(needle) && line.includes(':')) {
      let val = line.split(/:(.*)/s)[1]?.trim() || '';
      if (val.includes('• **')) {
        val = val.split('• **')[0].trim();
      }
      return val;
    }
  }
  return '';
};

const normalizeOpennessLocaleKey = (raw) => {
  if (raw === null || raw === undefined || typeof raw === 'boolean') return '';
  if (typeof raw === 'number' && Number.isFinite(raw)) {
    if (raw < 35) return 'modest';
    if (raw < 65) return 'reserved';
    if (raw < 85) return 'bold';
    return 'shameless';
  }
  const s = String(raw).trim().toLowerCase();
  if (!s || isMaskedAxisValue(s)) return '';
  if (/^\d+(?:\.\d+)?$/.test(s)) {
    const num = Number(s);
    if (num < 35) return 'modest';
    if (num < 65) return 'reserved';
    if (num < 85) return 'bold';
    return 'shameless';
  }
  const head = s.split(/\s*(?:—|--|\(|,)\s*/)[0].trim();
  if (head === 'prude' || head === 'modest') return 'modest';
  if (head === 'moderate' || head === 'reserved') return 'reserved';
  if (head === 'bold' || head === 'shameless') return head;
  if (s.includes('shameless') || s.includes('uninhibited') || s.includes('provocative')) return 'shameless';
  if (s.includes('bold') || s.includes('flirtatious')) return 'bold';
  if (s.includes('prude') || s.includes('modest') || s.includes('guarded') || s.includes('conservative')) return 'modest';
  if (s.includes('moderate') || s.includes('reserved') || s.includes('private timing')) return 'reserved';
  return '';
};

const normalizeDemeanorLocaleKey = (raw) => {
  if (!raw || typeof raw === 'boolean') return '';
  const s = String(raw).trim().toLowerCase();
  if (!s || isMaskedAxisValue(s)) return '';
  const head = s.split(/\s*(?:—|--|\(|,)\s*/)[0].trim();
  if (DEMEANOR_AXIS_FALLBACKS[head]) return head;
  if (['witty', 'playful', 'bantering', 'banter'].some((k) => s.includes(k))) return 'witty';
  if (['composed', 'poised', 'articulate', 'calm'].some((k) => s.includes(k))) return 'composed';
  if (['sultry', 'seductive', 'husky'].some((k) => s.includes(k))) return 'sultry';
  if (['ardent', 'passionate', 'vocal', 'fervent'].some((k) => s.includes(k))) return 'ardent';
  if (['candid', 'blunt', 'direct'].some((k) => s.includes(k))) return 'candid';
  if (['bashful', 'hesitant', 'flustered', 'shy', 'stammer'].some((k) => s.includes(k))) return 'bashful';
  if (['tender', 'affectionate', 'soft'].some((k) => s.includes(k))) return 'tender';
  return '';
};

const normalizeDynamicLocaleKey = (raw) => {
  if (!raw || typeof raw === 'boolean') return '';
  const s = String(raw).trim().toLowerCase();
  if (!s || isMaskedAxisValue(s)) return '';
  const head = s.split(/\s*(?:—|--|\(|,)\s*/)[0].trim();
  if (DYNAMIC_AXIS_FALLBACKS[head]) return head;
  if (['provocateur', 'brat'].some((k) => s.includes(k))) return 'provocateur';
  if (['commanding', 'dominant', 'proactive'].some((k) => s.includes(k))) return 'commanding';
  if (['voracious', 'insatiable', 'high-drive'].some((k) => s.includes(k))) return 'voracious';
  if (['devoted', 'service'].some((k) => s.includes(k))) return 'devoted';
  if (['surrendering', 'receptive', 'surrender', 'submissive'].some((k) => s.includes(k))) return 'surrendering';
  if (['unhurried', 'gentle', 'yielding'].some((k) => s.includes(k))) return 'unhurried';
  if (['reciprocal', 'switch'].some((k) => s.includes(k))) return 'reciprocal';
  return '';
};

const resolveAxisDisplay = (rawValue, axisId, axisKind, t) => {
  const normalizer =
    axisKind === 'openness'
      ? normalizeOpennessLocaleKey
      : axisKind === 'demeanor'
        ? normalizeDemeanorLocaleKey
        : normalizeDynamicLocaleKey;
  const key = normalizer(axisId) || normalizer(rawValue);
  const table = AXIS_FALLBACK_TABLES[axisKind] || {};
  if (key && table[key]) {
    return typeof t === 'function'
      ? t(`intimacy.axes.${axisKind}.${key}`, table[key])
      : table[key];
  }
  return String(rawValue || '').trim();
};

const splitAxisDisplay = (text) => {
  const full = String(text || '').trim();
  if (!full) return { title: '', detail: '', full: '' };
  const parts = full.split(/\s*[—–]\s*/);
  if (parts.length <= 1) return { title: full, detail: '', full };
  return {
    title: parts[0].trim(),
    detail: parts.slice(1).join(' — ').trim(),
    full,
  };
};

const resolvePrefLabel = (item, t) => {
  const isObj = typeof item === 'object' && item !== null;
  if (isObj && (item.domain === 'body' || item.is_body)) {
    return formatBodyPreferenceLabel(item.id || item.label, t);
  }
  const raw = isObj ? stripItemTags(item.label) : stripItemTags(item);
  const pid = isObj ? String(item.id || '').trim() : '';
  return pid ? t(`intimacy.preferences.${pid}`, raw) : raw;
};

const synthesizeLegacyPreferences = (structured) => {
  if (!structured || typeof structured !== 'object') return null;
  const hasLegacy =
    Array.isArray(structured.desires) ||
    Boolean(structured.active_kink) ||
    Array.isArray(structured.act_likes) ||
    Array.isArray(structured.act_dislikes) ||
    Array.isArray(structured.turn_offs);
  if (!hasLegacy) return null;

  const likes = [];
  const seenLike = new Set();
  const pushLike = (entry, extra = {}) => {
    if (!entry) return;
    const isObj = typeof entry === 'object';
    const isMasked = isObj ? Boolean(entry.masked || entry.label === '???') : entry === '???';
    const rawLbl = isObj ? stripItemTags(entry.label) : stripItemTags(entry);
    const sig = isMasked ? `m:${likes.length}` : rawLbl.toLowerCase();
    if ((!rawLbl && !isMasked) || seenLike.has(sig)) return;
    seenLike.add(sig);
    likes.push({
      ...(isObj ? entry : { label: rawLbl }),
      label: isMasked ? '???' : rawLbl,
      masked: isMasked,
      ...extra,
    });
  };
  for (const d of (structured.desires || [])) pushLike(d);
  if (structured.active_kink) pushLike(structured.active_kink, { is_kink: true });
  for (const a of (structured.act_likes || [])) pushLike(a);

  const limits = [];
  const seenLimit = new Set();
  const pushLimit = (entry, severity) => {
    if (!entry) return;
    const isObj = typeof entry === 'object';
    const isMasked = isObj ? Boolean(entry.masked || entry.label === '???') : entry === '???';
    const rawLbl = isObj ? stripItemTags(entry.label) : stripItemTags(entry);
    const sig = isMasked ? `m:${limits.length}` : rawLbl.toLowerCase();
    if ((!rawLbl && !isMasked) || seenLimit.has(sig)) return;
    seenLimit.add(sig);
    limits.push({
      ...(isObj ? entry : { label: rawLbl }),
      label: isMasked ? '???' : rawLbl,
      severity: (isObj && entry.severity) || severity,
      masked: isMasked,
    });
  };
  for (const ad of (structured.act_dislikes || [])) pushLimit(ad, 'dislike');
  for (const to of (structured.turn_offs || [])) pushLimit(to, 'dislike');
  return { likes, limits };
};

const PillList = ({ items = [], pillClass = '', getPillClass = null, renderLead = null, t, renderExtra = null }) => {
  if (!items || items.length === 0) return null;
  const maskedLabel = t('social.masked_slot', '???');
  return (
    <div className="flex flex-wrap gap-1 mt-0.5">
      {items.map((item, idx) => {
        const isObj = typeof item === 'object' && item !== null;
        const isMasked = isObj ? Boolean(item.masked || item.label === '???') : item === '???';
        const label = isMasked ? '' : resolvePrefLabel(item, t);
        if (!label && !isMasked) return null;
        if (isMasked) {
          return (
            <span
              key={`m-${idx}`}
              className="inline-flex items-center px-1.5 py-px rounded-full text-[11px] border border-dashed border-fantasy-border/45 text-gray-400 italic"
            >
              {maskedLabel}
            </span>
          );
        }
        const cls = typeof getPillClass === 'function' ? getPillClass(item) : pillClass;
        return (
          <span
            key={`${label}-${idx}`}
            data-pref-domain={isObj && item.domain ? item.domain : undefined}
            className={`inline-flex items-center gap-1 px-1.5 py-px rounded-full text-[11px] border ${cls}`}
          >
            {typeof renderLead === 'function' ? renderLead(item) : null}
            <span>{label}</span>
            {typeof renderExtra === 'function' ? renderExtra(item) : null}
          </span>
        );
      })}
    </div>
  );
};

const IntimateDossierPanel = ({
  npc,
  t,
  infoLevel: _infoLevel = 1,
  isDebugRevealed = false,
  renderBulletPoints,
  isNsfw = true,
  compact = false,
  romanticKeywords = DEFAULT_ROMANTIC_KEYWORDS,
}) => {
  if (!isNsfw) return null;
  const basic = npc?.basic_info || {};
  const appearance = npc?.appearance || {};
  const memories = npc?.intimate_memories || [];
  const intSec = npc?.intimate_sections || {};
  const rawStructured = npc?.intimate_structured;
  const structured =
    rawStructured && typeof rawStructured === 'object' && Object.keys(rawStructured).length > 0
      ? rawStructured
      : null;
  const chemistry = npc?.intimate_chemistry || null;
  const sharedStats = npc?.shared_intimacy_stats || null;
  const hasSections = Boolean(intSec.anatomy && intSec.dynamic);

  const rawGen = String(basic.gender || npc?.gender || appearance.gender || '').trim();
  const isMaleNpc = isMaleGender(rawGen);
  const isFemaleNpc = isFemaleGender(rawGen);
  const showBreastFallback = isFemaleNpc || Boolean(appearance.breast_size);
  const npcRace = basic.race || npc?.race || appearance.race || '';
  const feralRearExcluded = isFeralRearExcluded(npcRace);

  const bSize = appearance.breast_size || (isFemaleNpc ? 'Modest B-Cup' : '');
  const bTitle = bSize ? bSize.charAt(0).toUpperCase() + bSize.slice(1) : '';
  const pSize = appearance.penis_size || 'Average';
  const pTitle = pSize.charAt(0).toUpperCase() + pSize.slice(1);
  const sizeDisplay = isMaleNpc
    ? ((isDebugRevealed || Boolean(appearance.penis_size && appearance.penis_size !== 'Unknown' && appearance.intimate_revealed)) ? pTitle : t('common.unknown', 'Unknown'))
    : (bTitle || t('common.unknown', 'Unknown'));

  const iExpDisp =
    appearance.experience && appearance.experience.toLowerCase() !== 'unknown'
      ? appearance.experience
      : ((isDebugRevealed || Boolean(appearance.intercourse_revealed))
          ? (appearance.intercourse_experience === 'virgin' ? 'Virgin' : 'Non-Virgin')
          : t('common.unknown', 'Unknown'));
  const oExpDisp = (isDebugRevealed || Boolean(appearance.oral_revealed)) ? (appearance.oral_experience || 'Inexperienced') : t('common.unknown', 'Unknown');
  const mExpDisp = (isDebugRevealed || Boolean(appearance.manual_revealed)) ? (appearance.manual_experience || 'Inexperienced') : t('common.unknown', 'Unknown');
  const aExpDisp = (isDebugRevealed || Boolean(appearance.anal_revealed)) ? (appearance.anal_experience || 'Inexperienced') : t('common.unknown', 'Unknown');

  const underObj = typeof appearance.undergarments === 'object' && appearance.undergarments !== null ? appearance.undergarments : {};
  const rawBra =
    underObj.bra ||
    appearance.bra ||
    (typeof appearance.undergarments === 'string' && appearance.undergarments.includes('Bra:')
      ? appearance.undergarments.split('•')[0]?.replace('Bra:', '').trim()
      : '');
  const rawUnd =
    underObj.underwear ||
    appearance.underwear ||
    (typeof appearance.undergarments === 'string' && appearance.undergarments.includes('Underwear:')
      ? appearance.undergarments.split('•')[1]?.replace('Underwear:', '').trim()
      : (typeof appearance.undergarments === 'string' ? appearance.undergarments : ''));
  const braVal = rawBra ? rawBra.replace(/\bNude\s*\/\s*Beige\b/gi, 'Beige / Skin-Tone') : '';
  const undVal = rawUnd ? rawUnd.replace(/\bNude\s*\/\s*Beige\b/gi, 'Beige / Skin-Tone') : '';

  const isIntimateRevealed = isDebugRevealed || (npc?.intimate_dossier_revealed === true && Boolean(appearance.intimate_revealed || npc?.intimate_revealed));
  const isHistoryUnlocked = isDebugRevealed || Boolean(npc?.history_revealed || appearance.history_revealed || npc?.intimate_dossier_revealed === true);
  const hasHistoryEntries = Boolean(
    npc?.past_intimate_history || (npc?.past_intimate_entries && npc.past_intimate_entries.length > 0)
  );
  const isRomanticMilestone = (m) => {
    if (!m) return false;
    const s = String(typeof m === 'string' ? m : (m.summary || m.event || '')).toLowerCase();
    if (s.startsWith('past history:')) return false;
    if (s.includes('[romance]') || s.includes('[intimate]')) return true;
    return romanticKeywords.some(kw => s.includes(kw));
  };
  const sharedMilestones =
    npc?.shared_romantic_milestones && npc.shared_romantic_milestones.length > 0
      ? npc.shared_romantic_milestones
      : memories.filter(isRomanticMilestone);

  const rawBodyLikes = (Array.isArray(appearance.body_likes) ? appearance.body_likes : [])
    .filter((k) => INTIMATE_BODY_PREF_SET.has(String(k || '').trim().toLowerCase()));
  const rawBodyDislikes = (Array.isArray(appearance.body_dislikes) ? appearance.body_dislikes : [])
    .filter((k) => INTIMATE_BODY_PREF_SET.has(String(k || '').trim().toLowerCase()));
  const filterFallbackBodyPrefs = (list) => {
    if (feralRearExcluded) return [];
    if (isDebugRevealed || Boolean(appearance.body_preferences_revealed || npc?.body_preferences_revealed)) return list;
    return [];
  };
  const bodyLikes = (structured?.body_likes ?? filterFallbackBodyPrefs(rawBodyLikes))
    .filter((k) => INTIMATE_BODY_PREF_SET.has(String(k || '').trim().toLowerCase()));
  const bodyDislikes = (structured?.body_dislikes ?? filterFallbackBodyPrefs(rawBodyDislikes))
    .filter((k) => INTIMATE_BODY_PREF_SET.has(String(k || '').trim().toLowerCase()));

  const hasSharedLedger = Boolean(
    isNsfw &&
    sharedStats &&
    ((Number(sharedStats.shared_encounters) || 0) > 0 ||
      (Number(sharedStats.partner_climaxes) || 0) > 0 ||
      (Array.isArray(sharedStats.firsts_badges) && sharedStats.firsts_badges.length > 0))
  );

  const hasApproachOrBodyMatch = Boolean(
    isNsfw &&
      chemistry &&
      (chemistry.best_approach ||
        (Array.isArray(chemistry.body_match) && chemistry.body_match.length > 0))
  );

  return (
    <div className={compact ? 'hk-dossier-compact text-[11px]' : 'hk-dossier-compact text-xs'}>
      {hasApproachOrBodyMatch && (
        <section className="hk-flat-section space-y-1">
          {chemistry.best_approach && (
            <p className="text-xs text-gray-200 italic leading-snug">
              {chemistry.best_approach}
            </p>
          )}
          {Array.isArray(chemistry.body_match) && chemistry.body_match.length > 0 && (
            <div className="flex flex-wrap items-center gap-1">
              {chemistry.body_match.map((tag, i) => (
                <span key={`bm-${i}`} className="hk-chip text-[11px] text-purple-200">
                  {tag}
                </span>
              ))}
            </div>
          )}
        </section>
      )}

      <section className="hk-flat-section space-y-1">
        <span className="text-xs font-bold text-pink-400 uppercase tracking-wider block flex items-center gap-1.5">
          {t('contacts.anatomy_experience', 'Anatomy & Experience')}
        </span>
        {(() => {
          const anat = structured?.anatomy || null;
          const expArr = Array.isArray(structured?.experience) && structured.experience.length > 0
            ? structured.experience
            : [
                {
                  track: 'intercourse',
                  value_key: iExpDisp === 'Virgin' ? 'exp_virgin' : (iExpDisp === 'Non-Virgin' ? 'exp_non_virgin' : ''),
                  value: iExpDisp,
                  masked: !(isDebugRevealed || Boolean(appearance.intercourse_revealed || (appearance.experience && appearance.experience.toLowerCase() !== 'unknown'))),
                },
                {
                  track: 'oral',
                  value_key: '',
                  value: oExpDisp,
                  masked: !(isDebugRevealed || Boolean(appearance.oral_revealed)),
                },
                {
                  track: 'manual',
                  value_key: '',
                  value: mExpDisp,
                  masked: !(isDebugRevealed || Boolean(appearance.manual_revealed)),
                },
                {
                  track: 'anal',
                  value_key: '',
                  value: aExpDisp,
                  masked: !(isDebugRevealed || Boolean(appearance.anal_revealed)),
                },
              ];

          if (hasSections && intSec.anatomy && !anat) {
            return renderBulletPoints(
              intSec.anatomy.map(line => {
                if (!isMaleNpc && /breast size.*unknown/i.test(line) && bTitle) {
                  return `• **Breast Size**: ${bTitle}`;
                }
                return line;
              }),
              t
            );
          }

          const primLabel = anat?.primary_label_key === 'penis_size_plain' || isMaleNpc
            ? t('contacts.penis_size_plain', 'Penis Size')
            : t('contacts.breast_size_plain', 'Breast Size');
          const primVal = anat
            ? (anat.primary_masked ? '' : formatTitle(anat.primary_value))
            : sizeDisplay;
          const tactileVal = anat
            ? (anat.tactile_feature ? formatAssetTexture(anat.tactile_feature, isMaleNpc, t) : '')
            : (appearance.asset_texture ? formatAssetTexture(appearance.asset_texture, isMaleNpc, t) : '');
          const tactileMasked = Boolean(anat?.tactile_masked);
          const rearHidden = anat ? Boolean(anat.rear_hidden) : (feralRearExcluded || !appearance.rear_size);
          const rearVal = anat
            ? (anat.rear_masked ? '' : (formatFusedRear(anat.rear_value, anat.rear_feature, t).label || formatTitle(anat.rear_value)))
            : (!rearHidden
                ? ((isDebugRevealed || isIntimateRevealed)
                    ? (formatFusedRear(appearance.rear_size, appearance.rear_texture, t).label || formatTitle(appearance.rear_size))
                    : (formatFusedRear(stripRearTextureFromSizeClient(appearance.rear_size), '', t).sizeOnly || stripRearTextureFromSizeClient(appearance.rear_size)))
                : '');
          const rearFeatVal = anat
            ? (anat.rear_feature ? formatFusedRear(anat.rear_value, anat.rear_feature, t).textureOnly : '')
            : (!rearHidden && appearance.rear_texture && (isDebugRevealed || isIntimateRevealed)
                ? formatFusedRear(appearance.rear_size, appearance.rear_texture, t).textureOnly
                : '');
          const rearFeatMasked = Boolean(anat?.rear_feature_masked);

          return (
            <div className="space-y-1.5 text-xs">
              <dl className="space-y-0.5">
                <div className="hk-flat-row items-start">
                  <dt className="w-24 shrink-0 text-gray-300 font-medium leading-snug">{primLabel}</dt>
                  <dd className="min-w-0 flex-1 text-gray-100 leading-snug">
                    {primVal ? primVal : <span className="text-gray-400 italic">{anat?.primary_masked ? t('social.masked_slot', '???') : t('common.unknown', 'Unknown')}</span>}
                  </dd>
                </div>
                {(tactileVal || tactileMasked) && (
                  <div className="hk-flat-row items-start">
                    <dt className="w-24 shrink-0 text-gray-300 font-medium leading-snug">{t('contacts.tactile_feature', 'Tactile Feature')}</dt>
                    <dd className="min-w-0 flex-1 leading-snug">
                      {tactileMasked
                        ? <span className="text-gray-400 italic">{t('social.masked_slot', '???')}</span>
                        : <span className="text-pink-200 font-medium">{tactileVal}</span>}
                    </dd>
                  </div>
                )}
                {!rearHidden && (
                  <div className="hk-flat-row items-start">
                    <dt className="w-24 shrink-0 text-gray-300 font-medium leading-snug">{t('contacts.rear_size_plain', 'Rear')}</dt>
                    <dd className="min-w-0 flex-1 text-gray-100 leading-snug">
                      {rearVal ? rearVal : <span className="text-gray-400 italic">{t('social.masked_slot', '???')}</span>}
                    </dd>
                  </div>
                )}
                {(rearFeatVal || rearFeatMasked) && (
                  <div className="hk-flat-row items-start">
                    <dt className="w-24 shrink-0 text-gray-300 font-medium leading-snug">{t('contacts.rear_texture_label', 'Rear Feature')}</dt>
                    <dd className="min-w-0 flex-1 leading-snug">
                      {rearFeatMasked
                        ? <span className="text-gray-400 italic">{t('social.masked_slot', '???')}</span>
                        : <span className="text-pink-200 font-medium">{rearFeatVal}</span>}
                    </dd>
                  </div>
                )}
              </dl>

              <div className="space-y-0.5">
                <span className="text-[11px] font-semibold text-gray-300 uppercase tracking-wide block">
                  {t('contacts.experience_header', 'Experience')}
                </span>
                <div className="flex flex-wrap gap-1" data-testid="experience-chip-strip">
                  {expArr.map((entry) => {
                    const trkMeta = FIRST_TRACK_LABELS[entry.track] || { key: '', fallback: formatTitle(entry.track) };
                    const trkLabel = trkMeta.key ? t(trkMeta.key, trkMeta.fallback) : trkMeta.fallback;
                    const valLabel = entry.masked
                      ? t('social.masked_slot', '???')
                      : (entry.value_key ? t(`contacts.${entry.value_key}`, entry.value) : entry.value);
                    return (
                      <span
                        key={entry.track}
                        className="inline-flex items-center gap-1 px-1.5 py-px rounded-full text-[11px] border border-pink-500/30 bg-pink-950/25 leading-snug"
                      >
                        <span className="text-gray-300 font-medium">{trkLabel}:</span>
                        <span className={entry.masked ? 'text-gray-400 italic' : 'text-gray-100 font-semibold'}>
                          {valLabel}
                        </span>
                      </span>
                    );
                  })}
                </div>
              </div>
            </div>
          );
        })()}
      </section>

      <section className="hk-flat-section space-y-1">
        {(() => {
          const comfortBadgeMap = {
            warming_up: t('contacts.comfortWarmingUp', 'Warming Up With You'),
            trusting_private: t('contacts.comfortTrustingPrivate', 'Trusting in Private'),
            deeply_bonded: t('contacts.comfortDeeplyBonded', 'Deeply Bonded'),
          };
          const contrastLabelMap = {
            hidden_fire: t('contacts.contrastHiddenFire', 'Hidden Fire'),
            all_talk_tease: t('contacts.contrastAllTalkTease', 'All-Talk Tease'),
          };
          const comfortObj = structured?.with_you_comfort || null;
          const contrastObj = structured?.openness_contrast || null;
          const comfortText = comfortObj?.badge_key ? (comfortBadgeMap[comfortObj.badge_key] || comfortObj.badge_label) : '';
          const contrastText = contrastObj?.archetype ? (contrastLabelMap[contrastObj.archetype] || contrastObj.label) : '';

          const dynSecLines = hasSections && Array.isArray(intSec.dynamic) ? intSec.dynamic : [];
          const rawDemSec = extractSectionAxisValue(dynSecLines, 'Demeanor');
          const rawDynSec = extractSectionAxisValue(dynSecLines, 'Dynamic');
          const rawOpenSec = extractSectionAxisValue(dynSecLines, 'Openness');

          const demMasked = !isDebugRevealed && (Boolean(structured?.demeanor?.masked) || rawDemSec === '???');
          const demRaw =
            (structured?.demeanor && !structured.demeanor.masked && (structured.demeanor.label || structured.demeanor.id)) ||
            appearance.intimate_demeanor ||
            (!isMaskedAxisValue(rawDemSec) ? rawDemSec : '') ||
            '';
          const demId = !demMasked ? (structured?.demeanor?.id || npc?.demeanor_id || '') : '';
          const demRevealed =
            !demMasked &&
            (isDebugRevealed ||
              Boolean(appearance.demeanor_revealed) ||
              Boolean(structured?.demeanor && !structured.demeanor.masked) ||
              Boolean(npc?.demeanor_id) ||
              Boolean(demRaw && !isMaskedAxisValue(demRaw)));
          const demParts = splitAxisDisplay(demRevealed ? resolveAxisDisplay(demRaw, demId, 'demeanor', t) : '');

          const dynMasked = !isDebugRevealed && (Boolean(structured?.dynamic?.masked) || rawDynSec === '???');
          const dynRaw =
            (structured?.dynamic && !structured.dynamic.masked && (structured.dynamic.label || structured.dynamic.id)) ||
            appearance.intimate_dynamic ||
            appearance.dynamic ||
            (!isMaskedAxisValue(rawDynSec) ? rawDynSec : '') ||
            '';
          const dynId = !dynMasked ? (structured?.dynamic?.id || npc?.dynamic_id || '') : '';
          const dynRevealed =
            !dynMasked &&
            (isDebugRevealed ||
              Boolean(appearance.dynamic_revealed) ||
              Boolean(structured?.dynamic && !structured.dynamic.masked) ||
              Boolean(npc?.dynamic_id) ||
              Boolean(dynRaw && !isMaskedAxisValue(dynRaw)));
          const dynParts = splitAxisDisplay(dynRevealed ? resolveAxisDisplay(dynRaw, dynId, 'dynamic', t) : '');

          const openMasked = !isDebugRevealed && (Boolean(structured?.openness?.masked) || rawOpenSec === '???');
          const rawOpennessDisplay =
            (structured?.openness && !structured.openness.masked && (structured.openness.label || structured.openness.tier || structured.openness.id)) ||
            appearance.erotic_openness ||
            appearance.openness ||
            (!isMaskedAxisValue(rawOpenSec) ? rawOpenSec : '') ||
            '';
          const openId = !openMasked ? (structured?.openness?.tier || structured?.openness?.id || npc?.openness_id || '') : '';
          const opennessRevealed =
            !openMasked &&
            (isDebugRevealed ||
              Boolean(appearance.openness_revealed) ||
              Boolean(structured?.openness && structured.openness.masked === false) ||
              Boolean(npc?.openness_id) ||
              Boolean(rawOpennessDisplay && !isMaskedAxisValue(rawOpennessDisplay)));
          const openParts = splitAxisDisplay(opennessRevealed ? resolveAxisDisplay(rawOpennessDisplay, openId, 'openness', t) : '');

          const extraDynamicLines = dynSecLines.filter((line) => {
            const s = String(line || '');
            return !s.includes('**Demeanor**') && !s.includes('**Dynamic**') && !s.includes('**Openness**');
          });

          return (
            <>
              <span className="text-xs font-bold text-purple-400 uppercase tracking-wider flex items-center gap-1.5">
                {t('contacts.demeanor_dynamic', '🎭 Demeanor & Dynamic')}
              </span>

              <dl className="space-y-0.5 text-xs">
                <div className="hk-flat-row items-start">
                  <dt className="w-20 shrink-0 text-gray-300 font-medium leading-snug">{t('contacts.demeanor', 'Demeanor')}</dt>
                  <dd className="min-w-0 flex-1 leading-snug">
                    {demParts.title ? (
                      <>
                        <strong className="text-gray-100 font-semibold">{demParts.title}</strong>
                        {demParts.detail && <span className="text-gray-300"> — {demParts.detail}</span>}
                      </>
                    ) : (
                      <span className="text-gray-400 italic">{demMasked ? t('social.masked_slot', '???') : t('common.unknown', 'Unknown')}</span>
                    )}
                  </dd>
                </div>
                <div className="hk-flat-row items-start">
                  <dt className="w-20 shrink-0 text-gray-300 font-medium leading-snug">{t('contacts.dynamic', 'Dynamic')}</dt>
                  <dd className="min-w-0 flex-1 leading-snug">
                    {dynParts.title ? (
                      <>
                        <strong className="text-gray-100 font-semibold">{dynParts.title}</strong>
                        {dynParts.detail && <span className="text-gray-300"> — {dynParts.detail}</span>}
                      </>
                    ) : (
                      <span className="text-gray-400 italic">{dynMasked ? t('social.masked_slot', '???') : t('common.unknown', 'Unknown')}</span>
                    )}
                  </dd>
                </div>
                <div className="hk-flat-row items-start">
                  <dt className="w-20 shrink-0 text-gray-300 font-medium leading-snug">{t('contacts.openness', 'Openness')}</dt>
                  <dd className="min-w-0 flex-1 space-y-1 leading-snug">
                    <div>
                      {openParts.title ? (
                        <>
                          <strong className="text-gray-100 font-semibold">{openParts.title}</strong>
                          {openParts.detail && <span className="text-gray-300"> — {openParts.detail}</span>}
                        </>
                      ) : (
                        <span className="text-gray-400 italic">{openMasked ? t('social.masked_slot', '???') : t('common.unknown', 'Unknown')}</span>
                      )}
                    </div>
                    {opennessRevealed && (comfortText || contrastText) && (
                      <div className="flex flex-wrap items-center gap-1">
                        {comfortText && (
                          <span className="inline-flex items-center px-1.5 py-px rounded-full text-[11px] bg-emerald-950/60 text-emerald-200 border border-emerald-500/35">
                            {comfortText}
                          </span>
                        )}
                        {contrastText && (
                          <span className="inline-flex items-center px-1.5 py-px rounded-full text-[11px] bg-fuchsia-950/60 text-fuchsia-200 border border-fuchsia-500/35">
                            {contrastText}
                          </span>
                        )}
                      </div>
                    )}
                  </dd>
                </div>
              </dl>
              {extraDynamicLines.length > 0 && renderBulletPoints(extraDynamicLines, t)}
            </>
          );
        })()}
      </section>

      <section className="hk-flat-section space-y-1">
        <span className="text-xs font-bold text-indigo-300 uppercase tracking-wider block flex items-center gap-1.5">
          {t('contacts.undergarments_header', 'Undergarments')}
        </span>
        {structured?.undergarments ? (
          <dl className="space-y-0.5 text-xs">
            {Boolean(structured.undergarments.bra) && (
              <div className="hk-flat-row items-start">
                <dt className="w-24 shrink-0 text-gray-300 font-medium leading-snug">{t('contacts.bra', 'Bra')}</dt>
                <dd className="min-w-0 flex-1 text-gray-200 leading-snug">
                  {structured.undergarments.bra_masked
                    ? <span className="text-gray-400 italic">{t('social.masked_slot', '???')}</span>
                    : structured.undergarments.bra}
                </dd>
              </div>
            )}
            <div className="hk-flat-row items-start">
              <dt className="w-24 shrink-0 text-gray-300 font-medium leading-snug">{t('contacts.underwear', 'Underwear')}</dt>
              <dd className="min-w-0 flex-1 text-gray-200 leading-snug">
                {structured.undergarments.underwear_masked
                  ? <span className="text-gray-400 italic">{t('social.masked_slot', '???')}</span>
                  : structured.undergarments.underwear}
              </dd>
            </div>
          </dl>
        ) : hasSections && intSec.undergarments ? (
          renderBulletPoints(intSec.undergarments, t)
        ) : (
          <dl className="space-y-0.5 text-xs">
            {(showBreastFallback || Boolean(braVal)) && (
              <div className="hk-flat-row items-start">
                <dt className="w-24 shrink-0 text-gray-300 font-medium leading-snug">{t('contacts.bra', 'Bra')}</dt>
                <dd className="min-w-0 flex-1 text-gray-200 leading-snug">
                  {(isDebugRevealed || Boolean(appearance.underwear_revealed)) && braVal
                    ? braVal
                    : <span className="text-gray-400 italic">{t('common.unknown', 'Unknown')}</span>}
                </dd>
              </div>
            )}
            <div className="hk-flat-row items-start">
              <dt className="w-24 shrink-0 text-gray-300 font-medium leading-snug">{t('contacts.underwear', 'Underwear')}</dt>
              <dd className="min-w-0 flex-1 text-gray-200 leading-snug">
                {(isDebugRevealed || Boolean(appearance.underwear_revealed)) && undVal
                  ? undVal
                  : <span className="text-gray-400 italic">{t('common.unknown', 'Unknown')}</span>}
              </dd>
            </div>
          </dl>
        )}
      </section>

      <section className="hk-flat-section">
        <span className="text-xs font-bold text-pink-400 uppercase tracking-wider block mb-1 flex items-center gap-1.5">
          {t('contacts.sensitive_spots_header', '🌸 Sensitive Spots')}
        </span>
        {Array.isArray(structured?.sensitive_spots) && structured.sensitive_spots.length > 0 ? (
          <PillList
            items={structured.sensitive_spots}
            pillClass="bg-pink-950/50 text-pink-200 border-pink-700/50"
            t={t}
          />
        ) : hasSections && (intSec.sensitive_spots || intSec.sensitivities) ? (
          renderBulletPoints(
            (intSec.sensitive_spots || (Array.isArray(intSec.sensitivities) ? intSec.sensitivities.filter(s => typeof s === 'string' && s.toLowerCase().includes('sensitive spot')) : [])).map(stripItemTags),
            t
          )
        ) : (
          <div className="text-xs text-gray-300 leading-relaxed">
            • <strong className="text-gray-100">{t('contacts.sensitive_spots', 'Sensitive Spots')}</strong>:{' '}
            {(isDebugRevealed || Boolean(appearance.sensitive_spots_revealed)) && appearance.sensitive_spots
              ? stripItemTags(appearance.sensitive_spots)
              : <span className="text-gray-400 italic">{t('common.unknown', 'Unknown')}</span>}
          </div>
        )}
      </section>

      <section className="hk-flat-section space-y-1.5" data-testid="intimate-preferences-section">
        <span className="text-xs font-bold text-amber-300 uppercase tracking-wider flex items-center gap-1.5">
          <Flame size={12} className="text-amber-300 shrink-0" aria-hidden="true" />
          <span>{t('contacts.intimate_preferences_header', 'Intimate Preferences')}</span>
        </span>
        {(() => {
          const prefsObj =
            structured?.preferences &&
            (Array.isArray(structured.preferences.likes) || Array.isArray(structured.preferences.limits))
              ? structured.preferences
              : synthesizeLegacyPreferences(structured);

          if (prefsObj) {
            const prefLikes = (Array.isArray(prefsObj.likes) ? prefsObj.likes : [])
              .filter((it) => !(it && typeof it === 'object' && (it.domain === 'body' || it.is_body) && it.id && !INTIMATE_BODY_PREF_SET.has(String(it.id).trim().toLowerCase())));
            const prefLimits = (Array.isArray(prefsObj.limits) ? prefsObj.limits : [])
              .filter((it) => !(it && typeof it === 'object' && (it.domain === 'body' || it.is_body) && it.id && !INTIMATE_BODY_PREF_SET.has(String(it.id).trim().toLowerCase())));
            const seenBodyLikeIds = new Set(
              prefLikes
                .filter((it) => it && typeof it === 'object' && (it.domain === 'body' || it.is_body) && it.id)
                .map((it) => String(it.id).toLowerCase())
            );
            for (const bk of bodyLikes) {
              const bkl = String(bk || '').trim().toLowerCase();
              if (bkl && !seenBodyLikeIds.has(bkl)) {
                seenBodyLikeIds.add(bkl);
                prefLikes.push({
                  id: bkl,
                  label: formatBodyPreferenceLabel(bkl, t),
                  domain: 'body',
                  is_body: true,
                  is_kink: false,
                  curious: false,
                  masked: false,
                });
              }
            }
            const seenBodyLimitIds = new Set(
              prefLimits
                .filter((it) => it && typeof it === 'object' && (it.domain === 'body' || it.is_body) && it.id)
                .map((it) => String(it.id).toLowerCase())
            );
            for (const bd of bodyDislikes) {
              const bdl = String(bd || '').trim().toLowerCase();
              if (bdl && !seenBodyLimitIds.has(bdl)) {
                seenBodyLimitIds.add(bdl);
                prefLimits.push({
                  id: bdl,
                  label: formatBodyPreferenceLabel(bdl, t),
                  domain: 'body',
                  is_body: true,
                  severity: 'dislike',
                  masked: false,
                });
              }
            }
            const anyRevealed = Boolean(isDebugRevealed || (appearance.turn_ons_revealed && appearance.turn_offs_revealed && appearance.act_preferences_revealed));

            return (
              <div className="space-y-1.5 text-xs">
                {prefLikes.length > 0 && (
                  <div>
                    <span className="text-[11px] font-semibold text-emerald-300 block">
                      {t('contacts.pref_likes_label', 'Likes')}
                    </span>
                    <PillList
                      items={prefLikes}
                      t={t}
                      getPillClass={(it) => (
                        it?.is_kink
                          ? 'bg-fuchsia-950/60 text-fuchsia-200 border-fuchsia-500/60 font-semibold'
                          : (it?.domain === 'body' || it?.is_body)
                            ? 'bg-teal-950/45 text-teal-200 border-teal-600/45'
                            : 'bg-emerald-950/40 text-emerald-200 border-emerald-700/40'
                      )}
                      renderLead={(it) => (
                        it?.is_kink
                          ? <Flame size={11} className="text-fuchsia-300 shrink-0" aria-hidden="true" />
                          : (it?.domain === 'body' || it?.is_body)
                            ? <User size={11} className="text-teal-300 shrink-0" aria-hidden="true" />
                            : null
                      )}
                      renderExtra={(it) => (
                        it?.curious ? (
                          <span className="ml-1 px-1.5 py-0.5 rounded bg-amber-900/60 text-amber-200 border border-amber-600/50 text-[11px] font-medium">
                            {t('contacts.curious_badge', 'Curious')}
                          </span>
                        ) : null
                      )}
                    />
                  </div>
                )}
                {prefLimits.length > 0 && (
                  <div>
                    <span className="text-[11px] font-semibold text-rose-300 block">
                      {t('contacts.pref_dislikes_label', 'Dislikes & Turn-Offs')}
                    </span>
                    <PillList
                      items={prefLimits}
                      t={t}
                      getPillClass={(it) => (
                        (it?.domain === 'body' || it?.is_body)
                          ? 'bg-rose-950/45 text-rose-200 border-rose-600/45'
                          : 'bg-rose-950/40 text-rose-200 border-rose-700/40'
                      )}
                      renderLead={(it) => (
                        (it?.domain === 'body' || it?.is_body)
                          ? <User size={11} className="text-rose-300 shrink-0" aria-hidden="true" />
                          : null
                      )}
                    />
                  </div>
                )}
                {prefLikes.length === 0 && prefLimits.length === 0 && anyRevealed && (
                  <div className="space-y-1 text-gray-300 leading-relaxed text-xs">
                    <div>• <strong className="text-gray-100">{t('contacts.pref_likes_label', 'Likes')}</strong>: <span className="text-gray-400">{t('common.none', 'None')}</span></div>
                    <div>• <strong className="text-rose-300">{t('contacts.pref_dislikes_label', 'Dislikes & Turn-Offs')}</strong>: <span className="text-gray-400">{t('common.none', 'None')}</span></div>
                  </div>
                )}
              </div>
            );
          }

          if (hasSections && (intSec.desires_and_turn_offs || intSec.act_preferences || intSec.sensitivities)) {
            const mergedLines = [
              ...(Array.isArray(intSec.desires_and_turn_offs)
                ? intSec.desires_and_turn_offs
                : (Array.isArray(intSec.sensitivities) ? intSec.sensitivities.filter(s => typeof s === 'string' && !s.toLowerCase().includes('sensitive spot')) : [])),
              ...(Array.isArray(intSec.act_preferences) ? intSec.act_preferences : []),
            ].map(stripItemTags);
            return renderBulletPoints(mergedLines, t);
          }

          const fallbackLikeParts = [
            ...(isDebugRevealed || Boolean(appearance.turn_ons_revealed || appearance.act_preferences_revealed)
              ? [appearance.desires_and_kinks || appearance.turn_ons, appearance.act_likes].flat().filter(Boolean)
              : []),
            ...bodyLikes.map((k) => formatBodyPreferenceLabel(k, t)),
          ];
          const fallbackLimitParts = [
            ...(isDebugRevealed || Boolean(appearance.turn_offs_revealed || appearance.act_preferences_revealed)
              ? [appearance.turn_offs, appearance.act_dislikes].flat().filter(Boolean)
              : []),
            ...bodyDislikes.map((k) => formatBodyPreferenceLabel(k, t)),
          ];

          return (
            <dl className="space-y-0.5 text-xs">
              <div className="hk-flat-row items-start">
                <dt className="w-28 shrink-0 text-gray-300 font-medium leading-snug">{t('contacts.pref_likes_label', 'Likes')}</dt>
                <dd className="min-w-0 flex-1 text-gray-200 leading-snug">
                  {fallbackLikeParts.length > 0
                    ? stripItemTags(fallbackLikeParts.join(', '))
                    : <span className="text-gray-400 italic">{t('common.unknown', 'Unknown')}</span>}
                </dd>
              </div>
              <div className="hk-flat-row items-start">
                <dt className="w-28 shrink-0 text-gray-300 font-medium leading-snug">{t('contacts.pref_dislikes_label', 'Dislikes & Turn-Offs')}</dt>
                <dd className="min-w-0 flex-1 text-gray-200 leading-snug">
                  {fallbackLimitParts.length > 0
                    ? stripItemTags(fallbackLimitParts.join(', '))
                    : <span className="text-gray-400 italic">{t('common.unknown', 'Unknown')}</span>}
                </dd>
              </div>
            </dl>
          );
        })()}
      </section>

      {hasSharedLedger && (
        <section className="hk-flat-section space-y-1">
          <span className="text-xs font-bold text-pink-300 uppercase tracking-wider flex items-center gap-1.5">
            <Heart size={12} className="text-pink-400" />
            <span>{t('contacts.shared_with_you_header', 'Shared With You')}</span>
          </span>
          <div className="flex flex-wrap items-center gap-3 text-xs text-gray-200">
            <span>
              <strong className="text-pink-200">{sharedStats.shared_encounters || 0}</strong>{' '}
              {t('contacts.shared_encounters_label', 'Shared Encounters')}
            </span>
            <span>
              <strong className="text-pink-200">{sharedStats.partner_climaxes || 0}</strong>{' '}
              {t('contacts.partner_climaxes_label', 'Partner Climaxes')}
            </span>
          </div>
          {Array.isArray(sharedStats.firsts_badges) && sharedStats.firsts_badges.length > 0 && (
            <div className="flex flex-wrap gap-1 pt-0.5">
              {sharedStats.firsts_badges.map((trk) => {
                const trkMeta = FIRST_TRACK_LABELS[trk] || { key: '', fallback: trk };
                const trkLabel = trkMeta.key ? t(trkMeta.key, trkMeta.fallback) : trkMeta.fallback;
                return (
                  <span
                    key={`ft-${trk}`}
                    className="inline-flex items-center px-1.5 py-px rounded-full text-[11px] font-semibold bg-pink-950/70 text-pink-200 border border-pink-500/50"
                  >
                    {t('contacts.first_together_badge', 'First {{track}} Together', { track: trkLabel })}
                  </span>
                );
              })}
            </div>
          )}
        </section>
      )}

      {((!compact && !isHistoryUnlocked) || hasHistoryEntries) && (
        <section className="hk-flat-section space-y-1">
          <span className="text-xs font-bold text-gray-200 uppercase tracking-wider block mb-0.5">
            {t('contacts.past_intimate_history', 'Past Intimate History')}
          </span>
          {!compact && !isHistoryUnlocked ? (
            <p className="text-gray-400 italic text-xs leading-relaxed">
              {t('contacts.locked_intimate_history', '🔒 Locked — Discover naturally through conversation or shared intimacy.')}
            </p>
          ) : (
            (() => {
              const rawEntries = (npc.past_intimate_entries && npc.past_intimate_entries.length > 0)
                ? npc.past_intimate_entries
                : Array.isArray(npc.past_intimate_history)
                  ? npc.past_intimate_history
                  : [npc.past_intimate_history];
              const renderHistoryLine = (entryText, idx) => {
                const txt = String(entryText || '').trim();
                const low = txt.toLowerCase();
                let badgeMeta = null;
                if (low.includes('secret affair') || low.includes("behind partner's back")) {
                  badgeMeta = { label: t('contacts.partner_context_affair', 'Secret Affair'), cls: 'bg-rose-950/60 text-rose-200 border-rose-700/50' };
                } else if (low.includes('casual hookup')) {
                  badgeMeta = { label: t('contacts.partner_context_hookup', 'Casual Hookup'), cls: 'bg-amber-950/60 text-amber-200 border-amber-700/50' };
                } else if (/\bfwb\b/i.test(low) || low.includes('friends with benefits') || low.includes('friends-with-benefits')) {
                  badgeMeta = { label: t('contacts.partner_context_fwb', 'FWB'), cls: 'bg-purple-950/60 text-purple-200 border-purple-700/50' };
                } else if (low.includes('current partner')) {
                  badgeMeta = { label: t('contacts.partner_context_current', 'Current Partner'), cls: 'bg-emerald-950/60 text-emerald-200 border-emerald-700/50' };
                } else if (low.includes('ex-partner') || low.includes('during a past relationship') || low.includes('during a relationship')) {
                  badgeMeta = { label: t('contacts.partner_context_ex', 'Ex-Partner'), cls: 'bg-pink-950/60 text-pink-200 border-pink-700/50' };
                }
                return (
                  <div key={idx} className="flex flex-wrap items-baseline gap-1.5 text-gray-200 italic text-xs leading-snug">
                    <span>• {txt}</span>
                    {badgeMeta && (
                      <span className={`not-italic inline-flex items-center px-1.5 py-0.5 rounded text-[11px] font-medium border ${badgeMeta.cls}`}>
                        {badgeMeta.label}
                      </span>
                    )}
                  </div>
                );
              };
              return <div className="space-y-0.5">{rawEntries.map(renderHistoryLine)}</div>;
            })()
          )}
        </section>
      )}

      {!compact && sharedMilestones.length > 0 && (
        <section className="hk-flat-section space-y-1">
          <span className="text-xs font-bold text-pink-400 uppercase tracking-wider flex items-center gap-1.5">
            <Sparkles size={12} />
            <span>{t('contacts.romantic_milestones', 'Shared Romantic Milestones')}</span>
          </span>
          <div className="space-y-0.5">
            {sharedMilestones.map((m, idx) => (
              <p key={idx} className="text-xs text-pink-200 leading-snug italic">
                • {typeof m === 'string' ? m : (m.summary || m.event)}
              </p>
            ))}
          </div>
        </section>
      )}
    </div>
  );
};

export default IntimateDossierPanel;

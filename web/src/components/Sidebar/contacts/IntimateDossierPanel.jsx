import { Flame, Heart, Sparkles } from 'lucide-react';
import {
  formatAssetTexture,
  formatBodyPreferenceLabel,
  formatFusedRear,
  isFemaleGender,
  isFeralRearExcluded,
  isMaleGender,
  stripRearTextureFromSizeClient,
} from '../../../utils/anatomyOptions';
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

const PillList = ({ items = [], pillClass = '', t, renderExtra = null }) => {
  if (!items || items.length === 0) return null;
  const maskedLabel = t('social.masked_slot', '???');
  return (
    <div className="flex flex-wrap gap-1.5 mt-1">
      {items.map((item, idx) => {
        const isObj = typeof item === 'object' && item !== null;
        const isMasked = isObj ? Boolean(item.masked || item.label === '???') : item === '???';
        const label = isObj ? stripItemTags(item.label) : stripItemTags(item);
        if (!label && !isMasked) return null;
        if (isMasked) {
          return (
            <span
              key={`m-${idx}`}
              className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] bg-black/40 text-gray-500 border border-gray-700/40 italic"
            >
              {maskedLabel}
            </span>
          );
        }
        return (
          <span
            key={`${label}-${idx}`}
            className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] border ${pillClass}`}
          >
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

  const rawBodyLikes = Array.isArray(appearance.body_likes) ? appearance.body_likes : [];
  const rawBodyDislikes = Array.isArray(appearance.body_dislikes) ? appearance.body_dislikes : [];
  const filterFallbackBodyPrefs = (list) => {
    if (feralRearExcluded) return [];
    if (isDebugRevealed || Boolean(appearance.body_preferences_revealed || npc?.body_preferences_revealed)) return list;
    return [];
  };
  const bodyLikes = structured?.body_likes ?? filterFallbackBodyPrefs(rawBodyLikes);
  const bodyDislikes = structured?.body_dislikes ?? filterFallbackBodyPrefs(rawBodyDislikes);

  const hasSharedLedger = Boolean(
    isNsfw &&
    sharedStats &&
    ((Number(sharedStats.shared_encounters) || 0) > 0 ||
      (Number(sharedStats.partner_climaxes) || 0) > 0 ||
      (Array.isArray(sharedStats.firsts_badges) && sharedStats.firsts_badges.length > 0))
  );

  return (
    <div className={compact ? 'space-y-2.5 text-[11px]' : 'space-y-3'}>
      {isNsfw && chemistry?.has_any && (
        <div className="bg-gradient-to-br from-pink-950/40 via-purple-950/30 to-black/50 border border-pink-700/40 rounded-lg p-2.5 space-y-1.5">
          <span className="text-[11px] font-bold text-pink-300 uppercase tracking-wider flex items-center gap-1.5">
            <Sparkles size={12} className="text-pink-400" />
            <span>{t('contacts.chemistry_synergy_header', 'Chemistry & Synergy')}</span>
          </span>
          {chemistry.best_approach && (
            <p className="text-xs text-gray-200 leading-relaxed">{chemistry.best_approach}</p>
          )}
          {Array.isArray(chemistry.body_match) && chemistry.body_match.length > 0 && (
            <div className="flex flex-wrap items-center gap-1 pt-0.5">
              <span className="text-[10px] text-gray-400 mr-1">{t('contacts.chemistry_body_match', 'Physique')}:</span>
              {chemistry.body_match.map((tag, i) => (
                <span key={`bm-${i}`} className="px-1.5 py-0.5 rounded bg-purple-950/60 border border-purple-700/40 text-purple-200 text-[10px]">
                  {tag}
                </span>
              ))}
            </div>
          )}
          {Array.isArray(chemistry.act_alignment) && chemistry.act_alignment.length > 0 && (
            <div className="flex flex-wrap items-center gap-1">
              <span className="text-[10px] text-gray-400 mr-1">{t('contacts.chemistry_act_alignment', 'Synergy')}:</span>
              {chemistry.act_alignment.map((tag, i) => (
                <span key={`aa-${i}`} className="px-1.5 py-0.5 rounded bg-emerald-950/50 border border-emerald-700/40 text-emerald-200 text-[10px]">
                  {tag}
                </span>
              ))}
            </div>
          )}
          {Array.isArray(chemistry.watch_out) && chemistry.watch_out.length > 0 && (
            <div className="flex flex-wrap items-center gap-1">
              <span className="text-[10px] text-gray-400 mr-1">{t('contacts.chemistry_watch_out', 'Avoid')}:</span>
              {chemistry.watch_out.map((tag, i) => (
                <span key={`wo-${i}`} className="px-1.5 py-0.5 rounded bg-red-950/50 border border-red-800/40 text-red-200 text-[10px]">
                  {tag}
                </span>
              ))}
            </div>
          )}
        </div>
      )}

      <div>
        <span className="text-xs font-bold text-pink-400 uppercase tracking-wider block mb-1.5 flex items-center gap-1.5">
          {t('contacts.anatomy_experience', '🔞 Anatomy & Experience')}
        </span>
        {hasSections && intSec.anatomy ? (
          renderBulletPoints(
            intSec.anatomy.map(line => {
              if (!isMaleNpc && /breast size.*unknown/i.test(line) && bTitle) {
                return `• **Breast Size**: ${bTitle}`;
              }
              return line;
            }),
            t
          )
        ) : (
          <div className="space-y-1 text-gray-300 leading-relaxed">
            <div>
              • <strong className="text-gray-100">{isMaleNpc ? t('contacts.penis_size_plain', 'Penis Size') : t('contacts.breast_size_plain', 'Breast Size')}</strong>: {sizeDisplay}
            </div>
            {appearance.asset_texture && (
              <div>
                • <strong className="text-gray-100">{t('contacts.tactile_feature', 'Tactile Feature')}</strong>:{' '}
                <span className="text-pink-300 font-medium">{formatAssetTexture(appearance.asset_texture, isMaleNpc, t)}</span>
              </div>
            )}
            {!feralRearExcluded && appearance.rear_size && (
              <div>
                • <strong className="text-gray-100">{t('contacts.rear_size_plain', 'Rear')}</strong>:{' '}
                {(isDebugRevealed || isIntimateRevealed)
                  ? (formatFusedRear(appearance.rear_size, appearance.rear_texture, t).label || formatTitle(appearance.rear_size))
                  : (formatFusedRear(stripRearTextureFromSizeClient(appearance.rear_size), '', t).sizeOnly || stripRearTextureFromSizeClient(appearance.rear_size))}
              </div>
            )}
            {!feralRearExcluded && appearance.rear_texture && (isDebugRevealed || isIntimateRevealed) && (
              <div>
                • <strong className="text-gray-100">{t('contacts.rear_texture_label', 'Rear Feature')}</strong>:{' '}
                <span className="text-pink-300 font-medium">{formatFusedRear(appearance.rear_size, appearance.rear_texture, t).textureOnly}</span>
              </div>
            )}
            <div>• <strong className="text-gray-100">{t('contacts.intercourse', 'Intercourse')}</strong>: {iExpDisp}</div>
            <div>• <strong className="text-gray-100">{t('contacts.oral_intimacy', 'Oral Intimacy')}</strong>: {oExpDisp}</div>
            <div>• <strong className="text-gray-100">{t('contacts.manual_intimacy', 'Manual Intimacy')}</strong>: {mExpDisp}</div>
            <div>• <strong className="text-gray-100">{t('contacts.anal_intimacy', 'Anal Intimacy')}</strong>: {aExpDisp}</div>
          </div>
        )}
      </div>

      <div className="pt-2 border-t border-fantasy-border/30">
        <span className="text-xs font-bold text-purple-400 uppercase tracking-wider block mb-1.5 flex items-center gap-1.5">
          {t('contacts.demeanor_dynamic', '🎭 Demeanor & Dynamic')}
        </span>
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
          const demDisplay = demRevealed ? resolveAxisDisplay(demRaw, demId, 'demeanor', t) : '';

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
          const dynDisplay = dynRevealed ? resolveAxisDisplay(dynRaw, dynId, 'dynamic', t) : '';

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
          const opennessDisplay = opennessRevealed ? resolveAxisDisplay(rawOpennessDisplay, openId, 'openness', t) : '';

          const extraDynamicLines = dynSecLines.filter((line) => {
            const s = String(line || '');
            return !s.includes('**Demeanor**') && !s.includes('**Dynamic**') && !s.includes('**Openness**');
          });

          return (
            <div className="space-y-1 text-gray-300 leading-relaxed">
              <div className="flex flex-wrap items-baseline gap-x-1.5 gap-y-0.5">
                <span>• <strong className="text-gray-100">{t('contacts.demeanor', 'Demeanor')}</strong>:</span>
                {demDisplay
                  ? <span>{demDisplay}</span>
                  : <span className="text-gray-500 italic">{demMasked ? t('social.masked_slot', '???') : t('common.unknown', 'Unknown')}</span>}
              </div>
              <div className="flex flex-wrap items-baseline gap-x-1.5 gap-y-0.5">
                <span>• <strong className="text-gray-100">{t('contacts.dynamic', 'Dynamic')}</strong>:</span>
                {dynDisplay
                  ? <span>{dynDisplay}</span>
                  : <span className="text-gray-500 italic">{dynMasked ? t('social.masked_slot', '???') : t('common.unknown', 'Unknown')}</span>}
              </div>
              <div className="flex flex-wrap items-center gap-1.5 mt-0.5 text-gray-300 leading-relaxed">
                <span>• <strong className="text-gray-100">{t('contacts.openness', 'Openness')}</strong>:</span>
                {opennessDisplay
                  ? <span>{opennessDisplay}</span>
                  : <span className="text-gray-500 italic">{openMasked ? t('social.masked_slot', '???') : t('common.unknown', 'Unknown')}</span>}
                {opennessRevealed && comfortText && (
                  <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] bg-emerald-950/60 text-emerald-200 border border-emerald-500/35">
                    {comfortText}
                  </span>
                )}
                {opennessRevealed && contrastText && (
                  <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] bg-fuchsia-950/60 text-fuchsia-200 border border-fuchsia-500/35">
                    {contrastText}
                  </span>
                )}
              </div>
              {extraDynamicLines.length > 0 && renderBulletPoints(extraDynamicLines, t)}
            </div>
          );
        })()}
      </div>

      <div className="pt-2 border-t border-fantasy-border/30">
        <span className="text-xs font-bold text-indigo-400 uppercase tracking-wider block mb-1.5 flex items-center gap-1.5">
          {t('contacts.undergarments_header', '🩲 Undergarments')}
        </span>
        {structured?.undergarments ? (
          <div className="space-y-1 text-gray-300 leading-relaxed text-xs">
            {Boolean(structured.undergarments.bra) && (
              <div>
                • <strong className="text-gray-100">{t('contacts.bra', 'Bra')}</strong>:{' '}
                {structured.undergarments.bra_masked
                  ? <span className="text-gray-500 italic">{t('social.masked_slot', '???')}</span>
                  : structured.undergarments.bra}
              </div>
            )}
            <div>
              • <strong className="text-gray-100">{t('contacts.underwear', 'Underwear')}</strong>:{' '}
              {structured.undergarments.underwear_masked
                ? <span className="text-gray-500 italic">{t('social.masked_slot', '???')}</span>
                : structured.undergarments.underwear}
            </div>
          </div>
        ) : hasSections && intSec.undergarments ? (
          renderBulletPoints(intSec.undergarments, t)
        ) : (
          <div className="space-y-1 text-gray-300 leading-relaxed">
            {(showBreastFallback || Boolean(braVal)) && (
              <div>
                • <strong className="text-gray-100">{t('contacts.bra', 'Bra')}</strong>:{' '}
                {(isDebugRevealed || Boolean(appearance.underwear_revealed)) && braVal
                  ? braVal
                  : <span className="text-gray-500 italic">{t('common.unknown', 'Unknown')}</span>}
              </div>
            )}
            <div>
              • <strong className="text-gray-100">{t('contacts.underwear', 'Underwear')}</strong>:{' '}
              {(isDebugRevealed || Boolean(appearance.underwear_revealed)) && undVal
                ? undVal
                : <span className="text-gray-500 italic">{t('common.unknown', 'Unknown')}</span>}
            </div>
          </div>
        )}
      </div>

      <div className="pt-2 border-t border-fantasy-border/30">
        <span className="text-xs font-bold text-pink-400 uppercase tracking-wider block mb-1.5 flex items-center gap-1.5">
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
              : <span className="text-gray-500 italic">{t('common.unknown', 'Unknown')}</span>}
          </div>
        )}
      </div>

      <div className="pt-2 border-t border-fantasy-border/30 space-y-2">
        <span className="text-xs font-bold text-amber-400 uppercase tracking-wider block flex items-center gap-1.5">
          {t('contacts.desires_turnoffs_header', '🔥 Desires & Turn-Offs')}
        </span>
        {structured ? (
          <div className="space-y-2 text-xs">
            {Array.isArray(structured.desires) && structured.desires.length > 0 && (
              <div>
                <span className="text-[11px] font-semibold text-gray-200">{t('contacts.desires_label', 'Desires')}</span>
                <PillList
                  items={structured.desires}
                  pillClass="bg-amber-950/40 text-amber-200 border-amber-700/40"
                  t={t}
                />
              </div>
            )}
            {structured.active_kink && (
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="text-[11px] font-semibold text-fuchsia-300">{t('contacts.active_kink_label', 'Active Kink')}:</span>
                {structured.active_kink.masked ? (
                  <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] bg-black/40 text-gray-500 border border-gray-700/40 italic">
                    {t('social.masked_slot', '???')}
                  </span>
                ) : (
                  <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-fuchsia-950/60 text-fuchsia-200 border border-fuchsia-500/60 shadow-sm">
                    <Flame size={11} className="text-fuchsia-300" />
                    <span>{stripItemTags(structured.active_kink.label)}</span>
                  </span>
                )}
              </div>
            )}
            {Array.isArray(structured.turn_offs) && structured.turn_offs.length > 0 && (
              <div>
                <span className="text-[11px] font-semibold text-red-300">{t('contacts.turn_offs', 'Turn-Offs')}</span>
                <PillList
                  items={structured.turn_offs}
                  pillClass="bg-red-950/50 text-red-200 border-red-800/50"
                  t={t}
                />
              </div>
            )}
            {!structured.desires?.length && !structured.active_kink && !structured.turn_offs?.length && (isDebugRevealed || Boolean(appearance.turn_ons_revealed)) && (
              <div className="space-y-1 text-gray-300 leading-relaxed text-xs">
                <div>• <strong className="text-gray-100">{t('contacts.desires_label', 'Desires')}</strong>: <span className="text-gray-400">{t('common.none', 'None')}</span></div>
                <div>• <strong className="text-red-300">{t('contacts.turn_offs', 'Turn-Offs')}</strong>: <span className="text-gray-400">{t('common.none', 'None')}</span></div>
              </div>
            )}
          </div>
        ) : hasSections && (intSec.desires_and_turn_offs || intSec.sensitivities) ? (
          renderBulletPoints(
            (intSec.desires_and_turn_offs || (Array.isArray(intSec.sensitivities) ? intSec.sensitivities.filter(s => typeof s === 'string' && !s.toLowerCase().includes('sensitive spot')) : [])).map(stripItemTags),
            t
          )
        ) : (
          <div className="space-y-1 text-gray-300 leading-relaxed text-xs">
            <div>
              • <strong className="text-gray-100">{t('contacts.desires_kinks', 'Desires & Kinks')}</strong>:{' '}
              {(isDebugRevealed || Boolean(appearance.turn_ons_revealed)) && (appearance.desires_and_kinks || appearance.turn_ons)
                ? stripItemTags(
                    Array.isArray(appearance.desires_and_kinks || appearance.turn_ons)
                      ? (appearance.desires_and_kinks || appearance.turn_ons).join(', ')
                      : (appearance.desires_and_kinks || appearance.turn_ons)
                  )
                : <span className="text-gray-500 italic">{t('common.unknown', 'Unknown')}</span>}
            </div>
            <div>
              • <strong className="text-red-300">{t('contacts.turn_offs', 'Turn-Offs')}</strong>:{' '}
              {(isDebugRevealed || Boolean(appearance.turn_offs_revealed)) && appearance.turn_offs
                ? (Array.isArray(appearance.turn_offs) ? appearance.turn_offs.join(', ') : appearance.turn_offs)
                : <span className="text-gray-500 italic">{t('common.unknown', 'Unknown')}</span>}
            </div>
          </div>
        )}
        {(bodyLikes.length > 0 || bodyDislikes.length > 0) && (
          <div className="text-xs text-gray-300">
            • <strong className="text-amber-300">{t('contacts.body_preferences_label', 'Body Preferences')}</strong>:{' '}
            {[
              bodyLikes.length
                ? `${t('contacts.body_likes_prefix', 'Likes')}: ${bodyLikes.map(k => formatBodyPreferenceLabel(k, t)).join(', ')}`
                : '',
              bodyDislikes.length
                ? `${t('contacts.body_dislikes_prefix', 'Dislikes')}: ${bodyDislikes.map(k => formatBodyPreferenceLabel(k, t)).join(', ')}`
                : '',
            ].filter(Boolean).join(' • ')}
          </div>
        )}
      </div>

      <div className="pt-2 border-t border-fantasy-border/30 space-y-2">
        <span className="text-xs font-bold text-rose-400 uppercase tracking-wider block flex items-center gap-1.5">
          {t('contacts.act_preferences_header', '❤️ Act & Position Preferences')}
        </span>
        {structured ? (
          <div className="space-y-2 text-xs">
            {Array.isArray(structured.act_likes) && structured.act_likes.length > 0 && (
              <div>
                <span className="text-[11px] font-semibold text-emerald-300">{t('contacts.preferred_likes', 'Preferred / Likes')}</span>
                <PillList
                  items={structured.act_likes}
                  pillClass="bg-emerald-950/40 text-emerald-200 border-emerald-700/40"
                  t={t}
                  renderExtra={(it) => (it?.curious ? (
                    <span className="ml-1 px-1.5 py-0.5 rounded bg-amber-900/60 text-amber-200 border border-amber-600/50 text-[10px] font-medium">
                      {t('contacts.curious_badge', 'Curious')}
                    </span>
                  ) : null)}
                />
              </div>
            )}
            {Array.isArray(structured.act_dislikes) && structured.act_dislikes.length > 0 && (
              <div>
                <span className="text-[11px] font-semibold text-rose-300">{t('contacts.aversions_dislikes', 'Aversions / Dislikes')}</span>
                <PillList
                  items={structured.act_dislikes}
                  pillClass="bg-rose-950/40 text-rose-200 border-rose-700/40"
                  t={t}
                />
              </div>
            )}
            {!structured.act_likes?.length && !structured.act_dislikes?.length && (isDebugRevealed || Boolean(appearance.act_preferences_revealed)) && (
              <div className="space-y-1 text-gray-300 leading-relaxed text-xs">
                <div>• <strong className="text-gray-100">{t('contacts.preferred_likes', 'Preferred / Likes')}</strong>: <span className="text-gray-400">{t('common.none', 'None')}</span></div>
                <div>• <strong className="text-gray-100">{t('contacts.aversions_dislikes', 'Aversions / Dislikes')}</strong>: <span className="text-gray-400">{t('common.none', 'None')}</span></div>
              </div>
            )}
          </div>
        ) : hasSections && intSec.act_preferences ? (
          renderBulletPoints(intSec.act_preferences, t)
        ) : (
          <div className="space-y-1 text-gray-300 leading-relaxed text-xs">
            <div>
              • <strong className="text-gray-100">{t('contacts.preferred_likes', 'Preferred / Likes')}</strong>:{' '}
              {(isDebugRevealed || Boolean(appearance.act_preferences_revealed)) && (appearance.favorite_acts || appearance.act_likes)
                ? (Array.isArray(appearance.favorite_acts) ? appearance.favorite_acts.join(', ') : (appearance.act_likes || 'None'))
                : <span className="text-gray-500 italic">{t('common.unknown', 'Unknown')}</span>}
            </div>
            <div>
              • <strong className="text-gray-100">{t('contacts.aversions_dislikes', 'Aversions / Dislikes')}</strong>:{' '}
              {(isDebugRevealed || Boolean(appearance.act_preferences_revealed)) && (appearance.disliked_acts || appearance.act_dislikes)
                ? (Array.isArray(appearance.disliked_acts) ? appearance.disliked_acts.join(', ') : (appearance.act_dislikes || 'None'))
                : <span className="text-gray-500 italic">{t('common.unknown', 'Unknown')}</span>}
            </div>
          </div>
        )}
      </div>

      {hasSharedLedger && (
        <div className="pt-2 border-t border-fantasy-border/30">
          <div className="bg-black/45 border border-pink-800/35 rounded-lg p-2.5 space-y-1.5">
            <span className="text-[11px] font-bold text-pink-300 uppercase tracking-wider flex items-center gap-1.5">
              <Heart size={11} className="text-pink-400" />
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
              <div className="flex flex-wrap gap-1.5 pt-0.5">
                {sharedStats.firsts_badges.map((trk) => {
                  const trkMeta = FIRST_TRACK_LABELS[trk] || { key: '', fallback: trk };
                  const trkLabel = trkMeta.key ? t(trkMeta.key, trkMeta.fallback) : trkMeta.fallback;
                  return (
                    <span
                      key={`ft-${trk}`}
                      className="inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-semibold bg-pink-950/70 text-pink-200 border border-pink-500/50"
                    >
                      {t('contacts.first_together_badge', 'First {{track}} Together', { track: trkLabel })}
                    </span>
                  );
                })}
              </div>
            )}
          </div>
        </div>
      )}

      <div className="pt-2 border-t border-fantasy-border/30 space-y-1">
        <span className="text-xs font-bold text-gray-300 uppercase tracking-wider block mb-0.5">
          {t('contacts.past_intimate_history', 'Past Intimate History')}
        </span>
        {!compact && !isHistoryUnlocked ? (
          <p className="text-gray-500 italic text-xs leading-relaxed">
            {t('contacts.locked_intimate_history', '🔒 Locked — Discover naturally through conversation or shared intimacy.')}
          </p>
        ) : hasHistoryEntries ? (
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
                <div key={idx} className="flex flex-wrap items-baseline gap-1.5 text-gray-300 italic text-xs leading-relaxed">
                  <span>• {txt}</span>
                  {badgeMeta && (
                    <span className={`not-italic inline-flex items-center px-1.5 py-0.5 rounded text-[10px] font-medium border ${badgeMeta.cls}`}>
                      {badgeMeta.label}
                    </span>
                  )}
                </div>
              );
            };
            return <div className="space-y-1">{rawEntries.map(renderHistoryLine)}</div>;
          })()
        ) : (
          <p className="text-gray-400 italic text-xs leading-relaxed">
            {t('contacts.virgin_history', '• Virgin (No prior intimate history before meeting you)')}
          </p>
        )}
      </div>

      {!compact && (
        <div className="pt-2 border-t border-fantasy-border/30">
          <span className="text-xs font-bold text-pink-400 uppercase tracking-wider flex items-center gap-1.5 mb-1.5">
            <Sparkles size={12} />
            <span>{t('contacts.romantic_milestones', 'Shared Romantic Milestones')}</span>
          </span>
          {sharedMilestones.length > 0 ? (
            <div className="space-y-1.5 bg-black/50 p-2.5 rounded-lg border border-pink-900/40">
              {sharedMilestones.map((m, idx) => (
                <p key={idx} className="text-xs text-pink-200/90 leading-relaxed italic">
                  • {typeof m === 'string' ? m : (m.summary || m.event)}
                </p>
              ))}
            </div>
          ) : (
            <p className="text-gray-500 italic text-xs leading-relaxed">
              {t('contacts.no_romantic_milestones', 'No romantic milestones shared with this character yet.')}
            </p>
          )}
        </div>
      )}
    </div>
  );
};

export default IntimateDossierPanel;

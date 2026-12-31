import { useState } from 'react';
import { ChevronDown, ChevronRight, MapPin, Search, Sparkles, User, Zap } from 'lucide-react';
import { cleanProseLocations, formatCleanLocation } from '../../../utils/locationFormat';

const CATEGORY_META = {
  physical: { icon: '🔍', label: 'Physical', color: 'text-amber-300 bg-amber-950/50 border-amber-700/50' },
  testimonial: { icon: '🗣️', label: 'Testimonial', color: 'text-cyan-300 bg-cyan-950/50 border-cyan-700/50' },
  digital: { icon: '💾', label: 'Digital', color: 'text-purple-300 bg-purple-950/50 border-purple-700/50' },
  document: { icon: '📄', label: 'Document', color: 'text-blue-300 bg-blue-950/50 border-blue-700/50' },
  deduction: { icon: '⚡', label: 'Breakthrough', color: 'text-emerald-300 bg-emerald-950/60 border-emerald-600/60' },
};

const truncateOptionLabel = (text, maxLen = 90) => {
  const raw = text == null ? '' : String(text).trim();
  if (!raw || maxLen <= 0 || raw.length <= maxLen) return raw;
  if (maxLen === 1) return '…';
  const budget = maxLen - 1;
  let clipped;
  if (/\s/.test(raw[budget])) {
    clipped = raw.slice(0, budget).trimEnd();
  } else {
    const prefix = raw.slice(0, budget);
    let lastSpace = -1;
    for (let i = prefix.length - 1; i >= 0; i -= 1) {
      if (/\s/.test(prefix[i])) {
        lastSpace = i;
        break;
      }
    }
    if (lastSpace >= Math.max(1, Math.floor(budget * 0.4))) {
      clipped = prefix.slice(0, lastSpace).trimEnd();
    } else {
      clipped = prefix.trimEnd();
    }
  }
  const trimmed = clipped.replace(/[\s,;:\-—–]+$/u, '') || clipped;
  return `${trimmed}…`;
};

const CaseboardTab = ({
  clues = [],
  suspects = [],
  selectedSuspect,
  onSelectSuspect,
  clueAId,
  setClueAId,
  clueBId,
  setClueBId,
  onSynthesizeDeduction,
  onOpenWorldMap = null,
  busyAction,
  t,
}) => {
  const [showSynthesizer, setShowSynthesizer] = useState(false);
  const unconsumedEvidence = clues.filter((c) => c && !c.is_consumed && c.category !== 'deduction');
  const canDeduceSingle = unconsumedEvidence.length >= 1;
  const canPairTwo = unconsumedEvidence.length >= 2;
  const filteredClues = clues.filter((c) => {
    if (selectedSuspect === '__all__') return true;
    return (c.linked_npc || '').trim().toLowerCase() === selectedSuspect.toLowerCase();
  });

  return (
    <div className="space-y-3">
      {/* Compact Suspect Filter & Synthesizer Toggle Bar */}
      {(suspects.length > 0 || canDeduceSingle) && (
        <div className="space-y-2 pb-2 border-b border-white/[0.08]">
          <div className="flex flex-wrap items-center justify-between gap-2">
            {suspects.length > 0 ? (
              <div className="flex items-center gap-1.5 min-w-0">
                <span className="text-[11px] font-bold uppercase tracking-wider text-gray-300">
                  {t('quests.filter_suspect', 'Filter Suspect:')}
                </span>
                <select
                  value={selectedSuspect}
                  onChange={(e) => onSelectSuspect(e.target.value)}
                  className="bg-black/60 border border-fantasy-border rounded-lg px-2 py-1 text-xs text-gray-200 focus:outline-none"
                >
                  <option value="__all__">All Evidence ({clues.length})</option>
                  {suspects.map((s) => (
                    <option key={s} value={s}>
                      👤 {s}
                    </option>
                  ))}
                </select>
              </div>
            ) : (
              <div />
            )}

            {canDeduceSingle && (
              <button
                type="button"
                data-testid="caseboard-synthesizer-toggle"
                aria-expanded={showSynthesizer}
                onClick={() => setShowSynthesizer((prev) => !prev)}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-[11px] font-bold transition-colors shrink-0 ml-auto cursor-pointer ${
                  showSynthesizer || clueAId || clueBId
                    ? 'bg-purple-600/30 text-purple-200 border-purple-500/60'
                    : 'bg-purple-950/25 hover:bg-purple-950/45 text-purple-300 border-purple-700/45'
                }`}
              >
                <Zap size={12} className="text-amber-400 shrink-0" />
                <span>
                  {canPairTwo
                    ? t('quests.pair_evidence_toggle', 'Pair Evidence')
                    : t('quests.single_lead', 'Single Lead')}
                </span>
                {showSynthesizer ? (
                  <ChevronDown size={13} className="shrink-0" />
                ) : (
                  <ChevronRight size={13} className="shrink-0" />
                )}
              </button>
            )}
          </div>

          {suspects.length > 0 && selectedSuspect !== '__all__' && (
            <div className="rounded-lg border border-cyan-700/40 bg-cyan-950/25 px-2.5 py-1.5 text-[11px] text-cyan-200/90 leading-snug hk-quest-prose">
              {t('quests.confront_in_person_hint', {
                suspect: selectedSuspect,
                defaultValue:
                  'Meet {{suspect}} in person to confront them, or bring your leads before witnesses or authorities to accuse them.',
              })}
            </div>
          )}
        </div>
      )}

      {/* Collapsible Deduction Synthesizer */}
      {canDeduceSingle && showSynthesizer && (
        <div className="bg-purple-950/15 border border-purple-700/45 rounded-xl p-3 space-y-2.5">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[11px] font-bold text-purple-300 uppercase tracking-wider flex items-center gap-1.5">
              <Zap size={13} className="text-amber-400 shrink-0" />
              <span>{t('quests.deduction_synthesizer', 'Deduction Synthesizer (+50 XP)')}</span>
            </span>
            <span className="text-[11px] font-mono text-gray-300 shrink-0">
              {canPairTwo ? t('quests.pair_leads', 'Pair 2 Leads') : t('quests.single_lead', 'Single Lead')}
            </span>
          </div>

          <div className="grid grid-cols-1 gap-1.5">
            <select
              value={clueAId}
              onChange={(e) => setClueAId(e.target.value)}
              className="w-full bg-black/70 border border-fantasy-border rounded-lg px-2.5 py-1.5 text-xs text-gray-200 focus:outline-none focus:border-purple-500"
            >
              <option value="">{t('quests.select_evidence_a', 'Select Primary Evidence A...')}</option>
              {unconsumedEvidence
                .filter((c) => !clueBId || String(c.id) !== String(clueBId))
                .map((c, idx) => (
                  <option key={c.id || idx} value={c.id}>
                    {c.title || truncateOptionLabel(c.lead_text || c.clue_text || '', 90)}
                  </option>
                ))}
            </select>

            {canPairTwo && (
              <select
                value={clueBId}
                onChange={(e) => setClueBId(e.target.value)}
                className="w-full bg-black/70 border border-fantasy-border rounded-lg px-2.5 py-1.5 text-xs text-gray-200 focus:outline-none focus:border-purple-500"
              >
                <option value="">{t('quests.select_evidence_b', 'Select Corroborating Evidence B...')}</option>
                {unconsumedEvidence
                  .filter((c) => !clueAId || String(c.id) !== String(clueAId))
                  .map((c, idx) => (
                    <option key={c.id || idx} value={c.id}>
                      {c.title || truncateOptionLabel(c.lead_text || c.clue_text || '', 90)}
                    </option>
                  ))}
              </select>
            )}
          </div>

          {clueAId && (
            <div className="text-[11px] text-purple-200 border-l-2 border-purple-400 bg-purple-950/30 rounded-r px-2.5 py-1.5 leading-snug">
              {clueBId
                ? `🧩 ${t('quests.logic_caseboard_hint', 'Deterministic Logic Caseboard — Corroborating pairs unlock Climax / Twist')}`
                : `🔮 ${t('quests.single_clue_hint', 'Single-Clue Folklore Recognition — Verified Codex knowledge can identify entities immediately')}`}
            </div>
          )}

          <button
            type="button"
            disabled={!clueAId || Boolean(busyAction)}
            onClick={onSynthesizeDeduction}
            className={`w-full py-1.5 px-3 rounded-lg text-xs font-bold flex items-center justify-center gap-1.5 border transition-all ${
              clueAId
                ? 'bg-purple-600/30 hover:bg-purple-600/45 text-purple-200 border-purple-500/60'
                : 'bg-black/40 text-gray-300 border-neutral-800 cursor-not-allowed'
            }`}
          >
            <Sparkles size={12} />
            <span>
              {busyAction === 'deduce'
                ? t('quests.cross_referencing', 'Cross-Referencing...')
                : clueBId
                  ? t('quests.synthesize_breakthrough', '🧩 Synthesize Breakthrough')
                  : t('quests.deduce_single_clue', '🔮 Deduce with Single Clue')}
            </span>
          </button>
        </div>
      )}

      {/* Evidence Cards */}
      {filteredClues.length === 0 ? (
        <div className="text-center py-8 px-4 text-gray-400 border border-dashed border-fantasy-border/50 rounded-xl space-y-1.5">
          <Search size={24} className="mx-auto opacity-50 text-cyan-400" />
          <p className="text-xs text-gray-300">{t('quests.no_leads', 'No investigation leads recorded yet.')}</p>
          <p className="text-[11px] text-gray-400">
            {t('quests.gather_evidence_desc', 'Inspect scenes, question witnesses, or scour NetWire rumors to gather evidence.')}
          </p>
        </div>
      ) : (
        <div className="space-y-2.5">
          {filteredClues.map((c, idx) => {
            const isObj = typeof c === 'object' && c !== null;
            const catKey = isObj ? c.category || 'physical' : 'physical';
            const cat = CATEGORY_META[catKey] || CATEGORY_META.physical;
            const title = isObj ? c.title || 'Evidence Lead' : 'Discovered Clue';
            const body = isObj ? c.lead_text || c.clue_text || c.text : String(c);
            const isVerified = isObj && Boolean(c.is_verified);

            return (
              <div
                key={(isObj && c.id) || idx}
                className={`p-3 rounded-xl border space-y-2 transition-all ${
                  isVerified
                    ? 'bg-emerald-950/20 border-emerald-700/50'
                    : 'bg-black/30 border-fantasy-border/55'
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-center gap-1.5 flex-wrap">
                    <span className={`text-[11px] px-1.5 py-0.5 rounded border font-bold uppercase ${cat.color}`}>
                      {cat.icon} {t(`quests.clue_types.${catKey}`, cat.label)}
                    </span>
                    {isObj && c.clue_tier === 'key_clue' && (
                      <span className="text-[11px] px-1.5 py-0.5 rounded bg-amber-950/70 text-amber-200 border border-amber-600/50 font-bold uppercase">
                        🔑 {t('quests.clue_tier_key', 'Key Clue')}
                      </span>
                    )}
                    {isObj && c.clue_tier === 'corroborating' && c.category !== 'deduction' && (
                      <span className="text-[11px] px-1.5 py-0.5 rounded bg-cyan-950/70 text-cyan-200 border border-cyan-600/50 font-bold uppercase">
                        🧩 {t('quests.clue_tier_corroborating', 'Corroborating')}
                      </span>
                    )}
                    {isVerified && (
                      <span className="text-[11px] px-1.5 py-0.5 rounded bg-emerald-950/80 text-emerald-200 border border-emerald-600/50 font-bold uppercase">
                        ✓ {t('quests.verified_badge', 'Verified')}
                      </span>
                    )}
                  </div>

                  {isObj && c.id && !c.is_consumed && c.category !== 'deduction' && canDeduceSingle && (
                    <div className="flex items-center gap-1 shrink-0">
                      <button
                        type="button"
                        onClick={() => {
                          const cid = String(c.id);
                          if (String(clueAId) === cid) {
                            setClueAId('');
                          } else {
                            setClueAId(cid);
                            if (String(clueBId) === cid) setClueBId('');
                            setShowSynthesizer(true);
                          }
                        }}
                        className={`text-[11px] px-1.5 py-0.5 rounded font-mono border ${
                          String(clueAId) === String(c.id)
                            ? 'bg-purple-600 text-white border-purple-400'
                            : 'bg-black/60 text-gray-200 border-fantasy-border hover:text-white'
                        }`}
                      >
                        {t('quests.lead_a', 'Lead A')}
                      </button>
                      {canPairTwo && (
                        <button
                          type="button"
                          onClick={() => {
                            const cid = String(c.id);
                            if (String(clueBId) === cid) {
                              setClueBId('');
                            } else {
                              setClueBId(cid);
                              if (String(clueAId) === cid) setClueAId('');
                              setShowSynthesizer(true);
                            }
                          }}
                          className={`text-[11px] px-1.5 py-0.5 rounded font-mono border ${
                            String(clueBId) === String(c.id)
                              ? 'bg-purple-600 text-white border-purple-400'
                              : 'bg-black/60 text-gray-200 border-fantasy-border hover:text-white'
                          }`}
                        >
                          {t('quests.lead_b', 'Lead B')}
                        </button>
                      )}
                    </div>
                  )}
                </div>

                <h5 className="font-bold text-[13px] text-gray-100 leading-snug">{cleanProseLocations(title)}</h5>
                <p className="text-[12px] text-gray-200 leading-[1.45] hk-quest-prose">{cleanProseLocations(body)}</p>

                {isObj && (c.linked_npc || c.source_location) && (
                  <div className="flex flex-wrap items-center justify-between gap-2 pt-1.5 text-[11px] text-gray-300 border-t border-white/[0.06]">
                    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 min-w-0">
                      {c.linked_npc && (
                        <span className="inline-flex items-center gap-1 text-amber-200">
                          <User size={11} className="shrink-0" aria-hidden="true" />
                          <span>
                            {String(t('quests.suspect', 'Suspect:')).replace(/^👤\s*/, '')}{' '}
                            <strong>{c.linked_npc}</strong>
                          </span>
                        </span>
                      )}
                      {c.source_location && (
                        <span className="inline-flex items-center gap-1 text-gray-200 break-words">
                          <MapPin size={11} className="text-amber-300 shrink-0" aria-hidden="true" />
                          <span>{formatCleanLocation(c.source_location)}</span>
                        </span>
                      )}
                    </div>
                    {c.source_location && c.source_location !== 'Hidden Lair' && onOpenWorldMap && (
                      <button
                        type="button"
                        onClick={() => onOpenWorldMap(c.source_location)}
                        title={t('quests.view_on_atlas', 'View on World Atlas')}
                        className="px-2 py-0.5 rounded bg-amber-500/20 hover:bg-amber-500/35 text-amber-200 border border-amber-500/50 text-[11px] font-bold shrink-0 transition-colors cursor-pointer"
                      >
                        {t('quests.locate_btn', 'Map')}
                      </button>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};

export default CaseboardTab;

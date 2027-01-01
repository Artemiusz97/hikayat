import { useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ChevronDown, Search, Sparkles, UserPlus, X } from 'lucide-react';
import { apiCall } from '../../api/client';
import { useEscapeLayer } from '../../hooks/useEscapeLayer';

const PRESET_OPTIONS = [
  { id: 'hidden_fire', key: 'desire_room.preset_hidden_fire' },
  { id: 'all_talk_tease', key: 'desire_room.preset_all_talk_tease' },
  { id: 'shameless_initiator', key: 'desire_room.preset_shameless_initiator' },
];

const DRIVE_OPTIONS = [
  { value: 'neutral', key: 'desire_room.drive_neutral' },
  { value: 'wants_romance', key: 'desire_room.drive_wants_romance' },
  { value: 'lustful', key: 'desire_room.drive_lustful' },
  { value: 'afterglow', key: 'desire_room.drive_afterglow' },
];

const OPENNESS_OPTIONS = [
  { value: 'prude', key: 'desire_room.openness_prude' },
  { value: 'moderate', key: 'desire_room.openness_moderate' },
  { value: 'bold', key: 'desire_room.openness_bold' },
  { value: 'shameless', key: 'desire_room.openness_shameless' },
];

const DEMEANOR_OPTIONS = [
  { value: 'witty', key: 'desire_room.demeanor_witty' },
  { value: 'tender', key: 'desire_room.demeanor_tender' },
  { value: 'composed', key: 'desire_room.demeanor_composed' },
  { value: 'ardent', key: 'desire_room.demeanor_ardent' },
  { value: 'candid', key: 'desire_room.demeanor_candid' },
  { value: 'bashful', key: 'desire_room.demeanor_bashful' },
  { value: 'sultry', key: 'desire_room.demeanor_sultry' },
];

const DYNAMIC_OPTIONS = [
  { value: 'commanding', key: 'desire_room.dynamic_commanding' },
  { value: 'provocateur', key: 'desire_room.dynamic_provocateur' },
  { value: 'surrendering', key: 'desire_room.dynamic_surrendering' },
  { value: 'voracious', key: 'desire_room.dynamic_voracious' },
  { value: 'unhurried', key: 'desire_room.dynamic_unhurried' },
  { value: 'devoted', key: 'desire_room.dynamic_devoted' },
  { value: 'reciprocal', key: 'desire_room.dynamic_reciprocal' },
];

const EXPERIENCE_OPTIONS = [
  { value: 'virgin', key: 'desire_room.exp_virgin' },
  { value: 'experienced', key: 'desire_room.exp_experienced' },
];

const TURN_OFF_OPTIONS = [
  { value: 'default', key: 'desire_room.turn_offs_default' },
  { value: 'none', key: 'desire_room.turn_offs_none' },
  { value: 'strict_discretion', key: 'desire_room.turn_offs_strict_discretion' },
];

const QUICK_PREF_OPTIONS = [
  { id: 'self_pleasure', key: 'desire_room.pref_self_pleasure', fallback: 'Self-Pleasure' },
  { id: 'giving_oral', key: 'desire_room.pref_giving_oral', fallback: 'Giving Oral' },
  { id: 'receiving_oral', key: 'desire_room.pref_receiving_oral', fallback: 'Receiving Oral' },
  { id: 'receiving_anal', key: 'desire_room.pref_receiving_anal', fallback: 'Receiving Anal' },
  { id: 'kink_mutual_voyeurism', key: 'desire_room.pref_voyeurism', fallback: 'Voyeurism' },
  { id: 'kink_praise', key: 'desire_room.pref_praise', fallback: 'Praise' },
];

const NEXT_PREF_STATE = {
  neutral: 'like',
  like: 'dislike',
  dislike: 'neutral',
};

export default function DesireRoomTunePopover({
  isOpen,
  onClose,
  session,
  effectiveUserId,
  disabled = false,
  onSessionUpdate = null,
  onStatusMessage = null,
}) {
  const { t } = useTranslation();
  const [selectedNpcId, setSelectedNpcId] = useState('');
  const [busy, setBusy] = useState(false);
  const [switcherOpen, setSwitcherOpen] = useState(false);
  const [contactsLoading, setContactsLoading] = useState(false);
  const [contactsLoaded, setContactsLoaded] = useState(false);
  const [eligibleContacts, setEligibleContacts] = useState([]);
  const [searchQuery, setSearchQuery] = useState('');

  useEscapeLayer(isOpen, onClose, 'desire-room-tune-popover');

  const partners = useMemo(() => {
    const rawNpcs = Array.isArray(session?.current_npcs) ? session.current_npcs : [];
    const tuneMap = session?.desire_tune && typeof session.desire_tune === 'object' ? session.desire_tune : {};
    const active = rawNpcs
      .filter((n) => n && typeof n === 'object' && !n.is_desire_room_bystander && n.npc_id)
      .map((n) => ({
        npc_id: String(n.npc_id),
        name: String(n.name || n.npc_id),
        ...(tuneMap[String(n.npc_id)] || {}),
      }));
    if (active.length > 0) return active;
    return Object.values(tuneMap).map((item) => ({
      npc_id: String(item.npc_id || ''),
      name: String(item.name || item.npc_id || ''),
      ...item,
    }));
  }, [session?.current_npcs, session?.desire_tune]);

  useEffect(() => {
    if (!partners.length) {
      setSelectedNpcId('');
      return;
    }
    if (!partners.some((p) => p.npc_id === selectedNpcId)) {
      setSelectedNpcId(partners[0].npc_id);
    }
  }, [partners, selectedNpcId]);

  useEffect(() => {
    if (!isOpen) {
      setSwitcherOpen(false);
      setContactsLoaded(false);
      setSearchQuery('');
    }
  }, [isOpen]);

  const activePartner = partners.find((p) => p.npc_id === selectedNpcId) || partners[0] || null;

  const filteredContacts = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return eligibleContacts;
    return eligibleContacts.filter((c) => {
      const hay = `${c.name || ''} ${c.role || ''} ${c.race || ''}`.toLowerCase();
      return hay.includes(q);
    });
  }, [eligibleContacts, searchQuery]);

  if (!isOpen) return null;

  const applyPatch = async (patch) => {
    if (!session?.id || !activePartner?.npc_id || busy || disabled) return;
    setBusy(true);
    onStatusMessage?.(t('desire_room.status_updating'), false);
    try {
      const res = await apiCall(`/api/adventure/desire-room/${session.id}/tune-partner`, {
        method: 'POST',
        body: JSON.stringify({
          user_id: effectiveUserId,
          partner_npc_id: activePartner.npc_id,
          ...patch,
        }),
      });
      if (res?.session) {
        onSessionUpdate?.(res.session);
      }
      onStatusMessage?.('', false);
    } catch (err) {
      onStatusMessage?.(err?.message || t('desire_room.status_error'), true);
    } finally {
      setBusy(false);
    }
  };

  const handleToggleSwitcher = async () => {
    const nextOpen = !switcherOpen;
    setSwitcherOpen(nextOpen);
    if (!nextOpen || contactsLoaded || contactsLoading || !session?.id) return;
    setContactsLoading(true);
    try {
      const res = await apiCall(
        `/api/adventure/desire-room/${session.id}/eligible-contacts?user_id=${encodeURIComponent(effectiveUserId)}`,
        { method: 'GET' }
      );
      setEligibleContacts(Array.isArray(res?.contacts) ? res.contacts : []);
      setContactsLoaded(true);
    } catch (err) {
      onStatusMessage?.(err?.message || t('desire_room.status_error'), true);
    } finally {
      setContactsLoading(false);
    }
  };

  const handleSummonContact = async (contactNpcId) => {
    if (!session?.id || !contactNpcId || busy || disabled) return;
    setBusy(true);
    onStatusMessage?.(t('desire_room.status_updating'), false);
    try {
      const res = await apiCall(`/api/adventure/desire-room/${session.id}/summon-contact`, {
        method: 'POST',
        body: JSON.stringify({
          user_id: effectiveUserId,
          contact_npc_id: contactNpcId,
        }),
      });
      if (res?.session) {
        onSessionUpdate?.(res.session);
      }
      setContactsLoaded(false);
      onStatusMessage?.('', false);
    } catch (err) {
      onStatusMessage?.(err?.message || t('desire_room.status_error'), true);
    } finally {
      setBusy(false);
    }
  };

  const hideSwitcherSection = contactsLoaded && eligibleContacts.length === 0;

  return (
    <div
      id="desire-room-tune-popover"
      role="region"
      aria-label={t('desire_room.tune_title')}
      className="mt-2 rounded-xl border border-rose-400/35 bg-rose-950/35 p-3 text-xs text-rose-100"
    >
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <span className="inline-flex items-center gap-1.5 font-semibold text-rose-200">
          <Sparkles size={13} className="text-rose-300 shrink-0" aria-hidden="true" />
          <span>{t('desire_room.tune_title')}</span>
        </span>
        <button
          type="button"
          onClick={onClose}
          aria-label={t('desire_room.tune_close')}
          className="inline-flex items-center gap-1 rounded-md border border-rose-400/30 bg-rose-950/40 px-2 py-0.5 text-[11px] font-medium text-rose-200 hover:bg-rose-900/50 transition-colors"
        >
          <X size={12} aria-hidden="true" />
          <span>{t('desire_room.tune_close')}</span>
        </button>
      </div>

      {partners.length > 1 && (
        <div role="tablist" aria-label={t('desire_room.tune_partners')} className="mb-2.5 flex flex-wrap items-center gap-1.5">
          {partners.map((p) => {
            const isSel = activePartner?.npc_id === p.npc_id;
            return (
              <button
                key={p.npc_id}
                type="button"
                role="tab"
                aria-selected={isSel}
                disabled={busy || disabled}
                onClick={() => setSelectedNpcId(p.npc_id)}
                className={`rounded-md border px-2.5 py-1 text-[11px] font-semibold transition-colors ${
                  isSel
                    ? 'border-amber-400/70 bg-rose-500/35 text-amber-100'
                    : 'border-rose-400/25 bg-black/25 text-rose-200/80 hover:bg-rose-900/35'
                }`}
              >
                {p.name}
              </button>
            );
          })}
        </div>
      )}

      {activePartner && (
        <>
          <div className="mb-2.5 flex flex-wrap items-center gap-1.5">
            <span className="text-[11px] font-semibold text-rose-200/90 mr-1">
              {t('desire_room.tune_presets_label')}:
            </span>
            {PRESET_OPTIONS.map((preset) => (
              <button
                key={preset.id}
                type="button"
                disabled={busy || disabled}
                onClick={() => applyPatch({ preset: preset.id })}
                className="rounded-md border border-rose-400/35 bg-rose-900/35 px-2.5 py-1 text-[11px] font-medium text-rose-100 hover:bg-rose-700/45 disabled:opacity-50 transition-colors"
              >
                {t(preset.key)}
              </button>
            ))}
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2">
            <div>
              <label htmlFor="desire-tune-drive" className="block mb-1 text-[11px] font-medium text-rose-200">
                {t('desire_room.field_drive_state')}
              </label>
              <select
                id="desire-tune-drive"
                value={activePartner.drive_state || 'lustful'}
                disabled={busy || disabled}
                onChange={(e) => applyPatch({ drive_state: e.target.value })}
                className="w-full rounded-md border border-rose-400/30 bg-black/35 px-2 py-1 text-xs text-rose-100 focus:border-amber-400/70 focus:outline-none"
              >
                {DRIVE_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {t(opt.key)}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="desire-tune-openness" className="block mb-1 text-[11px] font-medium text-rose-200">
                {t('desire_room.field_openness')}
              </label>
              <select
                id="desire-tune-openness"
                value={activePartner.openness || 'moderate'}
                disabled={busy || disabled}
                onChange={(e) => applyPatch({ openness: e.target.value })}
                className="w-full rounded-md border border-rose-400/30 bg-black/35 px-2 py-1 text-xs text-rose-100 focus:border-amber-400/70 focus:outline-none"
              >
                {OPENNESS_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {t(opt.key)}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="desire-tune-demeanor" className="block mb-1 text-[11px] font-medium text-rose-200">
                {t('desire_room.field_demeanor')}
              </label>
              <select
                id="desire-tune-demeanor"
                value={activePartner.demeanor || 'tender'}
                disabled={busy || disabled}
                onChange={(e) => applyPatch({ demeanor: e.target.value })}
                className="w-full rounded-md border border-rose-400/30 bg-black/35 px-2 py-1 text-xs text-rose-100 focus:border-amber-400/70 focus:outline-none"
              >
                {DEMEANOR_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {t(opt.key)}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="desire-tune-dynamic" className="block mb-1 text-[11px] font-medium text-rose-200">
                {t('desire_room.field_dynamic')}
              </label>
              <select
                id="desire-tune-dynamic"
                value={activePartner.dynamic || 'reciprocal'}
                disabled={busy || disabled}
                onChange={(e) => applyPatch({ dynamic: e.target.value })}
                className="w-full rounded-md border border-rose-400/30 bg-black/35 px-2 py-1 text-xs text-rose-100 focus:border-amber-400/70 focus:outline-none"
              >
                {DYNAMIC_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {t(opt.key)}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="desire-tune-experience" className="block mb-1 text-[11px] font-medium text-rose-200">
                {t('desire_room.field_experience')}
              </label>
              <select
                id="desire-tune-experience"
                value={activePartner.experience_mode || 'virgin'}
                disabled={busy || disabled}
                onChange={(e) => applyPatch({ experience_mode: e.target.value })}
                className="w-full rounded-md border border-rose-400/30 bg-black/35 px-2 py-1 text-xs text-rose-100 focus:border-amber-400/70 focus:outline-none"
              >
                {EXPERIENCE_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {t(opt.key)}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="desire-tune-turnoffs" className="block mb-1 text-[11px] font-medium text-rose-200">
                {t('desire_room.field_turn_offs')}
              </label>
              <select
                id="desire-tune-turnoffs"
                value={activePartner.turn_offs_mode || 'default'}
                disabled={busy || disabled}
                onChange={(e) => applyPatch({ turn_offs_mode: e.target.value })}
                className="w-full rounded-md border border-rose-400/30 bg-black/35 px-2 py-1 text-xs text-rose-100 focus:border-amber-400/70 focus:outline-none"
              >
                {TURN_OFF_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {t(opt.key)}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="mt-2.5 pt-2 border-t border-rose-400/20 space-y-1.5">
            <span className="block text-[11px] font-medium text-rose-200">
              {t('desire_room.quick_prefs_label', 'Quick Preferences')}
            </span>
            <div className="flex flex-wrap gap-1.5">
              {QUICK_PREF_OPTIONS.map((pref) => {
                const curState = String(activePartner.preference_states?.[pref.id] || 'neutral').toLowerCase();
                const nextState = NEXT_PREF_STATE[curState] || 'like';
                const label = t(pref.key, pref.fallback);
                const stateLabel =
                  curState === 'like'
                    ? t('desire_room.pref_state_like', 'Like')
                    : curState === 'dislike'
                      ? t('desire_room.pref_state_dislike', 'Dislike')
                      : t('desire_room.pref_state_neutral', 'Neutral');
                const cls =
                  curState === 'like'
                    ? 'border-emerald-400/55 bg-emerald-950/55 text-emerald-200 hover:bg-emerald-900/55'
                    : curState === 'dislike'
                      ? 'border-rose-400/55 bg-rose-950/60 text-rose-200 hover:bg-rose-900/55'
                      : 'border-slate-500/40 bg-white/5 text-gray-200 hover:bg-white/10';
                const prefix = curState === 'like' ? '+ ' : curState === 'dislike' ? '− ' : '';
                return (
                  <button
                    key={pref.id}
                    type="button"
                    data-testid={`desire-pref-${pref.id}`}
                    aria-label={`${label}: ${stateLabel}`}
                    disabled={busy || disabled}
                    onClick={() => applyPatch({ preference_overrides: { [pref.id]: nextState } })}
                    className={`rounded-full border px-2 py-0.5 text-[11px] font-medium leading-snug transition-colors disabled:opacity-50 ${cls}`}
                  >
                    {prefix}{label}
                  </button>
                );
              })}
            </div>
          </div>
        </>
      )}

      {!hideSwitcherSection && (
        <div className="mt-3 border-t border-rose-400/20 pt-2">
          <button
            type="button"
            aria-expanded={switcherOpen}
            onClick={handleToggleSwitcher}
            className="inline-flex items-center gap-1.5 rounded-md border border-rose-400/30 bg-black/25 px-2.5 py-1 text-[11px] font-semibold text-rose-200 hover:bg-rose-900/40 transition-colors"
          >
            <UserPlus size={12} aria-hidden="true" />
            <span>{t('desire_room.summon_switcher_title')}</span>
            <ChevronDown
              size={12}
              className={`transition-transform ${switcherOpen ? 'rotate-180' : ''}`}
              aria-hidden="true"
            />
          </button>

          {switcherOpen && (
            <div className="mt-2 space-y-2">
              {contactsLoading ? (
                <p className="text-[11px] text-rose-200/80">{t('desire_room.summon_loading')}</p>
              ) : (
                <>
                  <div className="relative">
                    <Search
                      size={13}
                      className="absolute left-2.5 top-1/2 -translate-y-1/2 text-gray-400 pointer-events-none"
                      aria-hidden="true"
                    />
                    <input
                      type="text"
                      value={searchQuery}
                      onChange={(e) => setSearchQuery(e.target.value)}
                      placeholder={t('desire_room.summon_search_placeholder')}
                      className="hk-search-input"
                    />
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {filteredContacts.map((contact) => (
                      <button
                        key={contact.npc_id}
                        type="button"
                        disabled={busy || disabled}
                        onClick={() => handleSummonContact(contact.npc_id)}
                        className="inline-flex items-center gap-1.5 rounded-md border border-rose-400/30 bg-rose-900/35 px-2.5 py-1 text-[11px] font-medium text-rose-100 hover:bg-rose-700/45 disabled:opacity-50 transition-colors"
                      >
                        <UserPlus size={11} aria-hidden="true" />
                        <span>
                          {contact.name} ({contact.relationship_score})
                        </span>
                      </button>
                    ))}
                  </div>
                </>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

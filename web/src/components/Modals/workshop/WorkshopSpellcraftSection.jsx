import { useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { BookOpen, RefreshCw, Sparkles, Wand2 } from 'lucide-react';
import { apiCall, createIdempotencyKey } from '../../../api/client';
import { formatScenarioCurrency } from '../../../utils/currency';
import { resolveElementLabel } from '../../../utils/equipmentLabels';
import {
  ARCANE_ARTS,
  CANONICAL_MAGIC_ELEMENTS,
  resolveArtLabel,
  resolveRuneDescription,
  resolveRuneLabel,
} from '../../../utils/magicLabels';
import { MotionButton } from '../../Common/MotionPrimitives';

const SUB_ACTIONS = [
  { id: 'inscribe_rune', key: 'workshop.spellcraft.inscribe_rune', fallback: 'Inscribe Rune', icon: Sparkles },
  { id: 'reforge_rune', key: 'workshop.spellcraft.reforge_rune', fallback: 'Reforge Rune', icon: RefreshCw },
  { id: 'commission_grimoire', key: 'workshop.spellcraft.commission_grimoire', fallback: 'Commission Grimoire', icon: BookOpen },
];

export default function WorkshopSpellcraftSection({
  session,
  user,
  vendorKey = '',
  merchantType = '',
  scenarioKey = 'fantasy',
  currentGold = 0,
  isBusy = false,
  setBusyKey = null,
  workshop = null,
  onRefreshPreview = null,
  onSpellcraftComplete = null,
  onFeedback = null,
}) {
  const { t } = useTranslation();
  const spellcraft = workshop?.spellcraft || {};
  const capabilities = spellcraft?.capabilities || workshop?.capabilities || {};
  const spells = useMemo(
    () => (Array.isArray(spellcraft?.spells) ? spellcraft.spells : []),
    [spellcraft?.spells]
  );
  const offers = useMemo(
    () => (Array.isArray(spellcraft?.offers) ? spellcraft.offers : []),
    [spellcraft?.offers]
  );

  const [activeAction, setActiveAction] = useState('inscribe_rune');
  const [selectedSpellId, setSelectedSpellId] = useState(() => spells[0]?.spell_id || '');
  const [slotIndex, setSlotIndex] = useState(0);
  const [commissionTier, setCommissionTier] = useState(3);
  const [commissionArt, setCommissionArt] = useState('any');
  const [commissionElement, setCommissionElement] = useState('any');

  useEffect(() => {
    if (spells.length > 0 && !spells.some((s) => s.spell_id === selectedSpellId)) {
      setSelectedSpellId(spells[0].spell_id);
      setSlotIndex(0);
    }
  }, [spells, selectedSpellId]);

  const selectedSpell = useMemo(
    () => spells.find((s) => s.spell_id === selectedSpellId) || spells[0] || null,
    [spells, selectedSpellId]
  );

  const isMasterVenue = Boolean(
    spellcraft?.is_master_venue ?? workshop?.is_master_venue
  );
  const allowedTiers = Array.isArray(capabilities?.commission_tiers)
    ? capabilities.commission_tiers
    : isMasterVenue
      ? [3, 2, 1]
      : [3, 2];

  const triggerPreview = (overrides = {}) => {
    const nextAction = overrides.action ?? activeAction;
    const nextSpellId = overrides.spell_id ?? selectedSpellId;
    const nextTier = overrides.tier ?? commissionTier;
    const nextArt = overrides.art ?? commissionArt;
    const nextElement = overrides.element ?? commissionElement;
    onRefreshPreview?.({
      spell_action: nextAction,
      ...(nextAction !== 'commission_grimoire' && nextSpellId ? { spell_id: nextSpellId } : {}),
      spell_tier: nextTier,
      spell_art: nextArt,
      spell_element: nextElement,
    });
  };

  const handleActionTab = (nextAct) => {
    setActiveAction(nextAct);
    setSlotIndex(0);
    triggerPreview({ action: nextAct });
  };

  const handleCommitOffer = async (offer) => {
    if (isBusy || !session?.id || !user?.user_id || !offer?.choice_key) return;
    const key = `spellcraft:${activeAction}:${offer.choice_key}`;
    setBusyKey?.(key);
    onFeedback?.(null);
    try {
      const payload = {
        session_id: session.id,
        user_id: user.user_id,
        action: activeAction,
        choice_key: offer.choice_key,
        vendor_key: vendorKey || undefined,
        ...(workshop?.merchant_type || merchantType
          ? { merchant_type: workshop?.merchant_type || merchantType }
          : {}),
        ...(activeAction === 'commission_grimoire'
          ? {
              tier: commissionTier,
              art: commissionArt,
              element: commissionElement,
            }
          : {
              spell_id: selectedSpell?.spell_id || selectedSpellId,
              ...(activeAction === 'reforge_rune' ? { slot_index: slotIndex } : {}),
            }),
      };

      const res = await apiCall('/api/merchant/workshop/spellcraft', {
        method: 'POST',
        idempotencyKey: createIdempotencyKey(),
        body: JSON.stringify(payload),
      });

      let successText = t('workshop.success', 'Workshop upgrade applied!');
      if (activeAction === 'inscribe_rune') {
        successText = t('workshop.spellcraft.inscribed_success', {
          rune: resolveRuneLabel(t, res?.rune_id || offer.rune_id),
          spell: selectedSpell?.name || res?.spell_id || '',
          defaultValue: `Inscribed ${offer.name} rune onto ${selectedSpell?.name || res?.spell_id || 'spell'}!`,
        });
      } else if (activeAction === 'reforge_rune') {
        successText = t('workshop.spellcraft.reforged_success', {
          rune: resolveRuneLabel(t, res?.rune_id || offer.rune_id),
          defaultValue: `Reforged rune slot to ${offer.name}!`,
        });
      } else if (activeAction === 'commission_grimoire') {
        successText = t('workshop.spellcraft.commissioned_success', {
          spell: res?.procedural_spell?.name || offer.name || '',
          defaultValue: `Commissioned and learned ${res?.procedural_spell?.name || offer.name}!`,
        });
      }
      onFeedback?.({ type: 'success', text: successText });
      await onSpellcraftComplete?.(res, {
        spell_action: activeAction,
        ...(activeAction !== 'commission_grimoire' && (res?.spell_id || selectedSpellId)
          ? { spell_id: res?.spell_id || selectedSpellId }
          : {}),
        spell_tier: commissionTier,
        spell_art: commissionArt,
        spell_element: commissionElement,
      });
    } catch (err) {
      onFeedback?.({
        type: 'error',
        text: err?.message || t('workshop.confirm_failed', 'Workshop upgrade failed.'),
      });
    } finally {
      setBusyKey?.(null);
    }
  };

  const isRuneAction = activeAction === 'inscribe_rune' || activeAction === 'reforge_rune';
  const currentRunes = Array.isArray(selectedSpell?.runes) ? selectedSpell.runes : [];
  const isInscribeCapped = Boolean(
    activeAction === 'inscribe_rune' && selectedSpell && !selectedSpell.can_inscribe
  );
  const hasNoRunesToReforge = Boolean(
    activeAction === 'reforge_rune' && selectedSpell && (!selectedSpell.can_reforge || currentRunes.length === 0)
  );
  const isTier1Locked = Boolean(
    activeAction === 'commission_grimoire' && commissionTier === 1 && !allowedTiers.includes(1)
  );

  return (
    <div data-testid="workshop-spellcraft-section" className="space-y-3 min-w-0">
      {/* Sub-action selector */}
      <div className="rounded-xl bg-fantasy-panel/70 border border-fantasy-border/50 p-3 space-y-2.5">
        <div className="space-y-0.5">
          <h5 className="font-rpg font-bold text-xs uppercase tracking-wider text-violet-200 flex items-center gap-1.5 leading-snug">
            <Wand2 size={14} className="text-violet-300 shrink-0" aria-hidden="true" />
            <span>{t('workshop.spellcraft.title', 'Arcane Spellcraft')}</span>
          </h5>
          <p className="text-[11px] text-gray-300 leading-snug">
            {t(
              'workshop.spellcraft.subtitle',
              'Inscribe Metamagic Runes, reforge existing runes, or commission bespoke grimoires.'
            )}
          </p>
        </div>

        <div className="flex flex-wrap gap-1.5">
          {SUB_ACTIONS.map((sub) => {
            const Icon = sub.icon;
            const active = activeAction === sub.id;
            return (
              <button
                key={sub.id}
                type="button"
                aria-pressed={active}
                disabled={isBusy}
                onClick={() => handleActionTab(sub.id)}
                className={`px-2.5 py-1.5 rounded-lg text-xs font-bold border inline-flex items-center gap-1.5 leading-snug transition-colors ${
                  active
                    ? 'bg-violet-500/25 text-violet-100 border-violet-400/70'
                    : 'bg-black/40 text-gray-300 border-fantasy-border/45 hover:text-white'
                }`}
              >
                <Icon size={12} aria-hidden="true" />
                <span>{t(sub.key, sub.fallback)}</span>
              </button>
            );
          })}
        </div>

        {/* Rune Inscribe / Reforge Controls */}
        {isRuneAction ? (
          spells.length === 0 ? (
            <p className="text-xs text-gray-400 italic leading-snug">
              {t('workshop.spellcraft.no_eligible_spells', 'No eligible spells for Spellcraft.')}
            </p>
          ) : (
            <div className="space-y-2 pt-1 border-t border-fantasy-border/35">
              <div className="flex flex-wrap items-center gap-2">
                <label
                  htmlFor="spellcraft-spell-select"
                  className="text-[11px] font-semibold text-gray-300 leading-snug"
                >
                  {t('workshop.spellcraft.choose_spell', 'Choose Spell')}:
                </label>
                <select
                  id="spellcraft-spell-select"
                  value={selectedSpell?.spell_id || ''}
                  disabled={isBusy}
                  onChange={(e) => {
                    const nextId = e.target.value;
                    setSelectedSpellId(nextId);
                    setSlotIndex(0);
                    triggerPreview({ spell_id: nextId });
                  }}
                  className="bg-black/65 border border-fantasy-border/60 rounded-lg px-2 py-1 text-xs text-gray-100 focus:border-fantasy-accent focus:outline-none"
                >
                  {spells.map((sp) => (
                    <option key={sp.spell_id} value={sp.spell_id}>
                      {sp.name} (T{sp.tier || 3})
                    </option>
                  ))}
                </select>

                {selectedSpell && (
                  <span className="text-[10.5px] font-mono px-2 py-0.5 rounded bg-violet-950/70 text-violet-200 border border-violet-700/55 leading-snug">
                    {t('workshop.spellcraft.rune_slots', {
                      used: selectedSpell.rune_slots_used ?? currentRunes.length,
                      max: selectedSpell.rune_slots_max ?? 1,
                      defaultValue: `Runes ${selectedSpell.rune_slots_used ?? currentRunes.length}/${selectedSpell.rune_slots_max ?? 1}`,
                    })}
                  </span>
                )}
              </div>

              {currentRunes.length > 0 && (
                <div className="flex flex-wrap items-center gap-1.5">
                  {currentRunes.map((rId, rIdx) => (
                    <span
                      key={`${rId}-${rIdx}`}
                      title={resolveRuneDescription(t, rId) || undefined}
                      className="text-[10.5px] px-2 py-0.5 rounded bg-purple-950/65 text-purple-200 border border-purple-700/55 font-semibold leading-snug"
                    >
                      ◈ {resolveRuneLabel(t, rId)}
                    </span>
                  ))}
                </div>
              )}

              {activeAction === 'reforge_rune' && currentRunes.length > 0 && (
                <div className="flex flex-wrap items-center gap-2">
                  <label
                    htmlFor="spellcraft-slot-select"
                    className="text-[11px] font-semibold text-gray-300 leading-snug"
                  >
                    {t('workshop.spellcraft.choose_rune_slot', 'Rune Slot')}:
                  </label>
                  <select
                    id="spellcraft-slot-select"
                    value={slotIndex}
                    disabled={isBusy}
                    onChange={(e) => setSlotIndex(Number(e.target.value))}
                    className="bg-black/65 border border-fantasy-border/60 rounded-lg px-2 py-1 text-xs text-gray-100 focus:border-fantasy-accent focus:outline-none"
                  >
                    {currentRunes.map((rId, idx) => (
                      <option key={`${rId}-${idx}`} value={idx}>
                        #{idx + 1}: {resolveRuneLabel(t, rId)}
                      </option>
                    ))}
                  </select>
                </div>
              )}

              {isInscribeCapped && (
                <p className="text-[11px] text-amber-200 bg-amber-950/45 border border-amber-700/50 rounded-lg px-2.5 py-1.5 leading-snug">
                  {t('workshop.spellcraft.runes_capped', 'Rune capacity reached')}
                </p>
              )}

              {hasNoRunesToReforge && (
                <p className="text-[11px] text-amber-200 bg-amber-950/45 border border-amber-700/50 rounded-lg px-2.5 py-1.5 leading-snug">
                  {t(
                    'workshop.spellcraft.no_runes_to_reforge',
                    'No inscribed runes to reforge on this spell.'
                  )}
                </p>
              )}
            </div>
          )
        ) : (
          /* Commission Grimoire Filters */
          <div className="space-y-2 pt-1 border-t border-fantasy-border/35">
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
              <label className="space-y-1 text-[11px]">
                <span className="block font-semibold text-gray-300 leading-snug">
                  {t('workshop.spellcraft.commission_tier', 'Tier')}
                </span>
                <select
                  aria-label={t('workshop.spellcraft.commission_tier', 'Tier')}
                  value={commissionTier}
                  disabled={isBusy}
                  onChange={(e) => {
                    const nextTier = Number(e.target.value);
                    setCommissionTier(nextTier);
                    triggerPreview({ tier: nextTier });
                  }}
                  className="w-full bg-black/65 border border-fantasy-border/60 rounded-lg px-2 py-1 text-xs text-gray-100 focus:border-fantasy-accent focus:outline-none"
                >
                  <option value={3}>{t('workshop.spellcraft.tier_3', 'Novice (Tier 3)')}</option>
                  <option value={2}>{t('workshop.spellcraft.tier_2', 'Adept (Tier 2)')}</option>
                  <option value={1} disabled={!allowedTiers.includes(1)}>
                    {t('workshop.spellcraft.tier_1', 'Master (Tier 1)')}
                  </option>
                </select>
              </label>

              <label className="space-y-1 text-[11px]">
                <span className="block font-semibold text-gray-300 leading-snug">
                  {t('workshop.spellcraft.commission_art', 'Art')}
                </span>
                <select
                  aria-label={t('workshop.spellcraft.commission_art', 'Art')}
                  value={commissionArt}
                  disabled={isBusy}
                  onChange={(e) => {
                    const nextArt = e.target.value;
                    setCommissionArt(nextArt);
                    triggerPreview({ art: nextArt });
                  }}
                  className="w-full bg-black/65 border border-fantasy-border/60 rounded-lg px-2 py-1 text-xs text-gray-100 focus:border-fantasy-accent focus:outline-none"
                >
                  <option value="any">{t('workshop.spellcraft.any_art', 'Any Art')}</option>
                  {ARCANE_ARTS.map((artId) => (
                    <option key={artId} value={artId}>
                      {resolveArtLabel(t, artId, session || scenarioKey)}
                    </option>
                  ))}
                </select>
              </label>

              <label className="space-y-1 text-[11px]">
                <span className="block font-semibold text-gray-300 leading-snug">
                  {t('workshop.spellcraft.commission_element', 'Element')}
                </span>
                <select
                  aria-label={t('workshop.spellcraft.commission_element', 'Element')}
                  value={commissionElement}
                  disabled={isBusy}
                  onChange={(e) => {
                    const nextEl = e.target.value;
                    setCommissionElement(nextEl);
                    triggerPreview({ element: nextEl });
                  }}
                  className="w-full bg-black/65 border border-fantasy-border/60 rounded-lg px-2 py-1 text-xs text-gray-100 focus:border-fantasy-accent focus:outline-none"
                >
                  <option value="any">{t('workshop.spellcraft.any_element', 'Any Element')}</option>
                  {CANONICAL_MAGIC_ELEMENTS.map((el) => (
                    <option key={el} value={el}>
                      {resolveElementLabel(t, el, scenarioKey)}
                    </option>
                  ))}
                </select>
              </label>
            </div>

            {!allowedTiers.includes(1) && (
              <p className="text-[10.5px] text-amber-200/90 leading-snug">
                {t(
                  'workshop.spellcraft.master_venue_required',
                  'Master Tier 1 commissions require a Master magic venue.'
                )}
              </p>
            )}
          </div>
        )}
      </div>

      {/* Pick-1-of-3 Offers */}
      <div className="space-y-2">
        <div className="text-[11px] font-bold uppercase tracking-wider text-gray-300 leading-snug">
          {t('workshop.spellcraft.choose_offer', 'Pick 1 of 3 Offers')}
        </div>

        {offers.length === 0 ? (
          <div className="rounded-xl border border-fantasy-border/35 bg-fantasy-panel/40 p-4 text-center text-xs text-gray-400 leading-snug">
            {spellcraft?.reason ||
              t('workshop.spellcraft.no_eligible_spells', 'No eligible spells for Spellcraft.')}
          </div>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
            {offers.map((offer, idx) => {
              const offerCost = Number(offer.cost || 0);
              const unaffordable = currentGold < offerCost;
              const blocked =
                isBusy ||
                unaffordable ||
                isInscribeCapped ||
                hasNoRunesToReforge ||
                isTier1Locked;

              const actionBtnLabel =
                activeAction === 'inscribe_rune'
                  ? t('workshop.spellcraft.inscribe_rune', 'Inscribe Rune')
                  : activeAction === 'reforge_rune'
                    ? t('workshop.spellcraft.reforge_rune', 'Reforge Rune')
                    : t('workshop.spellcraft.commission_grimoire', 'Commission Grimoire');

              const offerTitle =
                activeAction === 'commission_grimoire'
                  ? offer.name
                  : resolveRuneLabel(t, offer.rune_id || offer.name);
              const offerDesc =
                activeAction === 'commission_grimoire'
                  ? offer.description
                  : resolveRuneDescription(t, offer.rune_id) || offer.description;

              return (
                <div
                  key={offer.choice_key || idx}
                  data-testid={`spellcraft-offer-${idx}`}
                  className="rounded-xl bg-fantasy-panel/70 border border-fantasy-border/50 p-3 flex flex-col justify-between gap-2 min-w-0"
                >
                  <div className="space-y-1.5 min-w-0">
                    <div className="flex flex-wrap items-center justify-between gap-1">
                      <span className="font-bold text-xs text-gray-100 leading-snug break-words">
                        {offerTitle}
                      </span>
                      {offer.tier && (
                        <span className="text-[9.5px] font-mono px-1.5 py-0.5 rounded bg-black/50 text-gray-300 border border-fantasy-border/45 leading-snug">
                          T{offer.tier}
                        </span>
                      )}
                    </div>

                    {activeAction === 'commission_grimoire' ? (
                      <div className="flex flex-wrap gap-1 text-[10px]">
                        {offer.art && (
                          <span className="px-1.5 py-0.5 rounded bg-indigo-950/75 text-indigo-200 border border-indigo-700/50 font-semibold leading-snug">
                            {resolveArtLabel(t, offer.art, session || scenarioKey)}
                          </span>
                        )}
                        {offer.element && (
                          <span className="px-1.5 py-0.5 rounded bg-cyan-950/75 text-cyan-200 border border-cyan-700/50 font-semibold leading-snug">
                            {resolveElementLabel(t, offer.element, scenarioKey)}
                          </span>
                        )}
                        {Number(offer.mp_cost || 0) > 0 && (
                          <span className="px-1.5 py-0.5 rounded bg-blue-950/75 text-blue-200 border border-blue-700/50 font-mono leading-snug">
                            {offer.mp_cost} MP
                          </span>
                        )}
                      </div>
                    ) : (
                      offer.type && (
                        <span className="inline-block text-[9.5px] uppercase px-1.5 py-0.5 rounded bg-violet-950/70 text-violet-200 border border-violet-700/50 font-semibold leading-snug">
                          {offer.type}
                        </span>
                      )
                    )}

                    {offerDesc && (
                      <p className="text-[11px] text-gray-300 leading-snug break-words">
                        {offerDesc}
                      </p>
                    )}
                  </div>

                  <div className="space-y-1 pt-1">
                    {unaffordable && (
                      <p className="text-[10px] text-rose-300 font-semibold leading-snug">
                        {t('workshop.spellcraft.insufficient_gold', 'Not enough gold.')}
                      </p>
                    )}
                    <MotionButton
                      disabled={blocked}
                      onClick={() => handleCommitOffer(offer)}
                      className="w-full px-2.5 py-1.5 rounded-lg bg-violet-500/20 hover:bg-violet-500/30 text-violet-100 border border-violet-500/55 text-xs font-bold flex flex-wrap items-center justify-center gap-1 leading-snug disabled:opacity-40 transition-colors"
                    >
                      <span>{actionBtnLabel}</span>
                      <span>({formatScenarioCurrency(offerCost, scenarioKey)})</span>
                    </MotionButton>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}

import { useRef } from 'react';
import { Home, Key, MapPin, RefreshCw, X } from 'lucide-react';
import { formatScenarioCurrency } from '../../utils/currency';

const PhoneRealtyApp = ({
  realtyData,
  loadingRealty,
  realtyBusy,
  realtyBanner,
  onClearBanner,
  realtySubTab,
  onChangeSubTab,
  selectedSpareKeyNpc,
  onSelectSpareKeyNpc,
  onRefreshRealty,
  onSetPrimaryProperty,
  onManageSpareKey,
  onBuyProperty,
  commsOffline = false,
  scenario = 'fantasy',
  t,
}) => {
  const tabRefs = useRef({});
  const ownedCount =
    (realtyData?.starter_quarters ? 1 : 0) + (realtyData?.owned_properties?.length || 0);
  const marketCount = realtyData?.catalog?.length || 0;

  return (
    <div className="flex flex-col h-full space-y-2.5 min-h-0">
      {/* Header + Balance / Slot Bonus */}
      <div className="flex items-center justify-between pb-1.5 border-b border-white/10 shrink-0 gap-2">
        <h4 className="font-bold text-base text-gray-100 flex items-center gap-1.5 min-w-0">
          <Home size={16} className="text-emerald-300 shrink-0" aria-hidden="true" />
          <span>{t('realty.app_name', 'Realty & Deeds')}</span>
        </h4>
        <div className="flex items-center gap-1.5 shrink-0">
          <button
            type="button"
            disabled={loadingRealty || realtyBusy}
            onClick={onRefreshRealty}
            aria-label={t('realty.refresh', 'Refresh')}
            title={t('realty.refresh', 'Refresh')}
            className="p-1.5 rounded-xl bg-white/[0.06] hover:bg-white/[0.12] text-gray-200 border border-white/15 transition-colors cursor-pointer disabled:text-gray-400 disabled:bg-white/[0.03] disabled:cursor-not-allowed"
          >
            <RefreshCw
              size={13}
              className={loadingRealty ? 'animate-spin text-emerald-300' : ''}
              aria-hidden="true"
            />
          </button>
          <span className="text-[11px] font-mono tabular-nums px-2 py-0.5 rounded-full bg-amber-950/60 text-amber-200 border border-amber-400/40 font-semibold leading-none">
            {formatScenarioCurrency(realtyData?.gold ?? 0, scenario)}
          </span>
          <span
            className="text-[11px] font-mono tabular-nums px-2 py-0.5 rounded-full bg-emerald-950/60 text-emerald-200 border border-emerald-400/40 font-semibold leading-none"
            title={t('realty.slot_bonus_tooltip', 'Safehouse Storage Bonus')}
          >
            +{realtyData?.property_slot_bonus ?? 0} {t('realty.slots_bonus', 'Slots')}
          </span>
        </div>
      </div>

      {/* Feedback Banner */}
      {realtyBanner && (
        <div
          role={realtyBanner.type === 'error' ? 'alert' : 'status'}
          className={`px-2.5 py-2 rounded-xl text-xs border flex items-center justify-between gap-2 shrink-0 ${
            realtyBanner.type === 'error'
              ? 'bg-rose-950/55 border-rose-500/45 text-rose-100'
              : 'bg-emerald-950/50 border-emerald-500/45 text-emerald-100'
          }`}
        >
          <span className="leading-snug">{realtyBanner.text}</span>
          <button
            type="button"
            onClick={onClearBanner}
            aria-label={t('common.dismiss', 'Dismiss')}
            className="text-gray-300 hover:text-white cursor-pointer shrink-0"
          >
            <X size={13} aria-hidden="true" />
          </button>
        </div>
      )}

      {/* Sub-tabs */}
      <div
        role="tablist"
        aria-label={t('realty.tabs_aria', 'Property views')}
        onKeyDown={(e) => {
          if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
            e.preventDefault();
            const next = realtySubTab === 'owned' ? 'market' : 'owned';
            onChangeSubTab(next);
            tabRefs.current[next]?.focus();
          }
        }}
        className="grid grid-cols-2 gap-1 bg-white/[0.06] p-1 rounded-xl shrink-0"
      >
        <button
          ref={(el) => {
            tabRefs.current.owned = el;
          }}
          type="button"
          role="tab"
          aria-selected={realtySubTab === 'owned'}
          tabIndex={realtySubTab === 'owned' ? 0 : -1}
          onClick={() => onChangeSubTab('owned')}
          className={`py-1.5 px-2 rounded-lg text-xs font-semibold transition-colors cursor-pointer ${
            realtySubTab === 'owned'
              ? 'bg-emerald-500/25 text-emerald-100 border border-emerald-400/50'
              : 'text-gray-300 hover:text-white border border-transparent'
          }`}
        >
          {t('realty.tab_owned', 'My Residences')} ({ownedCount})
        </button>
        <button
          ref={(el) => {
            tabRefs.current.market = el;
          }}
          type="button"
          role="tab"
          aria-selected={realtySubTab === 'market'}
          tabIndex={realtySubTab === 'market' ? 0 : -1}
          onClick={() => onChangeSubTab('market')}
          className={`py-1.5 px-2 rounded-lg text-xs font-semibold transition-colors cursor-pointer ${
            realtySubTab === 'market'
              ? 'bg-amber-500/25 text-amber-100 border border-amber-400/50'
              : 'text-gray-300 hover:text-white border border-transparent'
          }`}
        >
          {t('realty.tab_market', 'Market Deeds')} ({marketCount})
        </button>
      </div>

      {/* Body */}
      <div className="flex-1 overflow-y-auto custom-scrollbar pr-0.5 min-h-0">
        {loadingRealty && !realtyData ? (
          <div className="py-10 text-center text-xs text-gray-300">
            {t('realty.loading', 'Loading urban property registry...')}
          </div>
        ) : realtySubTab === 'owned' ? (
          <>
            {realtyData?.starter_quarters &&
              (() => {
                const sq = realtyData.starter_quarters;
                return (
                  <div className="hk-phone-row py-3 px-1 space-y-2">
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <div className="flex items-center gap-1.5 flex-wrap">
                          <span className="text-xs font-semibold text-gray-100">{sq.name}</span>
                          <span className="text-[11px] px-1.5 py-0.5 rounded-full bg-teal-950/70 text-teal-200 border border-teal-400/45 uppercase font-semibold leading-none">
                            {t('realty.badge_starter', 'Starter Quarters')}
                          </span>
                          {Boolean(sq.is_primary) && (
                            <span className="text-[11px] px-1.5 py-0.5 rounded-full bg-emerald-950/70 text-emerald-200 border border-emerald-400/50 uppercase font-semibold leading-none">
                              ★ {t('realty.primary_home', 'Primary Home')}
                            </span>
                          )}
                        </div>
                        <p className="text-xs text-gray-300 mt-0.5 flex items-center gap-1">
                          <MapPin
                            size={12}
                            className="text-teal-300 shrink-0"
                            aria-hidden="true"
                          />
                          <span>
                            {sq.zone_name}
                            {sq.room_name ? ` • ${sq.room_name}` : ''}
                          </span>
                        </p>
                      </div>
                      {!sq.is_primary && (
                        <button
                          type="button"
                          disabled={realtyBusy || commsOffline}
                          title={
                            commsOffline ? t('phone.no_signal_banner', 'No Signal') : undefined
                          }
                          onClick={() => onSetPrimaryProperty(sq.property_id)}
                          className="px-2.5 py-1 rounded-lg text-xs font-semibold bg-white/[0.08] hover:bg-white/[0.14] text-emerald-200 border border-emerald-400/40 shrink-0 cursor-pointer disabled:text-gray-400 disabled:bg-white/[0.03] disabled:border-white/10 disabled:cursor-not-allowed"
                        >
                          {t('realty.set_primary', 'Set Primary')}
                        </button>
                      )}
                    </div>
                    {sq.description && (
                      <p className="text-xs text-gray-200 leading-snug">{sq.description}</p>
                    )}
                    <p className="text-xs text-gray-300 italic">
                      {t(
                        'realty.starter_spare_key_note',
                        'Assigned quarters relocate on transfer. Buy a permanent deed to share Spare Keys.'
                      )}
                    </p>
                  </div>
                );
              })()}

            {(realtyData?.owned_properties || []).length === 0 ? (
              <div className="py-8 text-center space-y-2">
                <p className="text-xs text-gray-300">
                  {t('realty.no_deeds_owned', 'No permanent property deeds owned yet.')}
                </p>
                <button
                  type="button"
                  onClick={() => onChangeSubTab('market')}
                  className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-amber-500/20 hover:bg-amber-500/30 text-amber-100 border border-amber-400/45 cursor-pointer"
                >
                  {t('realty.browse_market', 'Browse Market Deeds')}
                </button>
              </div>
            ) : (
              (realtyData?.owned_properties || []).map((prop) => {
                const holders = prop.spare_key_holders || [];
                const holderIds = new Set(holders.map((h) => String(h.npc_id).toLowerCase()));
                const availableContacts = (realtyData?.eligible_spare_key_contacts || []).filter(
                  (c) => !holderIds.has(String(c.npc_id).toLowerCase())
                );
                const selectedCandidate = selectedSpareKeyNpc[prop.property_id];
                const chosenNpc = availableContacts.some((c) => c.npc_id === selectedCandidate)
                  ? selectedCandidate
                  : availableContacts[0]?.npc_id || '';

                return (
                  <div key={prop.property_id} className="hk-phone-row py-3 px-1 space-y-2">
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <div className="flex items-center gap-1.5 flex-wrap">
                          <span className="text-[11px] font-mono tabular-nums px-1.5 py-0.5 rounded bg-amber-950/60 text-amber-200 border border-amber-400/40 font-semibold leading-none">
                            T{prop.tier}
                          </span>
                          <span className="text-xs font-semibold text-gray-100">{prop.name}</span>
                          {Boolean(prop.is_primary) && (
                            <span className="text-[11px] px-1.5 py-0.5 rounded-full bg-emerald-950/70 text-emerald-200 border border-emerald-400/50 uppercase font-semibold leading-none">
                              ★ {t('realty.primary_home', 'Primary Home')}
                            </span>
                          )}
                        </div>
                        <p className="text-xs text-gray-300 mt-0.5 flex items-center gap-1">
                          <MapPin
                            size={12}
                            className="text-emerald-300 shrink-0"
                            aria-hidden="true"
                          />
                          <span>{prop.zone_name}</span>
                        </p>
                      </div>
                      {!prop.is_primary && (
                        <button
                          type="button"
                          disabled={realtyBusy || commsOffline}
                          title={
                            commsOffline ? t('phone.no_signal_banner', 'No Signal') : undefined
                          }
                          onClick={() => onSetPrimaryProperty(prop.property_id)}
                          className="px-2.5 py-1 rounded-lg text-xs font-semibold bg-white/[0.08] hover:bg-white/[0.14] text-emerald-200 border border-emerald-400/40 shrink-0 cursor-pointer disabled:text-gray-400 disabled:bg-white/[0.03] disabled:border-white/10 disabled:cursor-not-allowed"
                        >
                          {t('realty.set_primary', 'Set Primary')}
                        </button>
                      )}
                    </div>

                    <div className="flex flex-wrap gap-1.5">
                      {prop.base_slots > 0 && (
                        <span className="text-[11px] px-1.5 py-0.5 rounded-full bg-emerald-950/60 text-emerald-200 border border-emerald-400/40 font-mono tabular-nums leading-none">
                          +{prop.base_slots} {t('realty.slots_bonus', 'Slots')}
                        </span>
                      )}
                      {Number(prop.rest_multiplier || 1) > 1 && (
                        <span className="text-[11px] px-1.5 py-0.5 rounded-full bg-sky-950/60 text-sky-200 border border-sky-400/40 font-mono tabular-nums leading-none">
                          {t('realty.rest_perk', '{{mult}}x Rest', {
                            mult: prop.rest_multiplier,
                          })}
                        </span>
                      )}
                      {Number(prop.cha_invite_dc_mod || 0) < 0 && (
                        <span className="text-[11px] px-1.5 py-0.5 rounded-full bg-purple-950/60 text-purple-200 border border-purple-400/40 font-mono tabular-nums leading-none">
                          {t('realty.invite_dc_perk', '{{mod}} Invite DC', {
                            mod: prop.cha_invite_dc_mod,
                          })}
                        </span>
                      )}
                      {Number(prop.hangout_affinity_bonus || 0) > 0 && (
                        <span className="text-[11px] px-1.5 py-0.5 rounded-full bg-pink-950/60 text-pink-200 border border-pink-400/40 font-mono tabular-nums leading-none">
                          {t('realty.affinity_perk', '+{{bonus}} Affinity', {
                            bonus: prop.hangout_affinity_bonus,
                          })}
                        </span>
                      )}
                    </div>

                    {prop.description && (
                      <p className="text-xs text-gray-200 leading-snug">{prop.description}</p>
                    )}

                    <div className="pt-1.5 space-y-1.5">
                      <div className="text-xs font-semibold text-gray-200 flex items-center gap-1">
                        <Key size={12} className="text-amber-300" aria-hidden="true" />
                        <span>{t('realty.spare_keys_label', 'Spare Key Holders')}</span>
                      </div>
                      {holders.length > 0 && (
                        <div className="flex flex-wrap gap-1.5">
                          {holders.map((h) => (
                            <span
                              key={h.npc_id}
                              className="inline-flex items-center gap-1 text-xs px-2 py-0.5 rounded-full bg-amber-950/55 text-amber-100 border border-amber-400/40"
                            >
                              <span>{h.name}</span>
                              <button
                                type="button"
                                disabled={realtyBusy || commsOffline}
                                onClick={() => onManageSpareKey(prop.property_id, h.npc_id, true)}
                                aria-label={t('realty.revoke_key', 'Revoke Key')}
                                title={t('realty.revoke_key', 'Revoke Key')}
                                className="text-rose-200 hover:text-white ml-0.5 cursor-pointer disabled:text-gray-400 disabled:cursor-not-allowed"
                              >
                                <X size={12} aria-hidden="true" />
                              </button>
                            </span>
                          ))}
                        </div>
                      )}
                      {availableContacts.length > 0 ? (
                        <div className="flex items-center gap-1.5">
                          <select
                            value={chosenNpc}
                            disabled={commsOffline}
                            aria-label={t('realty.spare_keys_label', 'Spare Key Holders')}
                            onChange={(e) =>
                              onSelectSpareKeyNpc(prop.property_id, e.target.value)
                            }
                            className="hk-input flex-1 px-2 py-1 text-xs"
                          >
                            {availableContacts.map((c) => (
                              <option key={c.npc_id} value={c.npc_id}>
                                {c.name} ({c.is_romantic ? '♥' : `+${c.relationship_score}`})
                              </option>
                            ))}
                          </select>
                          <button
                            type="button"
                            disabled={realtyBusy || commsOffline || !chosenNpc}
                            onClick={() => onManageSpareKey(prop.property_id, chosenNpc, false)}
                            className="px-2.5 py-1 rounded-lg text-xs font-semibold bg-amber-500/20 hover:bg-amber-500/30 text-amber-100 border border-amber-400/45 shrink-0 cursor-pointer disabled:text-gray-400 disabled:bg-white/[0.03] disabled:border-white/10 disabled:cursor-not-allowed"
                          >
                            {t('realty.give_spare_key', 'Give Key')}
                          </button>
                        </div>
                      ) : (
                        holders.length === 0 && (
                          <p className="text-xs text-gray-300">
                            {t(
                              'realty.no_eligible_contacts',
                              'Reach Affinity 70+ or romance a contact to give them a Spare Key.'
                            )}
                          </p>
                        )
                      )}
                    </div>
                  </div>
                );
              })
            )}
          </>
        ) : (
          (realtyData?.catalog || []).map((item) => {
            const isOwned = Boolean(item.is_owned);
            const canAfford = Boolean(item.can_afford);
            const disabledReason = isOwned
              ? undefined
              : commsOffline
                ? t('phone.no_signal_banner', 'No Signal')
                : !canAfford
                  ? t('realty.insufficient_funds', 'Insufficient funds')
                  : undefined;

            return (
              <div key={item.property_id} className="hk-phone-row py-3 px-1 space-y-1.5">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="flex items-center gap-1.5 flex-wrap">
                      <span className="text-[11px] font-mono tabular-nums px-1.5 py-0.5 rounded bg-amber-950/60 text-amber-200 border border-amber-400/40 font-semibold leading-none">
                        T{item.tier}
                      </span>
                      <span className="text-xs font-semibold text-gray-100">{item.name}</span>
                    </div>
                    <p className="text-xs text-gray-300 mt-0.5 flex items-center gap-1">
                      <MapPin
                        size={12}
                        className="text-amber-300 shrink-0"
                        aria-hidden="true"
                      />
                      <span>{item.zone_name}</span>
                    </p>
                  </div>
                  <button
                    type="button"
                    disabled={isOwned || !canAfford || realtyBusy || commsOffline}
                    title={disabledReason}
                    onClick={() => onBuyProperty(item.property_id)}
                    className={`px-2.5 py-1 rounded-lg text-xs font-semibold tabular-nums transition-colors shrink-0 border ${
                      isOwned
                        ? 'bg-emerald-950/60 text-emerald-200 border-emerald-400/45 cursor-default'
                        : commsOffline || !canAfford || realtyBusy
                          ? 'bg-white/[0.03] text-gray-400 border-white/10 cursor-not-allowed'
                          : 'bg-amber-500/25 hover:bg-amber-500/35 text-amber-100 border-amber-400/50 cursor-pointer'
                    }`}
                  >
                    {isOwned
                      ? `✓ ${t('realty.deed_owned', 'Owned')}`
                      : commsOffline
                        ? t('phone.status_bar.no_signal', 'No Signal')
                        : !canAfford
                          ? t('realty.insufficient_funds_short', 'Funds')
                          : `${t('realty.buy_deed', 'Buy')} • ${formatScenarioCurrency(item.price, scenario)}`}
                  </button>
                </div>

                <div className="flex flex-wrap gap-1.5">
                  {item.base_slots > 0 && (
                    <span className="text-[11px] px-1.5 py-0.5 rounded-full bg-emerald-950/60 text-emerald-200 border border-emerald-400/40 font-mono tabular-nums leading-none">
                      +{item.base_slots} {t('realty.slots_bonus', 'Slots')}
                    </span>
                  )}
                  {Number(item.rest_multiplier || 1) > 1 && (
                    <span className="text-[11px] px-1.5 py-0.5 rounded-full bg-sky-950/60 text-sky-200 border border-sky-400/40 font-mono tabular-nums leading-none">
                      {t('realty.rest_perk', '{{mult}}x Rest', {
                        mult: item.rest_multiplier,
                      })}
                    </span>
                  )}
                  {Number(item.cha_invite_dc_mod || 0) < 0 && (
                    <span className="text-[11px] px-1.5 py-0.5 rounded-full bg-purple-950/60 text-purple-200 border border-purple-400/40 font-mono tabular-nums leading-none">
                      {t('realty.invite_dc_perk', '{{mod}} Invite DC', {
                        mod: item.cha_invite_dc_mod,
                      })}
                    </span>
                  )}
                  {Number(item.hangout_affinity_bonus || 0) > 0 && (
                    <span className="text-[11px] px-1.5 py-0.5 rounded-full bg-pink-950/60 text-pink-200 border border-pink-400/40 font-mono tabular-nums leading-none">
                      {t('realty.affinity_perk', '+{{bonus}} Affinity', {
                        bonus: item.hangout_affinity_bonus,
                      })}
                    </span>
                  )}
                </div>

                {item.description && (
                  <p className="text-xs text-gray-200 leading-snug">{item.description}</p>
                )}
              </div>
            );
          })
        )}
      </div>
    </div>
  );
};

export default PhoneRealtyApp;

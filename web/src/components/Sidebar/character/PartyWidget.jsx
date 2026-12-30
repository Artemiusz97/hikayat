import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Heart, Shield, Sparkles, UserCheck, UserMinus, Zap } from 'lucide-react';
import { apiCall } from '../../../api/client';
import { isAnomalousScenarioKey } from '../../../utils/session';
import { StatusEffectBadge } from './CharacterSheet';

const MiniBar = ({ label, current, max, color, icon: Icon }) => {
  const safeCurrent = Math.max(0, current || 0);
  const safeMax = Math.max(1, max || 1);
  const pct = Math.min(100, Math.round((safeCurrent / safeMax) * 100));

  return (
    <div className="flex items-center gap-1.5 text-[11px]">
      <div className="flex items-center gap-0.5 text-gray-300 font-semibold min-w-[2.5rem] shrink-0">
        <Icon size={11} className={color.text} aria-hidden="true" />
        <span>{label}</span>
      </div>
      <div className="flex-1 h-1.5 bg-black/70 rounded-full overflow-hidden border border-fantasy-border/40">
        <div
          className={`h-full ${color.bg} transition-all duration-300`}
          style={{ width: `${pct}%` }}
        />
      </div>
      <span className="font-mono text-[11px] text-gray-300 min-w-[3.75rem] shrink-0 text-right tabular-nums">
        {safeCurrent}/{safeMax}
      </span>
    </div>
  );
};

const CompanionCard = ({ member, onDismiss, dismissing, isAnomalousScenario = false }) => {
  const { t } = useTranslation();
  const name = member.name || t('party.companion_default', 'Companion');
  const role = member.char_class || member.role || t('party.allied_companion', 'Allied Companion');
  const level = member.level || 1;
  const memberAnomTag = member.anomalous_npc_tag || member.basic_info?.anomalous_npc_tag || null;
  const isSpecialAgent = Boolean(memberAnomTag === 'special_agent' || member.is_special_agent);
  const isFolkloreLocal = Boolean(memberAnomTag === 'folklore_local' || member.is_folklore_local);
  const isCivilian = Boolean(!isSpecialAgent && !isFolkloreLocal && memberAnomTag === 'civilian');
  const showUnawakenedPenalty = Boolean(isAnomalousScenario && isCivilian);
  const agentTier = member.agent_tier || null;
  const hp = member.hp !== undefined ? member.hp : member.max_hp || 20;
  const maxHp = member.max_hp || 20;
  const mp = member.mp !== undefined ? member.mp : member.max_mp || 10;
  const maxMp = member.max_mp || 10;

  let statusList = [];
  if (Array.isArray(member.status_effects)) {
    statusList = member.status_effects;
  } else if (typeof member.status_effects === 'string' && member.status_effects.trim()) {
    try {
      statusList = JSON.parse(member.status_effects);
    } catch {
      statusList = member.status_effects
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean);
    }
  }
  if (Array.isArray(statusList)) {
    statusList = statusList.filter((s) => {
      const str = typeof s === 'string' ? s.trim() : (s?.name || '').trim();
      return str && !['[]', '{}', '""', "''", 'none', 'null'].includes(str.toLowerCase());
    });
  }

  return (
    <div className="hk-flat-section space-y-2">
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          <div className="w-7 h-7 rounded-full flex items-center justify-center shrink-0 border bg-indigo-950/60 border-indigo-700/50 text-indigo-200">
            <Sparkles size={13} aria-hidden="true" />
          </div>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="font-semibold text-xs text-gray-100 leading-snug">{name}</span>
              <span className="hk-chip text-[11px] bg-indigo-950/60 text-indigo-200">
                {t('party.npc_badge', 'Ally')}
              </span>
              {isSpecialAgent && (
                <span className="hk-chip text-[11px] bg-cyan-950/70 text-cyan-200">
                  {agentTier
                    ? t('contacts.special_agent_tier_badge', {
                        tier: agentTier,
                        defaultValue: `Agent · ${agentTier}`,
                      })
                    : t('contacts.special_agent_badge', 'Special Agent')}
                </span>
              )}
              {isFolkloreLocal && (
                <span className="hk-chip text-[11px] bg-purple-950/70 text-purple-200">
                  {t('contacts.folklore_local_badge', 'Folklore Native')}
                </span>
              )}
              {showUnawakenedPenalty && (
                <span
                  data-testid="civilian-unawakened-penalty-badge"
                  className="hk-chip text-[11px] bg-amber-950/70 text-amber-200"
                >
                  {t(
                    'codex.unawakened_penalty_badge',
                    'Unawakened (Mundane vs. Anomaly: -50% DMG · Cannot harm Incorporeal)'
                  )}
                </span>
              )}
            </div>
            <div className="text-xs text-gray-300 leading-snug flex flex-wrap items-center gap-1">
              <span>{role}</span>
              <span>·</span>
              <span className="font-mono text-[11px] tabular-nums">Lv {level}</span>
            </div>
          </div>
        </div>

        {onDismiss && (
          <button
            type="button"
            disabled={dismissing}
            onClick={() => onDismiss(name)}
            className="hk-btn hk-btn-ghost px-2 py-1 text-[11px] text-rose-200 hover:text-rose-100 shrink-0 disabled:opacity-40"
            title={t('party.dismiss_tooltip', 'Dismiss Companion')}
            aria-label={`${t('party.dismiss', 'Dismiss')} ${name}`}
          >
            <UserMinus size={12} aria-hidden="true" />
            <span>{t('party.dismiss', 'Dismiss')}</span>
          </button>
        )}
      </div>

      <div className="space-y-1">
        <MiniBar
          label="HP"
          current={hp}
          max={maxHp}
          icon={Heart}
          color={{ text: 'text-rose-300', bg: 'bg-rose-500' }}
        />
        <MiniBar
          label="MP"
          current={mp}
          max={maxMp}
          icon={Zap}
          color={{ text: 'text-sky-300', bg: 'bg-sky-500' }}
        />
      </div>

      {statusList.length > 0 && (
        <div className="flex flex-wrap gap-1 pt-0.5">
          {statusList.map((eff, idx) => (
            <StatusEffectBadge key={`${eff?.name || eff}-${idx}`} effect={eff} />
          ))}
        </div>
      )}

      {Array.isArray(member.combat_loadout) && member.combat_loadout.length > 0 && (
        <div className="pt-1.5 border-t border-fantasy-border/25">
          <div className="text-[11px] uppercase tracking-wider text-gray-300 font-semibold mb-1">
            {t('combat.companion_kit', 'Combat Kit')}
          </div>
          <div className="flex flex-wrap gap-1">
            {member.combat_loadout.slice(0, 3).map((sk, idx) => {
              const skObj =
                typeof sk === 'object' && sk !== null
                  ? sk
                  : { id: String(sk), name: String(sk), slot: idx + 1 };
              const skName = skObj.name || skObj.id || `Skill ${idx + 1}`;
              const cdVal = Number(member.skill_cooldowns?.[skObj.id] || 0);
              const slotNum = Number(skObj.slot || idx + 1);
              const slotIcon = slotNum === 1 ? '⚔️' : slotNum === 2 ? '🛡️' : '✨';
              return (
                <span
                  key={`${skObj.id || skName}-${idx}`}
                  className={`text-[11px] px-1.5 py-0.5 rounded border font-mono ${
                    cdVal > 0
                      ? 'bg-neutral-900/70 text-gray-300 border-neutral-700/70'
                      : 'bg-indigo-950/60 text-indigo-200 border-indigo-700/50'
                  }`}
                >
                  {slotIcon} {skName}
                  {cdVal > 0 ? ` [${t('combat.kit_cd', 'CD')}: ${cdVal}t]` : ''}
                </span>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
};

const PartyWidget = ({ session, currentUserId, onSessionUpdated }) => {
  const { t } = useTranslation();
  const [dismissingNpc, setDismissingNpc] = useState(null);

  if (!session) return null;

  const partyNpcs = Array.isArray(session.party_npcs) ? session.party_npcs : [];
  const isAnomalousScenario = isAnomalousScenarioKey(session?.scenario);

  const handleDismissNpc = async (npcName) => {
    if (!session?.id || !currentUserId) return;
    setDismissingNpc(npcName);
    try {
      const data = await apiCall('/api/party/companion', {
        method: 'POST',
        body: JSON.stringify({
          user_id: currentUserId,
          session_id: session.id,
          npc_name: npcName,
          action: 'dismiss',
        }),
      });
      if (onSessionUpdated && Array.isArray(data.party_npcs)) {
        onSessionUpdated({
          ...session,
          party_npcs: data.party_npcs,
          ...(Array.isArray(data.choices) ? { choices: data.choices } : {}),
        });
      }
    } catch {
      // ignore dismiss errors silently
    } finally {
      setDismissingNpc(null);
    }
  };

  if (partyNpcs.length === 0) {
    return (
      <div className="hk-flat-section py-6 text-center space-y-2">
        <div className="mx-auto w-9 h-9 rounded-full bg-fantasy-accent/10 border border-fantasy-accent/25 flex items-center justify-center text-fantasy-accent">
          <Shield size={16} aria-hidden="true" />
        </div>
        <p className="text-xs text-gray-300 leading-relaxed">
          {t('party.no_companions', 'Traveling solo. Recruit allies you meet along your journey.')}
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-2.5 min-w-0">
      <div className="flex items-center justify-between text-xs text-gray-300 px-0.5">
        <span className="inline-flex items-center gap-1.5 font-semibold uppercase tracking-wider">
          <UserCheck size={13} className="text-fantasy-accent" aria-hidden="true" />
          <span>{t('party.companions', 'Companions')}</span>
        </span>
        <span className="font-mono text-[11px] tabular-nums">{partyNpcs.length} / 2</span>
      </div>
      <div className="space-y-2">
        {partyNpcs.map((npc, idx) => (
          <CompanionCard
            key={`npc-${npc.id || npc.name || idx}`}
            member={npc}
            isAnomalousScenario={isAnomalousScenario}
            onDismiss={handleDismissNpc}
            dismissing={dismissingNpc === npc.name}
          />
        ))}
      </div>
    </div>
  );
};

export default PartyWidget;

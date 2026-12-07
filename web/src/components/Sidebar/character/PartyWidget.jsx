import { useEffect, useRef, useState } from 'react';
import { copyToClipboard } from '../../../utils/clipboard';
import { buildInviteLink } from '../../../utils/pendingJoin';
import { isCoopSession } from '../../../utils/session';
import { useTranslation } from 'react-i18next';
import {
  Users,
  Heart,
  Zap,
  UserCheck,
  Shield,
  Sparkles,
  UserMinus,
  UserX,
  Crown,
  Lock,
  Globe,
  RefreshCw,
  DoorOpen,
  MessageSquare,
  Send,
  Share2,
  Check,
  X,
} from 'lucide-react';
import { apiCall } from '../../../api/client';
import { StatusEffectBadge } from './CharacterSheet';
import ConfirmDialog from '../../Common/ConfirmDialog';
import CharLimitHint from '../../Common/CharLimitHint';
import { INPUT_BOUNDS } from '../../../constants/inputBounds';

const MiniBar = ({ label, current, max, color, icon: Icon }) => {
  const safeCurrent = Math.max(0, current || 0);
  const safeMax = Math.max(1, max || 1);
  const pct = Math.min(100, Math.round((safeCurrent / safeMax) * 100));

  return (
    <div className="flex items-center gap-1.5 text-[10px]">
      <div className="flex items-center gap-0.5 text-gray-400 font-bold min-w-[2.5rem] shrink-0">
        <Icon size={10} className={color.text} />
        <span>{label}</span>
      </div>
      <div className="flex-1 h-1.5 bg-black/80 rounded-full overflow-hidden border border-fantasy-border/40">
        <div
          className={`h-full ${color.bg} transition-all duration-300`}
          style={{ width: `${pct}%` }}
        />
      </div>
      <span className="font-mono text-[9px] text-gray-400 min-w-[3.75rem] shrink-0 text-right font-medium tabular-nums">
        {safeCurrent}/{safeMax}
      </span>
    </div>
  );
};

const PartyMemberCard = ({
  member,
  isNpc = false,
  isSelf = false,
  isHost = false,
  canKick = false,
  isOnline = true,
  onDismiss,
  dismissing,
  onKick,
  kicking = false,
  onTriggerAction,
}) => {
  const { t } = useTranslation();
  const name = member.name || (isNpc ? 'Companion' : 'Player');
  const role = member.char_class || member.role || (isNpc ? 'Allied Companion' : 'Adventurer');
  const level = member.level || 1;
  const isSpecialAgent = Boolean(
    isNpc && (member.anomalous_npc_tag === 'special_agent' || member.is_special_agent)
  );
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
  } else {
    statusList = [];
  }

  return (
    <div
      className={`p-2.5 rounded-lg border transition-all ${
        isSelf
          ? 'bg-fantasy-accent/5 border-fantasy-accent/40 shadow-sm'
          : 'bg-black/40 border-fantasy-border/60 hover:border-fantasy-border'
      }`}
    >
      {/* Member Header */}
      <div className="flex items-center justify-between gap-2 mb-1.5">
        <div className="flex items-center gap-2 min-w-0">
          <div className="relative shrink-0">
            <div
              className={`w-6 h-6 rounded-full flex items-center justify-center border text-xs font-bold ${
                isNpc
                  ? 'bg-purple-950/40 border-purple-700/50 text-purple-300'
                  : isSelf
                    ? 'bg-fantasy-accent/20 border-fantasy-accent text-fantasy-accent'
                    : 'bg-blue-950/40 border-blue-700/50 text-blue-300'
              }`}
            >
              {isNpc ? <Sparkles size={11} /> : <UserCheck size={11} />}
            </div>
            {!isNpc && (
              <span
                title={isOnline ? 'Online' : 'Offline'}
                className={`absolute -bottom-0.5 -right-0.5 w-2 h-2 rounded-full border border-black ${
                  isOnline ? 'bg-emerald-400' : 'bg-gray-600'
                }`}
              />
            )}
          </div>
          <div className="min-w-0">
            <div className="flex items-center flex-wrap gap-1.5">
              <span className="font-semibold text-xs text-gray-200 truncate">{name}</span>
              {isSelf && (
                <span className="text-[9px] px-1 py-0.5 bg-fantasy-accent/20 text-fantasy-accent rounded font-bold uppercase">
                  You
                </span>
              )}
              {!isNpc && isHost && (
                <span className="inline-flex items-center gap-0.5 text-[9px] px-1.5 py-0.5 bg-amber-500/20 text-amber-300 rounded font-bold uppercase border border-amber-500/40">
                  <Crown size={9} />
                  {t('coop.host_badge', 'Host')}
                </span>
              )}
              {isNpc &&
                (isSpecialAgent ? (
                  <span className="text-[9px] px-1.5 py-0.5 bg-cyan-950/70 text-cyan-300 rounded font-bold uppercase border border-cyan-700/50">
                    ⚡ {t('codex.special_agent', 'Special Agent')}
                  </span>
                ) : (
                  <span className="text-[9px] px-1 py-0.5 bg-purple-950/60 text-purple-300 rounded font-bold uppercase border border-purple-800/40">
                    NPC
                  </span>
                ))}
              {isNpc && (member.combat_archetype || member.archetype) && (
                <span className="text-[9px] px-1.5 py-0.5 bg-indigo-950/70 text-indigo-200 rounded font-bold uppercase border border-indigo-700/50">
                  {member.combat_archetype || member.archetype}
                </span>
              )}
              {member.clothing_status && (
                <span className="text-[8.5px] font-mono px-1 py-0.5 rounded bg-black/60 text-gray-300 border border-neutral-700/60 leading-tight">
                  {member.clothing_status}
                </span>
              )}
            </div>
            <span className="text-[10px] text-gray-400 font-medium block">
              {agentTier ? `Tier ${agentTier} • ` : ''}Lv.{level} {role}
            </span>
          </div>
        </div>

        {isNpc && onDismiss && (
          <button
            type="button"
            disabled={dismissing}
            onClick={() => onDismiss(name)}
            title={`Dismiss ${name} from party`}
            className="flex items-center gap-1 px-1.5 py-0.5 rounded text-[10px] font-semibold bg-red-950/40 hover:bg-red-900/50 text-red-300 border border-red-800/50 transition-colors shrink-0"
          >
            <UserMinus size={10} />
            <span>{dismissing ? '...' : 'Dismiss'}</span>
          </button>
        )}

        {!isNpc && canKick && onKick && (
          <button
            type="button"
            disabled={kicking}
            onClick={() => onKick(member)}
            title={`${t('coop.kick', 'Kick')} ${name}`}
            aria-label={`${t('coop.kick', 'Kick')} ${name}`}
            className="flex items-center gap-1 px-1.5 py-0.5 rounded text-[10px] font-semibold bg-red-950/40 hover:bg-red-900/50 text-red-300 border border-red-800/50 transition-colors shrink-0 disabled:opacity-40"
          >
            <UserX size={10} />
            <span>{kicking ? '...' : t('coop.kick', 'Kick')}</span>
          </button>
        )}
      </div>

      {/* Mini HP & MP Bars */}
      <div className="space-y-1 bg-black/50 p-1.5 rounded border border-fantasy-border/30">
        <MiniBar
          label="HP"
          current={hp}
          max={maxHp}
          icon={Heart}
          color={{ text: 'text-health', bg: 'bg-health' }}
        />
        <MiniBar
          label="MP"
          current={mp}
          max={maxMp}
          icon={Zap}
          color={{ text: 'text-mana', bg: 'bg-mana' }}
        />
      </div>

      {/* Status Badges */}
      {statusList && statusList.length > 0 && (
        <div className="flex flex-wrap gap-1 mt-1.5">
          {statusList.map((eff, i) => (
            <StatusEffectBadge key={i} effect={eff} />
          ))}
        </div>
      )}

      {/* Companion 3-Slot Archetype Kit & Cooldowns */}
      {isNpc && Array.isArray(member.combat_loadout) && member.combat_loadout.length > 0 && (
        <div className="mt-1.5 pt-1 border-t border-fantasy-border/20">
          <div className="text-[9px] uppercase tracking-wider text-gray-400 font-semibold mb-1">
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
                  className={`text-[9px] px-1.5 py-0.5 rounded border font-mono ${
                    cdVal > 0
                      ? 'bg-neutral-900/80 text-gray-400 border-neutral-700/70'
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

      {/* Companion Quick-Interaction Buttons */}
      {isNpc && onTriggerAction && (
        <div className="grid grid-cols-3 gap-1 mt-1.5 pt-1.5 border-t border-fantasy-border/30">
          <button
            type="button"
            onClick={() =>
              onTriggerAction({
                custom_action_text: `I chat with ${name} about our current situation and tactics.`,
              })
            }
            className="px-1 py-0.5 rounded bg-black/60 hover:bg-purple-950/50 text-gray-300 hover:text-purple-200 border border-fantasy-border/60 hover:border-purple-700/60 text-[9.5px] font-semibold transition-colors truncate"
          >
            💬 Tactics
          </button>
          <button
            type="button"
            onClick={() =>
              onTriggerAction({
                custom_action_text: `I ask ${name} about their personal backstory and past memories.`,
              })
            }
            className="px-1 py-0.5 rounded bg-black/60 hover:bg-cyan-950/50 text-gray-300 hover:text-cyan-200 border border-fantasy-border/60 hover:border-cyan-700/60 text-[9.5px] font-semibold transition-colors truncate"
          >
            📖 Lore
          </button>
          <button
            type="button"
            onClick={() =>
              onTriggerAction({
                custom_action_text: `I warmly compliment and flirt with ${name}.`,
              })
            }
            className="px-1 py-0.5 rounded bg-black/60 hover:bg-pink-950/50 text-gray-300 hover:text-pink-200 border border-fantasy-border/60 hover:border-pink-700/60 text-[9.5px] font-semibold transition-colors truncate"
          >
            💕 Flirt
          </button>
        </div>
      )}
    </div>
  );
};

const PartyWidget = ({
  session,
  currentUserId,
  characterName,
  onlineUserIds = [],
  partyChatMessages = [],
  onSendPartyChat,
  onSessionUpdated,
  onTriggerAction,
  onRegenerateInvite = null,
  onKickMember = null,
  onLeaveCoop = null,
}) => {
  const { t } = useTranslation();
  const [dismissingNpc, setDismissingNpc] = useState(null);
  const [chatText, setChatText] = useState('');
  const [chatError, setChatError] = useState('');
  const [copiedLink, setCopiedLink] = useState(false);
  const [confirmState, setConfirmState] = useState(null); // { mode: 'regen' | 'kick' | 'leave', member? }
  const [coopBusy, setCoopBusy] = useState(false);
  const [coopFeedback, setCoopFeedback] = useState(null);
  const copyTimerRef = useRef(null);

  useEffect(
    () => () => {
      if (copyTimerRef.current) clearTimeout(copyTimerRef.current);
    },
    []
  );

  useEffect(() => {
    if (typeof window === 'undefined' || typeof window.addEventListener !== 'function') return undefined;
    const handlePartyChatError = (event) => {
      const msg =
        event?.detail?.message ||
        t('party.chat_too_long', {
          max: INPUT_BOUNDS.PARTY_CHAT_MAX,
          defaultValue: `Message cannot exceed ${INPUT_BOUNDS.PARTY_CHAT_MAX} characters.`,
        });
      setChatError(msg);
    };
    window.addEventListener('hikayat:party-chat-error', handlePartyChatError);
    return () => window.removeEventListener('hikayat:party-chat-error', handlePartyChatError);
  }, [t]);

  if (!session) return null;

  const partyMembers = session.party_members || [];
  const partyNpcs = session.party_npcs || [];
  const totalMembers = partyMembers.length + partyNpcs.length;
  const coop = isCoopSession(session);
  const hostUserId = session.host_user_id;
  const isHost =
    currentUserId != null &&
    hostUserId != null &&
    String(hostUserId) === String(currentUserId);
  const inviteCode = String(session.invite_code || '').trim();
  const displayCapacity = Math.max(4, Number(session.capacity || 4));

  const handleCopyShareLink = async () => {
    try {
      let shareOrigin = typeof window !== 'undefined' ? window.location.origin : '';
      try {
        const res = await apiCall('/api/server/public-url');
        if (res?.public_url) {
          shareOrigin = res.public_url;
        }
      } catch {
        // fallback to current browser origin
      }
      const inviteUrl = buildInviteLink(inviteCode || session.id, shareOrigin);
      if (await copyToClipboard(inviteUrl)) {
        setCopiedLink(true);
        if (copyTimerRef.current) clearTimeout(copyTimerRef.current);
        copyTimerRef.current = setTimeout(() => setCopiedLink(false), 2500);
      }
    } catch (e) {
      console.error('Failed to copy invite link:', e);
    }
  };

  const handleConfirmAction = async () => {
    if (!confirmState || coopBusy) return;
    setCoopBusy(true);
    setCoopFeedback(null);
    try {
      if (confirmState.mode === 'regen' && onRegenerateInvite) {
        await onRegenerateInvite();
        setCoopFeedback({
          type: 'success',
          text: t('coop.regenerate_success', 'Invite link regenerated.'),
        });
      } else if (confirmState.mode === 'kick' && onKickMember && confirmState.member) {
        await onKickMember(confirmState.member.user_id);
      } else if (confirmState.mode === 'leave' && onLeaveCoop) {
        await onLeaveCoop();
      }
      setConfirmState(null);
    } catch (err) {
      setCoopFeedback({
        type: 'error',
        text: err?.message || t('coop.action_failed', 'Could not complete party action.'),
      });
    } finally {
      setCoopBusy(false);
    }
  };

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
        onSessionUpdated({ ...session, party_npcs: data.party_npcs });
      }
    } catch {
      // ignore
    } finally {
      setDismissingNpc(null);
    }
  };

  const handleSendChat = (e) => {
    e.preventDefault();
    const normalized = String(chatText || '').replace(/\r\n?/g, '\n').trim();
    if (!normalized || !onSendPartyChat) return;
    if (normalized.length > INPUT_BOUNDS.PARTY_CHAT_MAX) {
      setChatError(
        t('party.chat_too_long', {
          max: INPUT_BOUNDS.PARTY_CHAT_MAX,
          defaultValue: `Message cannot exceed ${INPUT_BOUNDS.PARTY_CHAT_MAX} characters.`,
        })
      );
      return;
    }
    const result = onSendPartyChat(chatText, characterName);
    if (result !== false) {
      setChatText('');
      setChatError('');
    }
  };

  return (
    <div className="space-y-3 min-w-0">
      {/* Header */}
      <div className="flex items-start justify-between flex-wrap gap-2 border-b border-fantasy-border/35 pb-2.5">
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2 flex-wrap">
            <Users size={15} className="text-fantasy-accent shrink-0" />
            <h3 className="font-rpg font-bold text-xs sm:text-sm text-gray-100 uppercase tracking-wider">
              {t('party.roster')}
            </h3>
            {coop && (
              <span className="inline-flex items-center gap-1 text-[9px] px-1.5 py-0.5 rounded bg-black/50 border border-fantasy-border/50 text-gray-300 font-semibold uppercase">
                {session.is_public ? <Globe size={9} /> : <Lock size={9} />}
                <span>
                  {session.is_public
                    ? t('coop.visibility_public', 'Public')
                    : t('coop.visibility_private', 'Invite-Only')}
                </span>
              </span>
            )}
          </div>

          {coop && (
            <div className="flex items-center flex-wrap gap-1.5 mt-1.5">
              {inviteCode && (
                <span className="text-[10px] text-gray-400 font-mono">
                  {t('coop.invite_code', 'Invite')}:{' '}
                  <strong className="text-fantasy-accent select-all">{inviteCode}</strong>
                </span>
              )}
              <button
                type="button"
                onClick={handleCopyShareLink}
                className="inline-flex items-center gap-1 text-[10px] px-1.5 py-0.5 rounded bg-fantasy-accent/15 hover:bg-fantasy-accent/25 border border-fantasy-accent/40 text-fantasy-accent font-medium transition-colors"
                title={t('party.copy_invite_tooltip', 'Copy shareable invite link for friends')}
              >
                {copiedLink ? <Check size={10} className="text-green-400" /> : <Share2 size={10} />}
                <span>
                  {copiedLink
                    ? t('coop.invite_copied', 'Invite Link Copied!')
                    : t('coop.copy_invite_link', 'Copy Invite Link')}
                </span>
              </button>
              {isHost && onRegenerateInvite && (
                <button
                  type="button"
                  disabled={coopBusy}
                  onClick={() => setConfirmState({ mode: 'regen' })}
                  className="inline-flex items-center gap-1 text-[10px] px-1.5 py-0.5 rounded bg-gray-500/15 hover:bg-gray-500/25 border border-fantasy-border/50 text-gray-300 hover:text-white font-medium transition-colors disabled:opacity-40"
                  title={t('coop.regenerate_invite', 'Regenerate Link')}
                >
                  <RefreshCw size={10} />
                  <span>{t('coop.regenerate_invite', 'Regenerate')}</span>
                </button>
              )}
            </div>
          )}
        </div>

        <span className="text-[11px] font-mono font-bold text-fantasy-accent bg-black/60 px-2 py-0.5 rounded border border-fantasy-border shrink-0">
          {totalMembers} / {displayCapacity} {t('party.members')}
        </span>
      </div>

      {coopFeedback && (
        <div
          role={coopFeedback.type === 'error' ? 'alert' : 'status'}
          className={`px-2.5 py-1.5 rounded-lg border text-[11px] flex items-center justify-between gap-2 ${
            coopFeedback.type === 'error'
              ? 'bg-red-500/15 border-red-500/40 text-red-200'
              : 'bg-emerald-500/15 border-emerald-500/40 text-emerald-200'
          }`}
        >
          <span>{coopFeedback.text}</span>
          <button
            type="button"
            onClick={() => setCoopFeedback(null)}
            aria-label={t('common.close', 'Close')}
            className="text-gray-400 hover:text-white"
          >
            <X size={12} />
          </button>
        </div>
      )}

      {/* Members List */}
      <div className="space-y-2">
        {/* Human Players */}
        {partyMembers.map((member) => {
          const isSelf =
            currentUserId != null && String(member.user_id) === String(currentUserId);
          const isMemberHost =
            hostUserId != null && String(member.user_id) === String(hostUserId);
          const isOnline =
            isSelf ||
            onlineUserIds.length === 0 ||
            onlineUserIds.some((id) => String(id) === String(member.user_id));
          return (
            <PartyMemberCard
              key={`human-${member.user_id}`}
              member={member}
              isSelf={isSelf}
              isHost={isMemberHost}
              canKick={coop && isHost && !isSelf && Boolean(onKickMember)}
              onKick={(targetMember) =>
                setConfirmState({ mode: 'kick', member: targetMember })
              }
              kicking={
                coopBusy &&
                confirmState?.mode === 'kick' &&
                String(confirmState?.member?.user_id) === String(member.user_id)
              }
              isOnline={isOnline}
            />
          );
        })}

        {/* Companion NPCs */}
        {partyNpcs.map((npc, idx) => (
          <PartyMemberCard
            key={`npc-${npc.id || npc.name || idx}`}
            member={npc}
            isNpc={true}
            onDismiss={handleDismissNpc}
            dismissing={dismissingNpc === npc.name}
            onTriggerAction={onTriggerAction}
          />
        ))}

        {/* Empty companion slots */}
        {totalMembers < displayCapacity &&
          Array.from({ length: displayCapacity - totalMembers }).map((_, i) => (
            <div
              key={`empty-${i}`}
              className="p-3 rounded-lg border border-dashed border-fantasy-border/40 bg-black/20 text-center text-gray-600"
            >
              <span className="text-[11px] italic flex items-center justify-center gap-1">
                <Shield size={12} className="opacity-40" />
                {t('party.empty_slot')}
              </span>
            </div>
          ))}
      </div>

      {coop && onLeaveCoop && (
        <div className="pt-1">
          <button
            type="button"
            disabled={coopBusy}
            onClick={() => setConfirmState({ mode: 'leave' })}
            className="w-full py-1.5 px-3 rounded-lg bg-red-950/35 hover:bg-red-900/45 border border-red-800/50 text-red-200 text-xs font-semibold flex items-center justify-center gap-1.5 transition-colors disabled:opacity-40"
          >
            <DoorOpen size={13} />
            <span>{t('coop.leave_coop', 'Leave Co-op Party')}</span>
          </button>
        </div>
      )}

      {/* Real-Time WebSocket Party Chat */}
      <div className="pt-3 border-t border-fantasy-border/60 space-y-2">
        <div className="flex items-center justify-between">
          <span className="text-[11px] uppercase tracking-wider font-bold text-fantasy-accent flex items-center gap-1.5">
            <MessageSquare size={13} />
            <span>{t('party.chat')}</span>
          </span>
          <span className="text-[10px] text-emerald-400 font-mono flex items-center gap-1">
            <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />
            Live WS
          </span>
        </div>

        <div className="bg-black/50 border border-fantasy-border/60 rounded p-2.5 h-36 overflow-y-auto custom-scrollbar space-y-1.5">
          {partyChatMessages.length === 0 ? (
            <p className="text-[11px] text-gray-500 italic text-center py-10">
              {t('party.chat_placeholder_empty')}
            </p>
          ) : (
            partyChatMessages.map((msg) => {
              const isMine =
                currentUserId != null && String(msg.user_id) === String(currentUserId);
              return (
                <div key={msg.id} className="text-xs leading-snug">
                  <span
                    className={`font-bold ${isMine ? 'text-fantasy-accent' : 'text-blue-300'}`}
                  >
                    {msg.sender}:
                  </span>{' '}
                  <span className="text-gray-200 break-words">{msg.message}</span>
                </div>
              );
            })
          )}
        </div>

        <form onSubmit={handleSendChat} className="flex gap-1.5">
          <input
            type="text"
            placeholder={t('party.message_placeholder')}
            value={chatText}
            onChange={(e) => {
              setChatText(e.target.value);
              if (chatError) setChatError('');
            }}
            maxLength={INPUT_BOUNDS.PARTY_CHAT_MAX}
            className="flex-1 bg-fantasy-dark border border-fantasy-border px-2.5 py-1.5 rounded text-xs text-gray-100 focus:outline-none focus:border-fantasy-accent"
          />
          <button
            type="submit"
            disabled={!chatText.trim()}
            className="px-2.5 py-1.5 rounded bg-fantasy-accent/20 hover:bg-fantasy-accent/30 text-fantasy-accent border border-fantasy-accent/50 disabled:opacity-40 transition-colors flex items-center justify-center"
            title={t('party.send_chat_tooltip', 'Send Party Chat')}
          >
            <Send size={13} />
          </button>
        </form>
        <CharLimitHint
          length={(chatText || '').length}
          max={INPUT_BOUNDS.PARTY_CHAT_MAX}
          className="block text-right mt-0.5"
        />
        {chatError && (
          <p role="alert" className="text-[11px] text-rose-300 mt-1 break-words">
            {chatError}
          </p>
        )}
      </div>

      <ConfirmDialog
        isOpen={Boolean(confirmState)}
        onClose={() => setConfirmState(null)}
        onConfirm={handleConfirmAction}
        busy={coopBusy}
        tone={confirmState?.mode === 'regen' ? 'accent' : 'danger'}
        title={
          confirmState?.mode === 'regen'
            ? t('coop.regenerate_confirm_title', 'Regenerate Invite Link?')
            : confirmState?.mode === 'kick'
              ? t('coop.kick_confirm_title', 'Remove Party Member?')
              : t('coop.leave_confirm_title', 'Leave Co-op Party?')
        }
        message={
          confirmState?.mode === 'regen'
            ? t(
                'coop.regenerate_confirm_msg',
                'This creates a new invite code and stops old invite links from working for new players.'
              )
            : confirmState?.mode === 'kick'
              ? t('coop.kick_confirm_msg', {
                  name: confirmState?.member?.name || 'this player',
                  defaultValue: `Remove ${confirmState?.member?.name || 'this player'} from the co-op session?`,
                })
              : isHost && partyMembers.length > 1
                ? t(
                    'coop.leave_host_confirm_msg',
                    'Leave this co-op session? Host privileges will automatically pass to another party member.'
                  )
                : t('coop.leave_confirm_msg', 'Leave this co-op party and return to the dashboard?')
        }
        confirmLabel={
          confirmState?.mode === 'regen'
            ? t('coop.regenerate_invite', 'Regenerate')
            : confirmState?.mode === 'kick'
              ? t('coop.kick', 'Kick')
              : t('coop.leave_coop', 'Leave Co-op')
        }
      />
    </div>
  );
};

export default PartyWidget;

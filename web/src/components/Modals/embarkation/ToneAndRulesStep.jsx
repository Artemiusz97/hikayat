import { useTranslation } from 'react-i18next';
import { Check, Globe, Link, Lock } from 'lucide-react';
import { MotionButton } from '../../Common/MotionPrimitives';

export default function ToneAndRulesStep({
  mode,
  setMode,
  isPublic,
  setIsPublic,
  skipPrologue = false,
  setSkipPrologue = null,
  shareLink,
  copied,
  copyLink,
  realmSummaryLabel,
  hookSummaryLabel,
  classSummaryLabel,
  weaponSummaryLabel,
  modeSummaryLabel,
}) {
  const { t } = useTranslation();

  const summaryItems = [
    realmSummaryLabel,
    hookSummaryLabel,
    classSummaryLabel,
    weaponSummaryLabel,
    modeSummaryLabel,
  ].filter(Boolean);

  return (
    <div className="space-y-4">
      <section className="hk-flat-section">
        <h3 className="text-sm uppercase tracking-wider font-bold text-fantasy-accent mb-4 text-center">{t('embark.select_adventure_mode', 'Select Adventure Mode')}</h3>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          {[
            { id: 'solo', name: t('embark.mode_solo', 'Solo Adventure'), desc: t('embark.mode_solo_desc', 'Play alone, offline or online.') },
            { id: 'turn', name: t('embark.mode_turn', 'Multiplayer (Turn-Based)'), desc: t('embark.mode_turn_desc', 'Take turns with friends.') },
            { id: 'sync', name: t('embark.mode_sync', 'Multiplayer (Sync)'), desc: t('embark.mode_sync_desc', 'Real-time chaotic actions.') },
          ].map((m) => (
            <MotionButton key={m.id} onClick={() => setMode(m.id)} className={`p-4 rounded-xl border text-left transition-all ${mode === m.id ? 'bg-fantasy-accent/20 border-fantasy-accent' : 'bg-gray-500/10 border-fantasy-border/40 hover:border-fantasy-border'}`}>
              <div className="font-bold text-gray-100">{m.name}</div>
              <div className="text-[11px] text-gray-400 mt-1">{m.desc}</div>
            </MotionButton>
          ))}
        </div>
      </section>

      {mode !== 'solo' && (
        <section className="hk-flat-section space-y-3">
          <h4 className="text-xs font-bold uppercase tracking-wider text-gray-300 text-center">
            {t('embark.visibility_title', 'Session Visibility')}
          </h4>
          <div
            role="radiogroup"
            aria-label={t('embark.visibility_title', 'Session Visibility')}
            className="grid grid-cols-1 sm:grid-cols-2 gap-2.5"
          >
            {[
              {
                value: false,
                Icon: Lock,
                title: t('embark.visibility_private', 'Invite-Only'),
                desc: t('embark.visibility_private_desc', 'Only players with your shareable invite link or code can join.'),
              },
              {
                value: true,
                Icon: Globe,
                title: t('embark.visibility_public', 'Public Lobby'),
                desc: t('embark.visibility_public_desc', 'Listed in the public multiplayer browser for anyone on this server.'),
              },
            ].map((opt) => {
              const active = isPublic === opt.value;
              const OptIcon = opt.Icon;
              return (
                <button
                  key={String(opt.value)}
                  type="button"
                  role="radio"
                  aria-checked={active}
                  onClick={() => setIsPublic(opt.value)}
                  className={`p-3 rounded-xl border text-left transition-all flex items-start gap-2.5 ${
                    active
                      ? 'bg-fantasy-accent/20 border-fantasy-accent text-gray-100'
                      : 'bg-gray-500/10 border-fantasy-border/40 text-gray-300 hover:border-fantasy-border'
                  }`}
                >
                  <OptIcon size={16} className={active ? 'text-fantasy-accent shrink-0 mt-0.5' : 'text-gray-400 shrink-0 mt-0.5'} />
                  <div className="min-w-0">
                    <div className="text-xs font-bold">{opt.title}</div>
                    <div className="text-[11px] text-gray-400 mt-0.5 leading-snug">{opt.desc}</div>
                  </div>
                </button>
              );
            })}
          </div>
        </section>
      )}

      {mode !== 'solo' && (
        <section className="hk-flat-section text-center">
          <h4 className="text-xs font-bold text-gray-300 mb-2">{t('embark.invite_friends', 'Invite Friends (Cross-Device Link)')}</h4>
          <p className="text-[11px] text-gray-400 mb-2">
            {t('embark.invite_ready_hint', 'A unique shareable invite link will be created as soon as your adventure begins.')}
          </p>
          {shareLink && (
            <>
              <p className="text-[11px] text-gray-400 mb-2">{t('embark.invite_friends_desc', 'Share this public link so anyone can join your adventure!')}</p>
              <div className="flex flex-wrap items-center justify-center gap-2">
                <code className="px-3 py-1.5 bg-gray-500/15 border border-fantasy-border/50 text-fantasy-accent rounded-lg text-sm select-all break-all">
                  {shareLink}
                </code>
                <MotionButton onClick={copyLink} className="p-1.5 rounded-lg bg-gray-500/15 border border-fantasy-border/50 hover:text-white transition-colors">
                  {copied ? <Check size={16} className="text-green-400" /> : <Link size={16} />}
                </MotionButton>
              </div>
            </>
          )}
        </section>
      )}

      <section className="hk-flat-section">
        <label className="flex items-start gap-2.5 cursor-pointer select-none">
          <input
            type="checkbox"
            checked={Boolean(skipPrologue)}
            onChange={(e) => setSkipPrologue?.(e.target.checked)}
            className="mt-0.5 h-4 w-4 shrink-0 rounded border-fantasy-border/70 bg-black/50 accent-fantasy-accent cursor-pointer"
          />
          <span className="min-w-0 space-y-0.5">
            <span className="block text-xs font-bold text-gray-100 leading-snug break-words">
              {t('embark.skip_prologue_label', 'Skip Prologue (Start at Chapter 1)')}
            </span>
            <span className="block text-[11px] text-gray-400 leading-snug break-words">
              {t('embark.skip_prologue_hint', 'Jump straight into Chapter 1 and unlock the Bounty Board immediately.')}
            </span>
          </span>
        </label>
      </section>

      <section
        aria-label={t('embark.summary_aria', 'Embark Summary')}
        data-testid="embark-summary"
        className="rounded-xl border border-fantasy-border/50 bg-black/40 px-3.5 py-2.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs"
      >
        <span className="text-[10px] uppercase tracking-wider font-bold text-fantasy-accent mr-1">
          {t('embark.summary_label', 'Summary')}
        </span>
        {summaryItems.map((item, idx) => (
          <span key={`${item}-${idx}`} className="inline-flex items-center gap-2 text-gray-200 leading-snug">
            {idx > 0 && <span aria-hidden="true" className="text-gray-500">·</span>}
            <span className={idx === 0 ? 'font-semibold text-white' : ''}>{item}</span>
          </span>
        ))}
      </section>
    </div>
  );
}

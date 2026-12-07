import { useTranslation } from 'react-i18next';
import { Loader2, PenLine, Send, X } from 'lucide-react';
import { MotionButton } from '../Common/MotionPrimitives';
import CharLimitHint from '../Common/CharLimitHint';
import { INPUT_BOUNDS } from '../../constants/inputBounds';

export default function CustomActionComposer({
  customInputRef,
  customAction,
  setCustomAction,
  handleCustomKeyDown,
  handleCustomSubmit,
  isCustomCollapsed,
  setIsCustomCollapsed,
  isBusy,
  processing,
  isStreaming,
  phoneOpen,
  phoneDocked,
  phoneSendingChat,
  pendingAction,
}) {
  const { t } = useTranslation();

  if (isCustomCollapsed) {
    return (
      <MotionButton
        onClick={() => setIsCustomCollapsed(false)}
        title={t('actions.custom_open', 'Open Custom Action Input')}
        className="shrink-0 inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-gray-500/10 hover:bg-gray-500/20 border border-fantasy-border/45 hover:border-fantasy-accent/60 text-[11px] font-mono text-gray-200 hover:text-fantasy-accent transition-colors"
      >
        <PenLine size={12} />
        <span>{t('actions.custom')}</span>
      </MotionButton>
    );
  }

  return (
    <div className="relative flex-1 min-w-0 flex flex-col gap-0.5">
      <div className="relative flex items-center gap-1 min-w-0">
        <form onSubmit={handleCustomSubmit} className="relative flex-1 min-w-0">
          <input
            ref={customInputRef}
            type="text"
            value={customAction}
            onChange={(e) => setCustomAction(e.target.value)}
            onKeyDown={handleCustomKeyDown}
            maxLength={INPUT_BOUNDS.PLAYER_ACTION_MAX}
            disabled={isBusy}
            placeholder={
              phoneSendingChat
                ? t('actions.phone_sending_dm', 'Sending phone message...')
                : phoneOpen && !phoneDocked
                  ? t('actions.phone_open')
                  : isStreaming
                    ? t('actions.chronicler_speaking')
                    : processing
                      ? t('actions.thinking')
                      : t('actions.custom_placeholder')
            }
            className="hk-input h-9 pl-3 pr-9 text-xs sm:text-sm disabled:opacity-50"
          />
          <button
            type="submit"
            disabled={!customAction.trim() || isBusy}
            title={t('actions.custom_submit', 'Submit Custom Action')}
            className="absolute right-1.5 top-1/2 -translate-y-1/2 p-1.5 rounded-md bg-fantasy-accent text-black hover:bg-fantasy-accent-hover transition-colors disabled:opacity-40 disabled:bg-gray-700"
          >
            {processing && pendingAction?.custom_action_text ? (
              <Loader2 size={12} className="animate-spin text-black" />
            ) : (
              <Send size={12} />
            )}
          </button>
        </form>
        <MotionButton
          onClick={() => setIsCustomCollapsed(true)}
          title={t('actions.custom_minimize', 'Minimize Custom Action Input')}
          aria-label={t('actions.custom_minimize', 'Minimize Custom Action Input')}
          className="hk-icon-btn h-8 min-w-8 shrink-0"
        >
          <X size={13} />
        </MotionButton>
      </div>
      <CharLimitHint
        length={(customAction || '').length}
        max={INPUT_BOUNDS.PLAYER_ACTION_MAX}
        className="self-end pr-9"
      />
    </div>
  );
}

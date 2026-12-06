import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Sparkles, X } from 'lucide-react';
import { MotionButton } from './MotionPrimitives';

function readDismissedState(userId) {
  if (!userId || typeof window === 'undefined' || !window.sessionStorage) {
    return false;
  }
  try {
    return window.sessionStorage.getItem(`hikayat_guest_nudge_dismissed_${userId}`) === '1';
  } catch {
    return false;
  }
}

const GuestNudgeBanner = ({
  user,
  onOpenAccountSettings,
  compact = false,
  className = '',
}) => {
  const { t } = useTranslation();
  const isGuest = Boolean(user?.is_guest);
  const [dismissed, setDismissed] = useState(() => readDismissedState(user?.user_id));

  useEffect(() => {
    setDismissed(readDismissedState(user?.user_id));
  }, [user?.user_id]);

  if (!isGuest || dismissed) {
    return null;
  }

  const handleDismiss = () => {
    setDismissed(true);
    if (user?.user_id && typeof window !== 'undefined' && window.sessionStorage) {
      try {
        window.sessionStorage.setItem(`hikayat_guest_nudge_dismissed_${user.user_id}`, '1');
      } catch {
        // Ignore storage issues
      }
    }
  };

  return (
    <div
      role="region"
      aria-label={t('guest_banner.label', 'Playing as Guest')}
      className={`hk-acrylic-pill border-fantasy-accent/35 bg-fantasy-accent/10 ${
        compact ? 'px-3 py-1.5' : 'px-3.5 py-2.5'
      } flex items-center justify-between gap-2 text-xs text-gray-100 ${className}`}
    >
      <div className="flex items-center gap-2 min-w-0 flex-1">
        <Sparkles size={14} className="text-fantasy-accent shrink-0" />
        <div className="min-w-0">
          <span className="font-semibold text-fantasy-accent">
            {t('guest_banner.label', 'Playing as Guest')}
          </span>
          {!compact && (
            <span className="text-gray-300 ml-1.5">
              {t('guest_banner.desc', 'Create a password account anytime to keep your heroes and checkpoints safe.')}
            </span>
          )}
        </div>
      </div>

      <div className="flex items-center gap-1 shrink-0">
        {onOpenAccountSettings && (
          <MotionButton
            onClick={onOpenAccountSettings}
            className="px-2.5 py-1 rounded-lg bg-fantasy-accent text-black font-bold text-[11px] hover:bg-amber-400 transition-colors whitespace-nowrap"
          >
            {compact
              ? t('guest_banner.cta', 'Save Progress')
              : t('guest_banner.cta_full', 'Save Progress / Create Account')}
          </MotionButton>
        )}
        <MotionButton
          onClick={handleDismiss}
          aria-label={t('common.close', 'Close')}
          className="hk-icon-btn h-7 min-w-7 text-gray-400 hover:text-gray-100"
        >
          <X size={13} />
        </MotionButton>
      </div>
    </div>
  );
};

export default GuestNudgeBanner;

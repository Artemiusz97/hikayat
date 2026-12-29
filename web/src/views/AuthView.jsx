import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ArrowRight, Eye, EyeOff, KeyRound, Loader2, LogIn, Sparkles, UserPlus, Users } from 'lucide-react';
import { apiCall } from '../api/client';
import LanguageSwitcher from '../components/Common/LanguageSwitcher';
import ThemeSwitcher from '../components/Common/ThemeSwitcher';
import BackdropSwitcher from '../components/Common/BackdropSwitcher';
import AcrylicModeSwitcher from '../components/Common/AcrylicModeSwitcher';
import HikayatLogoIcon from '../components/Common/HikayatLogoIcon';
import { AcrylicPanel, MotionButton } from '../components/Common/MotionPrimitives';

const AuthView = ({
  loginAccount,
  registerAccount,
  loginGuest,
  pendingJoinCode = null,
}) => {
  const { t } = useTranslation();
  const [mode, setMode] = useState('login'); // 'login' | 'register' | 'guest'
  const [inviteRequired, setInviteRequired] = useState(false);

  const [username, setUsername] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [password, setPassword] = useState('');
  const [inviteCode, setInviteCode] = useState('');
  const [guestName, setGuestName] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState(null);
  const tabRefs = useRef({});

  useEffect(() => {
    const controller = new AbortController();
    apiCall('/api/auth/config', { signal: controller.signal })
      .then((data) => {
        if (!controller.signal.aborted && data && typeof data === 'object') {
          setInviteRequired(Boolean(data.invite_required));
        }
      })
      .catch(() => {
        // Default inviteRequired to false if config probe fails/aborts
      });
    return () => controller.abort();
  }, []);

  const switchMode = (nextMode) => {
    setMode(nextMode);
    setError(null);
    setShowPassword(false);
  };

  const tabs = [
    { id: 'login', label: t('auth.tab_sign_in', 'Sign In'), Icon: LogIn },
    { id: 'register', label: t('auth.tab_create_account', 'Create Account'), Icon: UserPlus },
    { id: 'guest', label: t('auth.tab_guest', 'Guest'), Icon: Sparkles },
  ];

  const canSubmit = (() => {
    if (submitting) return false;
    if (mode === 'login') {
      return Boolean(username.trim() && password);
    }
    if (mode === 'register') {
      if (!username.trim() || !password) return false;
      if (inviteRequired && !inviteCode.trim()) return false;
      return true;
    }
    return true; // Guest mode accepts optional display name or blank
  })();

  const validateRegisterInputs = () => {
    const cleanUser = username.trim();
    if (cleanUser.length < 2 || cleanUser.length > 32 || /\s/.test(cleanUser)) {
      return t(
        'auth.username_length_error',
        'Username must be 2–32 characters with no spaces.'
      );
    }
    if (password.length < 4 || password.length > 256) {
      return t(
        'auth.password_length_error',
        'Password must be at least 4 characters.'
      );
    }
    if (inviteRequired && !inviteCode.trim()) {
      return t('auth.invite_code_required', 'Server invite code is required.');
    }
    return null;
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (submitting) return;
    setError(null);

    if (mode === 'register') {
      const validationMsg = validateRegisterInputs();
      if (validationMsg) {
        setError(validationMsg);
        return;
      }
    }

    setSubmitting(true);
    try {
      if (mode === 'login') {
        await loginAccount?.(username.trim(), password);
      } else if (mode === 'register') {
        await registerAccount?.({
          username: username.trim(),
          password,
          displayName: displayName.trim(),
          inviteCode: inviteCode.trim(),
        });
      } else {
        await loginGuest?.(guestName.trim());
      }
    } catch (err) {
      const fallback =
        mode === 'register'
          ? t('auth.register_failed', 'Could not create account. Please check your details.')
          : t('auth.login_failed', 'Could not sign in. Please try again.');
      setError(err?.message || fallback);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="h-full w-full overflow-y-auto overflow-x-clip custom-scrollbar relative flex flex-col items-center px-4 py-16">
      <div className="fixed top-3 right-3 z-20 hk-acrylic-pill px-1.5 py-1 flex items-center gap-0.5 max-w-[calc(100dvw-1.5rem)]">
        <ThemeSwitcher compact />
        <BackdropSwitcher isMenu />
        <AcrylicModeSwitcher />
        <LanguageSwitcher />
      </div>

      <div className="my-auto w-full max-w-sm flex flex-col items-center gap-4 min-w-0">
        <AcrylicPanel
          variant="panel"
          origin="top"
          className="w-full px-6 py-5 flex flex-col items-center text-center"
        >
          <div className="grid place-items-center w-14 h-14 rounded-full bg-fantasy-accent/15 text-fantasy-accent border border-fantasy-accent/35 mb-3">
            <HikayatLogoIcon size={28} />
          </div>
          <h1 className="hk-display text-3xl sm:text-4xl font-bold text-gray-50">
            {t('auth.title', 'Hikayat')}
          </h1>
          <p className="text-xs sm:text-sm text-gray-300 mt-1.5 text-balance">
            {t('auth.tagline', 'Living Chronicles · Interactive RPG')}
          </p>
        </AcrylicPanel>

        {pendingJoinCode && (
          <div
            role="status"
            className="w-full hk-acrylic-pill px-3.5 py-2.5 border-fantasy-accent/50 bg-fantasy-accent/15 text-xs text-fantasy-accent flex items-center gap-2"
          >
            <Users size={15} className="shrink-0" />
            <span className="min-w-0 break-words">
              {t('auth.pending_invite_notice', {
                code: pendingJoinCode,
                defaultValue: `Co-op invite (${pendingJoinCode}) queued — sign in or continue as guest to join.`,
              })}
            </span>
          </div>
        )}

        <AcrylicPanel
          variant="panel"
          origin="bottom"
          className="w-full p-5 sm:p-6"
        >
          <div
            className="flex border-b border-fantasy-border/40 mb-5 gap-1"
            role="tablist"
            aria-label={t('auth.title', 'Hikayat')}
          >
            {tabs.map((tab, idx) => {
              const Icon = tab.Icon;
              const isSelected = mode === tab.id;
              return (
                <button
                  key={tab.id}
                  ref={(el) => {
                    tabRefs.current[tab.id] = el;
                  }}
                  type="button"
                  role="tab"
                  aria-selected={isSelected}
                  tabIndex={isSelected ? 0 : -1}
                  onClick={() => switchMode(tab.id)}
                  onKeyDown={(e) => {
                    let nextIdx = null;
                    if (e.key === 'ArrowRight') nextIdx = (idx + 1) % tabs.length;
                    else if (e.key === 'ArrowLeft') nextIdx = (idx - 1 + tabs.length) % tabs.length;
                    else if (e.key === 'Home') nextIdx = 0;
                    else if (e.key === 'End') nextIdx = tabs.length - 1;
                    if (nextIdx !== null) {
                      e.preventDefault();
                      const nextId = tabs[nextIdx].id;
                      switchMode(nextId);
                      tabRefs.current[nextId]?.focus();
                    }
                  }}
                  className={`flex-1 pb-2.5 text-xs sm:text-sm font-semibold border-b-2 transition-colors flex items-center justify-center gap-1.5 min-w-0 ${
                    isSelected
                      ? 'border-fantasy-accent text-fantasy-accent'
                      : 'border-transparent text-gray-400 hover:text-gray-200'
                  }`}
                >
                  <Icon size={13} className="shrink-0 hidden sm:inline" />
                  <span className="truncate">{tab.label}</span>
                </button>
              );
            })}
          </div>

          <form onSubmit={handleSubmit} className="space-y-3" key={mode}>
            {mode !== 'guest' && (
              <>
                <div>
                  <label className="block text-[11px] font-semibold uppercase tracking-wider text-gray-400 mb-1">
                    {t('auth.username_label', 'Username')}
                  </label>
                  <input
                    type="text"
                    autoFocus
                    disabled={submitting}
                    autoComplete="username"
                    maxLength={32}
                    aria-label={t('auth.username_label', 'Username')}
                    placeholder={t('auth.username_placeholder', 'Enter username...')}
                    className="hk-input h-10 disabled:opacity-60"
                    value={username}
                    onChange={(e) => {
                      if (error) setError(null);
                      setUsername(e.target.value);
                    }}
                  />
                </div>

                {mode === 'register' && (
                  <div>
                    <label className="block text-[11px] font-semibold uppercase tracking-wider text-gray-400 mb-1">
                      {t('auth.display_name_label', 'Display Name (Optional)')}
                    </label>
                    <input
                      type="text"
                      disabled={submitting}
                      autoComplete="nickname"
                      maxLength={64}
                      aria-label={t('auth.display_name_label', 'Display Name (Optional)')}
                      placeholder={t('auth.display_name_optional_placeholder', 'How party members see you...')}
                      className="hk-input h-10 disabled:opacity-60"
                      value={displayName}
                      onChange={(e) => {
                        if (error) setError(null);
                        setDisplayName(e.target.value);
                      }}
                    />
                  </div>
                )}

                <div>
                  <label className="block text-[11px] font-semibold uppercase tracking-wider text-gray-400 mb-1">
                    {t('auth.password_label', 'Password')}
                  </label>
                  <div className="relative">
                    <input
                      type={showPassword ? 'text' : 'password'}
                      disabled={submitting}
                      autoComplete={mode === 'register' ? 'new-password' : 'current-password'}
                      maxLength={256}
                      aria-label={t('auth.password_label', 'Password')}
                      placeholder={
                        mode === 'register'
                          ? t('auth.new_password_placeholder', 'Minimum 4 characters...')
                          : t('auth.password_placeholder', 'Enter password...')
                      }
                      className="hk-input h-10 pr-10 disabled:opacity-60"
                      value={password}
                      onChange={(e) => {
                        if (error) setError(null);
                        setPassword(e.target.value);
                      }}
                    />
                    <button
                      type="button"
                      onClick={() => setShowPassword((prev) => !prev)}
                      aria-label={
                        showPassword
                          ? t('auth.hide_password', 'Hide password')
                          : t('auth.show_password', 'Show password')
                      }
                      className="absolute right-2 top-1/2 -translate-y-1/2 p-1 text-gray-400 hover:text-gray-200 transition-colors"
                    >
                      {showPassword ? <EyeOff size={15} /> : <Eye size={15} />}
                    </button>
                  </div>
                </div>

                {mode === 'register' && inviteRequired && (
                  <div>
                    <label className="block text-[11px] font-semibold uppercase tracking-wider text-amber-300 mb-1 flex items-center gap-1">
                      <KeyRound size={11} className="shrink-0" />
                      <span>{t('auth.server_invite_code', 'Server Invite Code')}</span>
                    </label>
                    <input
                      type="text"
                      disabled={submitting}
                      autoComplete="off"
                      aria-label={t('auth.server_invite_code', 'Server Invite Code')}
                      placeholder={t('auth.server_invite_placeholder', 'Enter host invite code...')}
                      className="hk-input h-10 disabled:opacity-60"
                      value={inviteCode}
                      onChange={(e) => {
                        if (error) setError(null);
                        setInviteCode(e.target.value);
                      }}
                    />
                  </div>
                )}
              </>
            )}

            {mode === 'guest' && (
              <div>
                <label className="block text-[11px] font-semibold uppercase tracking-wider text-gray-400 mb-1">
                  {t('auth.display_name_label', 'Display Name (Optional)')}
                </label>
                <input
                  type="text"
                  autoFocus
                  disabled={submitting}
                  autoComplete="nickname"
                  maxLength={32}
                  aria-label={t('auth.tab_guest', 'Guest')}
                  placeholder={t('auth.guest_name_placeholder', 'Your adventurer name (optional)...')}
                  className="hk-input h-10 animate-fadeIn disabled:opacity-60"
                  value={guestName}
                  onChange={(e) => {
                    if (error) setError(null);
                    setGuestName(e.target.value);
                  }}
                />
                <p className="text-[11px] text-gray-400 mt-1.5 leading-relaxed">
                  {t(
                    'auth.guest_hint',
                    'Jump straight in — you can upgrade your guest profile into a full account anytime in Settings.'
                  )}
                </p>
              </div>
            )}

            {error && (
              <div
                role="alert"
                className="px-3 py-2 rounded-lg bg-red-500/15 border border-red-500/40 text-red-200 text-xs"
              >
                {error}
              </div>
            )}

            <MotionButton
              type="submit"
              disabled={!canSubmit}
              className="hk-btn hk-btn-primary w-full h-11 disabled:opacity-50"
            >
              <span>
                {submitting
                  ? t('common.loading', 'Loading...')
                  : mode === 'login'
                    ? t('auth.sign_in_btn', 'Sign In')
                    : mode === 'register'
                      ? t('auth.create_account_btn', 'Create Account')
                      : t('auth.enter_forge', 'Enter the Forge')}
              </span>
              {submitting ? (
                <Loader2 size={16} className="animate-spin" />
              ) : (
                <ArrowRight size={16} />
              )}
            </MotionButton>
          </form>
        </AcrylicPanel>
      </div>
    </div>
  );
};

export default AuthView;

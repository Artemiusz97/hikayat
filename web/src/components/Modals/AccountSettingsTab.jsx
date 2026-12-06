import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  AlertTriangle,
  Check,
  KeyRound,
  Loader2,
  LogOut,
  ShieldCheck,
  Sparkles,
  Trash2,
  UserPlus,
} from 'lucide-react';
import { apiCall } from '../../api/client';
import { MotionButton } from '../Common/MotionPrimitives';

const AccountSettingsTab = ({
  user,
  onUpgradeGuest = null,
  onUpdateProfile = null,
  onChangePassword = null,
  onDeleteAccount = null,
  onLogout = null,
  onCloseModal = null,
}) => {
  const { t } = useTranslation();
  const isGuest = Boolean(user?.is_guest);

  // Guest upgrade form state
  const [inviteRequired, setInviteRequired] = useState(false);
  const [upgradeUsername, setUpgradeUsername] = useState('');
  const [upgradeDisplayName, setUpgradeDisplayName] = useState('');
  const [upgradePassword, setUpgradePassword] = useState('');
  const [upgradeInviteCode, setUpgradeInviteCode] = useState('');
  const [upgradeBusy, setUpgradeBusy] = useState(false);
  const [upgradeFeedback, setUpgradeFeedback] = useState(null);

  // Display name state
  const [displayName, setDisplayName] = useState(() => user?.display_name || user?.username || '');
  const [profileBusy, setProfileBusy] = useState(false);
  const [profileFeedback, setProfileFeedback] = useState(null);

  // Change password state
  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [passwordBusy, setPasswordBusy] = useState(false);
  const [passwordFeedback, setPasswordFeedback] = useState(null);

  // Delete account state
  const [deleteConfirmOpen, setDeleteConfirmOpen] = useState(false);
  const [deletePassword, setDeletePassword] = useState('');
  const [deleteBusy, setDeleteBusy] = useState(false);
  const [deleteError, setDeleteError] = useState(null);

  useEffect(() => {
    setDisplayName(user?.display_name || user?.username || '');
  }, [user?.user_id, user?.display_name, user?.username]);

  useEffect(() => {
    setUpgradeUsername('');
    setUpgradeDisplayName('');
    setUpgradePassword('');
    setUpgradeInviteCode('');
    setUpgradeFeedback(null);
    setProfileFeedback(null);
    setCurrentPassword('');
    setNewPassword('');
    setConfirmPassword('');
    setPasswordFeedback(null);
    setDeleteConfirmOpen(false);
    setDeletePassword('');
    setDeleteError(null);
  }, [user?.user_id]);

  useEffect(() => {
    if (!isGuest) return undefined;
    const controller = new AbortController();
    apiCall('/api/auth/config', { signal: controller.signal })
      .then((data) => {
        if (!controller.signal.aborted && data && typeof data === 'object') {
          setInviteRequired(Boolean(data.invite_required));
        }
      })
      .catch(() => {
        // Default inviteRequired to false if probe fails
      });
    return () => controller.abort();
  }, [isGuest]);

  if (!user) return null;

  const handleUpgradeSubmit = async (e) => {
    e.preventDefault();
    if (upgradeBusy || !onUpgradeGuest) return;
    setUpgradeFeedback(null);

    const cleanUser = upgradeUsername.trim();
    if (cleanUser.length < 2 || cleanUser.length > 32 || /\s/.test(cleanUser)) {
      setUpgradeFeedback({
        type: 'error',
        text: t('auth.username_length_error', 'Username must be 2–32 characters with no spaces.'),
      });
      return;
    }
    if (upgradePassword.length < 4 || upgradePassword.length > 256) {
      setUpgradeFeedback({
        type: 'error',
        text: t('auth.password_length_error', 'Password must be at least 4 characters.'),
      });
      return;
    }
    if (inviteRequired && !upgradeInviteCode.trim()) {
      setUpgradeFeedback({
        type: 'error',
        text: t('auth.invite_code_required', 'Server invite code is required.'),
      });
      return;
    }

    setUpgradeBusy(true);
    try {
      await onUpgradeGuest({
        username: cleanUser,
        password: upgradePassword,
        displayName: upgradeDisplayName.trim(),
        inviteCode: upgradeInviteCode.trim(),
      });
      setUpgradePassword('');
      setUpgradeInviteCode('');
      setUpgradeFeedback({
        type: 'success',
        text: t('account.upgrade_success', 'Account upgraded! All your characters and saves are preserved.'),
      });
    } catch (err) {
      setUpgradeFeedback({
        type: 'error',
        text: err?.message || t('account.action_failed', 'Request failed. Please try again.'),
      });
    } finally {
      setUpgradeBusy(false);
    }
  };

  const handleProfileSubmit = async (e) => {
    e.preventDefault();
    if (profileBusy || !onUpdateProfile) return;
    const clean = displayName.trim();
    if (!clean) return;
    setProfileBusy(true);
    setProfileFeedback(null);
    try {
      await onUpdateProfile(clean);
      setProfileFeedback({
        type: 'success',
        text: t('account.display_name_saved', 'Display name updated.'),
      });
    } catch (err) {
      setProfileFeedback({
        type: 'error',
        text: err?.message || t('account.action_failed', 'Request failed. Please try again.'),
      });
    } finally {
      setProfileBusy(false);
    }
  };

  const handlePasswordSubmit = async (e) => {
    e.preventDefault();
    if (passwordBusy || !onChangePassword) return;
    setPasswordFeedback(null);

    if (newPassword.length < 4 || newPassword.length > 256) {
      setPasswordFeedback({
        type: 'error',
        text: t('auth.password_length_error', 'Password must be at least 4 characters.'),
      });
      return;
    }
    if (newPassword !== confirmPassword) {
      setPasswordFeedback({
        type: 'error',
        text: t('account.password_mismatch', 'New passwords do not match.'),
      });
      return;
    }

    setPasswordBusy(true);
    try {
      await onChangePassword(currentPassword, newPassword);
      setCurrentPassword('');
      setNewPassword('');
      setConfirmPassword('');
      setPasswordFeedback({
        type: 'success',
        text: t('account.password_updated', 'Password updated successfully.'),
      });
    } catch (err) {
      setPasswordFeedback({
        type: 'error',
        text: err?.message || t('account.action_failed', 'Request failed. Please try again.'),
      });
    } finally {
      setPasswordBusy(false);
    }
  };

  const handleDeleteConfirm = async (e) => {
    if (e?.preventDefault) e.preventDefault();
    if (deleteBusy || !onDeleteAccount) return;
    setDeleteError(null);

    if (!isGuest && !deletePassword) {
      setDeleteError(t('account.delete_password_required', 'Enter your password to confirm deletion.'));
      return;
    }

    setDeleteBusy(true);
    try {
      await onDeleteAccount(isGuest ? null : deletePassword);
      onCloseModal?.();
    } catch (err) {
      setDeleteError(err?.message || t('account.action_failed', 'Request failed. Please try again.'));
    } finally {
      setDeleteBusy(false);
    }
  };

  const handleSignOut = () => {
    onCloseModal?.();
    onLogout?.();
  };

  return (
    <div>
      {/* Identity Overview */}
      <div className="hk-flat-section">
        <div className="flex items-center justify-between gap-3 flex-wrap">
          <div className="flex items-center gap-3 min-w-0">
            <span className="grid place-items-center w-10 h-10 rounded-full bg-fantasy-accent/20 border border-fantasy-accent/40 text-fantasy-accent font-bold text-sm shrink-0">
              {(user.display_name || user.username || '?').charAt(0).toUpperCase()}
            </span>
            <div className="min-w-0">
              <div className="flex items-center gap-2 flex-wrap">
                <span className="text-sm font-bold text-gray-100 truncate">
                  {user.display_name || user.username}
                </span>
                {isGuest ? (
                  <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold uppercase tracking-wider bg-amber-500/20 text-amber-300 border border-amber-500/40">
                    <Sparkles size={10} />
                    {t('account.guest_badge', 'Guest')}
                  </span>
                ) : (
                  user.is_admin && (
                    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold uppercase tracking-wider bg-emerald-500/20 text-emerald-300 border border-emerald-500/40">
                      <ShieldCheck size={10} />
                      {t('account.admin_badge', 'Admin')}
                    </span>
                  )
                )}
              </div>
              {!isGuest && user.username && (
                <div className="text-xs text-gray-400 font-mono truncate">@{user.username}</div>
              )}
            </div>
          </div>

          {onLogout && (
            <MotionButton
              onClick={handleSignOut}
              className="hk-btn hk-btn-ghost h-8 px-3 text-xs text-gray-200 border border-fantasy-border/50"
            >
              <LogOut size={13} />
              <span>{t('account.sign_out', 'Sign Out')}</span>
            </MotionButton>
          )}
        </div>
      </div>

      {upgradeFeedback && (
        <div
          role={upgradeFeedback.type === 'error' ? 'alert' : 'status'}
          className={`px-3 py-2 rounded-lg border text-xs ${
            upgradeFeedback.type === 'error'
              ? 'bg-red-500/15 border-red-500/40 text-red-200'
              : 'bg-emerald-500/15 border-emerald-500/40 text-emerald-200'
          }`}
        >
          {upgradeFeedback.text}
        </div>
      )}

      {isGuest ? (
        /* Guest -> Upgrade to Full Account */
        <div className="hk-flat-section space-y-3">
          <div className="space-y-1">
            <div className="flex items-center gap-2">
              <UserPlus size={16} className="text-fantasy-accent shrink-0" />
              <span className="font-semibold text-gray-100 text-sm">
                {t('account.guest_upgrade_title', 'Upgrade Guest to Permanent Account')}
              </span>
            </div>
            <p className="text-xs text-gray-400 leading-relaxed">
              {t(
                'account.guest_upgrade_desc',
                'Create a username and password to protect your characters, inventory, and save slots so you can sign in from any browser or device.'
              )}
            </p>
          </div>

          <form onSubmit={handleUpgradeSubmit} className="space-y-2.5">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              <div>
                <label className="block text-[11px] font-semibold uppercase tracking-wider text-gray-400 mb-1">
                  {t('auth.username_label', 'Username')}
                </label>
                <input
                  type="text"
                  disabled={upgradeBusy}
                  autoComplete="username"
                  maxLength={32}
                  aria-label={t('auth.username_label', 'Username')}
                  placeholder={t('auth.username_placeholder', 'Enter username...')}
                  className="hk-input h-9 text-xs"
                  value={upgradeUsername}
                  onChange={(e) => setUpgradeUsername(e.target.value)}
                />
              </div>
              <div>
                <label className="block text-[11px] font-semibold uppercase tracking-wider text-gray-400 mb-1">
                  {t('auth.display_name_label', 'Display Name (Optional)')}
                </label>
                <input
                  type="text"
                  disabled={upgradeBusy}
                  maxLength={64}
                  aria-label={t('auth.display_name_label', 'Display Name (Optional)')}
                  placeholder={user.display_name || t('auth.display_name_optional_placeholder', 'How party members see you...')}
                  className="hk-input h-9 text-xs"
                  value={upgradeDisplayName}
                  onChange={(e) => setUpgradeDisplayName(e.target.value)}
                />
              </div>
            </div>

            <div>
              <label className="block text-[11px] font-semibold uppercase tracking-wider text-gray-400 mb-1">
                {t('auth.password_label', 'Password')}
              </label>
              <input
                type="password"
                disabled={upgradeBusy}
                autoComplete="new-password"
                maxLength={256}
                aria-label={t('auth.password_label', 'Password')}
                placeholder={t('auth.new_password_placeholder', 'Minimum 4 characters...')}
                className="hk-input h-9 text-xs"
                value={upgradePassword}
                onChange={(e) => setUpgradePassword(e.target.value)}
              />
            </div>

            {inviteRequired && (
              <div>
                <label className="block text-[11px] font-semibold uppercase tracking-wider text-amber-300 mb-1 flex items-center gap-1">
                  <KeyRound size={11} />
                  <span>{t('auth.server_invite_code', 'Server Invite Code')}</span>
                </label>
                <input
                  type="text"
                  disabled={upgradeBusy}
                  aria-label={t('auth.server_invite_code', 'Server Invite Code')}
                  placeholder={t('auth.server_invite_placeholder', 'Enter host invite code...')}
                  className="hk-input h-9 text-xs"
                  value={upgradeInviteCode}
                  onChange={(e) => setUpgradeInviteCode(e.target.value)}
                />
              </div>
            )}

            <div className="flex justify-end">
              <MotionButton
                type="submit"
                disabled={upgradeBusy || !upgradeUsername.trim() || !upgradePassword || (inviteRequired && !upgradeInviteCode.trim())}
                className="hk-btn hk-btn-primary h-9 px-4 text-xs disabled:opacity-50"
              >
                {upgradeBusy ? <Loader2 size={13} className="animate-spin" /> : <UserPlus size={13} />}
                <span>
                  {upgradeBusy
                    ? t('account.upgrading', 'Upgrading...')
                    : t('account.upgrade_btn', 'Save & Upgrade Account')}
                </span>
              </MotionButton>
            </div>
          </form>
        </div>
      ) : (
        <>
          {/* Display Name Editor */}
          <div className="hk-flat-section space-y-2.5">
            <div>
              <h3 className="text-xs font-semibold uppercase tracking-wider text-gray-300">
                {t('account.display_name_title', 'Display Name')}
              </h3>
              <p className="text-[11px] text-gray-400 mt-0.5">
                {t('account.display_name_desc', 'Shown to other players in co-op parties and public lobbies.')}
              </p>
            </div>
            <form onSubmit={handleProfileSubmit} className="flex gap-2">
              <input
                type="text"
                disabled={profileBusy}
                maxLength={64}
                aria-label={t('account.display_name_title', 'Display Name')}
                className="hk-input h-9 flex-1 text-xs"
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
              />
              <MotionButton
                type="submit"
                disabled={profileBusy || !displayName.trim()}
                className="hk-btn hk-btn-primary h-9 px-3.5 text-xs shrink-0 disabled:opacity-50"
              >
                {profileBusy ? <Loader2 size={13} className="animate-spin" /> : <Check size={13} />}
                <span>{t('common.save', 'Save')}</span>
              </MotionButton>
            </form>
            {profileFeedback && (
              <div
                role={profileFeedback.type === 'error' ? 'alert' : 'status'}
                className={`px-3 py-1.5 rounded-lg border text-xs ${
                  profileFeedback.type === 'error'
                    ? 'bg-red-500/15 border-red-500/40 text-red-200'
                    : 'bg-emerald-500/15 border-emerald-500/40 text-emerald-200'
                }`}
              >
                {profileFeedback.text}
              </div>
            )}
          </div>

          {/* Change Password */}
          <div className="hk-flat-section space-y-2.5">
            <div>
              <h3 className="text-xs font-semibold uppercase tracking-wider text-gray-300">
                {t('account.password_title', 'Change Password')}
              </h3>
              <p className="text-[11px] text-gray-400 mt-0.5">
                {t('account.password_desc', 'Updating your password refreshes this browser token and signs out older sessions.')}
              </p>
            </div>
            <form onSubmit={handlePasswordSubmit} className="space-y-2">
              <input
                type="password"
                disabled={passwordBusy}
                autoComplete="current-password"
                aria-label={t('account.current_password', 'Current Password')}
                placeholder={t('account.current_password', 'Current Password')}
                className="hk-input h-9 text-xs"
                value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)}
              />
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                <input
                  type="password"
                  disabled={passwordBusy}
                  autoComplete="new-password"
                  aria-label={t('account.new_password', 'New Password')}
                  placeholder={t('account.new_password', 'New Password')}
                  className="hk-input h-9 text-xs"
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                />
                <input
                  type="password"
                  disabled={passwordBusy}
                  autoComplete="new-password"
                  aria-label={t('account.confirm_password', 'Confirm New Password')}
                  placeholder={t('account.confirm_password', 'Confirm New Password')}
                  className="hk-input h-9 text-xs"
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                />
              </div>

              {passwordFeedback && (
                <div
                  role={passwordFeedback.type === 'error' ? 'alert' : 'status'}
                  className={`px-3 py-1.5 rounded-lg border text-xs ${
                    passwordFeedback.type === 'error'
                      ? 'bg-red-500/15 border-red-500/40 text-red-200'
                      : 'bg-emerald-500/15 border-emerald-500/40 text-emerald-200'
                  }`}
                >
                  {passwordFeedback.text}
                </div>
              )}

              <div className="flex justify-end">
                <MotionButton
                  type="submit"
                  disabled={passwordBusy || !currentPassword || !newPassword || !confirmPassword}
                  className="hk-btn hk-btn-ghost h-9 px-3.5 text-xs border border-fantasy-border/50 disabled:opacity-50"
                >
                  {passwordBusy ? <Loader2 size={13} className="animate-spin" /> : <KeyRound size={13} />}
                  <span>{t('account.change_password_btn', 'Update Password')}</span>
                </MotionButton>
              </div>
            </form>
          </div>
        </>
      )}

      {/* Danger Zone: Permanent Account Deletion */}
      {onDeleteAccount && (
        <div className="hk-flat-section space-y-2.5 border-t border-red-500/20">
          <div className="flex items-start justify-between gap-3 flex-wrap">
            <div className="space-y-0.5 min-w-0 flex-1">
              <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-red-300">
                <AlertTriangle size={13} />
                <span>{t('account.danger_zone', 'Danger Zone')}</span>
              </div>
              <p className="text-[11px] text-gray-400 leading-relaxed">
                {isGuest
                  ? t(
                      'account.delete_guest_desc',
                      'Permanently erase this guest profile, its characters, and all solo checkpoints.'
                    )
                  : t(
                      'account.delete_desc',
                      'Permanently delete your account, characters, inventory, and save slots. This cannot be undone.'
                    )}
              </p>
            </div>
            {!deleteConfirmOpen && (
              <MotionButton
                onClick={() => {
                  setDeleteConfirmOpen(true);
                  setDeleteError(null);
                  setDeletePassword('');
                }}
                className="px-3 py-1.5 rounded-lg bg-red-500/15 hover:bg-red-500/25 border border-red-500/40 text-red-200 text-xs font-semibold flex items-center gap-1.5 shrink-0"
              >
                <Trash2 size={13} />
                <span>{t('account.delete_btn', 'Delete Account')}</span>
              </MotionButton>
            )}
          </div>

          {deleteConfirmOpen && (
            <form
              onSubmit={handleDeleteConfirm}
              className="p-3 rounded-xl bg-red-950/35 border border-red-500/40 space-y-2.5"
            >
              <p className="text-xs text-red-200">
                {isGuest
                  ? t('account.delete_confirm_guest', 'Are you sure you want to permanently delete this guest account?')
                  : t('account.delete_confirm_prompt', 'Enter your password to permanently delete your account:')}
              </p>
              {!isGuest && (
                <input
                  type="password"
                  disabled={deleteBusy}
                  autoComplete="current-password"
                  aria-label={t('auth.password_label', 'Password')}
                  placeholder={t('auth.password_placeholder', 'Enter password...')}
                  className="hk-input h-9 text-xs"
                  value={deletePassword}
                  onChange={(e) => {
                    if (deleteError) setDeleteError(null);
                    setDeletePassword(e.target.value);
                  }}
                />
              )}
              {deleteError && (
                <div role="alert" className="text-xs text-red-200 bg-red-500/20 border border-red-500/40 rounded px-2.5 py-1.5">
                  {deleteError}
                </div>
              )}
              <div className="flex items-center justify-end gap-2">
                <MotionButton
                  onClick={() => {
                    setDeleteConfirmOpen(false);
                    setDeleteError(null);
                    setDeletePassword('');
                  }}
                  disabled={deleteBusy}
                  className="hk-btn hk-btn-ghost h-8 px-3 text-xs"
                >
                  {t('common.cancel', 'Cancel')}
                </MotionButton>
                <MotionButton
                  type="submit"
                  disabled={deleteBusy || (!isGuest && !deletePassword)}
                  className="px-3 py-1.5 rounded-lg bg-red-600 hover:bg-red-500 text-white text-xs font-bold flex items-center gap-1.5 disabled:opacity-50"
                >
                  {deleteBusy ? <Loader2 size={13} className="animate-spin" /> : <Trash2 size={13} />}
                  <span>{t('account.delete_confirm_btn', 'Permanently Delete Account')}</span>
                </MotionButton>
              </div>
            </form>
          )}
        </div>
      )}
    </div>
  );
};

export default AccountSettingsTab;

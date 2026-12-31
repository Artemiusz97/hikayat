import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  Activity,
  BookOpen,
  Keyboard,
  Monitor,
  MoreHorizontal,
  Sliders,
  User,
  Volume2,
  X,
} from 'lucide-react';
import { AcrylicModal, MotionButton } from '../Common/MotionPrimitives';
import AccountSettingsTab from './AccountSettingsTab';
import SettingsPreferencesTab from './settings/SettingsPreferencesTab';
import SettingsInterfaceTab from './settings/SettingsInterfaceTab';
import SettingsAudioTab from './settings/SettingsAudioTab';
import SettingsNarrationTab from './settings/SettingsNarrationTab';
import SettingsShortcutsTab from './settings/SettingsShortcutsTab';
import SettingsOthersTab from './settings/SettingsOthersTab';
import SettingsTelemetryTab from './settings/SettingsTelemetryTab';

const resolveInitialTab = (tab, hasUser) =>
  !tab || tab === 'language' || (tab === 'account' && !hasUser) ? 'preferences' : tab;

const SettingsModal = ({
  isOpen,
  onClose,
  settingsHook,
  user,
  session,
  character = null,
  tapestry = null,
  onOpenSaves = null,
  onSessionUpdated,
  onRefreshCharacter,
  onRefreshCodex,
  onImageModeSaved = null,
  initialTab = 'preferences',
  authActions = null,
  onAction = null,
  inCombat = false,
  processingTurn = false,
}) => {
  const { t } = useTranslation();

  const [activeTab, setActiveTab] = useState(
    resolveInitialTab(initialTab, Boolean(user))
  ); // 'preferences' | 'interface' | 'audio' | 'narration' | 'shortcuts' | 'account' | 'others' | 'telemetry'
  const settingsTabRefs = useRef({});

  useEffect(() => {
    if (isOpen) {
      setActiveTab(resolveInitialTab(initialTab, Boolean(user)));
    }
  }, [isOpen, initialTab, user]);

  const {
    settings = {},
    saving = false,
    updateSettings = () => {},
  } = settingsHook || {};

  return (
    <AcrylicModal
      isOpen={isOpen}
      onClose={onClose}
      label={t('settings.modal_title', 'Settings')}
      maxWidthClass="max-w-6xl"
    >
      {/* Header */}
      <div className="flex items-center justify-between px-4 py-3.5 border-b border-fantasy-border/35 shrink-0">
        <div className="flex items-center gap-2 min-w-0">
          <Sliders className="text-fantasy-accent shrink-0" size={18} />
          <h2 className="font-rpg font-bold text-lg text-gray-100 leading-snug">
            {t('settings.modal_title', 'Settings')}
          </h2>
        </div>
        <MotionButton
          onClick={onClose}
          aria-label={t('common.close', 'Close')}
          className="hk-icon-btn h-8 min-w-8"
        >
          <X size={18} />
        </MotionButton>
      </div>

      {/* Sub-Navigation Tabs */}
      <div
        role="tablist"
        aria-label={t('settings.modal_title', 'Settings')}
        className="flex flex-wrap items-center border-b border-fantasy-border/35 px-4 py-2 gap-1.5 shrink-0"
      >
        {[
          { id: 'preferences', icon: Sliders, label: t('settings.tab_preferences', 'Preferences') },
          { id: 'interface', icon: Monitor, label: t('settings.tab_interface', 'Interface') },
          { id: 'audio', icon: Volume2, label: t('settings.tab_audio', 'Audio') },
          { id: 'narration', icon: BookOpen, label: t('settings.tab_narration', 'Narration') },
          { id: 'shortcuts', icon: Keyboard, label: t('settings.tab_shortcuts', 'Shortcuts') },
          ...(user ? [{ id: 'account', icon: User, label: t('settings.tab_account', 'Account') }] : []),
          { id: 'others', icon: MoreHorizontal, label: t('settings.tab_others', 'Others') },
          { id: 'telemetry', icon: Activity, label: t('settings.tab_telemetry', 'Telemetry & Sandbox') },
        ].map((tab, idx, arr) => {
          const Icon = tab.icon;
          const active = activeTab === tab.id;
          return (
            <MotionButton
              key={tab.id}
              id={`settings-tab-${tab.id}`}
              type="button"
              ref={(el) => {
                settingsTabRefs.current[tab.id] = el;
              }}
              role="tab"
              aria-selected={active}
              tabIndex={active ? 0 : -1}
              onClick={() => setActiveTab(tab.id)}
              onKeyDown={(e) => {
                let nextIdx = null;
                if (e.key === 'ArrowRight') nextIdx = (idx + 1) % arr.length;
                else if (e.key === 'ArrowLeft') nextIdx = (idx - 1 + arr.length) % arr.length;
                else if (e.key === 'Home') nextIdx = 0;
                else if (e.key === 'End') nextIdx = arr.length - 1;
                if (nextIdx !== null) {
                  e.preventDefault();
                  const nextId = arr[nextIdx].id;
                  setActiveTab(nextId);
                  settingsTabRefs.current[nextId]?.focus();
                }
              }}
              className={`px-2.5 py-1.5 rounded-lg text-xs font-semibold border flex items-center gap-1.5 whitespace-nowrap shrink-0 transition-colors ${
                active
                  ? 'bg-fantasy-accent/20 text-fantasy-accent border-fantasy-accent/50'
                  : 'border-transparent text-gray-400 hover:text-gray-200 hover:bg-gray-500/10'
              }`}
            >
              <Icon size={13} className="shrink-0" />
              <span>{tab.label}</span>
            </MotionButton>
          );
        })}
      </div>

      {/* Content */}
      <div
        role="tabpanel"
        aria-labelledby={`settings-tab-${activeTab}`}
        className="flex-1 min-h-0 px-4 sm:px-5 py-2 overflow-y-auto overscroll-contain custom-scrollbar"
      >
        {activeTab === 'preferences' && (
          <SettingsPreferencesTab
            settings={settings}
            saving={saving}
            updateSettings={updateSettings}
            user={user}
            session={session}
            character={character}
            onSessionUpdated={onSessionUpdated}
            onRefreshCharacter={onRefreshCharacter}
            onImageModeSaved={onImageModeSaved}
          />
        )}

        {activeTab === 'interface' && (
          <SettingsInterfaceTab
            isOpen={isOpen}
            settings={settings}
            saving={saving}
            updateSettings={updateSettings}
            session={session}
          />
        )}

        {activeTab === 'audio' && <SettingsAudioTab isOpen={isOpen} />}

        {activeTab === 'narration' && (
          <SettingsNarrationTab
            settings={settings}
            updateSettings={updateSettings}
          />
        )}

        {activeTab === 'shortcuts' && <SettingsShortcutsTab />}

        {activeTab === 'account' && user && (
          <AccountSettingsTab
            user={user}
            onUpgradeGuest={authActions?.upgradeGuest}
            onUpdateProfile={authActions?.updateProfile}
            onChangePassword={authActions?.changePassword}
            onDeleteAccount={authActions?.deleteAccount}
            onLogout={authActions?.logout}
            onCloseModal={onClose}
          />
        )}

        {activeTab === 'others' && (
          <SettingsOthersTab
            isOpen={isOpen}
            user={user}
            session={session}
            character={character}
            tapestry={tapestry}
            onOpenSaves={onOpenSaves}
          />
        )}

        {activeTab === 'telemetry' && (
          <SettingsTelemetryTab
            isOpen={isOpen}
            onClose={onClose}
            settings={settings}
            user={user}
            session={session}
            character={character}
            inCombat={inCombat}
            processingTurn={processingTurn}
            onAction={onAction}
            onSessionUpdated={onSessionUpdated}
            onRefreshCharacter={onRefreshCharacter}
            onRefreshCodex={onRefreshCodex}
            onRefreshSettings={settingsHook?.fetchSettings}
          />
        )}
      </div>

      {/* Footer */}
      <div className="px-4 py-3 border-t border-fantasy-border/35 flex justify-end shrink-0">
        <MotionButton
          onClick={onClose}
          className="px-4 py-1.5 bg-fantasy-accent hover:bg-fantasy-accent/90 text-fantasy-dark font-bold text-xs uppercase tracking-wider rounded-lg transition-colors"
        >
          {t('settings.done', 'Done')}
        </MotionButton>
      </div>
    </AcrylicModal>
  );
};

export default SettingsModal;

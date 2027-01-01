import { useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  BookOpen,
  Gamepad2,
  HardDrive,
  Keyboard,
  Palette,
  Sliders,
  Terminal,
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

const TAB_ALIASES = {
  preferences: 'gameplay',
  language: 'gameplay',
  interface: 'appearance',
  others: 'data',
  telemetry: 'developer',
};

const VALID_TAB_IDS = new Set([
  'gameplay',
  'narration',
  'appearance',
  'audio',
  'shortcuts',
  'data',
  'account',
  'developer',
]);

const resolveInitialTab = (tab, hasUser) => {
  const mapped = TAB_ALIASES[tab] || tab;
  if (!mapped || !VALID_TAB_IDS.has(mapped) || (mapped === 'account' && !hasUser)) {
    return 'gameplay';
  }
  return mapped;
};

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
  initialTab = 'gameplay',
  authActions = null,
  onAction = null,
  inCombat = false,
  processingTurn = false,
}) => {
  const { t } = useTranslation();

  const [activeTab, setActiveTab] = useState(
    resolveInitialTab(initialTab, Boolean(user))
  );
  const settingsTabRefs = useRef({});
  const panelRef = useRef(null);

  useEffect(() => {
    if (isOpen) {
      setActiveTab(resolveInitialTab(initialTab, Boolean(user)));
    }
  }, [isOpen, initialTab, user]);

  useEffect(() => {
    if (panelRef.current) {
      panelRef.current.scrollTop = 0;
    }
  }, [activeTab]);

  const hasUser = Boolean(user);
  const { experienceTabs, systemTabs, allTabs } = useMemo(() => {
    const exp = [
      { id: 'gameplay', icon: Gamepad2, label: t('settings.tab_gameplay', 'Gameplay') },
      { id: 'narration', icon: BookOpen, label: t('settings.tab_narration', 'Narration') },
      { id: 'appearance', icon: Palette, label: t('settings.tab_appearance', 'Appearance') },
      { id: 'audio', icon: Volume2, label: t('settings.tab_audio', 'Audio') },
      { id: 'shortcuts', icon: Keyboard, label: t('settings.tab_shortcuts', 'Shortcuts') },
    ];
    const sys = [
      { id: 'data', icon: HardDrive, label: t('settings.tab_data', 'Data & Alerts') },
      ...(hasUser
        ? [{ id: 'account', icon: User, label: t('settings.tab_account', 'Account') }]
        : []),
      { id: 'developer', icon: Terminal, label: t('settings.tab_developer', 'Developer') },
    ];
    return { experienceTabs: exp, systemTabs: sys, allTabs: [...exp, ...sys] };
  }, [hasUser, t]);

  const {
    settings = {},
    saving = false,
    updateSettings = () => {},
  } = settingsHook || {};

  const renderTabButton = (tab) => {
    const idx = allTabs.findIndex((item) => item.id === tab.id);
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
          if (e.key === 'ArrowDown' || e.key === 'ArrowRight') {
            nextIdx = (idx + 1) % allTabs.length;
          } else if (e.key === 'ArrowUp' || e.key === 'ArrowLeft') {
            nextIdx = (idx - 1 + allTabs.length) % allTabs.length;
          } else if (e.key === 'Home') {
            nextIdx = 0;
          } else if (e.key === 'End') {
            nextIdx = allTabs.length - 1;
          }
          if (nextIdx !== null) {
            e.preventDefault();
            const nextId = allTabs[nextIdx].id;
            setActiveTab(nextId);
            settingsTabRefs.current[nextId]?.focus();
          }
        }}
        className={`hk-settings-tab relative px-2.5 py-1.5 md:py-2 rounded-lg text-xs font-semibold flex items-center gap-2 text-left leading-snug border transition-colors ${
          active
            ? 'bg-fantasy-accent/15 text-fantasy-accent border-fantasy-accent/45'
            : 'border-transparent text-gray-300 hover:text-gray-100 hover:bg-gray-500/10'
        }`}
      >
        <Icon size={14} className="shrink-0" aria-hidden="true" />
        <span className="leading-snug">{tab.label}</span>
      </MotionButton>
    );
  };

  return (
    <AcrylicModal
      isOpen={isOpen}
      onClose={onClose}
      label={t('settings.modal_title', 'Settings')}
      maxWidthClass="max-w-4xl"
      frameClassName="h-[min(67rem,calc(var(--app-height,100dvh)-2rem))]"
    >
      {/* Header */}
      <div className="flex items-center justify-between px-4 py-3 border-b border-fantasy-border/35 shrink-0">
        <div className="flex items-center gap-2 min-w-0">
          <Sliders className="text-fantasy-accent shrink-0" size={18} aria-hidden="true" />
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

      {/* Two-pane responsive body */}
      <div className="flex-1 min-h-0 flex flex-col md:flex-row overflow-hidden">
        {/* Sidebar Navigation (wrapping pills on mobile, vertical rail on md+) */}
        <div
          role="tablist"
          aria-label={t('settings.modal_title', 'Settings')}
          className="md:w-52 shrink-0 border-b md:border-b-0 md:border-r border-fantasy-border/35 px-3 py-2 md:py-3 flex flex-wrap md:flex-col md:flex-nowrap gap-1 md:overflow-y-auto overscroll-contain custom-scrollbar"
        >
          <div
            aria-hidden="true"
            className="hidden md:block px-2.5 pb-1 text-[11px] font-semibold uppercase tracking-wider text-gray-300"
          >
            {t('settings.nav_group_experience', 'Experience')}
          </div>
          {experienceTabs.map(renderTabButton)}

          <div
            aria-hidden="true"
            className="hidden md:block border-t border-fantasy-border/25 mt-2 pt-2.5 px-2.5 pb-1 text-[11px] font-semibold uppercase tracking-wider text-gray-300"
          >
            {t('settings.nav_group_system', 'System')}
          </div>
          {systemTabs.map(renderTabButton)}
        </div>

        {/* Content */}
        <div
          ref={panelRef}
          role="tabpanel"
          aria-labelledby={`settings-tab-${activeTab}`}
          className="flex-1 min-h-0 min-w-0 px-4 sm:px-5 py-2 overflow-y-auto overscroll-contain custom-scrollbar"
        >
          {activeTab === 'gameplay' && (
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

          {activeTab === 'narration' && (
            <SettingsNarrationTab
              settings={settings}
              saving={saving}
              updateSettings={updateSettings}
              onImageModeSaved={onImageModeSaved}
            />
          )}

          {activeTab === 'appearance' && (
            <SettingsInterfaceTab
              isOpen={isOpen}
              settings={settings}
              saving={saving}
              updateSettings={updateSettings}
              session={session}
            />
          )}

          {activeTab === 'audio' && <SettingsAudioTab isOpen={isOpen} />}

          {activeTab === 'shortcuts' && <SettingsShortcutsTab />}

          {activeTab === 'data' && (
            <SettingsOthersTab
              isOpen={isOpen}
              user={user}
              session={session}
              character={character}
              tapestry={tapestry}
              onOpenSaves={onOpenSaves}
            />
          )}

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

          {activeTab === 'developer' && (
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
      </div>

      {/* Footer */}
      <div className="px-4 py-2.5 border-t border-fantasy-border/35 flex justify-end shrink-0">
        <MotionButton
          onClick={onClose}
          className="hk-btn hk-btn-primary h-8 px-4 text-xs uppercase tracking-wider"
        >
          {t('settings.done', 'Done')}
        </MotionButton>
      </div>
    </AcrylicModal>
  );
};

export default SettingsModal;

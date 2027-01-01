import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  Bell,
  Bookmark,
  BookOpen,
  Download,
  FileJson,
  Loader2,
  Printer,
} from 'lucide-react';
import { useUiPreferences } from '../../../theme/UiPreferencesProvider';
import {
  buildChronicleEpubFilename,
  buildPortableSaveFilename,
  downloadChronicleEpub,
  downloadChronicleHtml,
  downloadChronicleMarkdown,
  downloadPortableSaveBundle,
} from '../../../utils/chronicleExport';
import {
  getNotificationPermission,
  isWebNotificationSupported,
  requestNotificationPermission,
} from '../../../utils/webNotifications';
import { clearOfflineChroniclesForUser } from '../../../utils/offlineChronicleStore';
import { MotionButton } from '../../Common/MotionPrimitives';
import {
  SettingRow,
  SettingToggleRow,
  SettingsGroup,
} from './SettingsPrimitives';

const SettingsOthersTab = ({
  isOpen,
  user,
  session = null,
  character = null,
  tapestry = null,
  onOpenSaves = null,
}) => {
  const { t } = useTranslation();
  const {
    exportIncludeArt,
    setExportIncludeArt,
    notificationsEnabled,
    setNotificationsEnabled,
    notificationPreviews,
    setNotificationPreviews,
  } = useUiPreferences();
  const webNotifySupported = isWebNotificationSupported();
  const [notifyPermission, setNotifyPermission] = useState(() => getNotificationPermission());
  const [offlineClearedNotice, setOfflineClearedNotice] = useState(false);
  const [busyAction, setBusyAction] = useState(null);
  const [feedback, setFeedback] = useState(null);

  useEffect(() => {
    setFeedback(null);
  }, [isOpen, session?.id]);

  useEffect(() => {
    if (isOpen) {
      setNotifyPermission(getNotificationPermission());
      setOfflineClearedNotice(false);
    }
  }, [isOpen]);

  const hasExportableProse = Boolean(
    session &&
      ((Array.isArray(session.history) && session.history.length > 0) ||
        String(session.narrative || '').trim())
  );
  const hasSessionId = Boolean(session?.id);
  const canExportBundle = Boolean(user?.user_id && session?.id);

  const handleExportMd = () => {
    if (!hasExportableProse || busyAction) return;
    setFeedback(null);
    try {
      const { filename } = downloadChronicleMarkdown(session, { character, tapestry });
      setFeedback({
        type: 'success',
        text: t('saves.export_success', {
          filename,
          defaultValue: `Exported story chronicle (${filename}).`,
        }),
      });
    } catch (err) {
      setFeedback({ type: 'error', text: err?.message || 'Markdown export failed.' });
    }
  };

  const handleExportHtml = async () => {
    if (!hasExportableProse || busyAction) return;
    setBusyAction('html');
    setFeedback(null);
    try {
      const { filename } = await downloadChronicleHtml(session, {
        character,
        tapestry,
        embedImages: Boolean(exportIncludeArt),
      });
      setFeedback({
        type: 'success',
        text: t('saves.export_success', {
          filename,
          defaultValue: `Exported story chronicle (${filename}).`,
        }),
      });
    } catch (err) {
      setFeedback({ type: 'error', text: err?.message || 'HTML export failed.' });
    } finally {
      setBusyAction(null);
    }
  };

  const handleExportEpub = async () => {
    if (!hasSessionId || busyAction) return;
    setBusyAction('epub');
    setFeedback(null);
    try {
      const incFlag = exportIncludeArt ? 1 : 0;
      const { filename } = await downloadChronicleEpub(
        `/api/adventure/${session.id}/export/epub?include_images=${incFlag}`,
        buildChronicleEpubFilename(session)
      );
      setFeedback({
        type: 'success',
        text: t('saves.export_success', {
          filename,
          defaultValue: `Exported story chronicle (${filename}).`,
        }),
      });
    } catch (err) {
      setFeedback({ type: 'error', text: err?.message || 'EPUB export failed.' });
    } finally {
      setBusyAction(null);
    }
  };

  const handleExportPortableSave = async () => {
    if (!canExportBundle || busyAction) return;
    setBusyAction('json');
    setFeedback(null);
    try {
      const { filename } = await downloadPortableSaveBundle(
        `/api/saves/export/${user.user_id}`,
        buildPortableSaveFilename(session)
      );
      setFeedback({
        type: 'success',
        text: t('saves.export_bundle_success', {
          filename,
          defaultValue: `Exported portable save (${filename}).`,
        }),
      });
    } catch (err) {
      setFeedback({ type: 'error', text: err?.message || 'Portable save export failed.' });
    } finally {
      setBusyAction(null);
    }
  };

  const exportActions = [
    {
      id: 'md',
      icon: Download,
      label: t('saves.export_md', 'Export Story (.md)'),
      desc: t(
        'settings.others_export_md_desc',
        'Clean Markdown manuscript of your adventure prose.'
      ),
      disabled: !hasExportableProse || busyAction !== null,
      onClick: handleExportMd,
    },
    {
      id: 'html',
      icon: Printer,
      label: t('saves.export_html', 'Illustrated HTML (Print-PDF)'),
      desc: t(
        'settings.others_export_html_desc',
        'Standalone print-ready chronicle booklet with optional scene art.'
      ),
      disabled: !hasExportableProse || busyAction !== null,
      onClick: handleExportHtml,
    },
    {
      id: 'epub',
      icon: BookOpen,
      label: t('saves.export_epub', 'Export EPUB (.epub)'),
      desc: t(
        'settings.others_export_epub_desc',
        'E-reader chapter book formatted for Kindle, Apple Books, and Kobo.'
      ),
      disabled: !hasSessionId || busyAction !== null,
      onClick: handleExportEpub,
    },
    {
      id: 'json',
      icon: FileJson,
      label: t('saves.export_hikayat_json', 'Portable Save (.hikayat.json)'),
      desc: t(
        'settings.others_export_json_desc',
        'Complete portable JSON backup for moving or sharing your campaign state.'
      ),
      disabled: !canExportBundle || busyAction !== null,
      onClick: handleExportPortableSave,
    },
  ];

  return (
    <div>
      {/* Section 1: Chronicle Exports & Portable Saves */}
      <SettingsGroup
        title={t('settings.others_exports_title', 'Chronicle Exports & Portable Saves')}
        icon={Download}
        action={
          onOpenSaves ? (
            <MotionButton
              type="button"
              onClick={onOpenSaves}
              className="hk-btn hk-btn-ghost h-8 px-3 text-xs border border-fantasy-border/50"
            >
              <Bookmark size={13} className="text-fantasy-accent shrink-0" aria-hidden="true" />
              <span>
                {t('settings.others_manage_checkpoints', 'Open Checkpoints & Imports')}
              </span>
            </MotionButton>
          ) : null
        }
      >
        <SettingToggleRow
          title={t('saves.include_scene_art', 'Include Scene Art')}
          description={t(
            'settings.others_include_art_desc',
            'Embed generated scene artwork into Illustrated HTML and EPUB exports.'
          )}
          checked={exportIncludeArt}
          onChange={() => setExportIncludeArt(!exportIncludeArt)}
        />

        {!hasSessionId && (
          <div className="px-3 py-2 rounded-lg border border-fantasy-border/35 bg-gray-500/10 text-xs text-gray-200">
            {t(
              'settings.others_no_session_hint',
              'Start or resume an adventure session to export its active chronicle or portable save.'
            )}
          </div>
        )}

        {feedback && (
          <div
            role={feedback.type === 'error' ? 'alert' : 'status'}
            className={`px-3 py-2 rounded-lg border text-xs ${
              feedback.type === 'error'
                ? 'bg-red-500/15 border-red-500/40 text-red-200'
                : 'bg-emerald-500/15 border-emerald-500/40 text-emerald-200'
            }`}
          >
            {feedback.text}
          </div>
        )}

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
          {exportActions.map((item) => {
            const Icon = item.icon;
            const isBusy = busyAction === item.id;
            return (
              <MotionButton
                key={item.id}
                type="button"
                onClick={item.onClick}
                disabled={item.disabled}
                className="flex items-start gap-3 p-3 rounded-xl border border-fantasy-border/40 bg-gray-500/10 hover:border-fantasy-accent/55 hover:bg-fantasy-accent/10 text-left transition-colors disabled:opacity-45 disabled:cursor-not-allowed min-w-0"
              >
                <span className="grid place-items-center w-8 h-8 rounded-lg bg-fantasy-accent/15 border border-fantasy-accent/35 text-fantasy-accent shrink-0 mt-0.5">
                  {isBusy ? <Loader2 size={15} className="animate-spin" /> : <Icon size={15} />}
                </span>
                <span className="min-w-0 flex-1 space-y-0.5">
                  <span className="block text-xs font-semibold text-gray-100 leading-snug">
                    {item.label}
                  </span>
                  <span className="block text-xs text-gray-300 leading-snug">
                    {item.desc}
                  </span>
                </span>
              </MotionButton>
            );
          })}
        </div>
      </SettingsGroup>

      {/* Section 2: Background Alerts & Offline Cache */}
      <SettingsGroup
        title={t('notifications.section_title', 'Background Alerts & Offline Cache')}
        icon={Bell}
        action={
          <span className="hk-chip text-[11px] font-mono">
            {t(`notifications.perm_${notifyPermission}`, notifyPermission)}
          </span>
        }
      >
        <SettingToggleRow
          title={t('notifications.enable_label', 'Background Tab Notifications')}
          description={t(
            'notifications.enable_desc',
            'Show a desktop alert only when another tab is focused and your scene finishes or a DM arrives.'
          )}
          checked={notificationsEnabled}
          disabled={!webNotifySupported}
          onChange={async () => {
            const next = !notificationsEnabled;
            if (next && webNotifySupported && getNotificationPermission() === 'default') {
              const perm = await requestNotificationPermission();
              setNotifyPermission(perm);
              setNotificationsEnabled(perm === 'granted');
              return;
            }
            setNotifyPermission(getNotificationPermission());
            setNotificationsEnabled(next);
          }}
        />

        <SettingToggleRow
          title={t('notifications.previews_label', 'Show notification previews')}
          description={t(
            'notifications.previews_desc',
            'When off (recommended for privacy), alerts use spoiler-free generic text.'
          )}
          checked={notificationPreviews}
          dimmed={!notificationsEnabled}
          onChange={() => setNotificationPreviews(!notificationPreviews)}
        />

        {user?.user_id && (
          <div className="pt-2.5 border-t border-fantasy-border/25">
            <SettingRow
              title={t('offline.cache_title', 'Offline Chronicle Cache')}
              description={
                offlineClearedNotice
                  ? t('offline.cache_cleared', 'Offline chronicle cache cleared.')
                  : t('offline.cache_desc', 'Automatically clears when you sign out and stays off in Share Mode.')
              }
              control={
                <MotionButton
                  type="button"
                  onClick={async () => {
                    await clearOfflineChroniclesForUser(user.user_id);
                    setOfflineClearedNotice(true);
                  }}
                  className="hk-btn hk-btn-ghost h-8 px-3 text-xs text-rose-300 border border-rose-500/35 hover:bg-rose-500/15"
                >
                  {t('offline.clear_cache', 'Clear Offline Cache')}
                </MotionButton>
              }
            />
          </div>
        )}
      </SettingsGroup>
    </div>
  );
};

export default SettingsOthersTab;

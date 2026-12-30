import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  Bell,
  Bookmark,
  BookOpen,
  Download,
  FileJson,
  HardDrive,
  Image as ImageIcon,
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
      <div className="hk-flat-section space-y-4">
      <div className="space-y-1">
        <div className="flex items-center gap-2">
          <Download size={16} className="text-fantasy-accent shrink-0" />
          <span className="font-semibold text-gray-100 text-sm">
            {t('settings.others_exports_title', 'Chronicle Exports & Portable Saves')}
          </span>
        </div>
        <p className="text-xs text-gray-400 leading-relaxed">
          {t(
            'settings.others_exports_desc',
            'Download your active chronicle for offline reading, printing, e-readers, or portable backup.'
          )}
        </p>
      </div>

      {/* Include Scene Art toggle */}
      <div className="flex items-center justify-between gap-4 pt-1 pb-2 border-b border-fantasy-border/25">
        <div className="min-w-0">
          <span className="text-xs font-semibold text-gray-200 flex items-center gap-1.5">
            <ImageIcon size={13} className="text-fantasy-accent shrink-0" />
            <span>{t('saves.include_scene_art', 'Include Scene Art')}</span>
          </span>
          <span className="text-[11px] text-gray-400 block mt-0.5">
            {t(
              'settings.others_include_art_desc',
              'Embed generated scene artwork into Illustrated HTML and EPUB exports.'
            )}
          </span>
        </div>
        <button
          type="button"
          role="switch"
          aria-checked={exportIncludeArt}
          aria-label={t('saves.include_scene_art', 'Include Scene Art')}
          onClick={() => setExportIncludeArt(!exportIncludeArt)}
          className={`hk-toggle ${exportIncludeArt ? 'is-on' : ''}`}
        />
      </div>

      {!hasSessionId && (
        <div className="px-3 py-2 rounded-lg border border-fantasy-border/40 bg-black/25 text-xs text-gray-300">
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
              className="flex items-start gap-3 p-3 rounded-xl border border-fantasy-border/45 bg-black/25 hover:border-fantasy-accent/55 hover:bg-fantasy-accent/10 text-left transition-colors disabled:opacity-45 disabled:cursor-not-allowed min-w-0"
            >
              <span className="grid place-items-center w-8 h-8 rounded-lg bg-fantasy-accent/15 border border-fantasy-accent/35 text-fantasy-accent shrink-0 mt-0.5">
                {isBusy ? <Loader2 size={15} className="animate-spin" /> : <Icon size={15} />}
              </span>
              <span className="min-w-0 flex-1 space-y-0.5">
                <span className="block text-xs font-semibold text-gray-100 leading-snug">
                  {item.label}
                </span>
                <span className="block text-[11px] text-gray-400 leading-snug">
                  {item.desc}
                </span>
              </span>
            </MotionButton>
          );
        })}
      </div>

      {onOpenSaves && (
        <div className="pt-2 border-t border-fantasy-border/25 flex justify-end">
          <MotionButton
            type="button"
            onClick={onOpenSaves}
            className="hk-btn hk-btn-ghost h-9 px-3.5 text-xs border border-fantasy-border/50"
          >
            <Bookmark size={14} className="text-fantasy-accent shrink-0" />
            <span>
              {t('settings.others_manage_checkpoints', 'Open Checkpoints & Imports')}
            </span>
          </MotionButton>
        </div>
      )}
      </div>

      {/* Background Notifications & Offline Cache */}
      <div className="hk-flat-section space-y-3">
        <div className="flex items-center justify-between gap-2">
          <label className="text-xs font-semibold text-gray-300 uppercase tracking-wider flex items-center gap-1.5">
            <Bell size={14} className="text-fantasy-accent" />
            <span>{t('notifications.section_title', 'Background Alerts & Offline Cache')}</span>
          </label>
          <span className="hk-chip text-[10px] font-mono">
            {t(`notifications.perm_${notifyPermission}`, notifyPermission)}
          </span>
        </div>

        <div className="flex items-center justify-between gap-4">
          <div>
            <span className="text-xs font-semibold text-gray-200 block">
              {t('notifications.enable_label', 'Background Tab Notifications')}
            </span>
            <span className="text-[11px] text-gray-400">
              {t('notifications.enable_desc', 'Show a desktop alert only when another tab is focused and your scene finishes or a DM arrives.')}
            </span>
          </div>
          <button
            type="button"
            role="switch"
            disabled={!webNotifySupported}
            aria-checked={notificationsEnabled}
            aria-label={t('notifications.enable_label', 'Background Tab Notifications')}
            onClick={async () => {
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
            className={`hk-toggle ${notificationsEnabled ? 'is-on' : ''} disabled:cursor-not-allowed`}
          />
        </div>

        <div className={`flex items-center justify-between gap-4 transition-opacity ${notificationsEnabled ? '' : 'opacity-55'}`}>
          <div>
            <span className="text-xs font-semibold text-gray-200 block">
              {t('notifications.previews_label', 'Show notification previews')}
            </span>
            <span className="text-[11px] text-gray-400">
              {t('notifications.previews_desc', 'When off (recommended for privacy), alerts use spoiler-free generic text.')}
            </span>
          </div>
          <button
            type="button"
            role="switch"
            aria-checked={notificationPreviews}
            aria-label={t('notifications.previews_label', 'Show notification previews')}
            onClick={() => setNotificationPreviews(!notificationPreviews)}
            className={`hk-toggle ${notificationPreviews ? 'is-on' : ''}`}
          />
        </div>

        {user?.user_id && (
          <div className="pt-2.5 border-t border-fantasy-border/25 flex items-center justify-between gap-3 flex-wrap">
            <div className="min-w-0">
              <span className="text-xs font-semibold text-gray-200 flex items-center gap-1.5">
                <HardDrive size={13} className="text-fantasy-accent shrink-0" />
                <span>{t('offline.cache_title', 'Offline Chronicle Cache')}</span>
              </span>
              <span className="text-[11px] text-gray-400 block mt-0.5">
                {offlineClearedNotice
                  ? t('offline.cache_cleared', 'Offline chronicle cache cleared.')
                  : t('offline.cache_desc', 'Automatically clears when you sign out and stays off in Share Mode.')}
              </span>
            </div>
            <MotionButton
              type="button"
              onClick={async () => {
                await clearOfflineChroniclesForUser(user.user_id);
                setOfflineClearedNotice(true);
              }}
              className="hk-btn hk-btn-ghost h-8 px-2.5 text-xs text-rose-300 border border-rose-500/35 hover:bg-rose-500/15"
            >
              {t('offline.clear_cache', 'Clear Offline Cache')}
            </MotionButton>
          </div>
        )}
      </div>
    </div>
  );
};

export default SettingsOthersTab;

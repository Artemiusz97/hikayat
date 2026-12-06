import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  ArrowLeft,
  BookOpen,
  Download,
  MapPin,
  Printer,
  ShieldOff,
  Trash2,
  WifiOff,
  X,
} from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { AcrylicModal, MotionButton } from '../Common/MotionPrimitives';
import HistoryCard from '../StoryFeed/HistoryCard';
import { formatCleanLocation } from '../../utils/locationFormat';
import { formatSaveDate } from '../../utils/timeFormat';
import {
  downloadChronicleHtml,
  downloadChronicleMarkdown,
} from '../../utils/chronicleExport';
import {
  clearOfflineChroniclesForUser,
  deleteOfflineChronicle,
  listOfflineChronicles,
} from '../../utils/offlineChronicleStore';

const OfflineChronicleModal = ({
  isOpen,
  onClose,
  userId,
  isShareMode = false,
  isOnline = true,
}) => {
  const { t } = useTranslation();
  const [records, setRecords] = useState([]);
  const [loading, setLoading] = useState(false);
  const [selectedSessionId, setSelectedSessionId] = useState(null);
  const [notice, setNotice] = useState(null);

  const loadRecords = useCallback(async () => {
    if (!userId) {
      setRecords([]);
      return;
    }
    setLoading(true);
    try {
      const list = await listOfflineChronicles(userId);
      setRecords(Array.isArray(list) ? list : []);
    } finally {
      setLoading(false);
    }
  }, [userId]);

  useEffect(() => {
    if (!isOpen) {
      setSelectedSessionId(null);
      setNotice(null);
      return;
    }
    loadRecords();
  }, [isOpen, loadRecords]);

  const activeRecord = useMemo(
    () =>
      selectedSessionId != null
        ? records.find((r) => String(r.id) === String(selectedSessionId)) || null
        : null,
    [records, selectedSessionId]
  );

  const handleDeleteEntry = async (sessionId) => {
    if (!userId || sessionId == null) return;
    await deleteOfflineChronicle(userId, sessionId);
    if (String(selectedSessionId) === String(sessionId)) {
      setSelectedSessionId(null);
    }
    await loadRecords();
  };

  const handleClearAll = async () => {
    if (!userId) return;
    await clearOfflineChroniclesForUser(userId);
    setSelectedSessionId(null);
    setRecords([]);
    setNotice(t('offline.cache_cleared', 'Offline chronicle cache cleared.'));
  };

  const handleExportMd = (rec) => {
    if (!rec) return;
    const { filename } = downloadChronicleMarkdown(rec, {
      character: rec.character || null,
    });
    setNotice(
      t('saves.export_success', {
        filename,
        defaultValue: `Exported story chronicle (${filename}).`,
      })
    );
  };

  const handleExportHtml = async (rec) => {
    if (!rec) return;
    const { filename } = await downloadChronicleHtml(rec, {
      character: rec.character || null,
      embedImages: false,
    });
    setNotice(
      t('saves.export_success', {
        filename,
        defaultValue: `Exported story chronicle (${filename}).`,
      })
    );
  };

  const activeHistory = useMemo(() => {
    if (!activeRecord) return [];
    const raw = Array.isArray(activeRecord.history) ? activeRecord.history : [];
    const curNar = String(activeRecord.narrative || '').trim();
    if (!curNar) return raw;
    const last = raw.length > 0 ? raw[raw.length - 1] : null;
    const lastNar = String(
      typeof last === 'string'
        ? last
        : last?.next_narrative || last?.outcome_narrative || last?.narrative || ''
    ).trim();
    if (lastNar === curNar) return raw;
    return [
      ...raw,
      {
        type: 'scene',
        scene_title: activeRecord.scene_title,
        next_narrative: curNar,
      },
    ];
  }, [activeRecord]);

  return (
    <AcrylicModal
      isOpen={isOpen}
      onClose={onClose}
      label={t('offline.reader_title', 'Offline Chronicle Reader')}
      maxWidthClass="max-w-3xl"
      zIndexClass="z-[72]"
    >
      {/* Header */}
      <div className="px-5 py-3.5 border-b border-fantasy-border/35 flex items-center justify-between gap-3 shrink-0">
        <div className="flex items-center gap-2.5 min-w-0">
          {activeRecord ? (
            <MotionButton
              onClick={() => setSelectedSessionId(null)}
              className="hk-icon-btn h-8 min-w-8 shrink-0"
              aria-label={t('offline.back_to_list', 'Back to Cached Chronicles')}
              title={t('offline.back_to_list', 'Back to Cached Chronicles')}
            >
              <ArrowLeft size={16} />
            </MotionButton>
          ) : (
            <BookOpen size={18} className="text-fantasy-accent shrink-0" />
          )}
          <div className="min-w-0">
            <h2 className="hk-display font-bold text-base sm:text-lg text-gray-50 truncate">
              {activeRecord
                ? activeRecord.scene_title || t('offline.reader_title', 'Offline Chronicle Reader')
                : t('offline.reader_title', 'Offline Chronicle Reader')}
            </h2>
            <p className="text-[11px] text-gray-400 truncate">
              {activeRecord
                ? [activeRecord.character_name, activeRecord.scenario_display_name || activeRecord.scenario]
                    .filter(Boolean)
                    .join(' · ')
                : t('offline.reader_subtitle', 'Read-only snapshots cached on this device (up to 10 recent sessions)')}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          {!isOnline && (
            <span className="hk-chip bg-amber-500/20 text-amber-200 border border-amber-500/40 text-[10px]">
              <WifiOff size={11} />
              <span>{t('offline.badge', 'Offline')}</span>
            </span>
          )}
          {!activeRecord && records.length > 0 && (
            <MotionButton
              onClick={handleClearAll}
              className="hk-btn hk-btn-ghost h-8 px-2.5 text-xs text-rose-300 border border-rose-500/35 hover:bg-rose-500/15"
            >
              <Trash2 size={13} />
              <span>{t('offline.clear_cache', 'Clear Offline Cache')}</span>
            </MotionButton>
          )}
          <MotionButton
            onClick={onClose}
            aria-label={t('common.close', 'Close')}
            className="hk-icon-btn h-8 min-w-8"
          >
            <X size={18} />
          </MotionButton>
        </div>
      </div>

      {/* Share Mode Notice */}
      {isShareMode && (
        <div className="mx-5 mt-3 p-2.5 rounded-xl bg-amber-500/15 border border-amber-500/40 text-xs text-amber-100 flex items-center gap-2 shrink-0">
          <ShieldOff size={15} className="text-amber-300 shrink-0" />
          <span>
            {t(
              'offline.share_mode_disabled',
              'Offline chronicle caching is automatically disabled while Share Mode is active for privacy.'
            )}
          </span>
        </div>
      )}

      {/* Feedback Notice */}
      {notice && (
        <div
          role="status"
          className="mx-5 mt-3 p-2.5 rounded-xl bg-emerald-500/15 border border-emerald-500/40 text-xs text-emerald-100 flex items-center justify-between gap-2 shrink-0"
        >
          <span>{notice}</span>
          <button
            type="button"
            onClick={() => setNotice(null)}
            className="text-gray-300 hover:text-white"
            aria-label={t('common.close', 'Close')}
          >
            <X size={13} />
          </button>
        </div>
      )}

      {/* Body */}
      <div className="flex-1 min-h-0 overflow-y-auto overscroll-contain custom-scrollbar px-5 py-4">
        {activeRecord ? (
          <div className="max-w-[68ch] mx-auto space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-fantasy-border/30">
              <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-gray-300">
                {activeRecord.current_location && (
                  <span className="hk-chip">
                    <MapPin size={10} className="text-fantasy-accent" />
                    <span>{formatCleanLocation(activeRecord.current_location)}</span>
                  </span>
                )}
                <span className="hk-chip font-mono tabular-nums">
                  {t('scene.turn_counter', {
                    count: activeRecord.turn_count || 0,
                    defaultValue: `Turn ${activeRecord.turn_count || 0}`,
                  })}
                </span>
              </div>
              <div className="flex items-center gap-1.5">
                <MotionButton
                  onClick={() => handleExportMd(activeRecord)}
                  className="hk-btn hk-btn-ghost h-8 px-2.5 text-xs text-fantasy-accent border border-fantasy-accent/40"
                >
                  <Download size={12} />
                  <span>.md</span>
                </MotionButton>
                <MotionButton
                  onClick={() => handleExportHtml(activeRecord)}
                  className="hk-btn hk-btn-ghost h-8 px-2.5 text-xs text-fantasy-accent border border-fantasy-accent/40"
                >
                  <Printer size={12} />
                  <span>{t('saves.export_html_short', 'HTML / PDF')}</span>
                </MotionButton>
              </div>
            </div>

            {activeHistory.length === 0 ? (
              <p className="text-sm text-gray-400 italic">
                {t('saves.export_empty', 'No story prose to export yet.')}
              </p>
            ) : (
              activeHistory.map((entry, idx) => {
                const prevTitle =
                  idx > 0
                    ? activeHistory[idx - 1]?.scene_title || ''
                    : '';
                return (
                  <HistoryCard
                    key={idx}
                    entry={entry}
                    prevSceneTitle={prevTitle}
                    showPercentages={false}
                    rollRevealAnimation={false}
                    proseEntityLinks={false}
                  />
                );
              })
            )}
          </div>
        ) : loading ? (
          <p className="py-12 text-center text-xs text-gray-400 italic">
            {t('common.loading', 'Loading...')}
          </p>
        ) : records.length === 0 ? (
          <div className="py-14 text-center space-y-2 text-gray-400">
            <BookOpen size={28} className="mx-auto opacity-35" />
            <p className="text-sm font-medium text-gray-300">
              {t('offline.no_cached', 'No offline chronicles cached on this device yet.')}
            </p>
            <p className="text-xs text-gray-500 max-w-md mx-auto">
              {t(
                'offline.no_cached_hint',
                'Play or load any adventure while signed in on a private session to keep a local read-only copy here.'
              )}
            </p>
          </div>
        ) : (
          <ul className="divide-y divide-fantasy-border/30">
            {records.map((rec) => (
              <li
                key={rec.key || rec.id}
                className="py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2.5"
              >
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex items-center gap-2 flex-wrap">
                    <button
                      type="button"
                      onClick={() => setSelectedSessionId(rec.id)}
                      className="font-bold text-sm text-fantasy-accent hover:text-fantasy-accent-hover text-left truncate cursor-pointer"
                    >
                      {rec.scene_title || 'Hikayat Chronicle'}
                    </button>
                    {rec.character_name && (
                      <span className="hk-chip text-[10px]">{rec.character_name}</span>
                    )}
                    <span className="hk-chip text-[10px] font-mono tabular-nums">
                      {t('scene.turn_counter', {
                        count: rec.turn_count || 0,
                        defaultValue: `Turn ${rec.turn_count || 0}`,
                      })}
                    </span>
                  </div>
                  <div className="flex flex-wrap items-center gap-2 text-[11px] text-gray-400">
                    {rec.current_location && (
                      <span className="inline-flex items-center gap-1 truncate max-w-[260px]">
                        <MapPin size={10} className="text-amber-400 shrink-0" />
                        <span className="truncate">{formatCleanLocation(rec.current_location)}</span>
                      </span>
                    )}
                    {rec.updated_at && (
                      <span className="font-mono text-[10px]">
                        {formatSaveDate(Math.floor(Number(rec.updated_at) / 1000))}
                      </span>
                    )}
                  </div>
                </div>

                <div className="flex items-center gap-1.5 shrink-0">
                  <MotionButton
                    onClick={() => setSelectedSessionId(rec.id)}
                    className="hk-btn hk-btn-primary h-8 px-3 text-xs"
                  >
                    <BookOpen size={12} />
                    <span>{t('offline.read', 'Read')}</span>
                  </MotionButton>
                  <MotionButton
                    onClick={() => handleExportMd(rec)}
                    title={t('saves.export_md', 'Export Story (.md)')}
                    className="hk-btn hk-btn-ghost h-8 px-2 text-xs"
                  >
                    .md
                  </MotionButton>
                  <MotionButton
                    onClick={() => handleExportHtml(rec)}
                    title={t('saves.export_html', 'Illustrated HTML (Print-PDF)')}
                    className="hk-btn hk-btn-ghost h-8 px-2 text-xs"
                  >
                    .html
                  </MotionButton>
                  <MotionButton
                    onClick={() => handleDeleteEntry(rec.id)}
                    aria-label={t('common.delete', 'Delete')}
                    className="hk-icon-btn is-danger h-8 min-w-8"
                  >
                    <Trash2 size={13} />
                  </MotionButton>
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>
    </AcrylicModal>
  );
};

export default OfflineChronicleModal;

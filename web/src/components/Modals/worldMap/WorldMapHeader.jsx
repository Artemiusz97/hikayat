import { useTranslation } from 'react-i18next';
import { AlertTriangle, Map, MapPin, Maximize2, RefreshCw, X } from 'lucide-react';
import { MotionButton } from '../../Common/MotionPrimitives';
import { formatCleanLocation, formatFullLocationPath } from '../../../utils/locationFormat';

const hasArrowDelimiter = (value) =>
  typeof value === 'string' && /(?:➔|->|✖)/.test(value);

const WorldMapHeader = ({
  titleId,
  isDrawer,
  mapData,
  cleanCurrLoc,
  fullCurrLocTooltip,
  loading,
  canTravel,
  travelBlockedReason,
  legendOpen = false,
  onToggleLegend = null,
  onJumpToCurrent = null,
  legendId = undefined,
  realmNames = null,
  roomDepth = null,
  onRefresh,
  onExpandModal,
  onClose,
}) => {
  const { t } = useTranslation();

  const rawLoc = mapData?.current_location || '';
  const resolvedRoomDepth = roomDepth ?? mapData?.current_drill_path?.room_depth ?? null;
  const resolvedRealmNames =
    realmNames ?? (mapData?.current_realm?.name ? [mapData.current_realm.name] : null);
  const displayedCurrLoc =
    cleanCurrLoc &&
    !hasArrowDelimiter(cleanCurrLoc) &&
    resolvedRoomDepth == null &&
    !resolvedRealmNames?.length
      ? cleanCurrLoc
      : hasArrowDelimiter(cleanCurrLoc) || rawLoc
        ? formatCleanLocation(hasArrowDelimiter(cleanCurrLoc) ? cleanCurrLoc : rawLoc, {
            includeZone: true,
            style: 'badge',
            realmNames: resolvedRealmNames,
            roomDepth: resolvedRoomDepth,
          })
        : cleanCurrLoc || t('atlas.unknown_area', 'Unknown Area');
  const resolvedTooltip =
    fullCurrLocTooltip || (rawLoc ? formatFullLocationPath(rawLoc) : '');
  const jumpTitle = resolvedTooltip || t('atlas.jump_to_current', 'Jump to current location');

  return (
    <>
      <header className={`hk-atlas-header ${isDrawer ? 'px-3.5 py-2.5' : 'px-4 sm:px-6 py-3'} border-b border-fantasy-border/25 flex items-start justify-between gap-2.5 shrink-0`}>
        <div className="flex items-start gap-2.5 min-w-0 flex-1">
          {!isDrawer && (
            <div className="w-9 h-9 rounded-xl bg-fantasy-accent/15 border border-fantasy-accent/40 flex items-center justify-center text-fantasy-accent shrink-0 mt-0.5">
              <Map size={18} aria-hidden="true" />
            </div>
          )}
          <div className="min-w-0 flex-1 space-y-0.5">
            <div className="flex items-center flex-wrap gap-2 min-w-0">
              <h2 id={titleId} className={`hk-atlas-heading font-rpg font-bold ${isDrawer ? 'text-sm' : 'text-base sm:text-lg'} text-gray-100 tracking-wide leading-snug break-words`}>
                {t('atlas.title', 'World Atlas')}
              </h2>
              {mapData?.show_realm_badge && mapData?.current_realm && (
                <span className="text-[11px] font-semibold px-2.5 py-0.5 rounded-full bg-cyan-950/70 text-cyan-200 border border-cyan-500/50 inline-flex items-center gap-1">
                  <span aria-hidden="true">{mapData.current_realm.portal_icon || '🌀'}</span>
                  <span>{mapData.current_realm.name}</span>
                  {mapData.current_realm.comms_isolated && (
                    <span className="text-rose-300" title={t('phone.no_signal_banner', 'No Signal — Isolated Realm')}>📵</span>
                  )}
                  {Number(mapData.current_realm.time_scale ?? 1) <= 0 && (
                    <span className="text-sky-300" title={t('atlas.stasis_badge', 'Temporal Stasis')}>⏳</span>
                  )}
                </span>
              )}
            </div>
            {typeof onJumpToCurrent === 'function' ? (
              <button
                type="button"
                onClick={onJumpToCurrent}
                title={jumpTitle}
                aria-label={`${displayedCurrLoc} — ${t('atlas.jump_to_current', 'Jump to current location')}`}
                className={`${isDrawer ? 'text-xs' : 'text-sm'} text-gray-200 hover:text-fantasy-accent flex items-start gap-1.5 hk-atlas-prose min-w-0 text-left cursor-pointer group transition-colors`}
              >
                <MapPin size={14} className="text-fantasy-accent shrink-0 mt-0.5" aria-hidden="true" />
                <span className="min-w-0 break-words leading-snug font-medium underline-offset-2 group-hover:underline">
                  {displayedCurrLoc}
                </span>
              </button>
            ) : (
              <p className={`${isDrawer ? 'text-xs' : 'text-sm'} text-gray-200 flex items-start gap-1.5 hk-atlas-prose min-w-0`} title={resolvedTooltip || undefined}>
                <MapPin size={14} className="text-fantasy-accent shrink-0 mt-0.5" aria-hidden="true" />
                <span className="min-w-0 break-words leading-snug font-medium">
                  {displayedCurrLoc}
                </span>
              </p>
            )}
          </div>
        </div>

        <div className="flex items-center gap-1 shrink-0">
          {typeof onToggleLegend === 'function' && (
            <MotionButton
              type="button"
              onClick={onToggleLegend}
              aria-label={t('atlas.legend_button_aria', 'Toggle icon legend')}
              aria-expanded={Boolean(legendOpen)}
              aria-controls={legendId || undefined}
              title={t('atlas.legend_button_aria', 'Toggle icon legend')}
              className={`hk-icon-btn font-bold text-sm leading-none ${isDrawer ? 'h-8 min-w-8' : 'min-h-[44px] min-w-[44px] md:min-h-[36px] md:min-w-[36px]'}`}
            >
              ?
            </MotionButton>
          )}
          <MotionButton
            onClick={onRefresh}
            disabled={loading}
            className={`hk-icon-btn ${isDrawer ? 'h-8 min-w-8' : 'min-h-[44px] min-w-[44px] md:min-h-[36px] md:min-w-[36px]'}`}
            title={t('atlas.refresh', 'Refresh Atlas')}
            aria-label={t('atlas.refresh', 'Refresh Atlas')}
          >
            <RefreshCw size={15} className={loading ? 'animate-spin text-fantasy-accent' : ''} aria-hidden="true" />
          </MotionButton>
          {isDrawer && onExpandModal && (
            <MotionButton
              onClick={onExpandModal}
              className="hk-icon-btn h-8 min-w-8"
              title={t('nav.expand_atlas', 'Expand Full Atlas')}
              aria-label={t('nav.expand_atlas', 'Expand Full Atlas')}
            >
              <Maximize2 size={14} aria-hidden="true" />
            </MotionButton>
          )}
          {isDrawer ? (
            <MotionButton
              onClick={onClose}
              className="hk-icon-btn is-danger h-8 min-w-8"
              title={t('atlas.close_atlas', 'Close World Atlas')}
              aria-label={t('atlas.close_atlas', 'Close World Atlas')}
            >
              <X size={16} aria-hidden="true" />
            </MotionButton>
          ) : (
            <form method="dialog">
              <button
                type="submit"
                value="close"
                autoFocus
                className="hk-icon-btn is-danger min-h-[44px] min-w-[44px] md:min-h-[36px] md:min-w-[36px]"
                title={t('atlas.close_atlas', 'Close World Atlas')}
                aria-label={t('atlas.close_atlas', 'Close World Atlas')}
              >
                <X size={18} aria-hidden="true" />
              </button>
            </form>
          )}
        </div>
      </header>

      {/* Travel Blocked Banner (if player is restrained) */}
      {!canTravel && travelBlockedReason && (
        <div className="px-4 sm:px-6 py-2.5 bg-rose-950/70 border-b border-rose-700/50 text-rose-200 text-sm flex items-center gap-2 shrink-0">
          <AlertTriangle size={16} className="text-rose-300 shrink-0" aria-hidden="true" />
          <span className="hk-atlas-prose">{travelBlockedReason}</span>
        </div>
      )}
    </>
  );
};

export default WorldMapHeader;
